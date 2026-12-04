# N-1.11.1 — Multilingual Bible translations and voice-controlled Scripture navigation

**Status:** implemented in VSL. The full test suite and the
automated acceptance audits pass. One fidelity measurement (settings-sheet
height on this 1536×864 work area) remains outside tolerance; it is documented
below and is not presented as a pass.

**No commit or push was made.** `native-prototype/` is ignored by the parent
repository; the unrelated modifications shown by `git status` were already
present and were not touched.

## Outcome

VSL now has:

- one catalogue and one corpus interface for KJV, ASV, WEB, NKJV, NIV, NLT, ESV,
  NASB, Yoruba, Igbo and Hausa;
- KJV and ASV installed from the existing bundled public-domain assets, WEB
  still importable, and the copyrighted/Nigerian editions represented as
  restricted until an authorised file is supplied;
- validated local import with metadata, sidecar provenance, exact canonical
  structure checks, missing-verse reporting and safe removal;
- translation persistence across restarts and fallback to KJV when the active
  translation is removed;
- explicit final-transcript translation and navigation commands that do not
  react to sermon mentions;
- exact verse/chapter navigation, selection history for “go back to the last
  verse”, and continuous reading-follow with pause/resume/stop;
- reading-follow state and controls in the existing Bible browser panel;
- no second Bible database, retrieval service or presentation surface.

## VSL navigation behaviour

Chapter navigation stays inside the current book:

- `prevChapter()` refuses at chapter 1;
- `nextChapter()` reads the book's chapter count and refuses at the final
  chapter;
- a chapter move starts at verse 1.

Verse-level movement deliberately crosses chapters and books so continuous
reading works, including the final book. This is a VSL design decision.

Reading Follow is VSL's own design. It tracks the announced chapter, advances
through verses, completes a range and yields to a manual takeover. It does not
react to ordinary sermon mentions of the word “follow”.

## Translation catalogue and licensing

The catalogue is metadata and capability, not a redistribution claim. No
copyrighted text is downloaded or bundled.

| ID | Edition | Language | Licence/source position | Current state |
|---|---|---|---|---|
| `kjv` | King James Version | English | Public domain; bundled asset | installed |
| `asv` | American Standard Version (1901) | English | Public domain; bundled asset from scrollmapper/bible_databases, aligned to the canonical book order | installed |
| `web` | World English Bible | English | Public domain; operator supplies a validated corpus | importable |
| `nkjv` | New King James Version | English | Copyrighted; publisher licence required | restricted |
| `niv` | New International Version | English | Copyrighted; publisher licence required | restricted |
| `nlt` | New Living Translation | English | Copyrighted; publisher licence required | restricted |
| `esv` | English Standard Version | English | Copyrighted; publisher licence required | restricted |
| `nasb` | New American Standard Bible | English | Copyrighted; publisher licence required | restricted |
| `yoruba` | Yoruba Bible | Yoruba | Licence not established; Nigerian Bible Society/publisher authorisation required | restricted |
| `igbo` | Igbo Bible | Igbo | Licence not established; Nigerian Bible Society/publisher authorisation required | restricted |
| `hausa` | Hausa Bible | Hausa | Licence not established; Nigerian Bible Society/publisher authorisation required | restricted |

The catalogue records proper name, abbreviation, language, licence, source,
attribution and a short note. A restricted edition becomes `installed` only
after the operator imports a file with a valid id; the sidecar metadata replaces
the placeholder licence/source with the operator's recorded values.

KJV has a complete 66-book, 1,189-chapter, 31,102-verse identity. The bundled
ASV has 31,086 verse records: 16 KJV-numbered references are absent in that
edition. They are reported, never filled from KJV.

## Import format and validation

A local corpus is one UTF-8 JSON object:

```json
{
  "id": "yoruba",
  "translation": "yoruba",
  "title": "Authorised Yoruba edition",
  "language": "Yoruba",
  "license": "Licence reference supplied by the operator",
  "source": "Publisher file",
  "attribution": "Required attribution",
  "books": ["Genesis", "Exodus", "..."],
  "verses": [["Genesis", 1, 1, "Verse text"], "..."]
}
```

