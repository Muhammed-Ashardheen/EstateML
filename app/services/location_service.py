"""Location intelligence service: OpenStreetMap Nominatim + offline reference gazetteer."""

from __future__ import annotations

import json
import math
from typing import Any
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from flask import current_app

from app.security import sanitize_text
from config import Config, DATASET_PROFILES, get_regional_catalog

# Authentic geographic centroids for Ames, Iowa neighborhoods & supported Tamil Nadu / Indian cities
REFERENCE_GAZETTEER: list[dict[str, Any]] = [
    # Ames, Iowa, USA neighborhoods (real coordinates & ZIP codes)
    {"formatted_address": "College Creek (CollgCr), Ames, IA 50014, USA", "locality": "College Creek", "ames_code": "CollgCr", "city": "Ames", "state": "Iowa", "country": "USA", "postal_code": "50014", "latitude": 42.0218, "longitude": -93.6855, "region_id": "ames_iowa"},
    {"formatted_address": "Northridge (NoRidge), Ames, IA 50010, USA", "locality": "Northridge", "ames_code": "NoRidge", "city": "Ames", "state": "Iowa", "country": "USA", "postal_code": "50010", "latitude": 42.0525, "longitude": -93.6531, "region_id": "ames_iowa"},
    {"formatted_address": "Northridge Heights (NridgHt), Ames, IA 50010, USA", "locality": "Northridge Heights", "ames_code": "NridgHt", "city": "Ames", "state": "Iowa", "country": "USA", "postal_code": "50010", "latitude": 42.0604, "longitude": -93.6552, "region_id": "ames_iowa"},
    {"formatted_address": "North Ames (NAmes), Ames, IA 50010, USA", "locality": "North Ames", "ames_code": "NAmes", "city": "Ames", "state": "Iowa", "country": "USA", "postal_code": "50010", "latitude": 42.0428, "longitude": -93.6186, "region_id": "ames_iowa"},
    {"formatted_address": "Somerset (Somerst), Ames, IA 50010, USA", "locality": "Somerset", "ames_code": "Somerst", "city": "Ames", "state": "Iowa", "country": "USA", "postal_code": "50010", "latitude": 42.0519, "longitude": -93.6438, "region_id": "ames_iowa"},
    {"formatted_address": "Old Town (OldTown), Ames, IA 50010, USA", "locality": "Old Town", "ames_code": "OldTown", "city": "Ames", "state": "Iowa", "country": "USA", "postal_code": "50010", "latitude": 42.0289, "longitude": -93.6139, "region_id": "ames_iowa"},
    {"formatted_address": "Edwards, Ames, IA 50014, USA", "locality": "Edwards", "ames_code": "Edwards", "city": "Ames", "state": "Iowa", "country": "USA", "postal_code": "50014", "latitude": 42.0211, "longitude": -93.6682, "region_id": "ames_iowa"},
    {"formatted_address": "Gilbert, Ames, IA 50010, USA", "locality": "Gilbert", "ames_code": "Gilbert", "city": "Ames", "state": "Iowa", "country": "USA", "postal_code": "50010", "latitude": 42.0620, "longitude": -93.6388, "region_id": "ames_iowa"},
    {"formatted_address": "Stone Brook (StoneBr), Ames, IA 50010, USA", "locality": "Stone Brook", "ames_code": "StoneBr", "city": "Ames", "state": "Iowa", "country": "USA", "postal_code": "50010", "latitude": 42.0609, "longitude": -93.6305, "region_id": "ames_iowa"},
    {"formatted_address": "Crawford (Crawfor), Ames, IA 50014, USA", "locality": "Crawford", "ames_code": "Crawfor", "city": "Ames", "state": "Iowa", "country": "USA", "postal_code": "50014", "latitude": 42.0161, "longitude": -93.6432, "region_id": "ames_iowa"},
    {"formatted_address": "Sawyer West (SawyerW), Ames, IA 50014, USA", "locality": "Sawyer West", "ames_code": "SawyerW", "city": "Ames", "state": "Iowa", "country": "USA", "postal_code": "50014", "latitude": 42.0345, "longitude": -93.6850, "region_id": "ames_iowa"},
    {"formatted_address": "Timberland (Timber), Ames, IA 50014, USA", "locality": "Timberland", "ames_code": "Timber", "city": "Ames", "state": "Iowa", "country": "USA", "postal_code": "50014", "latitude": 41.9987, "longitude": -93.6502, "region_id": "ames_iowa"},
    {"formatted_address": "Brookside (BrkSide), Ames, IA 50010, USA", "locality": "Brookside", "ames_code": "BrkSide", "city": "Ames", "state": "Iowa", "country": "USA", "postal_code": "50010", "latitude": 42.0277, "longitude": -93.6275, "region_id": "ames_iowa"},
    {"formatted_address": "Northwest Ames (NWAmes), Ames, IA 50010, USA", "locality": "Northwest Ames", "ames_code": "NWAmes", "city": "Ames", "state": "Iowa", "country": "USA", "postal_code": "50010", "latitude": 42.0472, "longitude": -93.6355, "region_id": "ames_iowa"},
    {"formatted_address": "Veenker, Ames, IA 50010, USA", "locality": "Veenker", "ames_code": "Veenker", "city": "Ames", "state": "Iowa", "country": "USA", "postal_code": "50010", "latitude": 42.0411, "longitude": -93.6512, "region_id": "ames_iowa"},
    {"formatted_address": "Mitchell (Mitchel), Ames, IA 50010, USA", "locality": "Mitchell", "ames_code": "Mitchel", "city": "Ames", "state": "Iowa", "country": "USA", "postal_code": "50010", "latitude": 41.9912, "longitude": -93.6039, "region_id": "ames_iowa"},

    # Salem, Tamil Nadu, India
    {"formatted_address": "Fairlands, Salem, Tamil Nadu 636016, India", "locality": "Fairlands", "city": "Salem", "district": "Salem", "state": "Tamil Nadu", "country": "India", "postal_code": "636016", "latitude": 11.6784, "longitude": 78.1407, "region_id": "in_tn_salem"},
    {"formatted_address": "Alagapuram, Salem, Tamil Nadu 636016, India", "locality": "Alagapuram", "city": "Salem", "district": "Salem", "state": "Tamil Nadu", "country": "India", "postal_code": "636016", "latitude": 11.6736, "longitude": 78.1370, "region_id": "in_tn_salem"},
    {"formatted_address": "Hasthampatti, Salem, Tamil Nadu 636007, India", "locality": "Hasthampatti", "city": "Salem", "district": "Salem", "state": "Tamil Nadu", "country": "India", "postal_code": "636007", "latitude": 11.6731, "longitude": 78.1583, "region_id": "in_tn_salem"},
    {"formatted_address": "Suramangalam, Salem, Tamil Nadu 636005, India", "locality": "Suramangalam", "city": "Salem", "district": "Salem", "state": "Tamil Nadu", "country": "India", "postal_code": "636005", "latitude": 11.6695, "longitude": 78.1173, "region_id": "in_tn_salem"},

    # Chennai, Tamil Nadu, India
    {"formatted_address": "Anna Nagar, Chennai, Tamil Nadu 600040, India", "locality": "Anna Nagar", "city": "Chennai", "district": "Chennai", "state": "Tamil Nadu", "country": "India", "postal_code": "600040", "latitude": 13.0850, "longitude": 80.2101, "region_id": "in_tn_chennai"},
    {"formatted_address": "Adyar, Chennai, Tamil Nadu 600020, India", "locality": "Adyar", "city": "Chennai", "district": "Chennai", "state": "Tamil Nadu", "country": "India", "postal_code": "600020", "latitude": 13.0012, "longitude": 80.2565, "region_id": "in_tn_chennai"},
    {"formatted_address": "Velachery, Chennai, Tamil Nadu 600042, India", "locality": "Velachery", "city": "Chennai", "district": "Chennai", "state": "Tamil Nadu", "country": "India", "postal_code": "600042", "latitude": 12.9815, "longitude": 80.2180, "region_id": "in_tn_chennai"},
    {"formatted_address": "T. Nagar, Chennai, Tamil Nadu 600017, India", "locality": "T. Nagar", "city": "Chennai", "district": "Chennai", "state": "Tamil Nadu", "country": "India", "postal_code": "600017", "latitude": 13.0418, "longitude": 80.2341, "region_id": "in_tn_chennai"},
    {"formatted_address": "Sholinganallur (OMR), Chennai, Tamil Nadu 600119, India", "locality": "Sholinganallur", "city": "Chennai", "district": "Chennai", "state": "Tamil Nadu", "country": "India", "postal_code": "600119", "latitude": 12.9010, "longitude": 80.2279, "region_id": "in_tn_chennai"},

    # Coimbatore, Tamil Nadu, India
    {"formatted_address": "R.S. Puram, Coimbatore, Tamil Nadu 641002, India", "locality": "R.S. Puram", "city": "Coimbatore", "district": "Coimbatore", "state": "Tamil Nadu", "country": "India", "postal_code": "641002", "latitude": 11.0085, "longitude": 76.9516, "region_id": "in_tn_coimbatore"},
    {"formatted_address": "Peelamedu, Coimbatore, Tamil Nadu 641004, India", "locality": "Peelamedu", "city": "Coimbatore", "district": "Coimbatore", "state": "Tamil Nadu", "country": "India", "postal_code": "641004", "latitude": 11.0283, "longitude": 77.0024, "region_id": "in_tn_coimbatore"},
    {"formatted_address": "Saravanampatti, Coimbatore, Tamil Nadu 641035, India", "locality": "Saravanampatti", "city": "Coimbatore", "district": "Coimbatore", "state": "Tamil Nadu", "country": "India", "postal_code": "641035", "latitude": 11.0797, "longitude": 76.9997, "region_id": "in_tn_coimbatore"},
    {"formatted_address": "Gandhipuram, Coimbatore, Tamil Nadu 641012, India", "locality": "Gandhipuram", "city": "Coimbatore", "district": "Coimbatore", "state": "Tamil Nadu", "country": "India", "postal_code": "641012", "latitude": 11.0183, "longitude": 76.9685, "region_id": "in_tn_coimbatore"},

    # Other Indian Cities
    {"formatted_address": "Indiranagar, Bengaluru, Karnataka 560038, India", "locality": "Indiranagar", "city": "Bengaluru", "district": "Bengaluru Urban", "state": "Karnataka", "country": "India", "postal_code": "560038", "latitude": 12.9784, "longitude": 77.6408, "region_id": "in_other"},
    {"formatted_address": "Bandra West, Mumbai, Maharashtra 400050, India", "locality": "Bandra West", "city": "Mumbai", "district": "Mumbai Suburban", "state": "Maharashtra", "country": "India", "postal_code": "400050", "latitude": 19.0596, "longitude": 72.8295, "region_id": "in_other"},
]

