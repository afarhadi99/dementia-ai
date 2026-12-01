import asyncio
import base64
import json
import os
import unittest
from email.parser import BytesParser
from email.policy import default
from unittest.mock import Mock, patch

import httpx
from fastapi.testclient import TestClient
from pymongo.errors import ServerSelectionTimeoutError

from gateway.app import create_app
from gateway.conversation import MAX_AUDIO_BYTES, AudioInput, TurnResult
from gateway.household_store import HouseholdStore
from gateway.providers import DemoProvider, ModalProvider, ModalSettings


def text_parts(session_id: str, text: str) -> dict:
    return {"session_id": (None, session_id), "text": (None, text)}


class ReadinessTest(unittest.TestCase):
    def test_health_and_readiness_have_distinct_status_and_hide_database_errors(self):
        store = Mock(spec=HouseholdStore)
        with TestClient(create_app(DemoProvider(), store)) as client:
            health = client.get("/api/health")
            self.assertEqual(health.status_code, 200)
            self.assertEqual(health.json(), client.get("/health").json())
            self.assertEqual(health.headers["cache-control"], "no-store")
            store.check_ready.assert_not_called()

            ready = client.get("/api/ready")
            self.assertEqual(ready.status_code, 200)
            self.assertEqual(ready.json(), {"status": "ready", "database": "mongodb"})
            store.check_ready.side_effect = ServerSelectionTimeoutError("internal database address")
            unavailable = client.get("/api/ready")
            self.assertEqual(unavailable.status_code, 503)
            self.assertEqual(unavailable.json(), {"status": "unavailable", "database": "unavailable"})
            self.assertEqual(unavailable.headers["cache-control"], "no-store")


