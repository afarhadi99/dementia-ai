"""Speech service provider contracts without network access."""

import json
import unittest
from typing import ClassVar
from unittest.mock import patch

import httpx

from gateway.conversation import (
    MAX_TEXT_LENGTH,
    NO_SPEECH,
    AudioInput,
    ConversationError,
)
from gateway.settings import ConfigurationError, SpeechSettings, load_settings
from gateway.speech import MAX_TTS_RESPONSE_BYTES, SpeechService, create_speech_service

KEY = "synthetic-test-key"
CLIP = AudioInput(b"synthetic webm bytes", "audio/webm;codecs=opus")


def eleven(**overrides) -> SpeechSettings:
    values = {
        "tts_provider": "elevenlabs", "stt_provider": "elevenlabs", "elevenlabs_api_key": KEY,
        "elevenlabs_voice_id": "voice/Id 1", "elevenlabs_tts_model": "eleven_flash_v2_5",
        "elevenlabs_stt_model": "scribe_v2", "voice_speed": 0.85,
    }
    values.update(overrides)
    return SpeechSettings(**values)


def multipart_fields(request: httpx.Request) -> dict[str, str]:
    """Plain form fields of a multipart body, decoded loosely for assertions."""
    boundary = request.headers["content-type"].split("boundary=", 1)[1].encode()
    fields = {}
    for part in request.content.split(b"--" + boundary):
        head, _, value = part.partition(b"\r\n\r\n")
        if b'name="' not in head:
            continue
        name = head.split(b'name="', 1)[1].split(b'"', 1)[0].decode()
        fields[name] = value.rstrip(b"\r\n").decode("latin-1")
        if b"filename=" in head:
            fields[name + ".head"] = head.decode("latin-1")
    return fields


class SpeechTestCase(unittest.IsolatedAsyncioTestCase):
    def service(self, handler, settings: SpeechSettings | None = None) -> SpeechService:
        self.requests: list[httpx.Request] = []

        def record(request: httpx.Request) -> httpx.Response:
            request.read()
            self.requests.append(request)
            return handler(request)

        client = httpx.AsyncClient(transport=httpx.MockTransport(record), trust_env=False)
        self.addAsyncCleanup(client.aclose)
        return SpeechService(settings or eleven(), client)


class ElevenLabsSynthesisTest(SpeechTestCase):
    async def test_request_shape_and_audio(self):
        speech = self.service(lambda r: httpx.Response(200, content=b"ID3 mp3", headers={"content-type": "audio/mpeg"}))
        self.assertEqual(await speech.synthesize("  Hello, Kit.  "), (b"ID3 mp3", "audio/mpeg"))
        request = self.requests[0]
        self.assertEqual(request.method, "POST")
        self.assertEqual(request.url.host, "api.elevenlabs.io")
        self.assertEqual(request.url.raw_path, b"/v1/text-to-speech/voice%2FId%201?output_format=mp3_44100_128")
        self.assertEqual(request.headers["xi-api-key"], KEY)
        body = json.loads(request.content)
        self.assertEqual(body["text"], "Hello, Kit.")
        self.assertEqual(body["model_id"], "eleven_flash_v2_5")
        self.assertEqual(body["voice_settings"]["speed"], 0.85)
        self.assertIn("stability", body["voice_settings"])
        self.assertIn("similarity_boost", body["voice_settings"])

    async def test_failures_return_none(self):
        for status in (301, 401, 422, 429, 500, 503):
            with self.subTest(status=status):
                speech = self.service(
                    lambda r, status=status: httpx.Response(status, headers={"location": "https://elsewhere.test/"}),
                )
                self.assertIsNone(await speech.synthesize("Hello"))
                self.assertEqual(len(self.requests), 1)  # no redirect followed

    async def test_timeout_and_network_errors_return_none(self):
        for error in (httpx.ReadTimeout("slow"), httpx.ConnectError("down")):
            with self.subTest(error=type(error).__name__):
                def fail(request, error=error):
                    raise error
                speech = self.service(fail)
                with self.assertLogs("gateway.speech", "WARNING") as logs:
                    self.assertIsNone(await speech.synthesize("Private reply text"))
                self.assertNotIn("Private reply text", "".join(logs.output))

    async def test_oversized_and_non_audio_responses_return_none(self):
        big = b"x" * (MAX_TTS_RESPONSE_BYTES + 1)
        speech = self.service(lambda r: httpx.Response(200, content=big, headers={"content-type": "audio/mpeg"}))
        self.assertIsNone(await speech.synthesize("Hello"))

        sent = []

        async def chunks():
            for _ in range(20):  # no content-length: the limit must apply while streaming
                sent.append(1)
                yield b"x" * 1024 * 1024

        speech = self.service(lambda r: httpx.Response(200, content=chunks(), headers={"content-type": "audio/mpeg"}))
        with self.assertLogs("gateway.speech", "WARNING") as logs:
            self.assertIsNone(await speech.synthesize("Hello"))
        self.assertIn("response too large", "".join(logs.output))
        self.assertLess(len(sent), 20)

        speech = self.service(lambda r: httpx.Response(200, json={"detail": "x"}))
        self.assertIsNone(await speech.synthesize("Hello"))
        speech = self.service(lambda r: httpx.Response(200, content=b"", headers={"content-type": "audio/mpeg"}))
        self.assertIsNone(await speech.synthesize("Hello"))

    async def test_empty_or_overlong_text_is_not_sent(self):
        speech = self.service(lambda r: httpx.Response(200, content=b"mp3"))
        self.assertIsNone(await speech.synthesize("   "))
        self.assertIsNone(await speech.synthesize("a" * 1001))
        self.assertEqual(self.requests, [])


