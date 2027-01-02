"""Viewing-recommendation router — suggest the soonest and the best time a
celestial object will be in clear view from a user-supplied observer
location.
"""

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel

from . import moons, openmeteo, visibility
from .catalog import NAMED_STARS, SOLAR_SYSTEM_BODIES
from .geodata import ResolvedLocation
from .location import resolve_location
from .visibility import ViewingMoment, ViewingMoments
from .visibility_rules import (
    MAX_SUN_ALTITUDE_FAINT_DEGREES,
    Equipment,
    describe_sky,
)

# ---------------------------------------------------------------------------
# Response schema
# ---------------------------------------------------------------------------


class ViewingRecommendation(BaseModel):
    """The soonest and best "clear view" moments for a celestial object.

    ``time`` and the fields after it, up to ``equipment``, describe the
    soonest moment. The ``best_*`` fields describe the moment when the
    object is best placed. All of them are ``None`` if the object will not
    be in clear view. ``equipment`` is also ``None`` for the Sun.
    """

    name: str
    type: str
    location: str
    visible: bool
    time: Optional[datetime] = None
    altitude_degrees: Optional[float] = None
    azimuth_degrees: Optional[float] = None
    sun_altitude_degrees: Optional[float] = None
    cloud_cover_pct: Optional[float] = None
    weather_description: Optional[str] = None
    equipment: Optional[Equipment] = None
    best_time: Optional[datetime] = None
    best_altitude_degrees: Optional[float] = None
    best_azimuth_degrees: Optional[float] = None
    search_window_days: float
    message: str


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _identify_object(name: str) -> tuple[str, str]:
    """Resolve a celestial object name to its canonical display name and type.

    Args:
        name: Case-insensitive object name (e.g. ``"Sirius"``, ``"Mars"``).

    Returns:
        A tuple of ``(display_name, type_label)``.

    Raises:
        HTTPException: 404 if the object is not in the catalog.
    """
    key = name.strip().lower()
    if key in SOLAR_SYSTEM_BODIES:
        return key.capitalize(), SOLAR_SYSTEM_BODIES[key][1]
    if key in NAMED_STARS:
        return key.title(), "Star"
    if key in moons.MOONS:
        return key.capitalize(), "Natural Satellite"
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"Celestial object '{name}' not found.",
    )


def _fetch_weather_forecast(
    location: ResolvedLocation, search_window_days: float
) -> Optional[openmeteo.HourlyForecast]:
    """Best-effort fetch of an hourly cloud-cover forecast for a location.

    The "When to View" algorithm is still fully functional without
    weather data (it simply won't factor in cloud cover), so failures
    talking to the Open-Meteo API are swallowed here rather than
    propagated as an HTTP error.

    Args:
        location: The observer's resolved location.
        search_window_days: How many days of forecast to request, capped
            at Open-Meteo's supported horizon.

    Returns:
        The :class:`~backend.openmeteo.HourlyForecast`, or ``None`` if it
        could not be retrieved.
    """
    try:
        return openmeteo.fetch_hourly_forecast(
            location.latitude,
            location.longitude,
            days=int(search_window_days) + 1,
        )
    except openmeteo.WeatherServiceError:
        return None


def _format_time(moment: ViewingMoment) -> str:
    """Format the time of a viewing moment for use in a message.

    Args:
        moment: The moment to describe.

    Returns:
        The time, along with a note if the sky will not be dark.
    """
    text = moment.time.strftime("%Y-%m-%d %H:%M UTC")
    if moment.sun_altitude_degrees > MAX_SUN_ALTITUDE_FAINT_DEGREES:
        text += f" (in {describe_sky(moment.sun_altitude_degrees)})"
    return text


