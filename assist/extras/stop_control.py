"""Immediate Stop control for voice and on-screen overlays (v0.4.0-rc2).

A Stop command must stop speech immediately and close Current Info and
browser/vision overlays. Home Assistant's ``kayock_voice_stop`` automation
already calls ``media_player.media_stop`` and now also calls this local hub
endpoint. The endpoint is local-only, always available, and best-effort: an
unavailable optional module never blocks the other close actions.

No arbitrary command execution, no microphone control and no secrets are
involved. The response reports each action's honest result.
"""
from __future__ import annotations

import importlib
import threading
import time
from pathlib import Path
from typing import Any

from . import common
import voice_commands

PREFIX = "/api/voice/stop"
WAKE_PREFIX = "/api/voice/wake"
_LIB_ACTIONS = (
    ("hp_browser", ("close_all_sessions", "close_overlay", "close_all", "close")),
    ("vision_look", ("cancel_pending", "cancel_all", "cancel")),
    ("nemotron_direct", ("cancel", "cancel_pending", "cancel_all")),
    ("story_mode", ("stop_story", "stop")),
    ("audiobook_mode", ("stop_playback", "stop")),
    ("radio_browser", ("close_scanner",)),
)


def _call_library(ctx: dict[str, Any], module_name: str, names: tuple[str, ...]) -> dict[str, Any]:
    """Call an optional sibling module's close/cancel helper if it exists."""
    try:
        mod = importlib.import_module("extras." + module_name)
    except Exception as exc:
        return {"available": False, "called": None, "ok": True,
                "detail": f"module not available: {type(exc).__name__}"}
    for name in names:
        fn = getattr(mod, name, None)
        if not callable(fn):
            continue
        try:
            res = fn(ctx)
        except Exception as exc:
            return {"available": True, "called": name, "ok": False,
                    "detail": f"{type(exc).__name__}: {str(exc)[:120]}"}
        ok = True
        if isinstance(res, dict):
            ok = bool(res.get("ok", True))
        elif isinstance(res, bool):
            ok = res
        return {"available": True, "called": name, "ok": ok,
                "detail": None if ok else str(res)[:160]}
    return {"available": True, "called": None, "ok": False, "detail": "no close/cancel helper found"}


def _stop_latch(ctx: dict[str, Any], source: str = "stop_control") -> float:
    base = ctx.get("stop_latch_base_dir") or Path(__file__).resolve().parents[1]
    return voice_commands.record_stop_latch(base, source=source)


def _cancel_pending_status(ctx: dict[str, Any]) -> dict[str, Any]:
    """Clear queued hub TTS announcements so no late item can start after Stop."""
    state = ctx.get("state")
    if not isinstance(state, dict) or not isinstance(state.get("alerts"), list):
        return {"ok": True, "skipped": "no hub alert queue"}
    lock = ctx.get("state_lock")
    try:
        if lock is not None:
            with lock:
                n = len(state["alerts"])
                state["alerts"] = []
        else:
            n = len(state["alerts"])
            state["alerts"] = []
        save = ctx.get("save_state")
        if callable(save):
            save()
        return {"ok": True, "dropped": n}
    except Exception as exc:
        return {"ok": False, "error": type(exc).__name__}


def _restore_native_face(ctx: dict[str, Any]) -> dict[str, Any]:
    """Hide the STOP overlay and leave the native face on screen.

    RC2 prefers the standby module's warm Kiosk lifecycle: native HOME first,
    then hideOverlayPage/keepScreenAwake, no exitApp. Legacy path retained as
    a fallback when standby_clock is unavailable.
    """
    try:
        from . import standby_clock
        if hasattr(standby_clock, "kiosk_restore"):
            res = standby_clock.kiosk_restore(ctx)
            if isinstance(res, dict):
                res["via"] = "standby_clock_warm"
                return res
    except Exception:
        pass
    result: dict[str, Any] = {"ok": True, "commands": {}}
    try:
        from . import current_info
    except Exception as exc:
        return {"ok": False, "error": type(exc).__name__}
    try:
        cfg = current_info._display_cfg(ctx)
    except Exception:
        cfg = {"enabled": False}
    if not cfg.get("enabled"):
        return {"ok": True, "skipped": "kiosk overlay control disabled"}
    for command, payload in (
        ("hideOverlayPage", {}),
        ("keepScreenAwake", {"enabled": False}),
        ("exitApp", {}),
    ):
        try:
            current_info._kiosk_command(ctx, command, payload)
            result["commands"][command] = True
        except Exception as exc:
            result["commands"][command] = {"ok": False, "error": type(exc).__name__}
    return result


