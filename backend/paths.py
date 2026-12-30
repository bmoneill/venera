"""Filesystem locations shared by the backend modules."""

from pathlib import Path

#: Where the database and the ephemeris are kept unless configured otherwise:
#: the ``data`` directory next to the ``backend`` package. In the Docker image
#: this is ``/app/data``.
DEFAULT_DATA_DIR: Path = Path(__file__).resolve().parent.parent / "data"
