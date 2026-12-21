"""Step 3.3 - Train and evaluate the India-focused price model.

Run:  .venv\\Scripts\\python.exe -m src.train_indian_model

Guarantees
----------
* Reads only the cleaned CC0 datasets from Step 3.2 (never modifies them).
* Writes only to ``models/indian/`` and ``reports/indian/`` (new paths).
* Does NOT touch the Ames artifacts, ``models/regional/``, SQLite or PostgreSQL.
* All preprocessing is fit on the training split only; model selection uses the
  validation split; the held-out test split is scored exactly once at the end.
"""
from __future__ import annotations

import hashlib
import json
import platform
import time
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.compose import ColumnTransformer, TransformedTargetRegressor
from sklearn.ensemble import (ExtraTreesRegressor, GradientBoostingRegressor,
                              HistGradientBoostingRegressor, RandomForestRegressor)
from sklearn.impute import SimpleImputer
from sklearn.inspection import permutation_importance
from sklearn.metrics import (mean_absolute_error, mean_squared_error,
                             median_absolute_error, r2_score)
from sklearn.model_selection import GroupKFold, KFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler, TargetEncoder

from src.indian_model import (DEFAULT_ARTIFACT_DIR, FEATURE_SETS, HIGH_CARD_CATEGORICAL,
                              LOW_CARD_CATEGORICAL, METADATA_FILENAME, MODEL_FILENAME,
                              MODEL_VERSION, PIPELINE_FILENAME, RAW_INPUT_COLUMNS,
                              IndianFeatureEngineer)

ROOT = Path(__file__).resolve().parent.parent
REPORT_DIR = ROOT / "reports" / "indian"
SEED = 42
TARGET = "sale_price"
DATASET_NAMES = ["chennai_clean.csv", "bengaluru_clean.csv",
                 "india_other_multicity_clean.csv", "india_all_cities_clean.csv"]
HIGH_CONF_MIN_ROWS = 500
UNSUPPORTED_TARGET_REGIONS = ["Salem", "Coimbatore"]

# Acceptance criteria fixed BEFORE looking at test results.
ACCEPTANCE = {
    "min_test_r2_overall": 0.70,
    "min_mae_improvement_vs_city_median_baseline": 0.25,
    "max_train_val_r2_gap": 0.20,
    "min_test_r2_per_high_conf_city": 0.50,
    "predictions_finite_positive": True,
}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def resolve_dataset(name: str) -> Path:
    for candidate in (ROOT / "data/processed/indian" / name, ROOT / "data/processed" / name):
        if candidate.exists():
            return candidate
    raise FileNotFoundError(f"Cleaned dataset not found: {name}. Run Step 3.2 preparation first.")


def metrics(y_true, y_pred) -> dict:
    y_true = np.asarray(y_true, float)
    y_pred = np.asarray(y_pred, float)
    return {
        "n": int(len(y_true)),
        "r2": float(r2_score(y_true, y_pred)) if len(y_true) > 1 else None,
        "mae": float(mean_absolute_error(y_true, y_pred)),
        "rmse": float(np.sqrt(mean_squared_error(y_true, y_pred))),
        "medae": float(median_absolute_error(y_true, y_pred)),
        "mape_pct": float(np.mean(np.abs(y_pred - y_true) / y_true) * 100),
        "r2_log": float(r2_score(np.log(y_true), np.log(np.clip(y_pred, 1, None)))) if len(y_true) > 1 else None,
    }


def citywise(df: pd.DataFrame, pred) -> dict:
    out = {}
    for city, idx in df.groupby("city").groups.items():
        mask = df.index.isin(idx)
        out[city] = metrics(df.loc[mask, TARGET], np.asarray(pred)[mask])
    return out


