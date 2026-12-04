# N-1.9.4 — Evidence-based retrieval corrections

> **Historical record (N-1.9.x).** This report records the state at its original
> milestone. Later work, including ASR/Follow integration and the expanded alias
> catalogue, supersedes specific counts and limitations here. Current
> architecture: `README.md`, `docs/ARCHITECTURE.md` and
> `docs/N1_8_RETRIEVAL_ENGINE.md`.

**Date:** 2026-11-24  
**Input:** `docs/N1_9_3_INDEPENDENT_RETRIEVAL_REVIEW.md`  
**Scope:** retrieval identity, arbitration, rejection, ambiguity, evidence and
dispatch integration. No QML, theme, PresentationService, renderer, NDI,
VSL Direct, HDMI, output configuration, ASR or Nemotron changes.

**Status:** H-1 through H-4 implemented and regression-tested. M-1, M-2, M-3 and
M-5 implemented; M-4 is explicitly documented as an unresolved catalogued-formula
question, not presented as fidelity. Remaining limitations are listed in §11.

---

## 1. Baseline, Git state and protected resources

### 1.1 Baseline

Before editing, the full suite was **545 passed, exit 0**. The repository was at
`1fe239d Freeze the verified single-engine Verse milestone.` `native-prototype`
is gitignored. Git already contained unrelated modified/deleted `verse/` files
and a modified `.gitignore`; those were not touched. No `verse/` file or
`.gitignore` change is part of this phase.

Baseline semantic results:

| Query | Raw semantic id | Matrix row | Score |
|---|---|---:|---:|
| `Psalm 23:1` | `Psalm.23.1` | 18,642 | 0.75 |
| `Song Of Solomon 1:1` | `Song Of Solomon.1.1` | 19,189 | 0.75 |
| `God demonstrated his love for us at the cross` | `Romans.5.8` | 23,345 | 0.75 |

### 1.2 Protected semantic resources

Before/after files were hashed from the optional semantic pack directory
(`semantic/`). All eight hashes are identical:

| Resource | SHA-256 (before = after) |
|---|---|
| `vectors/verses_mapsorted_f32.bin` | `0ba94cd31caa033f18063f40fada051164f14adfab303962738c0a410e25480f` |
| `mappings/dual_embeddinggemma_map.json` | `46d29d4665be81c01c1a74dfd4feb5495938c2828a096170a4f64f77c26cb259` |
| `mappings/map.json` | `a4188f0cd72f2cb7f7d9c68203c437480aa704e927dcaa320ad2fea11c0862e6` |
| `onnx_models/embeddinggemma/onnx/model_q4.onnx` | `ad1dfee81a70f7944b9b9d1cc6e48075b832881cf33fab2f2b248be78f3f0043` |
| `onnx_models/embeddinggemma/onnx/model_q4.onnx_data` | `599962c3143b040de2dd05e5975be3e9091dd067cacc6a8f7186e3203bab9e02` |
| `onnx_models/embeddinggemma/tokenizer.json` | `4dda02faaf32bc91031dc8c88457ac272b00c1016cc679757d1c441b248b9c47` |
| `onnx_models/embeddinggemma/tokenizer_config.json` | `3ca953eea6c3c9fcda9cf3df22949ff18b216f7c74bd6459230f3f1013953f3a` |
| `mappings/dual_embeddinggemma_map_backup.json` | `5e27b33097678f1812ca4ca648f73361dfc177f2e2f05fe2f1a76f569e4f13c2` |

Configuration before and after the change, from `SemanticIndex.report()` (identical):

```text
available=True   reason=ready
rows=31,078      dim=768      output=sentence_embedding
constants: rrf_k=60.0, top_k=50, cap=20, min_score=0.6
```

Lazy loading, resource paths, matrix order, vector values, labels and map files
were not modified, reordered, rebuilt or regenerated.

---

## 2. Changed files and functions

