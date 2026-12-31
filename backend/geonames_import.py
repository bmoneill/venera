"""Streaming importer for the GeoNames ``allCountries.txt`` gazetteer.

GeoNames (https://www.geonames.org/) publishes a free, worldwide
gazetteer as two plain-text, tab-separated files:

* ``allCountries.txt`` -- every named geographical feature GeoNames
  knows about (tens of millions of rows, ~1.5+ GB uncompressed). Each
  row has a "feature class"; populated places (cities, towns, villages)
  use feature class ``"P"``.
* ``admin1CodesASCII.txt`` -- a small lookup table mapping
  ``"<country code>.<admin1 code>"`` (e.g. ``"US.NY"``) to the name of
  that first-level administrative division (state/province/region).

This module streams ``allCountries.txt`` line-by-line -- it never reads
the file into memory -- filters it down to populated places, joins in
the admin1 region name and full country name, and bulk-inserts the
result into a new table using batched, low-overhead SQLAlchemy Core
``INSERT`` statements (not the ORM, which is far slower for millions of
rows). The new table then replaces the application's ``municipalities``
table (see :mod:`backend.models`) in the same transaction, so readers see
either all of the old rows or all of the new ones.

See ``backend/scripts/import_geonames.py`` for the command-line entry
point.
"""

from dataclasses import dataclass
from pathlib import Path  # pylint: disable=unused-import  # used in annotations
from typing import Callable, Iterable, Iterator, Optional

from sqlalchemy import MetaData, insert, select
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.schema import CreateTable, DropTable

from .countries import country_name
from .models import Municipality as MunicipalityRow
from .place_aliases import place_aliases
from .spelling import search_keys

#: GeoNames feature codes (all feature class "P") that are excluded by
#: default: "sections" of a populated place (basically neighborhoods,
#: not independently-locatable places), sub-city/village localities too
#: minor to be a useful search result, and places that no longer exist:
#: abandoned (PPLQ), historical (PPLH), and destroyed (PPLW) places, and
#: historical capitals (PPLCH). See https://www.geonames.org/export/codes.html
#: for the full list.
DEFAULT_EXCLUDED_FEATURE_CODES: frozenset[str] = frozenset(
    {"PPLX", "PPLL", "PPLQ", "PPLH", "PPLW", "PPLCH"}
)

#: Number of rows buffered in memory before each bulk ``INSERT``.
DEFAULT_BATCH_SIZE: int = 20_000

_TABLE = MunicipalityRow.__table__
_STAGING_TABLE_NAME = "municipalities_import"

# Column indices within a tab-separated allCountries.txt row. See
# https://download.geonames.org/export/dump/readme.txt for the full spec.
_COL_NAME = 1
_COL_ASCIINAME = 2
_COL_LATITUDE = 4
_COL_LONGITUDE = 5
_COL_FEATURE_CLASS = 6
_COL_FEATURE_CODE = 7
_COL_COUNTRY_CODE = 8
_COL_ADMIN1_CODE = 10
_COL_POPULATION = 14
_MIN_COLUMNS = 15

_POPULATED_PLACE_FEATURE_CLASS = "P"
#: The admin1 code GeoNames uses when a place's division is not specified.
_UNSPECIFIED_ADMIN1_CODE = "00"


@dataclass(frozen=True)
class GeonamesRow:
    """A single populated place parsed from ``allCountries.txt``."""

    name: str
    ascii_name: str
    territory: str
    country: str
    latitude: float
    longitude: float
    population: int


