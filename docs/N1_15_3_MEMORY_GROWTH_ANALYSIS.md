# N-1.15.3 — Memory Growth Analysis

## 1. Question and method

The reported symptom was a gradual RAM increase while VSL was actively used on
Windows. This investigation did not assume Python garbage collection was the
cause. It separated:

- Python allocations (`gc` object counts and `tracemalloc`),
- CPython corpus/index data structures,
- Qt Quick/RHI native allocations and scene/layout caches,
- Nemotron and other VSL-owned child processes,
- NDI frame buffers and sender state,
- workspace, navigation, transcript and coordinator histories.

The baseline was measured with the real application and the real Nemotron
child, before any source change. The same harness and event sequence were rerun
after the fix. See `N1_15_3_TEST_WORKLOAD.md` for the exact ingress and actions.

## 2. Confirmed defect: per-utterance coordinator metadata

### Evidence

`StreamingRetrievalCoordinator` used three per-utterance dictionaries:

```python
self._requests: dict[str, int]
self._presented: dict[str, str]
self._seen_revision: dict[str, int]
```

`finish()` removed only `_requests`. `_presented` and `_seen_revision` therefore
kept one entry for every utterance ever processed in the session. A focused
250-utterance reproduction failed before the change:

```text
AssertionError: assert 250 <= 1
assert 250 = len({'utterance-0': 1, ...})
```

### Fix

`finish(utterance_id)` now removes all three per-utterance entries. It is called
when a final event closes the utterance and when a newer utterance supersedes
the old one. This preserves the revision/dedup checks while the utterance is
live and releases the keys when no further event for it can be accepted. The
adapter already makes a finalized utterance immutable, so no late-partial or
duplicate-final behaviour is lost.

### Effect

The after run’s retained-state probe shows `coordinator.requests=0`,
`coordinator.presented=0`, `coordinator.seenRevision=0`. At 150 utterances the
saved memory is a few tens of kilobytes; it is not the source of the 1.3 GB
plateau. The fix is still necessary for an unbounded structure in a long
listening session, and it is covered by
`tests/test_n110_asr.py::test_coordinator_does_not_retain_metadata_for_finished_utterances`.

## 3. Where the measured resident growth comes from

The baseline’s step markers align with specific production work. Values are VSL
RSS at the sample nearest each marker; the run was not a synthetic allocation
loop.

| Marker | VSL RSS | Change | Resource created |
|---|---:|---:|---|
| Operator QML shown | 376.2 MB | — | Qt/PySide platform, fonts, operator scene |
| After KJV/semantic/first paint | 806.1 MB | +425.3 | Semantic pack, KJV corpus/BM25/shingle, first real slide render |
| First spoken verse | 879.0 MB | +72.9 | First visible output-canvas presentation, Qt text/layout/render caches |
| NKJV selected | 923.9 MB | +26.9 | Second edition corpus; later index use adds the larger step |
| First post-switch search | 1,105.9 MB | +182.0 | NKJV BM25/shingle and result/layout objects |
| NIV selected | 1,121.1 MB | +10.2 | Third edition corpus retained by the bounded cache |
| Acts 8:37 missing / NIV reference | 1,261.0 MB | +139.9 | Missing-verse handling, presentation/layout caches; no KJV substitution |
| Follow pause/resume | ~1,301–1,305 MB | +36–40 | Follow chapter model, aligner, QML scene updates |
| NLT/ESV/NASB/Yoruba/Igbo cycle | ~1,320–1,400 MB | edition/index steps | Corpora and search resources under the three-edition cache |
| Peak | 1,427.8 MB at 425 s | — | Simultaneous caches plus Qt working set |
| End of 600 s | 1,346.0 MB | −81.8 from peak | Eviction/Qt release and OS working-set changes |
| 30 s idle | 1,313.7 MB | −32.2 | Presentation cleared, request metadata released |

The exact split between the C++ corpus/index objects, Python wrappers and Qt
native caches was not available from `tracemalloc`; N-1.15.0’s component
measurements identify ~105–120 MB per edition (corpus + BM25 + shingle) and
~250–344 MB for the semantic pack. Those are the dominant one-time costs.

