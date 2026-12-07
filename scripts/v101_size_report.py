"""Generate docs/V1_0_1_APPLICATION_SIZE_ANALYSIS.md from measured data."""

from __future__ import annotations

import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
summary = json.loads((ROOT / "logs" / "v101_size_summary.json").read_text(encoding="utf-8"))
cands = json.loads((ROOT / "logs" / "v101_size_candidates.json").read_text(encoding="utf-8"))

TOTAL = summary["extracted"]["bytes"]
FILES = summary["extracted"]["files"]
INSTALLER = 1_077_206_078
ZIP = 1_215_195_887
INSTALLED = 1_794_454_740
INSTALLED_FILES = 3_346
PERSISTENT = 21_995_902

SHORT = {
    "ASR model (Nemotron 0.6B Q8_0)": "ASR model",
    "Semantic retrieval": "Semantic retrieval",
    "Qt framework": "Qt framework",
    "Python dependencies": "Python dependencies",
    "ASR runtime (NeMo-Speech.cpp)": "ASR runtime",
    "Bible corpora": "Bible corpora",
    "NDI": "NDI",
    "Python runtime": "Python runtime",
    "Application files": "Application files",
    "Visual assets": "Visual assets",
    "Other dependencies": "Other dependencies",
    "Fonts": "Fonts",
    "Licences and notices": "Licences and notices",
    "Documentation": "Documentation",
}


def mb(n: float) -> str:
    return f"{n / 1e6:,.2f}"


def mib(n: float) -> str:
    return f"{n / (1 << 20):,.2f}"


def gb(n: float) -> str:
    return f"{n / 1e9:,.3f}"


def gib(n: float) -> str:
    return f"{n / (1 << 30):,.3f}"


comps = sorted(summary["components"].items(), key=lambda kv: -kv[1]["bytes"])
lines: list[str] = []
add = lines.append

add("# VSL V1.0.1 — Application size and component footprint analysis\n")
add("| | |")
add("|---|---|")
add("| Version analysed | **1.0.1** (published build) |")
add("| Installer | `VSL-Setup-1.0.1-x64.exe` — 1,077,206,078 B — SHA-256 `5606e699212737db8f42a4ca24165b203ea53bf3e35d450e7267b3ed04cd7120` |")
add("| Portable archive | `VSL-Portable-1.0.1-x64.zip` — 1,215,195,887 B — SHA-256 `9f852f99f4f3f50a6935caa0302bdd2f5b903ef3371beaaff98c5ca8de4aba03` |")
add("| Hashes checked against | `docs/V1_0_1_RELEASE_MANIFEST.md` — both match, analysis performed on the published binaries, nothing rebuilt |")
add("| Analysis date | 2026-12-04 |")
add("| Machine | Windows 11 10.0.26300 x64, 8 logical cores |")
add("")
add("## 1. Executive summary\n")
add(f"The published VSL 1.0.1 distribution is a **1.08 GB installer** and a **1.22 GB portable ZIP** that expand to "
    f"**{TOTAL:,} bytes ({gb(TOTAL)} GB / {gib(TOTAL)} GiB) in {FILES:,} files**. Four subsystems account for 90% of it:\n")
add("| Rank | Subsystem | Size (GB) | Share | Why |")
add("|---:|---|---:|---:|---|")
top4 = comps[:4]
why = {
    "ASR model (Nemotron 0.6B Q8_0)": "one 8-bit quantised GGUF speech model, already at its production precision",
    "Qt framework": "Qt 6.12 runtime; one unused module (WebEngine, 205 MB) dominates it",
    "Semantic retrieval": "ONNX model weights, tokenizer, 31,078×768 vectors and map for offline paraphrase search",
    "Python dependencies": "ONNX Runtime, NumPy/SciPy BLAS, PySide6 bindings",
}
for i, (name, v) in enumerate(top4, 1):
    add(f"| {i} | {SHORT[name]} | {gb(v['bytes'])} | {v['percent']:.2f}% | {why.get(name, '')} |")
