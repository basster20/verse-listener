# Run the LVX test suite headlessly (no display, software Qt backend).
param([string[]]$Extra = @())
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$env:PYTHONPATH = "src"
$env:QT_QPA_PLATFORM = "offscreen"
$env:QT_QUICK_BACKEND = "software"
& .\.venv\Scripts\python.exe -m pytest -q @Extra
exit $LASTEXITCODE
