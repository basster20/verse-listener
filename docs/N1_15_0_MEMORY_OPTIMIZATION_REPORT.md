# N-1.15.0 — Memory Optimization Report

**Worktree:** `native-prototype/` · **Version unchanged** · **No release built or pushed**
**Machine:** Dell Latitude 5401 · Windows 11 Pro 10.0.26300 · Python 3.13.7 · Qt 6.12.0

Only evidence-supported changes were made. No model, threshold, ranking, vector mapping, verse text,
translation, output resolution or NDI behaviour was changed.

---

## 1. Summary

| # | Optimization | Measured effect | Status |
|---|---|---|---|
| 1 | Bound translation-scoped corpus/BM25/shingle caches to KJV + two most recent editions | Eight-edition steady state **1,420.0 → 876.7 MB RSS** (−543.3 MB, −38.3%); private **1,748.2 → 1,203.6 MB** (−544.6 MB, −31.2%); USS **1,255.1 → 709.8 MB** (−545.3 MB, −43.4%) | Implemented, tested |
| 2 | Drop adapter `_finalized` entries when they leave the 200-utterance display window | Removes an unbounded per-utterance dict (not separately measurable in short runs). Bound asserted by test at 250 finals → 200 entries | Implemented, tested |
| 3 | Removed no production code; corrected stale cache-lifetime comments | None claimed | Documentation only |

No other change produced a measurable RAM reduction. Candidates investigated and rejected are in §5.
The previous 244 → 865 MB sustained rise is explained by optimization 1; it was retained data, not a
leak. See `N1_15_0_MEMORY_GROWTH_ANALYSIS.md`.

---

## 2. Optimization 1 — bounded translation working set

### 2.1 Problem and evidence

`corpus._loaded`, `lexical._indexes` and `shingle._indexes` were unbounded dictionaries. A text query
against a translation builds three objects:

| Object | Measured cost |
|---|---:|
| Parsed corpus (31,102 records + `by_id`) | ~17–20 MB RSS |
| BM25 index | ~70–75 MB RSS |
| Shingle index | 83.1 MB (7,264,288 windows, reported by the index) |

Each edition a session queried added ~105–120 MB and none was ever released. Cycling all eight
editions in one process measured **1,420.0 MB RSS / 1,748.2 MB private**. Explicitly clearing all three
caches released **868.9 MB RSS** in the same process, proving the memory was retained cache data rather
than native leakage.

The N-1.13.0 stability workload switched translation every five presentations. That is exactly the
workload that accumulates these indexes; the step pattern (+95–148 MB per new edition, then a plateau
after all editions were resident) matches the observed 244 → 865 MB rise.

### 2.2 Change

Added `src/vsl/retrieval/cache.py`:

* an `OrderedDict` LRU helper;
* KJV pinned (`PINNED = ("kjv",)`) because it is the default edition;
* `MAX_TRANSLATION_CACHES = 3` — KJV plus the two most recently used editions;
* eviction of the least-recently-used **unpinned** edition when a fourth edition is inserted.

`corpus.load()`, `lexical.index_for()` and `shingle.index_for()` now use the helper. A cached lookup
promotes the edition to most-recently-used. `unload()` still clears each cache completely for tests and
benchmarks. The caches remain independent: evicting a corpus does not invalidate a live index object,
and rebuilding an index produces the same immutable data as a first load.

### 2.3 Before / after

Same workload: one ordinary text query per edition, all eight editions, semantic index loaded, no ASR
or NDI in this process.

| Checkpoint | Before RSS | After RSS | Before private | After private | Before USS | After USS |
|---|---:|---:|---:|---:|---:|---:|
| Controller ready | 167.8 | 168.0 | 574.0 | 574.4 | 116.8 | 117.0 |
| KJV + semantic + indexes | 612.0 | 611.9 | 946.3 | 944.4 | 445.8 | 445.6 |
| NKJV | 735.3 | 734.3 | 1,063.6 | 1,061.3 | 568.4 | 567.3 |
| NIV | 841.8 | 839.0 | 1,168.5 | 1,165.8 | 674.9 | 672.0 |
| NLT | 955.3 | 858.2 | 1,282.3 | 1,184.9 | 788.9 | 691.8 |
| ESV | 1,064.0 | 864.2 | 1,391.6 | 1,190.6 | 899.6 | 697.2 |
| NASB | 1,180.9 | 864.2 | 1,508.5 | 1,190.6 | 1,016.5 | 697.2 |
| Yoruba | 1,298.5 | 870.5 | 1,626.6 | 1,197.8 | 1,134.0 | 703.5 |
| Igbo | **1,420.0** | **876.7** | **1,748.2** | **1,203.6** | **1,255.1** | **709.8** |
| Explicit cache clear | 551.1 | 555.5 | 882.2 | 893.0 | 384.7 | 389.0 |

**Peak saving: 543.3 MB RSS, 544.6 MB private, 545.3 MB USS.** The retained set after all eight were
visited was `['igbo', 'kjv', 'yoruba']` (KJV pinned plus the two most recent), and Python objects fell
from 341,916 to 186,388 at the final checkpoint.

The saving is bounded by design: after the three-edition working set is populated, adding more
editions does not grow the caches.

### 2.4 Latency trade-off (measured)

Evicted editions are rebuilt on their next text query. Direct engine measurements on this machine:

