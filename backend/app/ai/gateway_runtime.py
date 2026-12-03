"""Bounded process-local gateway telemetry and public-policy answer reuse.

Durable account limits and breaker state live in PostgreSQL. This module does
not allocate quota, activate models, log text, or claim cross-worker cache
coherence. Callers must authorize evidence and verify provenance on every use.
"""

from __future__ import annotations

from collections import Counter, OrderedDict, deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from math import ceil, isfinite
from threading import Event, RLock
from time import monotonic
from typing import Callable

from backend.app.diagnostics import log_event


@dataclass(frozen=True)
class CachedPolicyAnswer:
    payload_json: str
    model_key: str
    qualification_version: str


class CacheUnavailable(RuntimeError):
    """A shared computation could not supply a currently valid answer."""


@dataclass
class _PendingAnswer:
    done: Event = field(default_factory=Event)
    result: CachedPolicyAnswer | None = None


class PublicPolicyCache:
    """Bounded exact-match TTL/LRU with one in-process computation per key."""

    def __init__(
        self, *, capacity: int = 128, ttl_seconds: float = 300,
        max_pending: int = 32, clock: Callable[[], float] = monotonic,
    ) -> None:
        if capacity <= 0 or max_pending <= 0 or not isfinite(ttl_seconds) or ttl_seconds <= 0:
            raise ValueError("cache bounds must be positive")
        self._capacity = capacity
        self._ttl = ttl_seconds
        self._max_pending = max_pending
        self._clock = clock
        self._entries: OrderedDict[str, tuple[float, CachedPolicyAnswer]] = OrderedDict()
        self._pending: dict[str, _PendingAnswer] = {}
        self._lock = RLock()

    def resolve(
        self, key: str, *,
        compute: Callable[[], CachedPolicyAnswer],
        is_current: Callable[[CachedPolicyAnswer], bool],
        wait_seconds: float,
    ) -> tuple[CachedPolicyAnswer, str]:
        if not isfinite(wait_seconds) or wait_seconds <= 0:
            raise CacheUnavailable("public-policy wait budget exhausted")
        # Never hold a cache lock while reading registry state or calling LLMs.
        # Stale entries are removed only if they are still the observed entry.
        while True:
            with self._lock:
                entry = self._entries.get(key)
                if entry is not None and entry[0] <= self._clock():
                    self._entries.pop(key, None)
                    entry = None
                if entry is not None:
                    self._entries.move_to_end(key)
                else:
                    pending = self._pending.get(key)
                    leader = pending is None
                    if leader:
                        if len(self._pending) >= self._max_pending:
                            raise CacheUnavailable("public-policy computation capacity exhausted")
                        pending = _PendingAnswer()
                        self._pending[key] = pending
                    break
            if is_current(entry[1]):
                return entry[1], "hit"
            with self._lock:
                if self._entries.get(key) is entry:
                    self._entries.pop(key, None)

        if not leader:
            if not pending.done.wait(wait_seconds):
                raise CacheUnavailable("public-policy shared computation timed out")
            result = pending.result
            if result is None or not is_current(result):
                raise CacheUnavailable("public-policy shared computation unavailable")
            return result, "shared"

        try:
            result = compute()
            if not is_current(result):
                raise CacheUnavailable("public-policy provenance changed")
            with self._lock:
                self._entries[key] = (self._clock() + self._ttl, result)
                self._entries.move_to_end(key)
                while len(self._entries) > self._capacity:
                    self._entries.popitem(last=False)
                pending.result = result
            return result, "miss"
        finally:
            with self._lock:
                self._pending.pop(key, None)
                pending.done.set()


def _percentile95(values) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return round(ordered[ceil(len(ordered) * 0.95) - 1], 2)


