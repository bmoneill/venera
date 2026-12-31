"""Checks that a deploy stops when a check or one of its commands fails.

The scripts are read from the deploy workflow and run with a stand-in ``docker``
or ``gh``, so no containers, servers or workflow runs are involved.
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
_BACKEND: str = "ghcr.io/bmoneill/venera/backend"
_FRONTEND: str = "ghcr.io/bmoneill/venera/frontend"
_LIST_BACKEND: str = f"image ls --format {{{{.Repository}}}}:{{{{.Tag}}}} {_BACKEND}"
_LIST_FRONTEND: str = f"image ls --format {{{{.Repository}}}}:{{{{.Tag}}}} {_FRONTEND}"

_FAKE_DOCKER: str = """#!/bin/sh
echo "$IMAGE_TAG|$*" >> "$DOCKER_LOG"
# "image ls --format <format> <repository>" lists that repository's images.
if [ "$1 $2" = "image ls" ]; then
  for image in $DOCKER_IMAGES; do
    case "$image" in "$5":*) echo "$image" ;; esac
  done
fi
[ "$*" != "$DOCKER_FAILS_ON" ]
"""

_FAKE_GH: str = """#!/bin/sh
# Called as: gh run list --workflow <file> ...
echo "$4" >> "$GH_LOG"
if [ "$4" != "$ODD_WORKFLOW" ]; then
  echo "completed success"
elif [ "$(grep -c "$4" "$GH_LOG")" -eq 1 ]; then
  echo "$FIRST_RESULT"
else
  echo "$LATER_RESULT"
fi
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
    tmp_path: Path,
    fails_on: str = "",
    create_app_dir: bool = True,
    images: tuple[str, ...] = (),
) -> DeployResult:
    """Run the deploy script.

    Args:
        tmp_path: Directory for the stand-in command and its log.
        fails_on: The docker command that fails, if any.
        create_app_dir: Whether the application's directory exists.
        images: The images on the server, as ``repository:tag``.

    Returns:
        The exit code and the docker commands that were run.
    """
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
            "DOCKER_IMAGES": " ".join(images),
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
        f"abc123|{command}"
        for command in (_PULL, _UP, _PRUNE, _LIST_BACKEND, _LIST_FRONTEND)
    ]


_SERVER_IMAGES: tuple[str, ...] = (
    f"{_BACKEND}:old111",
    f"{_BACKEND}:abc123",
    f"{_BACKEND}:latest",
    f"{_FRONTEND}:abc123",
    f"{_FRONTEND}:old111",
    "ghcr.io/someone/other:old111",
)


def test_deploy_removes_the_images_of_other_commits(tmp_path: Path) -> None:
    """The deployed images and those of other projects are kept."""
    result = _run_deploy(tmp_path, images=_SERVER_IMAGES)

    assert result.exit_code == 0
    assert result.docker_calls[3:] == [
        f"abc123|{command}"
        for command in (
            _LIST_BACKEND,
            f"image rm {_BACKEND}:old111",
            f"image rm {_BACKEND}:latest",
            _LIST_FRONTEND,
            f"image rm {_FRONTEND}:old111",
        )
    ]


def test_deploy_succeeds_when_an_old_image_cannot_be_removed(tmp_path: Path) -> None:
    """An image still in use does not fail the deploy or stop the cleanup."""
    result = _run_deploy(
        tmp_path,
        fails_on=f"image rm {_BACKEND}:old111",
        images=_SERVER_IMAGES,
    )

    assert result.exit_code == 0
    assert f"abc123|image rm {_FRONTEND}:old111" in result.docker_calls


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


def _run_checks(
    tmp_path: Path, workflow: str = "", first: str = "", later: str = ""
) -> tuple[int, list[str]]:
    """Run the script that waits for the checks.

    Args:
        tmp_path: Directory for the stand-in commands and their log.
        workflow: The workflow file whose run did not simply succeed.
        first: The state of that run when it is first looked up.
        later: The state of that run from then on.

    Returns:
        The exit code, and the workflow files in the order of their lookups.
    """
    jobs = yaml.safe_load(_WORKFLOW.read_text(encoding="utf-8"))["jobs"]
    for name, content in (("gh", _FAKE_GH), ("sleep", "#!/bin/sh\n")):
        command = tmp_path / name
        command.write_text(content, encoding="utf-8")
        command.chmod(0o755)
    log = tmp_path / "gh.log"
    log.touch()

    completed = subprocess.run(
        ["bash", "-e", "-c", jobs["checks"]["steps"][0]["run"]],
        env={
            "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}",
            "COMMIT": "abc123",
            "GH_LOG": str(log),
            "ODD_WORKFLOW": workflow,
            "FIRST_RESULT": first,
            "LATER_RESULT": later,
        },
        capture_output=True,
        check=False,
        timeout=30,
    )
    return completed.returncode, log.read_text(encoding="utf-8").splitlines()


def test_nothing_is_built_or_deployed_before_the_checks() -> None:
    """Both later jobs depend on the checks, directly or indirectly."""
    jobs = yaml.safe_load(_WORKFLOW.read_text(encoding="utf-8"))["jobs"]

    assert jobs["build-and-push"]["needs"] == "checks"
    assert jobs["deploy"]["needs"] == "build-and-push"


def _runs_on_push(workflow: Path) -> bool:
    """Return whether ``workflow`` runs for commits pushed to a branch."""
    # YAML 1.1 reads the key "on" as a boolean.
    return "push" in yaml.safe_load(workflow.read_text(encoding="utf-8"))[True]


def test_deploys_do_not_overlap() -> None:
    """A deploy that has started is finished before the next one."""
    workflow = yaml.safe_load(_WORKFLOW.read_text(encoding="utf-8"))

    assert workflow["concurrency"] == {"group": "deploy", "cancel-in-progress": False}


def test_deploy_requires_every_check(tmp_path: Path) -> None:
    """Every other workflow that runs for the pushed commit has to pass first."""
    exit_code, lookups = _run_checks(tmp_path)

    assert exit_code == 0
    others = {
        path.name
        for path in _WORKFLOW.parent.glob("*.yml")
        if path != _WORKFLOW and _runs_on_push(path)
    }
    assert set(lookups) == others


@pytest.mark.parametrize("state", ["", "queued ", "in_progress "])
def test_deploy_waits_for_unfinished_checks(tmp_path: Path, state: str) -> None:
    """A run that has not started or finished yet is looked up again."""
    exit_code, lookups = _run_checks(
        tmp_path, "pytest.yml", first=state, later="completed success"
    )

    assert exit_code == 0
    assert lookups.count("pytest.yml") == 2


@pytest.mark.parametrize("conclusion", ["failure", "cancelled", "skipped"])
def test_deploy_stops_when_a_check_does_not_pass(
    tmp_path: Path, conclusion: str
) -> None:
    """Anything but success stops the deploy."""
    exit_code, _ = _run_checks(tmp_path, "pylint.yml", first=f"completed {conclusion}")

    assert exit_code != 0
