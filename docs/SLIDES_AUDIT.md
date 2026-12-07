# Slides workspace audit

Date: 2026-12-06.

## Problems found and fixed

| # | Problem | Fix |
|---|---|---|
| 1 | Text typed for one slide could be saved onto another: the editor saved "the selected slide" after the selection had already moved (clicking another slide, Next, a voice "next slide"). Moving through the deck could also copy one slide's text over another. | Each editor records the slide id and the text when the operator types, and saves exactly that, about 0.3 s after typing stops and on any selection change. Loading a slide into the editor is never treated as typing. |
| 2 | Present stayed greyed out after typing until the field lost focus, and the preview showed the saved text, not what was being typed. | Present and the preview follow the editor as you type. |
| 3 | Next / Previous moved from the slide being edited, not the one on screen; with no slide selected, Next skipped slide 1. | Next / Previous move from the live slide (or the selected one before presenting); with nothing selected, Next starts at slide 1. |
| 4 | Next stopped silently at an empty slide. | Empty slides are skipped; at the end LVX says "This is the last slide" / "This is the first slide". |
| 5 | Every new slide was called "New slide". | A slide without a name is listed by its first line of text ("Welcome to church"); an empty one shows "Empty slide". |
| 6 | Nothing showed which slide was on screen, or that the live slide had been edited. | A red LIVE badge marks the slide on screen. Editing it turns Present into **Update live**, with a one-line hint; once sent the button reads **Live**. |
| 7 | One click deleted a whole deck. | Delete asks for a second click ("Confirm delete") within 4 s. It is disabled when only one deck is left. |
| 8 | No keyboard or presenter-remote control. | Page Down / → for next, Page Up / ← for previous, in the Slides workspace while no text field is being edited (remotes send Page Down / Page Up). |
| 9 | The slide list was fixed at 126 px (about two rows). | The list takes the panel's free height and keeps the selected / live slide in view as the remote moves through the deck. |
| 10 | With no slide selected the preview drew two overlapping messages. | One message. |

Unchanged: slides still present through the shared presentation canvas (Direct,
HDMI and NDI), Stop still restores the Scripture that was live before the deck,
and manual Scripture navigation still ends the slide session.

## Verified

- `tests/test_slides_audit.py` (11 tests) plus the existing slide tests (35 in
  all) pass.
- Driven in the real app with mouse and keyboard on a 4-slide deck: typing into
  the empty slide 2 then clicking slide 3 at once kept the text on slide 2;
  editing the live slide showed Update live and changed the screen only when
  clicked; Page Down ×4 then Page Up went 2 → 3 → 4 → "This is the last slide" →
  3, with the live row in view every time and no slide text changed; deleting a
  deck took two clicks. Skipping empty slides is covered by the tests.
  Screenshots: `bench_out/slides_audit/`.