`install_file()` reads with UTF-8 BOM tolerance and validates before writing
anything. A rejected file is not copied and cannot replace a working
translation.

Checks:

- JSON object and verse rows of exactly `[book, chapter, verse, text]`;
- required metadata: id/title, language, licence/license, source/attribution;
- exactly the 66 canonical books, with no duplicates or unknown names;
- every canonical chapter present, no extra chapters, every chapter starts at
  verse 1;
- integer chapter and positive integer verse; text non-empty;
- no NUL, replacement character or control characters (damaged encoding);
- duplicate verse references reject the whole file;
- extra verse numbers are counted and sampled as versification differences,
  not silently discarded from the report;
- missing canonical verses are counted and sampled, never synthesised;
- more than 5% missing canonical verses rejects a structurally incomplete file.

On success the installer sorts rows into canonical order, writes
`<id>.json` and `<id>.meta.json` via a temporary file plus `os.replace`, then
registers the writable directory with the one corpus loader. The sidecar holds
the operator metadata plus the full validation report. `remove_file()` refuses
the bundled KJV/ASV, deletes the corpus and sidecar, and the workspace falls back
to KJV if the removed translation was active.

The evidence fixture deliberately used the public-domain ASV text with Yoruba
metadata and with Genesis 1:5 removed. This proves metadata, language, import,
missing-verse reporting and non-substitution. It is **not** a Yoruba text and is
not evidence of a licensed Nigerian edition.

## One corpus, one reference identity

`retrieval/translations.py` is the catalogue/installer.
`retrieval/corpus.py` remains the single lazy corpus loader and gained
`language`/`attribution` metadata plus report fields. The workspace still owns
the active translation and rebuilds `RetrievalEngine` on a switch, preserving
the existing retrieval seam.

The active translation is persisted in
`<data-dir>/bible-preferences.json` as `{"translation":"asv"}`. On construction,
a saved translation is used only if it is currently available; otherwise KJV is
the default. Removal of the active translation triggers the existing workspace
refresh path, saves KJV and displays a notice.

No protected semantic resources, book aliases, matrix ordering, labels or
retrieval configuration were modified.

## Voice translation switching

`asr/translation_commands.py` recognises anchored whole-utterance commands such
as:

- “Switch to KJV.”
- “Change translation to NIV.”
- “Show me the Yoruba Bible.”
- “Switch to Igbo.”
- “Use Hausa translation.”
- “Go back to King James.”

Common abbreviations and names resolve through the existing alias table.
Ordinary sermon speech (“The NIV translation says…”, “In Yoruba culture”) does
not match.

`AsrService` handles translation commands only after the adapter marks an event
`final`, before retrieval runs. The adapter's final locking suppresses duplicate
final events. A missing/uninstalled edition returns a notification and leaves
both the active translation and presentation unchanged.

After a successful switch the current canonical reference is looked up in the
new edition. If it exists, it is presented through `presentManualRow`; if it is
absent, the old verse stays on air and the operator is told that the reference
is not present in the new translation. No neighbouring verse or KJV fallback
text is substituted. ASR recognition language is untouched; the command language
and displayed translation are separate.

## Voice navigation grammar

`asr/navigation_commands.py` maps only complete utterances:

| Spoken form | Action |
|---|---|
| “Next verse”, “Read the next verse” | next verse |
| “Previous verse” | previous verse |
| “Go to verse 12”, “Start from verse 1” | exact verse in current chapter |
| “Go to chapter 4” | chapter 4 verse 1 |
| “Next chapter” | next chapter, verse 1 |
| “Previous chapter” | previous chapter, verse 1 |
| “Go back to the last verse”, “Go back” | restore previous explicit selection |
| “Start reading follow” | start follow at current verse |
| “Pause reading” | pause follow |
| “Resume reading” | resume follow |
| “Stop reading” | stop follow |
| “Continue reading” | advance one verse; if stopped, start follow first |

