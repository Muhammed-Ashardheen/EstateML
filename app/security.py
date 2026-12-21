"""Security utilities: CSRF protection, client IP resolution, rate limiting, and auth decorators."""

from __future__ import annotations

import hmac
import re
import secrets
import threading
import time
from collections import defaultdict, deque
from functools import wraps
from typing import Any, Callable
from urllib.parse import urlparse

import psycopg
from flask import current_app, g, jsonify, redirect, request, session, url_for

from database.database import get_user_by_id

CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def sanitize_text(value: Any, max_length: int = 255) -> str:
    """Strip control characters and clamp length on untrusted text inputs."""
    if value is None:
        return ""
    cleaned = CONTROL_CHARS_RE.sub("", str(value)).strip()
    return cleaned[:max_length]


def is_safe_redirect_url(target: str | None) -> bool:
    """Prevent open-redirect vulnerabilities by allowing only local relative paths."""
    if not target:
        return False
    parsed = urlparse(target)
    return not parsed.scheme and not parsed.netloc and target.startswith("/") and not target.startswith("//")


def get_client_ip() -> str:
    """Return trusted client IP address.

    Never reads raw X-Forwarded-For headers directly; forwarded headers are only
    applied when Werkzeug ProxyFix has been explicitly enabled via TRUST_PROXY_HEADERS.
    """
    return (request.remote_addr or "127.0.0.1").strip()


