"""Verify a deployed Daylily gateway using the fictional demo, without a household account."""

import argparse
import json

import httpx


def smoke(origin: str) -> dict:
    with httpx.Client(base_url=origin, timeout=60) as client:
        health = client.get("/api/health").raise_for_status().json()
        ready = client.get("/api/ready").raise_for_status().json()
        if ready.get("database") != "mongodb" or ready.get("status") != "ready":
            raise RuntimeError("The gateway did not report MongoDB readiness.")

        private = client.get("/api/household/state")
        if private.status_code != 401:
            raise RuntimeError(f"Expected sign-in for household state (HTTP {private.status_code}).")
        unsigned = client.post("/api/phone/incoming")
        expected = 403 if health["phone"]["inbound_configured"] else 503
        if unsigned.status_code != expected:
            raise RuntimeError(f"Unexpected unsigned phone callback response (HTTP {unsigned.status_code}).")

        session = client.post("/api/session").raise_for_status().json()
        session_id = session["session_id"]
        try:
            reply = client.post("/api/turn", files={
                "session_id": (None, session_id),
                "text": (None, "Who is Maya?"),
            }).raise_for_status().json()
            if session["mode"] == "demo" and "Maya is your granddaughter" not in reply["reply"]:
                raise RuntimeError("The fictional family question returned an unexpected answer.")
        finally:
            client.delete(f"/api/session/{session_id}").raise_for_status()
    return {"status": "passed", "database": ready["database"], "demo": session["mode"],
            "providers": health["providers"], "phone": health["phone"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin", help="Public app origin, such as https://dementia-ai.onrender.com")
    args = parser.parse_args()
    print(json.dumps(smoke(args.origin), indent=2))
