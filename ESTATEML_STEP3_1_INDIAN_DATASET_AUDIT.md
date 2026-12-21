# EstateML — Step 3.1: Indian Real Estate Dataset Audit & Preparation Report

**Project:** EstateML — Intelligent Real Estate Price Prediction Platform  
**Stage:** Step 3.1 — Indian Real Estate Dataset Audit, Schema Standardization & Acquisition Readiness  
**Date:** 2026-12-20  
**Environment:** Windows | Python 3.13.3 (`.venv`) | Scikit-learn + XGBoost | PostgreSQL 18.6 & SQLite 3  
**Overall Step 3.1 Verdict:** **PASS (Workspace Inventory Complete | Public Datasets & Licenses Audited | Canonical INR/`sq.ft` Schema & Non-Destructive Cleaning Pipeline Implemented & Tested | `0` Synthetic Records Fabricated | `100%` Artifact Preservation)**

---

## 1. Executive Summary

A full technical audit of EstateML's dataset inventory, regional preprocessing architecture (`src/regional_pipeline.py`, `src/predict.py`, `config.py`), and publicly licensed Indian real-estate datasets has been completed:

1. **Local Dataset Status:** Only the baseline **Ames, Iowa, USA** Kaggle dataset (`1,460` rows × `81` columns, USD) currently exists in the workspace (`data/raw/train.csv`, `data/processed/cleaned_train.csv`, `data/processed/eda_summary.json`). **No Indian real-estate CSV dataset exists locally in `data/` yet**, and in strict compliance with safety rules, **zero synthetic property records or prices were fabricated**.
2. **Public Indian Dataset & Licensing Audit:** Evaluated public Indian property datasets across Kaggle, Open Government Data (`data.gov.in`), and National Housing Bank (`NHB RESIDEX`), documenting exact schemas, city coverage, licensing (`CC0: Public Domain`, `OGDL-India`), and prohibited ToS-restricted scraping sources.
3. **Canonical INR / `sq.ft` Schema & Preparation Module Implemented:** Built and tested `src/indian_data_preparation.py` (`5/5` new automated tests passing in `tests/test_indian_data_preparation.py`), which standardizes Indian area units (`Sq.Ft`, `Sq.M`, `Sq.Yards`/`Gaj`, `Cent`, `Ground`, `Guntha`, `Perch`, `Acre`, ranges), normalizes currency scales (`INR`, `Lakhs`/`Lac`, `Crores`/`Cr`, `₹`-strings) to exact **INR**, removes post-sale target-leakage columns (`REG_FEE`, `COMMIS`, `price_per_sqft`), filters non-residential `Commercial` rows, decodes sentinel `9` missing codes, and outputs a non-destructive cleaned CSV directly compatible with `src/regional_pipeline.py`.
4. **Zero Model Training or Artifact Modification:** No model training was started; all Ames data files, ML model `.pkl`/`.json` artifacts, and PostgreSQL/SQLite database records remain **100% byte-for-byte unchanged**.

---

## 2. Workspace Dataset & ML Architecture Inventory (Tasks 1 & 2)

### A. Existing Files in `data/`

| File Path | Format | Size (Bytes) | Dimensions | Target & Currency | SHA-256 Checksum | Status |
| :--- | :---: | ---: | :---: | :---: | :--- | :---: |
| `data/raw/train.csv` | CSV | `457,187` | `1,460 × 81` | `SalePrice` (`USD`) | `25273b2e062575f43bad23211f4f9d0df28502c95cd8cc84a4172bfe552b6e93` | Active Ames Baseline |
| `data/processed/cleaned_train.csv` | CSV | `453,731` | `1,460 × 81` | `SalePrice` (`USD`) | `ce17e132245b90044301b5239ade3426747f63567462bb21ba84c686feba8e30` | Active Ames Cleaned |
| `data/processed/eda_summary.json` | JSON | `13,072` | Summary JSON | `USD` Statistics | `e1cb78fa7d5ff7cebf8e96df1e244fd70005f5af5ea4250320885564edcf3483` | Active Dashboard EDA |

### B. Configured Indian Regional Slots in `config.py` (`DATASET_PROFILES`)