class ElevenLabsTranscriptionTest(SpeechTestCase):
    async def test_request_shape_and_text(self):
        speech = self.service(lambda r: httpx.Response(200, json={"language_code": "en", "text": "  Who is Sam?  ", "words": []}))
        self.assertTrue(speech.audio_input)
        self.assertEqual(await speech.transcribe(CLIP), "Who is Sam?")
        request = self.requests[0]
        self.assertEqual(str(request.url), "https://api.elevenlabs.io/v1/speech-to-text")
        self.assertEqual(request.headers["xi-api-key"], KEY)
        self.assertTrue(request.headers["content-type"].startswith("multipart/form-data"))
        fields = multipart_fields(request)
        self.assertEqual(fields["model_id"], "scribe_v2")
        self.assertEqual(fields["language_code"], "en")
        self.assertEqual(fields["file"], "synthetic webm bytes")
        self.assertIn('filename="speech.webm"', fields["file.head"])
        self.assertIn("Content-Type: audio/webm", fields["file.head"])

    async def test_empty_text_is_no_speech(self):
        for text in ("", "   "):
            speech = self.service(lambda r, text=text: httpx.Response(200, json={"text": text}))
            with self.assertRaises(ConversationError) as caught:
                await speech.transcribe(CLIP)
            self.assertEqual((caught.exception.status_code, caught.exception.detail), (422, NO_SPEECH))

    async def test_empty_audio_is_no_speech_without_a_request(self):
        speech = self.service(lambda r: httpx.Response(200, json={"text": "x"}))
        with self.assertRaises(ConversationError) as caught:
            await speech.transcribe(AudioInput(b"", "audio/webm"))
        self.assertEqual(caught.exception.detail, NO_SPEECH)
        self.assertEqual(self.requests, [])

    async def test_long_transcript_is_rejected(self):
        speech = self.service(lambda r: httpx.Response(200, json={"text": "a" * (MAX_TEXT_LENGTH + 1)}))
        with self.assertRaises(ConversationError) as caught:
            await speech.transcribe(CLIP)
        self.assertEqual((caught.exception.status_code, caught.exception.detail), (422, "Please try a shorter message."))

    async def test_provider_failures_are_503(self):
        def timeout(request):
            raise httpx.ReadTimeout("slow")
        handlers = [
            lambda r: httpx.Response(401),
            lambda r: httpx.Response(500),
            lambda r: httpx.Response(302, headers={"location": "https://elsewhere.test/"}),
            lambda r: httpx.Response(200, content=b"not json"),
            lambda r: httpx.Response(200, json={"transcripts": []}),
            lambda r: httpx.Response(200, content=b"{" + b" " * (2 * 1024 * 1024) + b"}"),
            timeout,
        ]
        for index, handler in enumerate(handlers):
            with self.subTest(index=index):
                speech = self.service(handler)
                with self.assertRaises(ConversationError) as caught:
                    await speech.transcribe(CLIP)
                self.assertEqual(caught.exception.status_code, 503)
                self.assertEqual(caught.exception.detail, "Microphone input is unavailable right now. You can type your message.")


    async def test_unreadable_clip_asks_to_try_again(self):
        for status in (400, 422):
            with self.subTest(status=status):
                speech = self.service(lambda r, status=status: httpx.Response(status, json={"detail": "too short"}))
                with self.assertRaises(ConversationError) as caught:
                    await speech.transcribe(CLIP)
                self.assertEqual((caught.exception.status_code, caught.exception.detail), (422, NO_SPEECH))


