# EstateML — Step 3.3: Indian ML Model Training & Evaluation Report

**Date:** 2026-12-20  **Model version:** `1.0.0`  **Status:** trained, **not integrated** into production (awaiting approval)

## Overall Result: ✅ PASS

All six acceptance criteria were set in code (`ACCEPTANCE` in `src/train_indian_model.py`) **before** the test set was scored, and all of them passed. The held-out test set was scored once, after the model had been chosen on validation results.

| Acceptance check | Threshold | Result | Status |
|---|---|---|---|
| Overall test R² | ≥ 0.70 | **0.7415** | ✅ |
| Test MAE improvement vs. city-median baseline | ≥ 25% | **57.2%** | ✅ |
| Selected model train−validation R² gap | ≤ 0.20 | **0.159** | ✅ |
| Test R² for each high-confidence city | ≥ 0.50 | min **0.678** (Delhi) | ✅ |
| Test predictions finite and positive | required | 2,603/2,603 | ✅ |
| Property-cluster overlap across splits | 0 | **0 / 0 / 0** | ✅ |

> **Honest framing:** This model is trained on public CC0 **listing (asking) prices**, not registered sale deeds. It is a statistical estimate, not a professional valuation. The overall R² of 0.74 is good for listing data but leaves real error: the typical (median) error is about ₹10.1 lakh, and the average error is about 20%.

---

## 1. Dataset Sizes & Geographic Coverage

### 1.1 Input files (read-only, unchanged)

| File | Rows | Exact duplicates | SHA-256 |
|---|---|---|---|
| `data/processed/indian/chennai_clean.csv` | 1,589 | 0 | `077bd5c3…4fc4f0c` |
| `data/processed/indian/bengaluru_clean.csv` | 13,749 | 0 | `e9ada09c…4e115a2` |
| `data/processed/indian/india_other_multicity_clean.csv` | 18,109 | 0 | `07bfe1f0…fe546075` |
| `data/processed/indian/india_all_cities_clean.csv` | 19,698 | 0 | `71acf37e…a7da8346` |

The prompt listed these files under `data/processed/`. They actually live in `data/processed/indian/`, and the training script checks both locations.

**No double counting:** I checked that `india_all_cities` is exactly `chennai` ∪ `other_multicity` (19,698 = 1,589 + 18,109, row-for-row equal), that `chennai` and `other_multicity` share 0 rows, and that `bengaluru` is a strict subset of `other_multicity`. Only the union file is used for training.

### 1.2 City coverage and support tier

| City | Rows | Localities | Source(s) | Support tier |
|---|---|---|---|---|
| Bengaluru | 13,749 | 1,304 | amitabhajoy (12,213) + ruchi798 (1,536) | High confidence |
| Hyderabad | 1,718 | 239 | ruchi798 | High confidence |
| Chennai | 1,589 | 130 | ruchi798 | High confidence |
| Delhi | 1,502 | 103 | ruchi798 | High confidence |
| Mumbai | 1,085 | 236 | ruchi798 | High confidence |
| Kolkata | 55 | 32 | ruchi798 | **Low confidence** (underrepresented; predictions are flagged) |
| Salem | 0 | — | — | **Unsupported** (predictions refused) |
| Coimbatore | 0 | — | — | **Unsupported** (predictions refused) |

There are 2,044 unique (city, locality) pairs in total. The model is a single multi-city model with `city` as a feature, and only apartments plus Bengaluru independent houses are represented.

---

## 2. Duplicate & Leakage Checks

| Check | Result |
|---|---|
| Exact duplicate rows (all 4 files) | 0 |
| Leakage columns (price-per-sq.ft or other target-derived columns) | none present |
| Rows with identical core features but different prices | 6,189 (repeat listings of the same project or floor plan). These are handled by cluster grouping. |
| Property-cluster overlap train↔val / train↔test / val↔test | **0 / 0 / 0** |
| Exact (city, locality, type, area, beds) rows shared between train and test | **0** |
| Preprocessing fit data | `X_train` only (imputers, scaler, one-hot encoder, cross-fitted `TargetEncoder`) |
| Model selection data | Validation split only |
| Test split usage | Scored once, after selection |

### 2.1 Mismatch between the two sources (so the datasets aren't combined blindly)

The two CC0 sources record different fields. Placeholder values were recoded as *missing* so they could not pass as real measurements:

