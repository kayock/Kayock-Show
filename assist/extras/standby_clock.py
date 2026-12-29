"""Engineering Clock standby integration (v0.7.0 release candidate).

Local-only standby arbiter for the Kayock Show.  Expressive Eyes is the
default standby mode.  When the user selects Engineering Clock, the clock page
is shown only while the Show is idle: playback, timers, wake/touch, voice
replies, Current Info and the STOP overlay all take priority.  Any priority
interrupt hides the clock immediately and returns the native face.

Settings persist in a mode-0600 JSON file under the hub extras state directory
and are mirrored in page localStorage.  No AI inference, no cloud calls and no
external network requests are made here.  The page assets are served from the
local hub only.
"""
from __future__ import annotations

import json
import os
import threading
import subprocess
import time
from pathlib import Path
from typing import Any

from . import common

try:  # present in the live hub; optional for isolated unit tests
    import voice_commands  # type: ignore
except Exception:  # pragma: no cover
    voice_commands = None  # type: ignore

FEATURE = "standby_clock"
SETTINGS_FILE = "standby_clock_settings.json"
PAGE_PATHS = ("/show/engineering-clock", "/show/engineering-clock/")
STATIC_PREFIX = "/standby-clock/"
API_PREFIX = "/api/standby"
STATIC_DIR = Path(__file__).resolve().parent.parent / "standby-clock"

MODES = ("expressive_eyes", "engineering_clock")
ART_STYLES = ("bay", "horology", "iso", "classic")
PALETTES = ("bridge_amber", "starfleet_teal", "crimson_alert", "mono_green", "night_blue")
ANIMATIONS = ("full", "calm", "off")
PRIORITY_SOURCES = ("stop_button", "wake_word", "touch", "voice_response", "story", "audiobook", "timer")
PRIORITY_RANK = {
    "stop_button": 100, "wake_word": 80, "touch": 80, "voice_response": 70,
    "timer": 65, "story": 60, "audiobook": 60,
}

DEFAULT_SETTINGS: dict[str, Any] = {
    "mode": "expressive_eyes",
    "art_style": "bay",
    "use_24h": False,
    "palette": "bridge_amber",
    "brightness": 85,
    "animation": "full",
    "animation_speed": 1.0,
    "show_date": True,
    "show_temperature": False,
    "show_humidity": False,
    "temperature_f": 72,
    "humidity_pct": 38,
}

CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".png": "image/png",
}

# In-process state.  One hub process owns one state directory; tests may use
# different state dirs in the same process, so settings are cached per file.
_LOCK = threading.RLock()
_KIOSK_LOCK = threading.RLock()
_WAKE = threading.Event()
_SETTINGS: dict[str, dict[str, Any]] = {}
_VERSIONS: dict[str, int] = {}
_SAVED_AT: dict[str, float | None] = {}
_RUNTIME: dict[str, Any] = {
    "visible": False,
    "showing": False,
    "generation": 0,
    "interrupt_epoch": 0,
    "started_at": 0.0,
    "last_priority_at": 0.0,
    "last_priority_source": None,
    "priority_active": False,
    "last_show_at": None,
    "last_hide_at": None,
    "last_reason": "startup",
    "last_error": None,
    "last_kiosk_error": None,
    "settings_open": False,
    "settings_open_at": 0.0,
    "special_page": None,
    "blocker": None,
    "next_show_attempt_at": 0.0,
    "last_commands": [],
    "worker_started": False,
}
_WORKER_PATHS: set[str] = set()


def _now(ctx: dict[str, Any] | None = None) -> float:
    if ctx is not None:
        fn = ctx.get("now_ts")
        if callable(fn):
            try:
                return float(fn())
            except Exception:
                pass
    return time.time()


def _cfg(ctx: dict[str, Any]) -> dict[str, Any]:
    return common.section(ctx, "standby_clock")


def _engineering_cfg(ctx: dict[str, Any]) -> dict[str, Any]:
    raw = _cfg(ctx).get("engineering_clock")
    return raw if isinstance(raw, dict) else {}


def allowed_values(ctx: dict[str, Any]) -> dict[str, list[str]]:
    c = _cfg(ctx)
    ec = _engineering_cfg(ctx)
    def pick(raw: Any, allowed: tuple[str, ...], fallback: tuple[str, ...]) -> list[str]:
        items = [str(v) for v in (raw if isinstance(raw, (list, tuple)) else fallback) if str(v) in allowed]
        return items or list(fallback)
    modes = [m for m in (c.get("allowed_modes") or MODES) if m in MODES]
    if "expressive_eyes" not in modes:
        modes = list(MODES)
    return {
        "modes": modes,
        "art_styles": pick(c.get("art_styles") or ec.get("art_styles") or ec.get("styles"), ART_STYLES, ART_STYLES),
        "palettes": pick(ec.get("palettes") or c.get("palettes"), PALETTES, PALETTES),
        "animations": pick(ec.get("animations") or c.get("animations"), ANIMATIONS, ANIMATIONS),
    }


def _defaults(ctx: dict[str, Any]) -> dict[str, Any]:
    c = _cfg(ctx)
    ec = _engineering_cfg(ctx)
    allowed = allowed_values(ctx)
    d = dict(DEFAULT_SETTINGS)
    # Expressive Eyes stays the default even if a config asks for something else
    # until the user explicitly selects Engineering Clock.
    d["mode"] = "expressive_eyes"
    d["art_style"] = "bay"
    for key in ("use_24h", "show_date", "show_temperature", "show_humidity"):
        if isinstance(ec.get(key), bool):
            d[key] = ec[key]
    if ec.get("palette") in allowed["palettes"]:
        d["palette"] = ec["palette"]
    if ec.get("animation") in allowed["animations"]:
        d["animation"] = ec["animation"]
    for key, lo, hi, default in (
        ("brightness", 15, 100, d["brightness"]),
        ("temperature_f", -40, 140, d["temperature_f"]),
        ("humidity_pct", 0, 100, d["humidity_pct"]),
    ):
        d[key] = common.clamp_int(ec.get(key, default), lo, hi, default)
    try:
        speed = float(ec.get("animation_speed", d["animation_speed"]))
    except (TypeError, ValueError):
        speed = float(d["animation_speed"])
    if speed != speed:  # NaN
        speed = float(d["animation_speed"])
    d["animation_speed"] = round(max(0.5, min(2.0, speed)) * 20) / 20
    return normalize(ctx, d)


def _idle_seconds(ctx: dict[str, Any]) -> float:
    try:
        value = float(_cfg(ctx).get("idle_return_seconds", 10.0))
    except (TypeError, ValueError):
        value = 10.0
    if value != value:
        value = 10.0
    return max(0.2, min(120.0, value))


