# N-1.12.2 — Natural voice-controlled Bible calling

Status: independently revalidated through the production resolver and
navigation controller on 2026-12-02. The required valid references reach the
canonical corpus and the selected presentation; the dedicated suite is 246
passing tests. One real edge-case defect was found and fixed: an unmatched
`line`/`verse` marker after a valid chapter used to degrade to chapter-only
navigation. ASR model, runtime and `rnnt_right_context=1` are unchanged.

---

## A. Audit findings

### The real path from speech to a changed verse

```
Nemotron WebSocket event
  → vsl.asr.adapter.TranscriptAdapter.ingest        (session / utterance / revision)
  → vsl.asr.service.AsrService._handle_raw          (final-only boundary)
      → vsl.asr.navigation_commands.parse_command   (one explicit command parser)
      → vsl.application.app.AppController._on_navigation_command
          → vsl.application.navigation.ScriptureNavigation
              → workspace.bibleRowForReference → PresentationService
```

The passive/reference path is separate and unchanged:

```
final transcript
  → vsl.asr.policy.Policy.decide
  → workspace.runRetrieval → vsl.retrieval.dispatch
      → vsl.retrieval.reference.classify_reference / resolve_reference
```

### Files that are authoritative

| Responsibility | File | Notes |
|---|---|---|
| Canonical books, order, aliases | `src/vsl/retrieval/book_names.py` | 66 books, catalogued alias table + declared additions |
| One reference resolver | `src/vsl/retrieval/reference.py` | `classify_reference`, `resolve_reference`, `normalise_reference_text` |
| One spoken-number parser | `src/vsl/retrieval/reference.py` → `expand_number_words` | catalogued frontend `rv` |
| One voice-command parser | `src/vsl/asr/navigation_commands.py` | anchored whole-utterance grammar |
| One navigation controller | `src/vsl/application/navigation.py` | `goToBook`, `goToChapter`, `goToVerse`, `goToBareNumber`, `goToReference`, history, follow |
| Transcript identities / dedupe | `src/vsl/asr/adapter.py`, `src/vsl/asr/service.py` | adapter supplies session/utterance/revision/sequence |
| Corpus validation | `src/vsl/retrieval/corpus.py` | `chapters()`, `verses_in()`, `verse()` |

### What already worked (verified before changing anything)

- Book-only commands for all 66 canonical names and their aliases
  (`Open John`, `Go to First Corinthians`, `Take me to Second Timothy`).
- Chapter-only and verse-only commands with the selected book/chapter
  (`Go to chapter 7`, `Verse seven`).
- Bare numbers in an open chapter (`7`), with the startup-placeholder guard.
- Complete references (`John 3 verse 16`, `John chapter 3 verse 16`,
  `John 3:16`, `Romans chapter 8`), including `vs`/`v` and
  `Genesis 24 start from verse 33`.
- Numbered books through the catalogued alias table (`first samuel`,
  `1st samuel`, `1 samuel`, `ii samuel`).
- Digit-by-digit chapters of **three** spoken digits (`Psalm one one two` →
  Psalms 112) through the catalogued digit-run rule.
- Duplicate-final suppression (`session:utterance:action:value` key) and the
  final-only execution boundary.

### What did not work (the gaps this change closes)

| Gap | Observed before | Cause |
|---|---|---|
| "Show First Corinthians 13 verse 4" | no command | `show` missing from the reference-prefix verb list |
| "Give me verse 7" | no command | `give me` missing from the verse-verb list |
| `line` as verse | `John 3 line 16` → John 3 | `line` not in the verse markers |
| `Sam 23`, `Samuel 23` | ambiguous (1/2 Samuel tie) | no deterministic classifier |
| `First Sam`, `Second Sam` | resolved only by fuzzy scoring | no explicit ordinal+Sam aliases |
| `Psalm two two` | Psalms 2:2 | no two-digit spoken chapter rule |
| `Isaiah four zero` | invalid `Isaiah 4:0` | same |
| `Psalm one one nine one` | invalid `Psalms 1191` | digit run was never split |
| `Psalm one two one two` | invalid `Psalms 1212` | same |
| `Psalm one zero three five` | invalid `Psalms 1035` | same |
| Duplicate navigation key | did not include the reference | two different references in one utterance id would collide |

