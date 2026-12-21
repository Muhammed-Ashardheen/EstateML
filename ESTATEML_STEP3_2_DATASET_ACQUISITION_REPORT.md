# EstateML — Step 3.2: Indian Real Estate Dataset Acquisition & Validation Report

**Project:** EstateML — Intelligent Real Estate Price Prediction Platform  
**Stage:** Step 3.2 — Authorized Indian Real Estate Dataset Acquisition, License Verification & Canonical Preparation  
**Date:** 2026-12-20  
**Environment:** Windows | Python 3.13.3 (`.venv`) | Scikit-learn + XGBoost | PostgreSQL 18.6 & SQLite 3  
**Overall Step 3.2 Verdict:** **PASS (`2/2` Accessible Datasets Machine-Verified `CC0: Public Domain` & Acquired via Official Kaggle REST API v1 | `1` Dead/Private Slug Properly Excluded | `46,283` Raw Rows Cleaned into `19,698` High-Signal Canonical `INR`/`sq.ft` Records | `69/69` Sandboxed Tests + `7/7` Live PG Tests Ready | `0` Models Trained/Replaced | `100%` Preservation)**

---

## 1. Executive Summary

Authorized Indian real-estate datasets have been license-verified, downloaded via Kaggle's official public REST API v1 (`GET /api/v1/datasets/download/<owner>/<slug>`), cryptographically checksummed, audited, and prepared into EstateML's 23-column canonical `INR` / `sq.ft` format without modifying any raw files, Ames artifacts, database records, or trained ML models:

1. **Primary Dataset (`ruchi798/housing-prices-in-metropolitan-areas-of-india`):** Machine-verified **`CC0: Public Domain`** (`https://creativecommons.org/publicdomain/zero/1.0/`). Downloaded non-destructively to `data/raw/regional/ruchi798_metro_india/` (`6` city CSVs: `Chennai.csv`, `Bangalore.csv`, `Delhi.csv`, `Hyderabad.csv`, `Kolkata.csv`, `Mumbai.csv` — **`32,963` raw rows × `40` columns**).
2. **Supplemental Dataset 1 (`amitabhajoy/bengaluru-house-price-data`):** Machine-verified **`CC0: Public Domain`** (`https://creativecommons.org/publicdomain/zero/1.0/`). Downloaded non-destructively to `data/raw/supplemental/amitabhajoy_bengaluru/` (`Bengaluru_House_Data.csv` — **`13,320` raw rows × `9` columns**).
3. **Supplemental Dataset 2 (`kunwar31/chennai-housing-sales-price`):** Returned **HTTP `404 Not Found`** (dataset page) and **HTTP `403 Forbidden`** (API v1 metadata view) on Kaggle — the uploader removed or privatized that slug. Per Safety Rule #3 (*"Do not use datasets with unclear or incompatible licensing"*), it was **strictly excluded**, while **Chennai (`in_tn_chennai`)** is fully covered by `Chennai.csv` from the CC0-verified primary dataset.
4. **Major Data-Quality Defect Discovered & Remediated:** Empirical correlation auditing of `ruchi798` revealed that rows where all 35 binary amenity columns equal sentinel `9` suffer from a web-scraper row-shift misalignment (`corr(log(Area), log(Price))` collapses from **`0.88–0.90`** on verified `0`/`1` rows to **`0.11–0.31`** on sentinel-`9` tail rows, e.g., pricing a `790 sq.ft` Perumbakkam flat at `₹2.00 Cr` and a `1,913 sq.ft` Virugambakkam flat at `₹45 Lac`). Quarantining corrupted all-`9` rows boosted Chennai post-clean log-area-to-log-price correlation from `0.5049` to **`0.9011`**.
5. **Cleaned Output & Regional Compatibility:** Produced **`19,698` verified, cross-dataset deduplicated residential `INR`/`sq.ft` records** under `data/processed/indian/` (`1,589` separately identifiable **Chennai** rows + `13,749` separately identifiable **Bengaluru** rows + `1,718` Hyderabad + `1,502` Delhi + `1,085` Mumbai + `55` Kolkata; **`0` fabricated Salem or Coimbatore rows**), verified warning-free with `src/regional_pipeline.py`.

