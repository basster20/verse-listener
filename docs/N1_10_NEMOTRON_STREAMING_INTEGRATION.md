# N-1.10 — VSL streaming ASR integration

This document describes how VSL turns microphone audio into transcript events,
reference candidates and presentation actions. It covers the model and runtime,
capture path, event normalisation, trigger policy, Follow integration and the
known limits.

## 1. Runtime and model identity

VSL uses one local NeMo-Speech.cpp server and one streaming Nemotron model. The
model and runtime are application resources; VSL never downloads or substitutes
another model at runtime.

| Property | Value |
|---|---|
| Runtime | NeMo-Speech.cpp 0.3.0 |
| Model | `nvidia/nemotron-speech-streaming-en-0.6b` |
| Revision | `ebe59e5a817142986528bbbee5dba8db7b38ed50` |
| File | `nemotron-speech-streaming-en-0.6b.q8_0.gguf` |
| Quantisation | Q8_0 |
| Size | 699,872,960 bytes |
| SHA-256 | `d9a01898d2a611c8764e23a1c2f45e70bbd5a425dc4de93692ac951dd603812d` |
| Backend | CPU (`--asr.backend.gpu -1`) |
| Input | 16 kHz mono PCM16 |
| Transport | one local WebSocket, `ws://127.0.0.1:8080/v1/audio/transcriptions/realtime` |
| Endpointing | 800 ms |
| Right context | `rnnt_right_context=1` |

`RNNT_RIGHT_CONTEXT = 1` is deliberate. Lower values reduce first-partial
latency; 1 is the fastest measured value that kept every Bible reference in the
synthetic corpus correct without dropping audio blocks. It can be overridden for
diagnostics with `VSL_NEMOTRON_RIGHT_CONTEXT`; a code change is not required.

The model is verified against its size and SHA-256 at startup. Verification is
cached in `%LOCALAPPDATA%\VSL\model-verification.json` and keyed by the file's
path, size and modification time. A missing or damaged model stops the speech
path with an actionable error; it does not fall back to another engine.

Resources are resolved relative to the application, not a developer path:

```text
models/nvidia/nemotron-speech-streaming-en-0.6b/<revision>/*.gguf
runtime/nemo-speech/0.3.0/bin/*
```

`VSL_RESOURCE_ROOT` and `VSL_NEMOTRON_BIN` exist for packaged builds and isolated
tests.

## 2. Capture and DSP

`asr/capture.py` owns microphone capture:

- `sounddevice.RawInputStream` provides 16 kHz mono PCM16 blocks.
- The selected device is remembered; a disconnected or suspended input is
  reopened automatically rather than requiring the operator to press Listen
  again.
- A stall watchdog aborts and reopens a stream whose `read` stops returning.
- Input overflow is counted but the returned block is still delivered because it
  contains valid audio.
- The 0–100 input-volume control is a ±10 dB software trim. 50 is unity, and the
  same processed samples feed the stream, VAD and level meter.
- Noise suppression is opt-in. A fourth-order 80 Hz high-pass removes rumble and
  a spectral-flatness gate attenuates steady broadband noise. The gate uses a
  100 ms block, a smoothed release and a per-sample ramp, so it cannot introduce
  a block-boundary discontinuity. It is implemented locally and is not presented
  as RNNoise.
- Multichannel input is handled by `vsl_audio_channels`; the selected channel is
  routed into the one capture stream without creating a second recogniser.

The capture path never claims a failed device is recording. A missing device,
permission failure, or silent stream is surfaced in the UI with the underlying
PortAudio reason where available.

## 3. Transcript events

`asr/adapter.py` normalises the backend protocol into VSL events. The runtime
sends a growing hypothesis per spoken segment as
`conversation.item.input_audio_transcription.delta` (partial), followed by a
`...completed` event (final). Deltas are appended to the active segment; the
backend supplies no utterance id.

The adapter derives the identities the rest of VSL uses:

| Identity | Meaning |
|---|---|
| `session_id` | One WebSocket/ASR session |
| `utterance_id` | One logical spoken utterance, derived from the client's monotonic segment id |
| `revision` | Accepted transcript revision inside that utterance |
| `sequence` | Monotonic event order for diagnostics |

