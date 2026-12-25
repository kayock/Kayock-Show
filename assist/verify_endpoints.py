#!/usr/bin/env python3
"""Read-only probe of the three configured local endpoints. No inference or synthesis."""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import assist_gateway as gw  # noqa: E402


def get(url: str, headers: dict[str, str], timeout: float, context: object = None) -> tuple[int, str]:
    req = urllib.request.Request(url, headers=headers, method="GET")
    kwargs: dict[str, object] = {"timeout": timeout}
    if url.startswith("https://") and context is not None:
        kwargs["context"] = context
    try:
        with urllib.request.urlopen(req, **kwargs) as resp:  # noqa: S310
            return resp.status, resp.read(500).decode("utf-8", "replace")
    except urllib.error.HTTPError as err:
        return err.code, err.read(500).decode("utf-8", "replace")
    except Exception as err:  # noqa: BLE001
        return 0, f"{type(err).__name__}: {err}"


def main() -> int:
    config_path, cfg = gw.load_config(gw.DEFAULT_CONFIG)
    base = config_path.parent
    out: dict[str, object] = {}

    stt = cfg["portable_stt"]
    if stt.get("health_url"):
        stt_health_url = stt["health_url"]
    else:
        stt_health = urllib.parse.urlsplit(stt["url"])
        stt_health_url = urllib.parse.urlunsplit(
            (stt_health.scheme, stt_health.netloc, "/health", "", "")
        )
    token = gw.get_token(stt, base)
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
        headers["X-KVS-Token"] = token
    status, body = get(
        stt_health_url, headers, 8, gw.ssl_context(stt, base)
    )
    out["portable_stt"] = {
        "url": stt["url"],
        "health_url": stt_health_url,
        "route": stt.get("route", "direct"),
        "require_token": bool(stt.get("require_token", True)),
        "token_present": token is not None,
        "http_status": status,
        "body": body if status == 200 else body[:200],
    }

    bryce = cfg["bryce"]
    bryce_out = {}
    for label, url, model in (
        ("primary", bryce.get("primary_url"), bryce.get("primary_model")),
        ("fallback", bryce.get("fallback_url"), bryce.get("fallback_model")),
    ):
        if not url:
            continue
        parts = urllib.parse.urlsplit(url)
        models_url = urllib.parse.urlunsplit(
            (parts.scheme, parts.netloc, "/v1/models", "", "")
        )
        status, body = get(models_url, {"Accept": "application/json"}, 5)
        bryce_out[label] = {
            "url": models_url,
            "model": model,
            "http_status": status,
            "online": status == 200,
            "body": body if status != 0 else body[:200],
        }
    out["bryce"] = bryce_out

    voice = cfg["kayock_voice"]
    vparts = urllib.parse.urlsplit(voice["url"])
    voice_health = urllib.parse.urlunsplit(
        (vparts.scheme, vparts.netloc, "/health", "", "")
    )
    status, body = get(voice_health, {"Accept": "application/json"}, 5)
    out["kayock_voice"] = {
        "url": voice_health,
        "alias": voice.get("alias"),
        "configured_voice": voice.get("voice"),
        "http_status": status,
        "body": body if status == 200 else body[:200],
    }
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
