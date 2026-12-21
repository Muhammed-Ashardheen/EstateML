"""Data collection, exploratory analysis, visualizations, and leakage-free preprocessing."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import joblib
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from config import Config
from src.dataset import load_raw_dataset
from src.transformers import AmesDomainTransformer

# Consistent SaaS chart theme (Forest Green / Emerald / Mint / White)
NAVY = "#064E3B"
BLUE = "#059669"
SOFT_BLUE = "#6EE7B7"
SLATE = "#64748B"
BG_LIGHT = "#F7FAF8"


def inspect_dataset(df: pd.DataFrame) -> dict[str, Any]:
    """Inspect structure, dimensions, column types, missing values, duplicates, and outliers."""
    feature_df = df.drop(columns=[c for c in ("Id", "SalePrice") if c in df.columns])
    numeric_cols = feature_df.select_dtypes(include=[np.number]).columns.tolist()
    categorical_cols = feature_df.select_dtypes(exclude=[np.number]).columns.tolist()

    missing_series = df.isnull().sum()
    missing_nonzero = missing_series[missing_series > 0].sort_values(ascending=False)
    missing_summary = [
        {
            "column": col,
            "missing_count": int(cnt),
            "missing_pct": round(float(cnt / len(df) * 100), 2),
        }
        for col, cnt in missing_nonzero.items()
    ]

    exact_duplicates = int(df.duplicated().sum())
    content_cols = [c for c in df.columns if c != "Id"]
    content_duplicates = int(df.duplicated(subset=content_cols).sum())

    # IQR outlier diagnostics on SalePrice and GrLivArea
    q1_price, q3_price = df["SalePrice"].quantile([0.25, 0.75])
    iqr_price = q3_price - q1_price
    price_outliers = int(
        ((df["SalePrice"] < q1_price - 1.5 * iqr_price) | (df["SalePrice"] > q3_price + 1.5 * iqr_price)).sum()
    )

    leverage_outliers = int(((df["GrLivArea"] > 4000) & (df["SalePrice"] < 300000)).sum())

    return {
        "rows": int(df.shape[0]),
        "columns": int(df.shape[1]),
        "numeric_columns": numeric_cols,
        "categorical_columns": categorical_cols,
        "numeric_count": len(numeric_cols),
        "categorical_count": len(categorical_cols),
        "missing_columns_count": len(missing_summary),
        "missing_summary": missing_summary,
        "exact_duplicates": exact_duplicates,
        "content_duplicates": content_duplicates,
        "sale_price_iqr_outliers": price_outliers,
        "extreme_leverage_outliers": leverage_outliers,
        "first_five_records": df.head(5)[
            [
                "Id",
                "Neighborhood",
                "BldgType",
                "OverallQual",
                "GrLivArea",
                "BedroomAbvGr",
                "FullBath",
                "GarageCars",
                "YearBuilt",
                "SalePrice",
            ]
        ].to_dict(orient="records"),
    }


def compute_eda_summary(df: pd.DataFrame, inspection: dict[str, Any]) -> dict[str, Any]:
    """Compute EDA statistics and Chart.js-ready payloads from the dataset."""
    prices = df["SalePrice"]

    # Histogram bins for Chart.js
    counts, bin_edges = np.histogram(prices, bins=16)
    price_histogram = {
        "labels": [
            f"${int(bin_edges[i] // 1000)}k-${int(bin_edges[i + 1] // 1000)}k"
            for i in range(len(counts))
        ],
        "counts": [int(c) for c in counts],
    }

    # Neighborhood average price (top 12 by median/avg or all sorted)
    nbhd_stats = (
        df.groupby("Neighborhood")["SalePrice"]
        .agg(["count", "mean", "median"])
        .sort_values("mean", ascending=False)
        .reset_index()
    )
    neighborhood_summary = [
        {
            "neighborhood": row["Neighborhood"],
            "count": int(row["count"]),
            "avg_price": round(float(row["mean"]), 2),
            "median_price": round(float(row["median"]), 2),
        }
        for _, row in nbhd_stats.iterrows()
    ]

    qual_stats = (
        df.groupby("OverallQual")["SalePrice"]
        .agg(["count", "mean"])
        .reset_index()
        .sort_values("OverallQual")
    )
    quality_summary = [
        {
            "quality": int(row["OverallQual"]),
            "count": int(row["count"]),
            "avg_price": round(float(row["mean"]), 2),
        }
        for _, row in qual_stats.iterrows()
    ]

    numeric_df = df.drop(columns=["Id"], errors="ignore").select_dtypes(include=[np.number])
    corr_series = numeric_df.corr()["SalePrice"].drop("SalePrice").sort_values(ascending=False)
    top_correlations = [
        {"feature": feat, "correlation": round(float(val), 4)}
        for feat, val in corr_series.head(12).items()
    ]

    return {
        "dataset_profile": Config.DATASET_PROFILE,
        "total_records": int(len(df)),
        "total_columns": int(df.shape[1]),
        "numeric_features": inspection["numeric_count"],
        "categorical_features": inspection["categorical_count"],
        "exact_duplicates": inspection["exact_duplicates"],
        "extreme_leverage_outliers": inspection["extreme_leverage_outliers"],
        "sale_price_iqr_outliers": inspection["sale_price_iqr_outliers"],
        "price_stats": {
            "mean": round(float(prices.mean()), 2),
            "median": round(float(prices.median()), 2),
            "min": round(float(prices.min()), 2),
            "max": round(float(prices.max()), 2),
            "std": round(float(prices.std()), 2),
            "q25": round(float(prices.quantile(0.25)), 2),
            "q75": round(float(prices.quantile(0.75)), 2),
        },
        "price_histogram": price_histogram,
        "neighborhood_summary": neighborhood_summary,
        "quality_summary": quality_summary,
        "top_correlations": top_correlations,
        "missing_top10": inspection["missing_summary"][:10],
    }


def generate_eda_visualizations(df: pd.DataFrame, charts_dir: Path) -> list[str]:
    """Generate and save all Phase 2 EDA visualizations."""
    charts_dir.mkdir(parents=True, exist_ok=True)
    sns.set_theme(style="whitegrid")
    plt.rcParams["axes.edgecolor"] = "#CBD5E1"
    plt.rcParams["axes.linewidth"] = 0.8

    generated_files: list[str] = []

    # 1. House Price Distribution
    fig, ax = plt.subplots(figsize=(9, 5.2))
    sns.histplot(df["SalePrice"] / 1000.0, bins=35, kde=True, color=BLUE, edgecolor="white", ax=ax)
    mean_k = df["SalePrice"].mean() / 1000.0
    median_k = df["SalePrice"].median() / 1000.0
    ax.axvline(mean_k, color=NAVY, linestyle="--", linewidth=2, label=f"Mean: ${mean_k:,.1f}k")
    ax.axvline(median_k, color="#10B981", linestyle="-.", linewidth=2, label=f"Median: ${median_k:,.1f}k")
    ax.set_title("House Selling Price Distribution (Ames, Iowa)", fontsize=13, fontweight="bold", color=NAVY)
    ax.set_xlabel("Selling Price ($ Thousands)", fontsize=11)
    ax.set_ylabel("Number of Properties", fontsize=11)
    ax.legend()
    fig.tight_layout()
    p1 = charts_dir / "sale_price_distribution.png"
    fig.savefig(p1, dpi=150)
    plt.close(fig)
    generated_files.append(p1.name)

    # 2. Correlation Heatmap (Top 12 correlated numeric features + SalePrice)
    numeric_df = df.drop(columns=["Id"], errors="ignore").select_dtypes(include=[np.number])
    top_cols = numeric_df.corr()["SalePrice"].abs().sort_values(ascending=False).head(12).index
    fig, ax = plt.subplots(figsize=(10.5, 8))
    sns.heatmap(
        numeric_df[top_cols].corr(),
        annot=True,
        fmt=".2f",
        cmap="Greens",
        square=True,
        linewidths=0.5,
        cbar_kws={"shrink": 0.8},
        ax=ax,
    )
    ax.set_title("Top Correlated Features Heatmap", fontsize=13, fontweight="bold", color=NAVY)
    fig.tight_layout()
    p2 = charts_dir / "correlation_heatmap.png"
    fig.savefig(p2, dpi=150)
    plt.close(fig)
    generated_files.append(p2.name)

    # 3. Living Area vs Selling Price
    fig, ax = plt.subplots(figsize=(9, 5.2))
    sns.regplot(
        data=df,
        x="GrLivArea",
        y=df["SalePrice"] / 1000.0,
        scatter_kws={"alpha": 0.55, "s": 28, "color": BLUE},
        line_kws={"color": NAVY, "linewidth": 2},
        ax=ax,
    )
    ax.set_title("Above-Grade Living Area vs. Selling Price", fontsize=13, fontweight="bold", color=NAVY)
    ax.set_xlabel("Living Area (sq ft)", fontsize=11)
    ax.set_ylabel("Selling Price ($ Thousands)", fontsize=11)
    fig.tight_layout()
    p3 = charts_dir / "living_area_vs_price.png"
    fig.savefig(p3, dpi=150)
    plt.close(fig)
    generated_files.append(p3.name)

    # 4. Overall Quality vs Selling Price
    fig, ax = plt.subplots(figsize=(9.5, 5.2))
    sns.boxplot(data=df, x="OverallQual", y=df["SalePrice"] / 1000.0, color=SOFT_BLUE, ax=ax)
    ax.set_title("Overall Material & Finish Quality vs. Selling Price", fontsize=13, fontweight="bold", color=NAVY)
    ax.set_xlabel("Overall Quality (1 = Very Poor, 10 = Very Excellent)", fontsize=11)
    ax.set_ylabel("Selling Price ($ Thousands)", fontsize=11)
    fig.tight_layout()
    p4 = charts_dir / "overall_quality_vs_price.png"
    fig.savefig(p4, dpi=150)
    plt.close(fig)
    generated_files.append(p4.name)

    # 5. Bedroom Count vs Selling Price
    fig, ax = plt.subplots(figsize=(9, 5.2))
    sns.boxplot(data=df, x="BedroomAbvGr", y=df["SalePrice"] / 1000.0, color="#A7F3D0", ax=ax)
    ax.set_title("Bedrooms Above Grade vs. Selling Price", fontsize=13, fontweight="bold", color=NAVY)
    ax.set_xlabel("Number of Bedrooms Above Grade", fontsize=11)
    ax.set_ylabel("Selling Price ($ Thousands)", fontsize=11)
    fig.tight_layout()
    p5 = charts_dir / "bedrooms_vs_price.png"
    fig.savefig(p5, dpi=150)
    plt.close(fig)
    generated_files.append(p5.name)

    return generated_files


def build_preprocessing_pipeline(X_sample: pd.DataFrame) -> Pipeline:
    """Construct the Scikit-learn Pipeline + ColumnTransformer without fitting."""
    domain_transformer = AmesDomainTransformer()
    transformed_sample = domain_transformer.transform(X_sample.head(20))

    numeric_features = transformed_sample.select_dtypes(include=[np.number]).columns.tolist()
    categorical_features = transformed_sample.select_dtypes(exclude=[np.number]).columns.tolist()

    numeric_pipeline = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
        ]
    )

    categorical_pipeline = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="most_frequent")),
            (
                "encoder",
                OneHotEncoder(
                    handle_unknown="infrequent_if_exist",
                    min_frequency=5,
                    sparse_output=False,
                ),
            ),
        ]
    )

    column_transformer = ColumnTransformer(
        transformers=[
            ("num", numeric_pipeline, numeric_features),
            ("cat", categorical_pipeline, categorical_features),
        ],
        remainder="drop",
        verbose_feature_names_out=False,
    )

    return Pipeline(
        steps=[
            ("domain", domain_transformer),
            ("preprocessor", column_transformer),
        ]
    )


def extract_training_feature_defaults(X_train: pd.DataFrame) -> dict[str, Any]:
    """Compute training-set defaults and allowed categorical values for safe inference."""
    raw_df = X_train.drop(columns=["Id"], errors="ignore")
    defaults: dict[str, Any] = {}
    for col in raw_df.columns:
        if pd.api.types.is_numeric_dtype(raw_df[col]):
            median_val = raw_df[col].median()
            defaults[col] = 0.0 if pd.isna(median_val) else float(median_val)
        else:
            mode_series = raw_df[col].dropna().mode()
            defaults[col] = str(mode_series.iloc[0]) if not mode_series.empty else "None"

    # Compute average garage area per car from training data for coherent inference scaling
    valid_garages = raw_df[(raw_df["GarageCars"] > 0) & (raw_df["GarageArea"] > 0)]
    avg_area_per_car = (
        float(valid_garages["GarageArea"].sum() / valid_garages["GarageCars"].sum())
        if not valid_garages.empty
        else 260.0
    )

    categorical_options = {
        "Neighborhood": sorted(raw_df["Neighborhood"].dropna().astype(str).unique().tolist()),
        "BldgType": sorted(raw_df["BldgType"].dropna().astype(str).unique().tolist()),
        "ExterQual": ["Ex", "Gd", "TA", "Fa"],
        "GarageType": sorted(
            set(raw_df["GarageType"].fillna("None").astype(str).unique().tolist()) | {"None"}
        ),
    }

    return {
        "raw_columns": raw_df.columns.tolist(),
        "defaults": defaults,
        "avg_garage_area_per_car": round(avg_area_per_car, 2),
        "categorical_options": categorical_options,
    }


def split_and_preprocess(
    df: pd.DataFrame,
    test_size: float = 0.2,
    random_state: int = 42,
    remove_train_leverage_outliers: bool = True,
) -> dict[str, Any]:
    """Split raw data into train/validation and fit preprocessing strictly on X_train."""
    df_clean = df.drop_duplicates().copy()
    target_col = Config.DATASET_PROFILE["target_column"]

    X = df_clean.drop(columns=[target_col])
    y = df_clean[target_col].astype(float)

    X_train, X_val, y_train, y_val = train_test_split(
        X, y, test_size=test_size, random_state=random_state
    )

    removed_outliers = 0
    if remove_train_leverage_outliers:
        # Remove only the well-documented Ames leverage anomalies from the TRAINING split
        mask = ~((X_train["GrLivArea"] > 4000) & (y_train < 300000))
        removed_outliers = int((~mask).sum())
        X_train = X_train.loc[mask].copy()
        y_train = y_train.loc[mask].copy()

    pipeline = build_preprocessing_pipeline(X_train)
    X_train_processed = pipeline.fit_transform(X_train)
    X_val_processed = pipeline.transform(X_val)

    feature_names = pipeline.named_steps["preprocessor"].get_feature_names_out().tolist()
    feature_defaults = extract_training_feature_defaults(X_train)

    return {
        "X_train": X_train,
        "X_val": X_val,
        "y_train": y_train,
        "y_val": y_val,
        "X_train_processed": X_train_processed,
        "X_val_processed": X_val_processed,
        "pipeline": pipeline,
        "feature_names": feature_names,
        "feature_defaults": feature_defaults,
        "removed_train_outliers": removed_outliers,
    }


def run_preprocessing_pipeline(
    train_path: Path | None = None,
    auto_download: bool = False,
) -> dict[str, Any]:
    """Execute full Phase 2 preprocessing, EDA summary export, and visualization generation."""
    df = load_raw_dataset(train_path=train_path, auto_download=auto_download)
    inspection = inspect_dataset(df)
    eda_summary = compute_eda_summary(df, inspection)
    charts = generate_eda_visualizations(df, Config.STATIC_CHARTS_DIR)

    split_data = split_and_preprocess(df)

    Config.DATA_PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    Config.MODELS_DIR.mkdir(parents=True, exist_ok=True)

    # Save cleaned dataset snapshot (no target leakage; raw cleaned copy for inspection)
    df.drop_duplicates().to_csv(Config.PROCESSED_TRAIN_PATH, index=False)

    # Save preprocessing pipeline and EDA summary
    joblib.dump(split_data["pipeline"], Config.PREPROCESSOR_PATH)

    eda_summary["generated_charts"] = charts
    eda_summary["train_rows"] = int(len(split_data["X_train"]))
    eda_summary["validation_rows"] = int(len(split_data["X_val"]))
    eda_summary["transformed_feature_count"] = len(split_data["feature_names"])
    eda_summary["removed_train_outliers"] = split_data["removed_train_outliers"]
    eda_summary["feature_defaults"] = split_data["feature_defaults"]

    with open(Config.EDA_SUMMARY_PATH, "w", encoding="utf-8") as fp:
        json.dump(eda_summary, fp, indent=2)

    return {
        "inspection": inspection,
        "eda_summary": eda_summary,
        "split_data": split_data,
        "charts": charts,
    }


if __name__ == "__main__":
    result = run_preprocessing_pipeline(auto_download=True)
    insp = result["inspection"]
    eda = result["eda_summary"]
    print(f"Dataset Dimensions: {insp['rows']} rows x {insp['columns']} columns")
    print(f"Numeric Columns: {insp['numeric_count']} | Categorical Columns: {insp['categorical_count']}")
    print(f"Exact Duplicates: {insp['exact_duplicates']} | Extreme Outliers Removed (Train only): {eda['removed_train_outliers']}")
    print(f"Train Samples: {eda['train_rows']} | Validation Samples: {eda['validation_rows']}")
    print(f"Encoded Feature Matrix Width: {eda['transformed_feature_count']}")
    print(f"Generated Charts: {', '.join(result['charts'])}")
    print("First 5 Records (key columns):")
    print(pd.DataFrame(insp["first_five_records"]).to_string(index=False))
