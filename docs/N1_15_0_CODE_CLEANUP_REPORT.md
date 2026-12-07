# N-1.15.0 — Code Cleanup Report

**Scope:** dead/obsolete code review performed alongside the memory investigation.
**Rule applied:** no code was removed merely because static analysis could not see a reference. Dynamic
QML, Qt registration, packaging and test-only references were checked before any deletion.

---

## 1. Files changed

| File | Change |
|---|---|
| `src/vsl/retrieval/cache.py` | **New.** Small shared OrderedDict LRU helper (`cached`, `remember`), KJV pinning, limit 3. |
| `src/vsl/retrieval/corpus.py` | Cache is an `OrderedDict`; lookups promote; inserts evict; docstring corrected from "keep it for the process". |
| `src/vsl/retrieval/lexical.py` | Same bounded LRU for BM25 indexes; docstring corrected. |
| `src/vsl/retrieval/shingle.py` | Same bounded LRU for shingle indexes. |
| `src/vsl/asr/adapter.py` | Evicted final-order keys are also removed from `_finalized`, bounding per-session retention. |
| `tests/test_retrieval_mapping.py` | Tests for LRU bound, KJV pinning, hit promotion and real corpus working set. |
| `tests/test_n110_asr.py` | Test that 250 committed finals retain only the 200 displayable entries. |

No other production file was modified for N-1.15.0. No model, QML, output, corpus, translation or
packaging file changed.

---

## 2. Review performed

Checked `src/vsl/` and `qml/` for:

* unused imports and duplicate helpers in the files changed;
* unreachable/deprecated-looking branches and milestone comments;
* stale cache-lifetime comments;
* dynamic references from QML (`App.*` properties/slots), Qt `@Property`/`@Slot`, packaging and tests;
* repeated initialization and abandoned compatibility paths.

Commands used included targeted `rg`/`grep` for `TODO|FIXME|obsolete|deprecated|legacy|unused|milestone`
and full-suite import/test collection. No linter or dead-code analyser (ruff/vulture/pyflakes) is
installed in this environment, so no tool-based "unused" claim is made.

### Findings

* **Stale comments:** `corpus.load()` and `lexical.py` said corpora/indexes were kept "for the process".
  That became false after bounding the caches. Both were corrected. This is documentation accuracy,
  not an optimisation claim.
* **Duplicate cache-lifetime logic:** the same three unbounded dictionaries existed in corpus, lexical
  and shingle. They now share one helper instead of three ad-hoc eviction loops.
* **No proven dead code:** legacy alias/recovery branches in `asr/capture.py`, `application/app.py`,
  `application/navigation.py` and the `book_names` provenance reports are still reachable from existing
  recovery/alias tests or documented compatibility paths. They were retained.
* **No unused QML components/properties removed:** QML symbols are dynamically resolved through
  `App`, `Design` and object names; static text search is not sufficient proof of disuse.
* **No dependencies removed:** the changed code uses only the standard library (`collections`,
  `typing`); existing dependencies are untouched.

---

## 3. What was retained and why

| Item | Reason retained |
|---|---|
| `semantic.unload()` | Used by tests/benchmarks; not wired to idle eviction (would add multi-second reload). |
| ONNX input/output name lookups | Small CPU cost, no measured memory benefit from caching; avoiding risk. |
| `read_map()` `texts` view | Used by alignment; a trial skip showed no measurable steady RSS benefit, so it was reverted. |
| KJV corpus/index pinning | Default edition; keeps common-path translation switching instant. |
| Corpus/lexical/shingle `unload()` | Test and benchmark reset hooks; still useful and cheap. |
| Legacy alias/recovery code | Covered by explicit compatibility and recovery tests; no proof of disuse. |
| NDI/QML output lifecycle code | Production feature; memory measurements did not justify changing it. |

---

## 4. Cleanliness of the change

* No new dependency.
* No global mutable state beyond the existing per-module caches (now bounded).
* No QML or Qt object lifecycle changes.
* New module is small, typed and documented; its policy (KJV pinned, limit 3) is in one place.
* Test-only private access is limited to the existing caches (`_loaded`, `_finalized`) and is explicitly
  about the invariant being added.
* Temporary measurement probes live under ignored `bench_out/` and are not part of the product.

---

## 5. Remaining cleanup opportunities (not done)

* The three retrieval index implementations still have separate `unload()` functions; a single
  retrieval-cache registry could make cross-cache clearing atomic. That is a refactor, not a measured
  memory improvement, so it was not done.
* `semantic.py` re-queries ONNX input/output names per embedding. Caching them is a small CPU cleanup,
  but it was not measured as a memory win and was left alone.
* Build-time index serialization would remove the ~4.2 s rebuild for an evicted translation. It is a
  new on-disk format and packaging concern, outside this efficiency pass.

No cosmetic cleanup was counted as a RAM optimisation.