| File | Functions / area | Change |
|---|---|---|
| `src/vsl/retrieval/reference.py` | `_from_match_attempt`, `classify_reference` | Carried localised provenance, added typed rejection states and corpus chapter validation. |
| `src/vsl/retrieval/book_names.py` | `_vf_matching_entry` | Matched the authoritative replacement pattern with `re.search` instead of token containment. |
| `src/vsl/retrieval/mapping.py` | `verse_row`, `map_candidates` | Preserved semantic id, matrix row, semantic label, canonical id, corpus row/verse and presentation id as evidence. |
| `src/vsl/retrieval/engine.py` | `search`, `_automatic`, `_reference`, `_shingles`, `_text`, `_semantic`, `_finish`, `_trace`, `_arbitrated`, `_row_is_exact`, `_tied_top` | Typed rejection guard, evidence-based arbitration, generation guard, gate emission wiring and uncalibrated confidence handling. |
| `src/vsl/retrieval/shingle.py` | `ShingleIndex.report`, score comment | Documented that the two catalogued terms are algebraically identical; no weight/threshold change. |
| `tests/test_retrieval_n194_corrections.py` | new | 59 permanent regression tests, including all 2,578 affected semantic rows. |
| `docs/N1_8_RETRIEVAL_ENGINE.md` | shingle note | Added a dated correction note; original text preserved. |
| `docs/N1_9_1_ALIAS_PROVENANCE_AUDIT.md`, `docs/N1_9_1_ALIAS_CORRECTNESS_REVIEW.md` | header note | Added dated correction note about the four stale VF citations; original rows preserved. |

No alias was added, removed, renamed or remapped. The catalogued inventory remains
**262 catalogued aliases**, **66 books**, **22 VSL adaptations**, **295 total
inventory records**; the 205/90 evidence-status split is unchanged.

---

## 3. H-4 — semantic identity is preserved through mapping

### 3.1 Root cause

`SemanticIndex.search()` returned the raw id, matrix row and label correctly, but
`engine._semantic` reduced each hit to `id`, `score` and `confidence`.
`map_candidates` then looked the canonical corpus record up by id and emitted
only the corpus identity. The canonical display name replaced the catalogued
label at the result boundary.

### 3.2 Correction

`engine._semantic` now passes these candidate fields:

```text
semanticId, semanticRow, semanticLabel, id, score, confidence, evidence
```

`map_candidates` adds:

```text
semanticId, semanticRow, semanticLabel,
canonicalBookId, corpusRow, corpusVerseId, presentationId
```

`row` remains the **corpus row**. `semanticRow` is the **matrix row**; they are
deliberately separate. `id` and `presentationId` remain canonical, so existing
presentation behaviour is unchanged.

### 3.3 Evidence

`RetrievalEngine().search("Psalm 23:1", path="semantic")` now returns:

| Layer | Value |
|---|---|
| raw query | `Psalm 23:1` |
| `semanticId` | `Psalm.23.1` |
| `semanticRow` | `18,642` |
| `semanticLabel` | `Psalm` |
| `canonicalBookId` | `Psalms` |
| `corpusRow` | `14,236` |
| `corpusVerseId` / `presentationId` / `id` | `Psalms.23.1` |

`Song Of Solomon 1:1` returns `semanticId=Song Of Solomon.1.1`,
`semanticRow=19,189`, `semanticLabel=Song Of Solomon`,
`canonicalBookId=Solomon's Song`, `corpusRow=17,538`,
`presentationId=Solomon's Song.1.1`.

The new sweep test maps **all 2,578** ids where `corpus_id(raw) != raw`
(2,461 `Psalm` and 117 `Song Of Solomon`). It asserts, for every row:

* `semanticId == raw` and `semanticRow == matrix row`;
* `semanticLabel` is the original raw label;
* `canonicalBookId` is the canonical book;
* `corpusVerseId == presentationId == id == corpus_id(raw)`;
* `corpusRow` is the corpus record's row;
* displayed text comes from the canonical corpus record;
* mapping preserves semantic row order exactly.

