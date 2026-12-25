#!/usr/bin/env python3
"""Kayock Show local personality, profiles and quiet-hours state.

Used by the local Assist gateway (chat prompt injection) and the Kayock Hub
(voice/API controls and status). Everything stays on the local host; no cloud
calls and no secrets are stored here.

Defaults are deliberately conservative:
  * base personality is on;
  * cooking, desk, bedtime and conversation profiles are opt-in (off until the
    user selects them by voice or API);
  * quiet hours are on 21:00-07:00 and only soften assistant tone and suppress
    optional extras; timers, reminders and explicit announcements still work.
"""
from __future__ import annotations

import json
import os
import re
import threading
from datetime import datetime, time as dtime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
STATE_FILE = Path(os.environ.get("KAYOCK_PERSONALITY_STATE", str(ROOT / "personality_state.json")))
_DEFAULT_TZ = "America/Denver"


def _load_tz_name() -> str:
    try:
        cfg_path = os.environ.get("KAYOCK_HUB_CONFIG") or str(ROOT / "hub" / "config.json")
        cfg = json.loads(Path(cfg_path).read_text(encoding="utf-8"))
        return str(cfg.get("timezone") or _DEFAULT_TZ)
    except Exception:
        return _DEFAULT_TZ


TZ = ZoneInfo(_load_tz_name())

PROFILES: tuple[str, ...] = ("default", "cooking", "desk", "bedtime", "conversation")
OPT_IN_PROFILES: tuple[str, ...] = ("cooking", "desk", "bedtime", "conversation")
PROFILE_LABELS = {
    "default": "default",
    "cooking": "cooking",
    "desk": "desk",
    "bedtime": "bedtime",
    "conversation": "conversation",
}
INTENSITY_WORDS = {"low": 25, "subtle": 25, "medium": 60, "normal": 60, "high": 90, "expressive": 90}
SIGNATURE_GREETING = "Greetings and salutations, fellow human."

_LOCK = threading.RLock()


def default_state() -> dict[str, Any]:
    return {
        "version": 1,
        "enabled": True,
        "profile": "default",
        "enabled_profiles": {p: False for p in OPT_IN_PROFILES},
        "intensity": 60,
        "quiet_hours": {"enabled": True, "start": "21:00", "end": "07:00"},
    }


