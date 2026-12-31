"""Tests for the streaming GeoNames importer (``backend.geonames_import``)."""

import os
import signal
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker

from backend import geodata, geonames_import
from backend.database import Base
from backend.models import Municipality as MunicipalityRow

# A handful of rows in the exact tab-separated allCountries.txt format
# (19 columns; see https://download.geonames.org/export/dump/readme.txt).
_SAMPLE_ROWS = [
    # A normal populated place with a known admin1 region -> included.
    [
        "1",
        "Testville",
        "Testville",
        "",
        "40.7128",
        "-74.0060",
        "P",
        "PPL",
        "US",
        "",
        "NY",
        "061",
        "",
        "",
        "8000000",
        "",
        "10",
        "America/New_York",
        "2020-01-01",
    ],
    # A mountain (feature class T) -> excluded (not a populated place).
    [
        "2",
        "Test Mountain",
        "Test Mountain",
        "",
        "40.0",
        "-74.0",
        "T",
        "PK",
        "US",
        "",
        "NY",
        "",
        "",
        "",
        "0",
        "",
        "1200",
        "America/New_York",
        "2020-01-01",
    ],
    # A "section of populated place" -> excluded by default feature codes.
    [
        "3",
        "TestSection",
        "TestSection",
        "",
        "40.7",
        "-74.1",
        "P",
        "PPLX",
        "US",
        "",
        "NY",
        "",
        "",
        "",
        "0",
        "",
        "5",
        "America/New_York",
        "2020-01-01",
    ],
    # Accented name, admin1 code with no admin1CodesASCII entry -> falls
    # back to the raw admin1 code as the territory.
    [
        "4",
        "São Testo",
        "Sao Testo",
        "",
        "-23.5",
        "-46.6",
        "P",
        "PPL",
        "BR",
        "",
        "27",
        "",
        "",
        "",
        "12000",
        "",
        "760",
        "America/Sao_Paulo",
        "2020-01-01",
    ],
    # No admin1 code at all -> falls back to the country name.
    [
        "5",
        "Prishtina Testburg",
        "Prishtina Testburg",
        "",
        "42.6",
        "21.1",
        "P",
        "PPL",
        "XK",
        "",
        "",
        "",
        "",
        "",
        "5000",
        "",
        "570",
        "Europe/Belgrade",
        "2020-01-01",
    ],
    # Malformed: too few columns -> skipped.
    ["6", "Broken", "Broken", "", "1.0", "1.0", "P", "PPL"],
]

_SAMPLE_ADMIN1 = "US.NY\tNew York\tNew York\t5128638\n"


@pytest.fixture
def all_countries_path(tmp_path):
    path = tmp_path / "allCountries.txt"
    content = "\n".join("\t".join(row) for row in _SAMPLE_ROWS) + "\n"
    path.write_text(content, encoding="utf-8")
    return path


@pytest.fixture
def admin1_codes_path(tmp_path):
    path = tmp_path / "admin1CodesASCII.txt"
    path.write_text(_SAMPLE_ADMIN1, encoding="utf-8")
    return path


@pytest.fixture
def engine():
    eng = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=eng)
    return eng


# ---------------------------------------------------------------------------
# load_admin1_names
# ---------------------------------------------------------------------------


class TestLoadAdmin1Names:
    def test_parses_code_to_name(self, admin1_codes_path):
        names = geonames_import.load_admin1_names(admin1_codes_path)
        assert names["US.NY"] == "New York"

    def test_returns_empty_dict_for_empty_file(self, tmp_path):
        path = tmp_path / "empty.txt"
        path.write_text("", encoding="utf-8")
        assert geonames_import.load_admin1_names(path) == {}


# ---------------------------------------------------------------------------
# iter_populated_places
# ---------------------------------------------------------------------------


