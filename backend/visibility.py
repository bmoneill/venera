"""When-to-view recommendation engine.

Given a celestial object and an observer's resolved location, this module
searches a bounded future time window for moments when the object will be
in "clear view", as defined in :mod:`backend.visibility_rules`. It can
report the soonest such moment, the most favorable one, or both.

Objects that need binoculars or a telescope are searched for in the same
way, and each moment says what equipment is needed.

This module has no FastAPI/HTTP dependencies. The ``/api/viewrec`` router
in :mod:`backend.viewrec` is responsible for translating its exceptions
into HTTP responses.
"""

from dataclasses import dataclass
from datetime import datetime
from functools import cached_property
from typing import Any, NamedTuple, Optional

import numpy as np
from skyfield.api import Star, wgs84

from . import astronomy, moons, openmeteo
from .catalog import NAMED_STARS, SOLAR_SYSTEM_BODIES
from .geodata import ResolvedLocation
from .magnitudes import SUN_MAGNITUDE_AT_1AU, apparent_magnitude
from .openmeteo import HourlyForecast
from .visibility_rules import (
    MAX_SUN_ALTITUDE_FAINT_DEGREES,
    MIN_ALTITUDE_DEGREES,
    Equipment,
    clear_view_mask,
    cloud_cover_mask,
    dark_sky_mask,
    required_equipment,
)

# ---------------------------------------------------------------------------
# Search window
# ---------------------------------------------------------------------------

#: How far into the future to search, and at what resolution, by default.
DEFAULT_SEARCH_WINDOW_DAYS: float = 14.0
DEFAULT_STEP_MINUTES: float = 5.0

#: Minimum altitude (degrees) of the moments that a search returns.
MIN_OBJECT_ALTITUDE_DEGREES: float = MIN_ALTITUDE_DEGREES

#: Safety cap on the number of sampled time points, regardless of the
#: requested window/step, to bound computation time per request.
MAX_SAMPLE_POINTS: int = 20_000


class UnknownObjectError(Exception):
    """Raised when the requested celestial object is not in the catalog."""


@dataclass(frozen=True)
class ViewingMoment:
    """A single moment at which a celestial object is in clear view.

    Attributes:
        time: The UTC datetime of the moment.
        altitude_degrees: The object's altitude above the horizon.
        azimuth_degrees: The object's azimuth (compass bearing).
        sun_altitude_degrees: The Sun's altitude at that same moment.
        cloud_cover_pct: The forecast total cloud cover, as a percentage,
            if a forecast covers the moment.
        weather_description: A short description of the forecast sky
            conditions, if a forecast covers the moment.
        equipment: The least equipment needed to see the object, or
            ``None`` for the Sun.
    """

    time: datetime
    altitude_degrees: float
    azimuth_degrees: float
    sun_altitude_degrees: float
    cloud_cover_pct: Optional[float] = None
    weather_description: Optional[str] = None
    equipment: Optional[Equipment] = None


class ViewingMoments(NamedTuple):
    """The moments worth reporting from one search window.

    Attributes:
        soonest: The first moment in clear view, or ``None`` if there is
            none in the window.
        best: The moment in clear view at which the object is highest, or
            ``None`` if there is none in the window. See
            :func:`find_viewing_moments` for how daylight is treated.
    """

    soonest: Optional[ViewingMoment]
    best: Optional[ViewingMoment]


@dataclass(frozen=True)
class SkySample:
    """The parts of a sampled sky that are the same for every object.

    Computing these takes longer than observing an object, so callers that
    look for several objects should share one sample.

    Attributes:
        times: The Skyfield time array that was sampled.
        observer_at_times: The observer's Skyfield position at ``times``.
        sun_altitude_degrees: The Sun's altitude at each time.
        sun_azimuth_degrees: The Sun's azimuth at each time.
    """

    times: Any
    observer_at_times: Any
    sun_altitude_degrees: np.ndarray
    sun_azimuth_degrees: np.ndarray

    @cached_property
    def timestamps(self) -> np.ndarray:
        """The sampled times, as POSIX timestamps in seconds."""
        return _timestamps(self.times.utc_datetime())


