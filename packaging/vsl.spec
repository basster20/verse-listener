# -*- mode: python ; coding: utf-8 -*-
"""LVX Windows x64 onedir build (internal package: ``vsl``).

The bundle is deliberately onedir with ``contents_directory='.'`` so every
runtime asset sits beside ``LVX.exe`` and the application's resource root is
the executable directory (the same resolution used from a source checkout).
The model, NeMo runtime, Bible, QML and assets are copied verbatim; the Inno
Setup script packs this directory into one installer.
"""

import os
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

ROOT = Path(SPECPATH).parent

# A public build passes VSL_ASSETS_DIR pointing at a staged tree that contains
# only the allowlisted Bible corpora; a development build uses assets/ as-is.
ASSETS = Path(os.environ.get("VSL_ASSETS_DIR") or (ROOT / "assets"))

datas = [
    (str(ROOT / "qml"), "qml"),
    (str(ASSETS), "assets"),
    (str(ROOT / "models"), "models"),
    (str(ROOT / "runtime"), "runtime"),
    (str(ROOT / "resources"), "resources"),
    (str(ROOT / "THIRD_PARTY_NOTICES.md"), "."),
    (str(ROOT / "LICENSE_STATUS.md"), "."),
]
# Optional semantic pack: only copied when the licensed pack is present.
if (ROOT / "semantic" / "mappings" / "dual_embeddinggemma_map.json").is_file():
    datas.append((str(ROOT / "semantic"), "semantic"))

# Qt Quick needs its QML modules as data; the Qt plugin hook handles platforms.
datas += collect_data_files("PySide6", subdir="qml")
datas += collect_data_files("NDIlib")

binaries = collect_dynamic_libs("NDIlib") + collect_dynamic_libs("sounddevice")

hiddenimports = [
    "NDIlib",
    "sounddevice",
    "websockets",
    "onnxruntime",
    "tokenizers",
    # The vendored multichannel module's resampler uses scipy.signal; both
    # packages must be collected for packaged audio to work.
    "vsl_audio_channels",
    "scipy",
    "scipy.signal",
]

a = Analysis(
    [str(ROOT / "packaging" / "vsl_entry.py")],
    pathex=[str(ROOT / "src")],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=[
        "tkinter",
        "matplotlib",
        "pandas",
        "PySide6.QtWebEngineCore",
        "PySide6.QtWebEngineWidgets",
        "PySide6.QtWebEngineQuick",
        "PySide6.QtPdf",
        "PySide6.QtPdfWidgets",
    ],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="LVX",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon=str(ROOT / "assets" / "icon" / "lvx.ico"),
    version=str(ROOT / "packaging" / "version_info.txt"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="LVX",
)
