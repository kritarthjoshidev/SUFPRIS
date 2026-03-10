from __future__ import annotations

import argparse
import json

from .config import load_config
from .predict import (
    compute_hazard_index,
    exposure_level,
    fuse_risk_probability,
    generate_recommendations,
    load_model,
    predict_risk,
    risk_confidence,
    risk_level,
)
from .readiness import compute_readiness_score, readiness_level
from .train import train_model


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="SUFPRIS starter CLI")
    parser.add_argument(
        "--config",
        default="config/pipeline.yaml",
        help="Path to pipeline config YAML",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("train", help="Train baseline flood-risk model")
    subparsers.add_parser("metrics", help="Show latest training metrics")

    predict_parser = subparsers.add_parser("predict", help="Run one prediction")
    predict_parser.add_argument("--ward_id", type=str, default="ward-unknown")
    predict_parser.add_argument("--elevation_m", type=float, required=True)
    predict_parser.add_argument("--slope_deg", type=float, required=True)
    predict_parser.add_argument("--drainage_density", type=float, required=True)
    predict_parser.add_argument("--impervious_ratio", type=float, required=True)
    predict_parser.add_argument("--rain_24h_mm", type=float, required=True)
    predict_parser.add_argument("--rain_forecast_6h_mm", type=float, default=0.0)
    predict_parser.add_argument("--distance_to_river_km", type=float, default=5.0)
    predict_parser.add_argument("--drain_blockage_index", type=float, default=0.35)
    predict_parser.add_argument("--soil_saturation", type=float, default=0.35)
    predict_parser.add_argument("--water_level_trend", type=float, default=0.0)
    predict_parser.add_argument("--drainage_capacity", type=float, required=True)
    predict_parser.add_argument("--flood_history_resilience", type=float, required=True)
    predict_parser.add_argument("--rainfall_resilience", type=float, required=True)
    predict_parser.add_argument("--slope_resilience", type=float, required=True)

    return parser.parse_args()


def main() -> None:
    args = parse_args()
    cfg = load_config(args.config)

    if args.command == "train":
        metrics = train_model(cfg)
        print(json.dumps({"status": "trained", "metrics": metrics}, indent=2))
        return

    if args.command == "metrics":
        if not cfg.paths.metrics_path.exists():
            print(json.dumps({"error": "metrics not found"}, indent=2))
            return
        payload = json.loads(cfg.paths.metrics_path.read_text(encoding="utf-8"))
        print(json.dumps({"metrics": payload}, indent=2))
        return

    if args.command == "predict":
        model = load_model(cfg.paths.model_path)
        payload = {
            "ward_id": args.ward_id,
            "elevation_m": args.elevation_m,
            "slope_deg": args.slope_deg,
            "drainage_density": args.drainage_density,
            "impervious_ratio": args.impervious_ratio,
            "rain_24h_mm": args.rain_24h_mm,
            "rain_forecast_6h_mm": args.rain_forecast_6h_mm,
            "distance_to_river_km": args.distance_to_river_km,
            "drain_blockage_index": args.drain_blockage_index,
            "soil_saturation": args.soil_saturation,
            "water_level_trend": args.water_level_trend,
            "drainage_capacity": args.drainage_capacity,
            "flood_history_resilience": args.flood_history_resilience,
            "rainfall_resilience": args.rainfall_resilience,
            "slope_resilience": args.slope_resilience,
        }
        probability = predict_risk(model, payload)
        readiness = compute_readiness_score(
            drainage_capacity=payload["drainage_capacity"],
            flood_history_resilience=payload["flood_history_resilience"],
            rainfall_resilience=payload["rainfall_resilience"],
            slope_resilience=payload["slope_resilience"],
        )
        hazard_index = compute_hazard_index(payload)
        fused_probability = fuse_risk_probability(probability, hazard_index, readiness)
        output = {
            "ward_id": payload["ward_id"],
            "model_probability": round(probability, 4),
            "hazard_index": round(hazard_index, 4),
            "flood_risk_probability": round(fused_probability, 4),
            "fusion_delta": round(fused_probability - probability, 4),
            "flood_risk_level": risk_level(
                fused_probability,
                high=cfg.inference.risk_threshold_high,
                critical=cfg.inference.risk_threshold_critical,
            ),
            "risk_confidence": risk_confidence(fused_probability),
            "exposure_level": exposure_level(payload),
            "readiness_score": readiness,
            "readiness_level": readiness_level(readiness),
            "recommended_actions": generate_recommendations(
                fused_probability,
                readiness,
                payload,
                hazard_index=hazard_index,
            ),
        }
        print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
