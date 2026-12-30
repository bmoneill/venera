"""Best-time-to-view recommendation engine.

Given a celestial object and an observer's resolved location, this module
searches a bounded future time window to find the soonest moment the
object will be in "clear view": comfortably above the horizon, with the
sky dark enough that the object is genuinely visible to the naked eye.

The Sun is a special case: since it can only be observed during
daylight, "clear view" for the Sun means it is well above the horizon,
rather than requiring a dark sky.

This module has no FastAPI/HTTP dependencies. The ``/api/viewrec`` router
in :mod:`backend.viewrec` is responsible for translating its exceptions
into HTTP responses.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Optional

import numpy as np
from skyfield.api import Star, wgs84

from . import astronomy, moons, openmeteo
from .geodata import ResolvedLocation
from .openmeteo import HourlyForecast
from .search import NAMED_STARS, SOLAR_SYSTEM_BODIES

# ---------------------------------------------------------------------------
# Visibility thresholds
# ---------------------------------------------------------------------------

#: Minimum altitude (degrees) above the horizon for an object to be
#: considered in "clear view". Objects lower than this are typically
#: obscured by horizon haze, trees, or buildings.
MIN_OBJECT_ALTITUDE_DEGREES: float = 15.0

#: Sun altitude (degrees) at or below which the sky is considered dark
#: enough for stargazing (roughly nautical twilight).
MAX_SUN_ALTITUDE_FOR_DARKNESS_DEGREES: float = -12.0

#: Minimum Sun altitude (degrees) for the Sun *itself* to be in clear view.
MIN_SUN_ALTITUDE_DEGREES: float = 10.0

#: Maximum total cloud cover (percentage) for the sky to be considered
#: clear enough for naked-eye viewing. Only applied when an
#: :class:`~backend.openmeteo.HourlyForecast` is supplied to
#: :func:`find_next_viewing_window`.
MAX_CLOUD_COVER_FOR_CLEAR_SKY_PERCENT: float = 50.0

#: How far into the future to search, and at what resolution, by default.
DEFAULT_SEARCH_WINDOW_DAYS: float = 14.0
DEFAULT_STEP_MINUTES: float = 5.0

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
    """

    time: datetime
    altitude_degrees: float
    azimuth_degrees: float
    sun_altitude_degrees: float
    cloud_cover_pct: Optional[float] = None
    weather_description: Optional[str] = None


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


def _cloud_cover_acceptable(forecast: HourlyForecast, when: datetime) -> bool:
    """Check whether the forecast cloud cover at ``when`` permits a clear view.

    Sample times outside the forecast's coverage are treated as
    acceptable, since there is no data to judge them by.

    Args:
        forecast: The hourly cloud-cover forecast to consult.
        when: The UTC moment to check.

    Returns:
        ``True`` if the cloud cover is unknown or at/below
        :data:`MAX_CLOUD_COVER_FOR_CLEAR_SKY_PERCENT`.
    """
    cloud_cover_pct = forecast.cloud_cover_at(when)
    if cloud_cover_pct is None:
        return True
    return cloud_cover_pct <= MAX_CLOUD_COVER_FOR_CLEAR_SKY_PERCENT


def _sample_target(
    key: str,
    location: ResolvedLocation,
    search_window_days: float,
    step_minutes: float,
) -> tuple[Any, np.ndarray, np.ndarray, np.ndarray]:
    """Sample a target's altitude/azimuth and the Sun's altitude over time.

    Args:
        key: Lowercase, stripped celestial object name.
        location: The observer's resolved location.
        search_window_days: How many days into the future to sample.
        step_minutes: The sampling resolution, in minutes.

    Returns:
        A tuple ``(times, target_alt_deg, target_az_deg, sun_alt_deg)``,
        where ``times`` is the Skyfield time array used for sampling and
        the remaining elements are equal-length NumPy arrays of degrees.

    Raises:
        UnknownObjectError: If ``key`` is not a recognised object.
    """
    target, _type_label = _resolve_target(key)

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

    target_alt, target_az, _ = observer_at_times.observe(target).apparent().altaz()
    sun_alt, _sun_az, _ = observer_at_times.observe(sun).apparent().altaz()

    return (
        times,
        np.asarray(target_alt.degrees),
        np.asarray(target_az.degrees),
        np.asarray(sun_alt.degrees),
    )


def _clear_view_mask(
    key: str, alt_deg: np.ndarray, sun_alt_deg: np.ndarray
) -> np.ndarray:
    """Build a boolean mask of samples satisfying the clear-view criteria.

    Args:
        key: Lowercase, stripped celestial object name.
        alt_deg: The target's sampled altitudes, in degrees.
        sun_alt_deg: The Sun's sampled altitudes, in degrees.

    Returns:
        A boolean array, ``True`` where the object is in clear view.
    """
    if key == "sun":
        return sun_alt_deg >= MIN_SUN_ALTITUDE_DEGREES
    return (alt_deg >= MIN_OBJECT_ALTITUDE_DEGREES) & (
        sun_alt_deg <= MAX_SUN_ALTITUDE_FOR_DARKNESS_DEGREES
    )


def _weather_mask(
    mask: np.ndarray, times: Any, weather_forecast: Optional[HourlyForecast]
) -> np.ndarray:
    """Narrow a clear-view mask further by forecast cloud cover, if supplied.

    Args:
        mask: The existing boolean clear-view mask.
        times: The Skyfield time array the mask was computed over.
        weather_forecast: An optional hourly cloud-cover forecast. If
            ``None``, ``mask`` is returned unchanged.

    Returns:
        A boolean array, ``True`` where the sample is both in clear view
        and (when a forecast is available) not overcast.
    """
    if weather_forecast is None:
        return mask
    cloud_ok = np.array(
        [
            _cloud_cover_acceptable(weather_forecast, times[i].utc_datetime())
            for i in range(len(mask))
        ]
    )
    return mask & cloud_ok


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


