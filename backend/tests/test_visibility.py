"""Tests for the viewing-recommendation algorithm (``backend.visibility``)."""

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import numpy as np
import pytest

from backend import openmeteo, visibility
from backend.geodata import ResolvedLocation

LOCATION = ResolvedLocation(latitude=48.8566, longitude=2.3522, label="Paris, France")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


class _FakeTimeScalar:
    """A stand-in for a scalar Skyfield ``Time``, indexed out of a sample run."""

    def __init__(self, index: int):
        self._index = index

    def utc_datetime(self):
        return datetime(2024, 1, 1, tzinfo=timezone.utc) + timedelta(
            minutes=self._index
        )


class _FakeTimes:
    """A stand-in for an array Skyfield ``Time``."""

    def __init__(self, n: int):
        self._n = n

    def __getitem__(self, index):
        return _FakeTimeScalar(index)

    def utc_datetime(self):
        return [self[index].utc_datetime() for index in range(self._n)]


class _FakeAngleArray:
    """A stand-in for a Skyfield ``Angle`` array, exposing ``.degrees``."""

    def __init__(self, values):
        self.degrees = np.asarray(values, dtype=float)


def _patch_astronomy(
    monkeypatch,
    target_alt,
    target_az,
    sun_alt,
    bsp_name="mars barycenter",
    sun_az=None,
):
    """Patch ``backend.astronomy.eph``/``ts`` for a deterministic sample run.

    ``target_alt``, ``target_az``, and ``sun_alt`` are equal-length
    sequences representing the sampled altitude/azimuth values (in
    degrees) at each simulated time step. Returns the mocked Skyfield
    observer.
    """
    from backend import astronomy

    n = len(target_alt)

    target_apparent = MagicMock()
    target_apparent.altaz.return_value = (
        _FakeAngleArray(target_alt),
        _FakeAngleArray(target_az),
        None,
    )
    sun_apparent = MagicMock()
    sun_apparent.altaz.return_value = (
        _FakeAngleArray(sun_alt),
        _FakeAngleArray([0.0] * n if sun_az is None else sun_az),
        None,
    )

    target_mock = MagicMock(name="target-body")
    sun_mock = MagicMock(name="sun-body")

    def observe_side_effect(body):
        result = MagicMock()
        result.apparent.return_value = (
            sun_apparent if body is sun_mock else target_apparent
        )
        return result

    observer_at_result = MagicMock()
    observer_at_result.observe.side_effect = observe_side_effect

    observer = MagicMock()
    observer.at.return_value = observer_at_result

    earth_mock = MagicMock()
    earth_mock.__add__ = MagicMock(return_value=observer)

    def eph_getitem(key):
        if key == "earth":
            return earth_mock
        if key == "sun":
            return sun_mock
        if key == bsp_name:
            return target_mock
        return MagicMock()

    mock_eph = MagicMock()
    mock_eph.__getitem__.side_effect = eph_getitem

    t0 = MagicMock()
    t0.tt = 2_460_000.0

    mock_ts = MagicMock()
    mock_ts.now.return_value = t0
    mock_ts.tt_jd.return_value = MagicMock()
    mock_ts.linspace.return_value = _FakeTimes(n)

    monkeypatch.setattr(astronomy, "eph", mock_eph)
    monkeypatch.setattr(astronomy, "ts", mock_ts)
    return observer


# ---------------------------------------------------------------------------
# find_next_viewing_window
# ---------------------------------------------------------------------------


