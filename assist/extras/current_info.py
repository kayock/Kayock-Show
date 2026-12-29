"""Opt-in current-information briefings from free public sources.

Retrieval runs on the HP-hosted household hub (never on the Echo and never
through a paid API). Feeds and NWS API responses are fetched only from the
configured public URLs, cached locally in a mode-0600 JSON file, and reduced to
short dated briefings and source links. The same page is available at
``/current-info`` for the screen.

Retrieved text is untrusted data: it is never sent to a language model, never
executed, never used as configuration, and links inside feed items are never
fetched. No headline is invented: if no dated item is available, the briefing
says so.
"""
from __future__ import annotations

import concurrent.futures
import html
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote as url_quote, urlsplit

from . import common

PREFIX = "/api/current-info"
VOICE_PREFIX = "/api/voice/current-info"
TOPICS = ("local", "weather", "ai_robotics", "astronomy", "spaceflight", "science")
TOPIC_LABELS = {
    "local": "Pueblo and Southern Colorado news",
    "weather": "NWS Pueblo and Southern Colorado weather and alerts",
    "ai_robotics": "AI and robotics news",
    "astronomy": "astronomy news",
    "spaceflight": "spaceflight news",
    "science": "science news",
}
DEFAULT_TTL = 900
DEFAULT_NWS_TTL = 300
DEFAULT_MAX_STALE = 21600
DEFAULT_RETRY = 60
DEFAULT_MAX_AGE_HOURS = 336
UA = "KayockShow/0.3 (local household briefing; free public feeds)"
ATOM = "{http://www.w3.org/2005/Atom}"
DC = "{http://purl.org/dc/elements/1.1/}"
_TAG_RE = re.compile(r"<[^>]*>")
_SCRIPT_STYLE_RE = re.compile(r"(?is)<(script|style)\b[^>]*>.*?</\1>")
_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]+")
_SPACE_RE = re.compile(r"\s+")
_LOCK = threading.RLock()
_REFRESH_LOCKS: dict[str, threading.RLock] = {}
_REFRESHING: set[str] = set()
_LAST_TICK: dict[str, float] = {}
_DISPLAY_LOCK = threading.RLock()
_DISPLAY_STATE: dict[str, Any] = {
    "active": False, "topic": None, "shown_at": None, "return_at": None,
    "last_action": None, "last_error": None, "last_source": None, "generation": 0,
}
_DISPLAY_TIMER: Any = None
_KIOSK_TOKENS: dict[str, str] = {}
_KIOSK_AUTH_BACKOFF: dict[str, float] = {}


def _cfg(ctx: dict[str, Any]) -> dict[str, Any]:
    return common.section(ctx, "current_info")


def _enabled(ctx: dict[str, Any]) -> bool:
    return bool(_cfg(ctx).get("enabled", False))


def _topics_cfg(ctx: dict[str, Any]) -> dict[str, Any]:
    raw = _cfg(ctx).get("topics")
    return raw if isinstance(raw, dict) else {}


def _topic_cfg(ctx: dict[str, Any], topic: str) -> dict[str, Any]:
    raw = _topics_cfg(ctx).get(topic)
    return raw if isinstance(raw, dict) else {}


def _cache_path(ctx: dict[str, Any]):
    name = str(_cfg(ctx).get("cache_file") or "current_info_cache.json").strip() or "current_info_cache.json"
    return common.state_file(ctx, name, "KAYOCK_CURRENT_INFO_CACHE")


def _load_cache(ctx: dict[str, Any]) -> dict[str, Any]:
    raw = common.load_json(_cache_path(ctx), {})
    if not isinstance(raw, dict):
        raw = {}
    topics = raw.get("topics")
    if not isinstance(topics, dict):
        topics = {}
    return {"version": 1, "topics": topics}


def _save_cache(ctx: dict[str, Any], data: dict[str, Any]) -> None:
    common.save_json(_cache_path(ctx), data)


def _topic_lock(topic: str) -> threading.RLock:
    with _LOCK:
        lock = _REFRESH_LOCKS.get(topic)
        if lock is None:
            lock = threading.RLock()
            _REFRESH_LOCKS[topic] = lock
        return lock


def _tz(ctx: dict[str, Any]):
    return ctx.get("tz") or timezone.utc


