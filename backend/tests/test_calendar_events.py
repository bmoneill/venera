"""Tests for the celestial-events calendar generator (``backend.calendar_events``)."""

import threading
from dataclasses import replace
from datetime import datetime, timezone
from unittest.mock import MagicMock

import pytest

from backend import calendar_events
from backend.geodata import ResolvedLocation
from backend.visibility import ViewingMoment, ViewingMoments

LOCATION = ResolvedLocation(latitude=48.8566, longitude=2.3522, label="Paris, France")

MARS_MOMENT = ViewingMoment(
    time=datetime(2024, 1, 5, tzinfo=timezone.utc),
    altitude_degrees=45.0,
    azimuth_degrees=180.0,
    sun_altitude_degrees=-20.0,
    equipment="naked_eye",
)


@pytest.fixture(autouse=True)
def _empty_cache():
    """Stop calendars computed by one test from reaching another."""
    calendar_events._CACHE.clear()
    yield
    calendar_events._CACHE.clear()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


class _FakeTime:
    """A stand-in for a scalar Skyfield ``Time``."""

    def __init__(self, when: datetime):
        self._when = when

    def utc_datetime(self):
        return self._when


def _patch_ephemeris(monkeypatch, available: bool = True):
    """Patch ``backend.astronomy.eph``/``ts`` to simulate availability."""
    from backend import astronomy

    if available:
        t0 = MagicMock()
        t0.tt = 2_460_000.0
        mock_ts = MagicMock()
        mock_ts.now.return_value = t0
        mock_ts.tt_jd.return_value = MagicMock()
        monkeypatch.setattr(astronomy, "eph", MagicMock())
        monkeypatch.setattr(astronomy, "ts", mock_ts)
    else:
        monkeypatch.setattr(astronomy, "eph", None)
        monkeypatch.setattr(astronomy, "ts", None)


# ---------------------------------------------------------------------------
# moon_phase_events
# ---------------------------------------------------------------------------


class TestMoonPhaseEvents:
    """Tests for :func:`calendar_events.moon_phase_events`."""

    def test_returns_one_event_per_discrete_phase(self, monkeypatch):
        _patch_ephemeris(monkeypatch)
        times = [
            _FakeTime(datetime(2024, 1, 3, tzinfo=timezone.utc)),
            _FakeTime(datetime(2024, 1, 10, tzinfo=timezone.utc)),
        ]
        phases = [0, 1]
        monkeypatch.setattr(
            calendar_events.almanac,
            "find_discrete",
            MagicMock(return_value=(times, phases)),
        )
        events = calendar_events.moon_phase_events()
        assert len(events) == 2
        assert events[0].title == "New Moon"
        assert events[1].title == "First Quarter"

    def test_events_have_moon_phase_category_and_name(self, monkeypatch):
        _patch_ephemeris(monkeypatch)
        monkeypatch.setattr(
            calendar_events.almanac,
            "find_discrete",
            MagicMock(
                return_value=(
                    [_FakeTime(datetime(2024, 1, 3, tzinfo=timezone.utc))],
                    [2],
                )
            ),
        )
        events = calendar_events.moon_phase_events()
        assert events[0].name == "Moon"
        assert events[0].category == "moon_phase"
        assert events[0].title == "Full Moon"
        assert "Full Moon" in events[0].description

    def test_no_phases_returns_empty_list(self, monkeypatch):
        _patch_ephemeris(monkeypatch)
        monkeypatch.setattr(
            calendar_events.almanac,
            "find_discrete",
            MagicMock(return_value=([], [])),
        )
        assert calendar_events.moon_phase_events() == []

    def test_window_below_float_precision_returns_empty_list(self, monkeypatch):
        """Skyfield raises an error if the window's start equals its end."""
        _patch_ephemeris(monkeypatch)
        find_discrete = MagicMock(side_effect=ValueError("start is later than end"))
        monkeypatch.setattr(calendar_events.almanac, "find_discrete", find_discrete)
        assert calendar_events.moon_phase_events(window_days=1e-300) == []

    def test_missing_ephemeris_raises(self, monkeypatch):
        _patch_ephemeris(monkeypatch, available=False)
        with pytest.raises(calendar_events.EphemerisUnavailableError):
            calendar_events.moon_phase_events()


# ---------------------------------------------------------------------------
# best_viewing_moments and best_viewing_event
# ---------------------------------------------------------------------------


