# EstateML Production Deployment Guide

This guide covers deploying **EstateML** in production across Windows servers, Linux VMs, Docker containers, and managed PaaS platforms (Render, Railway, Fly.io) with PostgreSQL / Supabase readiness and HTTPS termination.

---

## 1. Environment Separation

EstateML separates configuration classes in `config.py`:
- `DevelopmentConfig` (`FLASK_ENV=development`): local debugging only.
- `ProductionConfig` (`FLASK_ENV=production`, `FLASK_DEBUG=false`): disables Werkzeug debugger, enables secure HTTP headers, enforces `SESSION_COOKIE_HTTPONLY=True`, `SESSION_COOKIE_SAMESITE="Lax"`, `SESSION_COOKIE_SECURE=True` (behind HTTPS), and sliding-window API rate limiting.
- `TestingConfig`: isolated temporary SQLite database, deterministic offline geocoding gazetteer.

### Required Production Environment Variables (`.env`)
```ini
FLASK_ENV=production
FLASK_DEBUG=false
SECRET_KEY=<generate-with: python -c "import secrets; print(secrets.token_hex(32))">
SESSION_COOKIE_SECURE=true
RATE_LIMIT_ENABLED=true
RATE_LIMIT_PER_MINUTE=120
RATE_LIMIT_BACKEND=redis
REDIS_URL=redis://:<password>@<redis-host>:6379/0
CORS_ALLOWED_ORIGINS=https://your-domain.example
NOMINATIM_USER_AGENT=EstateML-Production/2.0 (admin@your-domain.example)
```

---

## 2. Database Setup, Migrations & Backups

### Local / Single-Node Production (SQLite WAL)
- Development and testing may initialize SQLite and run idempotent migrations locally.
- Production startup does **not** apply migrations. It performs a read-only schema-readiness check and fails safely if pending migrations exist.
- Apply migrations explicitly before production startup:
  ```powershell
  .\.venv\Scripts\python.exe -m database.manage_migrations --check
  .\.venv\Scripts\python.exe -m database.manage_migrations --apply
  ```
- Run an online consistent backup anytime:
  ```powershell
  .\.venv\Scripts\python.exe -c "from database.database import backup_database; print(backup_database())"
  ```

### Multi-User Cloud Production (PostgreSQL / Supabase)
1. Provision a PostgreSQL 15+ or Supabase PostgreSQL database.
2. Execute `database/postgres_schema.sql` in your Postgres / Supabase SQL editor.
3. Export existing SQLite records to portable JSON before switching:
   ```powershell
   .\.venv\Scripts\python.exe -c "import json; from database.database import export_sqlite_to_json; open('sqlite_export.json','w').write(json.dumps(export_sqlite_to_json(), indent=2))"
   ```
4. Set `DATABASE_URL=postgresql://USER:PASSWORD@HOST:5432/DBNAME` in your server environment variables (never in frontend JS or Git).

### Shared Rate Limiter

Production deployments with multiple workers must use Redis:

```ini
RATE_LIMIT_BACKEND=redis
REDIS_URL=rediss://:<password>@<redis-host>:6380/0
RATE_LIMIT_ENABLED=true
```

Redis failures fail closed for API requests: EstateML does not silently fall back to process-local counters.
Development and testing may use `RATE_LIMIT_BACKEND=memory`.

#### Redis staging verification prerequisites

Use only a dedicated, disposable staging Redis service. Never use the production Redis service or production database for these checks.

Required staging environment variables:

```ini
FLASK_ENV=production
SECRET_KEY=<approved-staging-secret>
DATABASE_URL=<approved-estateml_test-or-staging-database-url>
RATE_LIMIT_ENABLED=true
RATE_LIMIT_PER_MINUTE=<staging-test-limit>
RATE_LIMIT_BACKEND=redis
REDIS_URL=rediss://:<password>@<staging-redis-host>:<tls-port>/<db>
ESTATEML_REDIS_TEST_URL=rediss://:<password>@<staging-redis-host>:<tls-port>/15
CORS_ALLOWED_ORIGINS=<approved-staging-origin>
```

