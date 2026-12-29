"""Local Show settings for the Kayock Show interface (v0.7.0 HP fixes).

The Show page gets working menu screens for existing supported settings:

* Display brightness slider: writes the real Show backlight through the
  existing Echo Dot Assist Home Assistant number entity
  (``number.echo_show_5_*_screen_brightness``) and persists the selected value
  in a mode-0600 JSON file.  If Home Assistant refuses or is unreachable, the
  write fails honestly and the saved value is not changed.
* Adaptive brightness: toggles the existing Home Assistant switch entity.
* Camera look: persists an explicit on/off override for the existing
  single-snapshot camera-look module.  Hardware permission is never changed
  here; unavailable hardware still returns the truthful vision error.
* Standby/theme and volume use the existing standby and volumes modules.

No new external network calls, no AI inference and no unrelated features.
"""
from __future__ import annotations

import threading
import time
from typing import Any

from . import common

PREFIX = "/api/show"
SETTINGS_FILE = "show_settings.json"
FEATURE = "show_settings"
_LOCK = threading.RLock()


def _cfg(ctx: dict[str, Any]) -> dict[str, Any]:
    return common.section(ctx, "show_settings")


def _satellite_prefix(ctx: dict[str, Any]) -> str:
    entities = common.section(ctx, "device_entities")
    sat = str(entities.get("satellite") or "")
    if sat.startswith("assist_satellite.") and sat.endswith("_assist_satellite"):
        return sat[len("assist_satellite."):-len("_assist_satellite")]
    return ""


def entity_id(ctx: dict[str, Any], key: str) -> str:
    """Resolve an existing Show entity id from optional config or device config."""
    cfg = _cfg(ctx)
    raw = cfg.get("entities") if isinstance(cfg.get("entities"), dict) else {}
    value = raw.get(key)
    if isinstance(value, str) and value.strip():
        return value.strip()
    prefix = _satellite_prefix(ctx)
    if not prefix:
        return ""
    defaults = {
        "brightness": f"number.{prefix}_screen_brightness",
        "adaptive_brightness": f"switch.{prefix}_adaptive_brightness",
    }
    return defaults.get(key, "")


def _path(ctx: dict[str, Any]):
    return common.state_file(ctx, SETTINGS_FILE, "KAYOCK_SHOW_SETTINGS")


def _load(ctx: dict[str, Any]) -> dict[str, Any]:
    raw = common.load_json(_path(ctx), {})
    settings = raw.get("settings") if isinstance(raw, dict) and isinstance(raw.get("settings"), dict) else {}
    out: dict[str, Any] = {"display_brightness": None, "adaptive_brightness": None, "camera_enabled": None}
    value = settings.get("display_brightness")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            n = int(round(float(value)))
            if 1 <= n <= 100:
                out["display_brightness"] = n
        except (TypeError, ValueError):
            pass
    for key in ("adaptive_brightness", "camera_enabled"):
        if isinstance(settings.get(key), bool):
            out[key] = settings[key]
    return out


def _save(ctx: dict[str, Any], settings: dict[str, Any]) -> None:
    doc = {
        "version": 1,
        "feature": FEATURE,
        "saved_at": time.time(),
        "settings": settings,
    }
    common.save_json(_path(ctx), doc)


def camera_enabled_override(ctx: dict[str, Any]) -> bool | None:
    """Return the UI on/off override for camera look, or None to use config."""
    with _LOCK:
        return _load(ctx).get("camera_enabled")


def _ha_state(ctx: dict[str, Any], eid: str) -> tuple[Any, str | None]:
    if not eid:
        return None, "entity is not configured"
    fn = ctx.get("ha_get")
    if not callable(fn):
        return None, "Home Assistant helper is unavailable"
    try:
        row = fn(f"/api/states/{eid}", timeout=3)
        if isinstance(row, dict):
            return row, None
        return None, "Home Assistant returned an unexpected state"
    except Exception as exc:
        return None, f"{type(exc).__name__}: {str(exc)[:120]}"


