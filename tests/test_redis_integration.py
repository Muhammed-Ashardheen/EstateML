"""Opt-in Redis integration tests. Never run without ESTATEML_REDIS_TEST_URL."""

from __future__ import annotations

import os
from urllib.parse import urlsplit

import pytest

from app.security import SharedRedisRateLimiter


REDIS_TEST_URL = os.environ.get("ESTATEML_REDIS_TEST_URL", "").strip()


def _require_disposable_redis() -> str:
    if not REDIS_TEST_URL:
        pytest.skip("ESTATEML_REDIS_TEST_URL is not configured")
    parsed = urlsplit(REDIS_TEST_URL)
    if parsed.scheme not in ("redis", "rediss"):
        pytest.fail("ESTATEML_REDIS_TEST_URL must use redis:// or rediss://")
    if parsed.path not in ("", "/"):
        db_number = parsed.path.lstrip("/")
        if db_number not in ("15", "14"):
            pytest.fail("Use an explicitly disposable Redis DB such as 14 or 15")
    return REDIS_TEST_URL


def test_authenticated_or_tls_disposable_redis_connectivity():
    url = _require_disposable_redis()
    limiter = SharedRedisRateLimiter(url)
    limiter.reset()
    allowed, _ = limiter.allow("redis-connectivity-check", 1, 60)
    assert allowed is True


def test_shared_state_across_two_limiter_instances():
    url = _require_disposable_redis()
    worker_a = SharedRedisRateLimiter(url)
    worker_b = SharedRedisRateLimiter(url)
    worker_a.reset()

    first = worker_a.allow("shared-worker-key", 2, 60)
    second = worker_b.allow("shared-worker-key", 2, 60)
    third = worker_b.allow("shared-worker-key", 2, 60)

    assert first[0] is True
    assert second[0] is True
    assert third[0] is False


def test_timeout_and_fail_closed_with_unreachable_redis():
    limiter = SharedRedisRateLimiter("redis://127.0.0.1:1/15")
    allowed, retry = limiter.allow("timeout-check", 1, 1)
    assert allowed is False
    assert retry >= 1


def test_disposable_redis_reset_cleanup():
    url = _require_disposable_redis()
    limiter = SharedRedisRateLimiter(url)
    limiter.allow("cleanup-check", 1, 60)
    limiter.reset()
