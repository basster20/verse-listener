# N-1.14.3 — Windows Acceptance and Release-Readiness Verification

Milestone: N-1.14.2 acceptance (five recovered translations, translation-import crash
fix, Nemotron startup readiness).

Test date: 2026-12-04. Machine: local Windows 11 development checkout (`native-prototype`).

## A. Executive result

**ACCEPTED WITH LIMITATIONS.**

Every acceptance item that can be exercised on this Windows desktop was exercised
and passed: the ten installed corpora match the N-1.14.2 counts exactly, the native
Qt Quick file chooser is genuinely shown by the application and a complete
validate → install → select → display workflow runs through the QML handler, cold and
warm Nemotron startup reach READY only after the runtime handshake, Listen reuses the
running `nemo-speech.exe`, all four shutdown paths leave no VSL-owned process, and an
NDI receiver receives distinct 1080p frames for every switched edition.

The limitations are evidence-scope limitations, not failures: no real microphone
speech was available to move the level meter or produce a transcript, no synthetic
mouse/keyboard input was generated (so the file is opened through the dialog's
`accepted` signal after the native chooser has appeared, not by a simulated click),
NDI was verified with an NDI SDK receiver rather than OBS itself, and the Windows
standby cache could not be purged without administrator tooling, so the "cold" run had
the model already in standby memory. One transient `WinError 5` was seen once on a
duplicate install and could not be reproduced in seven subsequent attempts; no code
was changed for an unreproducible one-off.

No application source or QML was modified. No restricted translation was
redistributed. Nothing was pushed, tagged, released or uploaded.

## B. Test evidence

All runs used the real Windows platform (`QGuiApplication.platformName()` =
`windows`, visible operator window), not `QT_QPA_PLATFORM=offscreen`.

| Item | Result | Evidence |
|---|---|---|
| Eight named editions + corpus inventory | **PASS** | Ten corpus files found and accounted for; every count matches the N-1.14.2 report (§B.1) |
| Translation switching | **PASS** | All ten editions switch; preview/presentation text changes; 8 distinct live texts; semantic fingerprint unchanged (§B.2) |
| Interactive Windows import dialog | **PASS** (with test-method limitation) | Native chooser visible on the desktop; full install path through QML `onAccepted`; corrupt/empty rejected; cancel and duplicate stable (§B.3) |
| Cold Nemotron startup | **PASS** | READY 8,677 ms; overlay hidden 8,956–8,972 ms; ordered timeline (§C.1) |
| Warm Nemotron startup | **PASS** | READY 7,344–8,214 ms over three launches (§C.1) |
| Listen readiness | **PASS** | `phase=listening` in 12–22 ms, `startup.state` still READY (§C.2) |
| Runtime reuse | **PASS** | Same `nemo-speech.exe` pid before and after Listen; no second process, no model reload |
| Shutdown and process cleanup | **PASS** | Four scenarios, all exit 0, no leftover `nemo-speech.exe`, all seven teardown steps error-free (§C.3) |
| NDI receiver validation | **PASS** (receiver = NDI SDK, not OBS) | Source discovered, connected, 1920×1080 video, 8 distinct frame hashes, 0 blank frames, 0 drops (§B.4) |
| Alias-provenance tests | **PASS** | Root cause was a stale test expectation; implementation correct (§D.1) |
| Semantic-pack integrity tests | **PASS** | Stripped map is integral; stale fixture corrected; integrity regression test added (§D.2) |
| Full test suite | **PASS** | 1,747 collected / 1,737 passed / 10 skipped / 0 failed, `pytest` exit 0 (§B.5) |

### B.1 Corpus inventory and per-edition verification

`assets/bible/` contains exactly ten corpus files, plus `book_aliases.json`,
`SHA256SUMS` and `rights/` (README + three copyright pages). The N-1.14.2 report's
"ten packaged corpus files" is therefore reconciled: the ten are ASV, ESV, Hausa,
Igbo, KJV, NASB, NIV, NKJV, NLT and Yoruba. The eight editions named in this task are
all among them; ASV and Hausa are the two the task list did not name.

