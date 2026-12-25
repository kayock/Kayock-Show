"""Local OpenAI-compatible gateway for the Echo Show Assist pipeline.

This process binds only to loopback by default. It does not call Amazon or any
cloud service. It forwards only to the endpoints configured in config.json:

  * STT: your local OpenAI-style transcription endpoint;
  * Chat: your local OpenAI-style chat-completions endpoint;
  * TTS: your local OpenAI-style audio-speech endpoint.

Aliases exposed to Home Assistant LiteLLM: bryce-als (chat), portable-stt
(transcription), kayock-voice (speech). The optional local personality layer
appends a short persona to chat requests and cleans non-streaming replies.
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request
from email.parser import BytesParser
from email.policy import default
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import personality as kayock_personality

VERSION = "1.1.0"
DEFAULT_CONFIG = Path(__file__).with_name("config.json")


def load_config(path: str | Path) -> tuple[Path, dict[str, Any]]:
    p = Path(path).resolve()
    return p, json.loads(p.read_text(encoding="utf-8"))


def resolve_file(base_dir: Path, value: str | None) -> Path | None:
    if not value:
        return None
    p = Path(value)
    return p if p.is_absolute() else (base_dir / p)


def resolve_ca(cfg: dict[str, Any], base_dir: Path) -> str | None:
    p = resolve_file(base_dir, cfg.get("ca_file"))
    return str(p) if p is not None and p.is_file() else None


def token_present(cfg: dict[str, Any], base_dir: Path) -> bool:
    env_name = cfg.get("token_env")
    if env_name and os.environ.get(env_name, "").strip():
        return True
    p = resolve_file(base_dir, cfg.get("token_file"))
    return bool(p is not None and p.is_file() and p.read_text(encoding="utf-8").strip())


def get_token(cfg: dict[str, Any], base_dir: Path) -> str | None:
    env_name = cfg.get("token_env")
    if env_name:
        value = os.environ.get(env_name, "").strip()
        if value:
            return value
    p = resolve_file(base_dir, cfg.get("token_file"))
    if p is not None and p.is_file():
        value = p.read_text(encoding="utf-8").strip()
        if value:
            return value
    return None


def ssl_context(cfg: dict[str, Any], base_dir: Path) -> ssl.SSLContext:
    if not cfg.get("verify_tls", True):
        return ssl._create_unverified_context()
    ca = resolve_ca(cfg, base_dir)
    ctx = ssl.create_default_context(cafile=ca) if ca else ssl.create_default_context()
    # Some private LAN CAs omit the optional keyUsage extension; Python 3.14 /
    # OpenSSL strict mode rejects those. Keep normal CA and hostname checks.

    if hasattr(ssl, "VERIFY_X509_STRICT"):
        ctx.verify_flags &= ~ssl.VERIFY_X509_STRICT
    return ctx


def http_post(
    url: str,
    body: bytes,
    headers: dict[str, str],
    timeout: float,
    context: ssl.SSLContext | None = None,
) -> tuple[int, dict[str, str], bytes]:
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    kwargs: dict[str, Any] = {"timeout": timeout}
    if url.startswith("https://") and context is not None:
        kwargs["context"] = context
    try:
        with urllib.request.urlopen(req, **kwargs) as resp:  # noqa: S310 (fixed LAN URLs)
            return resp.status, dict(resp.headers), resp.read()
    except urllib.error.HTTPError as err:
        return err.code, dict(err.headers), err.read()


def apply_personality(payload: dict[str, Any]) -> dict[str, Any]:
    """Add the local Kayock Show persona to the existing chat request.

    Home Assistant's own system prompt (including tool instructions) is kept;
    the persona is appended to it so llama.cpp receives one system message.
    When the user turns personality off, the request is unchanged.
    """
    persona = kayock_personality.build_prompt()
    if not persona:
        return payload
    messages = [dict(m) if isinstance(m, dict) else m for m in payload.get("messages", [])]
    for msg in messages:
        if not isinstance(msg, dict) or msg.get("role") != "system":
            continue
        content = msg.get("content")
        if isinstance(content, str):
            if "KAYOCK SHOW PERSONA" in content:
                return payload
            msg["content"] = content.rstrip() + "\n\n" + persona
        else:
            messages.insert(0, {"role": "system", "content": persona})
        upstream = dict(payload)
        upstream["messages"] = messages
        upstream.setdefault("max_tokens", 180)  # keep spoken replies bounded; tools still fit
        return upstream
    messages.insert(0, {"role": "system", "content": persona})
    upstream = dict(payload)
    upstream["messages"] = messages
    upstream.setdefault("max_tokens", 180)
    return upstream


def latest_user_text(payload: dict[str, Any]) -> str:
    for msg in reversed(payload.get("messages") or []):
        if isinstance(msg, dict) and msg.get("role") == "user" and isinstance(msg.get("content"), str):
            return msg["content"]
    return ""


def clean_chat_response(resp_body: bytes, payload: dict[str, Any]) -> bytes:
    """Apply local expression rules (greeting/giggle) to a JSON chat reply."""
    if payload.get("stream"):
        return resp_body
    try:
        obj = json.loads(resp_body.decode("utf-8"))
        choices = obj.get("choices")
        if not isinstance(choices, list) or not choices:
            return resp_body
        message = choices[0].get("message") if isinstance(choices[0], dict) else None
        if not isinstance(message, dict) or not isinstance(message.get("content"), str):
            return resp_body
        before = message["content"]
        after = kayock_personality.clean_reply(before, latest_user_text(payload))
        if after == before or not after:
            return resp_body
        message["content"] = after
        return json.dumps(obj, ensure_ascii=False).encode("utf-8")
    except (UnicodeDecodeError, json.JSONDecodeError, IndexError, TypeError):
        return resp_body


def parse_multipart(
    content_type: str, body: bytes
) -> tuple[dict[str, str], dict[str, dict[str, Any]]] | None:
    raw = (
        b"Content-Type: "
        + content_type.encode("latin-1")
        + b"\r\nMIME-Version: 1.0\r\n\r\n"
        + body
    )
    msg = BytesParser(policy=default).parsebytes(raw)
    if not msg.is_multipart():
        return None
    fields: dict[str, str] = {}
    files: dict[str, dict[str, Any]] = {}
    for part in msg.iter_parts():
        name = part.get_param("name", header="content-disposition")
        if not name:
            continue
        payload = part.get_payload(decode=True) or b""
        filename = part.get_filename()
        if filename is not None or name == "file":
            files[name] = {
                "filename": filename or "audio.wav",
                "content_type": part.get_content_type() or "audio/wav",
                "data": payload,
            }
        else:
            charset = part.get_content_charset() or "utf-8"
            fields[name] = payload.decode(charset, "replace")
    return fields, files


def encode_multipart(
    parts: list[tuple[str, str | None, str | None, bytes | str]]
) -> tuple[str, bytes]:
    boundary = "----assist-" + secrets.token_hex(12)
    chunks: list[bytes] = []
    for name, filename, content_type, data in parts:
        chunks.append(f"--{boundary}\r\n".encode("ascii"))
        disposition = f'Content-Disposition: form-data; name="{name}"'
        if filename:
            disposition += f'; filename="{filename}"'
        chunks.append((disposition + "\r\n").encode("utf-8"))
        if content_type:
            chunks.append(f"Content-Type: {content_type}\r\n".encode("ascii"))
        chunks.append(b"\r\n")
        chunks.append(data if isinstance(data, bytes) else data.encode("utf-8"))
        chunks.append(b"\r\n")
    chunks.append(f"--{boundary}--\r\n".encode("ascii"))
    return boundary, b"".join(chunks)


class Gateway:
    def __init__(self, cfg: dict[str, Any], base_dir: Path) -> None:
        self.cfg = cfg
        self.base_dir = base_dir

    @property
    def aliases(self) -> tuple[str, str, str]:
        return (
            self.cfg["bryce"].get("alias", "bryce-als"),
            self.cfg.get("stt_alias", "portable-stt"),
            self.cfg["kayock_voice"].get("alias", "kayock-voice"),
        )

    def models_payload(self) -> dict[str, Any]:
        data = [
            {"id": model, "object": "model", "owned_by": "local"}
            for model in self.aliases
        ]
        return {"object": "list", "data": data}

    def model_info_payload(self) -> dict[str, Any]:
        bryce, stt, tts = self.aliases
        return {
            "data": [
                {"model_name": bryce, "model_info": {"mode": "chat"}},
                {"model_name": stt, "model_info": {"mode": "audio_transcription"}},
                {"model_name": tts, "model_info": {"mode": "audio_speech"}},
            ]
        }

    def health_payload(self) -> dict[str, Any]:
        stt_cfg = self.cfg["portable_stt"]
        bryce_cfg = self.cfg["bryce"]
        tts_cfg = self.cfg["kayock_voice"]
        return {
            "status": "ok",
            "service": "echo-show-assist-gateway",
            "version": VERSION,
            "bind": f'{self.cfg.get("bind_host", "127.0.0.1")}:{self.cfg.get("bind_port", 8788)}',
            "token_present": token_present(stt_cfg, self.base_dir),
            "stt_require_token": bool(stt_cfg.get("require_token", True)),
            "stt_route": stt_cfg.get("route", "direct"),
            "stt_ca_present": resolve_ca(stt_cfg, self.base_dir) is not None,
            "upstreams": {
                "portable_stt": stt_cfg.get("url"),
                "bryce_primary": bryce_cfg.get("primary_url"),
                "bryce_fallback": bryce_cfg.get("fallback_url"),
                "kayock_voice": tts_cfg.get("url"),
            },
            "note": "Health does not run inference, transcription or synthesis.",
        }


class Handler(BaseHTTPRequestHandler):
    server_version = "EchoShowAssistGateway/" + VERSION

    @property
    def gateway(self) -> Gateway:
        return self.server.gateway  # type: ignore[attr-defined]

    def log_message(self, fmt: str, *args: Any) -> None:
        sys.stderr.write("[assist-gateway] " + (fmt % args) + "\n")

    def _send_json(self, status: int, obj: Any) -> None:
        body = json.dumps(obj).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_bytes(self, status: int, content_type: str, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _error(self, status: int, message: str) -> None:
        self._send_json(status, {"error": {"message": message, "type": "gateway_error"}})

    def do_GET(self) -> None:  # noqa: N802
        path = urllib.parse.urlsplit(self.path).path.rstrip("/") or "/"
        if path == "/health":
            self._send_json(200, self.gateway.health_payload())
        elif path in ("/v1/models", "/models"):
            self._send_json(200, self.gateway.models_payload())
        elif path in ("/v1/model/info", "/model/info"):
            self._send_json(200, self.gateway.model_info_payload())
        elif path == "/":
            self._send_json(
                200,
                {
                    "service": "echo-show-assist-gateway",
                    "version": VERSION,
                    "personality": kayock_personality.public_view(),
                    "endpoints": [
                        "GET /health",
                        "GET /v1/models",
                        "GET /v1/model/info",
                        "POST /v1/audio/transcriptions",
                        "POST /v1/chat/completions",
                        "POST /v1/audio/speech",
                    ],
                },
            )
        else:
            self._error(404, "not found")

    def do_POST(self) -> None:  # noqa: N802
        path = urllib.parse.urlsplit(self.path).path.rstrip("/")
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length < 0 or length > 128 * 1024 * 1024:
            self._error(413, "request body too large")
            return
        body = self.rfile.read(length)
        if path in ("/v1/audio/transcriptions", "/audio/transcriptions"):
            self._forward_stt(body)
        elif path in ("/v1/chat/completions", "/chat/completions"):
            self._forward_bryce(body)
        elif path in ("/v1/audio/speech", "/audio/speech"):
            self._forward_tts(body)
        else:
            self._error(404, "not found")

    def _forward_stt(self, body: bytes) -> None:
        cfg = self.gateway.cfg["portable_stt"]
        base_dir = self.gateway.base_dir
        content_type = self.headers.get("Content-Type", "")
        if not content_type.lower().startswith("multipart/form-data"):
            self._error(400, "transcription requires multipart/form-data")
            return
        parsed = parse_multipart(content_type, body)
        if parsed is None:
            self._error(400, "could not parse multipart body")
            return
        fields, files = parsed
        audio = files.get("file") or next(iter(files.values()), None)
        if audio is None:
            self._error(400, "missing audio file")
            return
        token = get_token(cfg, base_dir)
        if cfg.get("require_token", True) and not token:
            self._error(
                503,
                "STT token is not configured; set token_env or token_file "
                "or set PORTABLE_STT_TOKEN / the configured token_file (mode 0600)",
            )
            return
        parts: list[tuple[str, str | None, str | None, bytes | str]] = [
            ("file", audio["filename"], audio["content_type"], audio["data"])
        ]
        if fields.get("prompt") and cfg.get("forward_prompt", True):
            parts.append(("prompt", None, None, fields["prompt"]))
        boundary, upstream_body = encode_multipart(parts)
        url = cfg["url"]
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        language = fields.get("language") or (query.get("language") or ["en"])[0]
        separator = "&" if "?" in url else "?"
        url = url.split("?", 1)[0] + separator + urllib.parse.urlencode({"language": language})
        headers = {
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "Accept": "application/json",
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
            headers["X-KVS-Token"] = token
        try:
            status, resp_headers, resp_body = http_post(
                url,
                upstream_body,
                headers,
                float(cfg.get("timeout_s", 120)),
                ssl_context(cfg, base_dir),
            )
        except (urllib.error.URLError, TimeoutError, OSError) as err:
            self._error(502, f"STT connection failed: {err}")
            return
        content = resp_headers.get("Content-Type", "application/json")
        self._send_bytes(status, content, resp_body)

    def _forward_bryce(self, body: bytes) -> None:
        cfg = self.gateway.cfg["bryce"]
        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as err:
            self._error(400, f"invalid JSON: {err}")
            return
        if not isinstance(payload, dict) or not isinstance(payload.get("messages"), list):
            self._error(400, "chat completion requires messages")
            return
        payload = apply_personality(payload)
        attempts: list[tuple[str | None, str | None]] = [
            (cfg.get("primary_url"), cfg.get("primary_model"))
        ]
        if cfg.get("fallback_url"):
            attempts.append((cfg.get("fallback_url"), cfg.get("fallback_model")))
        last_error = "no chat endpoint configured"
        for url, model in attempts:
            if not url:
                continue
            upstream = dict(payload)
            if model:
                upstream["model"] = model
            data = json.dumps(upstream).encode("utf-8")
            try:
                status, resp_headers, resp_body = http_post(
                    url,
                    data,
                    {"Content-Type": "application/json", "Accept": "application/json"},
                    float(cfg.get("timeout_s", 120)),
                    None,
                )
            except (urllib.error.URLError, TimeoutError, OSError) as err:
                last_error = f"{url}: {err}"
                continue
            if status >= 500:
                last_error = f"{url}: HTTP {status}"
                continue
            content = resp_headers.get("Content-Type", "application/json")
            if status == 200:
                resp_body = clean_chat_response(resp_body, payload)
            self._send_bytes(status, content, resp_body)
            return
        self._error(502, f"Chat service unavailable: {last_error}")

    def _forward_tts(self, body: bytes) -> None:
        cfg = self.gateway.cfg["kayock_voice"]
        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as err:
            self._error(400, f"invalid JSON: {err}")
            return
        if not isinstance(payload, dict) or not payload.get("input"):
            self._error(400, "speech requires input")
            return
        response_format = payload.get("response_format") or "mp3"
        upstream = {
            "model": cfg.get("model", "tts-1"),
            "input": payload["input"],
            "voice": payload.get("voice") or cfg.get("voice", "eve"),
            "response_format": response_format,
        }
        if payload.get("speed") is not None:
            upstream["speed"] = payload["speed"]
        data = json.dumps(upstream).encode("utf-8")
        try:
            status, resp_headers, resp_body = http_post(
                cfg["url"],
                data,
                {"Content-Type": "application/json", "Accept": "*/*"},
                float(cfg.get("timeout_s", 120)),
                None,
            )
        except (urllib.error.URLError, TimeoutError, OSError) as err:
            self._error(502, f"Kayock Voice connection failed: {err}")
            return
        if status >= 400:
            message = resp_body[:1000].decode("utf-8", "replace")
            self._error(status, f"Kayock Voice rejected request: {message}")
            return
        content_type = resp_headers.get("Content-Type")
        if not content_type or content_type == "application/octet-stream":
            content_type = {
                "mp3": "audio/mpeg",
                "wav": "audio/wav",
                "opus": "audio/ogg",
                "pcm": "audio/pcm",
            }.get(str(response_format), "audio/mpeg")
        self._send_bytes(status, content_type, resp_body)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Local Assist gateway for Echo Show")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG))
    parser.add_argument("--host")
    parser.add_argument("--port", type=int)
    args = parser.parse_args(argv)
    config_path, cfg = load_config(args.config)
    base_dir = config_path.parent
    host = args.host or cfg.get("bind_host", "127.0.0.1")
    port = args.port if args.port is not None else int(cfg.get("bind_port", 8788))
    server = ThreadingHTTPServer((host, port), Handler)
    server.gateway = Gateway(cfg, base_dir)  # type: ignore[attr-defined]
    stt_cfg = cfg["portable_stt"]
    print(
        f"echo-show-assist-gateway {VERSION} listening on http://{host}:{port} "
        f"(token_present={token_present(stt_cfg, base_dir)}, "
        f"stt_ca_present={resolve_ca(stt_cfg, base_dir) is not None})",
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("stopping", flush=True)
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