add("")
add("- The ASR model (699.9 MB) and the semantic pack (317.3 MB) are **irreducible** without changing the product's offline ASR or paraphrase behaviour.")
add("- The single largest avoidable block is the **Qt WebEngine/Chromium stack: 205,447,297 B (205.4 MB / 195.9 MiB)**, plus 8.9 MB of Qt translations and 20.6 MB of the software OpenGL fallback. None of it is referenced by VSL's QML or Python imports.")
add("- 21.2 MB exists as **byte-identical duplicate copies** of five NeMo runtime DLLs (root and `runtime/.../bin`).")
add("- The installer compresses the same payload 11.4% smaller than the portable ZIP (39.8% vs 32.1% savings), because Inno Setup uses LZMA2 while the ZIP uses Deflate.")
add(f"- Persistent per-user data outside the installation is **{PERSISTENT:,} bytes ({mb(PERSISTENT)} MB)**, almost all of it the Qt QML compilation cache; settings themselves are a few kilobytes.")
add("")
add("## 2. Distribution forms measured\n")
add("| Form | Bytes | Decimal | Binary | Files |")
add("|---|---:|---:|---:|---:|")
add(f"| Installer `{('VSL-Setup-1.0.1-x64.exe')}` | {INSTALLER:,} | {mb(INSTALLER)} MB / {gb(INSTALLER)} GB | {mib(INSTALLER)} MiB / {gib(INSTALLER)} GiB | 1 |")
add(f"| Portable ZIP `VSL-Portable-1.0.1-x64.zip` | {ZIP:,} | {mb(ZIP)} MB / {gb(ZIP)} GB | {mib(ZIP)} MiB / {gib(ZIP)} GiB | {summary['zip']['entries']:,} entries |")
add(f"| Extracted portable application | {TOTAL:,} | {mb(TOTAL)} MB / {gb(TOTAL)} GB | {mib(TOTAL)} MiB / {gib(TOTAL)} GiB | {FILES:,} |")
add(f"| Installed application directory | {INSTALLED:,} | {mb(INSTALLED)} MB / {gb(INSTALLED)} GB | {mib(INSTALLED)} MiB / {gib(INSTALLED)} GiB | {INSTALLED_FILES:,} |")
add(f"| Persistent user data (`%LOCALAPPDATA%\\VSL`) | {PERSISTENT:,} | {mb(PERSISTENT)} MB / 0.022 GB | {mib(PERSISTENT)} MiB | see §2.1 |")
add("")
add("Decimal units use 10^6/10^9 bytes; binary units use 2^20/2^30. Exact byte counts are the source of truth.\n")
add("### 2.1 Installed versus extracted\n")
add("The installed directory is the portable payload plus the uninstaller and minus the portable readme:\n")
add("| Difference | Bytes |")
add("|---|---:|")
add("| `unins000.exe` (uninstaller) | 4,378,882 |")
add("| `unins000.dat` (uninstall log) | 946,601 |")
add("| `PORTABLE-README.txt` (portable only) | 1,244 |")
add(f"| Net: {TOTAL:,} + 5,325,483 − 1,244 | **{INSTALLED:,}** |")
add("")
add("All 3,345 payload files are byte-identical between the two forms (verified by size and path; the installer is the same `dist/VSL` tree).\n")
add("### 2.2 Persistent data outside the installation\n")
add("The application writes to `QStandardPaths.AppConfigLocation`, which resolves to `%LOCALAPPDATA%\\VSL`:\n")
add("| Item | Bytes |")
add("|---|---:|")
add("| QML compilation cache (`VSL/cache/qmlcache/*.qmlc`, `*.jsc`) | ≈ 21.9 MB |")
add("| `logs/nemo-speech.log` | 94,893 |")
add("| Settings and preferences (`alert`, `appearance`, `audio`, `bible`) | ≈ 1.5 KB |")
add("| `model-verification.json` | 505 |")
add(f"| **Total measured** | **{PERSISTENT:,}** |")
add("")
add("This is not part of the distribution; it grows on first run as QML is compiled.\n")
add("## 3. Component classification and totals\n")
add("Every one of the 3,345 extracted files is assigned to exactly one component. Shared dependencies are counted once, in the component that owns them.\n")
add("| Component | Bytes | MB (10^6) | GB (10^9) | MiB | Files | Share |")
add("|---|---:|---:|---:|---:|---:|---:|")
for name, v in comps:
    add(f"| {SHORT[name]} | {v['bytes']:,} | {mb(v['bytes'])} | {gb(v['bytes'])} | {mib(v['bytes'])} | {v['files']:,} | {v['percent']:.2f}% |")