def normalize(ctx: dict[str, Any], raw: Any) -> dict[str, Any]:
    d = dict(DEFAULT_SETTINGS)
    allowed = allowed_values(ctx)
    raw = raw if isinstance(raw, dict) else {}
    out: dict[str, Any] = {}
    mode = raw.get("mode", raw.get("standby_mode", d["mode"]))
    out["mode"] = mode if mode in allowed["modes"] and mode in MODES else "expressive_eyes"
    art = raw.get("art_style", raw.get("art", d["art_style"]))
    art = str(art or "").lower()
    # Bay 07 is the default whenever Engineering Clock is selected.  The other
    # three styles stay selectable only through an explicit valid value.
    out["art_style"] = art if art in allowed["art_styles"] else "bay"
    for key in ("use_24h", "show_date", "show_temperature", "show_humidity"):
        value = raw.get(key, d[key])
        out[key] = value if isinstance(value, bool) else d[key]
    palette = raw.get("palette", d["palette"])
    out["palette"] = palette if palette in allowed["palettes"] else d["palette"]
    animation = raw.get("animation", d["animation"])
    out["animation"] = animation if animation in allowed["animations"] else d["animation"]
    out["brightness"] = common.clamp_int(raw.get("brightness", d["brightness"]), 15, 100, d["brightness"])
    out["temperature_f"] = common.clamp_int(raw.get("temperature_f", d["temperature_f"]), -40, 140, d["temperature_f"])
    out["humidity_pct"] = common.clamp_int(raw.get("humidity_pct", d["humidity_pct"]), 0, 100, d["humidity_pct"])
    try:
        speed = float(raw.get("animation_speed", d["animation_speed"]))
    except (TypeError, ValueError):
        speed = float(d["animation_speed"])
    if speed != speed:
        speed = float(d["animation_speed"])
    out["animation_speed"] = round(max(0.5, min(2.0, speed)) * 20) / 20
    return out


def _settings_path(ctx: dict[str, Any]) -> Path:
    return common.state_file(ctx, SETTINGS_FILE, "KAYOCK_STANDBY_CLOCK_SETTINGS")


def _load_settings(ctx: dict[str, Any]) -> dict[str, Any]:
    path = _settings_path(ctx)
    key = str(path)
    if key in _SETTINGS:
        return _SETTINGS[key]
    doc = common.load_json(path, {})
    raw = doc.get("settings") if isinstance(doc, dict) and isinstance(doc.get("settings"), dict) else doc
    settings = normalize(ctx, raw if raw else _defaults(ctx))
    _SETTINGS[key] = settings
    if isinstance(doc, dict) and doc.get("version"):
        try:
            _VERSIONS[key] = max(1, int(doc["version"]))
        except (TypeError, ValueError):
            _VERSIONS[key] = 1
    else:
        _VERSIONS[key] = 1
    try:
        _SAVED_AT[key] = path.stat().st_mtime if path.exists() else None
    except OSError:
        _SAVED_AT[key] = None
    return settings


def _version(ctx: dict[str, Any]) -> int:
    _load_settings(ctx)
    return _VERSIONS.get(str(_settings_path(ctx)), 1)


def _saved_at(ctx: dict[str, Any]) -> float | None:
    _load_settings(ctx)
    return _SAVED_AT.get(str(_settings_path(ctx)))


def get_settings(ctx: dict[str, Any]) -> dict[str, Any]:
    with _LOCK:
        return dict(_load_settings(ctx))


def _save_settings(ctx: dict[str, Any], settings: dict[str, Any]) -> None:
    path = _settings_path(ctx)
    key = str(path)
    version = _VERSIONS.get(key, 1) + 1
    saved_at = _now(ctx)
    doc = {"version": version, "saved_at": saved_at, "feature": FEATURE, "settings": settings}
    common.save_json(path, doc)
    _SETTINGS[key] = dict(settings)
    _VERSIONS[key] = version
    _SAVED_AT[key] = saved_at


def _display_cfg(ctx: dict[str, Any]) -> dict[str, Any]:
    try:
        from . import current_info
        return current_info._display_cfg(ctx)
    except Exception:
        return {"enabled": False}


def _kiosk_ready(ctx: dict[str, Any]) -> tuple[bool, str]:
    cfg = _display_cfg(ctx)
    if not cfg.get("enabled"):
        return False, "Current Info display control is disabled"
    if not cfg.get("kiosk_url"):
        return False, "Kiosk remote URL is not configured"
    return True, ""


def page_url(ctx: dict[str, Any], open_settings: bool = False) -> str:
    cfg = _display_cfg(ctx)
    base = str(cfg.get("public_url") or "").rstrip("/")
    url = base + "/show/engineering-clock?kiosk=1&v=" + str(_version(ctx))
    if open_settings:
        url += "&settings=1"
    return url


def _clear_transient_priority_locked(now: float) -> None:
    if _RUNTIME.get("last_priority_source") in (None, "touch", "voice_response", "wake_word"):
        _RUNTIME["priority_active"] = False
        _RUNTIME["last_priority_source"] = None
        _RUNTIME["last_priority_at"] = now


def settings_state(ctx: dict[str, Any], open_flag: bool) -> dict[str, Any]:
    """Track whether the existing Show settings panel is open on the kiosk page."""
    if not isinstance(open_flag, bool):
        raise ValueError("open must be true or false")
    now = _now(ctx)
    with _LOCK:
        settings = dict(_load_settings(ctx))
        active = bool(open_flag and settings["mode"] == "engineering_clock")
        if active:
            _RUNTIME["settings_open"] = True
            _RUNTIME["settings_open_at"] = now
            _RUNTIME["special_page"] = None
            _RUNTIME["visible"] = True
            _RUNTIME["showing"] = False
            _RUNTIME["blocker"] = None
            _RUNTIME["last_reason"] = "show_settings_open"
            _RUNTIME["last_error"] = None
            _RUNTIME["generation"] = int(_RUNTIME.get("generation", 0)) + 1
            _clear_transient_priority_locked(now)
        else:
            was_open = bool(_RUNTIME.get("settings_open"))
            _RUNTIME["settings_open"] = False
            if not open_flag and was_open:
                _RUNTIME["last_reason"] = "settings_closed"
    _WAKE.set()
    status = get_status(ctx)
    return {"ok": True, "settings_open": bool(active), "visible": bool(status.get("visible")), "status": status}