PRICING_DISCLAIMER_NOTE = (
    "Geocoding converts addresses and coordinates only; it does not retrieve or invent verified house prices."
)


class LocationValidationError(ValueError):
    """Raised when location search or geocode input is invalid."""


def _distance_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(min(1.0, max(0.0, a))))


def detect_region_for_coordinates(lat: float, lng: float, country: str = "", city: str = "") -> str:
    """Identify which EstateML regional profile matches the coordinates."""
    for rid in ("ames_iowa", "in_tn_salem", "in_tn_chennai", "in_tn_coimbatore"):
        bbox = DATASET_PROFILES[rid]["bbox"]
        if bbox["min_lat"] <= lat <= bbox["max_lat"] and bbox["min_lng"] <= lng <= bbox["max_lng"]:
            return rid

    # Buffer around Ames / Story County
    if 41.75 <= lat <= 42.30 and -94.00 <= lng <= -93.25:
        return "ames_iowa"

    city_low = city.strip().lower()
    if city_low == "salem":
        return "in_tn_salem"
    if city_low == "chennai":
        return "in_tn_chennai"
    if city_low == "coimbatore":
        return "in_tn_coimbatore"

    if (6.0 <= lat <= 37.5 and 68.0 <= lng <= 97.5) or country.strip().lower() in ("india", "in"):
        return "in_other"

    return "unsupported"


