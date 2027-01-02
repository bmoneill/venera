"""Approximate positions of Jupiter's and Saturn's major moons.

Unlike the planets listed in :mod:`backend.catalog`, the well-known
moons of Jupiter and Saturn cannot be resolved from the bundled
``de421.bsp`` ephemeris, and the official high-precision satellite
kernels (e.g. ``jup365.bsp`` at ~1.1 GB, ``sat441.bsp`` at ~630 MB) are
far too large to bundle with this application.

Instead, each moon follows a precessing ellipse around its parent
planet. The mean longitude, the longitude of periapsis and the ascending
node each advance at their own constant rate. Mimas and Tethys also need
a libration term: their 4:2 resonance swings Mimas 43 degrees either side
of its mean longitude over about 71 years.

The elements are a least-squares fit of that ellipse to JPL Horizons
vectors (ephemerides JUP365 and SAT441) sampled every 96.8 days from 1900
to 2053, the span of ``de421.bsp``. JPL defines its own published mean
elements (https://ssd.jpl.nasa.gov/sats/elem/) the same way, but warns
against computing positions from them, for good reason:

* The angles are rounded to 0.1 degrees and the periods to 1e-6 days,
  which alone moves Io by a degree in 50 years.
* The period of a Jovian moon is measured from periapsis to periapsis,
  not against the stars. It only gives the right longitude together with
  the precession rates.
* The angles of the Saturnian moons do not match SAT441 at the stated
  epoch: Dione, Rhea, Titan and Iapetus are off by 140 to 160 degrees.

The fitted mean motions agree with the rotation rates that the IAU
publishes for these tidally locked moons (Archinal et al. 2018).

Largest difference from Horizons between 2000 and 2050, as an angle seen
from the parent planet:

=========  =======    =========  =======    =======  =======
Io         0.03 deg   Mimas      1.00 deg   Dione    0.06 deg
Europa     0.13 deg   Enceladus  0.45 deg   Rhea     0.04 deg
Ganymede   0.20 deg   Tethys     0.05 deg   Titan    0.05 deg
Callisto   0.07 deg                         Iapetus  0.17 deg
=========  =======    =========  =======    =======  =======

Seen from Earth, every one of these is below 2 arcseconds. This module
is meant for "where is this moon right now" stargazing queries -- not
precision astrometry, mutual-event, or eclipse prediction. Accuracy is not
checked outside 1900-2053.
"""

import math
from dataclasses import dataclass
from typing import Any, Optional

import numpy as np
from skyfield.vectorlib import VectorFunction

from . import astronomy

#: Astronomical unit, in kilometers (IAU 2012 definition).
AU_KM: float = 149_597_870.700

#: Julian TDB date of the J2000.0 epoch used for all mean elements below.
J2000_TDB_JD: float = 2451545.0


#: Days in a Julian year, the time unit of the slow precession rates.
DAYS_PER_JULIAN_YEAR: float = 365.25


@dataclass(frozen=True)
class Libration:
    """A slow periodic swing of a moon's mean longitude.

    The swing is ``amplitude * sin(phase + rate * t)``.

    Attributes:
        amplitude_degrees: Size of the swing.
        phase_degrees: Phase at epoch J2000.0.
        rate: Phase rate, in degrees per Julian year.
    """

    amplitude_degrees: float
    phase_degrees: float
    rate: float