def open_settings(ctx: dict[str, Any]) -> dict[str, Any]:
    """Open the existing Show settings panel on the Engineering Clock page."""
    now = _now(ctx)
    with _LOCK:
        settings = dict(_load_settings(ctx))
        if settings["mode"] != "engineering_clock":
            return {"ok": False, "error": "engineering_clock_not_selected",
                    "text": "Show settings need Engineering Clock standby."}
        kiosk_ok, reason = _kiosk_ready(ctx)
        if not kiosk_ok:
            return {"ok": False, "error": reason, "text": "Show settings could not open."}
        _RUNTIME["interrupt_epoch"] = int(_RUNTIME.get("interrupt_epoch", 0)) + 1
        _RUNTIME["showing"] = True
        _RUNTIME["settings_open"] = True
        _RUNTIME["settings_open_at"] = now
        _RUNTIME["special_page"] = None
        _RUNTIME["last_reason"] = "show_settings_opening"
        _clear_transient_priority_locked(now)
        url = page_url(ctx, open_settings=True)
    ok, err = _kiosk_show_now(ctx, url)
    with _LOCK:
        _RUNTIME["showing"] = False
        if ok:
            _RUNTIME["visible"] = True
            _RUNTIME["generation"] = int(_RUNTIME.get("generation", 0)) + 1
            _RUNTIME["last_show_at"] = now
            _RUNTIME["last_reason"] = "show_settings_open"
            _RUNTIME["last_error"] = None
            _RUNTIME["last_kiosk_error"] = None
            _RUNTIME["blocker"] = None
            _RUNTIME["next_show_attempt_at"] = 0.0
        else:
            _RUNTIME["visible"] = False
            _RUNTIME["settings_open"] = False
            _RUNTIME["last_error"] = err or "showLinkPage failed"
            _RUNTIME["last_kiosk_error"] = err or "showLinkPage failed"
            _RUNTIME["last_reason"] = "show_settings_failed"
    _WAKE.set()
    if ok:
        return {"ok": True, "visible": True, "settings_open": True, "url": url,
                "text": "Show settings are open."}
    return {"ok": False, "visible": False, "settings_open": False, "url": url,
            "error": err or "showLinkPage failed", "text": "Show settings could not open."}


def mark_special_page_active(ctx: dict[str, Any], reason: str = "scanner_player") -> dict[str, Any]:
    """Keep the standby worker from covering a page shown in Kiosk's main WebView."""
    now = _now(ctx)
    with _LOCK:
        _RUNTIME["interrupt_epoch"] = int(_RUNTIME.get("interrupt_epoch", 0)) + 1
        _RUNTIME["showing"] = False
        _RUNTIME["settings_open"] = False
        _RUNTIME["special_page"] = reason
        _RUNTIME["visible"] = True
        _RUNTIME["generation"] = int(_RUNTIME.get("generation", 0)) + 1
        _RUNTIME["last_show_at"] = now
        _RUNTIME["last_reason"] = reason
        _RUNTIME["last_error"] = None
        _RUNTIME["last_kiosk_error"] = None
        _RUNTIME["blocker"] = None
        _RUNTIME["next_show_attempt_at"] = 0.0
    _WAKE.set()
    return {"ok": True, "visible": True, "special_page": reason}


def clear_special_page(ctx: dict[str, Any], reason: str = "scanner_player") -> dict[str, Any]:
    now = _now(ctx)
    with _LOCK:
        if _RUNTIME.get("special_page") != reason:
            return {"ok": True, "cleared": False}
        _RUNTIME["interrupt_epoch"] = int(_RUNTIME.get("interrupt_epoch", 0)) + 1
        _RUNTIME["special_page"] = None
        _RUNTIME["visible"] = False
        _RUNTIME["generation"] = int(_RUNTIME.get("generation", 0)) + 1
        _RUNTIME["last_hide_at"] = now
        _RUNTIME["last_reason"] = reason + "_done"
    _WAKE.set()
    return {"ok": True, "cleared": True}


def show_special_page(ctx: dict[str, Any], url: str, reason: str = "special_page") -> dict[str, Any]:
    """Show a scheduled local page (e.g. New Year) without replacing the clock page."""
    now = _now(ctx)
    with _LOCK:
        settings = dict(_load_settings(ctx))
        if settings["mode"] != "engineering_clock":
            return {"ok": False, "error": "engineering_clock_not_selected"}
        kiosk_ok, kiosk_reason = _kiosk_ready(ctx)
        if not kiosk_ok:
            return {"ok": False, "error": kiosk_reason or "kiosk_not_ready"}
        _RUNTIME["interrupt_epoch"] = int(_RUNTIME.get("interrupt_epoch", 0)) + 1
        _RUNTIME["showing"] = True
        _RUNTIME["settings_open"] = False
        _RUNTIME["special_page"] = reason
        _RUNTIME["blocker"] = None
        _clear_transient_priority_locked(now)
    ok, err = _kiosk_show_now(ctx, url)
    with _LOCK:
        _RUNTIME["showing"] = False
        if ok:
            _RUNTIME["visible"] = True
            _RUNTIME["generation"] = int(_RUNTIME.get("generation", 0)) + 1
            _RUNTIME["last_show_at"] = now
            _RUNTIME["last_reason"] = reason
            _RUNTIME["last_error"] = None
            _RUNTIME["last_kiosk_error"] = None
            _RUNTIME["next_show_attempt_at"] = 0.0
        else:
            _RUNTIME["visible"] = False
            _RUNTIME["special_page"] = None
            _RUNTIME["last_error"] = err or "showLinkPage failed"
            _RUNTIME["last_kiosk_error"] = err or "showLinkPage failed"
            _RUNTIME["last_reason"] = reason + "_failed"
    _WAKE.set()
    if ok:
        return {"ok": True, "visible": True, "special_page": reason, "url": url}
    return {"ok": False, "error": err or "showLinkPage failed", "url": url}


