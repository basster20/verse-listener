# N-1.14.2 — Bible Translation Recovery

**Milestone:** N-1.14.2, Part A
**Scope:** native prototype (`native-prototype/`), not the frozen v1.0.0 release
**Source of the recovered text:** `<user>\AppData\Local\Pewbeam\_up_\BibleTranslations`
**Date:** 2026-12-04

## 1. What was recovered

The Pewbeam directory held six translation folders, each with three
representations of the same text:

```
<X>/<X>_bible.json     one nested object: {book: {chapter: {verse: text}}}
<X>/<X>_books/*.json   the same data split one file per book
<X>/<X>_bible.sql      a SQL dump: create table <x>(book_id, book, chapter, verse, text)
```

`<X>` is one of `ESV`, `KJV`, `NASB`, `NIV`, `NKJV`, `NLT`. 408 files in total.

The nested `_bible.json` was chosen as the conversion source: it is the smallest
complete representation and needs no SQL parser. The `_books` and `.sql`
representations were read to confirm they carry the same text (Genesis 1:1–3 in
all three matches for every edition).

KJV was already bundled by VSL and was **not** overwritten; the recovered KJV
copy was used only as a numbering cross-check (31,102 verses, identical to the
bundled corpus).

## 2. Inventory (measured, not assumed)

All six files are UTF-8 without BOM, contain no replacement characters and no
control characters. "Non-ASCII rows" counts verse rows containing typographic
quotes, apostrophes or other extended characters; those characters survive into
the corpus unchanged.

| Edition | Source bytes | Books | Chapters | Verse rows in corpus | Verses absent vs KJV numbering | Edition-only verses | Non-ASCII rows |
|---|---|---|---|---|---|---|---|
| ESV | 4,781,143 | 66 | 1,189 | 31,086 | 17 | 1 | 9,268 |
| KJV | 4,846,087 | 66 | 1,189 | 31,102 | 0 | 0 | 0 |
| NASB | 4,919,293 | 66 | 1,189 | 31,090 | 13 | 1 | 10,781 |
| NIV | 4,731,550 | 66 | 1,189 | 31,087 | 16 | 1 | 12,380 |
| NKJV | 4,856,039 | 66 | 1,189 | 31,102 | 0 | 0 | 11,511 |
| NLT | 4,916,679 | 66 | 1,189 | 31,064 | 40 | 2 | 14,248 |

Two behaviours of the dump mattered and are handled explicitly:

1. **Empty-string verse placeholders.** ESV/NASB/NIV/NLT keep the key of a verse
   their edition omits and give it `""` (Matthew 17:21, Matthew 18:11,
   Mark 9:44/46, Acts 8:37, Romans 16:24, …). 17, 13, 16 and 16 placeholders
   respectively. These are omissions. The converter drops the row and counts it
   as an absent canonical verse; it never substitutes KJV text.
2. **Edition-only verse numbers.** `3 John 1:15` (ESV, NASB, NIV, NLT) and
   `Revelation 12:18` (NLT) are printed by those editions but do not exist in
   KJV's numbering. They are preserved as published so verse numbering is not
   rewritten, and are reported.

NLT has 40 absent verses but only 16 placeholders, i.e. 24 KJV-numbered verses
the edition simply does not carry at all.

## 3. Conversion

`scripts/import_bible_corpora.py` converts a dump into the corpus shape VSL
already loads:

```json
{"books": [66 canonical names], "verses": [[book, chapter, verse, text], ...],
 "id": "...", "title": "...", "language": "English", "licence": "...",
 "source": "...", "source_edition": "...", "copyright": "...", "note": "..."}
```

It aligns the two book spellings that differ between Pewbeam and the VSL corpus:

* `Psalm` → `Psalms`
* `Song Of Solomon` → `Solomon's Song`

and it refuses to write a corpus when a canonical book or chapter is missing, a
chapter does not start at verse 1, references are duplicated, text is damaged, or
more than 5 % of canonical verses are absent — the same structural bar
`vsl.retrieval.translations.validate_payload` applies to operator imports. Every
written row was checked against that validator after conversion.

Sorting is canonical (book order, chapter, verse), so `Corpus.book_rows` and
chapter navigation behave exactly as they do for KJV/ASV/OYCB/BIUO/BSRK.

Run:

```
.venv/Scripts/python.exe scripts/import_bible_corpora.py --report logs/n1_14_2_corpora.json
```

Output (2026-12-04):

```
ESV:  66 books, 1189 chapters, 31,086 verses; absent canonical 17; edition-only 1; omitted placeholders 17; non-ASCII rows 9268
KJV:  bundled by VSL already; not overwritten
NASB: 66 books, 1189 chapters, 31,090 verses; absent canonical 13; edition-only 1; omitted placeholders 13; non-ASCII rows 10781
NIV:  66 books, 1189 chapters, 31,087 verses; absent canonical 16; edition-only 1; omitted placeholders 16; non-ASCII rows 12380
NKJV: 66 books, 1189 chapters, 31,102 verses; absent canonical 0; edition-only 0; omitted placeholders 0; non-ASCII rows 11511
NLT:  66 books, 1189 chapters, 31,064 verses; absent canonical 40; edition-only 2; omitted placeholders 16; non-ASCII rows 14248
updated assets/bible/SHA256SUMS (10 corpora)
```

