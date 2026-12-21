"""Train, cross-validate, compare, and select the best house price regression model."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

import joblib
import numpy as np
from sklearn.compose import TransformedTargetRegressor
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import Ridge, LinearRegression
from sklearn.model_selection import KFold, cross_validate
from sklearn.pipeline import Pipeline
from sklearn.tree import DecisionTreeRegressor
from xgboost import XGBRegressor

from config import Config
from src.data_preprocessing import (
    build_preprocessing_pipeline,
    run_preprocessing_pipeline,
)
from src.evaluate_model import (
    compute_permutation_feature_importance,
    compute_regression_metrics,
    generate_evaluation_charts,
)


def _safe_log_regressor(estimator: Any) -> TransformedTargetRegressor:
    """Wrap estimator with log1p/expm1 target transform for positive skewed house prices."""
    return TransformedTargetRegressor(
        regressor=estimator,
        func=np.log1p,
        inverse_func=np.expm1,
    )


def get_candidate_models(random_state: int = 42) -> dict[str, Any]:
    """Instantiate the five required regression models with disciplined regularization."""
    return {
        "Linear Regression": LinearRegression(),
        "Decision Tree Regressor": _safe_log_regressor(
            DecisionTreeRegressor(
                max_depth=10,
                min_samples_leaf=5,
                random_state=random_state,
            )
        ),
        "Random Forest Regressor": _safe_log_regressor(
            RandomForestRegressor(
                n_estimators=250,
                max_depth=18,
                min_samples_leaf=2,
                random_state=random_state,
                n_jobs=-1,
            )
        ),
        "Gradient Boosting Regressor": _safe_log_regressor(
            GradientBoostingRegressor(
                n_estimators=300,
                learning_rate=0.05,
                max_depth=4,
                subsample=0.85,
                random_state=random_state,
            )
        ),
        "XGBoost Regressor": _safe_log_regressor(
            XGBRegressor(
                n_estimators=400,
                learning_rate=0.05,
                max_depth=4,
                subsample=0.85,
                colsample_bytree=0.8,
                reg_alpha=0.1,
                reg_lambda=1.0,
                random_state=random_state,
                n_jobs=-1,
            )
        ),
    }


def train_and_evaluate_models(auto_download: bool = False) -> dict[str, Any]:
    """Run preprocessing, train 5 models with CV, select best on validation RMSE, and persist."""
    prep_result = run_preprocessing_pipeline(auto_download=auto_download)
    split_data = prep_result["split_data"]

    X_train = split_data["X_train"]
    X_val = split_data["X_val"]
    y_train = split_data["y_train"]
    y_val = split_data["y_val"]
    X_train_proc = split_data["X_train_processed"]
    X_val_proc = split_data["X_val_processed"]
    fitted_preprocessor = split_data["pipeline"]

    candidates = get_candidate_models(random_state=42)
    cv = KFold(n_splits=5, shuffle=True, random_state=42)

    comparison_results: list[dict[str, Any]] = []
    trained_models: dict[str, Any] = {}
    val_predictions: dict[str, np.ndarray] = {}

    for model_name, estimator in candidates.items():
        # Leakage-free 5-fold cross-validation using an unfitted preprocessing pipeline per fold
        cv_pipeline = Pipeline(
            steps=[
                ("preprocessing", build_preprocessing_pipeline(X_train)),
                ("model", estimator),
            ]
        )
        cv_scores = cross_validate(
            cv_pipeline,
            X_train,
            y_train,
            cv=cv,
            scoring={
                "r2": "r2",
                "neg_rmse": "neg_root_mean_squared_error",
                "neg_mae": "neg_mean_absolute_error",
            },
            n_jobs=-1,
        )

        # Fit on full training split
        estimator.fit(X_train_proc, y_train)
        train_pred = np.clip(estimator.predict(X_train_proc), a_min=0.0, a_max=None)
        val_pred = np.clip(estimator.predict(X_val_proc), a_min=0.0, a_max=None)

        train_metrics = compute_regression_metrics(y_train.to_numpy(), train_pred)
        val_metrics = compute_regression_metrics(y_val.to_numpy(), val_pred)

        trained_models[model_name] = estimator
        val_predictions[model_name] = val_pred

        comparison_results.append(
            {
                "model_name": model_name,
                "train_metrics": train_metrics,
                "validation_metrics": val_metrics,
                "cv_metrics": {
                    "cv_r2_mean": round(float(np.mean(cv_scores["test_r2"])), 4),
                    "cv_r2_std": round(float(np.std(cv_scores["test_r2"])), 4),
                    "cv_rmse_mean": round(float(-np.mean(cv_scores["test_neg_rmse"])), 2),
                    "cv_mae_mean": round(float(-np.mean(cv_scores["test_neg_mae"])), 2),
                },
            }
        )

    # Select best model strictly by validation performance (lowest validation RMSE, tie-break highest R2)
    comparison_results.sort(
        key=lambda item: (item["validation_metrics"]["rmse"], -item["validation_metrics"]["r2"])
    )
    best_entry = comparison_results[0]
    best_model_name = best_entry["model_name"]
    best_model = trained_models[best_model_name]
    best_val_pred = val_predictions[best_model_name]

    # Save best model + preprocessing pipeline
    Config.MODELS_DIR.mkdir(parents=True, exist_ok=True)
    joblib.dump(best_model, Config.MODEL_PATH)
    joblib.dump(fitted_preprocessor, Config.PREPROCESSOR_PATH)

    # Permutation importance on raw validation features (leakage-free explainability)
    feature_importance = compute_permutation_feature_importance(
        preprocessing_pipeline=fitted_preprocessor,
        model=best_model,
        X_val=X_val,
        y_val=y_val,
        top_n=15,
    )

    eval_charts = generate_evaluation_charts(
        comparison_results=comparison_results,
        feature_importance=feature_importance,
        y_val=y_val.to_numpy(),
        y_val_pred=best_val_pred,
        best_model_name=best_model_name,
        charts_dir=Config.STATIC_CHARTS_DIR,
    )

    # Sample actual vs predicted validation records for Dashboard interactive chart
    sample_indices = np.argsort(y_val.to_numpy())
    if len(sample_indices) > 60:
        step = max(1, len(sample_indices) // 60)
        sample_indices = sample_indices[::step][:60]
    actual_vs_predicted_samples = [
        {
            "actual": round(float(y_val.iloc[i]), 2),
            "predicted": round(float(best_val_pred[i]), 2),
        }
        for i in sample_indices
    ]

    metadata = {
        "trained_at_utc": datetime.now(timezone.utc).isoformat(),
        "dataset_profile": Config.DATASET_PROFILE,
        "best_model_name": best_model_name,
        "selection_criterion": "Lowest validation RMSE (never selected on training accuracy alone)",
        "best_validation_metrics": best_entry["validation_metrics"],
        "best_cv_metrics": best_entry["cv_metrics"],
        "model_comparison": comparison_results,
        "feature_importance": feature_importance,
        "actual_vs_predicted_samples": actual_vs_predicted_samples,
        "evaluation_charts": eval_charts,
        "feature_defaults": split_data["feature_defaults"],
        "train_rows": int(len(X_train)),
        "validation_rows": int(len(X_val)),
        "encoded_feature_count": len(split_data["feature_names"]),
    }

    with open(Config.MODEL_METADATA_PATH, "w", encoding="utf-8") as fp:
        json.dump(metadata, fp, indent=2)

    return metadata


if __name__ == "__main__":
    meta = train_and_evaluate_models(auto_download=True)
    print("\n=== MODEL COMPARISON (SORTED BY VALIDATION RMSE) ===")
    for row in meta["model_comparison"]:
        vm = row["validation_metrics"]
        tm = row["train_metrics"]
        cv = row["cv_metrics"]
        print(
            f"{row['model_name']:28s} | "
            f"Val RMSE: ${vm['rmse']:>9,.2f} | Val MAE: ${vm['mae']:>8,.2f} | Val R2: {vm['r2']:.4f} | "
            f"Train R2: {tm['r2']:.4f} | 5-Fold CV R2: {cv['cv_r2_mean']:.4f}"
        )
    print(f"\nSelected Best Model: {meta['best_model_name']}")
    print(f"Top 5 Features: {[f['feature'] for f in meta['feature_importance'][:5]]}")
