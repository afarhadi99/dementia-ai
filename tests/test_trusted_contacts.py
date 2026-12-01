import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from gateway.app import create_app
from gateway.contacts import MAX_CONTACTS, phone_number
from gateway.help_requests import help_kind, help_reply
from gateway.profile_voice import VoicePerson
from gateway.providers import DemoProvider
from gateway.testing import temporary_store

ANA = {"name": "Ana", "relationship": "daughter", "phone": "(202) 555-0143"}


class HelpRequestTest(unittest.TestCase):
    def test_recognizes_help_and_emergencies(self):
        for text in ("I need help", "Can you call my daughter?", "I want to talk to a real person",
                     "I'm scared", "I don't know where I am"):
            self.assertEqual(help_kind(text), "contact", text)
        for text in ("I fell", "I’ve fallen and I can't get up", "Call 911", "I can't breathe", "I smell gas"):
            self.assertEqual(help_kind(text), "emergency", text)
        for text in ("Who is my daughter?", "I like growing tomatoes", "Tell me about Maya", "Hello"):
            self.assertIsNone(help_kind(text), text)

    def test_replies_never_claim_to_place_calls(self):
        ana = (VoicePerson("Ana", "daughter"),)
        self.assertEqual(help_reply("contact", ana), "I can help you reach someone. Tap Call Ana to phone your daughter.")
        self.assertIn("911", help_reply("emergency", ana))
        self.assertIn("I can’t call for you", help_reply("emergency", ()))
        self.assertIn("ask someone nearby", help_reply("contact", ()))
        self.assertIn("hang up and call Ana", help_reply("contact", ana, channel="phone"))
        self.assertNotIn("Tap", help_reply("emergency", ana, channel="phone"))

    def test_phone_numbers_normalize_to_e164(self):
        self.assertEqual(phone_number("(202) 555-0143"), "+12025550143")
        self.assertEqual(phone_number("1 202 555 0143"), "+12025550143")
        self.assertEqual(phone_number("+44 20 7946 0958"), "+442079460958")
        for bad in ("12", "555-0143", "+0 123 456 7890", "call me"):
            with self.assertRaises(ValueError):
                phone_number(bad)


class TrustedContactsApiTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"DEMO_ASR_PATH": "", "PIPER_VOICE_PATH": ""}))
        self.store = temporary_store()
        self.addCleanup(self.store.drop)
        self.app = create_app(DemoProvider(), self.store)
        self.client = self.enterContext(TestClient(self.app, headers={"X-Companion-Request": "1"}))

    def register(self, email="owner@example.test", consent=True):
        response = self.client.post("/api/household/register", json={
            "email": email, "password": "for tests only 123", "preferred_name": "Ada",
            "timezone": "UTC", "setup_mode": "self", "consent": consent,
        })
        self.assertEqual(response.status_code, 201, response.text)
        return self.client.cookies.get("companion_identity")

    def use(self, cookie):
        self.client.cookies.clear()
        if cookie:
            self.client.cookies.set("companion_identity", cookie)

    def pair_device(self):
        code = self.client.post("/api/household/devices/pairing", json={"label": "Kitchen tablet"}).json()["code"]
        self.use(None)
        self.client.post("/api/household/devices/redeem", json={"code": code}).raise_for_status()
        return self.client.cookies.get("companion_identity")

    def ask(self, text, path="/api/companion/turn"):
        start = "/api/companion/session" if path.startswith("/api/companion") else "/api/session"
        session = self.client.post(start).json()["session_id"]
        response = self.client.post(path, files={"session_id": (None, session), "text": (None, text)})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_owner_manages_contacts_and_state_lists_them(self):
        self.register()
        added = self.client.post("/api/household/contacts", json=ANA)
        self.assertEqual(added.status_code, 201, added.text)
        contact = added.json()
        self.assertEqual(contact["phone"], "+12025550143")
        self.assertEqual(self.client.get("/api/household/state").json()["contacts"], [contact])

        updated = self.client.patch(f"/api/household/contacts/{contact['id']}", json={"relationship": "son", "name": "Ari"})
        self.assertEqual(updated.json(), {**contact, "name": "Ari", "relationship": "son"})
        self.assertEqual(self.client.patch("/api/household/contacts/missing", json={"name": "X"}).status_code, 404)
        self.assertEqual(self.client.post("/api/household/contacts", json={**ANA, "phone": "12"}).status_code, 422)

        self.assertEqual(self.client.delete(f"/api/household/contacts/{contact['id']}").status_code, 204)
        self.assertEqual(self.client.delete(f"/api/household/contacts/{contact['id']}").status_code, 404)
        self.assertEqual(self.client.get("/api/household/state").json()["contacts"], [])

    def test_limit_and_mutation_header_are_enforced(self):
        self.register()
        for index in range(MAX_CONTACTS):
            self.client.post("/api/household/contacts", json={**ANA, "name": f"Contact {index}"}).raise_for_status()
        self.assertEqual(self.client.post("/api/household/contacts", json=ANA).status_code, 409)
        bare = self.client.post("/api/household/contacts", json=ANA, headers={"X-Companion-Request": ""})
        self.assertEqual(bare.status_code, 403)

    def test_households_are_isolated_and_devices_only_read(self):
        first = self.register("first@example.test")
        contact = self.client.post("/api/household/contacts", json=ANA).json()
        device = self.pair_device()
        self.assertEqual(self.client.get("/api/household/state").json()["contacts"], [contact])
        self.assertEqual(self.client.post("/api/household/contacts", json=ANA).status_code, 403)
        self.assertEqual(self.client.delete(f"/api/household/contacts/{contact['id']}").status_code, 403)

        self.use(None)
        self.register("second@example.test")
        self.assertEqual(self.client.get("/api/household/state").json()["contacts"], [])
        self.assertEqual(self.client.patch(f"/api/household/contacts/{contact['id']}", json={"name": "X"}).status_code, 404)
        self.assertEqual(self.client.delete(f"/api/household/contacts/{contact['id']}").status_code, 404)

        # A paired device loses contacts while profile sharing is paused.
        self.use(first)
        self.client.put("/api/household/consent", json={"consent": False}).raise_for_status()
        self.use(device)
        self.assertEqual(self.client.get("/api/household/state").json()["contacts"], [])

    def test_help_requests_offer_the_households_contacts(self):
        self.register()
        self.assertEqual(self.ask("I need help")["reply"],
                         "I can’t place calls myself. Please ask someone nearby. Your family can add trusted contacts to Daylily.")
        self.client.post("/api/household/contacts", json=ANA).raise_for_status()
        reply = self.ask("Can you call my daughter?")
        self.assertEqual(reply["action"], "contacts")
        self.assertEqual(reply["reply"], "I can help you reach someone. Tap Call Ana to phone your daughter.")
        emergency = self.ask("I fell and I can't get up")
        self.assertEqual(emergency["action"], "contacts")
        self.assertIn("call 911", emergency["reply"])
        self.assertNotIn("555", emergency["reply"])
        ordinary = self.ask("Hello")
        self.assertIsNone(ordinary["action"])
        medicine = self.ask("Help me, should I take another pill?")
        self.assertIsNone(medicine["action"])
        self.assertIn("pharmacist", medicine["reply"])

    def test_demo_offers_its_fictional_contact(self):
        reply = self.ask("Can you call someone for me?", path="/api/turn")
        self.assertEqual(reply["action"], "contacts")
        self.assertIn("Maya", reply["reply"])
        self.assertIsNone(self.ask("Who is Maya?", path="/api/turn")["action"])


if __name__ == "__main__":
    unittest.main()
