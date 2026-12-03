from concurrent.futures import ThreadPoolExecutor
from threading import Event
from time import sleep

import pytest

from backend.app.ai.gateway_runtime import CachedPolicyAnswer, CacheUnavailable, PublicPolicyCache


def value(name="v1"):
    return CachedPolicyAnswer('{"answer":"public"}', "groq:mock", name)


def test_cache_ttl_lru_and_provenance():
    now = [0.0]
    cache = PublicPolicyCache(capacity=1, ttl_seconds=3, clock=lambda: now[0])
    calls = []

    def compute():
        calls.append(1)
        return value()

    valid = lambda entry: entry.qualification_version == "v1"
    assert cache.resolve("a", compute=compute, is_current=valid, wait_seconds=1)[1] == "miss"
    assert cache.resolve("a", compute=compute, is_current=valid, wait_seconds=1)[1] == "hit"
    now[0] = 4
    assert cache.resolve("a", compute=compute, is_current=valid, wait_seconds=1)[1] == "miss"
    assert cache.resolve("b", compute=compute, is_current=valid, wait_seconds=1)[1] == "miss"
    assert cache.resolve("a", compute=compute, is_current=valid, wait_seconds=1)[1] == "miss"
    with pytest.raises(CacheUnavailable, match="provenance"):
        cache.resolve("a", compute=compute, is_current=lambda _: False, wait_seconds=1)
    assert len(calls) == 5


def test_concurrent_duplicates_share_one_bounded_computation():
    cache = PublicPolicyCache()
    started, release = Event(), Event()
    calls = []

    def compute():
        calls.append(1)
        started.set()
        assert release.wait(2)
        return value()

    def get():
        return cache.resolve("same", compute=compute, is_current=lambda _: True, wait_seconds=1)

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(get)
        assert started.wait(1)
        second = pool.submit(get)
        sleep(0.02)
        release.set()
        assert first.result()[1] == "miss"
        assert second.result()[1] in {"shared", "hit"}
    assert len(calls) == 1


def test_failed_computation_is_never_cached_and_releases_pending_slot():
    cache = PublicPolicyCache(max_pending=1)

    def fail():
        raise ValueError("synthetic failure")

    with pytest.raises(ValueError):
        cache.resolve("same", compute=fail, is_current=lambda _: True, wait_seconds=1)
    result, mode = cache.resolve("same", compute=value, is_current=lambda _: True, wait_seconds=1)
    assert mode == "miss" and result == value()


def test_waiting_duplicate_times_out_without_new_dispatch():
    cache = PublicPolicyCache()
    started, release = Event(), Event()
    calls = []

    def compute():
        calls.append(1)
        started.set()
        assert release.wait(2)
        return value()

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(cache.resolve, "same", compute=compute, is_current=lambda _: True, wait_seconds=1)
        assert started.wait(1)
        try:
            with pytest.raises(CacheUnavailable, match="timed out"):
                cache.resolve("same", compute=compute, is_current=lambda _: True, wait_seconds=0.01)
        finally:
            release.set()
        assert first.result()[1] == "miss"
    assert len(calls) == 1
