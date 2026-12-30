"""Runs the nginx configs in a real nginx and checks its responses and logs.

The host's config proxies to the container's config, which proxies to a
stand-in backend. Only ports, paths and TLS are changed to run them locally.
"""

import gzip
import http.client
import re
import shutil
import socket
import subprocess
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import NamedTuple, Optional

import pytest

_ROOT: Path = Path(__file__).resolve().parents[2]
_NGINX: Optional[str] = shutil.which("nginx")
_ASSET: str = "/assets/index-abc123.js"
_CLIENT_IP: str = "203.0.113.7"

pytestmark = pytest.mark.skipif(_NGINX is None, reason="nginx is not installed")

_MAIN_CONFIG: str = """
daemon off;
pid {dir}/nginx.pid;
error_log {dir}/main.log;
events {{}}
http {{
    types {{
        text/html html;
        application/javascript js;
    }}
    client_body_temp_path {dir}/client_body;
    proxy_temp_path {dir}/proxy;
    fastcgi_temp_path {dir}/fastcgi;
    uwsgi_temp_path {dir}/uwsgi;
    scgi_temp_path {dir}/scgi;
    include {dir}/conf.d/*.conf;
}}
"""


class _Backend(BaseHTTPRequestHandler):
    """Answers with JSON, except for weather, where the connection drops."""

    def do_GET(self) -> None:  # pylint: disable=invalid-name
        """Handle one request."""
        if self.path.startswith("/api/weather"):
            self.connection.shutdown(socket.SHUT_RDWR)
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'"' + b"a" * 5000 + b'"')

    # pylint: disable-next=redefined-builtin
    def log_message(self, format: str, *args: object) -> None:
        """Keep requests out of the test output."""


class Response(NamedTuple):
    """The parts of a response that the tests look at."""

    status: int
    headers: http.client.HTTPMessage
    body: bytes


class Site(NamedTuple):
    """A running copy of the site."""

    host_port: int
    container_port: int
    host_logs: Path
    container_logs: Path

    def get(self, path: str, port: Optional[int] = None) -> Response:
        """Request ``path``, through the host's nginx unless told otherwise."""
        connection = http.client.HTTPConnection(
            "127.0.0.1", port or self.host_port, timeout=10
        )
        try:
            connection.request(
                "GET",
                path,
                headers={
                    "Accept-Encoding": "gzip",
                    "Referer": "http://venera.test/?coordinates=48.8566,2.3522",
                    "X-Real-IP": _CLIENT_IP,
                    "X-Forwarded-For": _CLIENT_IP,
                },
            )
            response = connection.getresponse()
            return Response(response.status, response.headers, response.read())
        finally:
            connection.close()


