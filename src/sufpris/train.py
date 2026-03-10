from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingClassifier, RandomForestClassifier
from sklearn.metrics import (
    accuracy_score,
    brier_score_loss,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import train_test_split

from .config import PipelineConfig
from .features import FEATURE_COLUMNS, prepare_training_frame


def _build_synthetic_data(rows: int = 2500, seed: int = 42) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    elevation = rng.uniform(2, 110, rows)
    slope = rng.uniform(0.1, 15, rows)
    drainage_density = rng.uniform(0.05, 1.2, rows)
    impervious_ratio = rng.uniform(0.15, 0.95, rows)
    rain_24h_mm = rng.uniform(5, 220, rows)
    rain_forecast_6h_mm = rng.uniform(0, 80, rows)
    distance_to_river_km = rng.uniform(0.05, 12, rows)
    drain_blockage_index = rng.uniform(0, 1, rows)
    soil_saturation = rng.uniform(0, 1, rows)
    water_level_trend = rng.normal(0, 0.65, rows)

    risk_signal = (
        (rain_24h_mm / 220) * 0.45
        + (rain_forecast_6h_mm / 80) * 0.18
        + impervious_ratio * 0.16
        + (1 - (drainage_density / 1.2)) * 0.12
        + drain_blockage_index * 0.12
        + soil_saturation * 0.1
        + np.clip(1 - (distance_to_river_km / 12), 0, 1) * 0.07
        + np.clip(water_level_trend, -1, 1) * 0.06
        + (1 - (slope / 15)) * 0.04
    )
    flood_label = (risk_signal > 0.63).astype(int)

    return pd.DataFrame(
        {
            "elevation_m": elevation,
            "slope_deg": slope,
            "drainage_density": drainage_density,
            "impervious_ratio": impervious_ratio,
            "rain_24h_mm": rain_24h_mm,
            "rain_forecast_6h_mm": rain_forecast_6h_mm,
            "distance_to_river_km": distance_to_river_km,
            "drain_blockage_index": drain_blockage_index,
            "soil_saturation": soil_saturation,
            "water_level_trend": water_level_trend,
            "flood_label": flood_label,
        }
    )


def _load_or_create_training_data(path: Path, seed: int) -> pd.DataFrame:
    if path.exists():
        return pd.read_csv(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    df = _build_synthetic_data(seed=seed)
    df.to_csv(path, index=False)
    return df


def train_model(cfg: PipelineConfig) -> dict:
    df = _load_or_create_training_data(cfg.paths.train_csv, cfg.training.random_seed)
    x, y = prepare_training_frame(df)
    x_train, x_test, y_train, y_test = train_test_split(
        x,
        y,
        test_size=cfg.training.test_size,
        random_state=cfg.training.random_seed,
        stratify=y,
    )

    rf_model = RandomForestClassifier(
        n_estimators=cfg.training.n_estimators,
        max_depth=cfg.training.max_depth,
        random_state=cfg.training.random_seed,
        class_weight="balanced",
    )
    gb_model = GradientBoostingClassifier(
        random_state=cfg.training.random_seed,
        n_estimators=250,
        learning_rate=0.05,
        max_depth=3,
        subsample=0.85,
    )
    rf_model.fit(x_train, y_train)
    gb_model.fit(x_train, y_train)

    rf_proba = rf_model.predict_proba(x_test)[:, 1]
    gb_proba = gb_model.predict_proba(x_test)[:, 1]
    proba = (0.4 * rf_proba) + (0.6 * gb_proba)
    pred = (proba >= 0.5).astype(int)
    metrics = {
        "accuracy": float(accuracy_score(y_test, pred)),
        "f1": float(f1_score(y_test, pred)),
        "precision": float(precision_score(y_test, pred)),
        "recall": float(recall_score(y_test, pred)),
        "roc_auc": float(roc_auc_score(y_test, proba)),
        "brier_score": float(brier_score_loss(y_test, proba)),
        "n_train": int(len(x_train)),
        "n_test": int(len(x_test)),
        "features": FEATURE_COLUMNS,
        "trained_at_utc": datetime.now(timezone.utc).isoformat(),
    }

    cfg.paths.model_path.parent.mkdir(parents=True, exist_ok=True)
    model_bundle = {
        "rf_model": rf_model,
        "gb_model": gb_model,
        "ensemble_weights": {"rf": 0.4, "gb": 0.6},
        "feature_columns": FEATURE_COLUMNS,
    }
    joblib.dump(model_bundle, cfg.paths.model_path)
    cfg.paths.metrics_path.parent.mkdir(parents=True, exist_ok=True)
    cfg.paths.metrics_path.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    return metrics
