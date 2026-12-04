# N-1.13.0 — Packaging and Portability Audit

**Machine:** Dell Latitude 5401 · Windows 11 Pro 10.0.26300 · Python 3.13.7
**Artifacts inspected:** `pyproject.toml`, `requirements/runtime.lock.txt`, `requirements/dev.lock.txt`, `packaging/vsl.spec`, `packaging/VSL.iss`, `packaging/vsl_entry.py`, `scripts/build_release.py`, `dist/VSL/`, `dist/VSL/bundle-manifest.json`
**Evidence:** `native-prototype/bench_out/n1130/`

Status vocabulary: **PASS**, **FAIL**, **PARTIAL**, **NOT RUN**, **NOT MEASURED**, **BLOCKED**.

---

## 1. Deployment model

* **Frozen onedir build** (`packaging/vsl.spec`) with `contents_directory='.'`, so the resource root is the executable directory — the same resolution used from a source checkout (`vsl/main.py::_resource_root()`).
* **Per-user Inno Setup installer** (`packaging/VSL.iss`): `PrivilegesRequired=lowest`, installs to `{localappdata}\Programs\VSL`, `MinVersion=10.0`, x64 only, no Python required, no model download, no admin rights.
* **User data** is written under `%LOCALAPPDATA%\VSL\VSL` (verified at runtime), never into the install directory, and the installer never touches it on install/upgrade/uninstall.
* **External runtime prerequisites:** none beyond Windows 10/11 x64. The NDI runtime DLL ships in the bundle (`collect_data_files("NDIlib")` + `collect_dynamic_libs("NDIlib")`), and the speech runtime ships under `runtime/nemo-speech/0.3.0/bin/`.

---

## 2. What is actually bundled

`dist/VSL/bundle-manifest.json` (generated) records, among others:

| Component | Files | Bytes | Required |
|---|---:|---:|---|
| `VSL.exe` | 1 | 14,363,218 | yes |
| `_internal` (Python runtime + modules) | 3,250 | 1,428,665,369 | — |
| `_internal/PySide6` (Qt) | 2,930 | 413,953,320 | — |
| Model `models/nvidia/nemotron-speech-streaming-en-0.6b/.../*.q8_0.gguf` | — | 668 MB | yes |
| NeMo runtime `runtime/nemo-speech/0.3.0/bin/` (`nemo-speech.exe` + DLLs) | — | 26 MB | yes |
| Bible corpora `assets/bible/*.json` | 5 translations + aliases | ~25 MB | yes |
| QML, fonts, backgrounds, icon, notices | — | ~6 MB | yes |
| Total install | — | **1.4 GB** | — |

The optional semantic pack is copied **only** when `semantic/mappings/dual_embeddinggemma_map.json` exists. It does not exist in this checkout, which is why semantic retrieval falls back to lexical and nine tests fail. The build behaviour is intentional; the *release* must decide whether semantic mode is a shipped feature.

---

## 3. Dependency declarations

* `pyproject.toml` pins exact runtime versions for Python `==3.13.*`: PySide6 6.12.0 (Essentials/Addons/shiboken), numpy 2.5.4, scipy 1.16.3, psutil 7.2.2, sounddevice 0.5.6, websockets 17.4, ndi-python 6.3.2.6, onnxruntime 1.32.0, tokenizers 0.23.3.
* `requirements/runtime.lock.txt` additionally pins the transitives needed by the frozen runtime (protobuf, flatbuffers, huggingface_hub, filelock, fsspec, hf-xet, httpx2, httpcore2, anyio, h11, idna, brotli, click, colorama, PyYAML, tqdm, truststore, typing_extensions, packaging).
* `requirements/dev.lock.txt` adds pytest 9.2.0, PyInstaller 6.16.0 and their transitives.
* The spec's `hiddenimports` includes the ones static analysis misses: `NDIlib`, `sounddevice`, `websockets`, `onnxruntime`, `tokenizers`, `vsl_audio_channels`, `scipy`, `scipy.signal`. `vsl_audio_channels` and `scipy.signal` matter for packaged multichannel audio and are explicitly collected.

**Finding (documentation, not a defect):** `pyproject.toml` declares `ndi-python` as a required dependency while `ndi/service.py::quick_availability()` and the availability message describe an optional extra (`vsl-native[ndi]`). The packaged app always ships NDI, so this is only a wording inconsistency in source installs. No change made.

---

## 4. Portability checks

