# N1 — Yoruba Voice-Command Report

All evidence is from synthetic transcripts run through the production parser
and the production `AppController` / `AsrService` seam. No live speech was
used.

## 1. Goal

Nemotron writes the Nigerian-English pronunciation of "Yoruba" as **Yuba**,
**Yoga** or **Yuga**. When the speaker is asking for a translation, these must
select the existing Yoruba Bible:

* canonical id `yoruba`;
* display name "Yoruba Bible";
* abbreviation OYCB.

Ordinary speech ("we are doing yoga tomorrow") must change nothing, and the
transcript is never rewritten.

## 2. Findings before the change

| Utterance | Before |
|---|---|
| Give me / Switch to Yoruba or Yuba; Use Yoruba Bible; Change to Yuba Bible | Worked |
| Display John 3:16 in Yuba; Give me Yuba and open John 3:16 | Worked |
| Give me / Switch to / Select **Yoga**, **Yuga**; Use Yuga Bible; Show me the Yuga Bible | **Missing**: no variant |
| Bring up Yoga | **Missing**: "bring up" not a verb form |
| Display it in Yoruba; Open in Yuba; Put it in the Yoga translation | **Missing**: grammar |
| Switch to Yoga and take me to Psalm 23 | **Missing**: no variant |
| Use Yuga Bible for Romans 8:28; Use NIV for Romans 8:28 | **Missing**: no "for" form |
| Display John chapter three verse sixteen in Yoruba | **Missing**: the suffix form required a digit |
| Change to Yoruba and continue from the current verse | **Missing**: the other half was not a reference |
| We are doing yoga tomorrow; The pastor mentioned Yuba; Yoga; Yuga | Correctly nothing |

## 3. Changes

### `src/vsl/retrieval/translations.py`

* `VARIANTS` gains `yoga`, `yoga bible`, `yoga version`, `yuga`, `yuga bible`
  and `yuga version`, all mapping to `yoruba`.
* The catalogue, names, abbreviations and corpora are untouched.
* New `COMMAND_ONLY_VARIANTS = {"yoga", "yuga"}`. These variants are also
  everyday words, so on their own they never select an edition.

### `src/vsl/asr/translation_commands.py`

