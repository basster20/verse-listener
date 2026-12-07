# N-1.15.0 — Memory Growth Analysis

**Machine:** Dell Latitude 5401 · Windows 11 Pro 10.0.26300 · Python 3.13.7 · Qt 6.12.0
**Scope:** sustained ASR, semantic queries, translation switching, navigation/presentations, NDI
start/stop, overlays and the prior 30-minute 244 → 865 MB observation.

All numbers below are measured in this worktree. Where a workload could not be repeated for the full
duration/hardware, that is stated explicitly.

---

## 1. Prior 244 → 865 MB observation

The N-1.13.0 stability run applied 4,352 presentations over 1,798 s, switched translation every five
presentations, kept a real NDI sender and microphone/ASR active, and restarted NDI 19 times. RSS rose
from 244.5 MB to 867.8 MB in steps (+48 MB at startup, +148/+95 MB near 226/236 s, +100 MB at 309 s,
+95/+91 MB at 699/714 s), then was flat at 862.7–867.8 MB for the last 600 s.

This study identifies the mechanism that produces exactly that shape:

1. A text query against a newly selected translation builds a corpus (~17–20 MB), a BM25 index
   (~70–75 MB) and a shingle index (**83.1 MB**).
2. The three caches were unbounded dictionaries, so every edition stayed resident for the process
   lifetime.
3. Once all editions in the rotation had been queried, no further growth was possible — hence the
   flat final 600 s.

Measured eight-edition cost before the fix: **1,420.0 MB RSS / 1,748.2 MB private** in one process
(semantic included). Clearing the three caches released **868.9 MB RSS** in the same process. That is
retained data, not a native leak.

The earlier isolated translation-switch probe did not reproduce the steps because it did not issue a
text query against each newly selected edition; it only exercised the corpus/selection path. This
study corrects that methodology.

A fresh 30-minute all-subsystem run was **not** performed. The mechanism is established by the
per-edition measurements, the caches' contents before/after, and the prior run's own workload. The
exact step-by-step ordering of the old run remains a historical inference, not a replayed trace.

---

## 2. Sustained semantic queries

Direct `SemanticIndex.search()` with ten varied ordinary phrases, repeated to 200 queries:

| Queries | RSS | Private | USS | Python objects |
|---:|---:|---:|---:|---:|
| 0 (ready) | 248.6 MB | 444.8 MB | 207.0 MB | 27,289 |
| 10 | 344.2 MB | 478.5 MB | 209.6 MB | 27,294 |
| 20 | 344.4 MB | 478.5 MB | 209.9 MB | 27,294 |
| 50 | 344.7 MB | 478.5 MB | 210.1 MB | 27,294 |
| 100 | 345.2 MB | 478.5 MB | 210.5 MB | 27,294 |
| 150 | 345.2 MB | 478.5 MB | 210.5 MB | 27,294 |
| 200 | 345.2 MB | 478.5 MB | 210.5 MB | 27,294 |

Pattern: **rise then plateau**. The +95.6 MB between ready and query 10 is the read-only 95.4 MB
memmap becoming resident as the full matrix is scanned; queries 10–200 add 1.0 MB total. No
per-query retained object or array was found. Python objects are constant.

The ONNX arena, tokenizer and output arrays reach a stable working size. `unload()` drops references
but does not return RSS to the OS; this is allocator behaviour, not growth while the index is in use.

---

## 3. Sustained ASR / continuous transcription

Production model, `NemotronListener(use_mic=False)`, real 16 kHz human recording replayed in 100 ms
blocks with silence gaps for 180 s. Two utterances finalized.

| Time | VSL RSS | `nemo-speech.exe` RSS | Combined RSS | Server USS |
|---:|---:|---:|---:|---:|
| Ready | 47.2 MB | 899.5 MB | 954.2 MB | 337.8 MB |
| +0 s | 47.6 MB | 907.4 MB | 955.0 MB | 338.2 MB |
| +30 s | 47.8 MB | 907.1 MB | 954.9 MB | 337.9 MB |
| +60 s | 48.0 MB | 907.5 MB | 955.5 MB | 338.1 MB |
| +90 s | 48.2 MB | 907.5 MB | 955.7 MB | 338.1 MB |
| +120 s | 48.3 MB | 907.5 MB | 955.8 MB | 338.1 MB |
| +150 s | 48.2 MB | 907.7 MB | 955.9 MB | 338.3 MB |
| +180 s | 48.2 MB | 907.8 MB | 956.0 MB | 338.4 MB |
| Stop | 48.2 MB | 907.8 MB | 955.9 MB | 338.4 MB |

VSL client +0.6 MB over 180 s; server +0.4 MB. Three Listen/feed/Stop cycles reused the same server PID
and stayed at ~944 MB RSS in a separate run. No per-request accumulation was found.