| Edition | id | Books | Chapters | Verse rows | Expected | Δ | Matt 17:21 | `rights_status` |
|---|---|---:|---:|---:|---:|---:|---|---|
| KJV | kjv | 66 | 1,189 | 31,102 | — (bundled) | — | present | public-domain |
| ASV | asv | 66 | 1,189 | 31,086 | — (bundled) | — | absent | public-domain |
| Yoruba (OYCB) | yoruba | 66 | 1,189 | 31,087 | — | — | absent | open-licence-verified |
| Igbo (BIUO) | igbo | 66 | 1,189 | 31,103 | — | — | present | open-licence-verified |
| Hausa (BSRK) | hausa | 66 | 1,189 | 31,087 | — | — | absent | open-licence-verified |
| ESV | esv | 66 | 1,189 | **31,086** | 31,086 | 0 | absent | **not-authorized-for-ai** |
| NASB | nasb | 66 | 1,189 | **31,090** | 31,090 | 0 | absent | awaiting-authorization |
| NIV | niv | 66 | 1,189 | **31,087** | 31,087 | 0 | absent | awaiting-authorization |
| NKJV | nkjv | 66 | 1,189 | **31,102** | 31,102 | 0 | present | awaiting-authorization |
| NLT | nlt | 66 | 1,189 | **31,064** | 31,064 | 0 | absent | awaiting-authorization |

Every edition was discovered through the existing registry
(`available_translations()` → all ten ids), and every one reported 66 books / 1,189
chapters, matching the N-1.14.2 report. The five recovered counts differ from the
expectation by zero.

UTF-8 and diacritics: zero damaged rows across all ten files (no U+FFFD, no control
characters). Yoruba retains `ẹ` (108,921), `ọ` (164,875), `ṣ` (28,011), combining
grave-accented vowels (e.g. `̀` 77,450) and `ń` (10,067); Igbo retains `ọ` (108,974)
and dotted vowels; Hausa retains `ɗ` (18,254) and `ƙ` (20,432). Sample text reads
`Ní ìbẹ̀rẹ̀ ohun gbogbo Ọlọ́run dá àwọn ọ̀run àti ayé.` (Yoruba Genesis 1:1),
`Na mmalite Chineke kere eluigwe na ụwa.` (Igbo Genesis 1:1),
`A farko-farko, Allah ya halicci sama da ƙasa.` (Hausa Genesis 1:1).

Missing verses stay missing and are not filled from KJV:

* ESV omits 17 KJV references (plus one edition-only reference); NASB 13 (+1);
  NIV 16 (+1); NLT 40 (+2); Yoruba 16 (+1); Hausa 16 (+1); ASV 16 (0); Igbo 0 (+1);
  NKJV 0 (+0).
* ESV `Matthew 17:21` resolves to **no exact record**; the nearest supported reference
  is `Matthew 17:20`, and the displayed edition stayed ESV. KJV, NKJV and Igbo have
  `Matthew 17:21`.
* Edition-specific numbering is preserved rather than normalised: exactly the 13–19
  chapters per edition whose verse sets differ carry the omitted rows; nothing is
  renumbered into KJV positions.

Representative Old/New Testament references read differently in every edition, for
example John 3:16: KJV/NKJV `For God so loved the world, that he gave…`, ESV/NASB
`“For God so loved the world, that he gav…`, NIV `For God so loved the world that he
gave…`, NLT `“For this is how God loved the world: He…`, Yoruba
`“Nítorí Ọlọ́run fẹ́ aráyé tó bẹ́ẹ̀ gẹ́ẹ́…`, Igbo
`Nʼihi na Chineke hụrụ ụwa nʼanya…`, Hausa `Gama Allah ya ƙaunaci duniya sosai har y…`.

### B.2 Translation switching

* All ten editions switched successfully in one running instance, repeatedly.
* Switching is stable in both directions and the selected edition remains selected
  while navigating books/chapters/verses (`previewTranslation` was the selected id
  after every switch, and the John 3:16 row came from that edition).