def _viewing_advice(key: str, moment: ViewingMoment) -> str:
    """Say what the observer needs, beyond a clear sky, to see an object.

    Args:
        key: Lowercase name of the object.
        moment: The moment at which the object will be seen.

    Returns:
        A sentence with a leading space, or an empty string if there is
        nothing to add.
    """
    if key == "sun":
        return " Never look at the Sun without a certified solar filter."
    if moment.equipment == "binoculars":
        return " You will need binoculars."
    if moment.equipment == "telescope":
        return " You will need a telescope."
    return ""


def _build_message(
    key: str, location: ResolvedLocation, moments: ViewingMoments
) -> str:
    """Summarise when and how to see an object in plain English.

    Args:
        key: Lowercase name of the object.
        location: The observer's resolved location.
        moments: The viewing moments found, which must not be ``None``.

    Returns:
        The message to show to the user.
    """
    soonest, best = moments
    message = (
        f"Next in clear view from {location.label} at {_format_time(soonest)}."
        f"{_viewing_advice(key, soonest)}"
    )
    if soonest.weather_description is not None:
        message += f" Expected sky: {soonest.weather_description.lower()}."
    if best.time != soonest.time:
        message += (
            f" It will be best placed at {_format_time(best)}, "
            f"{best.altitude_degrees:.0f}° above the horizon."
        )
    return message


# ---------------------------------------------------------------------------
# Router
# ---------------------------------------------------------------------------

router = APIRouter(prefix="/api")


@router.get("/viewrec", response_model=ViewingRecommendation)
def recommend_viewing_time(
    name: str,
    coordinates: str,
) -> ViewingRecommendation:
    """Recommend the soonest time a celestial object will be in clear view.

    "Clear view" means the object is comfortably above the horizon and
    the sky is clear and dark enough for its brightness (see
    :mod:`backend.visibility_rules`). Objects that need binoculars or a
    telescope are included, and the response says so. The search covers
    the next :data:`backend.visibility.DEFAULT_SEARCH_WINDOW_DAYS` days.

    Args:
        name: Case-insensitive object name (e.g. ``"Sirius"``, ``"Mars"``).
        coordinates: The observer's location — either a municipality name
            (optionally qualified with a territory and/or country) or raw
            ``"lat, lon"`` coordinates.

    Returns:
        A :class:`ViewingRecommendation` describing the soonest and best
        matching moments, or indicating that none was found within the search
        window.

    Raises:
        HTTPException: 400/404/409 if ``coordinates`` cannot be resolved,
            or 404 if the celestial object is not in the catalog.
    """
    location = resolve_location(coordinates)
    display_name, type_label = _identify_object(name)

    weather_forecast = _fetch_weather_forecast(
        location, visibility.DEFAULT_SEARCH_WINDOW_DAYS
    )
    moments = visibility.find_viewing_moments(
        name, visibility.sample_sky(location), weather_forecast=weather_forecast
    )
    moment, best = moments

    if moment is None or best is None:
        return ViewingRecommendation(
            name=display_name,
            type=type_label,
            location=location.label,
            visible=False,
            search_window_days=visibility.DEFAULT_SEARCH_WINDOW_DAYS,
            message=(
                f"{display_name} will not be in clear view from "
                f"{location.label} within the next "
                f"{int(visibility.DEFAULT_SEARCH_WINDOW_DAYS)} days."
            ),
        )

    return ViewingRecommendation(
        name=display_name,
        type=type_label,
        location=location.label,
        visible=True,
        time=moment.time,
        altitude_degrees=moment.altitude_degrees,
        azimuth_degrees=moment.azimuth_degrees,
        sun_altitude_degrees=moment.sun_altitude_degrees,
        cloud_cover_pct=moment.cloud_cover_pct,
        weather_description=moment.weather_description,
        equipment=moment.equipment,
        best_time=best.time,
        best_altitude_degrees=best.altitude_degrees,
        best_azimuth_degrees=best.azimuth_degrees,
        search_window_days=visibility.DEFAULT_SEARCH_WINDOW_DAYS,
        message=_build_message(name.strip().lower(), location, moments),
    )
