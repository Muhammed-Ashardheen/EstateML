# EstateML Redis Staging Verification Preparation Report

## Overall status: BLOCKED

The Redis implementation and staging procedure are ready for verification, but live Redis TLS/authentication and multi-worker behavior were not executed. This report makes no claim of live Redis verification.

No Redis service was installed, provisioned, configured, or contacted. No application behavior, UI, database, migration, model, dataset, or `.env` content was modified. Only `DEPLOYMENT.md` was updated for the staging procedure.

## 1. Implementation findings

### Shared Redis limiter

The implementation is in `app/security.py`:

- `SharedRedisRateLimiter` uses `redis.Redis.from_url(redis_url, decode_responses=True)`.
- It uses Redis sorted-set Lua scripting for one atomic sliding-window operation.
- Keys use the prefix `estateml:ratelimit:<application-key>`.
- A Redis limit denial is calculated from the oldest entry in the sorted set.
- Redis exceptions return `allowed=False` and a retry interval, so the limiter fails closed.
- `reset()` clears only matching `estateml:ratelimit:*` keys.
- It does not silently fall back to `SlidingWindowRateLimiter` after Redis initialization or runtime failure.

### Startup behavior

`app/__init__.py` requires:

- `RATE_LIMIT_BACKEND=redis`
- `REDIS_URL` to be non-empty

Production startup raises `RuntimeError` if Redis is not selected. This is a fail-fast configuration guard and prevents production from silently using process-local memory counters.

Development and testing may use `RATE_LIMIT_BACKEND=memory`; production must use Redis.

## 2. Required environment variables

| Variable | Required scope | Purpose |
|---|---|---|
| `FLASK_ENV=production` | Staging production-config test | Selects `ProductionConfig` and startup guards |
| `SECRET_KEY` | Staging production-config test | Must be a real staging-only cryptographic value |
| `RATE_LIMIT_ENABLED=true` | Staging application | Enables API enforcement |
| `RATE_LIMIT_PER_MINUTE` | Staging application | Sets the API bucket limit |
| `RATE_LIMIT_BACKEND=redis` | Staging application | Selects shared Redis limiting |
| `REDIS_URL` | Staging application | Authenticated TLS Redis endpoint |
| `ESTATEML_REDIS_TEST_URL` | Redis pytest harness only | Opt-in disposable Redis test endpoint |
| `CORS_ALLOWED_ORIGINS` | Staging application | Explicit approved staging origin |
| `DATABASE_URL` | Staging application | Must target an isolated staging/test PostgreSQL or SQLite database, never production |

The authenticated TLS URL format is:

```text
rediss://:<password>@<staging-redis-host>:<tls-port>/<db>
```

Do not place a real password in source, shell history, test reports, or `.env` committed to Git. Use a secret manager or temporary shell/session environment.

For the existing test harness, the Redis DB must be `14` or `15`. The report should use `<staging-redis-host>` placeholders rather than credentials or endpoint details.

## 3. Shared state across two workers

The existing `tests/test_redis_integration.py` verifies shared state with two separate `SharedRedisRateLimiter` instances against the same Redis URL. This is implemented state verification, not independent WSGI-worker runtime verification.

For staging runtime verification:

1. Start two separate application processes using two WSGI workers or two gunicorn workers.
2. Configure both processes with the same `REDIS_URL`, `ESTATEML_REDIS_TEST_URL`, staging secret, database target, and rate-limit limit.
3. Send repeated requests to the same authenticated or guest API bucket from the two processes.
4. Confirm that counters are combined and the shared limit is exceeded across worker boundaries.
5. Confirm that one worker cannot reset or bypass state held by the other worker.
6. Stop both processes and clean only test Redis keys or reset only the disposable DB.

Example Linux/Gunicorn command shape, with secrets supplied externally:

```bash
gunicorn --bind 127.0.0.1:8000 --workers 2 --threads 2 --timeout 60 wsgi:app
```

Do not run this command against production Redis or production data.

## 4. Safe timeout, failure, recovery, and fail-closed tests

### Existing test

Run the opt-in Redis harness against a disposable service:

```powershell
$env:ESTATEML_REDIS_TEST_URL = "rediss://:<password>@<staging-redis-host>:<tls-port>/15"
.\.venv\Scripts\python.exe -m pytest tests/test_redis_integration.py -q
Remove-Item Env:ESTATEML_REDIS_TEST_URL
```

