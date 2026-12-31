"""Tests for the static municipality gazetteer (``backend.geodata``)."""

import textwrap
import time

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend import geodata
from backend.database import Base
from backend.models import Municipality as MunicipalityRow
from backend.spelling import fold_ascii

SAMPLE_CSV = textwrap.dedent("""\
    name,territory,country,latitude,longitude
    Paris,Ile-de-France,France,48.8566,2.3522
    Paris,Texas,United States,33.6609,-95.5555
    London,England,United Kingdom,51.5074,-0.1278
    """)


@pytest.fixture
def sample_csv_path(tmp_path):
    """Write ``SAMPLE_CSV`` to a temporary file and return its path."""
    path = tmp_path / "sample.csv"
    path.write_text(SAMPLE_CSV, encoding="utf-8")
    return path


@pytest.fixture
def db_session():
    """A fresh, isolated in-memory database session for each test."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine)
    session = session_factory()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def make_gazetteer(tmp_path):
    """Return a function that builds a SqlMunicipalityGazetteer from CSV text.

    Uses a real temp file (rather than sqlite:///:memory:) since the
    gazetteer opens a fresh session/connection per query -- an in-memory
    sqlite database is only shared within a single connection, so a
    second connection would see an empty database.
    """

    def build(csv_text):
        csv_path = tmp_path / "gazetteer.csv"
        csv_path.write_text(csv_text, encoding="utf-8")
        engine = create_engine(f"sqlite:///{tmp_path / 'gazetteer.db'}")
        Base.metadata.create_all(bind=engine)
        session_factory = sessionmaker(bind=engine)
        with session_factory() as session:
            geodata.seed_municipalities_from_csv(session, csv_path)
        return geodata.SqlMunicipalityGazetteer(session_factory=session_factory)

    return build


@pytest.fixture
def sql_gazetteer(make_gazetteer):
    """A SqlMunicipalityGazetteer over a file-backed DB with ``SAMPLE_CSV``."""
    return make_gazetteer(SAMPLE_CSV)


# ---------------------------------------------------------------------------
# CSV parsing
# ---------------------------------------------------------------------------


class TestLoadFromCsv:
    """Tests for :func:`geodata.load_from_csv`."""

    def test_parses_all_rows(self, sample_csv_path):
        municipalities = geodata.load_from_csv(sample_csv_path)
        assert len(municipalities) == 3

    def test_parses_fields_correctly(self, sample_csv_path):
        municipalities = geodata.load_from_csv(sample_csv_path)
        paris = municipalities[0]
        assert paris.name == "Paris"
        assert paris.territory == "Ile-de-France"
        assert paris.country == "France"
        assert paris.latitude == pytest.approx(48.8566)
        assert paris.longitude == pytest.approx(2.3522)

    def test_missing_file_raises(self, tmp_path):
        with pytest.raises(FileNotFoundError):
            geodata.load_from_csv(tmp_path / "does-not-exist.csv")

    def test_missing_column_raises_value_error(self, tmp_path):
        path = tmp_path / "bad.csv"
        path.write_text("name,territory,country,latitude\nParis,IDF,France,48.8\n")
        with pytest.raises(ValueError, match="missing required column"):
            geodata.load_from_csv(path)

    def test_non_numeric_latitude_raises_value_error(self, tmp_path):
        path = tmp_path / "bad.csv"
        path.write_text(
            "name,territory,country,latitude,longitude\n"
            "Paris,Ile-de-France,France,not-a-number,2.3522\n"
        )
        with pytest.raises(ValueError, match="Malformed row"):
            geodata.load_from_csv(path)

    def test_default_bundled_csv_loads_successfully(self):
        """The bundled production dataset should parse without error."""
        municipalities = geodata.load_from_csv()
        assert len(municipalities) > 0


# ---------------------------------------------------------------------------
# Database-backed persistence
# ---------------------------------------------------------------------------


class TestSeedMunicipalitiesFromCsv:
    """Tests for :func:`geodata.seed_municipalities_from_csv`."""

    def test_returns_row_count(self, db_session, sample_csv_path):
        count = geodata.seed_municipalities_from_csv(db_session, sample_csv_path)
        assert count == 3

    def test_persists_rows_to_the_database(self, db_session, sample_csv_path):
        geodata.seed_municipalities_from_csv(db_session, sample_csv_path)
        assert db_session.query(MunicipalityRow).count() == 3

    def test_is_a_no_op_when_already_seeded(self, db_session, sample_csv_path):
        geodata.seed_municipalities_from_csv(db_session, sample_csv_path)
        second_count = geodata.seed_municipalities_from_csv(db_session, sample_csv_path)
        assert second_count == 0
        assert db_session.query(MunicipalityRow).count() == 3


# ---------------------------------------------------------------------------
# fold_ascii
# ---------------------------------------------------------------------------


class TestFoldAscii:
    def test_lowercases(self):
        assert fold_ascii("PARIS") == "paris"

    def test_strips_latin_diacritics(self):
        assert fold_ascii("K\u00f6ln") == "koln"
        assert fold_ascii("S\u00e3o Paulo") == "sao paulo"

    def test_plain_ascii_is_unchanged_besides_case(self):
        assert fold_ascii("New York") == "new york"


# ---------------------------------------------------------------------------
# SqlMunicipalityGazetteer
# ---------------------------------------------------------------------------


class TestSqlMunicipalityGazetteer:
    """Tests for :class:`geodata.SqlMunicipalityGazetteer`."""

    def test_find_by_name_only_returns_all_matches(self, sql_gazetteer):
        assert len(sql_gazetteer.find("paris")) == 2

    def test_find_is_case_insensitive(self, sql_gazetteer):
        assert len(sql_gazetteer.find("LONDON")) == 1

    def test_find_with_country_narrows_match(self, sql_gazetteer):
        matches = sql_gazetteer.find("Paris", "France")
        assert len(matches) == 1
        assert matches[0].territory == "Ile-de-France"

    def test_find_with_territory_and_country_narrows_match(self, sql_gazetteer):
        matches = sql_gazetteer.find("Paris", "Texas, United States")
        assert len(matches) == 1
        assert matches[0].country == "United States"

    def test_find_unknown_name_returns_empty(self, sql_gazetteer):
        assert sql_gazetteer.find("Nowhereville") == []

    def test_len(self, sql_gazetteer):
        assert len(sql_gazetteer) == 3

    def test_suggest_prefix_match(self, sql_gazetteer):
        matches = sql_gazetteer.suggest("Par")
        assert {m.name for m in matches} == {"Paris"}
        assert len(matches) == 2

    def test_suggest_breaks_population_ties_alphabetically(self, sql_gazetteer):
        territories = [m.territory for m in sql_gazetteer.suggest("Par")]
        assert territories == ["Ile-de-France", "Texas"]

    def test_suggest_is_case_insensitive(self, sql_gazetteer):
        assert len(sql_gazetteer.suggest("lon")) == 1

    def test_suggest_respects_limit(self, sql_gazetteer):
        assert len(sql_gazetteer.suggest("Par", limit=1)) == 1

    def test_suggest_blank_prefix_returns_empty(self, sql_gazetteer):
        assert sql_gazetteer.suggest("") == []
        assert sql_gazetteer.suggest("   ") == []

    def test_suggest_no_match_returns_empty(self, sql_gazetteer):
        assert sql_gazetteer.suggest("Zzz") == []

    def test_suggest_does_not_match_mid_string(self, sql_gazetteer):
        assert sql_gazetteer.suggest("aris") == []

    def test_suggest_escapes_like_wildcards(self, sql_gazetteer):
        assert sql_gazetteer.suggest("Par%") == []
        assert sql_gazetteer.suggest("Par_") == []

    def test_suggest_orders_by_population_descending(self, tmp_path):
        """Higher-population matches should be suggested first."""
        csv_path = tmp_path / "pop.csv"
        csv_path.write_text(
            "name,territory,country,latitude,longitude\n"
            "Springfield,Illinois,United States,39.7817,-89.6501\n"
            "Springfield,Massachusetts,United States,42.1015,-72.5898\n",
            encoding="utf-8",
        )
        db_path = tmp_path / "pop.db"
        engine = create_engine(f"sqlite:///{db_path}")
        Base.metadata.create_all(bind=engine)
        session_factory = sessionmaker(bind=engine)
        session = session_factory()
        try:
            geodata.seed_municipalities_from_csv(session, csv_path)
            row = (
                session.query(MunicipalityRow)
                .filter(MunicipalityRow.territory == "Massachusetts")
                .one()
            )
            row.population = 1000
            session.commit()
        finally:
            session.close()

        gazetteer = geodata.SqlMunicipalityGazetteer(session_factory=session_factory)
        matches = gazetteer.suggest("Springfield")
        assert matches[0].territory == "Massachusetts"


# ---------------------------------------------------------------------------
# Coordinate parsing
# ---------------------------------------------------------------------------


class TestTryParseLatLon:
    """Tests for :func:`geodata.try_parse_lat_lon`."""

    @pytest.mark.parametrize(
        "text,expected",
        [
            ("48.8566, 2.3522", (48.8566, 2.3522)),
            ("48.8566,2.3522", (48.8566, 2.3522)),
            ("-33.8688 151.2093", (-33.8688, 151.2093)),
            ("48.8566  ,  2.3522", (48.8566, 2.3522)),
            ("  48.8566   2.3522  ", (48.8566, 2.3522)),
            ("0, 0", (0.0, 0.0)),
            ("90, 180", (90.0, 180.0)),
            ("-90, -180", (-90.0, -180.0)),
        ],
    )
    def test_parses_valid_coordinates(self, text, expected):
        result = geodata.try_parse_lat_lon(text)
        assert result == pytest.approx(expected)

    @pytest.mark.parametrize("text", ["Paris", "Paris, France", "", "abc, def"])
    def test_returns_none_for_non_coordinate_text(self, text):
        assert geodata.try_parse_lat_lon(text) is None

    @pytest.mark.parametrize("text", ["48.85", "48.85,,2.35", "48.85-2.35"])
    def test_returns_none_without_a_single_separator(self, text):
        assert geodata.try_parse_lat_lon(text) is None

    def test_long_whitespace_run_is_matched_in_linear_time(self):
        """Quadratic matching would take over 20 seconds on this input."""
        started_at = time.perf_counter()
        assert geodata.try_parse_lat_lon("9" + " " * 50_000 + "x") is None
        assert time.perf_counter() - started_at < 2.0

    def test_out_of_range_latitude_raises(self):
        with pytest.raises(geodata.InvalidCoordinatesError):
            geodata.try_parse_lat_lon("91, 0")

    def test_out_of_range_longitude_raises(self):
        with pytest.raises(geodata.InvalidCoordinatesError):
            geodata.try_parse_lat_lon("0, 181")


# ---------------------------------------------------------------------------
# resolve_coordinates
# ---------------------------------------------------------------------------


class TestResolveCoordinates:
    """Tests for :func:`geodata.resolve_coordinates`."""

    @pytest.fixture
    def gazetteer(self, sql_gazetteer):
        return sql_gazetteer

    def test_raw_coordinates_take_priority(self, gazetteer):
        resolved = geodata.resolve_coordinates("48.8566, 2.3522", gazetteer)
        assert resolved.latitude == pytest.approx(48.8566)
        assert resolved.longitude == pytest.approx(2.3522)
        assert resolved.label == "48.8566, 2.3522"

    def test_municipality_name_and_country(self, gazetteer):
        resolved = geodata.resolve_coordinates("Paris, France", gazetteer)
        assert resolved.latitude == pytest.approx(48.8566)
        assert resolved.label == "Paris, Ile-de-France, France"

    def test_municipality_name_territory_country(self, gazetteer):
        resolved = geodata.resolve_coordinates("Paris, Texas, United States", gazetteer)
        assert resolved.longitude == pytest.approx(-95.5555)

    def test_ambiguous_name_raises(self, gazetteer):
        with pytest.raises(geodata.AmbiguousMunicipalityError):
            geodata.resolve_coordinates("Paris", gazetteer)

    def test_unknown_municipality_raises(self, gazetteer):
        with pytest.raises(geodata.MunicipalityNotFoundError):
            geodata.resolve_coordinates("Nowhereville", gazetteer)

    @pytest.mark.parametrize("text", ["   ", ",", " , , "])
    def test_empty_string_raises(self, gazetteer, text):
        with pytest.raises(geodata.InvalidCoordinatesError):
            geodata.resolve_coordinates(text, gazetteer)

    @pytest.mark.parametrize("text", ["London,", ", London", "London,, England"])
    def test_empty_parts_are_ignored(self, gazetteer, text):
        assert geodata.resolve_coordinates(text, gazetteer).label.startswith("London")


PLACES_CSV = textwrap.dedent("""\
    name,territory,country,latitude,longitude
    Paris,Île-de-France,France,48.8566,2.3522
    Paris,Texas,United States,33.6609,-95.5555
    London,England,United Kingdom,51.5074,-0.1278
    London,Ontario,Canada,42.9849,-81.2453
    London,California,United States,36.4761,-119.4429
    Athens,Attica,Greece,37.9838,23.7275
    Athens,Georgia,United States,33.9609,-83.3779
    Batumi,Adjara,Georgia,41.6423,41.6339
    Batumi,Georgia,United States,33.0000,-83.0000
    Washington,"Washington, D.C.",United States,38.8951,-77.0364
    Washington,Pennsylvania,United States,40.1740,-80.2462
    Mariehamn,Mariehamns stad,Åland Islands,60.0973,19.9348
    Jamestown,Saint Helena,"Saint Helena, Ascension and Tristan da Cunha",-15.9,-5.7
    Kralendijk,Bonaire,"Bonaire, Sint Eustatius and Saba",12.1500,-68.2667
    "Winkl, Kartitsch",Tyrol,Austria,46.7300,12.5000
    "Rips , Gjonç",Shkodër,Albania,41.9000,19.6000
    Prague,Prague,Czech Republic,50.0755,14.4378
    San José,Cortés,Honduras,15.1000,-88.1000
    San José,Cortés,Honduras,15.3000,-88.3000
    """)


@pytest.fixture
def places_gazetteer(make_gazetteer):
    """A gazetteer with the names and regions that are hard to resolve."""
    return make_gazetteer(PLACES_CSV)


class TestResolvePlaceFormats:
    """Tests for the place formats :func:`geodata.resolve_coordinates` accepts."""

    @pytest.mark.parametrize(
        "text,latitude",
        [
            # Name and territory.
            ("Paris, Texas", 33.6609),
            ("Paris, TX", 33.6609),
            ("paris, tx, usa", 33.6609),
            ("Paris, Texas, U.S.A.", 33.6609),
            ("London, Ontario", 42.9849),
            ("London, ON, Canada", 42.9849),
            ("Paris, ile-de-france", 48.8566),
            # Country codes and aliases.
            ("Paris, FR", 48.8566),
            ("London, UK", 51.5074),
            ("London, U.K.", 51.5074),
            ("London, Great Britain", 51.5074),
            ("Prague, Czechia", 50.0755),
            # The territory itself contains a comma.
            ("Washington, D.C.", 38.8951),
            ("Washington, DC", 38.8951),
            ("Washington, DC, USA", 38.8951),
            ("Washington, District of Columbia", 38.8951),
            # A country is preferred over a territory of the same name.
            ("Batumi, Georgia", 41.6423),
            ("Athens, Georgia", 33.9609),
            # A code can mean a country or a state.
            ("Athens, GA", 33.9609),
            ("Paris, CA", None),
        ],
    )
    def test_common_formats(self, places_gazetteer, text, latitude):
        if latitude is None:
            with pytest.raises(geodata.MunicipalityNotFoundError):
                geodata.resolve_coordinates(text, places_gazetteer)
            return
        resolved = geodata.resolve_coordinates(text, places_gazetteer)
        assert resolved.latitude == pytest.approx(latitude)

    def test_code_matching_a_country_and_a_state_is_ambiguous(self, places_gazetteer):
        """The code "CA" is both Canada and California."""
        with pytest.raises(geodata.AmbiguousMunicipalityError) as excinfo:
            geodata.resolve_coordinates("London, CA", places_gazetteer)
        labels = {m.label for m in excinfo.value.matches}
        assert labels == {
            "London, Ontario, Canada",
            "London, California, United States",
        }

    def test_every_unique_label_resolves_to_its_own_place(self, places_gazetteer):
        municipalities = [
            m
            for prefix in "abcdefghijklmnopqrstuvwxyz"
            for m in places_gazetteer.suggest(prefix, limit=50)
            if m.name != "San José"
        ]
        assert len(municipalities) == PLACES_CSV.count("\n") - 3
        for municipality in municipalities:
            resolved = geodata.resolve_coordinates(municipality.label, places_gazetteer)
            assert resolved.label == municipality.label
            assert resolved.latitude == municipality.latitude

    def test_identical_labels_are_listed_with_coordinates(self, places_gazetteer):
        with pytest.raises(geodata.AmbiguousMunicipalityError) as excinfo:
            geodata.resolve_coordinates("San José, Cortés, Honduras", places_gazetteer)
        message = str(excinfo.value)
        assert "(15.1000, -88.1000)" in message
        assert "(15.3000, -88.3000)" in message
        assert "enter the coordinates" in message

    def test_exact_label_wins_over_the_same_name_with_other_accents(
        self, make_gazetteer
    ):
        gazetteer = make_gazetteer(
            "name,territory,country,latitude,longitude\n"
            "Tehran,Tehran,Iran,35.6944,51.4215\n"
            "Tehrān,Tehran,Iran,36.0000,51.0000\n"
        )
        resolved = geodata.resolve_coordinates("Tehran, Tehran, Iran", gazetteer)
        assert resolved.latitude == pytest.approx(35.6944)
        with pytest.raises(geodata.AmbiguousMunicipalityError):
            geodata.resolve_coordinates("Tehran, Iran", gazetteer)

    def test_unknown_qualifier_raises(self, places_gazetteer):
        with pytest.raises(geodata.MunicipalityNotFoundError):
            geodata.resolve_coordinates("Paris, Nowhere", places_gazetteer)


class TestSearchSpellings:
    """Places are findable with and without their special letters."""

    @pytest.fixture
    def gazetteer(self, make_gazetteer):
        return make_gazetteer(
            "name,territory,country,latitude,longitude\n"
            "Łódź,Łódź Voivodeship,Poland,51.7592,19.4560\n"
            "Tromsø,Troms,Norway,69.6492,18.9553\n"
            "Köln,North Rhine-Westphalia,Germany,50.9375,6.9603\n"
        )

    @pytest.mark.parametrize(
        "text", ["Łódź", "Lodz", "łódź", "Tromsø", "Tromso", "Köln", "Koln"]
    )
    def test_find_and_suggest(self, gazetteer, text):
        assert len(gazetteer.find(text)) == 1
        assert len(gazetteer.suggest(text)) == 1

    def test_territory_is_matched_without_special_letters(self, gazetteer):
        assert len(gazetteer.find("Lodz", "Lodz Voivodeship")) == 1

    def test_suggest_returns_each_place_once(self, gazetteer):
        """The name "Tromsø" is stored twice, and both spellings start with "t"."""
        assert [m.name for m in gazetteer.suggest("t", limit=2)] == ["Tromsø"]


class TestSharedNames:
    """Tests for choosing among places that share a name."""

    @pytest.fixture
    def add_places(self, tmp_path):
        """Return a function that builds a gazetteer from populations.

        Each place is called "Springfield" and has its population as latitude
        in thousandths, so that the tests can tell which one was chosen.
        """

        def build(populations):
            engine = create_engine(f"sqlite:///{tmp_path / 'shared.db'}")
            Base.metadata.create_all(bind=engine)
            session_factory = sessionmaker(bind=engine)
            with session_factory() as session:
                session.add_all(
                    MunicipalityRow(
                        name="Springfield",
                        search_name="springfield",
                        territory=f"Territory{index}",
                        country="United States",
                        latitude=population / 1000,
                        longitude=0.0,
                        population=population,
                    )
                    for index, population in enumerate(populations)
                )
                session.commit()
            return geodata.SqlMunicipalityGazetteer(session_factory=session_factory)

        return build

    @pytest.mark.parametrize("text", ["Springfield", "Springfield, United States"])
    @pytest.mark.parametrize("populations", [[0, 700], [100, 500, 20]])
    def test_much_larger_place_is_chosen(self, add_places, text, populations):
        resolved = geodata.resolve_coordinates(text, add_places(populations))
        assert resolved.latitude == pytest.approx(max(populations) / 1000)

    @pytest.mark.parametrize("populations", [[100, 499], [700, 700], [0, 0]])
    def test_similar_or_unknown_sizes_are_ambiguous(self, add_places, populations):
        with pytest.raises(geodata.AmbiguousMunicipalityError):
            geodata.resolve_coordinates("Springfield", add_places(populations))

    def test_smaller_place_can_still_be_named(self, add_places):
        gazetteer = add_places([100, 9000])
        resolved = geodata.resolve_coordinates("Springfield, Territory0", gazetteer)
        assert resolved.latitude == pytest.approx(0.1)

    def test_result_limit_keeps_the_largest_place(self, add_places, monkeypatch):
        monkeypatch.setattr(geodata.SqlMunicipalityGazetteer, "_MAX_FIND_RESULTS", 2)
        resolved = geodata.resolve_coordinates(
            "Springfield", add_places([1, 2, 3, 9000])
        )
        assert resolved.latitude == pytest.approx(9.0)


# ---------------------------------------------------------------------------
# AmbiguousMunicipalityError
# ---------------------------------------------------------------------------


class TestCoordinatesLength:
    """Tests for the length limit in :func:`geodata.resolve_coordinates`."""

    def test_longest_accepted_text_is_looked_up(self, sql_gazetteer):
        text = "x" * geodata.MAX_COORDINATES_LENGTH
        with pytest.raises(geodata.MunicipalityNotFoundError):
            geodata.resolve_coordinates(text, sql_gazetteer)

    def test_longer_text_is_rejected_without_echoing_it(self, sql_gazetteer):
        text = "x" * (geodata.MAX_COORDINATES_LENGTH + 1)
        with pytest.raises(geodata.InvalidCoordinatesError) as excinfo:
            geodata.resolve_coordinates(text, sql_gazetteer)
        assert "xx" not in str(excinfo.value)


class TestPrefixUpperBound:
    """Tests for :func:`geodata._prefix_upper_bound`."""

    @pytest.mark.parametrize(
        "text,expected",
        [
            ("lon", "loo"),
            ("a\ud7ff", "a\ue000"),
            ("a\U0010ffff", None),
            ("", None),
        ],
    )
    def test_returns_next_encodable_string(self, text, expected):
        assert geodata._prefix_upper_bound(text) == expected


class TestAmbiguousMunicipalityError:
    """Tests for :class:`geodata.AmbiguousMunicipalityError`."""

    def _make_municipality(self, index):
        return geodata.Municipality(
            name="Springfield",
            territory=f"Territory{index}",
            country="United States",
            latitude=0.0,
            longitude=0.0,
        )

    def test_lists_all_matches_when_few(self):
        matches = [self._make_municipality(i) for i in range(2)]
        error = geodata.AmbiguousMunicipalityError(matches)
        assert "Territory0" in str(error)
        assert "Territory1" in str(error)
        assert "more" not in str(error)

    def test_truncates_message_when_many_matches(self):
        matches = [self._make_municipality(i) for i in range(50)]
        error = geodata.AmbiguousMunicipalityError(matches)
        message = str(error)
        assert "Territory0" in message
        assert "and 40 more" in message
        assert "Territory49" not in message

    def test_stores_all_matches_regardless_of_truncation(self):
        matches = [self._make_municipality(i) for i in range(50)]
        error = geodata.AmbiguousMunicipalityError(matches)
        assert error.matches == matches


# ---------------------------------------------------------------------------
# Punctuation that keyboards and word processors substitute
# ---------------------------------------------------------------------------

PUNCTUATION_CSV = textwrap.dedent("""\
    name,territory,country,latitude,longitude
    L'Aquila,Abruzzo,Italy,42.3498,13.3995
    Saint-Denis,Île-de-France,France,48.9362,2.3574
    Mas d’Alins,Catalonia,Spain,41.0,1.0
    Ø’Test,Nordland,Norway,67.0,14.0
    """)


class TestTypographicPunctuation:
    """Names are found whichever apostrophe or dash was typed."""

    @pytest.mark.parametrize(
        "typed,name",
        [
            ("L’Aquila", "L'Aquila"),
            ("L‘Aquila", "L'Aquila"),
            ("Lʼaquila", "L'Aquila"),
            ("Saint–Denis", "Saint-Denis"),
            ("Mas d'Alins", "Mas d’Alins"),
            ("Mas d’Alins", "Mas d’Alins"),
            # Typed as stored, with a letter that is also transliterated.
            ("Ø’Test", "Ø’Test"),
        ],
    )
    def test_finds_and_suggests(self, make_gazetteer, typed, name):
        gazetteer = make_gazetteer(PUNCTUATION_CSV)
        assert [m.name for m in gazetteer.find(typed)] == [name]
        assert [m.name for m in gazetteer.suggest(typed)] == [name]
        assert [m.name for m in gazetteer.suggest(typed[:-2])] == [name]

    def test_suggests_a_prefix_without_an_upper_bound(self, make_gazetteer):
        """No string sorts after the last code point, so only ``>=`` applies."""
        name = "Top\U0010ffff"
        gazetteer = make_gazetteer(
            f"name,territory,country,latitude,longitude\n{name},T,C,1.0,2.0\n"
        )
        assert [m.name for m in gazetteer.suggest(name)] == [name]

    def test_resolves_a_qualified_name(self, make_gazetteer):
        gazetteer = make_gazetteer(PUNCTUATION_CSV)
        resolved = geodata.resolve_coordinates("L’Aquila, Italy", gazetteer)
        assert resolved.label == "L'Aquila, Abruzzo, Italy"


# ---------------------------------------------------------------------------
# Misc helpers
# ---------------------------------------------------------------------------


def test_light_years_to_km():
    assert geodata.light_years_to_km(1.0) == pytest.approx(9_460_730_472_580.8)


def test_get_gazetteer_returns_cached_singleton():
    geodata.reset_gazetteer_cache()
    first = geodata.get_gazetteer()
    second = geodata.get_gazetteer()
    assert first is second
    geodata.reset_gazetteer_cache()


def test_get_gazetteer_returns_sql_backed_instance():
    geodata.reset_gazetteer_cache()
    gazetteer = geodata.get_gazetteer()
    assert isinstance(gazetteer, geodata.SqlMunicipalityGazetteer)
    geodata.reset_gazetteer_cache()