| Issue | Rows | Fix |
|---|---|---|
| amitabhajoy has no parking field (stored as 0) | 12,213 | `parking` → NaN (unknown) |
| ruchi798 `bathrooms` was imputed as equal to `bedrooms` in Step 3.1 | 7,485 | `bathrooms` → NaN (not observed) |
| ruchi798 rows with no amenity flags mean "none", not "unknown" | 1,001 | `amenities` → `""` (known, empty) |

A `core` feature set that uses only fields observed in every row (area, bedrooms, city, locality, property type) was evaluated alongside the `enriched` set. This shows how much the optional fields actually add.

---

## 3. Data Split Methodology

* **Unit of splitting:** a *property cluster*, defined as `city | locality | property_type | bedrooms | area rounded to 25 sq.ft`. Repeat listings of the same floor plan in the same project never appear in two splits.
* **Stratification:** clusters are shuffled and assigned separately within each city, aiming for 70 / 15 / 15 by row count (seed 42).
* **Grouping by locality:** a strict locality-disjoint split would mean the model never sees the neighbourhood of a test property. That isn't how real valuations work, because locality is a legitimate pricing signal. The main split therefore keeps locality information. Generalisation to **unseen localities** is measured separately (§6.3) with a 5-fold `GroupKFold` grouped by (city, locality).

| Split | Rows | Bengaluru | Chennai | Delhi | Hyderabad | Mumbai | Kolkata |
|---|---|---|---|---|---|---|---|
| Train | 14,133 | 10,019 | 1,067 | 1,145 | 1,187 | 679 | 36 |
| Validation | 2,962 | 2,078 | 274 | 183 | 243 | 174 | 10 |
| Test | 2,603 | 1,652 | 248 | 174 | 288 | 232 | 9 |

---

## 4. Preprocessing Pipeline (`models/indian/indian_preprocessing_pipeline_v1_0_0.pkl`)

1. `IndianFeatureEngineer`: a row-by-row step that uses no target information. It normalises city and locality text and builds `city_locality`, `log_builtup_area`, `area_per_bedroom`, `bath_to_bed_ratio`, `amenity_count`, `amenities_known`, and six key amenity flags (lift, gym, pool, security, power backup, clubhouse).
2. `ColumnTransformer` (fit on train only):
   * Numeric: `SimpleImputer(median, add_indicator=True)` → `StandardScaler`
   * `city` and `property_type`: `SimpleImputer(most_frequent)` → `OneHotEncoder(handle_unknown="ignore")`
   * `city_locality` (2,044 levels): `TargetEncoder(continuous, smooth="auto", cv=KFold(5, shuffle, seed 42))`, cross-fitted on log(price). Unseen localities fall back to the overall average.
3. Target: `TransformedTargetRegressor(log1p / expm1)`. This keeps every prediction positive and stops luxury listings from dominating the fit.

---

## 5. Model Comparison & Baselines

16 candidates were trained: 4 model families × 2 hyperparameter configurations × 2 feature sets. The best validation configuration of each family is shown below (full list in `reports/indian/step3_3_training_results.json`).

### 5.1 Validation (used for selection)

| Model | Features | Train R² | Val R² | Val MAE (₹) | Val RMSE (₹) | Val MedAE (₹) | Gap |
|---|---|---|---|---|---|---|---|
| Global median baseline | — | — | −0.086 | 62,71,453 | 1,38,63,078 | 29,98,000 | — |
| City median baseline | — | — | −0.062 | 61,69,212 | 1,37,12,207 | 30,00,000 | — |
| RandomForest (leaf 3) | enriched | 0.844 | 0.728 | 28,12,037 | 69,35,722 | 11,70,930 | 0.116 |
| ExtraTrees (leaf 3) | enriched | 0.854 | 0.708 | 27,87,297 | 71,94,160 | 11,34,404 | 0.146 |
| GradientBoosting (depth 5) | enriched | 0.923 | 0.726 | 27,72,382 | 69,64,376 | 11,37,500 | 0.197 |
| **HistGradientBoosting (31 leaves)** | **enriched** | 0.886 | 0.727 | **27,64,441** | 69,46,812 | **11,18,286** | 0.159 |

