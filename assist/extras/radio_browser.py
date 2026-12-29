"""Radio Browser, public shortwave references and scanner-feed candidate.

Undeployed candidate. Local-only state; Radio Browser uses its public API
without an API key. Tests inject ``ctx['http_get']`` and ``ctx['http_probe']``
so no live network calls are needed. No scanner feed is invented or assumed
lawful: the operator must configure a lawful public feed explicitly.
"""
from __future__ import annotations

import http.cookiejar
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from . import common

FEATURE = "radio_browser"
API_PREFIX = "/api/radio"
PAGE_PATHS = ("/radio", "/radio/")
RADIO_AUTO_RETURN_SECONDS = 180.0
_RADIO_OPENED_AT: dict[str, float] = {}
DEFAULT_BASE = "https://de1.api.radio-browser.info/json"
USER_AGENT = "KayockShow/0.7.0-radio-candidate"
CATEGORIES = [
    ("news", "News", "news"),
    ("public", "Public radio", "public radio"),
    ("jazz", "Jazz", "jazz"),
    ("classical", "Classical", "classical"),
    ("rock", "Rock", "rock"),
    ("talk", "Talk", "talk"),
    ("shortwave", "Shortwave", "shortwave"),
]
DEFAULT_SHORTWAVE = [
    {"id": "kiwisdr-directory", "name": "KiwiSDR public receiver directory", "kind": "link",
     "url": "http://kiwisdr.com/public/",
     "note": "Public web-receiver directory. No bundled audio stream; availability not verified here."},
    {"id": "priyom-reference", "name": "Priyom numbers-station reference", "kind": "link",
     "url": "https://priyom.org/",
     "note": "Public reference and schedule. No bundled audio stream; availability not verified here."},
    {"id": "radio-browser-shortwave", "name": "Radio Browser shortwave stations", "kind": "search",
     "tag": "shortwave", "note": "Searches public internet streams tagged shortwave."},
]
MAX_FAVORITES = 100
BROADCASTIFY_BASE = "https://www.broadcastify.com"
BROADCASTIFY_UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")
DEFAULT_BROADCASTIFY_FEED_ID = "47719"
_SCANNER_PLAYBACK: dict[str, Any] = {"playing": False, "feed_id": None, "feed_name": None,
                                      "started_at": 0.0, "last_error": None}
_SCANNER_STOP_JS = (
    "(function(){var b=document.getElementById('lp-play');"
    "if(b && b.title==='Stop'){try{b.click();}catch(e){}}"
    "Array.from(document.querySelectorAll('audio,video')).forEach(function(a){"
    "try{a.pause(); a.removeAttribute('src'); a.load();}catch(e){}});"
    "return 'stopped';})()"
)
_SCANNER_STATE_JS = (
    "JSON.stringify({href:location.href||'', ready:document.readyState||'',"
    "title:document.title||'', hasPlayer:!!document.getElementById('lp-play'),"
    "status:(((document.getElementById('lp-status')||{}).textContent)||'').trim(),"
    "play:(((document.getElementById('lp-play')||{}).title)||'').trim(),"
    "timer:(((document.getElementById('lp-timer')||{}).textContent)||'').trim(),"
    "account:(((document.querySelector('.portalv2-account-toggle')||{}).textContent)||'').trim(),"
    "opening:typeof window.__kayockScannerOpening,"
    "authModal:!!document.querySelector('input[name=redirect]') && "
    "!!document.querySelector('.listen-modal-close')})"
)


def _cfg(ctx: dict[str, Any]) -> dict[str, Any]:
    return common.section(ctx, "radio_browser")


def _base_url(ctx: dict[str, Any]) -> str:
    raw = str(_cfg(ctx).get("base_url") or DEFAULT_BASE).strip().rstrip("/")
    if not re.match(r"^https?://", raw, re.I):
        return DEFAULT_BASE
    return raw


def _timeout(ctx: dict[str, Any]) -> float:
    try:
        value = float(_cfg(ctx).get("timeout_seconds", 6.0))
    except (TypeError, ValueError):
        value = 6.0
    return max(2.0, min(15.0, value))