### Preserved behaviour

- One catalog, one identity system, one resolver, one number parser, one
  command parser, one navigation controller. No new engine or service.
- The raw transcript is never rewritten. `Reference.raw_input` and the
  adapter's `text` keep exactly what was said.
- Passive reference detection keeps its own Auto/Manual policy; the command
  path never consults those modes.
- Invalid references keep the current display; nothing is redirected to
  Genesis or clamped to a neighbouring verse.
- `rnnt_right_context=1`, Nemotron 0.6B, Q8_0, the runtime, capture, NDI and
  presentation output are untouched.

### Integration point

All new grammar lives in the two modules that already own the responsibility:

1. `reference.normalise_reference_text` / `expand_number_words` — number
   markers and number-group boundaries.
2. `reference._from_match_attempt` — book identity (the Samuel/Psalms
   classifier) and the two-digit chapter reconciliation, after the book is
   resolved and before canonical validation.
3. `navigation_commands` — the command verbs and the book-only fallback.

No new parsing framework was introduced.

---

## B. Implementation summary

### Natural book-only navigation

`navigation_commands` already routed a verb + unresolved book name to
`canonical()` and emitted `go_to_book`. The 66-book test now runs every
canonical name through `Open`, `Go to` and `Turn to`. `go_to_book` uses the
existing `ScriptureNavigation.goToBook`, which opens chapter 1 verse 1 of that
book — the established landing behaviour, never Genesis.

### Chapter-only and verse-only navigation

Unchanged grammar, extended verbs: `give me verse N` and `show verse N` now
match the same `go_to_verse` action. Context comes from
`ScriptureNavigation.currentReference`, so a chapter command needs a selected
book and a verse command needs an open chapter. With no context the command is
unhandled and the presentation does not move.

### Bare numbers in an open chapter

`7`, `8`, `9`, `10` parse to `go_to_bare_number`; `goToBareNumber` requires a
current chapter and delegates to `goToVerse`, which validates against the
corpus. The startup placeholder still blocks a bare verse before the operator
has opened a chapter.

### Complete references and "start from verse"

The existing `_REFERENCE` grammar and `_START_FROM_TAIL` were kept. `show` was
added to the leading verbs, and `start at` / `begin at` were added to the
trailing form. The parser resolves the reference with the same
`classify_reference` used by passive detection.

### Samuel / Psalms ordinal disambiguation

`book_names.samuel_psalms(text)` is a deterministic classifier over the last
word (`samuel`/`sam`) and the word before it:

| Preceding word | Result |
|---|---|
| `first`, `1st`, `one`, `1`, `i` | 1 Samuel |
| `second`, `2nd`, `two`, `2`, `ii` | 2 Samuel |
| nothing (or `the`, `book`, `of`, `to`, `a`, `and`) | Psalms (agreed fallback) |
| any other word (`third`, `my`, …) | blocked — no fallback, no shorter retry |

It runs only inside an already-matched Bible reference (a chapter number is
present), so "The first thing Samuel did was…" never reaches it. `Psalm` and
`Psalms` never match the classifier at all.

Explicit ordinals are also real aliases now (`first sam`, `second sam`,
`1st sam`, `2nd sam`, `one sam`, `two sam`, and the `samuel` spellings), so a
book-only call resolves exactly instead of relying on the fuzzy scorer. Bare
`sam`/`samuel` are deliberately **not** aliases; `Open Sam` takes the fallback
through the command parser only.

### "Line" as a verse indicator

`line` and `lines` joined the English verse markers. Every verse marker is
consumed only when a number follows it (`line 16` → `:16`); an unmatched marker
is left in the normalised text so the reference cannot form. The closeout found
that the older normaliser removed an unmatched `verse` word, and `line` could
still leave a chapter-only match: `Open John 3 line` opened John 3. The
resolver now rejects any normalised reference containing an unmatched verse
marker, covering `line`, `lines`, `verse`, `verses`, `versus`, `vs` and `v`.
"the line was long", "the line of David" and "Open John 3 line" are all
ordinary or rejected, never navigation.

