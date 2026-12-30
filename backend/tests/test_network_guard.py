"""Tests for the suite's own protection against network access."""

import socket

import pytest

from backend import openmeteo
from backend.tests.network_guard import NetworkAccessError


def test_other_machines_are_unreachable() -> None:
    """Neither a connection nor a name lookup gets out."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        with pytest.raises(NetworkAccessError):
            sock.connect(("192.0.2.1", 80))
    with pytest.raises(NetworkAccessError):
        socket.getaddrinfo("example.com", 443)


def test_weather_service_is_stubbed_even_after_undo(monkeypatch) -> None:
    """Undoing a test's own patches does not remove the stub."""
    monkeypatch.undo()
    with pytest.raises(openmeteo.WeatherServiceError):
        openmeteo.fetch_current_weather(0.0, 0.0)
