"""Automated tests for Step 3.1 Indian real estate schema, INR/sq.ft unit conversion, and data-quality cleaning."""

from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.indian_data_preparation import (
    INDIAN_CANONICAL_COLUMNS,
    RUCHI_AMENITY_FLAG_COLUMNS_LOWER,
    audit_and_prepare_indian_dataset,
    combine_prepared_indian_datasets,
    normalize_locality_name,
    parse_area_to_sqft,
    parse_bedrooms_bhk,
    parse_price_to_inr,
    prepare_indian_csv_file,
)


def test_indian_area_unit_conversions_to_sqft():
    """Verify conversion of Tamil Nadu & pan-India area units (Sq.Ft, Sq.M, Sq.Yards/Gaj, Cent, Ground, Guntha, Perch, Acre, ranges)."""
    assert parse_area_to_sqft(1450) == 1450.0
    assert parse_area_to_sqft("1,800 sq.ft") == 1800.0
    assert parse_area_to_sqft("2100 - 2850") == 2475.0
    assert pytest.approx(parse_area_to_sqft("100 Sq. Meter"), rel=1e-4) == 1076.39
    assert parse_area_to_sqft("200 Sq. Yards") == 1800.0
    assert parse_area_to_sqft("100 Gaj") == 900.0
    assert parse_area_to_sqft("5 Cents") == 2178.0  # 5 * 435.6 sq.ft (Salem / Coimbatore standard)
    assert parse_area_to_sqft("1.5 Grounds") == 3600.0  # 1.5 * 2400 sq.ft (Chennai standard)
    assert parse_area_to_sqft("2 Guntha") == 2178.0
    assert parse_area_to_sqft("4 Perch") == 1089.0
    assert parse_area_to_sqft("0.5 Acres") == 21780.0
    assert np.isnan(parse_area_to_sqft(-200))
    assert np.isnan(parse_area_to_sqft("invalid"))


def test_indian_price_conversions_to_exact_inr():
    """Verify conversion of Lakhs, Crores, ₹-formatted strings, and invalid 'Price on Request' strings to INR."""
    assert parse_price_to_inr(7500000, price_unit="inr") == 7_500_000.0
    assert parse_price_to_inr(85.5, price_unit="lakhs") == 8_550_000.0
    assert parse_price_to_inr(1.25, price_unit="crores") == 12_500_000.0
    assert parse_price_to_inr("₹ 92.4 Lac") == 9_240_000.0
    assert parse_price_to_inr("₹ 1.40 Cr") == 14_000_000.0
    assert parse_price_to_inr("Rs. 64,50,000") == 6_450_000.0
    assert np.isnan(parse_price_to_inr("Price on Request"))
    assert np.isnan(parse_price_to_inr(-50))


def test_bhk_and_chennai_locality_typo_normalization():
    """Verify BHK string parsing and canonicalization of common Chennai dataset spelling errors."""
    assert parse_bedrooms_bhk("3 BHK") == 3.0
    assert parse_bedrooms_bhk("4 Bedroom") == 4.0
    assert parse_bedrooms_bhk("1 RK") == 1.0
    assert np.isnan(parse_bedrooms_bhk("Studio"))

    assert normalize_locality_name("Chrmpet") == "Chromepet"
    assert normalize_locality_name("Chrompt") == "Chromepet"
    assert normalize_locality_name("KKNagar") == "K.K. Nagar"
    assert normalize_locality_name("Ana Nagar") == "Anna Nagar"
    assert normalize_locality_name("Velchery") == "Velachery"
    assert normalize_locality_name("Karapakam") == "Karapakkam"


