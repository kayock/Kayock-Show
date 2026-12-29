"""Pueblo radar, current weather and NWS alerts/alerts-risk candidate.

Undeployed reversible candidate extra module.  It reuses the existing hub
NWS radar cache (`/api/radar.gif`), current weather status cache and the
existing Current Info NWS briefing cache.  It does not call a model and does
not invent weather values.

Labels are deliberately distinct:
* Official warning: an active NWS alert from Current Info (kind == "alert").
* Storm risk: a keyword match in the real NWS forecast text (kind ==
  "forecast"); it is NOT an official warning and is labelled that way.
"""
from __future__ import annotations

import hashlib
import html
import re
import time
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import common

FEATURE = "pueblo_radar_alerts"
PREFIX = "/api/pueblo-radar"
VOICE_PATH = "/api/voice/pueblo-radar"
PAGE_PATHS = ("/pueblo-radar", "/pueblo-radar/")
STATE_FILE = "pueblo_radar_alerts_state.json"
RISK_WORDS = re.compile(
    r"\b(?:rain|showers?|thunderstorms?|snow|sleet|hail|freezing rain|blizzard|"
    r"winter storm|high wind|wind advisory|storm)\b",
    re.I,
)
DEDUPE_DAYS = 14
AUTO_RETURN_SECONDS = 90
_OPENED_AT: dict[str, float] = {}


def _now(ctx: dict[str, Any]) -> float:
    fn = ctx.get("now_ts")
    if callable(fn):
        try:
            return float(fn())
        except Exception:
            pass
    return time.time()


def _tz(ctx: dict[str, Any]):
    tz = ctx.get("tz")
    if tz is not None:
        return tz
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo("America/Denver")
    except Exception:
        return timezone.utc


def _iso(ts: Any, ctx: dict[str, Any]) -> str | None:
    try:
        return datetime.fromtimestamp(float(ts), _tz(ctx)).isoformat(timespec="seconds")
    except Exception:
        return None


def _time_label(ts: Any, ctx: dict[str, Any]) -> str | None:
    try:
        return datetime.fromtimestamp(float(ts), _tz(ctx)).strftime("%-I:%M %p")
    except Exception:
        return None


def _site(cfg: dict[str, Any]) -> str | None:
    url = str(cfg.get("radar_url") or "")
    for part in url.replace("?", "/").split("/"):
        if part.endswith("_loop.gif") and len(part) > 9:
            return part[:-9].upper()
    return None


def _radar(ctx: dict[str, Any]) -> dict[str, Any]:
    cfg = ctx.get("config") or {}
    cache_get = ctx.get("cache_get")
    data = None
    ts = None
    err = None
    if callable(cache_get):
        try:
            data, ts, err = cache_get("radar")
        except Exception as exc:
            err = f"{type(exc).__name__}: {str(exc)[:120]}"
    available = isinstance(data, (bytes, bytearray)) and len(data) > 0
    ttl = float(cfg.get("radar_cache_seconds", 120) or 120)
    now = _now(ctx)
    age = round(max(0.0, now - float(ts)), 1) if ts else None
    return {
        "available": available,
        "image_path": "/api/radar.gif",
        "source": "NWS radar imagery (radar.weather.gov), existing hub radar cache",
        "site": _site(cfg),
        "source_configured": bool(cfg.get("radar_url")),
        "updated_at": _iso(ts, ctx) if ts else None,
        "updated_time": _time_label(ts, ctx) if ts else None,
        "age_seconds": age,
        "stale": bool(available and age is not None and age > ttl * 2),
        "cache_seconds": ttl,
        "error": err if not available else None,
        "attribution": "NWS radar imagery (radar.weather.gov)",
    }


def _current_weather(ctx: dict[str, Any]) -> dict[str, Any] | None:
    make_status = ctx.get("make_status")
    if not callable(make_status):
        return None
    try:
        status = make_status()
        weather = status.get("weather") if isinstance(status, dict) else None
        data = weather.get("data") if isinstance(weather, dict) else None
        if not isinstance(data, dict):
            return None
        current = data.get("current") if isinstance(data.get("current"), dict) else {}
        daily = data.get("daily") if isinstance(data.get("daily"), dict) else {}
        updated = weather.get("updated_at")
        return {
            "source": "existing hub weather cache (Open-Meteo)",
            "location": data.get("location"),
            "updated_at": _iso(updated, ctx) if updated else None,
            "stale": bool(weather.get("stale")),
            "error": weather.get("error"),
            "current": {
                "temperature_f": current.get("temperature_f"),
                "feels_like_f": current.get("feels_like_f"),
                "humidity_pct": current.get("humidity_pct"),
                "wind_mph": current.get("wind_mph"),
                "description": current.get("description"),
            },
            "daily": {
                "high_f": daily.get("high_f"),
                "low_f": daily.get("low_f"),
                "precip_pct": daily.get("precip_pct"),
            },
        }
    except Exception:
        return None


