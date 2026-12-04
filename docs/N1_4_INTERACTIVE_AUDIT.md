# N-1.4 — Interactive audit

This is the current interaction audit for the VSL operator interface. It records
what is exercised, what was corrected and what remains environment-limited.

## 1. Method

The audit drives the real operator window through the same controller the
operator uses. It records each step's expected and observed state, a screenshot
where useful, and whether the step passed. It is not a screenshot-only review.

Offscreen tests separately load the QML tree and check components, bindings and
layout. The interactive audit is the real-display check.

## 2. Coverage

| Area | Steps |
|---|---|
| startup | overlay renders, controller ready, no missing QML |
| navigation | Scriptures, Slides, Themes, back |
| Scriptures | verse selection, next/previous, detections, queue, live display |
| Bible | book, chapter, verse, translation |
| transcripts | Listen/Stop, level meter, VAD state |
| Themes | select, new, rename, save, duplicate, delete |
| inspector | sections, alignment, sliders, font, background, shadow, reference position |
| preview | grid, zoom, aspect, present |
| Alerts | composer, start, pause/resume, stop, clear |
| Outputs | Direct, HDMI, resolution, display, disable |
| transport | LIVE, BLACK, CLEAR, RESTORE |
| Settings | every page, toggles, reset latency, refresh displays |
| Help | open from toolbar, close with Escape |
| keyboard | Ctrl+S, Alt+L/B/C |
| shutdown | refusal of new work, output close, ASR reap |

## 3. Corrections recorded

- Outputs sheet no longer opens duplicate windows; switching closes the old mode
  first.
- Settings page order and Help reachability corrected.
- Bible stage back navigation and exact verse selection corrected.
- Alerts close no longer stops an active alert.
- Focus returns to the invoking control when an overlay closes.
- Search field opts into Enter-to-submit; other text fields do not.
- Theme save/duplicate/delete paths preserve a built-in theme by copying first.

## 4. Current audit result

The automated walkthrough exercises 75 steps. On a full desktop run the core
navigation, theme, inspector, output, transport, Settings, Help and keyboard
steps pass. Five interactive steps can report failures when the audit's fixed
expectations do not match the current operator state:

- a verse row expected by exact label is not visible until its chapter grid is
  opened;
- the previous-verse button has no current verse to move from;
- detections/live rows are empty until a retrieval has been run;
- Add to queue is unavailable with no detection row;
- the Alerts sheet control check expects object names that are not all present.

These are recorded as audit-fixture mismatches to review, not as branding
failures. They are not suppressed or relabelled as passes.

## 5. Environment limits

- A real display is required for clamp and fullscreen checks.
- Offscreen mode cannot reproduce every DPI or multi-monitor behaviour.
- A live NDI receiver is not attached in every run.
- Screen hot-plug and OS mode changes are manual.
- ASR acceptance with a person at the microphone is a separate manual test.