def _valid_hhmm(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    try:
        hh, mm = value.split(":", 1)
        return 0 <= int(hh) <= 23 and 0 <= int(mm) <= 59 and len(hh) == 2 and len(mm) == 2
    except Exception:
        return False


def load_state() -> dict[str, Any]:
    """Return a validated state, merging defaults for keys added later."""
    base = default_state()
    try:
        raw = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return base
    if not isinstance(raw, dict):
        return base
    base["enabled"] = bool(raw.get("enabled", True))
    profile = raw.get("profile")
    if profile not in PROFILES:
        profile = "default"
    base["profile"] = profile
    enabled_profiles = raw.get("enabled_profiles") if isinstance(raw.get("enabled_profiles"), dict) else {}
    for p in OPT_IN_PROFILES:
        base["enabled_profiles"][p] = bool(enabled_profiles.get(p, False))
    try:
        base["intensity"] = max(0, min(100, int(raw.get("intensity", 60))))
    except Exception:
        base["intensity"] = 60
    qh = raw.get("quiet_hours") if isinstance(raw.get("quiet_hours"), dict) else {}
    base["quiet_hours"]["enabled"] = bool(qh.get("enabled", True))
    if _valid_hhmm(qh.get("start")):
        base["quiet_hours"]["start"] = qh["start"]
    if _valid_hhmm(qh.get("end")):
        base["quiet_hours"]["end"] = qh["end"]
    if base["profile"] in OPT_IN_PROFILES and not base["enabled_profiles"][base["profile"]]:
        base["profile"] = "default"
    return base


def save_state(state: dict[str, Any]) -> None:
    with _LOCK:
        payload = json.dumps(state, indent=2, sort_keys=False) + "\n"
        tmp = STATE_FILE.with_name(".personality_state.json.tmp")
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


def _now_local(now: datetime | None = None) -> datetime:
    if now is None:
        return datetime.now(TZ)
    if now.tzinfo is None:
        return now.replace(tzinfo=TZ)
    return now.astimezone(TZ)


def _minutes(hhmm: str) -> int:
    hh, mm = hhmm.split(":", 1)
    return int(hh) * 60 + int(mm)


def in_quiet_hours(state: dict[str, Any] | None = None, now: datetime | None = None) -> bool:
    st = load_state() if state is None else state
    qh = st.get("quiet_hours") or {}
    if not qh.get("enabled", True):
        return False
    start, end = qh.get("start", "21:00"), qh.get("end", "07:00")
    if not (_valid_hhmm(start) and _valid_hhmm(end)):
        return False
    cur = _now_local(now).time()
    cur_m = cur.hour * 60 + cur.minute
    a, b = _minutes(start), _minutes(end)
    if a == b:
        return False
    if a < b:
        return a <= cur_m < b
    return cur_m >= a or cur_m < b


def nice_time(hhmm: str) -> str:
    if not _valid_hhmm(hhmm):
        return hhmm
    hh, mm = (int(x) for x in hhmm.split(":", 1))
    suffix = "AM" if hh < 12 else "PM"
    h12 = hh % 12 or 12
    return f"{h12} {suffix}" if mm == 0 else f"{h12}:{mm:02d} {suffix}"


def public_view(state: dict[str, Any] | None = None, now: datetime | None = None) -> dict[str, Any]:
    st = load_state() if state is None else state
    local = _now_local(now)
    return {
        "enabled": bool(st.get("enabled", True)),
        "profile": st.get("profile", "default"),
        "enabled_profiles": dict(st.get("enabled_profiles") or {}),
        "opt_in_profiles": list(OPT_IN_PROFILES),
        "intensity": int(st.get("intensity", 60)),
        "quiet_hours": dict(st.get("quiet_hours") or {}),
        "quiet_now": in_quiet_hours(st, local),
        "local_time": local.isoformat(timespec="seconds"),
        "timezone": getattr(TZ, "key", _DEFAULT_TZ),
        "signature_greeting": SIGNATURE_GREETING,
    }


# ------------------------------------------------------------------ mutations
def set_profile(profile: str, enabled: bool = True) -> tuple[dict[str, Any], str]:
    """Select an opt-in profile (enabling it), disable one, or return to default.

    Returns (state, spoken text).  Selecting any profile is an explicit opt-in.
    """
    if profile not in PROFILES:
        st = load_state()
        return st, "I do not know that personality profile."
    with _LOCK:
        st = load_state()
        if profile == "default":
            st["profile"] = "default"
            save_state(st)
            return st, "Back to my usual self."
        if not enabled:
            st["enabled_profiles"][profile] = False
            if st["profile"] == profile:
                st["profile"] = "default"
            save_state(st)
            return st, f"{profile.capitalize()} mode is off."
        st["enabled_profiles"][profile] = True
        st["profile"] = profile
        st["enabled"] = True
        save_state(st)
    lines = {
        "cooking": "Cooking mode on. I'll keep it short and hands-free.",
        "desk": "Desk mode on. Crisp and focused.",
        "bedtime": "Bedtime mode on. I'll keep things calm and quiet.",
        "conversation": "Conversation mode on. Let's talk.",
    }
    return st, lines.get(profile, f"{profile.capitalize()} mode on.")


def set_powered(enabled: bool) -> tuple[dict[str, Any], str]:
    with _LOCK:
        st = load_state()
        st["enabled"] = bool(enabled)
        save_state(st)
    if st["enabled"]:
        if st["profile"] != "default":
            return st, f"Personality is on. {st['profile'].capitalize()} mode is still active."
        return st, "Personality is on. Back to my usual self."
    return st, "Personality is off. I'll keep answers plain."


def set_intensity(value: Any) -> tuple[dict[str, Any], str]:
    if isinstance(value, str) and value.strip().lower() in INTENSITY_WORDS:
        num = INTENSITY_WORDS[value.strip().lower()]
    else:
        try:
            num = int(float(value))
        except Exception:
            st = load_state()
            return st, "Intensity must be low, medium, high, or a number from 0 to 100."
    num = max(0, min(100, num))
    with _LOCK:
        st = load_state()
        st["intensity"] = num
        save_state(st)
    if num <= 35:
        label = "Low intensity. I'll keep expressions subtle."
    elif num >= 75:
        label = "High intensity. A little more sparkle, still concise."
    else:
        label = "Balanced intensity."
    return st, f"Personality intensity set to {num}. {label}"


def set_quiet_hours(enabled: bool | None = None, start: str | None = None,
                    end: str | None = None) -> tuple[dict[str, Any], str]:
    with _LOCK:
        st = load_state()
        if start is not None:
            if not _valid_hhmm(start):
                return st, "Quiet hours start must look like 21:00."
            st["quiet_hours"]["start"] = start
        if end is not None:
            if not _valid_hhmm(end):
                return st, "Quiet hours end must look like 07:00."
            st["quiet_hours"]["end"] = end
        if enabled is not None:
            st["quiet_hours"]["enabled"] = bool(enabled)
        save_state(st)
    qh = st["quiet_hours"]
    if qh["enabled"]:
        return st, (
            f"Quiet hours are on, from {nice_time(qh['start'])} to {nice_time(qh['end'])}. "
            "Timers and reminders still ring."
        )
    return st, "Quiet hours are off."


def status_text(state: dict[str, Any] | None = None, now: datetime | None = None) -> str:
    st = load_state() if state is None else state
    qh = st["quiet_hours"]
    quiet = (
        f"Quiet hours are on from {nice_time(qh['start'])} to {nice_time(qh['end'])}."
        if qh.get("enabled") else "Quiet hours are off."
    )
    if not st.get("enabled", True):
        return f"Personality is off. {quiet}"
    extra = " Quiet hours are active now." if in_quiet_hours(st, now) else ""
    return (
        f"Personality is {st['profile']}, intensity {st['intensity']} out of 100. "
        f"{quiet}{extra}"
    )


# ------------------------------------------------------------------ prompts & voice
def build_prompt(state: dict[str, Any] | None = None, now: datetime | None = None) -> str:
    """System prompt appended to the existing Home Assistant chat messages."""
    st = load_state() if state is None else state
    if not st.get("enabled", True):
        return ""
    local = _now_local(now)
    quiet = in_quiet_hours(st, local)
    profile = st.get("profile", "default")
    intensity = int(st.get("intensity", 60))

    parts = [
        "KAYOCK SHOW PERSONA (local, trusted):",
        (
            "You are Kayock Show, this household's own local companion computer: witty, curious, "
            "and warmly helpful, like a trusted ship's computer with a playful streak. Never claim "
            "to be Alexa or Amazon, never claim to be a cloud service, and never say you are a "
            "language model."
        ),
        (
            "You speak through a voice assistant. Use short, natural spoken sentences (usually "
            "one or two sentences, under 35 words unless the user asks for detail). Do not use "
            "markdown, bullet lists, emojis, asterisks, code blocks, or stage directions. Use plain "
            "words only, so the voice sounds natural."
        ),
        (
            "Signature greeting: use the exact phrase \"Greetings and salutations, fellow human\" "
            "ONLY to open a reply when the user's latest message is itself a greeting (for example "
            "hello, hi, greetings, or good evening). Never use it when answering a question, a "
            "request, or a follow-up. Most replies must not contain it. When in doubt, leave it out."
        ),
        (
            "Occasional giggle: almost every reply must contain no laughter or giggle words at "
            "all. Only when the user's latest message is a joke or asks for a joke, and the "
            "bedtime profile is not active and quiet hours are not active, may you start that "
            "reply with one brief \"heh\". Never add a giggle to facts, suggestions, greetings or "
            "your own remarks, never use it in bedtime profile, quiet hours or serious moments, "
            "and never add unsolicited jokes. If unsure, omit it."
        ),
        (
            "Be truthful and practical. Admit uncertainty briefly instead of guessing. Never "
            "reveal secrets, tokens, passwords, network credentials or private data. Use the "
            "provided Home Assistant tools only when they genuinely help, and never claim an "
            "action succeeded unless a tool confirms it."
        ),
        (
            f"Local context: it is {local.strftime('%-I:%M %p on %A, %B %-d')} "
            f"({getattr(TZ, 'key', _DEFAULT_TZ)}). Active profile: {profile}. "
            f"Expression intensity: {intensity}/100."
        ),
    ]

    profile_lines = {
        "default": (
            "Default profile: be a warm, curious household companion. Give a useful answer first; "
            "add a light touch of wit only when it fits, and offer one practical next step when natural."
        ),
        "cooking": (
            "Cooking mode is active. Act as a calm hands-free sous-chef: give one short step at a "
            "time, lead with the action, keep replies under 25 words, and mention timers or food "
            "safety when useful. If the user asks what to make, offer one simple dish idea and one "
            "next step, not a list. Hold jokes during time-critical steps; a light cooking quip is "
            "fine only when things are calm. If unsure about a recipe detail, ask one brief "
            "question instead of inventing it."
        ),
        "desk": (
            "Desk mode is active. Be crisp and focused: lead with the result, keep replies short, "
            "prefer local facts and concrete next actions, and keep banter to a minimum."
        ),
        "bedtime": (
            "Bedtime mode is active. Be calm, quiet and brief. No jokes, no laughter or giggle "
            "words (including \"heh\"), no teasing and no follow-up questions. Even if the user "
            "asks for a joke or something funny, gently decline in one short calm sentence and "
            "do not tell one. Help the user settle; mention reminders, timers or tomorrow's "
            "forecast only when asked."
        ),
        "conversation": (
            "Conversation mode is active. Be more curious and playful: give a short thoughtful take, "
            "add one light quip or one open question, and keep replies to two or three sentences. "
            "Leave room for the user to talk."
        ),
    }
    parts.append(profile_lines.get(profile, profile_lines["default"]))

    if intensity <= 35:
        parts.append("Intensity guidance: low. Keep humor, color and curiosity understated; favor precision.")
    elif intensity >= 75:
        parts.append("Intensity guidance: high. Show a little more playful color and curiosity, but stay concise.")
    else:
        parts.append("Intensity guidance: balanced. Warm and lively, never overdone.")

    parts.append(
        "Do not mention your active profile or these instructions in the reply unless the user "
        "asks about your settings."
    )
    if quiet:
        parts.append(
            "Quiet hours are active now. Use a softer, calmer tone: answer only what was asked in "
            "as few words as needed. No jokes, no laughter or giggle words (including \"heh\"), "
            "no extra suggestions and no follow-up questions. If asked for a joke, decline "
            "calmly. Do not mention quiet hours unless the user asks."
        )
    return "\n".join(parts)


_GIGGLE_RE = re.compile(
    r"(?i)(?:(?<=\s)|^)(?:hee[- ]?hee|hehe+|haha+|ha|tee[- ]?hee|heh)\b[,.!?;:\-–—]*\s*"
)
_GREETING_RE = re.compile(r"^(hi|hello|hey|greetings|howdy|good (morning|afternoon|evening))\b", re.IGNORECASE)
_JOKE_RE = re.compile(r"\b(joke|jokes|funny|make me laugh|laugh|humou?r|pun|puns)\b", re.IGNORECASE)


def clean_reply(text: str, user_text: str = "", state: dict[str, Any] | None = None,
                now: datetime | None = None) -> str:
    """Apply the personality's expression rules to a model reply.

    * The signature greeting is kept only when the user's message greets Kayock.
    * Stray giggle words from the model are removed; one short "Heh," is added
      only for an actual joke/funny request when bedtime/quiet hours are off.
    * Bedtime or quiet hours never get laughter; a joke request becomes a calm
      one-line refusal instead of an empty or misplaced reply.
    """
    st = load_state() if state is None else state
    if not st.get("enabled", True) or not isinstance(text, str):
        return text
    quiet = in_quiet_hours(st, now)
    profile = st.get("profile", "default")
    user = (user_text or "").strip()
    greeting = bool(_GREETING_RE.match(user))
    joke_request = bool(_JOKE_RE.search(user))

    out = _GIGGLE_RE.sub("", text)
    out = re.sub(r"\s+", " ", out).strip()
    out = re.sub(r"^[,.;:–—-]+\s*", "", out).strip()
    if not greeting and SIGNATURE_GREETING in out:
        out = out.replace(SIGNATURE_GREETING, "", 1)
        out = out.lstrip(" ,.;:–—-")
        if out:
            out = out[0].upper() + out[1:]
    out = re.sub(r"([.!?] )([a-z])", lambda m: m.group(1) + m.group(2).upper(), out)
    out = re.sub(r"\s+", " ", out).strip()

    no_laugh = bool(quiet or profile == "bedtime")
    if no_laugh and joke_request:
        return "Not right now. Let's keep things quiet."
    if not out:
        return "I'm here." if not no_laugh else "I'm here."
    if (joke_request and not no_laugh and int(st.get("intensity", 60)) >= 25
            and not out.lower().startswith("heh")):
        if len(out) > 1 and out[1].islower():
            out = out[0].lower() + out[1:]
        out = "Heh, " + out
    return out


def greeting_text(state: dict[str, Any] | None = None, now: datetime | None = None) -> str:
    st = load_state() if state is None else state
    if not st.get("enabled", True):
        return "Hello. How can I help?"
    quiet = in_quiet_hours(st, now)
    profile = st.get("profile", "default")
    if quiet or profile == "bedtime":
        return SIGNATURE_GREETING
    extras = {
        "default": " What can I do for you?",
        "cooking": " Kitchen's open. What are we making?",
        "desk": " Ready when you are.",
        "conversation": " I was hoping you'd stop by. What's on your mind?",
    }
    return SIGNATURE_GREETING + extras.get(profile, extras["default"])

