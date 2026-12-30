"""Checks on the Dockerfiles and Compose files that need no Docker."""

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

_ROOT: Path = Path(__file__).resolve().parents[2]
_COMPOSE_FILES: list[str] = ["docker-compose.yml", "deploy/docker-compose.prod.yml"]


def _services(path: str) -> dict[str, Any]:
    """Return the services defined in the Compose file at ``path``."""
    return yaml.safe_load((_ROOT / path).read_text(encoding="utf-8"))["services"]


@pytest.mark.parametrize("path", _COMPOSE_FILES)
def test_container_logs_are_bounded(path: str) -> None:
    """Docker keeps logs without any limit unless each service sets one."""
    for service in _services(path).values():
        assert service["logging"]["driver"] == "json-file"
        assert {"max-size", "max-file"} <= service["logging"]["options"].keys()


@pytest.mark.parametrize("path", _COMPOSE_FILES)
def test_no_volume_hides_the_ephemeris(path: str) -> None:
    """The ephemeris in the image is where the backend looks for it."""
    dockerfile = (_ROOT / "backend/Dockerfile").read_text(encoding="utf-8")
    match = re.search(r"^ENV EPHEMERIS_DIR=(\S+)$", dockerfile, re.MULTILINE)
    assert match is not None
    directory = Path(match.group(1))

    assert re.search(
        rf"--checksum=sha256:[0-9a-f]{{64}} \\\n\s+\S+/de421\.bsp {directory}/$",
        dockerfile,
        re.MULTILINE,
    )
    for volume in _services(path)["backend"]["volumes"]:
        assert not directory.is_relative_to(volume.split(":")[1])