* Eight consecutive live switches produced eight distinct displayed texts
  (`_distinctTexts = 8`), so the text really changes with the selection.
* The semantic index was fingerprinted before and after the switching campaign
  (map, matrix, model SHA-256) and was **unchanged**: `_semanticUnchanged = true`.
* Missing-verse behaviour while switching: selecting ESV and asking for
  `Matthew 17:21` yields no record (nearest `17:20`), and the app keeps ESV selected.

### B.3 Translation import through the real dialog

The chooser is the Qt Quick Dialogs `FileDialog` (`qml/panels/SettingsOverlay.qml`,
objectName `translationInstallDialog`, `onAccepted:
App.installTranslationFromPath(selectedFile.toString())`). No `QFileDialog` and no
QWidget is used anywhere in `src/` or `qml/`; the only occurrences are comments
explaining the crash that motivated the Qt Quick dialog.

On the real desktop (visible window, platform `windows`):

| Step | Result |
|---|---|
| `open()` on the dialog | `True`; native chooser appeared (`visible=True`, title “Install Bible translation”) |
| Cancel/close | Dialog closed; application alive; no state change |
| Valid corpus, path with spaces and non-ASCII (`Bible import – één file.json`) | `Installed ACCIMPORT · 31,102 verses`; catalogue entry appeared without restart; selection succeeded; John 3:16 text displayed |
| Corrupt JSON | Rejected: `Could not read the JSON corpus: Expecting property name enclosed in double quotes: line 1 column 3 (char 2)`; app alive |
| Empty file | Rejected: `Could not read the JSON corpus: Expecting value: line 1 column 1 (char 0)`; app alive |
| Duplicate install | Re-installed over the existing entry (`Installed ACCIMPORT · 31,102 verses`); app alive |
| Dialog after all operations | Closed cleanly; application still running |

**Test-method limitation (explicit):** the native Windows chooser does not run the
QML `onAccepted` handler for a programmatic `accept()` (verified: `accept()` closed
the dialog and installed nothing), and no synthetic mouse/keyboard input is permitted
on this machine. The install therefore ran by setting `selectedFile` and emitting the
dialog's `accepted` signal while the real chooser was open — the exact QML handler a
human “Open” click runs, but not a physical click. The native chooser's appearance,
closing, cancel stability and the full validate → install → select → display path are
all real; the click itself was not performed.

### B.4 NDI through a receiver

Sender and receiver both real, on this desktop. The receiver was built with the NDI
SDK (`NDIlib.recv_create_v3` / `recv_capture_v3` / `recv_connect`) — the same
receiving library OBS uses — because OBS was not driven during this task.

* Source `VSL` advertised and discovered by the finder as `DESKTOP-5E6KMPH (VSL)`.
* Receiver connected (`recv_get_no_connections = 1`) and received 1920×1080 video.
* With John 3:16 presented, each switch (KJV → Yoruba → Igbo → ESV → NASB → NIV →
  NKJV → NLT) changed the received frame: **8 distinct last-frame hashes for 8
  editions**, 0 blank frames, 0 malformed/errored captures, connection stayed at 1
  (no reconnects).
* Per edition, 5–6 frames arrived per 2.5 s window (~2.0–2.4 fps observed), with the
  transition frame plus the settled frame. The sender reports a configured
  **29.97 fps** and submits only when the canvas changes (`senderFps` 1.24 during the
  mostly-static test), which explains the observed receive rate: NDI repeats the last
  frame, and the app re-submits on change. Sender frame count 47, dropped 0.
* No stale edition remained: the last received frame after each switch corresponds to
  that edition's presentation text, and the next switch replaced it.

Text equality on the receiver was not OCR-verified; the evidence is pixel-hash change
per edition plus the application's own presentation text for the same switch.

### B.5 Full test suite

```
.venv/Scripts/python.exe -m pytest -q -p no:randomly
→ 1,747 collected / 1,737 passed / 10 skipped / 0 failed   (exit 0)
```

The N-1.14.2 run collected 1,746; this run collects 1,747 because one regression test
was added (`test_mapping_covers_every_matrix_row`). The ten skips are conditional
environment/pack skips (including the new pack-version skip when `semantic/state.json`
is absent from a source tree). No failures remain; the four N-1.14.2 failures are
reconciled in §D.