**Selection rule:** lowest validation MAE among configurations with a train−val R² gap ≤ 0.20. RF and ExtraTrees with `min_samples_leaf=1` were excluded because their gaps were 0.21–0.31, which indicates overfitting. **Selected: HistGradientBoostingRegressor** (`max_iter=800, learning_rate=0.05, max_leaf_nodes=31, l2_regularization=1.0`) with the enriched feature set.

The top four families are within about 2% of each other on MAE, so the choice is not decisive. HGB also has the lowest MedAE, trains in about 4 s, and handles missing values natively.

**Core vs. enriched features:** HGB on core features had a slightly higher validation R² (0.750 vs. 0.727) but a higher MAE (₹28.24 L vs. ₹27.64 L). The optional fields give only a small benefit, which is consistent with the permutation importances in §7.

### 5.2 Held-out test (scored once; families shown for reference only, not used for selection)

Each model was refit on train + validation before scoring.

| Model | Test R² | Test MAE (₹) | Test RMSE (₹) | Test MedAE (₹) |
|---|---|---|---|---|
| Global median baseline | −0.082 | 58,08,471 | 1,20,76,848 | 28,01,000 |
| City median baseline | −0.059 | 57,92,395 | 1,19,46,975 | 29,00,000 |
| RandomForest | 0.725 | 25,46,157 | 60,84,233 | 10,20,193 |
| ExtraTrees | 0.736 | 24,71,494 | 59,61,763 | 9,81,560 |
| GradientBoosting | 0.747 | 24,69,855 | 58,43,797 | 10,29,975 |
| **HistGradientBoosting (selected)** | **0.742** | **24,78,693** | **59,02,641** | **10,10,858** |

On test, GradientBoosting and ExtraTrees scored slightly better than the selected model. I did not switch to them: choosing a model after seeing test scores would bias the test result. The differences are within noise.

---

## 6. Overall & City-wise Evaluation (selected model)

### 6.1 Overall

| Data | R² | MAE (₹) | RMSE (₹) | MedAE (₹) | MAPE | R² (log scale) |
|---|---|---|---|---|---|---|
| Train (final refit, train+val) | 0.881 | 18,48,874 | 44,25,530 | 8,67,569 | 16.1% | 0.908 |
| Validation (model fit on train only) | 0.727 | 27,64,441 | 69,46,812 | 11,18,286 | 22.4% | 0.828 |
| **Test** | **0.742** | **24,78,693** | **59,02,641** | **10,10,858** | **20.4%** | **0.841** |

### 6.2 City-wise test results

| City | n | R² | MAE (₹) | RMSE (₹) | MedAE (₹) | MAPE |
|---|---|---|---|---|---|---|
| Chennai | 248 | **0.866** | 8,22,678 | 18,13,122 | 4,44,827 | 10.1% |
| Hyderabad | 288 | 0.828 | 18,87,830 | 37,73,108 | 8,62,951 | 17.5% |
| Mumbai | 232 | 0.766 | 34,61,705 | 69,16,190 | 16,66,389 | 24.6% |
| Bengaluru | 1,652 | 0.723 | 27,94,878 | 65,25,454 | 11,78,825 | 22.5% |
| Delhi | 174 | 0.678 | 16,00,800 | 49,88,222 | 4,66,061 | 13.7% |
| Kolkata ⚠️ | 9 | 0.805 | 6,14,036 | 7,12,311 | 4,72,921 | 19.5% |

Kolkata's numbers come from only 9 test rows and are **not statistically meaningful**. Delhi has a low median error but a lower R², because a few luxury listings drive large errors.

Validation city R²: Chennai 0.880, Hyderabad 0.891, Delhi 0.763, Bengaluru 0.747, Mumbai 0.523, Kolkata 0.661 (n=10). Mumbai varied the most between validation and test (0.52 vs. 0.77) because its extreme-price tail is small.

### 6.3 Unseen-locality generalisation

| Diagnostic | R² | MAE (₹) | MedAE (₹) | MAPE |
|---|---|---|---|---|
| Test, locality seen in training (n=2,484) | 0.749 | 23,89,970 | 9,66,851 | 19.7% |
| Test, locality unseen (n=119) | 0.595 | 43,30,703 | 19,06,583 | 34.3% |
| GroupKFold(5) by locality on train+val (n=17,095) | 0.522 | 34,48,447 | 15,57,741 | 29.8% |

GroupKFold R² by city: Hyderabad 0.770, Chennai 0.709, Bengaluru 0.539, Delhi 0.486, **Mumbai 0.317**.

