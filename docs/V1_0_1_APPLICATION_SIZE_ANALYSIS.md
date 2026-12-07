# VSL V1.0.1 — Application size and component footprint analysis

| | |
|---|---|
| Version analysed | **1.0.1** (published build) |
| Installer | `VSL-Setup-1.0.1-x64.exe` — 1,077,206,078 B — SHA-256 `5606e699212737db8f42a4ca24165b203ea53bf3e35d450e7267b3ed04cd7120` |
| Portable archive | `VSL-Portable-1.0.1-x64.zip` — 1,215,195,887 B — SHA-256 `9f852f99f4f3f50a6935caa0302bdd2f5b903ef3371beaaff98c5ca8de4aba03` |
| Hashes checked against | `docs/V1_0_1_RELEASE_MANIFEST.md` — both match, analysis performed on the published binaries, nothing rebuilt |
| Analysis date | 2026-12-04 |
| Machine | Windows 11 10.0.26300 x64, 8 logical cores |

## 1. Executive summary

The published VSL 1.0.1 distribution is a **1.08 GB installer** and a **1.22 GB portable ZIP** that expand to **1,789,130,501 bytes (1.789 GB / 1.666 GiB) in 3,345 files**. Four subsystems account for 90% of it:

| Rank | Subsystem | Size (GB) | Share | Why |
|---:|---|---:|---:|---|
| 1 | ASR model | 0.700 | 39.12% | one 8-bit quantised GGUF speech model, already at its production precision |
| 2 | Qt framework | 0.389 | 21.74% | Qt 6.12 runtime; one unused module (WebEngine, 205 MB) dominates it |
| 3 | Semantic retrieval | 0.317 | 17.73% | ONNX model weights, tokenizer, 31,078×768 vectors and map for offline paraphrase search |
| 4 | Python dependencies | 0.207 | 11.58% | ONNX Runtime, NumPy/SciPy BLAS, PySide6 bindings |

- The ASR model (699.9 MB) and the semantic pack (317.3 MB) are **irreducible** without changing the product's offline ASR or paraphrase behaviour.
- The single largest avoidable block is the **Qt WebEngine/Chromium stack: 205,447,297 B (205.4 MB / 195.9 MiB)**, plus 8.9 MB of Qt translations and 20.6 MB of the software OpenGL fallback. None of it is referenced by VSL's QML or Python imports.
- 21.2 MB exists as **byte-identical duplicate copies** of five NeMo runtime DLLs (root and `runtime/.../bin`).
- The installer compresses the same payload 11.4% smaller than the portable ZIP (39.8% vs 32.1% savings), because Inno Setup uses LZMA2 while the ZIP uses Deflate.
- Persistent per-user data outside the installation is **21,995,902 bytes (22.00 MB)**, almost all of it the Qt QML compilation cache; settings themselves are a few kilobytes.

## 2. Distribution forms measured

| Form | Bytes | Decimal | Binary | Files |
|---|---:|---:|---:|---:|
| Installer `VSL-Setup-1.0.1-x64.exe` | 1,077,206,078 | 1,077.21 MB / 1.077 GB | 1,027.30 MiB / 1.003 GiB | 1 |
| Portable ZIP `VSL-Portable-1.0.1-x64.zip` | 1,215,195,887 | 1,215.20 MB / 1.215 GB | 1,158.90 MiB / 1.132 GiB | 3,345 entries |
| Extracted portable application | 1,789,130,501 | 1,789.13 MB / 1.789 GB | 1,706.25 MiB / 1.666 GiB | 3,345 |
| Installed application directory | 1,794,454,740 | 1,794.45 MB / 1.794 GB | 1,711.33 MiB / 1.671 GiB | 3,346 |
| Persistent user data (`%LOCALAPPDATA%\VSL`) | 21,995,902 | 22.00 MB / 0.022 GB | 20.98 MiB | see §2.1 |

Decimal units use 10^6/10^9 bytes; binary units use 2^20/2^30. Exact byte counts are the source of truth.

### 2.1 Installed versus extracted

The installed directory is the portable payload plus the uninstaller and minus the portable readme:

| Difference | Bytes |
|---|---:|
| `unins000.exe` (uninstaller) | 4,378,882 |
| `unins000.dat` (uninstall log) | 946,601 |
| `PORTABLE-README.txt` (portable only) | 1,244 |
| Net: 1,789,130,501 + 5,325,483 − 1,244 | **1,794,454,740** |

All 3,345 payload files are byte-identical between the two forms (verified by size and path; the installer is the same `dist/VSL` tree).

### 2.2 Persistent data outside the installation

The application writes to `QStandardPaths.AppConfigLocation`, which resolves to `%LOCALAPPDATA%\VSL`:

| Item | Bytes |
|---|---:|
| QML compilation cache (`VSL/cache/qmlcache/*.qmlc`, `*.jsc`) | ≈ 21.9 MB |
| `logs/nemo-speech.log` | 94,893 |
| Settings and preferences (`alert`, `appearance`, `audio`, `bible`) | ≈ 1.5 KB |
| `model-verification.json` | 505 |
| **Total measured** | **21,995,902** |

This is not part of the distribution; it grows on first run as QML is compiled.

## 3. Component classification and totals

Every one of the 3,345 extracted files is assigned to exactly one component. Shared dependencies are counted once, in the component that owns them.

| Component | Bytes | MB (10^6) | GB (10^9) | MiB | Files | Share |
|---|---:|---:|---:|---:|---:|---:|
| ASR model | 699,872,960 | 699.87 | 0.700 | 667.45 | 1 | 39.12% |
| Qt framework | 388,941,224 | 388.94 | 0.389 | 370.92 | 2,914 | 21.74% |
| Semantic retrieval | 317,279,453 | 317.28 | 0.317 | 302.58 | 12 | 17.73% |
| Python dependencies | 207,161,957 | 207.16 | 0.207 | 197.57 | 179 | 11.58% |
| ASR runtime | 49,940,791 | 49.94 | 0.050 | 47.63 | 33 | 2.79% |
| Bible corpora | 48,797,427 | 48.80 | 0.049 | 46.54 | 17 | 2.73% |
| NDI | 30,682,628 | 30.68 | 0.031 | 29.26 | 3 | 1.71% |
| Python runtime | 22,615,039 | 22.62 | 0.023 | 21.57 | 27 | 1.26% |
| Application files | 14,918,624 | 14.92 | 0.015 | 14.23 | 60 | 0.83% |
| Visual assets | 5,344,432 | 5.34 | 0.005 | 5.10 | 11 | 0.30% |
| Other dependencies | 2,125,374 | 2.13 | 0.002 | 2.03 | 13 | 0.12% |
| Fonts | 1,005,052 | 1.01 | 0.001 | 0.96 | 3 | 0.06% |
| Licences and notices | 444,296 | 0.44 | 0.000 | 0.42 | 71 | 0.02% |
| Documentation | 1,244 | 0.00 | 0.000 | 0.00 | 1 | 0.00% |
| **Total** | **1,789,130,501** | **1,789.13** | **1.789** | **1,706.25** | **3,345** | **100.00%** |

Classification notes:

- **ASR model** — the single `nemotron-speech-streaming-en-0.6b.q8_0.gguf` (699.87 MB), the production Q8_0 model. Not compressible further without quality loss.
- **ASR runtime** — `_internal/runtime/nemo-speech/0.3.0/bin` plus five NeMo/llama DLLs that PyInstaller also places at `_internal/` root (see §8.1).
- **Semantic retrieval** — `_internal/semantic`: `model_q4.onnx_data` (196.7 MB), verse vectors (95.5 MB), tokenizer (20.3 MB), ONNX graph (4.6 MB) and the verse map.
- **Qt framework** — all `Qt6*.dll`, PySide6 plugins, PySide6 QML modules and Qt translations. PySide6 Python bindings (`.pyd`) are counted under Python dependencies, not here.
- **Python dependencies** — NumPy, SciPy (needed by the vendored multichannel audio resampler), ONNX Runtime (used only by semantic search), tokenizers, sounddevice data, PySide6/shiboken bindings and package metadata.
- **Python runtime** — CPython 3.13 DLL, `base_library.zip`, standard-library extension modules and the OpenSSL DLLs.
- **NDI** — `NDIlib/Processing.NDI.Lib.x64.dll` (29.9 MB), the NDI SDK runtime.
- **Bible corpora** — the ten corpus files for eight editions plus the alias table and checksum file (48.8 MB).
- **Application files** — `VSL.exe` (14.5 MB), the application QML tree (0.42 MB) and packaged resources.
- **Other dependencies / Fonts / Visual assets / Notices / Documentation** — MSVC runtime, fonts, backgrounds/icons, licence texts and readmes.