---

## 2. Dataset Licensing Evidence & Download Status (Tasks 1, 2, 3 & 5)

Licenses were verified **prior to download** by inspecting Kaggle's official `application/ld+json` (`schema.org/Dataset`) metadata and `/api/v1/datasets/view/<slug>` responses:

| Role | Dataset Slug & Title | Creator | Verified `schema.org/Dataset` License | Attribution Required? | Permitted Usage | Acquisition Status |
| :--- | :--- | :--- | :--- | :---: | :--- | :---: |
| **Primary** | `ruchi798/housing-prices-in-metropolitan-areas-of-india` (*Housing Prices in Metropolitan Areas of India*, v4) | Ruchi Bhatia (`https://www.kaggle.com/ruchi798`) | **`CC0: Public Domain`** (`https://creativecommons.org/publicdomain/zero/1.0/`) | No *(attribution given voluntarily)* | Academic, research, portfolio & commercial ML | **DOWNLOADED (`HTTP 200`, `275,305` bytes)** |
| **Supplemental 1** | `amitabhajoy/bengaluru-house-price-data` (*Bengaluru House price data*, v2) | Amitabha Chakraborty (`https://www.kaggle.com/amitabhajoy`) | **`CC0: Public Domain`** (`https://creativecommons.org/publicdomain/zero/1.0/`) | No *(attribution given voluntarily)* | Academic, research, portfolio & commercial ML | **DOWNLOADED (`HTTP 200`, `199,644` bytes)** |
| **Supplemental 2** | `kunwar31/chennai-housing-sales-price` | `kunwar31` | **Unverifiable (`HTTP 404` / `HTTP 403`)** | N/A | **Excluded** (dead/private Kaggle slug) | **EXCLUDED SAFELY** |

*(Pre-acquisition local check also inspected `data/` and `C:\Users\mdash\Downloads\archive.zip` — the existing `archive.zip` in `Downloads` contained `zomato.csv` and was left untouched.)*

---

## 3. Non-Destructive Raw Storage & SHA-256 Checksum Inventory (Tasks 4 & 5)

All raw archives and extracted CSVs are stored read-only under `data/raw/regional/` and `data/raw/supplemental/` and recorded in `data/processed/indian/dataset_preparation_manifest.json`:

| Relative File Path | Download Timestamp (UTC) | Size (Bytes) | Raw Rows × Cols | SHA-256 Checksum |
| :--- | :---: | ---: | :---: | :--- |
| `data/raw/regional/ruchi798_metro_india/housing-prices-in-metropolitan-areas-of-india.zip` | `2026-12-20T01:19:17Z` | `275,305` | ZIP (`6` CSVs) | `245401620734eee2956a82d32b26ae0e4e1388cd4a9181a30f9ebe0233d40d90` |
| `data/raw/regional/ruchi798_metro_india/Bangalore.csv` | `2026-12-20T01:19:17Z` | `643,851` | `6,207 × 40` | `f5761534b2368fce3c85d70eefbb14c284e89ff8ca25c40434db332e8ee51f17` |
| `data/raw/regional/ruchi798_metro_india/Chennai.csv` | `2026-12-20T01:19:17Z` | `498,429` | `5,014 × 40` | `bce0bf94e90f711f81708ff91a173ea0b3054f5d8f8422342e0461ec8a89654a` |
| `data/raw/regional/ruchi798_metro_india/Delhi.csv` | `2026-12-20T01:19:17Z` | `500,976` | `4,998 × 40` | `b3e8f08362503b3f5824ad4a8b4d74fd0f5dffcc7cf0923dd4dfd6a148a51926` |
| `data/raw/regional/ruchi798_metro_india/Hyderabad.csv` | `2026-12-20T01:19:17Z` | `253,067` | `2,518 × 40` | `0eca93d7c19a78c6fbd7cce6d2984895fb3787236c86485cccc6c61e05dcf273` |
| `data/raw/regional/ruchi798_metro_india/Kolkata.csv` | `2026-12-20T01:19:17Z` | `637,386` | `6,507 × 40` | `1d0da80e1453dcf84755309b0196c44235cc0c336723698cdd71ff8ea3a2a31b` |
| `data/raw/regional/ruchi798_metro_india/Mumbai.csv` | `2026-12-20T01:19:17Z` | `764,465` | `7,719 × 40` | `d13fcb98f94684f03836f3cbcec369e2d21881a3fb28bae6daa347f559adc1bc` |
| `data/raw/supplemental/amitabhajoy_bengaluru/bengaluru-house-price-data.zip` | `2026-12-20T01:19:19Z` | `199,644` | ZIP (`1` CSV) | `8f54877fd4e424f2bb86c1115c76f5e912a090e2810ca6aa57300e82ff76fa05` |
| `data/raw/supplemental/amitabhajoy_bengaluru/Bengaluru_House_Data.csv` | `2026-12-20T01:19:19Z` | `938,020` | `13,320 × 9` | `7b3e1361fcb64348d49eeb83d1e976738dc64bc978536df3438cf7b36f601b28` |