class TestIterPopulatedPlaces:
    def test_filters_to_populated_places_only(
        self, all_countries_path, admin1_codes_path
    ):
        admin1_names = geonames_import.load_admin1_names(admin1_codes_path)
        rows = list(
            geonames_import.iter_populated_places(all_countries_path, admin1_names)
        )
        names = {row.name for row in rows}
        assert "Testville" in names
        assert "Test Mountain" not in names  # feature class T

    def test_excludes_default_noise_feature_codes(
        self, all_countries_path, admin1_codes_path
    ):
        admin1_names = geonames_import.load_admin1_names(admin1_codes_path)
        rows = list(
            geonames_import.iter_populated_places(all_countries_path, admin1_names)
        )
        assert "TestSection" not in {row.name for row in rows}

    def test_resolves_territory_from_admin1_codes(
        self, all_countries_path, admin1_codes_path
    ):
        admin1_names = geonames_import.load_admin1_names(admin1_codes_path)
        rows = list(
            geonames_import.iter_populated_places(all_countries_path, admin1_names)
        )
        testville = next(row for row in rows if row.name == "Testville")
        assert testville.territory == "New York"
        assert testville.country == "United States"
        assert testville.population == 8000000
        assert testville.latitude == pytest.approx(40.7128)
        assert testville.longitude == pytest.approx(-74.0060)

    def test_falls_back_to_raw_admin1_code_when_unmapped(
        self, all_countries_path, admin1_codes_path
    ):
        admin1_names = geonames_import.load_admin1_names(admin1_codes_path)
        rows = list(
            geonames_import.iter_populated_places(all_countries_path, admin1_names)
        )
        sao_testo = next(row for row in rows if row.name == "São Testo")
        assert sao_testo.territory == "27"
        assert sao_testo.country == "Brazil"

    def test_falls_back_to_country_name_when_no_admin1_code(
        self, all_countries_path, admin1_codes_path
    ):
        admin1_names = geonames_import.load_admin1_names(admin1_codes_path)
        rows = list(
            geonames_import.iter_populated_places(all_countries_path, admin1_names)
        )
        row = next(row for row in rows if row.name == "Prishtina Testburg")
        assert row.territory == "Kosovo"
        assert row.country == "Kosovo"

    def test_skips_malformed_rows(self, all_countries_path, admin1_codes_path):
        admin1_names = geonames_import.load_admin1_names(admin1_codes_path)
        rows = list(
            geonames_import.iter_populated_places(all_countries_path, admin1_names)
        )
        assert "Broken" not in {row.name for row in rows}

    def test_is_lazy_and_streaming(self):
        """Calling the function should not eagerly open/read the file."""
        generator = geonames_import.iter_populated_places(
            "/this/path/does/not/exist.txt", {}
        )
        with pytest.raises(FileNotFoundError):
            next(generator)


# ---------------------------------------------------------------------------
# import_geonames
# ---------------------------------------------------------------------------


