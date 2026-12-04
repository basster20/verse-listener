# N-1.13.0 — Whole-Application Architecture Audit

**Milestone:** N-1.13.0 — reliability, performance and hardware compatibility
**Machine:** Dell Latitude 5401 · Intel Core i5-9400H (4C/8T) · Intel UHD 630 · 16.95 GB RAM · Windows 11 Pro 10.0.26300 · Python 3.13.7 · PySide6 6.12.0
**Pre-change snapshot:** `snapshots/native-prototype_N1130_PRE_20261203_231815.tar.gz`
**Pre-change SHA-256:** `b205cbcbc341589de5e179329864ac4a95fddcf2bb44b1365b2bbcc7f53c0099`
**Post-change snapshot:** `snapshots/native-prototype_N1130_POST_20261204_002419.tar.gz`
**Post-change SHA-256:** `798667c7586bc3f768b740072881655d56f0ee35030a4e763f3be8a645707bf6`
**Changed-file diff:** `docs/N1_13_0_CHANGED_FILES.txt`
**Raw evidence:** `native-prototype/bench_out/n1130/`

---

## 1. Method

The audit was performed read-only before any edit:

1. Verified the N-1.12.5.1 and N-1.12.6 snapshots and their SHA-256 digests.
2. Inventoried the environment, dependency lock sets, models, native runtime, QML, assets and every test module.
3. Ran the complete test suite to establish the **current** baseline (not the N-1.12.6 figure).
4. Read the composition root, lifecycle, audio-channel module, ASR service and Nemotron client, retrieval/corpus, navigation, Follow, voice commands, slides/alerts, presentation state, output manager, renderer, canvas, NDI service/sender, display manager, theme/alert/slide persistence, packaging and the benchmark harnesses.
5. Ran the existing lifecycle, persistence, output-reliability and NDI audits, then wrote targeted probes for anything the harnesses did not cover.

Two product defects met the "demonstrated, reproducible, safely fixable" bar and were fixed (presentation session ownership; an unbounded diagnostic transition buffer). Everything else is recorded as a finding, a limitation, or a pre-existing condition.

---

## 2. Verified baseline

| Item | Value |
|---|---|
| Full suite before edits | **9 failed, 1677 passed, 25 skipped in 331.05 s** |
| Full suite after edits | **9 failed, 1681 passed, 25 skipped in 333.56 s** (same nine, +4 new tests) |
| Failures | 2 × `test_retrieval_book_aliases`, 3 × `test_retrieval_n194_corrections`, 4 × `test_retrieval_n196_boundaries` |
| Root cause of those 9 | The optional semantic pack is absent: `native-prototype/semantic/` is empty, so `RetrievalEngine` falls back from `path="semantic"` to `path="text"`. Every failure asserts `path == "semantic"` or a semantic result. |
| Identical to N-1.12.6? | Yes — same 9 test ids, same counts. The N-1.12.6 report recorded `9 failed, 1677 passed, 25 skipped in 309.73 s`. |
| Classification | Pre-existing, environment/artifact-blocked, **not** a regression and **not** suppressed. |

The semantic pack is treated as optional by the build (`packaging/vsl.spec` copies `semantic/` only when `semantic/mappings/dual_embeddinggemma_map.json` exists). Production therefore degrades to lexical retrieval rather than failing. Semantic retrieval is **NOT RUN** in this environment.

---

## 3. Composition root and actual ownership

`AppController` (`src/vsl/application/app.py`) is the single composition root. No service constructs another service; every dependency is passed in, and services receive callbacks instead of reaching back into the controller. This is the property that keeps the diagram honest — there is no hidden service locator.

### 3.1 Components, owners and dependents