def _parse_brightness(row: Any) -> int | None:
    if not isinstance(row, dict):
        return None
    try:
        n = int(round(float(row.get("state"))))
    except (TypeError, ValueError):
        return None
    return max(1, min(100, n))


def _parse_on(row: Any) -> bool | None:
    if not isinstance(row, dict):
        return None
    state = str(row.get("state") or "").strip().lower()
    if state in ("on", "true"):
        return True
    if state in ("off", "false"):
        return False
    return None


def status(ctx: dict[str, Any]) -> dict[str, Any]:
    with _LOCK:
        saved = _load(ctx)
    brightness_entity = entity_id(ctx, "brightness")
    adaptive_entity = entity_id(ctx, "adaptive_brightness")
    bright_row, bright_err = _ha_state(ctx, brightness_entity)
    live_brightness = _parse_brightness(bright_row)
    if live_brightness is not None:
        bright_value = live_brightness
        bright_source = "home_assistant"
        bright_available = True
    elif saved.get("display_brightness") is not None:
        bright_value = int(saved["display_brightness"])
        bright_source = "saved"
        bright_available = False
    else:
        bright_value = None
        bright_source = "unavailable"
        bright_available = False
    adaptive_row, adaptive_err = _ha_state(ctx, adaptive_entity)
    live_adaptive = _parse_on(adaptive_row)
    if live_adaptive is not None:
        adaptive_on = live_adaptive
        adaptive_source = "home_assistant"
        adaptive_available = True
    elif saved.get("adaptive_brightness") is not None:
        adaptive_on = bool(saved["adaptive_brightness"])
        adaptive_source = "saved"
        adaptive_available = False
    else:
        adaptive_on = None
        adaptive_source = "unavailable"
        adaptive_available = False
    camera_cfg = common.section(ctx, "camera")
    config_enabled = bool(camera_cfg.get("enabled", False))
    override = saved.get("camera_enabled")
    effective_camera = bool(override) if isinstance(override, bool) else config_enabled
    return {
        "ok": True,
        "feature": FEATURE,
        "local_only": True,
        "display": {
            "brightness": {
                "entity_id": brightness_entity,
                "value": bright_value,
                "percent_text": (f"{bright_value}%" if bright_value is not None else "Unavailable"),
                "available": bright_available,
                "source": bright_source,
                "saved_value": saved.get("display_brightness"),
                "error": bright_err if not bright_available else None,
            },
            "adaptive_brightness": {
                "entity_id": adaptive_entity,
                "on": adaptive_on,
                "available": adaptive_available,
                "source": adaptive_source,
                "saved_value": saved.get("adaptive_brightness"),
                "error": adaptive_err if not adaptive_available else None,
            },
        },
        "camera": {
            "enabled": effective_camera,
            "config_enabled": config_enabled,
            "override": override,
        },
        "saved": saved,
    }


def _set_brightness(ctx: dict[str, Any], value: int) -> tuple[bool, str | None]:
    eid = entity_id(ctx, "brightness")
    if not eid:
        return False, "Show brightness entity is not configured"
    post = ctx.get("ha_post")
    if not callable(post):
        return False, "Home Assistant helper is unavailable"
    try:
        post("/api/services/number/set_value", {"entity_id": eid, "value": int(value)}, timeout=8)
    except Exception as exc:
        return False, f"display brightness was not applied: {type(exc).__name__}: {str(exc)[:120]}"
    # Home Assistant updates entity state asynchronously after the service call.
    # Poll briefly so the persisted value is the value the backlight actually reached.
    actual = value
    deadline = time.time() + 2.0
    while True:
        row, _err = _ha_state(ctx, eid)
        parsed = _parse_brightness(row)
        if parsed is not None:
            actual = parsed
            if parsed == int(value):
                break
        if time.time() >= deadline:
            break
        time.sleep(0.1)
    if actual != int(value):
        return False, f"display brightness was not applied (Home Assistant reports {actual}%)"
    with _LOCK:
        saved = _load(ctx)
        saved["display_brightness"] = actual
        _save(ctx, saved)
    return True, None


