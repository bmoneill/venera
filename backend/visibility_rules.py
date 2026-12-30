"""Shared rules for deciding whether a celestial object can be seen.

Search ("is it visible now?"), When to View ("when is it next visible?")
and the calendar ("when is it best placed?") all use the rules in this
module, so that they give the same answer for the same sky.

An object is in "clear view" when all of these are true:

* It is at least :data:`MIN_ALTITUDE_DEGREES` above the horizon. The Sun
  has to meet only this rule and the cloud rule.
* The sky is dark enough for its brightness. Bright objects come out in
  civil twilight, and all others in nautical twilight. The Moon and Venus
  are bright enough for daylight if they are far enough from the Sun.
* The cloud cover, when it is known, is at most
  :data:`MAX_CLOUD_COVER_PERCENT`.

Brightness also decides what equipment is needed (see
:func:`required_equipment`). Needing equipment does not stop an object from
being in clear view.

The functions accept single values as well as NumPy arrays. They expect
unrounded values, since rounding first can move an object across a limit.
"""

from typing import Any, Literal, Optional

import numpy as np

from .moons import MOONS

# ---------------------------------------------------------------------------
# Thresholds
# ---------------------------------------------------------------------------

#: Minimum altitude (degrees) above the horizon. Haze, trees and buildings
#: usually hide objects lower than this. A higher limit would rule out
#: Mercury almost everywhere, as it is always low when the sky is dark.
MIN_ALTITUDE_DEGREES: float = 10.0

#: Faintest magnitude that counts as "bright". This covers the
#: first-magnitude stars, and the bright planets for most of the time.
BRIGHT_LIMITING_MAGNITUDE: float = 1.5

#: Highest Sun altitude (degrees) at which bright objects can be seen (the
#: end of civil twilight).
MAX_SUN_ALTITUDE_BRIGHT_DEGREES: float = -6.0

#: Highest Sun altitude (degrees) at which all other objects can be seen
#: (the end of nautical twilight).
MAX_SUN_ALTITUDE_FAINT_DEGREES: float = -12.0

#: Faintest magnitude that can be seen in daylight. The Moon and Venus meet
#: this limit. Jupiter, the next brightest, never gets past about -2.9.
DAYLIGHT_LIMITING_MAGNITUDE: float = -3.5

#: Minimum angle (degrees) between an object and the Sun for it to be seen
#: in daylight. Closer objects are lost in the glare, and looking for them
#: is dangerous. This also rules out the Moon when it is close to new.
MIN_DAYLIGHT_SUN_SEPARATION_DEGREES: float = 20.0

#: Maximum total cloud cover (percentage).
MAX_CLOUD_COVER_PERCENT: float = 50.0

#: Faintest magnitude that most people can see with the naked eye. About 6 is
#: possible at a very dark site, but few people observe from one. With this
#: limit, Uranus (5.4 at its brightest) always needs binoculars.
NAKED_EYE_LIMITING_MAGNITUDE: float = 5.0

#: Faintest magnitude that ordinary binoculars (such as 10x50) show well.
BINOCULAR_LIMITING_MAGNITUDE: float = 9.0

# ---------------------------------------------------------------------------
# Equipment
# ---------------------------------------------------------------------------

#: The least equipment needed to see an object.
Equipment = Literal["naked_eye", "binoculars", "telescope"]


def required_equipment(key: str, magnitude: float) -> Optional[Equipment]:
    """Return the least equipment needed to see an object.

    The moons of Jupiter and Saturn always need at least binoculars. Some
    of them are bright enough for the naked eye on paper, but the glare of
    the planet next to them hides them.

    Args:
        key: Lowercase name of the object.
        magnitude: The object's apparent magnitude.

    Returns:
        The equipment needed, or ``None`` for the Sun. None of the choices
        is right for the Sun, which must only be viewed through a certified
        solar filter.
    """
    if key == "sun":
        return None
    if magnitude <= NAKED_EYE_LIMITING_MAGNITUDE and key not in MOONS:
        return "naked_eye"
    if magnitude <= BINOCULAR_LIMITING_MAGNITUDE:
        return "binoculars"
    return "telescope"


