"""Kayock Hub - local-first household backend for Kayock Show.

LAN only. The optional Command Center homepage (homepage_url in config.json)
is the kiosk screen; this hub is the API and voice backend for clocks, timers,
reminders, lists, recipes, weather, Fleet Monitor and device status. It does
not call the chat model for these features. Timer/reminder announcements use
Home Assistant's TTS service on the Echo speaker when configured.
"""
from __future__ import annotations

import json
import os
import re
import signal
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
import personality as kayock_personality  # noqa: E402  (local module next to this folder)

STATIC_DIR = ROOT / "static"
STATE_FILE = Path(os.environ.get("KAYOCK_HUB_STATE", str(ROOT / "state.json")))
RADAR_FILE = Path(os.environ.get("KAYOCK_HUB_RADAR_CACHE", str(ROOT / "radar_cache.gif")))
CONFIG_PATH = Path(os.environ.get("KAYOCK_HUB_CONFIG", str(ROOT / "config.json")))
CONFIG = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
RECIPES = json.loads((ROOT / "recipes.json").read_text(encoding="utf-8"))
TZ = ZoneInfo(CONFIG.get("timezone", "America/Denver"))

WMO = {
    0: ("Clear", "☀"),
    1: ("Mainly clear", "🌤"),
    2: ("Partly cloudy", "⛅"),
    3: ("Overcast", "☁"),
    45: ("Fog", "🌫"),
    48: ("Freezing fog", "🌫"),
    51: ("Light drizzle", "🌦"),
    53: ("Drizzle", "🌦"),
    55: ("Heavy drizzle", "🌧"),
    56: ("Freezing drizzle", "🌧"),
    57: ("Freezing drizzle", "🌧"),
    61: ("Light rain", "🌦"),
    63: ("Rain", "🌧"),
    65: ("Heavy rain", "🌧"),
    66: ("Freezing rain", "🌧"),
    67: ("Freezing rain", "🌧"),
    71: ("Light snow", "🌨"),
    73: ("Snow", "❄"),
    75: ("Heavy snow", "❄"),
    77: ("Snow grains", "🌨"),
    80: ("Light showers", "🌦"),
    81: ("Showers", "🌧"),
    82: ("Heavy showers", "⛈"),
    85: ("Snow showers", "🌨"),
    86: ("Heavy snow showers", "❄"),
    95: ("Thunderstorm", "⛈"),
    96: ("Thunderstorm with hail", "⛈"),
    99: ("Severe thunderstorm", "⛈"),
}

_LOGS_LOCK = threading.Lock()


def log(msg: str) -> None:
    line = f"{datetime.now(TZ).isoformat(timespec='seconds')} {msg}"
    with _LOGS_LOCK:
        print(line, flush=True)


def now_ts() -> float:
    return time.time()


def iso_local(ts: float | None = None) -> str:
    return datetime.fromtimestamp(now_ts() if ts is None else ts, TZ).isoformat(timespec="seconds")


# ----------------------------------------------------------------- state
STATE_LOCK = threading.RLock()


def _default_state() -> dict:
    return {
        "version": 1,
        "timers": [],
        "reminders": [],
        "grocery": [],
        "routines": {
            r["id"]: bool(r.get("default_enabled", False))
            for r in CONFIG.get("routines", [])
        },
        "alerts": [],
        "last_alert": None,
        "updated_at": now_ts(),
    }


def load_state() -> dict:
    if not STATE_FILE.exists():
        return _default_state()
    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except Exception as exc:
        log(f"state read failed, using defaults: {type(exc).__name__}")
        return _default_state()
    base = _default_state()
    if isinstance(data, dict):
        base.update(data)
    # Always keep routine defaults for routines added since last save.
    routines = dict(base.get("routines") or {})
    for r in CONFIG.get("routines", []):
        routines.setdefault(r["id"], bool(r.get("default_enabled", False)))
    base["routines"] = routines
    for key in ("timers", "reminders", "grocery", "alerts"):
        if not isinstance(base.get(key), list):
            base[key] = []
    return base


STATE = load_state()