The adapter never invents confidence, never merges utterances and never lets a
late partial overwrite a final. A final can be marked discarded or unfinalized
for diagnostics, but the displayed transcript is not silently replaced.

`reference_text` is a separately repaired form used only for reference
extraction. The displayed transcript remains the original recognised text.
`reference_context` carries chapter/verse context when Nemotron's endpointing
splits a reference across finals.

## 4. Trigger policy

Retrieval does not run on every token. `asr/policy.py` applies one policy:

- a partial transcript may invoke direct reference recognition as soon as it
  contains a complete, explicit verse reference;
- shingle, semantic and text retrieval wait for a stable partial or the final
  utterance;
- an unchanged query is not searched again, but identical text in a new
  utterance is a new request;
- later revisions supersede earlier ones inside the same utterance.

The policy returns a decision; it does not retrieve, score or present anything.
`RetrievalEngine` remains the only component that decides eligibility.

## 5. Coordinator and presentation

`asr/coordinator.py` is the boundary between transcript events and
`WorkspaceState`/`PresentationService`:

- partial events update the live transcript and may trigger the direct fast
  path;
- stable or final events run the configured retrieval path;
- retrieval results become candidate rows, not automatic presentation, unless
  the operator's current mode and the result's eligibility allow it;
- Follow activity is recorded separately so a manual takeover is not undone by
  a later transcript revision;
- every Qt-visible update is marshalled onto the GUI thread before it touches
  workspace or presentation state.

One service owns the one listener, the one transcript stream and the one
coordinator. The WebSocket and runtime stay in a worker thread.

## 6. Voice commands and follow

`asr/voice_commands.py` maintains the bounded custom command table. Phrases are
normalised by lowercasing and replacing non-alphanumerics with spaces; exact
normalised duplicates are removed with the first definition winning. Commands
map to existing actions such as next/previous verse or chapter, translation
selection and presentation controls. The table has a fixed maximum so a QML
editor cannot grow it without limit.

`asr/navigation_commands.py` handles spoken navigation, and
`asr/reference_context.py` repairs references split across finals. Follow uses
the same transcript events; manual navigation cancels pending Follow content and
is not overwritten by a late recognition result.

## 7. Failure behaviour

| Condition | Behaviour |
|---|---|
| Model missing or checksum mismatch | Startup error; no ASR fallback |
| Runtime missing | Startup error with the expected runtime path |
| Port 8080 occupied | Server start fails with a clear diagnostic |
| Microphone unplugged or suspended | Capture reopens; existing model stays loaded |
| Stream stall | Watchdog aborts and reopens the stream |
| Server disconnect | Bounded reconnect attempts; state is visible in the UI |
| Semantic pack missing | Retrieval reports `resources-missing`; ASR is unaffected |

There is deliberately no second ASR provider, cloud fallback or hidden model
substitution.

## 8. Validation

The ASR suite covers:

- runtime and model identity, including checksum rejection;
- one-server and one-WebSocket lifecycle;
- start, listen, stop and restart;
- two utterances without state leakage;
- partial/final ordering, late-partial rejection and revision monotonicity;
- reconnect and shutdown;
- input-volume trim, noise suppression and device handling;
- VAD diagnostics without utterance gating;
- voice-command parsing and custom-command limits;
- reference extraction from partial and final transcripts;
- Follow activity and manual takeover;
- retrieval trigger policy and duplicate suppression.

Run the focused suite with:

```bash
.venv/Scripts/python.exe -m pytest -q tests/test_n110_asr.py \
  tests/test_n1110h_audio.py tests/test_n1122_natural_bible_calling.py \
  tests/test_n1112_chapter_follow.py
```

The complete `pytest` suite includes QML startup, outputs, NDI, themes and
presentation lifecycle tests.

## 9. Limits

- The model is English-only in this build.
- No Nigerian sermon corpus was available for a WER benchmark; recognition
  behaviour is validated by the reference corpus and regression tests, not a
  claimed word-error rate.
- The model and runtime add roughly 700 MB plus the runtime DLLs to a portable
  install.
- RNNoise is not bundled. Noise suppression is VSL's local spectral gate and is
  labelled as such.
- A semantic retrieval pack is optional and independent of ASR.