**Takeaway:** accuracy drops noticeably for localities the model has not seen, especially in Mumbai and Delhi. The inference helper returns `locality_seen_in_training`, so the UI can warn users when a prediction is less reliable.

---

## 7. Overfitting, Errors & Feature Importance

* **Overfitting:** the train→validation R² drop is 0.159, within the 0.20 limit. Test R² (0.742) is slightly *above* validation R² (0.727), so there is no sign of the model being tuned to the validation set.
* **Errors by price band** (test quintiles; R² within a narrow band is not meaningful, so MAPE is shown):

| Band | Price range (₹) | MAE (₹) | MedAE (₹) | MAPE |
|---|---|---|---|---|
| Q1 | 11.0 L – 44.2 L | 7,16,257 | 4,72,921 | 21.9% |
| Q2 | 44.3 L – 60.0 L | 8,43,372 | 6,08,657 | 16.3% |
| Q3 | 60.0 L – 84.5 L | 12,72,941 | 8,44,522 | 18.0% |
| Q4 | 84.5 L – 1.35 Cr | 21,33,032 | 15,48,019 | 20.1% |
| Q5 | 1.36 Cr – 18.0 Cr | 74,38,903 | 42,81,890 | 25.7% |

  Luxury listings (Q5) account for most of the RMSE, and the model tends to under-predict at the very top.
* **Prediction range:** test predictions run from ₹11.6 L to ₹17.8 Cr, inside the training target range (₹8 L – ₹36 Cr). All are finite and positive.
* **Uncertainty:** an empirical 80% interval is taken from the 10th and 90th percentiles of validation log-residuals, per city where n ≥ 30. Chennai is about −19% to +23%; Mumbai about −30% to +59%.

### 7.1 Permutation importance (validation set, drop in log-scale R²)

| Rank | Input | Mean drop | ± std |
|---|---|---|---|
| 1 | builtup_area_sqft | 0.747 | 0.013 |
| 2 | city | 0.221 | 0.005 |
| 3 | locality | 0.115 | 0.005 |
| 4 | bedrooms | 0.050 | 0.003 |
| 5 | bathrooms | 0.035 | 0.003 |
| 6 | property_type | 0.030 | 0.002 |
| 7 | amenities | 0.010 | 0.001 |
| 8 | balconies | 0.003 | 0.001 |
| 9 | resale | 0.002 | 0.001 |
| 10 | parking | 0.001 | 0.000 |

Feature importance shows how the **model** behaves. It does not show what causes property prices.

---

## 8. New Artifacts (`models/indian/`)

| File | SHA-256 |
|---|---|
| `indian_price_model_v1_0_0.pkl` | `f36c24ae0ec00027d0b0cbc620d0b7fff5dcaded4074c1cf990e55549dc25005` |
| `indian_preprocessing_pipeline_v1_0_0.pkl` | `1e04c5e1bd52728e66f3c8d6835d38f9cb23a4f27bbaf7e6a5be3e74ba524ebe` |
| `indian_model_metadata_v1_0_0.json` | `ba37d8c32094df0c12e437dd7b1ff4ec09ef9e933bedac70e16a34ead63b7e96` |

**Reproducibility:** the training script was run twice. The model and pipeline `.pkl` files came out **byte-identical** both times. Only the metadata JSON changed, because of its timestamp and a fix to an audit check.

The metadata records: version; training timestamp (UTC); selected model and hyperparameters; target (`INR`, exact rupees); area unit (`sq.ft`); required and optional inputs; engineered feature names; valid input ranges; dataset provenance (both CC0 sources, URLs, archive and file SHA-256s, the excluded kunwar31 dataset); source-mismatch fixes; the split strategy and per-city counts; validation, test, city-wise, locality-tier, GroupKFold and baseline metrics; support tiers by region; known localities per city; uncertainty quantiles; permutation importance; acceptance checks; disclaimer; and library versions (Python 3.13.3, scikit-learn 1.10.0).

The full experiment log is in `reports/indian/step3_3_training_results.json`.

**Inference helper:** `src/indian_model.predict_indian_price(payload)`. It validates required fields and ranges, refuses unsupported cities (`UnsupportedRegionError`), flags Kolkata as low confidence, and returns the INR price, an 80% interval, the locality-seen flag, the model version and a disclaimer.

---

## 9. Test Results

