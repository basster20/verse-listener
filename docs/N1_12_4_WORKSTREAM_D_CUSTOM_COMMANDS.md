# N-1.12.4 — Additional Workstream D

## Custom voice commands: dropdown scrolling, registration, persistence and runtime execution

Date: 2026-12-03  
Implementation status: **complete for the automated/offscreen validation scope**  
Live hardware status: **NOT RUN**  
No commit or push was performed.

This is an addition to the N-1.12.4 work. It does not introduce a second
voice-command grammar, navigation controller, presentation publisher, ASR
consumer, command registry, settings store or worker process.

## D1. Custom-command UI and the scrolling defect

### Components audited

- `qml/components/Select.qml` — the reusable custom dropdown used by the
  action selector and the rest of VSL.
- `qml/panels/SettingsOverlay.qml` — the Audio page, custom-command list,
  phrase/action/translation form, Add, enable and delete controls, and the
  Settings `ScrollView`.
- `src/vsl/asr/service.py` — the `customCommands`,
  `customCommandActions` and `customCommandError` model properties.
- `src/vsl/asr/voice_commands.py` — the authoritative action map and phrase
  grammar.
- `src/vsl/application/app.py` — `_on_custom_command`, which routes to the
  existing services.

### Root causes

1. **The popup was still inside the clipped Settings scroll area.**
   `Select.qml` declared the `Popup` as a child of the `Select`. The old
   parent binding was evaluated while `root.window` was still null, so it
   never reparented to the window content item. The popup was therefore
   clipped by the Settings `ScrollView`/Flickable. This is the primary cause
   of the inaccessible tail of the action list.
2. **Popup height and placement did not account for the live viewport.**
   The popup used its preferred height (up to 340 px) without reliably
   choosing the upward/downward side and clamping to the window. The fix
   measures the live anchor position, decides the side with more room,
   limits the popup height to that room, opens upward near the bottom edge,
   clamps x/y inside the window and lets the `ListView` scroll internally
   when the available height is shorter than the preferred height.
3. **The Settings Flickable did not expose the dynamic command-list height
   to Qt's wheel range.** The page body grows when `Repeater` adds custom
   rows. Adding rows did not reliably extend the wheel range, which stalled
   at `contentY` 720 while the body was taller. `settingsScroll` now binds
   `contentHeight: body.implicitHeight`, and an explicit `WheelHandler` on
   the body accepts mouse and touchpad devices and clamps against the live
   `contentHeight`. The scrollbar and keyboard remain native controls.
4. **A second UI defect found during the audit:** the custom row's text
   `Column` used `anchors.right: customToggle.left`. `customToggle` is a
   child of the action `Row`, not a sibling of the `Column`, so the anchor
   was invalid and the phrase/action labels had zero usable width. The
   anchor now targets the sibling `customRowActions` row. Phrase and action
   labels are visible and are asserted by the tests.

No window height was increased to work around the defect.

### Scrolling behavior verified

Automated tests exercise the real QML controls at:

- 1920×1080, 1600×900, 1366×768 and 1280×720 at 100% scale.
- 1366×768 with `QT_SCALE_FACTOR=1.25` and `1.5`.
- The other required resolutions were also run at 1.25 and 1.5.

Verified:

- Mouse-wheel scrolling of a 24-option `Select`, including selecting the
  final option.
- Synthetic touchpad pixel-delta scrolling of the Settings body to the final
  custom row and of the 24-option popup to its final option.
- Scrollbar dragging to the final command.
- Up/Down, Page Up/Page Down, Home and End in the popup.
- First, middle and final option selection.
- The popup is fully inside the window at every tested resolution.
- The actual five-action selector popup is fully visible at every tested
  resolution.
- The custom list's first, middle and final rows are inside the viewport at
  the tested scroll positions.

Physical mouse-wheel, physical touchpad, Windows per-monitor scaling and
hardware display behavior are **NOT RUN**. The scale tests use Qt's
`QT_SCALE_FACTOR`; they are not a substitute for a physical Windows DPI
session.

### Screenshot evidence

Directory: `screenshots/workstream_d/`

Key 100%-scale evidence:

- Actual action dropdown:
  - `custom_action_dropdown_1920x1080_scale1.png`
  - `custom_action_dropdown_1600x900_scale1.png`
  - `custom_action_dropdown_1366x768_scale1.png`
  - `custom_action_dropdown_1280x720_scale1.png`
- Custom command list at the top, middle and bottom of its range:
  - `custom_command_list_top_1366x768_scale1.png`
  - `custom_command_list_middle_1366x768_scale1.png`
  - `custom_command_list_bottom_1366x768_scale1.png`
