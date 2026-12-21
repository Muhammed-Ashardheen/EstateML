"""REST API endpoints for creating and listing property records (/api/properties)."""

from __future__ import annotations

from typing import Any

from flask import Blueprint, g, jsonify, request

from app.security import require_api_csrf, sanitize_text
from config import DATASET_PROFILES
from database.database import (
    RecordForbiddenError,
    create_property_record,
    get_property_by_id,
    list_properties,
    update_property_record,
)
from src.predict import MAX_VALID_YEAR, validate_location_payload

property_bp = Blueprint("property_api", __name__, url_prefix="/api/properties")


def _validate_property_record(payload: dict[str, Any]) -> dict[str, Any]:
    errors: dict[str, str] = {}
    title = sanitize_text(payload.get("title"), max_length=180)
    if len(title) < 3:
        errors["title"] = "Property title must be at least 3 characters."

    region_id = sanitize_text(payload.get("region_id") or "ames_iowa", max_length=64)
    if region_id not in DATASET_PROFILES:
        errors["region_id"] = f"Unsupported region '{region_id}'."
        region_id = "ames_iowa"

    try:
        living_area = float(payload.get("living_area", 0))
        if living_area < 150 or living_area > 50000:
            errors["living_area"] = "Living area must be between 150 and 50,000 sq ft."
    except (TypeError, ValueError):
        errors["living_area"] = "Living area must be a valid number."
        living_area = 0.0

    land_area = None
    if payload.get("land_area") not in (None, ""):
        try:
            land_area = float(payload["land_area"])
            if land_area < 0 or land_area > 500000:
                errors["land_area"] = "Land area must be between 0 and 500,000 sq ft."
        except (TypeError, ValueError):
            errors["land_area"] = "Land area must be a valid number."

    try:
        bedrooms = int(payload.get("bedrooms", 3))
        if bedrooms < 0 or bedrooms > 20:
            errors["bedrooms"] = "Bedrooms must be between 0 and 20."
    except (TypeError, ValueError):
        errors["bedrooms"] = "Bedrooms must be an integer."
        bedrooms = 3

    try:
        bathrooms = float(payload.get("bathrooms", 2.0))
        if bathrooms < 0 or bathrooms > 15:
            errors["bathrooms"] = "Bathrooms must be between 0 and 15."
    except (TypeError, ValueError):
        errors["bathrooms"] = "Bathrooms must be a valid number."
        bathrooms = 2.0

    try:
        floors = int(payload.get("floors", 1))
        if floors < 1 or floors > 50:
            errors["floors"] = "Floors must be between 1 and 50."
    except (TypeError, ValueError):
        errors["floors"] = "Floors must be an integer."
        floors = 1

    try:
        year_built = int(payload.get("year_built", 2005))
        if year_built < 1850 or year_built > MAX_VALID_YEAR:
            errors["year_built"] = f"Year built must be between 1850 and {MAX_VALID_YEAR}."
    except (TypeError, ValueError):
        errors["year_built"] = "Year built must be an integer."
        year_built = 2005

    try:
        overall_quality = int(payload.get("overall_quality", 7))
        if overall_quality < 1 or overall_quality > 10:
            errors["overall_quality"] = "Overall quality must be between 1 and 10."
    except (TypeError, ValueError):
        errors["overall_quality"] = "Overall quality must be an integer."
        overall_quality = 7

    listed_price = None
    if payload.get("listed_price") not in (None, ""):
        try:
            listed_price = float(payload["listed_price"])
            if listed_price <= 0:
                errors["listed_price"] = "Listed price must be positive."
        except (TypeError, ValueError):
            errors["listed_price"] = "Listed price must be a number."

    validated_loc = validate_location_payload(payload.get("location"), region_id, errors)

    if errors:
        raise ValueError(json_errors := errors)  # noqa: F841

    profile = DATASET_PROFILES[region_id]
    return {
        "region_id": region_id,
        "title": title,
        "property_type": sanitize_text(payload.get("property_type") or "1Fam", 64),
        "living_area": living_area,
        "land_area": land_area,
        "bedrooms": bedrooms,
        "bathrooms": bathrooms,
        "floors": floors,
        "year_built": year_built,
        "overall_quality": overall_quality,
        "listed_price": listed_price,
        "currency_code": profile["currency_code"],
        "notes": sanitize_text(payload.get("notes"), 500) or None,
        "location": validated_loc,
    }