def test_chennai_schema_leakage_removal_commercial_filter_and_non_destructive_save(tmp_path: Path):
    """Verify Chennai-format ingestion drops REG_FEE/COMMIS leakage, removes Commercial rows, fixes typos, and leaves source CSV untouched."""
    raw_rows = [
        {
            "PRT_ID": "P001",
            "AREA": "Chrmpet",
            "INT_SQFT": 1200,
            "DATE_SALE": "15-05-2019",
            "N_BEDROOM": 2,
            "N_BATHROOM": 2,
            "PARK_FACIL": "Yes",
            "DATE_BUILD": "10-05-2012",
            "BUILDTYPE": "Others",
            "QS_OVERALL": 3.8,
            "REG_FEE": 280000,
            "COMMIS": 95000,
            "SALES_PRICE": 7200000,
        },
        {
            "PRT_ID": "P002",
            "AREA": "Ana Nagar",
            "INT_SQFT": 1850,
            "DATE_SALE": "20-08-2020",
            "N_BEDROOM": 3,
            "N_BATHROOM": 3,
            "PARK_FACIL": "Noo",
            "DATE_BUILD": "15-03-2015",
            "BUILDTYPE": "House",
            "QS_OVERALL": 4.2,
            "REG_FEE": 490000,
            "COMMIS": 160000,
            "SALES_PRICE": 14500000,
        },
        # Duplicate of P001 (different PRT_ID but identical canonical property attributes -> semantic duplicate)
        {
            "PRT_ID": "P001",
            "AREA": "Chrmpet",
            "INT_SQFT": 1200,
            "DATE_SALE": "15-05-2019",
            "N_BEDROOM": 2,
            "N_BATHROOM": 2,
            "PARK_FACIL": "Yes",
            "DATE_BUILD": "10-05-2012",
            "BUILDTYPE": "Others",
            "QS_OVERALL": 3.8,
            "REG_FEE": 280000,
            "COMMIS": 95000,
            "SALES_PRICE": 7200000,
        },
        # Commercial building -> must be excluded from residential valuation dataset
        {
            "PRT_ID": "P003",
            "AREA": "T Nagar",
            "INT_SQFT": 2400,
            "DATE_SALE": "11-01-2021",
            "N_BEDROOM": 2,
            "N_BATHROOM": 2,
            "PARK_FACIL": "Yes",
            "DATE_BUILD": "01-01-2010",
            "BUILDTYPE": "Commercial",
            "QS_OVERALL": 4.0,
            "REG_FEE": 800000,
            "COMMIS": 250000,
            "SALES_PRICE": 28000000,
        },
    ]
    src_csv = tmp_path / "raw_chennai_sample.csv"
    out_csv = tmp_path / "processed" / "clean_chennai.csv"
    pd.DataFrame(raw_rows).to_csv(src_csv, index=False)
    before_sha = hashlib.sha256(src_csv.read_bytes()).hexdigest()

    # Refuses to overwrite original source CSV
    with pytest.raises(ValueError, match="Refusing to overwrite"):
        prepare_indian_csv_file(src_csv, src_csv, default_city="Chennai")

    report = prepare_indian_csv_file(
        input_csv=src_csv,
        output_csv=out_csv,
        default_city="Chennai",
        remove_ppsf_iqr_outliers=False,
    )
    after_sha = hashlib.sha256(src_csv.read_bytes()).hexdigest()
    assert before_sha == after_sha, "Source raw CSV must never be modified"

    assert set(report["dropped_leakage_columns"]) == {"REG_FEE", "COMMIS"}
    assert report["exact_duplicates_removed"] == 1
    assert report["non_residential_removed"] == 1
    assert report["clean_rows"] == 2

    cleaned = pd.read_csv(out_csv)
    assert list(cleaned.columns) == list(INDIAN_CANONICAL_COLUMNS)
    assert "price_per_sqft_inr" not in cleaned.columns, "Target-derived PPSF must not remain in training columns"
    assert set(cleaned["locality"]) == {"Chromepet", "Anna Nagar"}
    assert set(cleaned["region_id"]) == {"in_tn_chennai"}
    assert set(cleaned["currency_code"]) == {"INR"}

    # Confirm direct compatibility with EstateML regional pipeline validator
    from src.regional_pipeline import normalize_and_validate_regional_df

    validated_for_ml = normalize_and_validate_regional_df(cleaned, region_id="in_tn_chennai", min_rows=2)
    assert len(validated_for_ml) == 2