def _valid_url(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    url = value.strip()
    if not url or len(url) > 2048 or not re.match(r"^https?://", url, re.I):
        return ""
    try:
        parts = urllib.parse.urlsplit(url)
        if not parts.hostname or parts.username or parts.password:
            return ""
        return url
    except ValueError:
        return ""


def _load_favorites(ctx: dict[str, Any]) -> dict[str, Any]:
    path = common.state_file(ctx, "radio_favorites.json", "KAYOCK_RADIO_FAVORITES")
    raw = common.load_json(path, {})
    out = {"version": 1, "favorites": []}
    if isinstance(raw, dict) and isinstance(raw.get("favorites"), list):
        for item in raw["favorites"]:
            if isinstance(item, dict) and item.get("id") and item.get("name") and _valid_url(item.get("url")):
                out["favorites"].append(item)
    return out


def _save_favorites(ctx: dict[str, Any], data: dict[str, Any]) -> None:
    path = common.state_file(ctx, "radio_favorites.json", "KAYOCK_RADIO_FAVORITES")
    common.save_json(path, data)


def _load_selected(ctx: dict[str, Any]) -> dict[str, Any] | None:
    path = common.state_file(ctx, "radio_selected.json", "KAYOCK_RADIO_SELECTED")
    raw = common.load_json(path, {})
    if not isinstance(raw, dict):
        return None
    url = _valid_url(raw.get("url"))
    if not url:
        return None
    name = common.clean_text(raw.get("name"), 120) or url
    return {"name": name, "url": url}


def _save_selected(ctx: dict[str, Any], name: str, url: str) -> None:
    url = _valid_url(url)
    if not url:
        return
    path = common.state_file(ctx, "radio_selected.json", "KAYOCK_RADIO_SELECTED")
    common.save_json(path, {"version": 1, "name": common.clean_text(name, 120) or url,
                            "url": url, "updated_at": int(time.time())})


def _page_base(ctx: dict[str, Any]) -> str:
    try:
        from . import current_info
        cfg = current_info._display_cfg(ctx)
        base = str(cfg.get("public_url") or "").rstrip("/")
        if base:
            return base
    except Exception:
        pass
    cfg = common.section(ctx, "radio_browser")
    return str(cfg.get("public_url") or "").rstrip("/")


def _station(item: Any) -> dict[str, Any] | None:
    if not isinstance(item, dict):
        return None
    url = _valid_url(item.get("url_resolved")) or _valid_url(item.get("url"))
    name = common.clean_text(item.get("name"), 120)
    if not name or not url:
        return None
    sid = common.clean_text(item.get("stationuuid") or item.get("id"), 80)
    if not sid:
        sid = str(abs(hash((name, url))) % (10 ** 12))
    tags = item.get("tags")
    if isinstance(tags, str):
        tags = [t.strip() for t in tags.split(",") if t.strip()][:12]
    elif not isinstance(tags, list):
        tags = []
    return {
        "id": sid,
        "name": name,
        "url": url,
        "country": common.clean_text(item.get("country"), 80),
        "language": common.clean_text(item.get("language"), 80),
        "tags": [common.clean_text(t, 32) for t in tags if isinstance(t, str)][:12],
        "codec": common.clean_text(item.get("codec"), 20),
        "bitrate": common.clamp_int(item.get("bitrate"), 0, 100000, 0) or None,
        "homepage": _valid_url(item.get("homepage")),
        "favicon": _valid_url(item.get("favicon")),
        "source": "Radio Browser",
    }


def _fetch_json(ctx: dict[str, Any], url: str) -> tuple[Any, str | None]:
    hook = ctx.get("http_get")
    timeout = _timeout(ctx)
    try:
        if callable(hook):
            data = hook(url, timeout)
            if isinstance(data, (bytes, bytearray)):
                data = json.loads(bytes(data).decode("utf-8", "replace"))
            elif isinstance(data, str):
                data = json.loads(data)
            return data, None
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read(1_500_000)
        return json.loads(raw.decode("utf-8", "replace")), None
    except urllib.error.HTTPError as exc:
        return None, f"HTTP {exc.code}"
    except Exception as exc:
        return None, f"{type(exc).__name__}: {str(exc)[:120]}"


def search(ctx: dict[str, Any], q: str = "", country: str = "", tag: str = "", limit: Any = 20) -> dict[str, Any]:
    q = common.clean_text(q, 100)
    country = common.clean_text(country, 80)
    tag = common.clean_text(tag, 40)
    n = common.clamp_int(limit, 1, 50, 20)
    params: dict[str, Any] = {"hidebroken": "true", "limit": str(n), "order": "clickcount", "reverse": "true"}
    if q:
        params["name"] = q
    if country:
        params["country"] = country
    if tag:
        params["tag"] = tag
    url = _base_url(ctx) + "/stations/search?" + urllib.parse.urlencode(params)
    data, err = _fetch_json(ctx, url)
    base = {"ok": False, "feature": FEATURE, "source": "Radio Browser public API", "query": {"q": q, "country": country, "tag": tag, "limit": n}}
    if err is not None:
        return {**base, "error": f"Radio Browser search failed: {err}", "stations": [], "count": 0}
    if not isinstance(data, list):
        return {**base, "error": "Radio Browser returned an unexpected response", "stations": [], "count": 0}
    stations = []
    for item in data:
        st = _station(item)
        if st:
            stations.append(st)
    return {**base, "ok": True, "count": len(stations), "stations": stations, "error": None}


def countries(ctx: dict[str, Any]) -> dict[str, Any]:
    data, err = _fetch_json(ctx, _base_url(ctx) + "/countrycodes")
    base = {"ok": False, "feature": FEATURE, "source": "Radio Browser public API", "countries": []}
    if err is not None:
        return {**base, "error": f"Radio Browser country list failed: {err}"}
    if not isinstance(data, list):
        return {**base, "error": "Radio Browser returned an unexpected country response"}
    out = []
    for row in data:
        if isinstance(row, dict):
            name = common.clean_text(row.get("name"), 100)
            code = common.clean_text(row.get("iso_3166_1") or row.get("code"), 8)
            if name:
                out.append({"name": name, "code": code})
    out.sort(key=lambda r: r["name"].lower())
    return {**base, "ok": True, "countries": out, "count": len(out), "error": None}


def categories() -> dict[str, Any]:
    return {"ok": True, "feature": FEATURE, "categories": [
        {"id": i, "title": title, "tag": tag} for i, title, tag in CATEGORIES
    ]}


def favorites(ctx: dict[str, Any]) -> dict[str, Any]:
    data = _load_favorites(ctx)
    return {"ok": True, "feature": FEATURE, "local_only": True, "count": len(data["favorites"]), "favorites": data["favorites"]}


def add_favorite(ctx: dict[str, Any], body: Any) -> dict[str, Any]:
    raw = body.get("station") if isinstance(body, dict) and isinstance(body.get("station"), dict) else body
    st = _station(raw) if isinstance(raw, dict) else None
    if st is None:
        return {"ok": False, "feature": FEATURE, "error": "station name and an http(s) stream URL are required"}
    data = _load_favorites(ctx)
    existing = next((x for x in data["favorites"] if x.get("id") == st["id"] or x.get("url") == st["url"]), None)
    if existing:
        existing.update(st)
        return {"ok": True, "feature": FEATURE, "added": False, "updated": True, "favorite": existing, **favorites(ctx)}
    if len(data["favorites"]) >= MAX_FAVORITES:
        return {"ok": False, "feature": FEATURE, "error": f"favorites limit is {MAX_FAVORITES}"}
    data["favorites"].append(st)
    _save_favorites(ctx, data)
    return {"ok": True, "feature": FEATURE, "added": True, "updated": False, "favorite": st, **favorites(ctx)}


def remove_favorite(ctx: dict[str, Any], body: Any) -> dict[str, Any]:
    if not isinstance(body, dict):
        return {"ok": False, "feature": FEATURE, "error": "favorite id or URL is required"}
    ident = common.clean_text(body.get("id") or body.get("stationuuid"), 80)
    url = common.clean_text(body.get("url"), 2048)
    if not ident and not url:
        return {"ok": False, "feature": FEATURE, "error": "favorite id or URL is required"}
    data = _load_favorites(ctx)
    kept = [x for x in data["favorites"] if not ((ident and x.get("id") == ident) or (url and x.get("url") == url))]
    removed = len(data["favorites"]) - len(kept)
    data["favorites"] = kept
    if removed:
        _save_favorites(ctx, data)
    return {"ok": True, "feature": FEATURE, "removed": removed, **favorites(ctx)}


def _probe_url(ctx: dict[str, Any], url: str) -> tuple[bool | None, str | None]:
    url = _valid_url(url)
    if not url:
        return False, "invalid or non-http(s) URL"
    hook = ctx.get("http_probe")
    timeout = _timeout(ctx)
    try:
        if callable(hook):
            res = hook(url, timeout)
            if isinstance(res, dict):
                return bool(res.get("ok")), (None if res.get("ok") else str(res.get("error") or "probe failed")[:120])
            if isinstance(res, (tuple, list)) and len(res) >= 1:
                return bool(res[0]), (None if res[0] else (str(res[1])[:120] if len(res) > 1 and res[1] else "probe failed"))
            return bool(res), (None if res else "probe failed")
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT}, method="HEAD")
        try:
            with opener.open(req, timeout=timeout) as resp:
                return 200 <= int(resp.status) < 400, None
        except urllib.error.HTTPError as exc:
            if exc.code not in (405, 501):
                return False, f"HTTP {exc.code}"
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Range": "bytes=0-0"})
        with opener.open(req, timeout=timeout) as resp:
            return 200 <= int(resp.status) < 400, None
    except Exception as exc:
        return False, f"{type(exc).__name__}: {str(exc)[:120]}"


def shortwave_options(ctx: dict[str, Any], probe: bool = False) -> dict[str, Any]:
    cfg = _cfg(ctx)
    raw = cfg.get("shortwave_options") if isinstance(cfg.get("shortwave_options"), list) else DEFAULT_SHORTWAVE
    out = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        oid = common.clean_text(item.get("id"), 48).lower()
        name = common.clean_text(item.get("name"), 100)
        if not oid or not name:
            continue
        kind = "search" if item.get("kind") == "search" else "link"
        row = {"id": oid, "name": name, "kind": kind, "url": _valid_url(item.get("url")) or None,
               "tag": common.clean_text(item.get("tag"), 40) or None,
               "note": common.clean_text(item.get("note"), 180) or "Public reference; availability not verified.",
               "bundled_stream": False, "stream_verified": False,
               "reachable": None, "status": "reference_link" if kind == "link" else "search_link"}
        if probe and kind == "link" and row["url"]:
            ok, err = _probe_url(ctx, row["url"])
            row["reachable"] = ok
            row["status"] = "reference_link_reachable" if ok else "unreachable"
            row["error"] = err
        out.append(row)
    return {"ok": True, "feature": FEATURE, "local_only": True, "verified_audio_stream": False,
            "note": "Shortwave and numbers-station entries are public references or search links; no audio stream is bundled or verified.",
            "options": out, "count": len(out)}


def _text_list(value: Any, limit: int = 12) -> list[str]:
    if not isinstance(value, list):
        return []
    out = []
    for item in value:
        text = common.clean_text(item, 120)
        if text:
            out.append(text)
        if len(out) >= limit:
            break
    return out


