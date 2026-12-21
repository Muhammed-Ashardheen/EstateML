"""Indian real estate dataset schema standardization, unit/INR normalization, leakage removal, and quality audit.

Step 3.1 preparation module:
- Never fabricates property records or synthetic prices.
- Never overwrites raw input CSVs or baseline Ames artifacts.
- Converts heterogeneous Indian area units (Sq.Ft, Sq.M, Sq.Yards/Gaj, Cent, Ground, Guntha, Perch, Acre, Hectare, ranges) to sq.ft.
- Normalizes Indian price representations (raw INR, Lakhs/Lac, Crores/Cr, ₹-formatted strings) to exact INR.
- Drops post-transaction target-leakage columns (e.g., REG_FEE, COMMIS) and non-residential rows (e.g., Commercial).
- Decodes sentinel missing codes (e.g., integer 9 in Ruchi798 Indian metropolitan datasets) and canonicalizes locality typos.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

# =========================================================
# 1. Canonical EstateML Indian Residential Schema (INR / sq.ft)
# =========================================================

INDIAN_CANONICAL_COLUMNS: tuple[str, ...] = (
    "region_id",
    "city",
    "state",
    "locality",
    "postal_code",
    "latitude",
    "longitude",
    "property_type",
    "builtup_area_sqft",
    "land_area_sqft",
    "bedrooms",
    "bathrooms",
    "balconies",
    "floors",
    "property_age",
    "construction_quality",
    "parking",
    "resale",
    "furnishing",
    "amenities",
    "transaction_date",
    "currency_code",
    "sale_price",
)

REQUIRED_CANONICAL_FIELDS: tuple[str, ...] = (
    "city",
    "locality",
    "property_type",
    "builtup_area_sqft",
    "bedrooms",
    "bathrooms",
    "sale_price",
)

# Post-sale or administrative columns that leak the target price and MUST be dropped prior to ML training
KNOWN_LEAKAGE_COLUMNS: set[str] = {
    "reg_fee",
    "registration_fee",
    "commis",
    "commission",
    "stamp_duty",
    "price_per_sqft",
    "price_per_sqft_inr",
    "rate_per_sqft",
}

# Exact conversion factors to Square Feet (1 sq.ft = 0.09290304 m²)
AREA_UNIT_TO_SQFT: dict[str, float] = {
    "sqft": 1.0,
    "sq.ft": 1.0,
    "sq.ft.": 1.0,
    "sq ft": 1.0,
    "sft": 1.0,
    "square feet": 1.0,
    "sqm": 10.7639104,
    "sq.m": 10.7639104,
    "sq. meter": 10.7639104,
    "sq. meters": 10.7639104,
    "square meter": 10.7639104,
    "square meters": 10.7639104,
    "sqyd": 9.0,
    "sq.yd": 9.0,
    "sq. yard": 9.0,
    "sq. yards": 9.0,
    "square yard": 9.0,
    "square yards": 9.0,
    "gaj": 9.0,
    "cent": 435.6,
    "cents": 435.6,
    "ground": 2400.0,
    "grounds": 2400.0,
    "perch": 272.25,
    "guntha": 1089.0,
    "gunthas": 1089.0,
    "ankanam": 72.0,
    "bigha": 27000.0,
    "acre": 43560.0,
    "acres": 43560.0,
    "hectare": 107639.104,
    "hectares": 107639.104,
}

# Known locality spelling normalizations (e.g., Kaggle Chennai Housing Sales dataset typos)
LOCALITY_TYPO_MAP: dict[str, str] = {
    "chrompt": "Chromepet",
    "chrmpet": "Chromepet",
    "chormpet": "Chromepet",
    "chrompet": "Chromepet",
    "chromepet": "Chromepet",
    "kknagar": "K.K. Nagar",
    "kk nagar": "K.K. Nagar",
    "k.k. nagar": "K.K. Nagar",
    "tnagar": "T. Nagar",
    "t nagar": "T. Nagar",
    "t. nagar": "T. Nagar",
    "t ngr": "T. Nagar",
    "ana nagar": "Anna Nagar",
    "ann nagar": "Anna Nagar",
    "anna nagar": "Anna Nagar",
    "velchery": "Velachery",
    "velachery": "Velachery",
    "karapakam": "Karapakkam",
    "karapakkam": "Karapakkam",
    "adyr": "Adyar",
    "adyar": "Adyar",
}

CITY_TO_STATE_AND_REGION: dict[str, tuple[str, str]] = {
    "salem": ("Tamil Nadu", "in_tn_salem"),
    "chennai": ("Tamil Nadu", "in_tn_chennai"),
    "coimbatore": ("Tamil Nadu", "in_tn_coimbatore"),
    "bengaluru": ("Karnataka", "in_other"),
    "bangalore": ("Karnataka", "in_other"),
    "mumbai": ("Maharashtra", "in_other"),
    "navi mumbai": ("Maharashtra", "in_other"),
    "thane": ("Maharashtra", "in_other"),
    "pune": ("Maharashtra", "in_other"),
    "delhi": ("Delhi", "in_other"),
    "new delhi": ("Delhi", "in_other"),
    "gurgaon": ("Haryana", "in_other"),
    "gurugram": ("Haryana", "in_other"),
    "noida": ("Uttar Pradesh", "in_other"),
    "hyderabad": ("Telangana", "in_other"),
    "kolkata": ("West Bengal", "in_other"),
    "ahmedabad": ("Gujarat", "in_other"),
    "kochi": ("Kerala", "in_other"),
}

# Binary amenity flag columns in Ruchi798 Metropolitan India dataset (case-insensitive lookup; 9 = missing/corrupted row)
RUCHI_AMENITY_FLAG_COLUMNS_LOWER: dict[str, str] = {
    "maintenancestaff": "Maintenance Staff",
    "gymnasium": "Gymnasium",
    "swimmingpool": "Swimming Pool",
    "landscapedgardens": "Landscaped Gardens",
    "joggingtrack": "Jogging Track",
    "rainwaterharvesting": "Rainwater Harvesting",
    "indoorgames": "Indoor Games",
    "shoppingmall": "Shopping Mall",
    "intercom": "Intercom",
    "sportsfacility": "Sports Facility",
    "atm": "ATM",
    "clubhouse": "Club House",
    "school": "School Nearby",
    "24x7security": "24x7 Security",
    "powerbackup": "Power Backup",
    "carparking": "Car Parking",
    "staffquarter": "Staff Quarter",
    "cafeteria": "Cafeteria",
    "multipurposeroom": "Multipurpose Room",
    "hospital": "Hospital Nearby",
    "washingmachine": "Washing Machine",
    "gasconnection": "Piped Gas",
    "ac": "Air Conditioning",
    "wifi": "WiFi",
    "children'splayarea": "Children Play Area",
    "liftavailable": "Lift",
    "bed": "Bed Furnished",
    "vaastucompliant": "Vaastu Compliant",
    "microwave": "Microwave",
    "golfcourse": "Golf Course",
    "tv": "TV",
    "diningtable": "Dining Table",
    "sofa": "Sofa",
    "wardrobe": "Wardrobe",
    "refrigerator": "Refrigerator",
}

RAW_COLUMN_ALIASES: dict[str, str] = {
    "area": "locality_or_sqft",  # Disambiguated dynamically by dtype!
    "location": "locality",
    "locality_name": "locality",
    "neighborhood": "locality",
    "suburb": "locality",
    "int_sqft": "builtup_area_sqft",
    "total_sqft": "builtup_area_sqft",
    "built_up_area": "builtup_area_sqft",
    "carpet_area": "builtup_area_sqft",
    "sqft": "builtup_area_sqft",
    "living_area": "builtup_area_sqft",
    "plot_area": "land_area_sqft",
    "land_area": "land_area_sqft",
    "no. of bedrooms": "bedrooms",
    "n_bedroom": "bedrooms",
    "bhk": "bedrooms",
    "size": "bedrooms",
    "n_bathroom": "bathrooms",
    "bath": "bathrooms",
    "full_bathrooms": "bathrooms",
    "balcony": "balconies",
    "buildtype": "property_type",
    "area_type": "property_type_hint",
    "house_type": "property_type",
    "type_of_property": "property_type",
    "sales_price": "sale_price",
    "price": "sale_price",
    "actual_sale_price": "sale_price",
    "qs_overall": "construction_quality",
    "overall_quality": "construction_quality",
    "park_facil": "parking",
    "carparking": "parking_flag",
    "date_sale": "transaction_date",
    "date_build": "year_built_or_date",
}

_RANGE_RE = re.compile(r"^\s*([0-9]+(?:\.[0-9]+)?)\s*-\s*([0-9]+(?:\.[0-9]+)?)\s*([A-Za-z.\s]*)$")
_UNIT_VAL_RE = re.compile(r"^\s*([0-9]+(?:,[0-9]+)*(?:\.[0-9]+)?)\s*([A-Za-z.\s]+?)\s*$")
_BHK_RE = re.compile(r"([0-9]+)\s*(?:bhk|bedroom|bedrooms|bed|rk)", re.IGNORECASE)


def parse_area_to_sqft(value: Any, default_unit: str = "sqft") -> float:
    """Parse raw numeric, range, or unit-suffixed Indian area value into standardized Square Feet.

    Returns np.nan for missing, unparseable, zero, or negative inputs.
    """
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return np.nan

    if isinstance(value, (int, float, np.number)):
        val = float(value)
        factor = AREA_UNIT_TO_SQFT.get(default_unit.strip().lower(), 1.0)
        return round(val * factor, 2) if val > 0 else np.nan

    text = str(value).strip()
    if not text or text.lower() in {"nan", "none", "null", "na", "n/a"}:
        return np.nan

    clean_commas = text.replace(",", "")

    # 1. Plain number string
    try:
        num = float(clean_commas)
        factor = AREA_UNIT_TO_SQFT.get(default_unit.strip().lower(), 1.0)
        return round(num * factor, 2) if num > 0 else np.nan
    except ValueError:
        pass

    # 2. Range string such as "2100 - 2850" or "1200 - 1400 Sq.Ft"
    m_range = _RANGE_RE.match(clean_commas)
    if m_range:
        low, high, raw_unit = float(m_range.group(1)), float(m_range.group(2)), m_range.group(3).strip().lower()
        if low <= 0 or high <= 0:
            return np.nan
        mid = (low + high) / 2.0
        unit_key = raw_unit if raw_unit else default_unit.strip().lower()
        factor = AREA_UNIT_TO_SQFT.get(unit_key, np.nan)
        return round(mid * factor, 2) if not np.isnan(factor) else np.nan

    # 3. Value + unit suffix such as "34.46Sq. Meter", "3.5 Cents", "1.5 Grounds", "2.09Acres"
    m_unit = _UNIT_VAL_RE.match(clean_commas)
    if m_unit:
        num = float(m_unit.group(1))
        unit_raw = re.sub(r"\s+", " ", m_unit.group(2).strip().lower()).rstrip(".")
        # Try exact or dot-restored match
        factor = AREA_UNIT_TO_SQFT.get(unit_raw)
        if factor is None:
            for k, v in AREA_UNIT_TO_SQFT.items():
                if k.rstrip(".") == unit_raw:
                    factor = v
                    break
        if factor is not None and num > 0:
            return round(num * factor, 2)

    return np.nan


def parse_price_to_inr(value: Any, price_unit: str = "inr") -> float:
    """Parse Indian real estate price values into exact Indian Rupees (INR).

    Supports:
    - Raw INR numbers or comma-formatted strings ("₹ 65,00,000", "6500000")
    - Lakh / Lac strings ("85 Lac", "₹ 72.5 Lakhs", "65 L") or price_unit="lakhs" (x 100,000)
    - Crore / Cr strings ("1.35 Cr", "₹ 2.1 Crores") or price_unit="crores" (x 10,000,000)
    """
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return np.nan

    unit_mode = price_unit.strip().lower()
    unit_multipliers = {
        "inr": 1.0,
        "rupees": 1.0,
        "lakh": 100_000.0,
        "lakhs": 100_000.0,
        "lac": 100_000.0,
        "lacs": 100_000.0,
        "crore": 10_000_000.0,
        "crores": 10_000_000.0,
        "cr": 10_000_000.0,
    }
    if unit_mode not in unit_multipliers and unit_mode != "auto":
        raise ValueError(f"Unsupported price_unit '{price_unit}'.")

    if isinstance(value, (int, float, np.number)):
        val = float(value)
        if val <= 0:
            return np.nan
        mult = unit_multipliers.get(unit_mode, 1.0)
        return round(val * mult, 2)

    text = str(value).strip()
    if not text:
        return np.nan
    low = text.lower()
    if any(tok in low for tok in ("request", "call", "nan", "none", "null", "tbd")):
        return np.nan

    # Strip currency symbols and commas
    cleaned = low.replace("₹", "").replace("inr", "").replace("rs.", "").replace("rs", "").replace(",", "").strip()

    explicit_mult: float | None = None
    for suffix, mult in (
        ("crores", 10_000_000.0),
        ("crore", 10_000_000.0),
        ("cr.", 10_000_000.0),
        ("cr", 10_000_000.0),
        ("lakhs", 100_000.0),
        ("lakh", 100_000.0),
        ("lacs", 100_000.0),
        ("lac", 100_000.0),
        (" l", 100_000.0),
    ):
        if cleaned.endswith(suffix):
            cleaned = cleaned[: -len(suffix)].strip()
            explicit_mult = mult
            break

    try:
        num = float(cleaned)
    except ValueError:
        return np.nan

    if num <= 0:
        return np.nan

    final_mult = explicit_mult if explicit_mult is not None else unit_multipliers.get(unit_mode, 1.0)
    return round(num * final_mult, 2)


def parse_bedrooms_bhk(value: Any) -> float:
    """Parse numeric bedroom counts or Indian BHK/RK strings ('3 BHK', '2 Bedroom', '1 RK')."""
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return np.nan
    if isinstance(value, (int, float, np.number)):
        val = float(value)
        return float(int(round(val))) if val > 0 else np.nan
    text = str(value).strip()
    if not text:
        return np.nan
    try:
        num = float(text)
        return float(int(round(num))) if num > 0 else np.nan
    except ValueError:
        pass
    m = _BHK_RE.search(text)
    if m:
        cnt = int(m.group(1))
        return float(cnt) if cnt > 0 else np.nan
    return np.nan


def normalize_locality_name(raw_locality: Any) -> str:
    """Clean whitespace, casing, and well-known spelling typos in Indian locality names."""
    if raw_locality is None or (isinstance(raw_locality, float) and np.isnan(raw_locality)):
        return ""
    cleaned = re.sub(r"\s+", " ", str(raw_locality).strip())
    if not cleaned or cleaned.lower() in {"nan", "none", "null"}:
        return ""
    mapped = LOCALITY_TYPO_MAP.get(cleaned.lower())
    if mapped:
        return mapped
    return cleaned.title() if cleaned.isupper() or cleaned.islower() else cleaned


def normalize_property_type(raw_type: Any) -> str | None:
    """Map heterogeneous residential building labels to canonical types; return None for Commercial."""
    if raw_type is None or (isinstance(raw_type, float) and np.isnan(raw_type)):
        return "Apartment"
    low = str(raw_type).strip().lower()
    if not low or low in {"nan", "none"}:
        return "Apartment"
    if "commercial" in low or "office" in low or "shop" in low or "warehouse" in low:
        return None
    if any(k in low for k in ("villa", "bungalow")):
        return "Villa"
    if any(k in low for k in ("independent", "individual", "house", "1fam", "plot  area", "plot area")):
        return "Independent House"
    if low == "plot" or low == "residential plot":
        return "Residential Plot"
    if any(k in low for k in ("penthouse", "duplex", "row house", "townhouse")):
        return "Duplex / Row House"
    # Note: In Kaggle Chennai Housing Sales, 'Others'/'Other' alongside 'House' & 'Commercial' represents Flats/Apartments
    return "Apartment"


def audit_and_prepare_indian_dataset(
    df: pd.DataFrame,
    *,
    default_city: str | None = None,
    region_id: str | None = None,
    price_unit: str = "auto",
    area_unit: str = "sqft",
    min_price_inr: float = 300_000.0,
    max_price_inr: float = 1_000_000_000.0,
    min_area_sqft: float = 150.0,
    max_area_sqft: float = 35_000.0,
    min_price_per_sqft_inr: float = 600.0,
    max_price_per_sqft_inr: float = 250_000.0,
    remove_ppsf_iqr_outliers: bool = True,
    drop_all_sentinel_9_rows: bool = True,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Audit raw Indian real estate DataFrame and produce a non-destructive canonical INR/sq.ft DataFrame."""
    raw_rows, raw_cols = int(df.shape[0]), int(df.shape[1])
    working = df.copy()

    # 1. Detect and drop post-transaction target leakage columns (e.g. REG_FEE, COMMIS)
    dropped_leakage_cols = [c for c in working.columns if c.strip().lower() in KNOWN_LEAKAGE_COLUMNS]
    if dropped_leakage_cols:
        working = working.drop(columns=dropped_leakage_cols)

    # 2. Drop exact row duplicates on raw frame
    exact_duplicates_removed = int(working.duplicated().sum())
    working = working.drop_duplicates().reset_index(drop=True)

    # 3. Extract Ruchi798 binary amenity flags (case-insensitive; 9 = sentinel missing / scraper-corrupted tail)
    present_ruchi_map = {
        c: RUCHI_AMENITY_FLAG_COLUMNS_LOWER[c.strip().lower()]
        for c in working.columns
        if c.strip().lower() in RUCHI_AMENITY_FLAG_COLUMNS_LOWER
    }
    present_ruchi_amenities = list(present_ruchi_map.keys())
    corrupted_sentinel_9_rows_removed = 0
    ruchi_sentinel_nines_replaced = 0
    synthesized_amenities: pd.Series | None = None
    synthesized_parking: pd.Series | None = None

    if present_ruchi_amenities:
        # In full Ruchi798 40-column city CSVs (>= 10 amenity columns), rows where ALL amenity flags == 9
        # suffer from documented web-scraper row-shift price misalignment (log-corr drops from ~0.88 to ~0.24).
        if drop_all_sentinel_9_rows and len(present_ruchi_amenities) >= 10:
            all_nines_mask = (working[present_ruchi_amenities] == 9).all(axis=1)
            corrupted_sentinel_9_rows_removed = int(all_nines_mask.sum())
            working = working.loc[~all_nines_mask].reset_index(drop=True)

        for col in present_ruchi_amenities:
            nines_mask = working[col] == 9
            ruchi_sentinel_nines_replaced += int(nines_mask.sum())
            working.loc[nines_mask, col] = np.nan

        def _row_amenities(row: pd.Series) -> str:
            tags = [
                label
                for col_key, label in present_ruchi_map.items()
                if pd.notna(row[col_key]) and float(row[col_key]) == 1.0
            ]
            return ",".join(tags)

        synthesized_amenities = working.apply(_row_amenities, axis=1)
        car_col = next((c for c in present_ruchi_amenities if c.strip().lower() == "carparking"), None)
        if car_col is not None:
            synthesized_parking = pd.to_numeric(working[car_col], errors="coerce").fillna(0.0).clip(0, 1)

    # 4. Harmonize column names case-insensitively (disambiguating 'AREA' as locality vs sq.ft!)
    rename_map: dict[str, str] = {}
    existing_lower = {c.strip().lower() for c in working.columns}
    for col in working.columns:
        low = col.strip().lower()
        if low == "area":
            # In Ruchi798 Metro, 'Area' is numeric sq.ft while 'Location' is locality;
            # In Chennai Housing Sales, 'AREA' is string locality while 'INT_SQFT' is sq.ft!
            if pd.api.types.is_numeric_dtype(working[col]) or "location" in existing_lower:
                rename_map[col] = "builtup_area_sqft"
            else:
                rename_map[col] = "locality"
        elif low in RAW_COLUMN_ALIASES:
            target = RAW_COLUMN_ALIASES[low]
            if target not in working.columns and target not in rename_map.values():
                rename_map[col] = target

    working = working.rename(columns=rename_map)

    # 5. Populate City, State & Region ID
    if "city" in working.columns:
        city_series = working["city"].fillna(default_city or "Unknown").astype(str).str.strip().str.title()
    elif default_city:
        city_series = pd.Series([default_city.strip().title()] * len(working), index=working.index)
    else:
        raise ValueError("Dataset lacks a 'city' column and no default_city was supplied.")

    city_series = city_series.replace({"Bangalore": "Bengaluru"})

    def _resolve_state(c: str) -> str:
        return CITY_TO_STATE_AND_REGION.get(c.lower(), ("India", "in_other"))[0]

    def _resolve_region(c: str) -> str:
        if region_id:
            return region_id
        return CITY_TO_STATE_AND_REGION.get(c.lower(), ("India", "in_other"))[1]

    # 6. Standardize Locality, Property Type (filtering Commercial), Area (sq.ft), Bedrooms, Bathrooms, Price (INR)
    if "locality" not in working.columns:
        raise ValueError("Dataset lacks a recognizable locality/location column.")
    if "builtup_area_sqft" not in working.columns:
        raise ValueError("Dataset lacks a recognizable built-up/total area column.")
    if "sale_price" not in working.columns:
        raise ValueError("Dataset lacks a recognizable sale_price/price column.")

    locality_clean = working["locality"].apply(normalize_locality_name)

    if "property_type" in working.columns:
        prop_type_clean = working["property_type"].apply(normalize_property_type)
    elif "property_type_hint" in working.columns:
        prop_type_clean = working["property_type_hint"].apply(normalize_property_type)
    else:
        prop_type_clean = pd.Series(["Apartment"] * len(working), index=working.index)

    non_residential_removed = int(prop_type_clean.isna().sum())

    area_sqft = working["builtup_area_sqft"].apply(lambda v: parse_area_to_sqft(v, default_unit=area_unit))
    invalid_area_count = int(area_sqft.isna().sum())

    # Auto-detect Lakhs vs INR if price_unit == 'auto'
    effective_price_unit = price_unit.strip().lower()
    if effective_price_unit == "auto":
        numeric_probe = pd.to_numeric(working["sale_price"], errors="coerce").dropna()
        numeric_probe = numeric_probe[numeric_probe > 0]
        if not numeric_probe.empty and float(numeric_probe.median()) < 5_000.0:
            # Median < 5,000 for Indian homes unambiguously indicates Lakhs (e.g. 65.0 = ₹65 Lakhs)
            effective_price_unit = "lakhs"
        else:
            effective_price_unit = "inr"

    price_inr = working["sale_price"].apply(lambda v: parse_price_to_inr(v, price_unit=effective_price_unit))
    invalid_price_count = int(price_inr.isna().sum())

    if "bedrooms" in working.columns:
        bedrooms_clean = working["bedrooms"].apply(parse_bedrooms_bhk)
    else:
        bedrooms_clean = pd.Series([np.nan] * len(working), index=working.index)

    if "bathrooms" in working.columns:
        bathrooms_clean = pd.to_numeric(working["bathrooms"], errors="coerce")
    else:
        # Impute missing bathroom column conservatively from bedrooms (standard 1..N heuristic)
        bathrooms_clean = bedrooms_clean.copy()

    # Parking normalization ('Yes'/'No'/'Noo' or integer counts)
    if "parking" in working.columns:
        def _parse_parking(v: Any) -> float:
            if pd.isna(v):
                return 0.0
            s = str(v).strip().lower()
            if s in {"yes", "y", "true", "covered", "open"}:
                return 1.0
            if s in {"no", "noo", "n", "false", "none"}:
                return 0.0
            try:
                return max(0.0, float(s))
            except ValueError:
                return 0.0

        parking_clean = working["parking"].apply(_parse_parking)
    elif synthesized_parking is not None:
        parking_clean = synthesized_parking
    else:
        parking_clean = pd.Series([0.0] * len(working), index=working.index)

    # Property age from year_built / DATE_BUILD / transaction_date
    current_year = float(pd.Timestamp.now("UTC").year)
    if "property_age" in working.columns:
        age_clean = pd.to_numeric(working["property_age"], errors="coerce").clip(lower=0.0, upper=150.0)
    elif "year_built_or_date" in working.columns:
        dt_build = pd.to_datetime(working["year_built_or_date"], errors="coerce", dayfirst=True)
        dt_sale = (
            pd.to_datetime(working["transaction_date"], errors="coerce", dayfirst=True)
            if "transaction_date" in working.columns
            else pd.Series([pd.NaT] * len(working), index=working.index)
        )
        ref_year = dt_sale.dt.year.fillna(current_year)
        age_clean = (ref_year - dt_build.dt.year).clip(lower=0.0, upper=150.0)
    elif "year_built" in working.columns:
        yb = pd.to_numeric(working["year_built"], errors="coerce")
        age_clean = (current_year - yb).clip(lower=0.0, upper=150.0)
    else:
        age_clean = pd.Series([np.nan] * len(working), index=working.index)

    land_sqft = (
        working["land_area_sqft"].apply(lambda v: parse_area_to_sqft(v, default_unit=area_unit))
        if "land_area_sqft" in working.columns
        else area_sqft.copy()
    )
    land_sqft = land_sqft.fillna(area_sqft)

    canonical = pd.DataFrame(
        {
            "region_id": city_series.apply(_resolve_region),
            "city": city_series,
            "state": (
                working["state"].astype(str).str.strip()
                if "state" in working.columns
                else city_series.apply(_resolve_state)
            ),
            "locality": locality_clean,
            "postal_code": working["postal_code"].astype(str).str.strip() if "postal_code" in working.columns else None,
            "latitude": pd.to_numeric(working["latitude"], errors="coerce") if "latitude" in working.columns else np.nan,
            "longitude": pd.to_numeric(working["longitude"], errors="coerce") if "longitude" in working.columns else np.nan,
            "property_type": prop_type_clean,
            "builtup_area_sqft": area_sqft,
            "land_area_sqft": land_sqft,
            "bedrooms": bedrooms_clean,
            "bathrooms": bathrooms_clean,
            "balconies": pd.to_numeric(working["balconies"], errors="coerce") if "balconies" in working.columns else np.nan,
            "floors": pd.to_numeric(working["floors"], errors="coerce") if "floors" in working.columns else np.nan,
            "property_age": age_clean,
            "construction_quality": (
                pd.to_numeric(working["construction_quality"], errors="coerce")
                if "construction_quality" in working.columns
                else np.nan
            ),
            "parking": parking_clean,
            "resale": pd.to_numeric(working["Resale"], errors="coerce") if "Resale" in working.columns else np.nan,
            "furnishing": working["furnishing"].astype(str).str.strip() if "furnishing" in working.columns else None,
            "amenities": (
                working["amenities"].fillna("").astype(str)
                if "amenities" in working.columns
                else (synthesized_amenities if synthesized_amenities is not None else "")
            ),
            "transaction_date": (
                pd.to_datetime(working["transaction_date"], errors="coerce", dayfirst=True).dt.strftime("%Y-%m-%d")
                if "transaction_date" in working.columns
                else None
            ),
            "currency_code": "INR",
            "sale_price": price_inr,
        }
    )

    # 7. Filter non-residential, missing core fields, and domain bounds
    valid_mask = (
        canonical["property_type"].notna()
        & (canonical["locality"] != "")
        & canonical["builtup_area_sqft"].between(min_area_sqft, max_area_sqft)
        & canonical["sale_price"].between(min_price_inr, max_price_inr)
    )
    after_core_bounds = canonical[valid_mask].copy()
    bounds_rejected = int(len(canonical) - len(after_core_bounds))

    # Impute missing bedrooms/bathrooms conservatively before structural plausibility checks
    med_beds = float(after_core_bounds["bedrooms"].median()) if after_core_bounds["bedrooms"].notna().any() else 2.0
    after_core_bounds["bedrooms"] = after_core_bounds["bedrooms"].fillna(med_beds).round().astype(int)
    after_core_bounds["bathrooms"] = (
        after_core_bounds["bathrooms"].fillna(after_core_bounds["bedrooms"]).round().astype(int)
    )

    # Structural plausibility filter (>= 120 sq.ft per bedroom; bathrooms <= bedrooms + 3; bedrooms 1..15)
    plausible_mask = (
        after_core_bounds["bedrooms"].between(1, 15)
        & after_core_bounds["bathrooms"].between(1, 18)
        & ((after_core_bounds["builtup_area_sqft"] / after_core_bounds["bedrooms"]) >= 120.0)
        & (after_core_bounds["bathrooms"] <= (after_core_bounds["bedrooms"] + 3))
    )
    structural_outliers_removed = int((~plausible_mask).sum())
    after_struct = after_core_bounds[plausible_mask].copy()

    # Price-per-sq.ft calculation & hard bounds
    after_struct["price_per_sqft_inr"] = (
        after_struct["sale_price"] / after_struct["builtup_area_sqft"]
    ).round(2)
    ppsf_bound_mask = after_struct["price_per_sqft_inr"].between(min_price_per_sqft_inr, max_price_per_sqft_inr)
    extreme_ppsf_removed = int((~ppsf_bound_mask).sum())
    after_ppsf = after_struct[ppsf_bound_mask].copy()

    # City-stratified IQR outlier removal on log(price_per_sqft_inr) (2.5 * IQR fence to preserve luxury homes while removing data entry errors)
    iqr_outliers_removed = 0
    if remove_ppsf_iqr_outliers and len(after_ppsf) >= 20:
        keep_indices: list[int] = []
        for _, grp in after_ppsf.groupby("city"):
            if len(grp) < 10:
                keep_indices.extend(grp.index.tolist())
                continue
            log_p = np.log1p(grp["price_per_sqft_inr"])
            q1, q3 = float(log_p.quantile(0.25)), float(log_p.quantile(0.75))
            iqr = q3 - q1
            if iqr <= 0:
                keep_indices.extend(grp.index.tolist())
                continue
            fence_mask = (log_p >= (q1 - 2.5 * iqr)) & (log_p <= (q3 + 2.5 * iqr))
            keep_indices.extend(grp[fence_mask].index.tolist())
        iqr_outliers_removed = int(len(after_ppsf) - len(keep_indices))
        after_ppsf = after_ppsf.loc[sorted(keep_indices)].copy()

    # Semantic duplicate removal across canonical property attributes
    dedup_subset = ["city", "locality", "property_type", "builtup_area_sqft", "bedrooms", "bathrooms", "sale_price"]
    semantic_dups_removed = int(after_ppsf.duplicated(subset=dedup_subset).sum())
    deduped_df = after_ppsf.drop_duplicates(subset=dedup_subset).reset_index(drop=True)
    ppsf_summary = (
        {
            "min": round(float(deduped_df["price_per_sqft_inr"].min()), 2),
            "median": round(float(deduped_df["price_per_sqft_inr"].median()), 2),
            "mean": round(float(deduped_df["price_per_sqft_inr"].mean()), 2),
            "max": round(float(deduped_df["price_per_sqft_inr"].max()), 2),
        }
        if not deduped_df.empty
        else {}
    )
    # Exclude price_per_sqft_inr from exported training columns to guarantee zero target leakage
    final_df = deduped_df.reindex(columns=list(INDIAN_CANONICAL_COLUMNS))

    audit_report: dict[str, Any] = {
        "raw_rows": raw_rows,
        "raw_columns": raw_cols,
        "clean_rows": int(len(final_df)),
        "clean_columns": int(final_df.shape[1]),
        "retention_pct": round(float(len(final_df) / raw_rows * 100.0), 2) if raw_rows else 0.0,
        "detected_price_unit": effective_price_unit,
        "dropped_leakage_columns": dropped_leakage_cols,
        "exact_duplicates_removed": exact_duplicates_removed,
        "corrupted_sentinel_9_rows_removed": corrupted_sentinel_9_rows_removed,
        "semantic_duplicates_removed": semantic_dups_removed,
        "ruchi_sentinel_9_replaced": ruchi_sentinel_nines_replaced,
        "non_residential_removed": non_residential_removed,
        "invalid_area_values": invalid_area_count,
        "invalid_price_values": invalid_price_count,
        "core_bounds_rejected": bounds_rejected,
        "structural_outliers_removed": structural_outliers_removed,
        "extreme_ppsf_removed": extreme_ppsf_removed,
        "iqr_ppsf_outliers_removed": iqr_outliers_removed,
        "cities": sorted(final_df["city"].dropna().unique().tolist()),
        "unique_localities": int(final_df["locality"].nunique()),
        "price_per_sqft_inr_summary": ppsf_summary,
        "price_inr_summary": (
            {
                "min": round(float(final_df["sale_price"].min()), 2),
                "median": round(float(final_df["sale_price"].median()), 2),
                "mean": round(float(final_df["sale_price"].mean()), 2),
                "max": round(float(final_df["sale_price"].max()), 2),
            }
            if not final_df.empty
            else {}
        ),
    }
    return final_df, audit_report


