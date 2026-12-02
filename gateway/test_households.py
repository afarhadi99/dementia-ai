import unittest
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from unittest.mock import patch

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from PIL import Image

from gateway.app import create_app
from gateway.household_store import COOKIE_NAME, PAIRING_SECONDS, token_hash
from gateway.households import (
    MAX_JSON_BYTES,
    MAX_PHOTO_BYTES,
    HouseholdStore,
    create_household_router,
)
from gateway.providers import DemoProvider
from gateway.testing import reopened, temporary_store

PREFIX = "/api/household"
MUTATION = {"X-Companion-Request": "1"}
PASSWORD = "a synthetic passphrase"
NEW_PASSWORD = "another synthetic passphrase"


def api(store: HouseholdStore) -> FastAPI:
    app = FastAPI()
    app.include_router(create_household_router(store))
    return app


def registration(email: str = "june@example.test", **overrides) -> dict:
    return {
        "email": email, "password": PASSWORD, "preferred_name": "June", "timezone": "America/New_York",
        "setup_mode": "self", "consent": False, **overrides,
    }


def photo_bytes() -> bytes:
    exif = Image.Exif()
    exif[315] = "Synthetic camera owner"
    out = BytesIO()
    with Image.new("RGB", (24, 32), color="purple") as image:
        image.save(out, format="JPEG", exif=exif)
    return out.getvalue()


