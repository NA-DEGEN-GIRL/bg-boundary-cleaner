$ErrorActionPreference = "Continue"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

$env:UV_LINK_MODE = "copy"
uv sync --extra dev --quiet
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

uv run --no-sync pyinstaller BoundaryCleanerFolder.spec --noconfirm --clean --log-level WARN
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

uv run --no-sync python scripts\prune_folder_dist.py
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "Built dist\BoundaryCleanerFolder\BoundaryCleaner.exe"