@dataclass(frozen=True)
class _ObjectSample:
    """An object's position and brightness at each time of a sky sample.

    Attributes:
        key: Lowercase name of the object.
        altitude_degrees: The object's altitude at each time.
        azimuth_degrees: The object's azimuth at each time.
        magnitude: The object's apparent magnitude at each time.
    """

    key: str
    altitude_degrees: np.ndarray
    azimuth_degrees: np.ndarray
    magnitude: np.ndarray


def _resolve_target(key: str) -> tuple[object, str]:
    """Resolve a lowercase object key to a Skyfield-observable target.

    Args:
        key: Lowercase, stripped celestial object name.

    Returns:
        A tuple of ``(target, type_label)`` where ``target`` is either a
        solar-system body from the loaded ephemeris, a :class:`Star` built
        from the static named-star catalog, or a planetary moon's
        approximated position (see :mod:`backend.moons`).

    Raises:
        UnknownObjectError: If ``key`` is not a recognised object.
    """
    if key in SOLAR_SYSTEM_BODIES:
        bsp_name, type_label = SOLAR_SYSTEM_BODIES[key]
        return astronomy.eph[bsp_name], type_label
    if key in NAMED_STARS:
        ra_hours, dec_degrees, _distance_ly = NAMED_STARS[key]
        return Star(ra_hours=ra_hours, dec_degrees=dec_degrees), "Star"
    if key in moons.MOONS:
        return moons.moon_target(key), "Natural Satellite"
    raise UnknownObjectError(f"Celestial object '{key}' not found.")


def _timestamps(moments: Any) -> np.ndarray:
    """Convert datetimes to POSIX timestamps.

    Args:
        moments: An iterable of timezone-aware datetimes.

    Returns:
        An array of timestamps, in seconds.
    """
    return np.array([moment.timestamp() for moment in moments], dtype=float)


def sample_sky(
    location: ResolvedLocation,
    search_window_days: float = DEFAULT_SEARCH_WINDOW_DAYS,
    step_minutes: float = DEFAULT_STEP_MINUTES,
) -> SkySample:
    """Sample the observer's sky at regular intervals, starting now.

    Args:
        location: The observer's resolved location.
        search_window_days: How many days into the future to sample.
        step_minutes: The sampling resolution, in minutes.

    Returns:
        The :class:`SkySample` for the window.
    """
    earth = astronomy.eph["earth"]
    sun = astronomy.eph["sun"]
    observer = earth + wgs84.latlon(location.latitude, location.longitude)

    t0 = astronomy.ts.now()
    num_points = min(
        MAX_SAMPLE_POINTS,
        max(2, int((search_window_days * 24 * 60) / step_minutes) + 1),
    )
    t1 = astronomy.ts.tt_jd(t0.tt + search_window_days)
    times = astronomy.ts.linspace(t0, t1, num_points)

    observer_at_times = observer.at(times)
    sun_alt, sun_az, _ = observer_at_times.observe(sun).apparent().altaz()

    return SkySample(
        times=times,
        observer_at_times=observer_at_times,
        sun_altitude_degrees=np.asarray(sun_alt.degrees),
        sun_azimuth_degrees=np.asarray(sun_az.degrees),
    )


def _forecast_mask(sky: SkySample, forecast: HourlyForecast) -> np.ndarray:
    """Check which samples have a clear enough sky in the forecast.

    Each sample uses the forecast hour nearest to it, in the same way as
    :meth:`~backend.openmeteo.HourlyForecast.cloud_cover_at`. Samples
    outside the forecast's coverage are treated as acceptable, since there
    is no data to judge them by.

    Args:
        sky: The sampled sky.
        forecast: The hourly cloud-cover forecast to consult.

    Returns:
        A boolean array, ``True`` where the cloud cover is acceptable.
    """
    samples = sky.timestamps
    if not forecast.times:
        return np.ones(samples.shape, dtype=bool)
    hours = _timestamps(forecast.times)

    after = np.clip(np.searchsorted(hours, samples), 0, len(hours) - 1)
    before = np.maximum(after - 1, 0)
    nearest = np.where(samples - hours[before] <= hours[after] - samples, before, after)
    covered = (samples >= hours[0]) & (samples <= hours[-1])
    cloud_cover_pct = np.asarray(forecast.cloud_cover_pct, dtype=float)
    return cloud_cover_mask(np.where(covered, cloud_cover_pct[nearest], np.nan))


