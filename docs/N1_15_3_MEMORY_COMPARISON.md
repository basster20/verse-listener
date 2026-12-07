# N-1.15.3 — Before/After Memory Comparison

**Machine:** Dell Latitude 5401, Windows 11 Pro, 16 GB RAM, Python 3.13.7, Qt/PySide6 6.12.0  
**Model:** Nemotron Speech Streaming English 0.6B Q8_0, production `RNNT_RIGHT_CONTEXT=1`  
**Workload:** 10-minute deterministic sustained use, 150 final transcripts, 300 partials, 109 presentation revisions, all eight translations, lexical/semantic searches, NDI start/stop/restart, both production output windows (see `N1_15_3_TEST_WORKLOAD.md`).  
**Sampling:** 5 seconds. RSS from `psutil`; private commit from Windows commit counters; USS from `memory_full_info()`; peak working set from the OS counter.  
**T0:** `activity_start`, after QML and the one-time KJV/semantic/first-paint warm-up. Startup/warm-up memory is reported separately.

## Required comparison

| Metric | Before | After | Difference |
|---|---:|---:|---:|
| Initial VSL RSS | 806.1 MB | 812.3 MB | +6.2 MB |
| Peak VSL RSS (5 s sample) | 1,427.8 MB | 1,412.6 MB | −15.2 MB |
| Final VSL RSS | 1,346.0 MB | 1,386.2 MB | +40.3 MB |
| VSL private commit (final) | 1,721.5 MB | 1,741.0 MB | +19.5 MB |
| VSL private commit (peak) | 1,785.2 MB | 1,781.5 MB | −3.7 MB |
| Nemotron peak RSS | 899.7 MB | 899.5 MB | −0.2 MB |
| Combined process-tree peak RSS | 2,335.1 MB | 2,319.7 MB | −15.4 MB |
| Memory growth per minute | 54.0 MB/min | 57.4 MB/min | +3.4 MB/min |
| Memory retained after workload | 507.7 MB | 526.6 MB | +18.9 MB |
| Memory after shutdown | 0 MB (process exited) | 0 MB (process exited) | 0 MB |

“Retained after workload” is the 30 s idle value minus T0. “After shutdown” is the absence of VSL and Nemotron processes; the last pre-exit samples were 1,313.1 MB and 1,337.1 MB VSL RSS.

**Peak working-set counter:** the OS lifetime peak was 1,683.1 MB before and 1,673.0 MB after. The 5-second sampler peak is lower (1,427.8/1,412.6 MB) because the process peak includes a transient that fell between samples. Both are reported rather than choosing the more flattering number.

## Startup and warm-up (not counted in the sustained slope)

| Point | Before VSL RSS | After VSL RSS |
|---|---:|---:|
| Operator QML shown | 376.2 MB | 380.7 MB |
| Application/model readiness | 380.8 MB | 385.5 MB |
| After KJV + semantic + first QML paint | 806.1 MB | 812.3 MB |
| Workload start (T0) | 806.1 MB | 812.3 MB |
| Workload end | 1,346.0 MB | 1,386.2 MB |
| After NDI/output stop | 1,331.3 MB | 1,371.2 MB |
| Idle +10 s | 1,315.1 MB | 1,348.7 MB |
| Idle +30 s | 1,313.7 MB | 1,338.9 MB |
| Last pre-exit | 1,313.1 MB | 1,337.1 MB |

The one-time KJV + semantic + first-paint cost is ~425 MB. It includes the semantic pack, KJV corpus/BM25/shingle load and the first real Qt Quick text render. The single largest later steps are the first real verse presentation (~73 MB), the first post-switch search/index build (~180 MB), a missing-verse/manual reference transition (~140 MB), and each additional edition's corpus/index. These are the same resources documented in N-1.15.0; the translation cache remains bounded to KJV plus two recent editions.

## What the coordinator fix changed

The confirmed unbounded metadata defect was:

```text
StreamingRetrievalCoordinator._seen_revision : dict[utterance_id, revision]
StreamingRetrievalCoordinator._presented     : dict[utterance_id, row_id]
```

`finish()` removed `_requests` but left one entry in each of these dictionaries per utterance. A direct 250-utterance regression test failed before the fix with `len(_seen_revision) == 250`; after the fix both dictionaries are empty at the end of a final utterance, and `_requests` is also empty. In the after run, the retained-state probe reports:

```text
coordinator.requests       0
coordinator.presented      0
coordinator.seenRevision   0
adapter.finalized        150   (bounded at 200)
adapter.finalOrder       150   (bounded at 200)
service.finals            40   (explicit display bound)
workspace.retrievalRows    1
workspace.liveVerses      20   (bound)
workspace.detections      30   (bound)
workspace.queue            0
navigation.history        20   (bound)
navigation.followLatency  13   (bound at 200)
```

The fix removes a real, reproducible unbounded structure, but its measured RSS contribution at 150 utterances is only dictionary entries and strings, far below the 5-second sampling resolution. It therefore does **not** explain the 1.3 GB plateau and this report does not claim a 40 MB RSS improvement. The 40 MB after-vs-before difference is normal run-to-run variation in Qt/index allocation and in whether Windows trimmed the Nemotron working set; the after run’s Nemotron RSS stayed at ~899 MB while the before run’s working set was trimmed to ~679 MB at 570 s. Nemotron USS/private (the physical/commit measure) was unchanged at ~338 MB in both runs.

## Growth shape

Both runs show a stepwise warm-up, not a constant linear slope:

- Before: 806 MB at T0 → 1,105 MB at the first search/index step (~85 s) → 1,305 MB after the manual/reference steps (~180 s) → peak 1,428 MB at 425 s → 1,346 MB at 600 s → 1,314 MB after 30 s idle.
- After: 812 MB at T0 → 1,132 MB at ~125 s → 1,387 MB at 600 s → 1,339 MB after 30 s idle; peak 1,413 MB at 417 s.

The final value is below the peak in both runs, and memory drops again during idle. The 10-minute data therefore do not show an unbounded linear leak in the Python process; they show cache/index/QML growth that reaches a working-set plateau. The plateau is large (~1.3 GB VSL RSS, ~2.2 GB process tree), but it is bounded.

## Measurement explanation

- **RSS** includes shared DLL pages, file-backed semantic matrix pages and the Qt/GPU working set. It is the number Windows Task Manager shows.
- **Private commit** is reserved committed virtual memory; it is routinely much larger than resident memory (especially during Qt startup) and is not a physical-memory measurement.
- **USS** is the best simple estimate of pages unique to a process. At the end, VSL USS was 1,077.8 MB before / 1,128.2 MB after; Nemotron USS was 337.9/337.7 MB. USS also rose during warm-up because the edition indexes and Qt layout caches became resident.
- **Combined process-tree RSS** sums VSL, Nemotron and the one `conhost.exe`; it double-counts shared pages and must not be read as unique physical memory. Combined USS peak was 1,532.6 MB before / 1,519.9 MB after.

## Conclusion

The coordinator retention defect is fixed and covered by a failing-before/passing-after regression. The requested 10-minute workload completed in both runs with no transcript or application errors. The large apparent growth is one-time edition/index/QML warm-up to a plateau, not a Python-object leak; the after run does not show a lower plateau because the fixed metadata was never the plateau’s cause. Remaining uncertainty is the exact byte split between Qt’s internal caches and the retrieval indexes; no per-allocation native profiler was available.
