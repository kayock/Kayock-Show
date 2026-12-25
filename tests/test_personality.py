"""Offline unit tests for the local personality layer."""

from __future__ import annotations

import importlib
import os
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "assist"))

import personality  # noqa: E402


class PersonalityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmpdir = tempfile.TemporaryDirectory(prefix="kayock-personality-test-")
        tmp = Path(cls.tmpdir.name)
        cfg = tmp / "hub-config.json"
        cfg.write_text('{"timezone": "America/Denver"}', encoding="utf-8")
        os.environ["KAYOCK_HUB_CONFIG"] = str(cfg)
        os.environ["KAYOCK_PERSONALITY_STATE"] = str(tmp / "personality_state.json")
        importlib.reload(personality)
        cls.tz = ZoneInfo("America/Denver")

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmpdir.cleanup()

    def setUp(self) -> None:
        personality.save_state(personality.default_state())

    def test_default_state(self) -> None:
        state = personality.load_state()
        self.assertTrue(state["enabled"])
        self.assertEqual(state["profile"], "default")
        self.assertEqual(state["intensity"], 60)
        self.assertEqual(state["quiet_hours"], {"enabled": True, "start": "21:00", "end": "07:00"})
        self.assertTrue(all(v is False for v in state["enabled_profiles"].values()))

    def test_quiet_hours_boundaries(self) -> None:
        state = personality.default_state()
        quiet = datetime(2026, 12, 24, 22, 0, tzinfo=self.tz)
        awake = datetime(2026, 12, 24, 12, 0, tzinfo=self.tz)
        edge_start = datetime(2026, 12, 24, 21, 0, tzinfo=self.tz)
        edge_end = datetime(2026, 12, 24, 7, 0, tzinfo=self.tz)
        self.assertTrue(personality.in_quiet_hours(state, quiet))
        self.assertTrue(personality.in_quiet_hours(state, edge_start))
        self.assertFalse(personality.in_quiet_hours(state, awake))
        self.assertFalse(personality.in_quiet_hours(state, edge_end))
        state["quiet_hours"]["enabled"] = False
        self.assertFalse(personality.in_quiet_hours(state, quiet))

    def test_opt_in_profile_and_power(self) -> None:
        state, text = personality.set_profile("cooking")
        self.assertEqual(state["profile"], "cooking")
        self.assertTrue(state["enabled_profiles"]["cooking"])
        self.assertIn("Cooking mode on", text)
        prompt = personality.build_prompt(state)
        self.assertIn("KAYOCK SHOW PERSONA", prompt)
        self.assertIn("Cooking mode is active", prompt)

        state, text = personality.set_profile("default")
        self.assertEqual(state["profile"], "default")
        self.assertEqual(text, "Back to my usual self.")

        state, text = personality.set_powered(False)
        self.assertFalse(state["enabled"])
        self.assertEqual(personality.build_prompt(state), "")
        self.assertIn("Personality is off", text)
        self.assertEqual(personality.clean_reply("Heh, hello.", "hi", state=state), "Heh, hello.")

    def test_clean_reply_greeting_and_giggle_rules(self) -> None:
        state = personality.default_state()
        state["quiet_hours"] = {"enabled": False, "start": "21:00", "end": "07:00"}
        greeting = personality.clean_reply(
            "Greetings and salutations, fellow human. Hello!", "hi", state=state
        )
        self.assertTrue(greeting.startswith(personality.SIGNATURE_GREETING))
        non_greeting = personality.clean_reply(
            "Greetings and salutations, fellow human. It is noon.", "what time is it", state=state
        )
        self.assertNotIn(personality.SIGNATURE_GREETING, non_greeting)
        self.assertIn("It is noon", non_greeting)

        stray = personality.clean_reply("Heh, the sky is blue.", "what color is the sky", state=state)
        self.assertFalse(stray.lower().startswith("heh"))
        joke = personality.clean_reply("Why did the chicken cross the road?", "tell me a joke", state=state)
        self.assertTrue(joke.startswith("Heh, "))

    def test_bedtime_and_quiet_refuse_jokes(self) -> None:
        state = personality.default_state()
        state["enabled_profiles"]["bedtime"] = True
        state["profile"] = "bedtime"
        state["quiet_hours"]["enabled"] = False
        reply = personality.clean_reply("Heh, why did the chicken cross the road?", "tell me a joke", state=state)
        self.assertEqual(reply, "Not right now. Let's keep things quiet.")

        state = personality.default_state()
        now = datetime(2026, 12, 24, 22, 0, tzinfo=self.tz)
        reply = personality.clean_reply("Heh, something funny.", "tell me something funny", state=state, now=now)
        self.assertEqual(reply, "Not right now. Let's keep things quiet.")

    def test_greeting_and_status_text(self) -> None:
        state = personality.default_state()
        state["quiet_hours"]["enabled"] = False
        self.assertEqual(personality.greeting_text(state), personality.SIGNATURE_GREETING + " What can I do for you?")
        state["quiet_hours"]["enabled"] = True
        noon = datetime(2026, 12, 24, 12, 0, tzinfo=self.tz)
        self.assertIn("Quiet hours are on", personality.status_text(state, noon))
        self.assertIn("Quiet hours are active now", personality.status_text(state, datetime(2026, 12, 24, 22, 0, tzinfo=self.tz)))


if __name__ == "__main__":
    unittest.main()
