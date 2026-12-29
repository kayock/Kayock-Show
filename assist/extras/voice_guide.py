"""Categorized local voice command guide, built from actual routed triggers.

Spoken answers stay short: one or two useful examples per category. The HTML
page keeps the complete searchable reference. Wake words are limited to the
currently enabled choices (Echo and Alexa by default).
"""
from __future__ import annotations

import html
import os
import re
import time
import urllib.parse
from pathlib import Path
from typing import Any

from . import common

FEATURE = "voice_guide"
PREFIX = "/api/voice/guide"
DEFAULT_WAKE_WORDS = ("Echo", "Alexa")
GUIDE_AUTO_RETURN_SECONDS = 60.0
_OPENED_AT: dict[str, float] = {}

CATEGORIES = [
    ("settings", "Settings", ["kayock_voice_show_settings"]),
    ("brightness", "Brightness", []),
    ("weather_radar", "Weather and radar", ["kayock_local_weather", "kayock_local_sky_radar", "kayock_voice_current_info"]),
    ("radio", "Radio", ["kayock_voice_radio"]),
    ("scanners", "Scanners", ["kayock_voice_scanner"]),
    ("calls", "Phone calls", []),
    ("stories", "Stories", ["kayock_voice_story_"]),
    ("audiobooks", "Audiobooks", ["kayock_voice_audiobook_", "kayock_local_audiobook_bookmark"]),
    ("clock", "Clock and routines", ["kayock_local_time", "kayock_routine_"]),
    ("nightlight", "Nightlight", []),
    ("camera", "Camera", ["kayock_voice_what_is_this", "kayock_voice_read_label", "kayock_voice_what_am_i_holding", "kayock_voice_look_at_recipe"]),
    ("timers", "Timers and alarms", ["kayock_voice_timers", "kayock_local_alarms"]),
    ("household", "Household and personality", ["kayock_voice_reminders", "kayock_voice_grocery", "kayock_voice_kitchen",
        "kayock_voice_family_announcements", "kayock_voice_echo_light_ring", "kayock_voice_personality_",
        "kayock_voice_quiet_", "kayock_voice_eye_color", "kayock_voice_send_to_screen", "kayock_voice_read_aloud",
        "kayock_voice_summarize_article", "kayock_voice_tell_me_more", "kayock_voice_show_pictures",
        "kayock_local_device_status", "kayock_local_lab_health"]),
    ("help", "Stop and help", ["kayock_voice_stop", "kayock_voice_guide"]),
]

EXAMPLES: dict[str, list[str]] = {
    "settings": ["open settings"],
    "weather_radar": ["what is the weather", "show weather radar", "show sky radar"],
    "radio": ["play the radio", "open radio"],
    "scanners": ["play the local scanner"],
    "stories": ["tell me a story"],
    "audiobooks": ["where did i leave my audiobook", "play the audiobook {title}"],
    "clock": ["what time is it"],
    "camera": ["what is this"],
    "timers": ["what timers are running"],
    "household": ["device status", "announce dinner is ready"],
    "help": ["stop", "what can i say"],
}

