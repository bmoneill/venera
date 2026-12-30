"""Tests for place-name folding (``backend.spelling``)."""

import pytest

from backend.spelling import MAX_SEARCH_KEYS, normalize_qualifier, search_keys


class TestSearchKeys:
    """Tests for :func:`search_keys`."""

    @pytest.mark.parametrize(
        "name,ascii_name,expected",
        [
            ("Paris", "Paris", ["paris"]),
            ("São Paulo", "Sao Paulo", ["sao paulo"]),
            ("Łódź", "Lodz", ["łodz", "lodz"]),
            ("Łódź", "", ["łodz", "lodz"]),
            ("Köln", "Koeln", ["koln", "koeln"]),
            ("Gößwein", "Goesswein", ["goßwein", "gosswein", "goesswein"]),
            ("Mas d’Alins", "Mas d'Alins", ["mas d’alins", "mas d'alins"]),
            ("Wa‘bayn", "Wa`bayn", ["wa‘bayn", "wa'bayn"]),
        ],
    )
    def test_returns_each_spelling_once(self, name, ascii_name, expected):
        keys = search_keys(name, ascii_name)
        assert keys == expected
        assert len(keys) <= MAX_SEARCH_KEYS


@pytest.mark.parametrize(
    "text,expected",
    [
        ("D.C.", "dc"),
        ("  Texas ,, United   States ", "texas, united states"),
        ("Île-de-France", "ile-de-france"),
        ("Côte d’Ivoire", "cote d'ivoire"),
        ("", ""),
    ],
)
def test_normalize_qualifier(text, expected):
    assert normalize_qualifier(text) == expected
