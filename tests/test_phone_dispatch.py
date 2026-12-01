import asyncio
import os
import unittest
from dataclasses import replace
from datetime import datetime
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from xml.etree import ElementTree

import httpx
from fastapi.testclient import TestClient
from twilio.request_validator import RequestValidator

from gateway.app import create_app
from gateway.household_store import PASSWORD_HASHER
from gateway.phone_config import PhoneConfig
from gateway.phone_dispatch import (
    authorize_outgoing,
    deliver_phone_reminder,
    dispatch_phone_once,
    recent_phone_calls,
    record_phone_outcome,
)
from gateway.providers import DemoProvider
from gateway.testing import reopened, temporary_store

MEDICATIONS = "/api/household/medications"
RECIPIENT = "+12025550100"
RECIPIENT_TWO = "+12025550101"
SERVICE = "+12025550199"
SID = "CA" + "b" * 32
APPROVED = "Exact approved test reminder.  Check your written plan."


class PhoneDispatchTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.store = temporary_store()
        self.addCleanup(self.store.drop)
        self.config = PhoneConfig(
            "AC" + "a" * 32, "test secret only", SERVICE, "https://callback.example.test",
            True, frozenset({RECIPIENT, RECIPIENT_TWO}), 8, 2,
        )
        self.at("2026-12-01T08:55:00Z")
        self.enterContext(patch.dict(os.environ, {"PHONE_OUTBOUND_ENABLED": "0", "PHONE_PUBLIC_BASE_URL": ""}))
        for target in ("gateway.medications.now", "gateway.phone_dispatch.now"):
            self.enterContext(patch(target, side_effect=lambda: self.clock))
        self.app = create_app(DemoProvider(), self.store)
        self.client = self.enterContext(TestClient(self.app, base_url="https://testserver", headers={"X-Companion-Request": "1"}))
        self.app.state.phone_config = self.config
        self.household = self.enroll()
        self.schedule = self.schedule_at("09:00")
        self.at("2026-12-01T09:00:00Z")

    def at(self, value):
        self.clock = int(datetime.fromisoformat(value).timestamp())

    def enroll(self, name="Ada", number=RECIPIENT, *, verified=True, outbound=True):
        self.client.cookies.clear()
        response = self.client.post("/api/household/register", json={
            "email": f"{name.lower()}@example.test", "password": "Synthetic account fixture only",
            "preferred_name": name, "timezone": "UTC", "setup_mode": "self", "consent": True,
        })
        response.raise_for_status()
        household = response.json()["household_id"]
        with self.store.transaction(write=True) as db:
            db.phone_accounts.insert_one({
                "household_id": household, "number": number, "pin_hash": "fixture pin hash", "verified": verified,
                "outbound": outbound, "revision": 1, "requested_calls": True, "updated_at": self.clock,
                "quiet_start": "22:00", "quiet_end": "07:00",
            })
        return household

    def schedule_at(self, time, **changes):
        values = {"name": "Approved entry", "wording": APPROVED, "times": [time],
                  "start_date": "2026-12-01", "paired_device_notice": True}
        response = self.client.post(MEDICATIONS, json={**values, **changes})
        response.raise_for_status()
        return response.json()

    def edit(self, **changes):
        changes = {**{k: v for k, v in self.schedule.items() if k != "id"}, **changes}
        response = self.client.put(f"{MEDICATIONS}/{self.schedule['id']}", json=changes)
        response.raise_for_status()

    def attempt(self):
        with self.store.transaction() as db:
            return db.phone_dispatch_attempts.find_one(sort=[("_id", 1)])

    def today(self):
        response = self.client.get(f"{MEDICATIONS}/today")
        response.raise_for_status()
        return response.json()["items"][0]

    def callback(self, attempt, status, sequence, *, sid=SID, signature=None, number=RECIPIENT):
        route = f"/api/phone/status/{attempt['id']}"
        form = {"AccountSid": self.config.account_sid, "From": SERVICE, "To": number, "CallSid": sid,
                "SequenceNumber": str(sequence), "CallStatus": status, "CallbackSource": "call-progress-events"}
        return self.signed_post(route, form, signature=signature)

    def signed_post(self, route, form, *, signature=None):
        auth = signature or RequestValidator(self.config.auth_token).compute_signature(self.config.url(route), form)
        return self.client.post(route, data=form, headers={"X-Twilio-Signature": auth})

    def voice_step(self, prompt, form, digits):
        self.assertEqual(prompt.status_code, 200, prompt.text)
        root = ElementTree.fromstring(prompt.content)
        return self.signed_post(urlsplit(root.find("Gather").attrib["action"]).path, {**form, "Digits": digits})

    async def test_dispatch_is_off_by_default_and_rechecks_all_opt_ins(self):
        def reject_unexpected_request(_request):
            self.fail("A call was attempted while consent or configuration prohibited it.")

        async with httpx.AsyncClient(transport=httpx.MockTransport(reject_unexpected_request)) as transport:
            self.assertEqual(await dispatch_phone_once(self.store, replace(self.config, outbound_enabled=False), transport), 0)
            self.assertEqual(await dispatch_phone_once(self.store, replace(self.config, allowed_numbers=frozenset()), transport), 0)
            with self.store.transaction(write=True) as db:
                db.phone_accounts.update_many({}, {"$set": {"verified": False}, "$inc": {"revision": 1}})
            self.assertEqual(await dispatch_phone_once(self.store, self.config, transport), 0)
            with self.store.transaction(write=True) as db:
                db.phone_accounts.update_many({}, {"$set": {"verified": True, "outbound": False}, "$inc": {"revision": 1}})
            self.assertEqual(await dispatch_phone_once(self.store, self.config, transport), 0)
            with self.store.transaction(write=True) as db:
                db.phone_accounts.update_many(
                    {}, {"$set": {"outbound": True, "quiet_start": "08:00", "quiet_end": "12:00"}, "$inc": {"revision": 1}},
                )
            self.assertEqual(await dispatch_phone_once(self.store, self.config, transport), 0)
            with self.store.transaction(write=True) as db:
                db.phone_accounts.update_many(
                    {}, {"$set": {"quiet_start": "22:00", "quiet_end": "07:00"}, "$inc": {"revision": 1}},
                )
            self.edit(quiet_start="08:00", quiet_end="12:00")
            self.assertEqual(await dispatch_phone_once(self.store, self.config, transport), 0)
        self.assertIsNone(self.attempt())

    async def test_claims_before_network_and_honors_limits_across_workers(self):
        self.enroll("Lin", RECIPIENT_TWO)
        self.schedule_at("09:00")
        requests = []
        began, release = asyncio.Event(), asyncio.Event()

        async def submit(request):
            requests.append(request)
            self.assertEqual(self.attempt()["status"], "dispatching")
            began.set()
            await release.wait()
            return httpx.Response(201, json={"sid": SID})

        async with httpx.AsyncClient(transport=httpx.MockTransport(submit)) as transport:
            config = replace(self.config, max_active_calls=1, max_calls_per_day=1)
            pending = asyncio.create_task(dispatch_phone_once(self.store, config, transport))
            try:
                await asyncio.wait_for(began.wait(), timeout=5)
                self.assertEqual(await dispatch_phone_once(reopened(self.store), config, transport), 0)
            finally:
                release.set()
            self.assertEqual(await asyncio.wait_for(pending, timeout=5), 1)
            attempt = self.attempt()
            final = self.callback(attempt, "no-answer", 2, number=attempt["to_number"])
            self.assertEqual(final.status_code, 204, final.text)
            self.assertEqual(await dispatch_phone_once(self.store, config, transport), 0)
        self.assertEqual(len(requests), 1)
        request = requests[0]
        self.assertEqual(request.method, "POST")
        self.assertEqual(str(request.url), f"https://api.twilio.com/2010-04-01/Accounts/{self.config.account_sid}/Calls.json")
        form = parse_qs(request.content.decode())
        self.assertEqual(form["To"], [attempt["to_number"]])
        self.assertEqual(form["From"], [SERVICE])
        self.assertEqual(form["MachineDetection"], ["Enable"])
        self.assertEqual(form["Record"], ["false"])
        self.assertEqual(form["StatusCallback"], [self.config.url(f"/api/phone/status/{attempt['id']}")])
        self.assertEqual(form["Url"], [self.config.url(f"/api/phone/outgoing/{attempt['id']}")])
        self.assertEqual(form["StatusCallbackEvent"], ["initiated", "ringing", "answered", "completed"])
        self.assertNotIn(APPROVED, request.content.decode())

    async def test_ambiguous_submission_never_redials_same_slot_after_restart_or_revision(self):
        attempts = 0

        def submission_timeout(request):
            nonlocal attempts
            attempts += 1
            raise httpx.ReadTimeout("Fixture: provider may have accepted", request=request)

        async with httpx.AsyncClient(transport=httpx.MockTransport(submission_timeout)) as transport:
            self.assertEqual(await dispatch_phone_once(self.store, self.config, transport), 1)
            old = self.attempt()
            self.assertEqual(old["status"], "uncertain")
            restarted = reopened(self.store)
            self.assertEqual(await dispatch_phone_once(restarted, self.config, transport), 0)
            self.edit(wording="Approved replacement wording.")
            self.assertEqual(self.callback(old, "completed", 3).status_code, 204)
            self.assertEqual(await dispatch_phone_once(restarted, self.config, transport), 0)
        self.assertEqual(attempts, 1)
        self.assertEqual(self.attempt()["call_sid"], SID)
        self.assertEqual(self.today()["status"], "due")

    async def test_callbacks_are_signed_ordered_and_cannot_reopen_terminal_outcomes(self):
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(201, json={"sid": SID}))) as transport:
            self.assertEqual(await dispatch_phone_once(self.store, self.config, transport), 1)
        attempt = self.attempt()
        self.assertEqual(self.callback(attempt, "completed", 4, signature="invalid").status_code, 403)
        self.assertEqual(self.callback(attempt, "completed", 4, sid="CA" + "e" * 32).status_code, 204)
        self.assertEqual(self.attempt()["status"], "submitted")
        for status, sequence in (("no-answer", 3), ("ringing", 1), ("no-answer", 3), ("in-progress", 4)):
            self.assertEqual(self.callback(attempt, status, sequence).status_code, 204)
        self.assertEqual(self.attempt()["status"], "no-answer")
        self.assertEqual(self.attempt()["sequence_number"], 3)
        self.assertEqual(self.today()["status"], "unanswered")
        with self.store.transaction() as db:
            events = db.medication_occurrence_events.find({}, ["status", "actor_role", "actor_id"], sort=[("_id", 1)])
            self.assertEqual([(event["status"], event["actor_role"], event["actor_id"]) for event in events],
                             [("unanswered", "phone", attempt["id"])])
            self.assertEqual(recent_phone_calls(db, self.household), [{"status": "no-answer", "created_at": self.clock}])

    async def test_signed_voice_callback_can_bind_before_api_response_and_claim_shared_record(self):
        def submit(_request):
            attempt = self.attempt()
            with self.store.transaction(write=True) as db:
                self.assertIsNone(authorize_outgoing(db, self.store, attempt["id"], SID, RECIPIENT_TWO, SERVICE, config=self.config))
                bound = authorize_outgoing(db, self.store, attempt["id"], SID, RECIPIENT, SERVICE, config=self.config)
                self.assertEqual(bound["call_sid"], SID)
                self.assertEqual(deliver_phone_reminder(db, self.store, attempt["id"], SID, config=self.config), APPROVED)
                self.assertIsNone(deliver_phone_reminder(db, self.store, attempt["id"], SID, config=self.config))
            self.assertEqual(self.callback(attempt, "in-progress", 2).status_code, 204)
            return httpx.Response(201, json={"sid": SID})

        async with httpx.AsyncClient(transport=httpx.MockTransport(submit)) as transport:
            self.assertEqual(await dispatch_phone_once(self.store, self.config, transport), 1)
        attempt = self.attempt()
        self.assertEqual(attempt["status"], "in-progress")
        today = self.today()
        self.assertEqual((today["status"], today["actionable"]), ("delivered", False))
        path = f"{MEDICATIONS}/occurrences/{today['id']}"
        for action in ("deliver", "acknowledge"):
            self.assertEqual(self.client.post(f"{path}/action", json={"action": action}).status_code, 409)
        self.assertEqual(self.client.post(f"{path}/audio").status_code, 409)
        with self.store.transaction(write=True) as db:
            self.assertTrue(record_phone_outcome(db, self.store, attempt["id"], SID, "acknowledged", config=self.config))
        self.assertEqual(self.callback(attempt, "completed", 3).status_code, 204)
        self.assertEqual(self.today()["status"], "acknowledged")

    async def test_schedule_sharing_and_quiet_are_revalidated_after_dial(self):
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(201, json={"sid": SID}))) as transport:
            self.assertEqual(await dispatch_phone_once(self.store, self.config, transport), 1)
        attempt = self.attempt()
        with self.store.transaction(write=True) as db:
            db.phone_accounts.update_one({"household_id": self.household}, {"$set": {"quiet_start": "08:00", "quiet_end": "10:00"}})
            self.assertIsNone(authorize_outgoing(db, self.store, attempt["id"], SID, RECIPIENT, SERVICE, config=self.config))
            db.phone_accounts.update_one({"household_id": self.household}, {"$set": {"quiet_start": "22:00", "quiet_end": "07:00"}})
        self.client.put("/api/household/consent", json={"consent": False}).raise_for_status()
        self.client.put("/api/household/consent", json={"consent": True}).raise_for_status()
        with self.store.transaction(write=True) as db:
            self.assertIsNone(deliver_phone_reminder(db, self.store, attempt["id"], SID, config=self.config))
        self.assertEqual(self.callback(attempt, "completed", 3).status_code, 204)
        self.assertEqual(self.today()["status"], "due")
        self.assertEqual(self.attempt()["status"], "completed")

    async def test_mocked_call_speaks_approved_text_only_after_signed_acceptance_and_pin(self):
        pin = "320614"
        with self.store.transaction(write=True) as db:
            db.phone_accounts.update_one({"household_id": self.household}, {"$set": {"pin_hash": PASSWORD_HASHER.hash(pin)}})
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(201, json={"sid": SID}))) as transport:
            self.assertEqual(await dispatch_phone_once(self.store, self.config, transport), 1)
        attempt = self.attempt()
        form = {"AccountSid": self.config.account_sid, "From": SERVICE, "To": RECIPIENT, "CallSid": SID,
                "Direction": "outbound-api", "AnsweredBy": "human"}
        offer = self.signed_post(f"/api/phone/outgoing/{attempt['id']}", form)
        self.assertNotIn(APPROVED, offer.text)
        keypad = self.voice_step(offer, form, "1")
        self.assertNotIn(APPROVED, keypad.text)
        self.assertEqual(self.today()["status"], "due")
        private = self.voice_step(keypad, form, pin)
        self.assertEqual(ElementTree.fromstring(private.content).findtext("Say"), APPROVED)
        self.assertEqual(self.today()["status"], "delivered")
        acknowledgment = self.voice_step(private, form, "1")
        self.assertIn("recorded that you heard", acknowledgment.text)
        self.assertEqual(self.callback(attempt, "completed", 3).status_code, 204)
        self.assertEqual(self.today()["status"], "acknowledged")