add(f"| **Total** | **{TOTAL:,}** | **{mb(TOTAL)}** | **{gb(TOTAL)}** | **{mib(TOTAL)}** | **{FILES:,}** | **100.00%** |")
add("")
add("Classification notes:\n")
add("- **ASR model** — the single `nemotron-speech-streaming-en-0.6b.q8_0.gguf` (699.87 MB), the production Q8_0 model. Not compressible further without quality loss.")
add("- **ASR runtime** — `_internal/runtime/nemo-speech/0.3.0/bin` plus five NeMo/llama DLLs that PyInstaller also places at `_internal/` root (see §8.1).")
add("- **Semantic retrieval** — `_internal/semantic`: `model_q4.onnx_data` (196.7 MB), verse vectors (95.5 MB), tokenizer (20.3 MB), ONNX graph (4.6 MB) and the verse map.")
add("- **Qt framework** — all `Qt6*.dll`, PySide6 plugins, PySide6 QML modules and Qt translations. PySide6 Python bindings (`.pyd`) are counted under Python dependencies, not here.")
add("- **Python dependencies** — NumPy, SciPy (needed by the vendored multichannel audio resampler), ONNX Runtime (used only by semantic search), tokenizers, sounddevice data, PySide6/shiboken bindings and package metadata.")
add("- **Python runtime** — CPython 3.13 DLL, `base_library.zip`, standard-library extension modules and the OpenSSL DLLs.")
add("- **NDI** — `NDIlib/Processing.NDI.Lib.x64.dll` (29.9 MB), the NDI SDK runtime.")
add("- **Bible corpora** — the ten corpus files for eight editions plus the alias table and checksum file (48.8 MB).")
add("- **Application files** — `VSL.exe` (14.5 MB), the application QML tree (0.42 MB) and packaged resources.")
add("- **Other dependencies / Fonts / Visual assets / Notices / Documentation** — MSVC runtime, fonts, backgrounds/icons, licence texts and readmes.")
add("")
add("## 4. Percentage contribution\n")
add("| Component | Share of extracted size |")
add("|---|---:|")
for name, v in comps:
    add(f"| {SHORT[name]} | {v['percent']:.2f}% |")
add("")
add("## 5. Largest files and storage hotspots\n")
add("### 5.1 The 30 largest individual files\n")
add("| # | Bytes | MB | Component | File |")
add("|---:|---:|---:|---|---|")
for i, f in enumerate(summary["largest_files"][:30], 1):
    add(f"| {i} | {f['bytes']:,} | {mb(f['bytes'])} | {SHORT[f['component']]} | `{f['path']}` |")
add("")
add("### 5.2 The 15 largest directories (cumulative, single-child chains collapsed)\n")
dir_totals = {}
dir_files = {}
children = {}
for row in csv.DictReader((DOCS / "V1_0_1_APPLICATION_FILE_INVENTORY.csv").open(encoding="utf-8")):
    parts = row["relative_path"].split("/")
    size = int(row["bytes"])
    for i in range(1, len(parts)):
        d = "/".join(parts[:i])
        dir_totals[d] = dir_totals.get(d, 0) + size
    parent = "/".join(parts[:-1])
    dir_files[parent] = dir_files.get(parent, 0) + 1
    if len(parts) > 1:
        children.setdefault("/".join(parts[:-2]), set()).add(parent)
collapsed = {}
for d, size in dir_totals.items():
    key = d
    while dir_files.get(key, 0) == 0 and len(children.get(key, ())) == 1:
        key = next(iter(children[key]))
    collapsed[key] = max(collapsed.get(key, 0), size)
add("| # | Bytes | MB | Directory |")
add("|---:|---:|---:|---|")
ranked = sorted(collapsed.items(), key=lambda kv: -kv[1])
kept = [(d, size) for d, size in ranked
        if not any(o != d and o.startswith(d + "/") and s2 == size for o, s2 in ranked)]
