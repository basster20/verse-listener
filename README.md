# LVX 2.0.0

*Speak it. See it.*

LVX, formerly VSL, is a native desktop application for live
Scripture presentation, built with
Python 3.13, PySide6 6.12 and Qt Quick/QML. It runs the operator window, the
shared presentation canvas and every output from one application process.

## Features

- A Theme Designer with LVX branding, a toolbar, three-column designer,
  Scripture and theme libraries, output/settings/studio/Alerts sheets and local
  Help inside Settings.
- Scripture drawn as live text through the Qt Quick scene graph: independent
  background, verse, reference and effect layers, real font shaping and
  wrapping, an auto-fit policy and no image-per-verse rendering.
- Versioned structured themes (`schema_version: 1`), six built-in
  demonstrations, live propagation to every window, and import/export.
- Exclusive output modes — NDI, LVX Direct Output or HDMI, exactly one active —
  with a configurable resolution (720p…4K presets or a validated custom size)
  rendered on one broadcast canvas, independent of the operator window.
- One authoritative presentation state shared by all outputs.
- Offline Scripture retrieval with direct reference, shingle, BM25 text and
  optional semantic paths.
- Follow, Alerts, voice commands, multichannel audio and measured latency and
  memory tooling.

## Requirements

- Python 3.11–3.13 (3.13.7 was used; Python 3.15 has no PySide6 wheels)
- Windows, Linux or macOS with a working Qt Quick backend (tested on Windows 11
  only — see `docs/PLATFORM_MATRIX.md`)

## Setup

```bash
python -m venv .venv
./.venv/Scripts/python.exe -m pip install -e ".[dev]"   # POSIX: .venv/bin/python
```

The production dependencies include `ndi-python`; a packaged build also carries
the **NDI Runtime** DLL. On a development machine without NDI, the app runs
normally and the Outputs sheet explains that NDI is unavailable. See
`docs/N1_5_NDI_IMPLEMENTATION.md`.

## Run

On Windows you can also double-click `run.bat` in this directory (it prefers the
project `.venv` and falls back to a system Python, passing any extra args
through). Otherwise:

```bash
./.venv/Scripts/python.exe -m vsl                 # operator; no output starts on its own
./.venv/Scripts/python.exe -m vsl --no-outputs    # operator only
./.venv/Scripts/python.exe -m vsl --screens       # list screens and DPR
./.venv/Scripts/python.exe -m vsl --software      # force the software renderer
./.venv/Scripts/python.exe -m vsl --debug-hud     # per-window mode/revision HUD
```

Shortcuts: `Alt+L` live, `Alt+B` blackout, `Alt+C` clear, `Ctrl+S` save theme,
`Esc` close overlay / leave full screen, `Enter` in the Scriptures workspace sends
the selected passage to live (Enter keeps its normal meaning inside text fields).
Plain `L`/`B`/`C` are deliberately not bound so typing in a field cannot trigger
them.

## Outputs

The Outputs sheet chooses **one** mode (Disabled / NDI / LVX Direct / HDMI), the
output resolution and the target display. Switching closes the previous output
before the new one starts; the verse, theme and BLACK/CLEAR state survive the
switch. Direct and HDMI letterbox the configured canvas on the chosen display;
HDMI is a fullscreen window and never changes the OS display mode. Configuration
is remembered in `data/outputs.json`, but nothing starts automatically.

NDI starts and stops the sender (default source name `LVX`; installs
that still had the old default `VSL` move to `LVX`, a name the operator
typed is kept) and shows its live
state, resolution, frame rate, frames sent and errors. Frames come from the
configured broadcast canvas, so the transmitted size is the selected output
resolution and no LVX output window is opened; verse, theme, BLACK, CLEAR and
RESTORE arrive as displayed.

## Scripture retrieval

Retrieval is offline and local. With the search field empty (or typed but not
submitted), the list is the six demonstration passages filtered by substring.
Pressing Enter submits the query to the LVX retrieval engine and the list becomes
its ranked results. Clicking a result previews it through the normal presentation
state; Enter sends it live.

The engine has four paths behind one coordination point:

- direct reference extraction;
- shingle matching;
- BM25 text retrieval;
- embeddinggemma semantic retrieval.

The semantic path reports `resources-missing` until the LVX semantic model,
tokenizer, matrix and map are installed under the application resource root (or
`VSL_SEMANTIC_ROOT`), and never substitutes another model. See
`docs/N1_8_RETRIEVAL_ENGINE.md` for the resource contract, corpus compatibility,
dispatch and measured performance.