def return_to_standby(ctx: dict[str, Any], reason: str = "special_page_done") -> dict[str, Any]:
    """Return from a scheduled special page to the normal Engineering Clock."""
    now = _now(ctx)
    with _LOCK:
        settings = dict(_load_settings(ctx))
        _RUNTIME["interrupt_epoch"] = int(_RUNTIME.get("interrupt_epoch", 0)) + 1
        _RUNTIME["showing"] = True
        _RUNTIME["special_page"] = None
        _RUNTIME["settings_open"] = False
        _RUNTIME["blocker"] = None
        _clear_transient_priority_locked(now)
        url = page_url(ctx) if settings["mode"] == "engineering_clock" else None
    if url is None:
        with _LOCK:
            _RUNTIME["showing"] = False
            _RUNTIME["visible"] = False
        return {"ok": False, "error": "engineering_clock_not_selected"}
    ok, err = _kiosk_show_now(ctx, url)
    with _LOCK:
        _RUNTIME["showing"] = False
        if ok:
            _RUNTIME["visible"] = True
            _RUNTIME["generation"] = int(_RUNTIME.get("generation", 0)) + 1
            _RUNTIME["last_show_at"] = now
            _RUNTIME["last_reason"] = reason
            _RUNTIME["last_error"] = None
            _RUNTIME["last_kiosk_error"] = None
            _RUNTIME["next_show_attempt_at"] = 0.0
        else:
            _RUNTIME["visible"] = False
            _RUNTIME["last_error"] = err or "showLinkPage failed"
            _RUNTIME["last_kiosk_error"] = err or "showLinkPage failed"
            _RUNTIME["last_reason"] = reason + "_failed"
    _WAKE.set()
    if ok:
        return {"ok": True, "visible": True, "url": url}
    return {"ok": False, "error": err or "showLinkPage failed", "url": url}


def _record_command(command: str, ok: bool, error: str | None = None) -> None:
    entry = {"at": time.time(), "command": command, "ok": ok}
    if error:
        entry["error"] = error[:160]
    _RUNTIME["last_commands"].append(entry)
    if len(_RUNTIME["last_commands"]) > 24:
        del _RUNTIME["last_commands"][:-24]


def _warm_cfg(ctx: dict[str, Any]) -> dict[str, Any]:
    """RC2 warm Kiosk lifecycle settings.

    Warm mode keeps the Kiosk process alive and uses Android HOME to reveal the
    native face, then brings the warm Kiosk back before showLinkPage.  Set
    warm_kiosk.enabled=false to use the legacy exitApp path.
    """
    raw = _cfg(ctx).get("warm_kiosk", {})
    if isinstance(raw, bool):
        raw = {"enabled": raw}
    if not isinstance(raw, dict):
        raw = {}
    c = dict(raw)
    c.setdefault("enabled", True)
    c.setdefault("home_keyevent", "3")
    c.setdefault("kiosk_activity", "me.jxl.kiosk_satellite/.MainActivity")
    c.setdefault("resume_settle_ms", 120)
    c.setdefault("adb_timeout_s", 4.0)
    return c


def _warm_enabled(ctx: dict[str, Any]) -> bool:
    return bool(_warm_cfg(ctx).get("enabled", True))


def _run_adb(ctx: dict[str, Any], shell_args: list[str], label: str) -> bool:
    """Run one local ADB shell command (or an injected test hook)."""
    c = _warm_cfg(ctx)
    hook = ctx.get("run_adb")
    if callable(hook):
        try:
            ok = bool(hook(shell_args))
        except Exception as exc:
            _record_command(label, False, f"{type(exc).__name__}: {exc}")
            return False
        _record_command(label, ok, None if ok else "injected adb failed")
        return ok
    if c.get("simulate"):
        _record_command(label, True)
        return True
    adb = str(c.get("adb") or os.environ.get("KAYOCK_ADB") or "").strip()
    serial = str(c.get("serial") or os.environ.get("KAYOCK_SHOW_SERIAL") or "").strip()
    if not adb:
        _record_command(label, False, "warm_kiosk.adb not configured")
        return False
    adb_path = Path(adb)
    if not adb_path.is_absolute():
        candidates = [Path.cwd() / adb_path, Path(__file__).resolve().parents[4] / adb_path,
                      Path("/home/future/Projects/echo-show-5-conversion") / adb_path]
        adb_path = next((q for q in candidates if q.exists()), candidates[0])
    if not adb_path.exists():
        _record_command(label, False, "adb binary not found")
        return False
    cmd = [str(adb_path)]
    if serial:
        cmd += ["-s", serial]
    cmd += ["shell"] + list(shell_args)
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=float(c.get("adb_timeout_s") or 4.0), check=False)
        ok = proc.returncode == 0
        err = None if ok else (proc.stderr or b"").decode("utf-8", "replace")[:120]
    except Exception as exc:
        ok = False
        err = f"{type(exc).__name__}: {str(exc)[:120]}"
    _record_command(label, ok, err)
    return ok


def _native_face_home(ctx: dict[str, Any]) -> bool:
    """Reveal the native HOME activity without stopping or exiting Kiosk."""
    hook = ctx.get("native_face_home")
    if callable(hook):
        try:
            ok = bool(hook())
        except Exception as exc:
            _record_command("nativeHome", False, f"{type(exc).__name__}: {exc}")
            return False
        _record_command("nativeHome", ok, None if ok else "native_face_home hook failed")
        return ok
    key = str(_warm_cfg(ctx).get("home_keyevent") or "3")
    return _run_adb(ctx, ["input", "keyevent", key], "nativeHome")


def _warm_resume_kiosk(ctx: dict[str, Any]) -> bool:
    """Bring the already-running Kiosk activity back to the foreground."""
    hook = ctx.get("kiosk_warm_resume")
    if callable(hook):
        try:
            ok = bool(hook())
        except Exception as exc:
            _record_command("warmResumeKiosk", False, f"{type(exc).__name__}: {exc}")
            return False
        _record_command("warmResumeKiosk", ok, None if ok else "kiosk_warm_resume hook failed")
        return ok
    if _warm_cfg(ctx).get("simulate"):
        _record_command("warmResumeKiosk", True)
        return True
    activity = str(_warm_cfg(ctx).get("kiosk_activity") or "me.jxl.kiosk_satellite/.MainActivity")
    ok = _run_adb(ctx, ["am", "start", "-n", activity], "warmResumeKiosk")
    if ok:
        try:
            settle = max(0.0, min(1.0, float(_warm_cfg(ctx).get("resume_settle_ms") or 0) / 1000.0))
            if settle:
                time.sleep(settle)
        except Exception:
            pass
    return ok


def _kiosk_show_now(ctx: dict[str, Any], url: str) -> tuple[bool, str | None]:
    """Send keepScreenAwake + showLinkPage through the Kiosk remote API."""
    with _KIOSK_LOCK:
        try:
            from . import current_info
            warm = _warm_enabled(ctx)
            if warm:
                # The process stayed alive while hidden; resume its activity so
                # showLinkPage is visible on the first attempt, then keep awake.
                _warm_resume_kiosk(ctx)
            try:
                current_info._kiosk_command(ctx, "keepScreenAwake", {"enabled": True})
                _record_command("keepScreenAwake", True)
            except Exception as exc:
                _record_command("keepScreenAwake", False, f"{type(exc).__name__}: {exc}")
            res = current_info._kiosk_command(ctx, "showLinkPage", {"url": url, "hold": True})
            if isinstance(res, dict) and res.get("ok") is False:
                raise RuntimeError(str(res.get("error") or "showLinkPage rejected"))
            _record_command("showLinkPage", True)
            return True, None
        except Exception as exc:
            err = f"{type(exc).__name__}: {str(exc)[:160]}"
            _record_command("showLinkPage", False, err)
            return False, err