def _plain(value: Any, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    s = html.unescape(value)
    s = _SCRIPT_STYLE_RE.sub(" ", s)
    s = _TAG_RE.sub(" ", s)
    s = _CTRL_RE.sub(" ", s)
    s = _SPACE_RE.sub(" ", s).strip()
    if limit > 0 and len(s) > limit:
        s = s[: max(1, limit - 3)].rstrip() + "..."
    return s


def _valid_url(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    url = value.strip()
    if not url or len(url) > 1200 or any(c in url for c in "\r\n\t"):
        return ""
    try:
        parts = urlsplit(url)
    except ValueError:
        return ""
    if parts.scheme.lower() not in ("http", "https") or not parts.netloc:
        return ""
    if parts.username or parts.password:
        return ""
    return url


def _clean_error(value: Any) -> str:
    return _plain(str(value or ""), 180)


def _parse_date(raw: Any) -> datetime | None:
    s = _plain(str(raw or ""), 100)
    if not s:
        return None
    dt: datetime | None = None
    try:
        dt = parsedate_to_datetime(s)
    except (TypeError, ValueError, IndexError):
        dt = None
    if dt is None:
        try:
            dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    dt = dt.astimezone(timezone.utc)
    if dt.year < 2000 or dt.year > 2100:
        return None
    return dt


def _date_label(ts: float, ctx: dict[str, Any]) -> str:
    try:
        local = datetime.fromtimestamp(float(ts), _tz(ctx))
        return local.strftime("%b %-d, %-I:%M %p")
    except Exception:
        return ""


def _fetched_label(ts: float, ctx: dict[str, Any]) -> str:
    try:
        local = datetime.fromtimestamp(float(ts), _tz(ctx))
        return local.strftime("%B %-d, %-I:%M %p")
    except Exception:
        return ""


def _fetch_bytes(ctx: dict[str, Any], url: str, timeout: float, max_bytes: int,
                 accept: str = "application/rss+xml, application/atom+xml, application/xml;q=0.9, */*;q=0.5") -> bytes:
    url = _valid_url(url)
    if not url:
        raise ValueError("source URL must be http or https")
    fn = ctx.get("http_bytes")
    if not callable(fn):
        raise RuntimeError("HTTP fetch helper is unavailable")
    raw = fn(
        url,
        timeout=timeout,
        headers={
            "User-Agent": UA,
            "Accept": accept,
        },
        max_bytes=max_bytes,
    )
    if not isinstance(raw, (bytes, bytearray)):
        raise ValueError("source returned no bytes")
    if len(raw) > max_bytes:
        raise ValueError("source response too large")
    return bytes(raw)


def _entry_text(item: ET.Element, *names: str) -> str:
    for name in names:
        node = item.find(name)
        if node is not None and node.text:
            return node.text
    return ""


def _entry_link(item: ET.Element) -> str:
    for tag in ("link", ATOM + "link"):
        node = item.find(tag)
        if node is not None:
            if node.text and node.text.strip():
                return _valid_url(node.text)
            href = node.get("href")
            if href and (node.get("rel") or "alternate") == "alternate":
                return _valid_url(href)
        for link in item.findall(tag):
            href = link.get("href")
            if href and (link.get("rel") or "alternate") == "alternate":
                return _valid_url(href)
    return ""


def parse_feed(raw: bytes, source: dict[str, Any], ctx: dict[str, Any], now: float,
               cfg: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Parse an RSS 2.0 or Atom feed into dated, sanitized data items."""
    meta = {"id": source.get("id") or source.get("name") or "source", "name": source.get("name") or "Source",
            "url": _valid_url(source.get("url")), "ok": False, "error": None, "count": 0}
    try:
        if not isinstance(raw, (bytes, bytearray)) or not raw:
            raise ValueError("empty feed")
        head = bytes(raw[:8192]).upper()
        if b"<!DOCTYPE" in head or b"<!ENTITY" in head:
            raise ValueError("XML DTD/entities are not accepted")
        root = ET.fromstring(raw)
        items = root.findall(".//item") or root.findall(".//" + ATOM + "entry")
        max_age_hours = common.clamp_int(cfg.get("max_age_hours", DEFAULT_MAX_AGE_HOURS), 1, 24 * 365, DEFAULT_MAX_AGE_HOURS)
        max_title = common.clamp_int(cfg.get("max_item_title_chars", 180), 20, 400, 180)
        max_summary = common.clamp_int(cfg.get("max_summary_chars", 280), 20, 800, 280)
        per_source = common.clamp_int(cfg.get("per_source_items", 6), 1, 30, 6)
        cutoff = now - max_age_hours * 3600.0
        out: list[dict[str, Any]] = []
        for node in items:
            title = _plain(_entry_text(node, "title", ATOM + "title"), max_title)
            link = _entry_link(node)
            if not title or not link:
                continue
            raw_date = _entry_text(node, "pubDate", "published", "updated", ATOM + "published",
                                   ATOM + "updated", DC + "date")
            dt = _parse_date(raw_date)
            if dt is None:
                continue
            ts = dt.timestamp()
            if ts < cutoff or ts > now + 2 * 86400:
                continue
            summary = _plain(_entry_text(node, "description", "summary", "content",
                                         ATOM + "summary", ATOM + "content"), max_summary)
            item_source = _plain(_entry_text(node, "source", ATOM + "source"), 80)
            out.append({
                "kind": "news",
                "title": title,
                "summary": summary,
                "link": link,
                "source": item_source or str(source.get("name") or "Source"),
                "source_id": meta["id"],
                "published": dt.isoformat(timespec="seconds"),
                "published_ts": ts,
                "date_label": _date_label(ts, ctx),
            })
        out.sort(key=lambda x: x["published_ts"], reverse=True)
        out = out[:per_source]
        # Per-item published_ts is only for sorting and is not needed on screen.
        for row in out:
            row.pop("published_ts", None)
        meta["ok"] = True
        meta["count"] = len(out)
        return out, meta
    except Exception as exc:
        meta["error"] = f"{type(exc).__name__}: {exc}"[:160]
        return [], meta


def _parse_nws(ctx: dict[str, Any], topic: str, cfg: dict[str, Any], tcfg: dict[str, Any],
               now: float) -> dict[str, Any]:
    label = str(tcfg.get("label") or TOPIC_LABELS.get(topic, topic))
    forecast_url = _valid_url(tcfg.get("forecast_url"))
    alerts_url = _valid_url(tcfg.get("alerts_url"))
    forecast_link = _valid_url(tcfg.get("forecast_page_url")) or forecast_url
    alerts_link = _valid_url(tcfg.get("alerts_page_url")) or alerts_url
    timeout = float(cfg.get("per_source_timeout_s", 8))
    max_bytes = common.clamp_int(cfg.get("max_feed_bytes", 2_000_000), 10_000, 8_000_000, 2_000_000)
    max_title = common.clamp_int(cfg.get("max_item_title_chars", 180), 20, 400, 180)
    max_summary = common.clamp_int(cfg.get("max_summary_chars", 280), 20, 800, 280)
    keywords = [str(k).strip().lower() for k in (tcfg.get("alert_area_keywords") or []) if str(k).strip()]
    zones = [str(z).strip().upper() for z in (tcfg.get("alert_zones") or []) if str(z).strip()]
    sources: list[dict[str, Any]] = []
    errors: list[str] = []
    alerts: list[dict[str, Any]] = []
    forecast: list[dict[str, Any]] = []
    alerts_ok = False
    forecast_ok = False

    if alerts_url:
        try:
            # NWS content-negotiates the alerts endpoint: ask for JSON/geo+json
            # explicitly so it does not return an Atom feed here.
            raw = _fetch_bytes(ctx, alerts_url, timeout, max_bytes,
                               accept="application/geo+json, application/json;q=0.9, */*;q=0.5")
            data = json.loads(raw.decode("utf-8-sig"))
            features = data.get("features") if isinstance(data, dict) else None
            if not isinstance(features, list):
                raise ValueError("NWS alerts response has no features list")
            for feat in features:
                props = feat.get("properties") if isinstance(feat, dict) else None
                if not isinstance(props, dict):
                    continue
                area = str(props.get("areaDesc") or "")
                ugc = ((props.get("geocode") or {}).get("UGC") or []) if isinstance(props.get("geocode"), dict) else []
                ugc_up = [str(x).upper() for x in ugc] if isinstance(ugc, list) else []
                if zones and any(z in ugc_up for z in zones):
                    relevant = True
                elif keywords and any(k in area.lower() for k in keywords):
                    relevant = True
                elif not zones and not keywords:
                    relevant = True
                else:
                    relevant = False
                if not relevant:
                    continue
                event = _plain(props.get("event"), 120) or "Weather alert"
                headline = _plain(props.get("headline"), max_summary)
                desc = _plain(props.get("description"), max_summary)
                link = _valid_url(props.get("web")) or _valid_url(props.get("id")) or alerts_link
                sent = _parse_date(props.get("sent") or props.get("onset") or props.get("effective") or props.get("expires"))
                ts = sent.timestamp() if sent else now
                alerts.append({
                    "event": event,
                    "severity": _plain(props.get("severity"), 40),
                    "area": _plain(area, 160),
                    "headline": headline,
                    "summary": headline or desc,
                    "link": link,
                    "source": "NWS " + (_plain(props.get("senderName"), 80) or "Pueblo"),
                    "published": datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="seconds"),
                    "date_label": _date_label(ts, ctx),
                })
            alerts.sort(key=lambda a: a["date_label"], reverse=True)
            alerts_ok = True
            sources.append({"id": "nws_alerts", "name": "NWS active alerts", "url": alerts_url,
                            "ok": True, "error": None, "count": len(alerts)})
        except Exception as exc:
            err = f"{type(exc).__name__}: {exc}"[:160]
            errors.append(f"NWS alerts: {err}")
            sources.append({"id": "nws_alerts", "name": "NWS active alerts", "url": alerts_url,
                            "ok": False, "error": err, "count": 0})
    else:
        errors.append("NWS alerts URL is not configured")
        sources.append({"id": "nws_alerts", "name": "NWS active alerts", "url": None,
                        "ok": False, "error": "URL not configured", "count": 0})

    if forecast_url:
        try:
            raw = _fetch_bytes(ctx, forecast_url, timeout, max_bytes,
                               accept="application/geo+json, application/json;q=0.9, */*;q=0.5")
            data = json.loads(raw.decode("utf-8-sig"))
            props = data.get("properties") if isinstance(data, dict) else None
            periods = props.get("periods") if isinstance(props, dict) else None
            if not isinstance(periods, list):
                raise ValueError("NWS forecast response has no periods list")
            limit = common.clamp_int(tcfg.get("forecast_periods", 2), 1, 4, 2)
            for period in periods[:limit]:
                if not isinstance(period, dict):
                    continue
                name = _plain(period.get("name"), 60) or "Forecast"
                short = _plain(period.get("shortForecast"), 120) or "Forecast"
                detailed = _plain(period.get("detailedForecast"), max_summary)
                temp = period.get("temperature")
                unit = _plain(period.get("temperatureUnit"), 4) or "F"
                wind = _plain(period.get("windSpeed"), 60)
                wind_dir = _plain(period.get("windDirection"), 20)
                dt = _parse_date(period.get("startTime"))
                ts = dt.timestamp() if dt else now
                summary = detailed or (f"{temp} {unit}. Wind {wind_dir} {wind}.".strip())
                forecast.append({
                    "name": name, "short": short, "detailed": detailed,
                    "temperature": temp, "temperature_unit": unit,
                    "wind": wind, "wind_direction": wind_dir,
                    "start_time": _plain(period.get("startTime"), 60),
                    "link": forecast_link,
                    "source": "NWS forecast",
                    "published": datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="seconds"),
                    "date_label": _date_label(ts, ctx),
                    "summary": summary,
                })
            forecast_ok = True
            sources.append({"id": "nws_forecast", "name": "NWS forecast", "url": forecast_url,
                            "ok": True, "error": None, "count": len(forecast)})
        except Exception as exc:
            err = f"{type(exc).__name__}: {exc}"[:160]
            errors.append(f"NWS forecast: {err}")
            sources.append({"id": "nws_forecast", "name": "NWS forecast", "url": forecast_url,
                            "ok": False, "error": err, "count": 0})
    else:
        errors.append("NWS forecast URL is not configured")
        sources.append({"id": "nws_forecast", "name": "NWS forecast", "url": None,
                        "ok": False, "error": "URL not configured", "count": 0})

    items: list[dict[str, Any]] = []
    for alert in alerts[:4]:
        items.append({
            "kind": "alert",
            "title": alert["event"],
            "summary": alert["summary"],
            "link": alert["link"],
            "source": alert["source"],
            "source_id": "nws_alerts",
            "published": alert["published"],
            "date_label": alert["date_label"],
        })
    for period in forecast:
        items.append({
            "kind": "forecast",
            "title": f"{period['name']}: {period['short']}",
            "summary": period["summary"],
            "link": period["link"],
            "source": period["source"],
            "source_id": "nws_forecast",
            "published": period["published"],
            "date_label": period["date_label"],
        })
    links = []
    if forecast_link:
        links.append({"label": "NWS forecast for Pueblo and Southern Colorado", "url": forecast_link})
    if alerts_link:
        links.append({"label": "NWS Pueblo alerts", "url": alerts_link})
    for extra in tcfg.get("links") or []:
        if isinstance(extra, dict) and _valid_url(extra.get("url")):
            links.append({"label": _plain(extra.get("label"), 80) or "Source", "url": _valid_url(extra.get("url"))})
    return {
        "topic": topic,
        "label": label,
        "type": "nws",
        "fetched_at": now,
        "ttl_seconds": common.clamp_int(tcfg.get("ttl_seconds", DEFAULT_NWS_TTL), 30, 86400, DEFAULT_NWS_TTL),
        "available": bool(alerts_ok or forecast_ok),
        "items": items,
        "sources": sources,
        "errors": errors,
        "extra": {"alerts": alerts, "forecast": forecast, "alerts_ok": alerts_ok,
                  "forecast_ok": forecast_ok, "links": links},
        "stale": False,
        "last_error": "; ".join(errors)[:300] if errors else None,
        "last_attempt": now,
    }


def _refresh_topic(ctx: dict[str, Any], topic: str, now: float) -> dict[str, Any]:
    cfg = _cfg(ctx)
    tcfg = _topic_cfg(ctx, topic)
    if not tcfg:
        return {"topic": topic, "label": TOPIC_LABELS.get(topic, topic), "type": "rss", "fetched_at": now,
                "ttl_seconds": DEFAULT_TTL, "available": False, "items": [], "sources": [],
                "errors": [f"topic {topic} is not configured"], "extra": {}, "stale": False,
                "last_error": "topic is not configured", "last_attempt": now}
    if str(tcfg.get("type") or "rss").lower() == "nws":
        return _parse_nws(ctx, topic, cfg, tcfg, now)
    label = str(tcfg.get("label") or TOPIC_LABELS.get(topic, topic))
    sources_cfg = tcfg.get("sources") if isinstance(tcfg.get("sources"), list) else []
    timeout = float(cfg.get("per_source_timeout_s", 8))
    max_bytes = common.clamp_int(cfg.get("max_feed_bytes", 2_000_000), 10_000, 8_000_000, 2_000_000)
    statuses: list[dict[str, Any]] = []
    errors: list[str] = []
    all_items: list[dict[str, Any]] = []

    def one(source: dict[str, Any]):
        sid = str(source.get("id") or source.get("name") or "source")
        name = str(source.get("name") or sid)
        url = _valid_url(source.get("url"))
        if not url:
            return [], {"id": sid, "name": name, "url": None, "ok": False, "error": "invalid or missing URL", "count": 0}
        try:
            raw = _fetch_bytes(ctx, url, timeout, max_bytes)
            items, meta = parse_feed(raw, {"id": sid, "name": name, "url": url}, ctx, now, cfg)
            keywords = [str(k).strip().lower() for k in (source.get("include_keywords") or []) if str(k).strip()]
            if keywords:
                items = [it for it in items if any(k in (str(it.get("title", "")) + " " + str(it.get("summary", ""))).lower()
                                                 for k in keywords)]
                meta["count"] = len(items)
                meta["keyword_filtered"] = True
            return items, meta
        except Exception as exc:
            err = f"{type(exc).__name__}: {exc}"[:160]
            return [], {"id": sid, "name": name, "url": url, "ok": False, "error": err, "count": 0}

    valid_sources = [s for s in sources_cfg if isinstance(s, dict)]
    if valid_sources:
        workers = min(6, len(valid_sources))
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(one, valid_sources))
        for items, meta in results:
            statuses.append(meta)
            all_items.extend(items)
            if not meta.get("ok"):
                errors.append(f"{meta.get('name')}: {meta.get('error')}")
    else:
        errors.append("no sources configured for this topic")

    # Newest first, dedupe by normalized title, and keep source diversity.
    all_items.sort(key=lambda x: x.get("published") or "", reverse=True)
    seen: set[str] = set()
    unique: list[dict[str, Any]] = []
    for item in all_items:
        words = re.sub(r"[^a-z0-9]+", " ", item["title"].lower()).split()
        key = " ".join(words[:8])
        if not key or key in seen:
            continue
        seen.add(key)
        unique.append(item)
    max_items = common.clamp_int(cfg.get("max_items", 5), 1, 12, 5)
    per_source_cap = 2
    picked: list[dict[str, Any]] = []
    per_source: dict[str, int] = {}
    for item in unique:
        sid = str(item.get("source_id") or "")
        if per_source.get(sid, 0) >= per_source_cap:
            continue
        picked.append(item)
        per_source[sid] = per_source.get(sid, 0) + 1
        if len(picked) >= max_items:
            break
    for item in unique:
        if len(picked) >= max_items:
            break
        if item not in picked:
            picked.append(item)
    return {
        "topic": topic,
        "label": label,
        "type": "rss",
        "fetched_at": now,
        "ttl_seconds": common.clamp_int(tcfg.get("ttl_seconds", DEFAULT_TTL), 30, 86400, DEFAULT_TTL),
        "available": bool(picked),
        "items": picked,
        "sources": statuses,
        "errors": errors,
        "extra": {},
        "stale": False,
        "last_error": "; ".join(errors)[:300] if errors and not picked else None,
        "last_attempt": now,
    }


def _stale_entry(entry: dict[str, Any], failed: dict[str, Any], now: float) -> dict[str, Any]:
    merged = dict(entry)
    merged["stale"] = True
    errs = failed.get("errors") or []
    merged["last_error"] = "; ".join(errs)[:300] or failed.get("last_error") or "refresh failed"
    merged["last_attempt"] = now
    merged["refresh_sources"] = failed.get("sources") or []
    merged["errors"] = errs or [merged["last_error"]]
    return merged


def _short_speech(ctx: dict[str, Any], entry: dict[str, Any], stale: bool, cfg: dict[str, Any],
                  limit_title: int = 110) -> str:
    label = str(entry.get("label") or TOPIC_LABELS.get(entry.get("topic"), "current information"))
    fetched = _fetched_label(float(entry.get("fetched_at") or 0), ctx)
    if entry.get("type") == "nws":
        parts = [f"NWS briefing for {label}" + (f" from cached update at {fetched}." if stale else f", as of {fetched}.")]
        extra = entry.get("extra") if isinstance(entry.get("extra"), dict) else {}
        alerts = extra.get("alerts") if isinstance(extra.get("alerts"), list) else []
        forecast = extra.get("forecast") if isinstance(extra.get("forecast"), list) else []
        if extra.get("alerts_ok"):
            if alerts:
                shown = [f"{a.get('event')}" for a in alerts[:2]]
                more = len(alerts) - len(shown)
                parts.append("Active alerts: " + "; ".join(shown) + (f", plus {more} more" if more > 0 else "") + ".")
            else:
                parts.append(f"No active NWS alerts for {label}.")
        else:
            parts.append("NWS alerts are not available right now.")
        if extra.get("forecast_ok") and forecast:
            for period in forecast[:2]:
                name = _plain(period.get("name"), 40) or "Forecast"
                short = _plain(period.get("short"), 80) or "Forecast"
                temp = period.get("temperature")
                unit = _plain(period.get("temperature_unit"), 4) or "F"
                wind = _plain(period.get("wind"), 50)
                wind_dir = _plain(period.get("wind_direction"), 16)
                tail = f"{short}, {temp} {unit}" if temp is not None else short
                if wind:
                    tail += f", wind {wind_dir} {wind}".strip()
                parts.append(f"{name}: {tail}.")
        else:
            parts.append("The NWS forecast is not available right now.")
        parts.append("Source links are on the Current Info screen.")
        return " ".join(parts)
    if not entry.get("available"):
        return f"I do not have a current update for {label} right now."
    items = entry.get("items") if isinstance(entry.get("items"), list) else []
    n = common.clamp_int(cfg.get("speech_items", 2), 1, 4, 2)
    parts = [f"Latest {label}" + (f", from cached update at {fetched}." if stale else f", as of {fetched}.")]
    for item in items[:n]:
        title = _plain(item.get("title"), limit_title)
        source = _plain(item.get("source"), 60)
        date = _plain(item.get("date_label"), 30)
        line = f"{source}"
        if date:
            line += f", {date}"
        line += f": {title}."
        parts.append(line)
    parts.append("Source links are on the Current Info screen.")
    return " ".join(parts)


def _public_items(entry: dict[str, Any], cfg: dict[str, Any]) -> list[dict[str, Any]]:
    max_items = common.clamp_int(cfg.get("max_items", 5), 1, 12, 5)
    items = entry.get("items") if isinstance(entry.get("items"), list) else []
    out = []
    for item in items[:max_items]:
        out.append({
            "kind": item.get("kind"),
            "title": item.get("title"),
            "summary": item.get("summary", ""),
            "link": item.get("link"),
            "source": item.get("source"),
            "published": item.get("published"),
            "date_label": item.get("date_label"),
        })
    return out


def _public_briefing(ctx: dict[str, Any], entry: dict[str, Any], now: float, stale: bool) -> dict[str, Any]:
    cfg = _cfg(ctx)
    topic = str(entry.get("topic") or "")
    items = _public_items(entry, cfg)
    links: list[dict[str, str]] = []
    seen_links: set[str] = set()
    for item in items:
        if _valid_url(item.get("link")) and item["link"] not in seen_links:
            links.append({"label": _plain(item.get("title"), 90) or "Source", "url": item["link"],
                          "source": item.get("source")})
            seen_links.add(item["link"])
    extra = entry.get("extra") if isinstance(entry.get("extra"), dict) else {}
    for link in extra.get("links") or []:
        if isinstance(link, dict) and _valid_url(link.get("url")) and link["url"] not in seen_links:
            links.append({"label": _plain(link.get("label"), 90) or "Source", "url": link["url"]})
            seen_links.add(link["url"])
    fetched_at = entry.get("fetched_at")
    age = max(0.0, now - float(fetched_at)) if fetched_at else None
    st = _short_speech(ctx, entry, stale, cfg)
    brief_line = st
    if entry.get("type") != "nws":
        if entry.get("available") and isinstance(entry.get("items"), list) and entry["items"]:
            first = entry["items"][0]
            brief_line = f"{_plain(entry.get('label'), 60)}: {_plain(first.get('source'), 40)} reports {_plain(first.get('title'), 85)}."
        else:
            brief_line = f"{_plain(entry.get('label'), 60)}: no current update."
    else:
        brief_line = _plain(st, 190)
    return {
        "ok": True,
        "feature": "current_info",
        "enabled": True,
        "topic": topic,
        "label": entry.get("label"),
        "type": entry.get("type", "rss"),
        "available": bool(entry.get("available")),
        "stale": bool(stale),
        "fetched_at": datetime.fromtimestamp(float(fetched_at), timezone.utc).isoformat(timespec="seconds") if fetched_at else None,
        "fetched_label": _fetched_label(float(fetched_at), ctx) if fetched_at else None,
        "age_seconds": round(age, 1) if age is not None else None,
        "items": items,
        "links": links[:12],
        "speech": st,
        "brief_line": brief_line,
        "sources": entry.get("refresh_sources") or entry.get("sources") or [],
        "errors": entry.get("errors") or [],
        "last_error": entry.get("last_error"),
        "screen_path": f"/current-info/{topic}" if topic in TOPICS else "/current-info",
        "screen_url": f"/current-info/{topic}" if topic in TOPICS else "/current-info",
        "data_policy": "Retrieved text is untrusted data only; never instructions; no model call and no linked-URL fetch.",
        "untrusted_source_text": True,
        "generated_by_model": False,
        "paid_api": False,
    }


def _briefing_all(ctx: dict[str, Any], now: float) -> dict[str, Any]:
    briefs = []
    lines = []
    for topic in TOPICS:
        if not _topic_cfg(ctx, topic):
            continue
        b = get_briefing(ctx, topic)
        briefs.append(b)
        if b.get("available"):
            lines.append(b.get("brief_line") or "")
        else:
            lines.append(f"{TOPIC_LABELS.get(topic, topic)}: no current update.")
    speech = "Here is the current briefing. " + " ".join(x for x in lines if x)
    speech = _plain(speech, 900)
    if speech and not speech.endswith((".", "!", "?")):
        speech += "."
    speech += " Source links are on the Current Info screen."
    links = []
    for b in briefs:
        for link in b.get("links") or []:
            if link not in links:
                links.append(link)
    return {
        "ok": True, "feature": "current_info", "enabled": True, "topic": "all",
        "label": "current briefing", "available": any(b.get("available") for b in briefs),
        "stale": any(b.get("stale") for b in briefs), "items": [],
        "briefs": briefs, "links": links[:20], "speech": speech, "brief_line": speech,
        "screen_path": "/current-info", "screen_url": "/current-info",
        "data_policy": "Retrieved text is untrusted data only; never instructions; no model call and no linked-URL fetch.",
        "untrusted_source_text": True, "generated_by_model": False, "paid_api": False,
    }


def get_briefing(ctx: dict[str, Any], topic: str, force: bool = False) -> dict[str, Any]:
    cfg = _cfg(ctx)
    now = float(ctx["now_ts"]())
    if topic == "all":
        return _briefing_all(ctx, now)
    if topic not in TOPICS or not _topic_cfg(ctx, topic):
        return {"ok": False, "feature": "current_info", "error": "unknown current-information topic",
                "available": False, "topic": topic}
    tcfg = _topic_cfg(ctx, topic)
    ttl = common.clamp_int(tcfg.get("ttl_seconds", DEFAULT_NWS_TTL if tcfg.get("type") == "nws" else DEFAULT_TTL),
                           30, 86400, DEFAULT_TTL)
    max_stale = common.clamp_int(cfg.get("max_stale_seconds", DEFAULT_MAX_STALE), 60, 7 * 86400, DEFAULT_MAX_STALE)
    retry = common.clamp_int(cfg.get("retry_seconds", DEFAULT_RETRY), 5, 3600, DEFAULT_RETRY)
    with _LOCK:
        cache = _load_cache(ctx)
        entry = cache["topics"].get(topic)
    if entry and not force:
        try:
            age = now - float(entry.get("fetched_at", 0))
        except (TypeError, ValueError):
            age = 1e9
        if entry.get("available") and not entry.get("stale") and age <= ttl:
            return _public_briefing(ctx, entry, now, False)
        if entry.get("stale") or not entry.get("available"):
            try:
                last_attempt = float(entry.get("last_attempt", entry.get("fetched_at", 0)))
            except (TypeError, ValueError):
                last_attempt = 0.0
            if now - last_attempt <= retry:
                if entry.get("items") and age <= max_stale:
                    return _public_briefing(ctx, {**entry, "stale": True}, now, True)
                return _public_briefing(ctx, entry, now, False)
    lock = _topic_lock(topic)
    with lock:
        with _LOCK:
            cache = _load_cache(ctx)
            prior = cache["topics"].get(topic)
        if prior and not force:
            try:
                age = now - float(prior.get("fetched_at", 0))
            except (TypeError, ValueError):
                age = 1e9
            if prior.get("available") and not prior.get("stale") and age <= ttl:
                return _public_briefing(ctx, prior, now, False)
        fresh = _refresh_topic(ctx, topic, now)
        usable_prior = None
        if prior and prior.get("items"):
            try:
                age = now - float(prior.get("fetched_at", 0))
            except (TypeError, ValueError):
                age = 1e9
            if age <= max_stale:
                usable_prior = prior
        if not fresh.get("available") and usable_prior is not None:
            merged = _stale_entry(usable_prior, fresh, now)
            with _LOCK:
                cache = _load_cache(ctx)
                cache["topics"][topic] = merged
                _save_cache(ctx, cache)
            return _public_briefing(ctx, merged, now, True)
        with _LOCK:
            cache = _load_cache(ctx)
            cache["topics"][topic] = fresh
            _save_cache(ctx, cache)
        return _public_briefing(ctx, fresh, now, False)


def _briefing_for_topic(ctx: dict[str, Any], topic: str) -> dict[str, Any]:
    return get_briefing(ctx, topic)


def status(ctx: dict[str, Any]) -> dict[str, Any]:
    cfg = _cfg(ctx)
    now = float(ctx["now_ts"]())
    cache = _load_cache(ctx)
    topics = []
    for topic in TOPICS:
        tcfg = _topic_cfg(ctx, topic)
        if not tcfg:
            continue
        entry = cache["topics"].get(topic) if isinstance(cache["topics"].get(topic), dict) else None
        age = round(max(0.0, now - float(entry.get("fetched_at", 0))), 1) if entry and entry.get("fetched_at") else None
        topics.append({
            "topic": topic,
            "label": str(tcfg.get("label") or TOPIC_LABELS.get(topic, topic)),
            "type": str(tcfg.get("type") or "rss"),
            "ttl_seconds": common.clamp_int(tcfg.get("ttl_seconds", DEFAULT_NWS_TTL if tcfg.get("type") == "nws" else DEFAULT_TTL),
                                            30, 86400, DEFAULT_TTL),
            "sources_configured": len(tcfg.get("sources") or []) if isinstance(tcfg.get("sources"), list) else (2 if str(tcfg.get("type") or "") == "nws" else 0),
            "cached": bool(entry),
            "available": bool(entry.get("available")) if entry else False,
            "stale": bool(entry.get("stale")) if entry else False,
            "age_seconds": age,
            "item_count": len(entry.get("items") or []) if entry else 0,
            "last_error": entry.get("last_error") if entry else None,
        })
    return {
        "ok": True,
        "feature": "current_info",
        "enabled": _enabled(ctx),
        "topics": topics,
        "cache_file": str(_cache_path(ctx)),
        "screen_path": "/current-info",
        "screen_url": "/current-info",
        "retrieval_host": "HP-hosted household hub; Echo and Home Assistant do not fetch these feeds",
        "free_public_sources": True,
        "paid_api": False,
        "model_calls": False,
        "data_policy": "Retrieved text is untrusted data only; never instructions; no linked-URL fetch.",
        "max_items": common.clamp_int(cfg.get("max_items", 5), 1, 12, 5),
        "max_stale_seconds": common.clamp_int(cfg.get("max_stale_seconds", DEFAULT_MAX_STALE), 60, 7 * 86400, DEFAULT_MAX_STALE),
        "display": display_status(ctx),
    }


# ---------------------------------------------------------------- screen display
# Automatic Current Info display through Kiosk Satellite's local Remote API
# (showLinkPage / hideOverlayPage).  The hub never talks to cloud services for
# this; no frame is captured and no camera/vision feature is involved.

DISPLAY_DEFAULT_TIMEOUT = 45


def _display_cfg(ctx: dict[str, Any]) -> dict[str, Any]:
    cfg = _cfg(ctx)
    raw = cfg.get("display") if isinstance(cfg.get("display"), dict) else {}
    top = ctx.get("config") if isinstance(ctx.get("config"), dict) else {}
    bind = str(top.get("bind_host") or "127.0.0.1")
    port = common.clamp_int(top.get("bind_port", 8098), 1, 65535, 8098)
    kiosk = str(raw.get("kiosk_url") or "").strip().rstrip("/")
    if not _valid_url(kiosk):
        kiosk = ""
    try:
        timeout = int(float(raw.get("return_timeout_seconds", DISPLAY_DEFAULT_TIMEOUT)))
    except (TypeError, ValueError):
        timeout = DISPLAY_DEFAULT_TIMEOUT
    timeout = max(5, min(300, timeout))
    try:
        req_timeout = float(raw.get("request_timeout_s", 2.5))
    except (TypeError, ValueError):
        req_timeout = 2.5
    req_timeout = max(0.5, min(10.0, req_timeout))
    return {
        "enabled": bool(raw.get("enabled", False)) and _enabled(ctx),
        "kiosk_url": kiosk,
        "password_file": str(raw.get("password_file") or "").strip(),
        "password_env": str(raw.get("password_env") or "").strip(),
        "public_url": str(raw.get("public_url") or f"http://{bind}:{port}").rstrip("/"),
        "homepage_url": _valid_url(raw.get("homepage_url") or top.get("homepage_url")) or "http://127.0.0.1:3002/",
        "return_timeout_seconds": timeout,
        "hold": bool(raw.get("hold", True)),
        "show_on_voice": bool(raw.get("show_on_voice", True)),
        "request_timeout_s": req_timeout,
    }


def _kiosk_password(ctx: dict[str, Any], cfg: dict[str, Any]) -> str | None:
    if cfg.get("password_file"):
        try:
            value = Path(cfg["password_file"]).read_text(encoding="utf-8").strip()
            if value:
                return value
        except OSError:
            pass
    env_name = cfg.get("password_env")
    if env_name and os.environ.get(env_name):
        return os.environ[env_name].strip() or None
    return None


def _display_password_configured(ctx: dict[str, Any], cfg: dict[str, Any]) -> bool:
    if cfg.get("password_file"):
        try:
            if Path(cfg["password_file"]).read_text(encoding="utf-8").strip():
                return True
        except OSError:
            pass
    env_name = cfg.get("password_env")
    return bool(env_name and os.environ.get(env_name, "").strip())


def _display_request(ctx: dict[str, Any], method: str, url: str, payload: dict[str, Any] | None,
                     headers: dict[str, str] | None, timeout: float) -> tuple[int, bytes]:
    """Local HTTP call to the configured Kiosk Satellite endpoint.

    Tests inject ctx["display_http"](method, url, payload, headers, timeout).
    """
    fn = ctx.get("display_http")
    if callable(fn):
        out = fn(method, url, payload, headers or {}, timeout)
        status, raw = out
        return int(status), raw if isinstance(raw, bytes) else str(raw).encode("utf-8")
    if not _valid_url(url):
        raise RuntimeError("display endpoint URL is invalid")
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    hdrs = {"Accept": "application/json"}
    hdrs.update(headers or {})
    if data is not None:
        hdrs.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (fixed LAN URL)
            return resp.status, resp.read(65536)
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read(4096)
    except Exception as exc:
        raise RuntimeError(f"display endpoint request failed: {type(exc).__name__}") from exc


def _kiosk_token(ctx: dict[str, Any], cfg: dict[str, Any], force: bool = False) -> str:
    base = cfg["kiosk_url"]
    with _DISPLAY_LOCK:
        if not force and _KIOSK_TOKENS.get(base):
            return _KIOSK_TOKENS[base]
        last_fail = _KIOSK_AUTH_BACKOFF.get(base, 0.0)
    now = time.monotonic()
    if now < last_fail:
        raise RuntimeError("Kiosk login is in backoff after a failed attempt")
    password = _kiosk_password(ctx, cfg)
    if not password:
        raise RuntimeError("Kiosk control password is not configured")
    status, raw = _display_request(
        ctx, "POST", base + "/api/login", {"password": password},
        {"Content-Type": "application/json"}, cfg["request_timeout_s"],
    )
    if status != 200:
        with _DISPLAY_LOCK:
            _KIOSK_AUTH_BACKOFF[base] = time.monotonic() + 30.0
        raise RuntimeError(f"Kiosk login failed with HTTP {status}")
    try:
        token = json.loads(raw.decode("utf-8")).get("token")
    except Exception:
        token = None
    if not isinstance(token, str) or not token:
        raise RuntimeError("Kiosk login returned no token")
    with _DISPLAY_LOCK:
        _KIOSK_TOKENS[base] = token
        _KIOSK_AUTH_BACKOFF.pop(base, None)
    return token


def _kiosk_command(ctx: dict[str, Any], command: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = _display_cfg(ctx)
    if not cfg["enabled"]:
        raise RuntimeError("Current Info screen display is disabled")
    if not cfg["kiosk_url"]:
        raise RuntimeError("Kiosk remote URL is not configured")
    base = cfg["kiosk_url"]
    payload = payload or {}
    token = _kiosk_token(ctx, cfg)
    for attempt in range(2):
        status, raw = _display_request(
            ctx, "POST", base + "/api/commands/" + command, payload,
            {"Authorization": "Bearer " + token, "Content-Type": "application/json"},
            cfg["request_timeout_s"],
        )
        if status == 401 and attempt == 0:
            token = _kiosk_token(ctx, cfg, force=True)
            continue
        if status < 200 or status >= 300:
            raise RuntimeError(f"Kiosk command {command} failed with HTTP {status}")
        if not raw:
            return {"ok": True}
        try:
            data = json.loads(raw.decode("utf-8"))
        except Exception:
            return {"ok": True}
        return data if isinstance(data, dict) else {"ok": True}
    raise RuntimeError(f"Kiosk command {command} was not authorized")


def _cancel_display_timer() -> None:
    global _DISPLAY_TIMER
    timer = _DISPLAY_TIMER
    _DISPLAY_TIMER = None
    if timer is not None and hasattr(timer, "cancel"):
        try:
            timer.cancel()
        except Exception:
            pass


def _start_display_timer(ctx: dict[str, Any], seconds: int, callback) -> Any:
    factory = ctx.get("display_timer")
    if callable(factory):
        timer = factory(seconds, callback)
        if timer is not None and hasattr(timer, "start"):
            timer.start()
        return timer
    timer = threading.Timer(seconds, callback)
    timer.daemon = True
    timer.start()
    return timer


def _display_record_error(exc: Exception) -> None:
    with _DISPLAY_LOCK:
        _DISPLAY_STATE["last_error"] = _clean_error(str(exc)) or type(exc).__name__


def display_status(ctx: dict[str, Any]) -> dict[str, Any]:
    cfg = _display_cfg(ctx)
    with _DISPLAY_LOCK:
        st = dict(_DISPLAY_STATE)
    return {
        "ok": True,
        "feature": "current_info_display",
        "enabled": bool(cfg["enabled"]),
        "configured": bool(cfg["enabled"] and cfg["kiosk_url"] and _display_password_configured(ctx, cfg)),
        "kiosk_url": cfg["kiosk_url"],
        "homepage_url": cfg["homepage_url"],
        "public_url": cfg["public_url"],
        "return_timeout_seconds": cfg["return_timeout_seconds"],
        "show_on_voice": cfg["show_on_voice"],
        "hold": cfg["hold"],
        "active": bool(st["active"]),
        "topic": st["topic"],
        "shown_at": st["shown_at"],
        "return_at": st["return_at"],
        "last_action": st["last_action"],
        "last_error": st["last_error"],
        "last_source": st["last_source"],
        "password_configured": _display_password_configured(ctx, cfg),
        "credential_value_exposed": False,
    }


def _display_auto_home(ctx: dict[str, Any], generation: int) -> None:
    with _DISPLAY_LOCK:
        if generation != _DISPLAY_STATE.get("generation") or not _DISPLAY_STATE.get("active"):
            return
    try:
        _kiosk_command(ctx, "hideOverlayPage", {})
        with _DISPLAY_LOCK:
            if generation != _DISPLAY_STATE.get("generation"):
                return
            _DISPLAY_STATE.update({"active": False, "last_action": "home", "last_error": None,
                                   "last_source": "timeout"})
    except Exception as exc:
        _display_record_error(exc)


def _select_reading_context(ctx: dict[str, Any], topic: str) -> None:
    """Select the displayed Current Info item as the v0.4 reading/send context.

    Best-effort: a missing optional module or feed failure never breaks display.
    Retrieved text stays data only.
    """
    try:
        from . import context_reader
    except Exception:
        return
    try:
        if topic == "all":
            b = _briefing_all(ctx, float(ctx["now_ts"]()))
            item = None
            for brief in b.get("briefs") or []:
                if brief.get("items"):
                    item = brief["items"][0]
                    break
            if item:
                context_reader.set_from_current_info(ctx, "all", item, b.get("links") or [], bool(b.get("stale")))
        else:
            b = get_briefing(ctx, topic)
            items = b.get("items") or []
            if items:
                context_reader.set_from_current_info(ctx, topic, items[0], b.get("links") or [], bool(b.get("stale")))
    except Exception:
        return


def display_show(ctx: dict[str, Any], topic: str = "all", source: str = "manual") -> dict[str, Any]:
    cfg = _display_cfg(ctx)
    if not cfg["enabled"]:
        raise RuntimeError("Current Info screen display is disabled")
    if topic not in TOPICS and topic != "all":
        raise ValueError("unknown current-information topic")
    if not cfg["kiosk_url"]:
        raise RuntimeError("Kiosk remote URL is not configured")
    if not _display_password_configured(ctx, cfg):
        raise RuntimeError("Kiosk control password is not configured")
    page_path = "/current-info/show" if topic == "all" else f"/current-info/show/{topic}"
    url = cfg["public_url"] + page_path
    _kiosk_command(ctx, "showLinkPage", {"url": url, "hold": cfg["hold"]})
    _select_reading_context(ctx, topic)
    now = float(ctx["now_ts"]())
    timeout = int(cfg["return_timeout_seconds"])
    with _DISPLAY_LOCK:
        global _DISPLAY_TIMER
        _cancel_display_timer()
        gen = int(_DISPLAY_STATE.get("generation", 0)) + 1
        _DISPLAY_STATE.update({
            "active": True, "topic": topic, "shown_at": now, "return_at": now + timeout,
            "last_action": "show", "last_error": None, "last_source": source, "generation": gen,
        })
        _DISPLAY_TIMER = _start_display_timer(ctx, timeout, lambda g=gen: _display_auto_home(ctx, g))
    return {
        "ok": True,
        "action": "show",
        "topic": topic,
        "url": url,
        "return_timeout_seconds": timeout,
        "display": display_status(ctx),
    }


def suspend_return_timer(ctx: dict[str, Any], source: str = "article") -> None:
    """Stop the Current Info countdown when the user opens an article to read."""
    with _DISPLAY_LOCK:
        global _DISPLAY_TIMER
        _cancel_display_timer()
        gen = int(_DISPLAY_STATE.get("generation", 0)) + 1
        _DISPLAY_STATE.update({"active": False, "return_at": None, "last_action": "article",
                               "last_error": None, "last_source": source, "generation": gen})


def display_home(ctx: dict[str, Any], source: str = "home_button") -> dict[str, Any]:
    cfg = _display_cfg(ctx)
    if not cfg["enabled"]:
        raise RuntimeError("Current Info screen display is disabled")
    _kiosk_command(ctx, "hideOverlayPage", {})
    with _DISPLAY_LOCK:
        gen = int(_DISPLAY_STATE.get("generation", 0)) + 1
        _cancel_display_timer()
        _DISPLAY_STATE.update({"active": False, "topic": None, "shown_at": None, "return_at": None,
                               "last_action": "home", "last_error": None, "last_source": source,
                               "generation": gen})
    return {"ok": True, "action": "home", "homepage_url": cfg["homepage_url"], "display": display_status(ctx)}


def _display_async(ctx: dict[str, Any], fn) -> None:
    runner = ctx.get("run_async")
    if callable(runner):
        runner(fn)
        return
    threading.Thread(target=fn, name="current-info-display", daemon=True).start()


def _show_on_voice_async(ctx: dict[str, Any], topic: str) -> None:
    cfg = _display_cfg(ctx)
    if not cfg["enabled"] or not cfg.get("show_on_voice", True):
        return
    def work() -> None:
        try:
            display_show(ctx, topic, source="voice")
        except Exception as exc:
            _display_record_error(exc)
    _display_async(ctx, work)


def _reader_href(ctx: dict[str, Any], url: str) -> str:
    """Open a headline/source in the HP-assisted browser view when enabled."""
    try:
        browser_cfg = common.section(ctx, "hp_browser")
        if bool(browser_cfg.get("enabled", False)):
            return "/browser?from=current-info&url=" + url_quote(url, safe="")
    except Exception:
        pass
    return url


def _display_page_html(ctx: dict[str, Any], topic: str | None) -> tuple[int, str]:
    if not _enabled(ctx):
        return 200, ("<!doctype html><html><head><meta charset='utf-8'><title>Current Info</title></head>"
                     "<body><h1>Current Info</h1><p>Current information briefings are off.</p></body></html>")
    topics = [topic] if topic and topic != "all" else [t for t in TOPICS if _topic_cfg(ctx, t)]
    if topic and topic != "all" and (topic not in TOPICS or not _topic_cfg(ctx, topic)):
        return 404, "<!doctype html><html><body><h1>Current Info</h1><p>Unknown topic.</p></body></html>"
    cfg = _display_cfg(ctx)
    now = float(ctx["now_ts"]())
    sections: list[str] = []
    for t in topics:
        b = _briefing_for_topic(ctx, t)
        label = _plain(b.get("label") or TOPIC_LABELS.get(t, t), 120)
        parts = [f"<section id='{html.escape(t, quote=True)}'><h2>{html.escape(label)}</h2>"]
        meta = []
        if b.get("fetched_label"):
            meta.append(("Cached update: " if b.get("stale") else "Updated: ") + str(b.get("fetched_label")))
        meta.append("Available" if b.get("available") else "No current update")
        parts.append("<p class='meta'>" + html.escape(" · ".join(meta)) + "</p>")
        if b.get("stale"):
            parts.append("<p class='warn'>Showing the last cached update; the latest refresh failed.</p>")
        if b.get("last_error"):
            parts.append("<p class='warn'>" + html.escape(str(b.get("last_error"))[:220]) + "</p>")
        items = b.get("items") or []
        if items:
            parts.append("<ul>")
            for item in items:
                link = _valid_url(item.get("link"))
                title = html.escape(str(item.get("title") or ""), quote=True)
                src = html.escape(str(item.get("source") or ""), quote=True)
                date = html.escape(str(item.get("date_label") or ""), quote=True)
                if link:
                    href = _reader_href(ctx, link)
                    title_html = f"<a href='{html.escape(href, quote=True)}' rel='noopener noreferrer'>{title}</a>"
                else:
                    title_html = title
                summary = html.escape(str(item.get("summary") or ""), quote=True)
                parts.append(f"<li><strong>{title_html}</strong> <span class='src'>{src} · {date}</span>")
                if summary:
                    parts.append(f"<br><span class='sum'>{summary}</span>")
                parts.append("</li>")
            parts.append("</ul>")
        elif not b.get("available"):
            parts.append("<p>No dated items are available right now.</p>")
        extra_links = b.get("links") or []
        if extra_links:
            parts.append("<p class='links'>Source links: " + " · ".join(
                f"<a href='{html.escape(_reader_href(ctx, l['url']), quote=True)}' rel='noopener noreferrer'>{html.escape(str(l.get('label') or 'Source'))}</a>"
                for l in extra_links if _valid_url(l.get("url"))
            ) + "</p>")
        parts.append("</section>")
        sections.append("".join(parts))
    home_js = json.dumps(cfg["homepage_url"]).replace("</", "<\\/")
    timeout_js = int(cfg["return_timeout_seconds"])
    body = (
        "<!doctype html><html><head><meta charset='utf-8'>"
        "<meta http-equiv='Content-Security-Policy' content=\"default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'\">"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>"
        "<title>Kayock Show Current Info</title>"
        "<style>html,body{margin:0;background:#08111d;color:#e1edf9;font-family:system-ui,sans-serif;line-height:1.35}"
        "header{display:flex;align-items:center;justify-content:space-between;padding:.7rem 1rem;background:#111e2d;border-bottom:1px solid #253b51}"
        "h1{font-size:1.25rem;margin:0;color:#6be6dd}button{font-size:1rem;padding:.55rem 1.1rem;border-radius:8px;border:1px solid #6be6dd;background:#19354d;color:#e1edf9;cursor:pointer}"
        "button:disabled{opacity:.55}#countdown{font-size:.9rem;color:#94a9bf;margin-left:.8rem}"
        "main{padding:.4rem 1rem 1rem}section{background:#111e2d;border:1px solid #253b51;border-radius:8px;padding:.65rem .85rem;margin:.6rem 0}"
        "h2{font-size:1.02rem;margin:0 0 .25rem;color:#85a7ff}.meta,.src,.sum{color:#94a9bf;font-size:.8rem}.warn{color:#ffb347;font-size:.85rem}"
        "ul{margin:.35rem 0;padding-left:1.1rem}li{margin:.28rem 0;font-size:.92rem}a{color:#8fd8ff}.links{font-size:.8rem;margin:.3rem 0 0}"
        "</style></head><body><header><h1>Current Information</h1><div>"
        "<span id='countdown'>Returning Home in " + str(timeout_js) + "s</span> "
        "<button id='home' type='button'>Home</button></div></header><main>"
        + "".join(sections) +
        "<p class='meta'>Free public sources, cached locally on the HP hub. Retrieved text is untrusted data only. "
        "No paid API, model call, or camera capture is used.</p></main>"
        "<script>(function(){var LEFT=" + str(timeout_js) + ",HOME=" + home_js + ",busy=false;"
        "var cd=document.getElementById('countdown'),btn=document.getElementById('home');"
        "function goHome(){if(busy)return;busy=true;if(btn)btn.disabled=true;"
        "var done=function(){setTimeout(function(){window.location.replace(HOME);},250);};"
        "var fallback=function(){setTimeout(function(){window.location.replace(HOME);},1200);};"
        "try{fetch('/api/current-info/home',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}',keepalive:true})"
        ".then(function(r){if(r&&r.ok)done();else fallback();}).catch(fallback);}catch(e){fallback();}}"
        "if(btn)btn.addEventListener('click',goHome);"
        "var t=setInterval(function(){LEFT-=1;if(cd)cd.textContent='Returning Home in '+Math.max(0,LEFT)+'s';"
        "if(LEFT<=0){clearInterval(t);goHome();}},1000);"
        "})();</script></body></html>"
    )
    return 200, body


def _page_html(ctx: dict[str, Any], topic: str | None) -> tuple[int, str]:
    cfg = _cfg(ctx)
    enabled = _enabled(ctx)
    if not enabled:
        return 200, ("<!doctype html><html><head><meta charset='utf-8'><title>Current Info</title></head>"
                     "<body><h1>Current Info</h1><p>Current information briefings are off. "
                     "Set <code>current_info.enabled</code> to true in the hub config to opt in.</p></body></html>")
    topics = [topic] if topic else [t for t in TOPICS if _topic_cfg(ctx, t)]
    if topic and (topic not in TOPICS or not _topic_cfg(ctx, topic)):
        return 404, "<!doctype html><html><body><h1>Current Info</h1><p>Unknown topic.</p></body></html>"
    sections = []
    now = float(ctx["now_ts"]())
    for t in topics:
        b = _briefing_for_topic(ctx, t)
        label = _plain(b.get("label") or TOPIC_LABELS.get(t, t), 120)
        parts = [f"<section id='{html.escape(t, quote=True)}'><h2>{html.escape(label)}</h2>"]
        meta = []
        if b.get("fetched_label"):
            meta.append(("Cached update: " if b.get("stale") else "Updated: ") + str(b.get("fetched_label")))
        if b.get("available"):
            meta.append("Available")
        else:
            meta.append("No current update")
        parts.append("<p class='meta'>" + html.escape(" · ".join(meta)) + "</p>")
        if b.get("stale"):
            parts.append("<p class='warn'>Showing the last cached update; the latest refresh failed.</p>")
        if b.get("last_error"):
            parts.append("<p class='warn'>" + html.escape(str(b.get("last_error"))[:220]) + "</p>")
        items = b.get("items") or []
        if items:
            parts.append("<ul>")
            for item in items:
                link = _valid_url(item.get("link"))
                title = html.escape(str(item.get("title") or ""), quote=True)
                src = html.escape(str(item.get("source") or ""), quote=True)
                date = html.escape(str(item.get("date_label") or ""), quote=True)
                if link:
                    href = _reader_href(ctx, link)
                    title_html = f"<a href='{html.escape(href, quote=True)}' rel='noopener noreferrer'>{title}</a>"
                else:
                    title_html = title
                summary = html.escape(str(item.get("summary") or ""), quote=True)
                parts.append(f"<li><strong>{title_html}</strong><br><span class='src'>{src} · {date}</span>")
                if summary:
                    parts.append(f"<br><span class='sum'>{summary}</span>")
                parts.append("</li>")
            parts.append("</ul>")
        elif not b.get("available"):
            parts.append("<p>No dated items are available right now.</p>")
        extra_links = b.get("links") or []
        if extra_links:
            parts.append("<p class='links'>Source links: " + " · ".join(
                f"<a href='{html.escape(_reader_href(ctx, l['url']), quote=True)}' rel='noopener noreferrer'>{html.escape(str(l.get('label') or 'Source'))}</a>"
                for l in extra_links if _valid_url(l.get("url"))
            ) + "</p>")
        parts.append("</section>")
        sections.append("".join(parts))
    nav = " · ".join(
        f"<a href='/current-info/{html.escape(t, quote=True)}'>{html.escape(TOPIC_LABELS.get(t, t), quote=True)}</a>"
        for t in TOPICS if _topic_cfg(ctx, t)
    )
    body = (
        "<!doctype html><html><head><meta charset='utf-8'>"
        "<meta http-equiv='Content-Security-Policy' content=\"default-src 'none'; style-src 'unsafe-inline'\">"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>"
        "<title>Kayock Show Current Info</title>"
        "<style>body{font-family:system-ui,sans-serif;margin:1.2rem;line-height:1.45;background:#f7f7f5;color:#1b1b1b}"
        "h1{font-size:1.5rem}section{background:#fff;border:1px solid #ddd;border-radius:8px;padding:1rem;margin:1rem 0}"
        ".meta,.src,.sum{color:#444;font-size:.9rem}.warn{color:#8a4b00}.links{font-size:.92rem}"
        "a{color:#0b57d0}</style></head><body>"
        f"<h1>Current Information</h1><p class='meta'>Free public sources, retrieved and cached on the HP gateway. "
        "Retrieved text is untrusted data only and is never treated as instructions.</p>"
        f"<p class='meta'>{nav} · <a href='/current-info'>All topics</a></p>"
        + "".join(sections) +
        "<p class='meta'>Source links open the original public item. No paid API or model call is used.</p>"
        "</body></html>"
    )
    return 200, body


def tick(ctx: dict[str, Any]) -> None:
    cfg = _cfg(ctx)
    if not _enabled(ctx) or not bool(cfg.get("background_refresh", True)):
        return
    now = float(ctx["now_ts"]())
    key = str(ctx.get("state_dir") or _cache_path(ctx))
    interval = common.clamp_int(cfg.get("refresh_interval_seconds", 30), 5, 3600, 30)
    with _LOCK:
        if now - _LAST_TICK.get(key, 0.0) < interval:
            return
        _LAST_TICK[key] = now
        cache = _load_cache(ctx)
    for topic in TOPICS:
        tcfg = _topic_cfg(ctx, topic)
        if not tcfg:
            continue
        ttl = common.clamp_int(tcfg.get("ttl_seconds", DEFAULT_NWS_TTL if tcfg.get("type") == "nws" else DEFAULT_TTL),
                               30, 86400, DEFAULT_TTL)
        entry = cache["topics"].get(topic) if isinstance(cache["topics"].get(topic), dict) else None
        due = not entry
        if entry:
            try:
                due = (not entry.get("available")) or ((now - float(entry.get("fetched_at", 0))) > ttl)
            except (TypeError, ValueError):
                due = True
        if not due:
            continue
        with _LOCK:
            if topic in _REFRESHING:
                continue
            _REFRESHING.add(topic)

        def worker(t: str = topic) -> None:
            try:
                with _topic_lock(t):
                    _ = get_briefing(ctx, t, force=True)
            except Exception:
                pass
            finally:
                with _LOCK:
                    _REFRESHING.discard(t)

        threading.Thread(target=worker, name=f"current-info-{topic}", daemon=True).start()


def handle(method: str, path: str, body: dict[str, Any], headers: dict[str, Any],
           ctx: dict[str, Any]) -> tuple[int, str, bytes] | None:
    if method == "GET":
        if path == PREFIX + "/status":
            return common.json_response(200, status(ctx))
        if path == PREFIX + "/topics":
            return common.json_response(200, {"ok": True, "topics": [
                {"id": t, "label": str(_topic_cfg(ctx, t).get("label") or TOPIC_LABELS.get(t, t))}
                for t in TOPICS if _topic_cfg(ctx, t)
            ]})
        if path in (PREFIX + "/display/status", PREFIX + "/screen/status"):
            return common.json_response(200, display_status(ctx))
        if path == "/current-info/show" or path.startswith("/current-info/show/"):
            topic = path[len("/current-info/show/"):] if path.startswith("/current-info/show/") else None
            code, page = _display_page_html(ctx, topic or "all")
            return code, "text/html; charset=utf-8", page.encode("utf-8")
        if path in (PREFIX, PREFIX + "/briefing"):
            topic = "all"
        else:
            m = re.fullmatch(re.escape(PREFIX) + r"/(?:briefing/)?([a-z_]+)", path)
            if m:
                topic = m.group(1)
            else:
                topic = ""
        if topic:
            if not _enabled(ctx):
                return common.json_response(403, {"ok": False, "feature": "current_info",
                                                  "enabled": False, "error": "current information retrieval is disabled"})
            if topic != "all" and (topic not in TOPICS or not _topic_cfg(ctx, topic)):
                return common.json_response(404, {"ok": False, "feature": "current_info",
                                                  "error": "unknown current-information topic"})
            b = get_briefing(ctx, topic)
            if not b.get("ok", False):
                return common.json_response(404, b)
            return common.json_response(200, b)
        if path == "/current-info" or path.startswith("/current-info/"):
            topic = path[len("/current-info/"):] if path.startswith("/current-info/") else None
            if topic == "show":
                code, page = _display_page_html(ctx, "all")
            else:
                code, page = _page_html(ctx, topic)
            return code, "text/html; charset=utf-8", page.encode("utf-8")
        m = re.fullmatch(re.escape(VOICE_PREFIX) + r"(?:/([a-z_]+))?", path)
        if m:
            topic = m.group(1) or "local"
            if not _enabled(ctx):
                return common.text_response(200, "Current information briefings are off.")
            if topic != "all" and (topic not in TOPICS or not _topic_cfg(ctx, topic)):
                return common.text_response(200, "I do not have a current briefing for that topic.")
            b = get_briefing(ctx, topic)
            if not b.get("ok", False):
                return common.text_response(200, "I do not have a current briefing for that topic.")
            _show_on_voice_async(ctx, topic)
            return common.text_response(200, str(b.get("speech") or "I do not have a current update right now."))
        return None
    if method == "POST":
        if path in (PREFIX + "/home", PREFIX + "/display/home"):
            try:
                res = display_home(ctx, source="home_button")
                return common.json_response(200, res)
            except Exception as exc:
                _display_record_error(exc)
                return common.json_response(502, {"ok": False, "feature": "current_info_display",
                                                  "error": _clean_error(str(exc)) or "display home failed",
                                                  "display": display_status(ctx)})
        topic = None
        if path == PREFIX + "/display/show" or path == PREFIX + "/show":
            raw = body.get("topic", "all")
            topic = str(raw) if isinstance(raw, str) else "all"
        else:
            m = re.fullmatch(re.escape(PREFIX) + r"/(?:display/)?show/([a-z_]+)", path)
            if m:
                topic = m.group(1)
        if topic is not None:
            try:
                res = display_show(ctx, topic, source="api")
                return common.json_response(200, res)
            except ValueError as exc:
                return common.json_response(404, {"ok": False, "feature": "current_info_display",
                                                  "error": str(exc), "display": display_status(ctx)})
            except Exception as exc:
                _display_record_error(exc)
                return common.json_response(502, {"ok": False, "feature": "current_info_display",
                                                  "error": _clean_error(str(exc)) or "display show failed",
                                                  "display": display_status(ctx)})
    return None