# --------------------------------------------------------------------------
# 1. Audit + source-artifact handling
# --------------------------------------------------------------------------
def load_and_audit() -> tuple[pd.DataFrame, dict]:
    paths = {n: resolve_dataset(n) for n in DATASET_NAMES}
    frames = {n: pd.read_csv(p) for n, p in paths.items()}
    audit: dict = {"files": {}}
    for n, f in frames.items():
        audit["files"][n] = {
            "path": str(paths[n].relative_to(ROOT)).replace("\\", "/"),
            "sha256": sha256(paths[n]),
            "rows": int(len(f)), "columns": int(f.shape[1]),
            "exact_duplicates": int(f.duplicated().sum()),
            "cities": f["city"].value_counts().to_dict(),
        }

    def norm(f):
        f = f[list(frames[DATASET_NAMES[3]].columns)].copy()
        for c in f.columns:
            if pd.api.types.is_numeric_dtype(f[c]):
                f[c] = f[c].astype(float).round(4)
            f[c] = f[c].astype(str)
        return f

    def keys(f):
        return set(pd.util.hash_pandas_object(norm(f), index=False))

    def same_rows(a, b):
        cols = list(a.columns)
        return norm(a).sort_values(cols).reset_index(drop=True).equals(
            norm(b).sort_values(cols).reset_index(drop=True))

    ch, bl, oth, allc = (frames[n] for n in DATASET_NAMES)
    audit["cross_dataset"] = {
        "chennai_overlap_with_other_multicity": len(keys(ch) & keys(oth)),
        "bengaluru_rows_missing_from_other_multicity": len(keys(bl) - keys(oth)),
        "all_cities_equals_chennai_union_other": same_rows(allc, pd.concat([ch, oth], ignore_index=True)),
        "all_cities_rows": int(len(allc)),
        "chennai_plus_other_rows": int(len(ch) + len(oth)),
    }
    # Training source = the union file only (no double counting of the subsets).
    df = allc.copy()
    df = df[df[TARGET].notna() & (df[TARGET] > 0)].reset_index(drop=True)

    # Source fingerprint (only `amitabhajoy` rows lack the `resale` column).
    is_amit = df["resale"].isna()
    audit["source_mix"] = (
        df.assign(source=np.where(is_amit, "amitabhajoy_bengaluru", "ruchi798_metro"))
        .groupby(["city", "source"]).size().rename("rows").reset_index().to_dict("records")
    )
    # Heterogeneity fixes - mark fields that were NOT observed as missing rather
    # than letting placeholder values masquerade as real measurements.
    fixes = {
        "amitabhajoy_parking_placeholder_zero_to_nan": int((is_amit & (df["parking"] == 0)).sum()),
        "ruchi798_bathrooms_imputed_equal_bedrooms_to_nan": int((~is_amit).sum()),
        "ruchi798_null_amenities_to_known_empty": int((~is_amit & df["amenities"].isna()).sum()),
    }
    df.loc[is_amit, "parking"] = np.nan
    df.loc[~is_amit, "bathrooms"] = np.nan
    df.loc[~is_amit & df["amenities"].isna(), "amenities"] = ""
    audit["heterogeneity_fixes"] = fixes

    feat_cols = ["city", "locality", "property_type", "builtup_area_sqft", "bedrooms"]
    audit["same_core_features_different_price_rows"] = int(df.duplicated(subset=feat_cols, keep=False).sum())
    audit["unique_city_localities"] = int(df[["city", "locality"]].drop_duplicates().shape[0])
    audit["price_inr"] = {k: float(v) for k, v in df[TARGET].describe().items()}
    audit["leakage_columns_present"] = [c for c in df.columns if "per_sqft" in c.lower() or "price_per" in c.lower()]
    return df, audit


