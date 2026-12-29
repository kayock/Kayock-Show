"""Radio Browser, public shortwave references and scanner-feed candidate.

Undeployed candidate. Local-only state; Radio Browser uses its public API
without an API key. Tests inject ``ctx['http_get']`` and ``ctx['http_probe']``
so no live network calls are needed. No scanner feed is invented or assumed
lawful: the operator must configure a lawful public feed explicitly.
"""
from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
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
        disclaimer = ("No directly playable public Pueblo-area scanner stream is available right now. "
                      "Public Broadcastify feed pages are listed with links, but their audio requires the "
                      "Broadcastify site or login. Pueblo Police and Fire channels are encrypted and unavailable. "
                      "No direct stream is claimed or played.")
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


def voice_scanner(ctx: dict[str, Any]) -> str:
    data = scanner_feeds(ctx, False)
    candidates = [f for f in data.get("feeds", [])
                  if f.get("lawful_public_declared") and _valid_url(f.get("direct_stream_url"))]
    for feed in candidates:
        code, res = play_station(ctx, {"url": feed["direct_stream_url"], "name": feed["name"]})
        if code == 200 and res.get("ok"):
            return f"Playing {feed['name']} on the public scanner feed."
    if not data.get("feeds"):
        return ("No public Pueblo-area scanner feed is available right now. "
                "Pueblo Police and Fire channels are encrypted and unavailable.")
    return ("No directly playable public Pueblo-area scanner feed is available right now. "
            "The public Pueblo County Broadcastify feed needs a Broadcastify login to listen. "
            "Pueblo Police and Fire channels are encrypted and unavailable.")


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
<section class='card'><h2>Pueblo-area public scanner feeds</h2><div id='scannerStatus' class='status'>Loading…</div><div id='scanners'></div></section>
<script>
const $=id=>document.getElementById(id);
async function get(url){const r=await fetch(url,{cache:'no-store'});const d=await r.json();if(!r.ok&&!d)throw new Error('HTTP '+r.status);return d;}
function esc(s){return String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}
function rowStation(s,isFav){const d=document.createElement('div');d.className='item';d.innerHTML=`<b>${esc(s.name)}</b> <span class='muted'>${esc(s.country||'')} ${esc(s.codec||'')}</span><div>${esc((s.tags||[]).join(', '))}</div><button data-play='${esc(s.url)}'>Play (truthful status)</button> <button data-fav='${isFav?'remove':'add'}' data-id='${esc(s.id)}'>${isFav?'Remove favorite':'Add favorite'}</button><div class='muted streamStatus'></div>`;return d;}
function wire(root){root.querySelectorAll('[data-play]').forEach(b=>b.onclick=async()=>{const box=b.parentElement.querySelector('.streamStatus');b.disabled=true;try{const d=await fetch('/api/radio/play',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({url:b.dataset.play})}).then(r=>r.json());box.textContent=d.started?('Request sent to media player. Audio not verified.'):(d.error||'Stream playback is unavailable.');}catch(e){box.textContent='Stream playback is unavailable: '+e.message;}b.disabled=false;});root.querySelectorAll('[data-fav]').forEach(b=>b.onclick=async()=>{if(b.dataset.fav==='add'){const station=JSON.parse(b.closest('.item').dataset.station);await fetch('/api/radio/favorites',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(station)});}else{await fetch('/api/radio/favorites/remove',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:b.dataset.id})});}loadFavorites();});}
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
