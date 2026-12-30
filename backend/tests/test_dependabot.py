"""Checks that Dependabot watches every dependency file in the repository."""

from pathlib import Path
from typing import Any

import pytest
import yaml

_ROOT: Path = Path(__file__).resolve().parents[2]


def _watched_directories(ecosystem: str) -> set[str]:
    """Return the directories that Dependabot checks for ``ecosystem``."""
    config: dict[str, Any] = yaml.safe_load(
        (_ROOT / ".github/dependabot.yml").read_text(encoding="utf-8")
    )
    directories: set[str] = set()
    for update in config["updates"]:
        if update["package-ecosystem"] == ecosystem:
            directories.update(update.get("directories", [update.get("directory")]))
    return directories


@pytest.mark.parametrize(
    ("ecosystem", "manifest"),
    [
        ("pip", "backend/requirements.txt"),
        ("pip", "backend/requirements-dev.txt"),
        ("npm", "frontend/package.json"),
        ("docker", "backend/Dockerfile"),
        ("docker", "frontend/Dockerfile"),
    ],
)
def test_manifest_is_watched(ecosystem: str, manifest: str) -> None:
    """Each dependency file is in a directory that Dependabot checks."""
    assert (_ROOT / manifest).is_file()
    assert f"/{Path(manifest).parent.as_posix()}" in _watched_directories(ecosystem)


def test_workflow_actions_are_watched() -> None:
    """The actions used by the workflows are kept up to date too."""
    assert "/" in _watched_directories("github-actions")
