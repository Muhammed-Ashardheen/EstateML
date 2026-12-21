"""REST API endpoint for dataset analytics, prediction history trends, and model explainability."""

from __future__ import annotations

from flask import Blueprint, g, jsonify

from app.services.analytics_service import get_analytics_payload

analytics_bp = Blueprint("analytics_api", __name__, url_prefix="/api")


@analytics_bp.route("/analytics", methods=["GET"])
def analytics_endpoint():
    """Return EDA metrics, model comparison results, feature importance, and DB trend stats."""
    user = getattr(g, "current_user", None)
    user_id = int(user["id"]) if user else None
    try:
        payload = get_analytics_payload(user_id=user_id)
        return jsonify({"status": "success", "data": payload}), 200
    except FileNotFoundError:
        return jsonify(
            {"status": "error", "message": "Analytics artifacts are not available yet."}
        ), 503