**Limitation:** replay is not a live microphone. Room audio, VAD segmentation and device callbacks were
not exercised here; the N-1.13.0 run had the live microphone connected and also reported a flat server
at 899.7–900.3 MB. No evidence of ASR growth was found in either.

---

## 4. Navigation, presentations and overlays

| Workload | Result | Classification |
|---|---|---|
| 100 presentations, Windows/RHI, hidden broadcast canvas | 199.2 → 251.9 MB, flat after ~10 | Bounded one-time caches (`+52.7 MB`) |
| 100 presentations, Windows/RHI, no broadcast canvas | 170.7 → 209.1 MB, flat after ~10 | KJV corpus load + text caches (`+20.3 MB`) |
| 100 presentations, offscreen/software with hidden canvas | 279.3 → 403.5 MB, no plateau (~1.24 MB/change) | **Harness artefact** |
| 30 overlay open/close cycles (settings/alerts/outputs) | 273.8 → 276.5 MB | Bounded (`+2.6 MB`) |
| 30 workspace feature switches | → 277.6 MB | Bounded (`+1.2 MB`) |

The production presentation path is flat after its initial caches. The offscreen software growth is
reproduced only with the software renderer and disappears when the hidden broadcast renderer is
removed; production uses the normal RHI backend and plateaued. It is not a product leak, but it is a
real hazard for benchmarks that use `--bench-memory`/offscreen audits.

---

## 5. NDI

Five full-app start/stop cycles with 1080p canvas:

| Cycle | Running RSS | Stopped RSS |
|---:|---:|---:|
| 1 | 669.1 MB | 656.5 MB |
| 2 | 671.6 MB | 656.7 MB |
| 3 | 671.6 MB | 656.7 MB |
| 4 | 671.6 MB | 656.7 MB |
| 5 | 671.6 MB | 656.7 MB |

Each start costs ~15–17 MB while live; each stop returns to the same baseline. No cumulative growth
across cycles. A single 5 s production-backend NDI run measured +16.8 MB RSS / +15.6 MB USS, fully
released on stop.

**Not validated:** external receiver, cable reconnect, resolution changes and long-duration NDI. Those
require hardware not present in this environment.

---

## 6. Translation switching after the fix

The caches are now bounded to KJV + two most recent editions. Eight-edition run:

| Edition | RSS after fix |
|---|---:|
| KJV | 611.9 MB |
| NKJV | 734.3 MB |
| NIV | 839.0 MB |
| NLT | 858.2 MB |
| ESV | 864.2 MB |
| NASB | 864.2 MB |
| Yoruba | 870.5 MB |
| Igbo | 876.7 MB |

After the third distinct edition, further editions cost only the ~6–20 MB corpus/working delta because
an old index is evicted as the new one is built. The process stabilises below 900 MB instead of climbing
to 1.42 GB. Cache contents at the end: `['igbo', 'kjv', 'yoruba']`.

The trade-off is a ~4.2–4.5 s rebuild on the first text query that returns to an evicted edition
(measured; warm queries 31–35 ms). See `N1_15_0_MEMORY_OPTIMIZATION_REPORT.md` §2.4.

---

## 7. Leak classification

| Suspect | Finding | Verdict |
|---|---|---|
| Python heap / retained objects | Object counts flat across 100 presentations, 200 semantic queries, 180 s ASR, NDI cycles; only intentional caches and the adapter dict grew | No Python leak found |
| ASR client buffers | Flat over 180 s and Listen/Stop cycles | Bounded |
| ASR server requests | Flat 899.5 → 907.8 MB over 180 s, same PID across cycles | Bounded |
| Semantic session/arena | Flat after query 10 through 200 | Bounded |
| Corpus/index caches | Unbounded before; each edition ~105–120 MB | **Fixed** |
| Adapter final history | `_finalized` retained every utterance forever | **Fixed** |
| Qt scene graph / presentation | Production flat; offscreen software grows per repaint | Harness artefact; no product change |
| NDI sender | Live cost released on every stop | Bounded |
| Overlays/features | +2.6 MB over 30 cycles, stable | Bounded |
| Repeated listen/stop | Same server reused; client flat | Bounded |

**Conclusion:** the known sustained rise is a bounded-retention problem in the translation caches
(now fixed), not an unbounded per-operation leak. No evidence of a slow native leak was found in the
paths that could be exercised.

---

## 8. Remaining uncertainty

* No fresh 30-minute live microphone + receiver + NDI resolution-change run was possible.
* GPU/driver allocations are not separately attributable.
* The exact historical step timing of the N-1.13.0 run was not replayed; its workload and cache
  contents explain the magnitude and plateau.
* Rebuild latency for evicted editions is a measured trade-off, not a hidden regression.
