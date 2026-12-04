# N-1.6 — Exclusive output modes, configurable resolution, Enter-to-live

This milestone turns the two fixed 1280×720 output windows into one configurable
output: **one mode at a time, one chosen resolution, one chosen destination**, and
adds **Enter** as "send the selected passage to live" in the Scriptures workspace.

Everything remains the same single renderer (`qml/slide/Slide.qml`), the same
operator window and the same catalogued interface. No new settings page, no second
Scripture composition.

---

## 1. Requirements → implementation

| Requirement | Where |
|---|---|
| Three mutually exclusive modes + Disabled | `outputs/config.py` (`MODE_*`), `outputs/manager.py` (`OutputManager.activate`) |
| Tear down before start, no duplicates | `OutputManager._stop_backend()` then `backend.start()` in `activate` |
| Failure → safe NONE with visible error | `OutputManager._fail()` (mode NONE, backend stopped, message + `error`) |
| Presets + custom width/height + validation | `outputs/config.py` (`PRESETS`, `validate_resolution`, `applyResolution`) |
| Renderer at the configured resolution | `qml/outputs/BroadcastCanvas.qml` + `outputs/canvas.py` |
| NDI already knew how to send BGRA frames | `ndi/service.py`, `ndi/sender.py` (unchanged wire path) |
| Display name/resolution/refresh/primary, selection, removal | `displays/screens.py` (`DisplayManager`), `outputs/manager.py` |
| Persistence, no auto-start by default | `outputs/config.py` (`OutputRepository`, `startOnLaunch=False`) |
| Outputs overlay, active mode unmistakable | `qml/panels/OutputsOverlay.qml` |
| Enter sends the selection, never while editing | `qml/workspaces/ScripturesWorkspace.qml`, `qml/components/Field.qml`, `application/workspace.py` |

---

## 2. Output subsystem

```
AppController
  .output    OutputManager          active mode, lifecycle, errors, resolution, display
               .config   OutputConfiguration   what the operator chose (persisted)
               .displays DisplayManager        enumerate / resolve / removal
               .ndi      NdiOutput             sender + canvas frame source (existing service)
               backend   NdiOutputBackend | WindowOutputBackend
```

### 2.1 `OutputConfiguration` (`outputs/config.py`)

Pure data + validation, persisted atomically to `<data-dir>/outputs.json`:

```json
{
  "mode": "direct",
  "width": 1280, "height": 720,
  "custom_width": 1440, "custom_height": 810,
  "preset": "1280x720",
  "display_name": "\\\\.\\DISPLAY1", "display_index": 0,
  "fullscreen": false,
  "ndi_name": "VSL",
  "start_on_launch": false
}
```

* presets: 640×480, 800×600, 1024×768, 1280×720, 1366×768, 1600×900,
  1920×1080 (default), 2560×1440, 3840×2160, plus Custom;
* validation bounds: 160×90 minimum, 7680×4320 maximum, and a `MAX_PIXELS`
  cap so a custom canvas cannot allocate an absurd BGRA buffer. Rejections
  return a message instead of raising;
* `startOnLaunch` defaults to **false**, so a restart never opens a window or
  starts a sender on its own. The remembered mode is shown as selected but
  inactive until the operator starts it.

### 2.2 `OutputManager` (`outputs/manager.py`)

Explicit state machine. `activate(mode)` always stops the current backend before
starting the next:

```
NONE ↔ NDI ↔ VSL_DIRECT ↔ HDMI ↔ NONE
```

Invariants enforced by construction:

* one backend object at most — `_backend` is replaced, never added to;
* every backend `stop()` closes its window / destroys its sender before the new
  one starts, so no orphaned `QQuickWindow` and no stale NDI sender;
* `PresentationService` and `ThemeModel` are untouched by mode changes: the
  program channel keeps its mode (live/black/cleared) and the current verse;
* a failed start calls `_fail()`: mode returns to `NONE`, the backend is stopped
  and the message is shown in the overlay (and `output.error` for tests);
* `shutdown()` stops whatever is active — called from the window close handler
  and `AppController.quit()`.

Backends (conceptual names adapted to the existing code):

| mode | backend | window |
|---|---|---|
| NDI | `NdiOutputBackend` → existing `NdiOutput` service | none |
| VSL Direct | `WindowOutputBackend(windowed=True)` | operator-chosen display, windowed or fullscreen |
| HDMI | `WindowOutputBackend(windowed=False)` | selected display, always fullscreen |