def scanner_feeds(ctx: dict[str, Any], probe: bool = False) -> dict[str, Any]:
    raw = _cfg(ctx).get("scanner_feeds")
    rows = []
    if isinstance(raw, list):
        for item in raw:
            if not isinstance(item, dict):
                continue
            fid = common.clean_text(item.get("id"), 60).lower()
            name = common.clean_text(item.get("name"), 120)
            page_url = _valid_url(item.get("page_url")) or _valid_url(item.get("url"))
            direct_url = _valid_url(item.get("direct_stream_url"))
            lawful = item.get("lawful_public") is True
            if not fid or not name or not page_url:
                continue
            row = {
                "id": fid, "name": name, "url": page_url, "page_url": page_url,
                "direct_stream_url": direct_url or "", "direct_stream_configured": bool(direct_url),
                "lawful_public_declared": lawful,
                "coverage": _text_list(item.get("coverage")),
                "encrypted_unavailable": _text_list(item.get("encrypted_unavailable")),
                "reachable": None, "page_verified": False,
                "verified": False, "stream_verified": False, "direct_stream_available": False,
                "status": ("public_page_listed_no_direct_stream" if lawful and not direct_url
                           else "unverified" if lawful else "not_declared_lawful_public"),
                "note": common.clean_text(item.get("note"), 500) or (
                    "Public feed page listing. No direct unauthenticated audio stream is configured."),
                "requires_signin": bool(lawful and "broadcastify.com" in page_url.lower()),
                "playback_method": ("Broadcastify live listening session with the owner's sign-in"
                                    if "broadcastify.com" in page_url.lower() else "direct stream"),
            }
            if probe:
                if not lawful:
                    row["status"] = "not_declared_lawful_public"
                else:
                    ok, err = _probe_url(ctx, page_url)
                    row["reachable"] = ok
                    row["page_verified"] = bool(ok)
                    if err:
                        row["error"] = err
                    if direct_url:
                        dok, derr = _probe_url(ctx, direct_url)
                        row["stream_verified"] = bool(dok)
                        row["direct_stream_available"] = bool(dok)
                        if dok:
                            row["verified"] = True
                            row["status"] = "public_page_online_direct_stream_reachable" if ok else "direct_stream_reachable"
                        elif ok:
                            row["status"] = "public_page_online_stream_unavailable"
                            row["stream_error"] = derr
                        else:
                            row["status"] = "unavailable"
                    else:
                        row["status"] = "public_page_online_no_direct_stream" if ok else "unavailable"
            rows.append(row)
    page_verified = bool(rows) and all(bool(r.get("page_verified")) for r in rows)
    direct_verified = any(bool(r.get("direct_stream_available")) for r in rows)
    if not rows:
        disclaimer = ("No Pueblo-area public scanner feed is configured. No public feed is invented or claimed available.")
    elif direct_verified:
        disclaimer = ("A configured lawful public scanner feed has a reachable direct stream. "
                      "Pueblo Police and Fire encrypted channels remain unavailable.")
    else:
        disclaimer = ("Pueblo County Public Safety (Broadcastify 47719) plays through Broadcastify's live "
                      "listening session with the owner's free Broadcastify sign-in. No paid subscription is used. "
                      "City of Pueblo Police and Fire channels are encrypted and unavailable.")
    return {"ok": True, "feature": FEATURE, "local_only": True, "configured": bool(rows),
            "verified": page_verified if probe else False,
            "page_verified": page_verified, "direct_stream_verified": direct_verified,
            "playable_count": sum(1 for r in rows if r.get("direct_stream_available")),
            "probe_requested": bool(probe), "feeds": rows, "count": len(rows),
            "disclaimer": disclaimer}


def playback_info(ctx: dict[str, Any]) -> dict[str, Any]:
    cfg = _cfg(ctx)
    enabled = bool(cfg.get("playback_enabled", False))
    mp = str(cfg.get("media_player") or (ctx.get("config") or {}).get("echo_media_player") or "").strip()
    available = enabled and bool(mp)
    existing = None
    fn = ctx.get("playback_status")
    if callable(fn):
        try:
            existing = fn()
        except Exception:
            existing = None
    return {"ok": True, "feature": FEATURE, "available": available, "enabled": enabled,
            "media_player": mp or None, "engine": "existing Home Assistant media player",
            "started": False, "hardware_qualified": False, "existing_playback": existing,
            "reason": None if available else "Radio stream playback is not enabled in this candidate; no audio stream was started."}


def play_station(ctx: dict[str, Any], body: Any) -> tuple[int, dict[str, Any]]:
    info = playback_info(ctx)
    if not info["available"]:
        return 403, {"ok": False, "feature": FEATURE, "available": False, "started": False,
                     "error": info["reason"]}
    url = _valid_url((body or {}).get("url")) if isinstance(body, dict) else ""
    if not url:
        return 400, {"ok": False, "feature": FEATURE, "started": False, "error": "an http(s) stream URL is required"}
    post = ctx.get("ha_post")
    if not callable(post):
        return 502, {"ok": False, "feature": FEATURE, "started": False, "error": "Home Assistant helper is unavailable"}
    try:
        post("/api/services/media_player/play_media", {
            "entity_id": info["media_player"],
            "media_content_id": url,
            "media_content_type": "music",
        }, timeout=8)
    except Exception as exc:
        return 502, {"ok": False, "feature": FEATURE, "started": False,
                     "error": f"stream playback request failed: {type(exc).__name__}: {str(exc)[:120]}"}
    name = ""
    if isinstance(body, dict):
        name = common.clean_text(body.get("name") or body.get("station"), 120)
    if not name:
        for fav in _load_favorites(ctx).get("favorites", []):
            if _valid_url(fav.get("url")) == url:
                name = common.clean_text(fav.get("name"), 120)
                break
    if not name:
        try:
            name = urllib.parse.urlsplit(url).hostname or url
        except Exception:
            name = url
    _save_selected(ctx, name, url)
    return 200, {"ok": True, "feature": FEATURE, "started": True, "media_player": info["media_player"],
                 "url": url, "station": name, "selected": {"name": name, "url": url},
                 "hardware_qualified": False,
                 "note": "Sent to the existing Home Assistant media player; actual audio was not verified by this candidate."}