- A 24-option dropdown at the top, middle and bottom of its range:
  - `dropdown_scroll_top_1280x720_scale1.png`
  - `dropdown_scroll_middle_1280x720_scale1.png`
  - `dropdown_scroll_bottom_1280x720_scale1.png`

The same captures were repeated at `QT_SCALE_FACTOR=1.5` with the
`_scale1_5.png` suffix. The bottom capture shows the final option fully above
the window's bottom edge; the custom-list bottom capture shows the final
saved phrase and its controls.

## D2. Registration pipeline actually implemented

The real sequence is:

```text
Add MouseArea / Enter key
  -> SettingsOverlay.addCustomCommand()
  -> AsrService.addCustomCommand(phrase, action, translation)
  -> voice_commands.prepare_commands([...])
  -> AsrService._custom_commands                 (one authoritative model)
  -> AsrService._save_device_preference()        (existing audio.json, schema 3)
  -> AsrService.changed
  -> QML customCommands Repeater                 (same rows)
  -> final transcript: AsrService._handle_raw()
  -> built-in translation grammar
  -> built-in navigation grammar
  -> voice_commands.parse_command(event.text, self._custom_commands)
  -> AppController._on_custom_command(command)
  -> existing ScriptureNavigation / SlideDeck / translation transaction
```

The "runtime registry" is not a second object. The exact
`AsrService._custom_commands` list that QML displays is the list passed to
`voice_commands.parse_command` on a final transcript. Disabled rows remain in
that list for display and are ignored by `parse_command`.

### D2 answers

| # | Question | Finding |
|---:|---|---|
| 1 | Add enters the authoritative Python model? | **Yes.** `AsrService.addCustomCommand` appends the prepared row. |
| 2 | Persisted? | **Yes.** The existing `audio.json` settings file, schema 3, `custom_commands`. |
| 3 | Runtime registry updated immediately? | **Yes.** The same list is read by the final-transcript matcher; there is no delayed rebuild. |
| 4 | Transcript processing consults it? | **Yes.** `_handle_raw` calls `voice_commands.parse_command(event.text, self._custom_commands)` after the built-ins. |
| 5 | Phrases in recognition candidates? | **Yes.** Normalized phrases are compared on final utterances. |
| 6 | Enabled/disabled distinguishable? | **Yes.** `enabled` is stored and passed to the matcher; disabled rows are skipped. |
| 7 | Deletion removed immediately? | **Yes.** `removeCustomCommand` removes the row, saves and emits `changed`; the next final cannot match it. |
| 8 | Enable state updates live? | **Yes.** `setCustomCommandEnabled` updates the row, saves and emits `changed`. |
| 9 | Refresh without restart? | **Yes.** Tested through the actual toggle/delete controls and a subsequent `_handle_raw`. |
| 10 | Restored after restart? | **Yes.** A fresh `AppController` loads the same `audio.json`; enabled execution and disabled silence were tested. |
| 11 | Registry exactly matches the UI? | **Yes by construction:** both use `_custom_commands`. No separate runtime list exists. |
| 12 | Can UI show a command absent from runtime? | **No for reachable commands after the fix.** Built-in collisions, including translation commands, are rejected at Add so a displayed custom row cannot be silently pre-empted. |
| 13 | Can stale command objects execute after deletion? | **No.** The matcher gets the current list on each final and the executor receives a parsed copy immediately; no queued custom command object exists. |
| 14 | Bypass/conflict with Bible parser? | **No.** Built-in navigation and natural references are rejected at Add and are parsed before customs at runtime. |
| 15 | Can one phrase trigger two actions? | **No.** A normalized phrase may have only one custom action; a single final consumes its matching utterance and returns after one handled action. |

## D3. Form semantics and validation

The form fields are:

- phrase: required, displayed exactly as entered (outer whitespace trimmed),
  maximum 160 characters;
- action: one of the existing `voice_commands.ACTIONS` values — Next verse,
  Previous verse, Next slide, Previous slide, Switch translation;
- optional translation: required only for Switch translation, matched
  case-insensitively against the installed translation registry when
  available.

Validation results:

| Input | Result |
|---|---|
| Empty phrase | Add disabled; service rejects if called directly. |
| Whitespace-only phrase | Add disabled; no row. |
| Leading/trailing whitespace | Trimmed for storage/matching; no extra internal spacing changed. |
| Duplicate phrase | Rejected; original row preserved. |
| Capitalization-only duplicate | Rejected through `normalize_phrase`. |
| Repeated-space duplicate | Rejected through whitespace collapse. |
| Punctuation-only phrase | Rejected after normalization. |
| Internal punctuation | Normalized for matching; display form preserved. |
| Missing/unknown action | Rejected; unknown action cannot be executed. |
| Missing translation for Switch translation | Rejected. |
| Invalid or unavailable translation ID | Rejected when the installed registry is available. |
| Phrase longer than 160 characters | Rejected; the field also has a 160-character limit. |
| Built-in navigation phrase | Rejected as reserved. |
| Natural complete Bible reference | Rejected as a Bible reference. |
| Built-in translation command | Rejected as reserved; this prevents a displayed but pre-empted row. |
| Second action for an existing normalized phrase | Rejected; one phrase has one meaning. |

`prepare_commands` preserves the operator's display spacing (it trims only
the ends), while `normalize_phrase` case-folds, replaces non-word characters
with spaces and collapses whitespace for matching. The entered display phrase
is not silently rewritten.

## D4. Runtime recognition and execution evidence

All transcript tests call `AsrService._handle_raw` with the production event
shape; they do not call `_on_custom_command`, the navigation service or the
slide deck in place of recognition.

| Command phrase | UI display | Persisted | In runtime model | Recognized from final transcript | Existing VSL service executed |
|---|---|---|---|---|---|
| `advance one custom verse` | Yes | Yes | Yes | Yes, including `Please ADVANCE ONE CUSTOM VERSE!` | `ScriptureNavigation.nextVerse`; John 3:16 → John 3:17 |
| `forward one custom slide` | Yes | Yes | Yes | Yes | Existing `SlideDeck.nextSlide`; second slide shown |
| `make it yoruba` | Yes | Yes | Yes | Yes | Existing translation transaction; `YORUBA` |
| `Advance One Custom Verse!` | Controlled normalization case | n/a | n/a | Yes, matched the saved custom phrase | One verse advance |
| `advance one custom verse now` | n/a | n/a | n/a | **No** — arbitrary longer sentences are not substring-matched | No action |
| `advance a verse` / `advance a slide` | Both displayed | Yes | Both present | Correct exact phrase selected; no cross-dispatch | Corresponding action |
| `next verse` (built-in) | Rejected as a custom phrase | n/a | n/a | Built-in parser wins | Built-in `next_verse` exactly once |
| `next chapter` | Rejected as reserved | n/a | n/a | n/a | No custom action |
| `give me NIV` | Rejected as a translation command | n/a | n/a | n/a | No custom action |
| `John 3:16` | Rejected as a natural reference | n/a | n/a | n/a | No custom action |

The same final event fed twice is deduplicated by the custom utterance key;
the presentation does not advance twice. Similar phrases with shared words
are not fuzzy-matched into each other.

Recognition is deliberately whole-utterance plus an optional short
politeness wrapper (`please`, `can you`, `could you`, `would you`, `will
you`). This avoids the false positives that a general substring search would
create in ordinary preaching. No fuzzy-match threshold is used, so a phrase
cannot drift into a different command.

## D5. Enable, disable, delete and Voice commands OFF/ON

Tests use the actual QML toggles and trash buttons, then feed the real final
transcript path:

- Disable: row remains visible, `enabled` becomes false, is persisted, and
  the phrase produces no presentation change.
- Re-enable: recognition is restored without restart.
- Delete: row leaves the model and storage, and the phrase produces no
  action. A fresh controller after restart has no deleted row.
- Voice commands OFF: `_handle_raw` does not call the custom executor; the
  voice-off path still goes through the existing Follow/retrieval boundary.
  Manual navigation and manual translation remain available; the setter only
  changes the command gate and clears duplicate keys. It does not stop audio,
  the listener, Follow or Nemotron.
- Voice commands ON: enabled commands work again; no duplicate rows or
  duplicate signal connections were observed after the toggle.

## D6. Persistence and restart

The existing `audio.json` preference file is the only custom-command store.
Schema 3 contains `custom_commands` with `id`, `phrase`, `action`,
`translation` and `enabled`.

Restart evidence:

- enabled and disabled rows survive with their enabled state;
- an enabled row executes after restart;
- a disabled row does not execute after restart;
- after deleting all rows, a fresh controller starts with an empty list and
  the deleted phrase produces no action.

No second settings file or command database was introduced.

## D7. Add-button end-to-end audit