def _observe(key: str, sky: SkySample) -> _ObjectSample:
    """Sample an object's position and brightness over a sampled sky.

    Args:
        key: Lowercase, stripped celestial object name.
        sky: The sampled sky.

    Returns:
        The :class:`_ObjectSample` at the times of ``sky``.

    Raises:
        UnknownObjectError: If ``key`` is not a recognised object.
    """
    target, _type_label = _resolve_target(key)
    magnitude: Any
    if key == "sun":
        altitude, azimuth = sky.sun_altitude_degrees, sky.sun_azimuth_degrees
        magnitude = SUN_MAGNITUDE_AT_1AU
    else:
        apparent = sky.observer_at_times.observe(target).apparent()
        target_alt, target_az, _ = apparent.altaz()
        altitude = np.asarray(target_alt.degrees)
        azimuth = np.asarray(target_az.degrees)
        magnitude = apparent_magnitude(key, apparent, astronomy.eph["sun"])
    return _ObjectSample(
        key, altitude, azimuth, np.broadcast_to(magnitude, altitude.shape)
    )


def _weather_fields(
    moment_time: datetime, weather_forecast: Optional[HourlyForecast]
) -> tuple[Optional[float], Optional[str]]:
    """Look up the cloud cover and weather description for a moment.

    Args:
        moment_time: The UTC moment to look up.
        weather_forecast: An optional hourly cloud-cover forecast. If
            ``None``, both returned values are ``None``.

    Returns:
        A tuple of ``(cloud_cover_pct, weather_description)``, both
        ``None`` if no forecast was supplied or it has no data covering
        ``moment_time``.
    """
    if weather_forecast is None:
        return None, None
    cloud_cover_pct = weather_forecast.cloud_cover_at(moment_time)
    weather_description: Optional[str] = None
    weather_code = weather_forecast.weather_code_at(moment_time)
    if weather_code is not None:
        weather_description = openmeteo.describe_weather_code(weather_code)
    return cloud_cover_pct, weather_description


def _moment_at(
    index: int,
    sample: _ObjectSample,
    sky: SkySample,
    weather_forecast: Optional[HourlyForecast],
) -> ViewingMoment:
    """Describe one of the sampled moments.

    Args:
        index: The index of the moment in the samples.
        sample: The sampled object.
        sky: The sampled sky.
        weather_forecast: An optional hourly cloud-cover forecast.

    Returns:
        The :class:`ViewingMoment` for the object.
    """
    moment_time = sky.times[index].utc_datetime()
    cloud_cover_pct, weather_description = _weather_fields(
        moment_time, weather_forecast
    )
    return ViewingMoment(
        time=moment_time,
        altitude_degrees=round(float(sample.altitude_degrees[index]), 2),
        azimuth_degrees=round(float(sample.azimuth_degrees[index]), 2),
        sun_altitude_degrees=round(float(sky.sun_altitude_degrees[index]), 2),
        cloud_cover_pct=cloud_cover_pct,
        weather_description=weather_description,
        equipment=required_equipment(sample.key, float(sample.magnitude[index])),
    )