def stop_station(ctx: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    info = playback_info(ctx)
    if not info["available"]:
        return 200, {"ok": True, "feature": FEATURE, "stopped": False, "available": False,
                     "note": "Radio stream playback is not enabled in this candidate; nothing was started."}
    post = ctx.get("ha_post")
    if not callable(post):
        return 502, {"ok": False, "feature": FEATURE, "stopped": False, "error": "Home Assistant helper is unavailable"}
    try:
        post("/api/services/media_player/media_stop", {"entity_id": info["media_player"]}, timeout=8)
    except Exception as exc:
        return 502, {"ok": False, "feature": FEATURE, "stopped": False, "error": f"{type(exc).__name__}: {str(exc)[:120]}"}
    return 200, {"ok": True, "feature": FEATURE, "stopped": True, "media_player": info["media_player"]}


def open_radio_page(ctx: dict[str, Any]) -> dict[str, Any]:
    base = _page_base(ctx)
    if not base:
        return {"ok": False, "error": "public_url is not configured"}
    try:
        from . import standby_clock
        res = standby_clock.show_special_page(ctx, base + "/radio", reason="radio_page")
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    if isinstance(res, dict) and res.get("ok"):
        _RADIO_OPENED_AT["default"] = time.time()
        return res
    return res if isinstance(res, dict) else {"ok": False, "error": "show failed"}


def voice_radio(ctx: dict[str, Any], action: str = "open") -> str:
    action = str(action or "open").strip().lower()
    if action in ("play", "resume"):
        selected = _load_selected(ctx)
        if selected:
            code, res = play_station(ctx, selected)
            if code == 200 and res.get("ok"):
                return f"Playing {selected['name']}."
            opened = open_radio_page(ctx)
            if opened.get("ok"):
                return f"I could not resume {selected['name']}, so I opened the radio page."
            return f"I could not resume {selected['name']}, and the radio page could not open right now."
    opened = open_radio_page(ctx)
    if opened.get("ok"):
        return "Opening radio."
    return "Radio could not open right now."


def _bfy_cfg(ctx: dict[str, Any]) -> dict[str, Any]:
    return common.section(ctx, "broadcastify")


def _bfy_feed_id(ctx: dict[str, Any]) -> str:
    raw = _bfy_cfg(ctx).get("feed_id")
    digits = re.sub(r"\D", "", str(raw or ""))[:12]
    return digits or DEFAULT_BROADCASTIFY_FEED_ID


def _bfy_timeout(ctx: dict[str, Any]) -> float:
    try:
        value = float(_bfy_cfg(ctx).get("timeout_seconds", 15.0))
    except (TypeError, ValueError):
        value = 15.0
    return max(5.0, min(30.0, value))


def _bfy_session_path(ctx: dict[str, Any]) -> Path:
    if os.environ.get("KAYOCK_BROADCASTIFY_SESSION"):
        return Path(os.environ["KAYOCK_BROADCASTIFY_SESSION"]).expanduser()
    raw = str(_bfy_cfg(ctx).get("session_file") or "").strip()
    if raw:
        return Path(raw).expanduser()
    return Path.home() / ".config" / "echo-show-assist" / "broadcastify-session.json"


def _bfy_load_cookies(ctx: dict[str, Any]) -> tuple[list[dict[str, Any]], int | None]:
    path = _bfy_session_path(ctx)
    raw = common.load_json(path, {})
    if not isinstance(raw, dict) or not isinstance(raw.get("cookies"), list):
        return [], None
    now = time.time()
    out: list[dict[str, Any]] = []
    for item in raw["cookies"]:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "")
        value = str(item.get("value") or "")
        domain = str(item.get("domain") or "")
        if not name or domain.lower().find("broadcastify.com") == -1:
            continue
        try:
            expires = int(item.get("expires") or 0)
        except (TypeError, ValueError):
            expires = 0
        if expires and expires < now:
            continue
        out.append({
            "name": name, "value": value, "domain": domain,
            "domain_initial_dot": bool(item.get("domain_initial_dot")),
            "path": str(item.get("path") or "/"), "secure": bool(item.get("secure")),
            "expires": expires,
        })
    try:
        updated = int(raw.get("updated_at") or 0) or None
    except (TypeError, ValueError):
        updated = None
    return out, updated


def _bfy_opener(cookies: list[dict[str, Any]]) -> tuple[Any, http.cookiejar.CookieJar]:
    jar = http.cookiejar.CookieJar()
    for item in cookies:
        expires = int(item.get("expires") or 0)
        ck = http.cookiejar.Cookie(
            version=0, name=item["name"], value=item.get("value", ""),
            port=None, port_specified=False, domain=item.get("domain", ""),
            domain_specified=bool(item.get("domain")),
            domain_initial_dot=bool(item.get("domain_initial_dot")),
            path=item.get("path") or "/", path_specified=True,
            secure=bool(item.get("secure")), expires=(expires or None),
            discard=not bool(expires), comment=None, comment_url=None, rest={}, rfc2109=False)
        jar.set_cookie(ck)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                         urllib.request.HTTPCookieProcessor(jar))
    return opener, jar


def _bfy_save_cookies(ctx: dict[str, Any], jar: http.cookiejar.CookieJar) -> int:
    cookies: list[dict[str, Any]] = []
    for c in jar:
        if "broadcastify.com" not in (c.domain or "").lower():
            continue
        cookies.append({
            "name": c.name, "value": c.value, "domain": c.domain,
            "domain_initial_dot": bool(c.domain_initial_dot),
            "path": c.path or "/", "secure": bool(c.secure),
            "expires": int(c.expires) if c.expires else 0,
        })
    if not cookies:
        return 0
    common.save_json(_bfy_session_path(ctx), {
        "version": 1, "updated_at": int(time.time()), "cookies": cookies,
    })
    return len(cookies)


def _bfy_http(opener: Any, method: str, url: str, data: bytes | None = None,
              headers: dict[str, str] | None = None, timeout: float = 15.0
              ) -> tuple[int, bytes, str | None]:
    hdrs = {"User-Agent": BROADCASTIFY_UA,
            "Accept": "application/json, text/html;q=0.9, */*;q=0.8"}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with opener.open(req, timeout=timeout) as resp:
            return int(resp.status), resp.read(65536), None
    except urllib.error.HTTPError as exc:
        try:
            raw = exc.read(8192)
        except Exception:
            raw = b""
        return int(exc.code), raw, None
    except Exception as exc:
        return 0, b"", f"{type(exc).__name__}: {str(exc)[:120]}"


def _scanner_primary(ctx: dict[str, Any]) -> dict[str, Any]:
    feed_id = _bfy_feed_id(ctx)
    raw = _cfg(ctx).get("scanner_feeds")
    rows = [x for x in raw if isinstance(x, dict)] if isinstance(raw, list) else []
    chosen = None
    for item in rows:
        if feed_id and feed_id in str(item.get("id") or ""):
            chosen = item
            break
    if chosen is None and rows:
        chosen = rows[0]
    if not isinstance(chosen, dict):
        chosen = {}
    name = common.clean_text(chosen.get("name"), 120) or "Pueblo County Public Safety"
    short = re.sub(r"\s*\([^)]*Broadcastify[^)]*\)\s*$", "", name).strip() or name
    return {
        "id": common.clean_text(chosen.get("id"), 80) or ("broadcastify-" + feed_id),
        "name": name, "short_name": short,
        "feed_id": feed_id,
        "page_url": _valid_url(chosen.get("page_url")) or f"{BROADCASTIFY_BASE}/listen/feed/{feed_id}",
        "coverage": _text_list(chosen.get("coverage")),
        "encrypted_unavailable": _text_list(chosen.get("encrypted_unavailable")),
    }


def _bfy_mint_stream(ctx: dict[str, Any]) -> tuple[str, str | None, bool]:
    """Return (stream_url, error, needs_signin) from the Broadcastify session."""
    cookies, _updated = _bfy_load_cookies(ctx)
    if not cookies:
        return "", "Broadcastify sign-in is required.", True
    opener, jar = _bfy_opener(cookies)
    feed_id = _bfy_feed_id(ctx)
    referer = f"{BROADCASTIFY_BASE}/listen/feed/{feed_id}"
    status, raw, err = _bfy_http(
        opener, "POST", f"{BROADCASTIFY_BASE}/listen/session/?feedId={feed_id}", data=b"",
        headers={"Referer": referer, "Origin": BROADCASTIFY_BASE,
                 "Accept": "application/json", "X-Requested-With": "XMLHttpRequest"},
        timeout=_bfy_timeout(ctx))
    if err:
        return "", "Broadcastify session request failed.", False
    if status in (401, 403):
        return "", "Broadcastify sign-in is required.", True
    if status != 200:
        return "", f"Broadcastify session request returned HTTP {status}.", False
    try:
        obj = json.loads(raw.decode("utf-8", "replace"))
    except Exception:
        return "", "Broadcastify returned an unexpected session response.", False
    url = str(obj.get("url") or "") if isinstance(obj, dict) else ""
    if not _valid_url(url) or not url.startswith("https://"):
        return "", "Broadcastify returned no playable stream.", False
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    if host != "broadcastify.com" and not host.endswith(".broadcastify.com"):
        return "", "Broadcastify returned an unexpected stream host.", False
    try:
        _bfy_save_cookies(ctx, jar)
    except Exception:
        pass
    return url, None, False