## 4. Percentage contribution

| Component | Share of extracted size |
|---|---:|
| ASR model | 39.12% |
| Qt framework | 21.74% |
| Semantic retrieval | 17.73% |
| Python dependencies | 11.58% |
| ASR runtime | 2.79% |
| Bible corpora | 2.73% |
| NDI | 1.71% |
| Python runtime | 1.26% |
| Application files | 0.83% |
| Visual assets | 0.30% |
| Other dependencies | 0.12% |
| Fonts | 0.06% |
| Licences and notices | 0.02% |
| Documentation | 0.00% |

## 5. Largest files and storage hotspots

### 5.1 The 30 largest individual files

| # | Bytes | MB | Component | File |
|---:|---:|---:|---|---|
| 1 | 699,872,960 | 699.87 | ASR model | `_internal/models/nvidia/nemotron-speech-streaming-en-0.6b/ebe59e5a817142986528bbbee5dba8db7b38ed50/nemotron-speech-streaming-en-0.6b.q8_0.gguf` |
| 2 | 203,489,592 | 203.49 | Qt framework | `_internal/PySide6/Qt6WebEngineCore.dll` |
| 3 | 196,725,760 | 196.73 | Semantic retrieval | `_internal/semantic/onnx_models/embeddinggemma/onnx/model_q4.onnx_data` |
| 4 | 95,471,616 | 95.47 | Semantic retrieval | `_internal/semantic/vectors/verses_mapsorted_f32.bin` |
| 5 | 29,863,120 | 29.86 | NDI | `_internal/NDIlib/Processing.NDI.Lib.x64.dll` |
| 6 | 23,517,024 | 23.52 | Python dependencies | `_internal/onnxruntime/capi/onnxruntime_pybind11_state.pyd` |
| 7 | 22,668,600 | 22.67 | Python dependencies | `_internal/onnxruntime/capi/onnxruntime.dll` |
| 8 | 20,639,544 | 20.64 | Qt framework | `_internal/PySide6/opengl32sw.dll` |
| 9 | 20,589,568 | 20.59 | Python dependencies | `_internal/numpy.libs/libscipy_openblas64_-4e39871015dc1470c682dc512497ee22.dll` |
| 10 | 20,589,056 | 20.59 | Python dependencies | `_internal/numpy.libs/libscipy_openblas64_-ed4f167a5330424524f45258e7ca2c8d.dll` |
| 11 | 20,323,312 | 20.32 | Semantic retrieval | `_internal/semantic/onnx_models/embeddinggemma/tokenizer.json` |
| 12 | 20,265,472 | 20.27 | Python dependencies | `_internal/scipy.libs/libscipy_openblas-48c358d105077551cc9cc3ba79387ed5.dll` |
| 13 | 14,489,702 | 14.49 | Application files | `VSL.exe` |
| 14 | 10,472,760 | 10.47 | Qt framework | `_internal/PySide6/Qt6Core.dll` |
| 15 | 9,683,256 | 9.68 | Qt framework | `_internal/PySide6/Qt6Gui.dll` |
| 16 | 8,685,880 | 8.69 | Python dependencies | `_internal/PySide6/QtOpenGL.pyd` |
| 17 | 8,347,136 | 8.35 | ASR runtime | `_internal/llama-common.dll` |
| 18 | 8,347,136 | 8.35 | ASR runtime | `_internal/runtime/nemo-speech/0.3.0/bin/llama-common.dll` |
| 19 | 7,860,736 | 7.86 | Python dependencies | `_internal/tokenizers/tokenizers.pyd` |
| 20 | 6,752,568 | 6.75 | Qt framework | `_internal/PySide6/Qt6Quick.dll` |
| 21 | 6,520,120 | 6.52 | Qt framework | `_internal/PySide6/Qt6Widgets.dll` |
| 22 | 6,123,864 | 6.12 | Python runtime | `_internal/python313.dll` |
| 23 | 5,929,039 | 5.93 | Bible corpora | `_internal/assets/bible/yoruba.json` |
| 24 | 5,912,576 | 5.91 | Python dependencies | `_internal/scipy/optimize/_highspy/_core.cp313-win_amd64.pyd` |
| 25 | 5,646,883 | 5.65 | Bible corpora | `_internal/assets/bible/igbo.json` |
| 26 | 5,399,196 | 5.40 | Python runtime | `_internal/libcrypto-3-x64.dll` |
| 27 | 5,390,136 | 5.39 | Qt framework | `_internal/PySide6/Qt6Qml.dll` |
| 28 | 5,231,472 | 5.23 | Python runtime | `_internal/libcrypto-3.dll` |
| 29 | 4,911,416 | 4.91 | Python dependencies | `_internal/PySide6/QtWidgets.pyd` |
| 30 | 4,758,279 | 4.76 | Bible corpora | `_internal/assets/bible/asv.json` |