| Check | Result | Evidence |
|---|---|---|
| Hardcoded development paths in `src/` | **PASS — none** | Regex scan for drive letters, `\Users\`, `Desktop\`, `/home/<user>`: 0 matches |
| Resource root independent of CWD | **PASS** | `_resource_root()` uses `sys._MEIPASS` when frozen, otherwise the project directory |
| User-writable data location | **PASS** | `QStandardPaths.AppConfigLocation` with `applicationName="VSL"` → `C:\Users\DELL\AppData\Local\VSL\VSL` |
| Logs location | **PASS** | `%LOCALAPPDATA%\VSL\logs\nemo-speech.log`, rotated |
| Bible corpora resolution | **PASS** | `corpus.search_dirs()` includes the bundle `assets/bible`; 5 translations loaded, 66 books each |
| QML discovery | **PASS** | `qml/` copied as data; operator view and broadcast canvas load on this machine |
| Font discovery | **PASS** | Bundled TTFs registered; fallback chain ends at the platform font |
| Model discovery | **PASS** | Q8_0 GGUF found and loaded by `nemo-speech.exe` |
| Speech runtime discovery | **PASS** | `runtime/nemo-speech/0.3.0/bin/nemo-speech.exe` resolved; explicit error when missing |
| NDI runtime discovery | **PASS** | Bundled DLLs initialise; sender discoverable |
| Audio-device dependency | **PASS** | `sounddevice`/PortAudio collected; real device opened |
| Configuration storage | **PASS** | All settings under the per-user data directory (themes, outputs, audio, bible, slides, alert preferences, layouts) |
| Clean install on a different computer | **NOT RUN** | No second physical machine available |

### 4.1 Clean-machine simulation

Where a second computer is unavailable the milestone asks for an isolated clean-environment test. Performed instead:

1. **Bundled-artifact test** — the frozen `dist/VSL` build was launched as a separate process with its own data directory, i.e. with no PYTHONPATH, no venv activation and no source tree on `sys.path`. See §5 for the measured result.
2. **Fresh data directory** — every audit ran with `--data-dir` pointing at a new empty directory (`bench_out/n1130/data`, `settings_data`, stability temp dir), exercising first-run defaults rather than the operator's real configuration.
3. **Missing optional artifact** — the absent semantic pack exercised the "optional dependency missing must not break unrelated subsystems" path: corpora, navigation, presentation, NDI and audio all still work.

**What this cannot establish:** a computer without Visual C++ runtime components, a different GPU driver, a non-125 % DPI panel, a different audio stack, or a machine with no NDI runtime of its own. Those remain **NOT RUN** and must be covered by a second-machine pass.

---

## 5. Packaged launch test

The frozen build was run from `dist/VSL` against a fresh data directory, with no source tree on `sys.path`, executing a short presentation benchmark that loads QML, the renderer, fonts, the corpus and the presentation path, then exits:

```
dist/VSL/VSL.exe --bench-latency 3 --no-outputs --data-dir <new temp dir> --out <bench_out/n1130/packaged>
```

**Result: exit 0**, `bench_out/n1130/packaged/latency.json` written, benchmark output produced (`initial_present_short`, n=3, median 13.5 ms, max 18.2 ms). QML loaded, the bundled font registered (`UI font Inter Variable`), the render path ran and the process exited cleanly — all from the bundle, with no venv and no `PYTHONPATH`.

**Caveat:** the `dist/VSL` artifact was built before the N-1.13.0 source edits, so it validates packaging and portability, not the two code changes in this milestone. A release build must be produced from the final tree.

---

## 6. Portability risks for a second machine

| Risk | Impact | Mitigation already present |
|---|---|---|
| No NDI runtime of its own | NDI unavailable | NDI DLLs are bundled; `quick_availability()` explains a failure |
| No microphone / different device ordering | Wrong input selected | identity = index + name + host API + fingerprint; unavailable device reported, not silently replaced |
| DPI other than 125 % | Canvas/logical mix-ups | canvas size derived from the window's DPR; verified at 1.25 only |
| GPU without D3D11 RHI | Renderer unavailable | `--software` flag exists; not exercised in this audit |
| Missing VC++ runtime | `nemo-speech.exe` fails to start | error is surfaced; runtime DLLs for the speech server are bundled, MSVC runtime is not |
| Non-admin user | Install/data writes | per-user install, per-user data directory |
| Antivirus / SmartScreen on an unsigned installer | Install blocked | installer is unsigned — worth signing before distribution |

---

## 7. Verdict

| Area | Status |
|---|---|
| Dependency declarations complete and pinned | **PASS** |
| Bundled payload complete (model, runtime, Bible, QML, assets) | **PASS** |
| Hardcoded development paths | **PASS — none in `src/`** |
| Per-user install and data layout | **PASS** |
| Frozen artifact runs standalone | **PASS** (see §5) |
| Clean machine without dev tooling (second computer) | **NOT RUN** |
| External NDI/HDMI prerequisites on a second machine | **NOT RUN** |

Portability to another Windows PC is **not claimed** by this milestone; the prerequisites and residual risks are documented above so a second-machine pass can be executed directly.
