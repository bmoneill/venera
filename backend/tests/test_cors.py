"""Tests for the CORS allowed-origins parsing helper in :mod:`backend.main`."""

from backend.main import _parse_allowed_origins


class TestParseAllowedOrigins:
    """Tests for :func:`backend.main._parse_allowed_origins`."""

    def test_default_value_returns_two_localhost_origins(self) -> None:
        """The default env value should yield both localhost dev origins."""
        default = "http://localhost:3000,http://localhost:5173"
        result: list[str] = _parse_allowed_origins(default)
        assert result == ["http://localhost:3000", "http://localhost:5173"]

    def test_parses_custom_comma_separated_string(self) -> None:
        """Custom values are split on commas and whitespace is trimmed."""
        custom = "https://venera.sh, https://www.venera.sh"
        result: list[str] = _parse_allowed_origins(custom)
        assert result == ["https://venera.sh", "https://www.venera.sh"]

    def test_empty_string_returns_empty_list(self) -> None:
        """An empty string should produce an empty list, not [""]."""
        result: list[str] = _parse_allowed_origins("")
        assert result == []