### Digit-by-digit chapters

The catalogued `expand_number_words` digit-run rule is extended, not replaced:

- A run of three or more digit tokens after a book word still collapses
  (`one one two` → `112`), **capped at three digits**. No canonical book has a
  three-digit chapter, so `one one nine one` becomes `119 1` (chapter 119,
  verse 1), never chapter 1191.
- A tens word plus a unit after `one` is one group: `one twenty three` →
  `123`, not `120 3`; `one forty five eighteen` → `145 18`.
- A two-word spoken pair is reconciled after the book is known
  (`_reconcile_spoken_chapter_pair`): if the concatenated chapter exists in
  that book it is the chapter (`Psalm two two` → Psalms 22, `Isaiah four zero`
  → Isaiah 40, `Genesis five zero` → Genesis 50); otherwise the ordinary
  chapter/verse reading is kept (`John six six` → John 6:6, because John has
  no chapter 66).
- A pair beginning with `one` stays a compact 1:N reference (`John one one` →
  John 1:1) unless it names a round chapter (`Psalm one zero` → 10).
- Explicit `chapter`/`verse`/`line` markers disable the two-digit reading
  (`Psalm chapter 2 verse 2` → 2:2, not 22).

`number_groups(text)` exposes the interpreted value and the exact tokens that
produced it, using the same expansion the parser runs.

### Following number is the verse

Once a group is a complete chapter, the next distinct group is the verse:
`Psalm one zero three five` → Psalms 103:5, `Psalm one one nine one` →
Psalms 119:1, `Psalm one two one two` → Psalms 121:2. Explicit markers take
precedence.

A command that names a second reference after `and`, `then`, `also` or `plus`
is rejected as one ambiguous request. The guard lives in the authoritative
reference resolver, so it applies to both the command path and passive
auto-retrieval; neither presents the first reference and silently drops the
rest. It examines only the unmatched suffix of a match: a conjunction before
the one valid reference is ordinary speech, and a conjunction between a
chapter and its verse marker is the chapter-verse link. Thus `Open John
chapter 3 and verse 16` resolves to John 3:16, while `Open John 3 verse 16 and
Romans 8 verse 28`, `Open Genesis 1 and Exodus 2` and `Open Psalm 23 and 24`
produce no resolution. This is one navigation action or none, never a
multi-action sequence.

### Canonical validation and failure handling

`_validate_parsed_reference` is unchanged and remains the only authority. It
rejects a chapter or verse that the corpus does not contain, with the last
verse in the reason. The command parser returns `None` for a rejected
reference, and `_on_navigation_command` returns `False`; the current
presentation stays. Nothing is remapped to Genesis or verse 1.

### Transcript revisions and duplicate prevention

The final-only boundary is unchanged. The dedupe key now includes the
reference and book (`session:utterance:action:value:reference:book`), so two
different references can never collide on one utterance id while a repeated
final of the same command still executes once. The adapter's sequence and
revision rules reject stale segments.

---

## C. Changed files

