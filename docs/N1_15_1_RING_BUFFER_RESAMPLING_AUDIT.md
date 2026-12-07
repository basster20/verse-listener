# N-1.15.1 — Audio Ring Buffers and Resampling Audit

**Scope:** every bounded handoff between capture and Nemotron, plus the
windowed-sinc resampler used outside the normal 16 kHz microphone path.

## 1. Buffers and bounds

| Buffer / queue | Capacity | Contents | Behaviour |
|---|---|---|---|
| Microphone block | 1,600 samples (100 ms) | 3,200-byte PCM16 | Fixed in `capture.BLOCK`; one read per block. |
| VAD frame buffer | one `bytearray`, drained every 20 ms frame (640 B) | partial PCM | Bounded by block size + one frame. |
| VAD pre-roll | 5 frames (100 ms) | `deque(maxlen=5)` of 640 B frames | Bounded; oldest frame evicted. |
| VAD event history | 200 dicts | diagnostic events | Trimmed by 100 when full. |
| ASR queue | `asyncio.Queue(maxsize=65)` | PCM16 block refs plus one `_END` sentinel | One slot reserved for end-of-input. |
| ASR byte budget | 3.0 s = 96,000 B of PCM16 | queued audio | Drops the oldest complete block before adding a new one when either limit is exceeded. |
| ASR backlog counters | two integers | queued blocks / milliseconds | Diagnostic only; no audio retained. |
| Channel capture consumer | 16 packets, `drop_oldest=True` | exact-rate packets | Bounded by the audio-channel module. |
| Channel coalescing buffer | 3,200 B output block | PCM16 | Packet bytes are appended until one 100 ms block is complete. |
| Capture diagnostic tap | caller-owned | same block bytes | Passive; no second queue or capture stream. |

The ASR queue is therefore bounded twice: 65 object slots and three seconds of
audio. `_enqueue` removes the oldest **complete** block and increments
`dropped` / `dropped_samples`; it never truncates a block. `_enqueue_end` also
drains full slots before placing the single end marker. The producer is the
capture thread using `loop.call_soon_threadsafe`; the consumer and `_enqueue`
run on the listener event-loop thread. There is no newly introduced lock-free
path and no cross-thread mutation of queue bytes.

## 2. Ring-buffer correctness checks

- Audio queue wraparound/backpressure is exercised by
  `tests/test_n1151_efficiency.py::test_audio_queue_stays_bounded_and_counts_dropped_blocks`.
- VAD partial-frame carry is exercised with odd 13 ms blocks in the same file.
- Existing `tests/test_n1102_vad.py` covers speech start, endpoint, maximum
  segment, partial-frame buffering and quiet-floor adaptation.
- Queue-adjacent ASR tests cover drops, backlog snapshots and end-of-input.
- The channel adapter's `pending` bytearray is bounded by its packet size and
  is drained into 3,200-byte blocks. Its `bytes(pending[:n])` + `del` pattern is
  a repeated copy, but it runs at packet cadence (not per sample) and was left
  unchanged to avoid destabilizing packet-source ownership.
- `EnergyVAD.reset()` recreates its pre-roll, and a capture reopen resets the
  suppressor; the listener's queue is drained and ended on stop. No stale
  session audio is intentionally retained after teardown.
- No unbounded growth was found in the block path. The only deliberately
  growing structures are the bounded VAD event list and transcript history
  (200 entries, from N-1.15.0).

## 3. Resampler implementation

`resample_pcm16` is a 63-tap windowed-sinc FIR followed by linear
interpolation:

1. input `int16` -> float64;
2. anti-alias kernel at 45% of the lower Nyquist;
3. `np.convolve(..., mode="same")`;
4. output positions at the target rate, clipped to the last source sample;
5. `np.interp`, round, clip, `int16` bytes.

The normal microphone path opens at 16 kHz, so this function is not used for
live microphone capture. It is used by playback/replay/diagnostic paths and by
other callers that need a rate conversion.

### 3.1 What was already efficient

- The algorithm is vectorized; there is no Python per-sample loop.
- The filter shape, cutoff, anti-alias intent, interpolation and output length
  are unchanged.
- The FIR is short (63 taps), so direct convolution is appropriate; FFT
  convolution would add latency and a different numerical path for little gain.
