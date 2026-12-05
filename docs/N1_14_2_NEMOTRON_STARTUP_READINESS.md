# N-1.14.2 — Nemotron 0.6B startup readiness

**Milestone:** N-1.14.2, Part C
**Scope:** native prototype (`native-prototype/`)
**Model:** Nemotron streaming English 0.6B, Q8_0 GGUF (`ebe59e5a…`), runtime
`nemo-speech 0.3.0`, `RNNT_RIGHT_CONTEXT = 1` unchanged.

## 1. What the startup path actually is

The prototype already had a readiness coordinator, and it was already driven by
the runtime rather than by a clock:

```
src/vsl/main.py
    controller.startup.prepare()          # welcome surface visible
    create_operator_view(controller)
    QTimer.singleShot(0, controller.startup.start)   # 0 ms, not a delay

src/vsl/asr/startup.py  (AsrStartup, worker thread)
    1. nemo_asr.verify_installation()      runtime --version + model size/SHA-256
    2. nemo_asr.ensure_server()            spawn exactly one nemo-speech.exe and
                                           wait for GET /ready == true and a model
                                           reporting streaming=true
    3. nemo_asr.probe_streaming_context()  open a realtime WebSocket, receive
                                           session.created, send session.update,
                                           wait for session.updated, close
    4. publish ready=True                  → overlay opacity → 0 → operator window

qml/StartupOverlay.qml
    opacity: App.startup.active ? 1 : 0
```

Evidence that no artificial hold exists in the source:

* `AsrStartup.minimumVisibleMs` is `0` and its docstring says so;
* the only `Timer` in `qml/Main.qml` is the 2,600 ms toast;
* the only scheduling around startup is `QTimer.singleShot(0, …)`;
* a search for `sleep(2..9)` in `src/vsl` finds only benchmark scripts under
  `bench/process_lifecycle.py`.

`/ready` is not treated as proof by itself: `_probe()` also requires a model with
`streaming: true`, and `probe_streaming_context()` requires the real
`session.created`/`session.updated` handshake. Process existence, file presence
and elapsed time are never readiness signals.

## 2. What was added in this milestone

The runtime gating existed; the *observable states* did not. Added:

1. **Explicit phases** — `AsrStartup.state` is now one of
   `STARTING`, `LOADING_MODEL`, `INITIALIZING_STREAMING`, `READY`, `FAILED`,
   derived from the stage the worker has actually reached.
2. **Measured marks** — `AsrStartup.timeline` reports
   `resourcesMs`, `modelLoadedMs`, `streamingReadyMs`, `readyMs` (from
   `start()`) and `overlayHiddenMs` (reported by QML when the loading surface has
   finished fading out). These are observations, not estimates.
3. **A truthful loading screen** — `startupStatus` now shows the current runtime
   detail ("Checking runtime and model files", "Loading the model into memory",
   "Opening the streaming context", "Ready") instead of a static "Opening VSL".
4. **Dismissal is measurable** — `StartupOverlay.onOpacityChanged` calls
   `App.startup.markOverlayHidden()` once a real READY has faded the surface out.

Nothing waits longer than the runtime does. The overlay closes in the same frame
that READY is published (plus its existing 280 ms fade).

## 3. Measured startup (this machine, 2026-12-04)

Command:

```
.venv/Scripts/python.exe scripts/measure_startup_readiness.py
```

It runs the real boot sequence (welcome surface + `QQuickView` of `Main.qml`,
offscreen), starts the real `AsrStartup`, loads the real 0.6B model with the real
runtime, then presses Listen. Two consecutive runs:

| Measurement | Run 1 (model hash computed) | Run 2 (verification cache hit) |
|---|---|---|
| `STARTING` observed (script start) | 1,242 ms | 812 ms |
| Resource verification complete (`resourcesMs`) | 4,490 ms | 548 ms |
| `LOADING_MODEL` observed | 5,686 ms | 1,313 ms |
| Model loaded, `/ready` verified (`modelLoadedMs`) | 11,075 ms | 6,608 ms |
| `INITIALIZING_STREAMING` observed | 12,271 ms | 7,369 ms |
| Streaming handshake complete (`streamingReadyMs`) | 11,480 ms* | 6,939 ms |
| `READY` observed | 12,685 ms | 7,698 ms |
| `readyMs` mark | 11,480 ms* | 6,939 ms |
| Loading surface fully gone (`overlayHiddenMs`) | 11,768 ms* / 12,953 ms script clock | 7,219 ms* / 7,969 ms script clock |

\* Marks are measured from `AsrStartup.start()`; the "observed" column is
measured from the script's first line, so it also contains Qt start-up, QML
loading and the welcome-surface wallpaper analysis.

Difference between the runs is exactly what real work explains: 3.9 s of model
SHA-256 hashing on the cold run and 0 s on the cached one. A fixed timer would not
produce that difference.

**Absolute numbers for this machine:** the 0.6B model is loaded and the streaming
context is open after **6.9 s (warm) / 11.5 s (cold hash)**, and the operator
window is usable **~0.3 s later**, when the fade completes. On the warm run the
whole application is interactive 7.7 s after process start.

## 4. The model is loaded once, and Listen reuses it

Measured in the same run, after READY:

| Check | Run 1 | Run 2 |
|---|---|---|
| `nemo-speech` processes before startup | none | none |
| `nemo-speech` processes after startup | 1 (pid 9352) | 1 (pid 5172) |
| `nemo-speech` processes after pressing Listen | 1 (same pid) | 1 (same pid) |
| `AsrService.startListening()` return time | 18 ms | 11 ms |
| ASR phase immediately after Listen | `listening` | `listening` |
| `AsrService.error` after Listen | empty | empty |
| `nemo_asr.ensure_server()` again (reuse path) | 4 ms | 12 ms |

There is no second model instance: the runtime started during the loading screen
is the one the listening workflow talks to over the same local streaming
endpoint, and a repeat `ensure_server()` short-circuits on the already-ready
server. The user presses Listen and audio capture starts in ~11–18 ms.

## 5. Failure handling

Unchanged in shape, now explicitly observable as `FAILED`:

* the worker never publishes `ready` on an exception;
* the overlay stays visible, shows "Startup needs attention", the runtime error
  text, and **Retry** / **Exit VSL** actions;
* the underlying error is logged (`log.exception("speech startup failed")`) and
  the Nemotron process log path is included in the message when the runtime
  exited (`nemo-speech exited with code N; see %LOCALAPPDATA%\VSL\logs\nemo-speech.log`);
* if the runtime exits mid-startup, `ensure_server()` notices `proc.poll()` and
  raises rather than waiting for a timeout;
* `Retry` re-runs the whole sequence on a fresh worker;
* closing the window during startup is a cancellation, not a failure: no error
  surface, no traceback.

Covered by `tests/test_n1142_recovery_and_startup.py`:

```
test_startup_reports_real_states_and_measured_marks
test_startup_shows_streaming_phase_while_it_initializes
test_startup_has_no_fixed_delay
test_startup_failure_is_truthful_and_retryable
```

`test_startup_has_no_fixed_delay` fails if a constant wait is ever introduced: with
no real work to do, READY must arrive in under one second.

## 6. Files changed

| File | Change |
|---|---|
| `src/vsl/asr/startup.py` | explicit `state` phases, measured `timeline` marks, `markOverlayHidden()`, phase logging |
| `qml/StartupOverlay.qml` | status text follows the real runtime detail; reports the moment the surface is gone |
| `scripts/measure_startup_readiness.py` | **new** — real, repeatable startup measurement |
| `tests/test_n1142_recovery_and_startup.py` | startup state, ordering, no-timer and failure/retry tests |

Untouched on purpose: `RNNT_RIGHT_CONTEXT`, the served model, the runtime version,
`AsrService` streaming configuration, and the retrieval/presentation path.
