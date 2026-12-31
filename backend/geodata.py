"""Static municipality gazetteer used to resolve an observer's location.

This module provides a small, self-contained "geocoder" backed entirely by
static data (no network access or third-party geocoding service is used).
A municipality is described by its name, territory (state/province/region),
country, and latitude/longitude in decimal degrees.

Municipality locations are persisted in the application's SQLAlchemy-managed
database (see :mod:`backend.models`), which is seeded on first use from the
bundled CSV source (``backend/data/municipalities.csv``) via
:func:`seed_municipalities_from_csv`.
"""

import csv
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session
from sqlalchemy.sql import ColumnElement

from .database import SessionLocal
from .models import Municipality as MunicipalityRow
from .place_aliases import country_spellings, territory_spellings
from .spelling import (
    MAX_SEARCH_KEYS,
    normalize_qualifier,
    query_keys,
    search_keys,
)

_DATA_DIR: Path = Path(__file__).resolve().parent / "data"
DEFAULT_CSV_PATH: Path = _DATA_DIR / "municipalities.csv"

_CSV_FIELDS: tuple[str, ...] = ("name", "territory", "country", "latitude", "longitude")

# Matches "<lat>, <lon>" or "<lat> <lon>", e.g. "48.8566, 2.3522" or
# "-33.8688 151.2093". Accepts an optional leading sign and decimals.
# The separator's two alternatives never compete for the same whitespace, so
# matching stays linear on hostile input such as "9" plus thousands of spaces.
_LAT_LON_RE = re.compile(
    r"^\s*(?P<lat>[+-]?\d+(?:\.\d+)?)(?:\s*,\s*|\s+)"
    r"(?P<lon>[+-]?\d+(?:\.\d+)?)\s*$"
)

#: Longest accepted location string. The longest label in the GeoNames
#: gazetteer (name, territory, and country) is under 280 characters.
MAX_COORDINATES_LENGTH: int = 300

_KM_PER_LIGHT_YEAR: float = 9_460_730_472_580.8

#: Cap on how many candidate matches an :class:`AmbiguousMunicipalityError`
#: message will list by name -- with the full GeoNames gazetteer imported,
#: a common name (e.g. "San Jose") can match hundreds of tiny places
#: worldwide, so the message is truncated for readability.
_MAX_LISTED_AMBIGUOUS_MATCHES: int = 10

#: How many times more inhabitants than the next largest a place needs, to be
#: chosen among places that share a name. High enough that similar places, such
#: as the two Cambridges, are still left for the user to choose from.
_CLEARLY_LARGER_FACTOR: int = 5

#: How many leading comma-separated parts of a query may belong to the place
#: name itself. A few GeoNames names contain commas (e.g. "Winkl, Kartitsch").
_MAX_NAME_PARTS: int = 8


def _prefix_upper_bound(text: str) -> Optional[str]:
    """Return the smallest string that sorts after every string starting with ``text``.

    Used to turn a prefix search into a plain ``>=``/``<`` range
    condition, e.g. "lon" -> "loo", so that
    ``search_name >= "lon" AND search_name < "loo"`` matches exactly the
    strings starting with "lon".

    Args:
        text: A non-empty prefix string.

    Returns:
        The upper bound string, or ``None`` if ``text``'s last character
        is already the maximum representable code point (in which case
        the caller should apply only the ``>=`` half of the range).
    """
    if not text:
        return None
    next_codepoint = ord(text[-1]) + 1
    if next_codepoint > 0x10FFFF:
        return None
    if 0xD800 <= next_codepoint <= 0xDFFF:
        # Surrogates cannot be encoded as UTF-8, so the database driver
        # rejects them. Skip to the next real character.
        next_codepoint = 0xE000
    return text[:-1] + chr(next_codepoint)


