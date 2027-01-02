"""Tests for the object catalog and for who depends on the search router."""

import ast
from pathlib import Path

import pytest

from backend.catalog import NAMED_STARS, SOLAR_SYSTEM_BODIES

BACKEND_DIR = Path(__file__).resolve().parent.parent


def _imported_modules(path: Path) -> set[str]:
    """List the modules that a source file in the backend package imports.

    Relative imports are reported as if written from inside ``backend``, so
    ``from .search import x`` and ``from . import search`` both yield
    ``backend.search``.

    Args:
        path: A Python file directly inside the backend package.

    Returns:
        The names of the imported modules. ``from module import name`` yields
        both ``module`` and ``module.name``, since ``name`` may be a module.
    """
    modules: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            prefix = "backend" if node.level else ""
            base = ".".join(part for part in (prefix, node.module) if part)
            modules.add(base)
            modules.update(f"{base}.{alias.name}" for alias in node.names)
    return modules


class TestModuleDependencies:
    """The tables must be usable without going through the HTTP layer."""

    def test_only_the_application_imports_the_search_router(self):
        importers = sorted(
            path.name
            for path in BACKEND_DIR.glob("*.py")
            if "backend.search" in _imported_modules(path)
        )
        assert importers == ["main.py"]

    def test_catalog_imports_nothing_from_the_backend_or_fastapi(self):
        packages = {
            module.split(".")[0]
            for module in _imported_modules(BACKEND_DIR / "catalog.py")
        }
        assert not packages & {"backend", "fastapi", "pydantic"}


class TestSolarSystemBodies:
    """Checks on the solar-system body table."""

    def test_keys_are_lowercase(self):
        assert all(key == key.strip().lower() for key in SOLAR_SYSTEM_BODIES)

    def test_lists_the_sun_the_moon_and_the_planets(self):
        assert list(SOLAR_SYSTEM_BODIES) == [
            "sun",
            "moon",
            "mercury",
            "venus",
            "mars",
            "jupiter",
            "saturn",
            "uranus",
            "neptune",
            "pluto",
        ]


class TestNamedStars:
    """Checks on the named-star table."""

    def test_keys_are_lowercase(self):
        assert all(key == key.strip().lower() for key in NAMED_STARS)

    @pytest.mark.parametrize("name", sorted(NAMED_STARS))
    def test_position_and_distance_are_in_range(self, name):
        ra_hours, dec_degrees, distance_ly = NAMED_STARS[name]
        assert 0.0 <= ra_hours < 24.0
        assert -90.0 <= dec_degrees <= 90.0
        assert distance_ly > 0.0

    def test_no_name_is_also_a_solar_system_body(self):
        assert not set(NAMED_STARS) & set(SOLAR_SYSTEM_BODIES)
