"""Checks that the nginx configs keep private data out of their logs."""

import re
from pathlib import Path

import pytest

_ROOT: Path = Path(__file__).resolve().parents[2]
_HOST: str = "deploy/nginx-venera.conf"

#: Each server config, the config its log format is in, and the format's name.
_CONFIGS: list[tuple[str, str, str]] = [
    ("frontend/nginx.conf", "frontend/nginx-hardening.conf", "venera_private"),
    (_HOST, _HOST, "venera_no_query"),
]


def _directives(path: str) -> str:
    """Return the config at ``path`` with comment lines removed."""
    lines = (_ROOT / path).read_text(encoding="utf-8").splitlines()
    return "\n".join(line for line in lines if not line.lstrip().startswith("#"))


def _log_format(path: str, name: str) -> str:
    """Return the definition of the log format called ``name``."""
    match = re.search(rf"log_format\s+{name}\s+([^;]+);", _directives(path))
    assert match is not None
    return match.group(1)


@pytest.mark.parametrize(("_server", "path", "name"), _CONFIGS)
def test_log_format_omits_query_strings(_server: str, path: str, name: str) -> None:
    """The access log format has no variable that can hold a query string."""
    assert not re.search(
        r"\$(request\b|request_uri|args|query_string|arg_|http_referer)",
        _log_format(path, name),
    )


def test_container_log_format_omits_client_addresses() -> None:
    """Container logs rotate by size, so they must not hold any addresses."""
    log_format = _log_format("frontend/nginx-hardening.conf", "venera_private")
    assert not re.search(r"remote_addr|x_real_ip|forwarded_for", log_format)


@pytest.mark.parametrize(("server", "_format", "name"), _CONFIGS)
def test_every_server_uses_safe_logs(server: str, _format: str, name: str) -> None:
    """Each server block overrides both of nginx's default logs.

    The paths matter too: in the container they are links to its output.
    """
    config = _directives(server)
    servers = len(re.findall(r"^server\s*\{", config, re.MULTILINE))
    access = re.findall(r"access_log\s+([^;]+);", config)
    errors = re.findall(r"error_log\s+([^;]+);", config)

    assert servers > 0
    assert access == [f"/var/log/nginx/access.log {name}"] * servers
    assert errors == ["/var/log/nginx/error.log emerg"] * servers