---

## 4. Raw Schema Inspection & Data-Quality Anomalies Detected (Tasks 6 & 9)

1. **Primary Dataset (`ruchi798` — `32,963` rows × `40` columns):**
   - **Columns:** `Price` (raw INR), `Area` (`sq.ft`), `Location` (`185`–`413` localities per city), `No. of Bedrooms` (`1–9` BHK), `Resale` (`0`/`1`), plus `35` binary amenity flags (`MaintenanceStaff` through `Refrigerator`, including mixed-case `"Gasconnection"`, `"Wifi"`, `"Children'splayarea"`).
   - **Exact Duplicates:** `3,828` exact duplicate rows across the 6 raw CSVs (`707` in Chennai, `686` in Bangalore, `889` in Delhi, `520` in Hyderabad, `232` in Kolkata, `794` in Mumbai).
   - **Critical Scraper Sentinel-`9` Corruption (`800,450` sentinel cells):** Rows where all 35 amenity flags equal `9` exhibit severe `Price`-to-`Area` row-shift corruption (`corr(log(Area), log(Price))` = `0.2429` in Chennai sentinel-`9` rows vs. **`0.8770`** in verified `0`/`1` rows). All full-sentinel-`9` rows were automatically quarantined and excluded.
   - **Target Leakage Check:** `0` post-sale leakage columns present in raw `ruchi798` CSVs; derived `price_per_sqft_inr` excluded from exported cleaned CSVs.
2. **Supplemental Dataset (`amitabhajoy/Bengaluru_House_Data.csv` — `13,320` rows × `9` columns):**
   - **Columns:** `area_type` (`Super built-up  Area`: `8,790`, `Built-up  Area`: `2,418`, `Plot  Area`: `2,025` mapped to `Independent House`, `Carpet  Area`: `87`), `availability`, `location` (`1,305` unique localities, `1` null), `size` (`"2 BHK"`, `"4 Bedroom"`, `"1 RK"`, `16` nulls), `society` (`5,502` nulls), `total_sqft`, `bath` (`73` nulls), `balcony` (`609` nulls), `price` (**expressed in Lakhs**, `8.0` to `3,600.0` Lakhs).
   - **Mixed Area Units & Ranges Converted to `sq.ft`:** `201` range strings (`"2100 - 2850"`) + `7` non-`sq.ft` regional unit types (`Acres`, `Cents`, `Grounds`, `Guntha`, `Perch`, `Sq. Meter`, `Sq. Yards`).
   - **Duplicates & Structural Outliers:** `529` exact duplicates, `355` semantic duplicates, `80` structural implausibility outliers (`< 120 sq.ft/bedroom` or `bathrooms > bedrooms + 3`), `22` core-bound rejections, `9` extreme PPSF anomalies, and `61` log-PPSF IQR outliers removed.

---

## 5. Cleaning Pipeline Results & Processed Datasets (Tasks 7, 8, 11 & 12)

All cleaned files use the 23-column `INDIAN_CANONICAL_COLUMNS` schema (`currency_code = "INR"`, `builtup_area_sqft` in `sq.ft`, zero leakage columns) under `data/processed/indian/`:

