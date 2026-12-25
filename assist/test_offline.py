#!/usr/bin/env python3
"""Offline end-to-end test of the local Assist gateway.

Starts three mock upstreams on loopback and one real gateway subprocess. No
request is sent to any local production service or cloud service.
"""

from __future__ import annotations

import io
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
STATE: dict[str, int] = {"stt": 0, "chat": 0, "tts": 0}


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def make_wav(frames: int = 1600) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\x00\x00" * frames)
    return buf.getvalue()


class MockBase(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args: object) -> None:
        pass

    def send_json(self, status: int, obj: object) -> None:
        body = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class MockSTT(MockBase):
    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length)
        if "language=en" not in self.path:
            self.send_json(400, {"detail": "missing language=en"})
            return
        if (
            self.headers.get("X-KVS-Token") != "offline-test-token"
            or self.headers.get("Authorization") != "Bearer offline-test-token"
        ):
            self.send_json(401, {"detail": "worker token required"})
            return
        if b'name="file"' not in body or b"RIFF" not in body:
            self.send_json(400, {"detail": "audio file missing"})
            return
        STATE["stt"] += 1
        self.send_json(200, {"text": "turn on the kitchen light"})


class MockChat(MockBase):
    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        payload = json.loads(self.rfile.read(length))
        if payload.get("model") != "local-chat-model":
            self.send_json(400, {"detail": "wrong model"})
            return
        messages = payload.get("messages") or []
        if not messages or messages[-1].get("content") != "turn on the kitchen light":
            self.send_json(400, {"detail": "wrong user message"})
            return
        STATE["chat"] += 1
        self.send_json(
            200,
            {
                "id": "chatcmpl-offline",
                "object": "chat.completion",
                "created": 0,
                "model": payload["model"],
                "choices": [
                    {
                        "index": 0,
                        "message": {
                            "role": "assistant",
                            "content": "Kitchen light is on.",
                        },
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": 5,
                    "completion_tokens": 4,
                    "total_tokens": 9,
                },
            },
        )


class MockVoice(MockBase):
    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        payload = json.loads(self.rfile.read(length))
        if payload.get("model") != "tts-1" or payload.get("voice") != "eve":
            self.send_json(400, {"detail": "wrong model or voice"})
            return
        if payload.get("input") != "Kitchen light is on.":
            self.send_json(400, {"detail": "wrong input"})
            return
        STATE["tts"] += 1
        audio = b"ID3-offline-mp3-bytes"
        self.send_response(200)
        self.send_header("Content-Type", "audio/mpeg")
        self.send_header("Content-Length", str(len(audio)))
        self.end_headers()
        self.wfile.write(audio)


def start_server(handler: type[BaseHTTPRequestHandler]) -> tuple[ThreadingHTTPServer, int]:
    port = free_port()
    server = ThreadingHTTPServer(("127.0.0.1", port), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, port


def request_json(url: str, payload: dict | None = None) -> tuple[int, dict | list | str]:
    data = None
    headers = {"Accept": "application/json"}
    if payload is not None:
        data = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method="GET" if payload is None else "POST")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            raw = resp.read()
            if resp.headers.get_content_type() == "application/json":
                return resp.status, json.loads(raw)
            return resp.status, raw
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read())


def main() -> int:
    stt_server, stt_port = start_server(MockSTT)
    bryce_server, bryce_port = start_server(MockChat)
    voice_server, voice_port = start_server(MockVoice)
    gateway_port = free_port()
    base = Path(tempfile.mkdtemp(prefix="assist-offline-"))
    config = {
        "bind_host": "127.0.0.1",
        "bind_port": gateway_port,
        "portable_stt": {
            "url": f"http://127.0.0.1:{stt_port}/v1/audio/transcriptions",
            "token_env": "ASSIST_OFFLINE_TOKEN",
            "verify_tls": False,
            "timeout_s": 10,
        },
        "bryce": {
            "alias": "bryce-als",
            "primary_url": f"http://127.0.0.1:{bryce_port}/v1/chat/completions",
            "primary_model": "local-chat-model",
            "fallback_url": None,
            "fallback_model": None,
            "timeout_s": 10,
        },
        "kayock_voice": {
            "alias": "kayock-voice",
            "url": f"http://127.0.0.1:{voice_port}/v1/audio/speech",
            "model": "tts-1",
            "voice": "eve",
            "timeout_s": 10,
        },
        "stt_alias": "portable-stt",
    }
    config_path = base / "config.json"
    config_path.write_text(json.dumps(config), encoding="utf-8")
    env = dict(os.environ)
    env["ASSIST_OFFLINE_TOKEN"] = "offline-test-token"
    proc = subprocess.Popen(
        [sys.executable, str(HERE / "assist_gateway.py"), "--config", str(config_path)],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        env=env,
    )
    try:
        gw = f"http://127.0.0.1:{gateway_port}"
        deadline = time.time() + 10
        while True:
            try:
                status, health = request_json(gw + "/health")
                if status == 200:
                    break
            except OSError:
                pass
            if proc.poll() is not None:
                raise RuntimeError(f"gateway exited: {proc.stdout.read() if proc.stdout else ''}")
            if time.time() > deadline:
                raise RuntimeError("gateway did not start")
            time.sleep(0.1)
        assert isinstance(health, dict) and health["token_present"] is True

        status, models = request_json(gw + "/v1/models")
        assert status == 200 and isinstance(models, dict)
        ids = {m["id"] for m in models["data"]}
        assert ids == {"bryce-als", "portable-stt", "kayock-voice"}, ids

        status, info = request_json(gw + "/v1/model/info")
        assert status == 200 and isinstance(info, dict)
        modes = {d["model_name"]: d["model_info"]["mode"] for d in info["data"]}
        assert modes == {
            "bryce-als": "chat",
            "portable-stt": "audio_transcription",
            "kayock-voice": "audio_speech",
        }, modes

        boundary = "----offline-test-boundary"
        wav = make_wav()
        body = (
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="model"\r\n\r\n'
            "portable-stt\r\n"
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="language"\r\n\r\n'
            "en\r\n"
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="file"; filename="audio.wav"\r\n'
            "Content-Type: audio/wav\r\n\r\n"
        ).encode() + wav + f"\r\n--{boundary}--\r\n".encode()
        req = urllib.request.Request(
            gw + "/v1/audio/transcriptions",
            data=body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            transcript = json.loads(resp.read())
        assert transcript["text"] == "turn on the kitchen light", transcript

        status, chat = request_json(
            gw + "/v1/chat/completions",
            {
                "model": "bryce-als",
                "messages": [{"role": "user", "content": transcript["text"]}],
            },
        )
        assert status == 200 and isinstance(chat, dict)
        reply = chat["choices"][0]["message"]["content"]
        assert reply == "Kitchen light is on.", chat

        status, speech = request_json(
            gw + "/v1/audio/speech",
            {
                "model": "kayock-voice",
                "input": reply,
                "voice": "eve",
                "response_format": "mp3",
            },
        )
        assert status == 200 and speech == b"ID3-offline-mp3-bytes", (status, speech)

        assert STATE == {"stt": 1, "chat": 1, "tts": 1}, STATE
        print("OFFLINE PIPELINE PASS")
        print("  STT mock          -> 'turn on the kitchen light'")
        print("  Chat mock         -> 'Kitchen light is on.'")
        print("  TTS mock          -> mp3 bytes returned via gateway")
        print("  Models/modes      ->", sorted(ids), modes)
        return 0
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        for server in (stt_server, bryce_server, voice_server):
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    raise SystemExit(main())
