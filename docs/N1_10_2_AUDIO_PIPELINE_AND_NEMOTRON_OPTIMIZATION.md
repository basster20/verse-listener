# N-1.10.2 — VSL audio pipeline and Nemotron optimization

This document covers the microphone path, VAD, stream compatibility and the
quality-preserving runtime settings used by VSL.

## 1. Pipeline

```text
selected input device
  → mono PCM16 capture at 16 kHz
  → input-volume trim (±10 dB)
  → optional noise suppression
  → VAD diagnostics / speech state
  → 100 ms PCM blocks over one local WebSocket
  → Nemotron streaming ASR
  → normalized transcript events
```

`vsl_audio_channels` selects and routes multichannel input. The selected channel
is downmixed into the one recogniser stream; capture, VAD, level metering and
retrieval all see the same processed samples.

The WebSocket contract is unchanged:

- one session per listening period;
- continuous PCM16, 16 kHz mono;
- 100 ms / 3,200-byte blocks;
- `input_audio_buffer.commit` on Stop;
- delta/final `conversation.item.input_audio_transcription.*` events;
- runtime endpointing at 800 ms, one final per completed utterance;
- reconnect discards stale audio and partial state.

VAD's maximum-segment marker is diagnostic only and is not sent to the runtime.
There is no second endpoint system.

## 2. Capture protection

A long service outlives hardware changes. VSL handles:

| Condition | Response |
|---|---|
| USB microphone unplugged | Reopen the stream; keep the loaded model |
| Windows suspends the endpoint | Reopen; state is visible in the UI |
| Driver stops returning audio | Stall watchdog aborts and reopens |
| Input overflow | Deliver the valid block and count the overflow |
| No input device/permission | Actionable error, never a false listening state |

The stall watchdog uses a block timestamp and a helper-thread abort so a `read`
that never returns cannot freeze the listening session. Reopen backoff starts at
one second and caps at five.

## 3. Input volume and noise suppression

The 0–100 input-volume control is a ±10 dB software trim. 50 is unity; the
endpoints are approximately 0.316 and 3.162 linear gain. Clipping is used instead
of integer wrap, so a loud input cannot turn into distortion with reversed
phase.

Noise suppression is opt-in and local:

- a fourth-order 80 Hz high-pass removes mains hum and handling rumble;
- a spectral-flatness gate attenuates steady broadband room noise;
- a 100 ms block, smoothed release and per-sample ramp prevent block-boundary
  discontinuity;
- sustained harmonic speech falls back to raw audio rather than being gated
  away.

It is not presented as RNNoise. No RNNoise model is bundled.

## 4. VAD

The VAD uses RMS speech start, natural endpoints, forced endpoints and a maximum
segment marker. VSL's values are:

| Setting | Value |
|---|---:|
| Frame | 20 ms |
| Speech start | RMS threshold |
| Pre-roll | 300 ms |
| Natural endpoint | 700 ms |
| Forced endpoint | continuous speech |
| Maximum segment marker | 15 s |

The VAD supplies speech state, pre-roll measurement, segment timing and
diagnostics. It **does not finalize utterances and does not gate audio**.
Nemotron's continuous stream and its own endpoint/completed events remain the
authority for transcript boundaries.

## 5. Resampling

Microphones may open at 44.1 or 48 kHz while the model requires 16 kHz mono
PCM16. Dropping samples would alias speech and room noise into the model band.
The DSP helper low-pass filters before interpolation, so the conversion is an
anti-aliased resample, not sample dropping.

The native-rate path is implemented and tested. The production MME path delivers
16 kHz directly on the tested Windows configuration; enabling native-rate
capture requires an acoustic A/B before it becomes a default.

## 6. Runtime threads and chunk size

Measurement method: one fresh server per setting, identical 16 kHz PCM replayed
at real time with silence, CPU sampled every 0.5 s after model load. “Machine” is
the average of per-core utilisation; process percentage is relative to one core.

Baseline with the runtime default (8 logical CPUs):

| Metric | Value |
|---|---:|
| Machine average | 83.14% |
| Median / P95 / max | 84.5% / 91.4% / 94.2% |
| Process | 609.7% of one core |
| RSS | 880.6 MB |
| Dropped / reconnects | 0 / 0 |

Inference dominates. Process CPU rises with `--asr.backend.threads`; capture,
framing, VAD and WebSocket I/O are small by comparison.