### 5.2 The 15 largest directories (cumulative, single-child chains collapsed)

| # | Bytes | MB | Directory |
|---:|---:|---:|---|
| 1 | 1,774,634,176 | 1,774.63 | `_internal` |
| 2 | 699,872,960 | 699.87 | `_internal/models/nvidia/nemotron-speech-streaming-en-0.6b/ebe59e5a817142986528bbbee5dba8db7b38ed50` |
| 3 | 413,953,320 | 413.95 | `_internal/PySide6` |
| 4 | 317,279,453 | 317.28 | `_internal/semantic` |
| 5 | 218,727,954 | 218.73 | `_internal/semantic/onnx_models` |
| 6 | 218,727,651 | 218.73 | `_internal/semantic/onnx_models/embeddinggemma` |
| 7 | 197,245,082 | 197.25 | `_internal/semantic/onnx_models/embeddinggemma/onnx` |
| 8 | 95,471,616 | 95.47 | `_internal/semantic/vectors` |
| 9 | 57,015,808 | 57.02 | `_internal/scipy` |
| 10 | 55,146,911 | 55.15 | `_internal/assets` |
| 11 | 48,797,427 | 48.80 | `_internal/assets/bible` |
| 12 | 46,207,440 | 46.21 | `_internal/onnxruntime/capi` |
| 13 | 41,753,680 | 41.75 | `_internal/numpy.libs` |
| 14 | 30,682,628 | 30.68 | `_internal/NDIlib` |
| 15 | 26,772,279 | 26.77 | `_internal/runtime/nemo-speech/0.3.0` |

### 5.3 Largest files per component