class GatewayRuntime:
    """Process-lifetime counters and bounded, privacy-safe recent attempts."""

    def __init__(self) -> None:
        self._lock = RLock()
        self._since = datetime.now(timezone.utc)
        self._counts: Counter[str] = Counter()
        self._provider_counts: dict[str, Counter[str]] = {}
        self._latencies: deque[float] = deque(maxlen=256)
        self._provider_latencies: dict[str, deque[float]] = {}
        self._recent: deque[dict] = deque(maxlen=50)

    def attempt(
        self, *, provider: str, result: str, elapsed_ms: float,
        accounted_tokens: int, usage_known: bool, ordinal: int,
        recovery_probe: bool, correlation_id: str | None,
    ) -> None:
        if provider not in {"groq", "gemini", "openrouter", "cloudflare", "modelscope", "agnes", "chutes"}:
            return
        if result not in {
            "ok", "rate_limited", "timeout", "unavailable", "http_error",
            "auth", "invalid_response", "provider", "cancelled",
        }:
            result = "provider"
        elapsed = round(max(0.0, elapsed_ms), 2) if isfinite(elapsed_ms) else 0.0
        tokens = max(0, accounted_tokens)
        with self._lock:
            counts = self._provider_counts.setdefault(provider, Counter())
            counts["attempts"] += 1
            counts["transport_successes"] += int(result == "ok")
            counts["failures"] += int(result not in {"ok", "cancelled"})
            counts["cancelled"] += int(result == "cancelled")
            counts["rate_limits"] += int(result == "rate_limited")
            counts["accounted_tokens"] += tokens
            counts["unknown_usage_attempts"] += int(not usage_known)
            self._counts["attempts"] += 1
            self._counts["accounted_tokens"] += tokens
            self._counts["unknown_usage_attempts"] += int(not usage_known)
            self._counts["alternate_attempts"] += int(ordinal > 1)
            self._provider_latencies.setdefault(provider, deque(maxlen=256)).append(elapsed)
            self._recent.append({
                "time_utc": datetime.now(timezone.utc).isoformat(),
                "correlation_id": correlation_id,
                "provider": provider, "result": result,
                "elapsed_ms": elapsed, "accounted_tokens": tokens,
                "usage_known": usage_known, "ordinal": ordinal,
                "recovery_probe": recovery_probe,
            })
        log_event(
            "gateway_attempt", provider=provider, result=result,
            elapsed_ms=elapsed, accounted_tokens=tokens, usage_known=usage_known,
            ordinal=ordinal, recovery_probe=recovery_probe,
        )

    def request(self, *, accepted: bool, attempts: int, cache: str, elapsed_ms: float) -> None:
        with self._lock:
            self._counts["requests"] += 1
            self._counts["accepted"] += int(accepted)
            self._counts["unaccepted"] += int(not accepted)
            self._counts["failover_requests"] += int(attempts > 1)
            self._counts["failover_accepted"] += int(attempts > 1 and accepted)
            if cache in {"hit", "shared", "miss", "bypass"}:
                self._counts["cache_" + cache] += 1
            if isfinite(elapsed_ms) and elapsed_ms >= 0:
                self._latencies.append(elapsed_ms)

    def snapshot(self) -> dict:
        with self._lock:
            fields = (
                "requests", "accepted", "unaccepted", "attempts", "accounted_tokens",
                "unknown_usage_attempts", "alternate_attempts", "failover_requests",
                "failover_accepted", "cache_hit", "cache_shared", "cache_miss", "cache_bypass",
            )
            return {
                "scope": "process_since_start",
                "since_utc": self._since.isoformat(),
                **{key: self._counts[key] for key in fields},
                "p95_gateway_ms": _percentile95(self._latencies),
                "latency_sample_count": len(self._latencies),
                "providers": {
                    provider: {
                        **{key: counts[key] for key in (
                            "attempts", "transport_successes", "failures", "rate_limits",
                            "accounted_tokens", "unknown_usage_attempts", "cancelled",
                        )},
                        "p95_attempt_ms": _percentile95(self._provider_latencies[provider]),
                        "latency_sample_count": len(self._provider_latencies[provider]),
                    }
                    for provider, counts in self._provider_counts.items()
                },
                "recent_attempts": [dict(item) for item in reversed(self._recent)],
            }
