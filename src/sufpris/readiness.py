from __future__ import annotations


def compute_readiness_score(
    drainage_capacity: float,
    flood_history_resilience: float,
    rainfall_resilience: float,
    slope_resilience: float,
) -> float:
    values = [
        float(drainage_capacity),
        float(flood_history_resilience),
        float(rainfall_resilience),
        float(slope_resilience),
    ]
    if any(v < 0 or v > 100 for v in values):
        raise ValueError("Readiness components must be between 0 and 100.")
    score = (
        drainage_capacity * 0.30
        + flood_history_resilience * 0.25
        + rainfall_resilience * 0.25
        + slope_resilience * 0.20
    )
    return round(score, 2)


def readiness_level(score: float) -> str:
    if score >= 75:
        return "Low Risk"
    if score >= 50:
        return "Moderate Risk"
    if score >= 30:
        return "High Risk"
    return "Critical"
