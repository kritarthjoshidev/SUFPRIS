$ErrorActionPreference = "Stop"

New-Item -ItemType Directory -Force -Path "repos" | Out-Null

$repos = @(
  @{ name = "anuga_core"; url = "https://github.com/anuga-community/anuga_core.git" },
  @{ name = "SFINCS"; url = "https://github.com/Deltares/SFINCS.git" },
  @{ name = "hydromt_sfincs"; url = "https://github.com/Deltares/hydromt_sfincs.git" },
  @{ name = "context_aware_flood_model"; url = "https://github.com/tcache1/context_aware_flood_model.git" },
  @{ name = "Sen1Floods11"; url = "https://github.com/cloudtostreet/Sen1Floods11.git" },
  @{ name = "DeepSARFlood"; url = "https://github.com/hydrosenselab/DeepSARFlood.git" },
  @{ name = "pysheds"; url = "https://github.com/mdbartos/pysheds.git" },
  @{ name = "ml-flood-prediction"; url = "https://github.com/SammyGIS/ml-flood-prediction.git" },
  @{ name = "Flood-disaster-prediction"; url = "https://github.com/RiccardoSpolaor/Flood-disaster-prediction.git" }
)

foreach ($repo in $repos) {
  $dest = Join-Path "repos" $repo.name
  if (Test-Path $dest) {
    Write-Host "Skip (exists): $($repo.name)"
    continue
  }
  Write-Host "Cloning $($repo.name)..."
  git clone --depth 1 $repo.url $dest
}

Write-Host "Repository clone step complete."
