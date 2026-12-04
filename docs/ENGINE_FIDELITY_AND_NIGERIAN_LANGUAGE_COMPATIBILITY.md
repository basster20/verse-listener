# Retrieval fidelity and Nigerian spoken-language compatibility

This document records how VSL keeps four retrieval paths consistent while
accepting the ways Nigerian speakers actually name Scripture. It describes the
current implementation, not a comparison with another application.

Run everything from `native-prototype/` with the project virtualenv:

```bash
.venv/Scripts/python.exe -m pytest
.venv/Scripts/python.exe -m vsl --bench-retrieval 10
.venv/Scripts/python.exe -m vsl.retrieval.book_names --markdown
.venv/Scripts/python.exe -m vsl.retrieval.spoken_variants --json
```

## 1. Scope and evidence

The audit covers the retrieval package:

| Area | Module |
|---|---|
| Reference parsing | `retrieval/reference.py` |
| Book identities and aliases | `retrieval/book_names.py` |
| Phrase rewrites | `retrieval/book_replacements.py` |
| Nigerian spoken variants | `retrieval/spoken_variants.py` |
| Shingle retrieval | `retrieval/shingle.py` |
| Text retrieval | `retrieval/lexical.py` |
| Semantic retrieval | `retrieval/semantic.py` |
| Dispatch | `retrieval/dispatch.py` |
| Display mapping | `retrieval/mapping.py` |

Evidence is the VSL source, the bundled 66-book KJV corpus, the VSL book-alias
catalogue, the Nigerian adaptation table and measurements of this implementation
on this machine. No speed-up, accuracy or parity percentage is claimed against
another product.

The retrieval package does not import Qt. Its tests exercise it directly; the
workspace and presentation tests exercise the integration.

## 2. Provenance vocabulary

Every alias record carries one provenance value and one evidence status.

| Provenance | Meaning |
|---|---|
| `catalog:table` | Entry in `assets/bible/book_aliases.json` |
| `catalog:phrase` | Phrase rewrite in `book_replacements.BOOK_REPLACEMENTS` |
| `catalog:fuzzy` | Accepted by the fuzzy book scorer |
| `corpus` | Canonical KJV book name |
| `semantic-map` | Book spelling used by the semantic matrix |
| `external-convention` | Standard English or historical name outside the catalogue |
| `inferred` | Mechanically derived spoken form |
| `adaptation:nigerian-spoken` | VSL adaptation for a Nigerian spoken variant |

Evidence statuses are `Catalogued`, `Directly observed`,
`Inferred from implementation evidence`, `VSL-only addition` and `Unresolved`.
The distinction matters: an inferred alias must never be presented as a
catalogue entry, and a Nigerian adaptation must never be presented as
implementation evidence.

`book_names.provenance_records()` returns one record per alias with its
category, source location, evidence status and confidence. Records currently
number 310 across 66 books; the raw alias table has 269 entries, 262 of which
add a unique spelling after canonical-name de-duplication.

## 3. Direct reference engine

The parser recognises:

- `John 3:16`, `John 3`, `John 3:16-18`;
- `1st John 4:8`, `II Timothy 3:16`, `1 Cor 13:4`, `Ps 23`;
- joined forms `john3:16`, `1john4:8`, `psalm23`;
- `romans chapter 8 verse 28`, `turn with me to romans 8 28`;
- Spanish and French forms.

Normalisation strips accents, lower-cases and collapses whitespace. Book
resolution tries:

1. the exact alias;
2. the catalogue phrase rewrite;
3. the declared Nigerian spoken adaptation;
4. the fuzzy scorer, with a tie at the top treated as ambiguity rather than a
   match.

A book number may be detached (`1st john`) or attached (`1john`, `1sa`). The
book class is letters-only, and the catalogue carries compact forms. Invalid
ordinals such as `4 john`, `1 acts` and `1 romans` are rejected with a reason;
they are not fuzzy-matched into a neighbour.

Ranges are capped at 200 verses. A reference is resolved against the selected
translation's corpus; an unavailable verse is reported, not replaced.

## 4. Book-name layer

The layers are ordered, and only the raw query is authoritative input:

1. **Raw query** — stored, never rewritten (`raw_input`, `result["query"]`).
2. **Catalogue and phrase recognition** — exact aliases first, then phrase
   rewrites, then the fuzzy scorer.
3. **Nigerian spoken adaptation** — exact declared forms, consulted before the
   fuzzy heuristic so a declared mapping is not overridden by a prefix guess.
4. **Canonical identity** — the corpus book id used for every lookup;
   `semantic_name` is retained for the matrix namespace.
5. **Presentation** — the mapping layer turns the id into the display row.

Namespace differences are resolved by lookup, never by rewriting data:
`Psalm → Psalms`, `Song Of Solomon → Solomon's Song`.
`book_names.BOOK_EQUIVALENTS` is the single equivalence table.

A canonical spelling is reported as `corpus`; a permission/alias entry as
`catalog:table`; a phrase rewrite as `catalog:phrase`; a declared Nigerian form
as `adaptation:nigerian-spoken`. A result never claims a stronger source than
the layer that accepted it.

