# EstateML — Step 3.4: Indian Model Application Integration Report

**Project:** EstateML — Intelligent Real Estate Price Prediction Platform
**Stage:** Step 3.4 — Indian HistGradientBoosting Application Integration
**Date:** 2026-12-20
**Model:** HistGradientBoosting v1.0.0
**Environment:** Windows | Python 3.13.3 | Flask | PostgreSQL 18.6 | SQLite
**Overall Verdict:** **PASS**

## 1. Executive Summary

Step 3.4 integrated the already-trained Indian HGB v1.0.0 artifacts through the existing Flask application without retraining or replacing any model.

- Indian predictions are routed through `src/indian_model.predict_indian_price()`.
- Chennai is routed to `in_tn_chennai`.
- Bengaluru, Mumbai, Delhi, Hyderabad, and Kolkata are routed to `in_other`.
- Salem and Coimbatore return HTTP `422 REGIONAL_MODEL_UNAVAILABLE`.
- Indian results use exact INR formatting and the model's 80% empirical residual interval.
- Unseen localities and Kolkata low-confidence cases return monitoring warnings.
- Indian predictions persist through the existing atomic SQLite/PostgreSQL prediction and history operations.
- Ames predictions and Ames artifacts remain active and unchanged.

## 2. Pre-Modification Backup

Before source changes, the relevant application files were archived at:

- `_backups/pre_step3_4_integration_20261220_183659.zip`

The archive includes application, database, source, test, model, and report files relevant to Step 3.4.

## 3. Implementation Details

### 3.1 Region Routing

The existing `predict_house_price()` dispatcher now recognizes:

- `in_tn_chennai` + city `Chennai`
- `in_other` + cities `Bengaluru`, `Mumbai`, `Delhi`, `Hyderabad`, or `Kolkata`
- `in_tn_salem` and `in_tn_coimbatore` as explicitly unsupported

Region/city mismatches return HTTP `400` with field-specific validation errors. Unsupported cities and unsupported regions cannot fall through to Ames inference.

### 3.2 Indian Payload

The Flask/API integration accepts the validated Indian feature schema:

- `city`
- `locality`
- `property_type`
- `builtup_area_sqft`
- `bedrooms`
- `bathrooms`
- `balconies`
- `parking`
- `resale`
- `amenities`

Optional fields are handled by the existing Indian feature engineering helper. Missing optional values remain missing/unknown rather than being invented.

### 3.3 INR Response

Indian API responses include:

- `currency_code: "INR"`
- Indian rupee formatted price
- 80% empirical lower and upper interval
- `model_version: "1.0.0"`
- `model_used: "HistGradientBoostingRegressor"`
- `locality_seen_in_training`
- `confidence`
- `monitoring_warnings`
- Listing-price/asking-price disclaimer

The disclaimer is preserved from `indian_model_metadata_v1_0_0.json`.

### 3.4 Frontend

The prediction page now:

- Shows Indian-specific city, locality, property type, area, room, parking, resale, and amenities fields for Chennai and other Indian regions.
- Keeps the Ames form workflow active for Ames.
- Shows region availability/currency status from the regional catalog.
- Displays INR-formatted values and 80% interval text.
- Displays unseen-locality and Kolkata low-confidence warnings.

### 3.5 Persistence

Indian responses are normalized into the existing prediction service shape and persisted atomically through `save_prediction_record()`:

- `predictions`
- `prediction_history`
- Optional location row

No SQLAlchemy or separate database write path was introduced.

## 4. Database Changes

### 4.1 Idempotent Migration

Migration version `4` was added as `004_register_indian_hgb_v1_0_0`.

For each supported Indian region, migration registers or updates:

- Region `in_tn_chennai`
- Region `in_other`
- Version tag `v1.0.0`
- Algorithm `HistGradientBoostingRegressor`
- Artifact `models/indian/indian_price_model_v1_0_0.pkl`
- Test R2, RMSE, MAE, and available cross-validation/GroupKFold metric
- Active status

Migration safeguards:

- Requires all three Indian artifacts to exist.
- Requires metadata model version `1.0.0`.
- Requires trained/not-integrated status or a verified `overall_pass` result.
- Uses `ON CONFLICT (region_id, version_tag) DO UPDATE`.
- Deactivates only older entries for the same Indian region.
- Does not delete or truncate existing prediction records.