## Measure

```bash
./.venv/Scripts/python.exe -m vsl --bench-latency 30     # -> bench_out/latency.json
./.venv/Scripts/python.exe -m vsl --bench-memory         # -> bench_out/memory.json
./.venv/Scripts/python.exe -m vsl --bench-retrieval 7    # -> bench_out/retrieval.json
./.venv/Scripts/python.exe -m vsl --capture bench_out/captures
./.venv/Scripts/python.exe -m vsl --ndi-verify bench_out/ndi_verify --data-dir bench_out/ndi_data
./.venv/Scripts/python.exe -m vsl --reliability bench_out/reliability --data-dir bench_out/rel_data
```

`--capture` writes real window grabs (`grabWindow`) plus a `manifest.json` with
image hashes and the pixel-identity check between the two outputs. Results from
this machine are in `docs/N1_REPORT.md`; raw JSON and PNGs are in `bench_out/`.

## Tests

```bash
./.venv/Scripts/python.exe -m pytest -q

# Interactive audits (drive the real operator window, then exit)
./.venv/Scripts/python.exe -m vsl --audit      bench_out/audit      --data-dir bench_out/audit_data
./.venv/Scripts/python.exe -m vsl --audit-deep bench_out/audit_deep --data-dir bench_out/audit_deep_data
```

Tests run offscreen with the software renderer; capture and benchmark runs
exercise real windows.

## Layout

```text
src/vsl/
  application/   AppController, design tokens, UI state
  themes/        Theme dataclass, ThemeModel, ThemeStore, font catalog
  presentation/  shared presentation state, delivery modes, sample passages
  outputs/       exclusive modes, resolution config, canvas frame source, windows
  ndi/           frame source, NDI sender thread, Outputs-facing service
  displays/      screen enumeration
  services/      latency recorder, process memory sampler
  retrieval/     four retrieval paths, dispatch gate, corpus and mapping
  bench/         capture, latency matrix, memory timeline, retrieval paths
qml/             Main.qml, panels/, components/, slide/, outputs/
tests/           pytest suite
assets/          Figtree (UI) and the generated aurora background
docs/            architecture, platform matrix and engineering reports
```

Themes and operator settings are saved under `data/` (git-ignored).

## Documentation

- `docs/ARCHITECTURE.md` — layers, rendering path, state model, measurement design
- `docs/PLATFORM_MATRIX.md` — what was actually run where
- `docs/N1_REPORT.md` — the A–K engineering report with observed/inferred/untested markers
- `docs/N1_4_INTERACTIVE_AUDIT.md` — interactive audit: defects, fixes, evidence
- `docs/NDI_AUDIT.md` — NDI broadcast audit
- `docs/N1_5_NDI_IMPLEMENTATION.md` — NDI output: architecture, loopback verification, measurements, limits
- `docs/N1_6_OUTPUT_MODES.md` — exclusive modes, configurable resolution, Enter-to-live
- `docs/N1_7_INDEPENDENT_BROADCAST.md` — independent broadcast rendering and performance
- `docs/N1_8_RETRIEVAL_ENGINE.md` — retrieval implementation, corpus, dispatch, performance and limits
- `docs/NATURAL_BIBLE_CALLING.md` — spoken reference handling
- `docs/ENGINE_FIDELITY_AND_NIGERIAN_LANGUAGE_COMPATIBILITY.md` — language and alias compatibility
- `docs/N1_9_BOOK_NAME_ALIASES.md` — book-alias inventory and provenance
- `docs/VSL_UI_INVENTORY.md` — operator surfaces and controls
- `docs/N1_10_NEMOTRON_STREAMING_INTEGRATION.md` — streaming ASR integration
- `docs/N1_10_2_AUDIO_PIPELINE_AND_NEMOTRON_OPTIMIZATION.md` — audio pipeline and optimization
- `docs/N1_11_0H_PRESENTATION_AND_WORKSPACE_COMPLETION.md` — presentation and workspace completion
- `docs/N1_11_1_MULTILINGUAL_BIBLE_AND_VOICE_NAVIGATION.md` — multilingual navigation
- `docs/BIBLE_TRANSLATION_RIGHTS_REGISTER.md` — translation rights and licensing

## Licence

LVX's own source code is open source under the MIT License. See `LICENSE`.
Bundled third-party components and Bible texts keep their own terms. See
`THIRD_PARTY_NOTICES.md`, `LICENSE_STATUS.md` and `assets/bible/rights/`.