# ---------------------------------------------------------------------------
# Sky brightness
# ---------------------------------------------------------------------------


def describe_sky(sun_altitude: float) -> str:
    """Name the state of the sky, to follow "in" in a sentence.

    Args:
        sun_altitude: The Sun's altitude, in degrees.

    Returns:
        ``"a dark sky"``, ``"twilight"`` or ``"daylight"``.
    """
    if sun_altitude <= MAX_SUN_ALTITUDE_FAINT_DEGREES:
        return "a dark sky"
    return "twilight" if sun_altitude <= 0.0 else "daylight"


# ---------------------------------------------------------------------------
# Clear view
# ---------------------------------------------------------------------------


def _separation_degrees(first: tuple[Any, Any], second: tuple[Any, Any]) -> np.ndarray:
    """Return the angle between two directions in the sky.

    Args:
        first: Altitude and azimuth of the first direction, in degrees.
        second: Altitude and azimuth of the second direction, in degrees.

    Returns:
        The angular separation, in degrees.
    """
    alt_1, alt_2 = np.radians(first[0]), np.radians(second[0])
    azimuth_difference = np.radians(np.subtract(first[1], second[1]))
    cosine = np.sin(alt_1) * np.sin(alt_2) + np.cos(alt_1) * np.cos(alt_2) * np.cos(
        azimuth_difference
    )
    return np.degrees(np.arccos(np.clip(cosine, -1.0, 1.0)))


def dark_sky_mask(sun_altitude: Any, magnitude: Any) -> np.ndarray:
    """Check whether the sky is dark enough for an object's brightness.

    Args:
        sun_altitude: The Sun's altitude, in degrees.
        magnitude: The object's apparent magnitude.

    Returns:
        ``True`` where twilight or night is dark enough for the object.
    """
    limit = np.where(
        np.less_equal(magnitude, BRIGHT_LIMITING_MAGNITUDE),
        MAX_SUN_ALTITUDE_BRIGHT_DEGREES,
        MAX_SUN_ALTITUDE_FAINT_DEGREES,
    )
    return np.less_equal(sun_altitude, limit)


def clear_view_mask(
    key: str,
    altaz: tuple[Any, Any],
    sun_altaz: tuple[Any, Any],
    magnitude: Any,
) -> np.ndarray:
    """Check whether an object is in clear view, leaving clouds aside.

    Args:
        key: Lowercase name of the object.
        altaz: The object's altitude and azimuth, in degrees.
        sun_altaz: The Sun's altitude and azimuth, in degrees.
        magnitude: The object's apparent magnitude.

    Returns:
        ``True`` where the object is high enough and the sky is dark enough
        for it. The Sun only has to be high enough.
    """
    high_enough = np.greater_equal(altaz[0], MIN_ALTITUDE_DEGREES)
    if key == "sun":
        return high_enough
    visible_in_daylight = np.less_equal(magnitude, DAYLIGHT_LIMITING_MAGNITUDE) & (
        _separation_degrees(altaz, sun_altaz) >= MIN_DAYLIGHT_SUN_SEPARATION_DEGREES
    )
    return high_enough & (dark_sky_mask(sun_altaz[0], magnitude) | visible_in_daylight)


def cloud_cover_mask(cloud_cover_pct: Any) -> np.ndarray:
    """Check whether the cloud cover permits a clear view.

    Args:
        cloud_cover_pct: Total cloud cover, as a percentage. NaN means that
            it is not known.

    Returns:
        ``True`` where the cloud cover is low enough, or not known.
    """
    return ~np.greater(cloud_cover_pct, MAX_CLOUD_COVER_PERCENT)
