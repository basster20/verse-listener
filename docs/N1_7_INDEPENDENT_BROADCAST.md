# N-1.7 — Independent broadcast rendering

This milestone removes NDI's dependence on the operator window. The broadcast
canvas now lives in its own render surface, so the program keeps rendering while
the operator window is minimised, hidden, moved or resized. The configured output
resolution remains authoritative and NDI still opens no visible output window.

The Scripture composition is unchanged: the new surface hosts the same
`BroadcastCanvas.qml` / `Slide.qml` renderer. There is no second renderer and no
PNG-per-verse path.

---

## 1. Root cause

N-1.6 hosted the hidden `BroadcastCanvas` in `qml/Main.qml`, inside the operator
window's scene graph. `CanvasFrameSource` grabs it with
`QQuickItem.grabToImage()`. When the operator window was minimised or hidden,
Windows removed that scene graph from rendering and Qt returned `None` from
`grabToImage()`. NDI then reported the canvas as unavailable and stopped
producing fresh frames.

`QQuickRenderControl` was already ruled out during N-1.5/N-1.6: it crashes on
Qt 6.12's Direct3D 11 RHI backend on this machine. The viable fix was therefore a
second, always-exposed `QQuickView` that hosts only the existing canvas.

---

## 2. Architecture

```
AppController
  .broadcastRenderer  BroadcastRenderer      owns the independent QQuickView
                        .view  QQuickView -> qml/outputs/BroadcastCanvas.qml
                        .canvas BroadcastCanvas / Slide.qml at configured size
  .output             OutputManager          attaches that canvas for NDI
  .ndi                NdiOutput              grabs the canvas, never a window
```

Created:

* `src/vsl/outputs/renderer.py` — `BroadcastRenderer`, a transparent,
  off-screen, always-shown `QQuickView`. It exposes `canvas_item()` and is shut
  down by `AppController.quit()`.
* `qml/outputs/BroadcastCanvas.qml` — the single program canvas. It owns the
  configured canvas size and the shared `Slide` composition, and is used both as
  the renderer's root item and by the Direct/HDMI output window.

Modified:

* `src/vsl/application/app.py` — creates the renderer after the output manager,
  attaches its canvas to `OutputManager`, and shuts it down with the app.
* `qml/Main.qml` — no longer hosts the broadcast canvas.
* `qml/outputs/OutputWindow.qml` — reuses `BroadcastCanvas` instead of
  instantiating `Slide` a second time.
* `qml/panels/OutputsOverlay.qml` — mode options come from
  `App.output.modeOptions`.
* `src/vsl/outputs/canvas.py` — frame-freshness counters and callback timing.
* `src/vsl/ndi/service.py` — freshness monitoring, stale-grab handling and
  diagnostics.
* `src/vsl/ndi/sender.py` — keepalive can be disabled while the render pipeline
  is unhealthy.

### 2.1 The independent view

`BroadcastRenderer.start()`:

1. creates a `QQuickView` with `SizeViewToRootObject`;
2. loads `BroadcastCanvas.qml` with the same `App` / `Design` context as the
   operator window;
3. verifies the QML loaded and exposes `rootObject()` as the canvas;
4. shows the window at 1×1, frameless and transparent for input, then applies
   `WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE` to the native HWND and moves it to
   `(-32768, -32768)` at the configured physical raster size;
5. keeps it *shown*, not minimised and not hidden, because a hidden
   `QQuickWindow` is not exposed and no window grab can produce pixels.

The window is a helper render surface, not an output destination. It never
appears in the taskbar or Alt-Tab, has no title bar, and is not counted by
`OutputWindowController.openCount`. QML operator lookups skip its
`broadcastCanvas` object, so the audits never click or read the hidden canvas.

N-1.11.0H replaced the earlier `setOpacity(0.0)` / `grabToImage()` arrangement:
Windows still painted a title-bar frame and taskbar entry for that top-level
window, and asynchronous grabbing was unreliable on the D3D11 path. The host
now uses synchronous `QQuickWindow.grabWindow()` through
`CanvasFrameSource.set_image_provider()`. Do not add Qt tool/popup flags or
`setOpacity()`; both wedge Qt's nested `QTest.qWait()` event loop on Windows.

