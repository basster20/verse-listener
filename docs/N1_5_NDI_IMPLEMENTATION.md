# N-1.5 — NDI broadcast output

NDI output is implemented in the native application. The sender publishes the
**program output window** — the same QML scene the operator sees — so verse,
reference, theme, background, typography and the BLACK/CLEAR/RESTORE modes all
travel to the receiver without a second renderer or a second presentation state.

Verification on this machine (Windows 11, NDI 6 Runtime, Python 3.13):
38/38 loopback checks, 115/115 pytest, 26/26 fidelity, 146/146 deep audit.
Numbers and caveats are in "Measured results"; the raw evidence is in
`bench_out/ndi_verify/`.

## 1. Architecture

```
PresentationService ── revision / OutputChannel modes ─┐
ThemeModel ────────── visual property signals ─────────┤
                                                       v
                                              ndi/service.py  NdiOutput (QObject)
                                                       │  dirty-flag pacing (16 ms window)
                                                       │  + 1 s keepalive + one settle frame
                                                       v
                                              ndi/source.py  WindowFrameSource
                                                       │  QQuickWindow.grabWindow() on the GUI thread
                                                       v
                                              ndi/sender.py  NdiSender (worker thread)
                                                       │  single latest-frame slot
                                                       v
                                              RuntimeNdiBackend → NDIlib → network
```

- `AppController.ndi` is constructed once, exposed to QML as `App.ndi`, and
  stopped in `AppController.quit()`.
- NDI owns **no** verse, theme, channel or renderer. It subscribes to the
  existing signals and reads the existing window. Deleting/stopping it cannot
  change what is being presented.
- The presentation channel is mirrored, not duplicated: `hdmi` remains its own
  local output, and NDI always follows `presentation`.

### Frame source

Chosen: **A. capture the existing `QQuickWindow`** for the program channel.

| candidate | fidelity | cost | latency | cross-platform | verdict |
|---|---|---|---|---|---|
| A. `QQuickWindow.grabWindow()` | exact displayed pixels, GPU→CPU readback | one readback per changed frame | grab 6–10 ms at 1600×900 | Qt API on all three platforms | **chosen** |
| B. shared Qt rendering pipeline (`QQuickRenderControl`) | same pixels | needs a second scene instance and manual sync | low | good | deferred; a `FrameSource` can be added later without touching the sender |
| C. separate renderer for NDI | would diverge from the window | — | — | — | rejected: second renderer, forbidden by the brief |

`FrameSource` is a protocol (`grab() -> Frame | None`, `describe()`), so the
sender and the service do not know a window exists. `WindowFrameSource` is the
only implementation today; `NullFrameSource` exists for tests.

Costs accepted and documented: a grab is a GPU readback and runs on the GUI
thread; it only happens when something changed, and the measured cost is
6–10 ms at 1600×900 (9.2 ms at 1924×1054), which is inside the 100 ms target and
does not stall the UI perceptibly.

Hidden or minimized windows return nothing from `grabWindow()`, so starting NDI
opens the program window if it is closed. If the window disappears while
sending, the state becomes **Reconnecting** instead of claiming to send.

## 2. Sender lifecycle

`NdiSender` owns a `threading.Thread` and a backend:

1. `start(name)` → spawns the worker, waits up to 3 s for a ready event.
   `RuntimeNdiBackend.open()` calls `NDIlib.initialize()`, fills `SendCreate`
   (`ndi_name`, `clock_video=True`, `clock_audio=False`) and creates the sender.
   Any failure surfaces as `STATE_ERROR` with the runtime's message; the thread
   is joined and the UI thread never raises.
2. `push(frame)` → stores the frame in a **single slot**, replacing any pending
   frame and incrementing `frames_superseded`. No queue can grow.
3. The worker takes the slot, converts to a numpy view and calls
   `send_send_video_v2`; `submit_ms_last/max`, `frames_submitted`, `fps`,
   `last_submit_ns` and `last_revision` are recorded from the real call.
4. `stop()` → sets the stop flag, wakes the worker, joins for 3 s, destroys the
   sender and calls `NDIlib.destroy()`. Idempotent.

Stopping never touches the presentation: the verse, theme and channel modes are
untouched, so restarting publishes the *current* verse (verified by loopback
check 13 and `test_stop_keeps_the_presentation_and_restart_publishes_it`).

### Source naming

