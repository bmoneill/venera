"""Tests for ``backend.scripts.build_municipalities_db``."""

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend import geodata
from backend.models import Municipality
from backend.scripts import build_municipalities_db


@pytest.fixture
def session_factory(tmp_path, monkeypatch):
    """Point the script at a new database without any tables."""
    engine = create_engine(f"sqlite:///{tmp_path / 'new.db'}")
    factory = sessionmaker(bind=engine)
    monkeypatch.setattr(build_municipalities_db, "engine", engine)
    monkeypatch.setattr(build_municipalities_db, "SessionLocal", factory)
    yield factory
    engine.dispose()


def _add_place(session_factory):
    """Add a row that is not in the bundled CSV file."""
    with session_factory() as session:
        session.add(
            Municipality(
                name="Imported",
                search_name="imported",
                territory="T",
                country="C",
                latitude=0.0,
                longitude=0.0,
            )
        )
        session.commit()


def _count(session_factory, name=None):
    """Count the rows, optionally only those with the given name."""
    with session_factory() as session:
        query = session.query(Municipality)
        return (query.filter_by(name=name) if name else query).count()


def test_fills_a_new_database(session_factory):
    assert build_municipalities_db.main([]) == 0
    assert _count(session_factory) >= len(geodata.load_from_csv())


def test_keeps_existing_rows_without_force(session_factory, capsys):
    build_municipalities_db.main([])
    _add_place(session_factory)
    before = _count(session_factory)
    assert build_municipalities_db.main([]) == 1
    assert _count(session_factory) == before
    assert "--force" in capsys.readouterr().err


def test_force_replaces_existing_rows(session_factory):
    build_municipalities_db.main([])
    _add_place(session_factory)
    assert build_municipalities_db.main(["--force"]) == 0
    assert _count(session_factory, "Imported") == 0
    assert _count(session_factory) > 0


def test_failed_rebuild_keeps_existing_rows(session_factory, monkeypatch):
    build_municipalities_db.main([])
    before = _count(session_factory)

    def fail(_path):
        raise ValueError("bad CSV")

    monkeypatch.setattr(geodata, "load_from_csv", fail)
    with pytest.raises(ValueError):
        build_municipalities_db.main(["--force"])
    assert _count(session_factory) == before
