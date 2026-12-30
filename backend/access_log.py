"""Keep observer locations out of the backend's logs.

Observer locations reach the API as query parameters, and the privacy
policy says Venera does not log them. Uvicorn logs the full request target
by default, and the HTTP client logs the full URL of each request to the
weather service, so this module restricts both.
"""

import logging

#: Name of the logger uvicorn writes one line per HTTP request to.
ACCESS_LOGGER_NAME: str = "uvicorn.access"

#: Name of the logger uvicorn writes WebSocket requests and errors to.
ERROR_LOGGER_NAME: str = "uvicorn.error"

#: Name of the logger the HTTP client writes request URLs to, at INFO level.
HTTP_CLIENT_LOGGER_NAME: str = "httpx2"


class QueryStringFilter(logging.Filter):  # pylint: disable=too-few-public-methods
    """Remove the query string from uvicorn access log records.

    Uvicorn passes ``(client, method, target, http_version, status)`` as
    the record arguments. A record of any other shape is dropped, since
    there is no telling where it might carry a query string.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        """Trim the request target of ``record`` in place.

        Args:
            record: A record emitted on the access logger.

        Returns:
            ``True`` if the record is safe to log, ``False`` to drop it.
        """
        args = record.args
        if not isinstance(args, tuple) or len(args) != 5:
            return False
        target = args[2]
        if not isinstance(target, str):
            return False
        record.args = (*args[:2], target.split("?", 1)[0], *args[3:])
        return True


class WebSocketFilter(logging.Filter):  # pylint: disable=too-few-public-methods
    """Remove the query string from uvicorn's WebSocket request records.

    Venera has no WebSocket routes, but uvicorn still logs the target of
    each attempt it rejects.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        """Trim the request target of ``record`` in place, if it has one.

        Args:
            record: A record emitted on uvicorn's error logger.

        Returns:
            Always ``True``, since other server messages must be kept.
        """
        if "WebSocket" in str(record.msg) and isinstance(record.args, tuple):
            record.args = tuple(
                arg.split("?", 1)[0] if isinstance(arg, str) else arg
                for arg in record.args
            )
        return True


_QUERY_STRING_FILTER = QueryStringFilter()
_WEBSOCKET_FILTER = WebSocketFilter()


def keep_locations_out_of_logs() -> None:
    """Restrict the loggers that write request URLs. Safe to call repeatedly."""
    logging.getLogger(ACCESS_LOGGER_NAME).addFilter(_QUERY_STRING_FILTER)
    logging.getLogger(ERROR_LOGGER_NAME).addFilter(_WEBSOCKET_FILTER)
    logging.getLogger(HTTP_CLIENT_LOGGER_NAME).setLevel(logging.WARNING)
