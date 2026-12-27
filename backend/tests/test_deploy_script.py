"""Checks that the VPS deploy script fails when one of its commands fails.

The script is read from the deploy workflow and run with a stand-in ``docker``
that records how it was called, so no containers or servers are involved.
"""

import os
import subprocess
from pathlib import Path
from typing import NamedTuple

import pytest
import yaml

_WORKFLOW: Path = (
    Path(__file__).resolve().parents[2] / ".github" / "workflows" / "deploy.yml"
)
_COMPOSE: str = "compose -f docker-compose.prod.yml"
_PULL: str = f"{_COMPOSE} pull"
_UP: str = f"{_COMPOSE} up -d --remove-orphans"
_PRUNE: str = "image prune -f"

_FAKE_DOCKER: str = """#!/bin/sh
echo "$IMAGE_TAG|$*" >> "$DOCKER_LOG"
[ "$*" != "$DOCKER_FAILS_ON" ]
"""


class DeployResult(NamedTuple):
    """The outcome of one run of the deploy script."""

    exit_code: int
    docker_calls: list[str]


def _deploy_script() -> str:
    """Return the script that the deploy workflow runs on the VPS."""
    workflow = yaml.safe_load(_WORKFLOW.read_text(encoding="utf-8"))
    scripts = [
        step["with"]["script"]
        for step in workflow["jobs"]["deploy"]["steps"]
        if step.get("uses", "").startswith("appleboy/ssh-action@")
    ]
    assert len(scripts) == 1
    return scripts[0]


def _run_deploy(
    tmp_path: Path, fails_on: str = "", create_app_dir: bool = True
) -> DeployResult:
    """Run the deploy script, making the ``fails_on`` docker command fail."""
    app_dir = tmp_path / "venera"
    if create_app_dir:
        app_dir.mkdir()

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    docker = bin_dir / "docker"
    docker.write_text(_FAKE_DOCKER, encoding="utf-8")
    docker.chmod(0o755)
    log = tmp_path / "docker.log"
    log.touch()

    script = _deploy_script()
    assert "/opt/venera" in script
    script = script.replace("/opt/venera", str(app_dir))
    script = script.replace("${{ github.sha }}", "abc123")
    assert "${{" not in script

    completed = subprocess.run(
        ["sh", "-c", script],
        cwd=tmp_path,
        env={
            "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
            "DOCKER_LOG": str(log),
            "DOCKER_FAILS_ON": fails_on,
        },
        capture_output=True,
        check=False,
        timeout=30,
    )
    return DeployResult(
        completed.returncode, log.read_text(encoding="utf-8").splitlines()
    )


def test_deploy_runs_every_step_with_the_commit_tag(tmp_path: Path) -> None:
    """A deploy with no errors pulls, restarts and cleans up, in that order."""
    result = _run_deploy(tmp_path)

    assert result.exit_code == 0
    assert result.docker_calls == [
        f"abc123|{command}" for command in (_PULL, _UP, _PRUNE)
    ]


@pytest.mark.parametrize(
    ("fails_on", "expected_calls"),
    [(_PULL, [_PULL]), (_UP, [_PULL, _UP])],
    ids=["pull", "up"],
)
def test_deploy_stops_and_fails_when_a_command_fails(
    tmp_path: Path, fails_on: str, expected_calls: list[str]
) -> None:
    """A failed pull or restart fails the deploy and skips what follows."""
    result = _run_deploy(tmp_path, fails_on=fails_on)

    assert result.exit_code != 0
    assert result.docker_calls == [f"abc123|{command}" for command in expected_calls]


def test_deploy_fails_without_the_app_directory(tmp_path: Path) -> None:
    """Nothing is pulled or restarted from the wrong directory."""
    result = _run_deploy(tmp_path, create_app_dir=False)

    assert result.exit_code != 0
    assert not result.docker_calls