def _free_port() -> int:
    """Return a local port that nothing listens on."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _wait_for(port: int, process: subprocess.Popen[bytes]) -> None:
    """Wait until ``process`` accepts connections on ``port``."""
    for _ in range(100):
        assert process.poll() is None, "nginx exited early"
        with socket.socket() as sock:
            if sock.connect_ex(("127.0.0.1", port)) == 0:
                return
        time.sleep(0.1)
    raise TimeoutError("nginx did not start")


def _read(path: str) -> str:
    """Return the text of the repository file at ``path``."""
    return (_ROOT / path).read_text(encoding="utf-8")


def _start(directory: Path, configs: dict[str, str]) -> subprocess.Popen[bytes]:
    """Start nginx with ``configs`` in its ``conf.d``."""
    conf_d = directory / "conf.d"
    conf_d.mkdir(parents=True)
    for name, config in configs.items():
        config = config.replace("/var/log/nginx", str(directory))
        (conf_d / name).write_text(config, encoding="utf-8")
    main = directory / "nginx.conf"
    main.write_text(_MAIN_CONFIG.format(dir=directory), encoding="utf-8")
    assert _NGINX is not None
    return subprocess.Popen(
        [_NGINX, "-p", str(directory), "-e", str(directory / "main.log"), "-c", main]
    )


@pytest.fixture(name="site")
def _site(tmp_path: Path) -> Iterator[Site]:
    """Serve the configs, a small site and a stand-in backend."""
    html = tmp_path / "html"
    (html / "assets").mkdir(parents=True)
    (html / "index.html").write_text("<title>Venera</title>", encoding="utf-8")
    (html / _ASSET.lstrip("/")).write_text("//" + "a" * 5000, encoding="utf-8")

    backend = ThreadingHTTPServer(("127.0.0.1", 0), _Backend)
    threading.Thread(target=backend.serve_forever, daemon=True).start()
    host_port, container_port = _free_port(), _free_port()

    server = (
        _read("frontend/nginx.conf")
        .replace("listen 3000;", f"listen 127.0.0.1:{container_port};")
        .replace("/usr/share/nginx/html", str(html))
        .replace("backend:8000", f"127.0.0.1:{backend.server_port}")
    )
    host = _read("deploy/nginx-venera.conf")
    # Without a certificate only plain HTTP works, so the redirect is left out.
    host = re.sub(r"^server \{.*?^\}\n", "", host, count=1, flags=re.M | re.S)
    host = re.sub(r"^\s*(listen \[|ssl_).*\n", "", host, flags=re.M)
    host = host.replace("listen 443 ssl http2;", f"listen 127.0.0.1:{host_port};")
    host = host.replace("127.0.0.1:3000", f"127.0.0.1:{container_port}")

    processes: list[subprocess.Popen[bytes]] = []
    try:
        container_dir, host_dir = tmp_path / "container", tmp_path / "host"
        hardening = _read("frontend/nginx-hardening.conf")
        processes.append(
            _start(
                container_dir,
                {"00-hardening.conf": hardening, "default.conf": server},
            )
        )
        _wait_for(container_port, processes[-1])
        processes.append(_start(host_dir, {"venera.conf": host}))
        _wait_for(host_port, processes[-1])
        yield Site(host_port, container_port, host_dir, container_dir)
    finally:
        for process in processes:
            process.terminate()
            process.wait(timeout=10)
        backend.shutdown()
        backend.server_close()


def _logs(directory: Path) -> str:
    """Return everything that nginx logged to ``directory``."""
    return "".join(
        path.read_text(encoding="utf-8") for path in sorted(directory.glob("*.log"))
    )


def test_logs_hold_no_locations(site: Site) -> None:
    """Neither successful, failed nor rejected requests reveal a location."""
    query = "?coordinates=48.8566,2.3522"
    assert site.get(f"/api/moon{query}").status == 200
    assert site.get(f"/api/weather{query}").status == 502
    statuses = {site.get(f"/api/search{query}").status for _ in range(20)}
    assert statuses == {200, 429}

    for directory in (site.host_logs, site.container_logs):
        logs = _logs(directory)
        assert '"GET /api/moon HTTP/1.' in logs
        assert " 502 " in logs
        assert " 429 " in logs
        assert "48.8566" not in logs


def test_container_logs_hold_no_client_addresses(site: Site) -> None:
    """Only the host's nginx, whose logs expire, records who sent a request."""
    site.get("/api/moon", port=site.container_port)
    site.get("/api/weather", port=site.container_port)

    logs = _logs(site.container_logs)
    assert "/api/weather" in logs
    assert _CLIENT_IP not in logs


@pytest.mark.parametrize(
    ("path", "cache_control"),
    [
        (_ASSET, "public, max-age=31536000, immutable"),
        ("/", "no-cache"),
        ("/calendar", "no-cache"),
        ("/api/moon", None),
    ],
)
def test_cache_headers(site: Site, path: str, cache_control: Optional[str]) -> None:
    """Assets are cached for good, and pages are always checked for changes."""
    response = site.get(path)

    assert response.status == 200
    assert response.headers["Cache-Control"] == cache_control


@pytest.mark.parametrize("path", ["/assets/index-old.js", "/favicon.ico"])
def test_missing_files_are_not_found(site: Site, path: str) -> None:
    """A missing file is not answered with the index page, nor cached."""
    response = site.get(path)

    assert response.status == 404
    assert response.headers["Cache-Control"] is None


@pytest.mark.parametrize(
    "path", ["/", _ASSET, "/assets/index-old.js", "/favicon.ico", "/api/moon"]
)
def test_security_headers_are_sent_everywhere(site: Site, path: str) -> None:
    """No location drops the headers that are set for the whole server."""
    headers = site.get(path).headers

    assert "default-src 'self'" in headers["Content-Security-Policy"]
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["Referrer-Policy"] == "no-referrer"


@pytest.mark.parametrize("path", [_ASSET, "/api/moon"])
def test_responses_are_compressed(site: Site, path: str) -> None:
    """Responses stay compressed on their way through the host's nginx."""
    response = site.get(path)

    assert response.headers["Content-Encoding"] == "gzip"
    assert response.headers["Vary"] == "Accept-Encoding"
    assert len(gzip.decompress(response.body)) > 5000