def find_next_viewing_window(
    name: str,
    location: ResolvedLocation,
    search_window_days: float = DEFAULT_SEARCH_WINDOW_DAYS,
    step_minutes: float = DEFAULT_STEP_MINUTES,
    weather_forecast: Optional[HourlyForecast] = None,
) -> Optional[ViewingMoment]:
    """Find the soonest time an object will be in clear view for an observer.

    Samples the sky at regular intervals over the requested window,
    starting now, and returns the first moment at which the object clears
    :data:`MIN_OBJECT_ALTITUDE_DEGREES` while the sky is dark enough (Sun
    at or below :data:`MAX_SUN_ALTITUDE_FOR_DARKNESS_DEGREES`). The Sun
    itself is treated specially: it is "in clear view" once it rises
    above :data:`MIN_SUN_ALTITUDE_DEGREES`, since it can only be observed
    during daylight.

    When ``weather_forecast`` is supplied, moments where the forecast
    cloud cover exceeds :data:`MAX_CLOUD_COVER_FOR_CLEAR_SKY_PERCENT` are
    also excluded, since clouds would obscure the object regardless of
    its position in the sky. Sample times outside the forecast's
    coverage are not excluded on cloud-cover grounds (there is simply no
    data to judge them by).

    Args:
        name: Case-insensitive object name (e.g. ``"Mars"``, ``"Sirius"``).
        location: The observer's resolved location.
        search_window_days: How many days into the future to search.
        step_minutes: The sampling resolution, in minutes.
        weather_forecast: An optional hourly cloud-cover forecast for
            ``location``, used to skip moments with an overcast sky.

    Returns:
        The soonest :class:`ViewingMoment` satisfying the visibility
        criteria, or ``None`` if no such moment is found within the
        search window.

    Raises:
        UnknownObjectError: If ``name`` is not a recognised celestial
            object.
    """
    key = name.strip().lower()
    times, alt_deg, az_deg, sun_alt_deg = _sample_target(
        key, location, search_window_days, step_minutes
    )

    mask = _clear_view_mask(key, alt_deg, sun_alt_deg)
    mask = _weather_mask(mask, times, weather_forecast)

    indices = np.nonzero(mask)[0]
    if indices.size == 0:
        return None

    idx = int(indices[0])
    moment_time = times[idx].utc_datetime()
    cloud_cover_pct, weather_description = _weather_fields(
        moment_time, weather_forecast
    )

    return ViewingMoment(
        time=moment_time,
        altitude_degrees=round(float(alt_deg[idx]), 2),
        azimuth_degrees=round(float(az_deg[idx]), 2),
        sun_altitude_degrees=round(float(sun_alt_deg[idx]), 2),
        cloud_cover_pct=cloud_cover_pct,
        weather_description=weather_description,
    )


def find_best_viewing_moment(
    name: str,
    location: ResolvedLocation,
    search_window_days: float = DEFAULT_SEARCH_WINDOW_DAYS,
    step_minutes: float = DEFAULT_STEP_MINUTES,
    weather_forecast: Optional[HourlyForecast] = None,
) -> Optional[ViewingMoment]:
    """Find the single best (highest-altitude) clear-view moment for an object.

    Unlike :func:`find_next_viewing_window`, which returns the *soonest*
    qualifying moment, this returns the moment with the greatest altitude
    among all qualifying samples in the window. This is intended for
    calendar-style "best night to view X this month" summaries (see
    :mod:`backend.calendar_events`), where the soonest moment is less
    useful than the most favorable one.

    When ``weather_forecast`` is supplied, moments where the forecast
    cloud cover exceeds :data:`MAX_CLOUD_COVER_FOR_CLEAR_SKY_PERCENT` are
    excluded from consideration, the same as in
    :func:`find_next_viewing_window`.

    Args:
        name: Case-insensitive object name (e.g. ``"Mars"``, ``"Sirius"``).
        location: The observer's resolved location.
        search_window_days: How many days into the future to search.
        step_minutes: The sampling resolution, in minutes.
        weather_forecast: An optional hourly cloud-cover forecast for
            ``location``, used to skip moments with an overcast sky.

    Returns:
        The best :class:`ViewingMoment` satisfying the visibility
        criteria, or ``None`` if no such moment is found within the
        search window.

    Raises:
        UnknownObjectError: If ``name`` is not a recognised celestial
            object.
    """
    key = name.strip().lower()
    times, alt_deg, az_deg, sun_alt_deg = _sample_target(
        key, location, search_window_days, step_minutes
    )

    mask = _clear_view_mask(key, alt_deg, sun_alt_deg)
    mask = _weather_mask(mask, times, weather_forecast)

    indices = np.nonzero(mask)[0]
    if indices.size == 0:
        return None

    idx = int(indices[np.argmax(alt_deg[indices])])
    moment_time = times[idx].utc_datetime()
    cloud_cover_pct, weather_description = _weather_fields(
        moment_time, weather_forecast
    )

    return ViewingMoment(
        time=moment_time,
        altitude_degrees=round(float(alt_deg[idx]), 2),
        azimuth_degrees=round(float(az_deg[idx]), 2),
        sun_altitude_degrees=round(float(sun_alt_deg[idx]), 2),
        cloud_cover_pct=cloud_cover_pct,
        weather_description=weather_description,
    )