def _set_adaptive(ctx: dict[str, Any], on: bool) -> tuple[bool, str | None]:
    eid = entity_id(ctx, "adaptive_brightness")
    if not eid:
        return False, "Show adaptive brightness entity is not configured"
    post = ctx.get("ha_post")
    if not callable(post):
        return False, "Home Assistant helper is unavailable"
    service = "switch/turn_on" if on else "switch/turn_off"
    try:
        post(f"/api/services/{service}", {"entity_id": eid}, timeout=8)
    except Exception as exc:
        return False, f"adaptive brightness was not changed: {type(exc).__name__}: {str(exc)[:120]}"
    actual = bool(on)
    deadline = time.time() + 2.0
    while True:
        row, _err = _ha_state(ctx, eid)
        parsed = _parse_on(row)
        if parsed is not None:
            actual = parsed
            if parsed == bool(on):
                break
        if time.time() >= deadline:
            break
        time.sleep(0.1)
    if actual != bool(on):
        return False, f"adaptive brightness was not changed (Home Assistant reports {'on' if actual else 'off'})"
    with _LOCK:
        saved = _load(ctx)
        saved["adaptive_brightness"] = actual
        _save(ctx, saved)
    return True, None


def _set_camera(ctx: dict[str, Any], enabled: bool) -> tuple[bool, str | None]:
    with _LOCK:
        saved = _load(ctx)
        saved["camera_enabled"] = bool(enabled)
        _save(ctx, saved)
    return True, None


def _parse_brightness_input(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number or number < 1 or number > 100:
        return None
    return int(round(number))


def handle(method: str, path: str, body: dict[str, Any], headers: dict[str, Any],
           ctx: dict[str, Any]) -> tuple[int, str, bytes] | None:
    if path in (PREFIX + "/settings/open", "/api/voice/show-settings") and method in ("GET", "POST"):
        try:
            from . import standby_clock
            res = standby_clock.open_settings(ctx)
        except Exception as exc:
            res = {"ok": False, "error": f"{type(exc).__name__}: {exc}",
                   "text": "Show settings could not open."}
        if path == "/api/voice/show-settings":
            text = str(res.get("text") or ("Show settings are open." if res.get("ok") else "Show settings could not open."))
            return common.text_response(200, text)
        return common.json_response(200 if res.get("ok") else 502, res)
    if path in (PREFIX + "/settings", "/api/show/settings") and method == "GET":
        return common.json_response(200, status(ctx))
    if path in (PREFIX + "/settings", "/api/show/settings") and method == "POST":
        if not isinstance(body, dict) or not body:
            return common.json_response(400, {"ok": False, "error": "settings object is required"})
        changed: list[str] = []
        if "brightness" in body or "display_brightness" in body:
            raw = body.get("brightness", body.get("display_brightness"))
            value = _parse_brightness_input(raw)
            if value is None:
                return common.json_response(400, {"ok": False, "error": "brightness must be a number from 1 to 100"})
            ok, err = _set_brightness(ctx, value)
            if not ok:
                return common.json_response(502, {"ok": False, "error": err, "display": status(ctx)["display"]})
            changed.append("brightness")
        if "adaptive_brightness" in body:
            if not isinstance(body.get("adaptive_brightness"), bool):
                return common.json_response(400, {"ok": False, "error": "adaptive_brightness must be true or false"})
            ok, err = _set_adaptive(ctx, bool(body["adaptive_brightness"]))
            if not ok:
                return common.json_response(502, {"ok": False, "error": err, "display": status(ctx)["display"]})
            changed.append("adaptive_brightness")
        if "camera_enabled" in body:
            if not isinstance(body.get("camera_enabled"), bool):
                return common.json_response(400, {"ok": False, "error": "camera_enabled must be true or false"})
            ok, err = _set_camera(ctx, bool(body["camera_enabled"]))
            if not ok:
                return common.json_response(400, {"ok": False, "error": err})
            changed.append("camera_enabled")
        if not changed:
            return common.json_response(400, {"ok": False, "error": "no supported setting supplied"})
        result = status(ctx)
        result["changed"] = changed
        return common.json_response(200, result)
    return None