@dataclass(frozen=True)
class MoonElements:
    """Mean elements of a moon's precessing orbit, at epoch J2000.0.

    Elements are referred to the moon's Laplace plane, whose pole
    direction is given by ``pole_ra_degrees``/``pole_dec_degrees`` in
    the ICRF frame. Longitudes are measured from the ascending node of
    the Laplace plane on the ICRF equator.

    Attributes:
        planet_bsp_name: BSP target string for the parent planet's
            barycenter (looked up in ``de421.bsp``).
        semi_major_axis_km: Orbital semi-major axis, in kilometers.
        eccentricity: Orbital eccentricity.
        inclination_degrees: Inclination to the Laplace plane.
        mean_longitude_degrees: Mean longitude (node + argument of
            periapsis + mean anomaly) at epoch J2000.0.
        mean_longitude_rate: Sidereal mean motion, in degrees per day.
        periapsis_longitude_degrees: Longitude of periapsis (node +
            argument of periapsis) at epoch J2000.0.
        periapsis_rate: Precession of the longitude of periapsis, in
            degrees per Julian year.
        ascending_node_degrees: Longitude of the ascending node at epoch
            J2000.0.
        ascending_node_rate: Precession of the ascending node, in
            degrees per Julian year.
        pole_ra_degrees: Right ascension of the Laplace-plane pole,
            in the ICRF frame.
        pole_dec_degrees: Declination of the Laplace-plane pole, in
            the ICRF frame.
        libration: Resonant swing of the mean longitude, if any.
    """

    planet_bsp_name: str
    semi_major_axis_km: float
    eccentricity: float
    inclination_degrees: float
    mean_longitude_degrees: float
    mean_longitude_rate: float
    periapsis_longitude_degrees: float
    periapsis_rate: float
    ascending_node_degrees: float
    ascending_node_rate: float
    pole_ra_degrees: float
    pole_dec_degrees: float
    libration: Optional[Libration] = None

    @property
    def period_days(self) -> float:
        """Sidereal orbital period, in days."""
        return 360.0 / self.mean_longitude_rate


# ---------------------------------------------------------------------------
# Catalog of moons, keyed by lowercase display name.
# ---------------------------------------------------------------------------

