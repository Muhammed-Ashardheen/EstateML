"""Flask application factory with secret validation, ProxyFix, CSP/HSTS headers, and rate limiting."""

from __future__ import annotations

import logging
from urllib.parse import urlsplit

import psycopg
import app.security as security_module
from flask import Flask, g, jsonify, make_response, render_template, request
from werkzeug.middleware.proxy_fix import ProxyFix

from app.routes.analytics_routes import analytics_bp
from app.routes.auth_routes import auth_bp
from app.routes.location_routes import location_bp
from app.routes.main_routes import main_bp
from app.routes.prediction_routes import prediction_bp
from app.routes.property_routes import property_bp
from app.security import (
    create_rate_limiter,
    get_client_ip,
    get_csrf_token,
    load_logged_in_user,
)
from config import Config, LOCAL_DEV_FALLBACK_SECRET, validate_production_secret_key
from database.database import init_db, verify_schema_ready
from database.connection import normalize_postgres_url

CONTENT_SECURITY_POLICY = (
    "default-src 'self'; "
    "script-src 'self' https://cdn.jsdelivr.net https://unpkg.com; "
    "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://unpkg.com https://fonts.googleapis.com; "
    "img-src 'self' data: https://*.tile.openstreetmap.org https://unpkg.com; "
    "font-src 'self' https://fonts.gstatic.com https://cdn.jsdelivr.net; "
    "connect-src 'self'; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "form-action 'self'; "
    "frame-ancestors 'self'"
)


def _configure_logging(app: Flask) -> None:
    if not app.logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(
            logging.Formatter("[%(asctime)s] %(levelname)s in %(module)s: %(message)s")
        )
        app.logger.addHandler(handler)
    app.logger.setLevel(logging.DEBUG if app.config.get("DEBUG") else logging.INFO)


