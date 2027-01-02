"""Celestial-events calendar generator.

Given an observer's resolved location, this module computes a list of
notable celestial events over a bounded future window: Moon phase changes
(new moon, first quarter, full moon, last quarter) and the best clear-view
moment for each solar-system planet, Pluto included.

Uranus, Neptune and Pluto are listed even though most people need
binoculars or a telescope to see them. Their events say what equipment is
needed, so that nobody goes looking for them with the naked eye.

Calendars are expensive to compute, so results are cached for a short time
(see :mod:`backend.calendar_cache`), and only a few are computed at once.

This module has no FastAPI/HTTP dependencies. The ``/api/calendar`` router
in :mod:`backend.calendar_router` is responsible for translating its exceptions
into HTTP responses.
"""

import threading
from dataclasses import dataclass
from datetime import datetime
from typing import NamedTuple, Optional

from skyfield import almanac

from . import astronomy, openmeteo, visibility
from .calendar_cache import ExpiringCache
from .catalog import SOLAR_SYSTEM_BODIES
from .geodata import ResolvedLocation
from .openmeteo import HourlyForecast
from .visibility import ViewingMoment
from .visibility_rules import Equipment, describe_sky

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

#: How far into the future the calendar covers, by default.
DEFAULT_CALENDAR_WINDOW_DAYS: float = 30.0

#: Sampling resolution (minutes) used when scanning for each planet's best
#: clear-view moment within the calendar window. Coarser than
#: :data:`backend.visibility.DEFAULT_STEP_MINUTES` since a month-long scan
#: at 5-minute resolution would be needlessly expensive for a "best night"
#: summary.
CALENDAR_STEP_MINUTES: float = 15.0

#: Decimal places kept of the latitude and longitude when computing a
#: calendar. One place is about 11 km, which is close to the resolution of
#: the weather forecast and moves altitudes by less than 0.1 degrees.
LOCATION_DECIMALS: int = 1

#: How long a computed calendar may be reused, in seconds. The forecast in
#: it gets no older than this.
CACHE_LIFETIME_SECONDS: float = 30 * 60.0

#: The same, for a calendar computed while the forecast was unavailable.
#: This is short so that cloud cover comes back soon after the service does.
CACHE_LIFETIME_WITHOUT_FORECAST_SECONDS: float = 60.0

#: How often expired calendars are deleted from memory, in seconds.
CACHE_SWEEP_SECONDS: float = 5 * 60.0

#: Maximum number of calendars kept in memory.
CACHE_MAX_ENTRIES: int = 256

#: Maximum number of calendars computed at the same time. More would only
#: compete for the same CPU, and slow down all other requests.
MAX_CONCURRENT_COMPUTATIONS: int = 2

#: How long a request waits for its turn to compute a calendar, in seconds,
#: before it is turned away.
COMPUTATION_WAIT_SECONDS: float = 10.0

#: Human-readable names for the four Skyfield Moon-phase quarters, in
#: ``almanac.moon_phases`` integer order (0-3).
_MOON_PHASE_NAMES: tuple[str, str, str, str] = (
    "New Moon",
    "First Quarter",
    "Full Moon",
    "Last Quarter",
)

#: Solar-system bodies eligible for "best time to view" events. The Sun is
#: excluded (visible every day by definition) and the Moon is excluded
#: (its phases are reported separately, via :func:`moon_phase_events`).
CALENDAR_PLANETS: tuple[str, ...] = tuple(
    key for key in SOLAR_SYSTEM_BODIES if key not in ("sun", "moon")
)


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class EphemerisUnavailableError(Exception):
    """Raised when the shared Skyfield ephemeris/timescale is unavailable."""


class CalendarBusyError(Exception):
    """Raised when too many calendars are already being computed."""


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CalendarEvent:
    """A single notable celestial event within a calendar window.

    Attributes:
        time: The UTC datetime of the event.
        name: The celestial object involved (e.g. ``"Moon"``, ``"Mars"``).
        category: A short machine-readable event category (``"moon_phase"``
            or ``"best_view"``).
        title: A short, human-readable event title.
        description: A longer human-readable description.
        altitude_degrees: The object's altitude at ``time``, if applicable.
        azimuth_degrees: The object's azimuth at ``time``, if applicable.
        cloud_cover_pct: The forecast total cloud cover at ``time``, as a
            percentage, if a weather forecast was available.
        weather_description: A short human-readable description of the
            forecast sky conditions at ``time``, if available.
        equipment: The least equipment needed to see the object at
            ``time``, if applicable.
    """

    time: datetime
    name: str
    category: str
    title: str
    description: str
    altitude_degrees: Optional[float] = None
    azimuth_degrees: Optional[float] = None
    cloud_cover_pct: Optional[float] = None
    weather_description: Optional[str] = None
    equipment: Optional[Equipment] = None


