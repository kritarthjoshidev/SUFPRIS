$ErrorActionPreference = "Stop"

if (-not (Test-Path ".venv")) {
  powershell -ExecutionPolicy Bypass -File scripts/setup.ps1
}

. .\.venv\Scripts\Activate.ps1
$env:PYTHONPATH = "src"
$env:NO_COLOR = "1"

if (-not (Test-Path "artifacts/flood_risk_model.joblib")) {
  python -m sufpris.main --config config/pipeline.yaml train
  if ($LASTEXITCODE -ne 0) { throw "Model training failed." }
}

uvicorn sufpris.api:app --reload --port 8000 --no-use-colors