class TestFindNextViewingWindow:
    """Tests for :func:`visibility.find_next_viewing_window`."""

    def test_currently_visible_returns_first_sample(self, monkeypatch):
        """An object already above threshold in a dark sky is found immediately."""
        _patch_astronomy(
            monkeypatch,
            target_alt=[20.0, 25.0, 30.0],
            target_az=[100.0, 110.0, 120.0],
            sun_alt=[-20.0, -20.0, -20.0],
        )
        moment = visibility.find_next_viewing_window("mars", LOCATION)
        assert moment is not None
        assert moment.altitude_degrees == pytest.approx(20.0)
        assert moment.azimuth_degrees == pytest.approx(100.0)
        assert moment.sun_altitude_degrees == pytest.approx(-20.0)

    def test_becomes_visible_later(self, monkeypatch):
        """The first sample meeting both criteria should be returned, not the last."""
        _patch_astronomy(
            monkeypatch,
            target_alt=[5.0, 9.0, 20.0, 25.0],
            target_az=[0.0, 0.0, 90.0, 95.0],
            sun_alt=[-20.0, -20.0, -20.0, -20.0],
        )
        moment = visibility.find_next_viewing_window("mars", LOCATION)
        assert moment is not None
        assert moment.altitude_degrees == pytest.approx(20.0)
        assert moment.azimuth_degrees == pytest.approx(90.0)

    def test_returns_time_from_matching_sample(self, monkeypatch):
        """The returned time should correspond to the matching sample's index."""
        _patch_astronomy(
            monkeypatch,
            target_alt=[5.0, 5.0, 20.0],
            target_az=[0.0, 0.0, 0.0],
            sun_alt=[-20.0, -20.0, -20.0],
        )
        moment = visibility.find_next_viewing_window("mars", LOCATION)
        assert moment is not None
        assert moment.time == datetime(2024, 1, 1, 0, 2, tzinfo=timezone.utc)

    def test_never_above_horizon_returns_none(self, monkeypatch):
        """If the object never clears the altitude threshold, return None."""
        _patch_astronomy(
            monkeypatch,
            target_alt=[5.0, 5.0, 5.0],
            target_az=[0.0, 0.0, 0.0],
            sun_alt=[-20.0, -20.0, -20.0],
        )
        assert visibility.find_next_viewing_window("mars", LOCATION) is None

    def test_object_high_but_sky_not_dark_returns_none(self, monkeypatch):
        """An object above the horizon during daylight is not in clear view."""
        _patch_astronomy(
            monkeypatch,
            target_alt=[30.0, 30.0],
            target_az=[0.0, 0.0],
            sun_alt=[5.0, 5.0],
        )
        assert visibility.find_next_viewing_window("mars", LOCATION) is None

    def test_sun_target_requires_daylight(self, monkeypatch):
        """The Sun itself is 'in clear view' once it rises high enough by day."""
        _patch_astronomy(
            monkeypatch,
            target_alt=[0.0, 0.0, 0.0],
            target_az=[0.0, 0.0, 0.0],
            sun_alt=[-5.0, 5.0, 15.0],
            bsp_name="sun",
        )
        moment = visibility.find_next_viewing_window("sun", LOCATION)
        assert moment is not None
        assert moment.sun_altitude_degrees == pytest.approx(15.0)

    def test_sun_target_never_visible_returns_none(self, monkeypatch):
        """If the Sun never rises high enough in the window, return None."""
        _patch_astronomy(
            monkeypatch,
            target_alt=[0.0, 0.0],
            target_az=[0.0, 0.0],
            sun_alt=[-5.0, 5.0],
            bsp_name="sun",
        )
        assert visibility.find_next_viewing_window("sun", LOCATION) is None

    def test_named_star_uses_star_catalog(self, monkeypatch):
        """Named stars should resolve via the Star catalog, not the ephemeris."""
        _patch_astronomy(
            monkeypatch,
            target_alt=[20.0],
            target_az=[200.0],
            sun_alt=[-20.0],
            bsp_name="irrelevant-for-stars",
        )
        moment = visibility.find_next_viewing_window("sirius", LOCATION)
        assert moment is not None
        assert moment.altitude_degrees == pytest.approx(20.0)

    def test_unknown_object_raises(self, monkeypatch):
        """An unrecognised object name should raise UnknownObjectError."""
        _patch_astronomy(monkeypatch, target_alt=[0.0], target_az=[0.0], sun_alt=[0.0])
        with pytest.raises(visibility.UnknownObjectError):
            visibility.find_next_viewing_window("not-a-real-object", LOCATION)


# ---------------------------------------------------------------------------
# find_best_viewing_moment
# ---------------------------------------------------------------------------