| Query | Time |
|---|---:|
| KJV first text query (also loads semantic index) | **6,259 ms** |
| KJV warm query | **34.6 ms** |
| NKJV first query (new edition) | **4,275 ms** |
| NIV first query | **4,210 ms** |
| NLT first query (evicts NKJV) | **4,323 ms** |
| KJV warm query after eviction of other editions | **30.9 ms** |
| NKJV query again after it was evicted (4th distinct edition) | **4,465 ms** |

First use of any edition already paid ~4.2 s before this change; the change only adds that rebuild
when returning to a fourth or older edition. Warm queries remain ~31–35 ms. Translation switching
itself (without a text query) only loads the ~17–20 MB corpus; the indexes are built by the first text
query. The LRU lookup itself measured 239 ms per 1,000,000 hits (0.24 µs/hit), negligible against a
31–35 ms query.

This is a real responsiveness trade-off in a pathological rotation through more than three editions.
It was accepted because (a) the prior behaviour retained >1 GB unnecessarily, (b) all eight editions
remain fully available, (c) no result or ranking changes, and (d) the common KJV + two-edition working
set stays instant. A future disk-backed index could remove the rebuild cost without raising steady-
state RAM, but that is a separate design and was not attempted here.

### 2.5 Quality and reliability

* No corpus text, verse count, book alias, ranking formula, threshold, RRF constant, KJV-derived vector
  or Yoruba/Igbo mapping was changed.
* All eight editions still loaded and returned results in the after run.
* Rebuilding an evicted index is deterministic and produces the same index content as the first build;
  the cache only controls lifetime.
* Tests added for the LRU bound, KJV pinning, promotion on hit and the real-corpus working-set bound.

---

## 3. Optimization 2 — bounded ASR final history

`TranscriptAdapter` kept `_finalized` entries forever while `_final_order` retained only the last 200
utterance keys. Every committed utterance therefore kept its text/dict alive for the entire listening
session even though older entries could never be displayed again.

The trim now removes evicted keys from `_finalized` as well:

```python
for expired in self._final_order[:-200]:
    self._finalized.pop(expired, None)
del self._final_order[:-200]
```

Test `test_committed_finals_are_bounded_for_a_long_session` feeds 250 finals and asserts both the
order and dict contain exactly 200, with the oldest visible entry at utterance 51.

No short-run RSS change is claimed: the measured 180 s session was already flat (VSL client +0.6 MB)
and only produced a few finals. This is a long-session correctness/boundedness fix, not the source of
the 244 → 865 MB rise.

---

## 4. What did not change

| Area | Status |
|---|---|
| Nemotron model, Q8_0, RNNT right-context 1 | Unchanged |
| NeMo-Speech.cpp runtime | Unchanged |
| ASR server lifetime across Listen/Stop | Unchanged; measured as correct reuse (same PID, flat RSS) |
| Semantic ONNX model, memmap, thresholds, ranking | Unchanged |
| KJV-pinned vector provenance / Yoruba-Igbo mapping | Unchanged |
| NDI resolution, frame rate, sender behaviour | Unchanged |
| Output windows, QML, themes, overlays | Unchanged |
| Corpus/verse content | Unchanged |

---

## 5. Candidates investigated and rejected

| Candidate | Evidence | Decision |
|---|---|---|
| `rank_vectors` copies 4096-row blocks | `np.asarray(memmap_slice, dtype=np.float32)` shares memory (`np.shares_memory == True`); no anonymous 12 MB copy per block | No change |
| ONNX input/output name lookups per query | Warm query 31–35 ms; no measurable memory contribution | Not worth a change in this task |
| ONNX `enable_cpu_mem_arena=False` | Semantic RSS flat after query 10; arena is bounded, not growing | No change; latency risk |
| Semantic map `texts` parse | Transient only; measured ready RSS 248.6 MB before vs 248.1 MB after a trial skip, no steady benefit | Reverted; not claimed |
| Unload semantic index after idle | 344 MB would need a multi-second reload on next semantic query; no evidence this is desirable | Retained |
| Shrink NDI frame buffers/resolution | NDI is mandatory and quality must not be reduced; live cost is only ~17 MB | No change |
| Restart ASR server on Stop | Would cost ~900 MB re-allocation and seconds; current server is flat across cycles | No change |
| Offscreen presentation growth | Reproduced only with `QT_QUICK_BACKEND=software`; production RHI plateaus | No product change; benchmark guidance added |
| Corpus cache size 2 instead of 3 | Would save another ~100–120 MB but make two-edition back-and-forth rebuild | Kept 3 for responsiveness |

---

## 6. Validation and limitations

* Targeted tests (retrieval mapping, ASR adapter, semantic navigation, multilingual navigation,
  voice translation commands) passed.
* Full suite: **1,878 collected / 1,868 passed / 10 skipped / 0 failed** (exit 0), recorded in
  `N1_15_0_REGRESSION_REPORT.md`.
* No physical microphone, external NDI receiver or HDMI display was available; live capture,
  receiver-side memory and scanout are not validated.
* Whole-process CPU before/after was not separately benchmarked. The added hot-path work is one LRU
  lookup per retrieval (measured 0.24 µs/hit); the change removes index rebuilds for the common
  working set. Transcription, presentation and NDI code paths are unchanged.
* All memory figures are process measurements from this machine, not estimates.