* **`_select(..., strict=)`.** In strict mode, a bare command-only variant
  (no Bible/translation/version word after it) is refused. Strict mode applies
  in three cases:
  - a standalone utterance ("Yoga", "Yuga.");
  - a loose lead: go/move/come/turn to, make it, I want/need ("Go to yoga");
  - a suffix body that has a number but is not a reference ("we did 20
    minutes in yoga").
* **Bare "Yuba" keeps its existing standalone behaviour.** An existing test
  pins this, and "Yuba" is not an everyday English word.
* **Grammar.**
  - `_VERB` accepts "bring up".
  - `_IN_LANGUAGE` accepts open/put and it/this/that: "Display it in X",
    "Open in X", "Put it in the X translation".
* **`_IN_SUFFIX` ("<reference> in X").**
  - The body may be a spoken reference with no digit. It is accepted when it
    contains a number word or chapter/verse and the reference parser reads it.
  - The body is now greedy, so the edition is the text after the last "in".
    "Read in Genesis 1 in KJV" now selects KJV; before, it selected nothing.
* **"… for <reference>".** For example "Use NIV for Romans 8:28". The
  selection must be on the left and be a command; the right half must be a
  reference.
* **"… and continue from the current verse"** (or stay on, keep, the
  current/same verse or passage). This is a translation-only change with no
  remainder, so the current reference stays.
* **Speed.** Edition and reference checks run cheapest-first: digit or
  number-word, then the parser.

## 4. Behaviour after the change

### Translation intent selects Yoruba

27 phrasings, tested:

* Give me / Switch to / Change to / Select / Bring up + Yoruba, Yuba, Yoga or
  Yuga;
* Use Yoruba Bible; Use Yuga Bible; Use Yoga;
* Open in Yuba or Yoga;
* Display it in Yoruba; Display in Yuga;
* Show me the Yuga or Yoga Bible;
* Put it in the Yoga or Yuba translation;
* Please switch to Yoga.

### Combined commands: switch first, then navigate

| Utterance | Translation | Reference presented |
|---|---|---|
| Give me Yuba and open John 3:16 | Yoruba | John 3:16 |
| Switch to Yoga and take me to Psalm 23 | Yoruba | Psalms 23:1 |
| Use Yuga Bible for Romans 8:28 | Yoruba | Romans 8:28 |
| Display John chapter three verse sixteen in Yoruba | Yoruba | John 3:16 |
| Change to Yoruba and continue from the current verse | Yoruba | unchanged (Romans 8:28 in the test) |

These were verified at the controller level, starting from Genesis 1:1 (or
Romans 8:28 for the last row). The translation-only switch goes through
`_on_translation_command` → `_apply_translation_selection(present_current=True)`.
That path re-presents the same canonical reference in the new edition. It is
not a new passage, it does not reset to Genesis, and it does not substitute
KJV.

### No switch (19 tested)

* We are doing yoga tomorrow
* The pastor mentioned Yuba
* Yoga, Yoga., Yuga, yuga
* I love yoga; yoga is good for the body; the yuga age
* Go to yoga; I want yoga; make it yoga; Turn to yoga
* we did 20 minutes in yoga
* I grew up in Yoruba land; We stayed in Yuba
* The Yoruba people have a rich history.
* Pray for 2 people; Use this for John 3:16

At the controller level, "We are doing yoga tomorrow" and "The pastor
mentioned Yuba" leave the presentation revision, reference and translation
unchanged.

### Scripture Follow

With Follow active on Genesis 20:3–7:

* "Switch to Yoga", "Give me KJV" and "Bring up Yuga" each keep Genesis 20:3,
  the range "3-7" and Follow "active";
* the final translation is Yoruba.

### The eight translations

* KJV, NKJV, NIV, NLT, ESV, NASB, Yoruba and Igbo are all still in the
  catalogue and each resolves to itself.
* Each still selects by voice: "Give me KJV", "Switch to NKJV", "Use NIV for
  Romans 8:28", "Change to the New Living Translation", "Display it in ESV",
  "Bring up NASB", "Switch to Igbo".
* The Yoruba entry is still `yoruba`, "Yoruba Bible", OYCB.

## 5. Latency

`translation_commands.parse_command` runs on every final transcript. Measured
on this laptop, 300 runs each after warm-up:

| Utterance | Median | p95 |
|---|---|---|
| A 26-word sermon sentence with many "and"/"in" | 0.13 ms | 0.15 ms |
| We are doing yoga tomorrow | 0.013 ms | 0.014 ms |
| Switch to Yoga | 0.010 ms | 0.011 ms |
| Give me Yuba and open John 3:16 | 0.040 ms | 0.042 ms |
| Display John chapter three verse sixteen in Yoruba | 0.13 ms | 0.15 ms |

**A regression in a first draft, caught in review.** That draft ran the
edition matcher on every "and" split. The sermon sentence then took 3.1 ms
median (fuzzy matching in `resolve_spoken`). Restoring cheapest-first order
brought it back to 0.13 ms. `test_parse_stays_fast` now includes that
sentence.

## 6. Tests

Part C of `tests/test_n1191_psalms_sam_and_yoruba_commands.py` has 86 tests,
all passing:

* registry forms: 9;
* command-only flag and display name: 1;
* intent phrases: 27;
* combined splits: 7;
* keep-current: 3;
* no-switch phrases: 19;
* other translations: 9;
* the 8-translation catalogue: 1;
* bare Yuba: 1;
* speed: 1;
* controller-level: 8 (Yoga keeps the reference; ordinary speech changes
  nothing; 4 combined; continue-from-current; Follow).

`tests/test_voice_translation_commands.py` passes unchanged, including bare
"Yuba" → Yoruba and the < 2 ms single-parse check.

## 7. Classification

| Behaviour | Status |
|---|---|
| Yuba/Yoga/Yuga → Yoruba under translation intent | Was partially implemented (Yuba only); now implemented and verified |
| Intent grammar (bring up, open in, display it in, put it in the … translation, show me the … Bible) | Was missing; implemented and verified |
| Combined: and/then/comma, "for", "in" with a spoken reference, continue-from-current | Was partially implemented; now implemented and verified |
| No switch on ordinary speech containing yoga/yuga/Yuba | Implemented and verified (19 phrasings) |
| Reference and Follow preserved on switch | Implemented and verified (controller seam) |
| Eight translations preserved; label "Yoruba Bible"; id `yoruba` | Implemented and verified |
| Transcript unchanged | Implemented and verified |
| Real Nemotron spellings in live Nigerian-English speech | **Not validated**: the forms come from the brief, not from a recording |

## 8. Known limits and judgment calls

* **Bare "Yuba" still switches on its own.** This is existing behaviour that a
  test pins. A one-word final "Yuba" said as prose would switch to Yoruba.
  "Yoga" and "Yuga" do not.
* **Some sentences still switch:**
  - "We will use yoga" and "let's use yoga": anchored `_NATURAL` selection
    sentences;
  - "John 3:16 in yoga": a real reference with "in".

  These match the brief's "use" intent.
* **"Yoga Bible" and "Yoga translation" alone do switch.** The explicit
  edition word makes them a selection.
* **Unknown spellings.** Other spellings Nemotron might produce (for example
  "yorba") are not added; none was evidenced.