class TestFindBestViewingMoment:
    """Tests for :func:`visibility.find_best_viewing_moment`."""

    def test_returns_highest_altitude_sample_not_first(self, monkeypatch):
        """The sample with the greatest altitude should win, even if later."""
        _patch_astronomy(
            monkeypatch,
            target_alt=[20.0, 45.0, 30.0],
            target_az=[100.0, 110.0, 120.0],
            sun_alt=[-20.0, -20.0, -20.0],
        )
        moment = visibility.find_best_viewing_moment("mars", LOCATION)
        assert moment is not None
        assert moment.altitude_degrees == pytest.approx(45.0)
        assert moment.azimuth_degrees == pytest.approx(110.0)
        assert moment.time == datetime(2024, 1, 1, 0, 1, tzinfo=timezone.utc)

    def test_ignores_high_altitude_samples_outside_clear_view(self, monkeypatch):
        """A higher altitude sample during daylight should not be preferred."""
        _patch_astronomy(
            monkeypatch,
            target_alt=[20.0, 60.0, 25.0],
            target_az=[100.0, 110.0, 120.0],
            sun_alt=[-20.0, 5.0, -20.0],
        )
        moment = visibility.find_best_viewing_moment("mars", LOCATION)
        assert moment is not None
        assert moment.altitude_degrees == pytest.approx(25.0)

    def test_never_above_horizon_returns_none(self, monkeypatch):
        """If the object never clears the altitude threshold, return None."""
        _patch_astronomy(
            monkeypatch,
            target_alt=[5.0, 5.0, 5.0],
            target_az=[0.0, 0.0, 0.0],
            sun_alt=[-20.0, -20.0, -20.0],
        )
        assert visibility.find_best_viewing_moment("mars", LOCATION) is None

    def test_sun_target_prefers_highest_daylight_sample(self, monkeypatch):
        """For the Sun, the highest solar altitude sample should be preferred."""
        _patch_astronomy(
            monkeypatch,
            target_alt=[0.0, 0.0, 0.0],
            target_az=[0.0, 0.0, 0.0],
            sun_alt=[15.0, 40.0, 20.0],
            bsp_name="sun",
        )
        moment = visibility.find_best_viewing_moment("sun", LOCATION)
        assert moment is not None
        assert moment.sun_altitude_degrees == pytest.approx(40.0)

    def test_unknown_object_raises(self, monkeypatch):
        """An unrecognised object name should raise UnknownObjectError."""
        _patch_astronomy(monkeypatch, target_alt=[0.0], target_az=[0.0], sun_alt=[0.0])
        with pytest.raises(visibility.UnknownObjectError):
            visibility.find_best_viewing_moment("not-a-real-object", LOCATION)

    def test_excludes_overcast_sample_even_if_highest_altitude(self, monkeypatch):
        """An overcast sample should be skipped even if it has the best altitude."""
        _patch_astronomy(
            monkeypatch,
            target_alt=[20.0, 45.0, 30.0],
            target_az=[100.0, 110.0, 120.0],
            sun_alt=[-20.0, -20.0, -20.0],
        )
        forecast = openmeteo.HourlyForecast(
            times=[
                datetime(2024, 1, 1, 0, 0, tzinfo=timezone.utc),
                datetime(2024, 1, 1, 0, 1, tzinfo=timezone.utc),
                datetime(2024, 1, 1, 0, 2, tzinfo=timezone.utc),
            ],
            cloud_cover_pct=[10.0, 90.0, 5.0],
            precipitation_probability_pct=[0.0, 0.0, 0.0],
            weather_code=[1, 3, 0],
        )
        moment = visibility.find_best_viewing_moment(
            "mars", LOCATION, weather_forecast=forecast
        )
        assert moment is not None
        assert moment.altitude_degrees == pytest.approx(30.0)
        assert moment.cloud_cover_pct == pytest.approx(5.0)
        assert moment.weather_description == "Clear sky"

    def test_all_overcast_returns_none(self, monkeypatch):
        """If every clear-view sample is overcast, no moment should be found."""
        _patch_astronomy(
            monkeypatch,
            target_alt=[20.0, 45.0],
            target_az=[100.0, 110.0],
            sun_alt=[-20.0, -20.0],
        )
        forecast = openmeteo.HourlyForecast(
            times=[
                datetime(2024, 1, 1, 0, 0, tzinfo=timezone.utc),
                datetime(2024, 1, 1, 0, 1, tzinfo=timezone.utc),
            ],
            cloud_cover_pct=[90.0, 95.0],
            precipitation_probability_pct=[0.0, 0.0],
            weather_code=[3, 3],
        )
        moment = visibility.find_best_viewing_moment(
            "mars", LOCATION, weather_forecast=forecast
        )
        assert moment is None

    def test_without_forecast_omits_weather_fields(self, monkeypatch):
        """Omitting ``weather_forecast`` should leave weather fields ``None``."""
        _patch_astronomy(
            monkeypatch,
            target_alt=[20.0],
            target_az=[100.0],
            sun_alt=[-20.0],
        )
        moment = visibility.find_best_viewing_moment("mars", LOCATION)
        assert moment is not None
        assert moment.cloud_cover_pct is None
        assert moment.weather_description is None


# ---------------------------------------------------------------------------
# find_viewing_moments
# ---------------------------------------------------------------------------