| File | Change |
|---|---|
| `src/vsl/retrieval/reference.py` | `line`/`lines` verse markers; `chapters`; sentence-punctuation trim; digit-run cap at three plus `number_groups()`; Samuel/Psalms classifier hook; two-digit chapter reconciliation; originals preserved in `Reference.raw_input`. Review fixes: a tens word plus a unit after `one` stays one group (`one twenty three` → `123`); a leading `the` before a numbered book and dotted forms such as `1.samuel` resolve correctly; a book-equivalence table is re-exported from `book_names` instead of kept as a second copy. Closeout fixes: an unmatched verse marker (`line`, `verse`, `vs`, …) rejects the reference instead of degrading to chapter-only navigation; a conjoined second reference after the matched reference (`and`/`then`/`also`/`plus` followed by a number) is rejected so neither commands nor passive auto-retrieval truncate it; and a conjunction between a chapter and its verse marker (`John 3 and verse 16`) is normalized as the single chapter-verse link. |
| `src/vsl/retrieval/book_names.py` | `samuel_psalms()` deterministic classifier (with a cheap name guard) that reads the ordinal across `book of`; explicit ordinal+Sam aliases; no bare `sam`/`samuel` alias. Duplicate alias declarations and the second alias-table load were removed. |
| `src/vsl/asr/navigation_commands.py` | `show` added to reference verbs; `give me` added to verse verbs; `line`/`lines` and `start at`/`begin at` in the start-from tail; bare Sam/Samuel book fallback; chapter grammar accepts spoken digit groups (`chapter one one two`). The command parser delegates multi-reference rejection to `reference.py`; it has no duplicate ambiguity rule. |
| `src/vsl/asr/service.py` | Dedupe key now includes the resolved reference and book. |
| `tests/test_n1122_natural_bible_calling.py` | Production-path suite (66 books, context commands, full references, Samuel/Psalms, line, digits, precedence, false positives, duplicates, boundaries). Closeout adds the required end-to-end positives with displayed text, invalid-reference display retention, translation integration, dedupe lifecycle, unmatched/multiple-reference regressions, and over-rejection coverage for chapters joined to their verse markers, `book of Samuel` ordinals, dotted numbered books, and tens+unit chapters. 261 pass. |
| `bench_out/natural_bible_calling/parse_evidence.py`, `parse_evidence.txt` | Reproducible transcript → tokens → groups → intent → canonical evidence. |

No ASR, presentation, NDI, capture, retrieval-semantic or translation file was
modified.

---

## D. Real parsing evidence

Full output: `bench_out/natural_bible_calling/parse_evidence.txt`.
`normalised` is the parser-facing form; the transcript itself is untouched.

### 1. `Open John.`

- groups: none
- intent: `go_to_book`, book `John`
- resolver: ordinary (correctly not a reference)
- result: book opened through `goToBook`; presentation `John 1:1`

### 2. `Go to chapter 7.`

- normalised: `7`
- intent: `go_to_chapter`, value 7
- resolver: ordinary
- result: `John 7:1` when John is selected; unhandled with no selected book

### 3. `Verse seven.`

- normalised: `7`
- groups: `['seven'] -> 7 (number_word)`
- intent: `go_to_verse`, value 7
- result: `John 7:7` when John 7 is open; unhandled with no chapter

### 4. `Open Psalm one one two.`

- groups: `['one','one','two'] -> 112 (spoken_digits)`
- intent: `go_to_reference`, reference `Psalms 112`
- status: valid
- canonical: `Psalms 112`

### 5. `Open Psalm one one two twenty nine.`

- normalised: `psalm 112 29`
- groups: `['one','one','two'] -> 112 (spoken_digits)`;
  `['twenty','nine'] -> 29 (cardinal)`
- structural parse: `Psalms 112:29`
- status: **invalid** — `verse 29 is not in Psalms 112 (last verse is 10)`
- intent: none (rejected, not remapped)

The structure is exactly the requested chapter group + following verse group.
Canonical KJV has only 10 verses in Psalm 112, so the reference is rejected
rather than silently substituted. A valid equivalent is
`Open Psalm one zero three twenty two` → Psalms 103:22.

### 6. `Psalm 106 line 29.`

- normalised: `psalm 106:29`
- groups: `['106'] -> 106`; `['29'] -> 29`
- intent: none (no command verb — this is a passive reference)
- status: valid; canonical `Psalms 106:29`
- command form `Open Psalm 106 line 29.` → `go_to_reference`, `Psalms 106:29`

### 7. `Open John 3 line 16.`

- normalised: `john 3:16`
- groups: `['3'] -> 3`; `['16'] -> 16`
- intent: `go_to_reference`, `John 3:16`
- status: valid; canonical `John 3:16`

### 8. `Open First Samuel 17 line 45.`

