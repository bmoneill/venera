"""Search router — look up a celestial object by name and return its
position (RA/Dec, altitude/azimuth, and distance) as seen from a
user-supplied observer location.
"""

import math
from datetime import datetime, timezone
from typing import Any, Optional, cast

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from skyfield.api import Star, wgs84

from . import astronomy, compass, geodata, magnitudes, moons, openmeteo
from .catalog import NAMED_STARS, SOLAR_SYSTEM_BODIES
from .ephemeris import require_ephemeris
from .geodata import ResolvedLocation
from .location import resolve_location
from .visibility_rules import (
    Equipment,
    clear_view_mask,
    cloud_cover_mask,
    required_equipment,
)

#: Days of cloud forecast to request. The first day ends at 23:00 UTC, so one
#: day would leave the last hour before midnight without data.
_CLOUD_FORECAST_DAYS: int = 2

# ---------------------------------------------------------------------------
# Response schema
# ---------------------------------------------------------------------------


class SearchResult(BaseModel):
    """Position of a matched celestial object as seen from a given location.

    ``visible`` means visible to the naked eye. It is always false for
    objects that need the ``equipment`` ``"binoculars"`` or ``"telescope"``.
    """

    name: str
    type: str
    ra_hours: float
    dec_degrees: float
    altitude_degrees: float
    azimuth_degrees: float
    distance_km: float
    location: str
    apparent_magnitude: float
    sun_altitude_degrees: float
    cloud_cover_pct: Optional[float] = None
    visible: bool
    equipment: Optional[Equipment] = None
    moon_separation_degrees: Optional[float] = None
    moon_direction: Optional[str] = None


class ObjectSuggestion(BaseModel):
    """A single celestial object suggestion for text-completion."""

    name: str
    type: str


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _current_cloud_cover_pct(location: ResolvedLocation) -> Optional[float]:
    """Best-effort lookup of the cloud cover at a location right now.

    Uses the hourly forecast, like :mod:`backend.viewrec`. The current
    conditions from Open-Meteo can differ from it, and then the two pages
    would disagree about whether an object is visible.

    Failures talking to the Open-Meteo API are swallowed here rather than
    propagated, so a visibility check still degrades gracefully without
    cloud data.

    Args:
        location: The observer's resolved location.

    Returns:
        The cloud cover percentage forecast for the nearest hour, or
        ``None`` if it could not be retrieved.
    """
    try:
        forecast = openmeteo.fetch_hourly_forecast(
            location.latitude, location.longitude, days=_CLOUD_FORECAST_DAYS
        )
    except openmeteo.WeatherServiceError:
        return None
    return forecast.cloud_cover_at(datetime.now(timezone.utc))


def _sun_altaz_degrees(observer: Any, t: Any) -> tuple[float, float]:
    """Compute the Sun's current altitude and azimuth for an observer.

    Args:
        observer: A Skyfield topocentric observer (Earth plus a
            ``wgs84.latlon`` offset).
        t: The Skyfield time at which to compute the Sun's position.

    Returns:
        A tuple of ``(altitude_degrees, azimuth_degrees)`` for the Sun.
    """
    sun_apparent = observer.at(t).observe(astronomy.eph["sun"]).apparent()
    sun_alt, sun_az, _sun_distance = sun_apparent.altaz()
    return cast(float, sun_alt.degrees), cast(float, sun_az.degrees)


def _moon_radec(observer, t) -> tuple[float, float]:
    """Compute the Moon's current Right Ascension and Declination.

    Args:
        observer: A Skyfield topocentric observer (Earth plus a
            ``wgs84.latlon`` offset).
        t: The Skyfield time at which to compute the Moon's position.

    Returns:
        A tuple of ``(ra_hours, dec_degrees)`` for the Moon's apparent
        position as seen by ``observer``.
    """
    moon_apparent = observer.at(t).observe(astronomy.eph["moon"]).apparent()
    moon_ra, moon_dec, _moon_distance = moon_apparent.radec()
    return cast(float, moon_ra.hours), cast(float, moon_dec.degrees)