class TestFindViewingMoments:
    """Tests for :func:`visibility.find_viewing_moments`."""

    def test_returns_soonest_and_best_from_one_sample(self, monkeypatch):
        """Both moments should be found without computing the sky twice."""
        observer = _patch_astronomy(
            monkeypatch,
            target_alt=[5.0, 20.0, 45.0, 30.0],
            target_az=[90.0, 100.0, 110.0, 120.0],
            sun_alt=[-20.0] * 4,
        )
        soonest, best = visibility.find_viewing_moments(
            "mars", visibility.sample_sky(LOCATION)
        )
        assert soonest.altitude_degrees == pytest.approx(20.0)
        assert best.altitude_degrees == pytest.approx(45.0)
        assert observer.at.call_count == 1

    def test_shared_sky_is_not_sampled_again(self, monkeypatch):
        observer = _patch_astronomy(
            monkeypatch, target_alt=[20.0], target_az=[0.0], sun_alt=[-20.0]
        )
        sky = visibility.sample_sky(LOCATION)
        for name in ("mars", "sirius"):
            assert visibility.find_viewing_moments(name, sky).best
        assert observer.at.call_count == 1

    def test_none_found(self, monkeypatch):
        _patch_astronomy(
            monkeypatch, target_alt=[5.0], target_az=[0.0], sun_alt=[-20.0]
        )
        assert visibility.find_viewing_moments(
            "mars", visibility.sample_sky(LOCATION)
        ) == (None, None)

    def test_venus_can_be_soonest_in_daylight_but_is_best_in_the_dark(
        self, monkeypatch
    ):
        _patch_astronomy(
            monkeypatch,
            target_alt=[60.0, 25.0],
            target_az=[180.0, 250.0],
            sun_alt=[30.0, -8.0],
            sun_az=[230.0, 290.0],
            bsp_name="venus barycenter",
        )
        soonest, best = visibility.find_viewing_moments(
            "venus", visibility.sample_sky(LOCATION)
        )
        assert soonest.altitude_degrees == pytest.approx(60.0)
        assert best.altitude_degrees == pytest.approx(25.0)

    def test_best_prefers_a_fully_dark_sky_to_twilight(self, monkeypatch):
        _patch_astronomy(
            monkeypatch,
            target_alt=[40.0, 30.0],
            target_az=[180.0, 200.0],
            sun_alt=[-6.0, -12.0],
        )
        soonest, best = visibility.find_viewing_moments(
            "sirius", visibility.sample_sky(LOCATION)
        )
        assert soonest.altitude_degrees == pytest.approx(40.0)
        assert best.altitude_degrees == pytest.approx(30.0)

    def test_daylight_is_best_if_there_is_nothing_else(self, monkeypatch):
        _patch_astronomy(
            monkeypatch,
            target_alt=[40.0, 60.0],
            target_az=[180.0, 180.0],
            sun_alt=[30.0, 30.0],
            sun_az=[270.0, 270.0],
            bsp_name="venus barycenter",
        )
        best = visibility.find_viewing_moments(
            "venus", visibility.sample_sky(LOCATION)
        ).best
        assert best.altitude_degrees == pytest.approx(60.0)

    @pytest.mark.parametrize(
        ("name", "equipment"),
        [("sirius", "naked_eye"), ("neptune", "binoculars"), ("pluto", "telescope")],
    )
    def test_reports_the_equipment_needed(self, monkeypatch, name, equipment):
        _patch_astronomy(
            monkeypatch, target_alt=[40.0], target_az=[0.0], sun_alt=[-20.0]
        )
        soonest, best = visibility.find_viewing_moments(
            name, visibility.sample_sky(LOCATION)
        )
        assert soonest.equipment == best.equipment == equipment

    def test_a_planets_moon_is_never_naked_eye(self, monkeypatch):
        """The rules must know a moon's key once it resolves to a target."""
        _patch_astronomy(
            monkeypatch, target_alt=[40.0], target_az=[0.0], sun_alt=[-20.0]
        )
        monkeypatch.setattr(
            visibility, "_resolve_target", lambda key: (MagicMock(), "Moon")
        )
        soonest, _best = visibility.find_viewing_moments(
            "Ganymede", visibility.sample_sky(LOCATION)
        )
        assert soonest.equipment == "binoculars"


