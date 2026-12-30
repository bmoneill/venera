"""Checks of :mod:`backend.moons` against JPL Horizons reference vectors.

The vectors are stored in ``data/moon_reference_vectors.csv``, whose header
documents the query that produced them, so no network access is needed.
"""

import csv
import math
from pathlib import Path

import numpy as np
import pytest

from backend.moons import J2000_TDB_JD, MOONS, orbital_offset_km

_REFERENCE_FILE = Path(__file__).parent / "data" / "moon_reference_vectors.csv"

#: Largest accepted error per moon, as an angle seen from the parent planet.
#: Each limit is the largest error found against 193 Horizons vectors from
#: 2000-2050, plus a small margin. Mimas and Enceladus have smaller librations
#: that the model leaves out.
_MAX_ERROR_DEGREES: dict[str, float] = {
    "io": 0.05,
    "europa": 0.15,
    "ganymede": 0.25,
    "callisto": 0.1,
    "mimas": 1.1,
    "enceladus": 0.5,
    "tethys": 0.1,
    "dione": 0.1,
    "rhea": 0.05,
    "titan": 0.06,
    "iapetus": 0.2,
}


def _load_reference_vectors() -> dict[str, list[tuple[float, np.ndarray]]]:
    """Read the stored Horizons vectors.

    Returns:
        For each moon, a list of ``(days since J2000.0, vector in km)``.
    """
    vectors: dict[str, list[tuple[float, np.ndarray]]] = {}
    with _REFERENCE_FILE.open(encoding="utf-8") as file:
        rows = csv.DictReader(line for line in file if not line.startswith("#"))
        for row in rows:
            position = np.array([float(row[axis]) for axis in ("x_km", "y_km", "z_km")])
            days = float(row["jd_tdb"]) - J2000_TDB_JD
            vectors.setdefault(row["moon"], []).append((days, position))
    return vectors


_REFERENCE_VECTORS = _load_reference_vectors()


def test_every_moon_has_reference_vectors() -> None:
    """A moon cannot be added to the catalog without checking its position."""
    assert set(_REFERENCE_VECTORS) == set(MOONS) == set(_MAX_ERROR_DEGREES)
    assert all(len(vectors) == 8 for vectors in _REFERENCE_VECTORS.values())


@pytest.mark.parametrize("name", sorted(MOONS))
def test_positions_match_horizons(name: str) -> None:
    """Every moon stays close to Horizons on dates from 2000 to 2050."""
    limit_km = MOONS[name].semi_major_axis_km * math.radians(_MAX_ERROR_DEGREES[name])
    for days, expected in _REFERENCE_VECTORS[name]:
        error_km = np.linalg.norm(
            np.array(orbital_offset_km(MOONS[name], days)) - expected
        )
        assert error_km <= limit_km, (
            f"{name} is {error_km:.0f} km off, {days} days after J2000.0"
        )