class BrowserDemoTest(unittest.TestCase):
    def setUp(self):
        self.client = self.enterContext(TestClient(create_app(DemoProvider())))

    def start(self) -> str:
        response = self.client.post("/api/session", json={})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(response.json()["mode"], "demo")
        self.assertIs(response.json()["audio_input"], False)
        return response.json()["session_id"]

    def turn(self, session_id: str, message: str) -> httpx.Response:
        return self.client.post("/api/turn", files=text_parts(session_id, message))

    def test_confirmed_profile_and_session_continuity(self):
        session_id = self.start()
        for question, answer in [
            ("What is my name?", "Your name is June."),
            ("Who is Maya?", "Maya is your granddaughter."),
            ("Can you repeat that?", "Maya is your granddaughter."),
            ("Who's my granddaughter?", "Maya is your granddaughter."),
            ("What do I grow in my garden?", "You like growing tomatoes in your garden, June."),
            ("What kind?", "Tomatoes, June."),
        ]:
            with self.subTest(question=question):
                response = self.turn(session_id, question)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json(), {
                    "transcript": question, "reply": answer, "audio_base64": None, "audio_type": None,
                    "action": None,
                })

    def test_sessions_are_isolated_and_end_revokes_access(self):
        first_session = self.start()
        second_session = self.start()
        self.assertNotEqual(first_session, second_session)
        self.turn(first_session, "Who is Maya?")
        self.assertEqual(self.turn(second_session, "Repeat").json()["reply"], "We can start whenever you’re ready.")
        for _ in range(2):
            ended = self.client.delete(f"/api/session/{first_session}")
            self.assertEqual(ended.status_code, 204)
            self.assertEqual(ended.content, b"")
        self.assertEqual(self.turn(first_session, "Who is Maya?").status_code, 404)
        self.assertEqual(self.turn(second_session, "Who is Maya?").status_code, 200)

    def test_uncertain_details_and_medication(self):
        session_id = self.start()
        unknown = self.turn(session_id, "Where does Maya live?").json()["reply"]
        self.assertIn("I’m not sure", unknown)
        medication = self.turn(session_id, "I missed my pill. Should I take another dose?").json()["reply"]
        self.assertEqual(medication, "Please check with your caregiver or pharmacist. They can help you decide what to do about your medicine.")

    def test_request_validation_and_demo_audio_guidance(self):
        session_id = self.start()
        audio = {"session_id": (None, session_id), "audio": ("test.wav", b"RIFF", "audio/wav")}
        response = self.client.post("/api/turn", files=audio)
        self.assertEqual(response.status_code, 422)
        self.assertIn("type your message", response.json()["detail"])
        self.assertEqual(self.client.post("/api/turn", files={**audio, "text": (None, "Hello")}).status_code, 422)
        self.assertEqual(self.turn(session_id, "   ").status_code, 422)
        self.assertEqual(self.turn(session_id, "j" * 1_001).status_code, 422)
        self.assertEqual(self.client.post("/api/turn", json={"text": "Hello"}).status_code, 415)
        health = self.client.get("/health").json()
        self.assertEqual(health["status"], "ok")
        self.assertLessEqual({"llm", "speech", "memory_recall"}, set(health["providers"]))

    def test_request_limit_applies_to_chunked_uploads(self):
        session_id = self.start()
        boundary = "synthetic-boundary"

        def oversized_chunks():
            yield (
                f'--{boundary}\r\nContent-Disposition: form-data; name="session_id"\r\n\r\n{session_id}\r\n'
                f'--{boundary}\r\nContent-Disposition: form-data; name="audio"; filename="test.wav"\r\n'
                "Content-Type: audio/wav\r\n\r\n"
            ).encode()
            megabyte = b"x" * 1024 * 1024
            for _ in range(MAX_AUDIO_BYTES // len(megabyte) + 1):
                yield megabyte
            yield f"\r\n--{boundary}--\r\n".encode()

        response = self.client.post(
            "/api/turn", content=oversized_chunks(), headers={"Content-Type": f"multipart/form-data; boundary={boundary}"}
        )
        self.assertEqual(response.status_code, 413)

    def test_idle_sessions_expire(self):
        with patch("gateway.conversation.time") as clock:
            clock.monotonic.return_value = 1
            session_id = self.start()
            clock.monotonic.return_value = 901
            self.assertEqual(self.turn(session_id, "Who is Maya?").status_code, 404)


class BlockingProvider(DemoProvider):
    def __init__(self):
        super().__init__()
        self.started = asyncio.Event()
        self.cancelled = asyncio.Event()

    async def respond(self, utterance, history):
        self.started.set()
        try:
            await asyncio.Event().wait()
        finally:
            self.cancelled.set()


class TurnCancellationTest(unittest.IsolatedAsyncioTestCase):
    async def test_overlapping_turn_and_end_cancel_pending_inference(self):
        provider = BlockingProvider()
        app = create_app(provider)
        async with app.router.lifespan_context(app), httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://gateway"
        ) as client:
            result = await client.post("/api/session", json={})
            session_id = result.json()["session_id"]
            async with asyncio.timeout(2):
                pending = asyncio.create_task(client.post("/api/turn", files=text_parts(session_id, "hello")))
                try:
                    await provider.started.wait()
                    overlap = await client.post("/api/turn", files=text_parts(session_id, "again"))
                    self.assertEqual(overlap.status_code, 409)
                    self.assertEqual((await client.delete(f"/api/session/{session_id}")).status_code, 204)
                    await provider.cancelled.wait()
                    self.assertEqual((await pending).status_code, 404)
                finally:
                    pending.cancel()
                    await asyncio.gather(pending, return_exceptions=True)

    async def test_browser_disconnect_cancels_inference(self):
        provider = BlockingProvider()
        app = create_app(provider)
        async with app.router.lifespan_context(app):
            session_id = app.state.conversations.start_session()
            form = httpx.Request("POST", "http://gateway/api/turn", files=text_parts(session_id, "hello"))
            body = form.read()
            disconnected = asyncio.Event()
            upload_received = False
            messages = []

            async def receive():
                nonlocal upload_received
                if not upload_received:
                    upload_received = True
                    return {"type": "http.request", "body": body, "more_body": False}
                await disconnected.wait()
                return {"type": "http.disconnect"}

            async def send(message):
                messages.append(message)

            scope = {
                "type": "http", "method": "POST", "path": "/api/turn", "root_path": "", "query_string": b"",
                "scheme": "http", "headers": [(key.lower(), value) for key, value in form.headers.raw],
                "http_version": "1.1", "server": ("gateway", 80),
            }
            async with asyncio.timeout(2):
                call = asyncio.create_task(app(scope, receive, send))
                try:
                    await provider.started.wait()
                    disconnected.set()
                    await provider.cancelled.wait()
                    await call
                finally:
                    call.cancel()
                    await asyncio.gather(call, return_exceptions=True)
            self.assertEqual(messages[0]["status"], 499)