## C. Performance measurements

Machine: Windows 11 (10.0.26300), Intel64 Family 6 Model 158, 8 logical cores,
15.8 GB RAM, Python 3.13.7, PySide6 6.12.0, VSL 1.0.0.
Model: `nemotron-speech-streaming-en-0.6b.q8_0.gguf` (699,872,960 B),
`RNNT_RIGHT_CONTEXT = 1`, runtime `runtime/nemo-speech/0.3.0/bin/nemo-speech.exe`,
port 8080. Screen 1536×864 at 1.25 DPR. All timings below are from the **visible
Windows desktop**; none are offscreen measurements.

### C.1 Startup, cold and warm

“Cold” = first VSL launch of this session with no `nemo-speech`/VSL process running
before it (the model file was in the Windows standby cache from the pre-acceptance
work; the standby list cannot be purged without administrator tooling, so this is not
a power-cycle cold start). “Warm” = the immediately following launches in the same
session.

| Run | Platform | Resources | Model loaded | Streaming session ready | READY | Overlay hidden |
|---|---|---:|---:|---:|---:|---:|
| Cold (first launch) | windows | 376 ms | 8,255 ms | 8,677 ms | 8,677 ms | 8,956 ms (QML: 8,972 ms) |
| Warm 1 | windows | 359 ms | 6,993 ms | 7,344 ms | 7,344 ms | 7,605 ms (7,624 ms) |
| Warm 2 | windows | 439 ms | 7,639 ms | 8,210 ms | 8,210 ms | 8,473 ms (8,492 ms) |
| Warm 3 | windows | 450 ms | 7,715 ms | 8,213 ms | 8,214 ms | 8,483 ms (8,492 ms) |

Order is strict in every run: resources → model loaded → streaming session ready →
READY → overlay hidden. The overlay disappears 261–295 ms **after** READY, and READY
is only reported after the runtime and streaming session are ready, so readiness is
not reported prematurely. There is no fixed delay in the path; the overlay fade
completes on the QML animation after the measured ready mark.

Model load dominates (7.0–8.3 s, 80–95 % of startup time); resource discovery is
0.36–0.45 s. Run-to-run variance was ±0.9 s, so the warm runs are not uniformly
faster than the cold run on this machine.

### C.2 Listen and reuse

| Run | `startListening()` accepted | Return | Phase | Status | Level | `speechActive` | `nemo-speech` pids before → after |
|---|---|---|---:|---|---:|---|---|
| 1 | yes | 14 ms | listening | Listening | 0.0 | false | `[6300]` → `[6300]` |
| 2 | yes | 12 ms | listening | Listening | 0.0 | false | `[11064]` → `[11064]` |
| 3 | yes | 20 ms | listening | Listening | 0.0 | false | `[13116]` → `[13116]` |
| 4 | yes | 22 ms | listening | Listening | 0.0 | false | `[16488]` → `[16488]` |

The startup state remained READY during Listen, one runtime process served every
launch, and no model load occurred on Listen. The level meter and VAD were idle
(`level = 0.0`, empty `vadSummary`) because no microphone speech was available to this
test — see §E.

### C.3 Shutdown scenarios

Each scenario ran in its own real-desktop process (visible window) and was checked
from a parent process afterwards.

| Scenario | Action point | Exit code | Wall time | Teardown steps | Errors | `nemo-speech` left |
|---|---|---:|---:|---:|---|---|
| Idle | window close after READY | 0 | 9.65 s | 7 | none | none |
| Listening | `phase=listening`, then window close | 0 | 10.97 s | 7 | none | none |
| Loading | window close at `STARTING` (5.2 s in, model still loading) | 0 | 5.21 s | 7 | none | none |
| Exit command | `App.quit()` after READY | 0 | 10.47 s | 7 | none | none |

