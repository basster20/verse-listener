# Build the LVX bundle and the single-file Windows installer, then hash it.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

& .\.venv\Scripts\python.exe scripts\build_release.py
if ($LASTEXITCODE -ne 0) { throw "Release bundle incomplete; installer not built." }

$iscc = @(
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "$env:ProgramFiles\Inno Setup 6\ISCC.exe"
) | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw "Inno Setup 6 not found. Install it, or deliver dist\LVX as a portable folder." }

& $iscc packaging\VSL.iss
if ($LASTEXITCODE -ne 0) { throw "ISCC failed with exit code $LASTEXITCODE." }

$setup = Get-ChildItem dist\installer\LVX-Setup-*-x64.exe | Select-Object -First 1
if (-not $setup) { throw "Installer output missing." }
$hash = (Get-FileHash $setup.FullName -Algorithm SHA256).Hash.ToLower()
"$hash  $($setup.Name)" | Set-Content -Encoding ascii "dist\installer\$($setup.Name).sha256"
Write-Host "Installer: $($setup.FullName) ($([math]::Round($setup.Length / 1MB, 1)) MiB)"
Write-Host "SHA-256:  $hash"