Both window modes render the **same** `qml/outputs/OutputWindow.qml`, which
letterboxes the fixed-size canvas (never stretches) and does not change the OS
display mode. HDMI is a fullscreen window on the chosen display, not a display
mode switch.

---

## 3. Render target and resolution

The N-1.5 sender grabbed the program *window*, so the raster was the window's
size. That is exactly what this milestone had to remove.

### 3.1 The canvas

`qml/Main.qml` hosts one hidden `BroadcastCanvas` at the configured output size:

```
canvas logical size = configured pixels / window.devicePixelRatio
```

On this machine (DPR 1.25) a 1280×720 output is a 1024×576 logical item; the grab
target is that logical size, and Qt rasterises at `target × DPR` = 1280×720.
The device-pixel raster is therefore exact, independent of the operator window,
and independent of the desktop's own resolution (1280×720 and 1920×1080 were both
transmitted from a 1536×864 desktop).

`outputs/canvas.py` (`CanvasFrameSource`):

* asynchronous `grabToImage()` (the synchronous `QQuickRenderControl` path
  crashes on Qt 6.12 D3D11 — see N-1.5 notes);
* one grab in flight, a stale-pending guard (2 s) so a lost callback cannot wedge
  the sender;
* if Qt returns an off-by-≤2 px raster because of DPR rounding, it is rescaled to
  the exact configured size rather than transmitted wrong;
* no NDI frame is produced until the canvas has a size and a window, so NDI
  never needs a visible output window.

Two Qt behaviours were found and pinned down while verifying this on real
hardware, and both are covered by notes in the code:

1. **`grabToImage(target)` rasterises at `target × devicePixelRatio`.** Passing
   device pixels produced 1600×900 for a 1280×720 canvas at 125% scaling. The
   target must be the logical item size. Regression test:
   `test_canvas_grab_is_configured_raster_on_a_fractional_dpr`.
2. **A hidden item whose child toggles `visible` can keep returning a stale
   texture.** BLACK→CLEAR→RESTORE left the canvas black forever because the
   `Slide` subtree was removed from and re-added to the scene graph. The canvas
   now applies BLACK/CLEAR with `opacity`, never by removing the subtree, so the
   hidden render target repaints correctly after RESTORE.

### 3.2 Windows and letterboxing

`qml/outputs/OutputWindow.qml` centres the canvas and scales it with
`min(window/canvas)`; bars fill the rest. Typography still comes from `Slide`'s
1920×1080 reference units scaled by the canvas height, so text layout does not
depend on the operator monitor or the window size.

### 3.3 Resolution changes

A change goes through `OutputManager.applyResolution()` →
`OutputConfiguration` (persist) → `canvasChanged` → the QML item resizes →
`backend.resolution_changed()` → `NdiOutput.markDirty()`. NDI may change frame
size mid-stream, so the sender is **not** restarted; a new 1920×1080 frame simply
follows the old 1280×720 one. A windowed mode keeps its window and re-letterboxes
the new canvas.

---

## 4. Displays

`displays/screens.py` enumerates `QScreen`s into `ScreenInfo` (name, index,
physical and logical size, DPR, refresh rate, primary) and `DisplayManager`
exposes them to QML as options, remembers the chosen display by **name** (falling
back to index), and emits `removed` when a screen disappears.

On removal of the selected display, `OutputManager` stops the window backend,
returns to `NONE` and reports "The selected display was disconnected." — no
crash, no fullscreen window left stranded, and the operator can pick another
display. If the remembered display is missing at startup, the first available
display is chosen; nothing is opened automatically.

---

## 5. Outputs overlay

The existing modal sheet keeps its size and styling. New content, in order:

1. **status row** — active mode, selected mode, live NDI/resolution summary;
2. **OUTPUT MODE** — one `Select` (Disabled / NDI / VSL Direct Output / HDMI
   Output), with the one-active-at-a-time note;
3. **OUTPUT RESOLUTION** — preset `Select`, Custom width/height fields with
   validation and Apply, and the canvas line
   ("1024 × 576 logical · 1280 × 720 raster");
4. **TARGET DISPLAY** — shown only for modes that need a physical display, with
   name, resolution, refresh, primary marker;
5. **mode panel** — only the selected mode's controls:
   * NDI: source name, Start/Stop sender, state pill, resolution, frame rate,
     frames sent, dropped, submit/grab ms, errors, "No output window is opened in
     this mode";
   * VSL Direct: Open/Close, fullscreen toggle, display, windowed/fullscreen;
   * HDMI: Enable/Disable, display, "always fullscreen", current display info;
