# N-1.12.5 — Follow latency, accuracy and broadcast diagnostics

This milestone adds **observation** to the existing VSL pipeline. It does not
add a second audio capture path, ASR runtime, resolver, Follow controller,
aligner, renderer or NDI sender.

## Starting and stopping a live session

The application owns one `DiagnosticsService` at `App._diagnostics`. It is
**disabled by default**; while disabled every instrumentation hook is a cheap
no-op.

From QML/Python, the application exposes:

```python
App.startDiagnosticSession("live")   # returns bool
App.diagnosticsStatus                # enabled, sessionId, event count, drops
App.stopDiagnosticSession()          # returns a small summary
App.exportDiagnosticSession()        # writes the unique session folder
```

The session records configuration (application version, Python, ASR model,
right-context setting, translation, Follow state, audio device/channel, output
mode/resolution, NDI state) without storing credentials or full sermon
transcripts. Text is redacted by default; privacy can only be disabled by the
operator starting a session with `privacy=False`.

Reports and machine exports go to a new
`bench_out/n1125_validation/<session-id>/` folder. Existing folders are never
overwritten.

## Synthetic benchmark and report CLI

```bash
cd native-prototype
PYTHONPATH=src .venv/Scripts/python.exe -m vsl.diagnostics benchmark \
  --book Psalms --chapter 119 --start-verse 1 --transitions 60

PYTHONPATH=src .venv/Scripts/python.exe -m vsl.diagnostics report \
  bench_out/n1125_validation/<session>/session.json
```

The synthetic scenario runs the real `ChapterFollow` and `ChapterAligner` with
controlled transcript input. Its report is labelled **SYNTHETIC** and never
awards microphone-to-display targets. Synthetic timing is useful for checking
event correlation, accounting and report integrity, not for claiming church
latency.

## Event schema and correlation

Every event has `event`, monotonic `at_ns`, `session_id`, and where applicable
`correlation_id`, `utterance_id`, `revision`, `stable_revision`,
`follow_generation`, `translation`, `reference`, `candidate`, and `mode`.
`correlation_id` for Follow is the existing `session:utterance` key; no second
application-state system exists.

| Event | Production boundary |
|---|---|
| `audio_activity_detected` | `AsrService._apply_vad` `speech_start` |
| `asr_partial_received` | `AsrService._handle_raw` after adapter ingestion |
| `stable_prefix_updated` | `StablePrefixTracker` accepted a changed prefix |
| `follow_request_submitted` | `ScriptureNavigation.followPartial` |
| `follow_request_queued` | `FollowAlignmentScheduler.submit` |
| `follow_alignment_started` | `_AlignmentJob.run` |
| `follow_alignment_completed` | `_AlignmentJob.run` immediately after matching |
| `follow_result_delivered` | scheduler `_finished` before `resultReady` |
| `follow_result_accepted` / `_rejected` | navigation after `accept_partial`/final observe |
| `follow_cursor_advanced` | navigation after a successful cursor change |
| `presentation_update_started` / `_completed` | Follow navigation presentation seam |
| `renderer_frame_submitted` | NDI frame push / Qt frame-swap |
| `ndi_frame_submitted` | `NdiOutput._push_frame` |
| `ndi_sender_status_changed` | NDI start/stop/error/recovery and stats publication |
| `hdmi_frame_submitted` | `QQuickView.frameSwapped` for the HDMI channel |
| `final_transcript_received` | `AsrService._handle_raw` final branch |
| `duplicate_transition_blocked` | ASR/navigation duplicate utterance guards |
| `stale_result_blocked` | scheduler generation/closed-result guard |
| `transition_cancelled` | scheduler invalidation, supersession and shutdown |

All durations are computed later from `perf_counter_ns` within one process.
Percentiles use linear interpolation at `(n-1) × fraction`. CPU and memory are
sampled with `psutil` at stop; one sample is not a sermon-long average.

## What is actually measured

- **Speech detection** is the existing VAD `speech_start`; it is an
  approximation of acoustic onset, not a sample-accurate speech boundary.
- **Stable to visible** is presentation completion minus stable-prefix
  acceptance.
- **NDI submission** is internal frame push/sender statistics. It is not proof
  that OBS or another consumer received, decoded or displayed the frame.
- **HDMI frame swap** is a Qt rendering milestone, not panel response.
- External receiver or capture-device timing is always reported as
  `NOT MEASURED` unless separately supplied by the operator.

## Live validation protocol

Run the following with real hardware. Do not mark an unexecuted step as passing.

### Test 1 — Basic Follow

Start the existing microphone session, enable Follow, and read at least 20
consecutive verses naturally. Confirm the displayed verse advances correctly.
Check `App.diagnosticsStatus` and export the session.

### Test 2 — Difficult transitions

Read at least 15 challenging transitions: short verses, repeated phrases,
corrections/repetitions, conjunctions, introductory phrases and difficult
biblical names. Record misses, incorrect advances and duplicate advances rather
than treating a rejected ambiguous phrase as an error.

### Test 3 — Sermon commentary

Read Scripture, pause, explain in ordinary speech, then resume reading. Confirm
commentary does not advance Follow. Preserve the raw/normalized hypothesis and
the rejection reason for any failure.

### Test 4 — Natural references

Speak at least 10 complete references without imperative words, including:

- “Song of Solomon chapter 4 verse 5”
- “Songs of Solomon chapter 4 verse 5”
- “First Corinthians chapter 13 verse 4”
- “First Samuel 17 verse 45”
- “Romans chapter 8 verse 28”
- “John 3:16”

Then speak ordinary commentary (“Solomon was a wise king”, “We studied Romans
last Sunday”, “Chapter four is important”) and confirm it does not navigate.

### Test 5 — Translation switching

While Follow is active, switch among installed KJV, ASV, Yoruba and Igbo using
standalone names/aliases and combined forms such as “John chapter 3 verse 16 in
ASV”. Confirm the canonical reference, cursor and announced range survive, old
translation-generation results are rejected, and exactly one presentation update
occurs.

### Test 6 — Manual override

Manually select another verse while Follow is active. Confirm the existing
manual-override behaviour is respected and no queued stable result overrides the
operator.

### Test 7 — Broadcast

Run NDI output and monitor it in OBS. Confirm the source is discoverable, frame
submission continues, and the correct verse reaches OBS. If HDMI is available,
test it simultaneously and confirm the correct verse reaches that display.
External observations belong in a separate notes field; the internal JSON is not
receiver evidence.

### Test 8 — Extended operation

Run a continuous session for at least 30 minutes. Observe CPU, working set,
audio stability, Follow transitions, output health and application
responsiveness. Sampling once at the end is not a representative average.

### Test 9 — Shutdown

Stop the session and close VSL. Confirm diagnostic exports finish or fail
safely, Follow workers terminate, the ASR process follows its existing
lifecycle, audio resources are released, NDI resources are released, and no
orphaned VSL processes remain.

## Failure isolation

- The trace is a bounded deque; a full trace drops records and counts them.
- No disk I/O occurs in audio, ASR or render callbacks.
- Reporting and export failures are caught and returned as errors.
- An absent/failed diagnostic service cannot change the presented verse or
  Follow decisions.
- The existing N-1.12.4 stable-prefix, alignment and presentation rules are
  unchanged.
