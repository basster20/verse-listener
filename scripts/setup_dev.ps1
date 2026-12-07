# LVX developer setup (Windows x64, Python 3.13.7).
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$python = (Get-Command py -ErrorAction SilentlyContinue)
if (-not $python) { throw "Python launcher 'py' not found. Install Python 3.13.7 from python.org." }
$version = & py -3.13 -c "import sys; print('.'.join(map(str, sys.version_info[:3])))"
if ($version -ne "3.13.7") { throw "Python 3.13.7 is required, found $version." }

if (-not (Test-Path ".venv")) {
    & py -3.13 -m venv .venv
}
& .\.venv\Scripts\python.exe -m pip install --upgrade pip
& .\.venv\Scripts\python.exe -m pip install -r requirements\dev.lock.txt
& .\.venv\Scripts\python.exe -m pip install --no-deps -e .

Write-Host "Environment ready. Next: scripts\verify_environment.ps1"
