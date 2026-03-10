from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict

import yaml


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "config" / "pipeline.yaml"


@dataclass(frozen=True)
class PipelinePaths:
    train_csv: Path
    model_path: Path
    metrics_path: Path


@dataclass(frozen=True)
class TrainingConfig:
    random_seed: int
    test_size: float
    n_estimators: int
    max_depth: int


@dataclass(frozen=True)
class InferenceConfig:
    risk_threshold_high: float
    risk_threshold_critical: float


@dataclass(frozen=True)
class PipelineConfig:
    paths: PipelinePaths
    training: TrainingConfig
    inference: InferenceConfig


def _read_yaml(path: Path) -> Dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"Config not found: {path}")
    with path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def load_config(path: str | Path | None = None) -> PipelineConfig:
    cfg_path = Path(path) if path else DEFAULT_CONFIG
    raw = _read_yaml(cfg_path)
    paths = raw["paths"]
    training = raw["training"]
    inference = raw["inference"]

    pipeline_paths = PipelinePaths(
        train_csv=ROOT / paths["train_csv"],
        model_path=ROOT / paths["model_path"],
        metrics_path=ROOT / paths["metrics_path"],
    )
    train_cfg = TrainingConfig(
        random_seed=int(training["random_seed"]),
        test_size=float(training["test_size"]),
        n_estimators=int(training["n_estimators"]),
        max_depth=int(training["max_depth"]),
    )
    infer_cfg = InferenceConfig(
        risk_threshold_high=float(inference["risk_threshold_high"]),
        risk_threshold_critical=float(inference["risk_threshold_critical"]),
    )
    return PipelineConfig(paths=pipeline_paths, training=train_cfg, inference=infer_cfg)