TOPIC_ALIASES: dict[str, str] = {
    "setting": "settings", "settings": "settings", "menu": "settings", "show settings": "settings",
    "brightness": "brightness", "display": "brightness", "brightness control": "brightness",
    "weather": "weather_radar", "radar": "weather_radar", "storm": "weather_radar", "storms": "weather_radar",
    "alert": "weather_radar", "alerts": "weather_radar", "forecast": "weather_radar",
    "weather radar": "weather_radar", "sky radar": "weather_radar", "weather and radar": "weather_radar",
    "radio": "radio", "music": "radio", "station": "radio", "stations": "radio",
    "scanner": "scanners", "scanners": "scanners", "police scanner": "scanners",
    "call": "calls", "calls": "calls", "phone": "calls", "phone call": "calls", "phone calls": "calls",
    "bluetooth": "calls", "bluetooth calling": "calls",
    "story": "stories", "stories": "stories",
    "book": "audiobooks", "books": "audiobooks", "audiobook": "audiobooks", "audiobooks": "audiobooks",
    "audio book": "audiobooks", "audio books": "audiobooks",
    "clock": "clock", "time": "clock", "routine": "clock", "routines": "clock",
    "nightlight": "nightlight", "night light": "nightlight",
    "camera": "camera", "vision": "camera", "camera look": "camera",
    "timer": "timers", "timers": "timers", "alarm": "timers", "alarms": "timers",
    "timers and alarms": "timers",
    "household": "household", "home": "household", "personality": "household", "reminders": "household",
    "grocery": "household", "kitchen": "household", "household and personality": "household",
    "stop": "help", "help": "help", "stop and help": "help",
}


def _automations_path(ctx: dict[str, Any]) -> Path:
    override = os.environ.get("KAYOCK_AUTOMATIONS_PATH") or (ctx.get("config") or {}).get("automations_path")
    if override:
        return Path(str(override))
    return Path(__file__).resolve().parent.parent / "ha-config" / "automations.yaml"


def parse_automations(path: Path) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    current: dict[str, Any] | None = None
    in_commands = False
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return out
    for line in lines:
        m = re.match(r"^- id:\s*(\S+)\s*$", line)
        if m:
            current = {"id": m.group(1), "alias": "", "commands": []}
            out[current["id"]] = current
            in_commands = False
            continue
        if current is None:
            continue
        m = re.match(r"^\s+alias:\s*\"?(.*?)\"?\s*$", line)
        if m and not current["alias"]:
            current["alias"] = m.group(1).strip()
            continue
        if re.match(r"^\s+command:\s*$", line):
            in_commands = True
            continue
        if in_commands:
            m = re.match(r"^\s{6,}- \"(.*)\"\s*$", line)
            if m:
                phrase = m.group(1).strip().lower()
                # Keep Echo/Alexa; drop obsolete Computer wake-word examples.
                if phrase and "computer" not in phrase and phrase not in current["commands"]:
                    current["commands"].append(phrase)
                continue
            if line.strip() and not line.lstrip().startswith("#"):
                in_commands = False
    return out


def _match(auto_id: str, patterns: list[str]) -> bool:
    return any(auto_id == p or (p.endswith("_") and auto_id.startswith(p)) for p in patterns)


def active_wake_words(ctx: dict[str, Any] | None = None) -> list[str]:
    ctx = ctx or {}
    cfg = common.section(ctx, "voice_guide")
    raw = cfg.get("wake_words") if isinstance(cfg.get("wake_words"), list) else None
    words: list[str] = []
    for item in raw or DEFAULT_WAKE_WORDS:
        word = str(item).strip().capitalize()
        if word in ("Echo", "Alexa") and word not in words:
            words.append(word)
    return words or list(DEFAULT_WAKE_WORDS)


def guide_data(ctx: dict[str, Any] | None = None) -> dict[str, Any]:
    ctx = ctx or {}
    automations = parse_automations(_automations_path(ctx))
    cats = []
    for key, title, patterns in CATEGORIES:
        commands: list[str] = []
        for auto_id, info in automations.items():
            if _match(auto_id, patterns):
                for phrase in info.get("commands", []):
                    if phrase not in commands:
                        commands.append(phrase)
        picks = [p for p in EXAMPLES.get(key, []) if p in commands]
        for phrase in commands:
            if len(picks) >= 2:
                break
            if phrase not in picks:
                picks.append(phrase)
        cats.append({
            "id": key,
            "title": title,
            "available": bool(commands),
            "commands": commands,
            "examples": picks[:2] if commands else [],
            "note": None if commands else "Not available in this release.",
        })
    return {"ok": True, "feature": FEATURE, "local_only": True,
            "source": "assist/ha-config/automations.yaml",
            "wake_words": active_wake_words(ctx), "categories": cats}


