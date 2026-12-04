# N-1.11.0 — Product feature report

This report describes the VSL features delivered in the N-1.11 line and their
current implementation. It is a feature record, not a design comparison.

## 1. Bible browsing

The Bible workspace has three explicit stages:

1. book;
2. chapter;
3. verse grid.

`BibleBrowser.qml` owns the stage state and back navigation. The model is
provided by `WorkspaceState` and uses the same canonical ids as retrieval.
Selecting a verse previews it; Enter or the present action sends it live through
`PresentationService`.

An unavailable chapter or verse is reported, never replaced with a neighbour.
The browser keeps the 66-book canon and the shared translation identity.

## 2. Translation selection

The translation selector switches the corpus used by browsing, search and
presentation. Bundled public-domain translations are validated at load; a missing
or unreadable file is reported and the previous valid selection remains.

Translation preference persists. Voice commands can select a translation by name.
The rights register records the licence and source for each bundled or imported
file.

## 3. Alerts

The Alerts composer provides:

- message text;
- background and text colour;
- static or scrolling presentation;
- Scroll count;
- pause/resume;
- Stop and Clear.

The preview and output use the same `AlertTicker`. Closing the composer does not
stop an active alert. An alert can wake a cleared or blacked output without
replacing the underlying verse. Clear returns the output to empty; Black sends a
black frame.

## 4. Audio settings

The Audio page lists input devices, shows the live level meter, supports a
one-second input test and exposes input volume. Device switching is serialised:
the old stream closes before the new one opens, and a failed switch leaves the
previous valid device selected.

Noise suppression is local and opt-in. The control changes the actual gate; it
is not decorative. Multichannel routing is provided by `vsl_audio_channels`.

## 5. Display mode

`UiState.displayMode` provides Auto and Manual:

- Manual is the default; a detected or searched verse is previewed and presented
  by the operator.
- Auto allows an eligible retrieval result to present without an explicit
  operator action.

The mode never makes an ineligible result eligible. Manual presentation and
Bible browsing are unaffected by Auto.

## 6. Feedback

The Help page includes a feedback composer that opens a pre-filled GitHub issue
in the system browser. The URL is configuration, not a fabricated repository;
if no URL is configured the button reports that feedback is unavailable.

The composer never sends application data or credentials. It opens the user's
browser with the text the user wrote.

## 7. Removed placeholders

The early shell contained Studio and Referrals placeholders. They were removed
from navigation, settings and QML. No hidden page, menu entry or resource remains.

## 8. Files

| Feature | Files |
|---|---|
| Bible stages | `qml/workspaces/BibleBrowser.qml`, `application/workspace.py` |
| Translations | `retrieval/translations.py`, `application/workspace.py` |
| Alerts | `presentation/state.py`, `qml/panels/AlertsOverlay.qml`, `qml/slide/AlertTicker.qml` |
| Audio | `asr/service.py`, `qml/panels/SettingsOverlay.qml` |
| Display mode | `application/ui_state.py`, `application/app.py` |
| Feedback | `application/feedback.py`, `services/desktop.py` |

## 9. Limits

- ASV and KJV are bundled; other translations require a user-supplied,
  rights-cleared file.
- Feedback requires a configured repository URL.
- Noise suppression is VSL's local gate, not RNNoise.
- The Bible browser does not add deuterocanonical books to the 66-book canon.
