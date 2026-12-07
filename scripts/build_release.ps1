# Build the complete LVX Windows x64 bundle (PyInstaller onedir + manifest).
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
& .\.venv\Scripts\python.exe scripts\build_release.py
exit $LASTEXITCODE
