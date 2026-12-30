"""Tests for downloading and checking the ephemeris file."""

import hashlib
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Iterator

import httpx2 as httpx
import pytest

from backend import astronomy, ephemeris_file

CONTENT: bytes = b"ephemeris" * 1000


class _Handler(BaseHTTPRequestHandler):
    """Serves the file whole, cut short, or not at all."""

    def do_GET(self) -> None:  # pylint: disable=invalid-name
        """Answer according to the requested path."""
        server: _Server = self.server  # type: ignore[assignment]
        server.requests += 1
        if self.path == "/silent":
            server.stopped.wait(timeout=10)
            return
        self.send_response(200)
        self.end_headers()
        # Without a Content-Length, the client cannot tell that data is missing.
        self.wfile.write(CONTENT[:100] if self.path == "/cut-short" else CONTENT)

    def log_message(self, format: str, *args: object) -> None:
        """Keep the test output quiet."""


class _Server(ThreadingHTTPServer):
    """A local stand-in for the JPL server."""

    requests: int = 0
    stopped: threading.Event


@pytest.fixture(name="server")
def fixture_server(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Server]:
    """Run the stand-in server and expect its content."""
    server = _Server(("127.0.0.1", 0), _Handler)
    server.stopped = threading.Event()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(
        ephemeris_file, "EPHEMERIS_SHA256", hashlib.sha256(CONTENT).hexdigest()
    )
    _serve(monkeypatch, server, "/whole")
    yield server
    server.stopped.set()
    server.shutdown()
    server.server_close()


def _serve(monkeypatch: pytest.MonkeyPatch, server: _Server, path: str) -> None:
    """Point the download at ``path`` on the stand-in server."""
    url = f"http://127.0.0.1:{server.server_port}{path}"
    monkeypatch.setattr(ephemeris_file, "EPHEMERIS_URL", url)


def test_missing_file_is_downloaded_once(server: _Server, tmp_path: Path) -> None:
    """The file is put into a new directory and used from there afterwards."""
    directory = tmp_path / "new"
    path = ephemeris_file.ensure_ephemeris(directory)
    assert path.read_bytes() == CONTENT
    assert list(directory.iterdir()) == [path]

    assert ephemeris_file.ensure_ephemeris(directory) == path
    assert server.requests == 1


@pytest.mark.usefixtures("server")
def test_damaged_file_is_replaced(tmp_path: Path) -> None:
    """A file that was cut short earlier does not stay in use."""
    damaged = tmp_path / ephemeris_file.EPHEMERIS_FILE
    damaged.write_bytes(CONTENT[:100])
    assert ephemeris_file.ensure_ephemeris(tmp_path).read_bytes() == CONTENT


def test_incomplete_download_is_not_kept(
    server: _Server, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A download that ends early fails and leaves no files behind."""
    _serve(monkeypatch, server, "/cut-short")
    with pytest.raises(ephemeris_file.EphemerisDownloadError):
        ephemeris_file.ensure_ephemeris(tmp_path)
    assert not list(tmp_path.iterdir())


def test_silent_server_does_not_block_startup(
    server: _Server, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Loading gives up on a stalled download, so the server can start."""
    _serve(monkeypatch, server, "/silent")
    monkeypatch.setattr(ephemeris_file, "DOWNLOAD_TIMEOUT_SECONDS", 0.1)
    monkeypatch.setattr(astronomy, "_DATA_DIR", str(tmp_path))
    with pytest.raises(httpx.TimeoutException):
        ephemeris_file.ensure_ephemeris(tmp_path)
    assert astronomy.load() is False
    assert not list(tmp_path.iterdir())


def test_checksum_matches_the_image() -> None:
    """The file in the Docker image passes the check at startup."""
    dockerfile = Path(__file__).resolve().parents[1] / "Dockerfile"
    match = re.search(r"sha256:([0-9a-f]{64})", dockerfile.read_text(encoding="utf-8"))
    assert match is not None
    assert match.group(1) == ephemeris_file.EPHEMERIS_SHA256