| Component | Largest files |
|---|---|
| ASR model | `nemotron-speech-streaming-en-0.6b.q8_0.gguf` (699.87 MB) |
| Qt framework | `Qt6WebEngineCore.dll` (203.49 MB), `opengl32sw.dll` (20.64 MB), `Qt6Core.dll` (10.47 MB), `Qt6Gui.dll` (9.68 MB), `Qt6Quick.dll` (6.75 MB) |
| Semantic retrieval | `model_q4.onnx_data` (196.73 MB), `verses_mapsorted_f32.bin` (95.47 MB), `tokenizer.json` (20.32 MB), `dual_embeddinggemma_map.json` (3.08 MB), `tokenizer_config.json` (1.16 MB) |
| Python dependencies | `onnxruntime_pybind11_state.pyd` (23.52 MB), `onnxruntime.dll` (22.67 MB), `libscipy_openblas64_-4e39871015dc1470c682dc512497ee22.dll` (20.59 MB), `libscipy_openblas64_-ed4f167a5330424524f45258e7ca2c8d.dll` (20.59 MB), `libscipy_openblas-48c358d105077551cc9cc3ba79387ed5.dll` (20.27 MB) |
| ASR runtime | `llama-common.dll` (8.35 MB), `llama-common.dll` (8.35 MB), `nemo_speech_asr.dll` (4.35 MB), `nemo_speech_asr.dll` (4.35 MB), `nemo_speech_speechlm.dll` (3.70 MB) |
| Bible corpora | `yoruba.json` (5.93 MB), `igbo.json` (5.65 MB), `asv.json` (4.76 MB), `nasb.json` (4.75 MB), `kjv.json` (4.75 MB) |
| NDI | `Processing.NDI.Lib.x64.dll` (29.86 MB), `NDIlib.cp313-win_amd64.pyd` (0.81 MB), `Processing.NDI.Lib.Licenses.txt` (0.01 MB) |
| Python runtime | `python313.dll` (6.12 MB), `libcrypto-3-x64.dll` (5.40 MB), `libcrypto-3.dll` (5.23 MB), `base_library.zip` (1.40 MB), `libssl-3-x64.dll` (0.97 MB) |
| Application files | `VSL.exe` (14.49 MB), `SettingsOverlay.qml` (0.08 MB), `IconAssets.js` (0.02 MB), `AlertsOverlay.qml` (0.02 MB), `BibleBrowser.qml` (0.02 MB) |
| Visual assets | `garden-walk.png` (2.64 MB), `lakeside-morning.jpg` (0.61 MB), `birch-sky.jpg` (0.53 MB), `forest-canopy.jpg` (0.51 MB), `heart-beach.jpg` (0.45 MB) |
| Other dependencies | `msvcp140.dll` (0.64 MB), `MSVCP140.dll` (0.55 MB), `MSVCP140_2.dll` (0.27 MB), `VCOMP140.DLL` (0.19 MB), `vcruntime140.dll` (0.18 MB) |
| Fonts | `InterVariable.ttf` (0.88 MB), `Figtree-Variable.ttf` (0.06 MB), `Figtree-Variable-Italic.ttf` (0.06 MB) |
| Licences and notices | `NVIDIA-Open-Model-License.pdf` (0.08 MB), `scipy-1.16.3.dist-info__LICENSE.txt` (0.05 MB), `numpy-2.5.4.dist-info__licenses__LICENSE.txt` (0.05 MB), `LICENSE.txt` (0.05 MB), `numpy-2.5.4.dist-info__licenses__numpy___core__src__highway__LICENSE` (0.02 MB) |
| Documentation | `PORTABLE-README.txt` (0.00 MB) |

### 5.4 What dominates, and why

1. **The speech model** — a 0.6B-parameter English streaming model at Q8_0. Its 699.9 MB is the price of accurate offline streaming ASR on CPU; it is a single file and already quantised to 8 bits.
2. **Qt WebEngine** — a Chromium build (203.5 MB in one DLL) that VSL never imports. It arrives with the PySide6 Qt library set and the QML data collection, not because the application asks for a browser.
3. **The semantic pack** — 196.7 MB of ONNX weights plus 95.5 MB of float32 vectors for 31,078 verses; both are the offline paraphrase index.
4. **BLAS/runtime stack** — NumPy and SciPy each carry an OpenBLAS build (20.6 + 20.3 MB), and NumPy ships a second, differently named OpenBLAS DLL (20.6 MB) that is not obviously loaded.
5. **NDI** — one 29.9 MB SDK DLL, required for NDI output.

## 6. Compression analysis

### 6.1 Portable ZIP

| Metric | Value |
|---|---:|
| Archive size on disk | 1,215,195,887 B (1,215.20 MB) |
| Total uncompressed payload | 1,789,130,501 B |
| Total compressed member bytes | 1,214,309,651 B |
| Compression savings | 574,820,850 B (32.13%) |
| Ratio (uncompressed : compressed) | 1.473 : 1 |
| ZIP structural overhead (headers + central directory) | 886,236 B |
| Method | Deflate (`ZIP_DEFLATED`), one member per file, 3,345 files |

The ZIP's members compress to 1,214.31 MB, but the archive is 1,215.20 MB; the 886,236 B difference is local headers, central directory and the trailing record (3,345 members).

### 6.2 Compression effectiveness by component

