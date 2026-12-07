# N-1.15.1 — Audio Capture and Processing Audit

**Scope:** microphone capture through the block handed to the Nemotron listener.
**Audit date:** 2026-12-05.
**Host:** Windows 11, Intel 4 physical / 8 logical cores, 15.8 GB RAM, Python 3.13.7.
**Method:** synthetic PCM through the production functions, repeated medians after
warm-up; no physical microphone or live Nemotron socket was used.

## 1. Architecture as audited

```
sounddevice RawInputStream (16 kHz, mono, int16, 100 ms)
  -> MicCapture.blocks()                       capture.py
       bytes(data)                              detach from PortAudio buffer
       _apply_gain()                            software trim; unity returns input
       NoiseSuppressor.process()                optional, off by default
       _level()                                 0..1 meter
       diagnostic tap / trace.record()
  -> NemotronListener capture thread
       VAD.process()                            EnergyVAD, 20 ms frames
       listener._enqueue() on the asyncio loop  bounded queue + peak scan
  -> sender coroutine -> WebSocket -> Nemotron
```

The multichannel path is separate:

```
vsl_audio_channels AudioChannelService
  -> selected-channel extraction and 16 kHz conversion in that module
  -> ChannelCapture.blocks()  (100 ms coalescing, gain, optional suppressor)
  -> the same NemotronListener path
```

VSL does **not** run a second resampler on the normal 16 kHz microphone path.
`dsp.resample_pcm16` is used by replay/diagnostic/playback paths and is audited
in `N1_15_1_RING_BUFFER_RESAMPLING_AUDIT.md`. The channel module owns its own
converter; `ChannelCapture` only coalesces exact-rate packets.

## 2. Allocation and copying inventory

| Stage | Allocation / copy | Per 100 ms block | Assessment |
|---|---|---:|---|
| PortAudio read | `bytes(data)` | 3,200 B | Required to detach the borrowed buffer; one copy. |
| Gain, unity | none; `_apply_gain` returns the same object | 0 B | Verified. |
| Gain, non-unity | float32 scale, clip, int16 bytes | ~6.4 KB temporary + 3.2 KB result | Necessary for clipping; 0.051 ms measured. |
| Level meter | int16 -> float32, dot product | ~6.4 KB | 0.018 ms; small and bounded. |
| Noise suppression | float64 source, two IIR outputs, Hann/FFT, ramp, output | ~56.7 KB peak, after change | Dominant DSP allocation; now ~0.150 ms when enabled. |
| VAD | bytearray append + one `bytes` copy per 20 ms frame | 640 B x 5 | 0.10 ms; frame copy is needed for the pre-roll. |
| Enqueue peak scan | NumPy int16 view, no copy | 0 B | 0.005 ms; replaces a Python generator. |
| Diagnostic tap | reuses the same bytes object | 0 B | Passive; never a second capture stream. |

The callback is a **read thread**, not the PortAudio callback. PortAudio fills
its own buffer in the audio callback; VSL's block DSP runs in the capture
thread. A slow DSP stage therefore delays the next `read`, but does not execute
inside the real-time audio callback. There is still no reason to spend
milliseconds per block, and the changes below remove the largest repeated cost.

## 3. Bottlenecks found

### 3.1 Python per-sample biquad loops (implemented)

`_BiquadHighPass.process` evaluated two cascaded RBJ high-pass filters with a
Python loop over every float sample. At 16 kHz and a 100 ms block that is 3,200
loop iterations per filter, 6,400 per block, plus `tolist()` list creation.

- Baseline median: **0.908 ms/block** (same-process legacy implementation).
- Change: `scipy.signal.lfilter` with the same coefficients and persistent
  direct-form II transposed state. The transfer function, cutoff (80 Hz), Q
  (0.7071), and block-to-block state are unchanged.
- Result: **0.150 ms/block**, a **6.1x** reduction.
- Peak temporary allocation for one block: **94,481 -> 56,705 bytes**
  (-40.0%).
- Equivalence: output matched the old Python implementation sample-for-sample
  on 2 s of speech, room noise, and harmonic input (32,000/32,000 samples each,
  maximum absolute difference 0).

### 3.2 Per-block Hann window and temporary arrays (implemented)

The suppressor rebuilt `np.hanning()` every block and made separate float64
copies for scaling, squaring, and output shaping.

