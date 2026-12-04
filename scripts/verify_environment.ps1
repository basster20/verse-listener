# Verify the VSL development environment and required local payload.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$py = ".\.venv\Scripts\python.exe"
if (-not (Test-Path $py)) { throw "Missing .venv. Run scripts\setup_dev.ps1 first." }

& $py -c "import sys, platform; assert sys.version_info[:3] == (3, 13, 7), sys.version; print('python', sys.version.split()[0], platform.machine())"
& $py -c "import PySide6, numpy, sounddevice, psutil, websockets, onnxruntime, tokenizers, NDIlib; print('imports ok; PySide6', PySide6.__version__, 'Qt', PySide6.QtCore.qVersion())"

$required = @(
    "qml\Main.qml",
    "assets\fonts",
    "assets\bible\kjv.json",
    "assets\bible\SHA256SUMS",
    "assets\icon\vsl.ico",
    "models\nvidia\nemotron-speech-streaming-en-0.6b\ebe59e5a817142986528bbbee5dba8db7b38ed50\nemotron-speech-streaming-en-0.6b.q8_0.gguf",
    "runtime\nemo-speech\0.3.0\bin\nemo-speech.exe",
    "resources\model-runtime-manifest.json"
)
$missing = $required | Where-Object { -not (Test-Path $_) }
if ($missing) { throw "Missing required payload:`n$($missing -join "`n")" }

& ".\runtime\nemo-speech\0.3.0\bin\nemo-speech.exe" --version
if ($LASTEXITCODE -ne 0) { throw "NeMo runtime did not report a version." }

& $py scripts\make_bundle_manifest.py --dist . --out build\dev-manifest.json --dev
Write-Host "Environment and payload verified."
