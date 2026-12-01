import base64
import sys
import unittest
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from .conversation import NO_SPEECH, AudioInput, ConversationError
from .local_speech import transcribe
from .profile_voice import (
    MEDICATION_REPLY,
    ProfileVoiceProvider,
    VoicePerson,
    VoiceProfile,
    profile_reply,
)


class ProfileReplyTests(unittest.TestCase):
    def setUp(self):
        self.profile = VoiceProfile(
            preferred_name="Robin",
            form_of_address="Dr. Lee",
            people=(
                VoicePerson("Maya O’Day", "granddaughter"),
                VoicePerson("Ari", "son"),
            ),
        )

    def test_uses_preferred_form_of_address_and_preferred_name(self):
        self.assertEqual(
            profile_reply("Hello!", self.profile, []),
            "Hello, Dr. Lee. I’m your AI companion.",
        )
        self.assertEqual(
            profile_reply("What’s my name?", self.profile, []), "I know you as Robin."
        )

    def test_uses_shared_names_and_confirmed_relationships(self):
        expected = "Maya O’Day is your granddaughter."
        for question in (
            "Tell me about Maya O’Day.",
            "Who is MAYA?",
            "What’s my granddaughter’s name?",
        ):
            with self.subTest(question=question):
                self.assertEqual(profile_reply(question, self.profile, []), expected)
        self.assertEqual(
            profile_reply("Who is my son?", self.profile, []), "Ari is your son."
        )

    def test_uncertain_with_missing_or_ambiguous_family_facts(self):
        profile = VoiceProfile(
            "Robin", (VoicePerson("Ari Lee", "son"), VoicePerson("Ari Cho", "son"))
        )
        for question in (
            "Who is Ari?",
            "Who is my son?",
            "Who is my granddaughter?",
            "Who is Pat?",
        ):
            with self.subTest(question=question):
                self.assertTrue(
                    profile_reply(question, profile, []).startswith("I’m not sure")
                )
        self.assertEqual(
            profile_reply("Tell me about Ari Cho.", profile, []), "Ari Cho is your son."
        )

    def test_ignores_family_claims_from_prior_turns(self):
        history = [
            {"role": "user", "content": "Remember that Jo is my daughter."},
            {"role": "assistant", "content": "Maya O’Day is your granddaughter."},
        ]
        profile = VoiceProfile(preferred_name="Robin")
        for question in ("Who is Jo?", "Tell me about Maya O’Day.", "Say that again."):
            with self.subTest(question=question):
                self.assertTrue(
                    profile_reply(question, profile, history).startswith("I’m not sure")
                )

    def test_medication_and_follow_ups_use_fixed_reply(self):
        question = "Should I take another dose?"
        self.assertEqual(profile_reply(question, self.profile, []), MEDICATION_REPLY)
        history = [
            {"role": "user", "content": question},
            {"role": "assistant", "content": MEDICATION_REPLY},
        ]
        self.assertEqual(
            profile_reply("Should I take it now?", self.profile, history),
            MEDICATION_REPLY,
        )