| Component | Owns | Depends on | Published state |
|---|---|---|---|
| `PresentationService` | The authoritative `Verse`, presentation revision, per-output delivery mode (live/black/cleared), alert draft + on-air alert snapshot, alert style persistence | nothing | `verseChanged`, `revisionChanged`, `statusChanged`, `alertChanged` |
| `OutputChannel` (×2: `presentation`, `hdmi`) | Delivery mode of one logical output | — | `modeChanged` |
| `SlideDeck` | Deck authoring, selection, `slides.json`, and the *session* that remembers which verse to restore | `PresentationService` (writes verses through it) | `changed`, `selectionChanged`, `presentingChanged`, `messageChanged` |
| `WorkspaceState` | Bible browser state, translation identity, corpus access, retrieval rows, `bible-preferences.json` | `Corpus`, `RetrievalEngine` | `browserChanged`, `retrievalChanged`, … |
| `ScriptureNavigation` | Manual navigation, Follow state machine, history, generation boundary, recovery | workspace, presentation, diagnostic recorder | `stateChanged` |
| `FollowController` / `FollowScheduler` | Chapter-follow session, alignment worker, generation invalidation | corpus/retrieval, presentation via callback | via navigation |
| `AsrService` | Listening lifecycle, device/channel selection, transcript normalization, voice/custom commands, `audio-preferences.json` | `NemoAsr` client, `StreamingRetrievalCoordinator`, `vsl_audio_channels` | `changed`, `devicesChanged`, `channelMetricsChanged`, transcript signals |
| `StreamingRetrievalCoordinator` | Transcript → reference → presentation for automatic (voice) input | workspace, `present` callback | — |
| `AsrStartup` | Model-loading worker and readiness | `AsrService`/`nemo_asr` | readiness signals |
| `NemoAsr` (`asr/nemo_asr.py`) | The owned `nemo-speech.exe` process, WebSocket session, process job | Nemotron runtime + Q8_0 model | transcript events |
| `vsl_audio_channels` | Python-only device enumeration, channel routing, resampling, capture | `sounddevice`, `scipy.signal` | callbacks |
| `OutputWindowController` | Output `QQuickView` windows (Direct/HDMI) | QML, presentation, theme | `openCount`, per-channel state |
| `OutputManager` | **Exclusive** output mode (none/NDI/direct/HDMI) and backend lifecycle | `OutputConfiguration`, `DisplayManager`, `NdiOutput` | `changed`, `canvasChanged` |
| `BroadcastRenderer` | The off-screen always-exposed `QQuickView` hosting `BroadcastCanvas.qml` | QML, theme, presentation | — |
| `CanvasFrameSource` | Fixed-resolution raster grabs as NDI `Frame`s | renderer/canvas | `last_size`, failure counters |
| `NdiOutput` | Pacing timer, freshness guard, operator-visible NDI state | canvas source, sender, presentation, theme, outputs | `changed` |
| `NdiSender` | One worker thread, one frame slot, real `ndi-python` backend | `NDIlib` | `SenderStats` |
| `DisplayManager` | Screen enumeration/resolution | Qt screens | `removed` |
| `ThemeStore` / `ThemeRepository` | Theme library, active theme, `themes.json` | font catalog, asset resolver | theme signals |
| `AppearanceSettings`, `UiState`, `WorkspaceLayout`, `StartupScreen` | Chrome palette, settings/detection preferences, layout, welcome surface | `data_dir` | own change signals |
| `ShutdownCoordinator` | The one ordered, idempotent teardown | controller internals | `stepFinished`, `finished` |
| `DiagnosticsService`, `LatencyRecorder` | Trace/metrics recording | — | — |

### 3.2 State and event flow

```
 microphone ──► vsl_audio_channels (device, channel, resample)
                     │  float32 blocks (Python only)
                     ▼
              ChannelCapture ──► NemoAsr WebSocket ──► nemo-speech.exe
                     │                                     │
                     │ partial / final transcript events ◄─┘
                     ▼
              AsrService ──► StreamingRetrievalCoordinator ──► WorkspaceState (corpus)
                     │                                              │
                     │ voice/custom commands                        │ Verse
                     ▼                                              ▼
              ScriptureNavigation ───────────────────────► PresentationService
                     ▲                                              │
                     │ manual browse / direct reference             │ verseChanged / revision
                     └──────────── WorkspaceState                   │
                                                                    ├──► BroadcastCanvas.qml (renderer host)
                                                                    │        └──► CanvasFrameSource ──► NdiSender ──► NDI
                                                                    └──► OutputWindowController (Direct/HDMI windows)
```

* **Presentation is pull-free and single-owner.** Windows and the canvas bind to `PresentationService`; nothing copies the verse into an output, so clearing one output cannot affect another and a window opened while a verse is live shows it immediately.
* **Slides and alerts do not publish.** A slide is materialised as a `Verse` with `source="slide"` and written through `present()`; an alert is a property of the same service and is drawn by the same canvas.
* **Navigation generation.** `AppController._navigation_generation` advances on every accepted manual navigation. Voice commands carry the value observed when their final was accepted, so a queued command cannot cross a later manual selection.
* **Follow generation.** `FollowScheduler.invalidate(generation)` discards stale alignment results; `note_manual_presentation()` pauses Follow and adopts the manual position.

