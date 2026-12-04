# N-1.11.0H — Presentation and workspace completion

This document records the current VSL presentation appearance, workspace modes,
persistence and the defects resolved during completion. It describes the
shipping implementation, not a design study.

## 1. Outcome

VSL keeps its orange-on-charcoal identity as **VSL Original — Enhanced**, the
default for new installations. The interface uses a controlled five-level depth
system:

1. application background;
2. workspace panel;
3. nested/raised surface;
4. secondary button and input surfaces;
5. hover, pressed and focus states.

Optional palettes use the same semantic roles and button rules:

- Modern Slate;
- Neutral Zinc;
- Deep Ocean;
- Warm Sand.

Colour theme and workspace mode are independent. Both are selected under
**Settings → Appearance**, apply immediately and persist in the appearance
document. Scripture themes in `themes.json` are not modified by an appearance
change.

Settings has six pages: Appearance, Scripture, Audio, Language, Help and Send
feedback. The default page is Scripture; Help is page 4. Account and Usage pages
are not part of VSL.

## 2. Appearance architecture

`src/vsl/application/design.py` exposes live Qt properties. Every colour property
notifies `paletteChanged`, so QML consumers update without rebuilding the
workspace or restarting.

Semantic roles include:

| Role | Purpose |
|---|---|
| `bgApp` | application background |
| `bgPanel` | workspace panel |
| `surface1..3` | nested, input and hover surfaces |
| `textPrimary`, `textSecondary` | readable text |
| `brand` and accent roles | live/active states |
| `confidence` | detection and confidence readout |
| `meterIdle`, `meterMuted`, `meterExcellent`, `meterMid`, `meterPoor` | transcript level meter |

The QML components use these roles rather than fixed colours. A palette change
updates the operator window, dialogs, slides and output canvas from the same
source.

## 3. Typography and controls

Inter Variable is the UI face, registered at startup with Figtree as the
Scripture fallback. The interface scale is 12–15 px with compact tracking;
Scripture type is owned by the theme and is not overridden by UI typography.

Shared controls:

- `AppButton` has primary, soft, ghost and danger variants, all flat.
- `IconButton` is the square toolbar control.
- `Field` supports normal text entry and opt-in `submitOnEnter`.
- `Select` uses the flat dropdown surface and keyboard navigation.
- `PanelFrame` supplies the shared workspace panel header and body.
- `VslScrollBar` is the one scrollbar style for the operator interface.
- `Modal`, `SettingsRow`, `ValueSlider`, `ColorField` and `PillButton` provide
  the remaining shared surfaces.

The icon set in `qml/components/IconAssets.js` holds VSL's solid and stroked
glyphs. Stroke weight is preserved per glyph rather than applied as a single
global width.

## 4. Workspace modes

The Scriptures workspace uses one resizable tree with shared split ratios. Three
display modes adjust allocation without creating a second workspace:

| Mode | Behaviour |
|---|---|
| Standard | complete arrangement at the default proportions |
| Focus | more room for the transcript and presentation; secondary panels yield space |
| Compact | reduced margins and headers for smaller windows |

Every boundary remains draggable. The browser/preview split is relative to the
left area, so the browser's right edge stays aligned with the live column at every
width. Below 1180 px, Focus uses Standard proportions because the minimum panel
sizes cannot absorb further compression without clipping controls.

The workspace layout persists in `workspace-layout.json` with an atomic write.
Older schema documents are reset once with a message instead of being
reinterpreted field by field. The queue and Bible row share one boundary so they
cannot drift apart.

## 5. Presentation surfaces

`PresentationService` remains the one authoritative presentation state. The
operator preview, Direct output, HDMI output and NDI sender all read the same
verse, theme and BLACK/CLEAR/RESTORE state.

- Scripture is drawn as live text, not an image per verse.
- The shared renderer draws background, verse, reference and effect layers.
- `BroadcastCanvas` renders the configured output resolution independently of the
  operator window.
- Output switching closes the previous output before opening the next; verse,
  theme and BLACK/CLEAR survive the switch.
- NDI uses the same canvas frame source, so transmitted content matches the
  configured output.
- No second renderer, presentation state or output-specific copy exists.

## 6. Slides and Alerts

Slides use the existing deck model and shared presentation canvas. Deck names are
editable in the header and persist with the deck.

Alerts use the VSL Alerts composer:

- message text and background/text colours;
- scrolling or static presentation;
- Scroll count for the number of marquee passes;
- pause/resume, stop and clear;
- live preview using the same `AlertTicker` as the output.

Closing the composer leaves an active alert on air; it is not a stop button.
Alerts can wake a cleared or blacked output without replacing the underlying
verse. CLEAR and BLACK both transmit black frames; CLEAR additionally means
“clear output to empty” in the operator model.

## 7. Bible workspace

The Bible workspace keeps the 66-book canon and the shared translation selector.
Book, chapter and verse navigation is exact: a missing verse or chapter is
reported, never replaced with a neighbour. The browser uses the same canonical
ids and display mapping as retrieval, so manual selection and a retrieved result
present identically.

`EMPTY_VERSE` is the absence of content, not a placeholder verse. There is no
filler Scripture and no second default presentation.

## 8. Persistence and shutdown

Settings documents are atomic, validated and schema-versioned. A malformed or
older document is reported and reset to defaults rather than partially applied.
User themes and appearance choices survive restart.

The shutdown coordinator refuses new work, cancels model loads, closes outputs
and reaps the ASR server through its Job Object. Orderly close flushes pending
document writes. A hard kill inside a coalescing window can lose the latest draft,
which is reported rather than hidden.

## 9. Verification

The completion work was checked with:

- offscreen QML startup and component loading;
- interactive audits of the real operator window;
- layout/resize tests at default, compact and narrow widths;
- theme and appearance tests, including palette switching and persistence;
- output-mode, NDI and presentation lifecycle tests;
- process-lifecycle and shutdown tests;
- retrieval and Bible navigation tests.

Known environmental limits:

- fidelity checks that assume the 1919×1079 reference window cannot pass on a
  smaller display; the measured mismatch is reported, not suppressed;
- offscreen tests cannot reproduce every real-display clamp;
- a live NDI receiver was not attached for every run; frame dimensions were read
  from the sender's synchronous grab;
- QML marquee timing uses wall-clock deltas, so a manual system clock change can
  move the ticker once.

## 10. Files

| Area | Files |
|---|---|
| appearance | `application/design.py`, `application/palettes.py`, `application/appearance.py` |
| layout | `application/layout.py`, `qml/workspaces/ScripturesWorkspace.qml` |
| shared controls | `qml/components/AppButton.qml`, `Field.qml`, `PanelFrame.qml`, `Select.qml`, `VslScrollBar.qml` |
| presentation | `presentation/state.py`, `outputs/`, `qml/slide/`, `qml/outputs/BroadcastCanvas.qml` |
| Alerts | `qml/panels/AlertsOverlay.qml`, `qml/slide/AlertTicker.qml` |
| settings | `qml/panels/SettingsOverlay.qml`, `application/ui_state.py` |

No renderer, NDI, Bible architecture or presentation-state duplication was
introduced for the appearance work.
