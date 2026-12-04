# ASR Pipeline Latency Diagnostic

Date: 2026-12-01
Status: measured on one development machine. Diagnostic only — no production
model, audio, streaming, Follow or presentation setting was changed.

This report answers one question:

> When someone begins speaking, how long does each stage of VSL take before
> their first recognized words appear on the screen?

Previous work (`ASR_AND_FOLLOW_LATENCY_AUDIT.md`) measured ~1.22 s from the
start of a WAV file to the first partial, using a replay listener with
`use_mic=False` and no UI instrumentation. That number is reproduced here
(1.239 s segment-start median) and decomposed. The dominant term is **not**
Python, Qt, IPC, queues or preprocessing: it is the model runtime's streaming
window, plus the leading silence of the test file that the earlier measurement
counted as latency.

## 1. Scope and what was preserved

Unchanged and verified at runtime:

| Item | Verified value | How |
|---|---|---|
| Model | `nemotron-speech-streaming-en-0.6b.q8_0.gguf`, 699,872,960 bytes, SHA-256 `d9a01898…812d` | `run_config.json`, `nemo_asr` constants |
| Revision | `ebe59e5a817142986528bbbee5dba8db7b38ed50` | `run_config.json` |
| Runtime | NeMo-Speech.cpp 0.3.0, CPU, `--asr.backend.gpu -1` | server command line |
| ASR threads | `--asr.backend.threads 3` (HTTP pool `--threads 2`) | server command line |
| Streaming | `--asr.streaming.rnnt_right_context 13`, `--stop-history-eou-ms 800` | server command line |
| Audio | 16 kHz mono PCM16, 100 ms blocks (1,600 samples), one capture stream | `capture.input_status`, code |
| VAD | existing `EnergyVAD` (170 / 3× floor), diagnostic only, does not gate audio | code + `vad` trace |
| Follow / retrieval / 4.0 s hold / NDI | not touched, not exercised | scope |

