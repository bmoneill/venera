"""Tests for keeping query strings out of the backend access log."""

import logging
import threading
import time
import urllib.request

import uvicorn
from httpx2 import _client as httpx2_client

from backend import access_log
from backend.main import app


class _Capture(logging.Handler):
    """Collect formatted log messages."""

    def __init__(self) -> None:
        """Start with no messages."""
        super().__init__()
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        """Store the formatted message of ``record``."""
        self.messages.append(record.getMessage())


def _record(args: tuple[object, ...]) -> logging.LogRecord:
    """Build an access log record with the given arguments."""
    return logging.LogRecord("uvicorn.access", logging.INFO, "", 0, "", args, None)


def test_running_server_logs_path_without_query() -> None:
    """A real uvicorn server serving the app never logs the coordinates."""
    logger = logging.getLogger(access_log.ACCESS_LOGGER_NAME)
    capture = _Capture()
    previous_level = logger.level
    logger.addHandler(capture)
    logger.setLevel(logging.INFO)
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=0, log_config=None)
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 10
        while not server.started and time.monotonic() < deadline:
            time.sleep(0.01)
        port = server.servers[0].sockets[0].getsockname()[1]
        url = f"http://127.0.0.1:{port}/api/health?coordinates=40.713%2C+-74.006"
        with urllib.request.urlopen(url, timeout=5) as response:
            assert response.status == 200
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        logger.removeHandler(capture)
        logger.setLevel(previous_level)

    assert len(capture.messages) == 1
    assert '"GET /api/health HTTP/1.1" 200' in capture.messages[0]
    assert "coordinates" not in capture.messages[0]
    assert "40.713" not in capture.messages[0]


def test_filter_drops_unrecognised_records() -> None:
    """Records that do not look like uvicorn's are not logged."""
    log_filter = access_log.QueryStringFilter()

    assert not log_filter.filter(_record(("/api/moon?coordinates=1,2",)))
    assert not log_filter.filter(_record(("c", "GET", None, "1.1", 200)))


def test_websocket_target_is_trimmed() -> None:
    """Rejected WebSocket requests are logged without their query string."""
    record = _record(("client", "/api/moon?coordinates=1,2"))
    record.msg = '%s - "WebSocket %s" 403'

    assert access_log.WebSocketFilter().filter(record)
    assert record.getMessage() == 'client - "WebSocket /api/moon" 403'


def test_other_server_messages_are_unchanged() -> None:
    """The filter leaves the rest of uvicorn's messages alone."""
    record = _record(("why?", 1))
    record.msg = "%s %d"

    assert access_log.WebSocketFilter().filter(record)
    assert record.getMessage() == "why? 1"


def test_http_client_does_not_log_urls() -> None:
    """The HTTP client's per-request INFO line holds the coordinates."""
    access_log.keep_locations_out_of_logs()

    assert httpx2_client.logger.name == access_log.HTTP_CLIENT_LOGGER_NAME
    assert not httpx2_client.logger.isEnabledFor(logging.INFO)


def test_install_is_idempotent() -> None:
    """Installing twice leaves a single filter on the logger."""
    access_log.keep_locations_out_of_logs()
    access_log.keep_locations_out_of_logs()
    filters = logging.getLogger(access_log.ACCESS_LOGGER_NAME).filters

    assert sum(isinstance(f, access_log.QueryStringFilter) for f in filters) == 1