def nearest_ames_neighborhood(lat: float, lng: float) -> str | None:
    """Return nearest Ames Kaggle neighborhood code when coordinates fall near Ames, Iowa."""
    if not (41.75 <= lat <= 42.30 and -94.00 <= lng <= -93.25):
        return None
    ames_entries = [e for e in REFERENCE_GAZETTEER if e.get("region_id") == "ames_iowa" and e.get("ames_code")]
    best = min(ames_entries, key=lambda e: _distance_km(lat, lng, e["latitude"], e["longitude"]))
    return str(best["ames_code"])


def _enrich_location_item(item: dict[str, Any], source: str) -> dict[str, Any]:
    lat = round(float(item["latitude"]), 6)
    lng = round(float(item["longitude"]), 6)
    region_id = item.get("region_id") or detect_region_for_coordinates(
        lat, lng, str(item.get("country") or ""), str(item.get("city") or "")
    )
    catalog_map = {c["id"]: c for c in get_regional_catalog()}
    reg_info = catalog_map.get(region_id)
    ames_code = item.get("ames_code") or nearest_ames_neighborhood(lat, lng)

    return {
        "formatted_address": item["formatted_address"],
        "locality": item.get("locality") or "",
        "city": item.get("city") or "",
        "district": item.get("district") or "",
        "state": item.get("state") or "",
        "country": item.get("country") or "",
        "postal_code": item.get("postal_code") or "",
        "latitude": lat,
        "longitude": lng,
        "region_id": region_id,
        "ames_neighborhood_code": ames_code,
        "region_model_available": bool(reg_info["model_available"]) if reg_info else False,
        "region_status": reg_info["status"] if reg_info else "unsupported_region",
        "source": source,
    }