def _has_prefix(prefix: str) -> ColumnElement[bool]:
    """Return the condition that a search key starts with ``prefix``.

    Args:
        prefix: A non-empty folded prefix.

    Returns:
        A range condition on ``search_name`` that the index can serve.
    """
    condition = MunicipalityRow.search_name >= prefix
    upper_bound = _prefix_upper_bound(prefix)
    if upper_bound is None:
        return condition
    return and_(condition, MunicipalityRow.search_name < upper_bound)


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class LocationError(Exception):
    """Base class for all coordinate/municipality resolution failures."""


class InvalidCoordinatesError(LocationError):
    """Raised when a raw ``lat, lon`` string is malformed or out of range."""


class MunicipalityNotFoundError(LocationError):
    """Raised when no municipality matches the requested query."""


class AmbiguousMunicipalityError(LocationError):
    """Raised when more than one municipality matches an unqualified query."""

    def __init__(self, matches: list["Municipality"]) -> None:
        """Store the ambiguous matches and build a human-readable message.

        Args:
            matches: The set of municipalities that all matched the query.
        """
        self.matches = matches
        shown = matches[:_MAX_LISTED_AMBIGUOUS_MATCHES]
        label_counts = Counter(m.label for m in matches)
        # Identical labels can only be told apart by position.
        options = "; ".join(
            (
                f"{m.label} ({m.latitude:.4f}, {m.longitude:.4f})"
                if label_counts[m.label] > 1
                else m.label
            )
            for m in shown
        )
        remaining = len(matches) - len(shown)
        if remaining > 0:
            options += f"; and {remaining} more"
        hint = "Add a territory and/or country to disambiguate."
        if len(label_counts) < len(matches):
            hint = (
                "Add a territory and/or country, or enter the coordinates "
                "instead, to disambiguate."
            )
        super().__init__(f"Multiple municipalities match this query: {options}. {hint}")


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Municipality:
    """A single municipality entry from the gazetteer.

    Attributes:
        name: The municipality's common name (e.g. ``"Paris"``).
        territory: The state, province, or region it belongs to.
        country: The country it belongs to.
        latitude: Latitude in decimal degrees (positive is north).
        longitude: Longitude in decimal degrees (positive is east).
        population: Number of inhabitants, or 0 if it is not known.
    """

    name: str
    territory: str
    country: str
    latitude: float
    longitude: float
    population: int = 0

    @property
    def label(self) -> str:
        """Return a human-readable ``"name, territory, country"`` label."""
        return f"{self.name}, {self.territory}, {self.country}"


@dataclass(frozen=True)
class ResolvedLocation:
    """The outcome of resolving a user-supplied coordinates string.

    Attributes:
        latitude: Latitude in decimal degrees.
        longitude: Longitude in decimal degrees.
        label: A human-readable description of the resolved location.
    """

    latitude: float
    longitude: float
    label: str


# ---------------------------------------------------------------------------
# CSV parsing
# ---------------------------------------------------------------------------


def load_from_csv(path: "str | Path" = DEFAULT_CSV_PATH) -> list[Municipality]:
    """Parse a municipality gazetteer from a CSV file.

    The CSV must contain a header row with (at least) the columns
    ``name, territory, country, latitude, longitude``. Extra columns are
    ignored, and column order does not matter.

    Args:
        path: Path to the CSV file.

    Returns:
        A list of :class:`Municipality` instances, in file order.

    Raises:
        FileNotFoundError: If ``path`` does not exist.
        ValueError: If the header is missing required columns, or a row
            contains a non-numeric latitude/longitude.
    """
    path = Path(path)
    municipalities: list[Municipality] = []

    with path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        missing = set(_CSV_FIELDS) - set(reader.fieldnames or ())
        if missing:
            raise ValueError(
                f"CSV {path} is missing required column(s): {', '.join(sorted(missing))}"
            )

        for line_no, row in enumerate(reader, start=2):
            name = (row.get("name") or "").strip()
            territory = (row.get("territory") or "").strip()
            country = (row.get("country") or "").strip()
            if not name or not country:
                raise ValueError(
                    f"Malformed row {line_no} in {path}: name/country required"
                )
            try:
                latitude = float(row["latitude"])
                longitude = float(row["longitude"])
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    f"Malformed row {line_no} in {path}: invalid latitude/longitude"
                ) from exc

            municipalities.append(
                Municipality(
                    name=name,
                    territory=territory,
                    country=country,
                    latitude=latitude,
                    longitude=longitude,
                )
            )

    return municipalities