The grammar is anchored with `fullmatch`, so “we are moving to the next
chapter”, “the next verse says…”, “let us read the previous verse again” and
“continue reading from the scroll” are not commands. Numbers may be digits or
English number words (for example “twelve”).

Commands run only for final transcript events and are keyed by
`session:utterance:action:value` in `AsrService`. Partial revisions never reach
the navigation parser, and a repeated final cannot execute twice. The original
transcript text is not rewritten.

## Navigation behaviour

The navigator (`application/navigation.py`) looks up the active corpus directly
and asks `AppController._present_row` to present the exact row. It never stores
verse text or bypasses `PresentationService`.

- **Next verse** moves to the next record in canonical corpus order, crossing a
  chapter and book boundary. At Revelation 22:21 it reports the end and leaves
  the display unchanged.
- **Previous verse** moves one record back, so John 4:1 goes to John 3:36 and
  Genesis 1:1 reports the beginning.
- **Next/previous chapter** stay within the current book, matching catalogued
  VSL bounds, and always target verse 1.
- **Go to verse N** checks the current chapter; an invalid N is reported and the
  display is unchanged. `Corpus.resolve()` (nearest-neighbour) is never used for
  explicit navigation; exact lookup is required.
- **Go back to the last verse** pops the most recent *manually presented*
  reference. Automatic detections and follow advances do not enter the history.
  The current reference is not pushed again while restoring, so repeated back
  commands walk deterministically.

If a reference is absent from the active edition, the navigator reports that
fact and does not present a substitute.

## Reading-follow

State machine: `stopped → active → paused → active → stopped`. `startFollow`
records the start reference and, when the current presentation is a range,
the range end. A final spoken segment with at least three words advances one
verse while `active`; partials, short noise segments and duplicate finals do
not.

- Advances are canonical and in order, crossing chapters/books.
- At the range end the final verse is shown, then follow stops and reports
  “finished”.
- At the end of the Bible follow stops and leaves the last verse displayed.
- `pauseFollow` freezes advancement; `resumeFollow` re-enters active without a
  jump; `stopFollow` clears the end point.
- Manual verse/chapter navigation during follow moves the follow position; the
  next final continues from the newly displayed exact verse.
- Duplicate utterance keys are ignored. The adapter `sequence` is also checked:
  a late segment whose sequence is not newer cannot move the display backwards.
- The speech-paced design advances on final utterances, not by matching ASR text
  to verse text. It is a controlled reading prompter, not forced alignment.

The existing automatic presentation boundary now refuses automatic retrieval
while follow is `active` **or** `paused`. Explicit navigation therefore cannot
be overridden by passive sermon detection. The existing request identity,
eligibility and freshness checks are unchanged.

## UI

`qml/workspaces/BookSearchPanel.qml`:

- the chapter caption row now shows the active language when follow is stopped;
- shows “Reading follow active/paused” with distinct colour;
- adds a compact Follow/Pause/Resume button and a Stop button;
- the existing history icon remains inert as the deep audit contract requires.

`qml/workspaces/BibleBrowser.qml`:

- the footer shows the workspace translation notice (including a missing-verse
  report after a switch) instead of silently looking normal;
- the existing translation selector still displays the active edition and
  language, and book → chapter → verse behaviour is unchanged.

The sample-passage arrows in the Scriptures sidebar retain their existing demo
behaviour. Explicit Scripture navigation is through voice commands and the
Bible browser; this avoids changing the established sample-library contract.

## Tests and evidence

All commands were run from `native-prototype/` with the bundled `.venv` and
offscreen Qt where applicable.

| Check | Result | Evidence |
|---|---|---|
| Full pytest suite | **861 passed, 0 failed** (91.55 s) | terminal run |
| N-1.11.1 focused suite | **54 passed, 0 failed** | `tests/test_n1111_multilingual_navigation.py` |
| UI walkthrough `--audit` | **75 passed, 0 failed** | `bench_out/n1111_multilingual_navigation/audit/` |
| Deep interactive audit `--audit-deep` | **142 passed, 0 failed** | `.../audit_deep/` |
| Persistence create / verify | **22/0** and **16/0** | `.../persist/`, `persist_*.log` |
| Reliability | **49 passed, 0 failed** | `.../reliability/` |
| NDI verification | **47 checks, 0 failures** | `.../ndi_verify/` |
| Retrieval benchmark | completed | `.../retrieval/retrieval.json` |
| Fidelity | **25/26**, one failure | `.../fidelity.log` |
| Evidence runner | **11/11 navigation steps**, ASR boundary preserved, duplicate suppressed | `.../evidence.json` |

