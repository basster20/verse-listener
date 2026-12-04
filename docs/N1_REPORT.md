# VSL engineering report

This report describes the current VSL native application: its architecture,
runtime, outputs, retrieval, test coverage and known limits. Detailed subsystem
reports are linked at the end.

## 1. Product

VSL is a Windows-first desktop application for live Scripture presentation. It
is built with Python 3.13, PySide6 6.12 and Qt Quick/QML. One process owns the
operator window, the shared presentation state and every output.

The application does not require a browser, WebView, local web server or cloud
service. Scripture retrieval and speech recognition run locally.

## 2. Architecture

```text
src/vsl/
  application/     AppController, workspace, navigation, design and UI state
  themes/          Theme model, ThemeModel, ThemeStore, fonts
  presentation/    authoritative presentation state, Verse, sample passages
  outputs/         exclusive output modes, resolution config, output windows
  ndi/             frame source, sender thread, Outputs-facing service
  displays/        screen enumeration and selection
  services/        latency and process-memory measurement
  retrieval/       direct, shingle, text and semantic paths; corpus and mapping
  asr/             capture, VAD, Nemotron client, transcript adapter, commands
  bench/           capture, latency, retrieval, audit and lifecycle harnesses
qml/               Main.qml, panels/, components/, slide/, outputs/
tests/             pytest suite
assets/            fonts, Bible corpus, alias catalogue, generated art
docs/              architecture and engineering reports
```

The controller owns application state; QML binds to it. The retrieval package
does not import Qt and returns plain data. The ASR service marshals backend
events onto the GUI thread before touching workspace or presentation state.

## 3. Presentation and outputs

`PresentationService` is the single authoritative presentation state. The
operator preview, Direct output, HDMI output and NDI sender all read the same
verse, theme and BLACK/CLEAR/RESTORE state. There is no second renderer or
per-output copy.

Output modes are exclusive:

| Mode | Behaviour |
|---|---|
| Disabled | no output window or sender |
| NDI | frames from the broadcast canvas, default source `VSL` |
| VSL Direct | borderless output on the selected display |
| HDMI | fullscreen window on the selected display; no OS mode change |

Resolution is 720p–4K presets or a validated custom size. Switching modes
closes the previous output before opening the next; verse, theme and
BLACK/CLEAR survive. Nothing starts automatically at launch.

The broadcast canvas renders at the configured output resolution independently
of the operator window. NDI reads that canvas, so transmitted dimensions match
the selected output rather than the operator window.

## 4. Scripture and themes

The bundled KJV corpus has 66 books, 1,189 chapters and 31,102 verses. Additional
translations are either bundled public-domain files or user-supplied,
rights-cleared JSON; the rights register records the licence for each.

Scripture is drawn as live text through the Qt Quick scene graph with independent
background, verse, reference and effect layers. Themes are versioned structured
records with live propagation, user copies, import and export. UI appearance
(five palettes and three workspace modes) is separate from Scripture theme
selection.

## 5. Retrieval

Four paths share one coordination point:

- direct reference extraction;
- shingle quotation matching;
- BM25 text retrieval;
- optional embeddinggemma semantic retrieval.

The direct path recognises chapter, verse and range forms, numbered books,
abbreviations, joined forms, bilingual book names and spoken navigation. The
shingle path uses 7/12-character windows with a 4-character stride. Text uses
BM25 with documented constants. Semantic uses a resource-gated ONNX matrix and
RRF fusion.

Eligibility is separate from score. A candidate that is not eligible cannot
reach air. Results carry their path, canonical id, score basis and evidence;
manual and retrieved selections present through the same service.

Measured on this machine with `--bench-retrieval 7`: corpus load 442 ms;
reference warm parse 7.8 ms; shingle warm query 1.9 ms; text warm query
2.3–2.5 ms. The full table and resource contract are in `N1_8_RETRIEVAL_ENGINE.md`.

## 6. Speech and Follow

VSL uses one local NeMo-Speech.cpp server and the pinned Nemotron 0.6B streaming
model. Audio is captured at 16 kHz mono PCM16, processed by an optional noise
gate and input trim, and streamed over one local WebSocket. The model is
checksum-verified at startup and never downloaded at runtime.

Transcript events are normalised into session, utterance and revision
identities. Reference extraction can run on a stable partial; full retrieval
waits for a stable partial or final. Follow uses the same events; manual
takeover cancels pending Follow content and is not overwritten.

Voice commands cover navigation, translation selection and presentation
controls. The custom-command table is bounded and duplicate-normalised.

## 7. Persistence and shutdown

Settings, workspace layout, appearance, output configuration, themes and Alerts
are written atomically and schema-versioned. A malformed or older document is
reported and reset rather than partially applied. User themes and preferences
survive restart.

Shutdown refuses new work, cancels model loads, closes outputs and reaps the ASR
server through its Job Object. An orderly close flushes pending document writes;
a hard kill inside a coalescing window can lose the latest draft.

## 8. Verification

```bash
.venv/Scripts/python.exe -m pytest -q
.venv/Scripts/python.exe -m vsl --capture bench_out/captures
.venv/Scripts/python.exe -m vsl --bench-latency 30
.venv/Scripts/python.exe -m vsl --bench-memory
.venv/Scripts/python.exe -m vsl --bench-retrieval 7
.venv/Scripts/python.exe -m vsl --audit bench_out/audit
.venv/Scripts/python.exe -m vsl --audit-deep bench_out/audit_deep
```

Tests run offscreen with the software renderer. Capture, audit and benchmark
runs exercise real windows. The suite covers startup, QML loading, navigation,
translation selection, Alerts, audio and voice commands, Follow, retrieval,
presentation, themes, outputs, NDI and shutdown.

Known environment limits:

- fidelity checks that assume the 1919×1079 reference window cannot pass on a
  smaller display; the mismatch is reported, not suppressed;
- offscreen tests cannot reproduce every real-display clamp;
- a live NDI receiver is not attached in every run; frame dimensions are read
  from the sender's synchronous grab;
- semantic retrieval tests require the optional resource pack;
- no human live-microphone or Nigerian sermon corpus acceptance was available.

## 9. Packaging

The portable build is a PyInstaller onedir application. Models and the ASR
runtime sit beside the executable under `models/` and `runtime/`; the application
resolves them relative to the executable, with `VSL_RESOURCE_ROOT` available for
an isolated test. Build scripts and metadata must use the VSL display name and
must not contain developer-machine paths.

Packaging validation is described in the build script and
`docs/PLATFORM_MATRIX.md`. A packaged build is not verified unless it has been
extracted and started on a clean path.

## 10. Detailed reports

- `ARCHITECTURE.md` — layers, rendering path, state model.
- `PLATFORM_MATRIX.md` — tested platforms and limits.
- `N1_5_NDI_IMPLEMENTATION.md` — NDI architecture and verification.
- `N1_6_OUTPUT_MODES.md` — exclusive outputs and resolution.
- `N1_8_RETRIEVAL_ENGINE.md` — retrieval paths and performance.
- `N1_10_NEMOTRON_STREAMING_INTEGRATION.md` — ASR architecture.
- `N1_10_2_AUDIO_PIPELINE_AND_NEMOTRON_OPTIMIZATION.md` — capture and CPU.
- `N1_11_0H_PRESENTATION_AND_WORKSPACE_COMPLETION.md` — appearance and layout.
- `N1_11_1_MULTILINGUAL_BIBLE_AND_VOICE_NAVIGATION.md` — translations and voice.
- `BIBLE_TRANSLATION_RIGHTS_REGISTER.md` — translation licensing.
