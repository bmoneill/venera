"""Catalog of the solar-system bodies and named stars that can be looked up.

This module holds data only. It has no FastAPI/HTTP dependencies, so that
both the routers and the modules that compute positions can use it. The major
moons of Jupiter and Saturn are listed in :data:`backend.moons.MOONS`.
"""

# ---------------------------------------------------------------------------
# Solar-system bodies available in de421.bsp, keyed by lowercase display name.
# Value: (BSP target string, human-readable type label)
# ---------------------------------------------------------------------------

SOLAR_SYSTEM_BODIES: dict[str, tuple[str, str]] = {
    "sun": ("sun", "Star"),
    "moon": ("moon", "Natural Satellite"),
    "mercury": ("mercury barycenter", "Planet"),
    "venus": ("venus barycenter", "Planet"),
    "mars": ("mars barycenter", "Planet"),
    "jupiter": ("jupiter barycenter", "Planet"),
    "saturn": ("saturn barycenter", "Planet"),
    "uranus": ("uranus barycenter", "Planet"),
    "neptune": ("neptune barycenter", "Planet"),
    "pluto": ("pluto barycenter", "Dwarf Planet"),
}

# ---------------------------------------------------------------------------
# Curated named-star catalog of naked-eye-visible stars, covering all 21
# first-magnitude stars plus many second-magnitude traditional/Bayer names.
# Keys are lowercase; values are (ra_hours, dec_degrees, distance_ly) in
# J2000. RA/Dec are sourced from the Hipparcos catalog; distances are
# well-known approximate literature values (static, no network lookup).
# ---------------------------------------------------------------------------

NAMED_STARS: dict[str, tuple[float, float, float]] = {
    "sirius": (6.752477, -16.716114, 8.6),
    "canopus": (6.399197, -52.695661, 310.0),
    "arcturus": (14.261020, 19.182408, 37.0),
    "vega": (18.615649, 38.783689, 25.0),
    "capella": (5.278155, 45.997992, 43.0),
    "rigel": (5.242298, -8.201639, 860.0),
    "procyon": (7.655033, 5.224989, 11.5),
    "betelgeuse": (5.919529, 7.407064, 550.0),
    "aldebaran": (4.598677, 16.509303, 65.0),
    "antares": (16.490128, -26.431947, 550.0),
    "spica": (13.419883, -11.161319, 250.0),
    "pollux": (7.755264, 28.026200, 34.0),
    "fomalhaut": (22.960846, -29.622236, 25.0),
    "deneb": (20.690532, 45.280339, 2600.0),
    "regulus": (10.139531, 11.967208, 79.0),
    "polaris": (2.530303, 89.264108, 433.0),
    "acrux": (12.443304, -63.099092, 320.0),
    "mimosa": (12.795353, -59.688769, 280.0),
    "gacrux": (12.519433, -57.113214, 88.0),
    "hadar": (14.063724, -60.373039, 390.0),
    "rigil kentaurus": (14.660138, -60.833992, 4.37),
    "alpha centauri": (14.660138, -60.833992, 4.37),
    "alioth": (12.900486, 55.959822, 81.0),
    "dubhe": (11.062131, 61.751033, 123.0),
    "mirfak": (3.405381, 49.861181, 510.0),
    "bellatrix": (5.418851, 6.349703, 250.0),
    "alnilam": (5.603559, -1.201919, 2000.0),
    "alnitak": (5.679313, -1.942572, 800.0),
    "mintaka": (5.533444, -0.299094, 900.0),
    "adhara": (6.977100, -28.972089, 430.0),
    "elnath": (5.438198, 28.607453, 130.0),
    "castor": (7.576628, 31.888283, 51.0),
    "peacock": (20.427460, -56.735086, 180.0),
    "alnair": (22.137217, -46.960975, 101.0),
    "shaula": (17.560144, -37.103822, 570.0),
    "miaplacidus": (9.219994, -69.717208, 111.0),
    "avior": (8.375232, -59.509492, 610.0),
    "wezen": (7.139856, -26.393208, 1600.0),
    "menkent": (14.111374, -36.369958, 61.0),
    "atria": (16.811082, -69.027717, 391.0),
    "achernar": (1.62857, -57.23667, 139.0),
    "altair": (19.846388, 8.868322, 17.0),
    "alphard": (9.459789, -8.658601, 177.0),
    "alphecca": (15.578131, 26.714694, 75.0),
    "alpheratz": (0.13979, 29.090942, 97.0),
    "ankaa": (0.438069, -42.305981, 77.0),
    "denebola": (11.817657, 14.572058, 36.0),
    "diphda": (0.726428, -17.986605, 96.0),
    "enif": (21.736434, 9.875010, 690.0),
    "gienah": (12.263449, -17.541929, 154.0),
    "hamal": (2.119558, 23.462423, 66.0),
    "kaus australis": (18.402866, -34.384617, 143.0),
    "kochab": (14.845090, 74.155502, 126.0),
    "markab": (23.079346, 15.205260, 133.0),
    "menkar": (3.037739, 4.089735, 220.0),
    "merak": (11.030689, 56.382423, 79.0),
    "mirach": (1.162194, 35.620557, 197.0),
    "nunki": (18.921108, -26.296722, 224.0),
    "phecda": (11.897157, 53.694761, 84.0),
    "rasalhague": (17.582239, 12.560034, 47.0),
    "sabik": (17.172907, -15.724911, 88.0),
    "sadalmelik": (22.096024, -0.319703, 520.0),
    "sadr": (20.370461, 40.256671, 1800.0),
    "saiph": (5.795941, -9.669605, 720.0),
    "sargas": (17.622040, -42.997822, 272.0),
    "scheat": (23.062942, 28.082789, 196.0),
    "schedar": (0.675116, 56.537331, 228.0),
    "suhail": (9.133202, -43.432588, 545.0),
    "thuban": (14.073152, 64.375862, 303.0),
    "unukalhai": (15.738361, 6.425628, 74.0),
    "zosma": (11.234845, 20.523721, 58.0),
    "zubenelgenubi": (14.847959, -16.041778, 77.0),
    "zubeneschamali": (15.283402, -9.382916, 185.0),
}