def save_state() -> None:
    with STATE_LOCK:
        STATE["updated_at"] = now_ts()
        payload = json.dumps(STATE, indent=2, sort_keys=False)
    tmp = STATE_FILE.with_name(".state.json.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, payload.encode("utf-8"))
    finally:
        os.close(fd)
    os.replace(tmp, STATE_FILE)
    try:
        os.chmod(STATE_FILE, 0o600)
    except OSError:
        pass


# ----------------------------------------------------------------- caches
CACHE_LOCK = threading.RLock()
CACHE: dict[str, dict] = {
    k: {"data": None, "ts": 0.0, "error": None, "attempt": 0.0}
    for k in (
        "weather", "radar", "fleet", "device", "pocket", "bryce",
        "kayock_voice", "gateway", "ha", "fleet_health",
    )
}


def cache_get(key: str):
    with CACHE_LOCK:
        return CACHE[key]["data"], CACHE[key]["ts"], CACHE[key]["error"]


def cache_set(key: str, data, error: str | None = None) -> None:
    with CACHE_LOCK:
        c = CACHE[key]
        if data is not None:
            c["data"] = data
            c["ts"] = now_ts()
            c["error"] = None
        else:
            c["error"] = error


def cache_stale(key: str, ttl: float) -> bool:
    with CACHE_LOCK:
        c = CACHE[key]
        t = now_ts()
        if c["data"] is not None and (t - c["ts"]) < ttl:
            return False
        # Do not retry a failing endpoint faster than every 3 seconds.
        if c["error"] and (t - c["attempt"]) < 3:
            return False
        c["attempt"] = t
        return True


# ----------------------------------------------------------------- HTTP helpers
def _read_token() -> str:
    path = Path(CONFIG["ha_token_file"])
    return path.read_text(encoding="utf-8").strip()


def http_bytes(url: str, timeout: float = 6.0, headers: dict | None = None,
               max_bytes: int = 6_000_000, data: bytes | None = None,
               method: str | None = None) -> bytes:
    hdrs = {"User-Agent": "KayockHub/1.0 (local household companion)"}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, headers=hdrs, data=data, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read(max_bytes + 1)
        if len(raw) > max_bytes:
            raise ValueError("response too large")
        return raw


def http_json(url: str, timeout: float = 5.0, headers: dict | None = None,
              max_bytes: int = 6_000_000) -> dict:
    raw = http_bytes(url, timeout=timeout, headers=headers, max_bytes=max_bytes)
    return json.loads(raw.decode("utf-8"))


def ha_headers() -> dict:
    return {"Authorization": "Bearer " + _read_token()}


def ha_get(path: str, timeout: float = 5.0):
    return http_json(CONFIG["ha_url"].rstrip("/") + path, timeout=timeout,
                     headers=ha_headers())


def ha_post(path: str, payload: dict, timeout: float = 10.0) -> bytes:
    return http_bytes(
        CONFIG["ha_url"].rstrip("/") + path,
        timeout=timeout,
        headers={**ha_headers(), "Content-Type": "application/json"},
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        max_bytes=1_000_000,
    )


# ----------------------------------------------------------------- data fetchers
def fetch_weather() -> dict:
    loc = CONFIG["location"]
    params = {
        "latitude": loc["latitude"],
        "longitude": loc["longitude"],
        "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m",
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        "forecast_days": "3",
        "temperature_unit": "fahrenheit",
        "wind_speed_unit": "mph",
        "timezone": CONFIG.get("timezone", "America/Denver"),
    }
    url = "https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode(params)
    d = http_json(url, timeout=8)
    cur = d.get("current") or {}
    daily = d.get("daily") or {}
    code = int(cur.get("weather_code", -1))
    desc, icon = WMO.get(code, ("Unknown", "•"))
    def first(lst):
        return lst[0] if isinstance(lst, list) and lst else None
    return {
        "location": loc.get("name", "Local"),
        "updated_at": now_ts(),
        "current": {
            "temperature_f": cur.get("temperature_2m"),
            "feels_like_f": cur.get("apparent_temperature"),
            "humidity_pct": cur.get("relative_humidity_2m"),
            "wind_mph": cur.get("wind_speed_10m"),
            "weather_code": code,
            "description": desc,
            "icon": icon,
        },
        "daily": {
            "high_f": first(daily.get("temperature_2m_max")),
            "low_f": first(daily.get("temperature_2m_min")),
            "precip_pct": first(daily.get("precipitation_probability_max")),
            "tomorrow_high_f": daily.get("temperature_2m_max", [None, None])[1] if len(daily.get("temperature_2m_max") or []) > 1 else None,
            "tomorrow_low_f": daily.get("temperature_2m_min", [None, None])[1] if len(daily.get("temperature_2m_min") or []) > 1 else None,
            "tomorrow_precip_pct": daily.get("precipitation_probability_max", [None, None])[1] if len(daily.get("precipitation_probability_max") or []) > 1 else None,
        },
    }


def fetch_radar() -> bytes:
    raw = http_bytes(CONFIG["radar_url"], timeout=15, max_bytes=8_000_000)
    if raw[:6] not in (b"GIF87a", b"GIF89a"):
        raise ValueError("radar response is not a GIF")
    try:
        RADAR_FILE.write_bytes(raw)
    except OSError:
        pass
    return raw


def fetch_fleet() -> dict:
    health = http_json(CONFIG["fleet_url"].rstrip("/") + "/healthz", timeout=5)
    metrics = http_json(CONFIG["fleet_url"].rstrip("/") + "/metrics", timeout=8, max_bytes=8_000_000)
    if not isinstance(metrics, dict):
        raise ValueError("fleet metrics not an object")
    inst = metrics.get("instance") or {}
    mem = metrics.get("memory") or {}
    cpu = metrics.get("cpu") or {}
    st = metrics.get("storage") or {}
    primary = (st.get("primary_volumes") or [])
    storage_pct = None
    for vol in primary:
        if isinstance(vol, dict) and vol.get("mountpoint") == "/":
            storage_pct = vol.get("percent")
            break
    if storage_pct is None and primary and isinstance(primary[0], dict):
        storage_pct = primary[0].get("percent")
    gpu = metrics.get("gpu") or {}
    gpu_util = (gpu.get("utilization") or {}).get("percent") if isinstance(gpu.get("utilization"), dict) else None
    gpu_temp = (gpu.get("temperature") or {}).get("celsius") if isinstance(gpu.get("temperature"), dict) else None
    machines = []
    for m in (metrics.get("fleet") or {}).get("machines") or []:
        if not isinstance(m, dict):
            continue
        summary = m.get("summary") if isinstance(m.get("summary"), dict) else {}
        machines.append({
            "id": m.get("id"),
            "name": m.get("name") or m.get("id") or "Machine",
            "online": bool(m.get("online")),
            "cpu_percent": summary.get("cpu_percent"),
            "memory_percent": summary.get("memory_percent"),
        })
    ai_servers = []
    for s in (metrics.get("ai_servers") or {}).get("servers") or []:
        if isinstance(s, dict):
            ai_servers.append({
                "name": s.get("name") or s.get("id") or "AI server",
                "status": s.get("status") or ("online" if s.get("online") else "unknown"),
                "kind": s.get("kind"),
            })
    return {
        "ok": bool(health.get("ok")),
        "version": health.get("version") or inst.get("app_version"),
        "updated_at": now_ts(),
        "host": {
            "label": inst.get("label") or inst.get("hostname") or "Local host",
            "hostname": inst.get("hostname"),
            "cpu_percent": cpu.get("percent"),
            "memory_percent": mem.get("percent"),
            "storage_percent": storage_pct,
            "gpu_status": gpu.get("status"),
            "gpu_utilization": gpu_util,
            "gpu_temp_c": gpu_temp,
        },
        "machines": machines,
        "ai_servers": ai_servers,
    }


def fetch_device() -> dict:
    all_states = ha_get("/api/states", timeout=6)
    by_id = {s.get("entity_id"): s for s in all_states if isinstance(s, dict)}
    out = {}
    for key, eid in CONFIG.get("device_entities", {}).items():
        s = by_id.get(eid)
        if not s:
            out[key] = {"entity_id": eid, "state": "unavailable", "name": eid}
            continue
        attrs = s.get("attributes") or {}
        item = {
            "entity_id": eid,
            "state": s.get("state"),
            "name": attrs.get("friendly_name") or eid,
        }
        if key in ("wake_word", "wake_word_2", "assistant", "assistant_2"):
            item["options"] = attrs.get("options") or []
        out[key] = item
    return out


def fetch_pocket() -> dict:
    d = http_json(CONFIG["pocket_health_url"], timeout=6)
    steps = d.get("steps") or {}
    rt = steps.get("roundtrip") if isinstance(steps.get("roundtrip"), dict) else {}
    worker = (steps.get("worker_stt") or {}).get("body") if isinstance(steps.get("worker_stt"), dict) else {}
    if not isinstance(worker, dict):
        worker = {}
    return {
        "ok": bool(d.get("ok")),
        "path": d.get("path"),
        "route_ms": rt.get("ms"),
        "model": worker.get("model"),
        "worker_loaded": worker.get("loaded"),
    }


def fetch_bryce() -> dict:
    d = http_json(CONFIG["bryce_models_url"], timeout=4)
    models = []
    for m in d.get("models") or d.get("data") or []:
        if isinstance(m, dict):
            name = m.get("id") or m.get("name")
            if name:
                models.append(name)
    return {"ok": bool(models), "models": models}


def fetch_kayock_voice() -> dict:
    d = http_json(CONFIG["kayock_voice_health_url"], timeout=4)
    kv = d.get("kayock_voice") if isinstance(d.get("kayock_voice"), dict) else {}
    return {
        "ok": d.get("status") == "ok",
        "engine": kv.get("engine"),
        "profiles": len(kv.get("profiles") or []),
    }


def fetch_gateway() -> dict:
    d = http_json(CONFIG["gateway_url"].rstrip("/") + "/health", timeout=3)
    return {"ok": d.get("status") == "ok", "service": d.get("service"), "version": d.get("version")}


def fetch_ha() -> dict:
    d = ha_get("/api/config", timeout=5)
    return {"ok": True, "version": d.get("version"), "location": d.get("location_name"), "time_zone": d.get("time_zone")}


def fetch_fleet_health() -> dict:
    d = http_json(CONFIG["fleet_url"].rstrip("/") + "/healthz", timeout=4)
    return {"ok": bool(d.get("ok")), "version": d.get("version"), "app": d.get("app_name")}


FETCHERS = {
    "weather": (fetch_weather, CONFIG.get("weather_cache_seconds", 600)),
    "radar": (fetch_radar, CONFIG.get("radar_cache_seconds", 120)),
    "fleet": (fetch_fleet, CONFIG.get("fleet_cache_seconds", 10)),
    "device": (fetch_device, 8),
    "pocket": (fetch_pocket, 20),
    "bryce": (fetch_bryce, 20),
    "kayock_voice": (fetch_kayock_voice, 20),
    "gateway": (fetch_gateway, 8),
    "ha": (fetch_ha, 8),
    "fleet_health": (fetch_fleet_health, 10),
}


def refresh_one(key: str) -> None:
    fn, ttl = FETCHERS[key]
    if not cache_stale(key, ttl):
        return
    try:
        data = fn()
        cache_set(key, data)
    except Exception as exc:
        err = f"{type(exc).__name__}: {exc}"
        cache_set(key, None, err)
        log(f"refresh {key} failed: {err[:180]}")


def refresh_loop() -> None:
    while True:
        for key in FETCHERS:
            refresh_one(key)
        time.sleep(3)


# ----------------------------------------------------------------- alerts / TTS
ALERT_WAKE = threading.Event()


def queue_alert(kind: str, message: str, target_id: str | None = None) -> None:
    if not message:
        return
    with STATE_LOCK:
        # Avoid duplicate queued announcements for the same target.
        for a in STATE["alerts"]:
            if target_id and a.get("kind") == kind and a.get("target_id") == target_id and a.get("message") == message:
                return
        STATE["alerts"].append({
            "id": uuid.uuid4().hex[:8],
            "kind": kind,
            "target_id": target_id,
            "message": message[:500],
            "attempts": 0,
            "next_try": 0.0,
            "created": now_ts(),
        })
        save_state()
    ALERT_WAKE.set()


def speak_on_echo(message: str) -> tuple[bool, str]:
    payload = {
        "entity_id": CONFIG.get("echo_tts_entity", "tts.kayock_voice"),
        "media_player_entity_id": CONFIG["echo_media_player"],
        "message": message,
        "cache": True,
    }
    ha_post("/api/services/tts/speak", payload, timeout=20)
    return True, ""


def alert_worker() -> None:
    while True:
        ALERT_WAKE.wait(timeout=2)
        ALERT_WAKE.clear()
        while True:
            job = None
            with STATE_LOCK:
                t = now_ts()
                if STATE["alerts"] and STATE["alerts"][0].get("next_try", 0) <= t:
                    job = dict(STATE["alerts"][0])
            if not job:
                break
            ok, err = False, ""
            try:
                ok, err = speak_on_echo(job["message"])
            except Exception as exc:
                err = f"{type(exc).__name__}: {exc}"
            with STATE_LOCK:
                if STATE["alerts"]:
                    STATE["alerts"].pop(0)
                if ok:
                    STATE["last_alert"] = {
                        "kind": job["kind"], "message": job["message"],
                        "status": "sent", "at": now_ts(), "error": None,
                    }
                else:
                    job["attempts"] = int(job.get("attempts", 0)) + 1
                    if job["attempts"] < 5:
                        job["next_try"] = now_ts() + min(60, 5 * (2 ** job["attempts"]))
                        STATE["alerts"].append(job)
                    else:
                        STATE["last_alert"] = {
                            "kind": job["kind"], "message": job["message"],
                            "status": "failed", "at": now_ts(), "error": err[:120],
                        }
                    log(f"alert send failed ({job['kind']}): {err[:160]}")
                save_state()
        time.sleep(0.5)


# ----------------------------------------------------------------- timers / reminders
def _public_timer(t: dict) -> dict:
    now = now_ts()
    rem = t.get("remaining_s", 0)
    if t.get("running") and t.get("ends_at"):
        rem = max(0.0, float(t["ends_at"]) - now)
    return {
        "id": t["id"], "name": t.get("name", "Timer"),
        "duration_s": t.get("duration_s", 0),
        "remaining_s": rem,
        "running": bool(t.get("running")),
        "ringing": bool(t.get("ringing")),
        "ends_at": t.get("ends_at"),
    }


def _public_reminder(r: dict) -> dict:
    return {
        "id": r["id"], "text": r.get("text", ""),
        "due_at": r.get("due_at"),
        "ringing": bool(r.get("ringing")),
        "overdue": bool(now_ts() >= float(r.get("due_at", 0))),
    }


def create_timer_locked(name: str, seconds: int) -> dict:
    tid = uuid.uuid4().hex[:8]
    now = now_ts()
    t = {
        "id": tid, "name": name, "duration_s": int(seconds),
        "remaining_s": float(seconds), "running": True,
        "ends_at": now + int(seconds), "ringing": False,
        "announced": False, "created": now,
    }
    STATE["timers"].append(t)
    return t


def housekeeping_tick() -> None:
    changed = False
    with STATE_LOCK:
        t = now_ts()
        for timer in STATE["timers"]:
            if timer.get("running") and timer.get("ends_at") and t >= float(timer["ends_at"]):
                timer["running"] = False
                timer["ends_at"] = None
                timer["remaining_s"] = 0.0
                timer["ringing"] = True
                changed = True
            if timer.get("ringing") and not timer.get("announced"):
                timer["announced"] = True
                changed = True
                if CONFIG.get("announce_timers", True):
                    STATE["alerts"].append({
                        "id": uuid.uuid4().hex[:8], "kind": "timer",
                        "target_id": timer["id"],
                        "message": f"Timer finished: {timer.get('name', 'Timer')}.",
                        "attempts": 0, "next_try": 0.0, "created": t,
                    })
                    ALERT_WAKE.set()
        for rem in STATE["reminders"]:
            if not rem.get("ringing") and t >= float(rem.get("due_at", 0)):
                rem["ringing"] = True
                changed = True
                if CONFIG.get("announce_reminders", True):
                    STATE["alerts"].append({
                        "id": uuid.uuid4().hex[:8], "kind": "reminder",
                        "target_id": rem["id"],
                        "message": f"Reminder: {rem.get('text', '')}.",
                        "attempts": 0, "next_try": 0.0, "created": t,
                    })
                    ALERT_WAKE.set()
        if changed:
            save_state()


def housekeeping_loop() -> None:
    while True:
        try:
            housekeeping_tick()
        except Exception as exc:
            log(f"housekeeping failed: {type(exc).__name__}: {exc}")
        time.sleep(1)


# ----------------------------------------------------------------- briefings
def _weather_speech() -> str:
    w, ts, err = cache_get("weather")
    if not isinstance(w, dict):
        return "Weather data is not available right now."
    c = w.get("current") or {}
    d = w.get("daily") or {}
    temp = c.get("temperature_f")
    if temp is None:
        return "Weather data is not available right now."
    desc = c.get("description") or "current conditions"
    parts = [f"Weather for {w.get('location', 'local')}: {round(float(temp))} degrees, {desc.lower()}."]
    if c.get("feels_like_f") is not None:
        parts.append(f"Feels like {round(float(c['feels_like_f']))} degrees.")
    if c.get("humidity_pct") is not None:
        parts.append(f"Humidity {round(float(c['humidity_pct']))} percent.")
    if c.get("wind_mph") is not None:
        parts.append(f"Wind {round(float(c['wind_mph']))} miles per hour.")
    if d.get("high_f") is not None and d.get("low_f") is not None:
        parts.append(f"Today high {round(float(d['high_f']))}, low {round(float(d['low_f']))}.")
    if d.get("precip_pct") is not None:
        parts.append(f"Precipitation chance {round(float(d['precip_pct']))} percent.")
    return " ".join(parts)


def _fleet_speech() -> str:
    f, ts, err = cache_get("fleet")
    if not isinstance(f, dict):
        return "Fleet Monitor is not available right now."
    h = f.get("host") or {}
    parts = [f"Lab health: Fleet Monitor {h.get('label', 'Local host')} is {'online' if f.get('ok') else 'degraded'}."]
    if h.get("cpu_percent") is not None:
        parts.append(f"CPU {round(float(h['cpu_percent']))} percent.")
    if h.get("memory_percent") is not None:
        parts.append(f"Memory {round(float(h['memory_percent']))} percent.")
    if h.get("storage_percent") is not None:
        parts.append(f"Root disk {round(float(h['storage_percent']))} percent used.")
    if h.get("gpu_temp_c") is not None:
        parts.append(f"GPU {round(float(h['gpu_temp_c']))} degrees.")
    machines = f.get("machines") or []
    if machines:
        online = [m["name"] for m in machines if m.get("online")]
        offline = [m["name"] for m in machines if not m.get("online")]
        if online:
            parts.append("Fleet online: " + ", ".join(online) + ".")
        if offline:
            parts.append("Fleet offline: " + ", ".join(offline) + ".")
    return " ".join(parts)


def _device_speech() -> str:
    d, ts, err = cache_get("device")
    if not isinstance(d, dict):
        return "Kayock Show status is not available right now."
    sat = (d.get("satellite") or {}).get("state", "unknown")
    w1 = (d.get("wake_word") or {}).get("state", "unknown")
    w2 = (d.get("wake_word_2") or {}).get("state", "no_wake_word")
    mute = (d.get("mute") or {}).get("state", "unknown")
    dnd = (d.get("do_not_disturb") or {}).get("state", "unknown")
    return (
        f"Kayock Show is {sat}. Wake words {w1} and {w2}. "
        f"Microphone mute is {mute}. Do Not Disturb is {dnd}."
    )


def _routine(id_: str) -> dict | None:
    for r in CONFIG.get("routines", []):
        if r.get("id") == id_:
            return r
    return None


def routine_enabled(id_: str) -> bool:
    with STATE_LOCK:
        return bool((STATE.get("routines") or {}).get(id_, False))


def build_routine_text(id_: str) -> tuple[bool, str]:
    routine = _routine(id_)
    if not routine:
        return False, "I do not know that routine."
    title = routine.get("title", id_)
    if not routine_enabled(id_):
        return False, f"{title} is opt-in and is not enabled. Enable it in the Command Center first."
    now = datetime.now(TZ)
    if id_ == "good_morning":
        with STATE_LOCK:
            next_reminders = [
                r for r in STATE["reminders"]
                if not r.get("ringing") and float(r.get("due_at", 0)) > now_ts()
            ]
            groceries = [g for g in STATE["grocery"] if not g.get("done")]
            timers = [t for t in STATE["timers"] if t.get("running")]
        text = f"Good morning. It is {now.strftime('%-I:%M %p')} on {now.strftime('%A, %B %-d')}. "
        text += _weather_speech() + " "
        if next_reminders:
            text += f"You have {len(next_reminders)} upcoming reminder{'s' if len(next_reminders) != 1 else ''}. "
        else:
            text += "No upcoming reminders. "
        if groceries:
            text += f"Grocery list has {len(groceries)} item{'s' if len(groceries) != 1 else ''}. "
        if timers:
            text += f"{len(timers)} timer{'s' if len(timers) != 1 else ''} running. "
        text += _device_speech()
        return True, text
    if id_ == "dinner_time":
        timer_cfg = routine.get("timer") or {"name": "Dinner", "seconds": 900}
        with STATE_LOCK:
            t = create_timer_locked(timer_cfg.get("name", "Dinner"), int(timer_cfg.get("seconds", 900)))
            save_state()
        mins = max(1, round(int(t.get("duration_s", 900)) / 60))
        text = f"Dinner time! I started a {mins} minute timer named {t.get('name', 'Dinner')}. "
        text += _weather_speech() + " "
        text += _device_speech()
        return True, text
    if id_ == "bedtime":
        w, ts, err = cache_get("weather")
        text = f"Bedtime routine. It is {now.strftime('%-I:%M %p')} on {now.strftime('%A, %B %-d')}. "
        if isinstance(w, dict):
            d = w.get("daily") or {}
            if d.get("tomorrow_high_f") is not None and d.get("tomorrow_low_f") is not None:
                text += (
                    f"Tomorrow's forecast: high {round(float(d['tomorrow_high_f']))}, "
                    f"low {round(float(d['tomorrow_low_f']))}"
                )
                if d.get("tomorrow_precip_pct") is not None:
                    text += f", precipitation chance {round(float(d['tomorrow_precip_pct']))} percent"
                text += ". "
        with STATE_LOCK:
            upcoming = [r for r in STATE["reminders"] if float(r.get("due_at", 0)) > now_ts()]
            timers = [t for t in STATE["timers"] if t.get("running")]
        if upcoming:
            text += f"You have {len(upcoming)} upcoming reminder{'s' if len(upcoming) != 1 else ''}. "
        else:
            text += "No upcoming reminders. "
        if timers:
            text += f"{len(timers)} timer{'s' if len(timers) != 1 else ''} still running. "
        text += "Good night."
        return True, text
    return False, "I do not know that routine."


def run_routine(id_: str, source: str = "dashboard") -> tuple[bool, str]:
    ok, text = build_routine_text(id_)
    if ok and source != "voice":
        queue_alert("routine", text)
    return ok, text


# ----------------------------------------------------------------- personality voice helpers
def _fmt_duration(seconds: float) -> str:
    s = max(0, int(round(seconds)))
    if s < 60:
        return f"{s} second{'s' if s != 1 else ''}"
    m, s = divmod(s, 60)
    if m < 60:
        return f"{m} minute{'s' if m != 1 else ''}"
    h, m = divmod(m, 60)
    return f"{h} hour{'s' if h != 1 else ''}" + (f" {m} minute{'s' if m != 1 else ''}" if m else "")


def timers_speech() -> str:
    with STATE_LOCK:
        timers = [_public_timer(t) for t in STATE["timers"]]
    if not timers:
        return "No timers are running."
    parts = []
    for t in timers[:6]:
        name = t.get("name") or "Timer"
        if t.get("ringing"):
            parts.append(f"The {name} timer is ringing.")
        elif t.get("running"):
            parts.append(f"{name} has {_fmt_duration(t.get('remaining_s', 0))} left.")
        else:
            parts.append(f"{name} is paused with {_fmt_duration(t.get('remaining_s', 0))} left.")
    if len(timers) > 6:
        parts.append(f"And {len(timers) - 6} more timers.")
    return " ".join(parts)


def reminders_speech() -> str:
    with STATE_LOCK:
        reminders = [_public_reminder(r) for r in STATE["reminders"]]
    if not reminders:
        return "No reminders are scheduled."
    reminders.sort(key=lambda r: float(r.get("due_at") or 0))
    parts = []
    ringing = [r for r in reminders if r.get("ringing")]
    for r in ringing:
        parts.append(f"Reminder: {r.get('text', '')}.")
    upcoming = [r for r in reminders if not r.get("ringing")]
    for r in upcoming[:3]:
        due = datetime.fromtimestamp(float(r.get("due_at") or 0), TZ)
        when = due.strftime("%-I:%M %p")
        if due.date() != datetime.now(TZ).date():
            when = due.strftime("%A %-I:%M %p")
        parts.append(f"{r.get('text', 'Reminder')} at {when}.")
    if len(upcoming) > 3:
        parts.append(f"And {len(upcoming) - 3} more reminders.")
    return " ".join(parts)


def grocery_speech() -> str:
    with STATE_LOCK:
        items = [g.get("text", "") for g in STATE["grocery"] if not g.get("done")]
    items = [i for i in items if i]
    if not items:
        return "The grocery list is empty."
    shown = items[:8]
    more = len(items) - len(shown)
    if len(shown) == 1:
        body = shown[0]
    else:
        body = ", ".join(shown[:-1]) + " and " + shown[-1]
    if more:
        body += f", and {more} more"
    return "On the grocery list: " + body + "."


# ----------------------------------------------------------------- status
def _public_state() -> dict:
    with STATE_LOCK:
        timers = [_public_timer(t) for t in STATE["timers"]]
        reminders = [_public_reminder(r) for r in STATE["reminders"]]
        grocery = [dict(g) for g in STATE["grocery"]]
        routines_enabled = dict(STATE["routines"])
        pending_alerts = len(STATE["alerts"])
        last_alert = dict(STATE["last_alert"]) if STATE.get("last_alert") else None
    routines = []
    for r in CONFIG.get("routines", []):
        routines.append({
            "id": r["id"], "title": r.get("title", r["id"]),
            "description": r.get("description", ""),
            "enabled": bool(routines_enabled.get(r["id"], False)),
            "phrases": r.get("phrases", []),
        })
    return {
        "timers": timers,
        "reminders": reminders,
        "grocery": grocery,
        "routines": routines,
        "pending_alerts": pending_alerts,
        "last_alert": last_alert,
    }


def make_status() -> dict:
    now = now_ts()
    local = datetime.fromtimestamp(now, TZ)
    states = _public_state()
    def c(key):
        data, ts, err = cache_get(key)
        return data, ts, err
    weather, weather_ts, weather_err = c("weather")
    radar, radar_ts, radar_err = c("radar")
    fleet, fleet_ts, fleet_err = c("fleet")
    device, device_ts, device_err = c("device")
    services = {}
    for key in ("gateway", "ha", "pocket", "bryce", "kayock_voice", "fleet_health"):
        data, ts, err = c(key)
        services[key] = {"ok": bool(data.get("ok")) if isinstance(data, dict) else False,
                         "checked_at": ts or None, "error": err}
    pocket, _, _ = c("pocket")
    bryce, _, _ = c("bryce")
    voice, _, _ = c("kayock_voice")
    return {
        "ok": True,
        "service": "kayock-hub",
        "time": local.isoformat(timespec="seconds"),
        "epoch": now,
        "timezone": CONFIG.get("timezone"),
        "clock": {
            "time": local.strftime("%-I:%M:%S %p"),
            "time_short": local.strftime("%-I:%M %p"),
            "date": local.strftime("%A, %B %-d, %Y"),
        },
        "services": services,
        "weather": {"data": weather, "updated_at": weather_ts or None,
                    "error": weather_err, "stale": bool(weather and (now - weather_ts) > CONFIG.get("weather_cache_seconds", 600) * 2)},
        "radar": {"available": bool(radar), "updated_at": radar_ts or None, "error": radar_err},
        "pocket": {"data": pocket, "checked_at": (c("pocket")[1] or None)},
        "bryce": {"data": bryce, "checked_at": (c("bryce")[1] or None)},
        "kayock_voice": {"data": voice, "checked_at": (c("kayock_voice")[1] or None)},
        "fleet": {"data": fleet, "updated_at": fleet_ts or None, "error": fleet_err},
        "device": {"data": device, "updated_at": device_ts or None, "error": device_err},
        "family_messages": CONFIG.get("family_messages", {}),
        "personality": kayock_personality.public_view(),
        **states,
    }


def make_lab_text() -> str:
    parts = [_fleet_speech()]
    pocket, _, _ = cache_get("pocket")
    bryce, _, _ = cache_get("bryce")
    voice, _, _ = cache_get("kayock_voice")
    up = []
    if isinstance(pocket, dict) and pocket.get("ok"):
        up.append("STT service")
    if isinstance(bryce, dict) and bryce.get("ok"):
        up.append("Chat service")
    if isinstance(voice, dict) and voice.get("ok"):
        up.append("Kayock Voice")
    if up:
        parts.append("Voice services online: " + ", ".join(up) + ".")
    else:
        parts.append("Voice services are not reporting online right now.")
    return " ".join(parts)


# ----------------------------------------------------------------- HTTP server
class Handler(BaseHTTPRequestHandler):
    server_version = "KayockHub/1.0"

    def log_message(self, fmt, *args):
        return

    def _json(self, code: int, obj) -> None:
        raw = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _text(self, code: int, text: str, ctype: str = "text/plain; charset=utf-8") -> None:
        raw = text.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _bytes(self, code: int, raw: bytes, ctype: str, cache: str = "no-store") -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", cache)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _body(self) -> dict:
        try:
            n = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            n = 0
        if n <= 0 or n > 65536:
            return {}
        raw = self.rfile.read(n)
        try:
            data = json.loads(raw.decode("utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        if path == "/healthz":
            return self._json(200, {"ok": True, "service": "kayock-hub", "version": "1.0"})
        if path == "/api/status":
            return self._json(200, make_status())
        if path == "/api/recipes":
            return self._json(200, RECIPES)
        if path == "/api/radar.gif":
            data, ts, err = cache_get("radar")
            if isinstance(data, (bytes, bytearray)):
                return self._bytes(200, bytes(data), "image/gif", "no-store")
            if RADAR_FILE.exists():
                try:
                    return self._bytes(200, RADAR_FILE.read_bytes(), "image/gif", "no-store")
                except OSError:
                    pass
            return self._json(404, {"ok": False, "error": "radar unavailable"})
        if path == "/api/voice/lab":
            return self._text(200, make_lab_text())
        if path == "/api/voice/weather":
            return self._text(200, _weather_speech())
        if path == "/api/voice/device":
            return self._text(200, _device_speech())
        if path == "/api/voice/greeting":
            return self._text(200, kayock_personality.greeting_text())
        if path == "/api/voice/timers":
            return self._text(200, timers_speech())
        if path == "/api/voice/reminders":
            return self._text(200, reminders_speech())
        if path == "/api/voice/grocery":
            return self._text(200, grocery_speech())
        if path == "/api/voice/personality_status":
            return self._text(200, kayock_personality.status_text())
        if path == "/api/personality":
            return self._json(200, {"ok": True, **kayock_personality.public_view()})
        if path.startswith("/api/voice/announce/"):
            mid = path.rsplit("/", 1)[-1]
            msg = CONFIG.get("family_messages", {}).get(mid)
            if not msg:
                return self._text(404, "I do not know that announcement.")
            return self._text(200, msg["text"])
        if path.startswith("/api/voice/routine/"):
            rid = path.rsplit("/", 1)[-1]
            ok, text = run_routine(rid, source="voice")
            # Voice responses (including opt-in refusal text) are always a normal
            # 200 answer so Home Assistant's TTS pipeline speaks the explanation.
            return self._text(200, text)
        # No duplicate homepage here. The shared Kayock Command Center is the
        # kiosk destination; this hub is an API/voice backend only.
        if path == "/":
            self.send_response(302)
            self.send_header("Location", str(CONFIG.get("homepage_url") or "http://127.0.0.1:3002/"))
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        return self._json(404, {"ok": False, "error": "not found"})

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        body = self._body()
        try:
            # Local voice control endpoints (plain-text replies for HA TTS).
            m = re.fullmatch(r"/api/voice/profile/(default|cooking|desk|bedtime|conversation)", path)
            if m:
                _, text = kayock_personality.set_profile(m.group(1))
                return self._text(200, text)
            m = re.fullmatch(r"/api/voice/personality_power/(on|off)", path)
            if m:
                _, text = kayock_personality.set_powered(m.group(1) == "on")
                return self._text(200, text)
            m = re.fullmatch(r"/api/voice/quiet_hours/(on|off)", path)
            if m:
                _, text = kayock_personality.set_quiet_hours(enabled=(m.group(1) == "on"))
                return self._text(200, text)
            m = re.fullmatch(r"/api/voice/intensity/(low|medium|high|\d{1,3})", path)
            if m:
                _, text = kayock_personality.set_intensity(m.group(1))
                return self._text(200, text)
            # Local JSON API for dashboards and scripts.
            if path == "/api/personality/profile":
                profile = str(body.get("profile") or "").strip().lower()
                if profile not in kayock_personality.PROFILES:
                    return self._json(400, {"ok": False, "error": "profile must be default, cooking, desk, bedtime or conversation"})
                enable = not (body.get("enabled") is False or body.get("action") == "disable")
                st, text = kayock_personality.set_profile(profile, enabled=enable)
                return self._json(200, {"ok": True, "text": text, **kayock_personality.public_view(st)})
            if path == "/api/personality/intensity":
                if "value" not in body:
                    return self._json(400, {"ok": False, "error": "value is required"})
                st, text = kayock_personality.set_intensity(body.get("value"))
                if "Intensity must be" in text or "intensity must be" in text:
                    return self._json(400, {"ok": False, "error": text})
                return self._json(200, {"ok": True, "text": text, **kayock_personality.public_view(st)})
            if path == "/api/personality/quiet_hours":
                st, text = kayock_personality.set_quiet_hours(
                    enabled=body.get("enabled") if "enabled" in body else None,
                    start=body.get("start"), end=body.get("end"),
                )
                if text.startswith("Quiet hours start") or text.startswith("Quiet hours end"):
                    return self._json(400, {"ok": False, "error": text})
                return self._json(200, {"ok": True, "text": text, **kayock_personality.public_view(st)})
            if path == "/api/personality/power":
                st, text = kayock_personality.set_powered(bool(body.get("enabled", True)))
                return self._json(200, {"ok": True, "text": text, **kayock_personality.public_view(st)})
            if path == "/api/timers":
                name = str(body.get("name") or "Timer").strip()[:60] or "Timer"
                try:
                    seconds = int(float(body.get("seconds", 0)))
                except (TypeError, ValueError):
                    seconds = 0
                if seconds < 1 or seconds > 604800:
                    return self._json(400, {"ok": False, "error": "seconds must be 1 to 604800"})
                with STATE_LOCK:
                    t = create_timer_locked(name, seconds)
                    save_state()
                    pub = _public_timer(t)
                return self._json(200, {"ok": True, "timer": pub})
            m = re.fullmatch(r"/api/timers/([A-Za-z0-9]+)/(pause|resume|stop|cancel)", path)
            if m:
                tid, action = m.group(1), m.group(2)
                found = False
                with STATE_LOCK:
                    for t in list(STATE["timers"]):
                        if t.get("id") != tid:
                            continue
                        found = True
                        if action == "pause" and t.get("running"):
                            t["remaining_s"] = max(0.0, float(t.get("ends_at", now_ts())) - now_ts())
                            t["running"] = False
                            t["ends_at"] = None
                        elif action == "resume" and not t.get("running") and not t.get("ringing"):
                            t["running"] = True
                            t["ends_at"] = now_ts() + max(0.1, float(t.get("remaining_s", 0)))
                        elif action in ("stop", "cancel"):
                            STATE["timers"].remove(t)
                    if found:
                        save_state()
                return self._json(200 if found else 404, {"ok": found})
            if path == "/api/timers/stop_ringing":
                with STATE_LOCK:
                    STATE["timers"] = [t for t in STATE["timers"] if not t.get("ringing")]
                    save_state()
                return self._json(200, {"ok": True})
            if path == "/api/reminders":
                text = str(body.get("text") or "").strip()[:200]
                if not text:
                    return self._json(400, {"ok": False, "error": "text is required"})
                due = None
                if body.get("due_at"):
                    try:
                        raw = str(body["due_at"])
                        if raw.endswith("Z"):
                            raw = raw[:-1] + "+00:00"
                        due = datetime.fromisoformat(raw).timestamp()
                    except Exception:
                        due = None
                elif body.get("delay_seconds") is not None:
                    try:
                        due = now_ts() + max(1.0, float(body["delay_seconds"]))
                    except (TypeError, ValueError):
                        due = None
                if due is None or due < now_ts() - 5:
                    return self._json(400, {"ok": False, "error": "due time must be in the future"})
                rid = uuid.uuid4().hex[:8]
                with STATE_LOCK:
                    rem = {"id": rid, "text": text, "due_at": due,
                           "created": now_ts(), "ringing": False}
                    STATE["reminders"].append(rem)
                    save_state()
                    pub = _public_reminder(rem)
                return self._json(200, {"ok": True, "reminder": pub})
            m = re.fullmatch(r"/api/reminders/([A-Za-z0-9]+)/(complete|delete)", path)
            if m:
                rid = m.group(1)
                with STATE_LOCK:
                    before = len(STATE["reminders"])
                    STATE["reminders"] = [r for r in STATE["reminders"] if r.get("id") != rid]
                    changed = len(STATE["reminders"]) != before
                    if changed:
                        save_state()
                return self._json(200 if changed else 404, {"ok": changed})
            if path == "/api/grocery":
                text = str(body.get("text") or "").strip()[:120]
                if not text:
                    return self._json(400, {"ok": False, "error": "text is required"})
                with STATE_LOCK:
                    item = {"id": uuid.uuid4().hex[:8], "text": text,
                            "done": False, "created": now_ts()}
                    STATE["grocery"].append(item)
                    save_state()
                return self._json(200, {"ok": True, "item": item})
            m = re.fullmatch(r"/api/grocery/([A-Za-z0-9]+)/(toggle|delete)", path)
            if m:
                gid, action = m.group(1), m.group(2)
                found = False
                with STATE_LOCK:
                    for g in list(STATE["grocery"]):
                        if g.get("id") != gid:
                            continue
                        found = True
                        if action == "toggle":
                            g["done"] = not bool(g.get("done"))
                        else:
                            STATE["grocery"].remove(g)
                    if found:
                        save_state()
                return self._json(200 if found else 404, {"ok": found})
            if path == "/api/grocery/clear":
                with STATE_LOCK:
                    STATE["grocery"] = []
                    save_state()
                return self._json(200, {"ok": True})
            m = re.fullmatch(r"/api/routines/(good_morning|dinner_time|bedtime)", path)
            if m:
                rid = m.group(1)
                enabled = bool(body.get("enabled"))
                with STATE_LOCK:
                    STATE["routines"][rid] = enabled
                    save_state()
                return self._json(200, {"ok": True, "id": rid, "enabled": enabled})
            m = re.fullmatch(r"/api/routines/run/(good_morning|dinner_time|bedtime)", path)
            if m:
                rid = m.group(1)
                source = "voice" if body.get("source") == "voice" else "dashboard"
                ok, text = run_routine(rid, source=source)
                return self._json(200 if ok else 403, {"ok": ok, "text": text})
            m = re.fullmatch(r"/api/announce/([A-Za-z0-9_]+)", path)
            if m:
                msg = CONFIG.get("family_messages", {}).get(m.group(1))
                if not msg:
                    return self._json(404, {"ok": False, "error": "unknown announcement"})
                queue_alert("announcement", msg["text"])
                return self._json(200, {"ok": True, "text": msg["text"]})
            return self._json(404, {"ok": False, "error": "not found"})
        except Exception as exc:
            log(f"POST {path} failed: {type(exc).__name__}: {exc}")
            return self._json(500, {"ok": False, "error": "internal error"})


def main() -> int:
    host = CONFIG.get("bind_host", "127.0.0.1")
    port = int(CONFIG.get("bind_port", 8098))
    # Refresh caches once before serving so the first screen has data.
    for key in FETCHERS:
        refresh_one(key)
    threading.Thread(target=alert_worker, name="alerts", daemon=True).start()
    threading.Thread(target=housekeeping_loop, name="housekeeping", daemon=True).start()
    threading.Thread(target=refresh_loop, name="refresh", daemon=True).start()
    server = ThreadingHTTPServer((host, port), Handler)
    server.daemon_threads = True
    log(f"Kayock Hub on http://{host}:{port} (LAN only)")
    def stop(signum, frame):
        threading.Thread(target=server.shutdown, daemon=True).start()
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    try:
        server.serve_forever(poll_interval=0.5)
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
