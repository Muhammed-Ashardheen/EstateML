"""Web page routes for the EstateML UI synchronized with real backend & database state."""

from __future__ import annotations

from pathlib import Path

from flask import Blueprint, current_app, g, render_template

from app.security import get_or_create_guest_token
from app.services.analytics_service import get_analytics_payload
from app.services.prediction_service import get_form_options, get_history, get_model_info
from config import Config, get_regional_catalog

main_bp = Blueprint("main", __name__)


def _db_path() -> Path | None:
    if str(current_app.config.get("DATABASE_URL") or "").strip():
        return None
    return Path(current_app.config.get("DATABASE_PATH", Config.DATABASE_PATH))


@main_bp.route("/", methods=["GET"])
def index():
    """Render the EstateML Home Page."""
    model_info = {}
    analytics = {}
    try:
        model_info = get_model_info(db_path=_db_path())
    except FileNotFoundError:
        pass
    try:
        analytics = get_analytics_payload(db_path=_db_path())
    except FileNotFoundError:
        pass
    return render_template(
        "index.html",
        dataset_profile=Config.DATASET_PROFILE,
        model_info=model_info,
        analytics=analytics,
        regional_catalog=get_regional_catalog(),
    )


@main_bp.route("/predict", methods=["GET"])
def predict_page():
    """Render the Interactive House Price Prediction & Location Intelligence Page."""
    return render_template(
        "predict.html",
        options=get_form_options(),
        dataset_profile=Config.DATASET_PROFILE,
    )


@main_bp.route("/dashboard", methods=["GET"])
def dashboard_page():
    """Render the Analytics & Explainability Dashboard."""
    analytics = {}
    error_message = None
    user = getattr(g, "current_user", None)
    user_id = int(user["id"]) if user else None
    try:
        analytics = get_analytics_payload(db_path=_db_path(), user_id=user_id)
    except FileNotFoundError:
        error_message = "Analytics data is not generated yet. Run model training first."
    return render_template(
        "dashboard.html",
        analytics=analytics,
        error_message=error_message,
        dataset_profile=Config.DATASET_PROFILE,
    )


@main_bp.route("/history", methods=["GET"])
def history_page():
    """Render the User-Isolated Prediction History Page."""
    user = getattr(g, "current_user", None)
    user_id = int(user["id"]) if user else None
    guest_token = None if user_id else get_or_create_guest_token()
    records = get_history(
        limit=100,
        db_path=_db_path(),
        user_id=user_id,
        guest_token=guest_token,
        enforce_isolation=True,
    )
    return render_template(
        "history.html",
        records=records,
        dataset_profile=Config.DATASET_PROFILE,
    )


@main_bp.route("/about", methods=["GET"])
def about_page():
    """Render the About AI, Regional Datasets & ML Architecture Page."""
    model_info = {}
    try:
        model_info = get_model_info(db_path=_db_path())
    except FileNotFoundError:
        pass
    return render_template(
        "about.html",
        model_info=model_info,
        regional_catalog=get_regional_catalog(),
        dataset_profile=Config.DATASET_PROFILE,
    )