Focused coverage includes every installed translation’s metadata/lookup path,
missing-verse behaviour, duplicate and damaged-import rejection, persistence,
removal fallback, chapter and book boundaries, invalid verse rejection, history,
all command forms, sermon negatives, partial/final ASR separation, follow
pause/resume/stop, multi-chapter follow, range end, end of Bible, manual
navigation during follow and automatic-presentation blocking.

Measured on this machine:

- next-verse present: **0.309 ms mean** over 200 iterations;
- navigation command parse: **0.019 ms mean** over 10,000 iterations;
- retrieval benchmark still completes with the existing reference/shingle paths.

### Fidelity limitation (not a pass)

`--fidelity` reported **25/26**:

```
settings_sheet.height [design_spec §13 sheet 1366x843]:
drift beyond tolerance — measured 780, expected 843 (tolerance ±2)
```

The settings sheet is outside this phase's changed files, and the captured
environment is 1539×844 rather than the 1536×864 design reference. The failure is
left visible rather than adjusting the tolerance or the measurement. All other
fidelity checks passed.

## Files changed

- `src/vsl/retrieval/translations.py` — catalogue, metadata, validation,
  atomic install, sidecar, safe removal, metadata display.
- `src/vsl/retrieval/corpus.py` — language/attribution metadata and report.
- `src/vsl/application/workspace.py` — translation preference, language,
  notice, unavailable-switch message, fallback to KJV.
- `src/vsl/asr/translation_commands.py` — “go back to King James” pattern.
- `src/vsl/asr/navigation_commands.py` — **new** anchored navigation grammar.
- `src/vsl/asr/service.py` — final-only navigation dispatch, follow hook,
  command deduplication.
- `src/vsl/application/navigation.py` — **new** exact navigator, history,
  follow state machine, stale/duplicate protection.
- `src/vsl/application/app.py` — wiring, callbacks, automatic-presentation
  guard, follow slots, navigation property.
- `qml/workspaces/BookSearchPanel.qml` — follow status/controls and language.
- `qml/workspaces/BibleBrowser.qml` — translation notice in the footer.
- `tests/test_n1111_multilingual_navigation.py` — **new** 54-test acceptance
  suite.
- `bench_out/n1111_multilingual_navigation/run_n1111.py` — evidence runner.
- `docs/N1_11_1_MULTILINGUAL_BIBLE_AND_VOICE_NAVIGATION.md` — this report.

## Outstanding limitations

1. **No copyrighted or unverified Nigerian text is bundled.** NKJV, NIV, NLT,
   ESV, NASB, Yoruba, Igbo and Hausa require an authorised local import. The
   catalogue is capability and provenance, not a redistribution licence.
2. **ASV is not verse-identical to KJV.** Sixteen KJV-numbered references are
   absent; the UI/voice path reports them and does not substitute.
3. **Reading-follow is speech-paced, not ASR-to-verse alignment.** Any final
   segment of three or more words advances one verse while active. This is the
   documented design choice for sermon reading, not word-level tracking.
4. **Range end is derived from the displayed reference**, for example
   `John 3:16-18`; there is no separate “read through verse 18” voice command.
5. **No Nemotron inference was run.** The existing ASR service, adapter, VAD,
   transcript locking, retrieval arbitration and NDI output are preserved; the
   navigation/AI boundary was tested with production event shapes and a fake
   listener. Nemotron 3.5 remains the active model.
6. **Fidelity settings-sheet height** remains one check outside tolerance as
   described above.
7. The sample-passage arrows remain the existing demo controls; the new
   navigator is used by voice and the Bible browser rather than replacing that
   established sample-library interaction.