- normalised: `1 samuel 17:45`
- groups: `['First'] -> 1`; `['17'] -> 17`; `['45'] -> 45`
- intent: `go_to_reference`, `1 Samuel 17:45`
- status: valid; canonical `1 Samuel 17:45`

### 9. `Open Second Samuel 7 verse 12.`

- normalised: `2 samuel 7:12`
- groups: `['Second'] -> 2`; `['7'] -> 7`; `['12'] -> 12`
- intent: `go_to_reference`, `2 Samuel 7:12`
- status: valid; canonical `2 Samuel 7:12`

### 10. `Give me Genesis 23 start from verse 33.`

- normalised (passive form): `give me genesis 23 start from:33`
- structural intent of the command tail: `Genesis 23:33`
- status: **invalid** — Genesis 23 has 20 verses
- intent: none (rejected)
- valid equivalent: `Give me Genesis 24 start from verse 33.` →
  `Genesis 24:33`

### 11. `Psalm 1 verse 12.`

- normalised: `psalm 1:12`
- groups: `['1'] -> 1`; `['12'] -> 12`
- structural parse: `Psalms 1:12` — the explicit verse marker keeps the digits
  apart, so it is **not** `Psalms 112`
- status: invalid (Psalm 1 has 6 verses)
- canonical precedence proven at the structural level; rejection is correct

### Correctly rejected as ordinary speech

| Transcript | Command | Resolver |
|---|---|---|
| `John was talking about faith.` | none | ordinary |
| `The first thing Samuel did was...` | none | not valid |
| `He was seven years old.` | none | ordinary |
| `We read this in the third chapter.` | none | not valid |
| `I want you to remember Psalm 23.` | none | ordinary |
| `There were twelve people.` | none | ordinary |
| `the line was long` | none | ordinary |
| `third samuel 3` | none | not valid (fallback blocked) |

### Other verified resolutions

| Transcript | Canonical |
|---|---|
| `Show First Corinthians 13 verse 4.` | 1 Corinthians 13:4 |
| `Open Exodus 12 vs 3.` | Exodus 12:3 |
| `Open Sam.` | Psalms (book call, agreed fallback) |
| `Sam 23` / `Samuel 23` | Psalms 23 |
| `First Sam 17` / `1 Sam 17` / `One Samuel 17` | 1 Samuel 17 |
| `Second Sam 7` / `2 Sam 7` / `Two Samuel 7` | 2 Samuel 7 |
| `Psalm one one nine one` | Psalms 119:1 |
| `Psalm one two one two` | Psalms 121:2 |
| `Psalm four zero` | Psalms 40 |
| `Isaiah four zero` | Isaiah 40 |
| `Matthew two eight` | Matthew 28 |
| `Genesis five zero` | Genesis 50 |
| `Revelation two two` | Revelation 22 |

### Independent closeout: required positives through the real controller

The closeout sent each utterance through `parse_command`, then
`AppController._on_navigation_command`, then `ScriptureNavigation.goToReference`
and `PresentationService`. It does not stop at the parser object.

| Spoken command | Parsed | Presentation | Displayed text |
|---|---|---|---|
| Open Psalm one one nine twenty nine | Psalms 119:29 | Psalms 119:29 | present |
| Open Psalm one one nine one | Psalms 119:1 | Psalms 119:1 | present |
| Open First Samuel seventeen line forty five | 1 Samuel 17:45 | 1 Samuel 17:45 | present |
| Open Second Samuel seven verse twelve | 2 Samuel 7:12 | 2 Samuel 7:12 | present |
| Show First Corinthians thirteen verse four | 1 Corinthians 13:4 | 1 Corinthians 13:4 | present |
| Open John three line sixteen | John 3:16 | John 3:16 | present |
| Give me Genesis one verse one | Genesis 1:1 | Genesis 1:1 | present |

For every row, the workspace's `bibleRowForReference` returned the same exact
reference and the same text as `PresentationService`, and the translation was
KJV. The browser's own selection is deliberately not moved by voice navigation
(an existing tested behaviour); the shared presentation is the authoritative
displayed result. A Yoruba-selected run of `Open John three line sixteen` also
presented John 3:16 with the Yoruba text and `translation=yoruba`.