The pack itself still reports 31,078 rows, 768 dimensions and row 18,642 for
`Psalm.23.1`; no resource was changed.

Machine-readable evidence:
`bench_out/n194_reproduction_evidence.json::identity`.

---

## 4. H-1 — evidence-based automatic arbitration

### 4.1 Root cause

`_automatic` returned at the first successful path in the fixed order
reference → shingle → text → semantic. Implemented BM25 therefore pre-empted
semantic and the semantic gate was never claimed. This was a dispatch-order
defect, not a score-comparison fact.

### 4.2 Policy

No BM25 and semantic numeric scores are compared as probabilities. The engine
uses the **kind and validity of the evidence**:

1. A typed invalid, unsupported or ambiguous reference stops all paths.
2. A valid explicit reference wins the fast path. Exact alias/reference matches
   keep the catalogued 1.0 fast-path confidence; fuzzy matches keep their raw
   score but expose no calibrated confidence.
3. A unique shingle winner keeps the catalogued quotation admission priority.
4. If shingle’s top score is tied, an exact full-query text phrase resolves the
   tie **only when the shingle top candidate does not itself contain that
   phrase**. A tied shingle top that already proves the phrase is retained.
5. An exact full-query text phrase otherwise wins before semantic fallback.
6. For a non-exact query, semantic is consulted before implemented text
   fallback.
7. Text is the final fallback when semantic has no evidence.

A short query such as `Jesus wept` produces one 7-character window that matches
many unrelated verses. Its shingle top is a tie and does **not** contain the
phrase, so exact text returns `John.11.35`. By contrast, `grace and truth` is
also a tie, but the catalogued shingle top `John.1.14` contains the exact phrase;
the catalogued result is retained rather than replaced by `John.1.17`.

### 4.3 Execution flow and gate

`search()` classifies the reference once, applies the typed guard to every path,
increments a generation token, and passes that token to `_finish`. In `auto`, the
semantic acquisition is released exactly once by the `_automatic` `finally`;
`_semantic` no longer releases after a refused claim. `_finish` now:

* rejects a result whose generation is stale;
* calls `DispatchGate.note_emit` at the actual engine emission boundary;
* records same-verse, cross-path and successful emissions;
* returns the suppression reason with no candidates.

The gate therefore records `semantic_query` when semantic actually runs; it is
no longer a separately tested class bypassed by production.

### 4.4 Before / after

| Query | N-1.9.3 `auto` | N-1.9.4 `auto` |
|---|---|---|
| `God demonstrated his love for us at the cross` | text → `1 John.4.12`, confidence 0.76, semantic never run | **semantic → `Romans.5.8`**, score 0.75, trace winner `semantic` |
| `the Lord gives me strength when I am weak` | text → `Psalms.6.2`, confidence 0.7592 | **semantic → `Isaiah.40.29`**, score 0.75 |
| `Jesus wept` | shingle → `Matthew.1.16` (false positive) | **text → `John.11.35`**, unproven tie resolved by exact phrase |
| `grace and truth` | shingle → `John.1.14` | **shingle → `John.1.14`** (catalogued result retained) |
| `put off the old man with his deeds` | shingle → `Colossians.3.9` | **shingle → `Colossians.3.9`** |
| `John 3:16` | reference → `John.3.16` | **reference → `John.3.16`** |

For the two reported H-1 queries, the gate after `auto` contains
`semantic_query` equal to the input query and `emitted=["transcription_semantic"]`.
The new arbitration trace is in `result["arbitration"]` and the per-path evidence
is in `bench_out/n194_reproduction_evidence.json::cases`.

Additional engine regressions cover:

* strong semantic versus weak lexical (`Romans.5.8`, `Isaiah.40.29`);
* exact text versus an unproven shingle tie (`Jesus wept`);
* confident exact shingle/quotation priority (`put off…`, `grace and truth`);
* valid direct-reference priority (`John 3:16`);
* duplicate same-verse suppression;
* cross-path suppression;
* a stale result after a newer query.

