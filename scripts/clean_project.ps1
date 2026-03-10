param(
  [switch]$Deep
)

$ErrorActionPreference = "Stop"

Write-Host "Cleaning temporary and generated files..."

# Remove local Python cache folders (excluding .venv and repos).
$cacheDirs = Get-ChildItem -Recurse -Directory -ErrorAction SilentlyContinue |
  Where-Object {
    $_.Name -in @("__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache") -and
    $_.FullName -notlike "*\\.venv\\*" -and
    $_.FullName -notlike "*\\repos\\*"
  }
foreach ($d in $cacheDirs) {
  Remove-Item -Recurse -Force $d.FullName -ErrorAction SilentlyContinue
}

# Remove compiled Python files outside .venv and repos.
$pycFiles = Get-ChildItem -Recurse -File -Include *.pyc,*.pyo -ErrorAction SilentlyContinue |
  Where-Object {
    $_.FullName -notlike "*\\.venv\\*" -and
    $_.FullName -notlike "*\\repos\\*"
  }
foreach ($f in $pycFiles) {
  Remove-Item -Force $f.FullName -ErrorAction SilentlyContinue
}

# Remove generated model/data outputs but keep placeholders.
if (Test-Path "artifacts") {
  Get-ChildItem "artifacts" -File | Where-Object { $_.Name -ne ".gitkeep" } | Remove-Item -Force
}
if (Test-Path "data/raw") {
  Get-ChildItem "data/raw" -File | Where-Object { $_.Name -ne ".gitkeep" } | Remove-Item -Force
}

if ($Deep) {
  Write-Host "Deep clean enabled: removing repos and virtual environment..."
  if (Test-Path "repos") { Remove-Item -Recurse -Force "repos" }
  if (Test-Path ".venv") { Remove-Item -Recurse -Force ".venv" }
}

Write-Host "Project cleaned."
