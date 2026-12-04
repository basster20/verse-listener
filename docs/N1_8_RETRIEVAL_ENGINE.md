# N-1.8 — VSL Scripture retrieval engine

This document describes the retrieval engine used by the VSL native desktop
application. It covers the four retrieval paths, the shared book catalogue, the
dispatch contract, the workspace integration and the measured limits.

Run every command from `native-prototype/` with the project virtualenv:

```bash
.venv/Scripts/python.exe -m pytest
.venv/Scripts/python.exe -m vsl --bench-retrieval 7
.venv/Scripts/python.exe -m vsl --audit bench_out/audit
.venv/Scripts/python.exe -m vsl --audit-deep bench_out/audit_deep
```

## 1. Module layout

```text
src/vsl/retrieval/
    corpus.py             ordered KJV corpus and canonical verse records
    reference.py          direct-reference parser and book resolution
    book_names.py         book identities, aliases and provenance
    book_replacements.py  phrase rewrites used during reference parsing
    spoken_variants.py    Nigerian spoken-English adaptations
    shingle.py            character-window index and quotation ranking
    lexical.py            BM25 text retrieval
    semantic.py           embeddinggemma resource contract and vector scan
    dispatch.py           first-claim gate, suppression and emit dedupe
    mapping.py            canonical ids to display rows
    engine.py             one coordination point; each stage timed separately
```

The retrieval package does not import Qt, presentation state or output code. It
returns plain dictionaries; `vsl.application.workspace` converts them into QML
rows and `AppController.presentRow` hands the selected verse to
`PresentationService`.

## 2. Direct references — `reference.py`

The parser recognises the forms operators type or speak:

- `John 3:16`, `John 3`, `John 3:16-18`;
- `1st John 4:8`, `II Timothy 3:16`, `1 Cor 13:4`, `Ps 23`;
- joined forms such as `john3:16`, `1john4:8` and `psalm23`;
- `romans chapter 8 verse 28`;
- `turn with me to romans 8 28`;
- Spanish and French forms such as `Juan 3:16` and `Jean 3:16`.

The parser keeps the alias the speaker used and resolves it to a canonical book.
Book aliases come from `book_names.py`; the 269-entry catalogue in
`assets/bible/book_aliases.json` is loaded once and de-duplicated against
canonical names. Phrase rewrites in `book_replacements.py` run before alias
lookup, for example `gospel of John`, `book of psalms`, `apocalypse` and
`canticles`.

A direct reference is exact when the alias matches directly. Fuzzy book matches
are accepted below the certainty band but are not presented as calibrated
evidence. The parser checks no chapter or verse maximum; the corpus layer
validates the requested position and reports an invalid reference rather than
substituting a neighbour.

Ranges are capped at 200 verses. Invalid, unsupported and ambiguous explicit
references do not fall through to a different retrieval path.

## 3. Book catalogue and provenance — `book_names.py`

Every alias carries a category and a provenance value. The catalogue includes:

| Provenance | Meaning |
|---|---|
| `catalog:table` | Alias in the VSL book catalogue |
| `catalog:phrase` | Phrase rewrite applied before alias lookup |
| `corpus` | Canonical name used by the bundled KJV corpus |
| `semantic-map` | Spelling used by the semantic matrix |
| `external-convention` | Standard English or historical name outside the catalogue |
| `inferred` | Mechanically derived spoken form |
| `adaptation:nigerian-spoken` | VSL adaptation for a Nigerian spoken variant |

`book_names.provenance_records()` exposes one record per alias with its source
location, evidence status and confidence. `markdown_provenance_audit()` produces
the deterministic audit published in `docs/N1_9_1_ALIAS_PROVENANCE_AUDIT.md`.

The semantic map uses `Psalm` and `Song Of Solomon`; the KJV corpus uses `Psalms`
and `Solomon's Song`. `BOOK_EQUIVALENTS` maps between them without rewriting
either display label.

## 4. Shingle retrieval — `shingle.py`

The shingle path matches spoken quotations against the corpus with character
windows:

- short windows are seven characters with three characters of overlap;
- long windows are twelve characters with eight characters of overlap;
- both use a stride of four;
- the long window is used once the short candidate count reaches twelve;
- windows are de-duplicated with a set and tagged with the translation;
- normalisation keeps alphanumerics and whitespace and turns every other
  character into one space.

The score is `0.6 * coverage + 0.4 * (matched / total)`. With one matching
definition the two terms can coincide, so `ShingleIndex.report()` labels that
degeneracy rather than claiming a second ranking signal.

The verse-side index uses one FNV-1a hash per window and two tables, for seven-
and twelve-character windows. The corpus is indexed at every character position
so a quotation can begin mid-verse. Index-side text is whitespace-collapsed and
case-folded to keep punctuation and capitalisation from breaking matches. The
index builds lazily and is cached per translation; `unload()` exists for
benchmarks and memory tests.

## 5. Text retrieval — `lexical.py`

The text path uses Okapi BM25 with `k1 = 1.2` and `b = 0.75`.

- One document is built per canonical verse.
- Text is normalised with the same alphanumeric/whitespace rule as shingle
  retrieval, then split on whitespace and lower-cased for matching.
- `mode="fuzzy"` ranks by BM25.
- `mode="exact"` requires the normalised query as a contiguous phrase.

Confidence is a documented saturation (`value / (value + 6)`) so the UI has a
bounded number; it is not a calibrated probability. The index is built lazily on
the first text query and kept for the process.

## 6. Semantic retrieval — `semantic.py`

The semantic path is optional. It loads this resource layout under the
application resource root or `VSL_SEMANTIC_ROOT`:

```text
onnx_models/embeddinggemma/onnx/model_q4.onnx
onnx_models/embeddinggemma/tokenizer.json
vectors/verses_mapsorted_f32.bin
mappings/dual_embeddinggemma_map.json
```

The loader validates the matrix against the map's row count before importing
`onnxruntime` or `tokenizers`. The shipped graph exposes `sentence_embedding`
already pooled and L2-normalised, so the metric is an inner product and no
pooling is applied.

Fusion uses reciprocal-rank fusion with `k = 60`, list weights `0.75`/`0.25`,
secondary scoring `1.5`/`2.5`, `topK = 50` before fusion, a cap of 20 results and
a default minimum score of `0.6`. The matrix is translation-agnostic: each row
fuses the NKJV and NLT embedding of one verse id, so the translation argument
selects display text downstream.

When any resource is absent the path reports `resources-missing` with the missing
paths and never substitutes another model. A mis-sized matrix reports
`matrix-size-mismatch` before any runtime import.

## 7. Dispatch and coordination — `dispatch.py`

Every result carries an event/source label:
`transcription_shingle`, `transcription_semantic` or
`transcription_fast_path`.

The dispatcher applies a first-claim gate:

- a direct reference claims the utterance and suppresses shingle and semantic for
  the rest of it;
- shingle and semantic may both run in one utterance;
- each record is emitted once, by the path that claims it first;
- emission dedupe uses
  `emit_id|source|query|translation:book:chapter:verse|verses|queue_only|skip_queue`
  with a 350 ms window;
- semantic work is gated by concurrency, an unchanged query, the top verse
  already streamed and cross-path emission.

Python uses a lock plus per-utterance state to produce the same single-winner
behaviour. The gate also rejects stale results after a newer query.

## 8. Corpus and display mapping

`assets/bible/kjv.json` contains the public-domain KJV corpus:

- 66 books, 1,189 chapters and 31,102 verses;
- no duplicate ids and no empty verses;
- canonical ids in `Book.Chapter.Verse` form;
- display references in `Book Chapter:Verse[-End]` form.

`mapping.verse_row` produces the QML row. Retrieved verses use `index = -1` and
carry their canonical `id`, because they are not one of the six demonstration
passages. `map_candidates` preserves semantic identity fields alongside the
corpus record so diagnostics can distinguish the matrix row from the presented
verse.

The optional semantic pack holds 31,078 rows. `alignment.py` verifies that its
ids are the intersection of the NKJV and NLT sets; the 24-row difference from
the KJV corpus is accounted for by translation coverage rather than guessed
away.

## 9. Workspace integration

The integration is intentionally small:

- `qml/components/Field.qml` supports `submitOnEnter`/`submitted(text)` without
  changing the default Enter-to-finish-editing rule.
