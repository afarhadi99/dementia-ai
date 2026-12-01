import asyncio
import os
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from gateway.app import create_app
from gateway.conversation import TurnResult
from gateway.households import HouseholdStore
from gateway.providers import DemoProvider


class HouseholdConversationTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"DEMO_ASR_PATH": "", "PIPER_VOICE_PATH": ""}))
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.app = create_app(DemoProvider(), HouseholdStore(Path(folder) / "household.db"))
        self.client = self.enterContext(TestClient(self.app, headers={"X-Companion-Request": "1"}))

    def register(self, email="person@example.test"):
        response = self.client.post("/api/household/register", json={
            "email": email, "password": "for tests only 123", "preferred_name": "Ada",
            "timezone": "UTC", "setup_mode": "self", "consent": True,
        })
        self.assertEqual(response.status_code, 201, response.text)

    def start(self):
        response = self.client.post("/api/companion/session")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["mode"], "household")
        return response.json()["session_id"]

    def ask(self, session, text="Tell me about Rosa.", path="/api/companion/turn"):
        return self.client.post(path, files={"session_id": (None, session), "text": (None, text)})

    def test_family_correction_and_public_sample_isolation(self):
        self.register()
        person = self.client.post("/api/household/family", json={"name": "Rosa", "relationship": "sister"}).json()
        session = self.start()
        self.assertEqual(self.ask(session).json()["reply"], "Rosa is your sister.")
        self.assertEqual(self.ask(session, path="/api/turn").status_code, 404)
        self.client.delete("/api/session/" + session)
        self.assertEqual(self.ask(session).status_code, 200)
        self.client.patch("/api/household/family/" + person["id"], json={"relationship": "aunt"}).raise_for_status()
        self.assertEqual(self.ask(session).status_code, 410)
        self.assertEqual(self.ask(self.start()).json()["reply"], "Rosa is your aunt.")

    def test_cookie_binding_and_device_revocation(self):
        self.register()
        owner_session = self.start()
        code = self.client.post("/api/household/devices/pairing", json={"label": "Companion tablet"}).json()["code"]
        owner = self.client.cookies.get("companion_identity")
        self.client.cookies.clear()
        self.client.post("/api/household/devices/redeem", json={"code": code}).raise_for_status()
        device_session = self.start()
        self.assertEqual(self.ask(owner_session).status_code, 404)
        device = self.client.cookies.get("companion_identity")
        self.client.cookies.clear()
        self.client.cookies.set("companion_identity", owner)
        state = self.client.get("/api/household/state").json()
        self.client.delete("/api/household/devices/" + state["devices"][0]["id"]).raise_for_status()
        self.client.cookies.clear()
        self.client.cookies.set("companion_identity", device)
        self.assertEqual(self.ask(device_session).status_code, 401)

    def test_turn_finishing_after_sharing_is_disabled_returns_no_profile(self):
        self.register()
        session = self.start()
        began, release = threading.Event(), threading.Event()

        class SlowProvider:
            async def respond(self, utterance, history):
                began.set()
                await asyncio.to_thread(release.wait, 5)
                return TurnResult(transcript=utterance, reply="Private reply", audio_base64=None, audio_type=None)

        with patch.object(self.app.state.profile_voice, "for_profile", return_value=SlowProvider()):
            with ThreadPoolExecutor(max_workers=1) as pool:
                pending = pool.submit(self.ask, session)
                try:
                    self.assertTrue(began.wait(5))
                    self.client.put("/api/household/consent", json={"consent": False}).raise_for_status()
                finally:
                    release.set()
                result = pending.result(10)
        self.assertEqual(result.status_code, 403)
        self.assertNotIn("Private reply", result.text)
        self.assertEqual(self.client.post("/api/companion/session").status_code, 403)