All four runs reached shutdown state `done`, performed the same seven ordered steps
(stop listener/owned Nemotron 0.11–1.00 s, join startup worker, verify runtime
stopped, stop presentation output, stop NDI sender, close output windows, stop
broadcast renderer ≤0.005 s each), exited with no Python process left behind, and left
no `nemo-speech.exe`. The matrix started with no runtime present (`pidsBefore: []`) and
ended with none (`pidsAfterAll: []`), so every `nemo-speech.exe` observed belonged to
the scenario under test. The acceptance harness itself crashed once (§E.5) before this
matrix ran; its runtime was already gone by the time the matrix started, so the
process-ownership job also cleaned up after an abnormal exit. The four startup runs in
§C.1 were separate later launches, each reaching READY normally.

An operator-launched VSL instance (`pythonw -m vsl`, started 19:12:43 with its own
`nemo-speech.exe`) appeared on the desktop after these tests and was left untouched.

Startup failure handling (`VSL_NEMOTRON_BIN` pointed at a missing executable): state
went STARTING at 102 ms and **FAILED at 1,070 ms** with
`Speech runtime is missing from …\runtime\nemo-speech\0.3.0\bin. Restore the VSL
runtime files.` The app did not remain in a loading state.

## D. Defects and corrections

### D.1 Alias provenance (2 failures) — stale test expectation, no app defect

Observed: `test_catalogued_alias_precedence_is_preserved` failed for `abakuk`,
expecting `adaptation:nigerian-spoken`.

Root cause: `abakuk` is a catalogued alias in `assets/bible/book_aliases.json`
(→ Habakkuk), and the documented precedence is catalogue → adaptation → fuzzy. The
implementation correctly reports `catalog:table`; the test asserted the opposite for
that one variant. Only one of 23 adaptation-only variants collides with the catalogue;
the other 22 (e.g. `matiu`, `eklesiastes`, `zefania`) still resolve through
`adaptation:nigerian-spoken`.

Correction: `tests/test_retrieval_book_aliases.py` now expects `catalog:table` for
catalogued variants and `adaptation:nigerian-spoken` otherwise; the engine test uses
`Matiu 5:1` for adaptation provenance and adds an explicit `Abakuk 2:4` →
`catalog:table` assertion. No alias was removed and no retrieval code changed.

### D.2 Semantic-pack manifest (2 failures) — stale fixture, no pack defect

Observed: the two manifest tests compared the installed dual map against a fixture
entry of 13,016,978 bytes / `46d29d46…`.

Root cause: the installed map is the deliberately text-stripped build
(`semantic/mappings/dual_embeddinggemma_map.json`, 3,078,838 B,
`eb7ca835142edef6ad…`), which keeps every id but drops `translations` text. The
fixture still described the pre-strip file. The pack itself is integral:

* 31,078 map entries; `index` values contiguous 0…31,077;
* `original_index` unique, 0…31,077;
* all ids resolve to KJV corpus records (book/chapter/verse) with 0 mismatches;
* matrix 95,471,616 B `0ba94cd3…`, model and tokenizer SHA-256 match the fixture;
* retrieval consistency and packaged resource discovery are covered by the existing
  tests, which pass.

`semantic/state.json` is written only by a pack installer and is absent in a source
tree, so the pack-version test now skips when it is missing instead of failing.

Correction: `tests/fixtures/semantic_manifest.json` now records the actual map bytes
and SHA-256 plus a note explaining the text stripping;
`tests/test_retrieval_semantic_resources.py` adds
`test_mapping_covers_every_matrix_row` (ids, contiguity, original-index permutation,
empty stripped texts) and skips the pack-version test when no state file exists. The
old larger map was **not** restored, and the similarity threshold and retrieval method
were not touched.

### D.3 Transient duplicate-install error — observed once, not reproduced, no change

During the first desktop acceptance run, a second (duplicate) install reported
`Could not install the corpus: [WinError 5] Access is denied: '…accimport.meta.json.part'
-> '…accimport.meta.json'`. The application handled it (no crash, message shown) but
the message is an OS-level detail rather than useful operator feedback.

