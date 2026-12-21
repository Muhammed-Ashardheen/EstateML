"""REST API endpoints for health checks, model info, predictions, feedback, and user-isolated history."""

from __future__ import annotations

from pathlib import Path

from flask import Blueprint, current_app, g, jsonify, request

from app.security import get_or_create_guest_token, require_api_csrf, sanitize_text
from app.services.prediction_service import (
    check_model_ready,
    create_prediction,
    get_history,
    get_model_info,
    remove_history_item,
)
from config import Config, get_regional_catalog
from database.database import RecordForbiddenError, check_database_health, save_feedback
from src.predict import InputValidationError, RegionalModelUnavailableError

prediction_bp = Blueprint("prediction_api", __name__, url_prefix="/api")


def _request_identity() -> tuple[int | None, str | None]:
    user = getattr(g, "current_user", None)
    if user:
        return int(user["id"]), None
    return None, get_or_create_guest_token()


@prediction_bp.route("/health", methods=["GET"])
def health_check():
    """Health check endpoint reporting service, model, regional catalog, and live database readiness."""
    db_ready, db_engine = check_database_health()

    model_ready = check_model_ready()
    status_code = 200 if (db_ready and model_ready) else 503
    regions = get_regional_catalog(
        models_dir=Path(current_app.config.get("MODELS_DIR", Config.MODELS_DIR))
    )
    return jsonify(
        {
            "status": "healthy" if status_code == 200 else "degraded",
            "model_loaded": model_ready,
            "model_version": Config.MODEL_VERSION,
            "database_ready": db_ready,
            "database_engine": db_engine,
            "dataset_region": Config.DATASET_PROFILE["region"],
            "dataset_id": Config.DATASET_PROFILE["id"],
            "active_regions": [r["id"] for r in regions if r["model_available"]],
        }
    ), status_code


@prediction_bp.route("/model-info", methods=["GET"])
def model_info():
    """Return active model performance metrics, comparison, version registry, and regional status."""
    try:
        info = get_model_info()
        return jsonify({"status": "success", "data": info}), 200
    except FileNotFoundError:
        return jsonify(
            {"status": "error", "message": "Model metadata unavailable. Train the model first."}
        ), 503


@prediction_bp.route("/predict", methods=["POST"])
@require_api_csrf
def predict():
    """Validate property payload, route regional ML pipeline, and store scoped history."""
    if not request.is_json:
        return jsonify(
            {"status": "error", "message": "Content-Type must be application/json."}
        ), 400

    payload = request.get_json(silent=True)
    if payload is None:
        return jsonify(
            {"status": "error", "message": "Malformed JSON payload."}
        ), 400

    models_dir = Path(current_app.config.get("MODELS_DIR", Config.MODELS_DIR))
    user_id, guest_token = _request_identity()

    try:
        result = create_prediction(
            payload=payload,
            persist=True,
            user_id=user_id,
            guest_token=guest_token,
            models_dir=models_dir,
        )
        return jsonify({"status": "success", "data": result}), 201
    except InputValidationError as exc:
        return jsonify(
            {
                "status": "error",
                "message": "Validation failed for one or more property fields.",
                "errors": exc.errors,
            }
        ), 400
    except RegionalModelUnavailableError as exc:
        return jsonify(
            {
                "status": "error",
                "code": "REGIONAL_MODEL_UNAVAILABLE",
                "region_id": exc.region_id,
                "message": str(exc),
            }
        ), 422
    except FileNotFoundError:
        return jsonify(
            {"status": "error", "message": "Prediction model is not available on the server."}
        ), 503
    except Exception:
        current_app.logger.exception("Unexpected error during prediction")
        return jsonify(
            {"status": "error", "message": "An unexpected error occurred while generating the prediction."}
        ), 500


@prediction_bp.route("/history", methods=["GET"])
def history_list():
    """Return stored prediction history records isolated to the current user or guest session."""
    limit = request.args.get("limit", default=100, type=int)
    limit = max(1, min(limit, 500))
    user_id, guest_token = _request_identity()
    records = get_history(
        limit=limit,
        user_id=user_id,
        guest_token=guest_token,
        enforce_isolation=True,
    )
    return jsonify({"status": "success", "count": len(records), "data": records}), 200


@prediction_bp.route("/history/<int:record_id>", methods=["DELETE"])
@require_api_csrf
def history_delete(record_id: int):
    """Delete an individual prediction history record owned by the current user or guest session."""
    if record_id <= 0:
        return jsonify({"status": "error", "message": "Invalid history record ID."}), 400

    user_id, guest_token = _request_identity()
    try:
        deleted = remove_history_item(
            record_id=record_id,
            user_id=user_id,
            guest_token=guest_token,
            enforce_isolation=True,
        )
    except RecordForbiddenError as exc:
        return jsonify({"status": "error", "message": str(exc)}), 403

    if not deleted:
        return jsonify({"status": "error", "message": "Prediction record not found."}), 404
    return jsonify({"status": "success", "message": "Prediction record deleted.", "id": record_id}), 200


@prediction_bp.route("/feedback", methods=["POST"])
@require_api_csrf
def submit_feedback():
    """Record user rating and optional actual observed price feedback on a valuation."""
    if not request.is_json:
        return jsonify({"status": "error", "message": "Content-Type must be application/json."}), 400
    payload = request.get_json(silent=True) or {}
    try:
        rating = int(payload.get("rating", 0))
    except (TypeError, ValueError):
        return jsonify({"status": "error", "message": "Rating must be an integer from 1 to 5."}), 400
    if rating < 1 or rating > 5:
        return jsonify({"status": "error", "message": "Rating must be between 1 and 5."}), 400

    raw_history_id = payload.get("history_id")
    parsed_history_id: int | None = None
    if raw_history_id not in (None, ""):
        try:
            parsed_history_id = int(raw_history_id)
            if parsed_history_id <= 0:
                raise ValueError
        except (TypeError, ValueError):
            return jsonify({"status": "error", "message": "history_id must be a positive integer."}), 400

    actual_price = payload.get("actual_observed_price")
    if actual_price not in (None, ""):
        try:
            actual_price = float(actual_price)
            if actual_price <= 0:
                raise ValueError
        except (TypeError, ValueError):
            return jsonify({"status": "error", "message": "Actual observed price must be positive."}), 400
    else:
        actual_price = None

    user_id, guest_token = _request_identity()
    try:
        fb_id = save_feedback(
            rating=rating,
            comment=sanitize_text(payload.get("comment"), 400) or None,
            history_id=parsed_history_id,
            actual_observed_price=actual_price,
            user_id=user_id,
            guest_token=guest_token,
            enforce_isolation=True,
        )
    except LookupError as exc:
        return jsonify({"status": "error", "message": str(exc)}), 404
    except RecordForbiddenError as exc:
        return jsonify({"status": "error", "message": str(exc)}), 403
    return jsonify({"status": "success", "id": fb_id, "message": "Thank you for your valuation feedback."}), 201