def _moon_relative_position(
    observer, t, ra_hours: float, dec_degrees: float
) -> tuple[float, str]:
    """Describe an object's position relative to the Moon.

    Args:
        observer: A Skyfield topocentric observer (Earth plus a
            ``wgs84.latlon`` offset).
        t: The Skyfield time at which to compute the Moon's position.
        ra_hours: The object's Right Ascension, in hours.
        dec_degrees: The object's Declination, in degrees.

    Returns:
        A tuple of ``(separation_degrees, direction)``, where
        ``direction`` is one of the eight compass points (e.g.
        ``"NE"``) describing which way the object lies from the Moon.
    """
    moon_ra_hours, moon_dec_degrees = _moon_radec(observer, t)
    separation_degrees = round(
        compass.angular_separation_degrees(
            moon_ra_hours, moon_dec_degrees, ra_hours, dec_degrees
        ),
        2,
    )
    bearing = compass.bearing_degrees(
        moon_ra_hours, moon_dec_degrees, ra_hours, dec_degrees
    )
    return separation_degrees, compass.compass_direction(bearing)


def _is_currently_visible(
    key: str,
    altaz_degrees: tuple[float, float],
    sun_altaz_degrees: tuple[float, float],
    cloud_cover_pct: Optional[float],
    magnitude: float,
) -> bool:
    """Decide whether an object is visible to the naked eye right now.

    The object must be in clear view, by the rules that When to View also
    uses (see :mod:`backend.visibility_rules`), and must not need any
    equipment. A missing cloud cover (see
    :func:`_current_cloud_cover_pct`) is treated as acceptable, since
    there's simply no data to judge it by.

    Args:
        key: Lowercase name of the object.
        altaz_degrees: The object's altitude and azimuth, in degrees.
        sun_altaz_degrees: The Sun's altitude and azimuth, in degrees.
        cloud_cover_pct: The current cloud cover percentage, or
            ``None`` if unavailable.
        magnitude: The object's current apparent magnitude.

    Returns:
        ``True`` if the object satisfies every visibility condition.
    """
    in_clear_view = clear_view_mask(
        key, altaz_degrees, sun_altaz_degrees, magnitude
    ) & cloud_cover_mask(math.nan if cloud_cover_pct is None else cloud_cover_pct)
    equipment = required_equipment(key, magnitude)
    return bool(in_clear_view) and equipment in (None, "naked_eye")


def _search_solar_system(key: str, location: ResolvedLocation) -> SearchResult:
    """Compute the apparent position of a solar system body for an observer.

    Uses the de421 ephemeris with a topocentric observer at the resolved
    latitude/longitude.

    Args:
        key: Lowercase name of the solar system body (must be in
            ``SOLAR_SYSTEM_BODIES``).
        location: The observer's resolved location.

    Returns:
        A :class:`SearchResult` with the body's current apparent position.
    """
    bsp_name, body_type = SOLAR_SYSTEM_BODIES[key]
    t = astronomy.ts.now()
    earth = astronomy.eph["earth"]
    observer = earth + wgs84.latlon(location.latitude, location.longitude)
    target = astronomy.eph[bsp_name]
    apparent = observer.at(t).observe(target).apparent()
    ra, dec, distance = apparent.radec()
    alt, az, _ = apparent.altaz()

    ra_hours = cast(float, ra.hours)
    dec_degrees = cast(float, dec.degrees)
    altaz_degrees = cast(float, alt.degrees), cast(float, az.degrees)
    magnitude = float(
        magnitudes.apparent_magnitude(key, apparent, astronomy.eph["sun"])
    )

    moon_separation_degrees: Optional[float] = None
    moon_direction: Optional[str] = None

    if key == "sun":
        # The Sun's own altitude *is* the relevant "sun altitude", and
        # its position relative to the Moon isn't meaningful to report.
        sun_altaz_degrees = altaz_degrees
    else:
        sun_altaz_degrees = _sun_altaz_degrees(observer, t)
    if key not in ("sun", "moon"):
        moon_separation_degrees, moon_direction = _moon_relative_position(
            observer, t, ra_hours, dec_degrees
        )

    cloud_cover_pct = _current_cloud_cover_pct(location)
    visible = _is_currently_visible(
        key, altaz_degrees, sun_altaz_degrees, cloud_cover_pct, magnitude
    )

    return SearchResult(
        name=key.capitalize(),
        type=body_type,
        ra_hours=round(ra_hours, 4),
        dec_degrees=round(dec_degrees, 4),
        altitude_degrees=round(altaz_degrees[0], 2),
        azimuth_degrees=round(altaz_degrees[1], 2),
        distance_km=round(cast(float, distance.km), 0),
        location=location.label,
        apparent_magnitude=round(magnitude, 2),
        sun_altitude_degrees=round(sun_altaz_degrees[0], 2),
        cloud_cover_pct=cloud_cover_pct,
        visible=visible,
        equipment=required_equipment(key, magnitude),
        moon_separation_degrees=moon_separation_degrees,
        moon_direction=moon_direction,
    )