def _topic_key(topic: Any) -> str:
    text = re.sub(r"[^a-z0-9 ]+", " ", str(topic or "").lower())
    text = " ".join(text.split())
    if not text:
        return ""
    if text in TOPIC_ALIASES:
        return TOPIC_ALIASES[text]
    for key, value in TOPIC_ALIASES.items():
        if key in text:
            return value
    return ""


def _humanize(phrase: str) -> str:
    return phrase.replace("{title}", "plus the title").replace("{topic}", "plus a topic")


def guide_text(ctx: dict[str, Any] | None = None, topic: Any = None) -> str:
    data = guide_data(ctx)
    key = _topic_key(topic)
    if str(topic or "").strip():
        cat = next((c for c in data["categories"] if c["id"] == key), None)
        if cat is None:
            return ("I do not have a guide section for that. Try settings, weather, "
                    "audiobooks, stories, timers, camera, household, or stop. "
                    "The full searchable list is on the Show.")
        if not cat["available"]:
            return f"{cat['title']} is not available in this release. The full list is on the Show."
        examples = " or ".join('"' + _humanize(p) + '"' for p in cat["examples"][:2])
        return f"{cat['title']}: try {examples}. The full searchable list is on the Show."
    wakes = data["wake_words"]
    wake_phrase = " or ".join(wakes[:2])
    parts = [f"Say {wake_phrase}, then try:"]
    missing: list[str] = []
    for cat in data["categories"]:
        if not cat["available"]:
            missing.append(cat["title"])
            continue
        examples = " or ".join('"' + _humanize(p) + '"' for p in cat["examples"][:2])
        parts.append(f"{cat['title']}: {examples}.")
    if missing:
        parts.append("Not available yet: " + ", ".join(missing) + ".")
    parts.append("The full searchable list is open on the Show. Say stop to close it.")
    return " ".join(parts)


def guide_html(ctx: dict[str, Any] | None = None) -> str:
    data = guide_data(ctx)
    blocks = []
    for cat in data["categories"]:
        items = "".join(f"<li data-command='{html.escape(p, quote=True)}'>{html.escape(p)}</li>" for p in cat["commands"])
        body = f"<ul>{items}</ul>" if cat["available"] else f"<p class='na'>{html.escape(cat['note'])}</p>"
        blocks.append(f"<section id='topic-{html.escape(cat['id'])}' data-topic='{html.escape(cat['id'])}'>"
                      f"<h2>{html.escape(cat['title'])}</h2>{body}</section>")
    wakes = ", ".join(data["wake_words"])
    return ("<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no'>"
            "<title>Kayock Show voice commands</title>"
            "<style>body{margin:0;padding:18px 22px 40px;background:#06141c;color:#dff8ff;font:15px/1.4 system-ui,sans-serif}"
            "h1{font-size:27px;margin:0 0 4px}h2{font-size:18px;color:#ffc45c;margin:16px 0 6px}"
            "p{margin:4px 0 10px}.wake{color:#9db0c3}.search{position:sticky;top:0;z-index:2;background:#06141c;padding:8px 0 10px}"
            "#search{width:100%;box-sizing:border-box;font:inherit;padding:10px 12px;border-radius:8px;border:2px solid #ffb347;background:#0a2030;color:#eaffff}"
            "section{border-top:1px solid #1d3b49;padding-top:2px}ul{columns:2;margin:0;padding-left:20px}"
            "li{break-inside:avoid;margin:2px 0}.na{color:#9db0c3;margin:4px 0}"
            "@media (max-width:700px){ul{columns:1}}"
            ".close{color:#9db0c3;font-size:12px;margin-top:12px}</style></head><body>"
            "<h1>What can I say?</h1>"
            f"<p class='wake'>Wake words currently enabled: {html.escape(wakes)}. Say stop or press STOP to close.</p>"
            "<div class='search'><input id='search' type='search' placeholder='Search commands...' aria-label='Search commands'></div>"
            + "".join(blocks)
            + "<p class='close'>Complete reference for commands routed by this Kayock Show build.</p>"
            "<script>(function(){var q=document.getElementById('search');function apply(){var term=(q.value||'').toLowerCase().trim();"
            "document.querySelectorAll('section').forEach(function(sec){var any=false;"
            "var h=sec.querySelector('h2');var hhit=h&&h.textContent.toLowerCase().indexOf(term)!==-1;"
            "sec.querySelectorAll('li').forEach(function(li){var ok=!term||hhit||li.textContent.toLowerCase().indexOf(term)!==-1;li.hidden=!ok;if(ok)any=true;});"
            "sec.hidden=!!term&&!any&&!hhit;});}"
            "q.addEventListener('input',apply);var p=new URLSearchParams(location.search);var t=(p.get('topic')||'').toLowerCase().trim();"
            "if(t){q.value=t;apply();}})();</script></body></html>")