def _briefing(ctx: dict[str, Any]) -> dict[str, Any] | None:
    fn = ctx.get("current_info_briefing")
    if callable(fn):
        try:
            res = fn("weather")
            return res if isinstance(res, dict) else None
        except Exception:
            return None
    try:
        from . import current_info
        res = current_info.get_briefing(ctx, "weather")
        return res if isinstance(res, dict) else None
    except Exception:
        return None


def _official_alerts(briefing: dict[str, Any] | None) -> tuple[list[dict[str, Any]], bool]:
    if not isinstance(briefing, dict):
        return [], False
    sources = briefing.get("sources") if isinstance(briefing.get("sources"), list) else []
    alerts_ok = None
    for src in sources:
        if isinstance(src, dict) and src.get("id") == "nws_alerts":
            alerts_ok = bool(src.get("ok"))
    out: list[dict[str, Any]] = []
    for item in briefing.get("items") or []:
        if not isinstance(item, dict) or item.get("kind") != "alert":
            continue
        out.append({
            "kind": "official_warning",
            "label": "Official NWS warning",
            "event": str(item.get("title") or "Weather alert")[:120],
            "summary": str(item.get("summary") or "")[:280],
            "source": str(item.get("source") or "NWS")[:100],
            "published": item.get("published"),
            "date_label": item.get("date_label"),
            "link": item.get("link"),
        })
    return out, bool(alerts_ok) if alerts_ok is not None else bool(out)


def _storm_risks(briefing: dict[str, Any] | None) -> tuple[list[dict[str, Any]], bool]:
    if not isinstance(briefing, dict):
        return [], False
    sources = briefing.get("sources") if isinstance(briefing.get("sources"), list) else []
    forecast_ok = None
    for src in sources:
        if isinstance(src, dict) and src.get("id") == "nws_forecast":
            forecast_ok = bool(src.get("ok"))
    out: list[dict[str, Any]] = []
    for item in briefing.get("items") or []:
        if not isinstance(item, dict) or item.get("kind") != "forecast":
            continue
        title = str(item.get("title") or "")[:120]
        summary = str(item.get("summary") or "")[:280]
        text = (title + " " + summary).strip()
        if not RISK_WORDS.search(text):
            continue
        out.append({
            "kind": "storm_risk",
            "label": "NWS forecast risk (not an official warning)",
            "title": title,
            "summary": summary,
            "timing": title.split(":", 1)[0].strip(),
            "source": str(item.get("source") or "NWS forecast")[:100],
            "published": item.get("published"),
            "date_label": item.get("date_label"),
            "link": item.get("link"),
        })
    return out, bool(forecast_ok) if forecast_ok is not None else bool(out)


def _quiet_now(ctx: dict[str, Any]) -> bool:
    fn = ctx.get("quiet_now_fn")
    if callable(fn):
        try:
            return bool(fn())
        except Exception:
            return False
    p = ctx.get("personality")
    if p is None:
        try:
            import kayock_personality as p  # type: ignore
        except Exception:
            p = None
    if p is not None:
        try:
            if hasattr(p, "public_view"):
                return bool((p.public_view() or {}).get("quiet_now"))
            if hasattr(p, "in_quiet_hours"):
                return bool(p.in_quiet_hours())
        except Exception:
            pass
    return False


def status(ctx: dict[str, Any]) -> dict[str, Any]:
    radar = _radar(ctx)
    current = _current_weather(ctx)
    briefing = _briefing(ctx)
    official, official_ok = _official_alerts(briefing)
    risks, forecast_ok = _storm_risks(briefing)
    return {
        "ok": True,
        "feature": FEATURE,
        "local_only": True,
        "generated_by_model": False,
        "quiet_now": _quiet_now(ctx),
        "radar": radar,
        "current_weather": current,
        "official_alerts": official,
        "official_alerts_available": official_ok,
        "storm_risks": risks,
        "forecast_available": forecast_ok,
        "briefing_available": isinstance(briefing, dict) and bool(briefing.get("available")),
        "briefing_stale": bool(briefing.get("stale")) if isinstance(briefing, dict) else False,
        "briefing_source": "Current Info NWS briefing cache"
            if isinstance(briefing, dict) else None,
        "data_policy": "Only real cached NWS/Open-Meteo values are reported; unavailable data is omitted.",
    }


