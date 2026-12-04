# N-1.12.5 — Final engineering report

Date: 2026-12-03  
Scope: end-to-end Follow latency, accuracy and broadcast diagnostics  
Implementation status: **complete**  
Hardware validation status: **not run**

## A. Objective and implementation status

The milestone asked for a trustworthy measurement system for the existing VSL
pipeline: microphone input → existing capture/DSP → Nemotron streaming ASR →
stable prefix → bounded Follow scheduler → GUI acceptance → presentation → NDI
or HDMI. It also asked for transition accuracy classification, translation and
natural-reference checks, report exports, failure isolation and a repeatable
live protocol.

The observational system is implemented. It is disabled by default, reuses the
production services at their existing boundaries, stores events in a bounded
in-process trace and performs report I/O outside audio/ASR callbacks. No
production decision rule, ASR setting, retrieval rule, Follow algorithm,
translation registry or output pipeline was replaced.

## B. N-1.12.4 architecture inspected

The inspected production boundaries were:

- `AsrService` (`_apply_vad`, `_handle_raw`, stable-prefix emission, final
  handling, duplicate utterance guard).
- `StablePrefixTracker` and `FollowAlignmentRequest` in the real Follow flow.
- `ScriptureNavigation` (`followPartial`, `followFinal`,
  `_on_follow_alignment_result`, translation refresh, cursor state).
- The single `FollowAlignmentScheduler` and its one-worker `QThreadPool`.
- `ChapterFollow` and `ChapterAligner`.
- `PresentationService` and the existing `PresentationService.verseChanged` /
  revision contract.
- `OutputWindowController`, `BroadcastRenderer`, `OutputManager`.
- `NdiOutput`, `NdiSender` statistics and the fixed-size broadcast canvas.
- The existing `LatencyRecorder`/`frameSwapped` measurement seam.

The existing N-1.12.4 45-test focused suite continued to pass after the
instrumentation changes.

## C. Instrumentation architecture

`src/vsl/diagnostics/` contains:

- `models.py` — event names, classification vocabulary and targets.
- `trace.py` — bounded, thread-safe monotonic trace; a no-op when inactive.
- `recorder.py` — session lifecycle, transitions, exports, optional background
  writer and failure isolation.
- `metrics.py` — correlation, stage durations, percentile summaries,
  transition classification and target checks.
- `report.py` — human-readable Markdown with hardware limitations explicit.
- `export.py` — JSON, events CSV, transitions CSV and Markdown.
- `live_session.py` — environment/resource metadata and live-session wrapper.
- `scenarios.py` — synthetic controlled benchmark and overhead probe.
- `__main__.py` — `benchmark` and `report` commands.

No second audio capture, ASR runtime, resolver, aligner, Follow controller,
scheduler, presentation service, renderer or NDI sender exists.

## D. Changed files and responsibilities

New:

- `src/vsl/diagnostics/__init__.py`
- `src/vsl/diagnostics/models.py`
- `src/vsl/diagnostics/trace.py`
- `src/vsl/diagnostics/recorder.py`
- `src/vsl/diagnostics/metrics.py`
- `src/vsl/diagnostics/report.py`
- `src/vsl/diagnostics/export.py`
- `src/vsl/diagnostics/live_session.py`
- `src/vsl/diagnostics/scenarios.py`
- `src/vsl/diagnostics/__main__.py`
- `tests/test_n1125_diagnostics.py` (40 tests)
- `docs/N1_12_5_DIAGNOSTICS.md`
- `docs/N1_12_5_VALIDATION_REPORT.md`

Integrated:

- `src/vsl/asr/service.py` — optional diagnostics; VAD, partial, stable-prefix,
  final, duplicate-handling events.
- `src/vsl/follow/worker.py` — optional diagnostics; queued, alignment,
  delivery, supersession, invalidation and stale-result events.
- `src/vsl/follow/engine.py` — added the existing `session:utterance`
  correlation identity to the immutable alignment request.
- `src/vsl/application/navigation.py` — submission/acceptance/cursor/translation
  events and Follow presentation timing.
- `src/vsl/application/app.py` — diagnostics service, lifecycle slots, generic
  retrieval presentation events, environment/resource metadata.
- `src/vsl/ndi/service.py` — NDI status, startup/shutdown, renderer-frame and
  NDI-frame events.
- `src/vsl/outputs/windows.py` — Qt frame-swap events for HDMI and presentation.

`pyproject.toml` already discovers packages under `src`; no dependency was
added.

## E. Event schema and correlation strategy

Events carry `event`, monotonic `at_ns`, `session_id`, and applicable
`correlation_id`, `utterance_id`, `revision`, `stable_revision`,
`follow_generation`, `translation`, `reference`, `candidate` and `mode`.