### Existing unreachable test

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_redis_integration.py::test_timeout_and_fail_closed_with_unreachable_redis -q
```

This test uses `redis://127.0.0.1:1/15` and confirms that `allow()` returns denied and a retry interval.

### Live staging sequence

1. Confirm the staging Redis endpoint succeeds with authentication and TLS.
2. Confirm one allowed API request and the shared Redis limit can be exercised.
3. Temporarily block or stop only the disposable staging Redis endpoint.
4. Confirm API requests are denied, not routed to process-local memory counters.
5. Confirm no application restart is used to mask the Redis failure.
6. Restore Redis connectivity and confirm recovery.
7. Confirm counters and expiry return to normal behavior.
8. Reset or discard only the disposable Redis DB after verification.

### Timeout limitation

The current source does not define an EstateML-specific `REDIS_SOCKET_TIMEOUT`, `REDIS_CONNECT_TIMEOUT`, or equivalent environment variable. `redis.Redis.from_url()` is called without explicit timeout options in `SharedRedisRateLimiter`. Live timeout duration must therefore be observed in staging rather than assumed from application configuration.

## 5. Staging infrastructure requirements

An approved staging provider or environment must supply:

- A disposable Redis service with authentication and TLS.
- A dedicated Redis DB `14` or `15`, not shared with production.
- Permission to isolate or stop the disposable endpoint temporarily.
- Permission to run two application workers.
- A staging database that cannot resolve to production.
- An approved staging secret and staging origin.
- A process/secret mechanism that does not expose credentials in logs or reports.

No Docker, Redis server, cloud resource, or external infrastructure was provisioned for this task.

## 6. Results executed

| Check | Result | Evidence |
|---|---|---|
| Redis implementation inspection | PASS | `SharedRedisRateLimiter` uses Redis shared keys and fail-closes on exceptions. |
| Production Redis startup guard inspection | PASS | Production startup requires `RATE_LIMIT_BACKEND=redis` and `REDIS_URL`. |
| Deployment Redis configuration review | PASS | `DEPLOYMENT.md` documents authenticated `rediss://` Redis and Redis production deployment. |
| Redis opt-in harness, no live service | PASS | `1 passed, 3 skipped` when `ESTATEML_REDIS_TEST_URL` was absent. |
| Redis unreachable fail-closed unit behavior | PASS | Included in the harness pass and the focused security suite. |
| Redis production/security unit suite | PASS | `12 passed, 7 deselected`. |
| Live Redis authentication/TLS | BLOCKED | No approved staging Redis service or test URL was configured. |
| Live shared state across workers | BLOCKED | No disposable Redis service or independent WSGI workers were available. |
| Live timeout/recovery | BLOCKED | Only an unreachable-endpoint unit case was executed. |

## 7. Documentation change

Back up location:

- `backups\redis_staging_20261221_184312\DEPLOYMENT.md.pre_change`

Changed file:

- `DEPLOYMENT.md`

The update adds required staging variables, authenticated TLS URL format, DB `14`/`15` restrictions, two-worker verification steps, timeout/failure/recovery sequence, cleanup precautions, and the explicit missing timeout configuration.

No `.env`, application source, UI, database, migration, ML artifact, or dataset file was changed.

## 8. Limitations

- No live Redis service was available or configured.
- Live TLS certificate and authentication behavior is not verified.
- Redis Lua/EVAL support and ACL permissions are not live-verified.
- Redis expiry behavior under real load is not live-verified.
- Independent application-worker state is not live-verified.
- Redis connection timeout and recovery values are not explicitly configurable or live-measured.
- No public deployment claim is supported by this report.

## 9. Remaining production staging actions

1. Approve a disposable staging Redis endpoint.
2. Supply an authenticated TLS URL through environment or secret manager.
3. Confirm database `14` or `15` is disposable and isolated.
4. Run `tests/test_redis_integration.py`.
5. Run two independent staging workers against the same Redis URL.
6. Verify fail-closed behavior and recovery after controlled Redis isolation.
7. Record measured TLS, authentication, timeout, and shared-counter evidence.
8. Repeat the PostgreSQL staging database checks if the staging database is PostgreSQL.

## Final Redis staging verdict: BLOCKED

The project is prepared for Redis staging verification, and safe unit behavior passes. Live Redis readiness remains blocked until an approved disposable authenticated TLS Redis service and multi-worker staging environment are available.
