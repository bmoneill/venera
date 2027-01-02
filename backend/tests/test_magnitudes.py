"""Tests for backend.magnitudes apparent-magnitude estimation."""

from unittest.mock import MagicMock

import numpy as np
import pytest

from backend import magnitudes
from backend.catalog import NAMED_STARS
from backend.moons import MOONS


class TestSunMagnitude:
    """Tests for :func:`backend.magnitudes.sun_magnitude`."""

    def test_matches_constant_at_one_au(self):
        assert magnitudes.sun_magnitude(1.0) == pytest.approx(
            magnitudes.SUN_MAGNITUDE_AT_1AU
        )

    def test_fainter_when_farther_away(self):
        near = magnitudes.sun_magnitude(0.98)
        far = magnitudes.sun_magnitude(1.02)
        assert far > near


class TestMoonMagnitude:
    """Tests for :func:`backend.magnitudes.moon_magnitude`."""

    def test_brightest_at_full_moon(self):
        full = magnitudes.moon_magnitude(0.0)
        gibbous = magnitudes.moon_magnitude(45.0)
        assert full < gibbous

    def test_symmetric_around_zero_phase(self):
        assert magnitudes.moon_magnitude(30.0) == pytest.approx(
            magnitudes.moon_magnitude(-30.0)
        )

    def test_approximately_matches_known_full_moon_value(self):
        """The classic literature value for a full Moon is about -12.7."""
        assert magnitudes.moon_magnitude(0.0) == pytest.approx(-12.73, abs=0.01)


class TestPlanetMagnitude:
    """Tests for :func:`backend.magnitudes.planet_magnitude`."""

    def test_uses_the_mean_when_skyfield_does_not_know_the_target(self):
        fake_apparent = MagicMock()
        fake_apparent.target = "not-a-real-target"
        assert magnitudes.planet_magnitude("neptune", fake_apparent) == pytest.approx(
            magnitudes.MEAN_PLANET_MAGNITUDES["neptune"]
        )

    def test_uses_the_mean_only_for_times_without_a_magnitude(self, monkeypatch):
        """Skyfield returns NaN for some positions of Saturn."""
        monkeypatch.setattr(
            magnitudes,
            "planetary_magnitude",
            MagicMock(return_value=np.array([1.0, np.nan])),
        )
        values = magnitudes.planet_magnitude("saturn", MagicMock())
        assert values.tolist() == [1.0, magnitudes.MEAN_PLANET_MAGNITUDES["saturn"]]


class TestApparentMagnitude:
    """Tests for :func:`backend.magnitudes.apparent_magnitude`."""

    @pytest.mark.parametrize(
        ("key", "expected"), [("sirius", -1.46), ("titan", 8.4), ("pluto", 15.1)]
    )
    def test_fixed_magnitudes_need_no_position(self, key, expected):
        assert magnitudes.apparent_magnitude(key, None, None) == expected

    def test_moon_depends_on_its_phase(self):
        apparent = MagicMock()
        apparent.phase_angle.return_value.degrees = np.array([0.0, 90.0])
        full, quarter = magnitudes.apparent_magnitude("moon", apparent, MagicMock())
        assert full == pytest.approx(-12.73)
        assert quarter > full


class TestStaticCatalogsCoverAllCatalogObjects:
    """Guards against the magnitude catalogs drifting out of sync."""

    def test_named_star_magnitudes_cover_all_named_stars(self):
        missing = sorted(set(NAMED_STARS) - set(magnitudes.NAMED_STAR_MAGNITUDES))
        assert missing == []

    def test_static_magnitudes_cover_all_moons(self):
        missing = sorted(set(MOONS) - set(magnitudes.STATIC_MAGNITUDES))
        assert missing == []

    def test_static_magnitudes_includes_pluto(self):
        assert "pluto" in magnitudes.STATIC_MAGNITUDES