---

## 5. H-2 — rejection is authoritative across every path

### 5.1 States

`classify_reference` now returns one of:

| State | Meaning |
|---|---|
| `valid` | Supported book and a corpus-resolvable chapter/verse (or chapter). |
| `invalid` | Invalid numbered book, malformed/unsupported numbering, or a chapter absent from the corpus. |
| `unsupported` | Recognizable book outside the supported canon, e.g. `ecclesiasticus`. |
| `ambiguous` | A form with more than one plausible book, e.g. `tesalonians`, `ju`. |
| `ordinary` | Not an explicit Bible-reference attempt. |

`search()` checks this status before dispatch and returns no candidates for
invalid, unsupported and ambiguous forms on `reference`, `shingle`, `text`,
`semantic` and `auto`. Ordinary text is unaffected.

The catalogued no-verse-maximum behaviour is deliberately retained: `John 3:99`
is a valid reference and resolves to the displayed `John.3.36`. Only a missing
chapter (e.g. `Genesis 100:1`, `John 99:1`) is classified invalid.

### 5.2 Before / after

| Query | N-1.9.3 | N-1.9.4 |
|---|---|---|
| `4 john 1:1` | text → `John.10.41` (0.566) | **no result**, `invalid numbered book '4 john'` |
| `ecclesiasticus 1:1` | semantic → `Ecclesiastes.1.1` (0.75) | **no result**, `unsupported book … Sirach` |
| `Genesis 100:1` | semantic suppression masked the reference failure | **no result**, `chapter 100 is not in Genesis` |
| `1 thessalonians 1:1` | reference valid | **reference valid**, `1 Thessalonians.1.1` |
| `2 thessalonians 1:1` | reference valid | **reference valid**, `2 Thessalonians.1.1` |
| `John 3:99` | reference valid, no maximum | **reference valid**, `John.3.36` |

No alias was added or changed. Tests cover all five paths for the rejected and
ambiguous forms, valid numbered books, invalid chapters, ordinary text with
similar vocabulary, and the preserved catalogued no-maximum behaviour.

---

## 6. H-3 — ambiguity remains ambiguous

`tesalonians` is still in `spoken_variants.NOT_ADAPTED`; the inventory was not
changed. `classify_reference` returns `ambiguous` and the engine returns no
candidate on reference, shingle, text, semantic and auto paths.

```text
tesalonians 1:1 → ambiguous: could be 1 or 2 Thessalonians; the numbered form resolves instead
```

The ambiguous `ju` form (Judges/Jude tie) is also blocked. Valid
`1 thessalonians 1:1` and `2 thessalonians 1:1` still resolve normally. No first
numbered book is chosen arbitrarily.

---

## 7. Medium findings

### 7.1 M-1 — VF provenance citations

Root cause: `_vf_matching_entry` selected the first replacement whose text
contained all alias tokens. Entry 0 (`\bthe\s+gospel\s+of\s+john\b`) contains the
tokens for `gospel of john`, so it was cited instead of entry 1. It now runs the
authoritative regex with `re.search` and cites the entry that actually rewrites
the alias.

| Alias | Before | After |
|---|---:|---:|
| `gospel of john` | 0 | **1** |
| `gospel of mark` | 2 | **3** |
| `gospel of luke` | 4 | **5** |
| `gospel of matthew` | 6 | **7** |

The regression tests all 8 VF records against `book_replacements.BOOK_REPLACEMENTS`
itself — the single source of truth — and verifies that the cited regex matches
the alias and that its replacement maps to the record's book.

### 7.2 M-2 — localised provenance

Exact and fuzzy localised hits now carry:

```text
alias_category   = inferred
alias_provenance = localised-extension
```

