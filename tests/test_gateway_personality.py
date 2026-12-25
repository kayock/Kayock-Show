"""Offline tests for gateway personality integration (no network calls)."""

from __future__ import annotations

import importlib
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "assist"))

import personality  # noqa: E402
import assist_gateway as gateway  # noqa: E402


class GatewayPersonalityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmpdir = tempfile.TemporaryDirectory(prefix="kayock-gateway-test-")
        tmp = Path(cls.tmpdir.name)
        cfg = tmp / "hub-config.json"
        cfg.write_text('{"timezone": "America/Denver"}', encoding="utf-8")
        os.environ["KAYOCK_HUB_CONFIG"] = str(cfg)
        os.environ["KAYOCK_PERSONALITY_STATE"] = str(tmp / "personality_state.json")
        importlib.reload(personality)
        importlib.reload(gateway)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmpdir.cleanup()

    def setUp(self) -> None:
        personality.save_state(personality.default_state())

    def test_persona_appended_and_max_tokens_default(self) -> None:
        payload = {
            "model": "bryce-als",
            "messages": [
                {"role": "system", "content": "HA system prompt with tools."},
                {"role": "user", "content": "hello"},
            ],
        }
        out = gateway.apply_personality(payload)
        self.assertEqual(len(out["messages"]), 2)
        content = out["messages"][0]["content"]
        self.assertTrue(content.startswith("HA system prompt with tools."))
        self.assertIn("KAYOCK SHOW PERSONA", content)
        self.assertEqual(out["max_tokens"], 180)
        # Original payload is not mutated.
        self.assertNotIn("KAYOCK SHOW PERSONA", payload["messages"][0]["content"])
        self.assertNotIn("max_tokens", payload)
        # Calling again does not duplicate the persona.
        again = gateway.apply_personality(out)
        self.assertEqual(again["messages"][0]["content"].count("KAYOCK SHOW PERSONA"), 1)

    def test_existing_max_tokens_is_preserved(self) -> None:
        payload = {
            "model": "bryce-als",
            "max_tokens": 400,
            "messages": [{"role": "user", "content": "hi"}],
        }
        out = gateway.apply_personality(payload)
        self.assertEqual(out["max_tokens"], 400)
        self.assertEqual(out["messages"][0]["role"], "system")
        self.assertIn("KAYOCK SHOW PERSONA", out["messages"][0]["content"])
        self.assertEqual(out["messages"][1]["content"], "hi")

    def test_personality_off_leaves_request_unchanged(self) -> None:
        personality.set_powered(False)
        payload = {
            "model": "bryce-als",
            "messages": [{"role": "system", "content": "HA system prompt."}, {"role": "user", "content": "hi"}],
        }
        out = gateway.apply_personality(payload)
        self.assertEqual(out, payload)

    def test_clean_chat_response(self) -> None:
        body = {
            "choices": [{"message": {"role": "assistant", "content": "Greetings and salutations, fellow human. It is noon."}}]
        }
        payload = {"messages": [{"role": "user", "content": "what time is it"}]}
        cleaned = gateway.clean_chat_response(
            __import__("json").dumps(body).encode("utf-8"), payload
        )
        obj = __import__("json").loads(cleaned.decode("utf-8"))
        content = obj["choices"][0]["message"]["content"]
        self.assertNotIn(personality.SIGNATURE_GREETING, content)
        self.assertIn("It is noon", content)
        # Streaming and non-JSON responses are passed through.
        raw = b"data: test\n\n"
        self.assertEqual(gateway.clean_chat_response(raw, {"stream": True, "messages": []}), raw)
        self.assertEqual(gateway.clean_chat_response(b"not json", payload), b"not json")


if __name__ == "__main__":
    unittest.main()
