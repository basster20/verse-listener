# LVX 2.0.0 — Packaging Report

## 1. Build environment

| Item | Value |
|---|---|
| Host | Windows 11 x64 |
| Python | 3.13.7 (`native-prototype/.venv`) |
| PyInstaller | 6.16.0 |
| Installer compiler | Inno Setup 6 (`ISCC.exe`) |
| Build date | 7 December 2026 |
| Source revision | `20647691633aadb3c24ab62926d92933e5307404` |

## 2. Build command

```text
cd native-prototype
.venv/Scripts/python.exe scripts/build_release.py --public
```

`--public` selects the public allowlist: the commercial build may contain only
redistributable assets and the publisher-authorised Bible editions. All ten
editions and the semantic pack remain included.

The packaging stages were:

1. PyInstaller onedir build from `packaging/vsl.spec` into `dist/LVX`.
2. `make_bundle_manifest.py` validation of required components.
3. `make_portable.py` ZIP creation.
4. Inno Setup compile from `packaging/VSL.iss`.

PyInstaller completed in 66.4 s. Inno Setup completed in 661.2 s. Portable ZIP
creation completed after listing all 3,348 entries.

## 3. Version propagation

The release uses one semantic version, `2.0.0`, in:

| File | Field |
|---|---|
| `pyproject.toml` | project version |
| `src/vsl/__init__.py` | `__version__` |
| `packaging/VSL.iss` | `MyAppVersion`, `AppVerName`, output filename |
| `packaging/version_info.txt` | file/product version 2.0.0.0 |
| `packaging/public_allowlist.json` | release version |
| `scripts/make_portable.py` | archive name |
| bundle manifest | application version |

Installed executable metadata was verified as:

```text
ProductName      LVX
ProductVersion   2.0.0
FileVersion      2.0.0.0
```

The internal package name `vsl` and the Inno Setup script filename are retained
for compatibility; they are not user-facing.

## 4. Bundle composition

| Measure | Value |
|---|---:|
| Bundle bytes | 1,789,379,005 |
| Bundle MiB | 1,706.5 |
| Files | 3,348 |
| Manifest result | `missingRequired=[]` |
| Semantic pack | present |
| Bible editions | 10 |

Largest packaged files:

| Bytes | File |
|---:|---|
| 699,872,960 | `_internal/models/nvidia/nemotron-speech-streaming-en-0.6b/.../nemotron-speech-streaming-en-0.6b.q8_0.gguf` |
| 203,489,592 | `_internal/PySide6/Qt6WebEngineCore.dll` |
| 196,725,760 | `_internal/semantic/onnx_models/embeddinggemma/onnx/model_q4.onnx_data` |
| 95,471,616 | `_internal/semantic/vectors/verses_mapsorted_f32.bin` |
| 29,863,120 | `_internal/NDIlib/Processing.NDI.Lib.x64.dll` |
| 23,517,024 | `_internal/onnxruntime/capi/onnxruntime_pybind11_state.pyd` |
| 22,668,600 | `_internal/onnxruntime/capi/onnxruntime.dll` |
| 20,639,544 | `_internal/PySide6/opengl32sw.dll` |

The speech model is 39.1% of the bundle. Qt WebEngine, ONNX Runtime, the
semantic model and the vector map account for most of the remainder. No required
resource was removed to reduce size.

## 5. Final artifacts

| Artifact | Bytes | MiB | SHA-256 |
|---|---:|---:|---|
| `LVX-Setup-2.0.0-x64.exe` | 1,077,415,749 | 1,027.5 | `cfbb03baea40985d31ccd99e4161148f218855f0d59512e5dbc7208db873f8d9` |
| `LVX-Portable-2.0.0-x64.zip` | 1,215,395,946 | 1,159.1 | `99adbc7010480db153fdb3cc1590eb25a7df73a5f05f0bc55e782ee081061080` |

Compression against the 1,789,379,005-byte bundle:

| Artifact | Saved bytes | Reduction |
|---|---:|---:|
| Portable ZIP | 573,983,059 | 32.1% |
| Installer | 711,963,256 | 39.8% |

The installer is smaller because Inno Setup compresses the payload and shares
the runtime layout more efficiently than the ZIP container.

## 6. Installer configuration

- Same Inno Setup `AppId` as the VSL line, so 2.0.0 upgrades in place.
- Product name and all visible strings are LVX.
- Default install under the per-user Programs location; the user may choose
  another directory, including one containing spaces.
- Start Menu and desktop shortcut entries are LVX-branded.
- Legacy `VSL.exe` and VSL shortcuts are removed during upgrade.
- Uninstall closes only processes whose executable belongs to the installation,
  then removes installed files and preserves user settings.
- Reboot-required file removal is delegated to Inno Setup's normal mechanism.

## 7. Portable configuration

- ZIP root contains `LVX.exe` and `_internal`.
- No installer, registry dependency or source checkout is required.
- Extracted and run from `%TEMP%\LVX Portable Test\LVX-Portable-2.0.0-x64`,
  a path containing spaces.
- Writes user settings to the per-user LVX settings folder, not to the source
  tree.
- Closes cleanly and leaves no owned process.

## 8. Runtime independence

The packaged application was run with a restricted `PATH` that excluded the
development virtual environment and Python installation. It still:

- located the bundled Nemotron model and runtime;
- loaded 31,102 verses and 31,078 semantic rows;
- initialised Qt/QML from `_internal`;
- found the NDI runtime;
- completed `--screens` with exit 0.

No development-machine path is embedded in the bundle. The build and sync
scripts sanitise local paths before the source mirror is published to the
private repository.

## 9. Notices and licensing

`THIRD_PARTY_NOTICES.md`, `LICENSE_STATUS.md`, the per-component licence files
under `resources/licenses`, the Bible rights pages and the model/runtime notices
are included in the bundle. LVX's own source remains proprietary; no open-source
licence was introduced.

## 10. Packaging limitations

- The build is not code-signed; SmartScreen may warn.
- A byte-for-byte reproducible build was not asserted. The published artifacts
  are identified by their SHA-256 values.
- The NDI synthetic verify harness crashes later at its canvas pixel grab; the
  real NDI sender/receiver exchange succeeds. This reproduces from source and is
  not a packaging defect.