class DisabledProvidersTest(unittest.IsolatedAsyncioTestCase):
    async def test_none_providers(self):
        speech = create_speech_service(SpeechSettings())
        self.addAsyncCleanup(speech.aclose)
        self.assertFalse(speech.audio_input)
        self.assertEqual((speech.tts_provider, speech.stt_provider), ("none", "none"))
        self.assertIsNone(await speech.synthesize("Hello"))
        with self.assertRaises(ConversationError) as caught:
            await speech.transcribe(CLIP)
        self.assertEqual(
            (caught.exception.status_code, caught.exception.detail),
            (422, "Microphone input is unavailable. You can type your message."),
        )

    async def test_owned_client_is_closed_and_shared_client_is_not(self):
        speech = create_speech_service(eleven())
        client = speech._client
        await speech.aclose()
        self.assertTrue(client.is_closed)
        self.assertFalse(client.follow_redirects)
        self.assertFalse(client.trust_env)
        self.assertEqual(client.timeout.read, 15.0)

        shared = httpx.AsyncClient()
        self.addAsyncCleanup(shared.aclose)
        await SpeechService(eleven(), shared).aclose()
        self.assertFalse(shared.is_closed)


class ModalSpeechTest(SpeechTestCase):
    env: ClassVar[dict[str, str]] = {
        "LLM_PROVIDER": "none",
        "MODAL_STT_URL": "https://whisper.example.test/transcribe",
        "MODAL_TTS_URL": "https://piper.example.test/speak",
        "MODAL_PROXY_TOKEN_ID": "synthetic-modal-key",
        "MODAL_PROXY_TOKEN_SECRET": "synthetic-modal-secret",
    }

    async def test_expo_recording_and_wav_contract(self):
        wav = b"RIFF\x40\x00\x00\x00WAVE" + bytes(65)

        def respond(request: httpx.Request) -> httpx.Response:
            if request.url.host == "whisper.example.test":
                return httpx.Response(200, json={"text": "  Who is Maya?  "})
            return httpx.Response(200, content=wav, headers={"Content-Type": "audio/wav"})

        speech = self.service(respond, load_settings(self.env).speech)
        clip = AudioInput(b"Expo AAC recording", "audio/mp4")
        self.assertTrue(speech.audio_input)
        self.assertEqual(await speech.transcribe(clip), "Who is Maya?")
        self.assertEqual(await speech.synthesize("  Maya is your granddaughter. "), (wav, "audio/wav"))
        stt, tts = self.requests
        self.assertEqual((str(stt.url), str(tts.url)), (self.env["MODAL_STT_URL"], self.env["MODAL_TTS_URL"]))
        self.assertEqual(stt.content, clip.data)
        self.assertEqual(stt.headers["content-type"], "audio/mp4")
        self.assertEqual(tts.headers["accept"], "audio/wav")
        self.assertEqual(json.loads(tts.content), {"text": "Maya is your granddaughter."})
        for request in self.requests:
            self.assertEqual(request.headers["modal-key"], self.env["MODAL_PROXY_TOKEN_ID"])
            self.assertEqual(request.headers["modal-secret"], self.env["MODAL_PROXY_TOKEN_SECRET"])
            self.assertNotIn("xi-api-key", request.headers)

    async def test_provider_rejection_preserves_typed_and_caption_paths(self):
        settings = load_settings(self.env).speech
        for status, expected in (
            (422, (422, NO_SPEECH)),
            (413, (413, "Try a recording under one minute.")),
            (401, (503, "Microphone input is unavailable right now. You can type your message.")),
        ):
            with self.subTest(status=status):
                speech = self.service(lambda r, status=status: httpx.Response(status), settings)
                with self.assertRaises(ConversationError) as caught:
                    await speech.transcribe(CLIP)
                self.assertEqual((caught.exception.status_code, caught.exception.detail), expected)
        speech = self.service(
            lambda r: httpx.Response(200, content=bytes(96), headers={"Content-Type": "audio/wav"}),
            settings,
        )
        self.assertIsNone(await speech.synthesize("The caption is still available."))

    def test_settings_require_https_and_full_credentials(self):
        settings = load_settings({
            **self.env,
            "MODAL_SPEECH_KEY": "dedicated-key",
            "MODAL_SPEECH_SECRET": "dedicated-secret",
        }).speech
        self.assertEqual((settings.stt_provider, settings.tts_provider), ("modal", "modal"))
        self.assertEqual((settings.modal_key, settings.modal_secret), ("dedicated-key", "dedicated-secret"))
        self.assertNotIn("dedicated-secret", repr(settings))
        with self.assertRaisesRegex(ConfigurationError, "proxy credentials"):
            load_settings({**self.env, "MODAL_SPEECH_KEY": "incomplete"})
        with self.assertRaisesRegex(ConfigurationError, "HTTPS"):
            load_settings({**self.env, "MODAL_STT_URL": "http://whisper.example.test"})


