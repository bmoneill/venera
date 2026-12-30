"""Tests for the /api/moon endpoint."""

from unittest.mock import MagicMock

import pytest

from backend import astronomy, moon_position


@pytest.fixture(name="sky")
def fixture_sky(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """Patch the ephemeris and return the mocked Earth body."""
    apparent = MagicMock()
    apparent.radec.return_value = (
        MagicMock(hours=5.5),
        MagicMock(degrees=21.25),
        MagicMock(km=384_400.0),
    )
    apparent.altaz.return_value = (
        MagicMock(degrees=33.3),
        MagicMock(degrees=144.4),
        None,
    )

    earth = MagicMock(name="earth")
    for observer in (earth, earth.__add__.return_value):
        observer.at.return_value.observe.return_value.apparent.return_value = apparent

    ephemeris = MagicMock()
    ephemeris.__getitem__.side_effect = lambda key: (
        earth if key == "earth" else MagicMock()
    )
    timescale = MagicMock()
    timescale.now.return_value.utc_iso.return_value = "2026-01-01T00:00:00Z"

    monkeypatch.setattr(astronomy, "eph", ephemeris)
    monkeypatch.setattr(astronomy, "ts", timescale)
    monkeypatch.setattr(
        moon_position.almanac, "fraction_illuminated", MagicMock(return_value=0.25)
    )
    return earth


def test_without_coordinates_omits_altaz(client, sky: MagicMock) -> None:
    """With no location, phase and distance are given but not altitude/azimuth."""
    response = client.get("/api/moon")
    assert response.status_code == 200
    data = response.json()
    assert data["location"] is None
    assert data["altitude_degrees"] is None
    assert data["azimuth_degrees"] is None
    assert data["phase_pct"] == pytest.approx(25.0)
    assert data["distance_km"] == pytest.approx(384_400.0)
    assert data["time"] == "2026-01-01T00:00:00Z"
    sky.__add__.assert_not_called()


def test_with_coordinates_uses_that_observer(client, sky: MagicMock) -> None:
    """A location produces altitude/azimuth for an observer at that place."""
    response = client.get("/api/moon", params={"coordinates": "48.85, 2.35"})
    assert response.status_code == 200
    data = response.json()
    assert data["altitude_degrees"] == pytest.approx(33.3)
    assert data["azimuth_degrees"] == pytest.approx(144.4)
    offset = sky.__add__.call_args.args[0]
    assert offset.latitude.degrees == pytest.approx(48.85)
    assert offset.longitude.degrees == pytest.approx(2.35)


def test_accepts_a_municipality(client, sky: MagicMock) -> None:
    """A place name is resolved and echoed back."""
    response = client.get("/api/moon", params={"coordinates": "Paris, France"})
    assert response.json()["location"] == "Paris, Ile-de-France, France"


def test_bad_coordinates_return_400(client, sky: MagicMock) -> None:
    """Out-of-range coordinates are rejected."""
    assert client.get("/api/moon", params={"coordinates": "200, 5"}).status_code == 400


def test_missing_ephemeris_returns_503(client, monkeypatch) -> None:
    """Without the ephemeris the endpoint reports itself unavailable."""
    monkeypatch.setattr(astronomy, "eph", None)
    assert client.get("/api/moon").status_code == 503