def _kiosk_restore_now(ctx: dict[str, Any], exit_app: bool = True) -> dict[str, Any]:
    """Hide the standby overlay and return to the native face.

    RC2 warm lifecycle: bring the native HOME activity forward FIRST so the
    Kiosk dashboard is never exposed to the user, then hide the overlay and
    release the wake lock.  Kiosk stays alive in the background (no exitApp).
    """
    result: dict[str, Any] = {"ok": True, "commands": {}}
    warm = _warm_enabled(ctx)
    with _KIOSK_LOCK:
        try:
            from . import current_info
        except Exception as exc:
            return {"ok": False, "error": type(exc).__name__, "commands": {}}
        if warm:
            result["warm"] = True
            # Native face first: avoids flashing the Kiosk Command Center.
            home_ok = _native_face_home(ctx)
            result["commands"]["nativeHome"] = bool(home_ok)
            if not home_ok:
                result["ok"] = False
            commands = [("hideOverlayPage", {}), ("keepScreenAwake", {"enabled": False})]
            _RUNTIME["warm_hidden"] = True
        else:
            result["warm"] = False
            commands = [("hideOverlayPage", {}), ("keepScreenAwake", {"enabled": False})]
            if exit_app:
                commands.append(("exitApp", {}))
        for command, payload in commands:
            try:
                current_info._kiosk_command(ctx, command, payload)
                _record_command(command, True)
                result["commands"][command] = True
            except Exception as exc:
                err = f"{type(exc).__name__}: {str(exc)[:120]}"
                _record_command(command, False, err)
                result["commands"][command] = {"ok": False, "error": type(exc).__name__}
                result["ok"] = False
    return result


def kiosk_restore(ctx: dict[str, Any]) -> dict[str, Any]:
    """Public helper for stop/cleanup paths to restore the native face safely."""
    return _kiosk_restore_now(ctx)


def _restore_async(ctx: dict[str, Any], reason: str, exit_app: bool = True) -> None:
    snapshot = dict(ctx)

    def work() -> None:
        try:
            _kiosk_restore_now(snapshot, exit_app=exit_app)
        except Exception:
            pass

    t = threading.Thread(target=work, name="standby-clock-restore-" + reason, daemon=True)
    t.start()


def _current_info_busy(ctx: dict[str, Any]) -> bool:
    try:
        from . import current_info
        status = current_info.display_status(ctx)
        if status.get("active"):
            return True
        # An open article suspends the return timer while the article stays on screen.
        if status.get("last_action") == "article":
            return True
    except Exception:
        pass
    return False


def _playback_state(ctx: dict[str, Any]) -> dict[str, Any]:
    fn = ctx.get("playback_status")
    if callable(fn):
        try:
            st = fn()
            if isinstance(st, dict):
                return st
        except Exception:
            pass
    return {}


def _playback_source(ctx: dict[str, Any]) -> tuple[str | None, bool]:
    """Return (priority source, overlay_busy) from the hub playback status."""
    st = _playback_state(ctx)
    if not st:
        return None, False
    overlay = st.get("overlay") if isinstance(st.get("overlay"), dict) else {}
    overlay_busy = bool(overlay.get("wanted") or overlay.get("shown"))
    if st.get("active"):
        if st.get("story_active"):
            return "story", overlay_busy
        if st.get("audiobook_active"):
            return "audiobook", overlay_busy
        return "voice_response", overlay_busy
    return None, overlay_busy


def _timer_source(ctx: dict[str, Any]) -> str | None:
    state = ctx.get("state")
    lock = ctx.get("state_lock")
    if not isinstance(state, dict):
        return None
    def inspect() -> str | None:
        rings = False
        for timer in state.get("timers") or []:
            if isinstance(timer, dict) and timer.get("ringing"):
                rings = True
                break
        if not rings:
            for rem in state.get("reminders") or []:
                if isinstance(rem, dict) and rem.get("ringing"):
                    rings = True
                    break
        if rings:
            return "timer"
        for alert in state.get("alerts") or []:
            if not isinstance(alert, dict):
                continue
            if alert.get("kind") in ("timer", "reminder"):
                return "timer"
            return "voice_response"
        return None
    try:
        if lock is not None:
            with lock:
                return inspect()
        return inspect()
    except Exception:
        return None


def _top_priority(*sources: str | None) -> str | None:
    present = [s for s in sources if s]
    if not present:
        return None
    return sorted(present, key=lambda s: PRIORITY_RANK.get(s, 0), reverse=True)[0]


def on_priority(ctx: dict[str, Any], source: str = "wake_word") -> dict[str, Any]:
    """Immediate priority interrupt.  Safe to call from any hub thread.

    State is marked hidden at once; Kiosk commands are sent on a short daemon
    thread so voice/touchscreen STOP endpoints stay fast.  The worker will not
    show the clock again until the priority clears and the idle dwell passes.
    """
    if source not in PRIORITY_SOURCES:
        source = "wake_word"
    now = _now(ctx)
    page_open = bool(_RUNTIME.get("special_page"))
    settings_open = bool(_RUNTIME.get("settings_open"))
    if (source in ("touch", "voice_response") and settings_open) or (source == "voice_response" and page_open):
        return {"ok": True, "source": source, "hidden": False,
                "ignored": "special_page" if page_open else "settings_open", "at": now}
    spawn_restore = False
    with _LOCK:
        _RUNTIME["interrupt_epoch"] = int(_RUNTIME.get("interrupt_epoch", 0)) + 1
        _RUNTIME["last_priority_at"] = now
        _RUNTIME["last_priority_source"] = source
        _RUNTIME["priority_active"] = True
        _RUNTIME["blocker"] = "priority_" + source
        _RUNTIME["last_reason"] = "priority_" + source
        if _RUNTIME["visible"]:
            _RUNTIME["visible"] = False
            _RUNTIME["settings_open"] = False
            _RUNTIME["special_page"] = None
            _RUNTIME["generation"] = int(_RUNTIME.get("generation", 0)) + 1
            _RUNTIME["last_hide_at"] = now
            spawn_restore = True
    if spawn_restore:
        _restore_async(ctx, source)
    _WAKE.set()
    return {"ok": True, "source": source, "hidden": True, "at": now}