class TestBestViewingMoments:
    """Tests for :func:`calendar_events.best_viewing_moments`."""

    @pytest.fixture(name="find_best")
    def _find_best(self, monkeypatch):
        """Make only Mars visible, and return the mock that says so."""
        _patch_ephemeris(monkeypatch)
        find_best = MagicMock(
            side_effect=lambda key, sky, weather_forecast: ViewingMoments(
                None, MARS_MOMENT if key == "mars" else None
            )
        )
        monkeypatch.setattr(
            calendar_events.visibility, "find_viewing_moments", find_best
        )
        monkeypatch.setattr(calendar_events.visibility, "sample_sky", MagicMock())
        return find_best

    @pytest.mark.usefixtures("find_best")
    def test_includes_only_visible_planets(self):
        moments = calendar_events.best_viewing_moments(LOCATION)
        assert moments == [("mars", MARS_MOMENT)]

    def test_samples_the_sky_once_for_all_planets(self, find_best):
        forecast = MagicMock()
        calendar_events.best_viewing_moments(LOCATION, weather_forecast=forecast)
        sample_sky = calendar_events.visibility.sample_sky
        sample_sky.assert_called_once()
        assert find_best.call_count == len(calendar_events.CALENDAR_PLANETS)
        for call in find_best.call_args_list:
            assert call.args[1:] == (sample_sky.return_value, forecast)

    def test_excludes_sun_and_moon(self):
        assert "sun" not in calendar_events.CALENDAR_PLANETS
        assert "moon" not in calendar_events.CALENDAR_PLANETS

    def test_missing_ephemeris_raises(self, monkeypatch):
        _patch_ephemeris(monkeypatch, available=False)
        with pytest.raises(calendar_events.EphemerisUnavailableError):
            calendar_events.best_viewing_moments(LOCATION)


class TestBestViewingEvent:
    """Tests for :func:`calendar_events.best_viewing_event`."""

    def test_describes_the_moment(self):
        event = calendar_events.best_viewing_event("mars", MARS_MOMENT, LOCATION)
        assert event.name == "Mars"
        assert event.category == "best_view"
        assert event.title == "Best time to view Mars"
        assert event.altitude_degrees == pytest.approx(45.0)
        assert event.azimuth_degrees == pytest.approx(180.0)
        assert event.equipment == "naked_eye"
        assert event.cloud_cover_pct is None
        assert event.description == (
            "Mars reaches its highest point in a dark sky as seen from Paris, France."
        )

    def test_includes_the_weather_when_known(self):
        moment = replace(
            MARS_MOMENT, cloud_cover_pct=10.0, weather_description="Mainly clear"
        )
        event = calendar_events.best_viewing_event("mars", moment, LOCATION)
        assert event.cloud_cover_pct == pytest.approx(10.0)
        assert event.weather_description == "Mainly clear"
        assert "Expected sky: mainly clear." in event.description

    @pytest.mark.parametrize("equipment", ["binoculars", "telescope"])
    def test_says_when_equipment_is_needed(self, equipment):
        moment = replace(MARS_MOMENT, equipment=equipment)
        event = calendar_events.best_viewing_event("neptune", moment, LOCATION)
        assert event.equipment == equipment
        assert f"You will need {'a ' if equipment == 'telescope' else ''}" in (
            event.description
        )
        assert equipment in event.description

    def test_does_not_call_a_bright_sky_dark(self):
        moment = replace(MARS_MOMENT, sun_altitude_degrees=-8.0)
        event = calendar_events.best_viewing_event("venus", moment, LOCATION)
        assert "highest point in twilight as" in event.description


# ---------------------------------------------------------------------------
# _fetch_weather_forecast
# ---------------------------------------------------------------------------


class TestFetchWeatherForecast:
    """Tests for :func:`calendar_events._fetch_weather_forecast`."""

    def test_returns_forecast_on_success(self, monkeypatch):
        forecast = MagicMock()
        monkeypatch.setattr(
            calendar_events.openmeteo,
            "fetch_hourly_forecast",
            MagicMock(return_value=forecast),
        )
        result = calendar_events._fetch_weather_forecast(LOCATION, 30.0)
        assert result is forecast

    def test_returns_none_on_weather_service_error(self, monkeypatch):
        monkeypatch.setattr(
            calendar_events.openmeteo,
            "fetch_hourly_forecast",
            MagicMock(side_effect=calendar_events.openmeteo.WeatherServiceError("x")),
        )
        result = calendar_events._fetch_weather_forecast(LOCATION, 30.0)
        assert result is None


# ---------------------------------------------------------------------------
# build_calendar
# ---------------------------------------------------------------------------


