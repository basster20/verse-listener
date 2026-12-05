# N-1.14.4 — Voice-controlled Bible translation recognition and switching

Acceptance report for the eight bundled editions. All numbers below were
measured on the repository checkout on Windows 11 x64 with the project venv; the
ASR model was **not** started and no microphone was used.

## 1. Architecture changes

Translation selection remains one path through the existing registry and the
existing final-transcript boundary. Nothing was duplicated:

| Layer | File | Change |
|---|---|---|
| Registry / name resolver | `src/vsl/retrieval/translations.py` | Added the missing short aliases, an explicit ASR-variant table (`VARIANTS`), and `resolve_spoken()` returning `Resolution(translation, method, matched, confidence, candidates)`. Canonical names and catalogue abbreviations are now matched explicitly, and fuzzy matching is last, bounded and ambiguity-aware. `resolve_name()` delegates to it, so every existing caller kept working. |
| Command intent | `src/vsl/asr/translation_commands.py` | Extended the anchored grammar (`select/choose/pick`, `make it`, `change am/bible/translation to`, `put the bible for`, `bring`, `I want`, `go to`, plus the existing switch/use/give/open/let's forms). Added combined-utterance splitting (`and`, `then`, comma) that only accepts a reference half containing a number, and carries it as `remainder`. Commands now report `method`, `alias`, `confidence`, `candidates`, `ambiguous`, `remainder` and the original `spoken` text. Reference-suffix forms (`... in King James Version`, `John 3:16 KJV`) return the reference body so it is retrieved from the new edition. |
| ASR boundary | `src/vsl/asr/service.py` | When a command carries a `remainder`, only that remainder is parsed as navigation, and it is parsed **before** retrieval. Translation commands from both the final path and the stable-partial path are stamped with the `navigationGeneration` the utterance was produced against. Custom-command registration allows a custom switch whose declared edition equals the built-in result (no ambiguous path). Diagnostics gained resolution method, alias, confidence, candidates, ambiguity and remainder length. |
| Application controller | `src/vsl/application/app.py` | Confirmation uses catalogue display names (`Yoruba Bible selected · John 3:16`); an already-active edition is not re-presented; ambiguous matches ask `Did you mean … or …?` and change nothing; stale queued commands are consumed with `Voice translation ignored: a newer operator action is authoritative`; the manual translation selector advances the navigation generation so queued ASR finals cannot override it; diagnostics record before/after edition, presentation edition, reference and reason. |

Matching priority is exactly the required order: canonical name → abbreviation →
alias → normalized phrase → validated ASR variant → unambiguous fuzzy match.
Fuzzy matching is limited to edition-name-sized input (≤ 4 words, no digits,
≤ 40 characters), needs 0.88 similarity and a 0.06 margin over the best different
edition; otherwise the result is ambiguity, not a guess.

`Yuba` is not a global substitution. It is a registered ASR variant resolved only
when an utterance is already a translation-selection command. Sermon transcripts
are never rewritten: the original transcript stays in the transcript panel and in
the final event, and only the parsed decision carries the canonical id.

## 2. Translation aliases added

Added to `ALIASES` (exact short forms the previous table lacked):

- `av`, `authorized king james` → `kjv`
- `new international` → `niv`
- `new living` → `nlt`
- `english standard` → `esv`
- `new american standard` → `nasb`

Added to the new ASR-variant table (resolved with method `variant`, not alias):

- `yuba`, `yuba bible`, `yuba version`, `yorooba`, `youruba`, `yoroba`
  → `yoruba`

Other near-miss spellings (`King Jamez`, `New King Jame`, `new international
verson`) are left to the bounded fuzzy matcher rather than stored one by one.

Existing aliases (`King James`, `New King James`, `Authorized Version`,
`Yoruba Bible`, `Igbo Bible`, `OYCB`, `BIUO`, …) were kept unchanged. No new
translation ids and no second registry were created.

## 3. Full-name recognition results

Eight of eight canonical names resolve by the canonical method (confidence 1.0)
and switch the workspace, selector and presentation:

| Spoken | Resolved |
|---|---|
| King James Version | `kjv` |
| New King James Version | `nkjv` |
| New International Version | `niv` |
| New Living Translation | `nlt` |
| English Standard Version | `esv` |
| New American Standard Bible | `nasb` |
| Yoruba Bible | `yoruba` |
| Igbo Bible | `igbo` |

Automated: 16 tests (8 resolver + 8 end-to-end switch), all passed.

## 4. Abbreviation recognition results

`KJV`, `NKJV`, `NIV`, `NLT`, `ESV`, `NASB` resolve by the abbreviation method,
including spaced ASR spellings (`K J V`, `N K J V`) and punctuation variants
(`K.J.V.`). Automated: 12 tests, all passed.

## 5. Yoruba / Yuba results

| Spoken | Result | Method |
|---|---|---|
| Yoruba | `yoruba` | alias |
| Yoruba Bible | `yoruba` | canonical |
| Yuba | `yoruba` | variant |
| Yuba Bible | `yoruba` | variant |
| Yuba. / YUBA BIBLE / yuba bible please | `yoruba` | variant |
| Yorooba / Youruba / Yoroba | `yoruba` | variant |

Display name is always `Yoruba Bible`; `translations.display_name("yoruba")`
cannot return `Yuba`. Automated: 5 Yuba-specific tests plus the alias-table
tests, all passed.

## 6. Nigerian-English variation results

All 16 listed command constructions resolve to the intended edition, including
`Make it King James Version.`, `Change am to Yoruba.`,
`Put the Bible for New King James.`, `Bring Yoruba Bible.`,
`Use Igbo version.` and `Go to Yoruba Bible.` Case, punctuation, repeated
spaces, trailing `please` and stacked suffixes (`New King James Bible Version`)
are normalized before resolution.

Negative guards: nine commentary sentences that merely mention an edition
(`The NIV says …`, `We read the Yoruba Bible last week`, `NIV and that is
powerful`, `King James or New King James`, …) produce no command. Automated:
36 tests in this group (11 variants, 16 phrasings, 8 normalization, 1 stacked
suffix), all passed.

## 7. Combined reference-and-translation results

The translation is applied first and the verse is then read from the new
edition. Verified end-to-end through the production ASR final boundary:

| Utterance | Edition | Reference | Text source |
|---|---|---|---|
| Open John 3 verse 16 in King James Version. | `kjv` | John 3:16 | KJV corpus |
| Give me Romans 8 verse 28 in New International Version. | `niv` | Romans 8:28 | NIV corpus |
| Switch to Yoruba and open John 3:16. | `yoruba` | John 3:16 | Yoruba corpus |
| Show Psalm 23 in Igbo. | `igbo` | Psalms 23:1 | Igbo corpus |
| Use New King James, give me Genesis 1 verse 1. | `nkjv` | Genesis 1:1 | NKJV corpus |
| Change to New Living Translation, then show John 3:16. | `nlt` | John 3:16 | NLT corpus |

The test for `Switch to Yoruba and open Romans 8:28` asserts the presented text
equals the Yoruba verse and differs from the KJV verse, proving the order.
Automated: 8 tests, all passed.

## 8. Switching, presentation and manual/voice concurrency

- Switching across all eight editions twice (16 switches) updates
  `workspace.bibleTranslation`, `bibleTranslationOptions`, the presentation
  edition and the displayed text while preserving book/chapter/verse.
- The selector lists all ten installed corpora, including the eight required
  editions.
- Subsequent bare references use the selected edition (`Switch to Igbo` then
  `Open Romans 8 verse 28` presents the Igbo text).
- A verse absent from the selected edition (`Matthew 17:21` in ASV) keeps the
  reference and existing text and reports `not present in this translation`; no
  KJV text is substituted.
- Presentation state carries the new edition, which is the single source the
  NDI/HDMI/Direct renderers paint. The NDI frame itself was not captured in
  these tests (see §12).
- Manual translation selection advances the navigation generation; a queued
  final stamped before it is consumed with a notice and cannot change the
  edition. A stable partial recognised before the manual selection carries the
  same stamp and is rejected the same way. A stale navigation command is
  rejected and the presentation does not move. An incomplete reference anchor (`John`) is not presented by a
  translation change, and a pending anchor survives a change
  (`Genesis` → `Switch to Igbo` → `chapter 1 verse 1` resolves `Genesis 1:1`).
- Repeating the same selection is idempotent: the second utterance reports
  `Already using …` without re-presenting.

Automated: 11 switching/concurrency tests plus 5 regression tests, all passed.

## 9. Diagnostics

One structured record per decision, no sermon text:

- `translation_parse_decision`: accepted, ambiguous, translation, selection mode,
  resolution method, alias, confidence, candidate ids, remainder length, command
  enabled flag, transcript character count.
- `translation_selection_result`: translation before/after, presentation
  edition, reference, installed, method, alias, confidence, accepted and reason
  (`applied`, `already active`, `not applied`).
- Existing `reference_navigation_requested/accepted/rejected` events still
  describe the reference half of a combined command.

The original transcript remains in the transcript panel and in the final event;
diagnostics never store it.

## 10. Resolver performance

Measured with `scripts/n1144_voice_translation_bench.py` (median of 200/30/100
iterations, offscreen Qt, after one warm-up round):

| Path | Median | Max |
|---|---:|---:|
| Name resolution (13 spoken forms per iteration) | 0.0035 ms per name | 0.092 ms per 13 names |
| Command parse (`Switch to New King James Version`, `Yuba Bible`) | 0.0157 ms per command | 1.113 ms per 2 commands |
| Full switch incl. workspace, selector and presentation | 4.44 ms per switch | 43.03 ms per 8 switches |
| Presentation refresh only | 4.34 ms | 12.15 ms |

No model or embedding call is made for name recognition. The resolver is a
dictionary lookup plus at most one bounded `SequenceMatcher` pass over ~90
candidate strings.

## 11. Test results

New module: `tests/test_voice_translation_commands.py`.

- Collected: **128**, passed: **128**, failed: **0**.
- Section counts: A full names 16; B abbreviations 12; C aliases 19; D ASR /
  Nigerian variation 36; E ambiguity and commentary 19; F combined reference 8;
  G switching/presentation 5; H concurrency 8; I regressions 4; performance 1.

Full repository suite (`python -m pytest -q`):

- Collected: **1,875**; passed: **1,865**; skipped: **10**; failed: **0**;
  exit status 0.
- Skips are pre-existing environment guards, not this change: eight
  `tests/test_retrieval_alignment.py` cases (semantic alignment pack absent),
  one `tests/test_retrieval_semantic_resources.py` case (no
  `semantic/state.json` in this tree), and one offscreen taskbar check in
  `tests/test_outputs.py`.

All of these are **text-level automated tests**. They exercise the production
resolver, parser, ASR final boundary and controller with synthetic final
transcripts; they are not evidence of accuracy against real Nigerian speech.

## 12. Remaining limitations

- **No microphone or model run.** Nemotron Speech Streaming English 0.6B was not
  started (configuration untouched, `RNNT_RIGHT_CONTEXT=1` unchanged). Real
  acoustic confusions beyond the registered variants and bounded fuzzy match
  are untested; a spoken corpus from Yoruba, Igbo and Nigerian-English speakers
  is still required before claiming field accuracy.
- **NDI frames not captured.** Tests assert the presentation state that the NDI
  renderer paints; no NDI receiver or HDMI capture was used.
- **Fuzzy matching is deliberately conservative.** Very short or heavily
  corrupted names are rejected (`None`) and produce no clarification question;
  only near-ties between two editions produce the `Did you mean …?` prompt.
- **Ambiguity prompts are text-level.** The question is shown through the
  existing message channel; no spoken clarification audio was added.
- **Missing verses keep the previous text.** The edition changes and the
  reference is preserved, with an explicit `not present` notice; the on-screen
  verse text is not blanked. That matches VSL 1.0.1 behaviour and its existing
  acceptance test, but a blanked/placeholder presentation remains a product
  decision.
- **Combined utterances require a number in the reference half** (`John 3:16`,
  `Psalm 23`). `Switch to Yoruba and open John` (book only) is treated as a
  selection plus commentary anchor, not a navigation.
- Hausa and ASV remain selectable by name through the same resolver but were not
  part of the required eight-edition matrix.
