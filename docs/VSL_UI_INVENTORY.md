# VSL interface inventory

This is the current inventory of VSL operator surfaces and settings. It describes
the shipping Qt Quick interface, not a design mock-up.

## 1. Visual system

The default appearance is **VSL Original — Enhanced**:

| Token | Value | Use |
|---|---|---|
| `bgApp` | `#111010` | application background |
| `bgPanel` | `#161414` | panels, navbar, settings navigation |
| `surface1` | `#1e1c1c` | rows, inputs, settings content |
| `surface2` | `#252323` | hover, dividers, troughs |
| `surface3` | `#312f2d` | pressed, active segment |
| `borderSubtle` | `#413e3c` | faint outlines |
| `accent` | `#ff5700` | active workspace, primary action |
| `live` | `#ff383c` | LIVE pill |
| `success` | `#00e05f` | start transcribing, confirmed detections |

Inter Variable is the UI face; Figtree is the Scripture fallback. The toolbar is
64 px, page padding 16 px, workspace gutters 4 px and panel radius 10 px.

Four optional palettes use the same semantic roles: Modern Slate, Neutral Zinc,
Deep Ocean and Warm Sand.

## 2. Screens

| Screen | Implementation | Controls |
|---|---|---|
| Startup overlay | `qml/StartupOverlay.qml` | randomised wallpaper, contrast-safe welcome composition, indeterminate loading status, retry/exit on failure |
| Operator shell | `qml/Main.qml` | workspace host, toast, overlays |
| Navbar | `qml/shell/Navbar.qml` | Scriptures, Slides, Themes, LIVE/BLACK/CLEAR, Outputs, Alerts, Help, Settings |
| Scriptures | `qml/workspaces/ScripturesWorkspace.qml` | transcript, detections, live display, Bible, preview, output, queue |
| Slides | `qml/workspaces/SlidesWorkspace.qml` | deck list, slide preview, present |
| Themes | `qml/workspaces/DesignerWorkspace.qml` | library, stage, inspector, new/import/export |
| Alerts | `qml/panels/AlertsOverlay.qml` | message, colours, scroll, pause/stop/clear |
| Outputs | `qml/panels/OutputsOverlay.qml` | mode, resolution, display, NDI state |
| Settings | `qml/panels/SettingsOverlay.qml` | six pages |
| Help | inside Settings | shortcuts, About VSL |

## 3. Scriptures panels

| Panel | Controls | Behaviour |
|---|---|---|
| Transcript | device, Listen/Stop, level meter, VAD state, partial/final text | streamed local ASR |
| Recent detections | clear all, rows, present | retrieved rows with path/confidence |
| Live display | current and past rows | click re-presents |
| Bible browser | translation badge, book/chapter/verse, search, prev/next | exact navigation and retrieval |
| Preview | 16:9 shared slide | preview of selected verse |
| Main Output | 16:9 shared slide | what is on air |
| Queue | clear all, rows | session queue; click presents |

The empty search state is the six demonstration passages filtered by substring.
Submitting a query shows ranked retrieval results. Selecting a row previews;
Enter sends it live.

## 4. Settings

| Page | Controls |
|---|---|
| Appearance | palette, workspace mode, density |
| Scripture | display mode Auto/Manual, translation, grid, HUD, latency, displays, renderer |
| Audio | device, refresh, live meter, one-second test, input volume, noise suppression |
| Language | installed translations, import from file, licence/verse-count table |
| Help | shortcut keycaps, About VSL |
| Send feedback | subject/body, diagnostics toggle, Open GitHub issue |

Settings is a centred sheet with a left navigation column. Help is page 4. There
is no Account, Usage, Studio or Referrals page.

The feedback composer opens the user's browser with a pre-filled issue; VSL does
not submit on the user's behalf. An unconfigured build reports that feedback is
unavailable.

## 5. Theme designer

The designer has three columns:

1. theme library;
2. live stage;
3. inspector.

The inspector edits background (solid, gradient, image, overlay), verse
(family, size, weight, colour, alignment, line/letter spacing, case, position,
shadow) and reference (family, size, weight, colour, position). Changes propagate
live to preview and outputs. A built-in theme is copied before saving.

## 6. Alerts

Controls: message, text size, background/text colour, scrolling toggle, Scroll
count, Start/Restart, Pause/Resume, Stop, Clear. The on-air preview uses the same
`AlertTicker` as the output. Closing the sheet leaves the alert running.

## 7. Outputs

One mode at a time: Disabled, NDI, VSL Direct or HDMI. Resolution presets
720p–4K or a validated custom size; target display. Switching closes the old
output before opening the new one. NDI shows state, resolution, frame rate,
frames sent and errors. Nothing starts automatically at launch.

## 8. Persistence and accessibility

Settings, appearance, layout, output config, themes and Alerts persist under the
application data directory. Documents are atomic and schema-versioned. Keyboard
focus is visible on every control; overlays return focus to their invoker. Text
fields keep Enter for editing; the search field opts into Enter-to-submit.

## 9. Verification

The UI audit drives the real operator window and checks navigation, every
Settings page, Bible stages, theme editing, Alerts, outputs, keyboard focus and
QML load warnings. Offscreen tests cover component loading and layout. A
smaller display can fail fixed-height fidelity checks; that is reported as an
environment limit.

## 10. Known limits

- No Account, usage reporting or cloud sync.
- Restricted translations are not bundled.
- Slides is a deck preview/presentation surface; it is not a full authoring
  suite.
- The feedback destination must be configured.
- A live NDI receiver is not attached in every audit.
