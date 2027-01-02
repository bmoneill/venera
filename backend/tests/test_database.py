"""Tests for the default data location and the database configuration."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

import backend
from backend import database, paths


def test_default_data_dir_is_next_to_the_package() -> None:
    """The default is ``data`` in the repository root."""
    root = Path(backend.__file__).resolve().parent.parent
    assert paths.DEFAULT_DATA_DIR == root / "data"


def test_default_database_directory_is_created(monkeypatch, tmp_path: Path) -> None:
    """Without DATABASE_URL, the data directory is created if needed."""
    data_dir = tmp_path / "data"
    monkeypatch.setattr(database, "DEFAULT_DATA_DIR", data_dir)
    assert database._database_url(None) == f"sqlite:///{data_dir}/venera.db"
    assert data_dir.is_dir()


def test_configured_database_url_is_used_as_is(monkeypatch, tmp_path: Path) -> None:
    """With DATABASE_URL set, no default directory appears."""
    data_dir = tmp_path / "data"
    monkeypatch.setattr(database, "DEFAULT_DATA_DIR", data_dir)
    assert database._database_url("sqlite:///x.db") == "sqlite:///x.db"
    assert not data_dir.exists()


def test_database_errors_do_not_quote_parameters() -> None:
    """The parameters can hold the place name a user typed."""
    with database.engine.connect() as connection:
        with pytest.raises(OperationalError) as excinfo:
            connection.execute(text("SELECT :place FROM missing"), {"place": "Lodz"})
    assert "Lodz" not in str(excinfo.value)


def test_importing_main_does_not_create_the_database(tmp_path: Path) -> None:
    """Import the application in a fresh process, without starting its lifespan."""
    configured = tmp_path / "not-started.db"
    subprocess.run(
        [
            sys.executable,
            "-c",
            "from backend.tests import network_guard\n"
            "network_guard.install()\n"
            "import backend.main",
        ],
        cwd=Path(backend.__file__).resolve().parent.parent,
        env={**os.environ, "DATABASE_URL": f"sqlite:///{configured}"},
        check=True,
        timeout=60,
    )
    assert not configured.exists()


def test_tests_ignore_the_database_of_the_shell(tmp_path: Path) -> None:
    """Running the tests must never write to a configured database."""
    root = Path(backend.__file__).resolve().parent.parent
    configured = tmp_path / "real.db"
    subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "backend/tests/test_cors.py"],
        cwd=root,
        env={**os.environ, "DATABASE_URL": f"sqlite:///{configured}"},
        capture_output=True,
        check=True,
        timeout=60,
    )
    assert not configured.exists()
