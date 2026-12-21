"""Authentication routes for both HTML pages and JSON REST endpoints."""

from __future__ import annotations

from pathlib import Path

from flask import (
    Blueprint,
    current_app,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from app.security import (
    get_csrf_token,
    is_safe_redirect_url,
    login_required,
    require_api_csrf,
    rotate_csrf_token,
    sanitize_text,
    validate_csrf_request,
)
from app.services.auth_service import (
    AuthValidationError,
    InvalidCredentialsError,
    authenticate_user,
    register_new_user,
)
from app.services.prediction_service import get_history
from config import Config, DATASET_PROFILES, get_regional_catalog
from database.database import get_history_analytics_summary, update_user_region

auth_bp = Blueprint("auth", __name__)


def _db_path() -> Path | None:
    """Return explicit SQLite path only when DATABASE_URL is unset; otherwise let PostgreSQL resolve."""
    if str(current_app.config.get("DATABASE_URL") or "").strip():
        return None
    return Path(current_app.config.get("DATABASE_PATH", Config.DATABASE_PATH))


def _establish_user_session(user: dict) -> str:
    """Rotate session contents and CSRF token on login/registration to prevent session fixation."""
    session.clear()
    session["user_id"] = int(user["id"])
    session.permanent = True
    csrf_tok = rotate_csrf_token()
    session.modified = True
    return csrf_tok


@auth_bp.route("/register", methods=["GET", "POST"])
def register_page():
    """Render registration page and handle form submission."""
    if getattr(g, "current_user", None):
        return redirect(url_for("main.predict_page"))

    errors: dict[str, str] = {}
    form_data: dict[str, str] = {}

    if request.method == "POST":
        if not validate_csrf_request():
            flash("Session security token expired. Please submit the form again.", "danger")
            return render_template(
                "register.html",
                errors=errors,
                form_data=form_data,
                regions=get_regional_catalog(),
                dataset_profile=Config.DATASET_PROFILE,
            ), 400

        form_data = {
            "full_name": sanitize_text(request.form.get("full_name"), 100),
            "email": sanitize_text(request.form.get("email"), 254),
            "preferred_region": sanitize_text(request.form.get("preferred_region") or "ames_iowa", 64),
        }
        try:
            user = register_new_user(
                {
                    **form_data,
                    "password": request.form.get("password") or "",
                    "confirm_password": request.form.get("confirm_password") or "",
                },
                db_path=_db_path(),
            )
            _establish_user_session(user)
            flash(f"Welcome to EstateML, {user['full_name']}! Your account is active.", "success")
            return redirect(url_for("main.predict_page"))
        except AuthValidationError as exc:
            errors = exc.errors

    return render_template(
        "register.html",
        errors=errors,
        form_data=form_data,
        regions=get_regional_catalog(),
        dataset_profile=Config.DATASET_PROFILE,
    ), (400 if errors else 200)


@auth_bp.route("/login", methods=["GET", "POST"])
def login_page():
    """Render login page and authenticate credentials."""
    if getattr(g, "current_user", None):
        return redirect(url_for("main.predict_page"))

    error_message: str | None = None
    email_val = ""
    next_url = request.args.get("next") or request.form.get("next") or ""

    if request.method == "POST":
        if not validate_csrf_request():
            flash("Session security token expired. Please try again.", "danger")
            return render_template(
                "login.html",
                error_message="Invalid CSRF token.",
                email=email_val,
                next_url=next_url,
                dataset_profile=Config.DATASET_PROFILE,
            ), 400

        email_val = sanitize_text(request.form.get("email"), 254)
        password_val = request.form.get("password") or ""
        try:
            user = authenticate_user(email=email_val, password=password_val, db_path=_db_path())
            _establish_user_session(user)
            flash(f"Signed in as {user['full_name']}.", "success")
            if is_safe_redirect_url(next_url):
                return redirect(next_url)
            return redirect(url_for("main.predict_page"))
        except InvalidCredentialsError as exc:
            error_message = str(exc)

    return render_template(
        "login.html",
        error_message=error_message,
        email=email_val,
        next_url=next_url,
        dataset_profile=Config.DATASET_PROFILE,
    ), (401 if error_message else 200)


@auth_bp.route("/logout", methods=["POST"])
def logout_action():
    """Sign out current user via POST form."""
    if not validate_csrf_request():
        return redirect(url_for("main.index"))
    session.clear()
    flash("You have signed out safely.", "info")
    return redirect(url_for("main.index"))


@auth_bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile_page():
    """Protected user profile page with private valuation summary and preferred region setting."""
    user = g.current_user
    if request.method == "POST":
        if not validate_csrf_request():
            flash("Security token expired. Please try again.", "danger")
            return redirect(url_for("auth.profile_page"))
        new_region = sanitize_text(request.form.get("preferred_region") or "ames_iowa", 64)
        if new_region in DATASET_PROFILES:
            update_user_region(user["id"], new_region, db_path=_db_path())
            user["preferred_region"] = new_region
            flash("Preferred regional profile updated.", "success")

    summary = get_history_analytics_summary(db_path=_db_path(), user_id=user["id"])
    recent_records = get_history(limit=10, db_path=_db_path(), user_id=user["id"])
    return render_template(
        "profile.html",
        user=user,
        summary=summary,
        recent_records=recent_records,
        regions=get_regional_catalog(),
        dataset_profile=Config.DATASET_PROFILE,
    )


# =========================================================
# JSON Auth API Endpoints (/api/auth/*)
# =========================================================

@auth_bp.route("/api/auth/register", methods=["POST"])
def api_register():
    if not request.is_json:
        return jsonify({"status": "error", "message": "Content-Type must be application/json."}), 400
    payload = request.get_json(silent=True) or {}
    try:
        user = register_new_user(payload, db_path=_db_path())
        csrf_tok = _establish_user_session(user)
        resp = jsonify({"status": "success", "data": user, "csrf_token": csrf_tok})
        resp.headers["X-CSRF-Token"] = csrf_tok
        return resp, 201
    except AuthValidationError as exc:
        return jsonify({"status": "error", "message": "Registration validation failed.", "errors": exc.errors}), 400


@auth_bp.route("/api/auth/login", methods=["POST"])
def api_login():
    if not request.is_json:
        return jsonify({"status": "error", "message": "Content-Type must be application/json."}), 400
    payload = request.get_json(silent=True) or {}
    try:
        user = authenticate_user(
            email=str(payload.get("email") or ""),
            password=str(payload.get("password") or ""),
            db_path=_db_path(),
        )
        csrf_tok = _establish_user_session(user)
        resp = jsonify({"status": "success", "data": user, "csrf_token": csrf_tok})
        resp.headers["X-CSRF-Token"] = csrf_tok
        return resp, 200
    except InvalidCredentialsError as exc:
        return jsonify({"status": "error", "message": str(exc)}), 401


@auth_bp.route("/api/auth/csrf-token", methods=["GET"])
def api_csrf_token():
    """Issue or retrieve the current session-bound CSRF token."""
    tok = get_csrf_token()
    resp = jsonify({"status": "success", "csrf_token": tok})
    resp.headers["X-CSRF-Token"] = tok
    return resp, 200


@auth_bp.route("/api/auth/logout", methods=["POST"])
@require_api_csrf
def api_logout():
    session.clear()
    return jsonify({"status": "success", "message": "Logged out."}), 200


@auth_bp.route("/api/auth/me", methods=["GET"])
def api_current_user():
    user = getattr(g, "current_user", None)
    if not user:
        return jsonify({"status": "success", "authenticated": False, "data": None}), 200
    return jsonify({"status": "success", "authenticated": True, "data": user}), 200