def _compute_priority(ctx: dict[str, Any], settings: dict[str, Any], now: float) -> dict[str, Any]:
    """Detect persistent priority sources and update dwell bookkeeping."""
    ci_busy = _current_info_busy(ctx)
    playback_src, overlay_busy = _playback_source(ctx)
    timer_src = _timer_source(ctx)
    idle = _idle_seconds(ctx)
    with _LOCK:
        settings_open = bool(_RUNTIME.get("settings_open"))
        if settings_open:
            opened = float(_RUNTIME.get("settings_open_at") or 0.0)
            if opened <= 0.0 or (now - opened) > 1800.0:
                _RUNTIME["settings_open"] = False
                settings_open = False
        if settings_open:
            _clear_transient_priority_locked(now)
        # A short voice reply while the settings panel or an open special page must not hide it.
        page_open = bool(_RUNTIME.get("special_page"))
        priority_playback = None if ((settings_open or page_open) and playback_src == "voice_response") else playback_src
        active_src = _top_priority(priority_playback, timer_src)
        if active_src:
            _RUNTIME["last_priority_at"] = max(float(_RUNTIME.get("last_priority_at") or 0.0), now)
            _RUNTIME["last_priority_source"] = active_src
            _RUNTIME["priority_active"] = True
        elif _RUNTIME.get("priority_active"):
            if now - float(_RUNTIME.get("last_priority_at") or 0.0) >= idle:
                _RUNTIME["priority_active"] = False
                _RUNTIME["last_priority_source"] = None
        if ci_busy:
            blocker = "current_info"
        elif active_src:
            blocker = "priority_" + active_src
        elif _RUNTIME.get("priority_active"):
            blocker = "priority_" + str(_RUNTIME.get("last_priority_source") or "wake_word")
        elif overlay_busy:
            blocker = "stop_overlay"
        else:
            blocker = None
        _RUNTIME["blocker"] = blocker
        last_priority = float(_RUNTIME.get("last_priority_at") or 0.0)
        dwell_remaining = max(0.0, idle - (now - last_priority))
        return {
            "current_info_busy": ci_busy,
            "playback_source": playback_src,
            "timer_source": timer_src,
            "overlay_busy": overlay_busy,
            "blocker": blocker,
            "idle_remaining_ms": round(dwell_remaining * 1000.0, 1),
            "priority_active": bool(_RUNTIME.get("priority_active")),
            "priority_source": _RUNTIME.get("last_priority_source") if _RUNTIME.get("priority_active") else None,
        }


def arbitrate(ctx: dict[str, Any]) -> dict[str, Any]:
    """One arbitration pass.  Called by the fast worker and by extras.tick."""
    now = _now(ctx)
    hide_reason: str | None = None
    hide_ctx: dict[str, Any] | None = None
    show_url: str | None = None
    show_epoch = 0
    with _LOCK:
        settings = dict(_load_settings(ctx))
        if not _RUNTIME["started_at"]:
            _RUNTIME["started_at"] = now
            _RUNTIME["last_priority_at"] = now
        if settings["mode"] != "engineering_clock":
            if _RUNTIME["visible"]:
                _RUNTIME["visible"] = False
                _RUNTIME["settings_open"] = False
                _RUNTIME["generation"] = int(_RUNTIME.get("generation", 0)) + 1
                _RUNTIME["last_hide_at"] = now
                hide_reason = "expressive_eyes"
                hide_ctx = dict(ctx)
            elif _RUNTIME["showing"]:
                _RUNTIME["interrupt_epoch"] = int(_RUNTIME.get("interrupt_epoch", 0)) + 1
            _RUNTIME["blocker"] = None
            _RUNTIME["last_reason"] = "expressive_eyes_default"
            info = {
                "current_info_busy": False, "blocker": None, "idle_remaining_ms": 0.0,
                "priority_active": False, "priority_source": None,
            }
        else:
            info = _compute_priority(ctx, settings, now)
            blocker = info["blocker"]
            if _RUNTIME["visible"] and blocker:
                _RUNTIME["visible"] = False
                _RUNTIME["settings_open"] = False
                _RUNTIME["special_page"] = None
                _RUNTIME["generation"] = int(_RUNTIME.get("generation", 0)) + 1
                _RUNTIME["last_hide_at"] = now
                if blocker in ("current_info",):
                    # Current Info has replaced the overlay page.  Do not send
                    # Kiosk hide commands or we would close its article page.
                    _RUNTIME["last_reason"] = "hidden_for_current_info"
                elif blocker == "stop_overlay":
                    _RUNTIME["last_reason"] = "hidden_for_stop_overlay"
                else:
                    _RUNTIME["last_reason"] = "hidden_for_" + blocker
                    hide_reason = blocker
                    hide_ctx = dict(ctx)
            elif blocker:
                _RUNTIME["last_reason"] = "hidden_for_" + blocker
            else:
                dwell_ok = info["idle_remaining_ms"] <= 0.0
                kiosk_ok, _reason = _kiosk_ready(ctx)
                if not kiosk_ok:
                    _RUNTIME["last_reason"] = "kiosk_not_ready"
                elif dwell_ok and not _RUNTIME["visible"] and not _RUNTIME["showing"]:
                    if now >= float(_RUNTIME.get("next_show_attempt_at") or 0.0):
                        _RUNTIME["showing"] = True
                        show_url = page_url(ctx)
                        show_epoch = int(_RUNTIME.get("interrupt_epoch", 0))
                elif _RUNTIME["visible"]:
                    _RUNTIME["last_reason"] = "standby_engineering_clock"
                else:
                    _RUNTIME["last_reason"] = "waiting_for_idle"

    if hide_reason and hide_ctx is not None:
        res = _kiosk_restore_now(hide_ctx, exit_app=True)
        if not res.get("ok"):
            with _LOCK:
                _RUNTIME["last_kiosk_error"] = str(res.get("error") or "restore failed")
        return {"ok": True, "action": "hide", "reason": hide_reason, "runtime": get_runtime(ctx)}

    if show_url is not None:
        # Pre-flight re-check so Current Info or playback that started during
        # the arbitration pass is never overwritten.
        pre_ok = True
        with _LOCK:
            if int(_RUNTIME.get("interrupt_epoch", 0)) != show_epoch:
                pre_ok = False
            if _load_settings(ctx)["mode"] != "engineering_clock":
                pre_ok = False
        if pre_ok and (_current_info_busy(ctx) or _playback_source(ctx)[0]):
            pre_ok = False
        if pre_ok:
            ok, err = _kiosk_show_now(ctx, show_url)
        else:
            ok, err = False, None
        with _LOCK:
            _RUNTIME["showing"] = False
            changed = (int(_RUNTIME.get("interrupt_epoch", 0)) != show_epoch
                       or _load_settings(ctx)["mode"] != "engineering_clock")
            if ok and not changed:
                _RUNTIME["visible"] = True
                _RUNTIME["generation"] = int(_RUNTIME.get("generation", 0)) + 1
                _RUNTIME["last_show_at"] = _now(ctx)
                _RUNTIME["last_reason"] = "standby_engineering_clock"
                _RUNTIME["last_error"] = None
                _RUNTIME["next_show_attempt_at"] = 0.0
                action = "show"
            else:
                if err:
                    _RUNTIME["last_error"] = err
                    _RUNTIME["last_kiosk_error"] = err
                    _RUNTIME["next_show_attempt_at"] = _now(ctx) + 2.0
                    _RUNTIME["last_reason"] = "show_failed_backoff"
                elif changed or pre_ok is False:
                    _RUNTIME["last_reason"] = "show_cancelled_priority"
                action = "noop"
                post_hide = bool(changed and ok)
                if post_hide:
                    hide_ctx = dict(ctx)
                else:
                    hide_ctx = None
        if hide_ctx is not None:
            _kiosk_restore_now(hide_ctx, exit_app=True)
        return {"ok": True, "action": action, "runtime": get_runtime(ctx)}

    return {"ok": True, "action": "noop", "blocker": info.get("blocker"), "runtime": get_runtime(ctx)}