### 2.2 Resolution remains authoritative

The canvas root width/height are bound to the output configuration, exactly as
in N-1.6. The native host rectangle is resized to the configured physical raster
on every resolution change, and the synchronous window grab returns that raster
directly. The canvas remains the single composition source for Direct, HDMI and
NDI.

At 125% scaling:

| configured | canvas logical | NDI raster |
|---|---|---|
| 1280×720 | 1024×576 | 1280×720 |
| 1920×1080 | 1536×864 | 1920×1080 |
| 2560×1440 | 2048×1152 | 2560×1440 |

---

## 3. Frame freshness and diagnostics

### 3.1 `CanvasFrameSource`

New fields:

| field | meaning |
|---|---|
| `last_successful_ns` | completion time of the last successful grab |
| `last_revision` | presentation revision of that grab |
| `last_size` | frame size of that grab |
| `last_grab_ms` | grab latency in milliseconds |
| `failures` / `consecutive_failures` | failed grabs, total and current streak |
| `last_error` | why the last grab failed |
| `frame_age_ms()` | age of the newest successful frame |
| `healthy()` | at least one success and no consecutive failure |

The stale-pending guard (2 s) still drops a grab whose callback never arrives.
A successful grab resets `consecutive_failures` and records the success time.

### 3.2 `NdiOutput`

The service now treats a stale render pipeline as a source loss, not as a healthy
sender:

* if the last successful grab is older than `FRESHNESS_NS` (2.5 s), or a grab
  has been pending longer than that, the source is marked lost;
* the sender's keepalive is disabled (`NdiSender.set_keepalive_enabled(False)`),
  so NDI stops resubmitting the last frame while the pipeline is broken;
* state moves to `reconnecting`, and `lastError` / `renderError` explain why;
* the next successful frame re-enables keepalive and returns the service to
  `sending` without restarting the sender or changing the presentation.

Operator-facing diagnostics exposed to QML:

```
App.ndi.sourceOk          // canvas pipeline healthy?
App.ndi.renderError       // canvas-side failure text
App.ndi.renderFrameAgeMs  // age of the last rendered frame
App.ndi.submitFrameAgeMs  // age of the last NDI submission
App.ndi.lastError         // service-level failure text
App.ndi.state / stateText // stopped, starting, sending, reconnecting, error
```

---

## 4. Operator-window independence

`BroadcastCanvas.qml` has no parent in `Main.qml`; it is the root of a top-level
view. The operator window can therefore change without touching the render
surface:

| operator action | broadcast canvas |
|---|---|
| minimised | render window stays shown and exposed |
| hidden (closed to tray / `hide()`) | render window stays shown and exposed |
| resized | canvas size unchanged; configured resolution wins |
| moved | canvas size unchanged |
| restored | NDI sender is not restarted |

---

## 5. Verification

### Automated tests — 147 passed

`pytest -q` (offscreen, software backend): **147 passed, 0 failed**.

New coverage:

* `test_canvas_source_tracks_frame_freshness` — successful grab records time,
  size and healthy state;
* `test_canvas_source_replaces_a_grab_that_never_reports` — stale pending grab is
  dropped and counted;
* `test_a_grab_that_never_reports_is_not_reported_as_healthy` — the service
  moves to `reconnecting` and disables the sender keepalive instead of claiming
  health.

### NDI loopback — 47 checks, 0 failed

`--ndi-verify` (real NDI runtime, real receiver, real finder) passed all 47
checks with the independent renderer:

* source discoverable as `DESKTOP-5E6KMPH (VSL)`;
* 1280×720 BGRA, stride 5120, 30000/1001;
* received pixels differ from the canvas by 0.23 mean absolute channel value;
* resolution changes 1280×720 → 1920×1080 → 1280×720 with no output window;
* verse, theme, BLACK, CLEAR and RESTORE arrive and match the canvas;
* present → submission median **36.5 ms**, max **45.3 ms** (target < 100 ms);
* Stop/start, exclusive Direct/HDMI/NDI switches and sender teardown pass.