def _search_named_star(key: str, location: ResolvedLocation) -> SearchResult:
    """Compute the apparent position of a catalog star for an observer.

    RA/Dec/distance are derived from the star's static catalog values;
    altitude and azimuth are computed for the resolved observer location
    and the current time.

    Args:
        key: Lowercase name of the star (must be in ``NAMED_STARS``).
        location: The observer's resolved location.

    Returns:
        A :class:`SearchResult` with the star's apparent position.
    """
    ra_hours, dec_degrees, distance_ly = NAMED_STARS[key]
    star = Star(ra_hours=ra_hours, dec_degrees=dec_degrees)
    t = astronomy.ts.now()
    earth = astronomy.eph["earth"]
    observer = earth + wgs84.latlon(location.latitude, location.longitude)
    apparent = observer.at(t).observe(star).apparent()
    ra, dec, _ = apparent.radec()
    alt, az, _ = apparent.altaz()

    ra_hours_result = cast(float, ra.hours)
    dec_degrees_result = cast(float, dec.degrees)
    altaz_degrees = cast(float, alt.degrees), cast(float, az.degrees)
    sun_altaz_degrees = _sun_altaz_degrees(observer, t)
    magnitude = magnitudes.NAMED_STAR_MAGNITUDES[key]
    cloud_cover_pct = _current_cloud_cover_pct(location)
    visible = _is_currently_visible(
        key, altaz_degrees, sun_altaz_degrees, cloud_cover_pct, magnitude
    )
    moon_separation_degrees, moon_direction = _moon_relative_position(
        observer, t, ra_hours_result, dec_degrees_result
    )

    return SearchResult(
        name=key.title(),
        type="Star",
        ra_hours=round(ra_hours_result, 4),
        dec_degrees=round(dec_degrees_result, 4),
        altitude_degrees=round(altaz_degrees[0], 2),
        azimuth_degrees=round(altaz_degrees[1], 2),
        distance_km=round(geodata.light_years_to_km(distance_ly), 0),
        location=location.label,
        apparent_magnitude=round(magnitude, 2),
        sun_altitude_degrees=round(sun_altaz_degrees[0], 2),
        cloud_cover_pct=cloud_cover_pct,
        visible=visible,
        equipment=required_equipment(key, magnitude),
        moon_separation_degrees=moon_separation_degrees,
        moon_direction=moon_direction,
    )


def _search_moon(key: str, location: ResolvedLocation) -> SearchResult:
    """Compute the apparent position of a Jupiter/Saturn moon for an observer.

    Combines the de421 ephemeris position of the parent planet with a
    two-body Keplerian approximation of the moon's offset from it (see
    :mod:`backend.moons` for the accuracy caveats of this approach).

    Args:
        key: Lowercase name of the moon (must be in ``moons.MOONS``).
        location: The observer's resolved location.

    Returns:
        A :class:`SearchResult` with the moon's current apparent position.
    """
    t = astronomy.ts.now()
    earth = astronomy.eph["earth"]
    observer = earth + wgs84.latlon(location.latitude, location.longitude)
    target = moons.moon_target(key)
    apparent = observer.at(t).observe(target).apparent()
    ra, dec, distance = apparent.radec()
    alt, az, _ = apparent.altaz()

    ra_hours = cast(float, ra.hours)
    dec_degrees = cast(float, dec.degrees)
    altaz_degrees = cast(float, alt.degrees), cast(float, az.degrees)
    sun_altaz_degrees = _sun_altaz_degrees(observer, t)
    magnitude = magnitudes.STATIC_MAGNITUDES[key]
    cloud_cover_pct = _current_cloud_cover_pct(location)
    visible = _is_currently_visible(
        key, altaz_degrees, sun_altaz_degrees, cloud_cover_pct, magnitude
    )
    moon_separation_degrees, moon_direction = _moon_relative_position(
        observer, t, ra_hours, dec_degrees
    )

    return SearchResult(
        name=key.capitalize(),
        type="Natural Satellite",
        ra_hours=round(ra_hours, 4),
        dec_degrees=round(dec_degrees, 4),
        altitude_degrees=round(altaz_degrees[0], 2),
        azimuth_degrees=round(altaz_degrees[1], 2),
        distance_km=round(cast(float, distance.km), 0),
        location=location.label,
        apparent_magnitude=round(magnitude, 2),
        sun_altitude_degrees=round(sun_altaz_degrees[0], 2),
        cloud_cover_pct=cloud_cover_pct,
        visible=visible,
        equipment=required_equipment(key, magnitude),
        moon_separation_degrees=moon_separation_degrees,
        moon_direction=moon_direction,
    )