def test_bengaluru_lakhs_and_ruchi_metro_sentinel_9_cleaning():
    """Verify auto-detection of Lakhs in Bengaluru-style data and sentinel-9 decoding in Ruchi798 Metro data."""
    # 1. Bengaluru-style frame (price in Lakhs, mixed units & BHK strings, structural outlier)
    blr_df = pd.DataFrame(
        [
            {"location": "Whitefield", "size": "3 BHK", "total_sqft": "1600 - 1800", "bath": 3, "price": 95.0},
            {"location": "Sarjapur Road", "size": "2 Bedroom", "total_sqft": "110 Sq. Meter", "bath": 2, "price": 68.5},
            # Implausible 8 BHK in 400 sq.ft -> structural outlier rejected
            {"location": "Electronic City", "size": "8 BHK", "total_sqft": "400", "bath": 8, "price": 45.0},
        ]
    )
    clean_blr, rep_blr = audit_and_prepare_indian_dataset(
        blr_df, default_city="Bangalore", price_unit="auto", remove_ppsf_iqr_outliers=False
    )
    assert rep_blr["detected_price_unit"] == "lakhs"
    assert rep_blr["structural_outliers_removed"] == 1
    assert len(clean_blr) == 2
    assert clean_blr.iloc[0]["city"] == "Bengaluru"
    assert clean_blr.iloc[0]["sale_price"] == 9_500_000.0
    assert clean_blr.iloc[0]["builtup_area_sqft"] == 1700.0

    # 2. Ruchi798 Metro-style frame (Area numeric, Location string, sentinel 9 in amenity columns)
    metro_df = pd.DataFrame(
        [
            {
                "Price": 8500000,
                "Area": 1350,
                "Location": "Velachery",
                "No. of Bedrooms": 3,
                "Resale": 0,
                "Gymnasium": 1,
                "LiftAvailable": 1,
                "CarParking": 9,  # Sentinel 9 = Not Mentioned -> replaced with NaN, not counted as 9 cars!
                "SwimmingPool": 9,
            }
        ]
    )
    clean_metro, rep_metro = audit_and_prepare_indian_dataset(
        metro_df, default_city="Chennai", price_unit="inr", remove_ppsf_iqr_outliers=False
    )
    assert rep_metro["ruchi_sentinel_9_replaced"] == 2
    assert len(clean_metro) == 1
    assert clean_metro.iloc[0]["parking"] == 0.0
    assert clean_metro.iloc[0]["amenities"] == "Gymnasium,Lift"


def test_ruchi_full_35_column_corrupted_sentinel_9_quarantine():
    """In full Ruchi798 40-column city files, rows where all 35 amenity flags == 9 must be quarantined."""
    all_amenity_cols = list(RUCHI_AMENITY_FLAG_COLUMNS_LOWER.keys())
    valid_row = {
        "Price": 6800000,
        "Area": 1250,
        "Location": "Anna Nagar",
        "No. of Bedrooms": 3,
        "Resale": 0,
        **{c: 1 if c in ("gymnasium", "wifi", "gasconnection", "carparking") else 0 for c in all_amenity_cols},
    }
    corrupted_tail_row = {
        "Price": 22000000,
        "Area": 720,
        "Location": "Perumbakkam",
        "No. of Bedrooms": 2,
        "Resale": 1,
        **{c: 9 for c in all_amenity_cols},
    }
    df = pd.DataFrame([valid_row, corrupted_tail_row])
    cleaned, rep = audit_and_prepare_indian_dataset(
        df, default_city="Chennai", price_unit="inr", remove_ppsf_iqr_outliers=False
    )
    assert rep["corrupted_sentinel_9_rows_removed"] == 1
    assert len(cleaned) == 1
    assert "Piped Gas" in cleaned.iloc[0]["amenities"]
    assert "WiFi" in cleaned.iloc[0]["amenities"]
    assert cleaned.iloc[0]["parking"] == 1.0


