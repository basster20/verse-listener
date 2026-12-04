# N-1.9.3 — Retrieval review and acceptance

This document records the current review criteria and acceptance evidence for
VSL Scripture retrieval. It covers the parser, book catalogue, shingle, text,
semantic and dispatch paths.

Run from `native-prototype/`:

```bash
.venv/Scripts/python.exe -m pytest -q tests/test_retrieval_*.py
.venv/Scripts/python.exe -m vsl --bench-retrieval 7
.venv/Scripts/python.exe -m vsl.retrieval.book_names --markdown
```

## 1. Acceptance criteria

1. Every canonical book parses by name and resolves to the bundled corpus.
2. Every catalogue alias resolves to its declared book; no alias is silently
   reassigned.
3. A rejected form (`4 john`, `1 acts`, `ecclesiasticus`) is reported as
   unsupported, never fuzzy-matched to a neighbour.
4. A direct reference is exact and does not fall through to a different path.
5. A range is capped at 200 verses and an invalid chapter/verse is reported, not
   substituted.
6. A retrieved row and a manually browsed row present through the same
   `PresentationService` and display mapping.
7. An ineligible candidate cannot reach air.
8. A stale or duplicate result cannot overwrite a newer presentation.
9. A missing semantic pack is reported as `resources-missing`; it is not
   replaced by another model.
10. Every result carries its path, canonical id, score basis and evidence.

## 2. Book catalogue

The catalogue is `assets/bible/book_aliases.json`:

- 269 raw alias entries;
- 262 unique spellings after canonical-name de-duplication;
- 310 provenance records across 66 books;
- every record carries a category, source location, evidence status and
  confidence.

`test_retrieval_book_aliases.py` checks every alias against its intended book,
every canonical book against the corpus, the rejected forms, the spoken
adaptations and the record schema.

The raw table and the de-duplicated inventory are different counts by design.
The inventory key `catalog_table_entries` reports the raw table; `catalogued_aliases`
reports unique catalogue spellings after de-duplication.

## 3. Direct references

Covered forms:

- chapter only, chapter and verse, and ranges;
- numbered, ordinal and Roman-numeral books;
- joined forms (`john3:16`, `1john4:8`);
- abbreviations and compact forms (`1sa`, `ps 23`);
- voice framing (`turn with me to romans 8 28`);
- Spanish and French book names;
- invalid ordinal books and unsupported books.

The parser stores `raw_input`, `recognised_alias`, `alias_category`,
`alias_provenance`, `canonical_book_id` and `canonical_book_name`. The raw query
is never rewritten.

A tie at the top of the fuzzy scorer is ambiguity, not a match. A weak fuzzy
match is not presented as exact evidence.

## 4. Path behaviour

| Path | Acceptance |
|---|---|
| reference | exact parse, no fallthrough, 200-verse cap |
| shingle | quotation ranking, coverage score, lazy index |
| text | BM25 ranking, exact and fuzzy modes |
| semantic | resource validation, inner-product ranking, RRF fusion |

`auto` order and suppression are tested through the engine. A direct reference
claims its utterance. Shingle and semantic can coexist, but each record is
emitted once by its first claimant. Emission dedupe uses the 350 ms key.

Semantic retrieval is optional. On a machine without the resource pack, the
semantic tests skip or report `resources-missing`; the text path remains
available and its results stay separately identified.

## 5. Score and evidence

Every result exposes:

- `path` — reference, shingle, text or semantic;
- canonical id and display reference;
- score and score basis;
- `evidence` fields describing the accepted alias and path;
- eligibility.

Confidence is not a calibrated probability. The direct path uses literal 1.0
for an exact reference; shingle uses its coverage formula; text uses a
documented saturation; semantic uses the fused score. The UI must not present
these as the same kind of certainty.

## 6. Known limitations

1. The semantic pack is not present on every development machine, so semantic
   acceptance is conditional on the pack and ONNX runtime.
2. The fuzzy scorer is prefix/edit-distance based; a weak match is labelled as
   inferred, not exact.
3. BM25 can return a plausible but ineligible result for an ordinary sentence;
   eligibility, not score alone, prevents it reaching air.
4. The shingle verse-side index is VSL's implementation; its ranking is tested
   directly, not claimed equivalent to another engine.
5. No Nigerian sermon corpus with a reference transcript is available; spoken
   adaptation coverage is structural, not an accent-specific WER claim.
6. Three semantic paraphrase tests require the optional pack and are reported
   as environment-limited when it is absent.

## 7. Reproduction

```bash
.venv/Scripts/python.exe -m pytest -q tests/test_retrieval_book_aliases.py
.venv/Scripts/python.exe -m pytest -q tests/test_retrieval_reference.py
.venv/Scripts/python.exe -m pytest -q tests/test_retrieval_shingle.py
.venv/Scripts/python.exe -m pytest -q tests/test_retrieval_lexical.py
.venv/Scripts/python.exe -m pytest -q tests/test_retrieval_semantic.py
.venv/Scripts/python.exe -m pytest -q tests/test_retrieval_dispatch.py
.venv/Scripts/python.exe -m pytest -q tests/test_retrieval_mapping.py
.venv/Scripts/python.exe -m pytest -q tests/test_retrieval_integration.py
```

The alias audit is generated with:

```bash
.venv/Scripts/python.exe -m vsl.retrieval.book_names --markdown
```