def get_runtime(ctx: dict[str, Any] | None = None) -> dict[str, Any]:
    now = _now(ctx)
    with _LOCK:
        rt = dict(_RUNTIME)
        rt["last_commands"] = list(_RUNTIME.get("last_commands") or [])
        rt["priority_active"] = bool(rt.get("priority_active"))
        rt["interrupt_epoch"] = int(rt.get("interrupt_epoch", 0))
        rt["generation"] = int(rt.get("generation", 0))
    idle = _idle_seconds(ctx) if ctx is not None else 10.0
    last_priority = float(rt.get("last_priority_at") or 0.0)
    rt["idle_remaining_ms"] = max(0.0, round((idle - (now - last_priority)) * 1000.0, 1))
    rt["now"] = now
    return rt


def get_status(ctx: dict[str, Any]) -> dict[str, Any]:
    now = _now(ctx)
    with _LOCK:
        settings = dict(_load_settings(ctx))
        version = _version(ctx)
        saved_at = _saved_at(ctx)
        ci_busy = _current_info_busy(ctx)
        playback_src, overlay_busy = _playback_source(ctx)
        timer_src = _timer_source(ctx)
        rt = dict(_RUNTIME)
        rt["last_commands"] = list(_RUNTIME.get("last_commands") or [])
    blocker = rt.get("blocker")
    top_priority = None
    if rt.get("priority_active") and rt.get("last_priority_source"):
        top_priority = rt.get("last_priority_source")
    elif blocker == "current_info":
        top_priority = "current_info"
    elif blocker == "stop_overlay":
        top_priority = "stop_overlay"
    idle = _idle_seconds(ctx)
    last_priority = float(rt.get("last_priority_at") or 0.0)
    kiosk_ok, kiosk_reason = _kiosk_ready(ctx)
    return {
        "ok": True,
        "feature": FEATURE,
        "candidate": "v0.7.0-engineering-clock-rc4",
        "deployed": False,
        "ai_inference": False,
        "external_network": False,
        "mode": settings["mode"],
        "default_mode": "expressive_eyes",
        "default_art_style": "bay",
        "settings": settings,
        "defaults": _defaults(ctx),
        "allowed": allowed_values(ctx),
        "settings_version": version,
        "saved_at": saved_at,
        "settings_file": SETTINGS_FILE,
        "idle_return_seconds": idle,
        "priority_sources": list(PRIORITY_SOURCES),
        "page_url": page_url(ctx),
        "kiosk": {"ready": kiosk_ok, "reason": kiosk_reason or None, "public_url": _display_cfg(ctx).get("public_url")},
        "runtime": {
            "visible": bool(rt.get("visible")),
            "showing": bool(rt.get("showing")),
            "generation": int(rt.get("generation", 0)),
            "interrupt_epoch": int(rt.get("interrupt_epoch", 0)),
            "blocker": blocker,
            "settings_open": bool(rt.get("settings_open")),
            "settings_open_at": rt.get("settings_open_at"),
            "special_page": rt.get("special_page"),
            "top_priority": top_priority,
            "priority_active": bool(rt.get("priority_active")),
            "last_priority_source": rt.get("last_priority_source"),
            "last_priority_age_ms": round(max(0.0, now - last_priority) * 1000.0, 1),
            "idle_remaining_ms": max(0.0, round((idle - (now - last_priority)) * 1000.0, 1)),
            "last_reason": rt.get("last_reason"),
            "last_show_at": rt.get("last_show_at"),
            "last_hide_at": rt.get("last_hide_at"),
            "last_error": rt.get("last_error"),
            "last_kiosk_error": rt.get("last_kiosk_error"),
            "worker_started": bool(rt.get("worker_started")),
            "last_commands": rt.get("last_commands") or [],
            "now": now,
            "current_info_busy": ci_busy,
            "playback_active": bool(playback_src),
            "playback_source": playback_src,
            "timer_source": timer_src,
            "overlay_busy": overlay_busy,
        },
        "visible": bool(rt.get("visible")),
        "blocker": blocker,
        "settings_open": bool(rt.get("settings_open")),
        "top_priority": top_priority,
    }