def _live_nominatim_request(endpoint: str, params: dict[str, Any]) -> Any | None:
    """Perform a polite, bounded request to OpenStreetMap Nominatim if live geocoding is enabled."""
    enabled = current_app.config.get("GEOCODING_ENABLE_LIVE", Config.GEOCODING_ENABLE_LIVE)
    if not enabled:
        return None

    base = current_app.config.get("NOMINATIM_BASE_URL", Config.NOMINATIM_BASE_URL).rstrip("/")
    ua = current_app.config.get("NOMINATIM_USER_AGENT", Config.NOMINATIM_USER_AGENT)
    timeout = float(current_app.config.get("GEOCODING_TIMEOUT_SECONDS", Config.GEOCODING_TIMEOUT_SECONDS))

    url = f"{base}/{endpoint.lstrip('/')}?{urlencode(params)}"
    req = Request(url, headers={"User-Agent": ua, "Accept": "application/json"})
    try:
        with urlopen(req, timeout=timeout) as resp:
            if resp.status == 200:
                return json.loads(resp.read().decode("utf-8"))
    except (URLError, TimeoutError, ValueError, OSError):
        return None
    return None


def search_locations(
    query: str,
    region_id: str | None = None,
    limit: int = 8,
) -> dict[str, Any]:
    """Autocomplete search combining reference gazetteer and optional live Nominatim results."""
    clean_q = sanitize_text(query, max_length=160)
    if len(clean_q) < 2:
        raise LocationValidationError("Search query must be at least 2 characters.")

    limit = max(1, min(int(limit), 15))
    tokens = [t.lower() for t in clean_q.replace(",", " ").split() if t.strip()]

    results: list[dict[str, Any]] = []
    for entry in REFERENCE_GAZETTEER:
        if region_id and region_id in DATASET_PROFILES and entry["region_id"] != region_id:
            continue
        haystack = " ".join(
            str(entry.get(k) or "")
            for k in ("formatted_address", "locality", "ames_code", "city", "state", "country", "postal_code")
        ).lower()
        if all(tok in haystack for tok in tokens):
            results.append(_enrich_location_item(entry, source="gazetteer"))

    if len(results) < limit:
        raw_live = _live_nominatim_request(
            "search",
            {"q": clean_q, "format": "jsonv2", "addressdetails": 1, "limit": limit},
        )
        if isinstance(raw_live, list):
            seen_addrs = {r["formatted_address"].lower() for r in results}
            for hit in raw_live:
                disp = str(hit.get("display_name") or "").strip()
                if not disp or disp.lower() in seen_addrs:
                    continue
                addr = hit.get("address") or {}
                city = (
                    addr.get("city")
                    or addr.get("town")
                    or addr.get("municipality")
                    or addr.get("village")
                    or addr.get("county")
                    or ""
                )
                item = _enrich_location_item(
                    {
                        "formatted_address": disp,
                        "locality": addr.get("suburb") or addr.get("neighbourhood") or addr.get("quarter") or "",
                        "city": city,
                        "district": addr.get("state_district") or addr.get("county") or "",
                        "state": addr.get("state") or "",
                        "country": addr.get("country") or "",
                        "postal_code": addr.get("postcode") or "",
                        "latitude": float(hit["lat"]),
                        "longitude": float(hit["lon"]),
                    },
                    source="osm_nominatim",
                )
                results.append(item)
                seen_addrs.add(disp.lower())
                if len(results) >= limit:
                    break

    return {
        "query": clean_q,
        "count": len(results[:limit]),
        "results": results[:limit],
        "pricing_note": PRICING_DISCLAIMER_NOTE,
    }