Bare `John 3:16` and `John chapter 3 verse 16` are references without a command
verb, so `parse_command` returns `None`; the passive retrieval path presents
them automatically in the default auto mode. They are not counted as command
parser positives.

---

## E. Test evidence

### Commands run

```bash
cd native-prototype
export PYTHONPATH=src PYTHONIOENCODING=utf-8
export QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software
./.venv/Scripts/python.exe -m pytest \
  tests/test_n1122_natural_bible_calling.py -o addopts="" -q --tb=short
./.venv/Scripts/python.exe -m pytest -o addopts="" --tb=short \
  --junitxml=bench_out/natural_bible_calling/junit_final3.xml   # full suite
./.venv/Scripts/python.exe bench_out/natural_bible_calling/performance_probe.py
./.venv/Scripts/python.exe bench_out/natural_bible_calling/compare_failures.py
```

### Results

Closeout runs on 2026-12-02:

- Dedicated suite: **246 passed, 0 failed, 0 skipped** at closeout; **250 passed** after the over-rejection review; **261 passed** after the digit/Samuel review (all 0 failures, 0 skips).
- Full suite, run 1 after the unmatched-marker fix but before the final test
  additions: **1352 tests — 1316 passed, 11 failed, 25 skipped, 0 errors**.
- Final full suite (`bench_out/natural_bible_calling/junit_final3.xml`):
  **1386 tests — 1350 passed, 11 failed, 25 skipped, 0 errors**, 240.5 s.
- The 11 failures are the identical set in the pre-change baseline
  (`bench_out/nemotron_right_context/pytest_full.log`): 4 in
  `test_retrieval_book_aliases.py`, 3 in `test_retrieval_n194_corrections.py`,
  and 4 in `test_retrieval_n196_boundaries.py`. A sorted comparison of the
  baseline and current failure names is empty.
- `tests/test_qml_loads.py::test_output_window_loads_and_follows_channel_mode`
  passed in all five closeout full-suite runs, 5/5 isolated fresh-process runs
  and 5/5 full-module runs. The pre-closeout N-1.12.2 run recorded one failure
  with `assert '#2d1910' == '#2d1810'` (a one-channel offscreen pixel
  difference at the background probe), which is visual-capture rounding/timing,
  not parser or navigation state. Across the six full-suite runs including the
  prior N-1.12.2 run it failed once (1/6); it was not reproduced in 15 closeout
  executions (5 full-suite, 5 isolated and 5 full-module runs). It is classified
  as flaky, not introduced by this change.

Historical pre-closeout result (kept for traceability): 205 dedicated tests
passing; full suite **1333 tests — 1296 passed, 12 failed, 25 skipped** in
132.6 s. Of those 12, 11 were the same baseline failures and the 12th was the
Qt pixel test above.

### Pre-existing failures (not caused by this change)

They fail because the semantic path returns `text` instead of `semantic` on
this machine (no semantic resources / environment), and because
`assets/bible/book_aliases.json` has 269 catalogued entries while an older
inventory test pins 262. Both were failing before the first edit in this task
and were reproduced on the untouched code.

### Compilation and static checks

```bash
python -m py_compile src/vsl/retrieval/reference.py \
  src/vsl/retrieval/book_names.py src/vsl/asr/navigation_commands.py \
  src/vsl/asr/service.py
```

clean, exit 0.

---

## F. Performance

Measured in the closeout on the development machine (Python 3.13, warm
process, 5,000 calls per case, full parser, after the final multi-reference
guard). Three consecutive runs gave medians within about 0.02 ms; the last run
is shown:

| Operation | Median | P95 | Maximum |
|---|---:|---:|---:|
| Valid full reference (`Open John 3 verse 16`) | 0.6358 ms | 0.7137 ms | 2.6080 ms |
| Digit-by-digit reference (`Open Psalm one one nine twenty nine`) | 0.9219 ms | 1.0165 ms | 1.6974 ms |
| Invalid reference (`Open Psalm 112 verse 29`) | 0.8746 ms | 0.9868 ms | 1.6755 ms |
| Ordinary speech (`Samuel was a faithful servant of God.`) | 0.0313 ms | 0.0325 ms | 0.1311 ms |
| Samuel ordinal reference (`Open First Samuel seventeen line forty five`) | 0.7091 ms | 0.7949 ms | 2.0506 ms |

The maxima are scheduler outliers; the P95 is the meaningful production
figure. The Samuel classifier's two-word guard keeps non-Samuel references
cheap; the remaining resolver cost is the existing corpus lookup that proves
the chapter and verse exist.

The conjoined-reference guard is one regex search over only the unmatched
suffix of a binary fallback; anchored full-match queries cannot truncate a
second reference and do not run it. The search measured 0.5–1.5 µs in
isolation, below the table's run-to-run variation.

The parser runs once per **final** utterance, not per audio frame or per
partial. Against a first partial of ~450 ms and a final several hundred ms
later, this is negligible. It is pure CPU, local, deterministic: no network,
no model, no embeddings, no background service, no disk access (the corpus and
alias tables are already in memory), and no artificial wait before
navigation. The Samuel classifier's guard means non-Samuel references pay no
accent-folding cost.

---

## G. Remaining limitations

1. **Canonically impossible examples from the brief.** `Psalms 112:29`,
   `Psalms 1:12` and `Genesis 23:33` do not exist in the KJV corpus (Psalm 112
   has 10 verses, Psalm 1 has 6, Genesis 23 has 20). The structural parse
   produces exactly those references (the start-from path composes
   `Genesis 23:33` before validating it), then canonical validation rejects
   them. They are not remapped, because the brief also requires validation
   against the real chapter/verse counts. Valid equivalents are
   `Psalm one zero three twenty two`, `Psalm 11 verse 2` and
   `Genesis 24 start from verse 33`.
2. **Two spoken digits beginning with "one".** `John one one` is read as
   John 1:1, not chapter 11, because that is overwhelmingly the intended
   reference; `Psalm one zero` is read as chapter 10. Say `chapter eleven` for
   chapter 11.
3. **`Psalm two two` vs `Psalm 2:2`.** Spoken unit pairs become a two-digit
   chapter when that chapter exists in the book. Use `Psalm chapter 2 verse 2`
   or `Psalm 2:2` when the chapter/verse reading is meant.
4. **Bare Sam/Samuel outside a reference.** `Open Sam` uses the agreed Psalms
   fallback; `Samuel` in ordinary prose is not a command. `third samuel` and
   `my samuel` are blocked rather than guessed.
5. **Nigerian-accented real speech** was not recorded for this task. All tests
   use text transcripts; the ASR model and capture path are untouched, so
   recognition accuracy is whatever the existing Nemotron configuration
   produces.
6. **Line as a verse marker in prose.** "the first line of the song" is not a
   reference because no book + chapter frame is present. A phrase that does
   contain a book, a chapter and "line <number>" is treated as a reference by
   design. A book and chapter followed by `line`/`verse` with no number is
   rejected; it no longer becomes chapter-only navigation.
7. **A multi-digit verse spoken as separate digits.** The supported verse
   forms are conventional cardinals (`twenty nine`, `eighteen`) or numeric
   tokens. `Open Psalm 112 verse one one` is rejected (the trailing digit is
   not silently dropped to present verse 1); say `verse eleven`. The chapter
   side tolerates digit-by-digit speech because it has a bounded three-digit
   ceiling and the corpus to validate it.
8. **Multiple references in one command.** A conjoined second reference
   (`... and Romans 8 ...`, `... and 24`) is rejected rather than executing
   the first and dropping the rest. Spoken navigation is deliberately one
   reference per utterance.
9. **Browser selection is separate from voice presentation.** Voice
   navigation updates `ScriptureNavigation` and the shared
   `PresentationService`; it does not move the Bible browser's own selection.
   This is the existing tested behaviour, not a display fallback.