def test_cross_dataset_combination_prevents_duplicates_and_keeps_cities_identifiable():
    """Combining overlapping Bengaluru & Chennai frames must deduplicate listings and preserve distinct city/region tags."""
    chennai_df, _ = audit_and_prepare_indian_dataset(
        pd.DataFrame([{"Location": "Adyar", "Area": 1400, "No. of Bedrooms": 3, "Price": 12500000}]),
        default_city="Chennai",
        region_id="in_tn_chennai",
        price_unit="inr",
        remove_ppsf_iqr_outliers=False,
    )
    blr_primary, _ = audit_and_prepare_indian_dataset(
        pd.DataFrame([{"Location": "Whitefield", "Area": 1500, "No. of Bedrooms": 3, "Price": 9500000}]),
        default_city="Bengaluru",
        region_id="in_other",
        price_unit="inr",
        remove_ppsf_iqr_outliers=False,
    )
    # Same Whitefield listing expressed in Lakhs in supplemental Bengaluru dataset -> must deduplicate!
    blr_supp, _ = audit_and_prepare_indian_dataset(
        pd.DataFrame(
            [
                {"location": "Whitefield", "size": "3 BHK", "total_sqft": "1500", "bath": 3, "price": 95.0},
                {"location": "Indiranagar", "size": "2 BHK", "total_sqft": "1200", "bath": 2, "price": 110.0},
            ]
        ),
        default_city="Bangalore",
        region_id="in_other",
        price_unit="auto",
        remove_ppsf_iqr_outliers=False,
    )

    combined, rep = combine_prepared_indian_datasets([chennai_df, blr_primary, blr_supp])
    assert rep["input_rows"] == 4
    assert rep["cross_dataset_duplicates_removed"] == 1
    assert rep["combined_rows"] == 3
    assert rep["city_counts"] == {"Bengaluru": 2, "Chennai": 1}
    assert rep["region_counts"] == {"in_other": 2, "in_tn_chennai": 1}
    assert not combined["city"].str.lower().isin(["salem", "coimbatore"]).any()


def test_acquired_real_cc0_datasets_manifest_checksums_and_regional_pipeline_compatibility():
    """Validate acquired CC0 raw files, SHA-256 checksums, cleaned outputs, and warning-free regional_pipeline compatibility."""
    import json
    import warnings

    from config import Config
    from src.regional_pipeline import build_regional_preprocessor, normalize_and_validate_regional_df

    manifest_path = Config.DATA_PROCESSED_DIR / "indian" / "dataset_preparation_manifest.json"
    assert manifest_path.exists(), "Dataset preparation manifest missing"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    # 1. Verify raw file checksums remain intact and non-destructively stored
    for rel_path, expected_sha in manifest["raw_file_sha256"].items():
        raw_file = Config.BASE_DIR / rel_path
        assert raw_file.exists(), f"Missing raw dataset file: {rel_path}"
        actual_sha = hashlib.sha256(raw_file.read_bytes()).hexdigest()
        assert actual_sha == expected_sha, f"Raw file checksum mismatch for {rel_path}"

    # 2. Verify Chennai and Bengaluru cleaned datasets exist and stay separately identifiable
    chennai_csv = Config.DATA_PROCESSED_DIR / "indian" / "chennai_clean.csv"
    bengaluru_csv = Config.DATA_PROCESSED_DIR / "indian" / "bengaluru_clean.csv"
    all_india_csv = Config.DATA_PROCESSED_DIR / "indian" / "india_all_cities_clean.csv"
    assert chennai_csv.exists() and bengaluru_csv.exists() and all_india_csv.exists()

    chennai_df = pd.read_csv(chennai_csv)
    bengaluru_df = pd.read_csv(bengaluru_csv)
    all_india_df = pd.read_csv(all_india_csv)

    assert set(chennai_df["city"]) == {"Chennai"}
    assert set(chennai_df["region_id"]) == {"in_tn_chennai"}
    assert len(chennai_df) >= 1000

    assert set(bengaluru_df["city"]) == {"Bengaluru"}
    assert set(bengaluru_df["region_id"]) == {"in_other"}
    assert len(bengaluru_df) >= 10000

    # Zero fabricated Salem or Coimbatore rows
    assert not all_india_df["city"].str.lower().isin(["salem", "coimbatore"]).any()
    assert "price_per_sqft_inr" not in all_india_df.columns

    # 3. Verify warning-free compatibility with regional_pipeline.py
    val_chennai = normalize_and_validate_regional_df(chennai_df, region_id="in_tn_chennai", min_rows=500)
    X_ch = val_chennai.drop(columns=["sale_price"])
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        prep_ch = build_regional_preprocessor(X_ch, 13.0827, 80.2707)
        mat_ch = prep_ch.fit_transform(X_ch)
        imputer_warnings = [w for w in caught if "Skipping features without any observed values" in str(w.message)]
        assert imputer_warnings == [], f"Unexpected SimpleImputer warnings: {imputer_warnings}"
    assert not np.isnan(mat_ch).any()