MOONS: dict[str, MoonElements] = {
    "io": MoonElements(
        planet_bsp_name="jupiter barycenter",
        semi_major_axis_km=421_766.0,
        eccentricity=0.00413,
        inclination_degrees=0.036,
        mean_longitude_degrees=19.943,
        mean_longitude_rate=203.4889583,
        periapsis_longitude_degrees=49.07,
        periapsis_rate=-270.1059,
        ascending_node_degrees=260.53,
        ascending_node_rate=-48.5039,
        pole_ra_degrees=268.061,
        pole_dec_degrees=64.496,
    ),
    "europa": MoonElements(
        planet_bsp_name="jupiter barycenter",
        semi_major_axis_km=671_061.0,
        eccentricity=0.00930,
        inclination_degrees=0.464,
        mean_longitude_degrees=214.488,
        mean_longitude_rate=101.3747242,
        periapsis_longitude_degrees=229.02,
        periapsis_rate=-270.1062,
        ascending_node_degrees=183.84,
        ascending_node_rate=-11.9290,
        pole_ra_degrees=268.076,
        pole_dec_degrees=64.504,
    ),
    "ganymede": MoonElements(
        planet_bsp_name="jupiter barycenter",
        semi_major_axis_km=1_070_431.0,
        eccentricity=0.00137,
        inclination_degrees=0.177,
        mean_longitude_degrees=221.680,
        mean_longitude_rate=50.3176072,
        periapsis_longitude_degrees=261.96,
        periapsis_rate=2.9946,
        ascending_node_degrees=55.52,
        ascending_node_rate=-2.7441,
        pole_ra_degrees=268.174,
        pole_dec_degrees=64.542,
    ),
    "callisto": MoonElements(
        planet_bsp_name="jupiter barycenter",
        semi_major_axis_km=1_882_744.0,
        eccentricity=0.00738,
        inclination_degrees=0.234,
        mean_longitude_degrees=80.387,
        mean_longitude_rate=21.5710727,
        periapsis_longitude_degrees=353.38,
        periapsis_rate=0.6881,
        ascending_node_degrees=303.87,
        ascending_node_rate=-0.8358,
        pole_ra_degrees=268.700,
        pole_dec_degrees=64.800,
    ),
    "mimas": MoonElements(
        planet_bsp_name="saturn barycenter",
        semi_major_axis_km=185_528.0,
        eccentricity=0.01964,
        inclination_degrees=1.574,
        mean_longitude_degrees=160.394,
        mean_longitude_rate=381.9944980,
        periapsis_longitude_degrees=145.58,
        periapsis_rate=365.5828,
        ascending_node_degrees=173.01,
        ascending_node_rate=-365.0663,
        pole_ra_degrees=40.590,
        pole_dec_degrees=83.539,
        libration=Libration(
            amplitude_degrees=-43.474,
            phase_degrees=320.78,
            rate=5.0921,
        ),
    ),
    "enceladus": MoonElements(
        planet_bsp_name="saturn barycenter",
        semi_major_axis_km=238_034.0,
        eccentricity=0.00474,
        inclination_degrees=0.008,
        mean_longitude_degrees=182.263,
        mean_longitude_rate=262.7318972,
        periapsis_longitude_degrees=171.53,
        periapsis_rate=123.4402,
        ascending_node_degrees=343.45,
        ascending_node_rate=-152.2592,
        pole_ra_degrees=40.587,
        pole_dec_degrees=83.539,
    ),
    "tethys": MoonElements(
        planet_bsp_name="saturn barycenter",
        semi_major_axis_km=294_673.0,
        eccentricity=0.00014,
        inclination_degrees=1.091,
        mean_longitude_degrees=188.402,
        mean_longitude_rate=190.6979115,
        periapsis_longitude_degrees=304.48,
        periapsis_rate=72.2939,
        ascending_node_degrees=259.84,
        ascending_node_rate=-72.2642,
        pole_ra_degrees=40.580,
        pole_dec_degrees=83.539,
        libration=Libration(
            amplitude_degrees=2.094,
            phase_degrees=320.89,
            rate=5.0930,
        ),
    ),
    "dione": MoonElements(
        planet_bsp_name="saturn barycenter",
        semi_major_axis_km=377_415.0,
        eccentricity=0.00220,
        inclination_degrees=0.028,
        mean_longitude_degrees=176.951,
        mean_longitude_rate=131.5349308,
        periapsis_longitude_degrees=214.69,
        periapsis_rate=30.7698,
        ascending_node_degrees=290.83,
        ascending_node_rate=-30.7413,
        pole_ra_degrees=40.552,
        pole_dec_degrees=83.542,
    ),
    "rhea": MoonElements(
        planet_bsp_name="saturn barycenter",
        semi_major_axis_km=527_068.0,
        eccentricity=0.00097,
        inclination_degrees=0.333,
        mean_longitude_degrees=52.378,
        mean_longitude_rate=79.6900463,
        periapsis_longitude_degrees=204.87,
        periapsis_rate=0.5370,
        ascending_node_degrees=351.11,
        ascending_node_rate=-10.0363,
        pole_ra_degrees=40.384,
        pole_dec_degrees=83.557,
    ),
    "titan": MoonElements(
        planet_bsp_name="saturn barycenter",
        semi_major_axis_km=1_221_865.0,
        eccentricity=0.02881,
        inclination_degrees=0.334,
        mean_longitude_degrees=11.725,
        mean_longitude_rate=22.5769763,
        periapsis_longitude_degrees=208.23,
        periapsis_rate=0.5133,
        ascending_node_degrees=23.49,
        ascending_node_rate=-0.4881,
        pole_ra_degrees=36.400,
        pole_dec_degrees=84.000,
    ),
    "iapetus": MoonElements(
        planet_bsp_name="saturn barycenter",
        semi_major_axis_km=3_560_840.0,
        eccentricity=0.02835,
        inclination_degrees=7.563,
        mean_longitude_degrees=200.222,
        mean_longitude_rate=4.5379506,
        periapsis_longitude_degrees=351.32,
        periapsis_rate=0.1048,
        ascending_node_degrees=74.79,
        ascending_node_rate=-0.1155,
        pole_ra_degrees=288.700,
        pole_dec_degrees=78.900,
    ),
}


# ---------------------------------------------------------------------------
# Orbital mechanics
# ---------------------------------------------------------------------------


