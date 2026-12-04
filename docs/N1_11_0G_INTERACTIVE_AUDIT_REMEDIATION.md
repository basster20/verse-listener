# N-1.11.0G — Interactive audit remediation

This report records the interaction, layout and icon corrections in the current
VSL operator interface.

## 1. Scope

The audit covered:

- startup and loading;
- navigation and workspace switching;
- Bible browsing;
- translation selection;
- theme selection and editing;
- Settings;
- Alerts;
- Slides;
- Outputs and NDI;
- resizing, compact mode and narrow widths;
- shutdown.

The purpose was to find controls that were unreachable, clipped, visually
ambiguous or wired to the wrong action. It was not a redesign.

## 2. Icon system

`qml/components/IconAssets.js` holds the VSL icon set. Feature, navigation and
toolbar glyphs use solid fills; a small number of custom glyphs are stroked.

- Each glyph keeps its own viewBox and fill rule.
- `Icon.qml` selects by name and applies the requested colour.
- Stroke weight is a property of the glyph, not one global width.
- Missing names fall back to a visible placeholder rather than an empty item;
  the QML audit checks that no visible control resolves to the placeholder.

The icon inventory is covered by the QML/UI tests and the visual audit. No
external artwork directory is required at runtime.

## 3. Layout corrections

| Area | Correction |
|---|---|
| Toolbar | icon and label spacing normalised; group separators aligned |
| Settings | six pages fit the available height; Help is reachable |
| Bible | book/chapter/verse stages have a clear back path |
| Alerts | composer controls remain visible at compact height |
| Slides | deck header controls do not overlap the title |
| Outputs | mode, resolution and display controls remain reachable |
| Navbar | active state and focus ring are distinct |
| Panels | splitters keep minimum sizes; text does not clip |

The interface remains usable at 1024 px width. Below 1180 px, Focus mode uses
Standard proportions to avoid clipping.

## 4. Interaction corrections

- Enter in the Scriptures search submits; Enter in a normal text field keeps its
  editing meaning.
- Selecting a Bible verse previews it; the present action sends it live.
- Changing translation keeps the selected book/chapter where the target corpus
  has it, otherwise reports the unavailable position.
- Switching output mode closes the old output before the new one opens.
- Closing the Alerts composer leaves an active alert on air.
- Escape closes the top overlay and does not also leave fullscreen.
- Focus returns to the invoking control when an overlay closes.

## 5. Verification

The UI audit drives the real operator window and records:

- every navigation target;
- every Settings page;
- every toolbar action;
- Bible stage transitions;
- theme selection and editing;
- Alerts composer controls;
- output mode selection;
- keyboard focus order and shortcuts;
- QML load warnings and missing components.

Offscreen tests verify layout and component loading. The interactive audit is the
real-display check; a smaller display can fail fixed-height fidelity assertions,
and that mismatch is reported rather than suppressed.

## 6. Remaining limits

- A live NDI receiver is not attached in every audit run; frame dimensions are
  read from the sender's synchronous grab.
- Screen hot-plug and OS display-mode changes are not automated.
- Offscreen rendering cannot reproduce every real-display clamp.
- The audit does not replace a human operator acceptance session.
