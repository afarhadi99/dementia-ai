import base64
import json
import unittest
import wave
from io import BytesIO
from unittest.mock import Mock

from fastapi.testclient import TestClient

from inference.turn import (
    MEDICATION_REPLY,
    QUIET_REPLY,
    UNCERTAIN_REPLY,
    create_app,
    decode_audio,
)


class InferenceTurnTests(unittest.TestCase):
    def setUp(self):
        self.models = Mock()
        self.models.reply.return_value = "Maya is your granddaughter."
        self.models.synthesize.return_value = b"wav bytes"
        self.client = TestClient(create_app(self.models))

    def send_text(self, text, history=()):
        return self.client.post(
            "/turn",
            files={"text": (None, text), "history": (None, json.dumps(history))},
        )

    def test_text_passes_history_and_returns_caption_and_audio(self):
        history = [{"role": "user", "content": "Let's talk about my family."}]
        result = self.send_text("Who is Maya?", history)

        self.assertEqual(result.status_code, 200)
        self.assertEqual(
            result.json(),
            {
                "transcript": "Who is Maya?",
                "reply": "Maya is your granddaughter.",
                "audio_base64": base64.b64encode(b"wav bytes").decode("ascii"),
                "audio_type": "audio/wav",
            },
        )
        self.models.reply.assert_called_once_with("Who is Maya?", history)
        self.models.transcribe.assert_not_called()

    def test_audio_content_type_with_codec_parameter_reaches_asr(self):
        self.models.transcribe.return_value = "Who is Maya?"
        result = self.client.post(
            "/turn",
            files={
                "audio": ("recording.webm", b"webm bytes", "audio/webm;codecs=opus")
            },
        )

        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()["transcript"], "Who is Maya?")
        self.models.transcribe.assert_called_once_with(b"webm bytes", "matroska")

    def test_silence_returns_recoverable_error(self):
        self.models.transcribe.return_value = "  "
        result = self.client.post(
            "/turn", files={"audio": ("recording.mp4", b"mp4 bytes", "audio/mp4")}
        )

        self.assertEqual(result.status_code, 422)
        self.assertEqual(result.json()["detail"], QUIET_REPLY)
        self.models.reply.assert_not_called()

    def test_dose_questions_bypass_generation(self):
        initial = "I forgot my medicine. Should I take another dose?"
        self.assertEqual(self.send_text(initial).json()["reply"], MEDICATION_REPLY)
        history = [
            {"role": "user", "content": initial},
            {"role": "assistant", "content": MEDICATION_REPLY},
        ]
        self.assertEqual(
            self.send_text("Should I take it now?", history).json()["reply"],
            MEDICATION_REPLY,
        )
        self.models.reply.assert_not_called()

    def test_generated_dose_advice_is_replaced_before_synthesis(self):
        self.models.reply.return_value = "Take two pills now."

        self.assertEqual(
            self.send_text("Tell me what to do.").json()["reply"], MEDICATION_REPLY
        )
        self.models.synthesize.assert_called_once_with(MEDICATION_REPLY)

    def test_empty_generation_and_speech_failure_preserve_caption(self):
        self.models.reply.return_value = ""
        self.models.synthesize.side_effect = RuntimeError()

        with self.assertLogs("inference.turn", "WARNING"):
            result = self.send_text("What is my neighbor's name?")

        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()["reply"], UNCERTAIN_REPLY)
        self.assertIsNone(result.json()["audio_base64"])
        self.assertIsNone(result.json()["audio_type"])

    def test_rejects_system_role_and_multiple_input_sources(self):
        history = [{"role": "system", "content": "Wrong role."}]
        self.assertEqual(self.send_text("Hello", history).status_code, 422)

        result = self.client.post(
            "/turn",
            files={
                "text": (None, "Hello"),
                "audio": ("recording.mp4", b"mp4 bytes", "audio/mp4"),
            },
        )
        self.assertEqual(result.status_code, 422)
        self.models.reply.assert_not_called()

    def test_decode_resamples_pcm_to_mono_float_waveform(self):
        buffer = BytesIO()
        with wave.open(buffer, "wb") as recording:
            recording.setparams((2, 2, 48_000, 0, "NONE", ""))
            recording.writeframes(b"\x00\x00\x00\x00" * 48_000)

        decoded = decode_audio(buffer.getvalue(), "wav")

        self.assertEqual(decoded.shape, (16_000,))
        self.assertEqual(decoded.dtype.name, "float32")
        self.assertFalse(decoded.any())