def scanner_signin_status(ctx: dict[str, Any]) -> dict[str, Any]:
    cookies, updated = _bfy_load_cookies(ctx)
    feed = _scanner_primary(ctx)
    ha_state = ""
    fn = ctx.get("playback_status")
    if callable(fn):
        try:
            st = fn()
            if isinstance(st, dict):
                ha_state = str(st.get("ha_media_state") or "")
        except Exception:
            ha_state = ""
    playing = bool(_SCANNER_PLAYBACK.get("playing"))
    return {
        "ok": True, "feature": FEATURE, "signed_in": bool(cookies),
        "session_saved": bool(cookies), "cookie_count": len(cookies),
        "session_updated_at": updated,
        "signin_url": (_page_base(ctx) + "/radio/scanner-signin") if _page_base(ctx) else "/radio/scanner-signin",
        "feed": feed, "playing": playing,
        "ha_media_state": ha_state or None,
        "started_at": _SCANNER_PLAYBACK.get("started_at") or None,
        "last_error": _SCANNER_PLAYBACK.get("last_error"),
        "playback_method": "Broadcastify web player in the Show browser (supported free listening)",
        "paid_subscription_used": False,
        "live_audio_url_used": False,
        "encrypted_unavailable": feed["encrypted_unavailable"],
        "note": "Plays through Broadcastify's own web player on the Show using the signed-in Broadcastify session. Broadcastify blocks direct programmatic audio access (HTTP 403), so no stream URL is fetched or stored. Pueblo city police and fire remain encrypted and unavailable.",
    }


def scanner_signin(ctx: dict[str, Any], username: Any, password: Any) -> tuple[int, dict[str, Any]]:
    user = str(username or "").strip()
    secret = str(password or "")
    if not user or not secret:
        return 400, {"ok": False, "signed_in": False,
                     "error": "Enter your Broadcastify username or email and password."}
    if len(user) > 200 or len(secret) > 512:
        return 400, {"ok": False, "signed_in": False,
                     "error": "Broadcastify username or password is too long."}
    timeout = _bfy_timeout(ctx)
    opener, jar = _bfy_opener([])
    _bfy_http(opener, "GET", BROADCASTIFY_BASE + "/login/",
              headers={"Accept": "text/html,application/xhtml+xml"}, timeout=timeout)
    form = urllib.parse.urlencode({"username": user, "password": secret,
                                   "action": "auth", "redirect": BROADCASTIFY_BASE + "/"}).encode("utf-8")
    status, _raw, err = _bfy_http(
        opener, "POST", BROADCASTIFY_BASE + "/login/", data=form,
        headers={"Content-Type": "application/x-www-form-urlencoded",
                 "Referer": BROADCASTIFY_BASE + "/login/", "Origin": BROADCASTIFY_BASE,
                 "Accept": "text/html,application/xhtml+xml"}, timeout=timeout)
    if err:
        return 502, {"ok": False, "signed_in": False,
                     "error": "Could not reach Broadcastify to sign in."}
    feed_id = _bfy_feed_id(ctx)
    s_status, s_raw, s_err = _bfy_http(
        opener, "POST", f"{BROADCASTIFY_BASE}/listen/session/?feedId={feed_id}", data=b"",
        headers={"Referer": f"{BROADCASTIFY_BASE}/listen/feed/{feed_id}",
                 "Origin": BROADCASTIFY_BASE, "Accept": "application/json",
                 "X-Requested-With": "XMLHttpRequest"}, timeout=timeout)
    ok = False
    if not s_err and s_status == 200:
        try:
            obj = json.loads(s_raw.decode("utf-8", "replace"))
            url = str(obj.get("url") or "") if isinstance(obj, dict) else ""
            ok = bool(_valid_url(url) and url.startswith("https://"))
        except Exception:
            ok = False
    if not ok:
        return 401, {"ok": False, "signed_in": False,
                     "error": "Broadcastify sign-in did not complete. Check your username or email and password."}
    saved = _bfy_save_cookies(ctx, jar)
    if saved <= 0:
        return 502, {"ok": False, "signed_in": False,
                     "error": "Broadcastify did not return a saved session."}
    return 200, {"ok": True, "signed_in": True, "cookies_saved": saved,
                 "message": "Signed in to Broadcastify. The county scanner is ready."}