| Component | Raw MB | Zip MB | Savings | Ratio |
|---|---:|---:|---:|---:|
| ASR model | 699.87 | 669.79 | 30.08 (4.3%) | 95.7% of raw |
| Qt framework | 388.94 | 155.07 | 233.87 (60.1%) | 39.9% of raw |
| Semantic retrieval | 317.28 | 257.08 | 60.20 (19.0%) | 81.0% of raw |
| Python dependencies | 207.16 | 70.44 | 136.73 (66.0%) | 34.0% of raw |
| ASR runtime | 49.94 | 13.99 | 35.95 (72.0%) | 28.0% of raw |
| Bible corpora | 48.80 | 13.87 | 34.93 (71.6%) | 28.4% of raw |
| NDI | 30.68 | 3.92 | 26.76 (87.2%) | 12.8% of raw |
| Python runtime | 22.62 | 8.84 | 13.78 (60.9%) | 39.1% of raw |
| Application files | 14.92 | 14.41 | 0.51 (3.4%) | 96.6% of raw |
| Visual assets | 5.34 | 5.33 | 0.01 (0.3%) | 99.7% of raw |
| Other dependencies | 2.13 | 0.83 | 1.30 (61.1%) | 38.9% of raw |
| Fonts | 1.01 | 0.53 | 0.47 (47.0%) | 53.0% of raw |
| Licences and notices | 0.44 | 0.21 | 0.23 (52.5%) | 47.5% of raw |
| Documentation | 0.00 | 0.00 | 0.00 (44.7%) | 55.3% of raw |

**Poorly compressible (already compact):**

- ASR model — 95.7% of raw size in the archive (669.8 MB). Q8_0 GGUF is entropy-dense; recompression gains almost nothing.
- Semantic vectors (`verses_mapsorted_f32.bin`, 95.5 MB) — float32 vectors; Deflate recovers only a few percent.
- Visual assets — 99.8% of raw (PNGs and JPEGs are already compressed).
- Application files — 96.6% (the PyInstaller executable and zipped Python archive).

**Highly compressible:**

- NDI — 12.8% of raw (30.7 MB → 3.9 MB): the SDK DLL has large sparse regions.
- ASR runtime — 28.0%; Bible corpora — 28.4%; Python dependencies — 34.0%; Qt framework — 39.9%.

### 6.3 Installer versus portable ZIP

| Metric | Installer | Portable ZIP |
|---|---:|---:|
| File size | 1,077,206,078 B | 1,215,195,887 B |
| Uncompressed payload it expands to | 1,789,130,501 B | 1,789,130,501 B |
| Savings vs payload | 711,924,423 B (39.79%) | 574,820,850 B (32.13%) |
| Compression method | LZMA2 (Inno Setup 6, ultra64 dictionary) | Deflate (ZIP) |

The installer is **137,989,809 B (11.36%) smaller** than the portable ZIP while carrying the same files plus the uninstaller stub. The difference is entirely the compression algorithm and dictionary size, not different contents.

## 7. Visualizations

![Treemap of extracted size by component](images/v101_size_treemap.png)

*Treemap — area proportional to measured bytes (1,789,130,501 total).*

![Component sizes](images/v101_size_bars.png)

*Horizontal bars — absolute size per component.*

![Percentage contribution](images/v101_size_pie.png)

*Percentage contribution of each component.*

## 8. Optimization assessment

Nothing below was changed; the published build, installer and ZIP are untouched. Each item states the measured size, the saving if removed or handled differently, and what would have to be verified.

### 8.1 Byte-identical duplicates (safest saving)

| Item | Current size | Potential saving | Impact / safety |
|---|---:|---:|---|
| Five NeMo runtime DLLs present twice (`_internal/` and `_internal/runtime/nemo-speech/0.3.0/bin/`) | 21,217,280 B raw; 5,508,298 B compressed | 21,217,280 B raw; 5,508,298 B compressed | The runtime loads the `bin/` copies. Removing the root copies is safe if the ASR runtime still starts; requires a packaging change (spec currently copies both) and one runtime check. No architectural change. |
| Second NumPy OpenBLAS DLL (`libscipy_openblas64_-4e398…`) | 20,589,568 B raw | up to 20,589,568 B raw; 6,571,542 B compressed | Needs a load check to confirm NumPy/ONNX Runtime never load it; if confirmed unused it can be pruned from the bundle. No accuracy impact. |
| NeMo TTS/NMT/speech-language-model DLLs (`nemo_speech_tts`, `nemo_speech_nmt`, `nemo_speech_speechlm`) | 12,109,824 B raw (both copies) | up to 6.05 MB raw per copy set | VSL only uses streaming ASR. Removing them needs a runtime handshake test; they belong to the vendored runtime, so this is a vendor-trim decision. |

