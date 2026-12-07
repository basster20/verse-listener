# N-1.15.3 — Ten-Minute Sustained-Use Memory Investigation

**Project:** Verse Listener native prototype  
**Date:** 2026-12-05  
**Scope:** Investigate and repair the gradual RAM increase seen during active use, then repeat the identical workload.

## 1. Executive summary

The actual application ran a continuous 10-minute simulated sermon workload
twice: once unchanged as a baseline, and once after a source change. Both runs
used the real `AppController`, operator QML, Windows Qt Quick/RHI, the normal
Nemotron startup path, production right context 1, the existing reference and
retrieval logic, all eight translations, NDI, and the production output
windows.

- **The observed large growth is not a per-presentation Python leak.** VSL RSS
  rose in steps from 806 MB after warm-up to a 1,428 MB sampled peak, then fell
  to 1,346 MB at the end and 1,314 MB after 30 s idle. Python objects and
  `tracemalloc` did not grow with presentation count; the retained-state probe
  showed every intended history at or below its bound.
- **One genuine unbounded retention defect was found and fixed.** The streaming
  coordinator kept one `_seen_revision` and one `_presented` entry per utterance
  forever. A 250-utterance test failed with 250 entries before the fix and
  passes with zero after it.
- **That defect was not the cause of the 1.3 GB plateau.** Its entries are tiny
  at 150 utterances, and the post-fix RSS was statistically unchanged (final
  1,386 MB vs 1,346 MB; peak 1,413 MB vs 1,428 MB; run-to-run variance). The
  report does not claim a leak repair that the measurements do not support.
- **The large one-time cost is expected cache/edition/QML warm-up.** KJV +
  semantic + first paint is ~425 MB; each edition’s corpus/BM25/shingle is
  ~105–120 MB under the N-1.15.0 three-edition bound; the first Qt slide paint
  and subsequent text/layout caches add the rest. Memory settles rather than
  growing linearly for the measured 10 minutes.
- **The plateau is bounded but large:** ~1.3 GB VSL RSS (~1.1 GB USS), ~900 MB
  Nemotron RSS (~338 MB USS), ~2.33 GB combined RSS peak (~1.53 GB combined USS
  peak). RSS double-counts shared/file-backed pages; USS is the better physical
  estimate.

## 2. Preserved architecture

No C++, Rust, Tauri, pybind11 or ctypes was introduced. The run used
Python/PySide6/Qt Quick, the existing Bible retrieval/presentation stack,
Nemotron English 0.6B Q8_0 at right context 1, the existing semantic engine,
all KJV/NKJV/NIV/NLT/ESV/NASB/Yoruba/Igbo editions, the existing NDI/output
architecture, and the N-1.15.0 KJV-pinned three-edition cache policy. No
threshold, ranking, vector provenance, Bible text, translation mapping or
transcript policy was changed. No forced periodic GC was added.

## 3. Method

### Harness

`bench_out/n1153_sustained.py` is a diagnostic harness, not a product entry
point. It:

- creates the real `AppController` with `open_outputs` enabled;
- shows the real `qml/Main.qml`;
- calls the normal controller startup when the model is enabled, which starts
  the production `nemo-speech.exe` through the existing ownership/runtime path;
- calls `AsrService._handle_raw`, the same slot reached by the production
  `AsrService.rawEvent` signal, with deterministic `partial` and `final` events;
- drives references, verse/chapter navigation, back, translation switching,
  lexical search, explicit semantic lookup, reading-follow, NDI start/stop and
  both output windows;
- samples every 5 s and writes CSV/JSON plus per-child rows.

The exact sequence is in `N1_15_3_TEST_WORKLOAD.md`. The run command was:

```bash
cd native-prototype
PYTHONIOENCODING=utf-8 QT_QPA_PLATFORM=windows \
  .venv/Scripts/python.exe bench_out/n1153_sustained.py \
  --out bench_out/n1153_baseline --tag baseline --seconds 600 --sample 5
# after the fix:
  ... --out bench_out/n1153_after --tag after --seconds 600 --sample 5
```

The one-time warm-up (KJV lexical/shingle/semantic plus first QML paint) was
deliberately separated from the sustained-use slope. It is legitimate first-use
allocation; the workload itself still built the other editions on demand and
never preloaded all of them.

### Measurements