@property_bp.route("", methods=["GET"])
def get_properties():
    """List saved property records scoped to the current user or unowned public scope."""
    region_id = request.args.get("region_id") or None
    limit = request.args.get("limit", default=50, type=int)
    user = getattr(g, "current_user", None)
    user_id = int(user["id"]) if user else None
    items = list_properties(
        region_id=region_id,
        user_id=user_id,
        limit=limit,
        enforce_isolation=True,
    )
    return jsonify({"status": "success", "count": len(items), "data": items}), 200


@property_bp.route("", methods=["POST"])
@require_api_csrf
def create_property():
    """Validate and persist a property record."""
    if not request.is_json:
        return jsonify({"status": "error", "message": "Content-Type must be application/json."}), 400
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"status": "error", "message": "Malformed JSON payload."}), 400

    try:
        cleaned = _validate_property_record(payload)
    except ValueError as exc:
        err_dict = exc.args[0] if exc.args and isinstance(exc.args[0], dict) else {"payload": str(exc)}
        return jsonify({"status": "error", "message": "Property validation failed.", "errors": err_dict}), 400

    user = getattr(g, "current_user", None)
    user_id = int(user["id"]) if user else None
    created = create_property_record(cleaned, user_id=user_id)
    return jsonify({"status": "success", "data": created}), 201


@property_bp.route("/<int:property_id>", methods=["GET"])
def get_single_property(property_id: int):
    """Retrieve a single property record by ID respecting user ownership isolation."""
    if property_id <= 0:
        return jsonify({"status": "error", "message": "Invalid property ID."}), 400
    user = getattr(g, "current_user", None)
    user_id = int(user["id"]) if user else None
    try:
        record = get_property_by_id(property_id, user_id=user_id, enforce_isolation=True)
    except RecordForbiddenError as exc:
        return jsonify({"status": "error", "message": str(exc)}), 403
    if not record:
        return jsonify({"status": "error", "message": "Property record not found."}), 404
    return jsonify({"status": "success", "data": record}), 200


@property_bp.route("/<int:property_id>", methods=["PUT", "PATCH"])
@require_api_csrf
def update_property(property_id: int):
    """Validate and update an existing property record owned by the caller."""
    if property_id <= 0:
        return jsonify({"status": "error", "message": "Invalid property ID."}), 400
    if not request.is_json:
        return jsonify({"status": "error", "message": "Content-Type must be application/json."}), 400
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"status": "error", "message": "Malformed JSON payload."}), 400

    user = getattr(g, "current_user", None)
    user_id = int(user["id"]) if user else None

    try:
        existing = get_property_by_id(property_id, user_id=user_id, enforce_isolation=True)
    except RecordForbiddenError as exc:
        return jsonify({"status": "error", "message": str(exc)}), 403
    if not existing:
        return jsonify({"status": "error", "message": "Property record not found."}), 404

    merged_payload: dict[str, Any] = {
        "title": existing["title"],
        "region_id": existing["region_id"],
        "property_type": existing["property_type"],
        "living_area": existing["living_area"],
        "land_area": existing["land_area"],
        "bedrooms": existing["bedrooms"],
        "bathrooms": existing["bathrooms"],
        "floors": existing["floors"],
        "year_built": existing["year_built"],
        "overall_quality": existing["overall_quality"],
        "listed_price": existing["listed_price"],
        "notes": existing["notes"],
    }
    merged_payload.update(payload)

    try:
        cleaned = _validate_property_record(merged_payload)
    except ValueError as exc:
        err_dict = exc.args[0] if exc.args and isinstance(exc.args[0], dict) else {"payload": str(exc)}
        return jsonify({"status": "error", "message": "Property validation failed.", "errors": err_dict}), 400

    try:
        updated = update_property_record(
            property_id=property_id,
            prop=cleaned,
            user_id=user_id,
            enforce_isolation=True,
        )
    except RecordForbiddenError as exc:
        return jsonify({"status": "error", "message": str(exc)}), 403

    if not updated:
        return jsonify({"status": "error", "message": "Property record not found."}), 404
    return jsonify({"status": "success", "data": updated}), 200
