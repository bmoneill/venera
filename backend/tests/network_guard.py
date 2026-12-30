"""Keep the test suite off the network.

Only connections to this machine are allowed, which a test that starts a real
server needs. Anything else raises :class:`NetworkAccessError`.
"""

import ipaddress
import socket
from typing import Any

from skyfield import iokit

_real_connect = socket.socket.connect
_real_connect_ex = socket.socket.connect_ex
_real_getaddrinfo = socket.getaddrinfo


class NetworkAccessError(RuntimeError):
    """Raised when a test tries to reach another machine.

    Not an ``OSError``, so that code handling network failures does not hide
    the mistake.
    """


def _require_local(host: Any) -> None:
    """Raise if ``host`` is not this machine.

    Args:
        host: A host name or IP address, or ``None`` for any local address.

    Raises:
        NetworkAccessError: If ``host`` is another machine.
    """
    name = host.decode() if isinstance(host, bytes) else host
    if name in (None, "", "localhost"):
        return
    try:
        if ipaddress.ip_address(name).is_loopback:
            return
    except ValueError:
        pass
    raise NetworkAccessError(f"A test tried to reach {name!r}.")


def _check_address(sock: socket.socket, address: Any) -> None:
    """Raise if ``address`` is on another machine. Unix sockets are allowed."""
    if sock.family in (socket.AF_INET, socket.AF_INET6):
        _require_local(address[0])


def _connect(self: socket.socket, address: Any) -> None:
    """Connect to a local ``address``."""
    _check_address(self, address)
    _real_connect(self, address)


def _connect_ex(self: socket.socket, address: Any) -> int:
    """Connect to a local ``address``, returning an error code."""
    _check_address(self, address)
    return _real_connect_ex(self, address)


def _getaddrinfo(host: Any, *args: Any, **kwargs: Any) -> Any:
    """Look up a local ``host``."""
    _require_local(host)
    return _real_getaddrinfo(host, *args, **kwargs)


def _refuse_download(url: str, *_args: Any, **_kwargs: Any) -> None:
    """Fail the way Skyfield does when it cannot download a file."""
    raise OSError(f"cannot download {url} during tests")


def install() -> None:
    """Block network access for the rest of the process."""
    socket.socket.connect = _connect  # type: ignore[method-assign]
    socket.socket.connect_ex = _connect_ex  # type: ignore[method-assign]
    socket.getaddrinfo = _getaddrinfo
    iokit.download = _refuse_download