class HouseholdApiTest(unittest.TestCase):
    def setUp(self):
        self.store = temporary_store()
        self.addCleanup(self.store.drop)
        self.app = api(self.store)

    def client(self, app: FastAPI | None = None, **kwargs) -> TestClient:
        return self.enterContext(TestClient(app or self.app, headers=MUTATION, **kwargs))

    def register(self, client: TestClient, **kwargs) -> dict:
        response = client.post(f"{PREFIX}/register", json=registration(**kwargs))
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def add_family(self, client: TestClient, **kwargs) -> dict:
        data = {"name": "Maya", "relationship": "granddaughter", "caption": "At the garden", **kwargs}
        response = client.post(f"{PREFIX}/family", json=data)
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def pair(self, owner: TestClient, device: TestClient) -> dict:
        paired = owner.post(f"{PREFIX}/devices/pairing", json={"label": "Kitchen tablet"})
        self.assertEqual(paired.status_code, 201, paired.text)
        redeemed = device.post(f"{PREFIX}/devices/redeem", json={"code": paired.json()["code"].lower().replace("-", " ")})
        self.assertEqual(redeemed.status_code, 200, redeemed.text)
        self.assertEqual(device.post(f"{PREFIX}/devices/redeem", json={"code": paired.json()["code"]}).status_code, 422)
        return redeemed.json()

    def identity(self, client: TestClient):
        cookie = f"{COOKIE_NAME}={client.cookies.get(COOKIE_NAME)}".encode("ascii")
        return self.store.resolve_request(Request({"type": "http", "headers": [(b"cookie", cookie)]}))

    def test_mobile_pairing_shares_companion_apis_and_can_be_revoked(self):
        application = create_app(DemoProvider(), self.store)
        with TestClient(application, headers=MUTATION) as owner:
            self.register(owner, consent=True)
            person = self.add_family(owner)
            photo_url = f"{PREFIX}/family/{person['id']}/photo"
            owner.put(photo_url, content=photo_bytes(), headers={"Content-Type": "image/jpeg"}).raise_for_status()
            code = owner.post(f"{PREFIX}/devices/pairing", json={"label": "Daylily mobile"}).json()["code"]
            with TestClient(application, headers=MUTATION) as mobile:
                redeemed = mobile.post(f"{PREFIX}/devices/redeem-mobile", json={"code": code})
                self.assertEqual(redeemed.status_code, 200, redeemed.text)
                self.assertEqual(redeemed.headers["cache-control"], "no-store")
                self.assertNotIn("set-cookie", redeemed.headers)
                self.assertEqual(mobile.post(f"{PREFIX}/devices/redeem", json={"code": code}).status_code, 422)
                token = redeemed.json()["access_token"]
                mobile.cookies.set(COOKIE_NAME, token)
                self.assertEqual(mobile.get(f"{PREFIX}/state").status_code, 401)
                mobile.cookies.clear()
                mobile.headers["Authorization"] = "Bearer " + owner.cookies[COOKIE_NAME]
                self.assertEqual(mobile.get(f"{PREFIX}/state").status_code, 401)

                mobile.headers["Authorization"] = "Bearer " + token
                self.assertEqual(mobile.get(f"{PREFIX}/state").json()["role"], "device")
                self.assertEqual(mobile.get(photo_url).status_code, 200)
                self.assertEqual(mobile.get(f"{PREFIX}/medications/today").status_code, 200)
                self.assertEqual(mobile.patch(f"{PREFIX}/profile", json={"preferred_name": "Other"}).status_code, 403)
                mobile.put(f"{PREFIX}/memory", json={"enabled": True}).raise_for_status()
                session_id = mobile.post("/api/companion/session").json()["session_id"]
                turn = mobile.post("/api/companion/turn", files={
                    "session_id": (None, session_id), "text": (None, "Who is Maya?"),
                })
                self.assertEqual(turn.json()["reply"], "Maya is your granddaughter.")

                device_id = owner.get(f"{PREFIX}/state").json()["devices"][0]["id"]
                owner.delete(f"{PREFIX}/devices/{device_id}").raise_for_status()
                self.assertEqual(mobile.get(f"{PREFIX}/state").status_code, 401)
                self.assertEqual(mobile.post("/api/companion/session").status_code, 401)

    def test_self_and_assisted_setup_persist_across_app_restart(self):
        owner, helper = self.client(), self.client()
        first = self.register(owner)
        second = self.register(helper, email="helper@example.test", setup_mode="assisted", preferred_name="Jo", form_of_address="Miss Jo")
        self.assertFalse(first["consent"])
        self.assertEqual(first["profile"]["form_of_address"], "June")
        self.assertEqual(second["profile"]["setup_mode"], "assisted")
        self.assertNotEqual(first["household_id"], second["household_id"])
        self.assertEqual(helper.patch(f"{PREFIX}/profile", json={"timezone": "America/Los_Angeles"}).status_code, 200)
        restarted = self.client(api(reopened(self.store)))
        login = restarted.post(f"{PREFIX}/login", json={"email": "HELPER@example.test", "password": PASSWORD})
        self.assertEqual(login.status_code, 200, login.text)
        self.assertEqual(login.json()["profile"], {
            "preferred_name": "Jo", "timezone": "America/Los_Angeles", "form_of_address": "Miss Jo", "setup_mode": "assisted",
        })

    def test_family_photos_are_private_normalized_and_removable(self):
        owner, other, unauthenticated = self.client(), self.client(), self.client()
        self.register(owner)
        self.register(other, email="other@example.test", preferred_name="Another person")
        entry = self.add_family(owner)
        photo_url = f"{PREFIX}/family/{entry['id']}/photo"
        self.assertIsNone(entry["photo_url"])
        uploaded = owner.put(photo_url, content=photo_bytes(), headers={"Content-Type": "image/jpeg"})
        self.assertEqual(uploaded.status_code, 200, uploaded.text)
        first_url = uploaded.json()["photo_url"]
        self.assertTrue(first_url.startswith(photo_url + "?v="))
        self.assertEqual(owner.get(first_url).status_code, 200)
        replacement = owner.put(photo_url, content=photo_bytes(), headers={"Content-Type": "image/jpeg"})
        replacement.raise_for_status()
        self.assertNotEqual(first_url, replacement.json()["photo_url"])
        self.assertEqual(owner.get(f"{PREFIX}/state").json()["family"][0]["photo_url"], replacement.json()["photo_url"])
        self.assertEqual(other.get(f"{PREFIX}/state").json()["family"], [])
        self.assertEqual(other.get(photo_url).status_code, 404)
        self.assertEqual(other.put(photo_url, content=photo_bytes(), headers={"Content-Type": "image/jpeg"}).status_code, 404)
        self.assertEqual(other.delete(photo_url).status_code, 404)
        self.assertEqual(other.patch(f"{PREFIX}/family/{entry['id']}", json={"name": "Other"}).status_code, 404)
        self.assertEqual(unauthenticated.get(photo_url).status_code, 401)
        returned = owner.get(photo_url)
        self.assertEqual(returned.headers["content-type"], "image/jpeg")
        self.assertEqual(returned.headers["cache-control"], "no-store")
        self.assertEqual(returned.headers["cross-origin-resource-policy"], "same-origin")
        with Image.open(BytesIO(returned.content)) as image:
            self.assertEqual(image.size, (24, 32))
            self.assertFalse(image.getexif())
        self.assertEqual(owner.delete(photo_url).status_code, 204)
        self.assertEqual(owner.get(photo_url).status_code, 404)
        self.assertIsNone(owner.get(f"{PREFIX}/state").json()["family"][0]["photo_url"])

    def test_device_access_follows_consent_and_revocation(self):
        owner, device = self.client(), self.client()
        self.register(owner, consent=True)
        entry = self.add_family(owner)
        photo_url = f"{PREFIX}/family/{entry['id']}/photo"
        self.assertEqual(owner.put(photo_url, content=photo_bytes(), headers={"Content-Type": "image/jpeg"}).status_code, 200)
        paired = self.pair(owner, device)
        self.assertEqual(paired["role"], "device")
        self.assertEqual(paired["devices"], [])
        self.assertEqual(paired["family"][0]["name"], "Maya")
        self.assertEqual(device.get(photo_url).status_code, 200)
        self.assertEqual(device.post(f"{PREFIX}/family", json={"name": "X", "relationship": "Y"}).status_code, 403)
        identity = self.identity(device)
        shared = self.store.conversation_profile(identity)
        self.assertEqual(shared["family"][0]["name"], "Maya")
        device_id = owner.get(f"{PREFIX}/state").json()["devices"][0]["id"]
        self.assertEqual(owner.put(f"{PREFIX}/consent", json={"consent": False}).status_code, 200)
        self.assertEqual(device.get(f"{PREFIX}/state").json()["family"], [])
        self.assertEqual(device.get(f"{PREFIX}/state").json()["profile"]["preferred_name"], "Companion")
        self.assertEqual(device.get(photo_url).status_code, 404)
        self.assertIsNone(self.store.conversation_profile(identity))
        self.assertEqual(owner.put(f"{PREFIX}/consent", json={"consent": True}).status_code, 200)
        self.assertNotEqual(self.store.conversation_profile(identity)["sharing_revision"], shared["sharing_revision"])
        self.assertEqual(owner.delete(f"{PREFIX}/devices/{device_id}").status_code, 204)
        self.assertEqual(device.get(f"{PREFIX}/state").status_code, 401)
        self.assertIsNone(self.store.conversation_profile(identity))
        self.assertEqual(device.get(photo_url).status_code, 401)

    def test_pairing_code_expires_and_only_one_claim_succeeds(self):
        owner, unpaired = self.client(), self.client()
        self.register(owner)
        with patch("gateway.household_store.now", return_value=500):
            expired = owner.post(f"{PREFIX}/devices/pairing", json={"label": "First tablet"}).json()["code"]
        with patch("gateway.household_store.now", return_value=500 + PAIRING_SECONDS):
            self.assertEqual(unpaired.post(f"{PREFIX}/devices/redeem", json={"code": expired}).status_code, 422)
        live = owner.post(f"{PREFIX}/devices/pairing", json={"label": "Kitchen tablet"}).json()["code"]

        def try_redeem() -> int:
            with TestClient(self.app, headers=MUTATION) as client:
                return client.post(f"{PREFIX}/devices/redeem", json={"code": live}).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            first, second = pool.submit(try_redeem), pool.submit(try_redeem)
            self.assertEqual(sorted([first.result(), second.result()]), [200, 422])

    def test_invitation_and_caregiver_revocation_are_scoped(self):
        owner, caregiver, device = self.client(), self.client(), self.client()
        self.register(owner, consent=True)
        cancelled = owner.post(f"{PREFIX}/invitations", json={}).json()
        self.assertEqual(owner.delete(f"{PREFIX}/invitations/{cancelled['id']}").status_code, 204)
        credentials = {"email": "carer@example.test", "password": PASSWORD}
        self.assertEqual(caregiver.post(f"{PREFIX}/invitations/redeem", json={**credentials, "code": cancelled["code"]}).status_code, 422)
        invitation = owner.post(f"{PREFIX}/invitations", json={}).json()
        joined = caregiver.post(f"{PREFIX}/invitations/redeem", json={**credentials, "code": invitation["code"]})
        self.assertEqual(joined.status_code, 200, joined.text)
        self.assertEqual(joined.json()["role"], "caregiver")
        self.assertEqual(caregiver.put(f"{PREFIX}/consent", json={"consent": False}).status_code, 403)
        self.assertEqual(caregiver.post(f"{PREFIX}/invitations", json={}).status_code, 403)
        entry = self.add_family(caregiver)
        self.pair(caregiver, device)
        pending = caregiver.post(f"{PREFIX}/devices/pairing", json={"label": "Spare phone"}).json()["code"]
        state = owner.get(f"{PREFIX}/state").json()
        self.assertEqual(state["family"][0]["id"], entry["id"])
        caregiver_id = state["caregivers"][0]["id"]
        self.assertEqual(owner.delete(f"{PREFIX}/caregivers/{caregiver_id}").status_code, 204)
        self.assertEqual(caregiver.get(f"{PREFIX}/state").status_code, 401)
        self.assertEqual(device.get(f"{PREFIX}/state").status_code, 401)
        self.assertEqual(device.post(f"{PREFIX}/devices/redeem", json={"code": pending}).status_code, 422)

    def test_recovery_rotates_credentials_and_is_one_time(self):
        owner, reset_client = self.client(), self.client()
        self.register(owner)
        before = owner.cookies.get(COOKIE_NAME)
        first = owner.post(f"{PREFIX}/recovery/code", json={}).json()["code"]
        second = owner.post(f"{PREFIX}/recovery/code", json={}).json()["code"]
        changes = {"email": "june@example.test", "password": NEW_PASSWORD}
        self.assertEqual(reset_client.post(f"{PREFIX}/recovery/reset", json={**changes, "code": first}).status_code, 422)
        response = reset_client.post(f"{PREFIX}/recovery/reset", json={**changes, "code": second})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertNotEqual(reset_client.cookies.get(COOKIE_NAME), before)
        self.assertEqual(owner.get(f"{PREFIX}/state").status_code, 401)
        self.assertEqual(owner.post(f"{PREFIX}/recovery/reset", json={**changes, "code": second}).status_code, 422)
        self.assertEqual(owner.post(f"{PREFIX}/login", json={**changes, "password": PASSWORD}).status_code, 401)
        self.assertEqual(owner.post(f"{PREFIX}/login", json=changes).status_code, 200)
        with self.store.transaction() as db:
            record = db.accounts.find_one({}, ["password_hash", "recovery_hash"])
            self.assertTrue(record["password_hash"].startswith("$argon2id$"))
            self.assertIsNone(record["recovery_hash"])
            tokens = {row["token_hash"] for row in db.account_sessions.find({}, ["token_hash"])}
            self.assertIn(token_hash(owner.cookies.get(COOKIE_NAME)), tokens)
            self.assertNotIn(owner.cookies.get(COOKIE_NAME), tokens)

    def test_anti_csrf_no_validation_echo_and_secure_cookie(self):
        test = self.client(base_url="https://companion.test")
        with TestClient(self.app) as bare:
            self.assertEqual(bare.post(f"{PREFIX}/register", json=registration()).status_code, 403)
        for headers in ({"Origin": "https://another.test"}, {"Sec-Fetch-Site": "cross-site"}):
            self.assertEqual(test.post(f"{PREFIX}/register", json=registration(), headers=headers).status_code, 403)
        invalid = test.post(f"{PREFIX}/register", json=registration(password="bad-secret"))
        self.assertEqual(invalid.status_code, 422)
        self.assertNotIn("bad-secret", invalid.text)
        valid = test.post(f"{PREFIX}/register", json=registration(), headers={"Origin": "https://companion.test"})
        self.assertEqual(valid.status_code, 201, valid.text)
        self.assertIn("HttpOnly", valid.headers["set-cookie"])
        self.assertIn("SameSite=strict", valid.headers["set-cookie"])
        self.assertIn("Secure", valid.headers["set-cookie"])
        self.assertEqual(test.post(f"{PREFIX}/logout").status_code, 204)
        self.assertEqual(test.get(f"{PREFIX}/state").status_code, 401)

    def test_large_and_invalid_uploads_are_rejected(self):
        owner = self.client()
        self.register(owner)
        entry_id = self.add_family(owner)["id"]
        photo_url = f"{PREFIX}/family/{entry_id}/photo"
        self.assertEqual(owner.put(photo_url, content=b"<svg />", headers={"Content-Type": "image/svg+xml"}).status_code, 415)
        self.assertEqual(owner.put(photo_url, content=b"invalid", headers={"Content-Type": "image/jpeg"}).status_code, 422)
        oversized = iter([b"0" * MAX_PHOTO_BYTES, b"0"])
        self.assertEqual(owner.put(photo_url, content=oversized, headers={"Content-Type": "image/jpeg"}).status_code, 413)
        self.assertEqual(owner.post(f"{PREFIX}/login", content=b" " * (MAX_JSON_BYTES + 1), headers={
            "Content-Type": "application/json",
        }).status_code, 413)