def geocode_location(payload: dict[str, Any]) -> dict[str, Any]:
    """Forward or reverse geocode a property location and validate regional model support."""
    if not isinstance(payload, dict):
        raise LocationValidationError("Request payload must be a JSON object.")

    has_coords = payload.get("latitude") not in (None, "") and payload.get("longitude") not in (None, "")

    if has_coords:
        try:
            lat = float(payload["latitude"])
            lng = float(payload["longitude"])
        except (TypeError, ValueError) as exc:
            raise LocationValidationError("Latitude and longitude must be valid numbers.") from exc

        if not (-90.0 <= lat <= 90.0) or not (-180.0 <= lng <= 180.0):
            raise LocationValidationError("Coordinates are outside valid geographic bounds (-90..90, -180..180).")

        live_rev = _live_nominatim_request(
            "reverse",
            {"lat": lat, "lon": lng, "format": "jsonv2", "addressdetails": 1},
        )
        if isinstance(live_rev, dict) and live_rev.get("display_name"):
            addr = live_rev.get("address") or {}
            city = (
                addr.get("city")
                or addr.get("town")
                or addr.get("municipality")
                or addr.get("village")
                or ""
            )
            resolved = _enrich_location_item(
                {
                    "formatted_address": live_rev["display_name"],
                    "locality": addr.get("suburb") or addr.get("neighbourhood") or "",
                    "city": city,
                    "district": addr.get("state_district") or addr.get("county") or "",
                    "state": addr.get("state") or "",
                    "country": addr.get("country") or "",
                    "postal_code": addr.get("postcode") or "",
                    "latitude": lat,
                    "longitude": lng,
                },
                source="osm_nominatim_reverse",
            )
            resolved["pricing_note"] = PRICING_DISCLAIMER_NOTE
            return resolved

        # Offline reverse geocode fallback via nearest reference gazetteer entry
        nearest = min(
            REFERENCE_GAZETTEER,
            key=lambda e: _distance_km(lat, lng, e["latitude"], e["longitude"]),
        )
        dist_km = _distance_km(lat, lng, nearest["latitude"], nearest["longitude"])
        if dist_km <= 35.0:
            approx = dict(nearest)
            approx["latitude"] = lat
            approx["longitude"] = lng
            approx["formatted_address"] = (
                f"Near {nearest['locality']}, {nearest['city']}, {nearest['state']} ({lat:.4f}, {lng:.4f})"
            )
            resolved = _enrich_location_item(approx, source="gazetteer_reverse")
        else:
            reg = detect_region_for_coordinates(lat, lng)
            resolved = _enrich_location_item(
                {
                    "formatted_address": f"Selected Pin ({lat:.4f}, {lng:.4f})",
                    "city": sanitize_text(payload.get("city") or "Selected Area", 80),
                    "state": sanitize_text(payload.get("state") or "Unknown", 80),
                    "country": "India" if reg.startswith("in_") else "Unknown",
                    "postal_code": sanitize_text(payload.get("postal_code") or "", 20),
                    "latitude": lat,
                    "longitude": lng,
                    "region_id": reg,
                },
                source="coordinates",
            )
        resolved["pricing_note"] = PRICING_DISCLAIMER_NOTE
        return resolved

    # Forward geocoding from address / city / state / postal_code
    parts = [
        sanitize_text(payload.get("address"), 180),
        sanitize_text(payload.get("locality"), 100),
        sanitize_text(payload.get("city"), 100),
        sanitize_text(payload.get("state"), 100),
        sanitize_text(payload.get("postal_code"), 24),
        sanitize_text(payload.get("country"), 80),
    ]
    combined_query = ", ".join(p for p in parts if p)
    if len(combined_query) < 2:
        raise LocationValidationError(
            "Provide either latitude/longitude coordinates or an address/city to geocode."
        )

    search_out = search_locations(combined_query, limit=1)
    if not search_out["results"]:
        raise LookupError(f"No geographic match found for '{combined_query}'.")
    best = dict(search_out["results"][0])
    best["pricing_note"] = PRICING_DISCLAIMER_NOTE
    return best
