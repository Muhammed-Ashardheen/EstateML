"""REST API routes for location autocomplete search and forward/reverse geocoding."""

from __future__ import annotations

from flask import Blueprint, jsonify, request

from app.services.location_service import (
    LocationValidationError,
    geocode_location,
    search_locations,
)
from config import get_regional_catalog

location_bp = Blueprint("location_api", __name__, url_prefix="/api/locations")


@location_bp.route("/regions", methods=["GET"])
def list_regions():
    """Return all configured regional dataset profiles and model availability."""
    return jsonify({"status": "success", "data": get_regional_catalog()}), 200


@location_bp.route("/search", methods=["GET"])
def location_search():
    """Search addresses, cities, or neighborhoods for autocomplete."""
    query = request.args.get("q", "")
    region_id = request.args.get("region_id") or None
    limit = request.args.get("limit", default=8, type=int)
    try:
        data = search_locations(query=query, region_id=region_id, limit=limit)
        return jsonify({"status": "success", "data": data}), 200
    except LocationValidationError as exc:
        return jsonify({"status": "error", "message": str(exc)}), 400


@location_bp.route("/geocode", methods=["POST"])
def location_geocode():
    """Forward geocode an address or reverse geocode latitude/longitude coordinates."""
    if not request.is_json:
        return jsonify({"status": "error", "message": "Content-Type must be application/json."}), 400
    payload = request.get_json(silent=True)
    if payload is None:
        return jsonify({"status": "error", "message": "Malformed JSON payload."}), 400

    try:
        resolved = geocode_location(payload)
        return jsonify({"status": "success", "data": resolved}), 200
    except LocationValidationError as exc:
        return jsonify({"status": "error", "message": str(exc)}), 400
    except LookupError as exc:
        return jsonify({"status": "error", "message": str(exc)}), 404
