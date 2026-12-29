"""Shared helpers for isolated Kayock Show v0.2.0 feature modules.

All feature state stays on the local host. State files are JSON, written
atomically with mode 0600, and are ignored by Git. No helper reads secrets from
tracked files or sends data to a cloud service.
"""
from __future__ import annotations

import hmac
import json
import math
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_LOCK = threading.RLock()

JSON_CT = "application/json; charset=utf-8"
TEXT_CT = "text/plain; charset=utf-8"
MAX_BODY = 65536


def json_response(code: int, obj: Any) -> tuple[int, str, bytes]:
    return code, JSON_CT, json.dumps(obj, ensure_ascii=False).encode("utf-8")


def text_response(code: int, text: str) -> tuple[int, str, bytes]:
    return code, TEXT_CT, text.encode("utf-8")


def headers_lower(headers: dict[str, Any] | None) -> dict[str, str]:
    return {str(k).lower(): str(v) for k, v in (headers or {}).items()}


def state_dir(ctx: dict[str, Any]) -> Path:
    p = Path(ctx.get("state_dir") or Path(__file__).resolve().parent)
    p.mkdir(parents=True, exist_ok=True)
    return p


def state_file(ctx: dict[str, Any], name: str, env_name: str | None = None) -> Path:
    if env_name and os.environ.get(env_name):
        return Path(os.environ[env_name])
    return state_dir(ctx) / name


def load_json(path: Path, default: Any) -> Any:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, type(default)) else default
    except Exception:
        return default


def save_bytes_atomic(path: Path, raw: bytes) -> None:
    """Atomically replace a local state file with mode 0600."""
    with _LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name("." + path.name + ".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            os.write(fd, raw)
        finally:
            os.close(fd)
        os.replace(tmp, path)
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass


def save_json(path: Path, obj: Any) -> None:
    payload = json.dumps(obj, indent=2, sort_keys=False, ensure_ascii=False) + "\n"
    save_bytes_atomic(path, payload.encode("utf-8"))


def as_float(value: Any, default: float = 0.0) -> float:
    """Best-effort finite float for bounded local state fields."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(number):
        return default
    return number


def section(ctx: dict[str, Any], name: str) -> dict[str, Any]:
    cfg = ctx.get("config") or {}
    val = cfg.get(name)
    return val if isinstance(val, dict) else {}


def token_ok(headers: dict[str, Any], cfg: dict[str, Any], default_env: str) -> tuple[bool, str]:
    """Check a shared local token for write endpoints.

    Returns (ok, reason). If require_token is false, no token is required.
    A configured token is read from an environment variable or a 0600 file;
    no token value is ever logged or returned.
    """
    h = headers_lower(headers)
    supplied = ""
    auth = h.get("authorization", "")
    if auth.lower().startswith("bearer "):
        supplied = auth[7:].strip()
    if not supplied:
        supplied = h.get("x-kayock-token", "").strip()
    token = ""
    env_name = cfg.get("token_env") or default_env
    if env_name:
        token = os.environ.get(env_name, "").strip()
    if not token and cfg.get("token_file"):
        try:
            token = Path(cfg["token_file"]).read_text(encoding="utf-8").strip()
        except OSError:
            token = ""
    require = bool(cfg.get("require_token", True))
    if not require:
        return True, ""
    if not token:
        return False, "token is not configured on the host"
    if not supplied or not hmac.compare_digest(supplied, token):
        return False, "invalid or missing token"
    return True, ""


def clamp_int(value: Any, lo: int, hi: int, default: int) -> int:
    try:
        n = int(float(value))
    except (TypeError, ValueError):
        n = default
    return max(lo, min(hi, n))


def clean_text(value: Any, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(value.replace("\x00", " ").split())[:limit].strip()


def datetime_from_ts(ts: Any, tz=None) -> datetime:
    """Return an aware datetime for a local timestamp (UTC when no tz given)."""
    return datetime.fromtimestamp(as_float(ts, 0.0), tz or timezone.utc)
