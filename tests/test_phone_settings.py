import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from gateway.app import create_app
from gateway.household_store import COOKIE_NAME, HouseholdStore
from gateway.providers import DemoProvider


class PhoneEnrollmentTest(unittest.TestCase):
    def test_local_enrollment_requires_participant_confirmation_and_can_be_removed(self):
        path = "/api/household/phone"
        with tempfile.TemporaryDirectory() as tmp, TestClient(
            create_app(DemoProvider(), HouseholdStore(Path(tmp) / "test.db")),
            headers={"X-Companion-Request": "1"},
        ) as client:
            self.assertEqual(client.get(path).status_code, 401)
            client.post("/api/household/register", json={
                "email": "owner@example.test", "password": "Synthetic test household",
                "preferred_name": "Kit", "timezone": "UTC", "setup_mode": "assisted", "consent": True,
            }).raise_for_status()
            owner = client.cookies.get(COOKIE_NAME)
            body = {"number": "+12025550176", "pin": "036729", "requested_calls": True,
                    "quiet_start": "21:00", "quiet_end": "08:00"}
            self.assertEqual(client.put(path, json=body).status_code, 204)
            saved = client.get(path)
            self.assertEqual(saved.json()["number_last4"], "0176")
            self.assertFalse(saved.json()["verified"])
            self.assertFalse(saved.json()["outbound"])
            self.assertNotIn(body["pin"], saved.text)
            self.assertNotIn(body["number"], saved.text)
            invite = client.post("/api/household/invitations", json={}).json()["code"]
            client.cookies.clear()
            client.post("/api/household/invitations/redeem", json={
                "email": "care@example.test", "password": "Synthetic caregiver login", "code": invite,
            }).raise_for_status()
            self.assertFalse(client.get(path).json()["can_manage"])
            self.assertEqual(client.put(path, json=body).status_code, 403)
            self.assertEqual(client.delete(path).status_code, 403)
            self.assertEqual(client.post(path + "/pause").status_code, 204)
            self.assertFalse(client.get(path).json()["requested_calls"])
            client.cookies.clear()
            client.cookies.set(COOKIE_NAME, owner)
            self.assertEqual(client.delete(path).status_code, 204)
            self.assertIsNone(client.get(path).json()["number_last4"])
