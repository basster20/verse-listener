# ASR and Follow Latency Audit

Date: 2026-12-01
Status: measured baseline on one development machine. No production setting was
changed to obtain it.

## 1. Scope

This audit measures the existing VSL streaming pipeline exactly as shipped:

- Nemotron Speech Streaming English 0.6B, GGUF Q8_0, CPU only.
- NeMo-Speech.cpp 0.3.0 over the local WebSocket protocol.
- 16 kHz mono PCM16, 100 ms blocks (1,600 samples), one capture/listener stream.
- RNNoise/VAD and the single-listener rule untouched (`use_mic=False` replay
  therefore bypasses the microphone DSP stage by design).
- Follow mode and the 4.0 s semantic hold untouched.

Nothing was re-quantised, re-chunked, re-threaded or replaced. The benchmark
scripts are diagnostic: they read the same listener, the same server and the
same navigation objects that production uses.

## 2. Environment

| Item | Value |
|---|---|
| OS | Windows 11 (10.0.26200) |
| CPU | Intel, 4 physical / 8 logical cores |
| RAM | 15.8 GB |
| Python | 3.13.7 (project `.venv`) |
| Model | `nemotron-speech-streaming-en-0.6b.q8_0.gguf`, 699,872,960 bytes |
| Model SHA-256 | `d9a01898d2a611c8764e23a1c2f45e70bbd5a425dc4de93692ac951dd603812d` |
| Runtime | NeMo-Speech.cpp 0.3.0, CPU backend |
| HTTP threads | 2 (runtime default) |
| ASR threads | 3 (`NEMOTRON_ASR_THREADS`) |
| RNNT right context | 13 |
| Endpointing | 800 ms |
| Max queued audio | 3.0 s / 64 blocks |

This is a development laptop, not a clean or dedicated broadcast machine. Other
processes (editor, browser, the Qt app) were running.

## 3. Method

- Monotonic `time.perf_counter()` timestamps throughout. Listener events are
  captured on the listener's own event callback, so the timestamps are not
  delayed by any UI thread.
- Audio is replayed from the original Windows SAPI WAVs in
  `bench_out/n110_nemotron/`, 100 ms blocks at real-time cadence, through
  `NemotronListener(use_mic=False)`. This is prerecorded synthetic speech, not a
  live speaker.
- A resource sampler thread reads, every 25 ms, the listener's own backlog
  counters (`backlog`, `backlog_ms`, `_queue_bytes`, `dropped`) and the CPU/RSS
  of this process and the Nemotron server process via `psutil`. It never touches
  the audio path.
- Follow is exercised under offscreen Qt (`QT_QPA_PLATFORM=offscreen`,
  `QT_QUICK_BACKEND=software`) by instantiating `AppController` and replaying
  real final events into `ScriptureNavigation.followFinal`. The presentation
  callback is timed inside the same call.

Server model load happens in `ensure_server()` before timing starts. The
reported "cold start" is therefore the listener WebSocket connect after the
server is already serving, not model load.

## 4. Single-phrase baseline

Four phrases, one listener session each, real-time replay.

| Phrase | Audio s | Connect ms | First partial ms | First final ms | Final latency ms | End-to-end ms | e2e/audio | Backlog peak | Dropped |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| John 3:16 | 4.584 | 56.4 | 1219.6 | 4618.2 | 1017.3 | 5208.4 | 1.136 | 1 block | 0 |
| Offering (ordinary) | 2.544 | 55.9 | 1221.2 | 2318.1 | 717.7 | 3317.8 | 1.304 | 1 block | 0 |
| Psalm 32:11 | 4.139 | 59.7 | 1264.5 | 4679.4 | 1478.8 | 4936.3 | 1.193 | 1 block | 0 |
| Romans 8:28 | 3.979 | 65.1 | 1219.3 | 4390.9 | 1390.4 | 4643.3 | 1.167 | 1 block | 0 |

`Final latency` is last-voice to final in the listener's own clock.
`End-to-end` is feed start to `stop()` returning, so it includes the trailing
finalisation wait; the `e2e/audio` column is therefore **not** an inference RTF.

Resources during the same runs:

| Phrase | Server CPU mean % | Server CPU peak % | Server RSS start → peak MB | VSL RSS MB |
|---|---:|---:|---:|---:|
| John 3:16 | 100.6 | 484.9 | 907.5 → 909.7 | 44.5 |
| Offering | 120.1 | 661.5 | 909.8 → 910.1 | 45.0 |
| Psalm 32:11 | 100.1 | 514.8 | 910.2 → 910.5 | 44.7 |
| Romans 8:28 | 101.1 | 703.8 | 910.5 → 910.5 | 45.0 |

