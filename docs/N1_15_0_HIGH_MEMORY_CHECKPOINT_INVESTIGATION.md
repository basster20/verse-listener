# N-1.15.0 — High-Memory Checkpoint Investigation

**Machine:** Dell Latitude 5401 · Intel Core i5-9400H · 16.95 GB RAM · Intel UHD 630 · Windows 11 Pro 10.0.26300
**Runtime:** Python 3.13.7 · PySide6/Qt 6.12.0 · nemotron-speech-streaming-en-0.6b Q8_0
**Worktree:** `native-prototype/` · no version bump, no release built, no push

All measurements in this report were taken in this worktree on this machine. Temporary probes and raw
snapshots are in `bench_out/n1150_*` and are not product artefacts.

---

## 1. Method

Each checkpoint was sampled with `psutil.Process.memory_full_info()` and
`psutil.Process.memory_info()`:

* **RSS** — resident working set. File-backed pages (the 95 MB semantic matrix, DLLs) are included.
* **Private** — Windows commit charge (`PagefileUsage`), not "private physical memory"; it can exceed RSS.
* **USS** — unique resident pages for that process only. Available on this Windows build.
* **Peak WS** — process peak working set.
* **Python objects** — `len(gc.get_objects())`, used as a cheap retained-object signal.

`PSS` is not exposed by `psutil` on Windows, so it is **not reported**. RSS values for VSL and
`nemo-speech.exe` are reported separately and their simple sum is labelled `totalRss`; that sum
double-counts shared DLL/runtime pages and is **not** physical-memory consumption. `USS` is the
better per-process physical indicator; the two processes' USS values can be added without that
double-count.

Two Qt environments were used deliberately:

* `QT_QPA_PLATFORM=offscreen` + `QT_QUICK_BACKEND=software` — reproducible headless UI runs. This
  environment has a rendering pathology (see §4.4) that must not be mistaken for product growth.
* `QT_QPA_PLATFORM=windows` with the normal RHI backend — production rendering path, operator window
  not shown, hidden broadcast canvas only.

Cold/warm application process restarts were not repeated for every checkpoint. The ASR runtime,
semantic index, translation caches and NDI sender each have their own repeat/cycle measurement below.

---

## 2. Checkpoint results

### 2.1 Application and operator UI (offscreen software)

| Checkpoint | VSL RSS | VSL private | USS | Observation |
|---|---:|---:|---:|---|
| Python process start | 20.5 MB | 11.8 MB | 10.0 MB | Interpreter + psutil/numpy imports not yet loaded |
| Qt platform ready | 163.2 MB | 573.6 MB | 116.4 MB | PySide6/Qt committed; large private reservation vs small RSS |
| `AppController` constructed | 179.6 MB | 595.2 MB | 123.6 MB | Includes hidden broadcast `QQuickView` host |
| Operator `Main.qml` loaded and shown | 272.0 MB | 695.0 MB | 209.0 MB | +92.4 MB RSS for operator scene/QML |
| Semantic reference search (no semantic load) | 273.5 MB | 696.5 MB | 209.8 MB | `john 3:16` resolves as an explicit reference |
| After 100 operator searches | 404.9 MB | 829.4 MB | 341.7 MB | **Measurement artefact, §4.4** |
| All eight editions switched | 526.9 MB | 951.3 MB | 464.1 MB | Corpus objects only; indexes not built |
| 100 presentations | 645.3 MB | 1,071.6 MB | 583.0 MB | **Measurement artefact, §4.4** |
| Two output windows opened | 651.7 MB | 1,106.2 MB | 588.7 MB | +6.4 MB RSS |
| NDI first start | 669.1 MB | 1,150.0 MB | 605.3 MB | +17.4 MB including 1080p grab buffers |
| NDI stopped | 656.5 MB | 1,110.1 MB | 592.3 MB | Sender resources released |
| NDI cycles 2–5 | 671.6 / 656.7 MB | 1,152.4 / 1,110.1 MB | 607.4 / 592.4 MB | Stable across five starts/stops |

### 2.2 Semantic index in isolation