def create_app(config_class: type[Config] = Config, overrides: dict | None = None) -> Flask:
    """Create and configure the EstateML Flask application instance."""
    app = Flask(
        __name__,
        template_folder="templates",
        static_folder="static",
    )
    app.config.from_object(config_class)
    if overrides:
        if "DATABASE_PATH" in overrides and "DATABASE_URL" not in overrides:
            app.config["DATABASE_URL"] = ""
        app.config.update(overrides)

    active_env = str(app.config.get("ENV", "")).strip().lower()
    configured_database_url = str(app.config.get("DATABASE_URL") or "").strip()
    if active_env in ("development", "testing") and configured_database_url:
        parsed_target = urlsplit(normalize_postgres_url(configured_database_url))
        database_name = parsed_target.path.lstrip("/")
        if database_name != "estateml_test":
            raise RuntimeError(
                "Development/testing startup blocked: PostgreSQL database target must be estateml_test."
            )

    _configure_logging(app)

    # Enforce strict SECRET_KEY validation in production; preserve safe dev fallback locally
    is_production = str(app.config.get("ENV", "")).lower() == "production" and not app.config.get("TESTING")
    if is_production:
        validate_production_secret_key(app.config.get("SECRET_KEY"))
    elif not app.config.get("SECRET_KEY"):
        app.config["SECRET_KEY"] = LOCAL_DEV_FALLBACK_SECRET
        if not app.config.get("TESTING"):
            app.logger.warning(
                "Using local development fallback SECRET_KEY. Set SECRET_KEY in .env before production deployment."
            )

    if (
        str(app.config.get("ENV", "")).lower() == "production"
        and str(app.config.get("RATE_LIMIT_BACKEND", "memory")).lower() not in ("redis",)
    ):
        raise RuntimeError(
            "Production startup blocked: shared Redis rate limiting is required. "
            "Set RATE_LIMIT_BACKEND=redis and REDIS_URL."
        )
    global rate_limiter
    rate_limiter = create_rate_limiter(app.config)
    security_module.rate_limiter = rate_limiter

    # Opt-in Werkzeug ProxyFix: trust forwarded headers ONLY from configured reverse proxy hops
    if app.config.get("TRUST_PROXY_HEADERS") and int(app.config.get("TRUSTED_PROXY_COUNT", 0)) > 0:
        hops = int(app.config["TRUSTED_PROXY_COUNT"])
        app.wsgi_app = ProxyFix(  # type: ignore[method-assign]
            app.wsgi_app,
            x_for=hops,
            x_proto=hops,
            x_host=hops,
            x_port=0,
            x_prefix=0,
        )

    with app.app_context():
        if app.config.get("TESTING"):
            try:
                init_db()
            except psycopg.OperationalError as exc:
                app.logger.warning("Database initialization deferred until test service is reachable: %s", exc)
        elif str(app.config.get("ENV", "")).lower() == "development":
            try:
                init_db()
            except psycopg.OperationalError as exc:
                app.logger.warning("Database initialization deferred until service is reachable: %s", exc)
        else:
            try:
                pending = verify_schema_ready()
            except psycopg.OperationalError as exc:
                raise RuntimeError("Production startup blocked: database is unreachable.") from exc
            if pending:
                raise RuntimeError(
                    "Production startup blocked: pending database migrations: "
                    + ", ".join(str(v) for v in pending)
                    + ". Run the explicit migration command before startup."
                )

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(prediction_bp)
    app.register_blueprint(analytics_bp)
    app.register_blueprint(location_bp)
    app.register_blueprint(property_bp)

    @app.context_processor
    def inject_template_globals():
        return {
            "current_user": getattr(g, "current_user", None),
            "csrf_token": get_csrf_token,
        }

    @app.before_request
    def before_request_pipeline():
        load_logged_in_user()

        # Handle CORS preflight cleanly for /api/*
        if request.method == "OPTIONS" and request.path.startswith("/api/"):
            return make_response("", 204)

        # Sliding-window API rate limiting using non-spoofable client IP
        if app.config.get("RATE_LIMIT_ENABLED", True) and request.path.startswith("/api/"):
            client_ip = get_client_ip()
            is_auth_route = request.path.startswith("/api/auth/")
            bucket = "auth" if is_auth_route else "api"
            limit = max(5, int(app.config.get("RATE_LIMIT_PER_MINUTE", 120)) // (4 if is_auth_route else 1))
            allowed, retry_after = rate_limiter.allow(f"{bucket}:{client_ip}", max_requests=limit, window_seconds=60.0)
            if not allowed:
                resp = jsonify(
                    {
                        "status": "error",
                        "message": "Rate limit exceeded. Please wait before sending more requests.",
                        "retry_after_seconds": retry_after,
                    }
                )
                resp.status_code = 429
                resp.headers["Retry-After"] = str(retry_after)
                return resp

    @app.after_request
    def apply_security_and_cors_headers(response):
        response.headers.setdefault("Content-Security-Policy", CONTENT_SECURITY_POLICY)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "geolocation=(self)")

        # Emit HSTS only for HTTPS requests or HTTPS-configured production
        is_https_prod = (
            str(app.config.get("ENV", "")).lower() == "production"
            and bool(app.config.get("SESSION_COOKIE_SECURE"))
        )
        if request.is_secure or is_https_prod:
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )

        if request.path.startswith("/api/"):
            origin = request.headers.get("Origin")
            allowed_origins = app.config.get("CORS_ALLOWED_ORIGINS", [])
            if origin and origin in allowed_origins:
                response.headers["Access-Control-Allow-Origin"] = origin
                response.headers["Access-Control-Allow-Credentials"] = "true"
                response.headers["Access-Control-Allow-Headers"] = "Content-Type, X-CSRF-Token"
                response.headers["Access-Control-Allow-Methods"] = "GET, POST, DELETE, OPTIONS"
                response.headers["Vary"] = "Origin"
        return response

    @app.errorhandler(404)
    def handle_not_found(error):
        if request.path.startswith("/api/"):
            return jsonify({"status": "error", "message": "Requested API endpoint not found."}), 404
        return render_template("404.html", dataset_profile=Config.DATASET_PROFILE), 404

    @app.errorhandler(405)
    def handle_method_not_allowed(error):
        if request.path.startswith("/api/"):
            return jsonify({"status": "error", "message": "HTTP method not allowed."}), 405
        return render_template("404.html", dataset_profile=Config.DATASET_PROFILE), 405

    @app.errorhandler(500)
    def handle_server_error(error):
        app.logger.exception("Unhandled application exception")
        if request.path.startswith("/api/"):
            return jsonify({"status": "error", "message": "Internal server error."}), 500
        return render_template("500.html", dataset_profile=Config.DATASET_PROFILE), 500

    return app
