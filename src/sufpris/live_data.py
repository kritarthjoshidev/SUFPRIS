from __future__ import annotations

import io
import json
import math
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote
from urllib.request import Request, urlopen

from PIL import Image


USER_AGENT = "SUFPRIS/0.3 (+https://localhost)"
_CACHE_LOCK = threading.Lock()
_JSON_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}


@dataclass
class ResolvedLocation:
    name: str
    latitude: float
    longitude: float
    country: str
    timezone: str
    source: str


def _fetch_json(url: str, timeout: int = 20) -> dict[str, Any]:
    now = time.time()
    with _CACHE_LOCK:
        cached = _JSON_CACHE.get(url)
    if cached and cached[0] > now:
        return cached[1]
    req = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(req, timeout=timeout) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    ttl = 120 if "weather-maps" in url else 60
    with _CACHE_LOCK:
        _JSON_CACHE[url] = (now + ttl, payload)
    return payload


def detect_ip_location() -> ResolvedLocation:
    payload = _fetch_json("http://ip-api.com/json/")
    if payload.get("status") != "success":
        raise RuntimeError("Unable to resolve location from IP.")
    return ResolvedLocation(
        name=f'{payload.get("city", "Unknown")}, {payload.get("regionName", "")}'.strip(", "),
        latitude=float(payload["lat"]),
        longitude=float(payload["lon"]),
        country=payload.get("country", "Unknown"),
        timezone=payload.get("timezone", "UTC"),
        source="ip-api",
    )


def geocode_location(query: str) -> ResolvedLocation:
    q = quote(query)
    payload = _fetch_json(
        f"https://geocoding-api.open-meteo.com/v1/search?name={q}&count=1&language=en&format=json"
    )
    results = payload.get("results") or []
    if not results:
        raise RuntimeError(f"Location not found: {query}")
    top = results[0]
    return ResolvedLocation(
        name=f'{top.get("name", query)}, {top.get("country", "")}'.strip(", "),
        latitude=float(top["latitude"]),
        longitude=float(top["longitude"]),
        country=top.get("country", "Unknown"),
        timezone=top.get("timezone", "UTC"),
        source="open-meteo-geocoding",
    )


def resolve_location(
    location_query: str | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
) -> ResolvedLocation:
    if latitude is not None and longitude is not None:
        return ResolvedLocation(
            name="custom-coordinates",
            latitude=float(latitude),
            longitude=float(longitude),
            country="Unknown",
            timezone="UTC",
            source="manual",
        )
    if location_query:
        return geocode_location(location_query)
    return detect_ip_location()


def _latlon_to_tile(lat: float, lon: float, zoom: int) -> tuple[int, int]:
    n = 2**zoom
    x = int((lon + 180.0) / 360.0 * n)
    lat_rad = math.radians(lat)
    y = int((1.0 - math.log(math.tan(lat_rad) + (1.0 / math.cos(lat_rad))) / math.pi) / 2.0 * n)
    return x, y


def fetch_radar_signal(lat: float, lon: float, zoom: int = 6) -> dict[str, Any]:
    try:
        maps = _fetch_json("https://api.rainviewer.com/public/weather-maps.json")
        host = maps.get("host")
        frames = (maps.get("radar") or {}).get("past") or []
        if not host or not frames:
            return {
                "radar_signal": 0.0,
                "radar_peak": 0.0,
                "radar_frame_time_utc": None,
                "radar_tile_url": None,
                "radar_status": "no-radar-frame",
            }
        latest = frames[-1]
        tile_x, tile_y = _latlon_to_tile(lat, lon, zoom)
        tile_url = f"{host}{latest['path']}/256/{zoom}/{tile_x}/{tile_y}/2/1_1.png"
        req = Request(tile_url, headers={"User-Agent": USER_AGENT})
        with urlopen(req, timeout=20) as resp:
            image_bytes = resp.read()
        image = Image.open(io.BytesIO(image_bytes)).convert("RGBA")

        # Sample a local window around tile center to estimate precipitation intensity.
        cx, cy = image.width // 2, image.height // 2
        values = []
        for dx in range(-18, 19):
            for dy in range(-18, 19):
                px = max(0, min(image.width - 1, cx + dx))
                py = max(0, min(image.height - 1, cy + dy))
                _, _, _, alpha = image.getpixel((px, py))
                values.append(alpha / 255.0)
        mean_signal = float(sum(values) / max(len(values), 1))
        peak_signal = float(max(values) if values else 0.0)
        return {
            "radar_signal": round(mean_signal, 4),
            "radar_peak": round(peak_signal, 4),
            "radar_frame_time_utc": datetime.fromtimestamp(
                int(latest["time"]), tz=timezone.utc
            ).isoformat(),
            "radar_tile_url": tile_url,
            "radar_status": "ok",
        }
    except Exception:  # noqa: BLE001
        return {
            "radar_signal": 0.0,
            "radar_peak": 0.0,
            "radar_frame_time_utc": None,
            "radar_tile_url": None,
            "radar_status": "unavailable",
        }