| Checkpoint | RSS | Private | USS | Objects |
|---|---:|---:|---:|---:|
| Before import/load | 20.8 MB | 11.8 MB | 10.3 MB | 14,109 |
| `ensure()` complete (map, memmap, ONNX session, tokenizer) | 248.6 MB | 444.8 MB | 207.0 MB | 27,289 |
| After first 10 queries (full matrix touched) | 344.2 MB | 478.5 MB | 209.6 MB | 27,294 |
| After 200 queries | 345.2 MB | 478.5 MB | 210.5 MB | 27,294 |
| `semantic.unload()` + `gc.collect()` | 345.2 MB | 478.5 MB | 210.5 MB | 26,830 |

* The 95.6 MB jump between `ensure()` and the tenth query is the 31,078 × 768 float32 memmap being
  demand-paged during the first full scan. It is file-backed data, not an anonymous leak.
* Query 10 → 200 is flat (+1.0 MB). The ONNX Runtime arena reached its working size and no
  per-query retention was found.
* `unload()` drops Python references but RSS is not returned to the OS during the process lifetime.
  This matters for a second index instance, not for normal operation (one index per process).

### 2.3 ASR client and `nemo-speech.exe`

Direct `NemotronListener(use_mic=False)` replay of a real 16 kHz recording; no microphone used.
The combined USS in this table is 30.5 MB (VSL) + 337.8 MB (server) = 368.3 MB at ready.

| Checkpoint | VSL RSS | VSL private | `nemo-speech.exe` RSS | Server private | Server USS | Combined RSS |
|---|---:|---:|---:|---:|---:|---:|
| Before listener | 43.5 MB | 256.1 MB | — | — | — | 43.5 MB |
| Runtime + Q8_0 model ready | 47.2 MB | 257.5 MB | 899.5 MB | 3,123.1 MB | 337.8 MB | 954.2 MB |
| Listening, t+0 s | 47.6 MB | 258.2 MB | 907.4 MB | 3,123.2 MB | 338.2 MB | 955.0 MB |
| Listening, t+180 s | 48.2 MB | 258.4 MB | 907.8 MB | 3,123.2 MB | 338.4 MB | 956.0 MB |
| Listener stopped | 48.2 MB | 258.2 MB | 907.8 MB | 3,123.2 MB | 338.4 MB | 955.9 MB |

* The VSL client grew **0.6 MB** over 180 s of continuous replay; the server grew **0.4 MB**.
* The server is deliberately kept alive for the next Listen cycle: three start/feed/stop cycles reused
  the same PID and the same ~944 MB working set.
* The server's private/commit value (~3.1 GB) is far above its 900 MB working set and 338 MB USS. It is
  reserved/committed address space plus model mapping, not 3.1 GB of physical RAM. This distinction is
  essential when comparing Task Manager's "Commit size" with RSS.
* After the parent Python process exited, no `nemo-speech.exe` remained. No orphan process was found.

### 2.4 Translation switching and retrieval indexes

Query: `"do not be anxious about anything"` (ordinary text, not a book-name reference), one query per
edition. Before the fix, every edition built and retained a corpus, BM25 index and shingle index.

| Checkpoint | Before RSS | Before private | After RSS | After private |
|---|---:|---:|---:|---:|
| Controller ready (no indexes) | 167.8 MB | 574.0 MB | 168.0 MB | 574.4 MB |
| KJV + semantic + indexes | 612.0 MB | 946.3 MB | 611.9 MB | 944.4 MB |
| NKJV | 735.3 MB | 1,063.6 MB | 734.3 MB | 1,061.3 MB |
| NIV | 841.8 MB | 1,168.5 MB | 839.0 MB | 1,165.8 MB |
| NLT | 955.3 MB | 1,282.3 MB | 858.2 MB | 1,184.9 MB |
| ESV | 1,064.0 MB | 1,391.6 MB | 864.2 MB | 1,190.6 MB |
| NASB | 1,180.9 MB | 1,508.5 MB | 864.2 MB | 1,190.6 MB |
| Yoruba | 1,298.5 MB | 1,626.6 MB | 870.5 MB | 1,197.8 MB |
| Igbo | **1,420.0 MB** | **1,748.2 MB** | **876.7 MB** | **1,203.6 MB** |
| Caches explicitly unloaded | 551.1 MB | 882.2 MB | 555.5 MB | 893.0 MB |

