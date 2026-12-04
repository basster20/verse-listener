# Architecture

## Application shape

```
main.py
  create_application()          QGuiApplication, Qt Quick backend, font registration
  AppController                 one object exposed to every QML root as `App`
    .themes    ThemeStore       list model + one live ThemeModel
    .presentation PresentationService   the authoritative verse + 2 OutputChannels
    .output    OutputManager           ONE active mode (NDI / Direct / HDMI), resolution, display
    .outputs   OutputWindowController   legacy per-window views (benches, audits)
    .ndi       NdiOutput                broadcast-canvas frames -> NDI sender thread
    .broadcastRenderer BroadcastRenderer independent QQuickView hosting the canvas
    .metrics   LatencyRecorder
    .fonts     FontCatalog
    .design    Design (tokens)  exposed as `Design`
    .ui        UiState          feature, overlay, zoom, aspect, inspector
  create_operator_view()        QQuickView -> qml/Main.qml
  output views                  QQuickView -> qml/outputs/OutputWindow.qml
```

One process, one GUI thread, one shared state model. At most one output mode is
active: the operator window plus either one Direct/HDMI program window or no
program window at all (NDI, which still owns its off-screen render surface).

## Why Qt Quick rather than a web view

VSL uses Qt Quick rather than a WebView/Tauri/Electron shell, a browser canvas
bridge or PNG-per-verse rendering. Qt Quick gives a retained-mode scene graph with real
text layout and a GPU renderer (D3D11 on this machine), and the same QML
component can be instantiated in the operator preview, the theme thumbnails and
both output windows. There is no second renderer to keep in sync.

## The single renderer

`qml/slide/Slide.qml` is the only Scripture composition. It is instantiated by:

- `panels/PreviewStage.qml` (operator preview, inside a selection frame),
- `components/ThemeCard.qml` (library thumbnails),
- `outputs/BroadcastCanvas.qml` (the program canvas used by the independent NDI
  render target and by the VSL Direct / HDMI `OutputWindow.qml`, at the
  configured output resolution).

`Slide` composes four independent layers:

| layer | component | bound to |
|---|---|---|
| background | `BackgroundLayer.qml` | `theme.backgroundType/Color/Color2/Angle/ImageSource`, overlay colour + opacity |
| verse text | `FitText.qml` | `theme.fontFamily/Size/Weight/Color/Alignment/LineSpacing/LetterSpacing/Case` |
| reference | `FitText.qml` | `theme.refFamily/Size/Weight/Color/Position/Gap` |
| effects | offset shadow text in `FitText.qml` | `theme.shadow*` |

Each layer has its own properties; changing the text colour does not touch the
background, and a live text change re-lays out only the text. The shadow is a
second offset `Text` item, not a bitmap and not a blur.

### Resolution independence

Typography is stored in 1920×1080 reference pixels. `Slide` computes
`unit = height / 1080` and scales font size, reference size, letter spacing and
reference gap. Content width and text-area height are fractions of the item, so
the box stays proportional at any size or aspect ratio:

```
areaWidth  = width  * theme.contentWidth      (0.86)
areaHeight = height * theme.textAreaHeight    (0.80)
areaX      = (width - areaWidth) / 2
```

At 1920×1080 with the Selah theme that is X 134, Y 108, W 1651, H 864 — the
numbers the inspector displays.

`FitText` lays the text out for real (shaping, wrapping, line height), compares
`contentHeight` with the height budget and reduces the pixel size by the
measured ratio (`× 0.985` so a smaller size that needs fewer lines cannot
overshoot the other way). The size resets when text, base size, width, budget,
line height or letter spacing changes, so a long passage shrinks and the next
short verse returns to the theme size. It never clips: tests render 3 passages ×
6 sizes/aspect ratios and assert the text box, glyph extents and baseline stay
inside the item.

### Fonts

`themes/fonts.py` resolves a requested family against the platform font
database and falls back deterministically when it is absent
(`resolve_family`). The Figtree variable font ships in `assets/fonts` and is
registered at startup for the UI and for themes that request it. The reference's
Inter is a WOFF2 file that Qt on Windows cannot load, so Scripture uses real
system families (Segoe UI, Georgia, etc.) in the demonstration themes.

## Themes

`themes/model.py` defines `Theme` (dataclass, nested JSON, `schema_version: 1`)
and `ThemeModel`, a flat `QObject` with one property per theme field and int
enums for QML. `ThemeStore` is a `QAbstractListModel` of themes plus **one live
`ThemeModel`**: selecting a theme loads it into that model in place, so every
binding in every window follows without re-instantiating anything.

- validation clamps every field and reports issues rather than raising;
- loading an older or partial document repairs it (missing keys get defaults,
  unknown keys are dropped, out-of-range values clamp);
- built-ins are `built_in=True`: saving copies them into user themes, deleting
  them is refused;
- `ThemeRepository` writes atomically (temp file + replace) to `data/themes/`;
- import/export round-trip through the same document format.

## Presentation and outputs

`PresentationService` owns the verse (`text`, `reference`, `index`,
`revision`) and two `OutputChannel`s. A channel holds **only** a delivery mode:

- `live` — draw the shared presentation;
- `black` — blackout, presentation retained;
- `cleared` — no delivery, presentation retained.

The verse is never copied into a channel, so clearing or blacking one output
cannot change the other, a newly opened output shows the current verse
immediately, and `restore` re-shows the current verse rather than a stored
frame. `goLive` restores delivery; `present` changes what is being delivered.

Output windows are Python-owned `QQuickView`s so the controller can enumerate
screens, assign screens, toggle full screen and resize them per channel.
Closing a window (window manager or panel button) is reported back through a
deferred callback so QML state is never re-entered from inside the close event.

### Exclusive output modes (N-1.6)

`outputs/manager.py` (`OutputManager`) owns the lifecycle; `outputs/config.py`
(`OutputConfiguration`) owns what the operator chose. `activate(mode)` stops the
current backend before starting the next, so there is never a second window, a
stale sender or a duplicated pipeline. Modes are `none`, `ndi`, `direct`,
`hdmi`; a failed start returns to `none` with a visible message. The program
channel (live/black/cleared) and the verse live in `PresentationService`, so a
mode switch changes only the destination.

The program is rendered into one `BroadcastCanvas` at
`configured pixels / devicePixelRatio` logical pixels. Since N-1.7 the canvas is
hosted by `outputs/renderer.py` (`BroadcastRenderer`) in its own always-exposed
`QQuickView`, not by the operator window; `outputs/canvas.py` grabs it
asynchronously for NDI. Direct and HDMI open one `QQuickView` on the selected
display that letterboxes that canvas. Resolution, target display and fullscreen
are persisted in `<data-dir>/outputs.json`; nothing starts on launch unless the
stored `startOnLaunch` preference is set.

### NDI broadcast output

`ndi/service.py` (`NdiOutput`) is a subscriber, not a fourth renderer. It grabs
the **broadcast canvas** (`outputs/canvas.py`), not a window, so the frame size is
the configured output resolution and NDI opens no visible window. The canvas is
hosted by the independent `BroadcastRenderer` window, so minimising or hiding the
operator window does not stop it. `ndi/sender.py`
converts the image to BGRA and submits it on a worker thread with a single
latest-frame slot, so a slow receiver can never queue stale verses. Pacing comes
from the existing signals (presentation revision, theme properties, output modes,
resolution changes) plus a one-second keepalive; there is no continuous redraw of
a static slide. The sender owns no verse, theme or channel, so stopping it cannot
change what is presented, and BLACK/CLEAR/RESTORE reach NDI because the canvas
renders the program channel's mode. `ndi-python` is an optional extra; without it the app
runs normally and the NDI controls stay disabled. Details, measurements and the
canvas grab pitfalls: `docs/N1_6_OUTPUT_MODES.md`; independent rendering and
freshness diagnostics: `docs/N1_7_INDEPENDENT_BROADCAST.md`; the original NDI work
is `docs/N1_5_NDI_IMPLEMENTATION.md`.

## Measurement

`services/latency.py` keeps one monotonic (`perf_counter_ns`) timeline:

1. `action_ns` — the operator action (button handler or benchmark call);
2. `dispatch_ns` — after Python state changed and Qt emitted its notifications;
3. `swap_ns` — `QQuickWindow.frameSwapped`, i.e. the frame reached the end of
   Qt's rendering pipeline and was handed to the platform.

`total = swap − action` is what the report prints. It is **not** click-to-photon:
physical scanout is not measured. `frameSwapped` is emitted on the render thread
and delivered to the recorder on the GUI thread, so a sample includes event-loop
delivery. A `DirectConnection` was tried first and deadlocked — the render thread
blocked on the GIL while the GUI thread held it inside `grabWindow()`.

`services/memory.py` reads `GetProcessMemoryInfo` (`K32GetProcessMemoryInfo`,
with the psapi fallback) on Windows, `/proc/self/status` on Linux and
`ru_maxrss` on macOS, plus `tracemalloc` for the Python heap. GPU/driver
allocations are not exposed by any of these and are reported as unavailable.

`bench/` drives the same public API the UI uses (`present`, theme property
setters, `openOutput`, `resizeWindow`), so the measurements follow the real
path rather than a synthetic one.

## Platform abstraction

| concern | interface | Windows | Linux | macOS |
|---|---|---|---|---|
| screens | `displays/screens.py` | `QScreen` | `QScreen` | `QScreen` |
| full screen / resize | `outputs/windows.py` | `QQuickView` | `QQuickView` | `QQuickView` |
| memory | `services/memory.py` | `GetProcessMemoryInfo` | `/proc/self/status` | `ru_maxrss` |
| fonts | `themes/fonts.py` | `QFontDatabase` | `QFontDatabase` | `QFontDatabase` |
| renderer | Qt RHI | D3D11 | Vulkan/OpenGL | Metal |
| NDI | `ndi/sender.py` | `NDIlib` (optional extra) | `NDIlib` + Avahi | `NDIlib` |

No platform-specific code exists outside those modules, and none of it is
imported on another platform.