# ---------------------------------------------------------------------------
# Database-backed persistence
# ---------------------------------------------------------------------------


def seed_municipalities_from_csv(
    session: Session, csv_path: "str | Path" = DEFAULT_CSV_PATH
) -> int:
    """Populate the ``municipalities`` table from the CSV source.

    This is a no-op if the table is already populated, so it is safe to
    call unconditionally at application startup. A place gets one row per
    spelling it should be findable under (see
    :func:`backend.spelling.search_keys`).

    Args:
        session: An active SQLAlchemy session.
        csv_path: Path to the CSV file to seed from.

    Returns:
        The number of municipalities added (``0`` if the table was already
        populated).
    """
    already_seeded = session.query(MunicipalityRow.id).first() is not None
    if already_seeded:
        return 0

    municipalities = load_from_csv(csv_path)
    session.bulk_save_objects(
        [
            MunicipalityRow(
                name=m.name,
                territory=m.territory,
                country=m.country,
                latitude=m.latitude,
                longitude=m.longitude,
                search_name=search_key,
                population=0,
            )
            for m in municipalities
            for search_key in search_keys(m.name)
        ]
    )
    session.commit()
    return len(municipalities)


# ---------------------------------------------------------------------------
# Lookup index
# ---------------------------------------------------------------------------


