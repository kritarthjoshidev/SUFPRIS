from __future__ import annotations

import json
import threading
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, model_validator

from .config import load_config
from .live_data import live_scan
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


ROOT = Path(__file__).resolve().parents[2]
WEB_DIR = ROOT / "web"

app = FastAPI(
    title="SUFPRIS API",
    version="0.4.0",
    description="Smart Urban Flood Prediction and Readiness Intelligence API",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

cfg = load_config()
model_bundle = None

RUN_HISTORY_MAX = 200
_run_history: deque[dict[str, Any]] = deque(maxlen=RUN_HISTORY_MAX)
_auto_lock = threading.Lock()
_auto_stop_event = threading.Event()
_auto_thread: threading.Thread | None = None
_auto_state: dict[str, Any] = {
    "enabled": False,
    "interval_seconds": 900,
    "location_query": None,
    "latitude": None,
    "longitude": None,
    "profile": {},
    "last_result": None,
    "last_error": None,
    "runs": 0,
    "updated_at_utc": None,
}


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def _append_history(kind: str, payload: dict, result: dict | None, error: str | None = None) -> None:
    event = {
        "kind": kind,
        "timestamp_utc": _utcnow(),
        "payload": payload,
        "result": result,
        "error": error,
    }
    with _auto_lock:
        _run_history.append(event)


def _validate_location_fields(location_query: str | None, latitude: float | None, longitude: float | None) -> None:
    has_query = bool(location_query and location_query.strip())
    has_lat = latitude is not None
    has_lon = longitude is not None
    if has_lat != has_lon:
        raise ValueError("Provide both latitude and longitude together.")
    if not has_query and not (has_lat and has_lon):
        # This is allowed: API will fallback to IP-based resolution.
        return


class PredictRequest(BaseModel):
    ward_id: str = Field(default="ward-unknown")
    elevation_m: float = Field(..., ge=0)
    slope_deg: float = Field(..., ge=0)
    drainage_density: float = Field(..., ge=0)
    impervious_ratio: float = Field(..., ge=0, le=1)
    rain_24h_mm: float = Field(..., ge=0)
    rain_forecast_6h_mm: float = Field(default=0.0, ge=0)
    distance_to_river_km: float = Field(default=5.0, ge=0)
    drain_blockage_index: float = Field(default=0.35, ge=0, le=1)
    soil_saturation: float = Field(default=0.35, ge=0, le=1)
    water_level_trend: float = Field(default=0.0, ge=-2, le=2)
    drainage_capacity: float = Field(..., ge=0, le=100)
    flood_history_resilience: float = Field(..., ge=0, le=100)
    rainfall_resilience: float = Field(..., ge=0, le=100)
    slope_resilience: float = Field(..., ge=0, le=100)


class BatchPredictRequest(BaseModel):
    wards: list[PredictRequest]


class ScenarioRequest(BaseModel):
    base: PredictRequest
    rain_delta_6h_mm: float = Field(default=25.0, ge=0)
    blockage_delta: float = Field(default=0.15, ge=0)
    water_level_delta: float = Field(default=0.25, ge=0)


class LiveProfile(BaseModel):
    ward_id: str = Field(default="AUTO-WARD")
    elevation_m: float = Field(default=12.0, ge=0)
    slope_deg: float = Field(default=2.0, ge=0)
    drainage_density: float = Field(default=0.55, ge=0)
    impervious_ratio: float = Field(default=0.72, ge=0, le=1)
    distance_to_river_km: float = Field(default=3.0, ge=0)
    drainage_capacity: float = Field(default=45.0, ge=0, le=100)
    flood_history_resilience: float = Field(default=42.0, ge=0, le=100)
    rainfall_resilience: float = Field(default=46.0, ge=0, le=100)
    slope_resilience: float = Field(default=52.0, ge=0, le=100)


class LiveScanRequest(BaseModel):
    location_query: str | None = Field(default=None)
    latitude: float | None = Field(default=None)
    longitude: float | None = Field(default=None)
    profile: LiveProfile = Field(default_factory=LiveProfile)

    @model_validator(mode="after")
    def _validate_location(self):
        _validate_location_fields(self.location_query, self.latitude, self.longitude)
        return self


class LiveBatchRequest(BaseModel):
    location_query: str | None = Field(default=None)
    latitude: float | None = Field(default=None)
    longitude: float | None = Field(default=None)
    profiles: list[LiveProfile]

    @model_validator(mode="after")
    def _validate_location(self):
        _validate_location_fields(self.location_query, self.latitude, self.longitude)
        if not self.profiles:
            raise ValueError("At least one profile is required.")
        return self


class AutoScanRequest(LiveScanRequest):
    interval_seconds: int = Field(default=900, ge=60, le=86400)


def _ensure_model_loaded():
    global model_bundle
    if model_bundle is None:
        try:
            model_bundle = load_model(cfg.paths.model_path)
        except FileNotFoundError as exc:
            raise HTTPException(
                status_code=409,
                detail=f"{exc} Train model first using CLI.",
            ) from exc


def _ensure_artifacts_ready() -> dict[str, Any] | None:
    """
    Ensure model and metrics artifacts exist.
    Returns training metrics if training was triggered, else None.
    """
    need_train = (not cfg.paths.model_path.exists()) or (not cfg.paths.metrics_path.exists())
    if not need_train:
        return None
    metrics = train_model(cfg)
    return metrics


def _predict_one(
    payload: dict,
    live_scan_features: dict | None = None,
    source: str = "manual",
) -> dict:
    _ensure_artifacts_ready()
    _ensure_model_loaded()
    model_probability = predict_risk(model_bundle, payload)
    readiness = compute_readiness_score(
        drainage_capacity=payload["drainage_capacity"],
        flood_history_resilience=payload["flood_history_resilience"],
        rainfall_resilience=payload["rainfall_resilience"],
        slope_resilience=payload["slope_resilience"],
    )
    hazard_index = compute_hazard_index(payload, live_scan_features)
    fused_probability = fuse_risk_probability(model_probability, hazard_index, readiness)
    recommendations = generate_recommendations(
        fused_probability,
        readiness,
        payload,
        hazard_index=hazard_index,
    )
    return {
        "ward_id": payload.get("ward_id", "ward-unknown"),
        "source": source,
        "model_probability": round(model_probability, 4),
        "hazard_index": round(hazard_index, 4),
        "flood_risk_probability": round(fused_probability, 4),
        "fusion_delta": round(fused_probability - model_probability, 4),
        "flood_risk_level": risk_level(
            fused_probability,
            high=cfg.inference.risk_threshold_high,
            critical=cfg.inference.risk_threshold_critical,
        ),
        "risk_confidence": risk_confidence(fused_probability),
        "exposure_level": exposure_level(payload),
        "readiness_score": readiness,
        "readiness_level": readiness_level(readiness),
        "recommended_actions": recommendations,
        "predicted_at_utc": _utcnow(),
    }


@app.on_event("startup")
def startup_warmup() -> None:
    """
    Startup self-healing:
    - if artifacts were cleaned, train baseline model automatically
    - warm model bundle in memory
    """
    global model_bundle
    _ensure_artifacts_ready()
    if model_bundle is None and cfg.paths.model_path.exists():
        model_bundle = load_model(cfg.paths.model_path)


def _build_live_payload(scan_output: dict, profile: LiveProfile) -> dict:
    location = scan_output["location"]
    live_features = scan_output["live_features"]
    return {
        "ward_id": profile.ward_id,
        "elevation_m": profile.elevation_m,
        "slope_deg": profile.slope_deg,
        "drainage_density": profile.drainage_density,
        "impervious_ratio": profile.impervious_ratio,
        "rain_24h_mm": live_features["rain_24h_mm"],
        "rain_forecast_6h_mm": live_features["rain_forecast_6h_mm"],
        "distance_to_river_km": profile.distance_to_river_km,
        "drain_blockage_index": live_features["drain_blockage_index"],
        "soil_saturation": live_features["soil_saturation"],
        "water_level_trend": live_features["water_level_trend"],
        "drainage_capacity": profile.drainage_capacity,
        "flood_history_resilience": profile.flood_history_resilience,
        "rainfall_resilience": profile.rainfall_resilience,
        "slope_resilience": profile.slope_resilience,
        "location_name": location["name"],
        "latitude": location["latitude"],
        "longitude": location["longitude"],
    }


def _run_live_scan_once(req: LiveScanRequest) -> dict:
    scan_output = live_scan(req.location_query, req.latitude, req.longitude)
    payload = _build_live_payload(scan_output, req.profile)
    prediction = _predict_one(
        payload,
        live_scan_features=scan_output["live_features"],
        source="live",
    )
    response = {
        "mode": "live-scan",
        "location": scan_output["location"],
        "scan_features": scan_output["live_features"],
        "weather_snapshot": scan_output["weather_snapshot"],
        "satellite_scan": scan_output["satellite_scan"],
        "prediction": prediction,
        "precision_note": (
            "Near-real-time guidance using public weather and radar layers; "
            "precision improves with local drainage and sensor calibration."
        ),
    }
    return response


def _auto_loop():
    while not _auto_stop_event.is_set():
        with _auto_lock:
            enabled = _auto_state["enabled"]
            location_query = _auto_state["location_query"]
            latitude = _auto_state["latitude"]
            longitude = _auto_state["longitude"]
            interval_seconds = int(_auto_state["interval_seconds"])
            profile_dict = dict(_auto_state.get("profile") or {})
        if not enabled:
            break
        if _auto_stop_event.wait(interval_seconds):
            break
        try:
            req = LiveScanRequest(
                location_query=location_query,
                latitude=latitude,
                longitude=longitude,
                profile=LiveProfile(**profile_dict),
            )
            result = _run_live_scan_once(req)
            with _auto_lock:
                _auto_state["last_result"] = result
                _auto_state["last_error"] = None
                _auto_state["runs"] = int(_auto_state["runs"]) + 1
                _auto_state["updated_at_utc"] = _utcnow()
            _append_history("auto-scan", req.model_dump(), result=result)
        except Exception as exc:  # noqa: BLE001
            with _auto_lock:
                _auto_state["last_error"] = str(exc)
                _auto_state["updated_at_utc"] = _utcnow()
            _append_history("auto-scan", {"profile": profile_dict}, result=None, error=str(exc))


def _start_auto_thread():
    global _auto_thread
    if _auto_thread and _auto_thread.is_alive():
        return
    _auto_stop_event.clear()
    _auto_thread = threading.Thread(target=_auto_loop, daemon=True, name="sufpris-auto-scan")
    _auto_thread.start()


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "service": "sufpris-api"}