instead of `catalog:fuzzy`. Observed: `judas 1:1 → Jude`,
`juan 1:1 → John`, `jean 1:1 → John`. Alias resolution is unchanged. The VSL
adaptation branch takes precedence where a form overlaps: `habacuc 2:4` still
reports `adaptation:nigerian-spoken`. No alias was deleted or added.

### 7.3 M-3 — engine emission wiring

`_finish` now calls `DispatchGate.note_emit` after the first candidate is
resolved and only for a current generation. Verified at the engine boundary:

```text
duplicate reference:  second → emit suppressed: same top verse
shingle then text:    second → emit suppressed (cross-path)
stale semantic:       → superseded by a newer query
```

Successful results carry `emission = {verseId, path, suppressed: false}`. The
gate still allows semantic to run before arbitration and preserves first-claim
semantics for direct references.

### 7.4 M-4 — shingle score degeneracy

`matched / total` is `coverage`, so
`0.6*coverage + 0.4*(matched/total)` collapses to `coverage`. The catalogued
0.6/0.4 constants are still present, but they do not create two independent
signals. The intended second term is not established by the available catalogued
evidence.

No formula or threshold was invented or changed. The implementation comment and
`ShingleIndex.report()["scoring"]` now state the degeneracy explicitly, and the
N-1.8 note records it. This is a documented unresolved fidelity question, not a
claim that the formula is faithfully discriminating.

### 7.5 M-5 — weak fuzzy confidence

Before: `love 1` → `Luke.1.1`, score 0.17, confidence 1.0, auto presented as
certain. After:

```text
id=Luke.1.1   score=0.17   confidence=None   hasConfidence=False
matchQuality=fuzzy   confidenceBasis=unavailable: catalogued fuzzy score is not calibrated
autoEligible=False   auto path=reference
```

Exact references still use the catalogued fast-path 1.0. Implemented text
candidates expose `scoreKind=bm25-implemented`, `calibrated=False` and the
inferred saturation basis. Semantic candidates expose
`scoreKind=cosine-similarity`, `calibrated=False` and “not a probability”.

**Remaining policy decision:** `love 1` is still returned by the reference path
because the catalogued direct path is preserved; it is now flagged
`autoEligible=False` rather than being promoted as certain. No new minimum was
invented. Whether such a result should be withheld from automatic presentation
is a product threshold decision requiring approval and a VSL A/B; see §11.

---

## 8. Regression tests

New file: `tests/test_retrieval_n194_corrections.py` — **59 tests**, all passing.
It covers:

| Area | Coverage |
|---|---|
| Reference states | invalid numbered books, unsupported deuterocanonical, `tesalonians`/`ju` ambiguity, ordinary text, ordinary prose mentioning `ecclesiasticus`, valid 1/2 Thessalonians, invalid chapters, preserved no-verse-maximum |
| Rejection propagation | all five paths for four rejected/ambiguous queries + ordinary text |
| H-1 | both reported paraphrase queries, exact text vs unproven tie, exact shingle retention, quotation priority, exact-text fallback, direct reference priority |
| H-4 | all 2,578 remapped rows, Psalm and Song Of Solomon end-to-end evidence, row order, canonical text/row |
| M-1 | all 8 VF records against the authoritative tuple, leading-“the” entries |
| M-2 | `judas`, `juan`, `jean`, adaptation overlap |
| M-3 | duplicate, cross-path, stale generation at the real engine |
| M-4 | explicit score degeneracy in implementation and report |
| M-5 | weak fuzzy, low-band fuzzy, exact reference, implemented text evidence |

Final results:

```text
focused new file: 59 passed
full suite:       604 passed, 0 failed (exit 0)
collected:        604
```

The original 545 tests were not weakened or deleted.

Other checks:

| Check | Result |
|---|---|
| Semantic pack tests | Included in the full suite; pass |
| `pytest --collect-only` | 604 collected |
| `python -m vsl --help` | exit 0 |
| `python -m vsl --corpus-align bench_out/n194_alignment.json` | exit 0 under UTF-8 |
| `python -m vsl --bench-retrieval 3 --out bench_out/n194_bench` | exit 0 |