class LocalProvidersTest(unittest.IsolatedAsyncioTestCase):
    def local(self, **overrides) -> SpeechService:
        settings = SpeechSettings(tts_provider="piper", stt_provider="local", piper_voice_path="voice.onnx",
                                  local_asr_path="asr-model", voice_speed=0.8, **overrides)
        speech = SpeechService(settings)
        self.addAsyncCleanup(speech.aclose)
        self.assertIsNone(speech._client)
        return speech

    async def test_piper_is_called_with_speed(self):
        with patch("gateway.profile_tts.synthesize", return_value=b"RIFF wav") as synthesize:
            self.assertEqual(await self.local().synthesize("Hello"), (b"RIFF wav", "audio/wav"))
        synthesize.assert_called_once_with("Hello", "voice.onnx", 0.8)

    async def test_piper_busy_or_failure_returns_none(self):
        with patch("gateway.profile_tts.synthesize", return_value=b""):
            self.assertIsNone(await self.local().synthesize("Hello"))
        for error in (ImportError(), RuntimeError(), ValueError(), OSError()):
            with patch("gateway.profile_tts.synthesize", side_effect=error):
                self.assertIsNone(await self.local().synthesize("Hello"))

    async def test_local_transcription(self):
        with patch("gateway.local_speech.transcribe", return_value=" Good morning ") as transcribe:
            self.assertEqual(await self.local().transcribe(CLIP), "Good morning")
        transcribe.assert_called_once_with(CLIP.data, "asr-model")

    async def test_local_transcription_errors(self):
        cases = [
            (ValueError("No speech"), 422, NO_SPEECH),
            (ImportError(), 503, "Microphone input is unavailable right now. You can type your message."),
            (RuntimeError("busy"), 503, "Microphone input is unavailable right now. You can type your message."),
        ]
        for error, status, detail in cases:
            with self.subTest(error=type(error).__name__), patch("gateway.local_speech.transcribe", side_effect=error):
                with self.assertRaises(ConversationError) as caught:
                    await self.local().transcribe(CLIP)
                self.assertEqual((caught.exception.status_code, caught.exception.detail), (status, detail))
        with patch("gateway.local_speech.transcribe", return_value="  "):
            with self.assertRaises(ConversationError) as caught:
                await self.local().transcribe(CLIP)
            self.assertEqual(caught.exception.detail, NO_SPEECH)


class PiperSpeedTest(unittest.TestCase):
    def test_speed_maps_to_length_scale_and_default_is_unchanged(self):
        from dataclasses import dataclass

        from gateway import profile_tts

        @dataclass(frozen=True)
        class Config:
            length_scale: float

        seen = []

        class Voice:
            def synthesize_wav(self, text, output, syn_config):
                seen.append(syn_config.length_scale)
                output.setnchannels(1)
                output.setsampwidth(2)
                output.setframerate(16000)
                output.writeframes(b"\0\0" * 100)

        with patch.object(profile_tts, "_load_voice", return_value=(Voice(), Config(1.12))):
            self.assertTrue(profile_tts.synthesize("Hi", "voice.onnx"))
            self.assertTrue(profile_tts.synthesize("Hi", "voice.onnx", speed=0.8))
            with self.assertRaises(ValueError):
                profile_tts.synthesize("Hi", "voice.onnx", speed=5)
        self.assertEqual(seen, [1.12, 1.25])


if __name__ == "__main__":
    unittest.main()