def find_viewing_moments(
    name: str,
    sky: SkySample,
    weather_forecast: Optional[HourlyForecast] = None,
) -> ViewingMoments:
    """Find the soonest and the best time to see an object.

    Both come from the same sampled sky, out of the moments at which the
    object is in clear view (see :mod:`backend.visibility_rules`).

    The best moment is the one with the greatest altitude in a fully dark
    sky, since even objects bright enough for twilight or daylight are
    easier to see then. If there is no such moment, twilight comes next,
    and daylight last.

    When ``weather_forecast`` is supplied, moments that are forecast to be
    too cloudy are left out. Sample times outside the forecast's coverage
    are not left out on cloud-cover grounds (there is simply no data to
    judge them by).

    Args:
        name: Case-insensitive object name (e.g. ``"Mars"``, ``"Sirius"``).
        sky: The observer's sampled sky (see :func:`sample_sky`).
        weather_forecast: An optional hourly cloud-cover forecast for the
            observer's location.

    Returns:
        The :class:`ViewingMoments` found in the sampled window.

    Raises:
        UnknownObjectError: If ``name`` is not a recognised celestial
            object.
    """
    sample = _observe(name.strip().lower(), sky)
    sun_altitude = sky.sun_altitude_degrees

    mask = clear_view_mask(
        sample.key,
        (sample.altitude_degrees, sample.azimuth_degrees),
        (sun_altitude, sky.sun_azimuth_degrees),
        sample.magnitude,
    )
    if weather_forecast is not None:
        mask = mask & _forecast_mask(sky, weather_forecast)
    if not mask.any():
        return ViewingMoments(soonest=None, best=None)

    fully_dark = mask & (sun_altitude <= MAX_SUN_ALTITUDE_FAINT_DEGREES)
    dark_enough = mask & dark_sky_mask(sun_altitude, sample.magnitude)
    preferred = next(m for m in (fully_dark, dark_enough, mask) if m.any())
    best_index = np.argmax(np.where(preferred, sample.altitude_degrees, -np.inf))
    return ViewingMoments(
        soonest=_moment_at(int(np.argmax(mask)), sample, sky, weather_forecast),
        best=_moment_at(int(best_index), sample, sky, weather_forecast),
    )


def find_next_viewing_window(
    name: str,
    location: ResolvedLocation,
    search_window_days: float = DEFAULT_SEARCH_WINDOW_DAYS,
    step_minutes: float = DEFAULT_STEP_MINUTES,
    weather_forecast: Optional[HourlyForecast] = None,
) -> Optional[ViewingMoment]:
    """Find the soonest time an object will be in clear view for an observer.

    Args:
        name: Case-insensitive object name (e.g. ``"Mars"``, ``"Sirius"``).
        location: The observer's resolved location.
        search_window_days: How many days into the future to search.
        step_minutes: The sampling resolution, in minutes.
        weather_forecast: An optional hourly cloud-cover forecast for
            ``location``, used to skip moments with an overcast sky.

    Returns:
        The soonest :class:`ViewingMoment` found by
        :func:`find_viewing_moments`, or ``None`` if there is none.

    Raises:
        UnknownObjectError: If ``name`` is not a recognised celestial
            object.
    """
    sky = sample_sky(location, search_window_days, step_minutes)
    return find_viewing_moments(name, sky, weather_forecast).soonest


def find_best_viewing_moment(
    name: str,
    location: ResolvedLocation,
    search_window_days: float = DEFAULT_SEARCH_WINDOW_DAYS,
    step_minutes: float = DEFAULT_STEP_MINUTES,
    weather_forecast: Optional[HourlyForecast] = None,
) -> Optional[ViewingMoment]:
    """Find the single best (highest-altitude) clear-view moment for an object.

    To look for several objects, call :func:`find_viewing_moments` with a
    shared sky instead.

    Args:
        name: Case-insensitive object name (e.g. ``"Mars"``, ``"Sirius"``).
        location: The observer's resolved location.
        search_window_days: How many days into the future to search.
        step_minutes: The sampling resolution, in minutes.
        weather_forecast: An optional hourly cloud-cover forecast for
            ``location``, used to skip moments with an overcast sky.

    Returns:
        The best :class:`ViewingMoment` found by
        :func:`find_viewing_moments`, or ``None`` if there is none.

    Raises:
        UnknownObjectError: If ``name`` is not a recognised celestial
            object.
    """
    sky = sample_sky(location, search_window_days, step_minutes)
    return find_viewing_moments(name, sky, weather_forecast).best