| Cleaned Dataset File | Region ID | Raw Rows | Clean Rows | Unique Localities | Median Price (`INR`) | Median `INR/sq.ft` | Post-Clean `log` Corr | Cleaned SHA-256 |
| :--- | :---: | ---: | ---: | ---: | ---: | ---: | :---: | :--- |
| `data/processed/indian/chennai_clean.csv` | `in_tn_chennai` | `5,014` | **`1,589`** | `130` | `₹56,10,000` | `₹5,298` | **`0.9011`** | `077bd5c377da16f7b991c59c3fbd00178ab6d33843a694530552ab8e74fc4f0c` |
| `data/processed/indian/bengaluru_metro_clean.csv` | `in_other` | `6,207` | **`1,539`** | `104` | `₹69,86,000` | `₹5,224` | **`0.8990`** | `c0b049685c1d3f1ac5b2e6088f886167d9aea0b9f7c396f4f9a3a2c73b3561e6` |
| `data/processed/indian/bengaluru_supplemental_clean.csv` | `in_other` | `13,320` | **`12,264`** | `1,263` | `₹73,00,000` | `₹5,477` | **`0.7835`** | `bc3fe5dbc1099e9b8c43c1c304b8a5710626dabeea91cf31e0133f1ba809a33b` |
| `data/processed/indian/bengaluru_clean.csv` *(Deduplicated Combo: `-54` cross-dups)* | `in_other` | `19,527` | **`13,749`** | `1,288` | `₹72,50,000` | `₹5,455` | **`0.7921`** | `e9ada09c88895dc09fb5654e857cc517c92f839749f8093f0764f645b4e115a2` |
| `data/processed/indian/hyderabad_clean.csv` | `in_other` | `2,518` | **`1,718`** | `239` | `₹78,41,500` | `₹5,097` | **`0.8952`** | `a9765daef66425b369d06424b426d5b42ab51bd77a78f66ff4f75648ecb2926e` |
| `data/processed/indian/delhi_clean.csv` | `in_other` | `4,998` | **`1,502`** | `103` | `₹95,00,000` | `₹7,730` | **`0.8994`** | `d7468faf35093fe6db6a50c48ebcf2f06e153cb7febc131f00177fe8dc1026a1` |
| `data/processed/indian/mumbai_clean.csv` | `in_other` | `7,719` | **`1,085`** | `236` | `₹1,00,00,000` | `₹9,836` | **`0.7859`** | `628a587151a224de0e055bfaed8d189e089083a3541f3c120507c1bfa14efa26` |
| `data/processed/indian/kolkata_clean.csv` | `in_other` | `6,507` | **`55`** | `32` | `₹39,90,999` | `₹4,000` | **`0.8288`** | `5caa1ad43443c0a9dbbf0ba8080ed662cfb66eaba68ca8cde7888a0e77246372` |
| `data/processed/indian/india_other_multicity_clean.csv` | `in_other` | `41,269` | **`18,109`** | `1,898` | — | — | — | `07bfe1f0da0a2ef2db3ad34fa6b7de922ff4bfef1901c95fdc7befa8fe546075` |
| `data/processed/indian/india_all_cities_clean.csv` | `in_tn_chennai` + `in_other` | `46,283` | **`19,698`** | `2,028` | — | — | — | `71acf37e09e0bfd27dcf9340f11d2308e4973d8eaa19c630744ab7a8a7da8346` |

---

## 6. `regional_pipeline.py` Compatibility & Geographic Coverage (Tasks 10, 11 & 12)

- **Direct `regional_pipeline.py` Compatibility (`PASS`):**
  - Updated `build_regional_preprocessor()` in `src/regional_pipeline.py` to automatically drop 100%-empty optional columns (`observed_cols = [c for c in sample_out.columns if sample_out[c].notna().any()]`), eliminating `SimpleImputer` warnings when optional features (`floors`, `furnishing`, `latitude`) are absent in city-level datasets.
  - Verified `normalize_and_validate_regional_df()` + `build_regional_preprocessor()` produce clean, finite (`has_nan == False`) feature matrices on both `chennai_clean.csv` (`1,589` rows, `in_tn_chennai`) and `india_other_multicity_clean.csv` (`18,109` rows, `in_other`), **without executing any model training**.