UI audit, fidelity capture, reliability and NDI verification were **not rerun**:
this phase changed no frontend, renderer, persistence or NDI code, and NDI needs
the external transmitter. Their absence is a deliberate scope limitation, not a
claim that they were exercised.

---

## 9. Alias and inventory preservation

```text
catalogued alias table entries: 262
total alias inventory records: 295
books:                         66
VSL adaptations:               22
provenance records:            295
status split:                  205 Catalogued / 90 Inferred
```

The 262 catalogued entries were not changed. The 33 inventory additions remain
external/canonical records. No Nigerian variant, phonetic rule or spelling
adaptation was added to fix this phase. `Psalm`/`Psalms` and
`Song Of Solomon`/`Solomon's Song` remain separate catalogued-vs-canonical
identities rather than being collapsed.

---

## 10. Benchmarks and alignment

N-1.9.3 and N-1.9.4 were measured on the same machine with the same commands.
These are timings, not speed-up claims and not VSL A/B.

| Measure | N-1.9.3 | N-1.9.4 |
|---|---:|---:|
| Corpus load | 683.033 ms | 597.080 ms |
| Corpus heap peak | 18.74 MB | 18.74 MB |
| Corpus / books / chapters / verses | 31,102 / 66 / 1,189 / 31,102 | same |
| Reference cold / parse / miss | 3.155 / 0.284 / 0.106 ms | 4.876 / 0.239 / 0.073 ms |
| Shingle build / query | 3,391.179 / 18.559 ms | 3,472.006 / 19.191 ms |
| Shingle windows / index | 7,264,288 / 83.1 MB | same |
| Text build / query | 1,260.833 / 2.794 ms | 1,249.173 / 3.552 ms |
| Text terms | 12,449 | same |
| Semantic ensure | 2,528.186 ms | 2,725.016 ms |
| Semantic cold / warm query | 41.316 / 34.88 ms | 43.776 / 33.544 ms |
| Semantic embed | 30.018 ms | 27.193 ms |
| Semantic rows / dim / matrix | 31,078 / 768 / 91.05 MB | same |

All values are single-machine measurements and vary run-to-run. The automatic
queries now execute semantic when text is not exact; measured `auto` totals were
48.443 ms (`God demonstrated…`), 67.660 ms (`the Lord gives…`), 2.024 ms
(`Jesus wept`), 0.576 ms (`John 3:16`) and 5.558 ms (`grace and truth`). N-1.9.3
did not record an `auto` timing, so no before/after auto speed claim is made.

The benchmark path outcomes after the correction are reference for
`John 3:16` and `the lord is my shepherd`, shingle for the three quotation/vocab
cases, and no path for `zzz qqq`. In particular `grace and truth` remains
shingle → `John.1.14`.

Alignment (`bench_out/n194_alignment.json`):

```text
corpus 31,102 · matrix 31,078 · corpus-minus-map 24 · map-minus-corpus 0
map ids equal NKJV ∩ NLT
row order canonical: False · original order canonical: False
```

The 24-row gap and non-canonical matrix row order are unchanged and expected.

---

## 11. Remaining limitations and unresolved decisions

1. **No VSL A/B.** The available executable is a GUI without a scriptable
   retrieval interface; the workspace copy is 2.6.20 and the analysed install is
   2.6.14. No parity is claimed.
2. **M-4 second term is unknown.** The catalogued weights are preserved but their
   second term is algebraically identical to coverage. A replacement weighting
   requires evidence and explicit approval.
3. **M-5 auto promotion is unchanged.** `love 1` now has no fabricated
   confidence and is flagged `autoEligible=False`, but the reference path still
   returns it. Withholding it would be a new presentation threshold; no such
   threshold was invented.