- No persistent streaming state was added to the FIR. The existing per-block
  boundary behaviour is retained; changing it would change output at every
  block edge.

### 3.2 Implemented reuse

The kernel and position grids were rebuilt on every call even though source
rate, target rate, tap count, and 100 ms block geometry are fixed in a stream.

- `_lowpass_kernel(cutoff, rate, taps)` — bounded `lru_cache(maxsize=16)`,
  read-only kernel.
- `_resample_positions(count, source_size, source_rate, target_rate)` —
  bounded `lru_cache(maxsize=16)`, read-only positions.
- `_source_index(size)` — bounded cache for the `np.interp` source grid.
- `filtered[:samples.size]` — guards the existing `np.convolve(mode="same")`
  rule that returns `max(signal, kernel)` samples for blocks shorter than 63
  samples. This fixes a boundary error for one-sample/short blocks without
  changing normal blocks.

### 3.3 Measurements

Same-process alternating batches, 100 ms blocks, medians of five rounds:

| Case | Before | After | Change |
|---|---:|---:|---:|
| 48 kHz -> 16 kHz | 0.255 ms | 0.198 ms | -22.4% |
| 48 kHz, 20 ms block | 0.172 ms | 0.055 ms | -68% (initial probe; cache warm) |
| 22.05 kHz -> 16 kHz | 0.239 ms | 0.110 ms | -54% (initial probe) |
| 44.1 kHz -> 16 kHz | 0.456 ms | 0.192 ms | -58% (initial probe) |
| 96 kHz -> 16 kHz | 0.816 ms | 0.362 ms | -56% (initial probe) |

The 48 kHz same-process result is the figure used for the acceptance decision;
the initial probe figures include different warm-up/CPU conditions and are
shown as a range, not as a single speed-up claim. The convolution itself dominates, so kernel/grid
reuse cannot make this path an order of magnitude faster.

Peak temporary allocation for the 48 kHz 100 ms case: **142,744 -> 103,008
bytes** (-27.8%, `tracemalloc`). The output length remains 1,600 samples.

### 3.4 Correctness and quality

- Exact byte equality against the pre-change resampler for 22.05, 44.1, 48 and
  96 kHz, 0.5 s test signals, including concatenated 100 ms chunks.
- Existing alias-rejection test still passes: 10 kHz energy at 48 kHz is
  suppressed below 20% of naive decimation.
- Existing 1 kHz speech-band test still passes with RMS in its established
  range.
- Empty input and one-sample blocks now return a valid result rather than
  raising in `np.interp`.
- No sample rate, anti-alias cutoff, output length rule or channel selection
  changed.

### 3.5 Group delay and continuity

The FIR's `mode="same"` convolution has the same group delay as before. The
implementation, like the pre-change version, computes each block independently
with zero padding at the edges; it does not carry FIR history across blocks.
This audit did **not** change that behaviour. Carrying state would improve edge
continuity but would also change the established output and is therefore a
future recommendation, not an implemented optimization.

## 4. Ring-buffer memory footprint

At the configured bounds:

- ASR audio payload: at most 96,000 bytes (3.0 s), plus 65 queue slots.
- One in-flight block outside the queue: 3,200 bytes.
- VAD pre-roll: 3,200 bytes.
- VAD frame carry: less than 640 bytes after a full frame is drained.
- Channel pending buffer: at most one packet plus one 3,200-byte output block
  under normal packet sizing; the consumer queue is capped at 16 packets.

These are fixed ceilings, not measured RSS. The only allocation that grows
with session length is diagnostic history, which is explicitly bounded.

## 5. Outstanding validation

- No physical device was opened, so driver-level overflow/underflow and device
  switching were not measured.
- No live Nemotron stream was run, so queue drop behaviour under a real slow
  WebSocket was not observed. It is covered by bounded queue tests and existing
  ASR tests, not by a hardware run.
- Multichannel routing was not exercised against a real interface; the channel
  module remains the owner of that conversion.

## 6. Result

The buffers are bounded, the producer/consumer handoff remains synchronized,
and the ASR queue cannot grow with a stalled consumer. The resampler's
filter/grid reuse produces exact output with a measured 15% reduction on the
conservative 48 kHz case and a 27.8% reduction in peak temporary allocation.
The short-block boundary fix is a correctness improvement, not a quality
trade-off.
