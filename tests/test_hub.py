"""Offline API tests for the household hub with temporary state."""

from __future__ import annotations

import http.client
import importlib
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "assist"))
sys.path.insert(0, str(ROOT / "assist" / "hub"))

import personality  # noqa: E402

hub = None  # imported in setUpClass after temporary config and env are ready


class HubApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        global hub
        cls.tmpdir = tempfile.TemporaryDirectory(prefix="kayock-hub-test-")
        tmp = Path(cls.tmpdir.name)
        cfg = {
            "bind_host": "127.0.0.1",
            "bind_port": 8098,
            "timezone": "America/Denver",
            "location": {"name": "Your City", "latitude": 0.0, "longitude": 0.0},
            "homepage_url": "http://127.0.0.1:3002/",
            "ha_url": "http://127.0.0.1:9",
            "ha_token_file": str(tmp / "nonexistent-token"),
            "gateway_url": "http://127.0.0.1:8788",
            "fleet_url": "http://127.0.0.1:9",
            "pocket_health_url": "http://127.0.0.1:9/health",
            "bryce_models_url": "http://127.0.0.1:9/v1/models",
            "kayock_voice_health_url": "http://127.0.0.1:9/health",
            "radar_url": "http://127.0.0.1:9/radar.gif",
            "radar_cache_seconds": 120,
            "weather_cache_seconds": 600,
            "services_cache_seconds": 12,
            "fleet_cache_seconds": 10,
            "echo_media_player": "media_player.echo_show_5_media_player",
            "echo_tts_entity": "tts.kayock_voice",
            "announce_timers": True,
            "announce_reminders": True,
            "device_entities": {},
            "routines": [
                {"id": "good_morning", "title": "Good Morning", "default_enabled": False},
                {"id": "dinner_time", "title": "Dinner Time", "default_enabled": False},
                {"id": "bedtime", "title": "Bedtime", "default_enabled": False},
            ],
            "family_messages": {
                "dinner_ready": {"label": "Dinner is ready", "text": "Dinner is ready."}
            },
        }
        cfg_path = tmp / "hub-config.json"
        cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
        os.environ["KAYOCK_HUB_CONFIG"] = str(cfg_path)
        os.environ["KAYOCK_HUB_STATE"] = str(tmp / "hub-state.json")
        os.environ["KAYOCK_PERSONALITY_STATE"] = str(tmp / "personality_state.json")
        personality.STATE_FILE = tmp / "personality_state.json"
        import kayock_hub as hub_module
        hub = hub_module
        importlib.reload(hub)

        cls.server = hub.ThreadingHTTPServer(("127.0.0.1", 0), hub.Handler)
        cls.server.daemon_threads = True
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.port}"

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        cls.tmpdir.cleanup()

    def setUp(self) -> None:
        personality.save_state(personality.default_state())
        with hub.STATE_LOCK:
            hub.STATE = hub._default_state()
            hub.save_state()

    def request(self, method: str, path: str, payload: dict | None = None):
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {"Accept": "application/json"}
        if payload is not None:
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(self.base + path, data=data, headers=headers, method=method)
        with urllib.request.urlopen(req, timeout=10) as resp:
            raw = resp.read()
            ctype = resp.headers.get_content_type()
            return resp.status, json.loads(raw) if ctype == "application/json" else raw.decode("utf-8")

    def test_health_and_personality_defaults(self) -> None:
        status, health = self.request("GET", "/healthz")
        self.assertEqual(status, 200)
        self.assertTrue(health["ok"])
        self.assertEqual(health["service"], "kayock-hub")

        status, view = self.request("GET", "/api/personality")
        self.assertEqual(status, 200)
        self.assertTrue(view["ok"])
        self.assertEqual(view["profile"], "default")
        self.assertEqual(view["intensity"], 60)
        self.assertFalse(view["quiet_now"])

        status, greeting = self.request("GET", "/api/voice/greeting")
        self.assertEqual(status, 200)
        self.assertIn(personality.SIGNATURE_GREETING, greeting)

    def test_voice_controls_and_personality_api(self) -> None:
        status, text = self.request("POST", "/api/voice/profile/cooking")
        self.assertEqual(status, 200)
        self.assertIn("Cooking mode on", text)
        status, view = self.request("GET", "/api/personality")
        self.assertEqual(view["profile"], "cooking")

        status, view = self.request("POST", "/api/personality/intensity", {"value": "high"})
        self.assertEqual(status, 200)
        self.assertEqual(view["intensity"], 90)

        status, text = self.request("POST", "/api/voice/personality_power/off")
        self.assertEqual(status, 200)
        self.assertIn("Personality is off", text)
        status, text = self.request("GET", "/api/voice/personality_status")
        self.assertIn("Personality is off", text)

        status, text = self.request("POST", "/api/voice/quiet_hours/off")
        self.assertIn("Quiet hours are off", text)
        status, text = self.request("POST", "/api/voice/quiet_hours/on")
        self.assertIn("Quiet hours are on", text)

        status, view = self.request("POST", "/api/personality/profile", {"profile": "default"})
        self.assertEqual(status, 200)
        self.assertEqual(view["profile"], "default")

    def test_timers_reminders_and_grocery(self) -> None:
        status, timer = self.request("POST", "/api/timers", {"name": "Test timer", "seconds": 60})
        self.assertEqual(status, 200)
        self.assertTrue(timer["ok"])
        tid = timer["timer"]["id"]
        status, text = self.request("GET", "/api/voice/timers")
        self.assertIn("Test timer", text)
        status, result = self.request("POST", f"/api/timers/{tid}/cancel", {})
        self.assertTrue(result["ok"])

        status, reminder = self.request("POST", "/api/reminders", {"text": "Check oven", "delay_seconds": 3600})
        self.assertEqual(status, 200)
        rid = reminder["reminder"]["id"]
        status, text = self.request("GET", "/api/voice/reminders")
        self.assertIn("Check oven", text)
        status, result = self.request("POST", f"/api/reminders/{rid}/delete", {})
        self.assertTrue(result["ok"])

        status, item = self.request("POST", "/api/grocery", {"text": "test apples"})
        self.assertEqual(status, 200)
        gid = item["item"]["id"]
        status, text = self.request("GET", "/api/voice/grocery")
        self.assertIn("test apples", text)
        status, result = self.request("POST", f"/api/grocery/{gid}/delete", {})
        self.assertTrue(result["ok"])

    def test_homepage_redirect_and_recipes(self) -> None:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            conn.request("GET", "/")
            resp = conn.getresponse()
            resp.read()
            self.assertEqual(resp.status, 302)
            self.assertEqual(resp.getheader("Location"), "http://127.0.0.1:3002/")
        finally:
            conn.close()
        status, recipes = self.request("GET", "/api/recipes")
        self.assertEqual(status, 200)
        self.assertGreaterEqual(len(recipes["recipes"]), 3)
        self.assertIn("pancakes", {r["id"] for r in recipes["recipes"]})


if __name__ == "__main__":
    unittest.main()