class TestImportGeonames:
    def test_inserts_expected_rows(self, engine, all_countries_path, admin1_codes_path):
        inserted = geonames_import.import_geonames(
            engine, all_countries_path, admin1_codes_path
        )
        assert inserted == 3  # Testville, São Testo, Prishtina Testburg

        session_factory = sessionmaker(bind=engine)
        session = session_factory()
        try:
            names = {row.name for row in session.query(MunicipalityRow).all()}
            assert names == {"Testville", "São Testo", "Prishtina Testburg"}
        finally:
            session.close()

    def test_populates_search_name_ascii_folded(
        self, engine, all_countries_path, admin1_codes_path
    ):
        geonames_import.import_geonames(engine, all_countries_path, admin1_codes_path)
        session_factory = sessionmaker(bind=engine)
        session = session_factory()
        try:
            row = (
                session.query(MunicipalityRow)
                .filter(MunicipalityRow.name == "São Testo")
                .one()
            )
            assert row.search_name == "sao testo"
        finally:
            session.close()

    def test_is_a_no_op_when_already_populated(
        self, engine, all_countries_path, admin1_codes_path
    ):
        geonames_import.import_geonames(engine, all_countries_path, admin1_codes_path)
        second = geonames_import.import_geonames(
            engine, all_countries_path, admin1_codes_path
        )
        assert second == 0

        session_factory = sessionmaker(bind=engine)
        session = session_factory()
        try:
            assert session.query(MunicipalityRow).count() == 3
        finally:
            session.close()

    def test_replace_existing_clears_old_rows_first(
        self, engine, all_countries_path, admin1_codes_path
    ):
        geonames_import.import_geonames(engine, all_countries_path, admin1_codes_path)
        second = geonames_import.import_geonames(
            engine, all_countries_path, admin1_codes_path, replace_existing=True
        )
        assert second == 3

        session_factory = sessionmaker(bind=engine)
        session = session_factory()
        try:
            assert session.query(MunicipalityRow).count() == 3
        finally:
            session.close()

    def test_respects_custom_batch_size(
        self, engine, all_countries_path, admin1_codes_path
    ):
        inserted = geonames_import.import_geonames(
            engine, all_countries_path, admin1_codes_path, batch_size=1
        )
        assert inserted == 3

    def test_reports_progress(self, engine, all_countries_path, admin1_codes_path):
        progress_calls = []
        geonames_import.import_geonames(
            engine,
            all_countries_path,
            admin1_codes_path,
            batch_size=1,
            progress_every=1,
            on_progress=progress_calls.append,
        )
        assert len(progress_calls) > 0
        assert progress_calls[-1] == 3

    def test_excludes_places_that_no_longer_exist(self, tmp_path, admin1_codes_path):
        path = tmp_path / "former.txt"
        codes = ["PPL", "PPLCH", "PPLH", "PPLQ", "PPLW"]
        path.write_text(
            "".join(_geonames_line(f"Place {code}", code=code) for code in codes),
            encoding="utf-8",
        )
        rows = geonames_import.iter_populated_places(path, {})
        assert [row.name for row in rows] == ["Place PPL"]

    def test_places_are_findable_by_name_and_ascii_name(
        self, file_engine, tmp_path, admin1_codes_path
    ):
        path = tmp_path / "accents.txt"
        path.write_text(
            _geonames_line("Łódź", "Lodz")
            + _geonames_line("Köln", "Koeln")
            + _geonames_line("Асенова махала", "Asenova makhala")
            + _geonames_line("Ndumba Segundo", "NdumbaSegundo"),
            encoding="utf-8",
        )
        geonames_import.import_geonames(file_engine, path, admin1_codes_path)
        gazetteer = geodata.SqlMunicipalityGazetteer(sessionmaker(bind=file_engine))
        for query, name in [
            ("Łódź", "Łódź"),
            ("Lodz", "Łódź"),
            ("Köln", "Köln"),
            ("Koln", "Köln"),
            ("Koeln", "Köln"),
            ("Асенова махала", "Асенова махала"),
            ("Asenova makhala", "Асенова махала"),
            ("Ndumba Segundo", "Ndumba Segundo"),
        ]:
            assert [m.name for m in gazetteer.find(query)] == [name]
            assert [m.name for m in gazetteer.suggest(query)] == [name]


    def test_admin1_code_00_means_no_territory(self, tmp_path):
        path = tmp_path / "unspecified.txt"
        path.write_text(
            _geonames_line("Gibraltar", country="GI", admin1="00"), encoding="utf-8"
        )
        (row,) = geonames_import.iter_populated_places(path, {})
        assert row.territory == "Gibraltar"

    def test_admin1_code_00_keeps_a_listed_name(self, tmp_path):
        path = tmp_path / "listed.txt"
        path.write_text(
            _geonames_line("Town", country="GI", admin1="00"), encoding="utf-8"
        )
        (row,) = geonames_import.iter_populated_places(path, {"GI.00": "The Rock"})
        assert row.territory == "The Rock"

    def test_new_york_finds_new_york_city(
        self, file_engine, tmp_path, admin1_codes_path
    ):
        path = tmp_path / "new_york.txt"
        path.write_text(
            _geonames_line("New York City", population=8_804_190)
            + _geonames_line("New York", country="GB", admin1="", population=100),
            encoding="utf-8",
        )
        geonames_import.import_geonames(file_engine, path, admin1_codes_path)
        gazetteer = geodata.SqlMunicipalityGazetteer(sessionmaker(bind=file_engine))
        label = "New York City, New York, United States"
        for query in [
            "New York",
            "new york",
            "New York, NY",
            "New York, United States",
            "New York, New York, United States",
            "New York City",
        ]:
            assert geodata.resolve_coordinates(query, gazetteer).label == label
        assert [m.label for m in gazetteer.suggest("New York")] == [
            label,
            "New York, United Kingdom, United Kingdom",
        ]


# ---------------------------------------------------------------------------
# Replacing the table of a live database
# ---------------------------------------------------------------------------


def _geonames_line(
    name, ascii_name=None, code="PPL", *, country="US", admin1="NY", population=1
):
    """Return one allCountries.txt line for a populated place."""
    columns = [""] * 19
    columns[1:3] = [name, ascii_name or name]
    columns[4:9] = ["1.0", "2.0", "P", code, country]
    columns[10] = admin1
    columns[14] = str(population)
    return "\t".join(columns) + "\n"


def _names(engine):
    """Return the names in the municipalities table."""
    with engine.connect() as connection:
        rows = connection.execute(text("SELECT name FROM municipalities"))
        return {row.name for row in rows}


@pytest.fixture
def database_path(tmp_path):
    return tmp_path / "live.db"


@pytest.fixture
def file_engine(database_path):
    eng = create_engine(f"sqlite:///{database_path}")
    Base.metadata.create_all(bind=eng)
    yield eng
    eng.dispose()


@pytest.fixture
def seeded_engine(file_engine):
    """A file database that holds one old row."""
    with file_engine.begin() as connection:
        connection.execute(
            MunicipalityRow.__table__.insert(),
            {
                "name": "Old Town",
                "search_name": "old town",
                "territory": "New York",
                "country": "United States",
                "latitude": 1.0,
                "longitude": 2.0,
                "population": 0,
            },
        )
    return file_engine


@pytest.fixture
def many_places_path(tmp_path):
    """A GeoNames file too large for SQLite's cache.

    SQLite has to write to disk before the import commits, which is when an
    import can lock out readers or corrupt the database.
    """
    path = tmp_path / "many.txt"
    with path.open("w", encoding="utf-8") as fh:
        fh.writelines(_geonames_line(f"New Town {i}") for i in range(60_000))
    return path