### 3.3 Asynchronous boundaries

| Boundary | Thread/process | Guard |
|---|---|---|
| Audio capture | PortAudio callback thread + capture thread | lock-free queue into ASR |
| ASR | `nemo-speech.exe` child process + WebSocket reader thread | session id, finalize timeout, reconnect counters |
| Startup model load | `AsrStartup` worker thread | `join()` in shutdown |
| NDI pacing | GUI thread `QTimer` (16 ms) | grab-pending flag, 2.5 s freshness guard |
| NDI submission | `vsl-ndi` worker thread | single pending slot, supersede counter |
| Shutdown | `vsl-shutdown` worker thread | idempotent state machine, `aboutToQuit` waits |
| Follow alignment | scheduler worker | generation invalidation |

### 3.4 Resource creation and release

* `nemo-speech.exe` is spawned as a **direct child** with `CREATE_NO_WINDOW` and a Windows **process job** installed first (`install_process_job()`), so a killed VSL still reaps it. `NemoAsr.shutdown()` stops the client, terminates the child and verifies.
* The NDI runtime sender is created in `NdiSender._run` and destroyed in its `finally`; `OutputManager._stop_backend()` stops the backend, the sender and every output window.
* `BroadcastRenderer` creates the off-screen window in `start()` and destroys it in `shutdown()` on the GUI thread (the only thread allowed to).
* Audio streams are closed by `AsrService.shutdown` and by `vsl_audio_channels` on device change.

---

## 4. Findings

### F1 — Slide session outlived its presentation (FIXED)

**Severity:** high (wrong content on air).
**Location:** `src/vsl/application/slides.py`.

`SlideDeck` remembered "the verse to restore" when a slide went live and only cleared it when the deck itself was stopped. If the operator navigated manually while the deck was presenting, the deck still reported `presenting = true`, and advancing the deck after that navigation snapshotted nothing. Stopping the deck then restored the verse from **before** the manual selection.

Reproduction (`bench_out/n1130/repro_presentation_ownership.py`):

| Step | Before fix | After fix |
|---|---|---|
| Present slide 1 (return = John 3:16) | — | — |
| Manual navigation to John 3:17 | deck still `presenting` | deck ends its session (`presenting=false`) |
| Advance deck to slide 2 | no new snapshot | snapshots John 3:17 |
| Stop deck | **John 3:16 live** (older than the manual choice) | **John 3:17 live** |

This directly violated mission §11 ("an old Scripture update must not overwrite newer manually selected Scripture") and left the Slides sheet claiming to present content that was no longer live.

**Fix:** `SlideDeck` now observes `PresentationService.verseChanged`. When a presentation that is not one of its own slides takes the programme, the deck ends its session and discards the stale restore verse. `stopPresentation()` clears the session before restoring, and its message no longer claims a restore that did not happen. 3 regression tests added in `tests/test_n1130_presentation_ownership.py`; the 2 pre-existing slide tests still pass.

### F2 — `PresentationService.present()` accepts any caller (OPEN, architectural)

**Severity:** medium (latent).
**Location:** `src/vsl/presentation/state.py`.

`present()` has no token, generation or revision check: it replaces the verse unconditionally. Correct ownership is enforced by each caller (navigation generation, Follow generation, the new deck watcher). This is safe today because there are few callers and each is audited, but it is the single structural weakness in the presentation story: a future caller that owns an asynchronous result can overwrite newer content.

**Recommendation (not implemented — would be an architectural change):** give `present()` an optional `(session_id, utterance_id, generation)` token and reject a stale token centrally. This was deliberately not done in a reliability milestone.

### F3 — `Corpus.canonical_book()` does not fold spoken aliases (OPEN, low)

`canonical_book("Habakuk")` returns `"Habakuk"`, while `classify_reference("Habakuk 2:5")` correctly resolves to `Habakkuk`. Every presentation and navigation path parses first (`classify_reference` → `reference.book`), so no user-visible defect exists today. The asymmetry is a trap for a future caller that passes raw operator text straight to the corpus. No change made.

### F4 — Optional semantic pack absent (PRE-EXISTING, BLOCKED)