@app.get("/metrics")
def metrics() -> dict:
    _ensure_artifacts_ready()
    if not cfg.paths.metrics_path.exists():
        raise HTTPException(status_code=500, detail="Unable to initialize training metrics.")
    data = json.loads(cfg.paths.metrics_path.read_text(encoding="utf-8"))
    return {"metrics": data}


@app.get("/runs/recent")
def runs_recent(limit: int = Query(default=20, ge=1, le=200)) -> dict:
    with _auto_lock:
        items = list(_run_history)[-limit:]
    return {"count": len(items), "events": list(reversed(items))}


@app.post("/predict")
def predict(req: PredictRequest) -> dict:
    payload = req.model_dump()
    result = _predict_one(payload, source="manual")
    _append_history("predict", payload, result=result)
    return result


@app.post("/predict-batch")
def predict_batch(req: BatchPredictRequest) -> dict:
    if not req.wards:
        raise HTTPException(status_code=400, detail="At least one ward payload required.")
    payloads = [item.model_dump() for item in req.wards]
    predictions = [_predict_one(payload, source="manual-batch") for payload in payloads]
    ranked = sorted(predictions, key=lambda x: x["flood_risk_probability"], reverse=True)
    _append_history("predict-batch", {"count": len(payloads)}, result={"count": len(ranked)})
    return {"count": len(ranked), "ranked_predictions": ranked}