class CalendarData(NamedTuple):
    """The computed part of a calendar, as kept in the cache.

    This leaves out the name of the location, which the events mention.
    Nearby places share an entry but must each see their own name, and the
    cache should not hold place names.

    Attributes:
        moon_phases: The Moon phase events.
        best_moments: The best clear-view moment of each planet that has
            one, as pairs of the planet's key and the moment.
    """

    moon_phases: tuple[CalendarEvent, ...]
    best_moments: tuple[tuple[str, ViewingMoment], ...]


_CACHE: ExpiringCache[CalendarData] = ExpiringCache(
    CACHE_MAX_ENTRIES, CACHE_SWEEP_SECONDS
)
_COMPUTATION_SLOTS = threading.BoundedSemaphore(MAX_CONCURRENT_COMPUTATIONS)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _require_ephemeris() -> None:
    """Raise if the shared Skyfield ephemeris/timescale has not been loaded.

    Raises:
        EphemerisUnavailableError: If ``astronomy.eph`` or ``astronomy.ts``
            is ``None``.
    """
    if astronomy.eph is None or astronomy.ts is None:
        raise EphemerisUnavailableError("The astronomical ephemeris is not available.")


def _fetch_weather_forecast(
    location: ResolvedLocation, window_days: float
) -> Optional[HourlyForecast]:
    """Best-effort fetch of an hourly cloud-cover forecast for a location.

    The calendar is still fully functional without weather data (it
    simply won't factor in cloud cover), so failures talking to the
    Open-Meteo API are swallowed here rather than propagated as an HTTP
    error. Open-Meteo's forecast horizon is shorter than the maximum
    calendar window, so events later in a long window may simply have no
    weather data attached.

    Args:
        location: The observer's resolved location.
        window_days: How many days the calendar covers.

    Returns:
        The :class:`~backend.openmeteo.HourlyForecast`, or ``None`` if it
        could not be retrieved.
    """
    try:
        return openmeteo.fetch_hourly_forecast(
            location.latitude, location.longitude, days=int(window_days) + 1
        )
    except openmeteo.WeatherServiceError:
        return None


# ---------------------------------------------------------------------------
# Event generators
# ---------------------------------------------------------------------------


def moon_phase_events(
    window_days: float = DEFAULT_CALENDAR_WINDOW_DAYS,
) -> list[CalendarEvent]:
    """Return Moon phase events within the next ``window_days``.

    Args:
        window_days: How many days into the future to search.

    Returns:
        A list of :class:`CalendarEvent` instances, one per phase change
        (new moon, first quarter, full moon, last quarter), in
        chronological order.

    Raises:
        EphemerisUnavailableError: If the Skyfield ephemeris is unavailable.
    """
    _require_ephemeris()

    t0 = astronomy.ts.now()
    end_tt = t0.tt + window_days
    if end_tt == t0.tt:
        # The window is too short to change a Julian date at float precision,
        # and Skyfield raises an error when the start and end times are equal.
        return []
    t1 = astronomy.ts.tt_jd(end_tt)
    times, phases = almanac.find_discrete(t0, t1, almanac.moon_phases(astronomy.eph))

    events: list[CalendarEvent] = []
    for t, phase in zip(times, phases):
        phase_name = _MOON_PHASE_NAMES[int(phase)]
        events.append(
            CalendarEvent(
                time=t.utc_datetime(),
                name="Moon",
                category="moon_phase",
                title=phase_name,
                description=f"The Moon is at its {phase_name} phase.",
            )
        )
    return events


def best_viewing_moments(
    location: ResolvedLocation,
    window_days: float = DEFAULT_CALENDAR_WINDOW_DAYS,
    step_minutes: float = CALENDAR_STEP_MINUTES,
    weather_forecast: Optional[HourlyForecast] = None,
) -> list[tuple[str, ViewingMoment]]:
    """Return the best clear-view moment for each planet.

    For every planet in :data:`CALENDAR_PLANETS`, this finds the single
    moment within the window at which it is highest in a dark sky (see
    :func:`backend.visibility.find_viewing_moments`). Planets that
    are never in clear view within the window are omitted entirely.

    Args:
        location: The observer's resolved location.
        window_days: How many days into the future to search.
        step_minutes: The sampling resolution, in minutes.
        weather_forecast: An optional hourly cloud-cover forecast for
            ``location``, used to prefer/annotate moments with clearer
            skies.

    Returns:
        A list of pairs of a planet's key and its best moment.

    Raises:
        EphemerisUnavailableError: If the Skyfield ephemeris is unavailable.
    """
    _require_ephemeris()

    sky = visibility.sample_sky(location, window_days, step_minutes)
    moments: list[tuple[str, ViewingMoment]] = []
    for key in CALENDAR_PLANETS:
        moment = visibility.find_viewing_moments(key, sky, weather_forecast).best
        if moment is not None:
            moments.append((key, moment))
    return moments


