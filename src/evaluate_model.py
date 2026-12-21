"""Model evaluation metrics, permutation explainability, and evaluation charts."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.inspection import permutation_importance
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.pipeline import Pipeline

NAVY = "#064E3B"
BLUE = "#059669"
SOFT_BLUE = "#6EE7B7"
TEAL = "#10B981"


FEATURE_DISPLAY_NAMES: dict[str, str] = {
    "OverallQual": "Overall Quality",
    "GrLivArea": "Above-Grade Living Area (sq ft)",
    "TotalBsmtSF": "Total Basement Area (sq ft)",
    "Neighborhood": "Neighborhood",
    "GarageCars": "Garage Capacity (cars)",
    "GarageArea": "Garage Area (sq ft)",
    "YearBuilt": "Year Built",
    "YearRemodAdd": "Year Remodeled",
    "1stFlrSF": "1st Floor Area (sq ft)",
    "2ndFlrSF": "2nd Floor Area (sq ft)",
    "FullBath": "Full Bathrooms",
    "HalfBath": "Half Bathrooms",
    "BedroomAbvGr": "Bedrooms Above Grade",
    "OverallCond": "Overall Condition",
    "ExterQual": "Exterior Quality",
    "KitchenQual": "Kitchen Quality",
    "BsmtQual": "Basement Quality",
    "BsmtFinSF1": "Finished Basement Area (sq ft)",
    "LotArea": "Lot Area (sq ft)",
    "Fireplaces": "Fireplaces",
    "FireplaceQu": "Fireplace Quality",
    "BldgType": "House / Building Type",
    "GarageType": "Garage Type",
    "MSSubClass": "Dwelling Class",
    "MSZoning": "Zoning Classification",
}


def compute_regression_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, float]:
    """Compute MAE, MSE, RMSE, and R2 score on original target scale."""
    mae = float(mean_absolute_error(y_true, y_pred))
    mse = float(mean_squared_error(y_true, y_pred))
    rmse = float(np.sqrt(mse))
    r2 = float(r2_score(y_true, y_pred))
    return {
        "mae": round(mae, 2),
        "mse": round(mse, 2),
        "rmse": round(rmse, 2),
        "r2": round(r2, 4),
    }


def compute_permutation_feature_importance(
    preprocessing_pipeline: Pipeline,
    model: Any,
    X_val: pd.DataFrame,
    y_val: pd.Series,
    top_n: int = 15,
    random_state: int = 42,
) -> list[dict[str, Any]]:
    """Compute model-agnostic permutation importance on raw validation features."""
    full_pipeline = Pipeline(
        steps=[
            ("preprocessing", preprocessing_pipeline),
            ("model", model),
        ]
    )
    eval_cols = [c for c in X_val.columns if c != "Id"]
    X_val_clean = X_val.copy()

    result = permutation_importance(
        full_pipeline,
        X_val_clean,
        y_val,
        scoring="r2",
        n_repeats=5,
        random_state=random_state,
        n_jobs=-1,
    )

    raw_importances = []
    for idx, col in enumerate(X_val_clean.columns):
        if col not in eval_cols:
            continue
        mean_imp = max(0.0, float(result.importances_mean[idx]))
        std_imp = max(0.0, float(result.importances_std[idx]))
        raw_importances.append(
            {
                "feature": col,
                "label": FEATURE_DISPLAY_NAMES.get(col, col),
                "raw_importance": mean_imp,
                "std": std_imp,
            }
        )

    total_imp = sum(item["raw_importance"] for item in raw_importances) or 1.0
    for item in raw_importances:
        item["importance_pct"] = round(item["raw_importance"] / total_imp * 100.0, 2)
        item["raw_importance"] = round(item["raw_importance"], 5)
        item["std"] = round(item["std"], 5)

    raw_importances.sort(key=lambda x: x["raw_importance"], reverse=True)
    return raw_importances[:top_n]


def generate_evaluation_charts(
    comparison_results: list[dict[str, Any]],
    feature_importance: list[dict[str, Any]],
    y_val: np.ndarray,
    y_val_pred: np.ndarray,
    best_model_name: str,
    charts_dir: Path,
) -> list[str]:
    """Generate model comparison, feature importance, and actual-vs-predicted charts."""
    charts_dir.mkdir(parents=True, exist_ok=True)
    generated: list[str] = []

    # 1. Model Comparison Chart (Validation R2 & Validation RMSE)
    names = [r["model_name"] for r in comparison_results]
    val_r2 = [r["validation_metrics"]["r2"] for r in comparison_results]
    val_rmse_k = [r["validation_metrics"]["rmse"] / 1000.0 for r in comparison_results]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5.2))
    colors1 = [NAVY if n == best_model_name else SOFT_BLUE for n in names]
    bars1 = ax1.barh(names, val_r2, color=colors1)
    ax1.set_xlim(0, 1.05)
    ax1.set_title("Validation R² Score (Higher is Better)", fontsize=12, fontweight="bold", color=NAVY)
    ax1.set_xlabel("R² Score")
    ax1.invert_yaxis()
    for bar, val in zip(bars1, val_r2):
        ax1.text(min(val + 0.015, 0.96), bar.get_y() + bar.get_height() / 2, f"{val:.4f}", va="center", fontsize=9.5)

    colors2 = [NAVY if n == best_model_name else BLUE for n in names]
    bars2 = ax2.barh(names, val_rmse_k, color=colors2)
    ax2.set_title("Validation RMSE in $k (Lower is Better)", fontsize=12, fontweight="bold", color=NAVY)
    ax2.set_xlabel("RMSE ($ Thousands)")
    ax2.invert_yaxis()
    max_rmse = max(val_rmse_k) if val_rmse_k else 50
    ax2.set_xlim(0, max_rmse * 1.2)
    for bar, val in zip(bars2, val_rmse_k):
        ax2.text(val + max_rmse * 0.02, bar.get_y() + bar.get_height() / 2, f"${val:.1f}k", va="center", fontsize=9.5)

    fig.tight_layout()
    p1 = charts_dir / "model_comparison.png"
    fig.savefig(p1, dpi=150)
    plt.close(fig)
    generated.append(p1.name)

    # 2. Feature Importance Chart
    top_feats = feature_importance[:12]
    feat_labels = [f["label"] for f in top_feats]
    feat_pcts = [f["importance_pct"] for f in top_feats]

    fig, ax = plt.subplots(figsize=(10, 5.8))
    bars = ax.barh(feat_labels, feat_pcts, color=BLUE)
    ax.invert_yaxis()
    ax.set_xlabel("Relative Permutation Importance (%)", fontsize=11)
    ax.set_title(
        f"Top Property Features Driving {best_model_name} Predictions\n(Reflects model behavior on validation data; does not imply causation)",
        fontsize=11.5,
        fontweight="bold",
        color=NAVY,
    )
    max_pct = max(feat_pcts) if feat_pcts else 10
    ax.set_xlim(0, max_pct * 1.18)
    for bar, pct in zip(bars, feat_pcts):
        ax.text(pct + max_pct * 0.015, bar.get_y() + bar.get_height() / 2, f"{pct:.1f}%", va="center", fontsize=9.5)
    fig.tight_layout()
    p2 = charts_dir / "feature_importance.png"
    fig.savefig(p2, dpi=150)
    plt.close(fig)
    generated.append(p2.name)

    # 3. Actual vs Predicted Validation Plot
    actual_k = np.asarray(y_val) / 1000.0
    pred_k = np.asarray(y_val_pred) / 1000.0
    min_v = float(min(actual_k.min(), pred_k.min()))
    max_v = float(max(actual_k.max(), pred_k.max()))

    fig, ax = plt.subplots(figsize=(8.2, 6))
    ax.scatter(actual_k, pred_k, alpha=0.65, color=BLUE, edgecolors="white", linewidth=0.5, s=42, label="Validation Properties")
    ax.plot([min_v, max_v], [min_v, max_v], color=NAVY, linestyle="--", linewidth=2, label="Ideal Prediction (y = x)")
    ax.set_title(f"Actual vs. Predicted House Prices — {best_model_name}", fontsize=12.5, fontweight="bold", color=NAVY)
    ax.set_xlabel("Actual Selling Price ($ Thousands)", fontsize=11)
    ax.set_ylabel("Predicted Selling Price ($ Thousands)", fontsize=11)
    ax.legend()
    fig.tight_layout()
    p3 = charts_dir / "actual_vs_predicted.png"
    fig.savefig(p3, dpi=150)
    plt.close(fig)
    generated.append(p3.name)

    return generated