| Threads | Machine avg | Median | P95 | Process % one core | Finals | Dropped |
|---:|---:|---:|---:|---:|---:|---:|
| 2 | 22.88 | 22.3 | 33.1 | 136.1 | 5 | 0 |
| **3** | **48.50** | **49.1** | **71.5** | **230.9** | 5 | 0 |
| 4 | 57.94 | 57.9 | 66.2 | 318.8 | 5 | 0 |
| 6 | 79.76 | 80.1 | 92.3 | 468.1 | 5 | 0 |
| 8 | 83.86 | 85.6 | 89.8 | 636.6 | 5 | 0 |

A three-minute continuous session at three threads measured 44.4% machine
average, 43.9% median, 68.9% P95, 45 finals, 1,801 blocks, zero drops or
reconnects and flat RSS (880.2–880.3 MB).

**Selected: three threads.** It keeps more inference headroom than two under
sustained speech and produced transcripts identical to eight threads. Two
threads measured lower CPU and remains available through
`VSL_NEMOTRON_ASR_THREADS=2`; `0` restores the runtime default.

Chunk duration:

| Block | Machine avg | First partial | Final median |
|---:|---:|---:|---:|
| **100 ms** | 48.5% | **1,276 ms** | 990 ms |
| 200 ms | 39.1% | 1,360 ms | 951 ms |

Two hundred milliseconds is cheaper but adds about 84 ms to the first partial.
VSL keeps 100 ms because latency is not traded for a lower CPU number.

## 7. Recognition quality

Identical PCM and model, only the thread count changed (8 baseline → 3):

| Metric | Baseline | Improved |
|---|---:|---:|
| WER (four phrases) | 2.78% | 2.78% |
| CER | 4.37% | 4.37% |
| Finals | identical text | identical text |
| Dropped audio | 0 | 0 |

The one word error is the recogniser omitting “chapter” in “Psalm chapter thirty
two eleven”; the numbers are correct. The transcript is byte-identical at every
thread count tested. The phrase set is synthetic TTS, not a human or Nigerian
sermon.

Production retrieval on the measured transcripts:

| Transcript | Path | Top candidate | Eligible |
|---|---|---|---|
| “Turn with me to Romans eight verse twenty eight” | reference | Romans 8:28 | yes |
| “Please turn to Psalm thirty two eleven” | reference | Psalms 32:11 | yes |
| “For God so loved the world…” | shingle | John 3:16 (10 rows) | no |
| “We will now take the offering.” | text | Genesis 34:16 | no |

The John quotation is the correct top candidate but remains ineligible under the
existing evidence contract. The ordinary sentence is a known BM25 false positive
and cannot reach air. No eligibility rule was weakened for ASR.

## 8. CPU and memory result

| Metric | Baseline | Optimized |
|---|---:|---:|
| Sustained machine average | 83.1% | 44.4% (long) / 33.9% (30 s continuous) |
| Machine median | 84.5% | 43.9% |
| Machine P95 | 91.4% | 68.9% |
| Process | 609.7% one core | 238.8% one core |
| RSS | 880.6 MB | 880.2 MB (max 880.3) |
| Dropped / reconnects | 0 / 0 | 0 / 0 |
| Finals | 5 (22 s) | 45 (180 s) |

P95 bursts remain. Two threads lowers the average further but leaves less
inference headroom under sustained fast speech, so it is an override rather than
the default.

## 9. Validation and limits

The audio/ASR suite covers model identity and checksum rejection, one-server and
one-socket lifecycle, start/listen/stop/restart, two utterances without state
leakage, event ordering, reconnect, input-volume trim, noise suppression, device
handling, VAD diagnostics, voice commands, reference extraction and Follow
activity.

Known limits:

- no human live-microphone acceptance in this phase; the microphone evidence is
  ambient signal only;
- no Nigerian sermon/reference transcript, so no accent or WER claim is made for
  preaching;
- no RNNoise model is bundled;
- native-rate anti-alias capture is available but not the tested default;
- a 30-minute stability run was not performed; three minutes showed flat RSS and
  zero drops;
- a known text-path false positive remains ineligible and cannot auto-present;
- P95 CPU remains 68.9% during inference bursts.

These limits are explicit; none is a substitute for live acceptance with a
person at the selected microphone and a labelled sermon corpus.
