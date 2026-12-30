"""Moon router -- the Moon's current position and phase.

With an observer location, the position is topocentric and includes altitude
and azimuth. Without one, it is geocentric and has no altitude or azimuth,
since those only mean something for a particular place on Earth.
"""

from typing import Optional, cast

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from skyfield import almanac
from skyfield.api import wgs84

from . import astronomy
from .ephemeris import require_ephemeris
from .location import resolve_location


class MoonReport(BaseModel):
    """The Moon's current position and phase."""

    time: str
    location: Optional[str] = None
    ra_hours: float
    dec_degrees: float
    altitude_degrees: Optional[float] = None
    azimuth_degrees: Optional[float] = None
    distance_km: float
    phase_pct: float


router = APIRouter(prefix="/api")


@router.get(
    "/moon", response_model=MoonReport, dependencies=[Depends(require_ephemeris)]
)
def get_moon(coordinates: Optional[str] = None) -> MoonReport:
    """Return the Moon's current position and phase.

    Args:
        coordinates: The observer's location, as a municipality name or raw
            ``"lat, lon"`` coordinates. If omitted, the position is given as
            seen from the Earth's center, without altitude or azimuth.

    Returns:
        A :class:`MoonReport` for the current moment.

    Raises:
        HTTPException: 400/404/409 if ``coordinates`` cannot be resolved,
            or 503 if the astronomical ephemeris is unavailable.
    """
    location = None if coordinates is None else resolve_location(coordinates)
    t = astronomy.ts.now()
    observer = astronomy.eph["earth"]
    if location is not None:
        observer = observer + wgs84.latlon(location.latitude, location.longitude)
    apparent = observer.at(t).observe(astronomy.eph["moon"]).apparent()
    ra, dec, distance = apparent.radec()

    altitude_degrees: Optional[float] = None
    azimuth_degrees: Optional[float] = None
    if location is not None:
        alt, az, _ = apparent.altaz()
        altitude_degrees = round(cast(float, alt.degrees), 2)
        azimuth_degrees = round(cast(float, az.degrees), 2)

    phase_pct = almanac.fraction_illuminated(astronomy.eph, "moon", t) * 100.0
    return MoonReport(
        time=t.utc_iso(),
        location=None if location is None else location.label,
        ra_hours=round(cast(float, ra.hours), 4),
        dec_degrees=round(cast(float, dec.degrees), 2),
        altitude_degrees=altitude_degrees,
        azimuth_degrees=azimuth_degrees,
        distance_km=round(cast(float, distance.km), 0),
        phase_pct=round(float(phase_pct), 2),
    )
