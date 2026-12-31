"""Common alternative spellings of places, countries, states, and provinces.

The gazetteer stores one full name for each place, country, and territory.
People also type codes, abbreviations, and other names (e.g. "UK", "USA",
"TX", "Burma", or "New York" for "New York City"), which this module maps to
the stored names.
"""

from functools import lru_cache

from .countries import COUNTRY_NAMES
from .spelling import normalize_qualifier

#: Other names for places that GeoNames stores under a name few people type, by
#: ``(name, territory, country)`` as stored in the gazetteer. They are added as
#: search keys when GeoNames is imported.
PLACE_ALIASES: dict[tuple[str, str, str], tuple[str, ...]] = {
    ("New York City", "New York", "United States"): ("New York",),
}

#: Other names for countries, by ISO 3166-1 alpha-2 code. The names in
#: :data:`backend.countries.COUNTRY_NAMES` and the codes themselves are
#: always accepted and are not repeated here.
COUNTRY_ALIASES: dict[str, tuple[str, ...]] = {
    "AE": ("UAE", "Emirates"),
    "BA": ("Bosnia",),
    "BN": ("Brunei Darussalam",),
    "BS": ("The Bahamas",),
    "CD": ("Democratic Republic of the Congo", "DRC", "Congo-Kinshasa"),
    "CG": ("Congo", "Congo-Brazzaville"),
    "CI": ("Côte d'Ivoire",),
    "CN": ("PRC", "People's Republic of China"),
    "CV": ("Cape Verde",),
    "CZ": ("Czech Republic",),
    "FM": ("Federated States of Micronesia",),
    "GB": ("UK", "Great Britain", "Britain"),
    "GM": ("The Gambia",),
    "HK": ("Hong Kong SAR",),
    "KP": ("DPRK",),
    "KR": ("Korea", "Republic of Korea"),
    "MK": ("Macedonia",),
    "MM": ("Burma",),
    "MO": ("Macao",),
    "NL": ("The Netherlands", "Holland"),
    "NZ": ("Aotearoa",),
    "PS": ("Palestinian Territories", "State of Palestine"),
    "RU": ("Russian Federation",),
    "SZ": ("Swaziland",),
    "TL": ("East Timor",),
    "TR": ("Türkiye",),
    "US": ("USA", "United States of America", "America"),
    "VA": ("Vatican", "Holy See"),
    "VI": ("US Virgin Islands", "USVI"),
    "VN": ("Viet Nam",),
}

#: State and province names by country code, then by postal abbreviation.
#: Regions with several names or abbreviations list all of them.
REGION_NAMES: dict[str, dict[str, tuple[str, ...]]] = {
    "US": {
        "AL": ("Alabama",),
        "AK": ("Alaska",),
        "AZ": ("Arizona",),
        "AR": ("Arkansas",),
        "CA": ("California",),
        "CO": ("Colorado",),
        "CT": ("Connecticut",),
        "DC": ("District of Columbia", "Washington, D.C."),
        "DE": ("Delaware",),
        "FL": ("Florida",),
        "GA": ("Georgia",),
        "HI": ("Hawaii",),
        "IA": ("Iowa",),
        "ID": ("Idaho",),
        "IL": ("Illinois",),
        "IN": ("Indiana",),
        "KS": ("Kansas",),
        "KY": ("Kentucky",),
        "LA": ("Louisiana",),
        "MA": ("Massachusetts",),
        "MD": ("Maryland",),
        "ME": ("Maine",),
        "MI": ("Michigan",),
        "MN": ("Minnesota",),
        "MO": ("Missouri",),
        "MS": ("Mississippi",),
        "MT": ("Montana",),
        "NC": ("North Carolina",),
        "ND": ("North Dakota",),
        "NE": ("Nebraska",),
        "NH": ("New Hampshire",),
        "NJ": ("New Jersey",),
        "NM": ("New Mexico",),
        "NV": ("Nevada",),
        "NY": ("New York",),
        "OH": ("Ohio",),
        "OK": ("Oklahoma",),
        "OR": ("Oregon",),
        "PA": ("Pennsylvania",),
        "RI": ("Rhode Island",),
        "SC": ("South Carolina",),
        "SD": ("South Dakota",),
        "TN": ("Tennessee",),
        "TX": ("Texas",),
        "UT": ("Utah",),
        "VA": ("Virginia",),
        "VT": ("Vermont",),
        "WA": ("Washington",),
        "WI": ("Wisconsin",),
        "WV": ("West Virginia",),
        "WY": ("Wyoming",),
    },
    "CA": {
        "AB": ("Alberta",),
        "BC": ("British Columbia",),
        "MB": ("Manitoba",),
        "NB": ("New Brunswick",),
        "NL": ("Newfoundland and Labrador", "Newfoundland"),
        "NS": ("Nova Scotia",),
        "NT": ("Northwest Territories", "NWT"),
        "NU": ("Nunavut",),
        "ON": ("Ontario",),
        "PE": ("Prince Edward Island", "PEI"),
        "QC": ("Quebec",),
        "SK": ("Saskatchewan",),
        "YT": ("Yukon", "Yukon Territory"),
    },
}


def _spellings(code: str, names: tuple[str, ...]) -> frozenset[str]:
    """Return the normalized forms of a code and its names."""
    return frozenset(normalize_qualifier(text) for text in (code, *names))


_COUNTRY_SPELLINGS: dict[str, frozenset[str]] = {
    code: _spellings(code, (name, *COUNTRY_ALIASES.get(code, ())))
    for code, name in COUNTRY_NAMES.items()
}
_COUNTRY_CODES: dict[str, str] = {
    spelling: code
    for code, spellings in _COUNTRY_SPELLINGS.items()
    for spelling in spellings
}
_REGION_SPELLINGS: dict[str, dict[str, frozenset[str]]] = {
    country_code: {
        spelling: spellings
        for code, names in regions.items()
        for spellings in (_spellings(code, names),)
        for spelling in spellings
    }
    for country_code, regions in REGION_NAMES.items()
}


def place_aliases(name: str, territory: str, country: str) -> tuple[str, ...]:
    """Return the other names a place should be findable under.

    Args:
        name: The place's name, as stored in the gazetteer.
        territory: The territory it belongs to.
        country: The country it belongs to.

    Returns:
        The other names, which is none for most places.
    """
    return PLACE_ALIASES.get((name, territory, country), ())


@lru_cache(maxsize=1024)
def country_spellings(country: str) -> frozenset[str]:
    """Return every accepted spelling of a country.

    Args:
        country: A country's name or code, as stored in the gazetteer.

    Returns:
        The normalized spellings (see
        :func:`backend.spelling.normalize_qualifier`), including
        ``country`` itself.
    """
    normalized = normalize_qualifier(country)
    code = _COUNTRY_CODES.get(normalized)
    return _COUNTRY_SPELLINGS[code] if code else frozenset({normalized})


@lru_cache(maxsize=8192)
def territory_spellings(territory: str, country: str) -> frozenset[str]:
    """Return every accepted spelling of a state, province, or region.

    Args:
        territory: The territory's name, as stored in the gazetteer.
        country: The country it belongs to. Only US states and Canadian
            provinces have alternative spellings.

    Returns:
        The normalized spellings, including ``territory`` itself.
    """
    normalized = normalize_qualifier(territory)
    code = _COUNTRY_CODES.get(normalize_qualifier(country), "")
    known = _REGION_SPELLINGS.get(code, {})
    return known.get(normalized, frozenset({normalized}))