- `qml/workspaces/BookSearchPanel.qml` submits the query, renders retrieved rows
  (`index = -1`) and presents through `App.presentRow`.
- `qml/workspaces/DetectionsPanel.qml`, `QueuePanel.qml` and
  `LiveDisplayPanel.qml` use the same row handlers as the demonstration
  passages.
- `src/vsl/application/workspace.py` holds retrieval results, selection by
  canonical id and measured confidence. The six sample passages and their
  substring filter remain the empty-query state.
- `src/vsl/application/app.py` exposes `searchScriptures`, `presentRow` and
  `sendSelected`.

`PresentationService`, `ThemeModel`, `OutputManager`, `BroadcastRenderer`, NDI,
VSL Direct, HDMI and BLACK/CLEAR/RESTORE are not duplicated. A retrieved verse
is built as a `Verse` and presented through the same service as every other
passage.

## 10. Performance

`python -m vsl --bench-retrieval 7` writes `bench_out/retrieval.json`. The
figures below were measured on Windows 11, AMD64, Python 3.13.7.

| Stage | Measurement |
|---|---:|
| Corpus load (31,102 verses) | 442 ms, Python heap peak 18.7 MB, file 4.53 MB |
| Reference — first call | 11.1 ms |
| Reference — warm parse | 7.8 ms |
| Reference — miss | 0.06 ms |
| Shingle index build | 2,706 ms, 7,264,288 windows, 83.1 MB |
| Shingle query, warm | 1.9 ms retrieval + 0.05 ms mapping |
| Text index build | 926 ms, 12,449 terms, 25.5 tokens/verse average |
| Text query, warm | 2.3–2.5 ms |
| Semantic — missing pack | 0.001 ms (nothing loaded) |

End-to-end query averages over seven trials: `John 3:16` 0.13 ms;
`the lord is my shepherd` 0.19 ms; `put off the old man with his deeds` 2.13 ms;
`for god so loved the world` 2.59 ms; `grace and truth` 2.65 ms; `zzz qqq`
0.24 ms.

The indexes build lazily and are cached per translation. No speed-up is claimed
against another application; these are VSL measurements on this machine.

## 11. Tests

| Suite | Coverage |
|---|---|
| `test_retrieval_reference.py` | direct, numbered, abbreviated, joined, misspelled, bilingual and voice references; ranges; phrase aliases; no-max parsing; corpus resolution |
| `test_retrieval_shingle.py` | window parameters, stride, dedupe, long-window switch, tail formula, index lifecycle, quotation ranking |
| `test_retrieval_lexical.py` | BM25 constants, build/cache, exact vs fuzzy, score bounds, empty queries |
| `test_retrieval_semantic.py` | resource contract, lazy probe, `resources-missing`, matrix-size validation, cosine ranking, RRF and fusion |
| `test_retrieval_dispatch.py` | gate operands, source-to-path mapping, direct-wins, cross-path coexistence, suppression and emit dedupe |
| `test_retrieval_mapping.py` | corpus invariants, canonical ids, display references, dedupe keys, row/id mapping, range carry |
| `test_retrieval_integration.py` | fixture versioning, workspace rows, selection, queue, detections, presentation and Enter-to-live |
| `test_retrieval_book_aliases.py` | all 66 books, every alias, spoken adaptations, negatives and provenance records |

Shared acceptance cases live in `tests/fixtures/retrieval_queries.json`.
Semantic pack tests use `tests/fixtures/semantic_manifest.json` and skip when
the pack or ONNX runtime is absent.

## 12. Limitations

1. Semantic retrieval requires the optional resource pack. Without it the path
   reports the gap rather than substituting another model.
2. The shingle verse-side index is VSL's implementation; generation and scoring
   are tested directly, but quotation ranking is not a claim of equivalence with
   any other product.
3. BM25 is VSL's text path. Its confidence is a documented saturation, not a
   calibrated probability.
4. The semantic matrix has 31,078 rows while the KJV corpus has 31,102 verses.
   Alignment is reported, never forced.
5. Joined-reference repair, bilingual tables and ordinal book prefixes are
   covered by the parser tests.
