"""Download and integrity check of the JPL ephemeris file.

Skyfield can download the file itself, but it waits for a stalled server
without a time limit and does not notice when a download is cut short.
"""

import hashlib
import logging
import os
import tempfile
from pathlib import Path

import httpx2 as httpx

_LOGGER = logging.getLogger(__name__)

#: File name of the JPL ephemeris.
EPHEMERIS_FILE: str = "de421.bsp"

#: Where the ephemeris is published.
EPHEMERIS_URL: str = f"https://ssd.jpl.nasa.gov/ftp/eph/planets/bsp/{EPHEMERIS_FILE}"

#: SHA-256 checksum of the complete file. ``backend/Dockerfile`` has the same one.
EPHEMERIS_SHA256: str = (
    "a20a7139da04cbc462454634918e9a9ca69127044e2cc9d4f9c16e238d2deedc"
)

#: How long the server may stay silent before a download is given up, in seconds.
DOWNLOAD_TIMEOUT_SECONDS: float = 15.0


class EphemerisDownloadError(Exception):
    """Raised when the downloaded ephemeris is not the expected file."""


def _is_intact(path: Path) -> bool:
    """Return whether the file at ``path`` has the expected checksum."""
    with path.open("rb") as file:
        digest = hashlib.file_digest(file, "sha256").hexdigest()
    return digest == EPHEMERIS_SHA256


def _download(path: Path) -> None:
    """Download the ephemeris and put it at ``path`` once it is complete.

    Args:
        path: The final location of the file. Its directory must exist.

    Raises:
        EphemerisDownloadError: If the file does not have the expected
            checksum.
        httpx.HTTPError: If the server cannot be reached, stays silent for
            too long or reports an error.
    """
    # The partial file is removed with the directory, so that failed attempts
    # cannot fill the disk.
    with tempfile.TemporaryDirectory(dir=path.parent) as partial_dir:
        partial = Path(partial_dir) / path.name
        with httpx.stream(
            "GET",
            EPHEMERIS_URL,
            timeout=DOWNLOAD_TIMEOUT_SECONDS,
            follow_redirects=True,
        ) as response:
            response.raise_for_status()
            with partial.open("wb") as file:
                for chunk in response.iter_bytes():
                    file.write(chunk)
        if not _is_intact(partial):
            raise EphemerisDownloadError(
                "The downloaded ephemeris is incomplete or has changed."
            )
        os.replace(partial, path)


def ensure_ephemeris(directory: Path) -> Path:
    """Return the path of an intact ephemeris, downloading it if necessary.

    Args:
        directory: The data directory, which is created if it is missing.

    Returns:
        The path of the ephemeris file in ``directory``.

    Raises:
        EphemerisDownloadError: If the downloaded file is not intact.
        httpx.HTTPError: If the download fails.
    """
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / EPHEMERIS_FILE
    if path.exists():
        if _is_intact(path):
            return path
        _LOGGER.warning("The ephemeris file is damaged. Downloading it again.")
    _download(path)
    return path
