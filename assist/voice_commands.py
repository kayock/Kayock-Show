"""Shared spoken-command normalization and local hub calls (corrective RC2).

The real Show microphone path reaches the gateway as free-form STT text, often
with punctuation, a wake-word prefix, "audio books" instead of "audiobooks",
or a dropped first word ("And listen to all your books.").  This module parses
those transcripts before general chat and calls the local hub's fast routes.

It contains no model calls.  Stop commands always use the same hub Stop path
as the touchscreen STOP button and the native wake watcher.
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

_NUM_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11,
    "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19,
    "twenty": 20, "first": 1, "second": 2, "third": 3, "fourth": 4,
    "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8, "ninth": 9,
    "tenth": 10,
}

_WAKE_PREFIX = re.compile(
    r"^(?:(?:and|so|um+|uh+|please|ok(?:ay)?|hey|hi|cursor|echo|alexa|computer|kayock)\b[,\s:]*)+",
    re.I,
)


def normalize_spoken(text: Any) -> str:
    """Lowercase, remove punctuation, and fold audio-book variants."""
    s = str(text or "").lower().replace("\u2019", "'").replace("\u2018", "'")
    s = re.sub(r"[^a-z0-9]+", " ", s)
    s = " ".join(s.split())
    s = re.sub(r"\baudio\s+books\b", "audiobooks", s)
    s = re.sub(r"\baudio\s+book\b", "audiobook", s)
    s = re.sub(r"\baudible\s+books\b", "audiobooks", s)
    s = re.sub(r"\baudible\s+book\b", "audiobook", s)
    s = re.sub(r"\baudiobook\s+s\b", "audiobooks", s)
    s = _WAKE_PREFIX.sub("", s).strip()
    s = _WAKE_PREFIX.sub("", s).strip()
    return s


def _number(token: str) -> int | None:
    t = token.strip().lower()
    if t.isdigit():
        try:
            return int(t)
        except ValueError:
            return None
    return _NUM_WORDS.get(t)


def _strip_polite(s: str) -> str:
    return re.sub(r"^(?:can|could|would|will) you (?:please )?", "", s).strip()


def parse_audio_command(text: Any) -> dict[str, Any] | None:
    """Return a local command for audiobook/story/Stop transcripts, or None."""
    raw = normalize_spoken(text)
    if not raw:
        return None
    s = _strip_polite(raw)

    # ---- Existing Show settings menu (local voice/touch entry) ----------
    settings_phrase = re.sub(r"\s+please$", "", s).strip()
    if settings_phrase in {
        "open settings", "open the settings", "show settings", "show the settings",
        "open show settings", "open the show settings", "show show settings",
        "open settings menu", "open the settings menu", "show settings menu",
        "show the settings menu", "open menu", "open the menu", "show menu",
        "show the menu", "settings menu", "show menu settings",
    }:
        return {"kind": "show_settings"}

    # ---- Radio, public scanner, and weather radar (never Plex) -----------
    # These local routes run before weather, generic playback, and audiobook
    # matching so "play the radio", "play the local radio scanner", and
    # "show weather radar" cannot fall through to Plex or the chat model.
    intent_s = re.sub(r"\s+(?:please|now)$", "", s).strip()
    if not re.search(r"\b(?:audiobook|audio book)\b", intent_s):
        if (re.search(r"\b(?:weather\s+radar|sky\s+radar|pueblo\s+(?:weather\s+)?radar|radar)\b", intent_s)
                or re.search(r"\b(?:weather|storm)\s+(?:alerts?|warnings?)\b", intent_s)):
            return {"kind": "radar"}
        scanner_verbs = (r"(?:play|open|start|listen\s+to|put\s+on|turn\s+on|turn|switch|show|select|load|launch|resume|bring\s+up|pull\s+up|display)")
        scanner_feed = r"(?:(?:local|pueblo(?:\s+area)?|public\s+safety|police|fire|radio)\s+)*scanner(?:\s+feed)?"
        if (re.match(r"^(?:(?:can|could|would|will)\s+you\s+)?" + scanner_verbs
                    + r"\s+(?:the\s+|my\s+|a\s+|an\s+)?" + scanner_feed
                    + r"(?:\s+on)?(?:\s+on\s+the\s+(?:show|echo))?$", intent_s)
                or re.match(r"^(?:(?:the|my|a)\s+)?" + scanner_feed + r"$", intent_s)):
            return {"kind": "scanner"}
        radio_verb = r"(play|open|start|resume|listen\s+to|put\s+on|turn\s+on|turn|switch|show|select|launch|bring\s+up|pull\s+up|display)"
        mr = re.match(r"^(?:(?:can|could|would|will)\s+you\s+)?" + radio_verb
                      + r"\s+(?:the\s+|my\s+|a\s+|an\s+)?(?:(?:world|internet|online|local|am|fm|public)\s+)*radio"
                      + r"(?:\s+(?:stations?|browser|page|app|stream))?(?:\s+on)?"
                      + r"(?:\s+on\s+the\s+(?:show|echo))?$", intent_s)
        if mr:
            verb = re.sub(r"\s+", " ", mr.group(1))
            action = "play" if verb in {"play", "start", "resume", "listen to", "put on", "turn on", "turn", "switch"} else "open"
            return {"kind": "radio", "action": action}
        if re.match(r"^(?:(?:the|my)\s+)?(?:(?:world|internet|online|local)\s+)?radio(?:\s+(?:stations?|browser|page|app))?$", intent_s):
            return {"kind": "radio", "action": "play"}
        if intent_s in {"open audiobooks", "show audiobooks", "audiobooks page", "open the audiobooks page"}:
            return {"kind": "show_panel", "target": "audiobooks"}
        if intent_s in {"open current info", "show current info", "current info page", "open the current info page"}:
            return {"kind": "show_panel", "target": "current-info"}

    # ---- Categorized local voice guide -----------------------------------
    if s in {
        "what can i say", "what can you say", "what can i do", "what can you do",
        "help", "show help", "voice help", "voice guide", "voice command guide",
        "show commands", "list commands", "command guide", "show command list",
        "what commands can i use", "what commands can i say", "what can i ask",
        "what are your commands", "show me what you can do", "what can you help with",
    }:
        return {"kind": "voice_guide", "topic": ""}
    m = re.match(r"^(?:what can i say|what can you say|what can i do|what can you do|what can i ask|help|show help|voice help|voice guide|command guide|list commands|show commands)\s+(?:about|for|with|on)\s+(.+)$", s)
    if m:
        return {"kind": "voice_guide", "topic": m.group(1).strip()}

    # ---- Nightlight controls ---------------------------------------------
    if s in {"nightlight on", "night light on", "turn on nightlight", "turn on the nightlight",
             "turn the nightlight on", "start nightlight", "start the nightlight", "nightlight"}:
        return {"kind": "nightlight", "action": "on"}
    if s in {"nightlight off", "night light off", "turn off nightlight", "turn off the nightlight",
             "turn the nightlight off", "stop nightlight", "stop the nightlight", "cancel nightlight"}:
        return {"kind": "nightlight", "action": "off"}
    m = re.match(r"^(?:set |turn on )?(?:the )?night\s?light(?: brightness)?(?: to)? (\d{1,3})(?: percent|%)?$", s)
    if m:
        return {"kind": "nightlight", "action": "set", "brightness": max(1, min(35, int(m.group(1))))}
    m = re.match(r"^(?:set )?(?:the )?night\s?light(?: timer)? for (\d{1,3}) (?:minutes?|mins?)$", s)
    if m:
        return {"kind": "nightlight", "action": "timer", "minutes": int(m.group(1))}
    m = re.match(r"^(?:set )?(?:the )?night\s?light timer(?: to)? (\d{1,3}) (?:minutes?|mins?)$", s)
    if m:
        return {"kind": "nightlight", "action": "timer", "minutes": int(m.group(1))}

    # ---- Stop (highest priority; never waits for an LLM) ----------------
    if s in {
        "stop", "stop talking", "stop speaking", "stop narration", "stop narrating",
        "stop playing", "stop playback", "stop audio", "stop the audio",
        "stop the story", "stop story", "stop the audiobook", "stop audiobook",
        "stop my audiobook", "stop the book", "be quiet", "quiet", "silence",
        "hush", "shut up", "cancel", "cancel speech", "cancel narration",
        "turn it off", "turn off the audio", "turn off narration",
        "stop the radio", "stop radio", "turn off the radio", "turn the radio off",
        "stop the scanner", "stop scanner", "turn off the scanner", "stop the weather radar",
    }:
        return {"kind": "stop"}

    # ---- Plain audiobook controls (active audiobook context) -------------
    # The native wake helper now pauses playback instead of fully stopping it,
    # so bare words reach this parser with the listening session and current
    # candidate context still intact.
    if s in {"pause", "hold on", "hold it"}:
        return {"kind": "audiobook_action", "action": "pause", "plain": True}
    if s in {"resume", "continue", "unpause", "keep going", "continue playing"}:
        return {"kind": "audiobook_action", "action": "resume", "plain": True}
    if s in {"next", "skip", "next track", "next chapter please"}:
        return {"kind": "audiobook_action", "action": "next", "plain": True}
    if s in {"previous", "back", "last track", "previous track"}:
        return {"kind": "audiobook_action", "action": "previous", "plain": True}
    if s in {"progress", "where am i", "where am i now", "playback progress", "reading progress"}:
        return {"kind": "audiobook_action", "action": "progress", "plain": True}

    # ---- Story commands (before generic "tell me"/"play") ---------------
    m = re.match(r"^(?:tell me|start|read me)\s+(?:a\s+|an\s+)?(?:new\s+|another\s+|original\s+)?story(?:\s+about\s+(.+))?$", s)
    if m:
        return {"kind": "story_start", "topic": (m.group(1) or "").strip()}
    if s in {"tell me another story", "tell me a story", "tell me an original story", "story mode"}:
        return {"kind": "story_start", "topic": ""}
    if s in {"continue the story", "continue my story", "continue story",
             "what happens next in the story", "keep the story going"}:
        return {"kind": "story_action", "action": "continue"}
    if s in {"pause the story", "pause story"}:
        return {"kind": "story_action", "action": "pause"}
    if s in {"resume the story", "resume story", "resume my story"}:
        return {"kind": "story_action", "action": "resume"}
    if s in {"repeat the story", "repeat the story section", "repeat story section",
             "read that story part again"}:
        return {"kind": "story_action", "action": "repeat"}
    if s in {"story status", "story bookmark", "where did the story leave off"}:
        return {"kind": "story_action", "action": "status"}

    # ---- Audiobook library ----------------------------------------------
    if (
        re.match(r"^(?:listen to|list|show|read|say|tell me|give me|what are|what is)\s+"
                 r"(?:me\s+)?(?:a\s+|the\s+|of\s+the\s+|all\s+)?(?:my\s+|your\s+|the\s+)?"
                 r"(?:all\s+(?:of\s+)?(?:my\s+|your\s+|the\s+)?)?(?:audiobooks|books)$", s)
        or re.match(r"^what (?:audiobooks|books) do i have$", s)
        or re.match(r"^(?:audiobooks|book) (?:list|library)$", s)
        or re.match(r"^(?:audiobook|book) library$", s)
        or s in {"list audio books", "list audiobooks", "list of audiobooks",
                 "what audiobooks do i have", "what books do i have",
                 "list my audiobooks", "list my books", "audiobooks", "books"}
    ):
        return {"kind": "library"}
    if s in {"discover audiobooks", "check audiobook library", "check the audiobook library",
             "check audiobook library status"}:
        return {"kind": "audiobook_action", "action": "discover"}

    # ---- Audiobook controls ---------------------------------------------
    if re.match(r"^(?:pause|hold)\s+(?:the\s+|my\s+|this\s+)?audiobooks?$", s) or s in {"audiobook pause", "audiobooks pause", "pause listening"}:
        return {"kind": "audiobook_action", "action": "pause"}
    if re.match(r"^(?:resume|continue|unpause)\s+(?:the\s+|my\s+|this\s+)?audiobooks?$", s) or s in {"audiobook resume", "audiobooks resume", "resume listening"}:
        return {"kind": "audiobook_action", "action": "resume"}
    if s in {"next chapter", "next audiobook chapter", "skip chapter", "skip to the next chapter", "next book chapter"}:
        return {"kind": "audiobook_action", "action": "next"}
    if s in {"previous chapter", "previous audiobook chapter", "last chapter", "go back a chapter", "previous book chapter"}:
        return {"kind": "audiobook_action", "action": "previous"}
    m = re.match(r"^(?:go to |jump to |play |open )?(?:the )?chapter\s+([a-z0-9]+)$", s)
    if m and _number(m.group(1)) is not None:
        return {"kind": "chapter", "number": _number(m.group(1))}
    if (s in {"audiobook progress", "audiobook bookmark", "where am i in my audiobook",
              "where am i in the audiobook", "where did i leave my audiobook",
              "what is my audiobook bookmark", "where did i leave the audiobook",
              "where am i in my audio book"}):
        return {"kind": "audiobook_action", "action": "progress"}
    m = re.match(r"^(?:set\s+)?(?:a\s+)?(?:audiobooks?\s+)?sleep timer(?:\s+for)?\s+([a-z0-9]+)\s*(?:minutes?|mins?)?$", s)
    if m and _number(m.group(1)) is not None:
        return {"kind": "sleep", "minutes": _number(m.group(1))}
    m = re.match(r"^(?:audiobooks?\s+)?sleep\s+for\s+([a-z0-9]+)\s*(?:minutes?|mins?)?$", s)
    if m and _number(m.group(1)) is not None:
        return {"kind": "sleep", "minutes": _number(m.group(1))}
    if s in {"cancel sleep timer", "cancel the sleep timer", "cancel audiobook sleep timer",
             "cancel the audiobook sleep timer", "stop sleep timer"}:
        return {"kind": "audiobook_action", "action": "cancel-sleep"}

    # ---- Bluetooth phone call controls (existing HFP adapter) ------------
    if s in {"phone call status", "call status", "is there a call", "is anyone calling",
             "who is calling", "is the phone ringing", "phone status"}:
        return {"kind": "bluetooth_call", "action": "status"}
    if s in {"answer the phone", "answer phone", "answer the call", "answer call",
             "answer the phone call", "pick up the phone", "pick up the call"}:
        return {"kind": "bluetooth_call", "action": "answer"}
    if s in {"take the call here", "take phone call here", "take the phone call here",
             "move the call here", "move the phone call here", "take call here"}:
        return {"kind": "bluetooth_call", "action": "here"}
    if s in {"switch the call", "switch call", "switch phone call", "switch the phone call",
             "switch the call to my phone", "transfer the call to my phone",
             "move the call to my phone", "move the phone call to my phone"}:
        return {"kind": "bluetooth_call", "action": "switch"}
    if s in {"end the call", "end call", "end the phone call", "end phone call",
             "hang up", "hang up the phone", "hang up the call"}:
        return {"kind": "bluetooth_call", "action": "end"}

    # ---- Stop (highest priority; never waits for an LLM) ----------------
    if s in {
        "stop", "stop talking", "stop speaking", "stop narration", "stop narrating",
        "stop playing", "stop playback", "stop audio", "stop the audio",
        "stop the story", "stop story", "stop the audiobook", "stop audiobook",
        "stop my audiobook", "stop the book", "be quiet", "quiet", "silence",
        "hush", "shut up", "cancel", "cancel speech", "cancel narration",
        "turn it off", "turn off the audio", "turn off narration",
        "stop the radio", "stop radio", "turn off the radio", "turn the radio off",
        "stop the scanner", "stop scanner", "turn off the scanner", "stop the weather radar",
    }:
        return {"kind": "stop"}

    # ---- Plain audiobook controls (active audiobook context) -------------
    # The native wake helper now pauses playback instead of fully stopping it,
    # so bare words reach this parser with the listening session and current
    # candidate context still intact.
    if s in {"pause", "hold on", "hold it"}:
        return {"kind": "audiobook_action", "action": "pause", "plain": True}
    if s in {"resume", "continue", "unpause", "keep going", "continue playing"}:
        return {"kind": "audiobook_action", "action": "resume", "plain": True}
    if s in {"next", "skip", "next track", "next chapter please"}:
        return {"kind": "audiobook_action", "action": "next", "plain": True}
    if s in {"previous", "back", "last track", "previous track"}:
        return {"kind": "audiobook_action", "action": "previous", "plain": True}
    if s in {"progress", "where am i", "where am i now", "playback progress", "reading progress"}:
        return {"kind": "audiobook_action", "action": "progress", "plain": True}

    # ---- Story commands (before generic "tell me"/"play") ---------------
    m = re.match(r"^(?:tell me|start|read me)\s+(?:a\s+|an\s+)?(?:new\s+|another\s+|original\s+)?story(?:\s+about\s+(.+))?$", s)
    if m:
        return {"kind": "story_start", "topic": (m.group(1) or "").strip()}
    if s in {"tell me another story", "tell me a story", "tell me an original story", "story mode"}:
        return {"kind": "story_start", "topic": ""}
    if s in {"continue the story", "continue my story", "continue story",
             "what happens next in the story", "keep the story going"}:
        return {"kind": "story_action", "action": "continue"}
    if s in {"pause the story", "pause story"}:
        return {"kind": "story_action", "action": "pause"}
    if s in {"resume the story", "resume story", "resume my story"}:
        return {"kind": "story_action", "action": "resume"}
    if s in {"repeat the story", "repeat the story section", "repeat story section",
             "read that story part again"}:
        return {"kind": "story_action", "action": "repeat"}
    if s in {"story status", "story bookmark", "where did the story leave off"}:
        return {"kind": "story_action", "action": "status"}

    # ---- Audiobook library ----------------------------------------------
    if (
        re.match(r"^(?:listen to|list|show|read|say|tell me|give me|what are|what is)\s+"
                 r"(?:me\s+)?(?:a\s+|the\s+|of\s+the\s+|all\s+)?(?:my\s+|your\s+|the\s+)?"
                 r"(?:all\s+(?:of\s+)?(?:my\s+|your\s+|the\s+)?)?(?:audiobooks|books)$", s)
        or re.match(r"^what (?:audiobooks|books) do i have$", s)
        or re.match(r"^(?:audiobooks|book) (?:list|library)$", s)
        or re.match(r"^(?:audiobook|book) library$", s)
        or s in {"list audio books", "list audiobooks", "list of audiobooks",
                 "what audiobooks do i have", "what books do i have",
                 "list my audiobooks", "list my books", "audiobooks", "books"}
    ):
        return {"kind": "library"}
    if s in {"discover audiobooks", "check audiobook library", "check the audiobook library",
             "check audiobook library status"}:
        return {"kind": "audiobook_action", "action": "discover"}

    # ---- Audiobook controls ---------------------------------------------
    if re.match(r"^(?:pause|hold)\s+(?:the\s+|my\s+|this\s+)?audiobooks?$", s) or s in {"audiobook pause", "audiobooks pause", "pause listening"}:
        return {"kind": "audiobook_action", "action": "pause"}
    if re.match(r"^(?:resume|continue|unpause)\s+(?:the\s+|my\s+|this\s+)?audiobooks?$", s) or s in {"audiobook resume", "audiobooks resume", "resume listening"}:
        return {"kind": "audiobook_action", "action": "resume"}
    if s in {"next chapter", "next audiobook chapter", "skip chapter", "skip to the next chapter", "next book chapter"}:
        return {"kind": "audiobook_action", "action": "next"}
    if s in {"previous chapter", "previous audiobook chapter", "last chapter", "go back a chapter", "previous book chapter"}:
        return {"kind": "audiobook_action", "action": "previous"}
    m = re.match(r"^(?:go to |jump to |play |open )?(?:the )?chapter\s+([a-z0-9]+)$", s)
    if m and _number(m.group(1)) is not None:
        return {"kind": "chapter", "number": _number(m.group(1))}
    if (s in {"audiobook progress", "audiobook bookmark", "where am i in my audiobook",
              "where am i in the audiobook", "where did i leave my audiobook",
              "what is my audiobook bookmark", "where did i leave the audiobook",
              "where am i in my audio book"}):
        return {"kind": "audiobook_action", "action": "progress"}
    m = re.match(r"^(?:set\s+)?(?:a\s+)?(?:audiobooks?\s+)?sleep timer(?:\s+for)?\s+([a-z0-9]+)\s*(?:minutes?|mins?)?$", s)
    if m and _number(m.group(1)) is not None:
        return {"kind": "sleep", "minutes": _number(m.group(1))}
    m = re.match(r"^(?:audiobooks?\s+)?sleep\s+for\s+([a-z0-9]+)\s*(?:minutes?|mins?)?$", s)
    if m and _number(m.group(1)) is not None:
        return {"kind": "sleep", "minutes": _number(m.group(1))}
    if s in {"cancel sleep timer", "cancel the sleep timer", "cancel audiobook sleep timer",
             "cancel the audiobook sleep timer", "stop sleep timer"}:
        return {"kind": "audiobook_action", "action": "cancel-sleep"}

    # ---- Local weather and camera/vision (v0.7.0 HP fixes) -------------
    # The Show microphone path reaches this parser before general chat.  These
    # requests always route to the local hub, so the chat model never answers
    # weather with the time or invents camera results.
    if not re.search(r"\b(?:audiobook|audio book)\b", s):
        if (
            re.search(r"\b(?:weather|forecast)\b", s)
            or re.search(r"\b(?:will it|is it going to|going to)\s+(?:rain|snow)\b", s)
            or re.search(r"\btemperature\s+(?:outside|today|right now)\b", s)
        ) and not re.search(r"\b(?:story|recipe)\b", s):
            return {"kind": "weather"}
        vision_mode = None
        if re.search(r"\b(?:read|scan)\b.*\blabel\b", s):
            vision_mode = "read_label"
        elif s in {"what am i holding", "what is in my hand"} or re.search(r"\bwhat am i holding\b", s):
            vision_mode = "what_am_i_holding"
        elif re.search(r"\b(?:look at|read)\b.*\brecipe\b", s):
            vision_mode = "look_at_recipe"
        else:
            vision_phrases = (
                r"\b(?:whats|what(?: s| is)?)\s+(?:this|that)\b",
                r"\bwhat\s+do\s+you\s+see\b",
                r"\bwhat\s+can\s+you\s+see\b",
                r"\bwhat\s+are\s+you\s+seeing\b",
                r"\bwhat\s+am\s+i\s+looking\s+at\b",
                r"\btake\s+(?:a\s+)?(?:picture|photo|snapshot|pic)\b",
                r"\bidentify\s+(?:this|that|what\s+(?:you|i)\s+see)\b",
                r"\btell\s+me\s+what\s+(?:you\s+see|this\s+is)\b",
                r"\bdescribe\s+(?:what\s+you\s+see|this)\b",
                r"\bcan\s+you\s+see\s+this\b",
                r"\bsee\s+this\b",
                r"\blook\s+at\s+this\b",
                r"\buse\s+(?:the|your)\s+camera\b",
            )
            if any(re.search(pat, s) for pat in vision_phrases):
                vision_mode = "what_is_this"
        if vision_mode is not None:
            return {"kind": "vision", "mode": vision_mode}

    # ---- Clarification follow-ups and ordinal answers -------------------
    # e.g. after "Which full title do you want?" -> "How about Thrawn?"
    # or after a numbered list -> "the second one".
    ordinal_only = None
    mo = re.match(r"^(?:how about |what about |try |play |pick |choose |select |give me )?(?:the |number |option |choice )?(first|second|third|fourth|fifth|1|2|3|4|5|one|two|three|four|five)(?: one| choice| option| book)?$", s)
    if mo:
        ordinal_only = _number(mo.group(1))
    if ordinal_only is not None:
        return {"kind": "clarify", "ordinal": ordinal_only}
    mf = re.match(r"^(?:how about|what about|try|maybe|instead (?:play|try|use)|how does)\s+(.+)$", s)
    if mf:
        title = mf.group(1).strip().strip("?")
        title = re.sub(r"\s+(?:instead|then)$", "", title).strip()
        if title:
            return {"kind": "play", "title": title, "explicit": False, "followup": True}

    # ---- Audiobook selection --------------------------------------------
    m = re.match(r"^(?:play|listen to|start|resume|put on|read)\s+(?:the\s+|my\s+)?audiobooks?\s+(.+)$", s)
    if m:
        title = m.group(1).strip()
        if title and title not in {"library", "list", "books"}:
            return {"kind": "play", "title": title, "explicit": True}
    m = re.match(r"^audiobooks?\s+(.+)$", s)
    if m:
        title = m.group(1).strip()
        if title and title not in {"pause", "resume", "stop", "progress", "library", "list"} and title not in {"next chapter", "previous chapter"}:
            return {"kind": "play", "title": title, "explicit": True}
    # "listen to all your books" / "listen to my books" already handled above;
    # a bare "listen to <title>" is checked against the real library by the gateway.
    m = re.match(r"^(?:play|listen to|put on)\s+(.+)$", s)
    if m:
        title = m.group(1).strip()
        if title and title not in {"music", "radio", "news", "weather"} and not title.startswith(("a story", "an story", "the story", "story")):
            return {"kind": "maybe_play", "title": title, "explicit": False}
    return None


def parse_unsupported_media_command(text: Any) -> dict[str, Any] | None:
    """Handle explicitly unsupported media requests locally (never general chat).

    ``parse_audio_command("Play music")`` must remain None for compatibility;
    the gateway calls this helper only after that parser returns None.  Requests
    that name a specific title without naming a service stay with the audiobook
    resolver so it can ask which service the user meant.
    """
    raw = normalize_spoken(text)
    if not raw:
        return None
    s = _strip_polite(raw)
    m = re.match(r"^(?:play|listen to|put on|start|resume|open|watch|show me)\s+(.+)$", s)
    if not m:
        return None
    what = m.group(1).strip()
    music = (re.match(r"^(?:some |the |my |a |an )?(?:music|songs?|tunes?|radio|news|podcasts?|spotify|pandora|apple music|amazon music|audiobook music|playlist)\b", what)
             or re.search(r"\b(?:music|songs?|tunes?|radio|podcasts?|spotify|pandora|playlist)\s*$", what))
    movie = re.match(r"^(?:a |an |the |my )?(?:movie|movies|film|tv|telly|television|show|shows|episode|episodes|series|netflix|hulu|disney plus|youtube|prime video|video)\b", what)
    if music:
        return {"kind": "unsupported_media", "category": "music",
                "text": "I can only play audiobooks on the Show. I did not start music, TV, or general chat. If you want an audiobook, say play and the book title."}
    if movie:
        return {"kind": "unsupported_media", "category": "video",
                "text": "I can only play audiobooks on the Show. I did not start video, TV, music, or general chat. If you want an audiobook, say play and the book title."}
    return None


def stop_latch_path(base_dir: str | Path | None = None) -> Path:
    env = os.environ.get("KAYOCK_STOP_LATCH_FILE")
    if env:
        return Path(env)
    if base_dir is not None:
        return Path(base_dir) / "hub" / "stop_latch.json"
    return Path(__file__).resolve().parent / "hub" / "stop_latch.json"


def record_stop_latch(base_dir: str | Path | None = None, source: str = "stop") -> float:
    ts = time.time()
    path = stop_latch_path(base_dir)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name("." + path.name + ".tmp")
        tmp.write_text(json.dumps({"ts": ts, "source": source}), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        pass
    return ts


def stop_requested_since(start_ts: float, base_dir: str | Path | None = None) -> bool:
    """True when a Stop arrived after this chat request started."""
    path = stop_latch_path(base_dir)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        ts = float(data.get("ts") or 0.0)
    except (OSError, ValueError, TypeError):
        return False
    return ts >= (float(start_ts) - 0.02) and (time.time() - ts) < 20.0


def read_stop_latch(base_dir: str | Path | None = None) -> dict[str, Any]:
    try:
        data = json.loads(stop_latch_path(base_dir).read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except (OSError, ValueError, TypeError):
        pass
    return {}


def _opener() -> urllib.request.OpenerDirector:
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def hub_request(hub_url: str, method: str, path: str, body: dict[str, Any] | None = None,
                timeout: float = 5.0) -> tuple[int, bytes]:
    url = str(hub_url or "").rstrip("/") + path
    data = json.dumps(body if body is not None else {}).encode("utf-8") if method.upper() != "GET" else None
    headers = {"Accept": "application/json, text/plain;q=0.9"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method.upper(), headers=headers)
    try:
        with _opener().open(req, timeout=timeout) as resp:
            return int(resp.status), resp.read(2_000_000)
    except urllib.error.HTTPError as exc:
        return int(exc.code), exc.read(200_000)


def hub_url_for(cfg: dict[str, Any] | None, base_dir: str | Path | None = None) -> str:
    cfg = cfg if isinstance(cfg, dict) else {}
    if os.environ.get("KAYOCK_HUB_URL"):
        return str(os.environ["KAYOCK_HUB_URL"]).rstrip("/")
    if cfg.get("hub_url"):
        return str(cfg["hub_url"]).rstrip("/")
    # Local loopback default; override with KAYOCK_HUB_URL or config hub_url.
    return "http://127.0.0.1:8098"


def _hub_text(res: dict[str, Any], default_error: str) -> dict[str, Any]:
    text = str(res.get("text") or "").strip()
    if res.get("quiet") and not text:
        # The hub already announced the title through HA TTS and started
        # playback; Home Assistant must not speak a duplicate reply.
        return {**res, "ok": bool(res.get("ok", True)), "text": "", "quiet": True}
    ok = bool(res.get("ok", True)) and bool(text)
    if not text:
        text = default_error
    return {**res, "ok": ok, "text": text}


def run_hub_command(hub_url: str, cmd: dict[str, Any], timeout: float = 10.0) -> dict[str, Any] | None:
    """Execute a parsed command through the hub.  None means: not an audiobook command."""
    kind = str(cmd.get("kind") or "")
    base = str(hub_url or "").rstrip("/")
    try:
        if kind == "weather":
            code, raw = hub_request(base, "GET", "/api/voice/weather", timeout=max(timeout, 12.0))
            out = _hub_text({"ok": code == 200, "text": raw.decode("utf-8", "replace")},
                            "Weather data is not available right now.")
            out["mode"] = "weather"
            return out
        if kind == "show_settings":
            code, raw = hub_request(base, "GET", "/api/voice/show-settings", timeout=max(timeout, 12.0))
            out = _hub_text({"ok": code == 200, "text": raw.decode("utf-8", "replace")},
                            "Show settings could not open.")
            out["mode"] = "show_settings"
            return out
        if kind == "radar":
            code, raw = hub_request(base, "GET", "/api/voice/pueblo-radar?open=1", timeout=max(timeout, 15.0))
            out = _hub_text({"ok": code == 200, "text": raw.decode("utf-8", "replace")},
                            "Weather radar could not open right now.")
            out["mode"] = "radar"
            return out
        if kind == "radio":
            action = str(cmd.get("action") or "open")
            path = "/api/voice/radio?" + urllib.parse.urlencode({"action": action})
            code, raw = hub_request(base, "GET", path, timeout=max(timeout, 15.0))
            out = _hub_text({"ok": code == 200, "text": raw.decode("utf-8", "replace")},
                            "Radio is not available right now.")
            out["mode"] = "radio"
            out["action"] = action
            return out
        if kind == "scanner":
            code, raw = hub_request(base, "GET", "/api/voice/scanner", timeout=max(timeout, 15.0))
            out = _hub_text({"ok": code == 200, "text": raw.decode("utf-8", "replace")},
                            "No playable public Pueblo-area scanner feed is available right now.")
            out["mode"] = "scanner"
            return out
        if kind == "show_panel":
            target = str(cmd.get("target") or "").strip()
            if not target:
                return None
            path = "/api/voice/show-open?" + urllib.parse.urlencode({"target": target})
            code, raw = hub_request(base, "GET", path, timeout=max(timeout, 15.0))
            out = _hub_text({"ok": code == 200, "text": raw.decode("utf-8", "replace")},
                            "That Show page could not open right now.")
            out["mode"] = "show_panel"
            out["target"] = target
            return out
        if kind == "voice_guide":
            qs = {"open": "1"}
            topic = str(cmd.get("topic") or "").strip()
            if topic:
                qs["topic"] = topic
            path = "/api/voice/guide?" + urllib.parse.urlencode(qs)
            code, raw = hub_request(base, "GET", path, timeout=max(timeout, 12.0))
            out = _hub_text({"ok": code == 200, "text": raw.decode("utf-8", "replace")},
                            "The voice guide is not available right now.")
            out["mode"] = "voice_guide"
            return out
        if kind == "nightlight":
            action = str(cmd.get("action") or "on")
            qs = {"action": action}
            if cmd.get("brightness") is not None: qs["brightness"] = int(cmd["brightness"])
            if cmd.get("minutes") is not None: qs["minutes"] = int(cmd["minutes"])
            path = "/api/voice/nightlight?" + urllib.parse.urlencode(qs)
            code, raw = hub_request(base, "GET", path, timeout=max(timeout, 12.0))
            out = _hub_text({"ok": code == 200, "text": raw.decode("utf-8", "replace")},
                            "Nightlight request failed.")
            out["mode"] = "nightlight"
            return out
        if kind == "bluetooth_call":
            action = str(cmd.get("action") or "status")
            path = "/api/voice/bluetooth-call?" + urllib.parse.urlencode({"action": action})
            code, raw = hub_request(base, "GET", path, timeout=max(timeout, 12.0))
            text = raw.decode("utf-8", "replace")
            try:
                obj = json.loads(text)
            except ValueError:
                obj = None
            if isinstance(obj, dict):
                text = str(obj.get("text") or text)
                ok = code == 200 and bool(obj.get("ok", True))
            else:
                ok = code == 200
            out = _hub_text({"ok": ok, "text": text},
                            "Phone call control is not available right now.")
            out["mode"] = "bluetooth_call"
            out["action"] = action
            return out
        if kind == "vision":
            mode = str(cmd.get("mode") or "what_is_this")
            paths = {
                "what_is_this": "/api/voice/what-is-this",
                "read_label": "/api/voice/read-label",
                "what_am_i_holding": "/api/voice/what-am-i-holding",
                "look_at_recipe": "/api/voice/look-at-recipe",
            }
            if mode not in paths:
                return None
            code, raw = hub_request(base, "GET", paths[mode], timeout=max(timeout, 50.0))
            out = _hub_text({"ok": code == 200, "text": raw.decode("utf-8", "replace")},
                            "I could not look right now: camera look failed.")
            out["mode"] = "camera_look"
            out["look_mode"] = mode
            return out
        if kind in ("maybe_play", "play"):
            title = str(cmd.get("title") or "").strip()
            if not title:
                return None
            followup = "1" if cmd.get("followup") else "0"
            resolve_path = ("/api/audiobooks/mode/resolve?title=" + urllib.parse.quote(title)
                            + "&followup=" + followup)
            code, raw = hub_request(base, "GET", resolve_path, timeout=max(timeout, 5.0))
            resolved: dict[str, Any] | None = None
            if code == 200:
                try:
                    obj = json.loads(raw.decode("utf-8", "replace"))
                    if isinstance(obj, dict) and obj.get("ok") is True and obj.get("status"):
                        resolved = obj
                except ValueError:
                    resolved = None
            if resolved is not None:
                status = str(resolved.get("status") or "")
                message = str(resolved.get("message") or "").strip()
                if status == "unique":
                    code, raw = hub_request(base, "GET", "/api/voice/audiobook/play?title=" + urllib.parse.quote(title), timeout=timeout)
                    out = _hub_text({"ok": code == 200, "text": raw.decode("utf-8", "replace")}, "Audiobook playback failed.")
                    out.update({"status": status, "resolved": resolved.get("book")})
                    return out
                # Ambiguous, service-ambiguous, or not found: answer locally with
                # the hub's clarification/question.  Never fall into general chat
                # and never guess another service or a different title.
                if not message:
                    message = ("I found several audiobooks. Which full title do you want?"
                               if status in ("ambiguous", "service_ambiguous")
                               else "I could not find that audiobook.")
                return {"ok": True, "text": message, "status": status, "quiet": False,
                        "candidates": resolved.get("candidates") or [],
                        "services": resolved.get("services") or {},
                        "resolved": resolved.get("book"), "mode": "audiobook"}
            if kind == "play":
                # Older hub without /resolve: keep the direct play path.
                code, raw = hub_request(base, "GET", "/api/voice/audiobook/play?title=" + urllib.parse.quote(title), timeout=timeout)
                return _hub_text({"ok": code == 200, "text": raw.decode("utf-8", "replace")}, "Audiobook playback failed.")
            code, raw = hub_request(base, "GET", "/api/audiobooks/mode/match?title=" + urllib.parse.quote(title), timeout=2.0)
            if code != 200:
                return None
            try:
                matched = json.loads(raw.decode("utf-8", "replace"))
            except ValueError:
                return None
            if not isinstance(matched, dict):
                return None
            if not matched.get("ok") and not matched.get("ambiguous"):
                return None
            # A unique match or an ambiguous library match goes through play so
            # the hub can announce or ask for clarification (never guess).
            code, raw = hub_request(base, "GET", "/api/voice/audiobook/play?title=" + urllib.parse.quote(title), timeout=timeout)
            return _hub_text({"ok": code == 200, "text": raw.decode("utf-8", "replace")}, "Audiobook playback failed.")
        if kind == "clarify":
            ordinal = int(cmd.get("ordinal") or 0)
            if ordinal <= 0:
                return None
            code, raw = hub_request(base, "GET", f"/api/voice/audiobook/clarify?ordinal={ordinal}", timeout=timeout)
            return _hub_text({"ok": code == 200, "text": raw.decode("utf-8", "replace")}, "Audiobook selection failed.")
        if kind == "stop":
            code, raw = hub_request(base, "POST", "/api/voice/stop", {}, timeout=2.0)
            try:
                res = json.loads(raw.decode("utf-8", "replace"))
            except ValueError:
                res = {}
            return {"ok": code == 200 and bool(res.get("ok", False)), "text": "", "quiet": True, "steps": res.get("steps") if isinstance(res, dict) else None}
        if kind == "library":
            code, raw = hub_request(base, "GET", "/api/voice/audiobook/library", timeout=timeout)
            return _hub_text({"ok": code == 200, "text": raw.decode("utf-8", "replace")}, "The audiobook library is unavailable right now.")
        if kind == "audiobook_action":
            action = str(cmd.get("action") or "")
            if action not in {"resume", "pause", "next", "previous", "progress", "cancel-sleep", "discover"}:
                return None
            if cmd.get("plain") and action in {"pause", "resume", "progress"}:
                # Preserve story listening context: a bare pause/resume/progress
                # while a story is active is a story command, not an audiobook one.
                sc, sraw = hub_request(base, "GET", "/api/voice/playback/status", timeout=1.5)
                if sc == 200:
                    try:
                        status_obj = json.loads(sraw.decode("utf-8", "replace"))
                    except ValueError:
                        status_obj = {}
                    if isinstance(status_obj, dict) and status_obj.get("story_active"):
                        story_action = {"pause": "pause", "resume": "resume", "progress": "status"}[action]
                        code, raw = hub_request(base, "GET", f"/api/voice/story/{story_action}", timeout=max(timeout, 15.0))
                        return _hub_text({"ok": code == 200, "text": raw.decode("utf-8", "replace")}, "Story command failed.")
            code, raw = hub_request(base, "GET", f"/api/voice/audiobook/{action}", timeout=timeout)
            return _hub_text({"ok": code == 200, "text": raw.decode("utf-8", "replace")}, "Audiobook command failed.")
        if kind == "chapter":
            number = int(cmd.get("number") or 1)
            code, raw = hub_request(base, "GET", f"/api/voice/audiobook/chapter?number={number}", timeout=timeout)
            return _hub_text({"ok": code == 200, "text": raw.decode("utf-8", "replace")}, "Chapter navigation failed.")
        if kind == "sleep":
            minutes = int(cmd.get("minutes") or 30)
            code, raw = hub_request(base, "GET", f"/api/voice/audiobook/sleep?minutes={minutes}", timeout=timeout)
            return _hub_text({"ok": code == 200, "text": raw.decode("utf-8", "replace")}, "Sleep timer failed.")
        if kind == "story_start":
            topic = str(cmd.get("topic") or "")
            code, raw = hub_request(base, "GET", "/api/voice/story/start?topic=" + urllib.parse.quote(topic), timeout=max(timeout, 20.0))
            return _hub_text({"ok": code == 200, "text": raw.decode("utf-8", "replace")}, "Story request failed.")
        if kind == "story_action":
            action = str(cmd.get("action") or "")
            if action not in {"continue", "pause", "resume", "repeat", "status"}:
                return None
            code, raw = hub_request(base, "GET", f"/api/voice/story/{action}", timeout=max(timeout, 15.0))
            return _hub_text({"ok": code == 200, "text": raw.decode("utf-8", "replace")}, "Story request failed.")
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        if kind == "stop":
            return {"ok": False, "text": "", "quiet": True, "error": type(exc).__name__}
        if kind == "weather":
            return {"ok": False, "text": "Weather data is not available right now.", "error": type(exc).__name__}
        if kind == "radar":
            return {"ok": False, "text": "Weather radar could not open right now.", "error": type(exc).__name__}
        if kind == "radio":
            return {"ok": False, "text": "Radio is not available right now.", "error": type(exc).__name__}
        if kind == "scanner":
            return {"ok": False, "text": "No playable public Pueblo-area scanner feed is available right now.", "error": type(exc).__name__}
        if kind == "show_panel":
            return {"ok": False, "text": "That Show page could not open right now.", "error": type(exc).__name__}
        if kind == "vision":
            return {"ok": False, "text": "I could not look right now: the local hub is unavailable.", "error": type(exc).__name__}
        return {"ok": False, "text": "The local audiobook backend is unavailable right now.", "error": type(exc).__name__}
    return None