| Region ID | Configured Region | Expected Raw CSV Path | Expected Model Bundle | Present Locally? | Runtime API Behavior |
| :--- | :--- | :--- | :--- | :---: | :--- |
| `in_tn_salem` | Salem, Tamil Nadu, India | `data/raw/regional/salem_tn.csv` | `models/regional/in_tn_salem_bundle.pkl` | **No** | Safely disabled (`HTTP 422`) |
| `in_tn_chennai` | Chennai, Tamil Nadu, India | `data/raw/regional/chennai_tn.csv` | `models/regional/in_tn_chennai_bundle.pkl` | **No** | Safely disabled (`HTTP 422`) |
| `in_tn_coimbatore` | Coimbatore, Tamil Nadu, India | `data/raw/regional/coimbatore_tn.csv` | `models/regional/in_tn_coimbatore_bundle.pkl` | **No** | Safely disabled (`HTTP 422`) |
| `in_other` | Other Indian Cities (Multi-City) | `data/raw/regional/india_other.csv` | `models/regional/in_other_bundle.pkl` | **No** | Safely disabled (`HTTP 422`) |

### C. Existing Regional ML Pipeline Readiness (`src/regional_pipeline.py` & `src/predict.py`)
- `src/regional_pipeline.py` already implements leakage-free `train_test_split`, `RegionalPropertyTransformer` (Haversine `distance_from_center_km`, `builtup_to_land_ratio`, `amenity_count`, `property_age`), `ColumnTransformer` (`SimpleImputer` + `StandardScaler` + `OneHotEncoder(handle_unknown="infrequent_if_exist")`), `np.log1p` / `np.expm1` `TransformedTargetRegressor` across 5 algorithms (`LinearRegression`, `Ridge`, `RandomForestRegressor`, `GradientBoostingRegressor`, `XGBRegressor`), 5-fold cross-validation, and database `model_versions` registration.
- **Gap Identified & Addressed in Step 3.1:** `src/regional_pipeline.py` expected pre-cleaned numeric `builtup_area_sqft` and raw `INR` `sale_price`. Real public Indian CSVs require an upstream **unit/currency/typo/leakage preparation layer** (`src/indian_data_preparation.py`) before entering `train_regional_model()`.

---

## 3. Public Indian Real-Estate Datasets, Sources & Licensing Audit (Tasks 3 & 4)

