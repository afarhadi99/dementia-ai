"""Disposable MongoDB databases for the gateway test suites."""

import os
from uuid import uuid4

from .household_store import HouseholdStore

DEFAULT_TEST_URI = "mongodb://127.0.0.1:27017/?directConnection=true"


def mongodb_test_uri() -> str:
    """Tests need a replica set for transactions. Set MONGODB_TEST_URI to point at one."""
    return os.getenv("MONGODB_TEST_URI", "").strip() or DEFAULT_TEST_URI


def temporary_store() -> HouseholdStore:
    """A store backed by a uniquely named database. Call ``drop()`` when the test finishes."""
    return HouseholdStore(mongodb_test_uri(), f"daylily_test_{uuid4().hex[:16]}")


def reopened(store: HouseholdStore) -> HouseholdStore:
    """A fresh store object on the same database, standing in for a gateway restart."""
    return HouseholdStore(store.uri, store.database_name)
