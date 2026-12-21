"""Custom Scikit-learn transformers for deterministic domain cleaning and feature engineering."""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, TransformerMixin

NONE_CATEGORICAL_COLS = [
    "PoolQC",
    "MiscFeature",
    "Alley",
    "Fence",
    "FireplaceQu",
    "GarageType",
    "GarageFinish",
    "GarageQual",
    "GarageCond",
    "BsmtQual",
    "BsmtCond",
    "BsmtExposure",
    "BsmtFinType1",
    "BsmtFinType2",
    "MasVnrType",
]

ZERO_NUMERIC_COLS = [
    "GarageYrBlt",
    "GarageArea",
    "GarageCars",
    "BsmtFinSF1",
    "BsmtFinSF2",
    "BsmtUnfSF",
    "TotalBsmtSF",
    "BsmtFullBath",
    "BsmtHalfBath",
    "MasVnrArea",
]


class AmesDomainTransformer(BaseEstimator, TransformerMixin):
    """Apply stateless semantic imputation and domain feature engineering.

    All operations are strictly row-level and deterministic so no dataset-wide
    statistics are learned here (preventing any train/validation leakage).
    """

    def fit(self, X: pd.DataFrame, y=None):  # noqa: D401
        return self

    def transform(self, X: pd.DataFrame) -> pd.DataFrame:
        df = X.copy()

        if "Id" in df.columns:
            df = df.drop(columns=["Id"])

        for col in NONE_CATEGORICAL_COLS:
            if col in df.columns:
                df[col] = df[col].fillna("None").astype(str)

        for col in ZERO_NUMERIC_COLS:
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0)

        if "MSSubClass" in df.columns:
            df["MSSubClass"] = df["MSSubClass"].fillna(20).astype(int).astype(str)

        # Engineered domain features
        bsmt = pd.to_numeric(df.get("TotalBsmtSF", 0.0), errors="coerce").fillna(0.0)
        flr1 = pd.to_numeric(df.get("1stFlrSF", 0.0), errors="coerce").fillna(0.0)
        flr2 = pd.to_numeric(df.get("2ndFlrSF", 0.0), errors="coerce").fillna(0.0)
        gr_liv = pd.to_numeric(df.get("GrLivArea", 0.0), errors="coerce").fillna(0.0)
        full_bath = pd.to_numeric(df.get("FullBath", 0.0), errors="coerce").fillna(0.0)
        half_bath = pd.to_numeric(df.get("HalfBath", 0.0), errors="coerce").fillna(0.0)
        bsmt_full = pd.to_numeric(df.get("BsmtFullBath", 0.0), errors="coerce").fillna(0.0)
        bsmt_half = pd.to_numeric(df.get("BsmtHalfBath", 0.0), errors="coerce").fillna(0.0)
        yr_sold = pd.to_numeric(df.get("YrSold", 2010), errors="coerce").fillna(2010)
        yr_built = pd.to_numeric(df.get("YearBuilt", 1970), errors="coerce").fillna(1970)
        yr_remod = pd.to_numeric(df.get("YearRemodAdd", yr_built), errors="coerce").fillna(yr_built)
        garage_cars = pd.to_numeric(df.get("GarageCars", 0.0), errors="coerce").fillna(0.0)

        above_sf = np.where((flr1 + flr2) > 0, flr1 + flr2, gr_liv)
        df["TotalSF"] = bsmt + above_sf
        df["TotalBath"] = full_bath + 0.5 * half_bath + bsmt_full + 0.5 * bsmt_half
        df["HouseAge"] = np.clip(yr_sold - yr_built, a_min=0, a_max=None)
        df["YearsSinceRemodel"] = np.clip(yr_sold - yr_remod, a_min=0, a_max=None)
        df["HasGarage"] = (garage_cars > 0).astype(float)
        df["HasBasement"] = (bsmt > 0).astype(float)
        df["HasSecondFloor"] = (flr2 > 0).astype(float)

        return df