Default `VSL`, sanitised to one line, collapsed whitespace, 48 characters (the
NDI 48-character limit). `setSourceName()` on a live sender stops the old
sender, starts a new one with the new name, and republishes the current
presentation; the failure path restores nothing because presentation state was
never part of the sender. Invalid/blank names fall back to `VSL`.

## 3. Video format

| property | value | where |
|---|---|---|
| four-CC | `BGRA` (`1095911234`) | `RuntimeNdiBackend.open` |
| frame type | progressive | `frame_format_type` |
| frame rate | 30000/1001 | `FPS_NTSC` in `ndi/frame.py` |
| resolution | the program window's **device pixels** | `WindowFrameSource` |
| stride | `image.bytesPerLine()`, checked `== width*4` for Qt grabs | `image_to_frame` |
| timecode | `SEND_TIMECODE_SYNTHESIZE` | sender |
| audio | none (`clock_audio=False`) | sender |
| alpha | BGRA carries alpha; the program composition is opaque, so the alpha channel is always 255 | — |

Both the four-CC and the frame rate were confirmed on the wire by the loopback
receiver (`ndi_verify.json` → `frame format is BGRA`, `frame rate is
30000/1001`).

**Resolution is the window's device pixels, not its logical size.** On this
machine (DPR 1.25) the default 1280×720 program window publishes 1600×900, and a
window resized to the 1536×864 desktop publishes 1920×1080 device pixels at
DPR 1.25 → 1924×1054 (the WM clamps the window, and NDI follows the window). The
Outputs card always shows the live resolution actually being sent, and the frame
is byte-identical to the window because there is no rescaling step. A fixed
broadcast raster would require resampling (blurring text) or a second offscreen
render — both worse than publishing what is displayed, so this is documented
rather than papered over. Setting the window to a size whose device pixels equal
1920×1080 (for example 1536×864 at DPR 1.25) publishes exactly 1080p.

## 4. Threading, pacing and buffering

- The GUI thread only grabs and hands over a frame. Conversion and submission
  happen on the sender thread. No blocking call runs on the UI thread.
- Pacing is a **16 ms coalescing window**, not a frame clock: a tick returns
  immediately unless a signal marked the output dirty (presentation
  `verseChanged`/`statusChanged`, the 29 visual `ThemeModel` signals,
  `themes.activeChanged`, `outputs.changed`). A static slide therefore sends
  about one frame per second (the keepalive), which is why the reported fps on an
  unchanged slide is ~1.0 — that is the real traffic, not a rendering failure.
- One "settle" frame is pushed 320 ms after a change so asynchronously loaded
  assets (background image, font) are included.
- Superseded frames are dropped, never replayed: `frames_superseded` counts
  them and `frames_dropped` in the UI is that counter. A slow receiver cannot
  build a backlog of old verses.
- Latency is measured from the presentation signal to the return of
  `send_send_video_v2`, attributed to the revision that was actually submitted
  (superseded revisions would otherwise inflate it).

## 5. Output semantics