@app.post("/scenario")
def scenario(req: ScenarioRequest) -> dict:
    base_payload = req.base.model_dump()
    base_result = _predict_one(base_payload, source="scenario-baseline")

    stress_payload = dict(base_payload)
    stress_payload["rain_forecast_6h_mm"] = stress_payload["rain_forecast_6h_mm"] + req.rain_delta_6h_mm
    stress_payload["drain_blockage_index"] = min(1.0, stress_payload["drain_blockage_index"] + req.blockage_delta)
    stress_payload["water_level_trend"] = min(2.0, stress_payload["water_level_trend"] + req.water_level_delta)
    stress_result = _predict_one(stress_payload, source="scenario-stress")
    heuristic_uplift = min(
        0.22,
        (req.rain_delta_6h_mm / 200.0) + (req.blockage_delta * 0.2) + (req.water_level_delta * 0.12),
    )
    adjusted_probability = min(1.0, stress_result["flood_risk_probability"] + heuristic_uplift)
    stress_result["flood_risk_probability"] = round(adjusted_probability, 4)
    stress_result["flood_risk_level"] = risk_level(
        adjusted_probability,
        high=cfg.inference.risk_threshold_high,
        critical=cfg.inference.risk_threshold_critical,
    )
    stress_result["risk_confidence"] = risk_confidence(adjusted_probability)
    response = {
        "baseline": base_result,
        "stress_test": stress_result,
        "delta_probability": round(
            stress_result["flood_risk_probability"] - base_result["flood_risk_probability"], 4
        ),
    }
    _append_history("scenario", req.model_dump(), result=response)
    return response


