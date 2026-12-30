"""Text folding used to match place names however they are typed.

The gazetteer stores folded search keys next to each place name, and
queries are folded the same way before they are compared with those keys.
"""

import unicodedata

#: Letters and punctuation that Unicode normalization does not reduce to
#: ASCII, with the spelling people type instead.
_TRANSLITERATIONS: dict[int, str] = str.maketrans(
    {
        "ł": "l",
        "ø": "o",
        "đ": "d",
        "ð": "d",
        "ħ": "h",
        "ı": "i",
        "ə": "a",
        "ŋ": "n",
        "þ": "th",
        "ß": "ss",
        "æ": "ae",
        "œ": "oe",
        "‘": "'",
        "’": "'",
        "ʻ": "'",
        "ʼ": "'",
        "ʿ": "'",
        "ʾ": "'",
        "`": "'",
        "“": '"',
        "”": '"',
        "–": "-",
    }
)

#: The most keys :func:`search_keys` returns for one place.
MAX_SEARCH_KEYS: int = 3


def fold_ascii(text: str) -> str:
    """Lower-case ``text`` and strip Latin diacritics, for fuzzy matching.

    Used to build/query the ``search_name`` column so that, e.g., a user
    typing "Sao Paulo" or "sao paulo" still matches a municipality stored
    as "São Paulo". This only folds *combining* diacritics on Latin
    characters (e.g. é -> e). Letters without a decomposition (e.g. ł)
    and other scripts are unchanged; :func:`search_keys` covers those.

    Args:
        text: Arbitrary text (a municipality name or a user's query).

    Returns:
        The lower-cased, diacritic-stripped text.
    """
    normalized = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in normalized if not unicodedata.combining(ch)).lower()


def search_keys(name: str, ascii_name: str = "") -> list[str]:
    """Return every folded spelling a place should be findable under.

    One key is not enough. "Łódź" folds to "łodz", but people without a
    Polish keyboard type "Lodz". GeoNames' own ASCII names cannot replace
    the folded name either, because they spell "Köln" as "Koeln" and
    sometimes drop spaces.

    Args:
        name: The place's name.
        ascii_name: GeoNames' ASCII version of the name, if there is one.

    Returns:
        Between one and :data:`MAX_SEARCH_KEYS` distinct keys, starting
        with the folded ``name``.
    """
    folded = fold_ascii(name)
    keys = (
        folded,
        folded.translate(_TRANSLITERATIONS),
        fold_ascii(ascii_name).translate(_TRANSLITERATIONS),
    )
    return [key for key in dict.fromkeys(keys) if key]


def normalize_qualifier(text: str) -> str:
    """Normalize a territory and/or country for comparison.

    Ignores case, accents, periods, and spacing around commas, so that
    "D.C." equals "DC" and "Île-de-France" equals "ile-de-france".

    Args:
        text: A territory, a country, or both separated by commas.

    Returns:
        The normalized text, with empty comma-separated parts removed.
    """
    folded = fold_ascii(text).translate(_TRANSLITERATIONS).replace(".", "")
    parts = (" ".join(part.split()) for part in folded.split(","))
    return ", ".join(part for part in parts if part)
