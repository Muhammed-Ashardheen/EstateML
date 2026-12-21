"""Dataset loading utilities with Kaggle-compatible schema validation."""

from __future__ import annotations

from pathlib import Path
import pandas as pd

from config import Config

REQUIRED_CORE_COLUMNS = {
    "SalePrice",
    "GrLivArea",
    "OverallQual",
    "OverallCond",
    "BedroomAbvGr",
    "FullBath",
    "HalfBath",
    "GarageCars",
    "TotalBsmtSF",
    "YearBuilt",
    "YearRemodAdd",
    "Neighborhood",
    "BldgType",
    "ExterQual",
    "GarageType",
}


class DatasetNotFoundError(FileNotFoundError):
    """Raised when the training dataset is missing and cannot be fetched."""


def get_download_instructions(target_path: Path) -> str:
    """Return clear instructions for manually placing the Kaggle dataset."""
    profile = Config.DATASET_PROFILE
    return (
        f"Training dataset not found at '{target_path}'.\n"
        f"Please download the dataset '{profile['name']}' ({profile['region']}) from:\n"
        f"  {profile['source_url']}\n"
        "Steps:\n"
        "  1. Sign in to Kaggle and join the competition to accept its rules.\n"
        "  2. Download 'train.csv' (and optionally 'test.csv').\n"
        f"  3. Place 'train.csv' inside: {target_path.parent}\n"
    )


def validate_dataset_schema(df: pd.DataFrame) -> None:
    """Validate that required dataset columns and target column exist."""
    missing = REQUIRED_CORE_COLUMNS.difference(df.columns)
    if missing:
        raise ValueError(
            f"Dataset is missing required columns: {sorted(missing)}"
        )
    if df.empty:
        raise ValueError("Dataset is empty.")


def fetch_ames_openml_mirror(save_path: Path) -> pd.DataFrame:
    """Fetch the Ames Housing (Kaggle House Prices) dataset via OpenML."""
    from sklearn.datasets import fetch_openml

    bunch = fetch_openml(name="house_prices", version=1, as_frame=True)
    df = bunch.frame.copy()
    # Ensure standard pandas object/numeric dtypes instead of categorical where CSV expects strings
    for col in df.select_dtypes(include=["category"]).columns:
        df[col] = df[col].astype(object)
    validate_dataset_schema(df)
    save_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(save_path, index=False)
    return df


def load_raw_dataset(
    train_path: Path | None = None,
    auto_download: bool = False,
) -> pd.DataFrame:
    """Load the raw Kaggle House Prices training dataset.

    Args:
        train_path: Optional override path to train.csv. Defaults to Config.RAW_TRAIN_PATH.
        auto_download: If True and local CSV is missing, attempts to fetch the authentic
            Ames Housing dataset via OpenML.

    Returns:
        Loaded pandas DataFrame.

    Raises:
        DatasetNotFoundError: If dataset is unavailable locally (and download fails or is disabled).
    """
    path = Path(train_path) if train_path else Config.RAW_TRAIN_PATH
    if path.exists():
        df = pd.read_csv(path)
        validate_dataset_schema(df)
        return df

    if auto_download:
        try:
            return fetch_ames_openml_mirror(path)
        except Exception as exc:  # pragma: no cover - network dependent
            raise DatasetNotFoundError(
                f"{get_download_instructions(path)}\n"
                f"Automatic OpenML fetch also failed: {exc}"
            ) from exc

    raise DatasetNotFoundError(get_download_instructions(path))
