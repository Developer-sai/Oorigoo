"""Resilience primitives for external calls (LLM providers, webhooks, MCP
tool connections): circuit breaker, exponential backoff with full jitter,
token-bucket rate limiting, an idempotency-key cache, and a bulkhead
(bounded concurrency) guard. Pure stdlib, dependency-free -- this is the
"nothing breaks silently" layer referenced across llm_provider.py,
ws_manager.py, and integrations.py.
"""
from __future__ import annotations

import random
import time
from collections import deque
from dataclasses import dataclass, field
from enum import Enum
from threading import Lock
from typing import Callable, TypeVar

T = TypeVar("T")


# ---------------------------------------------------------------------------
# Circuit breaker
# ---------------------------------------------------------------------------

class CircuitState(str, Enum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class CircuitOpenError(RuntimeError):
    """Raised instead of attempting a call while the breaker is OPEN."""


class CircuitBreaker:
    """Closed -> Open -> Half-Open -> Closed, the standard Hystrix-style
    state machine. Trips OPEN after `failure_threshold` consecutive
    failures, so a struggling provider stops being hammered with requests
    that are overwhelmingly likely to also fail. After `reset_timeout_s`,
    one trial call is allowed through (HALF_OPEN); success closes the
    breaker again, failure re-opens it.
    """

    def __init__(self, failure_threshold: int = 5, reset_timeout_s: float = 30.0) -> None:
        self.failure_threshold = failure_threshold
        self.reset_timeout_s = reset_timeout_s
        self._state = CircuitState.CLOSED
        self._failure_count = 0
        self._opened_at: float | None = None
        self._lock = Lock()

    @property
    def state(self) -> CircuitState:
        with self._lock:
            if self._state == CircuitState.OPEN and self._opened_at is not None:
                if time.monotonic() - self._opened_at >= self.reset_timeout_s:
                    self._state = CircuitState.HALF_OPEN
            return self._state

    def before_call(self) -> None:
        if self.state == CircuitState.OPEN:
            raise CircuitOpenError("circuit breaker is open")

    def record_success(self) -> None:
        with self._lock:
            self._failure_count = 0
            self._state = CircuitState.CLOSED
            self._opened_at = None

    def record_failure(self) -> None:
        with self._lock:
            self._failure_count += 1
            if self._state == CircuitState.HALF_OPEN or self._failure_count >= self.failure_threshold:
                self._state = CircuitState.OPEN
                self._opened_at = time.monotonic()

    def call(self, fn: Callable[[], T]) -> T:
        self.before_call()
        try:
            result = fn()
        except Exception:
            self.record_failure()
            raise
        else:
            self.record_success()
            return result


# ---------------------------------------------------------------------------
# Exponential backoff with full jitter (AWS architecture blog formula)
# ---------------------------------------------------------------------------

def backoff_delay(attempt: int, base: float = 0.5, cap: float = 30.0) -> float:
    """sleep = random_between(0, min(cap, base * 2^attempt)). "Full jitter"
    avoids the thundering-herd effect of every failed caller retrying at
    the exact same moment.
    """
    ceiling = min(cap, base * (2 ** attempt))
    return random.uniform(0, ceiling)


def retry_with_backoff(fn: Callable[[], T], max_attempts: int = 4, base: float = 0.5, cap: float = 30.0,
                        sleep: Callable[[float], None] = time.sleep) -> T:
    last_exc: Exception | None = None
    for attempt in range(max_attempts):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001 - deliberately generic: retry any transient failure
            last_exc = exc
            if attempt < max_attempts - 1:
                sleep(backoff_delay(attempt, base, cap))
    assert last_exc is not None
    raise last_exc


# ---------------------------------------------------------------------------
# Token bucket -- rate limiting / weighted fair queuing across concurrent runs
# ---------------------------------------------------------------------------

class TokenBucket:
    """Classic token bucket: refills at `rate` tokens/second up to
    `capacity`. `try_consume` is non-blocking (returns False if not enough
    tokens are currently available) so callers decide whether to queue,
    reject, or degrade instead of blocking a whole request thread.
    """

    def __init__(self, capacity: float, rate: float) -> None:
        self.capacity = capacity
        self.rate = rate
        self._tokens = capacity
        self._last_refill = time.monotonic()
        self._lock = Lock()

    def _refill(self) -> None:
        now = time.monotonic()
        elapsed = now - self._last_refill
        self._tokens = min(self.capacity, self._tokens + elapsed * self.rate)
        self._last_refill = now

    def try_consume(self, amount: float = 1.0) -> bool:
        with self._lock:
            self._refill()
            if self._tokens >= amount:
                self._tokens -= amount
                return True
            return False


# ---------------------------------------------------------------------------
# Bulkhead -- cap concurrent in-flight calls per resource (e.g. per provider)
# ---------------------------------------------------------------------------

class Bulkhead:
    """Bounded concurrency guard: at most `max_concurrent` callers may hold
    the bulkhead at once, so one slow/struggling downstream (e.g. a hung
    LLM provider) can't exhaust every worker thread/connection in the
    shared pool. `acquire`/`release` are cooperative (call sites use them
    as a context manager); this is not an OS-level semaphore.
    """

    def __init__(self, max_concurrent: int = 4) -> None:
        self.max_concurrent = max_concurrent
        self._in_flight = 0
        self._lock = Lock()

    def try_acquire(self) -> bool:
        with self._lock:
            if self._in_flight < self.max_concurrent:
                self._in_flight += 1
                return True
            return False

    def release(self) -> None:
        with self._lock:
            self._in_flight = max(0, self._in_flight - 1)

    def __enter__(self) -> "Bulkhead":
        if not self.try_acquire():
            raise RuntimeError("bulkhead at capacity")
        return self

    def __exit__(self, *exc_info) -> None:
        self.release()


# ---------------------------------------------------------------------------
# Idempotency cache -- prevents a retried call from double-executing a
# side-effecting action (e.g. a webhook POST retried after a timeout).
# ---------------------------------------------------------------------------

class IdempotencyCache:
    def __init__(self, max_size: int = 2048) -> None:
        self.max_size = max_size
        self._seen: dict[str, T] = {}
        self._order: deque[str] = deque()
        self._lock = Lock()

    def get(self, key: str):
        with self._lock:
            return self._seen.get(key)

    def put(self, key: str, value) -> None:
        with self._lock:
            if key not in self._seen and len(self._order) >= self.max_size:
                oldest = self._order.popleft()
                self._seen.pop(oldest, None)
            if key not in self._seen:
                self._order.append(key)
            self._seen[key] = value


# ---------------------------------------------------------------------------
# WebSocket replay buffer -- monotonic sequence numbers per run_id, the same
# idea as TCP sequence numbers / Kafka consumer offsets, so a client that
# reconnects mid-run can ask for "everything since seq N" instead of
# silently losing events broadcast while it was disconnected.
# ---------------------------------------------------------------------------

@dataclass
class ReplayBuffer:
    max_events: int = 200
    _events: deque[tuple[int, dict]] = field(default_factory=deque)
    _next_seq: int = 0

    def append(self, event: dict) -> int:
        seq = self._next_seq
        self._next_seq += 1
        self._events.append((seq, event))
        while len(self._events) > self.max_events:
            self._events.popleft()
        return seq

    def since(self, last_seq: int) -> list[tuple[int, dict]]:
        return [(seq, event) for seq, event in self._events if seq > last_seq]