## 4. Integration through the existing architecture

No second translation system was introduced.

* **Discovery** is the existing `vsl.retrieval.corpus.available_translations()`,
  which scans `assets/bible` (source checkout) or `<_MEIPASS>/assets/bible`
  (packaged build). The five new files are ordinary corpus files there.
* **Loading** is the existing `Corpus` parser; no new loader, index or schema.
* **Selection** is the existing `WorkspaceState.setBibleTranslation()`, which
  switches the shared corpus and re-resolves the live reference.
* **Catalogue** is the existing `vsl.retrieval.translations.CATALOG`. The five
  restricted entries became `bundled: True`, `status: "installed"`, with real
  `source`, `source_edition`, `copyright` and per-edition verse statistics. Their
  `rights_status` values were **not** changed (`awaiting-authorization` for
  NASB/NIV/NLT/NKJV, `not-authorized-for-ai` for ESV), so the catalogue still
  records that clearance is outstanding even though the prototype carries the
  text for validation. No release is produced from this milestone.
* **Semantic retrieval** is untouched: the KJV-only vector index and the
  one-to-one `book.chapter.verse` mapping still drive semantic results; the new
  corpora only supply display text for a resolved reference.

Book aliases (`Psalm`, `Song Of Solomon`, `Song of Songs`, `Canticles`, …)
already resolve through `vsl.retrieval.book_names`, and the corpus stores the
canonical spellings, so spoken and typed references hit the new translations
without new alias work.

### Absent verses are reported, never fabricated

`Corpus.verse()` / `resolve_exact()` return nothing for a verse the edition does
not carry (e.g. ESV Matthew 17:21), while `Corpus.resolve()` still returns the
nearest existing verse so a live passage stays on screen. That is the existing
KJV↔ASV behaviour, now exercised by five more editions.

## 5. Packaging

* The corpora live in `assets/bible/*.json`; `packaging/vsl.spec` already ships
  the whole `assets` tree as onedir data, so source-tree and packaged
  (`_internal/assets/bible`) discovery use the same code path.
* Nothing references the Pewbeam directory at runtime. The converter reads it
  once, on the developer machine, and the corpora are self-contained.
* One file per translation: no duplicated corpus, no per-book copies, no `.sql`
  copy shipped.
* `assets/bible/SHA256SUMS` regenerated; the new entries are

```
a233c9911edbe30fed27679267599f773c5b22ce52750f2997f4938fbedb50c9  esv.json
37c61ad3b7928df383a00fa1e10520ff68d0eebcf7cad9983787be580b703f56  nasb.json
a70557d2163b403c004c834e5f67c3d9529193a1689767eebf276f4866a2d434  niv.json
38250b269681867022ab6909bad112d0c34c704b5df8e7ee10a4e1e2537d668a  nkjv.json
55c85ae373c2f36deb725ece27218fe66e314c1bf32de576b56c66f1125c194e  nlt.json
```

## 6. Files changed

| File | Change |
|---|---|
| `scripts/import_bible_corpora.py` | **new** — Pewbeam → VSL corpus converter with validation and reporting |
| `assets/bible/esv.json`, `nasb.json`, `niv.json`, `nkjv.json`, `nlt.json` | **new** — converted corpora |
| `assets/bible/SHA256SUMS` | regenerated for 10 corpora |
| `src/vsl/retrieval/translations.py` | catalogue entries for the five editions (source, edition, copyright, measured stats); module docstring corrected |
| `qml/panels/SettingsOverlay.qml` | catalogue description no longer claims the copyrighted editions are never packaged |
| `tests/test_n1142_recovery_and_startup.py` | **new** — corpus identity, Unicode, absent-verse, switching and catalogue tests |
| `tests/test_n1110_product_expansion.py`, `tests/test_n1111_multilingual_navigation.py` | updated assertions for the new install state (rights status still uncleared) |

## 7. Verification

`tests/test_n1142_recovery_and_startup.py` (all passing):

* every recovered id is discovered by `available_translations()`;
* per edition: 66 books, 1,189 chapters, expected verse count, all chapters
  start at verse 1, `validate_payload` accepts it with < 5 % missing;
* `Psalms` has 150 chapters and `Solomon's Song 1:1` resolves in every edition;
* typographic quotes survive, no `U+FFFD`;
* ESV Matthew 17:21 is absent, `resolve_exact` returns `None`, `resolve` returns
  the nearest verse, and the validator reports the 17 absences;
* KJV, ASV, Yoruba, Igbo and Hausa still load and still differ from each other;
* the workspace switches KJV → NKJV → Yoruba with the reference preserved and
  the displayed text actually changing.
