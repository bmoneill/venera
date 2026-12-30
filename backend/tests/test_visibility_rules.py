"""Tests for the shared visibility rules (``backend.visibility_rules``)."""

import math
from datetime import datetime, timezone
from unittest.mock import MagicMock

import numpy as np
import pytest

from backend import search, visibility
from backend import visibility_rules as rules
from backend.moons import MOONS

NIGHT = -20.0


def _in_clear_view(key, altitude, sun_altitude, magnitude, separation=90.0):
    """Apply the rules with the object at ``separation`` in azimuth from the Sun."""
    return bool(
        rules.clear_view_mask(
            key, (altitude, separation), (sun_altitude, 0.0), magnitude
        )
    )


class TestRequiredEquipment:
    """Tests for :func:`rules.required_equipment`."""

    @pytest.mark.parametrize(
        ("key", "magnitude", "expected"),
        [
            ("sirius", -1.46, "naked_eye"),
            ("vega", rules.NAKED_EYE_LIMITING_MAGNITUDE, "naked_eye"),
            ("uranus", 5.4, "binoculars"),
            ("neptune", 7.8, "binoculars"),
            ("neptune", rules.BINOCULAR_LIMITING_MAGNITUDE, "binoculars"),
            ("pluto", 15.1, "telescope"),
            ("ganymede", 4.6, "binoculars"),
            ("titan", 8.4, "binoculars"),
            ("mimas", 12.9, "telescope"),
            ("sun", -26.7, None),
        ],
    )
    def test_equipment(self, key, magnitude, expected):
        assert rules.required_equipment(key, magnitude) == expected

    @pytest.mark.parametrize("key", MOONS)
    def test_moons_of_other_planets_are_never_naked_eye(self, key):
        assert rules.required_equipment(key, -5.0) == "binoculars"


@pytest.mark.parametrize(
    ("sun_altitude", "expected"),
    [(-12.0, "a dark sky"), (-11.9, "twilight"), (0.0, "twilight"), (0.1, "daylight")],
)
def test_describe_sky(sun_altitude, expected):
    """Tests for :func:`rules.describe_sky`."""
    assert rules.describe_sky(sun_altitude) == expected


class TestClearViewMask:
    """Tests for :func:`rules.clear_view_mask`."""

    def test_altitude_limit_is_inclusive(self):
        limit = rules.MIN_ALTITUDE_DEGREES
        assert _in_clear_view("mars", limit, NIGHT, 1.0)
        assert not _in_clear_view("mars", limit - 0.001, NIGHT, 1.0)

    @pytest.mark.parametrize(
        ("magnitude", "limit"),
        [
            (rules.BRIGHT_LIMITING_MAGNITUDE, rules.MAX_SUN_ALTITUDE_BRIGHT_DEGREES),
            (2.0, rules.MAX_SUN_ALTITUDE_FAINT_DEGREES),
            (8.4, rules.MAX_SUN_ALTITUDE_FAINT_DEGREES),
        ],
    )
    def test_darkness_needed_depends_on_magnitude(self, magnitude, limit):
        assert _in_clear_view("mars", 45.0, limit, magnitude)
        assert not _in_clear_view("mars", 45.0, limit + 0.001, magnitude)

    def test_sun_only_has_to_be_high_enough(self):
        limit = rules.MIN_ALTITUDE_DEGREES
        assert _in_clear_view("sun", limit, limit, -26.7, separation=0.0)
        assert not _in_clear_view("sun", 9.9, 9.9, -26.7, separation=0.0)

    @pytest.mark.parametrize(("key", "magnitude"), [("moon", -10.0), ("venus", -3.9)])
    def test_moon_and_venus_show_in_daylight(self, key, magnitude):
        assert _in_clear_view(key, 45.0, 45.0, magnitude)

    def test_not_in_daylight_close_to_the_sun(self):
        assert not _in_clear_view("moon", 45.0, 45.0, -4.5, separation=10.0)

    @pytest.mark.parametrize(
        ("key", "magnitude"), [("jupiter", -2.9), ("sirius", -1.46), ("titan", 8.4)]
    )
    def test_other_objects_do_not_show_in_daylight(self, key, magnitude):
        assert not _in_clear_view(key, 45.0, 45.0, magnitude)

    def test_accepts_arrays(self):
        """Each sample should use its own magnitude."""
        mask = rules.clear_view_mask(
            "mercury",
            (np.array([20.0, 20.0, 5.0]), np.zeros(3)),
            (np.array([-8.0, -8.0, -8.0]), np.zeros(3)),
            np.array([0.0, 3.0, 0.0]),
        )
        assert mask.tolist() == [True, False, False]


class TestCloudCoverMask:
    """Tests for :func:`rules.cloud_cover_mask`."""

    def test_limit_is_inclusive_and_unknown_is_acceptable(self):
        cover = np.array([0.0, rules.MAX_CLOUD_COVER_PERCENT, 50.1, math.nan])
        assert rules.cloud_cover_mask(cover).tolist() == [True, True, False, True]


class TestSearchAgreesWithWhenToView:
    """Search and When to View must agree about the same moment."""

    @pytest.mark.parametrize("altitude", [9.996, 10.0, 12.0, 15.0])
    @pytest.mark.parametrize("sun_altitude", [30.0, -5.999, -6.0, -8.0, -12.0])
    @pytest.mark.parametrize("cloud_cover", [None, 50.0, 50.1])
    @pytest.mark.parametrize(
        ("key", "magnitude"),
        [("sirius", -1.46), ("polaris", 1.98), ("mars", 0.71), ("venus", -4.14)],
    )
    def test_visible_now_means_next_time_is_now(
        self, monkeypatch, altitude, sun_altitude, cloud_cover, key, magnitude
    ):
        now = datetime(2024, 1, 1, tzinfo=timezone.utc)
        sky = visibility.SkySample(
            times=MagicMock(),
            observer_at_times=MagicMock(),
            sun_altitude_degrees=np.array([sun_altitude]),
            sun_azimuth_degrees=np.array([0.0]),
        )
        sky.times.utc_datetime.return_value = [now]
        sky.times.__getitem__.return_value.utc_datetime.return_value = now
        observed = sky.observer_at_times.observe.return_value.apparent.return_value
        observed.altaz.return_value = (
            MagicMock(degrees=np.array([altitude])),
            MagicMock(degrees=np.array([90.0])),
            None,
        )
        monkeypatch.setattr(visibility.astronomy, "eph", MagicMock())
        forecast = MagicMock(
            times=[] if cloud_cover is None else [now],
            cloud_cover_pct=[] if cloud_cover is None else [cloud_cover],
        )
        forecast.weather_code_at.return_value = None

        next_moment = visibility.find_viewing_moments(
            key, sky, weather_forecast=forecast
        ).soonest

        visible_now = search._is_currently_visible(
            key, (altitude, 90.0), (sun_altitude, 0.0), cloud_cover, magnitude
        )
        assert visible_now == (next_moment is not None)