def speech(ctx: dict[str, Any]) -> str:
    s = status(ctx)
    radar = s["radar"]
    parts: list[str] = []
    if radar.get("available"):
        when = radar.get("updated_time")
        parts.append("Pueblo NWS radar" + (f" updated at {when}" if when else " is available")
                     + ("; the radar image may be stale." if radar.get("stale") else "."))
    else:
        parts.append("Pueblo NWS radar is not available right now.")
    current = s.get("current_weather")
    if isinstance(current, dict):
        cur = current.get("current") or {}
        temp = cur.get("temperature_f")
        desc = cur.get("description")
        bits = []
        if isinstance(temp, (int, float)):
            bits.append(f"{round(float(temp))} degrees Fahrenheit")
        if desc:
            bits.append(str(desc))
        if bits:
            parts.append("Current Pueblo weather: " + ", ".join(bits) + ".")
    official = s.get("official_alerts") or []
    if official:
        first = official[0]
        msg = f"Official NWS warning: {first.get('event')}."
        if first.get("summary"):
            msg += " " + str(first["summary"])[:180].rstrip(". ") + "."
        if len(official) > 1:
            msg += f" Plus {len(official) - 1} more active NWS alert."
        parts.append(msg)
    elif s.get("official_alerts_available"):
        parts.append("No active NWS alerts for the Pueblo area.")
    else:
        parts.append("NWS alerts are not available right now.")
    risks = s.get("storm_risks") or []
    if risks:
        first = risks[0]
        msg = "NWS forecast risk, not an official warning: "
        msg += (str(first.get("timing") or first.get("title") or "upcoming")) + ", "
        detail = str(first.get("summary") or "precipitation mentioned in the NWS forecast.")[:160].rstrip(". ")
        parts.append(msg + detail + ".")
    elif s.get("forecast_available"):
        parts.append("No approaching storm risk found in the current NWS forecast text.")
    else:
        parts.append("NWS forecast is not available right now.")
    return " ".join(parts)


def _state_path(ctx: dict[str, Any]) -> Path:
    return common.state_file(ctx, STATE_FILE, "KAYOCK_PUEBLO_RADAR_STATE")


def _load_state(ctx: dict[str, Any]) -> dict[str, Any]:
    raw = common.load_json(_state_path(ctx), {})
    announced = raw.get("announced") if isinstance(raw, dict) else None
    return {"version": 1, "announced": dict(announced) if isinstance(announced, dict) else {}}


def _save_state(ctx: dict[str, Any], state: dict[str, Any]) -> None:
    common.save_json(_state_path(ctx), state)


def _key(kind: str, text: str) -> str:
    return kind + ":" + hashlib.sha1(text.encode("utf-8", "replace")).hexdigest()[:20]


def _announce(ctx: dict[str, Any], kind: str, message: str) -> bool:
    fn = ctx.get("queue_alert")
    if not callable(fn):
        return False
    try:
        fn(kind, message)
        return True
    except Exception:
        return False


def _trimmed(text: Any, limit: int) -> str:
    return " ".join(str(text or "").split())[:limit].strip()


def _page_base(ctx: dict[str, Any]) -> str:
    try:
        from . import current_info
        cfg = current_info._display_cfg(ctx)
        base = str(cfg.get("public_url") or "").rstrip("/")
        if base:
            return base
    except Exception:
        pass
    return str(common.section(ctx, "pueblo_radar").get("public_url") or "").rstrip("/")


def _open_page(ctx: dict[str, Any]) -> dict[str, Any]:
    base = _page_base(ctx)
    if not base:
        return {"ok": False, "error": "public_url is not configured"}
    try:
        from . import standby_clock
        res = standby_clock.show_special_page(ctx, base + "/pueblo-radar", reason="pueblo_radar")
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    if isinstance(res, dict) and res.get("ok"):
        _OPENED_AT["default"] = time.time()
    return res if isinstance(res, dict) else {"ok": False, "error": "show failed"}