Every sample records VSL RSS, private commit, USS, peak working set, VMS, Python
object counts, GC generation counts, `tracemalloc`, Nemotron and every other
child separately, combined process-tree sums, system commit and pagefile. The
CSV columns are documented by their headers in
`N1_15_3_MEMORY_BASELINE.csv` / `_AFTER_FIX.csv`.

One limitation: the sampler itself scans Python objects; that small diagnostic
allocation is included in both runs, and the `gc.collect()` after idle is
reported separately (`collected=0`, no RSS effect).

## 4. Baseline findings

### Process split

At T0: VSL 806.1 MB RSS, Nemotron 899.7 MB RSS, one `conhost.exe` 7.5 MB.
Nemotron’s private commit was ~3.12 GB and USS ~338 MB; its RSS is not Python
memory. At the end, Windows had trimmed the baseline Nemotron working set to
679.4 MB while its USS stayed ~338 MB. The after run kept Nemotron at ~899 MB
RSS with the same USS. This is working-set behaviour, not a model-size change.

### Growth shape

The baseline was stepwise, not linear:

| Point | VSL RSS | VSL private | VSL USS |
|---|---:|---:|---:|
| QML shown | 376.2 | 778.7 | 288.1 |
| App/model ready | 380.8 | 782.9 | 291.8 |
| After KJV/semantic/first paint | 806.1 | 1,136.9 | 601.7 |
| T0 activity start | 806.1 | 1,136.9 | 601.7 |
| 46.8 s (NKJV) | 923.9 | 1,302.5 | 717.6 |
| 85.1 s (first search/index) | 1,105.9 | 1,488.1 | 901.5 |
| 159.7 s (missing/reference transition) | 1,261.0 | 1,644.4 | 1,056.5 |
| 425.3 s peak | 1,427.8 | 1,785.2 | 1,193.9 |
| 600.2 s workload end | 1,346.0 | 1,721.5 | 1,108.7 |
| +30 s idle | 1,313.7 | 1,662.9 | 1,077.8 |

The absolute T0-to-end change was +539.9 MB (+67.0%), or 54.0 MB/min over the
600 s window. The 5-second maximum step was +169.4 MB at the search/index/QML
step; this is not a leak rate. Comparable workload actions produced the same
steps in the after run.

The 600 s end is below the 425 s peak, and the 30 s idle sample is lower again.
This is the central evidence against an unbounded continuous leak: a leak would
not release 80–115 MB while the application remained idle with no workload.

### Python evidence

- Objects: 122,155 at T0 → 189,140 at shutdown. The rise is corpus/index
  wrappers and retained cached structures, not per-presentation objects.
- `tracemalloc` peak 516.5 MB, final 220.0 MB. The final `gc.collect()` after
  idle collected 0 objects and did not change RSS.
- The retained-state probe (added for the after run) found:
  adapter 150/200, service finals 40, workspace live 20, detections 30,
  queue 0, navigation history 20, follow latency 13/200, coordinator 0.

### Functional baseline

150 finals/300 partials, 109 presentation revisions, 14 explicit references
(12 accepted, 2 intentional missing-edition probes), 11 successful translation
switches covering all eight editions, 4 lexical and 3 semantic searches, 2 NDI
starts/2 stops, output windows opened, no harness errors. Yoruba and Igbo
diacritics appeared in presented text. `Acts 8:37` in NIV/Yoruba left the prior
reference unchanged and did not substitute KJV.

## 5. Confirmed cause and fix

### Cause

`StreamingRetrievalCoordinator.finish()` removed only the request id. Its
`_presented` (presented row identity per utterance) and `_seen_revision`
(maximum revision per utterance) dictionaries were never pruned, so a long
listening session retained two keys per utterance for its lifetime. This is an
unbounded application-owned metadata structure, independently of whether the
request itself had ended.

### Fix

`src/vsl/asr/coordinator.py` now removes all three per-utterance entries in
`finish()`. A new utterance already calls `finish()` on every other request;
final events and handled final events already call `finish()`. The revision and
duplicate-presentation checks remain active for the current utterance; the
adapter still blocks late partials after a final. No transcript event is dropped
and no navigation precedence changes.

### Regression proof

`tests/test_n110_asr.py::test_coordinator_does_not_retain_metadata_for_finished_utterances`
failed before the change with `250 <= 1` and passes after it. The entire test
file’s coordinator tests pass.

## 6. After-fix run and comparison