def stop_all(ctx: dict[str, Any], source: str = "stop_button") -> dict[str, Any]:
    started = time.monotonic()
    steps: dict[str, Any] = {}
    errors: list[str] = []

    # 0. Latch Stop first.  This timestamp suppresses late chat replies and
    # lets the native wake watcher/touchscreen share one cancellation path.
    try:
        latch_ts = _stop_latch(ctx)
        steps["stop_latch"] = {"ok": True, "ts": latch_ts}
    except Exception as exc:
        steps["stop_latch"] = {"ok": False, "error": type(exc).__name__}

    # 0a. Engineering Clock standby yields immediately to the red STOP button.
    # Best-effort only; STOP must never depend on the optional clock module.
    try:
        from . import standby_clock
        steps["standby_clock"] = standby_clock.on_priority(ctx, source)
    except Exception as exc:
        steps["standby_clock"] = {"ok": False, "error": type(exc).__name__}

    # 0b. Cancel queued story generation/speech before stopping the player, so
    # no queued or in-flight sentence can restart audio after media_stop.
    try:
        try:
            import story_stream
        except Exception:
            from .. import story_stream  # type: ignore
        try:
            story_stream.mark_stop()
        except Exception:
            pass
        res = story_stream.cancel_active_job(wait=0.1)
        steps["story_stream_cancel"] = {"ok": True, **res}
    except Exception as exc:
        steps["story_stream_cancel"] = {"ok": False, "error": type(exc).__name__}
    steps["pending_tts_cancel"] = _cancel_pending_status(ctx)

    # 1. Stop speech immediately through Home Assistant's media stop service.
    ha_post = ctx.get("ha_post")
    entity = str((ctx.get("config") or {}).get("echo_media_player") or "media_player.echo_show_5_media_player")
    if callable(ha_post):
        try:
            ha_post("/api/services/media_player/media_stop", {"entity_id": entity}, timeout=1.0)
            steps["media_stop"] = {"ok": True, "entity_id": entity}
            ctx["_stop_media_done"] = True
        except Exception as exc:
            steps["media_stop"] = {"ok": False, "entity_id": entity, "error": type(exc).__name__}
            errors.append(f"media_stop: {type(exc).__name__}")
    else:
        steps["media_stop"] = {"ok": False, "entity_id": entity, "error": "ha_post helper unavailable"}
        errors.append("media_stop: ha_post helper unavailable")

    # 3. Ask browser, vision, story and audiobook modules to close/cancel/save.
    # These local calls are fast and include saving audiobook position, so they
    # stay synchronous.  Kiosk/display HTTP cleanup can take seconds while the
    # Kiosk WebView is restarting, so it runs in a daemon thread below and the
    # hub overlay loop also closes the STOP page/restores the face.
    for module_name, names in _LIB_ACTIONS:
        key = module_name + "_close"
        res = _call_library(ctx, module_name, names)
        steps[key] = res
        if res.get("available") and res.get("ok") is False:
            errors.append(f"{module_name}: {res.get('detail') or 'close failed'}")

    # 2. Close Current Info overlay, the touchscreen STOP page, and Kiosk so
    # the native animated face returns when idle.
    current_info = None
    try:
        from . import current_info as current_info_mod
        current_info = current_info_mod
    except Exception as exc:
        steps["current_info"] = {"ok": False, "error": type(exc).__name__}
        errors.append(f"current_info import: {type(exc).__name__}")
    display_enabled = False
    if current_info is not None:
        try:
            cfg = current_info._display_cfg(ctx)
        except Exception:
            cfg = {"enabled": False}
        display_enabled = bool(cfg.get("enabled"))
    if current_info is not None and display_enabled:
        async_ctx = dict(ctx)

        def _display_cleanup() -> None:
            try:
                _restore_native_face(async_ctx)
            except Exception:
                pass
            try:
                current_info.display_home(async_ctx, source="stop")
            except Exception:
                pass
            try:
                current_info._kiosk_command(async_ctx, "hidePluginView", {})
            except Exception:
                pass

        threading.Thread(target=_display_cleanup, name="stop-display-cleanup", daemon=True).start()
        steps["kiosk_face"] = {"ok": True, "scheduled": True}
        steps["current_info"] = {"ok": True, "scheduled": True}
        steps["hide_plugin_view"] = {"ok": True, "scheduled": True}
        steps["display_cleanup"] = {"ok": True, "scheduled": True}
    elif current_info is not None:
        steps["kiosk_face"] = _restore_native_face(ctx)
        steps["current_info"] = {"ok": True, "skipped": "current info display is disabled"}
        steps["hide_plugin_view"] = {"ok": True, "skipped": "kiosk overlay control is disabled"}

    elapsed_ms = round((time.monotonic() - started) * 1000.0, 1)
    return {
        "ok": True,
        "feature": "stop_control",
        "action": "stop",
        "fast_local": True,
        "elapsed_ms": elapsed_ms,
        "stop_latch_ts": steps.get("stop_latch", {}).get("ts"),
        "speech_stop_requested": bool(steps.get("media_stop", {}).get("ok")),
        "overlays_closed": bool(steps.get("current_info", {}).get("ok"))
        and bool(steps.get("hide_plugin_view", {}).get("ok", True))
        and not bool(steps.get("display_cleanup", {}).get("scheduled")),
        "display_cleanup_scheduled": bool(steps.get("display_cleanup", {}).get("scheduled")),
        "steps": steps,
        "errors": errors,
    }


