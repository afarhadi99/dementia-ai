import unittest

from gateway.conversation import AudioInput
from gateway.profile_voice import (
    MEDICATION_REPLY,
    ProfileVoiceProvider,
    VoicePerson,
    VoiceProfile,
)

PROFILE = VoiceProfile("Robin", (VoicePerson("Maya", "granddaughter"),), contacts=(VoicePerson("Ana", "daughter"),))


class FakeModel:
    def __init__(self, answer="That sounds lovely, Robin. Tell me more about it."):
        self.answer = answer
        self.calls = []

    async def reply(self, context, history, text):
        self.calls.append((context, list(history), text))
        return self.answer

    async def aclose(self):
        pass


class FakeSpeech:
    tts_provider = "elevenlabs"
    stt_provider = "elevenlabs"
    audio_input = True

    def __init__(self):
        self.spoken = []

    async def transcribe(self, audio):
        return "Tell me something nice"

    async def synthesize(self, text):
        self.spoken.append(text)
        return b"mp3", "audio/mpeg"

    async def aclose(self):
        pass


class ProviderWiringTest(unittest.IsolatedAsyncioTestCase):
    async def test_model_answers_only_open_conversation(self):
        model = FakeModel()
        voice = ProfileVoiceProvider(model=model)
        open_turn = await voice.respond("What should we chat about today?", [], profile=PROFILE)
        self.assertEqual(open_turn.reply, model.answer)
        context = model.calls[0][0]
        self.assertEqual(context.people, (("Maya", "granddaughter"),))
        self.assertEqual(context.contacts, (("Ana", "daughter"),))

        for text, expected in (("Who is Maya?", "Maya is your granddaughter."),
                               ("Should I take another pill?", MEDICATION_REPLY),
                               ("Hello", "Hello, Robin. I’m your AI companion.")):
            result = await voice.respond(text, [], profile=PROFILE)
            self.assertEqual(result.reply, expected)
        help_turn = await voice.respond("I need help", [], profile=PROFILE)
        self.assertEqual(help_turn.action, "contacts")
        self.assertEqual(len(model.calls), 1)

    async def test_model_reply_mentioning_medicine_or_failing_falls_back(self):
        for answer in ("Maybe take your medication now.", None, ""):
            with self.subTest(answer=answer):
                result = await ProfileVoiceProvider(model=FakeModel(answer)).respond(
                    "What should we chat about today?", [], profile=PROFILE,
                )
                self.assertTrue(result.reply.startswith("I’m not sure about that, Robin."))

    async def test_memory_answers_take_precedence_and_notes_reach_the_model(self):
        model = FakeModel()
        voice = ProfileVoiceProvider(model=model)
        remembered = await voice.respond(
            "Remember that I like tulips", [], profile=PROFILE,
            memory_reply=lambda text, history, baseline: "I’ll remember: “I like tulips”.",
        )
        self.assertEqual(remembered.reply, "I’ll remember: “I like tulips”.")
        self.assertEqual(model.calls, [])

        await voice.respond(
            "What should we chat about today?", [], profile=PROFILE,
            memory_reply=lambda text, history, baseline: baseline, notes=lambda query: ("I like tulips",),
        )
        self.assertEqual(model.calls[0][0].notes, ("I like tulips",))

    async def test_cloud_speech_and_phone_channel(self):
        speech = FakeSpeech()
        voice = ProfileVoiceProvider(speech=speech)
        self.assertTrue(voice.audio_input)
        spoken = await voice.respond(AudioInput(b"clip", "audio/webm"), [], profile=PROFILE)
        self.assertEqual(spoken.transcript, "Tell me something nice")
        self.assertEqual(spoken.audio_type, "audio/mpeg")
        self.assertEqual(speech.spoken, [spoken.reply])

        phone = voice.for_profile(PROFILE, channel="phone", speak=False)
        call_turn = await phone.respond("I need help", [])
        self.assertIsNone(call_turn.audio_base64)
        self.assertIsNone(call_turn.action)
        self.assertIn("hang up and call Ana", call_turn.reply)
        self.assertEqual(len(speech.spoken), 1)

    async def test_modal_speech_enables_microphone_and_spoken_reply(self):
        speech = FakeSpeech()
        speech.stt_provider = speech.tts_provider = "modal"
        voice = ProfileVoiceProvider(speech=speech)
        self.assertTrue(voice.audio_input)
        turn = await voice.respond(AudioInput(b"clip", "audio/mp4"), [], profile=PROFILE)
        self.assertEqual(turn.transcript, "Tell me something nice")
        self.assertEqual(speech.spoken, [turn.reply])


if __name__ == "__main__":
    unittest.main()
