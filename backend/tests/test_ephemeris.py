"""Tests for how the API behaves with and without the ephemeris."""

import threading
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from backend import astronomy
from backend.tests.test_weather import SAMPLE_WEATHER, _patch_current_weather

PARIS = "Paris, France"


@pytest.fixture(name="no_ephemeris")
def fixture_no_ephemeris(monkeypatch: pytest.MonkeyPatch) -> None:
    """Simulate a server that could not load the ephemeris."""
    monkeypatch.setattr(astronomy, "eph", None)
    monkeypatch.setattr(astronomy, "ts", None)


@pytest.mark.parametrize(
    "path, params",
    [
        ("/api/health", {}),
        ("/api/moon", {}),
        ("/api/search", {"name": "Mars", "coordinates": PARIS}),
        ("/api/viewrec", {"name": "Mars", "coordinates": PARIS}),
        ("/api/calendar", {"coordinates": PARIS}),
    ],
)
@pytest.mark.usefixtures("no_ephemeris")
def test_dependent_routes_return_503(client, path, params) -> None:
    """Every route that needs the ephemeris reports itself unavailable."""
    response = client.get(path, params=params)
    assert response.status_code == 503
    assert "ephemeris" in response.json()["detail"]


@pytest.mark.usefixtures("no_ephemeris")
def test_other_routes_still_work(client, monkeypatch) -> None:
    """Suggestions, municipalities and weather need no ephemeris."""
    _patch_current_weather(monkeypatch, value=SAMPLE_WEATHER)
    for path, params in [
        ("/api/search/suggestions", {"query": "ma"}),
        ("/api/municipalities", {"query": "par"}),
        ("/api/weather", {"coordinates": PARIS}),
    ]:
        assert client.get(path, params=params).status_code == 200, path


def test_health_is_ok_with_ephemeris(client) -> None:
    """With the ephemeris loaded the health check passes."""
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.usefixtures("no_ephemeris")
def test_recovers_in_the_background(client, monkeypatch) -> None:
    """The API becomes healthy once a later attempt to load succeeds."""
    loaded = threading.Event()
    attempts: list[int] = []

    def open_ephemeris():
        attempts.append(1)
        if len(attempts) < 3:
            raise OSError("no network")
        loaded.set()
        return MagicMock(), MagicMock()

    monkeypatch.setattr(astronomy, "_open_ephemeris", open_ephemeris)
    monkeypatch.setattr(astronomy, "RETRY_INTERVAL_SECONDS", 0.01)
    assert client.get("/api/health").status_code == 503

    astronomy.keep_trying_to_load(threading.Event())
    assert loaded.wait(timeout=10)
    for thread in threading.enumerate():
        if thread.name == "ephemeris-retry":
            thread.join(timeout=10)

    assert len(attempts) == 3
    assert client.get("/api/health").status_code == 200


def test_no_retry_when_loaded(monkeypatch) -> None:
    """Nothing runs in the background when the ephemeris is present."""
    thread = MagicMock()
    monkeypatch.setattr(astronomy.threading, "Thread", thread)
    astronomy.keep_trying_to_load(threading.Event())
    thread.assert_not_called()


def test_interrupted_download_leaves_no_files(monkeypatch, tmp_path: Path) -> None:
    """A download that breaks off does not use up disk space."""

    def break_off(_url, path, *_args, **_kwargs):
        Path(f"{path}.download").write_bytes(b"partial")
        raise OSError("connection lost")

    monkeypatch.setattr(astronomy, "_DATA_DIR", str(tmp_path))
    monkeypatch.setattr("skyfield.iokit.download", break_off)
    assert astronomy.load() is False
    assert not list(tmp_path.iterdir())


def test_download_ends_up_in_the_data_directory(monkeypatch, tmp_path: Path) -> None:
    """A completed download is moved into place and opened from there."""
    monkeypatch.setattr(astronomy, "_DATA_DIR", str(tmp_path / "new"))
    monkeypatch.setattr(
        "skyfield.iokit.download",
        lambda _url, path, *_args, **_kwargs: Path(path).write_bytes(b"not a kernel"),
    )
    assert astronomy.load() is False
    names = [entry.name for entry in (tmp_path / "new").iterdir()]
    assert names == [astronomy.EPHEMERIS_FILE]
