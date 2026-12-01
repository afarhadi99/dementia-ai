"""Verify that the gateway speaks the actual inference app's HTTP contract offline."""

import base64
from pathlib import Path
import unittest

import httpx

from gateway.conversation import AudioInput, ConversationService
from gateway.providers import ModalProvider, ModalSettings
from inference.turn import create_app


class SyntheticModels:
    def __init__(self):
        self.history = []
        self.received_audio = b""

    def transcribe(self, audio, audio_format):
        self.received_audio = audio
        return "Who is Maya?"

    def reply(self, transcript, history):
        self.history = history
        return "Maya is your granddaughter."

    def synthesize(self, reply):
        return b"test audio"


class ModalContractTest(unittest.IsolatedAsyncioTestCase):
    async def test_text_then_browser_audio_with_session_history(self):
        models = SyntheticModels()
        transport = httpx.ASGITransport(app=create_app(models))
        settings = ModalSettings(httpx.URL("https://inference.test/turn"), "test-key", "test-secret")
        async with httpx.AsyncClient(transport=transport) as client:
            service = ConversationService(ModalProvider(settings, client))
            session = service.start_session()
            try:
                first = await service.turn(session, "Hello")
                self.assertEqual(first.transcript, "Hello")
                clip = (Path(__file__).parent / "fixtures/granddaughter.webm").read_bytes()
                result = await service.turn(session, AudioInput(clip, "audio/webm"))
                self.assertEqual(models.received_audio, clip)
                self.assertEqual(models.history, [
                    {"role": "user", "content": "Hello"},
                    {"role": "assistant", "content": first.reply},
                ])
                self.assertEqual(result.transcript, "Who is Maya?")
                self.assertEqual(result.audio_type, "audio/wav")
                self.assertEqual(base64.b64decode(result.audio_base64), b"test audio")
            finally:
                await service.close()