## 5. Shingle retrieval

`shingle.py` uses character windows:

- short windows: 7 characters, 3 overlap;
- long windows: 12 characters, 8 overlap;
- stride: 4;
- switch to long windows when the short candidate count reaches 12;
- normalisation keeps alphanumerics and whitespace and turns every other
  character into one space.

The score is `0.6 * coverage + 0.4 * (matched / total)`. The verse-side index is
VSL's own implementation, built lazily per translation. Index-side text is
whitespace-collapsed and case-folded so punctuation and capitalisation do not
break a match. `ShingleIndex.report()` labels the single-definition degeneracy
when coverage and matched/total coincide instead of claiming two signals.

## 6. Text and semantic retrieval

Text retrieval uses Okapi BM25 with `k1 = 1.2`, `b = 0.75`, one document per
verse, and a documented confidence saturation (`value / (value + 6)`).
`mode="exact"` requires a contiguous normalised phrase; `mode="fuzzy"` ranks by
BM25.

Semantic retrieval is optional and resource-gated. It requires:

```text
onnx_models/embeddinggemma/onnx/model_q4.onnx
onnx_models/embeddinggemma/tokenizer.json
vectors/verses_mapsorted_f32.bin
mappings/dual_embeddinggemma_map.json
```

The loader validates the matrix against the map row count before importing the
runtime. The graph exposes a pooled, L2-normalised `sentence_embedding`, so the
metric is an inner product. Fusion uses RRF with `k = 60`, weights 0.75/0.25,
secondary scores 1.5/2.5, `topK = 50`, a 20-result cap and a 0.6 minimum score.

The matrix is translation-agnostic: each row fuses the NKJV and NLT embedding of
one verse id, and the selected translation supplies display text downstream.
When a resource is missing the path returns `resources-missing` and the engine
does not substitute another model. A mis-sized matrix returns
`matrix-size-mismatch`.

The matrix has 31,078 rows; the KJV corpus has 31,102 verses. `alignment.py`
reports the intersection and the 24-verse difference. It is never filled by
guesswork.

## 7. Nigerian spoken variants

`spoken_variants.py` is a declared, reviewed table. It is not a generated
spelling fuzzer.

Examples include:

| Spoken/transcribed form | Canonical book |
|---|---|
| `abakuk` | Habakkuk |
| `james` variants | James |
| `revelations` | Revelation |
| `song` | Solomon's Song |

Each adaptation carries its own provenance and evidence status. Exact catalogue
aliases win over an adaptation; an adaptation wins over a fuzzy prefix or
edit-distance guess. If the same spelling appears in both tables, the catalogue
entry is authoritative and the record says so.

The table can be inspected with:

```bash
.venv/Scripts/python.exe -m vsl.retrieval.spoken_variants --json
```

It is deliberately small. A new entry requires a declared source and a test;
the parser does not accept arbitrary Nigerian spellings by fuzzy matching.

## 8. Dispatch

The first-claim gate is per utterance:

- a direct reference claims the utterance and suppresses shingle/semantic;
- shingle and semantic may run in one utterance;
- each record is emitted once, by the path that claims it first;
- emission dedupe uses
  `emit_id|source|query|translation:book:chapter:verse|verses|queue_only|skip_queue`
  with a 350 ms window;
- semantic work is concurrency-gated and rejects an unchanged query, a top verse
  already streamed, and stale results after a newer query.

## 9. Regression coverage

| Suite | Coverage |
|---|---|
| `test_retrieval_book_aliases.py` | every book, every alias, spoken variants, negatives, provenance records |
| `test_retrieval_reference.py` | direct, numbered, abbreviated, joined, misspelled, bilingual and voice references; ranges; phrase aliases |
| `test_retrieval_shingle.py` | windows, stride, dedupe, long-window switch, tail, index lifecycle |
| `test_retrieval_lexical.py` | BM25 constants, exact vs fuzzy, score bounds |
| `test_retrieval_semantic.py` | resource contract, lazy load, size validation, fusion |
| `test_retrieval_dispatch.py` | gate operands, direct-wins, suppression, dedupe |
| `test_retrieval_mapping.py` | corpus invariants, ids, display refs, row mapping |
| `test_retrieval_integration.py` | workspace rows, selection, queue, presentation |
| `test_retrieval_n194_corrections.py` | semantic paraphrase and stale-result behaviour |

The alias inventory is also published as
`docs/N1_9_1_ALIAS_PROVENANCE_AUDIT.md`, generated by
`book_names.markdown_provenance_audit()`.

## 10. Limits

1. No Nigerian sermon corpus with a reference transcript is available, so no
   accent-specific WER claim is made.
2. The spoken-variant table is declared, not statistically learned.
3. BM25 confidence is a saturation, not a calibrated probability.
4. The semantic pack is optional; without it the semantic path reports a gap.
5. The shingle verse-side index is VSL's implementation; its ranking is tested
   directly, not claimed equivalent to another engine.
6. A catalogue alias that duplicates a spoken adaptation wins by design; the
   result reports the catalogue provenance rather than relabelling it.