class SqlMunicipalityGazetteer:
    """Municipality index backed directly by indexed SQL queries.

    This class never loads the full municipality table into Python memory
    or scans it. Instead, every lookup issues one or two narrowly-scoped SQL
    queries against indexed columns -- see :meth:`suggest` for why it uses
    two queries instead of one.

    This is what keeps text-completion fast even when the
    ``municipalities`` table holds millions of rows, e.g. after importing
    the full GeoNames gazetteer (see :mod:`backend.geonames_import`).

    A place can have several rows that differ only in ``search_name``. The
    lookups return such a place once.
    """

    #: Safety cap on how many rows an unqualified :meth:`find` query can
    #: return -- a common name can otherwise match hundreds of tiny
    #: places worldwide once the full GeoNames gazetteer is loaded.
    _MAX_FIND_RESULTS = 200

    def __init__(self, session_factory: Callable[[], Session] = SessionLocal) -> None:
        """Create a gazetteer that opens a short-lived session per query.

        Args:
            session_factory: A callable returning a new SQLAlchemy
                ``Session`` (defaults to the application's
                ``SessionLocal``). Each call to :meth:`find` or
                :meth:`suggest` opens and closes its own session, so
                this object is safe to share/cache across requests.
        """
        self._session_factory = session_factory

    def find(self, name: str, qualifier: Optional[str] = None) -> list[Municipality]:
        """Look up municipalities by name, optionally filtered further.

        Args:
            name: Municipality name (case/accent-insensitive, exact match).
                Curly apostrophes and dashes also match plain ones.
            qualifier: If given, restrict matches to this country, territory,
                or ``"territory, country"``. Common abbreviations and
                alternative names are accepted (see
                :func:`_filter_by_qualifier`).

        Returns:
            The municipalities matching the given criteria, at most
            :attr:`_MAX_FIND_RESULTS` if there is no ``qualifier``. Empty if
            none match.
        """
        session = self._session_factory()
        try:
            query = session.query(MunicipalityRow).filter(
                MunicipalityRow.search_name.in_(query_keys(name.strip()))
            )
            if not qualifier:
                # The cap must not cut off the largest places.
                query = query.order_by(MunicipalityRow.population.desc())
                query = query.limit(self._MAX_FIND_RESULTS)
            matches = [_row_to_municipality(row) for row in query.all()]
        finally:
            session.close()

        matches = list(dict.fromkeys(matches))
        if qualifier:
            matches = _filter_by_qualifier(matches, qualifier)
        return matches

    def suggest(self, prefix: str, limit: int = 10) -> list[Municipality]:
        """Return municipalities whose name starts with ``prefix``.

        Intended for text-completion in a search-as-you-type UI. Matching
        is case/accent-insensitive and based on the municipality's
        ``name`` only. Results are ranked by population (descending) so
        that well-known places surface first, with ties broken
        alphabetically.

        Implemented as a ``search_name >= prefix AND search_name < upper_bound``
        range condition (rather than ``LIKE 'prefix%'``). This is
        deliberate: SQLite's ``LIKE`` is case-insensitive by default,
        which disables its usual "turn LIKE into an index range scan"
        optimization (a case-sensitive BINARY index can't safely serve a
        case-insensitive comparison) -- so a naive ``LIKE`` query here
        falls back to a full table scan, taking seconds against a
        multi-million-row GeoNames-scale table instead of milliseconds.
        A plain ``>=``/``<`` range always uses the ``search_name`` index.

        The query runs in two phases to avoid a second, subtler
        slow-down: a short, common prefix (e.g. "a" or "san") can match
        tens of thousands of rows, and ranking *those* by population
        would otherwise force SQLite to fetch every matching row from
        the main table just to read its ``population`` -- before it can
        even sort -- which is slow (hundreds of milliseconds or more) at
        GeoNames scale. Instead:

        1. Select just the ``id`` column, filtered/sorted/limited using
           only ``ix_municipalities_suggest_cover`` (a covering index
           over ``search_name``, ``population``, ``name``, ``territory``,
           ``country``) -- so SQLite never touches the main table for
           this step.
        2. Fetch the full rows for just those few ids.

        Args:
            prefix: The partial municipality name typed by the user. A
                blank/whitespace-only prefix yields no suggestions.
            limit: Maximum number of suggestions to return.

        Returns:
            Matching municipalities, truncated to ``limit`` entries.
            Empty if ``prefix`` is blank or nothing matches.
        """
        prefixes = query_keys(prefix.strip())
        if not prefixes[0]:
            return []

        # Several spellings of one place can share a prefix, so fetch enough
        # rows to fill the list after duplicates are dropped.
        max_rows = limit * MAX_SEARCH_KEYS

        session = self._session_factory()
        try:
            id_query = session.query(MunicipalityRow.id).filter(
                or_(*(_has_prefix(text) for text in prefixes))
            )
            ordered_ids = [
                row.id
                for row in id_query.order_by(
                    MunicipalityRow.population.desc(),
                    MunicipalityRow.name,
                    MunicipalityRow.territory,
                    MunicipalityRow.country,
                )
                .limit(max_rows)
                .all()
            ]
            if not ordered_ids:
                return []

            rows_by_id = {
                row.id: row
                for row in session.query(MunicipalityRow)
                .filter(MunicipalityRow.id.in_(ordered_ids))
                .all()
            }
            matches = [
                _row_to_municipality(rows_by_id[municipality_id])
                for municipality_id in ordered_ids
                if municipality_id in rows_by_id
                and rows_by_id[municipality_id].search_name.startswith(tuple(prefixes))
            ]
            return list(dict.fromkeys(matches))[:limit]
        finally:
            session.close()

    def __len__(self) -> int:
        session = self._session_factory()
        try:
            # pylint: disable-next=not-callable
            return session.query(func.count(MunicipalityRow.id)).scalar() or 0
        finally:
            session.close()


def _row_to_municipality(row: MunicipalityRow) -> Municipality:
    """Convert a Municipality ORM row to the dataclass."""
    return Municipality(
        name=row.name,
        territory=row.territory,
        country=row.country,
        latitude=row.latitude,
        longitude=row.longitude,
        population=row.population,
    )