It did not recur: three headless installs in a row and four GUI duplicate installs in
a fresh instance all succeeded, and every later acceptance run installed the duplicate
cleanly. No root cause could be established (the likely candidate is a transient
Windows sharing violation on the just-written sidecar, e.g. an antivirus scan). Per the
defect rules, no application code was changed for a failure that cannot be reproduced;
it is recorded here and in §E as a watch item, with the recommendation to add a bounded
retry around the sidecar replace if it is ever seen again.

### D.4 No other defects found

No changes were made under `src/` or `qml/`. The QML import path, the corpus loader,
the startup readiness logic, the Listen/runtime reuse path and the shutdown sequence
all behaved correctly on the real desktop.

## E. Outstanding limitations

1. **Physical mouse/keyboard** — this machine is not driven by synthetic input. The
   native chooser was opened by invoking the dialog's `open()` and the install ran
   through the QML `accepted` handler (with `selectedFile` set), not a simulated click.
   A human click on “Open” was therefore not itself observed.
2. **Microphone speech** — no scripted speech was fed to the default input. `Listen`
   entered `listening` in 12–22 ms and the level meter exists, but no level movement,
   VAD activity or transcript was produced. Startup/Listen state separation and
   process reuse were fully verified.
3. **OBS as the NDI receiver** — OBS is installed but was not launched. NDI was
   verified with a real NDI SDK receiver (discovery, connection, 1080p video, frame
   hashes per edition, drops, reconnects). No OCR was performed on received frames.
4. **True power-cycle cold start** — the Windows standby list cannot be purged without
   administrator tooling, so the “cold” run had the model in standby memory. The
   cold/warm split is therefore first-launch-of-session vs subsequent launches, not a
   disk-cold boot. Warm runs were not consistently faster than the cold run on this
   machine.
5. **Duplicate-install transient** — the single `WinError 5` in §D.3 could not be
   reproduced and is not fixed; it is a watch item.
6. **One harness crash** — the first acceptance-harness attempt exited with code 139
   (segfault inside Qt) when it reopened the native dialog and set `selectedFile`
   immediately after a previous close. It did not recur after the harness was changed
   to open the chooser once and drive the four imports sequentially, nor in dedicated
   reopening probes. `selectedFile` is not user-writable, so this path is not
   reachable by an operator; it is recorded as a harness/Qt limitation, not an
   application defect. The application's runtime was not orphaned by that crash.
7. **Rights** — the five restricted editions were verified locally only. Their
   `rights_status` values are unchanged (`esv`: not-authorized-for-ai; `nasb`, `niv`,
   `nkjv`, `nlt`: awaiting-authorization) and no authorization was inferred.

## F. Release decision

The N-1.14.2 changes are **technically accepted for the next release-preparation
stage**, with the limitations in §E carried forward (no evidence gap in the tested
areas; the gaps are test-method/hardware gaps, not product defects).

This is not permission to publish. Explicitly confirmed:

* No GitHub push was made; no branch, tag or remote state changed.
* No release was created or modified.
* No public binary was uploaded.
* No restricted Bible translation was redistributed; the five restricted corpora were
  only read locally for validation, and their rights status is unchanged.
* The private source repository remains private. Root-repository `git status` still
  shows only the 75 pre-existing `design/`/`verse/` deletions and the modified
  `.gitignore`; `native-prototype/` remains gitignored.

## G. Public V1.0.1 build and release gate

Rights basis: the publisher instructed that the licensing position for the five
copyrighted English editions (ESV, NASB, NIV, NKJV, NLT) is settled and that all
eight bundled editions ship in V1.0.1. That instruction is recorded in
`docs/V1_0_1_PUBLICATION_AUTHORIZATION.md`; no named third-party licence
identifier is asserted, and every copyright line is retained in the corpus
metadata, `THIRD_PARTY_NOTICES.md` and `assets/bible/rights/english-editions.md`.
The allowlist (`packaging/public_allowlist.json`) approves all ten corpus files
and excludes none.