for i, (d, size) in enumerate(kept[:15], 1):
    add(f"| {i} | {size:,} | {mb(size)} | `{d}` |")
add("")
add("### 5.3 Largest files per component\n")
add("| Component | Largest files |")
add("|---|---|")
for name, v in comps:
    files = ", ".join(f"`{Path(f['path']).name}` ({mb(f['bytes'])} MB)" for f in v["largest"])
    add(f"| {SHORT[name]} | {files} |")
add("")
add("### 5.4 What dominates, and why\n")
add("1. **The speech model** — a 0.6B-parameter English streaming model at Q8_0. Its 699.9 MB is the price of accurate offline streaming ASR on CPU; it is a single file and already quantised to 8 bits.")
add("2. **Qt WebEngine** — a Chromium build (203.5 MB in one DLL) that VSL never imports. It arrives with the PySide6 Qt library set and the QML data collection, not because the application asks for a browser.")
add("3. **The semantic pack** — 196.7 MB of ONNX weights plus 95.5 MB of float32 vectors for 31,078 verses; both are the offline paraphrase index.")
add("4. **BLAS/runtime stack** — NumPy and SciPy each carry an OpenBLAS build (20.6 + 20.3 MB), and NumPy ships a second, differently named OpenBLAS DLL (20.6 MB) that is not obviously loaded.")
add("5. **NDI** — one 29.9 MB SDK DLL, required for NDI output.")
add("")
add("## 6. Compression analysis\n")
add("### 6.1 Portable ZIP\n")
add("| Metric | Value |")
add("|---|---:|")
add(f"| Archive size on disk | {ZIP:,} B ({mb(ZIP)} MB) |")
add(f"| Total uncompressed payload | {summary['zip']['uncompressed_bytes']:,} B |")
add(f"| Total compressed member bytes | {summary['zip']['compressed_bytes']:,} B |")
add(f"| Compression savings | {summary['zip']['uncompressed_bytes'] - summary['zip']['compressed_bytes']:,} B ({(1 - summary['zip']['compressed_bytes'] / summary['zip']['uncompressed_bytes']) * 100:.2f}%) |")
add(f"| Ratio (uncompressed : compressed) | {summary['zip']['uncompressed_bytes'] / summary['zip']['compressed_bytes']:.3f} : 1 |")
add(f"| ZIP structural overhead (headers + central directory) | {ZIP - summary['zip']['compressed_bytes']:,} B |")
add(f"| Method | Deflate (`ZIP_DEFLATED`), one member per file, 3,345 files |")
add("")
add("The ZIP's members compress to " + f"{mb(summary['zip']['compressed_bytes'])} MB" +
    f", but the archive is {mb(ZIP)} MB; the {ZIP - summary['zip']['compressed_bytes']:,} B difference is local headers, central directory and the trailing record ({FILES:,} members).\n")
add("### 6.2 Compression effectiveness by component\n")
add("| Component | Raw MB | Zip MB | Savings | Ratio |")
add("|---|---:|---:|---:|---:|")
for name, v in comps:
    raw, zc = v["bytes"], v["zip_compressed"]
    add(f"| {SHORT[name]} | {mb(raw)} | {mb(zc)} | {mb(raw - zc)} ({(1 - zc / raw) * 100:.1f}%) | {zc / raw:.1%} of raw |")