`REDIS_URL` is the application runtime setting. `ESTATEML_REDIS_TEST_URL` is an opt-in test-only setting and must point only to disposable Redis DB `14` or `15`. The application never reads production credentials from source or frontend code.

Before staging verification:

1. Confirm the staging Redis endpoint uses authentication and TLS (`rediss://`).
2. Confirm the staging Redis user or ACL has read, write, Lua/EVAL, key scan, delete, and key-expiry permissions required by the limiter.
3. Confirm no health checks or unrelated applications share the selected disposable Redis DB.
4. Confirm the staging database is isolated and is not the production database.

Run the opt-in Redis tests after export is performed in the current shell:

```powershell
$env:ESTATEML_REDIS_TEST_URL = "rediss://:<password>@<staging-redis-host>:<tls-port>/15"
.\.venv\Scripts\python.exe -m pytest tests/test_redis_integration.py -q
Remove-Item Env:ESTATEML_REDIS_TEST_URL
```

Shared-state verification across two application workers is performed by starting two separate WSGI processes against the same staging Redis DB, then sending repeated API requests to the same bucket/key until the shared limit is exceeded. Stop both workers after the test and delete only rate-limit keys for the test DB or reset the disposable DB through approved infrastructure controls. Do not run this against production.

Verify timeout and failure behavior in stages:

1. Establish a known allowed request and confirm it succeeds with the live staging Redis.
2. Stop or isolate the disposable Redis endpoint, send an API request, and confirm HTTP `429`/fail-closed behavior rather than a process-local fallback.
3. Restore Redis connectivity and confirm requests resume using the shared Redis state.
4. Exercise the existing unreachable-endpoint test:
   ```powershell
   .\.venv\Scripts\python.exe -m pytest tests/test_redis_integration.py::test_timeout_and_fail_closed_with_unreachable_redis -q
   ```

The current implementation does not expose an EstateML-specific Redis connection timeout environment variable. Staging infrastructure must therefore measure actual timeout/recovery behavior and document Redis-py's effective connection timeout. Do not interpret an unreachable test as live TLS, authentication, or multi-worker verification.

---

## 3. Running a Production WSGI Server

Never use `flask run` with `debug=True` in production. Use `wsgi:app`:

### Linux / macOS (Gunicorn)
```bash
pip install -r requirements-prod.txt
gunicorn --bind 0.0.0.0:8000 --workers 2 --threads 4 --timeout 60 wsgi:app
```

### Windows Server (Waitress)
```powershell
.\.venv\Scripts\pip.exe install waitress
.\.venv\Scripts\waitress-serve.exe --host=0.0.0.0 --port=8000 wsgi:app
```

### Docker Container
```bash
docker build -t estateml:2.0 .
docker run -d -p 8000:8000 --env-file .env --name estateml estateml:2.0
```

---

## 4. HTTPS & Reverse Proxy (Nginx + Let's Encrypt)

Terminate TLS at Nginx or Cloudflare and forward `X-Forwarded-Proto` / `X-Forwarded-For`:

```nginx
server {
    listen 443 ssl http2;
    server_name your-domain.example;

    ssl_certificate     /etc/letsencrypt/live/your-domain.example/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/your-domain.example/privkey.pem;

    location /static/ {
        alias /app/app/static/;
        expires 7d;
    }

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```
*(Note: Browser GPS `navigator.geolocation` requires either `https://` or `http://localhost` / `http://127.0.0.1`.)*

---

## 5. Health Monitoring

Configure load balancers, Docker `HEALTHCHECK`, or uptime monitors to poll:
- `GET /api/health` → returns HTTP `200` when ML artifacts and database are operational, or HTTP `503` if degraded:
  ```json
  {
    "status": "healthy",
    "model_loaded": true,
    "model_version": "v2.0.0",
    "database_ready": true,
    "database_engine": "sqlite",
    "dataset_region": "Ames, Iowa, USA",
    "active_regions": ["ames_iowa"]
  }
  ```