class TestForecastMask:
    """Tests for :func:`visibility._forecast_mask`."""

    @pytest.mark.parametrize("hours", [0, 1, 2, 5])
    def test_agrees_with_the_forecast_lookup(self, hours):
        """The mask must use the same hour as the cloud cover it reports."""
        start = datetime(2024, 1, 1, tzinfo=timezone.utc)
        forecast = openmeteo.HourlyForecast(
            times=[start + timedelta(hours=hour) for hour in range(hours)],
            cloud_cover_pct=[10.0, 90.0, 50.0, 51.0, 0.0][:hours],
            precipitation_probability_pct=[0.0] * hours,
            weather_code=[0] * hours,
        )
        moments = [start + timedelta(minutes=10 * i) for i in range(-9, 40)]
        times = MagicMock()
        times.utc_datetime.return_value = moments
        sky = visibility.SkySample(times, None, np.zeros(49), np.zeros(49))

        mask = visibility._forecast_mask(sky, forecast)

        cover = [forecast.cloud_cover_at(moment) for moment in moments]
        assert mask.tolist() == [value is None or value <= 50.0 for value in cover]


# ---------------------------------------------------------------------------
# Weather integration
# ---------------------------------------------------------------------------


class TestFindNextViewingWindowWeather:
    """Tests for the ``weather_forecast`` integration."""

    def test_excludes_moments_with_excessive_cloud_cover(self, monkeypatch):
        """A moment that is otherwise clear should be skipped if overcast."""
        _patch_astronomy(
            monkeypatch,
            target_alt=[20.0, 20.0, 20.0],
            target_az=[100.0, 100.0, 100.0],
            sun_alt=[-20.0, -20.0, -20.0],
        )
        forecast = openmeteo.HourlyForecast(
            times=[
                datetime(2024, 1, 1, 0, 0, tzinfo=timezone.utc),
                datetime(2024, 1, 1, 0, 1, tzinfo=timezone.utc),
                datetime(2024, 1, 1, 0, 2, tzinfo=timezone.utc),
            ],
            cloud_cover_pct=[90.0, 80.0, 20.0],
            precipitation_probability_pct=[0.0, 0.0, 0.0],
            weather_code=[3, 3, 1],
        )
        moment = visibility.find_next_viewing_window(
            "mars", LOCATION, weather_forecast=forecast
        )
        assert moment is not None
        assert moment.time == datetime(2024, 1, 1, 0, 2, tzinfo=timezone.utc)
        assert moment.cloud_cover_pct == pytest.approx(20.0)
        assert moment.weather_description == "Mainly clear"

    def test_all_moments_overcast_returns_none(self, monkeypatch):
        """If every sample is too cloudy, no viewing moment should be found."""
        _patch_astronomy(
            monkeypatch,
            target_alt=[20.0, 20.0],
            target_az=[100.0, 100.0],
            sun_alt=[-20.0, -20.0],
        )
        forecast = openmeteo.HourlyForecast(
            times=[
                datetime(2024, 1, 1, 0, 0, tzinfo=timezone.utc),
                datetime(2024, 1, 1, 0, 1, tzinfo=timezone.utc),
            ],
            cloud_cover_pct=[90.0, 95.0],
            precipitation_probability_pct=[0.0, 0.0],
            weather_code=[3, 3],
        )
        moment = visibility.find_next_viewing_window(
            "mars", LOCATION, weather_forecast=forecast
        )
        assert moment is None

    def test_samples_outside_forecast_range_are_not_excluded(self, monkeypatch):
        """Sample times with no forecast coverage should not be filtered out."""
        _patch_astronomy(
            monkeypatch,
            target_alt=[20.0, 20.0],
            target_az=[100.0, 100.0],
            sun_alt=[-20.0, -20.0],
        )
        # The forecast only covers a time range well before the samples.
        forecast = openmeteo.HourlyForecast(
            times=[datetime(2020, 1, 1, tzinfo=timezone.utc)],
            cloud_cover_pct=[100.0],
            precipitation_probability_pct=[0.0],
            weather_code=[3],
        )
        moment = visibility.find_next_viewing_window(
            "mars", LOCATION, weather_forecast=forecast
        )
        assert moment is not None
        assert moment.cloud_cover_pct is None
        assert moment.weather_description is None

    def test_without_forecast_ignores_cloud_cover(self, monkeypatch):
        """Omitting ``weather_forecast`` should preserve prior (non-weather) behaviour."""
        _patch_astronomy(
            monkeypatch,
            target_alt=[20.0],
            target_az=[100.0],
            sun_alt=[-20.0],
        )
        moment = visibility.find_next_viewing_window("mars", LOCATION)
        assert moment is not None
        assert moment.cloud_cover_pct is None
        assert moment.weather_description is None