For Follow, correlation is the existing `session_id:utterance_id` identity
already used by the adapter. The immutable `FollowAlignmentRequest` carries that
same identity to the worker. No parallel application state was introduced.

A stable partial and a final for the same utterance are stored under the same
production identity but **different modes**; `metrics.correlate()` keeps
`stable_partial` and `final` groups separate so their latency samples are not
mixed.

The required event vocabulary is implemented, including
`follow_result_rejected`, `stale_result_blocked`, `duplicate_transition_blocked`
and `transition_cancelled`.

## F. Timing calculations and statistical methodology

All durations use `time.perf_counter_ns()` in one process:

- audio → first partial: partial − existing VAD speech indication;
- first partial → stable prefix;
- stable prefix → submission;
- queue delay: alignment start − queued/submitted;
- alignment duration;
- worker delivery delay;
- GUI validation delay: accepted − delivered;
- presentation duration: completion − start;
- stable → visible: presentation completion − stable;
- speech → visible: presentation completion − VAD indication.

The VAD event is an approximation of acoustic onset, not a sample-accurate
speech boundary. This is reported in every generated report.

Percentiles use linear interpolation at `(n−1) × fraction`; sample standard
deviation is used (n−1), and a single sample reports zero. Reports include
count, minimum, median, P90, P95, P99, maximum, mean and standard deviation.
Empty stage samples report `NOT MEASURED`, never zero-millisecond success.

Accuracy denominators are explicit:

- precision = correct / accepted-or-attempted;
- recall = correct / records with an expected transition;
- accuracy = correct / all evaluated records.

A rejected unstable/ambiguous candidate is not automatically an error, and an
unattempted transition is never counted correct.

## G. Synthetic benchmark results

Command:

```bash
PYTHONPATH=src .venv/Scripts/python.exe -m vsl.diagnostics benchmark \
  --book Psalms --chapter 119 --start-verse 1 --transitions 60
```

Result: 60 controlled transitions, 60 `CORRECT_TRANSITION`, 0 missed, 0
incorrect, 0 duplicate, 0 stale, 0 dropped diagnostic events.

| Stage | n | Median ms | P95 ms | Max ms |
|---|---:|---:|---:|---:|
| Queue delay | 60 | 0.002 | 0.003 | 0.003 |
| Alignment | 60 | 0.642 | 0.819 | 1.107 |
| Delivery | 60 | 0.003 | 0.004 | 0.005 |
| GUI validation | 60 | 0.002 | 0.004 | 0.005 |
| Presentation | 60 | 0.006 | 0.010 | 0.011 |
| Stable → visible | 60 | 0.649 | 0.833 | 1.121 |

These are **synthetic controlled transcript** figures. They validate the
instrumentation and scheduling/alignment path; they are not microphone-to-
display latency and do not award the live targets.

Artifacts:

- `bench_out/n1125_validation/synthetic-diag-14a280620b97/session.json`
- `bench_out/n1125_validation/synthetic-diag-14a280620b97/events.csv`
- `bench_out/n1125_validation/synthetic-diag-14a280620b97/transitions.csv`
- `bench_out/n1125_validation/synthetic-diag-14a280620b97/report.md`

## H. Diagnostic overhead results

Same controlled 10-transition Follow workload, 12 repeats, diagnostics enabled
vs disabled, process-local only:

- enabled median: **12.052 ms**
- disabled median: **10.855 ms**
- overhead: **+1.197 ms**, ratio **1.1103** (~11%)
- one disabled first-run outlier (101.7 ms) was excluded by using the median.

This is a synthetic process-local observation and does not include NDI/HDMI
rendering or live ASR. It is reported as measured, not as a claim of negligible
overhead. Artifact: `bench_out/n1125_validation/diagnostic_overhead.json`.

## I. Automated test results

- New N-1.12.5 tests: **40 passed**.
- N-1.12.4 focused suite: **45 passed**.
- Combined focused run: **85 passed**.
- Real `ChapterFollow` stale-result test: stale result rejected; presented verse
  unchanged.
- Enabled-vs-disabled application Follow sequence: identical resulting
  presentation reference.
- NDI/output/presentation internal suites: **58 passed, 1 skipped**.
- Compilation: `compileall` exit 0.

The new tests cover monotonic calculations, correlation, missing/out-of-order
events, bounded capacity, dropped accounting, thread safety, background writing,
safe shutdown, multiple sessions, all latency stages, duplicate/stale/translation
classification, NDI/HDMI event separation, JSON/CSV/Markdown exports,
synthetic/live separation, failure isolation, no stale-result overwrite,
disabled-diagnostics equivalence and the production ASR boundary.

## J. Full-suite regression comparison

Command:

```bash
cd native-prototype
PYTHONPATH=src .venv/Scripts/python.exe -m pytest -q -o addopts=""
```

