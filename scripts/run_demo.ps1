$ErrorActionPreference = "Stop"

if (-not (Test-Path ".venv")) {
  Write-Host "Virtual env not found. Running setup first..."
  .\scripts\setup.ps1
}

. .\.venv\Scripts\Activate.ps1
$env:PYTHONPATH = "src"

python -m sufpris.main --config config/pipeline.yaml train
if ($LASTEXITCODE -ne 0) { throw "Training failed." }
python -m sufpris.main --config config/pipeline.yaml predict --ward_id W-12 --elevation_m 13 --slope_deg 1.9 --drainage_density 0.62 --impervious_ratio 0.78 --rain_24h_mm 145 --rain_forecast_6h_mm 42 --distance_to_river_km 1.8 --drain_blockage_index 0.71 --soil_saturation 0.68 --water_level_trend 0.52 --drainage_capacity 35 --flood_history_resilience 30 --rainfall_resilience 42 --slope_resilience 55
if ($LASTEXITCODE -ne 0) { throw "Prediction failed." }
