"""Tests for dataset loading, EDA inspection, and leakage-free preprocessing."""

from __future__ import annotations

import numpy as np
import pytest

from config import Config
from src.data_preprocessing import (
    inspect_dataset,
    split_and_preprocess,
)
from src.dataset import DatasetNotFoundError, load_raw_dataset


def test_raw_dataset_loads_with_expected_schema():
    df = load_raw_dataset(auto_download=False)
    assert df.shape == (1460, 81)
    assert "SalePrice" in df.columns
    assert "GrLivArea" in df.columns
    assert "Neighborhood" in df.columns


def test_missing_dataset_raises_with_kaggle_instructions(tmp_path):
    missing_file = tmp_path / "does_not_exist.csv"
    with pytest.raises(DatasetNotFoundError) as exc_info:
        load_raw_dataset(train_path=missing_file, auto_download=False)
    assert "kaggle.com/competitions/house-prices-advanced-regression-techniques" in str(exc_info.value)


def test_dataset_inspection_metrics():
    df = load_raw_dataset(auto_download=False)
    insp = inspect_dataset(df)
    assert insp["rows"] == 1460
    assert insp["columns"] == 81
    assert insp["exact_duplicates"] == 0
    assert len(insp["first_five_records"]) == 5
    assert insp["missing_columns_count"] > 0


def test_split_and_preprocess_has_no_nan_and_no_leakage():
    df = load_raw_dataset(auto_download=False)
    split = split_and_preprocess(df, test_size=0.2, random_state=42)

    X_train_proc = split["X_train_processed"]
    X_val_proc = split["X_val_processed"]

    assert X_train_proc.shape[0] == len(split["X_train"])
    assert X_val_proc.shape[0] == len(split["X_val"]) == 292
    assert X_train_proc.shape[1] == X_val_proc.shape[1]
    assert not np.isnan(X_train_proc).any()
    assert not np.isnan(X_val_proc).any()
    # Confirm validation rows were not dropped by train-only outlier filtering
    assert split["removed_train_outliers"] == 2