The unfixed run held all eight editions and indexes simultaneously and ended at 1.42 GB RSS /
1.75 GB private. The fixed run retains the pinned KJV plus two recent editions and ends at 877 MB RSS /
1.20 GB private. See `N1_15_0_MEMORY_OPTIMIZATION_REPORT.md`.

### 2.5 Navigation, presentations and overlays

Production (`windows`) backend, operator window not shown:

| Checkpoint | RSS | Private | USS |
|---|---:|---:|---:|
| Controller ready | 199.2 MB | 608.6 MB | 136.4 MB |
| 10 verse presentations | 249.8 MB | 649.8 MB | 173.9 MB |
| 50 presentations | 251.9 MB | 651.8 MB | 175.4 MB |
| 100 presentations | 251.9 MB | 651.8 MB | 175.4 MB |

The first ten changes load the KJV corpus and build the visible text/layout caches; after that the
production renderer is flat. The same run with the hidden broadcast renderer removed was flat at
209.1 MB after its first-change corpus load.

Offscreen software backend over 30 overlay open/close cycles (settings, alerts, outputs), no
broadcast renderer:

| Checkpoint | RSS | Private | USS |
|---|---:|---:|---:|
| Ready | 273.8 MB | 702.9 MB | 207.7 MB |
| Settings ×10 | 276.4 MB | 705.4 MB | 209.7 MB |
| Alerts ×10 | 276.5 MB | 705.4 MB | 209.7 MB |
| Outputs ×10 | 276.5 MB | 705.4 MB | 209.7 MB |
| Workspace feature switching ×10 | 277.6 MB | 707.3 MB | 211.3 MB |

Overlays allocate/release their QML content and settle within ~2.6 MB after 30 cycles; no per-open
growth was found.

### 2.6 NDI

In the production-backend combined run:

| Checkpoint | VSL RSS | VSL private | USS |
|---|---:|---:|---:|
| Before NDI | 781.0 MB | 1,099.9 MB | 591.5 MB |
| NDI running (5 s) | 797.6 MB | 1,142.8 MB | 607.1 MB |
| NDI stopped | 782.9 MB | 1,100.6 MB | 592.3 MB |

NDI costs ~16.8 MB RSS / 15.6 MB USS while live and releases it on stop. Five start/stop cycles in the
full app were stable (671.6 MB running / 656.7 MB stopped each cycle, no cumulative growth).
Resolution changes and a real external receiver were not available; see §6.

---

## 3. Root causes

### 3.1 Translation-scoped retrieval caches had no bound (confirmed, fixed)

`corpus._loaded`, `lexical._indexes` and `shingle._indexes` were ordinary dictionaries that retained
every edition ever used. Each edition costs roughly:

* corpus records/by-id: **~17–20 MB RSS**
* BM25 index: **~70–75 MB RSS** (including its phrase list and posting arrays)
* shingle index: **83.1 MB** of window hashes/owners (reported by `ShingleIndex.report()`)

A text query against a new edition builds both indexes. In the N-1.13.0 30-minute run, a translation
switch occurred every five presentations; each newly queried edition added a step of roughly
+95–148 MB, and after eight editions the process plateaued near 865 MB. That is the previously
"bounded but unexplained" 244 → 865 MB rise: **the memory was retained, not leaked**, and it was
retained per translation. The earlier isolated "translation switch" probe did not reproduce it because
it did not issue a text query against each newly selected edition.

### 3.2 Semantic pack is a large but bounded one-time cost (confirmed, retained)

The 95 MB float32 matrix, ONNX Runtime Q4 session and tokenizer cost ~250 MB RSS before queries and
~344 MB after the first full scan. This is necessary for semantic retrieval and is unchanged. The
matrix is a read-only memmap; `np.asarray(matrix[start:start+chunk], dtype=np.float32)` shares memory
with the memmap (verified with `np.shares_memory`), so there is no per-query 12 MB block copy to remove.
The ONNX arena reaches a steady state by query 10 and is flat through query 200.

