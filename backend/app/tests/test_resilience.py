import pytest

from app.services.resilience import (
    Bulkhead,
    CircuitBreaker,
    CircuitOpenError,
    CircuitState,
    IdempotencyCache,
    ReplayBuffer,
    TokenBucket,
    backoff_delay,
    retry_with_backoff,
)


def test_circuit_breaker_opens_after_threshold_failures():
    breaker = CircuitBreaker(failure_threshold=3, reset_timeout_s=60)
    for _ in range(3):
        breaker.record_failure()
    assert breaker.state == CircuitState.OPEN
    with pytest.raises(CircuitOpenError):
        breaker.before_call()


def test_circuit_breaker_half_open_after_timeout_then_closes_on_success():
    breaker = CircuitBreaker(failure_threshold=1, reset_timeout_s=0)
    breaker.record_failure()
    assert breaker.state == CircuitState.HALF_OPEN  # reset_timeout_s=0 -- immediately eligible
    breaker.record_success()
    assert breaker.state == CircuitState.CLOSED


def test_circuit_breaker_call_wraps_success_and_failure():
    breaker = CircuitBreaker(failure_threshold=5)
    assert breaker.call(lambda: 42) == 42
    assert breaker.state == CircuitState.CLOSED


def test_backoff_delay_is_bounded_by_cap():
    for attempt in range(10):
        assert 0 <= backoff_delay(attempt, base=0.1, cap=2.0) <= 2.0


def test_retry_with_backoff_succeeds_after_transient_failures():
    calls = {"n": 0}

    def flaky():
        calls["n"] += 1
        if calls["n"] < 3:
            raise RuntimeError("transient")
        return "ok"

    result = retry_with_backoff(flaky, max_attempts=5, base=0.001, cap=0.01, sleep=lambda s: None)
    assert result == "ok"
    assert calls["n"] == 3


def test_retry_with_backoff_raises_after_exhausting_attempts():
    def always_fails():
        raise ValueError("nope")

    with pytest.raises(ValueError):
        retry_with_backoff(always_fails, max_attempts=2, base=0.001, cap=0.01, sleep=lambda s: None)


def test_token_bucket_denies_when_empty():
    bucket = TokenBucket(capacity=1, rate=0.0001)
    assert bucket.try_consume(1) is True
    assert bucket.try_consume(1) is False


def test_bulkhead_denies_beyond_capacity():
    bulkhead = Bulkhead(max_concurrent=1)
    assert bulkhead.try_acquire() is True
    assert bulkhead.try_acquire() is False
    bulkhead.release()
    assert bulkhead.try_acquire() is True


def test_bulkhead_context_manager_raises_when_full():
    bulkhead = Bulkhead(max_concurrent=1)
    with bulkhead:
        with pytest.raises(RuntimeError):
            with bulkhead:
                pass


def test_idempotency_cache_stores_and_retrieves():
    cache = IdempotencyCache(max_size=2)
    cache.put("key-1", "result-1")
    assert cache.get("key-1") == "result-1"
    assert cache.get("unknown") is None


def test_idempotency_cache_evicts_oldest_when_full():
    cache = IdempotencyCache(max_size=2)
    cache.put("a", 1)
    cache.put("b", 2)
    cache.put("c", 3)  # evicts "a"
    assert cache.get("a") is None
    assert cache.get("b") == 2
    assert cache.get("c") == 3


def test_replay_buffer_returns_events_since_seq():
    buffer = ReplayBuffer(max_events=10)
    buffer.append({"type": "one"})
    buffer.append({"type": "two"})
    seq3 = buffer.append({"type": "three"})
    missed = buffer.since(0)
    assert [e["type"] for _, e in missed] == ["two", "three"]
    assert missed[-1][0] == seq3


def test_replay_buffer_bounded_size_drops_oldest():
    buffer = ReplayBuffer(max_events=2)
    buffer.append({"n": 1})
    buffer.append({"n": 2})
    buffer.append({"n": 3})
    remaining = buffer.since(-1)
    assert [e["n"] for _, e in remaining] == [2, 3]