def solve_kepler_equation(mean_anomaly_radians: Any, eccentricity: float) -> Any:
    """Solve Kepler's equation ``M = E - e * sin(E)`` for ``E`` via Newton-Raphson.

    Args:
        mean_anomaly_radians: Mean anomaly, in radians, as a float or a
            NumPy array.
        eccentricity: Orbital eccentricity (0 <= e < 1).

    Returns:
        The eccentric anomaly, in radians, shaped like the input.
        Converges to double precision in only a few iterations for the
        small eccentricities (<= 0.03) used by the moons in this module.
    """
    e = eccentricity
    eccentric_anomaly = mean_anomaly_radians
    for _ in range(8):
        # Rebind rather than use "-=", which would modify an input array.
        eccentric_anomaly = eccentric_anomaly - (
            eccentric_anomaly - e * np.sin(eccentric_anomaly) - mean_anomaly_radians
        ) / (1 - e * np.cos(eccentric_anomaly))
    return eccentric_anomaly


def _angles_at(elements: MoonElements, days_since_j2000: Any) -> tuple[Any, Any, Any]:
    """Advance a moon's orbital angles from J2000.0 to the given time.

    Args:
        elements: The moon's mean orbital elements.
        days_since_j2000: Elapsed time (TDB days) since the J2000.0
            epoch, as a float or a NumPy array.

    Returns:
        The ``(mean anomaly, argument of periapsis, ascending node)``, in
        radians, each shaped like ``days_since_j2000``.
    """
    years = days_since_j2000 / DAYS_PER_JULIAN_YEAR
    mean_longitude = (
        elements.mean_longitude_degrees
        + elements.mean_longitude_rate * days_since_j2000
    )
    libration = elements.libration
    if libration is not None:
        mean_longitude = mean_longitude + libration.amplitude_degrees * np.sin(
            np.radians(libration.phase_degrees + libration.rate * years)
        )
    periapsis = elements.periapsis_longitude_degrees + elements.periapsis_rate * years
    node = elements.ascending_node_degrees + elements.ascending_node_rate * years
    return (
        np.radians((mean_longitude - periapsis) % 360.0),
        np.radians((periapsis - node) % 360.0),
        np.radians(node % 360.0),
    )


def orbital_offset_km(
    elements: MoonElements, days_since_j2000: Any
) -> tuple[Any, Any, Any]:
    """Compute a moon's offset from its parent planet.

    Advances the mean longitude, periapsis and node to the requested
    time, solves Kepler's equation, and rotates the resulting
    orbital-plane position into the ICRF frame using the Laplace-plane
    pole coordinates.

    Args:
        elements: The moon's mean orbital elements.
        days_since_j2000: Elapsed time (TDB days) since the J2000.0
            epoch, as a float or a NumPy array.

    Returns:
        The ``(x, y, z)`` offset from the parent planet to the moon,
        in kilometers, along the ICRF axes. Each component is shaped
        like ``days_since_j2000``.
    """
    mean_anomaly, argument_of_periapsis, node = _angles_at(elements, days_since_j2000)

    e = elements.eccentricity
    eccentric_anomaly = solve_kepler_equation(mean_anomaly, e)

    # Position in the orbital plane, with the periapsis direction along x.
    x_orbit = elements.semi_major_axis_km * (np.cos(eccentric_anomaly) - e)
    y_orbit = (
        elements.semi_major_axis_km * math.sqrt(1 - e * e) * np.sin(eccentric_anomaly)
    )
    radius_km = np.hypot(x_orbit, y_orbit)
    true_anomaly = np.arctan2(y_orbit, x_orbit)

    inclination = math.radians(elements.inclination_degrees)
    argument_of_latitude = true_anomaly + argument_of_periapsis

    cos_node, sin_node = np.cos(node), np.sin(node)
    cos_u, sin_u = np.cos(argument_of_latitude), np.sin(argument_of_latitude)
    cos_i, sin_i = math.cos(inclination), math.sin(inclination)

    # Position within the Laplace plane's own (node, +90 deg, pole) basis.
    x_ref = radius_km * (cos_node * cos_u - sin_node * sin_u * cos_i)
    y_ref = radius_km * (sin_node * cos_u + cos_node * sin_u * cos_i)
    z_ref = radius_km * sin_u * sin_i

    # Rotate from the Laplace-plane basis into the ICRF frame. The
    # ascending node of a plane whose pole lies at right ascension
    # `pole_ra` is, by the standard IAU convention for reference planes
    # (the same one used to define planetary body-fixed frames), at
    # right ascension `pole_ra + 90 deg` on the ICRF equator.
    pole_ra = math.radians(elements.pole_ra_degrees)
    pole_dec = math.radians(elements.pole_dec_degrees)

    node_hat = (-math.sin(pole_ra), math.cos(pole_ra), 0.0)
    pole_hat = (
        math.cos(pole_dec) * math.cos(pole_ra),
        math.cos(pole_dec) * math.sin(pole_ra),
        math.sin(pole_dec),
    )
    # Complete the right-handed basis: y_hat = pole_hat x node_hat.
    y_hat = (
        pole_hat[1] * node_hat[2] - pole_hat[2] * node_hat[1],
        pole_hat[2] * node_hat[0] - pole_hat[0] * node_hat[2],
        pole_hat[0] * node_hat[1] - pole_hat[1] * node_hat[0],
    )

    return tuple(
        x_ref * node_hat[axis] + y_ref * y_hat[axis] + z_ref * pole_hat[axis]
        for axis in range(3)
    )