### 8.2 Unused Qt modules (largest single opportunity)

The application's QML imports only `QtQuick`, `QtQuick.Controls`, `QtQuick.Dialogs`, `QtQuick.Window` and `QtQuick.Shapes`; its Python imports only `QtCore`, `QtGui`, `QtQuick`, `QtQuickControls2` and `QtTest` (tests only). Everything else in the Qt tree is not requested by VSL code.

| Group | Raw bytes | Raw MB | Zip MB | Notes |
|---|---:|---:|---:|---|
| Qt WebEngine / WebView / WebChannel / WebSockets (37 files) | 205,447,297 | 205.45 | 84.15 | `Qt6WebEngineCore.dll` alone is 203.5 MB; the spec already excludes the WebEngine Python modules, but the Qt binaries and QML module still ship |
| All unused Qt modules combined (WebEngine, Qt3D, Quick3D, Charts, Graphs, DataVisualization, Multimedia, Pdf, Sensors, VirtualKeyboard, Widgets, Location, Positioning, RemoteObjects, Scxml, StateMachine, ShaderTools, Test, TextToSpeech, Sql, WebView) | 267,608,348 | 267.61 | 110.23 | 889 files; shrinking these requires a curated PyInstaller collection (explicit Qt module list) and a full UI/window/NDI acceptance pass |
| Qt translations (`PySide6/translations`, 127 `.qm`) | 8,865,545 | 8.87 | 2.50 | VSL ships English only; the `.qm` set covers every Qt language. Safe to trim to the locales offered, with a translation test |
| `opengl32sw.dll` software OpenGL fallback | 20,639,544 | 20.64 | 7.68 | Only used when no usable GPU driver exists. Removing it breaks software-rendering machines; better kept, or offered as an optional component |

### 8.3 Components that must stay

| Component | Size | Why it cannot be reduced |
|---|---:|---|
| ASR model (Q8_0) | 699.9 MB | Production ASR accuracy; changing quantisation or model is a product change, not packaging |
| Semantic retrieval pack | 317.3 MB | Offline paraphrase search; vectors are float32 and the ONNX weights are already q4 |
| Python deps incl. ONNX Runtime (46.2 MB) and SciPy (77.28 MB) | 207.2 MB | ONNX Runtime runs the semantic model; SciPy is imported by `vsl_audio_channels` for polyphase resampling in multichannel capture |
| NDI SDK | 30.7 MB | NDI output is a product feature; the DLL is required |
| Bible corpora | 48.8 MB | All eight editions are part of V1.0.1 |
| ASR runtime | 49.9 MB | Local inference server; the `bin/` copies are the ones actually loaded |

### 8.4 Packaging-level options

| Option | Current | Saving | Trade-off |
|---|---:|---:|---|
| Curate PySide6 collection to the modules VSL imports (removes WebEngine, 3D, Charts, Pdf, Multimedia, Widgets, translations set) | 388.9 MB Qt + 8.9 MB translations | 110–120 MB compressed (≈ 190 MB raw) if all unused modules and translations go | Requires a spec change and a full acceptance pass (dialogs, styles, NDI, HDMI, screenshots). No runtime behaviour change intended; must be verified, not assumed. |
| Prune duplicate runtime DLLs | 21.2 MB | 5.5 MB compressed | Packaging change + one ASR start test |
| Restrict Qt translations to shipped locales | 8.9 MB | up to 2.5 MB compressed | Locale test |
| Keep the installer as the primary download (LZMA2) | — | already 138.0 MB smaller than the ZIP | The ZIP must stay Deflate for Windows Explorer compatibility; a LZMA ZIP would save ~100 MB but needs 7-Zip to open |
| Move `opengl32sw.dll` to an optional add-on | 20.6 MB | 7.7 MB compressed | Breaks machines without GPU drivers unless an add-on is offered |

