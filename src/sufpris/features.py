from __future__ import annotations

from typing import Iterable

import pandas as pd


FEATURE_COLUMNS = [
    "elevation_m",
    "slope_deg",
    "drainage_density",
    "impervious_ratio",
    "rain_24h_mm",
    "rain_forecast_6h_mm",
    "distance_to_river_km",
    "drain_blockage_index",
    "soil_saturation",
    "water_level_trend",
]

TARGET_COLUMN = "flood_label"
OPTIONAL_FEATURE_DEFAULTS = {
    "rain_forecast_6h_mm": 0.0,
    "distance_to_river_km": 5.0,
    "drain_blockage_index": 0.35,
    "soil_saturation": 0.35,
    "water_level_trend": 0.0,
}


def validate_columns(df: pd.DataFrame, cols: Iterable[str]) -> None:
    missing = [c for c in cols if c not in df.columns]
    if missing:
        raise ValueError(f"Missing required columns: {missing}")


def _ensure_feature_columns(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    for col, default in OPTIONAL_FEATURE_DEFAULTS.items():
        if col not in out.columns:
            out[col] = default
    for col in FEATURE_COLUMNS:
        out[col] = pd.to_numeric(out[col], errors="coerce")
    if out[FEATURE_COLUMNS].isna().any().any():
        missing = out[FEATURE_COLUMNS].isna().sum()
        bad_cols = [name for name, count in missing.items() if count > 0]
        raise ValueError(f"Invalid numeric values found in: {bad_cols}")
    return out


def prepare_training_frame(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.Series]:
    validate_columns(df, [TARGET_COLUMN])
    out = _ensure_feature_columns(df)
    x = out[FEATURE_COLUMNS].copy()
    x["impervious_ratio"] = x["impervious_ratio"].clip(0.0, 1.0)
    x["drain_blockage_index"] = x["drain_blockage_index"].clip(0.0, 1.0)
    x["soil_saturation"] = x["soil_saturation"].clip(0.0, 1.0)
    x["distance_to_river_km"] = x["distance_to_river_km"].clip(lower=0.0)
    x["rain_24h_mm"] = x["rain_24h_mm"].clip(lower=0.0)
    x["rain_forecast_6h_mm"] = x["rain_forecast_6h_mm"].clip(lower=0.0)
    y = df[TARGET_COLUMN].astype(int)
    return x, y


def prepare_inference_frame(payload: dict) -> pd.DataFrame:
    required = [
        "elevation_m",
        "slope_deg",
        "drainage_density",
        "impervious_ratio",
        "rain_24h_mm",
    ]
    missing = [c for c in required if c not in payload]
    if missing:
        raise ValueError(f"Missing inference features: {missing}")
    row = {}
    for name in FEATURE_COLUMNS:
        if name in payload:
            row[name] = float(payload[name])
        else:
            row[name] = float(OPTIONAL_FEATURE_DEFAULTS.get(name, 0.0))
    frame = pd.DataFrame([row], columns=FEATURE_COLUMNS)
    return _ensure_feature_columns(frame)[FEATURE_COLUMNS]