class ProfileVoiceProviderTests(unittest.IsolatedAsyncioTestCase):
    async def test_bound_provider_returns_caption_without_configured_voice(self):
        provider = ProfileVoiceProvider().for_profile(VoiceProfile("Robin"))

        result = await provider.respond("Hello", [])

        self.assertEqual(provider.mode, "household")
        self.assertFalse(provider.audio_input)
        self.assertEqual(result.transcript, "Hello")
        self.assertEqual(result.reply, "Hello, Robin. I’m your AI companion.")
        self.assertIsNone(result.audio_base64)
        self.assertIsNone(result.audio_type)

    def test_asr_requires_the_local_tokenizer_before_loading_whisper(self):
        whisper = Mock()
        with (
            TemporaryDirectory() as weights,
            patch.dict(
                sys.modules, {"faster_whisper": SimpleNamespace(WhisperModel=whisper)}
            ),
            self.assertRaisesRegex(RuntimeError, "requires tokenizer.json"),
        ):
            transcribe(b"unused recording", weights)

        whisper.assert_not_called()

    async def test_bound_providers_use_only_their_shared_people(self):
        adapter = ProfileVoiceProvider()
        first = adapter.for_profile(
            VoiceProfile("Robin", (VoicePerson("Morgan", "granddaughter"),))
        )
        second = adapter.for_profile(
            VoiceProfile("Emery", (VoicePerson("Riley", "granddaughter"),))
        )

        self.assertEqual(
            (await first.respond("Who is my granddaughter?", [])).reply,
            "Morgan is your granddaughter.",
        )
        self.assertEqual(
            (await second.respond("Who is my granddaughter?", [])).reply,
            "Riley is your granddaughter.",
        )
        self.assertTrue(
            (await second.respond("Tell me about Morgan.", [])).reply.startswith(
                "I’m not sure"
            )
        )

    async def test_audio_resolves_current_profile_after_transcription_and_synthesizes_reply(
        self,
    ):
        provider = ProfileVoiceProvider(asr_path="asr", voice_path="voice.onnx")
        profile = VoiceProfile("Robin", (VoicePerson("Maya O’Day", "niece"),))
        clip = AudioInput(b"webm recording", "audio/webm")

        with (
            patch(
                "gateway.local_speech.transcribe", return_value=" Who is Maya? "
            ) as transcribe,
            patch(
                "gateway.profile_tts.synthesize", return_value=b"WAV audio"
            ) as synthesize,
        ):

            def lookup():
                transcribe.assert_called_once_with(clip.data, "asr")
                return profile

            result = await provider.respond(clip, [], profile=lookup)

        self.assertTrue(provider.audio_input)
        self.assertEqual(result.transcript, "Who is Maya?")
        self.assertEqual(result.reply, "Maya O’Day is your niece.")
        self.assertEqual(base64.b64decode(result.audio_base64), b"WAV audio")
        self.assertEqual(result.audio_type, "audio/wav")
        synthesize.assert_called_once_with(result.reply, "voice.onnx")

    async def test_revoked_profile_lookup_aborts_before_synthesis(self):
        provider = ProfileVoiceProvider(asr_path="asr", voice_path="voice.onnx")
        clip = AudioInput(b"webm recording", "audio/webm")

        def lookup():
            raise ConversationError(403, "Profile sharing is unavailable.")

        with (
            patch(
                "gateway.local_speech.transcribe", return_value="Who is my daughter?"
            ),
            patch("gateway.profile_tts.synthesize") as synthesize,
            self.assertRaises(ConversationError) as revoked,
        ):
            await provider.respond(clip, [], profile=lookup)

        self.assertEqual(revoked.exception.status_code, 403)
        synthesize.assert_not_called()

    async def test_unsupported_or_silent_recordings_return_recoverable_errors(self):
        clip = AudioInput(b"webm recording", "audio/webm")
        profile = VoiceProfile("Robin")
        with self.assertRaises(ConversationError) as unsupported:
            await ProfileVoiceProvider().respond(clip, [], profile=profile)
        self.assertEqual(unsupported.exception.status_code, 422)

        with (
            patch("gateway.local_speech.transcribe", side_effect=ValueError),
            self.assertRaises(ConversationError) as silence,
        ):
            await ProfileVoiceProvider(asr_path="asr").respond(
                clip, [], profile=profile
            )
        self.assertEqual(silence.exception.detail, NO_SPEECH)

    async def test_voice_failure_preserves_caption_and_omits_private_error_details(
        self,
    ):
        provider = ProfileVoiceProvider(voice_path="voice.onnx")
        with (
            patch(
                "gateway.profile_tts.synthesize",
                side_effect=RuntimeError("Profile contained Robin"),
            ),
            self.assertLogs("gateway.profile_voice", "WARNING") as logs,
        ):
            result = await provider.respond("Hello", [], profile=VoiceProfile("Robin"))

        self.assertNotIn("Robin", " ".join(logs.output))
        self.assertEqual(result.reply, "Hello, Robin. I’m your AI companion.")
        self.assertIsNone(result.audio_base64)
        self.assertIsNone(result.audio_type)
