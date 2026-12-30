"""Checks that the frontend's nginx config keeps its security settings."""

import re
from pathlib import Path

import pytest

_ROOT: Path = Path(__file__).resolve().parents[2]


def _directives(path: str) -> str:
    """Return the config at ``path`` with comment lines removed."""
    lines = (_ROOT / path).read_text(encoding="utf-8").splitlines()
    return "\n".join(line for line in lines if not line.lstrip().startswith("#"))


@pytest.mark.parametrize(
    "header", ["Content-Security-Policy", "X-Content-Type-Options", "Referrer-Policy"]
)
def test_security_header_is_always_sent(header: str) -> None:
    """Each header is also sent with error responses, hence ``always``."""
    config = _directives("frontend/nginx-hardening.conf")
    assert re.search(rf'^add_header {header} "[^"]+" always;$', config, re.MULTILINE)


def test_server_config_does_not_drop_security_headers() -> None:
    """An ``add_header`` in a server block would discard the inherited ones."""
    assert "add_header" not in _directives("frontend/nginx.conf")


def test_every_proxied_location_is_rate_limited() -> None:
    """Each proxied location uses a rate limit zone that is really defined."""
    config = _directives("frontend/nginx.conf")
    zones = re.findall(
        r"limit_req_zone \$http_x_real_ip zone=(\w+):",
        _directives("frontend/nginx-hardening.conf"),
    )
    limits = re.findall(r"limit_req\s+zone=(\w+)", config)

    assert limits
    assert len(limits) == config.count("proxy_pass")
    assert set(limits) == set(zones)


def test_host_nginx_sets_the_rate_limit_key() -> None:
    """The host overwrites ``X-Real-IP`` so clients cannot choose their own."""
    config = _directives("deploy/nginx-venera.conf")
    assert re.search(r"proxy_set_header\s+X-Real-IP\s+\$remote_addr;", config)


def test_frontend_image_installs_the_hardening_config() -> None:
    """The config only takes effect if the image copies it into ``conf.d``."""
    dockerfile = _directives("frontend/Dockerfile")
    assert "COPY nginx-hardening.conf /etc/nginx/conf.d/" in dockerfile


def test_host_config_works_with_older_nginx() -> None:
    """The host has the nginx of its distribution, which may predate 1.25.1."""
    config = _directives("deploy/nginx-venera.conf")

    assert "http2 on;" not in config
    assert "listen 443 ssl http2;" in config