def _suggest_objects(prefix: str, limit: int = 10) -> list[ObjectSuggestion]:
    """Suggest catalog objects (solar-system bodies and named stars) whose
    name starts with ``prefix``.

    Intended for text-completion in a search-as-you-type UI (e.g. the
    celestial object search dropdown). Matching is case-insensitive and
    based on the object's name only.

    Args:
        prefix: The partial object name typed by the user. A blank/
            whitespace-only prefix yields no suggestions.
        limit: Maximum number of suggestions to return.

    Returns:
        Matching objects as :class:`ObjectSuggestion` instances, sorted
        alphabetically by name and truncated to ``limit`` entries. Empty
        if ``prefix`` is blank or nothing matches.
    """
    text = prefix.strip().lower()
    if not text:
        return []

    matches: list[tuple[str, str]] = []
    for key, (_, body_type) in SOLAR_SYSTEM_BODIES.items():
        if key.startswith(text):
            matches.append((key.capitalize(), body_type))
    for key in NAMED_STARS:
        if key.startswith(text):
            matches.append((key.title(), "Star"))
    for key in moons.MOONS:
        if key.startswith(text):
            matches.append((key.capitalize(), "Natural Satellite"))

    matches.sort(key=lambda pair: pair[0])
    return [ObjectSuggestion(name=n, type=t) for n, t in matches[:limit]]


# ---------------------------------------------------------------------------
# Router
# ---------------------------------------------------------------------------

router = APIRouter(prefix="/api")


@router.get("/search/suggestions", response_model=list[ObjectSuggestion])
def suggest_objects(
    query: str = "",
    limit: int = Query(default=10, ge=1, le=50),
) -> list[ObjectSuggestion]:
    """Suggest celestial objects whose name starts with ``query``.

    Powers a search-as-you-type dropdown for the celestial object name
    field, drawing from ``SOLAR_SYSTEM_BODIES``, ``NAMED_STARS``, and
    ``moons.MOONS``.

    Args:
        query: The partial object name typed by the user. A blank query
            yields no suggestions.
        limit: Maximum number of suggestions to return (1-50).

    Returns:
        Matching objects as :class:`ObjectSuggestion` objects, sorted
        alphabetically by name.
    """
    return _suggest_objects(query, limit=limit)


@router.get(
    "/search", response_model=SearchResult, dependencies=[Depends(require_ephemeris)]
)
def search_object(
    name: str,
    coordinates: str,
) -> SearchResult:
    """Search for a celestial object and return its position for an observer.

    Solar-system bodies return their *current* apparent position as seen
    from the resolved observer location. Named stars return their catalog
    RA/Dec (adjusted for the observer's location) along with altitude and
    azimuth for that same location. Jupiter's and Saturn's major moons
    return an approximate current position (see :mod:`backend.moons`).

    The response also reports whether the object is currently visible
    to the naked eye (see :mod:`backend.visibility_rules`) and what
    equipment is needed to see it, along with the object's angular
    separation and compass direction relative to the Moon.

    Args:
        name: Case-insensitive object name (e.g. ``"Sirius"``, ``"Mars"``).
        coordinates: The observer's location — either raw ``"lat, lon"``
            coordinates or a municipality name (optionally qualified with
            a territory and/or country) resolved via the static
            municipality gazetteer.

    Returns:
        A :class:`SearchResult` containing name, type, RA, Dec, altitude,
        azimuth, distance, apparent magnitude, current visibility,
        equipment, and the object's position relative to the Moon, along
        with the resolved location label.

    Raises:
        HTTPException: 400/404/409 if ``coordinates`` cannot be resolved,
            or 404 if the celestial object is not in the catalog.
    """
    location = resolve_location(coordinates)

    key = name.strip().lower()
    if key in SOLAR_SYSTEM_BODIES:
        return _search_solar_system(key, location)
    if key in NAMED_STARS:
        return _search_named_star(key, location)
    if key in moons.MOONS:
        return _search_moon(key, location)
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"Celestial object '{name}' not found.",
    )