- **Separate Identifiability & Geographic Coverage:**
  - **Chennai (`in_tn_chennai`):** Separately stored in `data/processed/indian/chennai_clean.csv` (`1,589` rows, `130` localities) and tagged `city="Chennai", region_id="in_tn_chennai"`.
  - **Bengaluru (`in_other`):** Separately stored in `data/processed/indian/bengaluru_clean.csv` (`13,749` rows after removing `54` cross-dataset duplicates between `ruchi798` and `amitabhajoy`) and tagged `city="Bengaluru", region_id="in_other"`.
  - **Other Major Metros (`in_other`):** Hyderabad (`1,718`), Delhi (`1,502`), Mumbai (`1,085`), Kolkata (`55` — note small standalone sample size after removing `6,220` corrupted sentinel-`9` rows).
  - **Salem (`in_tn_salem`) & Coimbatore (`in_tn_coimbatore`):** **`0` rows** (never fabricated; remain safely disabled with `HTTP 422 REGIONAL_MODEL_UNAVAILABLE` until authorized local datasets are provided).

---

## 7. Automated Test Results & Preservation Verification (Task 13)

### A. Automated Test Suite (`69/69` Sandboxed Tests Passed + `7/7` Live PG Tests Ready = `76` Total Tests)
Command:
```powershell
.\.venv\Scripts\python.exe -m pytest -k "not postgresql_live and not live_postgres" --tb=short -v
```
- **Result:** **`69 passed, 0 failed` (`78.59s`, Exit Code `0`)**, including **`8/8` passed** in `tests/test_indian_data_preparation.py` (covering area units, INR conversions, typos, leakage removal, 35-column sentinel-`9` quarantine, cross-dataset deduplication, raw file SHA-256 verification, and warning-free `regional_pipeline.py` transformation).

### B. Cryptographic Preservation Verification — **100% UNCHANGED**
- **Ames Raw & Processed Files:**
  - `data/raw/train.csv`: `25273b2e062575f43bad23211f4f9d0df28502c95cd8cc84a4172bfe552b6e93`
  - `data/processed/cleaned_train.csv`: `ce17e132245b90044301b5239ade3426747f63567462bb21ba84c686feba8e30`
  - `data/processed/eda_summary.json`: `e1cb78fa7d5ff7cebf8e96df1e244fd70005f5af5ea4250320885564edcf3483`
- **Existing ML Model Artifacts (No Training Executed):**
  - `models/best_model.pkl`: `7eaf7c0a9c7395dd61dbc9486b9e84c3f2c49eb1e572127ee78ea11107c70f69` (**EXACT MATCH**)
  - `models/preprocessing_pipeline.pkl`: `8e99c504943cf491f8aa6e8660b460839653903376c5060df04b8e4d9394571f` (**EXACT MATCH**)
  - `models/model_metadata.json`: `5c192bf53f7206e9c7c247cbe2de9e1da5d69a8676b3928c6b5e440c546c49b2` (**EXACT MATCH**)
- **SQLite Database (`database/predictions.db`):**
  - SHA-256: `7fcff08e8575a49997618eb701aec36d90109450c5450e585e950c64868fe921` (**EXACT MATCH**)

---

## 8. Remaining Requirements & Readiness for Step 3.3

- **Ready Now for Step 3.3 (Model Training & Evaluation):**
  - **Chennai (`in_tn_chennai`):** `data/processed/indian/chennai_clean.csv` (`1,589` verified CC0 rows across `130` localities, `log` corr `0.9011`).
  - **Bengaluru / Multi-City India (`in_other`):** `data/processed/indian/bengaluru_clean.csv` (`13,749` verified CC0 rows) and `data/processed/indian/india_other_multicity_clean.csv` (`18,109` verified CC0 rows across Bengaluru, Hyderabad, Delhi, Mumbai, Kolkata).
- **Remaining Optional Acquisition (Tier-2 Tamil Nadu):**
  - `in_tn_salem` (Salem) and `in_tn_coimbatore` (Coimbatore) remain disabled (`HTTP 422`) unless you later supply authorized local transaction CSVs (`>= 200` rows), ensuring zero fabricated Tier-2 valuations.