# --------------------------------------------------------------------------
# 2. Group-aware, city-stratified 70/15/15 split
# --------------------------------------------------------------------------
def make_split(df: pd.DataFrame) -> pd.Series:
    area_bucket = (df["builtup_area_sqft"] / 25).round().astype(int) * 25
    cluster = (df["city"] + "|" + df["locality"].str.lower() + "|" + df["property_type"] + "|"
               + df["bedrooms"].astype(str) + "|" + area_bucket.astype(str))
    df["property_cluster"] = cluster
    rng = np.random.default_rng(SEED)
    split = pd.Series("train", index=df.index)
    for city, sub in df.groupby("city"):
        sizes = sub.groupby("property_cluster").size()
        order = sizes.index.to_numpy()
        rng.shuffle(order)
        cum = sizes.loc[order].cumsum() / sizes.sum()
        val_c = order[(cum > 0.70) & (cum <= 0.85)]
        test_c = order[cum > 0.85]
        split[sub.index[sub["property_cluster"].isin(val_c)]] = "val"
        split[sub.index[sub["property_cluster"].isin(test_c)]] = "test"
    return split


def build_preprocessor(feature_set: str) -> Pipeline:
    numeric = FEATURE_SETS[feature_set]["numeric"]
    ct = ColumnTransformer([
        ("num", Pipeline([("impute", SimpleImputer(strategy="median", add_indicator=True)),
                          ("scale", StandardScaler())]), numeric),
        ("cat", Pipeline([("impute", SimpleImputer(strategy="most_frequent")),
                          ("onehot", OneHotEncoder(handle_unknown="ignore", sparse_output=False))]),
         LOW_CARD_CATEGORICAL),
        ("locality_te", TargetEncoder(target_type="continuous", smooth="auto",
                                      cv=KFold(n_splits=5, shuffle=True, random_state=SEED)),
         HIGH_CARD_CATEGORICAL),
    ], remainder="drop", verbose_feature_names_out=True)
    return Pipeline([("features", IndianFeatureEngineer()), ("columns", ct)])


def candidate_models() -> dict:
    return {
        "RandomForestRegressor": [
            dict(n_estimators=300, min_samples_leaf=1, max_features=0.5),
            dict(n_estimators=300, min_samples_leaf=3, max_features=0.5),
        ],
        "ExtraTreesRegressor": [
            dict(n_estimators=300, min_samples_leaf=1, max_features=0.7),
            dict(n_estimators=300, min_samples_leaf=3, max_features=0.7),
        ],
        "GradientBoostingRegressor": [
            dict(n_estimators=600, learning_rate=0.05, max_depth=3, subsample=0.8),
            dict(n_estimators=600, learning_rate=0.05, max_depth=5, subsample=0.8),
        ],
        "HistGradientBoostingRegressor": [
            dict(max_iter=800, learning_rate=0.05, max_leaf_nodes=31, l2_regularization=1.0, early_stopping=False),
            dict(max_iter=800, learning_rate=0.05, max_leaf_nodes=63, l2_regularization=1.0, early_stopping=False),
        ],
    }


def make_estimator(name: str, params: dict):
    cls = {"RandomForestRegressor": RandomForestRegressor, "ExtraTreesRegressor": ExtraTreesRegressor,
           "GradientBoostingRegressor": GradientBoostingRegressor,
           "HistGradientBoostingRegressor": HistGradientBoostingRegressor}[name]
    extra = {"n_jobs": -1} if name in ("RandomForestRegressor", "ExtraTreesRegressor") else {}
    est = cls(random_state=SEED, **params, **extra)
    return TransformedTargetRegressor(regressor=est, func=np.log1p, inverse_func=np.expm1, check_inverse=False)