def _auto_return(ctx: dict[str, Any]) -> None:
    try:
        from . import standby_clock
        rt = standby_clock.get_runtime(ctx)
        if rt.get("special_page") != "pueblo_radar" or not rt.get("visible"):
            _OPENED_AT.pop("default", None)
            return
        opened = _OPENED_AT.get("default")
        now = time.time()
        if opened is None:
            _OPENED_AT["default"] = now
            return
        if now - opened >= AUTO_RETURN_SECONDS:
            _OPENED_AT.pop("default", None)
            standby_clock.return_to_standby(ctx, reason="pueblo_radar_done")
    except Exception:
        pass


def tick(ctx: dict[str, Any]) -> dict[str, Any]:
    _auto_return(ctx)
    """Proactive pass: announce new official warnings and forecast risks once."""
    now = _now(ctx)
    if _quiet_now(ctx):
        return {"ok": True, "quiet": True, "announced": []}
    s = status(ctx)
    state = _load_state(ctx)
    announced = state["announced"]
    # prune old entries
    cutoff = now - DEDUPE_DAYS * 86400.0
    for k in list(announced.keys()):
        try:
            if float(announced[k].get("at", 0)) < cutoff:
                del announced[k]
        except Exception:
            del announced[k]
    events: list[dict[str, Any]] = []
    skipped = 0
    for alert in s.get("official_alerts") or []:
        key = _key("official", "|".join(str(alert.get(x) or "") for x in
                                         ("event", "summary", "source", "published", "date_label")))
        if key in announced:
            skipped += 1
            continue
        msg = "Official NWS warning for Pueblo: " + _trimmed(alert.get("event"), 120) + "."
        detail = _trimmed(alert.get("summary"), 220)
        if detail:
            msg += " " + detail
        events.append({"key": key, "kind": "weather_warning", "label": "official_warning",
                       "message": msg[:360], "alert": alert})
    for risk in s.get("storm_risks") or []:
        key = _key("risk", "|".join(str(risk.get(x) or "") for x in
                                     ("title", "summary", "source", "published", "date_label")))
        if key in announced:
            skipped += 1
            continue
        msg = "NWS forecast risk for Pueblo, not an official warning: "
        msg += _trimmed(risk.get("timing"), 60) + ". " + _trimmed(risk.get("summary"), 220)
        events.append({"key": key, "kind": "weather_risk", "label": "forecast_risk",
                       "message": msg[:360], "risk": risk})
    done: list[dict[str, Any]] = []
    changed = False
    for event in events:
        if not _announce(ctx, event["kind"], event["message"]):
            continue
        announced[event["key"]] = {"at": now, "kind": event["kind"], "label": event["label"]}
        changed = True
        done.append({"kind": event["kind"], "label": event["label"], "message": event["message"]})
    if changed:
        state["updated_at"] = now
        _save_state(ctx, state)
    return {"ok": True, "quiet": False, "announced": done, "suppressed_repeats": skipped}


def _fmt_num(value: Any, suffix: str = "") -> str:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return f"{round(float(value))}{suffix}"
    return "Unavailable"