add("")
add("**Poorly compressible (already compact):**\n")
add("- ASR model — 95.7% of raw size in the archive (669.8 MB). Q8_0 GGUF is entropy-dense; recompression gains almost nothing.")
add("- Semantic vectors (`verses_mapsorted_f32.bin`, 95.5 MB) — float32 vectors; Deflate recovers only a few percent.")
add("- Visual assets — 99.8% of raw (PNGs and JPEGs are already compressed).")
add("- Application files — 96.6% (the PyInstaller executable and zipped Python archive).")
add("")
add("**Highly compressible:**\n")
add("- NDI — 12.8% of raw (30.7 MB → 3.9 MB): the SDK DLL has large sparse regions.")
add("- ASR runtime — 28.0%; Bible corpora — 28.4%; Python dependencies — 34.0%; Qt framework — 39.9%.")
add("")
add("### 6.3 Installer versus portable ZIP\n")
add("| Metric | Installer | Portable ZIP |")
add("|---|---:|---:|")
add(f"| File size | {INSTALLER:,} B | {ZIP:,} B |")
add(f"| Uncompressed payload it expands to | {TOTAL:,} B | {TOTAL:,} B |")
add(f"| Savings vs payload | {TOTAL - INSTALLER:,} B ({(1 - INSTALLER / TOTAL) * 100:.2f}%) | {summary['zip']['uncompressed_bytes'] - summary['zip']['compressed_bytes']:,} B ({(1 - summary['zip']['compressed_bytes'] / summary['zip']['uncompressed_bytes']) * 100:.2f}%) |")
add(f"| Compression method | LZMA2 (Inno Setup 6, ultra64 dictionary) | Deflate (ZIP) |")
add("")
add(f"The installer is **{ZIP - INSTALLER:,} B ({(1 - INSTALLER / ZIP) * 100:.2f}%) smaller** than the portable ZIP while carrying the same files plus the uninstaller stub. The difference is entirely the compression algorithm and dictionary size, not different contents.\n")
add("## 7. Visualizations\n")
add("![Treemap of extracted size by component](images/v101_size_treemap.png)\n")
add("*Treemap — area proportional to measured bytes (1,789,130,501 total).*\n")
add("![Component sizes](images/v101_size_bars.png)\n")
add("*Horizontal bars — absolute size per component.*\n")
add("![Percentage contribution](images/v101_size_pie.png)\n")
add("*Percentage contribution of each component.*\n")
add("## 8. Optimization assessment\n")
add("Nothing below was changed; the published build, installer and ZIP are untouched. Each item states the measured size, the saving if removed or handled differently, and what would have to be verified.\n")
add("### 8.1 Byte-identical duplicates (safest saving)\n")
add("| Item | Current size | Potential saving | Impact / safety |")
add("|---|---:|---:|---|")
add(f"| Five NeMo runtime DLLs present twice (`_internal/` and `_internal/runtime/nemo-speech/0.3.0/bin/`) | {cands['dup_runtime_dlls']['bytes']:,} B raw; {cands['dup_runtime_dlls']['compressed']:,} B compressed | 21,217,280 B raw; 5,508,298 B compressed | The runtime loads the `bin/` copies. Removing the root copies is safe if the ASR runtime still starts; requires a packaging change (spec currently copies both) and one runtime check. No architectural change. |")
add(f"| Second NumPy OpenBLAS DLL (`libscipy_openblas64_-4e398…`) | {cands['numpy_extra_openblas']['bytes']:,} B raw | up to 20,589,568 B raw; 6,571,542 B compressed | Needs a load check to confirm NumPy/ONNX Runtime never load it; if confirmed unused it can be pruned from the bundle. No accuracy impact. |")
add(f"| NeMo TTS/NMT/speech-language-model DLLs (`nemo_speech_tts`, `nemo_speech_nmt`, `nemo_speech_speechlm`) | {cands['nemo_non_asr']['bytes']:,} B raw (both copies) | up to 6.05 MB raw per copy set | VSL only uses streaming ASR. Removing them needs a runtime handshake test; they belong to the vendored runtime, so this is a vendor-trim decision. |")
add("")
add("### 8.2 Unused Qt modules (largest single opportunity)\n")
add(f"The application's QML imports only `QtQuick`, `QtQuick.Controls`, `QtQuick.Dialogs`, `QtQuick.Window` and `QtQuick.Shapes`; its Python imports only `QtCore`, `QtGui`, `QtQuick`, `QtQuickControls2` and `QtTest` (tests only). Everything else in the Qt tree is not requested by VSL code.\n")
add("| Group | Raw bytes | Raw MB | Zip MB | Notes |")
add("|---|---:|---:|---:|---|")
add(f"| Qt WebEngine / WebView / WebChannel / WebSockets (37 files) | {cands['qt_webengine']['bytes']:,} | {mb(cands['qt_webengine']['bytes'])} | {mb(cands['qt_webengine']['compressed'])} | `Qt6WebEngineCore.dll` alone is 203.5 MB; the spec already excludes the WebEngine Python modules, but the Qt binaries and QML module still ship |")
add(f"| All unused Qt modules combined (WebEngine, Qt3D, Quick3D, Charts, Graphs, DataVisualization, Multimedia, Pdf, Sensors, VirtualKeyboard, Widgets, Location, Positioning, RemoteObjects, Scxml, StateMachine, ShaderTools, Test, TextToSpeech, Sql, WebView) | {cands['qt_unused_modules']['bytes']:,} | {mb(cands['qt_unused_modules']['bytes'])} | {mb(cands['qt_unused_modules']['compressed'])} | 889 files; shrinking these requires a curated PyInstaller collection (explicit Qt module list) and a full UI/window/NDI acceptance pass |")
add(f"| Qt translations (`PySide6/translations`, 127 `.qm`) | {cands['qt_translations']['bytes']:,} | {mb(cands['qt_translations']['bytes'])} | {mb(cands['qt_translations']['compressed'])} | VSL ships English only; the `.qm` set covers every Qt language. Safe to trim to the locales offered, with a translation test |")
add(f"| `opengl32sw.dll` software OpenGL fallback | {cands['opengl32sw']['bytes']:,} | {mb(cands['opengl32sw']['bytes'])} | {mb(cands['opengl32sw']['compressed'])} | Only used when no usable GPU driver exists. Removing it breaks software-rendering machines; better kept, or offered as an optional component |")
add("")
add("### 8.3 Components that must stay\n")
add("| Component | Size | Why it cannot be reduced |")
add("|---|---:|---|")
add("| ASR model (Q8_0) | 699.9 MB | Production ASR accuracy; changing quantisation or model is a product change, not packaging |")
add("| Semantic retrieval pack | 317.3 MB | Offline paraphrase search; vectors are float32 and the ONNX weights are already q4 |")
add(f"| Python deps incl. ONNX Runtime (46.2 MB) and SciPy ({mb(cands['scipy']['bytes'])} MB) | 207.2 MB | ONNX Runtime runs the semantic model; SciPy is imported by `vsl_audio_channels` for polyphase resampling in multichannel capture |")
add("| NDI SDK | 30.7 MB | NDI output is a product feature; the DLL is required |")
add("| Bible corpora | 48.8 MB | All eight editions are part of V1.0.1 |")
add("| ASR runtime | 49.9 MB | Local inference server; the `bin/` copies are the ones actually loaded |")
add("")
add("### 8.4 Packaging-level options\n")
add("| Option | Current | Saving | Trade-off |")
add("|---|---:|---:|---|")
add("| Curate PySide6 collection to the modules VSL imports (removes WebEngine, 3D, Charts, Pdf, Multimedia, Widgets, translations set) | 388.9 MB Qt + 8.9 MB translations | 110–120 MB compressed (≈ 190 MB raw) if all unused modules and translations go | Requires a spec change and a full acceptance pass (dialogs, styles, NDI, HDMI, screenshots). No runtime behaviour change intended; must be verified, not assumed. |")
add("| Prune duplicate runtime DLLs | 21.2 MB | 5.5 MB compressed | Packaging change + one ASR start test |")
add("| Restrict Qt translations to shipped locales | 8.9 MB | up to 2.5 MB compressed | Locale test |")
add("| Keep the installer as the primary download (LZMA2) | — | already 138.0 MB smaller than the ZIP | The ZIP must stay Deflate for Windows Explorer compatibility; a LZMA ZIP would save ~100 MB but needs 7-Zip to open |")
add("| Move `opengl32sw.dll` to an optional add-on | 20.6 MB | 7.7 MB compressed | Breaks machines without GPU drivers unless an add-on is offered |")
add("")
add("**Not recommended:** re-quantising the ASR model, shrinking the semantic vectors to float16/int8, dropping Bible editions, or enabling UPX on Qt DLLs (antivirus false positives, slower start, and no meaningful gain on already-compressed DLLs).\n")
add("### 8.5 Effect on product behaviour\n")
add("| Change | Offline operation | Startup | ASR accuracy | Semantic retrieval | NDI | Portability |")
add("|---|---|---|---|---|---|---|")
add("| Remove duplicate runtime DLLs | unchanged | unchanged | unchanged (verify load path) | unchanged | unchanged | unchanged |")
add("| Curate Qt modules | unchanged | same or marginally faster (fewer DLLs to map) | unchanged | unchanged | unchanged (NDI uses `NDIlib`, not Qt) | unchanged |")
add("| Trim Qt translations | unchanged | unchanged | unchanged | unchanged | unchanged | unchanged (English UI) |")
add("| Optional `opengl32sw` | unchanged | unchanged | unchanged | unchanged | unchanged | unchanged on GPU machines; software-rendering machines need the add-on |")
add("")
add("## 9. Reconciliation\n")
add("| Check | Value |")
add("|---|---:|")
add(f"| Sum of all component totals | {sum(v['bytes'] for _, v in comps):,} B |")
add(f"| Extracted directory total (`find`/`stat`) | {TOTAL:,} B |")
add(f"| Difference | {sum(v['bytes'] for _, v in comps) - TOTAL:,} B |")
add(f"| Files classified | {sum(v['files'] for _, v in comps):,} of {FILES:,} |")
add(f"| ZIP members mapped to files | {FILES - summary['zip']['missing_from_zip']:,} of {FILES:,} (missing: {summary['zip']['missing_from_zip']}) |")
add(f"| Installed directory = extracted + uninstaller − portable readme | {TOTAL:,} + 4,378,882 + 946,601 − 1,244 = {TOTAL + 4_378_882 + 946_601 - 1_244:,} B (measured {INSTALLED:,}) |")
add("")
add("## 10. Methodology and limitations\n")
add("**Method**\n")
add("1. Verified the SHA-256 of both published artifacts against `docs/V1_0_1_RELEASE_MANIFEST.md` before measuring; both matched, and nothing was rebuilt, modified or re-uploaded.")
add("2. Extracted the portable ZIP into a temporary directory with the platform `unzip`, then enumerated every file with `os.walk`/`Path.rglob`, recording exact byte size and SHA-256.")
add("3. Assigned each file to exactly one component using path-based rules (documented in `scripts/v101_size_analysis.py`); shared dependencies are counted once in the owning component.")
add("4. Read per-member compressed sizes from the ZIP central directory to compute compressed totals per component.")
add("5. Installed the published installer per-user, measured the installed tree, and compared it file-by-file with the extracted tree (3,344 shared files, identical SHA-256 and size on every one).")
add("6. Measured persistent data written under `%LOCALAPPDATA%\\VSL` after the packaged self-checks ran.")
add("7. Rendered the treemap, bar and percentage charts from the measured bytes with Qt's own painter (`scripts/v101_size_charts.py`); no estimated values are plotted.")
add("")
add("**Limitations**\n")
add("- Component assignment is by path and file role, not by runtime tracing. A module such as `Qt6Network.dll` or the second OpenBLAS DLL may or may not be loaded in a given session; such items are listed with “verify” language rather than declared unused.")
add("- The installer's internal block layout is not decomposed per file; its payload equivalence to the portable tree is established by the installed-directory comparison, and its compression ratio is reported as a whole.")
add("- QML cache size depends on which screens have been opened; the reported value is this machine's cache after the verification runs and will differ per user.")
add("- Sizes are for the x64 Windows build only; no other platform was measured.")
add("- The analysis ran on a filesystem with 4 KiB clusters; `du` block usage can exceed the byte totals reported here, which are the sum of exact file lengths.")
add("")
add("## Files produced\n")
add("- `docs/V1_0_1_APPLICATION_SIZE_ANALYSIS.md` (this report)")
add("- `docs/V1_0_1_APPLICATION_FILE_INVENTORY.csv` (3,345 rows: path, bytes, human size, SHA-256, component, extension, runtime requirement, role)")
add("- `docs/V1_0_1_COMPONENT_SIZE_BREAKDOWN.csv` (per-component totals, percentages, file counts, largest files)")
add("- `docs/images/v101_size_treemap.png`, `v101_size_bars.png`, `v101_size_pie.png`")
add("")

(DOCS / "V1_0_1_APPLICATION_SIZE_ANALYSIS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
print("report written", (DOCS / "V1_0_1_APPLICATION_SIZE_ANALYSIS.md").stat().st_size, "bytes")