| Dataset Name & Identifier | Source URL | Scale & Cities Covered | Available Features | License & Permitted Usage | Technical Assessment |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1. Housing Prices in Metropolitan Areas of India** (`ruchi798/housing-prices-in-metropolitan-areas-of-india`) | `https://www.kaggle.com/datasets/ruchi798/housing-prices-in-metropolitan-areas-of-india` | **~32,963 rows × 40 cols** across 6 CSVs: `Chennai.csv` (~5,014), `Bangalore.csv` (~6,207), `Mumbai.csv` (~7,719), `Delhi.csv` (~4,998), `Hyderabad.csv` (~2,518), `Kolkata.csv` (~6,507) | `Price` (INR), `Area` (sq.ft), `Location` (locality), `No. of Bedrooms` (BHK), `Resale`, + 35 binary amenity flags (`Gymnasium`, `SwimmingPool`, `LiftAvailable`, `CarParking`, `24X7Security`, `PowerBackup`, etc.) | Open Kaggle community dataset (check Data Card attribution on download; permitted for academic, portfolio, and ML research). | **Best Multi-City + Chennai Foundation:** Real INR prices and rich locality + amenity coverage across 6 major metros including Chennai. Lacks explicit `bathrooms` and `property_age` columns, and encodes missing amenities as integer `9`. |
| **2. Chennai Housing Sales Price** (`kunwar31/chennai-housing-sales-price`) | `https://www.kaggle.com/datasets/kunwar31/chennai-housing-sales-price` | **7,109 rows × 22 cols** (Chennai: Anna Nagar, Adyar, Velachery, T. Nagar, K.K. Nagar, Chromepet, Karapakkam) | `PRT_ID`, `AREA` (locality), `INT_SQFT`, `DATE_SALE`, `DIST_MAINROAD`, `N_BEDROOM`, `N_BATHROOM`, `N_ROOM`, `SALE_COND`, `PARK_FACIL`, `DATE_BUILD`, `BUILDTYPE`, `UTILITY_AVAIL`, `STREET`, `MZZONE`, `QS_*`, `REG_FEE`, `COMMIS`, `SALES_PRICE` (INR) | **CC0: Public Domain** on primary Kaggle mirrors (unrestricted educational, research, and portfolio usage). | **Rich Structural Schema with Cleaning Caveats:** Includes bedrooms, bathrooms, build date, sale date, parking, and quality scores, but contains educational/curated distribution patterns, locality typos, `Commercial` rows, and post-sale leakage columns (`REG_FEE`, `COMMIS`). |
| **3. Bengaluru House Price Data** (`amitabhajoy/bengaluru-house-price-data`) | `https://www.kaggle.com/datasets/amitabhajoy/bengaluru-house-price-data` | **13,320 rows × 9 cols** (Bengaluru, Karnataka; >1,300 unique localities) | `area_type`, `availability`, `location`, `size` (`BHK`/`Bedroom`), `society`, `total_sqft` (mixed units & ranges), `bath`, `balcony`, `price` (**in Lakhs**) | **CC0: Public Domain** (unrestricted academic, portfolio, and commercial prototyping). | **Gold-Standard Indian Data-Cleaning Benchmark:** Authentic locality price dispersion (`Whitefield`, `Indiranagar`, `Sarjapur Road`, `Electronic City`), ideal for Bengaluru (`in_other`) once `Lakhs → INR` and mixed `total_sqft` units are standardized. |
| **4. Housing Real Estate Data from Indian Cities** (Multi-City CC0 Kaggle) | `https://www.kaggle.com/datasets` *(search: Housing Real Estate Data from Indian Cities, filter License: CC0)* | **~14,000–14,500 rows** (Chennai, Mumbai, Bengaluru, Delhi NCR, Pune, Hyderabad, Kolkata) | `Price` (`Lac`/`Cr` strings), `Total_Area`, `Price_per_SQFT` (leakage!), `Baths`, `Balcony`, `Location`, `Property Title` / BHK | **CC0: Public Domain** | **Strong Supplemental Multi-City Source** (Adds Pune & NCR suburbs). Must drop `Price_per_SQFT` before training. |
| **5. NHB RESIDEX Official Housing Price Index** | `https://residex.nhbonline.org.in` & `https://data.gov.in` | Quarterly macro index across **50 Indian cities** (including **Chennai** & **Coimbatore**) | `HPI @ Assessment Prices` (bank/HFC valuations) & `HPI @ Market Prices` (FY 2017-18 / FY 2024-25 base) | **Open Government Data License — India (OGDL)** (royalty-free with attribution to National Housing Bank). | **Macro Calibration Reference Only:** Aggregated city-quarter index (no individual property rows), valuable for temporal inflation adjustment and sanity-checking Chennai/Coimbatore price bands. |

### Datasets & Sources Explicitly Rejected
1. **Direct Web Scraping of Commercial Portals (`99acres.com`, `MagicBricks.com`, `Housing.com`, `NoBroker.in`) & Statutory Portals (`tnreginet.gov.in`, `rera.tn.gov.in`):** Strictly prohibited due to Terms-of-Service restrictions, robots.txt/anti-bot controls, and legal compliance rules.
2. **Randomly Generated "250k India House Price Prediction" Synthetic Kaggle Uploads:** Several 250,000-row synthetic uploads on Kaggle assign uniform random `Price_in_Lakhs` nearly independent of `Size_in_SqFt` and `BHK` ($R^2 \approx 0.00$). **Do not use** random synthetic datasets; verify positive `log(area)` vs. `log(price)` correlation ($r > 0.45$) before accepting any downloaded CSV.

---

## 4. Data-Quality Audit Findings in Indian Datasets (Task 5)

Inspection of the public Indian datasets above identified **8 recurring data-quality problems** that break naive regression pipelines unless explicitly cleaned:

1. **Inconsistent Currency Scales (`INR` vs. `Lakhs` vs. `Crores` vs. Formatted Strings):**
   - `amitabhajoy/bengaluru-house-price-data` records `price = 85.0` meaning **85 Lakhs (`₹85,00,000`)**, whereas `ruchi798` and `kunwar31` store raw **INR (`8500000`)**, and multi-city CSVs mix `"₹ 85.5 Lac"`, `"₹ 1.35 Cr"`, and `"Price on Request"`. Mixing unscaled Lakhs with INR corrupts targets by $100,000\times$.
2. **Heterogeneous Indian Land & Built-Up Area Units:**
   - Raw area columns embed regional units alongside plain numbers and range strings (`"2100 - 2850"`): `Sq. Meter` ($\times 10.7639$), `Sq. Yards` / `Gaj` ($\times 9.0$), **`Cent` ($\times 435.6$ — standard in Salem, Coimbatore & Kerala)**, **`Ground` ($\times 2,400.0$ — standard in Chennai)**, `Guntha` ($\times 1,089.0$), `Perch` ($\times 272.25$), and `Acre` ($\times 43,560.0$).
3. **Target Leakage Columns (`REG_FEE`, `COMMIS`, `Price_per_SQFT`):**
   - `kunwar31/chennai-housing-sales-price` includes post-sale registration fee (`REG_FEE`) and commission (`COMMIS`) derived directly from `SALES_PRICE`, and several multi-city CSVs include `Price_per_SQFT = Price / Area`. Including any of these creates severe target leakage (inflating validation $R^2 > 0.99$ while failing at real inference when final sale price is unknown).
4. **Sentinel Missing-Value Codes (`9` in `ruchi798` Amenity Columns):**
   - Across all 35 binary amenity columns in `ruchi798/housing-prices-in-metropolitan-areas-of-india` (`Gymnasium`, `CarParking`, `LiftAvailable`, etc.), `0 = No`, `1 = Yes`, and **`9 = Not Mentioned / Missing`**. Treating `9` numerically distorts linear and tree splits (e.g., interpreting `CarParking = 9` as 9 parking spaces).
5. **Locality Spelling Fragmentation & High Cardinality:**
   - `Chennai` datasets fragment identical neighborhoods across typos (`"Chrompet"`, `"Chrmpet"`, `"Chrompt"`, `"Chormpet"`; `"KKNagar"` vs. `"KK Nagar"`; `"Ana Nagar"` / `"Ann Nagar"` vs. `"Anna Nagar"`; `"Velchery"` vs. `"Velachery"`), while `Bengaluru` has `>1,300` raw `location` strings (`~1,000` appearing fewer than 10 times, handled via typo mapping + `OneHotEncoder(min_frequency=...)`).
6. **BHK / Configuration Text Strings:**
   - Bedroom counts appear as `"2 BHK"`, `"3 Bedroom"`, `"4 Bed"`, `"1 RK"`, requiring regex extraction to integer `bedrooms`.
7. **Non-Residential Contamination:**
   - `kunwar31` includes `BUILDTYPE = "Commercial"` rows mixed with residential `"House"` and `"Others"` (flats/apartments); commercial properties follow completely different retail/office yield pricing and must be excluded from residential valuation models.
8. **Structural & Per-Sq.Ft Outliers:**
   - Public listings include data-entry errors such as `400 sq.ft` properties labeled `"8 BHK"`, `12 bathrooms` in a `2 BHK` flat, and extreme price-per-sq.ft typos (`< ₹600/sq.ft` or `> ₹2,50,000/sq.ft`).

---

## 5. Canonical EstateML Indian Dataset Schema & Unit Standardization (Task 6)

