# SUFPRIS Advanced Kit

Smart Urban Flood Prediction and Readiness Intelligence System (SUFPRIS).

This repository is now structured for a cleaner, push-ready workflow:

- Core product code: `src/sufpris`, `web`, `config`, `scripts`
- Heavy third-party repos: **excluded from git** via `.gitignore` (`repos/`)
- Generated outputs: not committed (`artifacts/`, `data/raw/`)

## Features

- Ensemble flood model (RandomForest + GradientBoosting)
- Self-healing startup:
  - auto-trains baseline model if artifacts are missing
  - auto-restores `metrics` endpoint after cleanup
- Risk fusion engine:
  - model probability
  - live hazard index
  - readiness penalty
- Live location scan:
  - geocoding / IP fallback
  - weather snapshot (Open-Meteo)
  - radar signal proxy (RainViewer)
- Auto-scan scheduler with background runs
- Run history tracking (`/runs/recent`)
- Web command center dashboard

## Quick Start

```powershell
powershell -ExecutionPolicy Bypass -File scripts/setup.ps1
powershell -ExecutionPolicy Bypass -File scripts/run_api.ps1
```

Open:

`http://127.0.0.1:8000`

## Core Endpoints

- `GET /health`
- `GET /metrics`
- `GET /runs/recent?limit=20`
- `POST /predict`
- `POST /predict-batch`
- `POST /scenario`
- `POST /scan-live`
- `POST /scan-live/batch`
- `POST /auto-scan/start`
- `POST /auto-scan/stop`
- `GET /auto-scan/status`

## Optional Repo Clone (for research modules)

`repos/` is ignored for clean git history. Re-clone when needed:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/clone_repos.ps1
```

## Cleanup Before Commit

```powershell
powershell -ExecutionPolicy Bypass -File scripts/clean_project.ps1
```

Deep cleanup (also removes `.venv` and `repos/`):

```powershell
powershell -ExecutionPolicy Bypass -File scripts/clean_project.ps1 -Deep
```

## Notes

- Live mode is near-real-time guidance, not certified flood warning.
- For higher precision, plug local drainage GIS + IoT sensor feeds + municipal flood labels.