`psutil` per-process CPU is summed across cores on Windows, so 100 % is about
one full core and 485–704 % is a burst using 5–7 threads' worth of CPU. The mean
over a phrase is ~1 core because the 3 inference threads are idle between
blocks.

Two runs of the same four phrases differed by roughly 30–90 ms in first-final
time (1–2 %), which is the run-to-run noise floor for this machine.

## 5. Sustained operation

John 3:16 repeated 6 times with 1.0 s of true PCM16 silence between repetitions,
one listener, 32.6 s timeline, real-time cadence.

| Metric | Value |
|---|---|
| Segments finalised | 6 of 6 |
| Dropped blocks / samples | 0 / 0 |
| Backlog peak | 1 block (0 ms of queued audio) |
| Final latency per segment | 984.7, 1032.6, 987.4, 998.0, 998.3, 996.5 ms |
| Mean final latency | 999.6 ms |
| Final-to-final cadence | 5648.1, 5555.1, 5610.3, 5600.8, 5597.7 ms |
| Expected cadence (4.584 s + 1.0 s) | 5584 ms |
| Server CPU mean / peak | 80.0 % / 639.2 % |
| Server RSS start → peak | 907.6 → 910.7 MB (+3.1 MB) |
| VSL RSS start → peak | 44.5 → 45.2 MB |

The cadence stayed within ~64 ms of the ideal 5.584 s over 32.6 s, so playback
never accumulated a backlog. Memory was flat: +3.1 MB on the server over six
segments, no growth trend in VSL.

## 6. Follow mode

Follow compares the final transcript's content words with the current and next
verse (`_reading_evidence`), so the scenarios use verse reading, not navigation
commands.

| Scenario | Input | Accepted | Decision + presentation ms | Reference | Correct |
|---|---|---|---:|---|---|
| Reading advance | John 3:16 verse text | yes | 0.634 | John 3:16 → John 3:17 | yes |
| Duplicate final | same utterance + sequence | no | 0.006 | John 3:17 unchanged | yes |
| Negative control | "We will now take the offering" | no | 0.060 | John 3:16 unchanged | yes |
| Manual pre-advance | John 3:16 verse text | yes | 0.828 | John 3:16 → John 3:17 | yes |
| Manual navigation | `goToReference(Psalms 23:1)` | yes | 0.622 | John 3:17 → Psalms 23:1 | yes |
| Reading after manual move | John 3:16 verse text | no | 0.067 | Psalms 23:1 unchanged | yes |

Findings:

- Follow's own cost is sub-millisecond. The decision and the presentation it
  triggers are the same call, so presentation latency is included above.
- Duplicate finals are rejected by utterance identity in 6 µs, which is the
  intended idempotency guard.
- A manual verse change during active Follow is honoured, and a later reading of
  the old verse does not drag the display back. Follow stays `active` at the new
  position.
- The semantic hold does not apply: navigation presents through
  `PresentationOrigin.MANUAL` (`AppController._present_navigation_row`), and the
  4.0 s hold is only checked in `presentAutomatic`.

## 7. Word error rate

References are the exact texts the WAVs were synthesized from in
`bench_out/n110_nemotron/run_n110.py`. Normalisation is lowercase, punctuation
stripped, whitespace collapsed.

| Phrase | Ref words | Errors | WER | Exact |
|---|---:|---:|---:|---|
| John 3:16 | 13 | 0 | 0.000 | yes |
| Offering | 6 | 0 | 0.000 | yes |
| Psalm 32:11 | 9 | 0 | 0.000 | yes |
| Romans 8:28 | 10 | 1 | 0.100 | no |

Corpus WER: 2.6 % (1 deletion in 38 words). The single error is the word
"chapter" in "Romans chapter eight verse twenty eight"; the transcript still
contains book, chapter and verse and the reference is unambiguous.

## 8. Derived latency picture

- First partial text appears 1.22–1.26 s after the first audio block, i.e. after
  about 12 blocks. This is stable across phrases and across the sustained run.
- Final latency after the last voiced sample is 0.72–1.48 s, mean ~1.0 s in the
  sustained run.
- Total listener-visible delay for a short phrase is therefore ~2.3–5.2 s from
  the start of speech, dominated by how long the speaker keeps talking, not by
  processing backlog.
