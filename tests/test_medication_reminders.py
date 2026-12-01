import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest.mock import patch

from fastapi.testclient import TestClient

from gateway.app import create_app
from gateway.household_store import COOKIE_NAME, HouseholdStore
from gateway.providers import DemoProvider

HOUSEHOLD = "/api/household"
MEDICATIONS = f"{HOUSEHOLD}/medications"
PASSWORD = "Synthetic fixture password 123"
WORDING = "This is the approved test reminder.  Check your written care plan."


def timestamp(value):
    return int(datetime.fromisoformat(value).timestamp())


class MedicationReminderTest(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.database = Path(folder) / "household.sqlite"
        self.clock = timestamp("2026-12-01T08:30:00Z")
        self.enterContext(
            patch("gateway.medications.now", side_effect=lambda: self.clock)
        )

    def at(self, time):
        self.clock = timestamp(time)

    def client(self):
        return TestClient(
            create_app(DemoProvider(), HouseholdStore(self.database)),
            base_url="https://testserver",
            headers={"X-Companion-Request": "1"},
        )

    def register(self, client, name="Ada", mode="self", *, sharing=True):
        email = f"{name.lower()}@example.test"
        response = client.post(
            f"{HOUSEHOLD}/register",
            json={
                "email": email,
                "password": PASSWORD,
                "preferred_name": name,
                "timezone": "UTC",
                "setup_mode": mode,
                "consent": sharing,
            },
        )
        self.assertEqual(response.status_code, 201, response.text)
        return email

    def switch_identity(self, client, cookie):
        client.cookies.clear()
        if cookie:
            client.cookies.set(COOKIE_NAME, cookie)

    def create_schedule(self, client, **changes):
        values = {
            "name": "Test routine",
            "wording": WORDING,
            "times": ["09:00"],
            "start_date": "2026-12-01",
        }
        response = client.post(
            MEDICATIONS, json={**values, "paired_device_notice": True, **changes}
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def update_schedule(self, client, schedule, **changes):
        data = {
            field: schedule[field]
            for field in (
                "name",
                "wording",
                "times",
                "timezone",
                "start_date",
                "end_date",
                "paused",
                "quiet_start",
                "quiet_end",
                "version",
            )
        }
        return client.put(f"{MEDICATIONS}/{schedule['id']}", json={**data, **changes})

    def schedules(self, client):
        response = client.get(MEDICATIONS)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        return response.json()

    def today(self, client):
        items = self.today_items(client)
        by_time = {item["time"]: item for item in items}
        self.assertEqual(len(by_time), len(items), items)
        return by_time

    def today_items(self, client):
        response = client.get(f"{MEDICATIONS}/today")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        today = response.json()
        self.assertEqual(today["server_now"], self.clock)
        return today["items"]

    def action(self, client, occurrence, action):
        return client.post(
            f"{MEDICATIONS}/occurrences/{occurrence}/action", json={"action": action}
        )

    def assert_action(self, client, occurrence, action, expected):
        response = self.action(client, occurrence, action)
        self.assertEqual(response.status_code, expected, response.text)

    def test_due_window_starts_and_expires_on_exact_second(self):
        with self.client() as client:
            self.register(client)
            schedule = self.create_schedule(client, times=["09:00", "10:00"])
            self.assertEqual(schedule["wording"], WORDING)
            saved = self.schedules(client)
            self.assertEqual(saved["timezone"], "UTC")
            self.assertEqual(saved["schedules"], [schedule])

            self.at("2026-12-01T08:59:59Z")
            first = self.today(client)["09:00"]
            self.assertEqual(first["wording"], WORDING)
            self.assertEqual(first["due_at"], timestamp("2026-12-01T09:00:00Z"))
            self.assertEqual(first["status"], "upcoming")
            self.assertFalse(first["actionable"])
            self.assert_action(client, first["id"], "deliver", 409)

            self.at("2026-12-01T09:00:00Z")
            due = self.today(client)["09:00"]
            self.assertEqual((due["id"], due["status"]), (first["id"], "due"))
            self.assertTrue(due["actionable"])
            self.at("2026-12-01T09:14:59Z")
            self.assertEqual(self.today(client)["09:00"]["status"], "due")
            self.at("2026-12-01T09:15:00Z")
            expired = self.today(client)["09:00"]
            self.assertEqual(expired["status"], "unanswered")
            self.assertFalse(expired["actionable"])
            self.assert_action(client, expired["id"], "deliver", 409)

    def test_effective_dates_follow_schedule_timezone_and_include_end_date(self):
        with self.client() as client:
            self.register(client)
            self.at("2026-07-05T19:00:00Z")
            self.create_schedule(
                client,
                timezone="America/New_York",
                start_date="2026-07-06",
                end_date="2026-07-07",
                times=["21:00"],
            )
            self.assertEqual(self.today(client), {})
            self.at("2026-07-07T01:00:00Z")
            first = self.today(client)["21:00"]
            self.assertEqual(
                (first["status"], first["timezone"]), ("due", "America/New_York")
            )
            self.assertEqual(first["due_at"], self.clock)
            self.at("2026-07-08T01:00:00Z")
            last = self.today(client)["21:00"]
            self.assertEqual(last["status"], "due")
            self.assertNotEqual(first["id"], last["id"])
            self.at("2026-07-08T04:00:00Z")
            self.assertEqual(self.today(client), {})

    def test_overnight_quiet_hours_cover_both_sides_of_midnight(self):
        with self.client() as client:
            self.register(client)
            self.at("2026-11-30T23:00:00Z")
            self.create_schedule(
                client,
                times=["00:30", "06:00", "21:59", "22:00", "23:30"],
                quiet_start="22:00",
                quiet_end="06:00",
            )
            self.at("2026-12-01T00:30:00Z")
            items = self.today(client)
            self.assertEqual(
                {time for time, item in items.items() if item["status"] == "quiet"},
                {"00:30", "22:00", "23:30"},
            )
            self.assertFalse(items["00:30"]["actionable"])
            self.assert_action(client, items["00:30"]["id"], "deliver", 409)
            self.at("2026-12-01T06:00:00Z")
            self.assertEqual(self.today(client)["06:00"]["status"], "due")
            self.at("2026-12-01T21:59:00Z")
            late = self.today(client)["21:59"]
            self.assertEqual(late["status"], "due")
            self.at("2026-12-01T22:00:00Z")
            self.assertEqual(self.today(client)["21:59"]["status"], "quiet")
            self.assert_action(client, late["id"], "deliver", 409)

    def test_first_poll_after_midnight_can_claim_previous_day_reminder_until_expiry(
        self,
    ):
        with self.client() as client:
            self.register(client)
            self.create_schedule(client, times=["23:59"])

            self.at("2026-12-02T00:02:00Z")
            previous, upcoming = self.today_items(client)
            self.assertEqual(previous["due_at"], timestamp("2026-12-01T23:59:00Z"))
            self.assertEqual(
                (previous["status"], previous["actionable"]), ("due", True)
            )
            self.assertEqual(upcoming["due_at"], timestamp("2026-12-02T23:59:00Z"))
            self.assertEqual(upcoming["status"], "upcoming")
            self.assertNotEqual(previous["id"], upcoming["id"])

            self.at("2026-12-02T00:13:59Z")
            self.assert_action(client, previous["id"], "deliver", 204)
            self.assert_action(client, previous["id"], "acknowledge", 204)
            self.at("2026-12-02T00:14:00Z")
            self.assertEqual(
                [item["id"] for item in self.today_items(client)], [upcoming["id"]]
            )
            self.assert_action(client, previous["id"], "deliver", 409)

    def test_spring_gap_is_skipped_and_fall_fold_only_has_earlier_occurrence(self):
        with self.client() as client:
            self.register(client)
            self.at("2026-03-08T04:59:00Z")
            self.create_schedule(
                client,
                timezone="America/New_York",
                start_date="2026-03-08",
                end_date="2026-03-08",
                times=["02:30", "03:30"],
            )
            self.at("2026-03-08T07:30:00Z")
            spring = self.today_items(client)
            self.assertEqual(
                [(item["time"], item["due_at"], item["status"]) for item in spring],
                [("03:30", self.clock, "due")],
            )

            self.at("2026-11-01T03:59:00Z")
            self.create_schedule(
                client,
                timezone="America/New_York",
                start_date="2026-11-01",
                end_date="2026-11-01",
                times=["01:30"],
            )
            self.at("2026-11-01T05:30:00Z")
            (early,) = self.today_items(client)
            self.assertEqual((early["due_at"], early["status"]), (self.clock, "due"))
            self.assert_action(client, early["id"], "deliver", 204)
            self.assert_action(client, early["id"], "acknowledge", 204)
            self.at("2026-11-01T06:30:00Z")
            (repeated,) = self.today_items(client)
            self.assertEqual(
                (repeated["id"], repeated["due_at"], repeated["status"]),
                (early["id"], early["due_at"], "acknowledged"),
            )
            self.assert_action(client, early["id"], "deliver", 409)

    def test_revision_preserves_recorded_wording_and_blocks_obsolete_occurrences(self):
        with self.client() as client:
            self.register(client)
            original = self.create_schedule(
                client, times=["09:00", "09:01", "09:04", "10:00"]
            )
            self.at("2026-12-01T09:01:00Z")
            initial = self.today(client)
            self.assert_action(client, initial["09:00"]["id"], "deliver", 204)
            self.assert_action(client, initial["09:00"]["id"], "acknowledge", 204)
            self.assert_action(client, initial["09:01"]["id"], "deliver", 204)

            self.at("2026-12-01T09:06:00Z")
            current_wording = "Revised approved test reminder."
            edit = self.update_schedule(
                client,
                original,
                times=["09:01", "09:04", "10:00", "11:00"],
                wording=current_wording,
            )
            self.assertEqual(edit.status_code, 200, edit.text)
            revised = edit.json()
            self.assertGreater(revised["version"], original["version"])
            self.assertEqual(
                self.update_schedule(
                    client, original, wording="Stale revision"
                ).status_code,
                409,
            )
            stale_cancel = client.delete(
                f"{MEDICATIONS}/{original['id']}",
                params={"version": original["version"]},
            )
            self.assertEqual(stale_cancel.status_code, 409, stale_cancel.text)
            self.assertEqual(self.schedules(client)["schedules"], [revised])

            updated = self.today(client)
            for slot, status in (("09:00", "acknowledged"), ("09:01", "delivered")):
                with self.subTest(slot=slot):
                    self.assertEqual(
                        (
                            updated[slot]["id"],
                            updated[slot]["status"],
                            updated[slot]["wording"],
                        ),
                        (initial[slot]["id"], status, WORDING),
                    )
                    self.assertFalse(updated[slot]["actionable"])
            self.assertFalse(updated.get("09:04", {}).get("actionable", False))
            self.assertNotEqual(updated["10:00"]["id"], initial["10:00"]["id"])
            self.assertEqual(updated["10:00"]["wording"], current_wording)
            self.assert_action(client, initial["09:04"]["id"], "deliver", 404)
            self.assert_action(client, initial["10:00"]["id"], "deliver", 404)
            self.assert_action(client, initial["09:01"]["id"], "acknowledge", 409)

    def test_pausing_and_resuming_does_not_replay_a_past_slot_and_cancel_invalidates_future_work(
        self,
    ):
        with self.client() as client:
            self.register(client)
            schedule = self.create_schedule(client, times=["09:00", "10:00"])
            first = self.today(client)["09:00"]
            pause = self.update_schedule(client, schedule, paused=True)
            pause.raise_for_status()
            self.at("2026-12-01T09:00:00Z")
            self.assertFalse(
                self.today(client).get("09:00", {}).get("actionable", False)
            )
            self.assert_action(client, first["id"], "deliver", 404)
            self.at("2026-12-01T09:01:00Z")
            resume = self.update_schedule(client, pause.json(), paused=False)
            resume.raise_for_status()
            resumed = self.today(client)
            self.assertFalse(resumed.get("09:00", {}).get("actionable", False))
            self.assertEqual(resumed["10:00"]["status"], "upcoming")
            cancelled = client.delete(
                f"{MEDICATIONS}/{schedule['id']}",
                params={"version": resume.json()["version"]},
            )
            self.assertEqual(cancelled.status_code, 204, cancelled.text)
            self.assertEqual(self.schedules(client)["schedules"], [])
            self.at("2026-12-01T10:00:00Z")
            self.assert_action(client, resumed["10:00"]["id"], "deliver", 404)

    def test_edit_and_cancel_preserve_outcomes_that_expired_without_a_today_poll(self):
        with self.client() as client:
            self.register(client)
            original = self.create_schedule(client, times=["09:00", "10:00"])
            self.at("2026-12-01T09:15:00Z")
            wording = "Revised approved test reminder."
            response = self.update_schedule(client, original, wording=wording)
            response.raise_for_status()

            after_edit = self.today(client)
            self.assertEqual(after_edit["09:00"]["status"], "unanswered")
            self.assertEqual(after_edit["09:00"]["wording"], WORDING)
            self.assertEqual(after_edit["10:00"]["status"], "upcoming")
            self.assertEqual(after_edit["10:00"]["wording"], wording)

            self.at("2026-12-01T10:15:00Z")
            client.delete(
                f"{MEDICATIONS}/{original['id']}",
                params={"version": response.json()["version"]},
            ).raise_for_status()
            after_cancel = self.today(client)
            self.assertEqual(after_cancel["09:00"], after_edit["09:00"])
            self.assertEqual(after_cancel["10:00"]["id"], after_edit["10:00"]["id"])
            self.assertEqual(after_cancel["10:00"]["status"], "unanswered")
            self.assertEqual(after_cancel["10:00"]["wording"], wording)
            self.assertEqual(self.schedules(client)["schedules"], [])

    def test_cross_household_access_is_rejected_without_changing_reminders(self):
        with self.client() as client:
            self.register(client)
            schedule = self.create_schedule(client)
            self.at("2026-12-01T09:00:00Z")
            occurrence = self.today(client)["09:00"]
            owner = client.cookies.get(COOKIE_NAME)
            self.switch_identity(client, None)
            self.assertEqual(client.get(MEDICATIONS).status_code, 401)
            self.register(client, "Lin")
            self.assertEqual(self.today(client), {})
            self.assertEqual(self.schedules(client)["schedules"], [])
            self.assertEqual(
                self.update_schedule(
                    client, schedule, wording="Foreign edit"
                ).status_code,
                404,
            )
            denied = client.delete(
                f"{MEDICATIONS}/{schedule['id']}",
                params={"version": schedule["version"]},
            )
            self.assertEqual(denied.status_code, 404, denied.text)
            self.assert_action(client, occurrence["id"], "deliver", 404)
            self.switch_identity(client, owner)
            self.assertEqual(self.today(client)["09:00"], occurrence)

    def test_assisted_owner_and_caregiver_monitor_and_only_shared_device_delivers(self):
        with self.client() as client:
            self.register(client, mode="assisted")
            schedule = self.create_schedule(client, times=["09:00", "09:01"])
            owner = client.cookies.get(COOKIE_NAME)
            pairing = client.post(
                f"{HOUSEHOLD}/devices/pairing", json={"label": "Test companion"}
            )
            invitation = client.post(f"{HOUSEHOLD}/invitations", json={})
            pairing.raise_for_status()
            invitation.raise_for_status()

            self.at("2026-12-01T09:01:00Z")
            due = self.today(client)["09:00"]
            self.assertFalse(due["actionable"])
            self.assert_action(client, due["id"], "deliver", 403)
            self.switch_identity(client, None)
            accepted = client.post(
                f"{HOUSEHOLD}/invitations/redeem",
                json={
                    "code": invitation.json()["code"],
                    "email": "helper@example.test",
                    "password": PASSWORD,
                },
            )
            accepted.raise_for_status()
            monitored = self.today(client)["09:00"]
            self.assertEqual((monitored["id"], monitored["status"]), (due["id"], "due"))
            self.assertFalse(monitored["actionable"])
            self.assert_action(client, monitored["id"], "deliver", 403)

            self.switch_identity(client, None)
            client.post(
                f"{HOUSEHOLD}/devices/redeem", json={"code": pairing.json()["code"]}
            ).raise_for_status()
            device = client.cookies.get(COOKIE_NAME)
            self.assertEqual(
                self.update_schedule(
                    client, schedule, wording="Device edit"
                ).status_code,
                403,
            )
            participant = self.today(client)
            self.assertTrue(participant["09:00"]["actionable"])
            self.assert_action(client, participant["09:00"]["id"], "deliver", 204)
            self.assert_action(client, participant["09:00"]["id"], "acknowledge", 204)

            self.switch_identity(client, owner)
            self.assertEqual(self.today(client)["09:00"]["status"], "acknowledged")
            client.put(
                f"{HOUSEHOLD}/consent", json={"consent": False}
            ).raise_for_status()
            self.switch_identity(client, device)
            self.assertEqual(client.get(f"{MEDICATIONS}/today").status_code, 403)
            self.assert_action(client, participant["09:01"]["id"], "deliver", 403)

    def test_self_owner_can_monitor_but_cannot_mark_delivery_without_sharing(self):
        with self.client() as client:
            self.register(client, sharing=False)
            self.create_schedule(client)
            self.at("2026-12-01T09:00:00Z")
            due = self.today(client)["09:00"]
            self.assertEqual(due["status"], "due")
            self.assertFalse(due["actionable"])
            self.assert_action(client, due["id"], "deliver", 403)

            client.put(
                f"{HOUSEHOLD}/consent", json={"consent": True}
            ).raise_for_status()
            due = self.today(client)["09:00"]
            self.assertTrue(due["actionable"])
            self.assert_action(client, due["id"], "deliver", 204)
            client.put(
                f"{HOUSEHOLD}/consent", json={"consent": False}
            ).raise_for_status()
            self.assert_action(client, due["id"], "acknowledge", 403)
            self.assertFalse(self.today(client)["09:00"]["actionable"])

    def test_decline_and_failure_require_delivery_and_expired_acknowledgment_is_blocked(
        self,
    ):
        with self.client() as client:
            self.register(client)
            self.create_schedule(client, times=["09:00", "09:01", "09:02"])
            self.at("2026-12-01T09:02:00Z")
            items = self.today(client)
            cases = (("09:00", "decline", "declined"), ("09:01", "fail", "failed"))
            for slot, action, final_status in cases:
                with self.subTest(action=action):
                    occurrence = items[slot]["id"]
                    self.assert_action(client, occurrence, action, 409)
                    self.assert_action(client, occurrence, "deliver", 204)
                    self.assert_action(client, occurrence, action, 204)
                    self.assertEqual(self.today(client)[slot]["status"], final_status)
                    self.assert_action(client, occurrence, "deliver", 409)

            unacknowledged = items["09:02"]["id"]
            self.assert_action(client, unacknowledged, "acknowledge", 409)
            self.assert_action(client, unacknowledged, "deliver", 204)
            self.at("2026-12-01T09:17:00Z")
            self.assert_action(client, unacknowledged, "acknowledge", 409)
            expired = self.today(client)["09:02"]
            self.assertEqual(expired["status"], "unanswered")
            self.assertFalse(expired["actionable"])

    def test_reminder_edited_during_synthesis_releases_no_stale_audio(self):
        with (
            patch.dict(os.environ, {"PIPER_VOICE_PATH": "fixture.onnx"}),
            self.client() as client,
        ):
            self.register(client)
            schedule = self.create_schedule(client)
            self.at("2026-12-01T09:00:00Z")
            occurrence = self.today(client)["09:00"]["id"]
            self.assert_action(client, occurrence, "deliver", 204)

            def edit_during_playback_preparation(wording, _voice):
                self.assertEqual(wording, WORDING)
                self.update_schedule(
                    client, schedule, wording="Updated wording."
                ).raise_for_status()
                return b"stale voice fixture"

            with patch(
                "gateway.profile_tts.synthesize",
                side_effect=edit_during_playback_preparation,
            ):
                result = client.post(f"{MEDICATIONS}/occurrences/{occurrence}/audio")
            self.assertEqual(result.status_code, 409)
            self.assertNotIn(b"stale voice fixture", result.content)

    def test_replacing_the_sharing_grant_during_speech_discards_audio(self):
        with patch.dict(os.environ, {"PIPER_VOICE_PATH": "fixture.onnx"}), self.client() as client:
            self.register(client)
            self.create_schedule(client)
            self.at("2026-12-01T09:00:00Z")
            occurrence = self.today(client)["09:00"]["id"]
            self.assert_action(client, occurrence, "deliver", 204)

            def change_grant(_wording, _voice):
                for enabled in (False, True):
                    client.put(f"{HOUSEHOLD}/consent", json={"consent": enabled}).raise_for_status()
                return b"previous grant audio"

            with patch("gateway.profile_tts.synthesize", side_effect=change_grant):
                result = client.post(f"{MEDICATIONS}/occurrences/{occurrence}/audio")
            self.assertEqual(result.status_code, 409)
            self.assertNotIn(b"previous grant audio", result.content)

    def test_audio_reads_exact_approved_wording_and_rejects_cancelled_and_expired_deliveries(
        self,
    ):
        with (
            patch.dict(os.environ, {"PIPER_VOICE_PATH": "stub-voice.onnx"}),
            self.client() as client,
            patch(
                "gateway.profile_tts.synthesize", return_value=b"fixture WAV"
            ) as synthesize,
        ):
            self.register(client)
            cancel = self.create_schedule(client, times=["09:00"])
            self.create_schedule(client, times=["09:01"])
            self.at("2026-12-01T09:01:00Z")
            items = self.today(client)
            cancelled, expired = items["09:00"]["id"], items["09:01"]["id"]
            self.assert_action(client, cancelled, "deliver", 204)
            self.assert_action(client, expired, "deliver", 204)

            first = client.post(f"{MEDICATIONS}/occurrences/{cancelled}/audio")
            self.assertEqual(first.status_code, 200, first.text)
            self.assertEqual(first.headers["Content-Type"], "audio/wav")
            self.assertEqual(first.headers["Cache-Control"], "no-store")
            self.assertEqual(first.content, b"fixture WAV")
            synthesize.assert_called_once_with(WORDING, "stub-voice.onnx")
            client.delete(
                f"{MEDICATIONS}/{cancel['id']}", params={"version": cancel["version"]}
            ).raise_for_status()
            stale = client.post(f"{MEDICATIONS}/occurrences/{cancelled}/audio")
            self.assertEqual(stale.status_code, 409, stale.text)

            self.at("2026-12-01T09:16:00Z")
            stale = client.post(f"{MEDICATIONS}/occurrences/{expired}/audio")
            self.assertEqual(stale.status_code, 409, stale.text)
            self.assertEqual(synthesize.call_count, 1)

    def test_duplicate_delivery_and_recorded_outcomes_survive_restart(self):
        with self.client() as client:
            email = self.register(client)
            self.create_schedule(client)
            self.at("2026-12-01T09:00:00Z")
            occurrence = self.today(client)["09:00"]
            barrier = Barrier(2)

            def deliver():
                barrier.wait(timeout=5)
                return self.action(client, occurrence["id"], "deliver").status_code

            with ThreadPoolExecutor(max_workers=2) as pool:
                requests = [pool.submit(deliver) for _ in range(2)]
                self.assertEqual(
                    sorted(request.result(timeout=10) for request in requests),
                    [204, 409],
                )
            self.assertEqual(self.today(client)["09:00"]["status"], "delivered")
            self.assert_action(client, occurrence["id"], "acknowledge", 204)

        with self.client() as restarted:
            restarted.post(
                f"{HOUSEHOLD}/login", json={"email": email, "password": PASSWORD}
            ).raise_for_status()
            self.assertEqual(len(self.today_items(restarted)), 1)
            saved = self.today(restarted)["09:00"]
            self.assertEqual(
                (saved["id"], saved["status"], saved["wording"]),
                (occurrence["id"], "acknowledged", WORDING),
            )
            self.assertNotIn("taken", saved)
            self.assert_action(restarted, occurrence["id"], "deliver", 409)