class TestBuildCalendar:
    """Tests for :func:`calendar_events.build_calendar`."""

    MOON_EVENT = calendar_events.CalendarEvent(
        time=datetime(2024, 1, 20, tzinfo=timezone.utc),
        name="Moon",
        category="moon_phase",
        title="Full Moon",
        description="...",
    )

    @pytest.fixture(name="compute")
    def _compute(self, monkeypatch):
        """Replace the slow calculations, and return the mock for the planets."""
        compute = MagicMock(return_value=[("mars", MARS_MOMENT)])
        monkeypatch.setattr(calendar_events, "best_viewing_moments", compute)
        monkeypatch.setattr(
            calendar_events,
            "moon_phase_events",
            MagicMock(return_value=[self.MOON_EVENT]),
        )
        return compute

    @pytest.fixture(name="fetch", autouse=True)
    def _fetch(self, monkeypatch):
        """Replace the weather service, and return the mock for it."""
        fetch = MagicMock()
        monkeypatch.setattr(calendar_events, "_fetch_weather_forecast", fetch)
        return fetch

    @pytest.fixture(name="lifetimes")
    def _lifetimes(self, monkeypatch):
        """Record the lifetime of each entry put in the cache."""
        lifetimes = []
        monkeypatch.setattr(
            calendar_events._CACHE,
            "put",
            lambda key, value, lifetime: lifetimes.append(lifetime),
        )
        return lifetimes

    @pytest.mark.usefixtures("compute")
    def test_combines_and_sorts_events_chronologically(self):
        events = calendar_events.build_calendar(LOCATION)
        assert [event.name for event in events] == ["Mars", "Moon"]

    def test_fetches_and_forwards_weather_forecast(self, compute, fetch):
        calendar_events.build_calendar(LOCATION, window_days=10.0)
        assert compute.call_args.kwargs["weather_forecast"] is fetch.return_value

    def test_weather_fetch_failure_still_returns_calendar(
        self, compute, fetch, lifetimes
    ):
        """The calendar must also not go without a forecast for long."""
        fetch.return_value = None
        assert len(calendar_events.build_calendar(LOCATION)) == 2
        assert compute.call_args.kwargs["weather_forecast"] is None
        assert lifetimes == [calendar_events.CACHE_LIFETIME_WITHOUT_FORECAST_SECONDS]
        assert lifetimes[0] < calendar_events.CACHE_LIFETIME_SECONDS

    def test_nearby_places_share_a_result_but_keep_their_names(self, compute, fetch):
        nearby = ResolvedLocation(latitude=48.93, longitude=2.36, label="Saint-Denis")
        first = calendar_events.build_calendar(LOCATION)
        second = calendar_events.build_calendar(nearby)
        assert compute.call_count == fetch.call_count == 1
        assert "Paris, France" in first[0].description
        assert "Saint-Denis" in second[0].description

    def test_exact_location_is_not_used_or_kept(self, compute, fetch):
        calendar_events.build_calendar(LOCATION)
        rounded = ResolvedLocation(latitude=48.9, longitude=2.4, label="")
        assert compute.call_args.args[0] == rounded
        assert fetch.call_args.args[0] == rounded

    @pytest.mark.parametrize(
        ("location", "days"),
        [
            (LOCATION, 60.0),
            (ResolvedLocation(latitude=49.2, longitude=2.4, label=""), 30.0),
        ],
    )
    def test_other_requests_are_computed_separately(self, compute, location, days):
        calendar_events.build_calendar(LOCATION, window_days=30.0)
        calendar_events.build_calendar(location, window_days=days)
        assert compute.call_count == 2

    def test_errors_are_not_cached_and_free_the_slot(self, compute):
        compute.side_effect = calendar_events.EphemerisUnavailableError("x")
        for _ in range(calendar_events.MAX_CONCURRENT_COMPUTATIONS + 1):
            with pytest.raises(calendar_events.EphemerisUnavailableError):
                calendar_events.build_calendar(LOCATION)
        compute.side_effect = None
        assert calendar_events.build_calendar(LOCATION)

    def test_turns_requests_away_when_all_slots_are_taken(self, monkeypatch, compute):
        monkeypatch.setattr(calendar_events, "COMPUTATION_WAIT_SECONDS", 0.01)
        monkeypatch.setattr(
            calendar_events, "_COMPUTATION_SLOTS", threading.BoundedSemaphore(1)
        )
        with calendar_events._COMPUTATION_SLOTS:
            with pytest.raises(calendar_events.CalendarBusyError):
                calendar_events.build_calendar(LOCATION)
        compute.assert_not_called()

    def test_waiting_request_uses_the_result_of_the_one_before(
        self, monkeypatch, compute
    ):
        """Identical requests that arrive together are computed only once."""
        monkeypatch.setattr(
            calendar_events, "_COMPUTATION_SLOTS", threading.BoundedSemaphore(1)
        )
        both_missed_the_cache = threading.Barrier(2)
        monkeypatch.setattr(
            calendar_events,
            "_fetch_weather_forecast",
            lambda *args: both_missed_the_cache.wait(timeout=10),
        )
        threads = [
            threading.Thread(target=calendar_events.build_calendar, args=(LOCATION,))
            for _ in range(2)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert compute.call_count == 1