- Change: bounded `lru_cache(maxsize=4)` for read-only Hann windows, one
  in-place float conversion, `np.dot` for RMS, and in-place multiply/rint/clip.
- Result included in the 0.908 -> 0.150 ms figure and the 40.0% allocation
  reduction above.
- The gate thresholds, flatness calculation, gain envelope, bypass latch and
  ramp are unchanged. Speech, noise and harmonic outputs remained exact.

### 3.3 Event-loop peak scan (implemented)

`NemotronListener._enqueue` computed `max(abs(sample) for sample in ...)` in
the listener event loop on every block, only to update a voice-activity
timestamp.

- Baseline: **0.1249 ms/block** (100 ms block, same-process median).
- Change: NumPy `int16` view, `max(values.max(), -values.min())`. This is an
  exact peak-magnitude calculation and avoids the `abs` temporary.
- Result: **0.0051 ms/block**, a **24.5x** reduction.
- Allocation trade-off: the NumPy view path costs about **+2,962 bytes** of
  transient allocation per block (528 -> 3,490 bytes in `tracemalloc`). That is
  a deliberate time-for-memory trade: the temporary is small, dies immediately,
  and removes a repeated Python loop from the event loop. The user-visible
  queue remains bounded by the same limits.

## 4. Items examined and deliberately not changed

| Item | Measurement / reason | Decision |
|---|---|---|
| VAD frame extraction | ~0.10 ms/block; 5 x 640-byte copies | Keep. A memoryview/offset rewrite would save a few microseconds but complicate the pre-roll ownership contract. |
| `bytes(data)` detach | one 3.2 KB copy from the PortAudio buffer | Keep. Retaining a borrowed buffer would be unsafe. |
| Unity gain | returns the input object; no copy | Already optimal. |
| Level meter | 0.018 ms; float32 needed for a stable meter scale | Keep. |
| Noise objects | one suppressor per capture source, reset on reopen | Already reused; no per-block construction. |
| Capture lifecycle | blocking `stream.read`, watchdog, reopen with backoff | Keep. It is the reliability contract; no unsafe lock-free replacement was introduced. |
| Diagnostic `trace.record` | bounded ring; formatting only when enabled | Keep. It is not on the audio path when tracing is off. |
| VAD event history | capped at 200 with 100-entry trim | Keep from N-1.15.0. |

## 5. Aggregate per-block cost

For the normal 16 kHz microphone path, using the stable same-process figures:

| Configuration | Before | After |
|---|---:|---:|
| Noise suppression + level + VAD + enqueue | ~1.29 ms/block | ~0.28 ms/block |
| No noise suppression: level + VAD + enqueue | ~0.38 ms/block | ~0.13 ms/block |

At a 100 ms block cadence, the optimized suppressor path uses about **0.28% of
one core** for these stages, versus about **1.29%** before. These percentages
are arithmetic from the measured medians. A separate 120 s speech-block CPU
sample measured 0.625% of one core with the suppressor and 0.130% without it
for suppressor + VAD + level RMS; that sample excludes the capture callback,
queue enqueue, trace formatting and Qt/ASR work. Because the scopes and
suppressor-bypass state differ, use the measured 0.625% as the conservative
CPU bound for headroom, not the smaller arithmetic estimate. The
noise-suppression figure is the configuration with the optional stage enabled;
the default-off path is the second row.

## 6. Hardware validation that remains outstanding

Not performed in this audit:

- physical microphone capture, device unplug/replug, and selected-device changes;
- real multichannel interface capture and channel switching;
- live Nemotron inference, transcript accuracy/WER, and end-to-end audio latency;
- NDI receiver and HDMI presentation sinks.

The synthetic tests validate sample processing and state continuity, not room
acoustics, driver buffering, or model recognition. Those scenarios must be
re-run on the target presentation machine before claiming live audio latency.

## 7. Result

The audio path keeps its sample rate, channel selection, block size, gain
semantics, noise-gate behavior, VAD behavior, queue bounds and reconnect
behavior. The measured repeated costs were reduced by replacing Python sample
loops with an equivalent compiled filter, reusing fixed windows, and replacing
the per-block Python peak scan. No audio frames are dropped, shortened or
bypassed to obtain these figures.
