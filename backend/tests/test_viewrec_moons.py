"""Tests for planetary-moon support in "When to View".

These run real Skyfield math over arrays of times. Stand-in bodies with
fixed positions replace the ephemeris, so no data file is needed.
"""

from unittest.mock import MagicMock

import numpy as np
import pytest
from skyfield.api import load
from skyfield.vectorlib import VectorFunction

from backend import astronomy, viewrec, visibility
from backend.geodata import ResolvedLocation
from backend.moons import (
    AU_KM,
    J2000_TDB_JD,
    MOONS,
    moon_target,
    orbital_offset_km,
)

LOCATION = ResolvedLocation(latitude=48.85, longitude=2.35, label="Paris, France")


class _FixedBody(VectorFunction):
    """A body that never moves relative to the solar-system barycenter."""

    ephemeris = None

    def __init__(self, target: int, position_au: tuple[float, float, float]) -> None:
        self.center = 0
        self.target = target
        self._position = np.array(position_au)

    def _at(self, t):
        shape = (3,) + t.shape
        position = np.broadcast_to(
            self._position.reshape((3,) + (1,) * len(t.shape)), shape
        )
        return position, np.zeros(shape), None, None


@pytest.fixture(autouse=True)
def _stand_in_sky(monkeypatch: pytest.MonkeyPatch) -> None:
    """Use a real timescale with fixed stand-in bodies, and no weather."""
    bodies = {
        "earth": _FixedBody(399, (1.0, 0.0, 0.0)),
        "sun": _FixedBody(10, (0.0, 0.0, 0.0)),
        "jupiter barycenter": _FixedBody(5, (5.0, 1.0, 0.5)),
        "saturn barycenter": _FixedBody(6, (9.0, -2.0, -0.5)),
    }
    # Skyfield looks up light-deflecting bodies by NAIF code on the observer.
    deflectors = {body.target: body for body in bodies.values()}
    for body in bodies.values():
        body.ephemeris = deflectors
    monkeypatch.setattr(astronomy, "eph", bodies)
    monkeypatch.setattr(astronomy, "ts", load.timescale())
    monkeypatch.setattr(
        viewrec, "_fetch_weather_forecast", MagicMock(return_value=None)
    )


@pytest.mark.parametrize("name", sorted(MOONS))
def test_offsets_for_an_array_match_single_values(name: str) -> None:
    """Vectorized orbit math agrees with computing one instant at a time."""
    days = np.array([0.0, 1.25, 4000.5, 9500.0])
    together = np.array(orbital_offset_km(MOONS[name], days))
    one_by_one = np.array([orbital_offset_km(MOONS[name], d) for d in days]).T
    assert together == pytest.approx(one_by_one)


@pytest.mark.parametrize("name", sorted(MOONS))
def test_viewing_window_search_handles_every_moon(name: str) -> None:
    """A full sampled search runs for each moon."""
    moment = visibility.find_next_viewing_window(name, LOCATION)
    assert moment is None or (
        moment.altitude_degrees >= visibility.MIN_OBJECT_ALTITUDE_DEGREES
    )


def test_light_from_a_moon_left_it_earlier() -> None:
    """The moon is shown where it was when the light set out."""
    time = astronomy.ts.tdb_jd(2461405.0)
    observed = astronomy.eph["earth"].at(time).observe(moon_target("io"))
    days = time.tdb - J2000_TDB_JD - observed.light_time
    planet = np.array([4.0, 1.0, 0.5])
    expected = planet + np.array(orbital_offset_km(MOONS["io"], days)) / AU_KM
    assert observed.light_time > 0.02
    assert observed.xyz.au == pytest.approx(expected, abs=1e-8)


def test_endpoint_recommends_a_moon(client) -> None:
    """/api/viewrec accepts a moon, in any letter case."""
    response = client.get(
        "/api/viewrec", params={"name": "TITAN", "coordinates": "48.85, 2.35"}
    )
    assert response.status_code == 200
    data = response.json()
    assert data["name"] == "Titan"
    assert data["type"] == "Natural Satellite"
    assert data["visible"] is True


def test_unknown_objects_are_still_rejected(client) -> None:
    """/api/viewrec still answers 404 for a moon that is not in the catalog."""
    response = client.get(
        "/api/viewrec", params={"name": "Hyperion", "coordinates": "48.85, 2.35"}
    )
    assert response.status_code == 404