def get_csrf_token() -> str:
    """Return or initialize a cryptographic CSRF token stored in the user session."""
    token = session.get("_csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["_csrf_token"] = token
    return token


def rotate_csrf_token() -> str:
    """Generate and store a fresh cryptographic CSRF token (used after auth rotation)."""
    token = secrets.token_urlsafe(32)
    session["_csrf_token"] = token
    return token


def validate_csrf_request() -> bool:
    """Verify CSRF token from HTML form body or X-CSRF-Token header."""
    expected = session.get("_csrf_token")
    if not expected:
        return False
    provided = (request.form.get("csrf_token") or request.headers.get("X-CSRF-Token") or "").strip()
    if not provided:
        return False
    return hmac.compare_digest(str(expected), provided)


def _is_trusted_request_origin() -> bool:
    """Check Origin header (if present) against same-origin host and CORS_ALLOWED_ORIGINS."""
    origin = (request.headers.get("Origin") or "").strip()
    if not origin:
        return True
    same_origin = f"{request.scheme}://{request.host}"
    allowed = set(current_app.config.get("CORS_ALLOWED_ORIGINS", [])) | {same_origin}
    return origin in allowed


def _is_browser_initiated_request() -> bool:
    """Detect browser-initiated state-changing requests via Fetch Metadata, Origin, or Referer."""
    return bool(
        request.headers.get("Origin")
        or request.headers.get("Referer")
        or request.headers.get("Sec-Fetch-Site")
        or request.headers.get("Sec-Fetch-Mode")
    )


def require_api_csrf(view: Callable) -> Callable:
    """Enforce X-CSRF-Token validation on state-changing JSON API routes.

    Security policy:
    1. Rejects untrusted cross-origin Origin headers on all requests (403).
    2. Strictly requires a valid X-CSRF-Token for ALL authenticated sessions
       (g.current_user / session['user_id']), with zero header-omission bypasses.
    3. Rejects any invalid/tampered X-CSRF-Token on guest requests (403), and requires
       X-CSRF-Token on browser-initiated guest requests that already hold a session CSRF token.
    4. Preserves direct unauthenticated guest API calls when no invalid token is supplied.
    """

    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_app.config.get("CSRF_ENABLED", True):
            return view(*args, **kwargs)

        if not _is_trusted_request_origin():
            return jsonify(
                {
                    "status": "error",
                    "code": "CSRF_ORIGIN_MISMATCH",
                    "message": "Cross-origin request rejected by CSRF policy.",
                }
            ), 403

        provided = (request.headers.get("X-CSRF-Token") or "").strip()
        expected = session.get("_csrf_token")
        is_authenticated = getattr(g, "current_user", None) is not None or session.get("user_id") is not None

        if is_authenticated:
            if not expected or not provided or not hmac.compare_digest(str(expected), provided):
                return jsonify(
                    {
                        "status": "error",
                        "code": "CSRF_INVALID",
                        "message": "Missing or invalid X-CSRF-Token header for authenticated request.",
                    }
                ), 403
            return view(*args, **kwargs)

        # Unauthenticated / guest session checks
        if provided:
            if not expected or not hmac.compare_digest(str(expected), provided):
                return jsonify(
                    {
                        "status": "error",
                        "code": "CSRF_INVALID",
                        "message": "Invalid X-CSRF-Token header.",
                    }
                ), 403
        elif expected and _is_browser_initiated_request():
            return jsonify(
                {
                    "status": "error",
                    "code": "CSRF_INVALID",
                    "message": "Missing X-CSRF-Token header for browser session request.",
                }
            ), 403

        return view(*args, **kwargs)

    return wrapped


def get_or_create_guest_token() -> str:
    """Assign an anonymous session identifier so guest history stays isolated per browser session."""
    tok = session.get("_guest_token")
    if not tok:
        tok = secrets.token_hex(16)
        session["_guest_token"] = tok
    return tok


def load_logged_in_user() -> None:
    """Populate flask.g.current_user before each request using the active database backend."""
    user_id = session.get("user_id")
    if user_id is None:
        g.current_user = None
        return
    try:
        user = get_user_by_id(int(user_id))
    except psycopg.OperationalError:
        g.current_user = None
        return
    if not user or not user.get("is_active"):
        session.pop("user_id", None)
        g.current_user = None
    else:
        g.current_user = user


def login_required(view: Callable) -> Callable:
    """Protect HTML or JSON routes that require an authenticated user."""

    @wraps(view)
    def wrapped(*args, **kwargs):
        if getattr(g, "current_user", None) is None:
            if request.path.startswith("/api/"):
                return jsonify(
                    {"status": "error", "message": "Authentication required."}
                ), 401
            return redirect(url_for("auth.login_page", next=request.path))
        return view(*args, **kwargs)

    return wrapped


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter keyed by trusted client IP and bucket.

    Architectural limitation: counters reside in process memory. Under multi-worker WSGI
    deployments (e.g. Gunicorn --workers N), each worker maintains its own window (~N * limit
    effective aggregate ceiling) unless replaced with a shared store such as Redis.
    """

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str, max_requests: int, window_seconds: float = 60.0) -> tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            q = self._hits[key]
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= max_requests:
                retry_after = max(1, int(window_seconds - (now - q[0])))
                return False, retry_after
            q.append(now)
            return True, 0

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


class SharedRedisRateLimiter:
    """Redis-backed sliding-window limiter. Redis failures fail closed and never use memory fallback."""

    def __init__(self, redis_url: str) -> None:
        if not redis_url:
            raise RuntimeError("RATE_LIMIT_BACKEND=redis requires REDIS_URL.")
        try:
            import redis
        except ImportError as exc:
            raise RuntimeError("Redis rate limiting requires the 'redis' package.") from exc
        self._client = redis.Redis.from_url(redis_url, decode_responses=True)

    def allow(self, key: str, max_requests: int, window_seconds: float = 60.0) -> tuple[bool, int]:
        now_ms = int(time.time() * 1000)
        window_ms = int(window_seconds * 1000)
        redis_key = f"estateml:ratelimit:{key}"
        lua = """
        local count = redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', ARGV[1])
        count = redis.call('ZCARD', KEYS[1])
        if count >= tonumber(ARGV[3]) then
            local oldest = redis.call('ZRANGE', KEYS[1], 0, 0, 'WITHSCORES')
            if oldest and oldest[2] then
                return {0, oldest[2]}
            end
            return {0, ARGV[2]}
        end
        redis.call('ZADD', KEYS[1], ARGV[2], ARGV[4])
        redis.call('PEXPIRE', KEYS[1], ARGV[5])
        return {1, 0}
        """
        try:
            allowed, oldest_or_zero = self._client.eval(
                lua,
                1,
                redis_key,
                now_ms - window_ms,
                now_ms,
                max_requests,
                f"{now_ms}:{secrets.token_hex(8)}",
                window_ms,
            )
            if int(allowed) == 1:
                return True, 0
            if isinstance(oldest_or_zero, (int, float, str)):
                try:
                    oldest_ms = int(float(oldest_or_zero))
                except (TypeError, ValueError):
                    oldest_ms = now_ms
                retry = max(1, int((oldest_ms + window_ms - now_ms) / 1000))
                return False, retry
            return False, int(window_seconds)
        except Exception:
            return False, int(window_seconds)

    def reset(self) -> None:
        try:
            for key in self._client.scan_iter(match="estateml:ratelimit:*"):
                self._client.delete(key)
        except Exception:
            return


def create_rate_limiter(app_config: dict[str, Any]) -> SlidingWindowRateLimiter | SharedRedisRateLimiter:
    backend = str(app_config.get("RATE_LIMIT_BACKEND", "memory")).strip().lower()
    if backend in ("", "memory", "local"):
        return SlidingWindowRateLimiter()
    if backend == "redis":
        return SharedRedisRateLimiter(str(app_config.get("REDIS_URL") or ""))
    raise RuntimeError("RATE_LIMIT_BACKEND must be 'memory' or 'redis'.")


rate_limiter = SlidingWindowRateLimiter()