def _filter_by_qualifier(
    matches: list[Municipality], qualifier: str
) -> list[Municipality]:
    """Keep the municipalities that a territory and/or country describes.

    Whole strings are compared instead of being split at commas, because
    some territory and country names contain commas themselves (e.g.
    "Washington, D.C." or "Bonaire, Sint Eustatius and Saba").

    Args:
        matches: The municipalities to filter.
        qualifier: A country, a territory, or ``"territory, country"``.

    Returns:
        The matching municipalities, in their original order. A name that is
        both a country and a territory (e.g. "Georgia") means the country,
        unless no municipality matches there. Two-letter codes such as "CA"
        are too ambiguous for that, so they match either.
    """
    wanted = normalize_qualifier(qualifier)
    by_country: list[Municipality] = []
    by_territory: list[Municipality] = []
    by_either: list[Municipality] = []
    by_both: list[Municipality] = []
    for match in matches:
        countries = country_spellings(match.country)
        territories = territory_spellings(match.territory, match.country)
        if wanted in countries:
            by_country.append(match)
        if wanted in territories:
            by_territory.append(match)
        if wanted in countries or wanted in territories:
            by_either.append(match)
        if any(f"{t}, {c}" == wanted for t in territories for c in countries):
            by_both.append(match)

    if len(wanted) == 2:
        return by_either
    return by_country or by_territory or by_both


# ---------------------------------------------------------------------------
# Coordinate parsing and resolution
# ---------------------------------------------------------------------------


def try_parse_lat_lon(text: str) -> Optional[tuple[float, float]]:
    """Attempt to parse ``text`` as a raw ``"lat, lon"`` coordinate pair.

    Args:
        text: The candidate coordinate string.

    Returns:
        A ``(latitude, longitude)`` tuple if ``text`` matches the expected
        numeric pattern, or ``None`` if it does not look like coordinates
        at all (in which case the caller should try a municipality lookup
        instead).

    Raises:
        InvalidCoordinatesError: If ``text`` looks like a coordinate pair
            but the values are out of the valid latitude/longitude range.
    """
    match = _LAT_LON_RE.match(text)
    if match is None:
        return None

    lat = float(match.group("lat"))
    lon = float(match.group("lon"))
    if not -90.0 <= lat <= 90.0:
        raise InvalidCoordinatesError(f"Latitude {lat} is out of range (-90 to 90).")
    if not -180.0 <= lon <= 180.0:
        raise InvalidCoordinatesError(f"Longitude {lon} is out of range (-180 to 180).")
    return lat, lon


def _find_matches(text: str, gazetteer: SqlMunicipalityGazetteer) -> list[Municipality]:
    """Look up a place name that may be followed by a territory and country.

    Everything before the first comma is tried as the name first. If that
    finds nothing, longer names are tried, since the name itself may contain
    commas.

    Args:
        text: The place text, not starting with a comma.
        gazetteer: The municipality index to search.

    Returns:
        The matches for the shortest name that has any. Empty if none do.
    """
    parts = text.split(",")
    for name_length in range(1, min(len(parts), _MAX_NAME_PARTS) + 1):
        name = ",".join(parts[:name_length])
        qualifier = ",".join(parts[name_length:]).strip(", ")
        matches = gazetteer.find(name, qualifier)
        if matches:
            return matches
    return []


def _clearly_largest(matches: list[Municipality]) -> Optional[Municipality]:
    """Return the place that someone most likely means by a shared name.

    Args:
        matches: At least two municipalities that match the same query.

    Returns:
        The most populous one if it has at least
        :data:`_CLEARLY_LARGER_FACTOR` times as many inhabitants as the
        next, or ``None`` if they are too similar or no population is known.
    """
    largest, second = sorted(matches, key=lambda m: m.population, reverse=True)[:2]
    if largest.population == 0:
        return None
    if largest.population < _CLEARLY_LARGER_FACTOR * second.population:
        return None
    return largest


