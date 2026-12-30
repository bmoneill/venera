"""Shared Skyfield ephemeris and timescale instances.

These module-level globals are initialised at import time. The BSP ephemeris
file is downloaded if it is not in the data directory yet. If that fails, both
globals stay ``None`` so that the package can still be imported, and
:func:`keep_trying_to_load` can load them later. Endpoints that need them are
guarded by :func:`backend.ephemeris.require_ephemeris`.
"""

import logging
import os
import tempfile
import threading
from typing import Any

from skyfield.api import Loader

from .paths import DEFAULT_DATA_DIR

_LOGGER = logging.getLogger(__name__)

_DATA_DIR: str = os.getenv("EPHEMERIS_DIR", str(DEFAULT_DATA_DIR))

#: File name of the JPL ephemeris.
EPHEMERIS_FILE: str = "de421.bsp"

#: How long to wait between attempts to load a missing ephemeris, in seconds.
RETRY_INTERVAL_SECONDS: float = 60.0

eph: Any = None  # pylint: disable=invalid-name
ts: Any = None  # pylint: disable=invalid-name


def _open_ephemeris() -> tuple[Any, Any]:
    """Open the ephemeris, downloading it first if necessary.

    Returns:
        A tuple of ``(ephemeris, timescale)``.
    """
    loader = Loader(_DATA_DIR)
    path = loader.path_to(EPHEMERIS_FILE)
    if not os.path.exists(path):
        # Skyfield leaves the partial file behind when a download breaks off.
        # In a temporary directory it is removed, so retries cannot fill the disk.
        with tempfile.TemporaryDirectory(dir=_DATA_DIR) as partial_dir:
            partial_loader = Loader(partial_dir)
            partial_loader.download(EPHEMERIS_FILE)
            os.replace(partial_loader.path_to(EPHEMERIS_FILE), path)
    return loader(EPHEMERIS_FILE), loader.timescale()


def is_available() -> bool:
    """Return whether the ephemeris and the timescale are loaded."""
    return eph is not None and ts is not None


def load() -> bool:
    """Try to load the ephemeris into this module's globals.

    Returns:
        ``True`` on success. A failure is logged, not raised.
    """
    global eph, ts  # pylint: disable=global-statement
    try:
        eph, ts = _open_ephemeris()
    except Exception:  # pylint: disable=broad-exception-caught
        # Whatever the reason, the endpoints that need no ephemeris still work.
        _LOGGER.warning("Could not load the astronomical ephemeris.", exc_info=True)
        return False
    return True


def keep_trying_to_load(stop: threading.Event) -> None:
    """Retry in the background until the ephemeris is loaded.

    Without this, a server that started without a network connection would
    stay unavailable until someone restarted it. Does nothing if the
    ephemeris is already loaded.

    Args:
        stop: Set this event to give up, for example at shutdown.
    """

    def retry() -> None:
        while not stop.wait(RETRY_INTERVAL_SECONDS):
            if load():
                _LOGGER.info("Loaded the astronomical ephemeris.")
                return

    if not is_available():
        threading.Thread(target=retry, name="ephemeris-retry", daemon=True).start()


load()