# ---------------------------------------------------------------------------
# Skyfield integration
# ---------------------------------------------------------------------------


class _KeplerianMoonOffset(VectorFunction):
    """Skyfield vector function for a moon's offset from its parent planet.

    Wraps :func:`orbital_offset_km` so it can be added to a planet's
    real ephemeris-derived position (see :func:`moon_target`), letting
    Skyfield's own light-time and aberration handling apply to the
    combined vector exactly as it would for a body backed by a real
    ephemeris segment.
    """

    ephemeris: Any = None

    def __init__(self, center: int, target: str, elements: MoonElements):
        self.center = center
        self.target = target
        self._elements = elements

    def _at(self, t: Any) -> tuple[np.ndarray, np.ndarray, None, None]:
        days_since_j2000 = t.tdb - J2000_TDB_JD
        position_km = orbital_offset_km(self._elements, days_since_j2000)

        # A short central-difference for a well-formed (if approximate)
        # velocity. Not used in any right-ascension/declination/altaz
        # computation -- Skyfield's aberration correction depends only
        # on the *observer's* velocity -- so its precision is not
        # critical here.
        half_step_days = 1.0 / 2880.0  # 30 seconds
        position_before = orbital_offset_km(
            self._elements, days_since_j2000 - half_step_days
        )
        position_after = orbital_offset_km(
            self._elements, days_since_j2000 + half_step_days
        )
        velocity_km_per_day = tuple(
            (after - before) / (2 * half_step_days)
            for after, before in zip(position_after, position_before)
        )

        position_au = np.array(position_km) / AU_KM
        velocity_au_per_day = np.array(velocity_km_per_day) / AU_KM
        return position_au, velocity_au_per_day, None, None


def moon_target(key: str) -> Any:
    """Build a Skyfield vector function for the given moon's position.

    The returned object can be passed to
    ``observer.at(t).observe(target)`` exactly like a real ephemeris
    body (e.g. ``astronomy.eph["jupiter barycenter"]``).

    Args:
        key: Lowercase moon name (must be a key of :data:`MOONS`).

    Returns:
        A Skyfield vector function computing the moon's
        barycenter-relative position at a given time.
    """
    elements = MOONS[key]
    planet = astronomy.eph[elements.planet_bsp_name]
    offset = _KeplerianMoonOffset(planet.target, key, elements)
    return planet + offset
