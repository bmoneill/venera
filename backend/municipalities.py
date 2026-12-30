"""Municipality autocomplete router — text-completion suggestions for the
municipality gazetteer, used to power search-as-you-type UI components.
"""

from fastapi import APIRouter, Query
from pydantic import BaseModel

from . import geodata

# ---------------------------------------------------------------------------
# Response schema
# ---------------------------------------------------------------------------


class MunicipalitySuggestion(BaseModel):
    """A single municipality suggestion for text-completion.

    Labels are not unique, so clients should send ``latitude`` and
    ``longitude`` back as the ``coordinates`` parameter of other endpoints
    once a suggestion is chosen.
    """

    name: str
    territory: str
    country: str
    label: str
    latitude: float
    longitude: float


# ---------------------------------------------------------------------------
# Router
# ---------------------------------------------------------------------------

router = APIRouter(prefix="/api")


@router.get("/municipalities", response_model=list[MunicipalitySuggestion])
def suggest_municipalities(
    query: str = "",
    limit: int = Query(default=10, ge=1, le=50),
) -> list[MunicipalitySuggestion]:
    """Suggest municipalities whose name starts with ``query``.

    Args:
        query: The partial municipality name typed by the user. A blank
            query yields no suggestions.
        limit: Maximum number of suggestions to return (1-50).

    Returns:
        Matching municipalities as :class:`MunicipalitySuggestion`
        objects, most populous first. Ties are sorted by name, territory,
        and country.
    """
    gazetteer = geodata.get_gazetteer()
    matches = gazetteer.suggest(query, limit=limit)
    return [
        MunicipalitySuggestion(
            name=m.name,
            territory=m.territory,
            country=m.country,
            label=m.label,
            latitude=m.latitude,
            longitude=m.longitude,
        )
        for m in matches
    ]