### 3.3 Presentation growth in the offscreen/software harness is a measurement artefact

With `QT_QPA_PLATFORM=offscreen` and `QT_QUICK_BACKEND=software`, each presentation change retained
~1.2 MB in the hidden broadcast canvas path:

* offscreen, broadcast canvas present: 279.3 → 403.5 MB over 100 changes (~1.24 MB/change, no plateau)
* offscreen, broadcast canvas removed: 170.7 → 191.8 MB, then flat
* production Windows/RHI backend, broadcast canvas present: 199.2 → 251.9 MB, then flat after ~10

The matching per-change quantum and the absence of growth without the renderer identify a software
renderer/Qt scene-graph retention issue, not a Python or product-data leak. This matters because the
old `--bench-memory` path and headless audits used the software backend. Production RHI measurements
must not be inferred from them.

### 3.4 ASR model server dominates the combined footprint (confirmed, not optimised)

`nemo-speech.exe` is ~900 MB RSS / ~338 MB USS at model-ready and stays there while listening. The VSL
client is <50 MB and flat. Keeping this runtime alive across Listen/Stop is correct reuse; restarting
it per session would add seconds and a new ~900 MB allocation without releasing physical pages
reliably. The model and RNNT right-context are production configuration and were not changed.

### 3.5 No per-operation leak found in the bounded paths

Python object counts were flat during 100 presentations, 200 semantic searches, 180 s of ASR replay
and NDI cycles. The only unbounded retained structure found was the translation cache (fixed) and the
adapter's `_finalized` dict, which kept every committed utterance while only the last 200 could ever be
displayed (fixed; see §2.3 of the optimisation report).

---

## 4. Expected versus unexpected

| Behaviour | Classification |
|---|---|
| Qt/PySide private commit ≫ RSS at startup | Expected Windows commit accounting |
| Semantic matrix pages increase RSS on first scan | Expected file-backed demand paging |
| Semantic arena flat after ~10 queries | Expected allocator warm-up |
| ASR server ~900 MB RSS, stable | Expected model/runtime cost |
| NDI +15–17 MB while live, released on stop | Expected grab/sender buffers |
| All eight translations retaining ~110 MB each | **Unexpected; fixed** |
| Adapter retaining every final dict | **Unexpected; fixed** |
| Offscreen software broadcast growth per repaint | **Harness artefact; not production** |
| `controller.deleteLater()` not returning RSS in a single-session probe | Expected for a process that exits immediately afterwards; OS reclaims |
| 244 → 865 MB in the N-1.13.0 long run | Explained by translation index retention; no evidence of a native leak |

---

## 5. Checkpoints not fully exercised

The following require hardware or a longer run than was possible here and are **not** claimed as
validated:

* Live microphone → VAD → Nemotron → transcript (synthetic 16 kHz replay was used instead).
* External NDI receiver, receiver-side buffering, cable reconnect and resolution change (local sender
  start/stop only).
* HDMI output and physical display scanout.
* GPU/driver memory: not attributable with `psutil`; Qt RHI/GPU allocations are only visible in RSS and
  were not separately instrumented.
* A fresh 30-minute all-subsystem stability run after the fix. The prior run was re-analysed and its
  workload reproduced in shorter checkpoints; see `N1_15_0_MEMORY_GROWTH_ANALYSIS.md`.
* Cold boot vs warm file-cache startup of the packaged `VSL.exe`; source launches were used.

---

## 6. Evidence

* `bench_out/n1150_app_baseline.jsonl` — full offscreen app checkpoint walk.
* `bench_out/n1150_iso_semantic.out`, `n1150_iso_queries.out`, `n1150_iso_present.out` — isolation.
* `bench_out/n1150_cache_probe.out`, `n1150_cache_after.out` — eight-edition before/after.
* `bench_out/n1150_asr_baseline.jsonl` — 180 s ASR replay.
* `bench_out/n1150_combined.out` — production-backend semantic + NDI + ASR combined.
* `bench_out/n1150_iso_present_windows.out`, `n1150_iso_present_nobcast.out` — backend attribution.
