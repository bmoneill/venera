"""Shared pytest fixtures for the Venera backend test suite.

Environment variables that affect backend module initialisation are set here,
*before* any backend package is imported, so the modules pick up the test
configuration rather than the production defaults.

Tests must not use the network. The weather service is stubbed, the ephemeris
is never downloaded, and any other connection beyond this machine raises
:class:`~backend.tests.network_guard.NetworkAccessError`.
"""

import os
import tempfile
from typing import Any, Iterator
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from backend.tests import network_guard

# ── Must be set before any backend module is imported ───────────────────────
# mkdtemp creates a directory only this user can access, so no one else can
# create the database file first.
_TEST_DB = os.path.join(tempfile.mkdtemp(), "venera-test.db")
# These replace any values set in the shell. Otherwise the tests would write to
# whatever database DATABASE_URL points at.
os.environ["DATABASE_URL"] = f"sqlite:///{_TEST_DB}"
# Point the Skyfield loader at an empty throwaway directory, so that tests do
# not depend on whether the ephemeris is present. The refused download leaves
# astronomy.eph/ts as None.
os.environ["EPHEMERIS_DIR"] = tempfile.mkdtemp()
# Importing backend.astronomy already tries to load the ephemeris.
network_guard.install()
# ────────────────────────────────────────────────────────────────────────────

from backend import astronomy, openmeteo
from backend.database import SessionLocal, engine, get_db
from backend.models import Municipality

# Ensure the schema exists regardless of which test module imports this
# fixture module first (before `backend.main` has been imported).
Municipality.metadata.create_all(bind=engine)


class _StandInEphemeris:
    """Satisfies the availability check but fails when used for real."""

    def __getitem__(self, key: str) -> Any:
        """Refuse to look up a body."""
        raise AssertionError("Patch backend.astronomy in tests that compute positions.")

    def __getattr__(self, name: str) -> Any:
        """Refuse any other use."""
        raise AttributeError(
            f"{name}: patch backend.astronomy in tests that compute positions."
        )


@pytest.fixture(autouse=True)
def offline_services() -> Iterator[None]:
    """Stub the weather service and mark the ephemeris as available.

    Uses its own ``MonkeyPatch``, so a test calling ``monkeypatch.undo()``
    does not switch the protection off.
    """
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(
            openmeteo.httpx,
            "get",
            MagicMock(side_effect=openmeteo.httpx.ConnectError("offline")),
        )
        if not astronomy.is_available():
            patch.setattr(astronomy, "eph", _StandInEphemeris())
            patch.setattr(astronomy, "ts", _StandInEphemeris())
        yield


@pytest.fixture
def client():
    """Return a :class:`TestClient` with the DB dependency overridden."""
    from backend import main  # import here so env vars are already set

    def override_get_db():
        db = SessionLocal()
        try:
            yield db
        finally:
            db.close()

    main.app.dependency_overrides[get_db] = override_get_db

    try:
        with TestClient(main.app) as test_client:
            yield test_client
    finally:
        main.app.dependency_overrides.clear()
