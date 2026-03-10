from __future__ import annotations

from pathlib import Path

import joblib

from .features import prepare_inference_frame


def load_model(model_path: Path):
    if not model_path.exists():
        raise FileNotFoundError(f"Model not found: {model_path}. Run training first.")
    return joblib.load(model_path)


def predict_risk(model, payload: dict) -> float:
    features = prepare_inference_frame(payload)
    if isinstance(model, dict) and "rf_model" in model and "gb_model" in model:
        weights = model.get("ensemble_weights", {"rf": 0.5, "gb": 0.5})
        rf_p = model["rf_model"].predict_proba(features)[0, 1]
        gb_p = model["gb_model"].predict_proba(features)[0, 1]
        probability = (weights["rf"] * rf_p) + (weights["gb"] * gb_p)
    else:
        probability = model.predict_proba(features)[0, 1]
    return float(probability)


def risk_level(probability: float, high: float, critical: float) -> str:
    if probability >= critical:
        return "Critical"
    if probability >= high:
        return "High"
    if probability >= 0.35:
        return "Moderate"
    return "Low"


def risk_confidence(probability: float) -> float:
    # Confidence proxy based on distance from decision boundary.
    return round(float(min(abs(probability - 0.5) * 2, 1.0)), 4)


def compute_hazard_index(
    payload: dict,
    live_scan_features: dict | None = None,
) -> float:
    rain_24h = min(max(float(payload.get("rain_24h_mm", 0.0)), 0.0) / 180.0, 1.0)
    rain_6h = min(max(float(payload.get("rain_forecast_6h_mm", 0.0)), 0.0) / 60.0, 1.0)
    blockage = min(max(float(payload.get("drain_blockage_index", 0.0)), 0.0), 1.0)
    soil = min(max(float(payload.get("soil_saturation", 0.0)), 0.0), 1.0)
    water_rise = min(max(float(payload.get("water_level_trend", 0.0)), 0.0) / 2.0, 1.0)
    river_proximity = 1.0 - min(max(float(payload.get("distance_to_river_km", 8.0)), 0.0) / 8.0, 1.0)
    impervious = min(max(float(payload.get("impervious_ratio", 0.0)), 0.0), 1.0)
    radar_signal = 0.0
    radar_peak = 0.0
    if live_scan_features:
        radar_signal = min(max(float(live_scan_features.get("radar_signal", 0.0)), 0.0), 1.0)
        radar_peak = min(max(float(live_scan_features.get("radar_peak", 0.0)), 0.0), 1.0)
    radar_mix = (0.6 * radar_peak) + (0.4 * radar_signal)

    hazard = (
        rain_24h * 0.26
        + rain_6h * 0.18
        + blockage * 0.14
        + soil * 0.14
        + water_rise * 0.12
        + river_proximity * 0.08
        + impervious * 0.05
        + radar_mix * 0.03
    )
    return round(float(min(max(hazard, 0.0), 1.0)), 4)


def fuse_risk_probability(
    model_probability: float,
    hazard_index: float,
    readiness_score: float,
) -> float:
    readiness_penalty = max(0.0, (55.0 - float(readiness_score)) / 100.0)
    fused = (
        (float(model_probability) * 0.68)
        + (float(hazard_index) * 0.24)
        + (readiness_penalty * 0.08)
    )
    return round(float(min(max(fused, 0.0), 1.0)), 4)


def exposure_level(payload: dict) -> str:
    distance = max(float(payload.get("distance_to_river_km", 5.0)), 0.0)
    impervious = min(max(float(payload.get("impervious_ratio", 0.0)), 0.0), 1.0)
    slope = max(float(payload.get("slope_deg", 2.0)), 0.0)
    score = (max(0.0, 1.0 - min(distance / 6.0, 1.0)) * 0.5) + (impervious * 0.3) + (
        max(0.0, 1.0 - min(slope / 12.0, 1.0)) * 0.2
    )
    if score >= 0.7:
        return "High Exposure"
    if score >= 0.45:
        return "Moderate Exposure"
    return "Low Exposure"


def generate_recommendations(
    probability: float,
    readiness_score: float,
    payload: dict,
    hazard_index: float | None = None,
) -> list[str]:
    recs: list[str] = []
    blockage = float(payload.get("drain_blockage_index", 0.0))
    rain_forecast = float(payload.get("rain_forecast_6h_mm", 0.0))
    water_trend = float(payload.get("water_level_trend", 0.0))
    distance_river = float(payload.get("distance_to_river_km", 999.0))
    hazard = float(hazard_index) if hazard_index is not None else 0.0

    if probability >= 0.85:
        recs.append("Trigger emergency flood advisory for high-risk households.")
        recs.append("Pre-deploy pumps and response teams to critical junctions.")
    elif probability >= 0.65:
        recs.append("Issue pre-alert to ward officers and citizen channels.")
        recs.append("Keep mobile pumps and sandbags in standby mode.")
    elif probability >= 0.35:
        recs.append("Run preventive inspection for vulnerable drains and culverts.")

    if blockage >= 0.65:
        recs.append("Immediate drain desilting and solid-waste removal required.")
    if rain_forecast >= 35:
        recs.append("Escalate monitoring frequency due to heavy rain forecast (next 6h).")
    if water_trend >= 0.45:
        recs.append("Activate water-level telemetry alerts and patrol low-lying zones.")
    if distance_river <= 2:
        recs.append("Coordinate embankment watch near river-adjacent areas.")
    if readiness_score < 40:
        recs.append("Readiness is low: prioritize equipment, manpower, and route planning.")
    if hazard >= 0.6:
        recs.append("Escalate control room watch with 30-minute update cadence.")
    elif hazard >= 0.4:
        recs.append("Increase sensor polling and field verification in vulnerable pockets.")

    if not recs:
        recs.append("Maintain routine monitoring; current flood risk is under control.")
    return recs