class TestReplaceLiveDatabase:
    """The application keeps working while its table is replaced."""

    def test_old_rows_stay_readable_until_the_import_finishes(
        self, seeded_engine, database_path, many_places_path, admin1_codes_path
    ):
        reader = create_engine(
            f"sqlite:///{database_path}", connect_args={"timeout": 0}
        )
        # Open a pooled connection before the import, as the application has.
        assert _names(reader) == {"Old Town"}
        seen = []
        geonames_import.import_geonames(
            seeded_engine,
            many_places_path,
            admin1_codes_path,
            replace_existing=True,
            progress_every=20_000,
            on_progress=lambda _: seen.append(_names(reader)),
        )
        assert len(seen) >= 3
        assert all(names == {"Old Town"} for names in seen)
        assert len(_names(reader)) == 60_000
        reader.dispose()

    def test_schema_matches_the_model_after_replacing(
        self, tmp_path, seeded_engine, all_countries_path, admin1_codes_path
    ):
        geonames_import.import_geonames(
            seeded_engine, all_countries_path, admin1_codes_path, replace_existing=True
        )
        fresh = create_engine(f"sqlite:///{tmp_path / 'fresh.db'}")
        Base.metadata.create_all(bind=fresh)

        def describe(engine):
            inspector = inspect(engine)
            indexes = inspector.get_indexes("municipalities")
            return (
                inspector.get_table_names(),
                [
                    (column["name"], str(column["type"]), column["nullable"])
                    for column in inspector.get_columns("municipalities")
                ],
                inspector.get_pk_constraint("municipalities")["constrained_columns"],
                sorted(
                    (ix["name"], ix["column_names"], ix["unique"]) for ix in indexes
                ),
            )

        assert describe(seeded_engine) == describe(fresh)

    def test_failed_import_keeps_the_old_rows(
        self, seeded_engine, all_countries_path, admin1_codes_path
    ):
        def fail(_):
            raise RuntimeError("interrupted")

        with pytest.raises(RuntimeError):
            geonames_import.import_geonames(
                seeded_engine,
                all_countries_path,
                admin1_codes_path,
                replace_existing=True,
                on_progress=fail,
            )
        assert _names(seeded_engine) == {"Old Town"}
        assert inspect(seeded_engine).get_table_names() == ["municipalities"]

    def test_file_without_places_keeps_the_old_rows(
        self, seeded_engine, tmp_path, admin1_codes_path
    ):
        path = tmp_path / "wrong.txt"
        path.write_text("not a GeoNames file\n", encoding="utf-8")
        with pytest.raises(ValueError, match="No populated places"):
            geonames_import.import_geonames(
                seeded_engine, path, admin1_codes_path, replace_existing=True
            )
        assert _names(seeded_engine) == {"Old Town"}

    @pytest.mark.skipif(not hasattr(signal, "SIGKILL"), reason="needs SIGKILL")
    def test_killed_import_leaves_an_intact_database(
        self,
        seeded_engine,
        database_path,
        many_places_path,
        all_countries_path,
        admin1_codes_path,
    ):
        script = (
            "import os, signal, sys\n"
            "from sqlalchemy import create_engine\n"
            "from backend.geonames_import import import_geonames\n"
            "import_geonames(\n"
            "    create_engine(sys.argv[1]), sys.argv[2], sys.argv[3],\n"
            "    replace_existing=True, progress_every=40_000,\n"
            "    on_progress=lambda _: os.kill(os.getpid(), signal.SIGKILL),\n"
            ")\n"
        )
        result = subprocess.run(
            [
                sys.executable,
                "-c",
                script,
                f"sqlite:///{database_path}",
                str(many_places_path),
                str(admin1_codes_path),
            ],
            cwd=Path(__file__).resolve().parents[2],
            env=os.environ,
            check=False,
        )
        assert result.returncode == -signal.SIGKILL

        log_path = Path(f"{database_path}-wal")
        assert log_path.stat().st_size > 0
        with seeded_engine.connect() as connection:
            check = connection.execute(text("PRAGMA integrity_check")).scalar()
        assert check == "ok"
        assert _names(seeded_engine) == {"Old Town"}
        assert inspect(seeded_engine).get_table_names() == ["municipalities"]

        # The next import cleans up the log and succeeds.
        geonames_import.import_geonames(
            seeded_engine, all_countries_path, admin1_codes_path, replace_existing=True
        )
        assert _names(seeded_engine) == {
            "Testville",
            "São Testo",
            "Prishtina Testburg",
        }
        assert log_path.stat().st_size == 0