| Gate | Result | Evidence |
|---|---|---|
| Allowlist verified | **PASS** | KJV, ASV, Yoruba, Igbo, Hausa, ESV, NASB, NIV, NKJV, NLT staged and packaged; no corpus excluded |
| Corpora in the built bundle | **PASS** | `scripts/verify_release_corpora.py dist/VSL/_internal`: 10/10 files, each 66 books / 1,189 chapters, counts 31,102 / 31,086 / 31,087 / 31,103 / 31,087 / 31,086 / 31,090 / 31,087 / 31,102 / 31,064, byte-identical to the accepted corpora |
| Public PyInstaller bundle | **PASS** | `dist/VSL` 1,706.2 MiB, manifest version 1.0.1, semantic pack present, 13 components verified |
| Installer build | **PASS** | `VSL-Setup-1.0.1-x64.exe` 1,077,206,078 B, SHA-256 `5606e699…cd7120`; Inno compile 705 s |
| Portable build | **PASS** | `VSL-Portable-1.0.1-x64.zip` 1,215,195,887 B, SHA-256 `9f852f99…4aba03`; 3,344 entries |
| Installer clean install and launch | **PASS** | per-user install succeeded (1.7 GB, FileVersion 1.0.1); ten corpora load; reference 0.59 ms, shingle 13.6 ms, semantic 31,078 rows; bundled runtime discovered; uninstalled cleanly |
| Portable clean run | **PASS** | extracted to a path with spaces; no Python, venv or source checkout; reference 0.49 ms, semantic 31,078 rows; no development path strings in the executable or packaged modules |
| NDI in the packaged build | **PASS (one flaky bench check)** | 48 checks, 47 pass. Sender discoverable as `DESKTOP-5E6KMPH (VSL)`, 51 frames submitted / 0 dropped, 1080p verified, crossfade 3/0 dropped, present-to-submit median 33.1 ms. “1280x720 returns after switching back” times out in the bench; the same check fails in the published v1.0.0 build and a direct receiver measured 720p returning in 1.42 s |
| Uninstall while running | **PASS** | uninstaller exit 0 with the installed VSL, its `nemo-speech.exe` and a portable VSL from another directory all running; installed processes and directory gone, portable process survived |
| Uninstaller scoping | **PASS** | path-scoped termination (`{app}\VSL.exe`, `{app}\_internal
untime
emo-speech\*`), never by image name |
| Third-party notices | **PASS** | `THIRD_PARTY_NOTICES.md`, `LICENSE_STATUS.md`, `resources\licenses\` (Qt, NVIDIA, NDI, Gemma, fonts) and `assets/bible/rights/` including `english-editions.md` in both artifacts |

Release gate: **PASSED**. Published as **VSL 1.0.1**:
https://github.com/basster20/verse-listener-releases/releases/tag/v1.0.1

The published assets were verified without a session: both URLs answer 200,
their GitHub server-side SHA-256 digests and sampled byte ranges match the local
builds, `CHECKSUMS.sha256` was downloaded in full and matches, V1.0.0 is
untouched, the private repository is still private and the public repository
holds documentation only. Details in `docs/V1_0_1_RELEASE_MANIFEST.md`.

## Evidence artifacts

| File | Content |
|---|---|
| `snapshots/N1_14_3_pre-acceptance_20261204-183758.tar.gz` | Pre-acceptance snapshot, 15,228,055 B, sha256 `3f7f8658…e5460` (353 members), re-verified unchanged |
| `logs/n1143_acceptance.json` | Startup, Listen, import, translation and NDI measurements from the final desktop run |
| `logs/n1143_shutdown.json` | Four shutdown scenarios and leftover-process checks |
| `logs/n1143_matrix.txt` | Per-edition inventory, references, catalogue rights and diacritics |
| `logs/n1143_environment.json` | Machine, Python, PySide6 and model facts |
| `logs/n1143_pytest.log` | Full-suite output (1,747 / 1,737 / 10 / 0) |
| `scripts/n1143_acceptance_probe.py` | Real-desktop acceptance harness |
| `scripts/n1143_shutdown_probe.py`, `scripts/n1143_shutdown_matrix.py` | Shutdown scenarios |
| `scripts/n1143_startup_failure_probe.py` | Broken-runtime FAILED check |