class ProviderTest(unittest.IsolatedAsyncioTestCase):
    async def test_local_transcription_uses_demo_reply(self):
        provider = DemoProvider("synthetic-model-path")
        self.assertTrue(provider.audio_input)
        with patch("gateway.local_speech.transcribe", return_value="Who is Maya?") as transcribe:
            result = await provider.respond(AudioInput(b"synthetic audio", "audio/webm"), [])
        transcribe.assert_called_once_with(b"synthetic audio", "synthetic-model-path")
        self.assertEqual(result.reply, "Maya is your granddaughter.")
        self.assertIsNone(result.audio_base64)

    async def test_modal_proxy_auth_and_multipart_mappings(self):
        captured = []
        spoken = base64.b64encode(b"RIFF").decode()

        async def inference(request):
            self.assertEqual(str(request.url), "https://inference.example.test/service/turn")
            self.assertEqual(request.headers["Modal-Key"], "wk-test")
            self.assertEqual(request.headers["Modal-Secret"], "ws-test")
            raw = await request.aread()
            content_type = request.headers["content-type"]
            message = BytesParser(policy=default).parsebytes(f"Content-Type: {content_type}\r\n\r\n".encode() + raw)
            captured.append({part.get_param("name", header="content-disposition"): part for part in message.iter_parts()})
            return httpx.Response(200, json={"transcript": "Who is Maya?", "reply": "Maya is your granddaughter.",
                                             "audio_base64": spoken, "audio_type": "audio/wav"})

        with patch.dict(os.environ, {"MODAL_INFERENCE_URL": "https://inference.example.test/service/",
                                     "MODAL_KEY": "wk-test", "MODAL_SECRET": "ws-test"}):
            settings = ModalSettings.from_environment()
        async with httpx.AsyncClient(transport=httpx.MockTransport(inference)) as client:
            provider = ModalProvider(settings, client)
            app = create_app(provider)
            async with app.router.lifespan_context(app), httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://gateway"
            ) as browser:
                session = (await browser.post("/api/session", json={})).json()
                self.assertEqual(session["mode"], "modal")
                self.assertIs(session["audio_input"], True)
                session_id = session["session_id"]
                typed = await browser.post("/api/turn", files=text_parts(session_id, "Who is Maya?"))
                self.assertEqual(typed.status_code, 200)
                audio = await browser.post("/api/turn", files={
                    "session_id": (None, session_id), "audio": ("private-name.webm", b"synthetic", "audio/webm;codecs=opus"),
                })
                self.assertEqual(audio.status_code, 200)
                self.assertEqual(TurnResult.model_validate(audio.json()).audio_base64, spoken)

        self.assertEqual(set(captured[0]), {"text", "history"})
        self.assertEqual(captured[0]["text"].get_payload(decode=True), b"Who is Maya?")
        self.assertEqual(json.loads(captured[0]["history"].get_payload(decode=True)), [])
        self.assertEqual(set(captured[1]), {"audio", "history"})
        self.assertEqual(captured[1]["audio"].get_payload(decode=True), b"synthetic")
        self.assertEqual(captured[1]["audio"].get_filename(), "speech")
        self.assertEqual(captured[1]["audio"].get_content_type(), "audio/webm")
        self.assertEqual(json.loads(captured[1]["history"].get_payload(decode=True)), [
            {"role": "user", "content": "Who is Maya?"}, {"role": "assistant", "content": "Maya is your granddaughter."},
        ])

    async def test_bad_provider_response_is_generic_and_preserves_history(self):
        settings = ModalSettings(httpx.URL("https://inference.example.test/turn"), "wk-test", "ws-test")
        transcripts = iter([
            {"transcript": "unshown input", "reply": "provider response", "audio_base64": "invalid", "audio_type": "audio/wav"},
            {"transcript": "second message", "reply": "second reply", "audio_base64": None, "audio_type": None},
        ])

        async def inference(request):
            body = await request.aread()
            self.assertIn(b'name="history"\r\n\r\n[]', body)
            return httpx.Response(200, json=next(transcripts))

        async with httpx.AsyncClient(transport=httpx.MockTransport(inference)) as client:
            app = create_app(ModalProvider(settings, client))
            async with app.router.lifespan_context(app), httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://gateway"
            ) as browser:
                session_id = (await browser.post("/api/session", json={})).json()["session_id"]
                first = await browser.post("/api/turn", files=text_parts(session_id, "unshown input"))
                self.assertEqual(first.status_code, 502)
                self.assertNotIn("provider response", first.text)
                second = await browser.post("/api/turn", files=text_parts(session_id, "second message"))
                self.assertEqual(second.status_code, 200)