The physical Add control is an `AppButton` with object name
`customCommandAdd`. Its `onClicked` calls the sheet-root function
`SettingsOverlay.addCustomCommand()`; its `enabled` binding requires a
non-empty trimmed phrase and, for Switch translation, a non-empty
translation. The same function is bound to Enter in the phrase and
translation fields.

The function calls
`App.asr.addCustomCommand(phrase, action, translation)`. That slot:

- validates the phrase/action/translation;
- checks normalized custom collisions, the command cap, built-in navigation,
  natural Bible references and built-in translation commands;
- appends one prepared row;
- writes `audio.json`;
- emits `changed`, which refreshes the visible list;
- returns false without creating a row on failure.

On success the QML clears the phrase and translation fields and shows a
success notification. On failure it preserves the operator's fields and
shows `customCommandError`. Repeated submission of the same handler without
a reset creates one row; a second Add click on a duplicate is rejected by
the normalized collision check. Keyboard Return activates the same handler.

Verified with the actual MouseArea/AppButton: next verse, next slide and
translation commands were added and executed. The focused test also reopens
the Settings overlay and adds again, with no duplicated connections.

## D8. Regression and false-positive protection

- Built-in navigation is tried before custom matching; reserved built-ins
  cannot be created as customs.
- Natural complete references are rejected as customs and remain owned by
  the existing reference/navigation path.
- Translation commands are now rejected as customs so a displayed row cannot
  be dead behind the earlier translation parser.
- Song of Solomon aliases, chapter declarations, ranges, Follow matching and
  manual controls are covered by the existing 416-test focused regression
  run, which passed unchanged.
- A single final that matches one custom command returns after that action;
  it is not also sent to Follow as a top-level command. Similar phrases are
  parsed by exact normalized equality only.

## D9. Test matrix

| Required test | Actual coverage | Result |
|---|---|---|
| Add valid command → model | Real Add button; `AsrService.customCommands` | Pass |
| Add valid command → persisted | `_save_device_preference`; restart tests | Pass |
| Add valid command → runtime registry | Same list read by `_handle_raw` | Pass |
| Speak exact enabled phrase | Three action categories through `_handle_raw` | Pass |
| Speak phrase in a longer sentence | Polite wrapper accepted; arbitrary continuation rejected | Pass |
| Disable command → non-executable | Actual toggle; real final transcript | Pass |
| Speak disabled phrase → no action | Real final transcript | Pass |
| Re-enable → recognition restored | Actual toggle; real final transcript | Pass |
| Delete → model/storage/registry | Actual trash button; real final transcript; restart | Pass |
| Speak deleted phrase → no action | Real final transcript | Pass |
| Restart → saved enabled commands restored | Fresh `AppController`; enabled executes, disabled silent | Pass |
| Duplicate phrase → safe policy | Normalized collision rejected, original preserved | Pass |
| Similar phrases → correct/rejected | Exact-match dispatch; no cross-dispatch | Pass |
| Voice commands OFF → no custom action | Controller + real final transcript | Pass |
| Voice commands ON → enabled commands work | Controller + real final transcript | Pass |
| Unknown action → cannot create/execute | Parameterized validation; direct executor guard | Pass |
| Invalid translation ID → no invalid action | Actual form with `notreal`; registry check | Pass |
| Overlap with built-in parser → one action | Built-in reserved; built-in precedence test | Pass |
| Add while running → immediate recognition | Real Add, then `_handle_raw` without restart | Pass |

## D10. Performance and resources

One synthetic, process-local microbenchmark with 50 custom rows:

- custom match (hit): median **0.323 ms** per final;
- custom match (miss): median **0.327 ms** per final;
- existing built-in `next verse` parse: median **0.0023 ms**.

The custom lookup is final-only; stable partials do not rebuild or scan the
custom list. It performs no database read, creates no worker or thread, and
reuses the existing service graph. This is a microbenchmark, not a live ASR
or long-sermon profile.

## D11. Tests and full-suite results

Commands:

```bash
cd native-prototype
PYTHONIOENCODING=utf-8 PYTHONPATH=src .venv/Scripts/python.exe \
  -m pytest -q -o addopts="" tests/test_n1128_workstream_d_custom_commands.py

PYTHONIOENCODING=utf-8 PYTHONPATH=src .venv/Scripts/python.exe \
  -m pytest -q -o addopts="" \
  tests/test_n1128_voice_alerts_noise.py \
  tests/test_n1124_follow_natural_language.py \
  tests/test_n1122_natural_bible_calling.py \
  tests/test_n1111_multilingual_navigation.py \
  tests/test_qml_loads.py \
  tests/test_n1125_diagnostics.py \
  tests/test_n1127_scripture_alerts.py
```

