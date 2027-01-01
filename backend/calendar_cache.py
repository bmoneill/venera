"""Short-lived, in-memory cache for calendar calculations.

Working out a calendar takes a lot of CPU time, and the result barely
changes from one minute to the next. This cache lets repeated requests for
about the same place share one result.

Locations are private, so the cache is built to hold as little about them
as possible:

* Callers must use only rounded coordinates in keys, and must not store
  the name of the place.
* Entries live in the memory of this process. They are never written to
  disk or logged.
* Entries are deleted soon after they expire, even when no more requests
  arrive.
"""

import threading
import time
from collections import OrderedDict
from collections.abc import Hashable
from typing import Callable, Generic, Optional, TypeVar

T = TypeVar("T")


class ExpiringCache(Generic[T]):
    """A thread-safe cache with a size limit and a lifetime for each entry.

    When the cache is full, the least recently used entry makes way for
    the new one.
    """

    def __init__(
        self,
        max_entries: int,
        sweep_seconds: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """Create an empty cache.

        Args:
            max_entries: The most entries to hold at a time.
            sweep_seconds: How often to delete expired entries in the
                background, while there are any entries.
            clock: Returns the current time in seconds. Tests replace it.
        """
        self._max_entries = max_entries
        self._sweep_seconds = sweep_seconds
        self._clock = clock
        self._lock = threading.Lock()
        self._entries: OrderedDict[Hashable, tuple[float, T]] = OrderedDict()
        self._sweeper: Optional[threading.Timer] = None

    def __len__(self) -> int:
        """Return the number of entries held, including expired ones."""
        with self._lock:
            return len(self._entries)

    def get(self, key: Hashable) -> Optional[T]:
        """Look up an entry.

        Args:
            key: The key that the value was stored under.

        Returns:
            The stored value, or ``None`` if there is none or it has
            expired.
        """
        with self._lock:
            entry = self._entries.get(key)
            if entry is None or entry[0] <= self._clock():
                return None
            self._entries.move_to_end(key)
            return entry[1]

    def put(self, key: Hashable, value: T, lifetime_seconds: float) -> None:
        """Store an entry, replacing any existing one with the same key.

        Args:
            key: The key to store the value under.
            value: The value to store. It is shared between threads, so it
                must not be changed afterwards.
            lifetime_seconds: How long the entry stays valid.
        """
        with self._lock:
            self._entries[key] = (self._clock() + lifetime_seconds, value)
            self._entries.move_to_end(key)
            while len(self._entries) > self._max_entries:
                self._entries.popitem(last=False)
            self._schedule_sweep()

    def clear(self) -> None:
        """Delete all entries."""
        with self._lock:
            self._entries.clear()

    def sweep(self) -> None:
        """Delete expired entries, and plan another sweep if any are left."""
        with self._lock:
            now = self._clock()
            for key in [k for k, entry in self._entries.items() if entry[0] <= now]:
                del self._entries[key]
            self._sweeper = None
            if self._entries:
                self._schedule_sweep()

    def _schedule_sweep(self) -> None:
        """Start the sweep timer if it is not running. Needs the lock."""
        if self._sweeper is None:
            self._sweeper = threading.Timer(self._sweep_seconds, self.sweep)
            self._sweeper.daemon = True
            self._sweeper.start()