@app.post("/scan-live")
def scan_live_endpoint(req: LiveScanRequest) -> dict:
    try:
        result = _run_live_scan_once(req)
        _append_history("scan-live", req.model_dump(), result=result)
        return result
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        _append_history("scan-live", req.model_dump(), result=None, error=str(exc))
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.post("/scan-live/batch")
def scan_live_batch(req: LiveBatchRequest) -> dict:
    try:
        scan_output = live_scan(req.location_query, req.latitude, req.longitude)
        predictions = []
        for profile in req.profiles:
            payload = _build_live_payload(scan_output, profile)
            result = _predict_one(
                payload,
                live_scan_features=scan_output["live_features"],
                source="live-batch",
            )
            predictions.append(result)
        ranked = sorted(predictions, key=lambda x: x["flood_risk_probability"], reverse=True)
        response = {
            "mode": "live-scan-batch",
            "location": scan_output["location"],
            "scan_features": scan_output["live_features"],
            "scan_warnings": scan_output.get("scan_warnings"),
            "count": len(ranked),
            "ranked_predictions": ranked,
        }
        _append_history("scan-live-batch", {"count": len(req.profiles)}, result={"count": len(ranked)})
        return response
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        _append_history("scan-live-batch", {"count": len(req.profiles)}, result=None, error=str(exc))
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.post("/auto-scan/start")
def auto_scan_start(req: AutoScanRequest) -> dict:
    with _auto_lock:
        _auto_state["enabled"] = True
        _auto_state["interval_seconds"] = req.interval_seconds
        _auto_state["location_query"] = req.location_query
        _auto_state["latitude"] = req.latitude
        _auto_state["longitude"] = req.longitude
        _auto_state["profile"] = req.profile.model_dump()
        _auto_state["updated_at_utc"] = _utcnow()
    primed = False
    try:
        first_result = _run_live_scan_once(req)
        with _auto_lock:
            _auto_state["last_result"] = first_result
            _auto_state["last_error"] = None
            _auto_state["runs"] = int(_auto_state["runs"]) + 1
            _auto_state["updated_at_utc"] = _utcnow()
        _append_history("auto-scan-prime", req.model_dump(), result=first_result)
        primed = True
    except Exception as exc:  # noqa: BLE001
        with _auto_lock:
            _auto_state["last_error"] = str(exc)
            _auto_state["updated_at_utc"] = _utcnow()
        _append_history("auto-scan-prime", req.model_dump(), result=None, error=str(exc))
    _start_auto_thread()
    return {"status": "started", "interval_seconds": req.interval_seconds, "primed": primed}


@app.post("/auto-scan/stop")
def auto_scan_stop() -> dict:
    with _auto_lock:
        _auto_state["enabled"] = False
        _auto_state["updated_at_utc"] = _utcnow()
    _auto_stop_event.set()
    _append_history("auto-scan-stop", {}, result={"status": "stopped"})
    return {"status": "stopped"}


@app.get("/auto-scan/status")
def auto_scan_status() -> dict:
    with _auto_lock:
        snapshot = dict(_auto_state)
    snapshot["thread_alive"] = bool(_auto_thread and _auto_thread.is_alive())
    return snapshot


if WEB_DIR.exists():
    app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")


@app.get("/")
def ui() -> FileResponse:
    index_path = WEB_DIR / "index.html"
    if not index_path.exists():
        raise HTTPException(status_code=404, detail="UI not built yet.")
    return FileResponse(index_path)
