import base64
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import patch

from fastapi.testclient import TestClient

from gateway.app import create_app
from gateway.household_store import COOKIE_NAME
from gateway.personal_memory import find_notes
from gateway.providers import DemoProvider
from gateway.testing import reopened, temporary_store

MEMORY = "/api/household/memory"
PASSWORD = "Synthetic test password 123"
COLOR_QUESTION = "What is my favorite color?"


class PersonalMemoryRetrievalTest(unittest.TestCase):
    def test_selects_supported_sources_preserves_ties_and_requires_specific_deletion(
        self,
    ):
        fixtures = [
            ("garden", "I grow basil in my garden"),
            ("violin", "I like playing the violin"),
            ("piano", "I like playing the piano"),
            ("pet", "My cat's name is Cleo"),
            ("childhood", "I grew up in Duluth"),
            ("gold", "I collect gold coins"),
            ("silver", "I collect silver coins"),
        ]
        notes = [{"id": note_id, "content": content} for note_id, content in fixtures]

        cases = [
            ("What do I grow in my garden?", {"garden"}),
            ("Do I play the violin?", {"violin"}),
            ("What is my cat's name?", {"pet"}),
            ("Where did I grow up?", {"childhood"}),
            ("What is my horse's name?", set()),
            ("What do I play?", {"piano", "violin"}),
        ]
        for question, sources in cases:
            with self.subTest(question=question):
                self.assertEqual({note["id"] for note in find_notes(question, notes)}, sources)

        matches = find_notes("gold coins", notes, exact_terms=True)
        self.assertEqual([note["id"] for note in matches], ["gold"])
        remaining = [note for note in notes if note["id"] != "gold"]
        self.assertEqual(find_notes("gold coins", remaining, exact_terms=True), [])


