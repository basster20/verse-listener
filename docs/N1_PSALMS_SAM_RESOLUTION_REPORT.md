# N1 — Psalms / Sam / Samuel Resolution Report

All evidence is from synthetic transcripts run through the production parsers
and the production `AppController` / `AsrService` seam. No live speech was
used.

## 1. Rules

| Spoken | Resolves to |
|---|---|
| Psalm, Psalms | Psalms |
| Sam, Samuel (no ordinal of its own) | Psalms (the agreed fallback) |
| First / 1st / One / 1 + Sam or Samuel | 1 Samuel |
| Second / 2nd / Two / 2 + Sam or Samuel | 2 Samuel |
| Third / iii + Samuel, "my Samuel", "the first thing Samuel …" | not a reference |

The ordinal must belong to the name. Filler words may separate them ("the
first book of Samuel"); any other word in between breaks the link.

## 2. What was already correct

The classifier `book_names.samuel_psalms`, which `reference.py` consults before
the alias table, already handled every direct form in the brief:

* Psalm 23, Psalms 23, Sam 23, Samuel 23 → Psalms 23;
* First, 1st, One and 1 Samuel/Sam 17 → 1 Samuel 17;
* Second, 2nd, Two and 2 Samuel/Sam 7 → 2 Samuel 7;
* spoken numbers ("first Samuel chapter seventeen verse four" → 1 Samuel 17:4);
* navigation commands ("open Sam 23", "go to First Sam 17", "open Sam" → the
  book Psalms).

`book_names.py` deliberately has no bare `sam`/`samuel` alias, so nothing else
can turn Sam into Samuel.

## 3. Defects found and fixed

### 3.1 A lead-in word blocked the fallback (defective → fixed)

**Symptom.**

| Spoken | Before | After |
|---|---|---|
| We are reading Psalm 23 | Psalms 23 | Psalms 23 |
| We are reading Sam 23 | **nothing** | Psalms 23 |
| Turn with me to Sam 23 | **nothing** | Psalms 23 |
| Let us look at Sam 23 | **nothing** | Psalms 23 |
| first we read Samuel 17 | **nothing** | Psalms 17 (the earlier "first" is not used) |

**Cause.** `samuel_psalms` looked at the nearest non-filler word before the
name. If it was not an ordinal, the whole phrase was rejected. This rule
exists so that "my Samuel" and "the first thing Samuel" stay prose. It also
rejected ordinary reference lead-ins such as "reading", "me" and "at".

**Fix** (`src/vsl/retrieval/book_names.py`). A new `_LEAD_IN_WORDS` set lists
words that open a reference: reading, read, open, turn, go, look, see, at,
in, from, on, is, are, we, us, me, you, with, let, now, today, please, text,
passage, scripture, and a few more. When the nearest meaningful word is one
of these, the bare-name fallback applies. The earlier rejections are kept
unchanged: "my", "third", "thing", "prophet" and any other word still reject.

### 3.2 Progressive book-only "Sam" was not an anchor (defective → fixed)

**Symptom.**

* "Psalm" followed by "twenty three, verse one" presented Psalms 23:1.
* "Sam" followed by the same cue presented nothing.
* A chapter-only final "Sam 23" left no pending anchor, while "Psalm 23" left
  Psalms 23 pending.

**Cause.** `reference_context.book_anchor` and `_compact_after_book` recognised
books only through `book_names.canonical`, the alias table. That table has no
bare Sam entry, by design.

**Fix** (`src/vsl/asr/reference_context.py`). A new helper `_spoken_book` tries
the alias table first. If that fails, it uses the same `samuel_psalms`
classifier as the resolver. Both functions now use the helper, so the
accumulator decides Sam, First Sam and Second Sam exactly as a full
reference does.

## 4. Transcript preservation

Nothing rewrites the transcript. The tests assert that the raw words ("Sam
23", "Second Samuel chapter 7 verse 12", each progressive segment) stay in
`AsrService.transcript` after the presentation shows the resolved book.

## 5. Tests

`tests/test_n1191_psalms_sam_and_yoruba_commands.py`, Part B section:

| Test | Cases |
|---|---|
| `test_reference_parser_resolves_psalms_sam_and_samuel` | 30, covering the brief's mandatory forms, spoken numbers and natural lead-ins |
| `test_samuel_without_a_reference_frame_or_with_a_foreign_word_is_not_used` | 6 |
| `test_unrelated_numbers_never_select_a_samuel_edition` | 1 (3 phrases) |
| `test_classifier_keeps_its_rejections_and_adds_only_lead_ins` | 1 |
| `test_navigation_commands_resolve_the_same_way` | 7 |
| `test_book_only_navigation_for_bare_sam_is_psalms` | 1 |
| `test_chapter_only_sam_anchors_psalms_exactly_like_psalm` | 3 (controller) |
| `test_final_transcript_presents_the_right_book_and_keeps_raw_text` | 5 (controller) |
| `test_progressive_reference_keeps_the_ordinal_decision` | 4 (controller) |

Part B total: 58 tests, all passing.

The existing classifier tests in `tests/test_n1122_natural_bible_calling.py`
pass unchanged, including "third samuel" and "my samuel" → rejected and "the
first thing Samuel did was …" → not a reference.

## 6. Classification

| Behaviour | Status |
|---|---|
| Psalm/Psalms → Psalms | Implemented and verified |
| Bare Sam/Samuel → Psalms (direct, command, spoken numbers) | Implemented and verified |
| Ordinal + Sam/Samuel → 1 or 2 Samuel | Implemented and verified |
| Bare Sam after a natural lead-in | Was defective; fixed and verified |
| Progressive "Sam" … "twenty three, verse one" | Was defective; fixed and verified |
| Unrelated earlier numbers ignored | Implemented and verified for the tested phrasings |
| Transcript unchanged | Implemented and verified |
| Real Nemotron output for Sam/Samuel in a live service | **Not validated** (synthetic only) |

## 7. Known limits

* **"In 2 weeks we read Samuel 3" still yields no reference.** The
  multi-number guard rejects it. This is safe (it never picks 2 Samuel) but
  misses Psalms 3.
* **Prose with a lead-in word followed by a number.** "We read Samuel 3
  times" now resolves to Psalms 3, just as "We read John 3 times" resolves to
  John 3. This is the same exposure every other book name already has.
* **"Psalm one hundred and nineteen" (spoken hundreds) does not parse.** This
  was observed while probing. It is unrelated to Sam/Samuel and was not
  changed.
