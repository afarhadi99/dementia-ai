"""Exercise real offline ASR with a synthesized English WebM browser-format fixture."""

import os
from pathlib import Path
import unittest

from fastapi.testclient import TestClient

from gateway.app import create_app
from gateway.providers import DemoProvider


@unittest.skipUnless(os.environ.get("DEMO_ASR_PATH"), "requires a local Whisper model")
class SpokenDemoTest(unittest.TestCase):
    def test_recorded_question_uses_profile_and_session_ends(self):
        provider = DemoProvider(os.environ["DEMO_ASR_PATH"])
        question = Path(__file__).parent / "fixtures" / "granddaughter.webm"
        with TestClient(create_app(provider)) as client:
            session = client.post("/api/session", json={}).json()
            self.assertTrue(session["audio_input"])
            fields = {"session_id": (None, session["session_id"])}
            with question.open("rb") as audio:
                response = client.post(
                    "/api/turn", files={**fields, "audio": ("question.webm", audio, "audio/webm")}
                )
            self.assertEqual(response.status_code, 200, response.text)
            self.assertIn("granddaughter", response.json()["transcript"].lower())
            self.assertIn("Maya", response.json()["reply"])
            self.assertEqual(client.delete("/api/session/" + session["session_id"]).status_code, 204)
            self.assertEqual(client.post("/api/turn", files={**fields, "text": (None, "repeat")}).status_code, 404)