def wake_all(ctx: dict[str, Any]) -> dict[str, Any]:
    """Pause active listening on a native wake word instead of killing the session.

    The native wake helper fires on every microphone wake while media is active,
    before STT knows whether the user said "stop", "pause", "resume" or a new
    title.  Pausing here stops the audio immediately, saves the exact playback
    offset, and keeps current book/story and clarification context so a
    non-Stop command can continue.  Any other active media falls back to the
    full Stop path.  The red STOP button and explicit Stop still call stop_all.
    """
    started = time.monotonic()
    steps: dict[str, Any] = {}
    # 0. A wake word has priority over Engineering Clock standby; mark hidden
    # before checking media so the clock page never draws over the wake path.
    try:
        from . import standby_clock
        steps["standby_clock"] = standby_clock.on_priority(ctx, "wake_word")
    except Exception as exc:
        steps["standby_clock"] = {"ok": False, "error": type(exc).__name__}
    # 1. Active audiobook: immediate pause, keep current session/candidates.
    try:
        from . import audiobook_mode
        cfg = audiobook_mode.cfg_for(ctx)
        state = audiobook_mode.load_state(cfg, ctx)
        cur = state.get("current") if isinstance(state.get("current"), dict) else {}
        if cur.get("book_id") and cur.get("playing"):
            res = audiobook_mode.pause_audiobook(ctx)
            steps["audiobook_pause"] = res
            return {"ok": bool(res.get("ok", True)), "feature": "stop_control",
                    "action": "wake_pause", "target": "audiobook", "paused": True,
                    "listening_session_preserved": True, "immediate_audio_stop": bool(res.get("media_stop")),
                    "text": "", "quiet": True, "elapsed_ms": round((time.monotonic() - started) * 1000.0, 1),
                    "steps": steps}
    except Exception as exc:
        steps["audiobook_pause"] = {"ok": False, "error": type(exc).__name__}
    # 2. Active story: pause the story session without stopping/cancelling it.
    try:
        try:
            import story_stream
        except Exception:
            from .. import story_stream  # type: ignore
        story_active = bool(story_stream.active_job_running())
        if story_active:
            from . import story_mode
            res = story_mode.pause_story(ctx)
            steps["story_pause"] = res
            return {"ok": bool(res.get("ok", True)), "feature": "stop_control",
                    "action": "wake_pause", "target": "story", "paused": True,
                    "listening_session_preserved": True, "text": "", "quiet": True,
                    "elapsed_ms": round((time.monotonic() - started) * 1000.0, 1), "steps": steps}
    except Exception as exc:
        steps["story_pause"] = {"ok": False, "error": type(exc).__name__}
    # 3. Other media or unknown active playback: preserve the full immediate Stop,
    # but keep the wake-word label so standby status reports the real trigger.
    res = stop_all(ctx, source="wake_word")
    res["action"] = "wake_stop"
    res["target"] = "other_media"
    res["listening_session_preserved"] = False
    res["steps"] = {**steps, **res.get("steps", {})}
    return res


def handle(method: str, path: str, body: dict[str, Any], headers: dict[str, Any],
           ctx: dict[str, Any]) -> tuple[int, str, bytes] | None:
    if path in (PREFIX, "/api/stop") and method in ("GET", "POST"):
        return common.json_response(200, stop_all(ctx))
    if path == WAKE_PREFIX and method in ("GET", "POST"):
        return common.json_response(200, wake_all(ctx))
    return None