There is **no RNNoise, no mono downmix and no resampling in the application
audio path**. `MicCapture` opens one `sounddevice.RawInputStream` at 16 kHz,
mono, int16 and delivers 1,600-sample blocks; PortAudio/WASAPI performs the
device-rate conversion (this machine's array reports a 44.1 kHz native rate).
The only per-block work before the queue is a ±10 dB gain, an RMS level meter
for the UI, and the passive VAD. The pipeline diagram in the brief therefore
needed correcting; see §3.

## 2. Environment

| Item | Value |
|---|---|
| OS | Windows 11 10.0.26200 |
| CPU | Intel, 4 physical / 8 logical |
| RAM | 15.8 GB |
| Python | 3.13.7 (project `.venv`), PySide6 6.12 |
| Qt platform | `offscreen`, `QT_QUICK_BACKEND=software` for measurement |
| Microphone | `Microphone Array (Realtek(R) Audio)`, WASAPI, native 44.1 kHz |
| Playback | WASAPI `Speakers/Headphones (Realtek(R) Audio)`, 48 kHz |

The machine is a development laptop, not a clean or dedicated broadcast
machine. Browsers, editors and the Qt application were present.

## 3. The real pipeline

Corrections to the expected diagram: there is no application-level resampler,
downmix or noise suppressor, and no debounce anywhere in the transcript path.
The capture callback is `sounddevice.RawInputStream.read()`, which blocks per
block on the PortAudio/WASAPI device buffer; the model server is a separate
child process reached over a loopback WebSocket.

| # | Stage | File / class / method | Thread or process | Blocks? | Buffer / interval | Measured by |
|---|---|---|---|---|---|---|
| 1 | Device capture | `asr/capture.py` `MicCapture.blocks` → `RawInputStream.read(1600)` | `verse-nemotron-mic` | yes, ≤ device buffer | WASAPI buffer, 100 ms block | `capture_block.read_ms`, `gap_ms` |
| 2 | Gain + level | `capture._apply_gain`, `capture._level` | same capture thread | no | — | `capture_block.dsp_ms` |
| 3 | VAD (passive) | `asr/vad.py` `EnergyVAD.process` (20 ms frames) | same capture thread | no | no gating | `vad.ms`, `vad_onset` |
| 4 | Enqueue to ASR | `nemo_asr.NemotronListener._enqueue` via `loop.call_soon_threadsafe` | asyncio loop `verse-nemotron` | no | `asyncio.Queue(maxsize=65)`; drops oldest over 64 blocks / 3.0 s | `enqueue` (seq, qdepth, backlog) |
| 5 | WebSocket write | `_sender` → `ws.send(pcm)` | same loop | awaits socket | loopback TCP, no compression | `sent.send_ms` |
| 6 | Runtime streaming | `nemo-speech.exe serve`, NeMo-Speech.cpp 0.3.0 | separate process, 3 ASR threads | internal | internal chunk buffer (not exposed) | derived only |
| 7 | Partial/final emission | server → `_receiver` → `_emit_event` | asyncio loop | no | event per delta/completed | `recv`, `partial`, `final`, `emit` |
| 8 | Service signal hop | `service.AsrService._thread_event` → `_rawEvent` queued signal | asyncio → Qt main | queued | Qt event queue | `service_thread_rx` |
| 9 | Adapter + notify | `_handle_raw` → `TranscriptAdapter.ingest` → `transcriptChanged.emit()` | Qt main | no | — | `service_rx`, `service_adapter`, `service_emit` |
| 10 | QML binding | `qml/workspaces/TranscriptPanel.qml` `Text { objectName: "asrPartial"; text: root.asr.partialTranscript }` | Qt main | binding re-evaluated synchronously on notify | — | `service_emit` → `frame` |
| 11 | Paint / submit | Qt Quick scene graph; `QQuickWindow.frameSwapped` | render thread / GUI | per frame | offscreen software backend | `frame` |

Notes that matter for the numbers:

- The QML binding updates **inside** `transcriptChanged.emit()`: the item's
  `text` property already holds the new partial when the emit returns
  (verified with a standalone probe). The remaining cost is paint/submit.
- `frameSwapped` is a rendering/submission boundary. It is not display scanout,
  and in offscreen software mode frames are produced on update, not at 60 Hz.
- Partials are not debounced or merged anywhere; every server delta is
  delivered and displayed. Duplicate deltas and post-final late events are
  discarded by `TranscriptAdapter`.

## 4. Instrumentation

`src/vsl/asr/trace.py` is an opt-in, bounded (`deque(maxlen=400 000)`) event
recorder. `record()` is a single call that returns immediately when no trace is
active, so production behaviour and logging are unchanged; a diagnostic must
call `trace.start()` explicitly. Events are small dicts stamped with
`time.perf_counter_ns()` on the thread where the event happens — capture
thread, asyncio loop, or Qt main thread — and are drained after the timing
window closes, never written from an audio or inference thread.

Hooks added (one line each, all inert by default):

| Point | Event |
|---|---|
| `capture.MicCapture.blocks` | `capture_block` (seq, bytes, read_ms, dsp_ms, gap_ms) |
| `nemo_asr._enqueue` | `enqueue` (seq, qdepth, backlog_ms) |
| `nemo_asr._sender` | `sent` (seq, send_ms, qdepth) |
| `nemo_asr._receiver` | `recv`, `partial` (chars, segment, blocks_sent), `final`, `commit` |
| `nemo_asr._emit_event` | `emit` |
| `nemo_asr._start_capture` | `vad` (ms), `vad_onset` (rms, threshold) |
| `service._thread_event` / `_handle_raw` | `service_thread_rx`, `service_rx`, `service_adapter`, `service_emit` |
| benchmark only | `frame`, `play_start`, `play_done` |

Clock comparability: all events are in one VSL process and share
`perf_counter`; they are directly comparable. The NeMo-Speech.cpp server is a
separate process, so **no server clock is ever subtracted**. Server-side time is
bounded from the parent's own send stamp to the parent's own receive stamp.

Overhead (§9): 0.50 µs per active event, 0.19 µs per call when inactive. At
~5 events per 100 ms block that is ~2.5 µs per block, i.e. ~0.0025 % of one
core. An A/B run of 12 audio-paired trials measured first-partial medians of
1113.5 ms traced vs 1093.3 ms untraced (+20 ms, 1.8 %), inside the 30–90 ms
run-to-run noise of this machine, so the instrumentation is not creating the
latency it reports.

## 5. Speech onset versus segment start

Two references are reported:

- **Segment start** — first 100 ms block submitted (what the earlier audit
  measured).
- **Speech onset** — first 20 ms frame whose RMS crosses the voice floor.

For files, onset is found by a 20 ms frame scan over the stimulus with VSL's
absolute floor (170). Two consecutive frames must cross it. The stimuli have
digital silence rather than room noise, so no relative term is applied; a quiet
fricative still counts. Measured onsets: John 3:16 140 ms, Offering 120 ms,
Psalm 32:11 220 ms, Romans 8:28 120 ms, "Amen" 120 ms, long passage 140 ms.

For the microphone, the primary onset is the **production VAD's own
`speech_start`** on the same captured stream (20 ms frames, adaptive floor,
threshold `max(170, 3×floor)`). The captured waveform is also scanned as an
independent cross-check. Onset precision is one 20 ms frame plus the 100 ms
block that carried it; on the microphone it also includes the device/WASAPI
buffer (reported as 3–10 ms low-latency input by PortAudio).

## 6. Mode A — controlled replay through the production path

Seven stimuli × 5 trials, real-time 100 ms cadence, blocks injected through the
**production `AsrService`** with a replay listener injected in place of the
microphone; the operator window and `Main.qml` were instantiated offscreen so the real QML transcript panel was updated and painted. 35 trials,
216.5 s of replayed audio (205 s of it speech). All runs are warm: the server
was already serving before timing started, so model load is excluded. Every
number below is a direct measurement unless marked otherwise.

### 6.1 First-partial latency per stimulus (median of 5)

| Stimulus | File s | Onset → first partial | Min | Max | Onset → painted frame |
|---|---:|---:|---:|---:|---:|
| John 3:16 | 4.584 | 1096.8 ms | 1079.0 | 1114.8 | 1116.6 ms |
| Offering ("We will now take the offering") | 2.544 | 1112.1 ms | 1109.7 | 1189.7 | 1131.2 ms |
| Psalm 32:11 | 4.139 | 1001.3 ms | 976.1 | 1063.7 | 1012.8 ms |
| Romans 8:28 | 3.979 | 1117.3 ms | 1082.2 | 1126.8 | 1131.6 ms |
| "Amen." (0.56 s of speech) | 1.494 | 1118.7 ms | 1111.6 | 1136.3 | 1131.2 ms |
| Long passage (14.9 s of speech) | 15.917 | 2228.5 ms | 2220.9 | 2249.9 | 2239.9 ms |
| Passage with natural pauses | 10.398 | 1132.4 ms | 1115.8 | 1160.5 | 1145.9 ms |

"Amen" is decisive: 0.56 s of speech, first partial still at 1.12 s — the delay
does not depend on how much has been said. The long passage is slow because its
first hypothesis arrived without the opening word: its text began at "let us
not" (the utterance starts "Beloved, let us not…"), so the boundary that could
carry the phrase came one period later than usual — see §8.

### 6.2 Stage durations across those 35 trials

| Stage | n | Median | P95 | P99 | Max |
|---|---:|---:|---:|---:|---:|
| Onset block delivery (block already holds the onset in replay) | 35 | −20.1 ms | −19.4 | −19.2 | −19.2 |
| Audio written to the server at first partial | 35 | 1300 ms | 2400 | 2400 | 2400 |
| Last audio write → first partial | 35 | 38.1 ms | 87.9 | 93.1 | 95.2 |
| **Speech onset → first partial** | 35 | **1115.8 ms** | 2234.4 | 2249.3 | 2249.9 |
| Segment start → first partial | 35 | 1238.7 ms | 2374.4 | 2389.3 | 2389.9 |
| Partial → Qt signal delivered | 35 | 0.0 ms | 0.0 | 0.0 | 0.0 |
| Partial → `AsrService` receipt | 35 | 1.3 ms | 2.4 | 2.9 | 3.1 |
| Adapter + `transcriptChanged` | 35 | 0.2 ms | 0.3 | 0.3 | 0.3 |
| `transcriptChanged` → painted frame | 35 | 12.6 ms | 20.3 | 20.7 | 20.8 |
| **First partial → painted frame** | 35 | **14.4 ms** | 21.6 | 22.4 | 22.7 |
| **Speech onset → painted frame** | 35 | **1131.2 ms** | 2246.3 | 2265.4 | 2267.4 |

The negative first row is a replay artefact, not a queue: a block is submitted
when its 100 ms window *starts*, so the block carrying an onset at 220 ms is
already in the queue 20 ms before that instant. On the microphone the same
interval is 0–100 ms.

### 6.3 Queue, IPC and cadence (2,165 blocks)

| Measurement | Median | P95 | P99 | Max |
|---|---:|---:|---:|---:|
| Queue wait (enqueue → write) | 0.2 ms | 0.4 | 16.5 | 51.4 |
| WebSocket send (loopback) | 0.1 ms | 0.3 | 9.4 | 33.6 |
| Partial-to-partial interval | 1115.7 ms | 2301.0 | 2334.5 | 2399.6 |

The 16.5 ms p99 queue wait is Windows timer granularity waking the sender
(~15.6 ms), not accumulation: `backlog` never exceeded one block.

## 7. Mode B — actual microphone capture

Ten trials were run through the **real** `AsrService` microphone path (one
`RawInputStream`, one WebSocket) with a known stimulus played into the room
through the WASAPI output, 136.9 s of captured audio in total. Captured audio was retained only because
this diagnostic was explicitly run; it is synthetic SAPI speech, not a live
speaker and not Nigerian English.

Six of the ten trials are usable latency measurements (the production VAD found
an onset inside the playback window and the runtime produced a partial). Four
are excluded: two captured no partial at all (loopback level/noise), one had
the VAD already active before playback started, and one had the VAD lock onto a
later noise event, so its onset and utterance were not related.

| Stimulus | Waveform onset → partial | VAD onset → partial | VAD onset → frame | Partial → frame | Captured words |
|---|---:|---:|---:|---:|---:|
| John 3:16 | 1471.9 ms | 1371.7 ms | 1374.3 ms | 2.6 ms | 13 |
| Romans 8:28 | 1479.3 ms | 1379.2 ms | 1387.6 ms | 8.4 ms | 5 |
| Romans 8:28 | 1352.3 ms | 1332.2 ms | 1336.1 ms | 3.9 ms | 17 |
| "Amen." | 3375.1 ms (noise) | 917.1 ms | 926.3 ms | 9.2 ms | 1 |
| Passage with pauses | 1361.2 ms | 1341.1 ms | 1347.9 ms | 6.8 ms | 8 |
| Passage with pauses | 3478.4 ms (late) | 2460.0 ms | 2470.3 ms | 10.3 ms | 8 |

VAD onset → first partial: median **1356.4 ms**, P95 2189.8, max 2460.0 (n=6).
VAD onset → first painted frame: median **1361.1 ms**, P95 2199.6.

Capture and preprocessing in the cleanest trial (John 3:16, 78 blocks):

| Measurement | Median | P95 | P99 | Max |
|---|---:|---:|---:|---:|
| Block interval | 100.0 ms | 102.6 | 102.8 | 102.8 |
| `read()` call | 99.7 ms | 102.2 | 102.9 | 104.8 |
| Gain + level | 0.1 ms | 0.1 | 0.1 | 0.1 |
| Energy VAD | 0.1 ms | 0.2 | 0.3 | 0.3 |
| Queue wait | 0.2 ms | 0.4 | 2.3 | 2.6 |
| WebSocket send | 0.1 ms | 0.2 | 0.7 | 2.2 |

Another microphone trial showed a looser device cadence (P99 140.7 ms, max
198.3 ms against a 100 ms block) — occasional missed PortAudio ticks under
load. That is capture jitter, and it is bounded by the block queue, which never
exceeded one block.

## 8. What the numbers mean

At the first partial the parent process had already written **1.2–1.3 s** of
audio to the server and the hypothesis arrived **38 ms (median) after the last
write**. The hypothesis itself only covered the first ~0.5 s of speech. In
other words, the model had the audio, emitted promptly at its own boundary, and
the remaining ~0.6–0.7 s was still inside its streaming lookahead.

Successive partials arrive every **1.116 s** (median of 95 intervals; P95 2.3 s
when the stimulus contains long pauses). The first partial of each phrase is
the first of those boundaries after speech began. This is a fixed grid, not a
per-word cost:

```text
speech onset
   |                                                                   
   +---- block queued  ~0-100 ms (capture/replay quantisation)
   |
   +---- audio streamed into NeMo-Speech.cpp ................................
   |                                                                     |
   |    runtime buffers until its streaming window is complete           |
   |    (1.1 s chunk period, measured from partial cadence)              |
   |                                                                     |
   |                         first hypothesis emitted  +38 ms            |
   v                                                                     v
 0 ms                                                               ~1120 ms
                                                                        |
                            Python/Qt/QML: +14 ms  ---------------------+
                                                                        v
                                                             ~1131 ms painted
```

Charts: `bench_out/asr_pipeline_latency/latency_waterfall.svg` (stage
contributions) and `timeline_first_partial.svg` (one trial's events on a
millisecond axis).

The sustained run proves the grid dependency directly: each utterance starts at
an arbitrary phase of the 1.1 s grid, so its first partial waits **one to two
chunk periods**. Across 54 continuous utterances the first partial came
1019–2204 ms after onset (median 1469 ms), while audio-written-at-partial minus
onset ranged 1080–2280 ms. The isolated-phrase figure (~1.12 s) is simply the
best case, because a file starts just before a boundary.

## 9. Sustained operation and resources

Two continuous 301 s timelines (10 min 2 s total), full production path with the
offscreen UI, 25 ms resource sampling:

| Timeline | Utterances | Finalised | Dropped blocks | Backlog peak | First-partial median | Range |
|---|---:|---:|---:|---:|---:|---:|
| John 3:16 + 1 s silence | 54 | 54 | 0 | 1 block (100 ms) | 1468.8 ms | 1019–2204 ms |
| Passage with pauses + 1 s | 106 onsets / 96 segments | 96 | 0 | 1 block (100 ms) | — (segments not 1:1) | — |

| Resource | John timeline | Pauses timeline |
|---|---:|---:|
| VSL process CPU mean / peak | 11.5 % / 190.4 % | 11.5 % / 190.4 % |
| Nemotron CPU mean / peak | 80.4 % / 502.7 % | 80.5 % / 558.4 % |
| Nemotron RSS start → peak | 907.9 → 911.0 MB | 911.0 → 911.5 MB |
| VSL RSS peak (Qt app + offscreen scene graph; production operator-only runs were ~45 MB) | 461.2 MB | 334.5 MB |
| Nemotron threads | 22 | 22 |

Queueing never accumulated and nothing was dropped. The application keeps pace
with real time with a single block of slack; 54/54 and 96/96 utterances
finalised.

## 10. Model compute and real-time factor

Whole-file decode of the same WAVs on the same server, same model, same three
threads (`POST /v1/audio/transcriptions`, 12 decodes):

| Metric | Value |
|---|---:|
| Audio per decode | 3.98–4.58 s |
| Decode time (warm median) | 790.9 ms |
| **RTF (warm median)** | **0.191** (range 0.179–0.211) |

The model computes roughly five times faster than real time when it can decode
a whole file. The streaming path is faster still per chunk: the parent-side
upper bound on per-chunk processing is the 38 ms (P95 88 ms) between the last
block write and the partial, i.e. **derived streaming RTF ≤ 0.09** for a 1.1 s
chunk. Neither figure includes queue idle time.

## 11. Internal streaming configuration: what is and is not exposed

Checked against the shipped runtime (0.3.0) binary and its help/`--config`
surface:

| Item | Finding |
|---|---|
| Chunk size / shift / left context | **Not exposed.** No `--asr.streaming.chunk*`, `shift*` or `left_context*` option exists; the binary contains `chunk_len`/`chunk_frames` strings only for diarizer/SALM geometry. |
| Right context | Exposed and set: `--asr.streaming.rnnt_right_context 13`. |
| Partial-emission conditions | Not exposed; measured empirically at one boundary per ~1.116 s. |
| Encoder cache / audio aggregation | Not exposed; behaviour inferred from timing only. |
| Decoder execution | Not exposed; no encoder/decoder/joint timings in server output. |
| Model metadata | `nemo-speech model info` reports architecture, tensor counts and types only. |

No internal value is asserted beyond what the command line and the measured
cadence show. `--config FILE` accepts an ASR YAML tree, but no schema or
defaults ship with the runtime, so it could not be used to enumerate values.

## 12. Answers to the required questions

1. **Speech-onset → first partial** (isolated replay, n=35): median **1115.8 ms**,
   P95 2234.4, max 2249.9. In continuous speech (n=54): median 1468.8 ms, range
   1019–2204 ms. [direct]
2. **Speech-onset → first visible transcript**: median **1131.2 ms**, P95
   2246.3, max 2267.4. Visible cost beyond the partial is 14.4 ms median.
   [direct]
3. **Audio capture and block delivery**: capture block period 100.0 ms (P95
   102.6), `read()` 99.7 ms median, gain+level 0.1 ms, VAD 0.1 ms. One block of
   quantisation (≤100 ms) plus device buffering (3–10 ms reported). [direct]
4. **Preprocessing**: 0.1 ms per block for gain and level, 0.1 ms for the VAD;
   no resample/downmix/RNNoise in the application path. [direct]
5. **Queue waiting**: 0.2 ms median, 0.4 P95, 16.5 P99, 51.4 max over 2,165
   blocks; backlog never above one block. [direct]
6. **IPC**: loopback WebSocket send 0.1 ms median, 0.3 P95, 9.4 P99. [direct]
7. **Nemotron inference**: internal timings are not exposed. The directly
   measured parent-side interval from the last audio write to the partial is
   38.1 ms median (P95 87.9, max 95.2). Whole-file decode of ~4 s takes 791 ms.
   [direct for the interval; internal breakdown not measurable]
8. **Faster than real time?** Yes: batch RTF 0.191; streaming ≤0.09 derived.
   [calculated]
9. **Does NeMo-Speech.cpp accumulate audio internally?** Yes: 1.2–1.3 s of
   audio was written before the first hypothesis, while its text covered only
   ~0.5 s, and emissions repeat every 1.116 s. The buffer itself is not
   inspectable. [inferred from timing + protocol]
10. **Is the first partial withheld after generation?** No evidence of it. The
    partial reaches Python 38 ms after the last audio write, so no Python- or
    IPC-side hold exists. Generation time inside the runtime is not observable,
    so a hold *inside* the runtime cannot be ruled out, but nothing in the trace
    suggests one. [inferred]
11. **C++ emission → Python receipt**: the Python receipt is the same event
    (stamped in `_receiver`); Qt signal delivery is 0.0 ms, `AsrService` receipt
    1.3 ms later. [direct]
12. **Python receipt → QML rendering**: 1.3 ms to the service, 0.2 ms adapter and
    notify, 12.6 ms to the painted frame; 14.4 ms from partial to frame. [direct;
    frameSwapped is a submission boundary, not scanout]
13. **Largest contributor**: the runtime's streaming window — 1.1 s of the
    1.12 s onset-to-partial median. Capture, preprocessing, queues, IPC, Qt and
    QML together account for ~15 ms. [direct + calculated]
14. **Does the microphone add significant delay vs replay?** No additional
    pipeline stage delay: mic median 1356 ms vs replay 1116 ms, and the
    difference is consistent with the VAD onset definition (20 ms frame plus a
    100 ms block), the acoustic path and room noise. Capture itself contributes
    ≤100 ms of quantisation and P95 2.6 ms of jitter in the clean trial. The
    microphone comparison is therefore supportive, not an exact A/B. [direct,
    with the stated differences]
15. **What explains the previously reported 1.22 s?** Segment start → first
    partial is reproduced at **1238.7 ms** median (earlier audit: 1219–1265 ms).
    It decomposes as ~120 ms of leading silence in the stimulus (counted as
    latency when the clock starts at file start) + ~1.0–1.1 s until the first
    streaming boundary that can carry a hypothesis + 38 ms of runtime emission
    + 14 ms of Python/Qt/QML. The 1.22 s is the model's first chunk plus the
    file's own lead-in, not processing overhead. [direct + calculated]

## 13. Stable transcript

With 2.0 s of real trailing silence appended so the runtime's own
end-of-utterance logic fires (12 trials):

| Metric | Median | P95 | Max |
|---|---:|---:|---:|
| Last voiced sample → final transcript | 1200.7 ms | 1599.0 | 1600.4 |

The 800 ms endpointing setting accounts for most of this; the remainder is the
decode of the final chunk. When the stream is cut instead of endpointed (the
default trial shape, which calls `stop()` right after the file), the final
depends on how far the decoder is behind at commit time and ranged 0.2–3.6 s
after the last write. That path is a benchmark artefact, not live behaviour:
live audio ends with silence and takes the endpoint path above.

Partial updates per utterance: 3 for John 3:16 and Psalm 32:11, 1 for the short
offering and "Amen", 10 for the long passage. Revisions increase monotonically;
duplicate deltas and post-final events are discarded by `TranscriptAdapter`
(adapter-enforced, covered by the existing tests).

## 14. Findings classified

- **Directly measured**: onset-to-partial, onset-to-frame, partial-to-frame,
  service/Qt/QML hops, queue wait, WebSocket send, block cadence, capture
  interval, DSP/VAD durations, backlog, drops, CPU/RSS, final latency with
  natural endpoint, whole-file decode time.
- **Calculated**: RTF, derived streaming RTF bound, waterfall sums.
- **Inferred**: internal chunk period (from partial cadence), internal audio
  accumulation, absence of a post-generation hold.
- **Not measurable with this build**: encoder/decoder/joint timings, exact
  chunk/left-context/shift values, the runtime's internal buffer contents,
  scanout (physical pixel) latency, PortAudio/WASAPI internal latency beyond
  the driver's reported figures.
- **Not tested**: live human speakers, Nigerian English, real sermon audio,
  NDI receiver output, Follow/retrieval/semantic hold (out of scope), clean
  machine or offline install.

## 15. Limitations

- All speech is Windows SAPI en-US synthesis. The microphone trials play that
  synthesis into the room through laptop speakers and capture it with the
  built-in array; this is a real capture path but not a real speaker, accent or
  room.
- Four of ten microphone trials could not be used; the acoustic loopback is
  marginal at this machine's levels (approximately −42 dBFS at the array).
- The Qt window was rendered offscreen with the software backend so the real QML
  panel could be measured without a display. `frameSwapped` therefore marks
  render submission; a GPU-composited window on a monitor adds compositor and
  scanout time that is not included.
- Server internals are opaque; the chunk period is measured, not read from
  configuration.
- One development laptop, one run per configuration; run-to-run variation of
  first-partial latency is 30–90 ms.

## 16. Reproduction

```bash
cd native-prototype
export PYTHONPATH=src
export QT_QPA_PLATFORM=offscreen

# Stimuli (SAPI) used by the microphone mode
./.venv/Scripts/python.exe -m vsl.bench.asr_pipeline --synthesize \
  --out bench_out/asr_pipeline_latency

# Mode A: replay through AsrService + QML, 5 trials per stimulus
./.venv/Scripts/python.exe -m vsl.bench.asr_pipeline --mode replay --ui --trials 5 \
  --out bench_out/asr_pipeline_latency \
  --wav bench_out/n110_nemotron/_phrase_john3_16.wav \
  --wav bench_out/n110_nemotron/_phrase_ordinary.wav \
  --wav bench_out/n110_nemotron/_phrase_psalm32_11.wav \
  --wav bench_out/n110_nemotron/_phrase_romans8_28.wav \
  --wav bench_out/asr_pipeline_latency/audio/_stim_amen.wav \
  --wav bench_out/asr_pipeline_latency/audio/_stim_pauses.wav \
  --wav bench_out/asr_pipeline_latency/audio/_stim_long.wav

# Mode A listener-only (reproduces the earlier 1.22 s number)
./.venv/Scripts/python.exe -m vsl.bench.asr_pipeline --mode replay --no-ui \
  --trials 3 --out bench_out/asr_pipeline_latency/overhead_trace --wav ...

# Instrumentation A/B
./.venv/Scripts/python.exe -m vsl.bench.asr_pipeline --mode replay --no-ui \
  --no-trace --trials 3 --out bench_out/asr_pipeline_latency/overhead_notrace --wav ...

# Mode B: real microphone, stimulus played into the room
./.venv/Scripts/python.exe -m vsl.bench.asr_pipeline --mode mic --trials 2 \
  --play-gain 3.0 --output-device 8 \
  --out bench_out/asr_pipeline_latency/mic --wav bench_out/n110_nemotron/_phrase_john3_16.wav

# Natural endpoint (2 s trailing silence)
./.venv/Scripts/python.exe -m vsl.bench.asr_pipeline --mode replay --ui --trials 3 \
  --tail 2.0 --out bench_out/asr_pipeline_latency/endpoint --wav ...

# 10-minute sustained run (2 x 300 s timelines)
./.venv/Scripts/python.exe -m vsl.bench.asr_pipeline --mode replay --ui --trials 1 \
  --gap 1.0 --duration 300 --tail 1.0 --out bench_out/asr_pipeline_latency/sustained \
  --wav bench_out/n110_nemotron/_phrase_john3_16.wav \
  --wav bench_out/asr_pipeline_latency/audio/_stim_pauses.wav

# Whole-file compute RTF on the same server
./.venv/Scripts/python.exe -m vsl.bench.asr_pipeline --mode replay --ui --trials 0 \
  --batch-rtf --out bench_out/asr_pipeline_latency/batch --wav ...

# Tables and charts
PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe \
  bench_out/asr_pipeline_latency/build_evidence.py
```

## 17. Artifacts

Under `native-prototype/bench_out/asr_pipeline_latency/`:

| Path | Contents |
|---|---|
| `run_config.json` | environment, pinned model, exact server command line, argv |
| `trial_*.json`, `trial_*_trace.jsonl` | per-trial metrics and raw event trace (replay, full path) |
| `listener_only/` | listener-only replay baseline (no Qt, tracing on) |
| `overhead_trace/`, `overhead_notrace/` | A/B instrumentation runs |
| `endpoint/` | natural-endpoint trials with 2 s trailing silence |
| `mic/`, `mic/captured/*.wav` | microphone trials, captured waveforms, traces |
| `sustained/` | two 300 s timelines with per-utterance segments and resources |
| `batch/batch_rtf.json` | whole-file decode timings and RTF |
| `summary.json`, `summary_tables.md` | aggregate stages and tables |
| `latency_waterfall.svg` | stage contribution to onset → visible transcript |
| `timeline_first_partial.svg` | one trial's measured event timeline |
| `run_*.log`, `pytest_relevant.log` | console output and the regression run |
| `src/vsl/asr/trace.py`, `src/vsl/bench/asr_pipeline.py` | instrumentation and harness |
| `build_evidence.py` | table/chart generator |

## 18. Regression check

```bash
export QT_QPA_PLATFORM=offscreen
./.venv/Scripts/python.exe -m pytest tests/test_n110_asr.py \
  tests/test_n1110h_bible_navigation.py tests/test_n1110h_semantic_navigation.py \
  tests/test_presentation.py tests/test_n1111_multilingual_navigation.py -q
```

Result: 249 tests, 0 failures, exit status 0. The full suite was not re-run;
the previously recorded full-suite baseline (1127 passed, 4 failures in
`test_retrieval_book_aliases.py`) is unrelated to this diagnostic.

No production model, audio, block size, thread count, VAD, Follow, navigation,
retrieval, hold or presentation behaviour was changed. The only production-code
edits are the inert tracing hooks described in §4.