def prepare_indian_csv_file(
    input_csv: Path,
    output_csv: Path,
    audit_json: Path | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    """Read an authorized raw Indian CSV without modifying it and save a cleaned canonical INR/sq.ft copy."""
    src = Path(input_csv).resolve()
    dst = Path(output_csv).resolve()
    if not src.exists():
        raise FileNotFoundError(f"Source Indian dataset CSV not found: {src}")
    if src == dst:
        raise ValueError("Refusing to overwrite original raw CSV; output_csv must be a separate path.")

    raw_df = pd.read_csv(src)
    clean_df, report = audit_and_prepare_indian_dataset(raw_df, **kwargs)
    dst.parent.mkdir(parents=True, exist_ok=True)
    clean_df.to_csv(dst, index=False)
    report["source_csv"] = str(src)
    report["cleaned_csv"] = str(dst)

    if audit_json is not None:
        audit_path = Path(audit_json).resolve()
        audit_path.parent.mkdir(parents=True, exist_ok=True)
        audit_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        report["audit_json"] = str(audit_path)

    return report


def combine_prepared_indian_datasets(
    frames: list[pd.DataFrame],
    output_csv: Path | None = None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Combine multiple canonical Indian DataFrames while preventing cross-dataset duplicate property rows."""
    valid_frames = [f.reindex(columns=list(INDIAN_CANONICAL_COLUMNS)) for f in frames if not f.empty]
    if not valid_frames:
        empty = pd.DataFrame(columns=list(INDIAN_CANONICAL_COLUMNS))
        return empty, {"input_rows": 0, "cross_dataset_duplicates_removed": 0, "combined_rows": 0, "city_counts": {}}

    concat_df = pd.concat(valid_frames, ignore_index=True)
    input_rows = int(len(concat_df))

    # Deduplicate across city + normalized lower locality + property_type + rounded area + bedrooms + rounded INR price
    dedup_key = pd.DataFrame(
        {
            "city": concat_df["city"].astype(str).str.strip().str.lower(),
            "locality": concat_df["locality"].astype(str).str.strip().str.lower(),
            "property_type": concat_df["property_type"].astype(str).str.strip().str.lower(),
            "area_round": pd.to_numeric(concat_df["builtup_area_sqft"], errors="coerce").round(0),
            "bedrooms": pd.to_numeric(concat_df["bedrooms"], errors="coerce").round(0),
            "price_round": (pd.to_numeric(concat_df["sale_price"], errors="coerce") / 1000.0).round(0),
        }
    )
    dup_mask = dedup_key.duplicated(keep="first")
    cross_dups = int(dup_mask.sum())
    combined = concat_df.loc[~dup_mask].reset_index(drop=True)

    if output_csv is not None:
        out_path = Path(output_csv).resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        combined.to_csv(out_path, index=False)

    city_counts = {str(k): int(v) for k, v in combined["city"].value_counts().to_dict().items()}
    region_counts = {str(k): int(v) for k, v in combined["region_id"].value_counts().to_dict().items()}
    return combined, {
        "input_rows": input_rows,
        "cross_dataset_duplicates_removed": cross_dups,
        "combined_rows": int(len(combined)),
        "city_counts": city_counts,
        "region_counts": region_counts,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Audit and clean an authorized Indian real estate CSV into EstateML canonical INR/sq.ft format."
    )
    parser.add_argument("--input", type=Path, required=True, help="Path to raw Indian real estate CSV")
    parser.add_argument("--output", type=Path, required=True, help="Destination path for cleaned canonical CSV")
    parser.add_argument("--audit-out", type=Path, default=None, help="Optional JSON path for data-quality report")
    parser.add_argument("--city", type=str, default=None, help="Default city name when CSV is single-city")
    parser.add_argument("--region", type=str, default=None, help="Optional EstateML region_id override")
    parser.add_argument("--price-unit", type=str, default="auto", choices=["auto", "inr", "lakhs", "crores"])
    parser.add_argument("--area-unit", type=str, default="sqft")
    args = parser.parse_args()

    summary = prepare_indian_csv_file(
        input_csv=args.input,
        output_csv=args.output,
        audit_json=args.audit_out,
        default_city=args.city,
        region_id=args.region,
        price_unit=args.price_unit,
        area_unit=args.area_unit,
    )
    print(json.dumps(summary, indent=2))