### Operator minimisation — manual harness, real NDI wire

A harness using the real `AppController`, real `Main.qml` operator window, real
NDI runtime and a real receiver measured:

| step | result |
|---|---|
| operator visible | frames received, canvas digest matches |
| operator minimised | frames kept arriving (3 more during the step) |
| verse changed while minimised | new frame arrived, mean difference 3.03 |
| operator restored | frames kept arriving (2 more), no sender restart |
| minimised again | frames kept arriving (4 more) |

A second harness grabbed the broadcast canvas locally while the operator went
through visible → minimised → restored → hidden → resized → moved. Every step
produced a 1920×1080 frame and the render window stayed exposed throughout.

### Other gates

| runner | result |
|---|---|
| `--audit` | 76 passed, 0 failed |
| `--audit-deep` | 142 passed, 0 failed |
| `--reliability` | 49 passed, 0 failed |

Raw evidence retained for this milestone:

* `bench_out/ndi_n17e/ndi_verify.json` + received PNGs;
* `bench_out/audit_n17/ui_walkthrough.json` + screenshots;
* `bench_out/audit_deep_n17/interactive_audit.json` + screenshots;
* `bench_out/reliability_n17/reliability.json` + screenshots.

The minimisation harness and performance probe printed their results directly;
they did not write a separate evidence file.

### Performance

Measured on this machine (Windows 11, Qt 6.12 D3D11, DPR 1.25, 1536×864 logical):

| configured | canvas logical | grab median | submit (service) | NDI state |
|---|---|---|---|---|
| 1280×720 | 1024×576 | 22.0 ms | 22.3 ms | sending, 1280×720 |
| 1920×1080 | 1536×864 | 32.6 ms | 11.4 ms | sending, 1920×1080 |
| 2560×1440 | 2048×1152 | 42.7 ms | 12.9 ms | sending, 2560×1440 |

No output window was opened at any size (`openCount == 0`). These are software
message-loop measurements, not receiver display latency. The N-1.6 baseline
reported a 32 ms 1280×720 grab and a 47.8 ms present-to-submission median; this
run measured 22 ms and 36.5 ms. The numbers are from separate runs, so this is
reported as "no regression observed", not as a proven speed-up.

---

## 6. Verification status

**Implemented:** independent `BroadcastRenderer` / `BroadcastCanvas.qml`, canvas
attachment to the output manager, freshness tracking, stale-grab recovery,
keepalive gating, diagnostics, and app shutdown.

**Automated-tested:** 147 unit/regression tests, including the new freshness and
stale-source cases.

**Manually verified:** the operator window minimised, hidden, resized and moved
while local canvas grabs and the real NDI wire kept producing fresh 1920×1080
frames; verse changes while minimised reached the receiver; restoration did not
restart the sender; 2560×1440 grabs and submissions succeeded.

**Hardware-verified:** real NDI 6 runtime and a real local receiver through
`--ndi-verify` (47/0). The receiver's display itself was not observed, so
receiver-side display latency is not claimed.

**Not tested:** a third-party NDI receiver or hardware encoder; mixed-DPI
multi-monitor setups; macOS/Linux; long-duration (hours) renderer stability;
driver-reset recovery on real hardware.

---

## 7. Known limitations

* The render surface is a zero-opacity top-level helper window parked off-screen.
  It is not an output destination and no program pixels are visible, but it is a
  native window and appears in Qt's window enumeration (the audits see
  `VSL · Broadcast renderer` off-screen). It does not count as an output window.
* If the render window itself is destroyed or the graphics device is lost, the
  service reports `reconnecting` and stops the keepalive. Recovery is by the next
  successful grab; a hard driver reset may require restarting VSL.
* `startOnLaunch` still defaults to false, so nothing starts automatically after
  a restart.
* The independent surface renders one canvas. Multi-channel simultaneous NDI
  outputs are not part of this milestone.