def best_viewing_event(
    key: str, moment: ViewingMoment, location: ResolvedLocation
) -> CalendarEvent:
    """Describe a planet's best clear-view moment as a calendar event.

    Args:
        key: Lowercase name of the planet.
        moment: The planet's best clear-view moment.
        location: The observer's resolved location.

    Returns:
        The :class:`CalendarEvent` for the moment.
    """
    display_name = key.capitalize()
    description = (
        f"{display_name} reaches its highest point in "
        f"{describe_sky(moment.sun_altitude_degrees)} "
        f"as seen from {location.label}."
    )
    if moment.equipment == "binoculars":
        description += " You will need binoculars to see it."
    elif moment.equipment == "telescope":
        description += " You will need a telescope to see it."
    if moment.weather_description is not None:
        description += f" Expected sky: {moment.weather_description.lower()}."
    return CalendarEvent(
        time=moment.time,
        name=display_name,
        category="best_view",
        title=f"Best time to view {display_name}",
        description=description,
        altitude_degrees=moment.altitude_degrees,
        azimuth_degrees=moment.azimuth_degrees,
        cloud_cover_pct=moment.cloud_cover_pct,
        weather_description=moment.weather_description,
        equipment=moment.equipment,
    )


def _calendar_data(
    location: ResolvedLocation, window_days: float, step_minutes: float
) -> CalendarData:
    """Return the computed part of a calendar, from the cache if possible.

    The calculation uses the rounded location. The result therefore does
    not depend on which of several nearby observers asked first, and the
    cache never holds anyone's exact coordinates.

    Args:
        location: The observer's resolved location.
        window_days: How many days into the future the calendar covers.
        step_minutes: The sampling resolution used for planet visibility.

    Returns:
        The :class:`CalendarData` for the rounded location.

    Raises:
        CalendarBusyError: If too many calendars are being computed.
        EphemerisUnavailableError: If the Skyfield ephemeris is unavailable.
    """
    rounded = ResolvedLocation(
        latitude=round(location.latitude, LOCATION_DECIMALS),
        longitude=round(location.longitude, LOCATION_DECIMALS),
        label="",
    )
    key = (rounded.latitude, rounded.longitude, window_days, step_minutes)
    data = _CACHE.get(key)
    if data is not None:
        return data

    # Fetched before taking a slot, so that a slow weather service does not
    # hold up calendars that are ready to be computed.
    weather_forecast = _fetch_weather_forecast(rounded, window_days)

    # pylint: disable-next=consider-using-with  # "with" cannot time out.
    if not _COMPUTATION_SLOTS.acquire(timeout=COMPUTATION_WAIT_SECONDS):
        raise CalendarBusyError("The calendar is busy. Please try again shortly.")
    try:
        # Another request may have computed the same calendar meanwhile.
        data = _CACHE.get(key)
        if data is None:
            data = CalendarData(
                moon_phases=tuple(moon_phase_events(window_days)),
                best_moments=tuple(
                    best_viewing_moments(
                        rounded,
                        window_days,
                        step_minutes,
                        weather_forecast=weather_forecast,
                    )
                ),
            )
            _CACHE.put(
                key,
                data,
                (
                    CACHE_LIFETIME_WITHOUT_FORECAST_SECONDS
                    if weather_forecast is None
                    else CACHE_LIFETIME_SECONDS
                ),
            )
    finally:
        _COMPUTATION_SLOTS.release()
    return data


def build_calendar(
    location: ResolvedLocation,
    window_days: float = DEFAULT_CALENDAR_WINDOW_DAYS,
    step_minutes: float = CALENDAR_STEP_MINUTES,
) -> list[CalendarEvent]:
    """Build the full, chronologically-sorted calendar for a location.

    Combines :func:`moon_phase_events` and :func:`best_viewing_moments`,
    layering in an Open-Meteo cloud-cover forecast (best-effort) for
    whichever portion of the window it covers. The result may be up to
    :data:`CACHE_LIFETIME_SECONDS` old.

    Args:
        location: The observer's resolved location.
        window_days: How many days into the future the calendar covers.
        step_minutes: The sampling resolution used for planet visibility.

    Returns:
        All notable events within the window, sorted by ``time``.

    Raises:
        CalendarBusyError: If too many calendars are being computed.
        EphemerisUnavailableError: If the Skyfield ephemeris is unavailable.
    """
    data = _calendar_data(location, window_days, step_minutes)
    events = list(data.moon_phases) + [
        best_viewing_event(key, moment, location) for key, moment in data.best_moments
    ]
    events.sort(key=lambda event: event.time)
    return events