def page_html(ctx: dict[str, Any]) -> str:
    s = status(ctx)
    r = s["radar"]
    cw = s.get("current_weather") or {}
    cur = cw.get("current") if isinstance(cw.get("current"), dict) else {}
    daily = cw.get("daily") if isinstance(cw.get("daily"), dict) else {}
    radar_state = (f"Updated {r.get('updated_at')}" if r.get("available") else "Radar unavailable")
    if r.get("available"):
        radar_block = (
            f"<img id='radar-img' src='/api/radar.gif?ts={html.escape(str(s.get('radar', {}).get('age_seconds') or ''))}' "
            "alt='NWS Pueblo animated radar imagery' style='width:100%;max-width:900px;border:1px solid #2d5568'>"
        )
    else:
        radar_block = "<p class='na'>NWS radar is not available right now.</p>"
    alerts = s.get("official_alerts") or []
    if alerts:
        alert_html = "<ul>" + "".join(
            f"<li><strong>{html.escape(str(a.get('event') or 'Alert'))}</strong> "
            f"<span class='meta'>{html.escape(str(a.get('source') or ''))} "
            f"{html.escape(str(a.get('date_label') or ''))}</span><br>"
            f"{html.escape(str(a.get('summary') or ''))}</li>" for a in alerts) + "</ul>"
    elif s.get("official_alerts_available"):
        alert_html = "<p>No active NWS alerts for the Pueblo area.</p>"
    else:
        alert_html = "<p class='na'>NWS alerts are not available right now.</p>"
    risks = s.get("storm_risks") or []
    risk_html = ("<ul>" + "".join(
        f"<li><strong>{html.escape(str(v.get('timing') or v.get('title') or 'Upcoming'))}</strong> "
        f"<span class='meta'>NWS forecast</span><br>{html.escape(str(v.get('summary') or ''))}</li>"
        for v in risks) + "</ul>") if risks else (
        "<p>No approaching storm risk found in the current NWS forecast text.</p>"
        if s.get("forecast_available") else "<p class='na'>NWS forecast is not available right now.</p>")
    weather_html = (
        f"<p><strong>{html.escape(str(cw.get('location') or 'Pueblo'))}</strong>: "
        f"{_fmt_num(cur.get('temperature_f'), ' °F')}, {html.escape(str(cur.get('description') or 'Unavailable'))}. "
        f"Feels like {_fmt_num(cur.get('feels_like_f'), ' °F')}. "
        f"Wind {_fmt_num(cur.get('wind_mph'), ' mph')}. Humidity {_fmt_num(cur.get('humidity_pct'), '%')}.</p>"
        f"<p class='meta'>Today high {_fmt_num(daily.get('high_f'), ' °F')}, low {_fmt_num(daily.get('low_f'), ' °F')}; "
        f"precipitation chance {_fmt_num(daily.get('precip_pct'), '%')}.</p>"
    ) if cw else "<p class='na'>Current weather is not available right now.</p>"
    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<title>Pueblo Radar and Alerts</title><style>"
        "body{margin:0;padding:18px;background:#06141c;color:#dff8ff;font:16px/1.45 system-ui,sans-serif}"
        "h1{font-size:26px;margin:0 0 8px}h2{font-size:20px;color:#ffc45c;margin:20px 0 6px}"
        "section{border-top:1px solid #1d3b49;padding-top:8px}.meta{color:#93b2c4;font-size:13px}"
        ".na{color:#ffb86b}.row{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin:8px 0}"
        "button{font:inherit;padding:10px 16px;min-height:44px;border-radius:8px;border:1px solid #3a6a82;"
        "background:#123449;color:#e8f4ff;cursor:pointer}a{color:#8fe3ff}"
        "</style></head><body>"
        "<h1>Pueblo Radar and Alerts</h1>"
        "<div class='row'><button type='button' onclick='window.location.reload()'>Refresh now</button>"
        "<a href='https://www.weather.gov/pub/' target='_blank' rel='noopener'>NWS Pueblo office</a>"
        "<span class='meta' id='updated'>" + html.escape(radar_state) + "</span></div>"
        "<section><h2>Official NWS radar</h2>" + radar_block +
        f"<p class='meta'>{html.escape(str(r.get('source') or ''))}. "
        f"Site {html.escape(str(r.get('site') or 'configured'))}. "
        f"Updated {html.escape(str(r.get('updated_at') or 'unavailable'))}"
        + (" (stale)." if r.get('stale') else ".") + "</p></section>"
        "<section><h2>Current weather</h2>" + weather_html + "</section>"
        "<section><h2>Official NWS alerts</h2><p class='meta'>Active alerts from the NWS Pueblo-area briefing.</p>"
        + alert_html + "</section>"
        "<section><h2>Approaching storm risk (NWS forecast)</h2>"
        "<p class='meta'>This is a keyword flag from real NWS forecast text, not an official warning.</p>"
        + risk_html + "</section>"
        "<p class='meta'>Data sources: NWS radar, NWS alerts/forecast and existing hub weather cache. "
        "Unavailable values are shown as unavailable; no values are invented.</p>"
        "</body></html>"
    )


def handle(method: str, path: str, body: dict[str, Any], headers: dict[str, Any],
           ctx: dict[str, Any]) -> tuple[int, str, bytes] | None:
    clean = path.split("?", 1)[0]
    qs = urllib.parse.parse_qs(path.split("?", 1)[1]) if "?" in path else {}
    if not qs and isinstance(ctx.get("query"), dict):
        qs = ctx["query"]
    if clean in (PREFIX + "/status", PREFIX) and method == "GET":
        return common.json_response(200, status(ctx))
    if clean == VOICE_PATH and method == "GET":
        if (qs.get("open") or [""])[0].lower() in ("1", "true", "yes", "on"):
            _open_page(ctx)
        return common.text_response(200, speech(ctx))
    if clean in PAGE_PATHS and method == "GET":
        return 200, "text/html; charset=utf-8", page_html(ctx).encode("utf-8")
    return None
