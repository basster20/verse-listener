# N-1.12.7 — Scripture Alerts

This report describes the current VSL Alerts feature: composer, ticker,
presentation semantics, persistence and tests.

## 1. Behaviour

An alert is a message layered over the current presentation. It does not replace
the underlying verse, theme or output mode.

- Closing the composer leaves an active alert on air.
- Clear returns the output to empty; Black sends a black frame.
- An alert can wake a cleared or blacked output.
- The ticker pauses and resumes without losing its position.
- Stop removes the alert and restores the underlying presentation.

## 2. Composer

Controls:

| Control | Effect |
|---|---|
| message | ticker text |
| text colour | ticker text |
| background colour | alert band |
| scroll toggle | scrolling or static |
| Scroll count | number of marquee passes |
| Start/Restart | begin from the first pass |
| Pause/Resume | freeze or continue |
| Stop | remove the alert |
| Clear | clear the output |

The live preview uses the same `AlertTicker` as the output, so size, colours and
scroll count match.

## 3. Presentation semantics

`PresentationService` holds the current verse, theme and output mode. Alerts are
a separate overlay state on the shared broadcast canvas. The operator preview,
Direct, HDMI and NDI read the same overlay.

An alert does not create a second renderer, a second presentation state or a
per-output copy. On stop, the underlying verse is still current and is displayed
again.

## 4. Persistence

Alert style (colours, scroll, count) is stored in the appearance/alert document
with the other presentation preferences. The message itself is session state;
VSL does not restore an old alert on startup. A malformed saved style falls back
to defaults with a report.

## 5. Tests

Coverage includes:

- composer open/close;
- start, pause, resume, stop and clear;
- background and text colours;
- Scroll count and static mode;
- active alert surviving composer close;
- alert on Black and Clear;
- underlying verse surviving Stop;
- shared canvas across output modes;
- persistence round-trip and malformed-style fallback.

The UI walkthrough exercises the composer and ticker on the real display. A live
NDI receiver is not attached in every run; frame dimensions are read from the
sender.

## 6. Limits

- The message is not saved across restarts.
- The alert is one active message, not a queue or scheduler.
- A very long message scrolls; it is not auto-shrunk to fit.
- Alert text uses the UI font, not the Scripture theme font.