4. **H-2 verse maximum.** The catalogued parser deliberately has no chapter or
   verse maximum. `John 3:99` therefore remains valid and resolves to the
   displayed `John.3.36`; only absent chapters are rejected.
5. **H-1 latency.** Semantic is now consulted for non-exact queries, so automatic
   paraphrase queries take roughly 48–68 ms on this host versus the old
   text-first path. This is the cost of not letting implemented BM25 pre-empt
   semantic; no performance optimisation was added.
6. **Subjective relevance.** `Romans.5.8` and `Isaiah.40.29` are the catalogued
   semantic pack's top hits, not independently established homiletic truth.
7. **`autoEligible` is evidence, not an enforced filter.** The field exposes
   whether a fuzzy match reaches the existing 0.5 catalogued band. `Mathew 5:3`
   scores 0.2771 and is flagged false while still resolving through the reference
   path; enforcing the flag is the policy decision in item 3.
8. **Low findings.** L-3 (attached-number categories), L-4 (status vocabulary),
   L-5 (`BOOK_EQUIVALENTS` duplication), L-6 (alignment helper), L-9 (inferred
   constants), L-10 (`path_for_source("search")`), L-11 (retry timestamp) and
   L-12 (chapter-cue display) remain outside this phase. L-1 diagnostics, L-2
   double release and L-8 UTF-8 CLI behaviour were addressed as part of the
   corrections above.
9. **No listening test.** Text queries only; ASR/transcription noise is outside
   this phase.

---

## 12. Completion checklist

| Criterion | Status |
|---|---|
| H-1 corrected at the real engine boundary | **Yes** — semantic `Romans.5.8` / `Isaiah.40.29`; gate records semantic query |
| H-2 rejected forms cannot fall through | **Yes** — all five paths return no candidates |
| H-3 ambiguity preserved | **Yes** — `tesalonians` and `ju` blocked on all paths |
| H-4 semantic identity retained | **Yes** — full evidence chain and 2,578-row sweep |
| M-1 VF citations | **Yes** — 8/8 match the applied entry |
| M-2 localised provenance | **Yes** — `localised-extension`; adaptations retain their own provenance |
| M-3 gate wired into engine | **Yes** — duplicate/cross-path/stale suppression tested |
| M-4 shingle formula | **Documented, not changed** — second term unknown |
| M-5 weak fuzzy confidence | **Confidence corrected; auto policy explicitly unresolved** |
| Semantic resources byte-identical | **Yes** — all eight hashes match |
| Semantic configuration identical | **Yes** — 31,078 / 768 / 0.6 / 60 / 50 / 20 |
| Catalogued alias inventory unchanged | **Yes** — 262 catalogued entries, 66 books, 22 adaptations |
| Full suite passes | **Yes** — 604 passed, exit 0 |
| VSL A/B parity claimed | **No** — no runnable scriptable API |

---

## 13. Reproduction

```bash
cd native-prototype

# New correction tests
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m pytest -q \
  tests/test_retrieval_n194_corrections.py

# Full suite
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m pytest -q

# Retrieval benchmark and alignment (N-1.9.4 outputs)
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m vsl --bench-retrieval 3 \
  --out bench_out/n194_bench
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m vsl --corpus-align \
  bench_out/n194_alignment.json
```

Evidence files:

| File | Contents |
|---|---|
| `bench_out/n194_reproduction_evidence.json` | Per-path results, arbitration traces, gate state, identity chain, provenance and dispatch scenarios. |
| `bench_out/n194_bench/retrieval.json` | N-1.9.4 path timings and corpus/semantic configuration. |
| `bench_out/n194_alignment.json` | Corpus/matrix alignment report. |
| `bench_out/n193_cross_engine.json` | N-1.9.3 before-state, retained unchanged. |
| `bench_out/n193_bench/retrieval.json`, `bench_out/n193_alignment.json` | N-1.9.3 benchmark/alignment, retained unchanged. |