The identical workload completed in `bench_out/n1153_after`, with the same 150
finals, 300 partials, 109 presentation revisions, all translations, searches,
NDI starts/stops and no harness errors. The coordinator dictionaries were 0 at
the end.

| Metric | Before | After |
|---|---:|---:|
| T0 VSL RSS | 806.1 MB | 812.3 MB |
| Peak sampled VSL RSS | 1,427.8 MB | 1,412.6 MB |
| Final VSL RSS | 1,346.0 MB | 1,386.2 MB |
| Final VSL private commit | 1,721.5 MB | 1,741.0 MB |
| Nemotron peak RSS | 899.7 MB | 899.5 MB |
| Combined peak RSS | 2,335.1 MB | 2,319.7 MB |
| Growth per minute | 54.0 MB | 57.4 MB |
| Retained at +30 s idle | 507.7 MB | 526.6 MB |
| After process shutdown | process gone | process gone |

The after result does **not** show a meaningful RSS reduction. That is expected:
the fixed dictionaries were not the resource creating the 1.3 GB plateau. The
platform keeps the edition/index/Qt caches; N-1.15.0 intentionally preserves
that bounded cache policy. The correct conclusion is therefore:

1. the specific unbounded metadata defect is fixed and structurally verified;
2. the large 10-minute memory curve is a one-time cache warm-up to a plateau,
   not a continuous Python leak;
3. the plateau is bounded but high, and further reduction would require a
   separate, carefully measured cache/lifecycle change rather than an arbitrary
   cap.

The detailed table and RSS/private/USS explanation are in
`N1_15_3_MEMORY_COMPARISON.md`; the four required graphs are in
`N1_15_3_MEMORY_TIMELINE.png`.

## 7. Acceptance criteria

| Criterion | Status |
|---|---|
| Actual app completed 10-minute simulated workload | Pass — 600.2 s, both runs |
| Baseline and post-fix measurements | Pass — CSVs/JSON/PNG |
| Source of observed growth identified | Pass — edition/index/QML warm-up measured; no Python leak |
| Confirmed accumulation defect fixed | Pass — coordinator 250→0 test |
| Memory demonstrably bounded after fix | Pass — final below peak; idle stable |
| No unexplained continuous increase | Pass for 10 min — no linear slope; longer soak not run |
| Transcript events not lost | Pass — all scheduled events delivered; no errors |
| Verse presentation responsive | Pass — 109 revisions, no errors |
| All eight translations functional | Pass — 11/11 switches, Yoruba/Igbo evidence |
| Search/semantic results correct | Pass in full suite; workload actions returned |
| Audio/ASR not degraded | Model ready, right context 1; live mic not tested |
| NDI not degraded | Start/stop/restart pass; receiver not tested |
| Shutdown releases owned processes | Pass — no VSL/Nemotron remains |

## 8. Limitations and remaining uncertainty

- No native allocation profiler for Qt/RHI, the NDI SDK, or the CPython
  allocator; the split between Qt caches and Python/C corpus objects is inferred
  from step timing, object counts and the N-1.15.0 component study.
- No live microphone, NDI receiver or HDMI sink. The model/sender paths were
  exercised, but end-to-end audio/NDI delivery is unvalidated.
- The harness browser action omitted the preview call and therefore returned
  `ok=False`; this was left unchanged to keep both memory runs identical.
  Manual browser presentation is covered by the automated suite, not by the
  10-minute workload.
- The packaged installer was not rebuilt; source launch was tested.
- Only 10 minutes were measured. The plateau is bounded in this window; a
  multi-hour soak would be needed to claim multi-hour stability.

## 9. Source changes and artefacts

Changed source:

- `src/vsl/asr/coordinator.py` — release per-utterance `_presented` and
  `_seen_revision` in `finish()`.

Test change:

- `tests/test_n110_asr.py` — added the 250-utterance retention regression.

Diagnostic artefacts (not packaged):

- `bench_out/n1153_sustained.py`, `bench_out/n1153_analyze.py`,
  `bench_out/n1153_write_workload_doc.py`
- `bench_out/n1153_baseline/`, `bench_out/n1153_after/`
- logs `bench_out/n1153_pytest_full.log`,
  `bench_out/n1153_coordinator_before.log`,
  `bench_out/n1153_coordinator_after.log`

No version change, release, installer rebuild or push was performed.