### Python evidence

- Object count rose from 122,155 at startup to 189,140 by shutdown. The
  additional objects are predominantly corpus/index tuples and lists, not one
  object per presentation.
- `tracemalloc` peak was 516.5 MB before / 516.5 MB after; the idle final was
  220.0 MB in both runs. It cannot account for the 1.1–1.2 GB VSL RSS.
- The diagnostic `gc.collect()` after idle returned 0 objects and did not move
  RSS. Python GC was not concealing or causing the plateau.
- Final retained-state bounds in the after run: adapter 150/200, service finals
  40, workspace live 20, detections 30, queue 0, navigation history 20, follow
  latency 13/200. The coordinator dictionaries are now 0.

## 4. Components examined and their measured behaviour

### Transcript / ASR coordination

The adapter keeps at most 200 finalized snapshots; `AsrService.finalLines`
exposes the newest 40. The coordinator was the only unbounded per-utterance
dictionary and is fixed. No duplicate transcript queue or callback accumulation
was observed. All 150 final events in the workload were processed; partial and
final processing continued for the full run.

### Bible navigation and presentation

Navigation history is capped at 20; follow latency at 200; the live list at 20;
the presentation owns one authoritative `Verse`. Reopening verses changes the
same presentation model rather than creating a second verse store. No duplicate
models or subscriptions were observed in the workload. The browser action in
the harness deliberately did not preview before `presentBibleVerse()`, so that
one action returned `ok=False` in both runs; it is a harness limitation, not a
new application defect, and manual browser presentation is covered by the
existing tests.

### Translation corpora and indexes

The bounded cache (`KJV` pinned + two recent editions) remains in place. The
workload cycled all eight editions, causing the expected build/evict steps.
Re-selecting KJV/NKJV/NIV late in the run did not create a second unbounded
set. The after run’s final RSS was 40 MB above baseline, which is within the
run-to-run Qt/index variation and is not a cache-bound regression.

### Semantic retrieval

The semantic pack is loaded once; its memmap is read-only and is not copied.
The same explicit semantic queries were run in both runs. Semantic searches
returned `ok=True`; no per-query object growth was visible in the final counts.

### Qt/QML and rendering

The first real presentation adds ~73 MB, then additional presentations add
smaller amounts as Qt caches text layouts, glyphs and scene-graph resources. The
operator view, two output windows, and the hidden broadcast canvas all use the
production Qt Quick renderer (`QT_QPA_PLATFORM=windows`, no
`QT_QUICK_BACKEND=software`). Closing the output windows at 500 s did not return
all Qt caches to the OS; that is retained Qt state, not a per-presentation
Python leak. The 30 s idle samples remained stable and the run ended below its
peak.

### NDI and outputs

NDI start at 6.7 s added ~3.3 MB RSS over the pre-start sample; stop at ~304 s
did not leave a growing frame queue, and restart at ~335 s added ~3 MB. The
sender uses one pending frame slot and a keepalive, so an unconsumed older frame
is superseded rather than queued. No cumulative NDI growth was observed. An
external receiver was not available, so delivery to a receiver remains
unvalidated.

## 5. Plateaus and limitations

The plateau is approximately 1.3 GB VSL RSS / 1.1 GB VSL USS, plus
~900 MB Nemotron RSS / ~338 MB Nemotron USS. The tree peak is ~2.33 GB RSS or
~1.53 GB USS. This is large but bounded for the tested 10-minute workload and
the mandatory production model/edition set. It is not a claim that 1.3 GB is a
small footprint.

Not measured or not available:

- a native allocation profiler for Qt/RHI and the NDI runtime;
- a receiver-side NDI decode/display and an HDMI sink;
- live microphone audio and a live ASR session (transcript ingress used the
  production raw-event boundary with deterministic events);
- a packaged installer build (source launch tested);
- sessions longer than 10 minutes.

No continuous linear Python growth remained. The coordinator fix removes a
real unbounded structure, but the observed RSS plateau is primarily the
N-1.15.0-era corpus/index and Qt/render caches; the report does not claim
otherwise.