Final: **1557 passed, 25 skipped, 9 failed** in 189.23 s.

Recorded N-1.12.4 baseline: **1517 passed, 25 skipped, same 9 failed**.
The delta is +40 passed, matching the 40 new diagnostics tests. No new failure
was introduced.

The nine known baseline failures remain:

- two `abakuk` adaptation-provenance precedence tests;
- three N194 semantic path/arbitration tests;
- four N196 semantic-boundary/presentation tests caused by the absent semantic
  pack.

No test was suppressed, weakened or deleted.

## K. Live microphone validation results

**NOT RUN.** No live microphone reading was performed in this milestone. No
microphone-to-display latency is claimed.

## L. Nigerian English validation results

**NOT RUN.** The implemented protocol covers accents, fast/slow reading, pauses,
name pronunciations and congregation noise, but no live Nigerian English speech
was captured.

## M. Natural-reference validation results

Automated N-1.12.4 checks pass (**45 passed** in the focused suite), including
complete natural references without imperatives, ordinary commentary rejection,
multiple-reference rejection, combined translation+reference and voice-off
gating. These are automated corpus/parser/controller checks, not live speech.
The live natural-reference protocol is documented but **NOT RUN**.

## N. Translation-switching validation results

Automated N-1.12.4 checks pass for standalone KJV/ASV/Yoruba/Igbo names and
aliases, combined reference+translation, commentary false-positive guards,
Follow cursor/range preservation and stale translation-generation rejection.
These are automated tests. Live spoken switching under active Follow is **NOT
RUN**.

## O. NDI validation results

Internal NDI sender lifecycle/statistics tests: **17 passed**; combined
NDI/output/presentation tests: **58 passed, 1 skipped**. These use the existing
fakes/unit seams, not an external NDI receiver.

Live NDI sender startup, OBS discovery, external decode/display and receiver
frame counts: **NOT RUN / NOT MEASURED**. Internal successful frame submission
is not reported as proof that OBS displayed the verse.

## P. HDMI validation results

Internal Qt frame-swap and output tests pass as part of the 58-pass suite.
Physical HDMI display, panel response, refresh rate and external capture are
**NOT MEASURED / NOT RUN**. The existing `frameSwapped` signal is a Qt
rendering milestone, not photon output.

## Q. CPU and memory observations

One instantaneous `psutil` sample in the test process:

- CPU: 0.0% (instantaneous, not a sermon average)
- working set: 21.746 MB
- peak working set: 21.746 MB
- process count: 249
- child processes: 0

Artifact: `bench_out/n1125_validation/resource_sample.json`. No 30-minute
resource observation was performed; the short sample is not presented as
representative.

## R. Known limitations and untested hardware

- No live microphone, Nemotron stream, Nigerian English session, OBS receiver,
  NDI runtime sender, HDMI display or physical panel was exercised.
- VAD onset is approximate; true acoustic onset is not sample-accurate.
- NDI internal counters are not external receiver proof.
- HDMI frame swaps are not panel response.
- The semantic pack is absent; the four N196 failures remain baseline.
- Synthetic "speech to visible" uses a controlled transcript onset and is not
  a microphone measurement.
- Diagnostic overhead is one short synthetic process sample, not a long-run
  production profile.

## S. Snapshot and project preservation status

Before changes:

- working tree verified at `C:\Users\DELL\Desktop\VerseListener`;
- snapshot created: `snapshots/native-prototype_N1124_20261202_161525.tar.gz`
  (9.4 MB);
- snapshot verified to contain `src/vsl/asr/service.py` and
  `src/vsl/follow/worker.py`;
- reproducible `.venv`, models, previous benchmark output, build and runtime
  directories were excluded from the source snapshot.

After implementation:

- second snapshot: `snapshots/native-prototype_N1125_20261203_163559.tar.gz`
  (9.5 MB), verified to contain the diagnostics package, new tests and docs;
- final snapshot: the newest `snapshots/native-prototype_N1125_FINAL_*.tar.gz`
  (9.5 MB), including this report;
- `native-prototype/` remains ignored by the repository root `.gitignore`
  (`/*`), so these files are local and uncommitted;
- no commit or push was performed.

## T. Final verdict

| Verdict | Status |
|---|---|
| IMPLEMENTATION PASS | **PASS** |
| SYNTHETIC VALIDATION PASS | **PASS** |
| LIVE MICROPHONE VALIDATION PASS | **NOT RUN** |
| NDI VALIDATION PASS | **NOT RUN** (internal unit tests pass; external receiver not measured) |
| HDMI VALIDATION PASS | **NOT RUN** (internal frame-swap tests pass; physical display not measured) |
| PRODUCTION VALIDATION PASS | **NOT RUN** |

The measurement system is ready for hardware validation. It does not claim that
VSL has been validated in a live church service.