| operator action | NDI |
|---|---|
| LIVE with a verse | the same pixels as the program window |
| `Alt+B` / BLACK on presentation | a black frame (measured mean brightness 0.67/255) |
| `Alt+C` / CLEAR on presentation | the cleared presentation (also black today, because the program window's cleared state is black) |
| `Alt+L` / RESTORE | the retained verse again, matching the program window |
| theme edit / verse change | next frame reflects it |
| Stop sender | sender destroyed, presentation untouched |
| Start sender | current presentation published immediately |

NDI is not a desktop window: it has no open/close, screen assignment or
full-screen control in the Outputs sheet, because it is not a window. It is
mirrored from `presentation`, so clearing **hdmi** alone does not clear NDI — a
deliberate consequence of "no duplicate presentation state". An independent NDI
blackout is listed as remaining work.

## 6. Outputs UI

The existing Outputs sheet gained one card (same `Design` tokens, same
`StatusPill`/`AppButton`/`Field` components, no redesign):

- **Start sender / Stop sender** button — disabled only when the runtime or
  binding is missing.
- **Status pill** — Stopped, Starting…, Sending, Reconnecting, Error, from the
  real sender state.
- **Source name** field — applies on `editingFinished`, sanitised and echoed back.
- **Detail line** — `resolution · 30000/1001 · N frames · fps sent · submit ms ·
  present→NDI ms`; every number comes from the sender or the frame source.
- **Error line** and **availability note** appear only when relevant.

## 7. Dependencies and platform support

`ndi-python` (MIT, 6.3.2.6 here) is an **optional extra**, not a core
dependency:

```bash
./.venv/Scripts/python.exe -m pip install -e ".[ndi]"   # POSIX: .venv/bin/python
```

| platform | binding wheels | runtime prerequisite | status here |
|---|---|---|---|
| Windows 10/11 x64 | `win_amd64` | NDI Runtime / NDI Tools (`NDIlib.dll`) | **verified**, NDI 6 Runtime v6 |
| Linux x64/aarch64/armv7l | manylinux wheels | NDI SDK + Avahi (`libavahi-client`) | not tested |
| macOS 13+ arm64 | arm64 wheel | NDI SDK/runtime | not tested |

Licensing: the NDI SDK and runtime are NewTek/Vizrt products with their own
licence terms; the Python binding is MIT but requires the runtime to be
installed. NDI SDK redistribution is not assumed here — VSL loads the
system-installed runtime and does not bundle `NDIlib.dll`.

Availability handling (`probe_availability` + `quick_availability`):

- the app imports and runs normally without `ndi-python` or the runtime;
- the NDI card shows "ndi-python is not installed…" or the runtime's own error;
- the Start button is disabled, nothing crashes at start-up, presentation is
  unaffected.

## 8. Verification

### Automated tests

`tests/test_ndi.py` (15 tests, fake backend — a fake is not proof of
transmission):

| area | test |
|---|---|
| frame model | BGRA byte order, stride, `len(data) == stride*height`, empty image rejected |
| naming | blank → `VSL`, newlines collapsed, 48-character clamp |
| lifecycle | start, one frame, name/fps/format on the backend, stop joins and destroys |
| failure | sender creation error → `Error` state with the message, no exception |
| superseding | newest frame wins, exactly two submissions, `frames_superseded >= 4` |
| service | reaches Sending, publishes the presented revision, live counters |
| restart | stop keeps the verse, restart publishes the current revision |
| rename | live rename recreates the sender, old backend closed, presentation untouched |
| missing binding | reported, Start returns False, presentation still works |
| shutdown | `shutdown()` stops the sender and the backend |
| rendering | real `OutputWindow.qml` grab: live frame has content, BLACK and CLEAR are black, RESTORE matches the live frame again |
| no window | source reports no frame instead of guessing |

Run: `./.venv/Scripts/python.exe -m pytest -q` → **115 passed** (the 15 above
plus the untouched N-1…N-1.4 suites; no fidelity assertion was weakened).

### Real NDI loopback

`--ndi-verify DIR` drives the real UI and the real runtime, and uses an
independent finder and receiver in the same process:

```bash
./.venv/Scripts/python.exe -m vsl --ndi-verify bench_out/ndi_verify --data-dir bench_out/ndi_data
```

38 checks, all passing (`bench_out/ndi_verify/ndi_verify.json`), covering:

1. sender initialisation from the Outputs sheet (a real button click);
2. discovery by an `NDIlib` finder — source `DESKTOP-5E6KMPH (VSL)`;
3. receiver connection and first frame;
4. received frame is BGRA, 30000/1001, stride `width*4`;
5. received pixels equal the program window (mean absolute channel difference
   0.21/255);
6. verse update — frame changes and still matches the window (0.24);
7. theme update — frame changes (`modern`) and matches (0.59);
8. BLACK — mean brightness 0.67/255;
9. CLEAR — same black;
10. RESTORE — not black (55.05) and matches the window (0.59);
11. resized program window — NDI follows the clamped window size;
12. rapid verse changes — every change delivered, nothing queued
    (12 frames over 6 changes, 0 superseded);
13. Stop — sender stops, no further frames arrive;
14. Start again — publishes the current verse (matches the window);
15. shutdown — sender and receiver released.

Plus a 1080p wire check built from a rendered 1920×1080 image through the same
sender/receiver, because this desktop cannot host a 1920×1080 window: 1920×1080
received, stride 7680, pixel values intact.

Received frames are saved as PNGs: `received_first_frame.png`,
`received_verse.png`, `received_theme.png`, `received_black.png`,
`received_restored.png`, `received_resized.png`, `received_1080p_probe.png`.

**Not performed:** verification through Studio Monitor or any third-party
receiver, and any receiver-side display measurement. Everything above is local
API loopback (in-process receiver, real runtime, real loopback traffic).

## 9. Measured results

Program window 1280×720 logical → 1600×900 published, DPR 1.25, Windows 11,
D3D11 renderer, NDI 6 Runtime.

| metric | value |
|---|---|
| present → NDI submission (5 samples, settled) | 43.2, 28.2, 24.4, 28.6, 13.5 ms → **median 28.2 ms, max 43.2 ms** |
| service-reported present → submission (same run) | 24.5 ms |
| grab (`grabWindow`, 1600×900) | 6.8–9.2 ms |
| conversion to numpy view | ~1.5 ms (1080p: 1.7 ms) |
| `send_send_video_v2` | 20.6 ms (1600×900), 5.5 ms (1920×1080 synthetic) |
| capture → submission | 21.8 ms |
| traffic on a static slide | ~1 frame/s (keepalive), 0 superseded |
| rapid changes (6 changes / 2.1 s) | 46 frames submitted overall, 0 dropped, all changes delivered |
| process memory after the run | RSS 381 MB, private 620 MB, peak RSS 392 MB |
| receiver disconnected | no errors, frames still submitted, counters unchanged, UI unaffected |

The 100 ms target is met with margin (median 28 ms). These are **software**
submission timings. They are not click-to-photon: no capture of the receiver's
display was made, so no end-to-end display latency is claimed.

## 10. Known limitations

1. **Resolution follows the window's device pixels.** A non-integer DPR means
   the published raster is not a standard broadcast size (1600×900 here).
   Publishing a fixed raster needs either a resample (text softening) or an
   offscreen render source — both deliberately out of scope for N-1.5.
2. **Independent NDI blackout/clear is not implemented.** NDI mirrors the
   program output; per-output modes for a non-window output would require a
   second delivery state, which the brief forbids.
3. **Grab on the GUI thread.** Cost is 6–10 ms per changed frame. A
   `QQuickRenderControl` source is the way to move it off the GUI thread later;
   the `FrameSource` seam exists for that.
4. **Static-slide fps is ~1.0** by design (keepalive, no continuous re-render).
   Receivers that expect a constant 30 fps will see a sparse stream.
5. **No alpha compositing guarantee.** BGRA carries alpha, but the composition
   is opaque; downstream keying is untested.
6. **No audio** (VSL is video-only), **no NDI 6 metadata/PTZ features**, and no
   HX/compressed transmission modes.
7. **Linux and macOS untested.** No hardware or runtime was available.
8. **No third-party receiver verification** (Studio Monitor absent here).
9. `ndi-python` was installed here with `--no-deps` plus a numpy copied from the
   sibling `verse/.venv` because the PyPI download stalled; the declared path is
   `pip install -e ".[ndi]"`, which resolves both normally.

## 11. Installation prerequisites

1. Install the **NDI Runtime** (or NDI Tools) for the platform — on Windows this
   installs `NDIlib.dll` under `C:\Program Files\NDI\NDI 6 Runtime\v6`, which the
   binding loads.
2. Install the optional extra: `pip install -e ".[ndi]"` (brings `ndi-python`
   and `numpy`).
3. Start the app, open **Outputs**, press **Start sender**. The default source
   name is `VSL`; it appears to receivers as `<hostname> (VSL)`.
4. If the card reports a missing binding or runtime, presentation keeps working;
   install the runtime and restart the app.

Linux additionally needs Avahi (`libavahi-client3`/`libavahi-common3`) for mDNS
discovery, per the binding's documented requirement.

## 12. Files

New:

- `src/vsl/ndi/__init__.py` — public surface
- `src/vsl/ndi/frame.py` — `Frame`, `image_to_frame`, `FPS_NTSC`
- `src/vsl/ndi/source.py` — `FrameSource`, `NullFrameSource`, `WindowFrameSource`
- `src/vsl/ndi/sender.py` — naming, availability, `NdiBackend`, `RuntimeNdiBackend`, `NdiSender`, `SenderStats`
- `src/vsl/ndi/service.py` — `NdiOutput` (QML-facing)
- `src/vsl/bench/ndi_verify.py` — real loopback verification
- `tests/test_ndi.py` — 15 tests
- `docs/N1_5_NDI_IMPLEMENTATION.md` — this document

Changed:

- `src/vsl/application/app.py` — construct `NdiOutput`, expose `App.ndi`, stop on quit
- `qml/panels/OutputsOverlay.qml` — NDI card in the existing sheet
- `pyproject.toml` — `[project.optional-dependencies] ndi`
- `src/vsl/main.py` — `--ndi-verify DIR`
- `docs/ARCHITECTURE.md`, `README.md` — NDI in the architecture and run docs