def _page_base(ctx: dict[str, Any]) -> str:
    try:
        from . import current_info
        cfg = current_info._display_cfg(ctx)
        base = str(cfg.get("public_url") or "").rstrip("/")
        if base:
            return base
    except Exception:
        pass
    cfg = common.section(ctx, "voice_guide")
    return str(cfg.get("public_url") or "").rstrip("/")


def _open_guide_page(ctx: dict[str, Any], topic: str = "") -> dict[str, Any]:
    base = _page_base(ctx)
    if not base:
        return {"ok": False, "error": "public_url is not configured"}
    url = base + "/voice-guide"
    if topic:
        url += "?" + urllib.parse.urlencode({"topic": topic})
    try:
        from . import standby_clock
        res = standby_clock.show_special_page(ctx, url, reason="voice_guide")
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    if isinstance(res, dict) and res.get("ok"):
        _OPENED_AT[str((ctx.get("config") or {}).get("_guide_key") or "default")] = time.time()
    return res if isinstance(res, dict) else {"ok": False, "error": "show failed"}


def tick(ctx: dict[str, Any]) -> None:
    """Return to the normal clock after the guide has been open for a while."""
    try:
        from . import standby_clock
        rt = standby_clock.get_runtime(ctx)
        if rt.get("special_page") != "voice_guide" or not rt.get("visible"):
            return
        key = str((ctx.get("config") or {}).get("_guide_key") or "default")
        opened = _OPENED_AT.get(key)
        now = time.time()
        if opened is None:
            _OPENED_AT[key] = now
            return
        if now - opened >= GUIDE_AUTO_RETURN_SECONDS:
            _OPENED_AT.pop(key, None)
            standby_clock.return_to_standby(ctx, reason="voice_guide_done")
    except Exception:
        pass


def handle(method: str, path: str, body: dict[str, Any], headers: dict[str, Any],
           ctx: dict[str, Any]) -> tuple[int, str, bytes] | None:
    parsed = urllib.parse.urlsplit(path)
    clean = parsed.path
    qs = urllib.parse.parse_qs(parsed.query)
    if not qs and isinstance(ctx.get("query"), dict):
        qs = ctx["query"]
    topic = (qs.get("topic") or [""])[0]
    if clean in (PREFIX, PREFIX + "/") and method == "GET":
        if (qs.get("open") or [""])[0].lower() in ("1", "true", "yes", "on"):
            _open_guide_page(ctx, _topic_key(topic) or topic)
        return common.text_response(200, guide_text(ctx, topic))
    if clean in ("/api/voice-guide", "/api/voice-guide/") and method == "GET":
        return common.json_response(200, guide_data(ctx))
    if clean in ("/voice-guide", "/voice-guide/") and method == "GET":
        return 200, "text/html; charset=utf-8", guide_html(ctx).encode("utf-8")
    return None