def fetch_weather_snapshot(lat: float, lon: float) -> dict[str, Any]:
    url = (
        "https://api.open-meteo.com/v1/forecast"
        f"?latitude={lat:.5f}&longitude={lon:.5f}"
        "&current=temperature_2m,precipitation,cloud_cover,soil_moisture_0_to_1cm"
        "&hourly=precipitation,precipitation_probability,cloud_cover,soil_moisture_0_to_1cm"
        "&past_hours=24&forecast_hours=6"
    )
    payload = _fetch_json(url)
    hourly = payload.get("hourly") or {}
    precipitation = hourly.get("precipitation") or []
    precip_prob = hourly.get("precipitation_probability") or []
    cloud_cover = hourly.get("cloud_cover") or []
    soil = hourly.get("soil_moisture_0_to_1cm") or []

    past = precipitation[:24] if len(precipitation) >= 24 else precipitation
    future = precipitation[24:30] if len(precipitation) >= 30 else precipitation[-6:]
    future_prob = precip_prob[24:30] if len(precip_prob) >= 30 else precip_prob[-6:]
    future_cloud = cloud_cover[24:30] if len(cloud_cover) >= 30 else cloud_cover[-6:]
    future_soil = soil[24:30] if len(soil) >= 30 else soil[-6:]
    recent = past[-3:] if len(past) >= 3 else past
    previous = past[-6:-3] if len(past) >= 6 else past[:3]

    rain_24h_mm = float(sum(past)) if past else 0.0
    rain_forecast_6h_mm = float(sum(future)) if future else 0.0
    precipitation_probability = (
        float(sum(future_prob) / len(future_prob)) if future_prob else 0.0
    )
    cloud_cover_avg = float(sum(future_cloud) / len(future_cloud)) if future_cloud else 0.0
    soil_now = (
        float(payload.get("current", {}).get("soil_moisture_0_to_1cm"))
        if payload.get("current")
        else None
    )
    soil_now = soil_now if soil_now is not None else (float(sum(future_soil) / len(future_soil)) if future_soil else 0.0)
    trend = (sum(recent) - sum(previous)) / 3 if recent and previous else 0.0
    water_level_trend = max(-2.0, min(2.0, trend))

    return {
        "rain_24h_mm": round(rain_24h_mm, 3),
        "rain_forecast_6h_mm": round(rain_forecast_6h_mm, 3),
        "precipitation_probability": round(precipitation_probability, 2),
        "cloud_cover": round(cloud_cover_avg, 2),
        "soil_moisture": round(max(0.0, min(1.0, soil_now)), 4),
        "water_level_trend": round(water_level_trend, 3),
        "current_temperature_c": float(payload.get("current", {}).get("temperature_2m", 0.0)),
        "weather_observed_at": payload.get("current", {}).get("time"),
        "weather_status": "ok",
    }


def build_live_features(
    weather: dict[str, Any],
    radar: dict[str, Any],
) -> dict[str, float]:
    radar_signal = float(radar.get("radar_signal", 0.0))
    radar_peak = float(radar.get("radar_peak", 0.0))
    cloud = float(weather.get("cloud_cover", 0.0)) / 100.0
    precip_prob = float(weather.get("precipitation_probability", 0.0)) / 100.0
    soil_moisture = float(weather.get("soil_moisture", 0.0))
    blockage = max(0.0, min(1.0, (0.25 * cloud) + (0.2 * precip_prob) + (0.35 * radar_signal)))
    trend = float(weather.get("water_level_trend", 0.0)) + (radar_peak * 0.4)
    return {
        "rain_24h_mm": round(float(weather.get("rain_24h_mm", 0.0)), 3),
        "rain_forecast_6h_mm": round(float(weather.get("rain_forecast_6h_mm", 0.0)), 3),
        "soil_saturation": round(max(0.0, min(1.0, soil_moisture * 1.8)), 3),
        "drain_blockage_index": round(blockage, 3),
        "water_level_trend": round(max(-2.0, min(2.0, trend)), 3),
        "radar_signal": round(radar_signal, 3),
        "radar_peak": round(radar_peak, 3),
    }


def live_scan(
    location_query: str | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
) -> dict[str, Any]:
    location_warning = None
    weather_warning = None
    try:
        location = resolve_location(location_query, latitude, longitude)
    except Exception as exc:  # noqa: BLE001
        # Fallback to IP-based location if custom query fails.
        location = detect_ip_location()
        location_warning = f"Location resolution fallback used: {exc}"
    try:
        weather = fetch_weather_snapshot(location.latitude, location.longitude)
    except Exception as exc:  # noqa: BLE001
        weather = {
            "rain_24h_mm": 0.0,
            "rain_forecast_6h_mm": 0.0,
            "precipitation_probability": 0.0,
            "cloud_cover": 0.0,
            "soil_moisture": 0.25,
            "water_level_trend": 0.0,
            "current_temperature_c": 0.0,
            "weather_observed_at": None,
            "weather_status": "fallback",
        }
        weather_warning = f"Weather fallback used: {exc}"
    radar = fetch_radar_signal(location.latitude, location.longitude)
    live_features = build_live_features(weather, radar)
    return {
        "location": {
            "name": location.name,
            "latitude": location.latitude,
            "longitude": location.longitude,
            "country": location.country,
            "timezone": location.timezone,
            "source": location.source,
        },
        "live_features": live_features,
        "weather_snapshot": weather,
        "satellite_scan": radar,
        "scan_warnings": {
            "location_warning": location_warning,
            "weather_warning": weather_warning,
        },
        "scanned_at_utc": datetime.now(timezone.utc).isoformat(),
    }