Implemented in [indian_data_preparation.py](file:///c:/Users/mdash/OneDrive/Pictures/Desktop/House_price_predictor/src/indian_data_preparation.py) (`INDIAN_CANONICAL_COLUMNS` — **23 leakage-free columns**):

| # | Column Name | Type | Unit / Allowed Values | Required for Training? | Description |
| :-: | :--- | :---: | :--- | :---: | :--- |
| 1 | `region_id` | `str` | `in_tn_chennai`, `in_tn_coimbatore`, `in_tn_salem`, `in_other` | Metadata | EstateML regional routing identifier |
| 2 | `city` | `str` | Canonical city (`Chennai`, `Bengaluru`, `Mumbai`, etc.) | **Required** | Standardized city (`Bangalore` → `Bengaluru`) |
| 3 | `state` | `str` | `Tamil Nadu`, `Karnataka`, `Maharashtra`, etc. | Auto-filled | State / Union Territory |
| 4 | `locality` | `str` | Typo-normalized neighborhood (`Anna Nagar`, `Whitefield`) | **Required** | Primary micro-market feature |
| 5 | `postal_code` | `str` | 6-digit Indian PIN code (when available) | Optional | Postal code (`600040`, `641002`, etc.) |
| 6 | `latitude` | `float` | Decimal degrees (`6.0 .. 37.5`) | Optional | Geographic latitude (enables Haversine center distance) |
| 7 | `longitude` | `float` | Decimal degrees (`68.0 .. 97.5`) | Optional | Geographic longitude |
| 8 | `property_type` | `str` | `Apartment`, `Independent House`, `Villa`, `Duplex / Row House`, `Residential Plot` | **Required** | Non-residential (`Commercial`) excluded |
| 9 | `builtup_area_sqft` | `float` | **Square Feet (`150 .. 35,000 sq.ft`)** | **Required** | All regional units converted to `sq.ft` |
| 10 | `land_area_sqft` | `float` | **Square Feet (`>= 0 sq.ft`)** | Auto-imputed | Plot/land area in `sq.ft` (defaults to `builtup_area_sqft` for flats) |
| 11 | `bedrooms` | `int` | `1 .. 15` (parsed from integer or `BHK`/`RK`) | **Required** | Verified `>= 120 sq.ft` per bedroom |
| 12 | `bathrooms` | `int` | `1 .. 18` (`<= bedrooms + 3`) | **Required** | Validated or conservatively imputed from `bedrooms` |
| 13 | `balconies` | `float` | `0 .. 10` | Optional | Balcony count |
| 14 | `floors` | `float` | `1 .. 80` | Optional | Building/unit floor count |
| 15 | `property_age` | `float` | Years (`0 .. 150`) | Optional | Computed from `property_age`, `year_built`, or `DATE_SALE - DATE_BUILD` |
| 16 | `construction_quality` | `float` | Quality score (`1 .. 10` or `QS_OVERALL`) | Optional | Material/overall quality rating |
| 17 | `parking` | `float` | `0 .. 10` (`Yes`/`No`/`Noo`/`CarParking` normalized) | Optional | Covered/allocated parking count or indicator |
| 18 | `resale` | `float` | `0` (New) / `1` (Resale) | Optional | Primary vs. secondary market transaction |
| 19 | `furnishing` | `str` | `Unfurnished`, `Semi-Furnished`, `Furnished` | Optional | Furnishing state |
| 20 | `amenities` | `str` | Comma-delimited canonical tags (`Gymnasium,Lift,...`) | Optional | Converted to `amenity_count` by `RegionalPropertyTransformer` |
| 21 | `transaction_date` | `str` | ISO `YYYY-MM-DD` | Optional | Converted to `transaction_year` |
| 22 | `currency_code` | `str` | Always `"INR"` | Metadata | Guaranteed Indian Rupees target scale |
| 23 | `sale_price` | `float` | **Exact INR (`₹3,00,000 .. ₹1,00,00,00,000`)** | **Target (`y`)** | Standardized selling/listing price in Indian Rupees |

*(Anti-leakage guarantee: `price_per_sqft_inr` is computed internally during outlier filtering and reported in the audit JSON, then **explicitly excluded** from exported CSV columns so it can never leak into `X` during model training.)*

---

## 6. Geographic Coverage Assessment & Regional Gaps (Task 7)

| EstateML Region Slot | Target Geography | Public Open-Data Coverage | Identified Coverage Gaps & Risks | Recommended Operational Policy |
| :--- | :--- | :--- | :--- | :--- |
| **`in_tn_chennai`** | Chennai, Tamil Nadu | **Strong (`~5,000–7,100` rows)** via `ruchi798` (`Chennai.csv`) and `kunwar31` (`Chennai Housing Sales`). | `ruchi798` lacks `bathrooms` & coordinates (imputable via gazetteer/BHK heuristic); `kunwar31` covers 7 core zones and requires typo & leakage cleaning. | **Ready for Step 3.2 Training** once user downloads `Chennai.csv` (recommended primary) or `kunwar31`. |
| **`in_other`** | Pan-India Tier-1 Metros (Bengaluru, Mumbai, Delhi NCR, Hyderabad, Kolkata, Pune) | **Strong (`~27,000–40,000` rows)** via `ruchi798` city CSVs + `amitabhajoy` Bengaluru (`13,320` rows). | Listing prices vs. registered deed prices typically carry a `5–12%` negotiation spread; Tier-2/Tier-3 cities outside top 7 metros are sparse. | **Ready for Step 3.2 Multi-City Training** (`city` + `locality` one-hot encoded with `TransformedTargetRegressor(log1p)`). |
| **`in_tn_coimbatore`** | Coimbatore, Tamil Nadu | **Macro Index Only (`NHB RESIDEX`) — Property-Level Gap.** | No large (`>= 500` row), legally licensed CC0 property-level CSV exists on Kaggle/OGD specifically for Coimbatore localities (`R.S. Puram`, `Peelamedu`, `Saravanampatti`). | **Keep Disabled (`HTTP 422`)** unless an authorized Coimbatore CSV (`>= 200` verified rows) is supplied; never extrapolate Chennai/Bengaluru prices to Coimbatore. |
| **`in_tn_salem`** | Salem, Tamil Nadu | **Critical Open-Data Gap (`0` public CC0 datasets).** | Salem is neither in Kaggle CC0 metro datasets nor in NHB RESIDEX's 50-city HPI list. | **Keep Disabled (`HTTP 422`)** until a legally obtained local Salem dataset is provided; never fabricate Salem records. |

---

## 7. Recommendation & Verified Acquisition Instructions (Tasks 8, 9 & 10)

### Task 9 Local Cleaning Status
Because **no raw Indian CSV is present locally in `data/` yet**, no local dataset copy could be generated in Step 3.1 without violating the non-fabrication rule. Instead, the non-destructive cleaning CLI and automated test suite (`src/indian_data_preparation.py` + `tests/test_indian_data_preparation.py`) have been verified and are ready to clean your downloaded raw files in one command without touching the originals.

### Task 8 & Task 10 Recommended Dataset Selection & Exact Download Steps for Step 3.2

We recommend a **two-dataset CC0 / Open Kaggle combination** that gives EstateML both **Chennai (`in_tn_chennai`)** and **Multi-City India (`in_other`)** coverage using real, non-synthetic market data:

1. **Primary Multi-City + Chennai Dataset (Recommended #1):**
   - **Dataset:** *Housing Prices in Metropolitan Areas of India* (`ruchi798/housing-prices-in-metropolitan-areas-of-india`)
   - **URL:** `https://www.kaggle.com/datasets/ruchi798/housing-prices-in-metropolitan-areas-of-india`
   - **Files Included:** `Chennai.csv`, `Bangalore.csv`, `Mumbai.csv`, `Delhi.csv`, `Hyderabad.csv`, `Kolkata.csv`
   - **Placement in Workspace:**
     - Place `Chennai.csv` at: `data/raw/regional/chennai_raw.csv`
     - Place any additional metro CSVs in: `data/raw/regional/` (e.g., `bangalore_raw.csv`, `mumbai_raw.csv`, `delhi_raw.csv`, `hyderabad_raw.csv`, `kolkata_raw.csv`)

2. **Optional Supplemental Bengaluru Structural Dataset (CC0 Public Domain):**
   - **Dataset:** *Bengaluru House Price Data* (`amitabhajoy/bengaluru-house-price-data`)
   - **URL:** `https://www.kaggle.com/datasets/amitabhajoy/bengaluru-house-price-data`
   - **File Included:** `Bengaluru_House_Data.csv` (`13,320` rows, `CC0: Public Domain`)
   - **Placement in Workspace:** `data/raw/regional/bengaluru_raw.csv`

3. **Non-Destructive Cleaning Command (Once Downloaded):**
   ```powershell
   .\.venv\Scripts\python.exe -m src.indian_data_preparation `
     --input data/raw/regional/chennai_raw.csv `
     --output data/processed/indian/chennai_clean.csv `
     --audit-out data/processed/indian/chennai_audit.json `
     --city Chennai `
     --region in_tn_chennai `
     --price-unit inr
   ```

---

## 8. Preparation Pipeline Verification & Preservation Proofs

### A. Automated Preparation Tests (`5/5 PASSED`)
Command:
```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_indian_data_preparation.py -v
```
- `test_indian_area_unit_conversions_to_sqft`: **PASSED** (`Sq.Ft`, `Sq.M`, `Sq.Yards`, `Gaj`, `Cents`, `Grounds`, `Guntha`, `Perch`, `Acres`, ranges)
- `test_indian_price_conversions_to_exact_inr`: **PASSED** (`INR`, `Lakhs`, `Crores`, `₹ Lac`, `₹ Cr`, `"Price on Request"` rejection)
- `test_bhk_and_chennai_locality_typo_normalization`: **PASSED** (`BHK`/`RK` parsing + Chennai neighborhood typo correction)
- `test_chennai_schema_leakage_removal_commercial_filter_and_non_destructive_save`: **PASSED** (drops `REG_FEE` & `COMMIS`, excludes `Commercial`, excludes `price_per_sqft_inr` from training columns, verifies raw CSV SHA-256 unchanged, and verifies compatibility with `src.regional_pipeline.normalize_and_validate_regional_df`)
- `test_bengaluru_lakhs_and_ruchi_metro_sentinel_9_cleaning`: **PASSED** (auto-detects `Lakhs`, rejects implausible `8 BHK / 400 sq.ft` outliers, and decodes sentinel `9` missing codes)

### B. Cryptographic SHA-256 Preservation Check — **100% UNCHANGED**
- `data/raw/train.csv`: `25273b2e062575f43bad23211f4f9d0df28502c95cd8cc84a4172bfe552b6e93`
- `data/processed/cleaned_train.csv`: `ce17e132245b90044301b5239ade3426747f63567462bb21ba84c686feba8e30`
- `data/processed/eda_summary.json`: `e1cb78fa7d5ff7cebf8e96df1e244fd70005f5af5ea4250320885564edcf3483`
- `models/best_model.pkl`: `7eaf7c0a9c7395dd61dbc9486b9e84c3f2c49eb1e572127ee78ea11107c70f69`
- `models/preprocessing_pipeline.pkl`: `8e99c504943cf491f8aa6e8660b460839653903376c5060df04b8e4d9394571f`
- `models/model_metadata.json`: `5c192bf53f7206e9c7c247cbe2de9e1da5d69a8676b3928c6b5e440c546c49b2`
- `database/predictions.db`: `7fcff08e8575a49997618eb701aec36d90109450c5450e585e950c64868fe921`

---

## 9. Created Files & Next Steps

### Created Files
1. `src/indian_data_preparation.py` — Canonical Indian schema definition (`INR` / `sq.ft`), unit/price converters, sentinel-`9` & leakage-column cleaner, outlier filter, and non-destructive CLI.
2. `tests/test_indian_data_preparation.py` — 5 unit & integration tests validating unit conversions, anti-leakage guarantees, non-destructive CSV preparation, and `regional_pipeline.py` compatibility.
3. `ESTATEML_STEP3_1_INDIAN_DATASET_AUDIT.md` — Complete Step 3.1 audit and preparation report.

### Recommended Next Step (Awaiting Your Review)
- Download the recommended Kaggle CSV file(s) (`ruchi798/housing-prices-in-metropolitan-areas-of-india` and/or `amitabhajoy/bengaluru-house-price-data`) into `data/raw/regional/` (or authorize Kaggle CLI download if you have `~/.kaggle/kaggle.json` configured), after which **Step 3.2** can clean the raw dataset(s), generate Indian EDA diagnostics, and train/evaluate the versioned INR regional model(s).