6. **error line** when a transition fails.

The active mode is also the sheet's accent border and the parenthetical in the
status row; inactive modes' controls are not rendered.

---

## 6. Enter — send to live

`ScripturesWorkspace` is a focus scope with `Keys.onReturnPressed` /
`onEnterPressed`. It only receives Enter when no focused child consumed it, so:

* a focused `TextField` (`Field.qml`) consumes Return/Enter, emits
  `editingFinished` and keeps its normal behaviour — this covers the reference
  search, custom width/height, the NDI source name and theme name fields;
* the theme text editors and dialogs own their keys;
* Enter with no selection does nothing (`sendSelected()` returns false);
* a successful send calls `presentIndex(selection)` — the same call the Present
  button makes. No backend is restarted;
* `workspace.selection` is cleared when a filter removes the selected row, so a
  stale hidden selection can never be sent.

Selection happens on a single click in the reference browser (the click also
presents, preserving the existing interaction); the row shows the selected state
and the toolbar's LIVE indicator reflects the new presentation.

---

## 7. N-1.5 behaviour preserved

* BGRA, `width*4` stride, 30000/1001 metadata, discoverable source name;
* start/stop lifecycle, restart on rename, keepalive, latest-frame slot, no
  queuing of stale verses;
* BLACK, CLEAR, RESTORE, theme changes, verse changes all reach the wire;
* NDI still opens no window; `startOnLaunch` off means nothing auto-starts.

Changed by design: the frame source is the canvas rather than a window, and the
frame size is the configured resolution rather than the window size.

---

## 8. Files

Created:

* `src/vsl/outputs/config.py` — modes, presets, validation, atomic persistence
* `src/vsl/outputs/canvas.py` — `CanvasFrameSource` (async, DPR-correct)
* `src/vsl/outputs/manager.py` — `OutputManager`, `NdiOutputBackend`, `WindowOutputBackend`
* `qml/outputs/BroadcastCanvas.qml` — the hidden fixed-size render target
* `tests/test_outputs.py` — 29 tests
* `docs/N1_6_OUTPUT_MODES.md` — this document

Modified:

* `src/vsl/outputs/windows.py` — `openOutput(width, height)`, window fitting helper
* `src/vsl/displays/screens.py` — `ScreenInfo.refresh_hz`, `DisplayManager`
* `src/vsl/ndi/service.py` — canvas frame source, async grab, no window opening
* `src/vsl/application/app.py` — manager/display config wiring, `sendSelected()`,
  startup only on `startOnLaunch`, `quit()` shuts outputs down
* `src/vsl/application/workspace.py` — selection state, filter-aware clearing
* `src/vsl/presentation/state.py` — `channel()` is a `Slot` (QML can call it)
* `src/vsl/main.py` — close handler, `--fullscreen` activates Direct
* `qml/Main.qml` — hidden canvas, attach/detach
* `qml/panels/OutputsOverlay.qml` — the new configuration sheet
* `qml/outputs/OutputWindow.qml` — letterboxed fixed canvas
* `qml/workspaces/ScripturesWorkspace.qml` — Enter handling
* `qml/workspaces/BookSearchPanel.qml` — selection, object names
* `qml/components/Field.qml` — Enter commits and is consumed
* `qml/components/Select.qml` — stable `selectOption:<value>` handles for audits
* `src/vsl/bench/{uiauto,audit_ui,audit_deep,ndi_verify}.py` — exclusive-mode
  audits, canvas-based NDI verification, deterministic Select interaction

---

## 9. Verification

### Automated tests — 144 passed

`pytest -q` (offscreen, software backend): 144 passed, 0 failed. `test_outputs.py`
covers defaults, presets, custom validation, persistence, fractional-DPR raster,
exclusive transitions (NDI→Direct→HDMI→NDI), failure fallback, rapid switching,
shutdown, NDI resolution/name/state, displays and fallback, and all Enter cases
(sends verse, sends passage, nothing selected, search/width/height/NDI-name/
dialog safety, one send per Enter, no backend restart).

### Interaction audits

| runner | result |
|---|---|
| `--audit` (walkthrough) | 76 passed, 0 failed |
| `--audit-deep` (interactive + layout) | 142 passed, 0 failed |
| `--reliability` (legacy two-window API, resize/black/clear cycles) | 49 passed, 0 failed |

The audits now activate VSL Direct through the overlay's mode selector, verify
that exactly one window exists, switch to HDMI and back, change the resolution to
1280×720 through the resolution selector, and disable the output — and still run
the full original theme/designer/search/window coverage.

