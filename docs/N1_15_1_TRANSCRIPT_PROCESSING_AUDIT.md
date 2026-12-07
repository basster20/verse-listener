# N-1.15.1 — Transcript Processing Audit

**Scope:** Nemotron event -> `TranscriptAdapter` -> stable-prefix tracker ->
`RetrievalTriggerPolicy` -> retrieval dispatch. This audit does not change
transcript text, punctuation, finalisation, duplicate suppression, or the
manual-navigation precedence.

## 1. Lifecycle

```
raw realtime event
  -> TranscriptAdapter.ingest()
       clean whitespace, identify session/utterance/revision
       reject late/duplicate/unchanged revisions
       produce TranscriptEvent with text + separately repaired reference_text
  -> AsrService._handle_raw()
       publish diagnostics, update stable prefix
       partial: stable-prefix tracker, optional fast reference path
       final: cross-segment reference context, translation/navigation parse,
              retrieval request, presentation decision
  -> RetrievalTriggerPolicy.decide() / decide_stable()
       unchanged-query suppression, direct-reference fast path, stability wait
  -> engine.search()
```

Final snapshots are capped at 200 entries. Late partials cannot overwrite a
final; duplicate finals are rejected by the adapter and by the service’s
utterance guard. These are existing contracts and were not altered.

## 2. Measured costs

All measurements are the production classes with synthetic transcript
events; medians after warm-up.

| Path | Baseline median | Current median | Current P95 | Notes |
|---|---:|---:|---:|---|
| `TranscriptAdapter.ingest` partial | 0.0106 ms | 0.0102 ms | 0.0105 ms | Includes `_clean`, correction check, event construction and raw-dict copy. |
| `TranscriptAdapter.ingest` final | 0.0126 ms | 0.0113 ms | 0.0131 ms | Includes bounded final history update. |
| `StablePrefixTracker.observe` | 0.0103 ms | 0.0105 ms | 0.0173 ms | Token tuple + common-prefix compare; unchanged. |
| `RetrievalTriggerPolicy.decide` (direct-reference partial) | 0.1945 ms | 0.1571 ms | 0.2666 ms | Most of this is reference classification, not string work. |
| Reference engine, direct path | 0.2465 ms | 0.1041 ms | 0.1736 ms | Component harness; fully uncached comparison is in the pipeline report. |

The transcript layer itself is therefore **not** a hotspot at the observed
event rate. Even at ten partials per second, adapter plus policy work is well
below 1% of one core before the reference cache.

### Profile detail

`cProfile` of 500 partial ingests (0.305 s total under the profiler):

- `adapter.ingest`: about 0.011 s cumulative;
- `correct_reference_transcript`: about 0.002 s;
- `_clean`: about 0.001 s;
- event construction and `raw` copy: the remainder.

Policy profiling showed the dominant cost is `classify_reference`, not
`_norm`, tokenisation, or list construction. That is why the optimization was
placed in reference extraction and corpus lookup instead of rewriting string
normalisation.

## 3. String and object allocation analysis

| Operation | Allocation | Assessment |
|---|---|---|
| `_clean`: `" ".join(str(text).split())` | one normalized string | Required to collapse ASR whitespace; preserves all words. |
| `TranscriptEvent` | frozen dataclass + tuple/dict fields | One event per accepted revision; retained only for dispatch. |
| `raw=dict(raw)` | one shallow dict | Keeps provider evidence without retaining the caller's mutable object. |
| `correction.as_dict()` | small dict | Used by diagnostics and event identity. |
| stable tokens | tuple of strings | Needed to compare revisions; bounded by transcript length. |
| policy `_norm` | one string per call | Character scan; measured as a minor cost. |
| final history | capped 200 dicts | N-1.15.0 bound; no session-long growth. |

No unsafe reuse of normalized text was introduced. The displayed transcript is
still `TranscriptEvent.text`; `reference_text` remains a separate repaired form.

## 4. Repeated work between partial and final

The same final text is commonly parsed by the policy, navigation, and engine.
The bounded `_extract` cache (256 entries, keyed by exact text + language) now
avoids repeating the regex, number expansion, alias normalisation, and phrase
rewrite work. It does **not** cache corpus validation, so a translation whose
corpus has changed cannot receive a stale verse lookup from this cache.

This is a shared reference-layer improvement, not a change to transcript
normalisation or policy ordering. The policy still decides independently on
every event; only the deterministic parse of identical text is reused.

## 5. Dispatch and retention

- Unchanged partials are rejected by the adapter before event construction.
- A final with identical normalized text to the last submitted query is
  suppressed by the policy; a new utterance with the same text is still a new
  request.
- Direct-reference partials take the existing fast path; paraphrase retrieval
  still waits for the stability interval and minimum word count.
- Manual navigation precedence and stale-generation rejection are untouched.
- The service retains only the current event identity and a bounded final list;
  it does not retain every partial hypothesis.

## 6. Changes made

No transcript-normalisation code was changed. The only effective change on this
path is the bounded reference-extraction cache described in
`N1_15_1_BIBLE_REFERENCE_PARSING_AUDIT.md`. This reduced the steady-state direct
reference engine path from ~0.78 ms to ~0.147 ms in the uncached-vs-cached
comparison, while the transcript adapter itself remained at ~0.01 ms.

## 7. Recommendations not implemented

- Caching `_norm` results for the last transcript would save only a few
  microseconds and adds another invalidation surface; not justified.
- Collapsing `_clean` and the policy’s whitespace join would couple two layers
  and risk changing the displayed text; not justified.
- A transcript-level full-reference cache would duplicate the existing
  extraction cache and retain larger strings; not justified.

## 8. Validation

- Existing adapter/partial/final/duplicate tests pass.
- Reference/semantic/navigation tests pass in the focused run.
- The full regression suite result is recorded in
  `N1_15_1_REGRESSION_REPORT.md`.
- No live ASR accuracy or partial/final timing was measured because no
  microphone/model session was run.
