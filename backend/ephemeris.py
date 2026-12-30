"""FastAPI dependency for routes that need the astronomical ephemeris."""

from fastapi import HTTPException, status

from . import astronomy


def require_ephemeris() -> None:
    """Reject the request if the ephemeris is not loaded.

    Raises:
        HTTPException: 503 if the astronomical ephemeris is unavailable.
    """
    if not astronomy.is_available():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The astronomical ephemeris is not available.",
        )
