"""Tests for country, state, and province aliases (``backend.place_aliases``)."""

import pytest

from backend.countries import COUNTRY_NAMES
from backend.place_aliases import (
    COUNTRY_ALIASES,
    REGION_NAMES,
    country_spellings,
    territory_spellings,
)
from backend.spelling import normalize_qualifier


class TestCountrySpellings:
    """Tests for :func:`country_spellings`."""

    def test_includes_code_name_and_aliases(self):
        assert {"gb", "uk", "united kingdom"} <= country_spellings("United Kingdom")

    def test_accepts_an_alias_as_the_stored_name(self):
        """The bundled CSV file and GeoNames name some countries differently."""
        assert country_spellings("Czech Republic") == country_spellings("Czechia")

    def test_unknown_country_matches_itself(self):
        assert country_spellings("Atlantis") == {"atlantis"}

    def test_no_spelling_means_two_countries(self):
        owners = {}
        for code, name in COUNTRY_NAMES.items():
            for text in (code, name, *COUNTRY_ALIASES.get(code, ())):
                spelling = normalize_qualifier(text)
                assert owners.setdefault(spelling, code) == code

    def test_aliases_use_known_country_codes(self):
        assert set(COUNTRY_ALIASES) <= set(COUNTRY_NAMES)


class TestTerritorySpellings:
    """Tests for :func:`territory_spellings`."""

    @pytest.mark.parametrize(
        "territory,country,abbreviation",
        [
            ("Texas", "United States", "tx"),
            ("District of Columbia", "United States", "dc"),
            ("Washington, D.C.", "United States", "dc"),
            ("Québec", "Canada", "qc"),
        ],
    )
    def test_includes_abbreviation(self, territory, country, abbreviation):
        assert abbreviation in territory_spellings(territory, country)

    def test_same_name_in_another_country_has_no_abbreviation(self):
        assert territory_spellings("Ontario", "Elsewhere") == {"ontario"}

    def test_covers_all_states_and_provinces(self):
        assert len(REGION_NAMES["US"]) == 51
        assert len(REGION_NAMES["CA"]) == 13