### 4.2 Database Verification

Read-only verification of live PostgreSQL databases after testing:

- Production `estateml`: predictions `1`, prediction_history `2`, model_versions `1`, users `0`.
- Test `estateml_test`: predictions `0`, prediction_history `0`, model_versions `3`, users `0`.

The test database contained the Ames plus two Indian model registry entries, with no temporary prediction records.

## 5. Modified and Created Files

### Modified

- `src/predict.py`
- `config.py`
- `app/services/prediction_service.py`
- `app/templates/predict.html`
- `app/static/js/prediction.js`
- `database/migrations.py`
- `tests/test_api.py`
- `tests/test_upgrade_platform.py`
- `tests/test_e2e_postgres_and_sqlite.py`

### Created

- `_backups/pre_step3_4_integration_20261220_183659.zip`
- `ESTATEML_STEP3_4_MODEL_INTEGRATION_REPORT.md`

No Step 3.3 training script or Indian artifact was modified or retrained.

## 6. API and UI Verification

Verified behavior includes:

- Chennai prediction via `in_tn_chennai` returns HTTP `201` and INR.
- Bengaluru, Mumbai, Delhi, Hyderabad, and Kolkata via `in_other` return HTTP `201` and INR.
- Kolkata returns low-confidence warning.
- Unseen Indian localities return an unseen-locality warning.
- Salem and Coimbatore return HTTP `422`.
- Ames workflow remains HTTP `201` under Ames payloads.
- Ames coordinates remain rejected by the Ames region guardrail.
- Indian and Ames prediction history remain isolated by user/guest ownership.
- Frontend form selection dynamically shows Indian-only fields.

## 7. Automated Test Results

### SQLite Sandbox Suite

Command selector:

```powershell
.\.venv\Scripts\python.exe -m pytest -k "not postgresql_live and not live_postgres" --tb=short -v
```

**Result:** `101 passed, 8 deselected, 0 failed`

### Live PostgreSQL `estateml_test` Suite

Command selector:

```powershell
.\.venv\Scripts\python.exe -m pytest -k "postgresql_live or live_postgres" --tb=short -v
```

**Result:** `8 passed, 101 deselected, 0 failed`

Critical PostgreSQL cases passed for:

- Indian routing and INR persistence
- Indian model registry
- User/guest isolation
- Atomic transaction behavior
- Concurrent predictions
- Full-stack security and log audit
- Migration idempotency and conflict rollback

## 8. Artifact and Database Preservation

### Ames and Indian Model Checksums

- `models/best_model.pkl`: `7eaf7c0a9c7395dd61dbc9486b9e84c3f2c49eb1e572127ee78ea11107c70f69`
- `models/preprocessing_pipeline.pkl`: `8e99c504943cf491f8aa6e8660b460839653903376c5060df04b8e4d9394571f`
- `models/model_metadata.json`: `5c192bf53f7206e9c7c247cbe2de9e1da5d69a8676b3928c6b5e440c546c49b2`
- `models/indian/indian_price_model_v1_0_0.pkl`: `f36c24ae0ec00027d0b0cbc620d0b7fff5dcaded4074c1cf990e55549dc25005`
- `models/indian/indian_preprocessing_pipeline_v1_0_0.pkl`: `1e04c5e1bd52728e66f3c8d6835d38f9cb23a4f27bbaf7e6a5be3e74ba524ebe`
- `models/indian/indian_model_metadata_v1_0_0.json`: `ba37d8c32094df0c12e437dd7b1ff4ec09ef9e933bedac70e16a34ead63b7e96`
- `database/predictions.db`: `7fcff08e8575a49997618eb701aec36d90109450c5450e585e950c64868fe921`

The Ames and Indian model hashes match their pre-Step-3.4 values. The original SQLite database checksum is unchanged. No production PostgreSQL prediction/history/user records were deleted or truncated.

## 9. Remaining Limitations

- Indian prices are estimates from public listing (asking) data, not registered sale deeds.
- The empirical 80% interval is not a calibrated probabilistic guarantee.
- Kolkata remains low confidence due to limited support.
- Unseen localities receive a warning because accuracy decreases outside training localities.
- Luxury listing errors remain larger than the lower and middle price bands.
- Salem and Coimbatore remain explicitly unsupported until independently authorized property datasets are acquired and trained.

## 10. Final Status

**PASS**