Dedicated Workstream D suite: **31 passed**.  
Existing custom-command/noise suite: **11 passed**.  
Combined dedicated + existing focused: **42 passed**.  
Affected N-1.12.4/N-1.12.5/QML regression run: **416 passed**.

Scaling reruns:

- `QT_SCALE_FACTOR=1.5`: 8 focused tests passed.
- `QT_SCALE_FACTOR=1.25`: 7 focused tests passed.

Full suite: **9 failed, 1588 passed, 25 skipped** in **400.94 s**.  
Recorded N-1.12.4 baseline: 9 failed, 1517 passed, 25 skipped.  
N-1.12.5 baseline: 9 failed, 1557 passed, 25 skipped.  
The delta is +31 passed, matching the 31 dedicated Workstream D tests.  
The same nine known baseline failures remain (two `abakuk` provenance,
three N194 semantic, four N196 semantic/boundary); no new failure is
attributed to this workstream.

Python compilation: `compileall -q` on the changed Python modules and both
custom-command test files, exit **0**.

## D12. Files changed / added

Modified:

- `qml/components/Select.qml` — window reparenting, popup placement,
  viewport height, explicit mouse/touchpad wheel handling, internal
  scrolling, keyboard navigation, list object name, selected-row
  positioning.
- `qml/panels/SettingsOverlay.qml` — custom row label anchor fix, Add
  feedback, form enablement, command row IDs, live Settings content height,
  mouse/touchpad wheel handling.
- `src/vsl/asr/service.py` — Add validation, translation/built-in collision
  rejection, error property, custom-command persistence, immediate enable /
  delete / add behavior.
- `src/vsl/asr/voice_commands.py` — display-spacing preservation, documented
  one-phrase/one-action policy, safe polite-wrapper whole-utterance matching.
- `tests/test_n1128_voice_alerts_noise.py` — replaced two legacy test phrases
  that are now correctly reserved by the built-in translation grammar with
  non-colliding custom phrases; assertions unchanged in intent.

Added:

- `tests/test_n1128_workstream_d_custom_commands.py` — 31 tests.
- `docs/N1_12_4_WORKSTREAM_D_CUSTOM_COMMANDS.md` — this report.
- `screenshots/workstream_d/` — 20 PNG captures at 100% and 150% scale.

No production file outside the QML/ASR layers above was changed for this
workstream. `src/vsl/application/app.py` was inspected; its existing
`_on_custom_command` is the executor and was not duplicated. The existing
navigation, translation, slide, Follow, ASR, NDI and presentation services
were not replaced.

## D13. Final conclusion

1. **Was the dropdown scrolling defect fixed?** Yes in the automated QML
   tests and screenshots. The clipping parent and stale Settings wheel range
   were both corrected.
2. **Can the operator reach and select the last dropdown entry?** Yes:
   wheel, touchpad pixel wheel, scrollbar drag, End and direct final-row
   click were all exercised; the final row is fully inside the window.
3. **Are custom commands actually registered in the active voice-command
   system?** Yes. The displayed rows and the final-transcript matcher use the
   same `AsrService._custom_commands` list.
4. **Are enabled custom commands recognized from incoming transcript
   events?** Yes, through `_handle_raw` → `voice_commands.parse_command`.
5. **Do their configured actions really execute?** Yes, through the existing
   navigation, slide and translation services; navigation, slide and
   translation categories were tested.
6. **Does disabling prevent execution?** Yes, through the actual toggle and
   real final transcripts; re-enabling restores execution.
7. **Does deletion remove runtime recognition?** Yes; the row disappears from
   the model and storage and the phrase produces no action.
8. **Do commands persist and work after restart?** Yes for enabled commands;
   disabled commands remain present but silent after restart.
9. **Does Voice commands OFF block custom execution?** Yes. The master gate
   is checked before the custom matcher; manual navigation/translation and
   Follow are independent of that gate.

## Limitations

- No live microphone, Nemotron stream, Nigerian English session, NDI
  receiver, HDMI display or physical Windows DPI session was exercised.
- The transcript tests use production event shape and production processing
  code, but the audio above the test event is synthetic.
- Physical mouse, touchpad and display scaling were not used; Qt offscreen
  tests and `QT_SCALE_FACTOR` captures are the evidence here.
- The nine full-suite failures are the known baseline failures caused by the
  missing semantic pack and existing provenance expectations, not this
  workstream (two `abakuk` provenance, three N194, four N196).