def scanner_signout(ctx: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    path = _bfy_session_path(ctx)
    try:
        path.unlink(missing_ok=True)
    except OSError as exc:
        return 500, {"ok": False, "error": f"Could not clear session: {type(exc).__name__}"}
    _SCANNER_PLAYBACK.update({"playing": False, "feed_id": None, "feed_name": None,
                              "started_at": 0.0, "last_error": None})
    return 200, {"ok": True, "signed_in": False, "message": "Signed out of Broadcastify on this hub."}


def _kiosk_eval(ctx: dict[str, Any], code: str) -> Any:
    try:
        from . import current_info
        res = current_info._kiosk_command(ctx, "evalJs", {"code": code})
    except Exception:
        return None
    if not isinstance(res, dict) or not res.get("ok"):
        return None
    return res.get("data")


def _scanner_state(ctx: dict[str, Any]) -> dict[str, Any]:
    data = _kiosk_eval(ctx, _SCANNER_STATE_JS)
    if isinstance(data, str):
        try:
            parsed = json.loads(data)
        except Exception:
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return data if isinstance(data, dict) else {}


def _wait_scanner_player(ctx: dict[str, Any], timeout: float = 22.0) -> dict[str, Any]:
    deadline = time.time() + timeout
    last: dict[str, Any] = {}
    while time.time() < deadline:
        st = _scanner_state(ctx)
        if st:
            last = st
            if (st.get("opening") != "number" and st.get("hasPlayer")
                    and st.get("ready") in ("interactive", "complete")
                    and str(st.get("href") or "").find("broadcastify.com") != -1):
                return st
        time.sleep(0.6)
    return last


def _sync_show_browser_cookie(ctx: dict[str, Any]) -> bool:
    cookies, _updated = _bfy_load_cookies(ctx)
    if not cookies:
        return False
    item = cookies[0]
    name = str(item.get("name") or "")
    value = str(item.get("value") or "")
    if not name or not value or not re.match(r"^[A-Za-z0-9_.-]+$", name):
        return False
    if not re.match(r"^[A-Za-z0-9._~+/=-]+$", value):
        return False
    try:
        expires = int(item.get("expires") or 0)
    except (TypeError, ValueError):
        expires = 0
    max_age = max(60, expires - int(time.time())) if expires else 86400
    cookie_text = f"{name}={value}; path=/; domain=.broadcastify.com; secure; max-age={max_age}"
    code = "(function(){document.cookie=" + json.dumps(cookie_text) + "; return 'cookie-set';})()"
    return _kiosk_eval(ctx, code) == "cookie-set"


def play_scanner(ctx: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """Play feed 47719 through Broadcastify's own web player in the Show browser."""
    feed = _scanner_primary(ctx)
    try:
        from . import current_info
        cfg = current_info._display_cfg(ctx)
    except Exception:
        cfg = {"enabled": False}
    if not cfg.get("enabled") or not cfg.get("kiosk_url"):
        return 503, {"ok": False, "started": False, "feed": feed,
                     "error": "The Show browser is not available."}
    try:
        from . import standby_clock
        standby_clock._warm_resume_kiosk(ctx)
    except Exception:
        pass
    try:
        current_info._kiosk_command(ctx, "keepScreenAwake", {"enabled": True})
        current_info._kiosk_command(ctx, "hideOverlayPage", {})
        try:
            current_info._kiosk_command(ctx, "evalJs",
                                       {"code": "window.__kayockScannerOpening=1; 'ok'"})
        except Exception:
            pass
        current_info._kiosk_command(ctx, "loadUrl", {"url": feed["page_url"]})
    except Exception as exc:
        _SCANNER_PLAYBACK.update({"playing": False, "last_error": f"open failed: {type(exc).__name__}"})
        return 502, {"ok": False, "started": False, "feed": feed,
                     "error": "Could not open Broadcastify on the Show."}
    st = _wait_scanner_player(ctx, 22.0)
    if not st.get("hasPlayer") or st.get("opening") == "number":
        _SCANNER_PLAYBACK.update({"playing": False, "last_error": "Broadcastify page did not load"})
        return 502, {"ok": False, "started": False, "feed": feed,
                     "error": "Broadcastify did not load on the Show.",
                     "signin_url": scanner_signin_status(ctx).get("signin_url")}
    account = str(st.get("account") or "")
    signed_hint = bool(account) and not re.match(r"^(log\s*in|sign\s*in|login|account|mybcfy)$", account, re.I)
    if not signed_hint and _sync_show_browser_cookie(ctx):
        try:
            current_info._kiosk_command(ctx, "reload", {})
        except Exception:
            pass
        time.sleep(1.0)
        st = _wait_scanner_player(ctx, 20.0) or st
    clicked = _kiosk_eval(ctx, (
        "(function(){var b=document.getElementById('lp-play');if(!b)return 'no-player';"
        "if(b.title==='Stop')return 'already-playing';b.click();return 'clicked';})()"))
    if clicked not in ("clicked", "already-playing"):
        _SCANNER_PLAYBACK.update({"playing": False, "last_error": "play control unavailable"})
        return 502, {"ok": False, "started": False, "feed": feed,
                     "error": "The Broadcastify play control is not available on the Show."}
    last: dict[str, Any] = st
    deadline = time.time() + 20.0
    while time.time() < deadline:
        cur = _scanner_state(ctx)
        if cur:
            last = cur
        if str(last.get("play") or "") == "Stop":
            break
        if last.get("authModal"):
            _SCANNER_PLAYBACK.update({"playing": False, "last_error": "sign-in required on Show"})
            return 401, {"ok": False, "started": False, "needs_signin": True,
                         "error": "Broadcastify sign-in is required on the Show.",
                         "signin_url": scanner_signin_status(ctx).get("signin_url"), "feed": feed}
        time.sleep(0.9)
    if str(last.get("play") or "") != "Stop":
        _SCANNER_PLAYBACK.update({"playing": False, "last_error": "Broadcastify playback did not start"})
        return 502, {"ok": False, "started": False, "feed": feed,
                     "error": "Broadcastify did not start playback on the Show."}
    try:
        from . import standby_clock
        standby_clock.mark_special_page_active(ctx, "scanner_player")
    except Exception:
        pass
    _SCANNER_PLAYBACK.update({"playing": True, "feed_id": feed["id"], "feed_name": feed["name"],
                              "started_at": time.time(), "last_error": None})
    return 200, {"ok": True, "feature": FEATURE, "started": True, "feed": feed,
                 "playback_method": "Broadcastify web player in the Show browser (supported free listening)",
                 "paid_subscription_used": False, "live_audio_url_used": False,
                 "web_player_status": last.get("status"), "web_player_started": True,
                 "hardware_qualified": False,
                 "encrypted_unavailable": feed["encrypted_unavailable"],
                 "note": "Playing in Broadcastify's own web player on the Show. Encrypted Pueblo city police and fire channels remain unavailable."}


def close_scanner(ctx: dict[str, Any]) -> dict[str, Any]:
    """Stop the Broadcastify web player in the Show browser and restore its start page."""
    was = bool(_SCANNER_PLAYBACK.get("playing"))
    try:
        from . import current_info
        try:
            current_info._kiosk_command(ctx, "evalJs", {"code": _SCANNER_STOP_JS})
        except Exception:
            pass
        try:
            cur = current_info._kiosk_command(ctx, "getDashboardState", {})
            data = cur.get("data") if isinstance(cur, dict) else {}
            url = str((data or {}).get("currentUrl") or "")
            if was or "broadcastify.com" in url.lower():
                current_info._kiosk_command(ctx, "loadStartUrl", {})
        except Exception:
            pass
    except Exception:
        pass
    _SCANNER_PLAYBACK.update({"playing": False, "started_at": 0.0, "last_error": None})
    try:
        from . import standby_clock
        standby_clock.clear_special_page(ctx, "scanner_player")
    except Exception:
        pass
    return {"ok": True, "stopped": True, "was_playing": was}


def stop_scanner(ctx: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    res = close_scanner(ctx)
    try:
        post = ctx.get("ha_post")
        info = playback_info(ctx)
        if callable(post) and info.get("media_player"):
            post("/api/services/media_player/media_stop", {"entity_id": info["media_player"]}, timeout=2)
    except Exception:
        pass
    try:
        from . import standby_clock
        standby_clock.kiosk_restore(ctx)
    except Exception:
        pass
    return 200, {"ok": True, "feature": FEATURE, "stopped": True,
                 "was_playing": bool(res.get("was_playing"))}


def _open_scanner_signin(ctx: dict[str, Any]) -> bool:
    base = _page_base(ctx)
    if not base:
        return False
    try:
        from . import standby_clock
        res = standby_clock.show_special_page(ctx, base + "/radio/scanner-signin", reason="scanner_signin")
        return bool(isinstance(res, dict) and res.get("ok"))
    except Exception:
        return False


def _close_scanner_signin_if_open(ctx: dict[str, Any]) -> None:
    try:
        from . import standby_clock
        rt = standby_clock.get_runtime(ctx)
        if rt.get("special_page") == "scanner_signin":
            standby_clock.return_to_standby(ctx, reason="scanner_signin_done")
    except Exception:
        pass


def voice_scanner(ctx: dict[str, Any]) -> str:
    feed = _scanner_primary(ctx)
    code, res = play_scanner(ctx)
    if code == 200 and res.get("ok"):
        return f"Playing {feed['short_name']} on the county scanner."
    if res.get("needs_signin"):
        if _open_scanner_signin(ctx):
            return "Broadcastify needs a sign-in. I opened the scanner sign-in page on the Show."
        return "Broadcastify needs a sign-in. Open the Kayock scanner sign-in page, then ask again."
    return "The county scanner could not start right now. Pueblo Police and Fire are encrypted and unavailable."


def tick(ctx: dict[str, Any]) -> None:
    """Return to the normal clock after the radio page has been open for a while."""
    try:
        from . import standby_clock
        rt = standby_clock.get_runtime(ctx)
        if rt.get("special_page") != "radio_page" or not rt.get("visible"):
            _RADIO_OPENED_AT.pop("default", None)
            return
        opened = _RADIO_OPENED_AT.get("default")
        now = time.time()
        if opened is None:
            _RADIO_OPENED_AT["default"] = now
            return
        if now - opened >= RADIO_AUTO_RETURN_SECONDS:
            _RADIO_OPENED_AT.pop("default", None)
            standby_clock.return_to_standby(ctx, reason="radio_page_done")
    except Exception:
        pass


def scanner_signin_html() -> str:
    return """<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>
<meta name='viewport' content='width=device-width,initial-scale=1'>
<title>Kayock Scanner Sign-In</title>
<style>body{margin:0;padding:18px;background:#06141c;color:#dff8ff;font:15px/1.4 system-ui,sans-serif}
h1{font-size:24px;margin:0 0 8px}h2{font-size:17px;color:#ffc45c;margin:16px 0 6px}
label{display:block;margin:10px 0 3px;color:#b9d3e2;font-size:13px}
input{font:inherit;padding:9px;width:100%;max-width:360px;box-sizing:border-box;background:#0c2330;color:#e8f4ff;border:1px solid #2d566d;border-radius:4px}
button{font:inherit;padding:9px 14px;margin:8px 4px 0 0;background:#0c2330;color:#e8f4ff;border:1px solid #2d566d;border-radius:4px;cursor:pointer}
button:hover{background:#16405a}.muted{color:#9db0c3;font-size:12px}
.status{border:1px solid #21485c;background:#0a1d2a;padding:8px;margin:8px 0;font-size:13px;white-space:pre-wrap}
.ok{border-color:#2c7a4b}.err{border-color:#8a3d3d}
a{color:#ffc45c}</style></head><body>
<h1>Broadcastify Scanner Sign-In</h1>
<p class='muted'>Sign in with your own Broadcastify account to play Pueblo County Public Safety (feed 47719). This page is local to your Kayock hub and sends the sign-in only to Broadcastify. Your password is not stored. Only a protected session cookie is saved on this hub. No paid subscription is used.</p>
<div id='status' class='status'>Checking status…</div>
<form id='signinForm' autocomplete='on'>
<label for='username'>Broadcastify username or email</label>
<input id='username' name='username' type='text' autocomplete='username' maxlength='200' required>
<label for='password'>Broadcastify password</label>
<input id='password' name='password' type='password' autocomplete='current-password' maxlength='512' required>
<button id='signinBtn' type='submit'>Sign in</button>
<button id='signoutBtn' type='button'>Sign out on this hub</button>
</form>
<p class='muted'>After sign-in, say &ldquo;Echo, play the local radio scanner&rdquo; or press Play on the <a href='/radio'>Radio</a> page. Say &ldquo;Echo, stop&rdquo; to stop the scanner. City of Pueblo Police and Fire channels are encrypted and unavailable.</p>
<script>
const $=id=>document.getElementById(id);
async function refresh(){try{const d=await fetch('/api/radio/scanner/status',{cache:'no-store'}).then(r=>r.json());const s=$('status');s.className='status '+(d.signed_in?'ok':'');s.textContent=d.signed_in?('Signed in to Broadcastify. '+(d.playing?'Scanner is playing.':'County feed 47719 is ready.')):'Not signed in. Enter your Broadcastify account to enable the county scanner.';}catch(e){$('status').textContent='Status unavailable: '+e.message;}}
$('signinForm').addEventListener('submit',async function(ev){ev.preventDefault();const u=$('username').value.trim();const p=$('password').value;if(!u||!p){return;}$('signinBtn').disabled=true;$('status').className='status';$('status').textContent='Signing in to Broadcastify…';try{const r=await fetch('/api/radio/scanner/signin',{method:'POST',headers:{'Content-Type':'application/json'},cache:'no-store',body:JSON.stringify({username:u,password:p})});const d=await r.json();$('password').value='';$('status').className='status '+(d.ok?'ok':'err');$('status').textContent=d.ok?(d.message||'Signed in.'):(d.error||'Sign-in failed.');}catch(e){$('password').value='';$('status').className='status err';$('status').textContent='Sign-in failed: '+e.message;}finally{$('signinBtn').disabled=false;}});
$('signoutBtn').onclick=async function(){try{const d=await fetch('/api/radio/scanner/signout',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'}).then(r=>r.json());$('status').className='status';$('status').textContent=d.ok?'Signed out on this hub.':(d.error||'Sign-out failed.');}catch(e){$('status').textContent='Sign-out failed: '+e.message;}};
refresh();
</script></body></html>"""


def page_html() -> str:
    return """<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>
<meta name='viewport' content='width=device-width,initial-scale=1'>
<title>Kayock Radio</title>
<style>body{margin:0;padding:18px;background:#06141c;color:#dff8ff;font:15px/1.4 system-ui,sans-serif}
h1{font-size:24px;margin:0 0 8px}h2{font-size:17px;color:#ffc45c;margin:16px 0 6px}
input,select,button{font:inherit;padding:8px;margin:2px;background:#0c2330;color:#e8f4ff;border:1px solid #2d566d;border-radius:4px}
button{cursor:pointer}button:hover{background:#16405a}.row{display:flex;flex-wrap:wrap;align-items:center}
.card{border-top:1px solid #1d3b49;padding:8px 0}.muted{color:#9db0c3;font-size:12px}
.status{border:1px solid #21485c;background:#0a1d2a;padding:8px;margin:6px 0;font-size:12px;white-space:pre-wrap}
.item{padding:6px 0;border-bottom:1px solid #15313f}</style></head><body>
<h1>Kayock Radio and Scanners</h1>
<p class='muted'>Radio Browser search, local favorites, shortwave references, scanner status, and stream playback through the Show media player. Unreachable streams are reported truthfully.</p>
<section class='card'><h2>Playback control</h2><div class='row'><button id='stopBtn' type='button'>STOP</button></div><div id='playStatus' class='status'>Pause is not supported by the Show media player. STOP ends playback.</div></section>
<section class='card'><h2>Search Radio Browser</h2>
<div class='row'><input id='q' placeholder='Station name' aria-label='Station name'>
<select id='country' aria-label='Country'><option value=''>Any country</option></select>
<select id='tag' aria-label='Category'><option value=''>Any category</option></select>
<button id='searchBtn'>Search</button></div><div id='searchStatus' class='status'>Ready.</div><div id='results'></div></section>
<section class='card'><h2>Local favorites</h2><div id='favStatus' class='status'>Loading favorites…</div><div id='favorites'></div></section>
<section class='card'><h2>Shortwave and numbers stations</h2><div id='shortwaveStatus' class='status'>Loading…</div><div id='shortwave'></div></section>
<section class='card'><h2>Pueblo-area public scanner feeds</h2><p class='muted'><a href='/radio/scanner-signin' style='color:#ffc45c'>Broadcastify sign-in</a> · <button id='scannerPlay' type='button'>Play county feed 47719</button></p><div id='scannerStatus' class='status'>Loading…</div><div id='scanners'></div></section>
<script>
const $=id=>document.getElementById(id);
async function get(url){const r=await fetch(url,{cache:'no-store'});const d=await r.json();if(!r.ok&&!d)throw new Error('HTTP '+r.status);return d;}
function esc(s){return String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}
function rowStation(s,isFav){const d=document.createElement('div');d.className='item';d.innerHTML=`<b>${esc(s.name)}</b> <span class='muted'>${esc(s.country||'')} ${esc(s.codec||'')}</span><div>${esc((s.tags||[]).join(', '))}</div><button data-play='${esc(s.url)}'>Play (truthful status)</button> <button data-fav='${isFav?'remove':'add'}' data-id='${esc(s.id)}'>${isFav?'Remove favorite':'Add favorite'}</button><div class='muted streamStatus'></div>`;return d;}
function wire(root){root.querySelectorAll('[data-play]').forEach(b=>b.onclick=async()=>{const box=b.parentElement.querySelector('.streamStatus');b.disabled=true;try{const d=await fetch('/api/radio/play',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({url:b.dataset.play})}).then(r=>r.json());box.textContent=d.started?('Request sent to media player. Audio not verified.'):(d.error||'Stream playback is unavailable.');}catch(e){box.textContent='Stream playback is unavailable: '+e.message;}b.disabled=false;});root.querySelectorAll('[data-fav]').forEach(b=>b.onclick=async()=>{if(b.dataset.fav==='add'){const station=JSON.parse(b.closest('.item').dataset.station);await fetch('/api/radio/favorites',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(station)});}else{await fetch('/api/radio/favorites/remove',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:b.dataset.id})});}loadFavorites();});}
$('scannerPlay').onclick=async()=>{try{const d=await fetch('/api/radio/scanner/play',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'}).then(r=>r.json());if(d.needs_signin&&d.signin_url){location.href=d.signin_url;return;}$('scannerStatus').textContent=d.ok?'Scanner playback started on the Show.':(d.error||'Scanner could not start.');}catch(e){$('scannerStatus').textContent='Scanner failed: '+e.message;}};
$('stopBtn').onclick=async()=>{try{const d=await fetch('/api/radio/stop',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'}).then(r=>r.json());$('playStatus').textContent=d.stopped?'Stop requested.':(d.error||d.note||'Stop unavailable.');}catch(e){$('playStatus').textContent='Stop failed: '+e.message;}};
async function doSearch(){const p=new URLSearchParams();if($('q').value)p.set('q',$('q').value);if($('country').value)p.set('country',$('country').value);if($('tag').value)p.set('tag',$('tag').value);$('searchStatus').textContent='Searching Radio Browser…';try{const d=await get('/api/radio/search?'+p);if(!d.ok){$('searchStatus').textContent=d.error||'Radio Browser search failed.';$('results').innerHTML='';return;}$('searchStatus').textContent=d.count+' station(s) found from Radio Browser.';$('results').innerHTML='';if(!d.stations.length){$('results').innerHTML='<p class=muted>No stations matched.</p>';return;}d.stations.forEach(s=>{const el=rowStation(s,false);el.dataset.station=JSON.stringify(s); $('results').appendChild(el);});wire($('results'));}catch(e){$('searchStatus').textContent='Radio Browser search failed: '+e.message;}}
async function loadFavorites(){try{const d=await get('/api/radio/favorites');$('favStatus').textContent=d.count+' saved favorite(s). Local to this hub.';$('favorites').innerHTML='';d.favorites.forEach(s=>{const el=rowStation(s,true);$('favorites').appendChild(el);});wire($('favorites'));}catch(e){$('favStatus').textContent='Favorites unavailable: '+e.message;}}
async function loadStatic(){try{const c=await get('/api/radio/categories');const sel=$('tag');c.categories.forEach(x=>{const o=document.createElement('option');o.value=x.tag;o.textContent=x.title;sel.appendChild(o);});const co=await get('/api/radio/countries');if(co.ok){const cs=$('country');co.countries.forEach(x=>{const o=document.createElement('option');o.value=x.name;o.textContent=x.name;cs.appendChild(o);});}}catch(e){}
try{const s=await get('/api/radio/shortwave');$('shortwaveStatus').textContent=s.note;$('shortwave').innerHTML=s.options.map(o=>`<div class='item'><b>${esc(o.name)}</b> <span class='muted'>${esc(o.status)}</span><div class='muted'>${esc(o.note)}</div>${o.url?`<a href='${esc(o.url)}' target='_blank' rel='noopener'>Open public reference</a>`:''}</div>`).join('');}catch(e){$('shortwaveStatus').textContent='Shortwave options unavailable: '+e.message;}
try{const s=await get('/api/radio/scanners');$('scannerStatus').textContent=s.disclaimer;$('scanners').innerHTML=s.feeds.length?s.feeds.map(f=>`<div class='item'><b>${esc(f.name)}</b> <span class='muted'>${esc(f.status)}</span><div class='muted'>${esc(f.note||'')}</div>${f.coverage&&f.coverage.length?`<div class='muted'>Public coverage: ${esc(f.coverage.join(', '))}</div>`:''}${f.encrypted_unavailable&&f.encrypted_unavailable.length?`<div class='muted'>Unavailable: ${esc(f.encrypted_unavailable.join(', '))}</div>`:''}${f.page_url?`<div><a href='${esc(f.page_url)}' target='_blank' rel='noopener'>Open public feed page</a></div>`:''}</div>`).join(''):'<p class=muted>No scanner feeds configured.</p>';}catch(e){$('scannerStatus').textContent='Scanner status unavailable: '+e.message;}
}
$('searchBtn').onclick=doSearch;$('q').addEventListener('keydown',e=>{if(e.key==='Enter')doSearch();});
loadFavorites();loadStatic();
</script></body></html>"""


def _q(ctx: dict[str, Any], name: str, default: str = "") -> str:
    q = ctx.get("query") if isinstance(ctx.get("query"), dict) else {}
    vals = q.get(name)
    if isinstance(vals, list) and vals:
        return str(vals[0])
    if isinstance(vals, str):
        return vals
    return default


def _truthy(value: str) -> bool:
    return str(value or "").strip().lower() in ("1", "true", "yes", "on")


def handle(method: str, path: str, body: dict[str, Any], headers: dict[str, Any],
           ctx: dict[str, Any]) -> tuple[int, str, bytes] | None:
    clean = urllib.parse.urlsplit(path).path
    if clean in PAGE_PATHS and method == "GET":
        return 200, "text/html; charset=utf-8", page_html().encode("utf-8")
    if clean == "/api/voice/radio" and method == "GET":
        return common.text_response(200, voice_radio(ctx, _q(ctx, "action", "open")))
    if clean == "/api/voice/scanner" and method == "GET":
        return common.text_response(200, voice_scanner(ctx))
    if clean == "/radio/scanner-signin" and method == "GET":
        return 200, "text/html; charset=utf-8", scanner_signin_html().encode("utf-8")
    if clean == API_PREFIX + "/scanner/status" and method == "GET":
        return common.json_response(200, scanner_signin_status(ctx))
    if clean == API_PREFIX + "/scanner/signin" and method == "POST":
        code, res = scanner_signin(ctx, body.get("username") if isinstance(body, dict) else "",
                                  body.get("password") if isinstance(body, dict) else "")
        return common.json_response(code, res)
    if clean == API_PREFIX + "/scanner/signout" and method == "POST":
        code, res = scanner_signout(ctx)
        return common.json_response(code, res)
    if clean == API_PREFIX + "/scanner/play" and method == "POST":
        code, res = play_scanner(ctx)
        return common.json_response(code, res)
    if clean == API_PREFIX + "/scanner/stop" and method == "POST":
        code, res = stop_scanner(ctx)
        return common.json_response(code, res)
    if path == API_PREFIX + "/status" and method == "GET":
        return common.json_response(200, {"ok": True, "feature": FEATURE, "candidate": False, "deployed": True,
            "radio_browser_configured": bool(_base_url(ctx)), "favorites": favorites(ctx)["count"],
            "playback": playback_info(ctx), "scanners": scanner_feeds(ctx, False),
            "shortwave": shortwave_options(ctx, False)})
    if path == API_PREFIX + "/search" and method == "GET":
        return common.json_response(200, search(ctx, _q(ctx, "q"), _q(ctx, "country"), _q(ctx, "tag"), _q(ctx, "limit", "20")))
    if path == API_PREFIX + "/categories" and method == "GET":
        return common.json_response(200, categories())
    if path == API_PREFIX + "/countries" and method == "GET":
        return common.json_response(200, countries(ctx))
    if path == API_PREFIX + "/favorites":
        if method == "GET":
            return common.json_response(200, favorites(ctx))
        if method == "POST":
            return common.json_response(200, add_favorite(ctx, body))
    if path == API_PREFIX + "/favorites/remove" and method == "POST":
        return common.json_response(200, remove_favorite(ctx, body))
    if path == API_PREFIX + "/shortwave" and method == "GET":
        return common.json_response(200, shortwave_options(ctx, _truthy(_q(ctx, "probe"))))
    if path == API_PREFIX + "/scanners" and method == "GET":
        return common.json_response(200, scanner_feeds(ctx, _truthy(_q(ctx, "probe"))))
    if path == API_PREFIX + "/selected" and method == "GET":
        return common.json_response(200, {"ok": True, "selected": _load_selected(ctx)})
    if path == API_PREFIX + "/playback" and method == "GET":
        return common.json_response(200, playback_info(ctx))
    if path == API_PREFIX + "/play" and method == "POST":
        code, res = play_station(ctx, body)
        return common.json_response(code, res)
    if path == API_PREFIX + "/stop" and method == "POST":
        code, res = stop_station(ctx)
        return common.json_response(code, res)
    return None