def main() -> dict:
    t0 = time.time()
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    DEFAULT_ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    df, audit = load_and_audit()
    df["split"] = make_split(df)
    tr, va, te = (df[df.split == s].reset_index(drop=True) for s in ("train", "val", "test"))

    clusters = {s: set(d["property_cluster"]) for s, d in (("train", tr), ("val", va), ("test", te))}
    split_info = {
        "strategy": ("City-stratified 70/15/15 split of property clusters "
                     "(city|locality|property_type|bedrooms|area rounded to 25 sq.ft); "
                     "a cluster never spans two splits. Seed=42."),
        "rows": {"train": len(tr), "val": len(va), "test": len(te)},
        "rows_by_city": df.groupby(["city", "split"]).size().unstack(fill_value=0).to_dict("index"),
        "cluster_overlap": {"train_val": len(clusters["train"] & clusters["val"]),
                            "train_test": len(clusters["train"] & clusters["test"]),
                            "val_test": len(clusters["val"] & clusters["test"])},
        "exact_feature_row_overlap_train_test": int(len(
            pd.merge(tr[RAW_INPUT_COLUMNS[:5]].drop_duplicates(), te[RAW_INPUT_COLUMNS[:5]].drop_duplicates()))),
    }
    print("split:", split_info["rows"], "cluster overlap:", split_info["cluster_overlap"])

    X_tr, X_va, X_te = (d[RAW_INPUT_COLUMNS] for d in (tr, va, te))
    y_tr, y_va, y_te = (d[TARGET].to_numpy() for d in (tr, va, te))

    # ---------------- baselines (fit on y_train only) ----------------
    global_med = float(np.median(y_tr))
    city_med = tr.groupby("city")[TARGET].median().to_dict()
    def city_base(d): return d["city"].map(city_med).fillna(global_med).to_numpy()
    baselines = {
        "GlobalMedianBaseline": {"train": metrics(y_tr, np.full(len(y_tr), global_med)),
                                 "val": metrics(y_va, np.full(len(y_va), global_med))},
        "CityMedianBaseline": {"train": metrics(y_tr, city_base(tr)), "val": metrics(y_va, city_base(va))},
    }

    # ---------------- candidate search on validation ----------------
    pre_cache, results = {}, []
    for fs in FEATURE_SETS:
        pre = build_preprocessor(fs)
        Xt_tr = pre.fit_transform(X_tr, np.log1p(y_tr))   # fit on TRAIN only
        Xt_va = pre.transform(X_va)
        pre_cache[fs] = (pre, Xt_tr, Xt_va)
        for name, grid in candidate_models().items():
            for params in grid:
                s = time.time()
                mdl = make_estimator(name, params).fit(Xt_tr, y_tr)
                p_tr, p_va = mdl.predict(Xt_tr), mdl.predict(Xt_va)
                row = {"model": name, "feature_set": fs, "params": params,
                       "train": metrics(y_tr, p_tr), "val": metrics(y_va, p_va),
                       "fit_seconds": round(time.time() - s, 1)}
                row["train_val_r2_gap"] = row["train"]["r2"] - row["val"]["r2"]
                results.append(row)
                print(f"{name:30s} {fs:8s} {params} val R2={row['val']['r2']:.4f} "
                      f"MAE={row['val']['mae']:,.0f} gap={row['train_val_r2_gap']:.3f} ({row['fit_seconds']}s)")

    # Selection: lowest validation MAE among configs meeting the overfit-gap limit.
    eligible = [r for r in results if r["train_val_r2_gap"] <= ACCEPTANCE["max_train_val_r2_gap"]] or results
    best = min(eligible, key=lambda r: (r["val"]["mae"], -r["val"]["r2"]))
    best_per_family = {}
    for r in results:
        cur = best_per_family.get(r["model"])
        if cur is None or r["val"]["mae"] < cur["val"]["mae"]:
            best_per_family[r["model"]] = r
    print("SELECTED:", best["model"], best["feature_set"], best["params"])

    pre_sel, Xt_tr_sel, Xt_va_sel = pre_cache[best["feature_set"]]
    sel_train_only = make_estimator(best["model"], best["params"]).fit(Xt_tr_sel, y_tr)
    p_va_sel = sel_train_only.predict(Xt_va_sel)
    val_city = citywise(va, p_va_sel)

    # Empirical uncertainty from validation residuals (log space).
    resid = np.log(y_va) - np.log(p_va_sel)
    q = {"__overall__": {"q10": float(np.quantile(resid, .10)), "q90": float(np.quantile(resid, .90)), "n": int(len(resid))}}
    for city in va["city"].unique():
        m = (va["city"] == city).to_numpy()
        if m.sum() >= 30:
            q[city] = {"q10": float(np.quantile(resid[m], .10)), "q90": float(np.quantile(resid[m], .90)), "n": int(m.sum())}

    # Permutation importance on the validation split (raw input columns).
    full_pipe = Pipeline([("pre", pre_sel), ("model", sel_train_only)])
    perm_cols = ["city", "locality", "property_type", "builtup_area_sqft", "bedrooms",
                 "bathrooms", "balconies", "parking", "resale", "amenities"]
    pi = permutation_importance(full_pipe, X_va, np.log1p(y_va), n_repeats=5, random_state=SEED,
                                scoring=lambda est, X, y: r2_score(y, np.log1p(est.predict(X))),
                                n_jobs=1)
    importance = sorted(({"feature": c, "mean_r2_log_drop": float(m), "std": float(s)}
                         for c, m, s in zip(perm_cols, pi.importances_mean, pi.importances_std)),
                        key=lambda d: -d["mean_r2_log_drop"])

    # Unseen-locality generalisation diagnostic (train+val only, GroupKFold by city_locality).
    trva = pd.concat([tr, va], ignore_index=True)
    groups = trva["city"] + "::" + trva["locality"].str.lower()
    gkf_pred = np.zeros(len(trva))
    for f_tr, f_va in GroupKFold(n_splits=5).split(trva, groups=groups):
        p = build_preprocessor(best["feature_set"])
        a = p.fit_transform(trva.loc[f_tr, RAW_INPUT_COLUMNS], np.log1p(trva.loc[f_tr, TARGET].to_numpy()))
        m_ = make_estimator(best["model"], best["params"]).fit(a, trva.loc[f_tr, TARGET].to_numpy())
        gkf_pred[f_va] = m_.predict(p.transform(trva.loc[f_va, RAW_INPUT_COLUMNS]))
    unseen_loc = {"overall": metrics(trva[TARGET], gkf_pred), "by_city": citywise(trva, gkf_pred)}

    # ---------------- final refit on train+val; single test evaluation ----------------
    pre_final = build_preprocessor(best["feature_set"])
    y_trva = trva[TARGET].to_numpy()
    Xt_trva = pre_final.fit_transform(trva[RAW_INPUT_COLUMNS], np.log1p(y_trva))
    final_model = make_estimator(best["model"], best["params"]).fit(Xt_trva, y_trva)
    p_te = final_model.predict(pre_final.transform(X_te))
    # Same test scoring for each family's best config & baselines (reported, NOT used for selection).
    family_test = {}
    for fam, r in best_per_family.items():
        pf = build_preprocessor(r["feature_set"])
        a = pf.fit_transform(trva[RAW_INPUT_COLUMNS], np.log1p(y_trva))
        family_test[fam] = metrics(y_te, make_estimator(fam, r["params"]).fit(a, y_trva).predict(pf.transform(X_te)))
    base_test = {"GlobalMedianBaseline": metrics(y_te, np.full(len(y_te), float(np.median(y_trva)))),
                 "CityMedianBaseline": metrics(y_te, te["city"].map(trva.groupby("city")[TARGET].median()).to_numpy())}
    test_overall = metrics(y_te, p_te)
    test_city = citywise(te, p_te)
    known_locs = set(trva["city"] + "::" + trva["locality"].str.lower())
    seen_mask = (te["city"] + "::" + te["locality"].str.lower()).isin(known_locs).to_numpy()
    test_locality_tier = {"seen_locality": metrics(y_te[seen_mask], p_te[seen_mask]),
                          "unseen_locality": metrics(y_te[~seen_mask], p_te[~seen_mask]) if (~seen_mask).sum() > 1 else None}
    train_fit_final = metrics(y_trva, final_model.predict(Xt_trva))

    # Error analysis by price band (test)
    bands = pd.qcut(y_te, 5, labels=["Q1 lowest", "Q2", "Q3", "Q4", "Q5 highest"])
    error_bands = {str(b): {**metrics(y_te[bands == b], p_te[bands == b]),
                            "price_range_inr": [float(y_te[bands == b].min()), float(y_te[bands == b].max())]}
                   for b in bands.categories}
    pred_checks = {"all_finite": bool(np.isfinite(p_te).all()), "all_positive": bool((p_te > 0).all()),
                   "min_pred_inr": float(p_te.min()), "max_pred_inr": float(p_te.max()),
                   "train_target_min_inr": float(y_trva.min()), "train_target_max_inr": float(y_trva.max()),
                   "within_0_5x_to_1_5x_training_range": bool((p_te >= 0.5 * y_trva.min()).all() and (p_te <= 1.5 * y_trva.max()).all())}

    # ---------------- acceptance ----------------
    city_counts = df["city"].value_counts().to_dict()
    high_conf = sorted(c for c, n in city_counts.items() if n >= HIGH_CONF_MIN_ROWS)
    low_conf = sorted(c for c, n in city_counts.items() if n < HIGH_CONF_MIN_ROWS)
    mae_improve = 1 - test_overall["mae"] / base_test["CityMedianBaseline"]["mae"]
    checks = {
        "test_r2_overall": {"value": test_overall["r2"], "threshold": ACCEPTANCE["min_test_r2_overall"],
                            "pass": test_overall["r2"] >= ACCEPTANCE["min_test_r2_overall"]},
        "mae_improvement_vs_city_median": {"value": mae_improve, "threshold": ACCEPTANCE["min_mae_improvement_vs_city_median_baseline"],
                                           "pass": mae_improve >= ACCEPTANCE["min_mae_improvement_vs_city_median_baseline"]},
        "selected_train_val_r2_gap": {"value": best["train_val_r2_gap"], "threshold": ACCEPTANCE["max_train_val_r2_gap"],
                                      "pass": best["train_val_r2_gap"] <= ACCEPTANCE["max_train_val_r2_gap"]},
        "per_city_test_r2_high_conf": {"value": {c: test_city[c]["r2"] for c in high_conf},
                                       "threshold": ACCEPTANCE["min_test_r2_per_high_conf_city"],
                                       "pass": all(test_city[c]["r2"] >= ACCEPTANCE["min_test_r2_per_high_conf_city"] for c in high_conf)},
        "predictions_finite_positive": {"value": pred_checks, "pass": pred_checks["all_finite"] and pred_checks["all_positive"]},
        "zero_cluster_overlap": {"value": split_info["cluster_overlap"], "pass": sum(split_info["cluster_overlap"].values()) == 0},
    }
    overall_pass = all(c["pass"] for c in checks.values())

    # ---------------- persist artifacts (models/indian only) ----------------
    joblib.dump(pre_final, DEFAULT_ARTIFACT_DIR / PIPELINE_FILENAME, compress=3)
    joblib.dump(final_model, DEFAULT_ARTIFACT_DIR / MODEL_FILENAME, compress=3)
    manifest = json.loads((ROOT / "data/processed/indian/dataset_preparation_manifest.json").read_text(encoding="utf-8"))
    loc_by_city = {c: sorted(set(s["locality"].map(lambda v: " ".join(str(v).split()).title())))
                   for c, s in trva.groupby("city")}
    metadata = {
        "model_version": MODEL_VERSION,
        "model_family": "indian_residential_price",
        "status": "trained_not_integrated (awaiting approval for production integration)",
        "trained_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "selected_model": {"name": best["model"], "feature_set": best["feature_set"], "params": best["params"],
                           "target_transform": "log1p / expm1 (TransformedTargetRegressor)",
                           "final_fit_data": "train + validation (after selection on validation)"},
        "target": {"column": TARGET, "currency": "INR", "unit": "exact rupees"},
        "area_unit": "sq.ft",
        "raw_input_columns": RAW_INPUT_COLUMNS,
        "required_inputs": ["city", "locality", "builtup_area_sqft", "bedrooms"],
        "optional_inputs": ["property_type", "bathrooms", "balconies", "parking", "resale", "amenities"],
        "engineered_feature_names": [str(f) for f in pre_final.named_steps["columns"].get_feature_names_out()],
        "input_ranges": {"builtup_area_sqft": {"min": float(df.builtup_area_sqft.min()), "max": float(df.builtup_area_sqft.max())},
                         "bedrooms": {"min": int(df.bedrooms.min()), "max": int(df.bedrooms.max())}},
        "dataset_provenance": {"sources": manifest["sources"], "training_files": audit["files"],
                               "heterogeneity_fixes": audit["heterogeneity_fixes"]},
        "split": split_info,
        "metrics": {"validation_selected_train_only_model": best["val"], "validation_by_city": val_city,
                    "test_overall": test_overall, "test_by_city": test_city, "test_locality_tier": test_locality_tier,
                    "final_model_train_fit": train_fit_final, "unseen_locality_groupkfold": unseen_loc,
                    "baselines_test": base_test},
        "supported_regions": {
            "supported_high_confidence": [{"city": c, "rows": int(city_counts[c])} for c in high_conf],
            "supported_low_confidence": [{"city": c, "rows": int(city_counts[c]),
                                          "note": "underrepresented; predictions flagged low-confidence"} for c in low_conf],
            "unsupported": [{"city": c, "rows": 0, "note": "no legally usable records; predictions refused"}
                            for c in UNSUPPORTED_TARGET_REGIONS],
        },
        "training_localities": loc_by_city,
        "uncertainty": {"method": "empirical 10th/90th percentiles of validation log-residuals",
                        "validation_log_residual_quantiles": q},
        "feature_importance_permutation_validation": importance,
        "acceptance_checks": checks, "overall_pass": overall_pass,
        "disclaimer": ("Statistical estimate from public CC0 listing data (asking prices, not registered sale deeds). "
                       "Not a professional valuation. Feature importance describes model behaviour, not causation."),
        "environment": {"python": platform.python_version(), "scikit_learn": sklearn.__version__,
                        "pandas": pd.__version__, "numpy": np.__version__},
        "random_seed": SEED,
    }
    (DEFAULT_ARTIFACT_DIR / METADATA_FILENAME).write_text(json.dumps(metadata, indent=2, default=str), encoding="utf-8")
    checksums = {p.name: sha256(p) for p in sorted(DEFAULT_ARTIFACT_DIR.glob("*_v1_0_0.*"))}

    full = {"audit": audit, "split": split_info, "baselines": baselines, "candidates": results,
            "best_per_family": {k: {"feature_set": v["feature_set"], "params": v["params"], "val": v["val"], "train": v["train"]}
                                for k, v in best_per_family.items()},
            "family_test_reporting_only": family_test, "baselines_test": base_test,
            "selected": {k: best[k] for k in ("model", "feature_set", "params", "train", "val", "train_val_r2_gap")},
            "validation_by_city": val_city, "test_overall": test_overall, "test_by_city": test_city,
            "test_locality_tier": test_locality_tier, "error_bands_test": error_bands, "prediction_checks": pred_checks,
            "unseen_locality_groupkfold": unseen_loc, "final_model_train_fit": train_fit_final,
            "feature_importance": importance, "uncertainty": q, "acceptance_checks": checks,
            "overall_pass": overall_pass, "artifact_sha256": checksums,
            "runtime_seconds": round(time.time() - t0, 1)}
    (REPORT_DIR / "step3_3_training_results.json").write_text(json.dumps(full, indent=2, default=str), encoding="utf-8")
    print("TEST:", test_overall)
    print("ACCEPTANCE PASS:", overall_pass, {k: v["pass"] for k, v in checks.items()})
    print("artifacts:", checksums, "runtime", full["runtime_seconds"])
    return full


if __name__ == "__main__":
    main()