### NDI loopback (real runtime, real receiver) — 47 checks, 0 failed

`--ndi-verify` starts NDI through the manager (the same call the overlay makes),
finds the source with an independent NDI finder, connects a real receiver, and
compares what arrived with the broadcast canvas' own pixels:

* 1280×720 BGRA, stride 5120, 30000/1001; received pixels differ from the canvas
  by 0.25 mean absolute channel value;
* resolution changed mid-stream 1280×720 → 1920×1080 → 1280×720 on a 1536×864
  desktop, with **no output window opened** (`openCount == 0`);
* verse and theme changes arrive (mean difference 0.54 / 0.50);
* BLACK and CLEAR transmit black (brightness 0.67), RESTORE republishes the verse;
* present → submission median **47.8 ms**, max 65.4 ms (target < 100 ms);
* Stop stops frames; restart publishes the current verse;
* NDI → Direct stops the sender and opens one window; no frames arrive after the
  switch; Direct → HDMI leaves one fullscreen window; HDMI → NDI closes it and
  restarts the sender.

### Fidelity gates

`--fidelity`: 25 of 26 checks. The single failure is
`settings_sheet.height` (measured 780, spec 843): the gate resizes the operator
window to 1919×1079, this desktop is 1536×864 logical, so the sheet is clamped to
the window height. It is an environment limitation, not a layout regression; the
width and navigation-column checks pass.

---

## 10. Performance

Measured on this machine (Windows 11, Qt 6.12 D3D11, DPR 1.25, 1536×864 logical):

| item | 1280×720 | 1920×1080 | notes |
|---|---|---|---|
| canvas grab (`grabToImage`, DPR 1.25) | ~32 ms | ~33–46 ms | per changed frame only |
| present → NDI submission, median | **47.8 ms** | — | target < 100 ms; max 65 ms |
| sender submit (`send_send_video`) | ~14 ms | ~8 ms (probe) | worker thread |
| static slide | no frames | no frames | 1 s keepalive, no continuous redraw |
| mode switch | < 1 s | < 1 s | teardown then start; UI stays responsive |

2560×1440 was configured and validated (`applyResolution`) but no NDI frame was
measured at that size on this machine; the canvas is 2048×1152 logical at DPR
1.25 and would fit the same path.

---

## 11. Verification status

**Implemented and automated-tested:** mode exclusivity and teardown, failure
fallback, resolution validation/persistence/canvas raster, display enumeration,
selection and removal fallback, Enter semantics and focus safety, NDI canvas
frames and resolution changes, persistence and no auto-start.

**Manually verified (this machine):** the app launches with no output open, the
overlay's mode selector starts Direct/HDMI/NDI, exactly one window appears, the
HDMI fullscreen window renders the live verse, BLACK (0.0), RESTORE (back to the
live mean), a new verse and a theme change at 1920×1080 device pixels, switching
HDMI→Direct leaves one window and Disabled leaves none, NDI transmits the
configured resolution while no VSL output window is open, and the app closes with
all outputs stopped.

**Hardware-verified:** NDI transmission through the real NDI 6 runtime to a real
receiver on the same machine (loopback). The NDI receiver display itself was not
observed, so receiver-side display latency is **not** claimed.

**Simulated only:** multi-monitor behaviour. This machine has one physical
display, so selecting a second monitor, placing the output on it and reacting to
its disconnection were exercised with mocked `ScreenInfo`s in tests. The HDMI
fullscreen window itself was opened on the available display and its pixels were
checked; it was not projected to a second physical screen.

**Not tested:** a third-party NDI receiver or hardware encoder; mixed-DPI
multi-monitor setups; 2560×1440/4K NDI frames on this hardware; macOS/Linux.

---

## 12. Known limitations

* The canvas was hosted by the operator window in this milestone. Minimising the
  operator window could stop NDI because the canvas left the rendered scene
  graph. This is resolved in N-1.7 (`docs/N1_7_INDEPENDENT_BROADCAST.md`), which
  moves the canvas to its own always-exposed render view.
* The first grab after startup can occasionally be slow on D3D11; the source
  retries after the stale-pending window instead of blocking the UI.
* HDMI never changes the OS display mode; if the chosen display cannot show the
  configured resolution it scales (letterbox) like any other window.
* No automatic output start on launch unless `startOnLaunch` is explicitly
  enabled (there is no UI toggle for that preference yet; it is persisted).