**Not recommended:** re-quantising the ASR model, shrinking the semantic vectors to float16/int8, dropping Bible editions, or enabling UPX on Qt DLLs (antivirus false positives, slower start, and no meaningful gain on already-compressed DLLs).

### 8.5 Effect on product behaviour

| Change | Offline operation | Startup | ASR accuracy | Semantic retrieval | NDI | Portability |
|---|---|---|---|---|---|---|
| Remove duplicate runtime DLLs | unchanged | unchanged | unchanged (verify load path) | unchanged | unchanged | unchanged |
| Curate Qt modules | unchanged | same or marginally faster (fewer DLLs to map) | unchanged | unchanged | unchanged (NDI uses `NDIlib`, not Qt) | unchanged |
| Trim Qt translations | unchanged | unchanged | unchanged | unchanged | unchanged | unchanged (English UI) |
| Optional `opengl32sw` | unchanged | unchanged | unchanged | unchanged | unchanged | unchanged on GPU machines; software-rendering machines need the add-on |

## 9. Reconciliation

| Check | Value |
|---|---:|
| Sum of all component totals | 1,789,130,501 B |
| Extracted directory total (`find`/`stat`) | 1,789,130,501 B |
| Difference | 0 B |
| Files classified | 3,345 of 3,345 |
| ZIP members mapped to files | 3,345 of 3,345 (missing: 0) |
| Installed directory = extracted + uninstaller − portable readme | 1,789,130,501 + 4,378,882 + 946,601 − 1,244 = 1,794,454,740 B (measured 1,794,454,740) |

## 10. Methodology and limitations

**Method**

1. Verified the SHA-256 of both published artifacts against `docs/V1_0_1_RELEASE_MANIFEST.md` before measuring; both matched, and nothing was rebuilt, modified or re-uploaded.
2. Extracted the portable ZIP into a temporary directory with the platform `unzip`, then enumerated every file with `os.walk`/`Path.rglob`, recording exact byte size and SHA-256.
3. Assigned each file to exactly one component using path-based rules (documented in `scripts/v101_size_analysis.py`); shared dependencies are counted once in the owning component.
4. Read per-member compressed sizes from the ZIP central directory to compute compressed totals per component.
5. Installed the published installer per-user, measured the installed tree, and compared it file-by-file with the extracted tree (3,344 shared files, identical SHA-256 and size on every one).
6. Measured persistent data written under `%LOCALAPPDATA%\VSL` after the packaged self-checks ran.
7. Rendered the treemap, bar and percentage charts from the measured bytes with Qt's own painter (`scripts/v101_size_charts.py`); no estimated values are plotted.

**Limitations**

- Component assignment is by path and file role, not by runtime tracing. A module such as `Qt6Network.dll` or the second OpenBLAS DLL may or may not be loaded in a given session; such items are listed with “verify” language rather than declared unused.
- The installer's internal block layout is not decomposed per file; its payload equivalence to the portable tree is established by the installed-directory comparison, and its compression ratio is reported as a whole.
- QML cache size depends on which screens have been opened; the reported value is this machine's cache after the verification runs and will differ per user.
- Sizes are for the x64 Windows build only; no other platform was measured.
- The analysis ran on a filesystem with 4 KiB clusters; `du` block usage can exceed the byte totals reported here, which are the sum of exact file lengths.

## Files produced

- `docs/V1_0_1_APPLICATION_SIZE_ANALYSIS.md` (this report)
- `docs/V1_0_1_APPLICATION_FILE_INVENTORY.csv` (3,345 rows: path, bytes, human size, SHA-256, component, extension, runtime requirement, role)
- `docs/V1_0_1_COMPONENT_SIZE_BREAKDOWN.csv` (per-component totals, percentages, file counts, largest files)
- `docs/images/v101_size_treemap.png`, `v101_size_bars.png`, `v101_size_pie.png`