def load_admin1_names(path: str | Path) -> dict[str, str]:
    """Parse ``admin1CodesASCII.txt`` into a ``code -> name`` lookup.

    This file is small (a few thousand rows) so it is loaded in full;
    only ``allCountries.txt`` requires streaming.

    Args:
        path: Path to ``admin1CodesASCII.txt``.

    Returns:
        A dict mapping ``"<country code>.<admin1 code>"`` (e.g.
        ``"US.NY"``) to the region's name (e.g. ``"New York"``).
    """
    names: dict[str, str] = {}
    with open(path, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.rstrip("\n")
            if not line:
                continue
            parts = line.split("\t")
            if len(parts) < 2:
                continue
            code, name = parts[0], parts[1]
            names[code] = name
    return names


def iter_populated_places(
    all_countries_path: str | Path,
    admin1_names: dict[str, str],
    exclude_feature_codes: frozenset[str] = DEFAULT_EXCLUDED_FEATURE_CODES,
) -> Iterator[GeonamesRow]:
    """Stream populated places out of ``allCountries.txt``.

    Reads the file one line at a time (constant memory use regardless of
    file size), filtering to rows with feature class ``"P"`` and
    excluding any feature code in ``exclude_feature_codes``.

    Args:
        all_countries_path: Path to GeoNames' ``allCountries.txt``.
        admin1_names: The ``code -> name`` map from
            :func:`load_admin1_names`, used to resolve each row's
            territory (state/province/region) name.
        exclude_feature_codes: Feature codes to skip even though they
            share feature class ``"P"`` (see
            :data:`DEFAULT_EXCLUDED_FEATURE_CODES`).

    Yields:
        One :class:`GeonamesRow` per qualifying line, in file order.
        Malformed lines (too few columns, non-numeric lat/lon/population)
        are silently skipped.
    """
    with open(all_countries_path, "r", encoding="utf-8") as fh:
        for line in fh:
            columns = line.rstrip("\n").split("\t")
            if len(columns) < _MIN_COLUMNS:
                continue
            if columns[_COL_FEATURE_CLASS] != _POPULATED_PLACE_FEATURE_CLASS:
                continue
            if columns[_COL_FEATURE_CODE] in exclude_feature_codes:
                continue

            name = columns[_COL_NAME].strip()
            if not name:
                continue

            country_code = columns[_COL_COUNTRY_CODE].strip()
            admin1_code = columns[_COL_ADMIN1_CODE].strip()

            territory = None
            if admin1_code:
                territory = admin1_names.get(f"{country_code}.{admin1_code}")
            if not territory:
                if admin1_code == _UNSPECIFIED_ADMIN1_CODE:
                    admin1_code = ""
                territory = admin1_code or country_name(country_code)

            try:
                latitude = float(columns[_COL_LATITUDE])
                longitude = float(columns[_COL_LONGITUDE])
            except ValueError:
                continue

            try:
                population = int(columns[_COL_POPULATION] or 0)
            except ValueError:
                population = 0

            yield GeonamesRow(
                name=name,
                ascii_name=columns[_COL_ASCIINAME].strip(),
                territory=territory,
                country=country_name(country_code),
                latitude=latitude,
                longitude=longitude,
                population=population,
            )


def _to_row_mappings(row: GeonamesRow) -> list[dict]:
    """Convert a :class:`GeonamesRow` into ``municipalities`` row mappings.

    Returns:
        One mapping per spelling the place should be findable under.
    """
    keys = search_keys(row.name, row.ascii_name)
    for alias in place_aliases(row.name, row.territory, row.country):
        keys += search_keys(alias)
    return [
        {
            "name": row.name,
            "search_name": search_key,
            "territory": row.territory,
            "country": row.country,
            "latitude": row.latitude,
            "longitude": row.longitude,
            "population": row.population,
        }
        for search_key in dict.fromkeys(keys)
    ]


def _batched(rows: Iterable[GeonamesRow], batch_size: int) -> Iterator[list[dict]]:
    """Group an iterable of :class:`GeonamesRow` into row-mapping batches."""
    batch: list[dict] = []
    for row in rows:
        batch.extend(_to_row_mappings(row))
        if len(batch) >= batch_size:
            yield batch
            batch = []
    if batch:
        yield batch


def _use_wal(connection: Connection) -> None:
    """Switch a SQLite database to write-ahead logging.

    With SQLite's default rollback journal, a transaction this large locks
    out readers long before it commits. In WAL mode readers keep seeing the
    old data until the commit, and a killed import leaves only log entries
    that SQLite ignores. The mode is stored in the database file, and other
    open connections pick it up by themselves.
    """
    connection.exec_driver_sql("PRAGMA journal_mode = WAL").close()
    # SQLite only opens the log on the next read, and a checkpoint before that
    # fails with "database table is locked".
    connection.execute(select(_TABLE.c.id).limit(1)).close()
    connection.commit()


def _truncate_wal(connection: Connection) -> None:
    """Move committed data out of SQLite's log and free the log's disk space.

    The log grows to the size of the import, and SQLite would otherwise keep
    it that large while the application has the database open.
    """
    connection.exec_driver_sql("PRAGMA wal_checkpoint(TRUNCATE)").close()
    connection.commit()


def _insert_rows(
    connection: Connection,
    rows: Iterable[GeonamesRow],
    batch_size: int,
    progress_every: int,
    on_progress: Optional[Callable[[int], None]],
) -> int:
    """Create the staging table and fill it.

    The table has no secondary indexes yet, because building them once at
    the end is much faster than updating them for every row.

    Returns:
        The number of rows inserted.
    """
    staging = _TABLE.to_metadata(MetaData(), name=_STAGING_TABLE_NAME)
    connection.execute(CreateTable(staging))

    insert_stmt = insert(staging)
    total_inserted = 0
    next_progress_at = progress_every
    for batch in _batched(rows, batch_size):
        connection.execute(insert_stmt, batch)
        total_inserted += len(batch)
        if on_progress is not None and total_inserted >= next_progress_at:
            on_progress(total_inserted)
            next_progress_at += progress_every

    if on_progress is not None:
        on_progress(total_inserted)
    return total_inserted


def _swap_in_staging_table(connection: Connection) -> None:
    """Replace the ``municipalities`` table with the filled staging table.

    Index names are unique per database, so the indexes that the model
    declares can only be created once the old table is gone.
    """
    connection.execute(DropTable(_TABLE))
    connection.exec_driver_sql(
        f"ALTER TABLE {_STAGING_TABLE_NAME} RENAME TO {_TABLE.name}"
    )
    for index in sorted(_TABLE.indexes, key=lambda index: str(index.name)):
        index.create(connection)


def import_geonames(
    engine: Engine,
    all_countries_path: str | Path,
    admin1_codes_path: str | Path,
    *,
    batch_size: int = DEFAULT_BATCH_SIZE,
    exclude_feature_codes: frozenset[str] = DEFAULT_EXCLUDED_FEATURE_CODES,
    replace_existing: bool = False,
    progress_every: int = 500_000,
    on_progress: Optional[Callable[[int], None]] = None,
) -> int:
    """Import GeoNames populated places into the ``municipalities`` table.

    Streams ``allCountries.txt`` (never loading it fully into memory),
    filters it down to populated places, and bulk-inserts the result in
    batches into a new table that then replaces ``municipalities``. Uses
    SQLAlchemy Core (not the ORM) since ORM object construction is far too
    slow for a multi-million-row import.

    Everything happens in one transaction. The application can keep reading
    the old rows during the import, and an interrupted import changes
    nothing. SQLite databases are left in WAL mode (see :func:`_use_wal`).

    Args:
        engine: The SQLAlchemy engine to import into.
        all_countries_path: Path to GeoNames' ``allCountries.txt``.
        admin1_codes_path: Path to GeoNames' ``admin1CodesASCII.txt``.
        batch_size: Approximate number of rows per ``INSERT`` statement.
        exclude_feature_codes: Populated-place feature codes to skip
            (see :data:`DEFAULT_EXCLUDED_FEATURE_CODES`).
        replace_existing: If ``True``, replace all existing
            ``municipalities`` rows with the imported ones. If ``False``
            (default) and the table is already populated, the import is
            skipped entirely (mirrors
            :func:`backend.geodata.seed_municipalities_from_csv`'s
            no-op-when-seeded behavior).
        progress_every: Log a progress update via ``on_progress`` every
            this many rows inserted.
        on_progress: Optional callback invoked with the running count of
            rows inserted every ``progress_every`` rows, for progress
            reporting in a CLI.

    Returns:
        The number of rows inserted (``0`` if the table was already
        populated and ``replace_existing`` is ``False``). A place with
        several spellings counts once per spelling.

    Raises:
        ValueError: If ``allCountries.txt`` contains no populated places.
            The existing rows are kept.
    """
    is_sqlite = engine.dialect.name == "sqlite"

    with engine.connect() as connection:
        if is_sqlite:
            _use_wal(connection)
            # An interrupted import can leave a large log behind.
            _truncate_wal(connection)

        with connection.begin():
            if is_sqlite:
                # Python's driver only opens a transaction before INSERT and
                # the like, so CREATE TABLE would be committed on its own.
                connection.exec_driver_sql("BEGIN IMMEDIATE")

            already_seeded = (
                connection.execute(select(_TABLE.c.id).limit(1)).first() is not None
            )
            if already_seeded and not replace_existing:
                return 0

            admin1_names = load_admin1_names(admin1_codes_path)
            rows = iter_populated_places(
                all_countries_path, admin1_names, exclude_feature_codes
            )
            total_inserted = _insert_rows(
                connection, rows, batch_size, progress_every, on_progress
            )
            if total_inserted == 0:
                raise ValueError(f"No populated places found in {all_countries_path}.")
            _swap_in_staging_table(connection)

        if is_sqlite:
            _truncate_wal(connection)

    return total_inserted
