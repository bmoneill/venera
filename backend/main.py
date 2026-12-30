"""Venera FastAPI application entry point."""

import os
import threading
from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import astronomy, geodata
from .access_log import keep_locations_out_of_logs
from .calendar_router import router as calendar_router
from .database import Base, SessionLocal, engine
from .ephemeris import require_ephemeris
from .moon_position import router as moon_router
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


@asynccontextmanager
async def _lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Retry loading a missing ephemeris for as long as the server runs.

    Args:
        _app: The application being started.

    Yields:
        Control to the running application.
    """
    stop = threading.Event()
    astronomy.keep_trying_to_load(stop)
    try:
        yield
    finally:
        stop.set()


keep_locations_out_of_logs()

Base.metadata.create_all(bind=engine)

_seed_session = SessionLocal()
try:
    geodata.seed_municipalities_from_csv(_seed_session)
finally:
    _seed_session.close()

app = FastAPI(title="Venera API", lifespan=_lifespan)
allowed_origins = _parse_allowed_origins(
    os.getenv("ALLOWED_ORIGINS", _DEFAULT_ALLOWED_ORIGINS)
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(moon_router)
app.include_router(search_router)
app.include_router(viewrec_router, dependencies=[Depends(require_ephemeris)])
app.include_router(municipalities_router)
app.include_router(weather_router)
app.include_router(calendar_router, dependencies=[Depends(require_ephemeris)])


@app.get("/api/health", dependencies=[Depends(require_ephemeris)])
def health() -> dict[str, str]:
    """Report whether the API can serve requests.

    Returns:
        ``{"status": "ok"}``.

    Raises:
        HTTPException: 503 if the astronomical ephemeris is unavailable.
    """
    return {"status": "ok"}
