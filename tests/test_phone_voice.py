import unittest
from unittest.mock import patch
from urllib.parse import urlsplit
from xml.etree import ElementTree

import httpx
from fastapi.testclient import TestClient
from twilio.request_validator import RequestValidator

from gateway.app import create_app
from gateway.phone_audio import PhoneAudio
from gateway.phone_config import PhoneConfig
from gateway.testing import temporary_store

CSRF = {"X-Companion-Request": "1"}
ACCOUNT = "AC" + "a" * 32
TOKEN = "synthetic-webhook-secret"
COMPANION = "+12025550110"
PARTICIPANT = "+12025550120"
OTHER = "+12025550130"
PUBLIC_BASE = "https://daylily.example.test"
PIN = "480263"


class PhoneVoiceTest(unittest.TestCase):
    def setUp(self):
        self.store = temporary_store()
        self.addCleanup(self.store.drop)
        with patch.object(PhoneConfig, "from_environment", return_value=None):
            self.app = create_app(household_store=self.store)
            self.client = self.enterContext(TestClient(self.app))
        self.config = PhoneConfig(ACCOUNT, TOKEN, COMPANION, PUBLIC_BASE, True, frozenset({PARTICIPANT}))
        self.app.state.phone_config = self.config
        self.profile = self.client.post("/api/household/register", json={
            "email": "voice@example.test", "password": "a synthetic-only phrase", "setup_mode": "self",
            "preferred_name": "June", "timezone": "UTC", "consent": True,
        }, headers=CSRF)
        self.assertEqual(self.profile.status_code, 201, self.profile.text)
        self.household_id = self.profile.json()["household_id"]
        entry = self.client.post("/api/household/family", json={"name": "Maya", "relationship": "granddaughter"}, headers=CSRF)
        self.assertEqual(entry.status_code, 201, entry.text)

    def configure_phone(self, *, requests_calls: bool = False):
        result = self.client.put("/api/household/phone", json={
            "number": PARTICIPANT, "pin": PIN, "requested_calls": requests_calls,
            "quiet_start": "21:00", "quiet_end": "08:00",
        }, headers=CSRF)
        self.assertEqual(result.status_code, 204, result.text)

    def inbound(self, serial: int = 1, *, from_number: str = PARTICIPANT) -> dict[str, str]:
        return {
            "AccountSid": ACCOUNT, "CallSid": f"CA{serial:032x}", "Direction": "inbound",
            "From": from_number, "To": COMPANION, "CallStatus": "in-progress",
        }

    def outbound(self, serial: int = 81, **overrides) -> dict[str, str]:
        return {
            "AccountSid": ACCOUNT, "CallSid": f"CA{serial:032x}", "Direction": "outbound-api",
            "From": COMPANION, "To": PARTICIPANT, "CallStatus": "in-progress", "AnsweredBy": "human", **overrides,
        }

    def post(self, relative: str, form: dict[str, str], *, signing_origin: str = PUBLIC_BASE,
             signature: str | None = None):
        validator = RequestValidator(TOKEN)
        value = signature if signature is not None else validator.compute_signature(signing_origin + relative, form)
        return self.client.post(relative, data=form, headers={"X-Twilio-Signature": value})

    def action_path(self, response) -> str:
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.headers["cache-control"], "no-store")
        xml = ElementTree.fromstring(response.content)
        gather = xml.find("Gather")
        self.assertIsNotNone(gather, response.text)
        action = urlsplit(gather.attrib["action"])
        self.assertEqual(action.netloc, "daylily.example.test")
        self.assertEqual(action.scheme, "https")
        self.assertEqual(gather.attrib["method"], "POST")
        return action.path

    def post_pin(self, menu_response, call, pin: str = PIN):
        return self.post(self.action_path(menu_response), {**call, "Digits": pin})

    def speech(self, menu_response, call, utterance: str):
        return self.post(self.action_path(menu_response), {**call, "SpeechResult": utterance})

    def status(self) -> dict:
        return self.client.get("/api/household/phone").json()

    def assert_generic_hangup(self, response):
        self.assertEqual(response.status_code, 200, response.text)
        xml = ElementTree.fromstring(response.content)
        self.assertIsNotNone(xml.find("Hangup"))
        self.assertIsNone(xml.find("Gather"))
        for private in ("Maya", "June", "granddaughter", "approved medication wording"):
            self.assertNotIn(private, response.text)

    def test_signature_checks_public_host_account_and_form(self):
        self.configure_phone()
        call = self.inbound()
        for response in (
            self.post("/api/phone/incoming", call, signature="invalid"),
            self.post("/api/phone/incoming", call, signing_origin="http://testserver"),
            self.post("/api/phone/incoming", {**call, "AccountSid": "AC" + "b" * 32}),
        ):
            self.assertEqual(response.status_code, 403)
        query_path = "/api/phone/incoming?synthetic=1"
        response = self.post(query_path, call)
        self.assertEqual(self.post(query_path, {**call, "From": OTHER}, signature=RequestValidator(TOKEN).compute_signature(
            PUBLIC_BASE + query_path, call,
        )).status_code, 403)
        self.assertIn("companion PIN", response.text)
        self.assertNotIn("Maya", response.text)
        self.assertNotIn("June", response.text)
        self.assertNotIn("Record", response.text)

    def test_verified_inbound_reuses_browser_memory_and_allows_multiple_turns(self):
        self.configure_phone()
        state = self.client.put("/api/household/memory", json={"enabled": True}, headers=CSRF)
        self.assertEqual(state.status_code, 204, state.text)
        session_id = self.client.post("/api/companion/session", headers=CSRF).json()["session_id"]
        browser_turn = self.client.post("/api/companion/turn", files={
            "session_id": (None, session_id), "text": (None, "I grow basil in my garden."),
        }, headers=CSRF)
        self.assertEqual(browser_turn.status_code, 200, browser_turn.text)

        call = self.inbound()
        entry = self.post("/api/phone/incoming", call)
        proof = self.post_pin(entry, call)
        self.assertTrue(self.status()["verified"])
        self.assertFalse(self.status()["outbound"])
        self.assertNotIn("Maya", proof.text)
        first = self.speech(proof, call, "Who is Maya?")
        self.assertIn("Maya is your granddaughter", first.text)
        second = self.speech(first, call, "What do I grow in my garden?")
        self.assertIn("basil", second.text)
        self.assert_generic_hangup(self.speech(second, call, "Goodbye"))

    def test_verified_reply_can_play_modal_audio_and_rechecks_sharing_before_each_fetch(self):
        self.configure_phone()
        wave = b"RIFF" + b"\x00" * 4 + b"WAVE" + b"\x00" * 64
        heard = []

        def synthesize(request):
            self.assertEqual(request.headers["Modal-Key"], "fixture-key")
            heard.append(request.content)
            return httpx.Response(200, content=wave, headers={"Content-Type": "audio/wav"})

        self.app.state.phone_audio = PhoneAudio(
            "https://speech.example.test", "fixture-key", "fixture-secret",
            httpx.AsyncClient(transport=httpx.MockTransport(synthesize)),
        )
        call = self.inbound()
        entry = self.post("/api/phone/incoming", call)
        self.assertNotIn("<Play>", entry.text)
        proof = self.post_pin(entry, call)
        first = self.speech(proof, call, "Who is Maya?")
        media = ElementTree.fromstring(first.content).findtext("Gather/Play")
        self.assertTrue(media and media.startswith(PUBLIC_BASE + "/api/phone/audio/"))
        self.assertNotIn("Maya", first.text)
        self.assertIn(b"Maya is your granddaughter", heard[0])
        path = urlsplit(media).path
        playback = self.client.get(path)
        self.assertEqual(playback.content, wave)
        self.assertIn("no-store", playback.headers["cache-control"])
        self.client.put("/api/household/consent", json={"consent": False}, headers=CSRF).raise_for_status()
        self.assertEqual(self.client.get(path).status_code, 404)

    def test_paired_call_consent_requires_pin_and_explicit_opt_in(self):
        self.configure_phone(requests_calls=True)
        call = self.inbound()
        entry = self.post("/api/phone/incoming", call)
        no_proof = self.post_pin(entry, call, "999999")
        self.assertFalse(self.status()["verified"])
        self.assertFalse(self.status()["outbound"])
        menu = self.post_pin(no_proof, call)
        self.assertIn("press one", menu.text)
        self.assertTrue(self.status()["verified"])
        self.assertFalse(self.status()["outbound"])
        declined = self.post(self.action_path(menu), {**call, "Digits": "2"})
        self.assertIn("Scheduled calls are off", declined.text)
        self.assertFalse(self.status()["requested_calls"])
        self.assertFalse(self.status()["outbound"])

        self.configure_phone(requests_calls=True)
        new_call = self.inbound(2)
        new_menu = self.post_pin(self.post("/api/phone/incoming", new_call), new_call)
        selected = self.post(self.action_path(new_menu), {**new_call, "Digits": "1"})
        self.assertIn("Scheduled calls are now allowed", selected.text)
        self.assertTrue(self.status()["outbound"])
        self.assert_generic_hangup(self.speech(selected, new_call, "Stop calling"))
        self.assertFalse(self.status()["outbound"])

    def test_wrong_caller_and_replayed_steps_never_reveal_profile_or_count_twice(self):
        self.configure_phone()
        call = self.inbound()
        entry = self.post("/api/phone/incoming", call)
        path = self.action_path(entry)
        self.assertEqual(path, self.action_path(self.post("/api/phone/incoming", call)))
        self.assert_generic_hangup(self.post(path, {**call, "From": OTHER, "Digits": PIN}))
        self.assert_generic_hangup(self.post(path, {**self.inbound(2), "Digits": PIN}))
        self.assertFalse(self.status()["verified"])

        wrong_call = self.inbound(3, from_number=OTHER)
        unknown = self.post("/api/phone/incoming", wrong_call)
        known_prompt = ElementTree.fromstring(entry.content).findtext("Gather/Say")
        self.assertEqual(ElementTree.fromstring(unknown.content).findtext("Gather/Say"), known_prompt)
        incorrect = self.post_pin(unknown, wrong_call)
        self.assertIn("That didn", incorrect.text)
        self.assertFalse(self.status()["verified"])

        signed_attempt = {**call, "Digits": "999999"}
        self.assertIn("That didn", self.post(path, signed_attempt).text)
        self.assert_generic_hangup(self.post(path, signed_attempt))
        with self.store.transaction() as db:
            failures = db.phone_pin_failures.count_documents({})
            self.assertEqual(failures, 2)

    def test_pin_throttles_across_calls_and_sharing_rechecks_after_proof(self):
        self.configure_phone()
        first = self.inbound()
        entry = self.post("/api/phone/incoming", first)
        for _ in range(3):
            entry = self.post_pin(entry, first, "999999")
        self.assert_generic_hangup(entry)

        second = self.inbound(2)
        entry = self.post("/api/phone/incoming", second)
        for _ in range(2):
            entry = self.post_pin(entry, second, "999999")
        self.assert_generic_hangup(entry)
        third = self.inbound(3)
        self.assert_generic_hangup(self.post_pin(self.post("/api/phone/incoming", third), third))
        self.assertFalse(self.status()["verified"])

        with self.store.transaction(write=True) as db:
            db.phone_pin_failures.delete_many({})
        fourth = self.inbound(4)
        proof = self.post_pin(self.post("/api/phone/incoming", fourth), fourth)
        self.assertEqual(self.client.put("/api/household/consent", json={"consent": False}, headers=CSRF).status_code, 200)
        self.assertEqual(self.client.put("/api/household/consent", json={"consent": True}, headers=CSRF).status_code, 200)
        self.assert_generic_hangup(self.speech(proof, fourth, "Who is Maya?"))

    def test_phone_rechecks_sharing_before_emitting_generated_reply(self):
        self.configure_phone()
        call = self.inbound()
        proof = self.post_pin(self.post("/api/phone/incoming", call), call)
        conversations = self.app.state.conversations
        active_turn = conversations.turn

        async def revoke_after_turn(*args, **kwargs):
            answer = await active_turn(*args, **kwargs)
            self.assertIn("Maya", answer.reply)
            with self.store.transaction(write=True) as db:
                owner = db.memberships.find_one({"household_id": self.household_id}, ["account_id"])
                self.store.record_consent(db, self.household_id, owner["account_id"], False)
            return answer

        with patch.object(conversations, "turn", side_effect=revoke_after_turn):
            response = self.speech(proof, call, "Who is Maya?")
        self.assert_generic_hangup(response)

    def test_outbound_requires_human_acceptance_and_pin_then_can_acknowledge(self):
        self.configure_phone()
        path = "/api/phone/outgoing/" + "a" * 32
        attempt = {"household_id": self.household_id, "account_revision": 1}
        wording = "The approved medication wording, exactly as supplied."
        with (
            patch("gateway.phone_voice.authorize_outgoing", return_value=attempt) as authorize,
            patch("gateway.phone_voice.deliver_phone_reminder", return_value=wording) as deliver,
            patch("gateway.phone_voice.record_phone_outcome", return_value=True) as outcome,
        ):
            machine = self.outbound(81, AnsweredBy="machine_start")
            self.assert_generic_hangup(self.post(path, machine))
            self.assertEqual(outcome.call_args.args[4], "machine")
            call = self.outbound(82)
            offer = self.post(path, call)
            self.assertNotIn(wording, offer.text)
            pin = self.post(self.action_path(offer), {**call, "Digits": "1"})
            self.assertIn("companion PIN", pin.text)
            self.assertNotIn(wording, pin.text)
            deliver.assert_not_called()
            pin_path = self.action_path(pin)
            reminder = self.post(pin_path, {**call, "Digits": PIN})
            self.assertEqual(ElementTree.fromstring(reminder.content).findtext("Say"), wording)
            self.assert_generic_hangup(self.post(pin_path, {**call, "Digits": PIN}))
            deliver.assert_called_once()
            self.assertEqual(authorize.call_args.args[4:6], (PARTICIPANT, COMPANION))
            ack = self.post(self.action_path(reminder), {**call, "Digits": "1"})
            self.assertIn("recorded that you heard", ack.text)
            self.assertNotIn("taken", ack.text)
            self.assertEqual(outcome.call_args.args[4], "acknowledged")

    def test_outbound_opt_out_is_effective_before_pin_without_reading_reminder(self):
        self.configure_phone(requests_calls=True)
        proof_call = self.inbound()
        consent_menu = self.post_pin(self.post("/api/phone/incoming", proof_call), proof_call)
        self.post(self.action_path(consent_menu), {**proof_call, "Digits": "1"})
        self.assertTrue(self.status()["outbound"])
        with self.store.transaction() as db:
            revision = db.phone_accounts.find_one({"household_id": self.household_id}, ["revision"])["revision"]
        attempt = {"household_id": self.household_id, "account_revision": revision}
        with (
            patch("gateway.phone_voice.authorize_outgoing", return_value=attempt),
            patch("gateway.phone_voice.deliver_phone_reminder") as deliver,
            patch("gateway.phone_voice.record_phone_outcome", return_value=True) as outcome,
        ):
            call = self.outbound()
            offer = self.post("/api/phone/outgoing/" + "a" * 32, call)
            declined = self.post(self.action_path(offer), {**call, "Digits": "9"})
            self.assert_generic_hangup(declined)
            self.assertFalse(self.status()["outbound"])
            self.assertEqual(outcome.call_args.args[4], "opt_out")
            deliver.assert_not_called()