| Suite | Result |
|---|---|
| New `tests/test_indian_model.py` | **25 / 25 passed** |
| Full sandboxed suite (SQLite default + ML + data prep + new tests) | **94 / 94 passed** (previously 69) |
| Live PostgreSQL tests against `estateml_test` | **7 / 7 passed** |
| **Total** | **101 / 101 passed**, 0 failed, 0 skipped |

The new tests cover:
* Feature-engineering behaviour with missing values
* Artifact loading and metadata completeness (INR, sq.ft, CC0, zero split overlap, region tiers)
* Finite, positive predictions within ₹5 L – ₹50 Cr for all 5 supported cities
* A larger home predicted higher than a smaller one in the same locality, for all 5 cities
* Unseen localities and missing optional fields
* Refusal for Salem, Coimbatore, Ames and an empty city
* Kolkata flagged as low confidence
* 5 kinds of invalid input
* No `models/regional/` bundles created
* Ames artifact checksums unchanged

---

## 10. Preservation Checks

| Item | Status |
|---|---|
| `data/raw/train.csv` (Ames) | ✅ SHA-256 unchanged |
| `data/processed/cleaned_train.csv` | ✅ unchanged |
| `data/processed/eda_summary.json` | ✅ unchanged |
| `models/best_model.pkl` | ✅ unchanged (`7eaf7c0a…`) |
| `models/preprocessing_pipeline.pkl` | ✅ unchanged (`8e99c504…`) |
| `models/model_metadata.json` | ✅ unchanged (`5c192bf5…`) |
| `database/predictions.db` (SQLite) | ✅ unchanged (`7fcff08e…`) |
| PostgreSQL `estateml` (checked read-only) | ✅ unchanged: schema_migrations 3, users 0, locations 2, properties 0, model_versions 1, predictions 1, prediction_history 2 (ids 2, 3), feedback 0 |
| `models/regional/` production bundles | ✅ not created, so `get_regional_catalog()` and the active app are unchanged |
| Active production model | ✅ still the Ames model; no route changes |
| Cleaned Indian CSVs and raw files | ✅ read only |
| Raw SQL architecture, no SQLAlchemy | ✅ unchanged |
| Credentials | ✅ never printed or logged |

---

## 11. Modified & Created Files

**Created**
* `src/indian_model.py`: feature engineering, artifact loading, validated inference
* `src/train_indian_model.py`: reproducible audit, split, training, evaluation and artifact export
* `tests/test_indian_model.py`: 25 tests
* `models/indian/indian_price_model_v1_0_0.pkl`
* `models/indian/indian_preprocessing_pipeline_v1_0_0.pkl`
* `models/indian/indian_model_metadata_v1_0_0.json`
* `reports/indian/step3_3_training_results.json`
* `ESTATEML_STEP3_3_INDIAN_MODEL_TRAINING_REPORT.md` (this report)

**Modified:** none of the existing application, configuration, database or ML files.

**Reproduce:** `.\.venv\Scripts\python.exe -m src.train_indian_model` (about 3 minutes on CPU).

---

## 12. Remaining Limitations

1. **Listing prices, not transactions.** Asking prices can differ from final sale prices, and the data has no dates, so market drift can't be modelled.
2. **Bengaluru dominates** (70% of rows), and 89% of those rows come from one source that has no amenity or resale data.
3. **Missing feature groups:** no coordinates, floor, property age, furnishing or construction quality. Location is captured only by the city and locality names.
4. **Weak on unseen localities:** R² is 0.52 overall and 0.32 in Mumbai on unseen localities. The UI should show the `locality_seen_in_training` warning.
5. **Luxury tail:** errors are largest above ₹1.35 Cr (MAPE 25.7%), and the model under-predicts at the extreme top.
6. **Kolkata (n=55)** is low confidence. **Salem and Coimbatore have no data** and are refused, so no Tamil Nadu tier-2 coverage is claimed.
7. **Property types:** only apartments everywhere, plus Bengaluru independent houses. Villas and plots outside Bengaluru are out of scope.
8. **Uncertainty intervals** are empirical, based on validation residuals. They are not calibrated probabilistic intervals.
9. **Not integrated yet:** the Flask routes, `/api/predict` region selection, UI currency switching and `model_versions` database registration are left for the approved integration step (Step 3.4).

**Stopping here, as instructed. No production integration has been done. Waiting for your review.**
