"""Venera FastAPI application entry point."""

import os
from typing import Any, cast

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from skyfield.api import wgs84

from . import astronomy, geodata
from .calendar_router import router as calendar_router
from .database import Base, SessionLocal, engine
from .municipalities import router as municipalities_router
from .search import router as search_router
from .viewrec import router as viewrec_router
from .weather import router as weather_router

_DEFAULT_ALLOWED_ORIGINS = "http://localhost:3000,http://localhost:5173"


def _parse_allowed_origins(value: str) -> list[str]:
    """Parse a comma-separated list of origins into a clean list of strings.

    Args:
        value: A comma-separated string of origins, e.g.
            ``"http://localhost:3000,http://localhost:5173"``.

    Returns:
        A list of trimmed, non-empty origin strings. Whitespace around each
        entry is stripped and empty entries are dropped.
    """
    return [origin.strip() for origin in value.split(",") if origin.strip()]


Base.metadata.create_all(bind=engine)

_seed_session = SessionLocal()
try:
    geodata.seed_municipalities_from_csv(_seed_session)
finally:
    _seed_session.close()

app = FastAPI(title="Venera API")
allowed_origins = _parse_allowed_origins(
    os.getenv("ALLOWED_ORIGINS", _DEFAULT_ALLOWED_ORIGINS)
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(search_router)
app.include_router(viewrec_router)
app.include_router(municipalities_router)
app.include_router(weather_router)
app.include_router(calendar_router)


@app.get("/api/health")
def health() -> dict[str, str]:
    """Return a simple liveness probe."""
    return {"status": "ok"}


@app.get("/api/moon")
def moon() -> dict[str, float]:
    """Return the Moon's current position and phase as seen from (0°, 0°)."""
    from skyfield import almanac

    t = astronomy.ts.now()  # type: ignore[union-attr]
    earth = astronomy.eph["earth"]  # type: ignore[index]
    observer = earth + wgs84.latlon(0.0, 0.0)  # type: ignore[operator]
    apparent = observer.at(t).observe(astronomy.eph["moon"]).apparent()  # type: ignore[index,union-attr]
    ra, dec, distance = apparent.radec()  # type: ignore[union-attr]
    alt, az, _ = apparent.altaz()  # type: ignore[union-attr]
    phase_pct: float = almanac.fraction_illuminated(astronomy.eph, "moon", t) * 100.0
    return {
        "ra_hours": round(cast(float, ra.hours), 4),
        "dec_degrees": round(cast(float, dec.degrees), 2),
        "altitude_degrees": round(cast(float, alt.degrees), 2),
        "azimuth_degrees": round(cast(float, az.degrees), 2),
        "distance_km": round(cast(float, distance.km), 0),
        "phase_pct": round(phase_pct, 2),
    }
