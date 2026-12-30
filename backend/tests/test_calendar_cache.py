"""Tests for the calendar cache (``backend.calendar_cache``)."""

import threading

import pytest

from backend.calendar_cache import ExpiringCache


class _Clock:
    """A clock that only moves when told to."""

    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


@pytest.fixture(name="clock")
def _clock():
    return _Clock()


@pytest.fixture(name="cache")
def _cache(clock):
    return ExpiringCache(max_entries=2, sweep_seconds=3600.0, clock=clock)


def test_returns_a_stored_value_until_it_expires(cache, clock):
    cache.put("a", 1, lifetime_seconds=10.0)
    clock.now = 9.9
    assert cache.get("a") == 1
    clock.now = 10.0
    assert cache.get("a") is None


def test_unknown_key_returns_none(cache):
    assert cache.get("a") is None


def test_drops_the_least_recently_used_entry_when_full(cache):
    cache.put("a", 1, 10.0)
    cache.put("b", 2, 10.0)
    cache.get("a")
    cache.put("c", 3, 10.0)
    assert len(cache) == 2
    assert cache.get("a") == 1
    assert cache.get("b") is None


def test_sweep_deletes_only_expired_entries(cache, clock):
    cache.put("a", 1, 10.0)
    cache.put("b", 2, 20.0)
    clock.now = 15.0
    cache.sweep()
    assert len(cache) == 1
    assert cache.get("b") == 2


def test_expired_entries_are_deleted_without_further_requests():
    """Locations must not stay in memory just because nobody else asks."""
    cache = ExpiringCache(max_entries=2, sweep_seconds=0.01)
    cache.put("a", 1, lifetime_seconds=0.0)
    for _ in range(500):
        if len(cache) == 0:
            break
        threading.Event().wait(0.01)
    assert len(cache) == 0


def test_concurrent_use_keeps_the_size_limit(cache):
    def work(offset):
        for i in range(200):
            cache.put(offset + i, i, 10.0)
            cache.get(offset + i)

    threads = [threading.Thread(target=work, args=(n * 1000,)) for n in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(cache) == 2