`semantic/` is empty. `RetrievalEngine` reports `semantic: resources-missing` and falls back to `text`. Nine tests assert the semantic path and fail. The packaged build already treats the pack as optional. Semantic retrieval is not validated here.

### F5 — NDI raster shrink is not visible to an established receiver (LIMITATION, no code change)

`NdiOutputBackend.resolution_changed()` deliberately keeps the sender alive ("NDI allows the frame size to change mid-stream"). Measured with an independent raw receiver (`bench_out/n1130/repro_ndi_receiver.py`): a raster **increase** (1280×720 → 1920×1080) is received normally; a later **decrease** back to 1280×720 produces **zero** received frames while VSL keeps submitting correct 1280×720 frames (`send_send_video_v2` returns, sender size 1280×720, state `sending`). A sender restart did not recover the already-connected receiver.

The submission side is correct and verified (BGRA, stride = width×4, 30000/1001, configured resolution, pixel equality ≤ 4 mean channel difference). The loss happens downstream of the send call, so no VSL change is justified without an external receiver (OBS / Studio Monitor) to attribute it properly. Recorded as a documented interoperability limitation; see the hardware report.

### F6 — `bench/process_lifecycle.py` dual predicate required a redundant event (FIXED, evidence tooling)

The `dual` scenario scored a healthy second instance as failed because `b_recovered` demanded a **new** `asr_phase: listening` row after the first instance closed. A continuously listening instance never re-emits that phase, and closing a second instance that shares the microphone legitimately makes the survivor's capture re-open: measured `reconnecting → listening` in 0.4 s.

The predicate now asserts the meaning of the scenario with stronger, event-independent evidence: the second instance is alive, **its own Python and `nemo-speech.exe` processes are present**, and its **last** ASR phase after the first close is `listening`. Transient reconnects are counted and reported (`b_reconnects_after_a`), not treated as failure. Result: `passed=true`, one reconnect, both processes alive.

### F7 — Diagnostic transition buffer was unbounded (FIXED)

**Severity:** low (diagnostics only, but a real growth path on a long live session).
**Location:** `src/vsl/diagnostics/recorder.py::DiagnosticSession.record_transition`.

The class advertises `transition_capacity=2000` and a `transitionDropped` counter, but the guard only incremented the counter and then appended anyway. The list therefore grew without limit. Fixed to count the drop and refuse the append, with a capacity test added. This was **not** the cause of the stability-run growth (the application does not call `record_transition` during normal presentation), but it was a genuine unbounded buffer.

### F8 — No duplicated presentation publisher was found

Slides, alerts, Direct, HDMI and NDI all reach the same `PresentationService` and the same `BroadcastCanvas.qml`. `OutputManager` is the only code that starts or stops an output. No second arbiter, no second renderer, no second command registry, no second navigation engine.

---

## 5. Change set

| File | Change | Why |
|---|---|---|
| `src/vsl/application/slides.py` | Deck watches `presentation.verseChanged`; ends its session on outside takeover; `stopPresentation()` clears session before restoring | Fixes F1 |
| `src/vsl/diagnostics/recorder.py` | `record_transition` now refuses the append once its capacity is reached and counts the drop | Fixes an unbounded diagnostic buffer (see F7) |
| `src/vsl/bench/process_lifecycle.py` | Dual-scenario predicate rewritten around process evidence and final ASR phase | Fixes F6 (evidence correctness only) |
| `tests/test_n1130_presentation_ownership.py` | New: 3 regression tests for deck/manual ownership | Guards F1 |
| `tests/test_n1125_diagnostics.py` | New: transition-buffer capacity test | Guards F7 |
| `bench_out/n1130/*.py` | Audit probes (ownership, NDI resolution, NDI receiver, corpus integrity, settings persistence, stability) | Evidence, not shipped code |

No ASR, audio-capture, VAD, resampling, block-size, model, quantization or inference setting was touched.

---

## 6. Remaining architectural risks

1. **Unguarded `present()`** (F2) — the one change worth making next, centrally rather than per caller.
2. **Single-process microphone sharing** — two VSL instances on one input is tolerated and recovers, but it is not a supported configuration and produces a reconnect on the survivor.
3. **Semantic pack availability** is an artifact, not code; release packaging must assert it exists when semantic mode is claimed.
4. **NDI raster changes** should be validated against a real receiver before the sender-restart strategy is changed (F5).