- Queue depth never exceeded one block and no sample was ever dropped, including
  the 32.6 s sustained run. The 100 ms feed path is not the bottleneck.
- The pipeline cannot be decomposed further from the public runtime: NeMo-
  Speech.cpp 0.3.0 exposes only `RNNT_RIGHT_CONTEXT = 13` among the internal
  streaming chunk/context parameters. Encoder, decoder and joint-network timings
  are not reported by the server, so the algorithmic streaming delay cannot be
  separated from inference time in this build.

## 9. Not measured

These are explicit gaps, not passes:

- **Live microphone, RNNoise and VAD.** Replay uses `use_mic=False`, which
  bypasses capture and the microphone DSP chain. Microphone latency is not
  included in any number above.
- **QML render latency.** Timing stops at the navigation presentation callback.
  The Qt signal hop into `AsrService`, model updates and QML painting were not
  instrumented, so "transcript to pixels" is not measured.
- **NDI / output latency.** No NDI receiver was attached.
- **Model load / clean start.** Server startup is excluded; no clean-machine or
  offline install was performed.
- **Automatic retrieval and the 4.0 s semantic hold end-to-end.** The semantic
  Bible pack is not present in the project, so no automatic candidate was
  produced. The hold's 4.0 s constant and its manual-path bypass were verified
  by code inspection, not by a timed retrieval run.
- **Translation switch during Follow.** Not exercised.
- **Live speakers, accents, room noise.** All audio is Windows SAPI en-US
  synthesis; the 38-word WER corpus is far too small to be a general accuracy
  claim.
- **Encoder/decoder/joint timings.** Not exposed by the runtime.

## 10. Reproduction

```bash
cd native-prototype
export PYTHONPATH=src

# Single-phrase baseline (instrumented)
./.venv/Scripts/python.exe -m vsl.bench.asr_latency --realtime \
  --out bench_out/asr_follow_latency \
  --wav bench_out/n110_nemotron/_phrase_john3_16.wav \
  --wav bench_out/n110_nemotron/_phrase_ordinary.wav \
  --wav bench_out/n110_nemotron/_phrase_psalm32_11.wav \
  --wav bench_out/n110_nemotron/_phrase_romans8_28.wav

# Sustained: 6 repetitions, 1 s of silence between
./.venv/Scripts/python.exe -m vsl.bench.asr_latency --realtime --repeat 6 --gap 1.0 \
  --out bench_out/asr_follow_latency \
  --wav bench_out/n110_nemotron/_phrase_john3_16.wav

# Follow scenarios (offscreen Qt)
./.venv/Scripts/python.exe -m vsl.bench.follow_latency --out bench_out/asr_follow_latency

# WER against the original synthesis references
./.venv/Scripts/python.exe -m vsl.bench.asr_wer --dir bench_out/asr_follow_latency
```

The sustained run overwrites `asr_summary.json`; per-phrase result files are
kept separately, which is why the WER step reads `--dir`.

## 11. Regression check

Relevant existing tests, unmodified:

```bash
export QT_QPA_PLATFORM=offscreen
./.venv/Scripts/python.exe -m pytest \
  tests/test_n110_asr.py tests/test_n1110h_bible_navigation.py \
  tests/test_n1110h_semantic_navigation.py tests/test_presentation.py \
  tests/test_n1111_multilingual_navigation.py -q
```

Result: 249 passed, 0 failed. The full suite was not run in this pass; a
previous full run recorded 1127 passed, 4 failed in
`test_retrieval_book_aliases.py`, 1 skipped, and those retrieval failures are
unrelated to this diagnostic work.

## 12. Artifacts

| Path | Contents |
|---|---|
| `bench_out/asr_follow_latency/_phrase_*.json` | per-phrase result, listener stats, resources |
| `bench_out/asr_follow_latency/_phrase_*.jsonl` | partial/final event timeline |
| `bench_out/asr_follow_latency/*_resources.jsonl` | 25 ms backlog/CPU/RSS samples |
| `bench_out/asr_follow_latency/_phrase_john3_16_repeat6_gap1.json` | sustained run |
| `bench_out/asr_follow_latency/follow_scenarios.json` | six Follow scenarios |
| `bench_out/asr_follow_latency/wer.json` | WER table |
| `bench_out/asr_follow_latency/run_*.log`, `pytest_relevant.log` | raw console output |
| `src/vsl/bench/asr_latency.py`, `follow_latency.py`, `asr_wer.py` | benchmark code |
