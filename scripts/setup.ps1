$ErrorActionPreference = "Stop"

if (-not (Test-Path ".venv")) {
  python -m venv .venv
  if ($LASTEXITCODE -ne 0) { throw "Failed to create virtual environment." }
}

. .\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { throw "Failed to upgrade pip." }
pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw "Failed to install dependencies." }

Write-Host "Environment ready."