def set_settings(ctx: dict[str, Any], patch: Any) -> dict[str, Any]:
    """Merge, validate and persist local settings, then re-arbitrate."""
    if not isinstance(patch, dict):
        raise ValueError("settings patch must be an object")
    now = _now(ctx)
    hide_ctx: dict[str, Any] | None = None
    restart_dwell = False
    with _LOCK:
        current = dict(_load_settings(ctx))
        merged = dict(current)
        for key in list(DEFAULT_SETTINGS.keys()):
            if key in patch:
                merged[key] = patch[key]
        # Accept the page/preview alias without storing a second field.
        if "standby_mode" in patch and "mode" not in patch:
            merged["mode"] = patch["standby_mode"]
        if "art" in patch and "art_style" not in patch:
            merged["art_style"] = patch["art"]
        next_settings = normalize(ctx, merged)
        old_mode = current.get("mode")
        old_art = current.get("art_style")
        _save_settings(ctx, next_settings)
        _RUNTIME["interrupt_epoch"] = int(_RUNTIME.get("interrupt_epoch", 0)) + 1
        if next_settings["mode"] != "engineering_clock":
            if _RUNTIME["visible"]:
                _RUNTIME["visible"] = False
                _RUNTIME["settings_open"] = False
                _RUNTIME["generation"] = int(_RUNTIME.get("generation", 0)) + 1
                _RUNTIME["last_hide_at"] = now
                hide_ctx = dict(ctx)
                _RUNTIME["last_reason"] = "hidden_for_expressive_eyes"
            _RUNTIME["blocker"] = None
            _RUNTIME["last_reason"] = "expressive_eyes_default"
        else:
            if old_mode != "engineering_clock":
                # Selecting Engineering Clock starts a fresh idle dwell so the
                # native face remains visible until the user is idle.
                _RUNTIME["last_priority_at"] = now
                _RUNTIME["priority_active"] = False
                _RUNTIME["last_priority_source"] = None
                restart_dwell = True
            if old_art != next_settings["art_style"]:
                _RUNTIME["last_reason"] = "art_style_" + next_settings["art_style"]
    if hide_ctx is not None:
        _restore_async(hide_ctx, "expressive_eyes")
    _WAKE.set()
    status = get_status(ctx)
    status["changed"] = True
    status["restart_dwell"] = restart_dwell
    return status


def worker_loop(ctx: dict[str, Any]) -> None:
    """Fast local arbitration loop (about 5 Hz while clock mode is active)."""
    while True:
        try:
            arbitrate(ctx)
        except Exception as exc:  # keep the hub and native face alive
            with _LOCK:
                _RUNTIME["last_error"] = f"{type(exc).__name__}: {str(exc)[:160]}"
                _RUNTIME["showing"] = False
        with _LOCK:
            try:
                clock_mode = _load_settings(ctx)["mode"] == "engineering_clock"
            except Exception:
                clock_mode = False
            _RUNTIME["worker_started"] = True
        _WAKE.wait(0.2 if clock_mode else 0.5)
        _WAKE.clear()


def start_worker(ctx: dict[str, Any]) -> bool:
    """Start one daemon standby worker for this hub state directory."""
    key = str(_settings_path(ctx))
    with _LOCK:
        if key in _WORKER_PATHS:
            return False
        _WORKER_PATHS.add(key)
        if not _RUNTIME["started_at"]:
            now = _now(ctx)
            _RUNTIME["started_at"] = now
            _RUNTIME["last_priority_at"] = now
    _WAKE.set()
    t = threading.Thread(target=worker_loop, args=(ctx,), name="standby-clock", daemon=True)
    t.start()
    return True


def tick(ctx: dict[str, Any]) -> None:
    """Fallback arbitration from hub housekeeping if the worker is not running."""
    try:
        arbitrate(ctx)
    except Exception as exc:
        with _LOCK:
            _RUNTIME["last_error"] = f"{type(exc).__name__}: {str(exc)[:160]}"


def _static_file(rel: str) -> Path | None:
    rel = rel.lstrip("/")
    if not rel or rel.endswith("/") or "\x00" in rel or "\\" in rel:
        return None
    parts = [p for p in rel.split("/") if p]
    if any(p in (".", "..") or p.startswith(".") for p in parts):
        return None
    path = (STATIC_DIR / "/".join(parts)).resolve()
    try:
        base = STATIC_DIR.resolve()
        path.relative_to(base)
    except Exception:
        return None
    if not path.is_file() or path.suffix.lower() not in CONTENT_TYPES:
        return None
    return path


def _serve_file(path: Path) -> tuple[int, str, bytes]:
    try:
        raw = path.read_bytes()
    except OSError:
        return common.json_response(404, {"ok": False, "error": "asset unavailable"})
    return 200, CONTENT_TYPES.get(path.suffix.lower(), "application/octet-stream"), raw


def handle(method: str, path: str, body: dict[str, Any], headers: dict[str, Any],
           ctx: dict[str, Any]) -> tuple[int, str, bytes] | None:
    if path in PAGE_PATHS and method in ("GET", "HEAD"):
        index = STATIC_DIR / "index.html"
        if not index.is_file():
            return common.json_response(404, {"ok": False, "error": "standby clock page missing"})
        return _serve_file(index)
    if path.startswith(STATIC_PREFIX) and method in ("GET", "HEAD"):
        target = _static_file(path[len(STATIC_PREFIX):])
        if target is None:
            return common.json_response(404, {"ok": False, "error": "asset not found"})
        return _serve_file(target)

    if path in (API_PREFIX + "/status", "/api/standby-clock/status") and method == "GET":
        return common.json_response(200, get_status(ctx))
    if path in (API_PREFIX + "/config", "/api/standby-clock/config") and method == "GET":
        status = get_status(ctx)
        return common.json_response(200, {
            "ok": True, "feature": FEATURE, "settings": status["settings"],
            "defaults": status["defaults"], "allowed": status["allowed"],
            "settings_version": status["settings_version"], "saved_at": status["saved_at"],
            "mode": status["mode"], "visible": status["visible"], "runtime": status["runtime"],
        })
    if path in (API_PREFIX + "/config", "/api/standby-clock/config") and method == "POST":
        try:
            if isinstance(body, dict) and isinstance(body.get("settings"), dict):
                patch = dict(body["settings"])
                if "mode" not in patch and "mode" in body:
                    patch["mode"] = body["mode"]
            else:
                patch = body
            status = set_settings(ctx, patch)
        except ValueError as exc:
            return common.json_response(400, {"ok": False, "error": str(exc)})
        except Exception as exc:
            return common.json_response(500, {"ok": False, "error": type(exc).__name__})
        return common.json_response(200, status)
    if path in (API_PREFIX + "/settings-state", "/api/standby-clock/settings-state") and method == "POST":
        open_flag = (body or {}).get("open") if isinstance(body, dict) else None
        if not isinstance(open_flag, bool):
            return common.json_response(400, {"ok": False, "error": "open must be true or false"})
        return common.json_response(200, settings_state(ctx, open_flag))
    if path in (API_PREFIX + "/interrupt", "/api/standby-clock/interrupt") and method == "POST":
        source = str((body or {}).get("source") or "touch")
        if source not in PRIORITY_SOURCES:
            return common.json_response(400, {"ok": False, "error": "unknown priority source"})
        res = on_priority(ctx, source)
        res["status"] = get_status(ctx)
        return common.json_response(200, res)
    return None