def resolve_coordinates(
    coordinates: str, gazetteer: SqlMunicipalityGazetteer
) -> ResolvedLocation:
    """Resolve a user-supplied ``coordinates`` search parameter.

    Accepts either:

    * Raw decimal coordinates, e.g. ``"48.8566, 2.3522"``.
    * A municipality name, e.g. ``"Paris"``.
    * A municipality name with a country or territory, e.g.
      ``"Paris, France"``, ``"Paris, Texas"``, or ``"Paris, TX"``.
    * A municipality name with a territory and country, e.g.
      ``"Paris, Texas, United States"``.

    If several municipalities match, one that is much larger than the
    others is used.

    Args:
        coordinates: The raw value of the ``coordinates`` query parameter.
        gazetteer: The municipality index to search when ``coordinates``
            is not a raw lat/lon pair.

    Returns:
        A :class:`ResolvedLocation` with the latitude, longitude, and a
        human-readable label describing the resolved location.

    Raises:
        InvalidCoordinatesError: If ``coordinates`` is empty, is longer
            than :data:`MAX_COORDINATES_LENGTH`, or looks like a lat/lon
            pair but is out of range.
        MunicipalityNotFoundError: If no municipality matches the query.
        AmbiguousMunicipalityError: If more than one municipality matches
            an under-specified query (e.g. name only, when multiple
            municipalities share that name) and none is much larger than
            the others.
    """
    if len(coordinates) > MAX_COORDINATES_LENGTH:
        raise InvalidCoordinatesError(
            f"Coordinates must be at most {MAX_COORDINATES_LENGTH} characters long."
        )
    text = coordinates.strip()
    if not text:
        raise InvalidCoordinatesError("Coordinates must not be empty.")

    lat_lon = try_parse_lat_lon(text)
    if lat_lon is not None:
        lat, lon = lat_lon
        return ResolvedLocation(
            latitude=lat, longitude=lon, label=f"{lat:.4f}, {lon:.4f}"
        )

    # Leading commas would otherwise leave the place name empty.
    text = text.lstrip(", ")
    if not text:
        raise InvalidCoordinatesError("Coordinates must not be empty.")

    matches = _find_matches(text, gazetteer)
    if not matches:
        raise MunicipalityNotFoundError(
            f"No municipality found matching '{coordinates}'."
        )
    if len(matches) > 1:
        # Accents are ignored, so "Tehran, Tehran, Iran" also finds "Tehrān".
        # A label copied from the suggestions should still mean that place.
        exact = [match for match in matches if match.label == text]
        matches = exact if len(exact) == 1 else matches
    municipality = matches[0] if len(matches) == 1 else _clearly_largest(matches)
    if municipality is None:
        raise AmbiguousMunicipalityError(matches)

    return ResolvedLocation(
        latitude=municipality.latitude,
        longitude=municipality.longitude,
        label=municipality.label,
    )


# ---------------------------------------------------------------------------
# Module-level singleton
# ---------------------------------------------------------------------------

_gazetteer: Optional[SqlMunicipalityGazetteer] = None


def get_gazetteer() -> SqlMunicipalityGazetteer:
    """Return the process-wide municipality gazetteer, building it on first use.

    Municipality data is read from the application's SQLAlchemy-managed
    database (seeded from ``backend/data/municipalities.csv`` at startup,
    see :func:`seed_municipalities_from_csv`, or, for production-scale
    deployments, from the full GeoNames gazetteer, see
    :mod:`backend.scripts.import_geonames`).

    The returned gazetteer is always a :class:`SqlMunicipalityGazetteer`,
    which queries the database directly (via indexed columns) rather
    than loading every row into memory, so lookups stay fast regardless
    of how many municipalities are in the table.

    Returns:
        The shared gazetteer instance.
    """
    global _gazetteer  # pylint: disable=global-statement
    if _gazetteer is None:
        _gazetteer = SqlMunicipalityGazetteer()
    return _gazetteer


def reset_gazetteer_cache() -> None:
    """Clear the cached gazetteer singleton (primarily for use in tests)."""
    global _gazetteer  # pylint: disable=global-statement
    _gazetteer = None


def light_years_to_km(distance_ly: float) -> float:
    """Convert a distance in light-years to kilometers.

    Args:
        distance_ly: Distance in light-years.

    Returns:
        The equivalent distance in kilometers.
    """
    return distance_ly * _KM_PER_LIGHT_YEAR