class PersonalMemoryIntegrationTest(unittest.TestCase):
    def setUp(self):
        self.store = temporary_store()
        self.addCleanup(self.store.drop)
        self.enterContext(patch.dict(os.environ, {"DEMO_ASR_PATH": "", "PIPER_VOICE_PATH": ""}))

    def client(self):
        # Each client gets a fresh store object on the same database, standing in for a gateway start.
        application = create_app(DemoProvider(), reopened(self.store))
        return TestClient(
            application,
            base_url="https://testserver",
            headers={"X-Companion-Request": "1"},
        )

    def register(self, client, name="Ada", mode="self"):
        email = f"{name.lower()}@example.test"
        response = client.post(
            "/api/household/register",
            json={
                "email": email,
                "password": PASSWORD,
                "preferred_name": name,
                "timezone": "UTC",
                "setup_mode": mode,
                "consent": True,
            },
        )
        self.assertEqual(response.status_code, 201, response.text)
        return email

    def review(self, client):
        response = client.get(MEMORY)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        return response.json()

    def set_memory(self, client, enabled):
        response = client.put(MEMORY, json={"enabled": enabled})
        self.assertEqual(response.status_code, 204, response.text)

    def start(self, client, prefix="/api/companion"):
        response = client.post(f"{prefix}/session")
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["session_id"]

    def turn(self, client, session, text, prefix="/api/companion"):
        return client.post(
            f"{prefix}/turn",
            files={"session_id": (None, session), "text": (None, text)},
        )

    def reply(self, client, session, text, prefix="/api/companion"):
        response = self.turn(client, session, text, prefix)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        return response.json()["reply"]

    def save_color(self, client, color="indigo"):
        self.assertIn(
            color,
            self.reply(
                client,
                self.start(client),
                f"Remember that my favorite color is {color}.",
            ),
        )
        return self.review(client)["notes"][0]

    def test_memory_requires_opt_in_and_can_be_paused_without_disabling_conversation(
        self,
    ):
        with self.client() as client:
            self.register(client)
            session = self.start(client)
            self.assertEqual(self.review(client), {"enabled": False, "notes": []})
            self.assertIn(
                "Memory is off",
                self.reply(client, session, "Remember that I grow dahlias."),
            )
            self.assertEqual(self.review(client)["notes"], [])

            self.set_memory(client, True)
            session = self.start(client)
            self.assertIn("I grow lilacs", self.reply(client, session, "I grow lilacs."))
            self.reply(client, session, "Please don't remember that I grow dahlias.")
            self.reply(client, session, "Remember that my password is crabapple.")
            self.reply(client, session, "Remember that I take a dose at noon.")
            self.assertEqual(
                [note["content"] for note in self.review(client)["notes"]],
                ["I grow lilacs"],
            )

            self.assertIn("Memory is off", self.reply(client, session, "Turn memory off."))
            self.assertFalse(self.review(client)["enabled"])
            session = self.start(client)
            self.assertIn("Ada", self.reply(client, session, "Hello."))
            self.assertNotIn("lilacs", self.reply(client, session, "Do you remember what I grow?"))
            self.set_memory(client, True)
            self.assertIn(
                "I grow lilacs",
                self.reply(client, self.start(client), "Do you remember what I grow?"),
            )

    def test_saved_note_survives_ending_a_session_and_restarting_the_gateway(self):
        with self.client() as client:
            email = self.register(client)
            self.set_memory(client, True)
            original_session = self.start(client)
            self.assertIn(
                "indigo",
                self.reply(
                    client,
                    original_session,
                    "Remember that my favorite color is indigo.",
                ),
            )
            note = self.review(client)["notes"][0]
            client.delete(f"/api/companion/session/{original_session}").raise_for_status()
            self.assertEqual(self.turn(client, original_session, COLOR_QUESTION).status_code, 404)

        with self.client() as restarted:
            restarted.post(
                "/api/household/login", json={"email": email, "password": PASSWORD}
            ).raise_for_status()
            self.assertEqual(self.review(restarted), {"enabled": True, "notes": [note]})
            self.assertIn("indigo", self.reply(restarted, self.start(restarted), COLOR_QUESTION))

    def test_household_without_memory_records_starts_with_memory_off(self):
        with self.client() as client:
            email = self.register(client)
            client.post(
                "/api/household/family", json={"name": "Rosa", "relationship": "sister"}
            ).raise_for_status()
        # A household created before personal memory existed has no memory documents at all.
        with self.store.transaction(write=True) as db:
            db.personal_memories.delete_many({})
            db.memory_settings.delete_many({})
        with self.client() as upgraded:
            upgraded.post(
                "/api/household/login", json={"email": email, "password": PASSWORD}
            ).raise_for_status()
            self.assertEqual(self.review(upgraded), {"enabled": False, "notes": []})
            self.assertEqual(
                self.reply(upgraded, self.start(upgraded), "Who is Rosa?"), "Rosa is your sister."
            )
            self.set_memory(upgraded, True)
            self.assertIn("indigo", self.save_color(upgraded)["content"])

    def test_corrections_replace_the_saved_fact_and_forgetting_removes_it(self):
        with self.client() as client:
            self.register(client)
            self.set_memory(client, True)
            note = self.save_color(client)
            path = f"{MEMORY}/{note['id']}"
            response = client.patch(
                path,
                json={
                    "content": "My favorite color is saffron",
                    "version": note["version"],
                },
            )
            self.assertEqual(response.status_code, 204, response.text)
            stale = client.patch(
                path,
                json={
                    "content": "My favorite color is indigo",
                    "version": note["version"],
                },
            )
            self.assertEqual(stale.status_code, 409, stale.text)

            session = self.start(client)
            answer = self.reply(client, session, COLOR_QUESTION)
            self.assertIn("saffron", answer)
            self.assertNotIn("indigo", answer)
            self.assertIn(
                "sienna",
                self.reply(client, session, "Actually, my favorite color is sienna."),
            )
            self.assertEqual(
                [note["content"] for note in self.review(client)["notes"]],
                ["my favorite color is sienna"],
            )
            self.assertIn("sienna", self.reply(client, self.start(client), COLOR_QUESTION))

            session = self.start(client)
            self.assertIn("sienna", self.reply(client, session, COLOR_QUESTION))
            self.assertIn("forgotten", self.reply(client, session, "Forget that.").lower())
            self.assertEqual(self.review(client)["notes"], [])
            self.assertNotIn("sienna", self.reply(client, self.start(client), COLOR_QUESTION))

    def test_correction_cannot_take_over_another_notes_topic(self):
        with self.client() as client:
            self.register(client)
            self.set_memory(client, True)
            self.save_color(client)
            self.reply(client, self.start(client), "Remember that I grow basil.")
            basil = next(note for note in self.review(client)["notes"] if "basil" in note["content"])
            clash = client.patch(
                f"{MEMORY}/{basil['id']}",
                json={"content": "My favorite color is saffron", "version": basil["version"]},
            )
            self.assertEqual(clash.status_code, 409, clash.text)
            self.assertIn("Another note", clash.text)
            self.assertEqual(
                sorted(note["content"] for note in self.review(client)["notes"]),
                ["I grow basil", "my favorite color is indigo"],
            )

    def test_household_notes_and_private_session_ids_are_isolated(self):
        with self.client() as client:
            self.register(client)
            self.set_memory(client, True)
            first_note = self.save_color(client)
            first_session = self.start(client)
            first_cookie = client.cookies.get(COOKIE_NAME)

            client.cookies.clear()
            self.register(client, "Lin")
            self.set_memory(client, True)
            self.assertEqual(self.review(client)["notes"], [])
            self.assertEqual(self.turn(client, first_session, COLOR_QUESTION).status_code, 404)
            self.assertNotIn("indigo", self.reply(client, self.start(client), COLOR_QUESTION))
            self.save_color(client, "vermillion")
            self.assertIn("vermillion", self.reply(client, self.start(client), COLOR_QUESTION))

            foreign_path = f"{MEMORY}/{first_note['id']}"
            edit = client.patch(
                foreign_path,
                json={
                    "content": "My favorite color is tan",
                    "version": first_note["version"],
                },
            )
            self.assertEqual(edit.status_code, 409, edit.text)
            client.delete(foreign_path).raise_for_status()

            client.cookies.clear()
            client.cookies.set(COOKIE_NAME, first_cookie)
            self.assertEqual(self.review(client)["notes"], [first_note])
            self.assertIn("indigo", self.reply(client, first_session, COLOR_QUESTION))
            sample = self.reply(client, self.start(client, "/api"), COLOR_QUESTION, "/api")
            self.assertNotIn("indigo", sample)

    def test_changed_interest_and_clarification_in_a_later_conversation(self):
        with self.client() as client:
            self.register(client)
            self.set_memory(client, True)
            session = self.start(client)
            self.reply(client, session, "I enjoy playing the piano.")
            self.reply(client, session, "I enjoy playing the violin.")
            self.reply(client, session, "I don't like playing the piano anymore.")
            self.assertEqual(len(self.review(client)["notes"]), 2)
            later = self.start(client)
            self.assertIn("Which one", self.reply(client, later, "What do I play?"))
            self.assertIn("don't like playing the piano", self.reply(client, later, "The piano."))

    def test_assisted_owner_cannot_review_memories_from_the_participant_device(self):
        with self.client() as client:
            self.register(client, mode="assisted")
            owner_cookie = client.cookies.get(COOKIE_NAME)
            self.assertEqual(client.get(MEMORY).status_code, 403)
            self.assertEqual(client.put(MEMORY, json={"enabled": True}).status_code, 403)
            pairing = client.post("/api/household/devices/pairing", json={"label": "Participant tablet"})
            pairing.raise_for_status()

            client.cookies.clear()
            client.post(
                "/api/household/devices/redeem", json={"code": pairing.json()["code"]}
            ).raise_for_status()
            self.set_memory(client, True)
            self.save_color(client)
            self.assertIn("indigo", self.reply(client, self.start(client), COLOR_QUESTION))

            client.cookies.clear()
            client.cookies.set(COOKIE_NAME, owner_cookie)
            self.assertEqual(client.get(MEMORY).status_code, 403)
            self.assertNotIn("indigo", self.reply(client, self.start(client), COLOR_QUESTION))

    def answer_overlapping_change(self, client, session, change):
        started = Event()
        release = Event()
        old_audio = b"fixture audio containing the former private answer"

        def synthesize(reply, _voice_path):
            self.assertIn("indigo", reply)
            started.set()
            release.wait(5)
            return old_audio

        with (
            patch("gateway.profile_tts.synthesize", side_effect=synthesize),
            ThreadPoolExecutor(max_workers=1) as pool,
        ):
            pending = pool.submit(self.turn, client, session, COLOR_QUESTION)
            try:
                self.assertTrue(started.wait(5), "The old memory never reached synthesis.")
                change()
            finally:
                release.set()
            response = pending.result(timeout=10)

        self.assertEqual(response.status_code, 410, response.text)
        self.assertNotIn("indigo", response.text)
        self.assertNotIn(base64.b64encode(old_audio).decode("ascii"), response.text)

    def test_in_flight_answer_is_discarded_when_memory_is_disabled_then_reenabled(self):
        with (
            patch.dict(os.environ, {"PIPER_VOICE_PATH": "stub-voice.onnx"}),
            self.client() as client,
            patch("gateway.profile_tts.synthesize", return_value=b""),
        ):
            self.register(client)
            self.set_memory(client, True)
            self.save_color(client)

            def toggle():
                self.set_memory(client, False)
                self.set_memory(client, True)

            self.answer_overlapping_change(client, self.start(client), toggle)
            self.assertIn("indigo", self.reply(client, self.start(client), COLOR_QUESTION))

    def test_in_flight_answer_is_discarded_when_its_note_is_corrected(self):
        with (
            patch.dict(os.environ, {"PIPER_VOICE_PATH": "stub-voice.onnx"}),
            self.client() as client,
            patch("gateway.profile_tts.synthesize", return_value=b""),
        ):
            self.register(client)
            self.set_memory(client, True)
            note = self.save_color(client)

            def correct():
                response = client.patch(
                    f"{MEMORY}/{note['id']}",
                    json={
                        "content": "My favorite color is saffron",
                        "version": note["version"],
                    },
                )
                self.assertEqual(response.status_code, 204, response.text)

            self.answer_overlapping_change(client, self.start(client), correct)
            reply = self.reply(client, self.start(client), COLOR_QUESTION)
            self.assertIn("saffron", reply)
            self.assertNotIn("indigo", reply)
