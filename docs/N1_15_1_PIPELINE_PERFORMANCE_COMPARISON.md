# N-1.15.1 — Pipeline Performance Comparison

**Measurement host:** Windows 11, Intel 4 physical / 8 logical cores, 15.8 GB
RAM, Python 3.13.7. Workloads are synthetic PCM and the bundled KJV/semantic
resources. No physical microphone, live Nemotron socket, NDI receiver or HDMI
sink was exercised.

## 1. Method

- **Before/after audio and parsing:** legacy bodies copied into an isolated
  probe and alternated with the production implementation in the same process,
  so CPU-frequency/thermal drift affects both sides. Five rounds x 10 calls per
  side; medians reported.
- **Allocation:** `tracemalloc` around one call; peak traced bytes, not RSS.
- **Application path:** offscreen `AppController` and the real
  `AsrService._handle_raw` final-event path; time to
  `presentation.reference == "Romans 8:28"`. No ASR.
- **Semantic:** production `SemanticIndex` with the CPU execution provider;
  `psutil` RSS before/after load.
- **Full suite:** all tests under `tests/`, exit status preserved.

## 2. Before/after latency

### Audio DSP and handoff

| Operation (per 100 ms block) | Before | After | Reduction |
|---|---:|---:|---:|
| Noise suppression, 16 kHz | 0.908 ms | 0.150 ms | **83.5%** |
| Resampler, 48 kHz -> 16 kHz | 0.255 ms | 0.198 ms | **22.4%** |
| Peak scan in `_enqueue` | 0.1249 ms | 0.0051 ms | **95.9%** |
| VAD, unchanged | ~0.10 ms | ~0.10 ms | measurement noise; no change |
| Level meter, unchanged | 0.018 ms | 0.018 ms | no change |
| Gain at unity / non-unity | ~0.0004 / 0.051 ms | same | no change |

The default microphone path is 16 kHz, so it uses noise suppression (optional),
level, VAD and enqueue, not the resampler. The optional suppressor
configuration changed from roughly 1.29 ms to 0.28 ms per block for those
stages; the default-off configuration changed from roughly 0.38 ms to 0.13 ms.
At a 100 ms cadence these are about 1.29% -> 0.28% and 0.38% -> 0.13% of one
core respectively.

### Reference parsing and direct retrieval

| Operation | Before | After | Reduction |
|---|---:|---:|---:|
| `classify_reference("John 3:16")` | 0.2137 ms | 0.1123 ms | **47.4%** |
| `Corpus.verses_in("John", 3)` | 0.0345 ms | 0.0028 ms | **91.9%** |
| `Corpus.chapters("John")` | 0.0235 ms | 0.0027 ms | **88.5%** |
| Direct-reference engine, fully uncached vs warm | 0.777 ms | 0.147 ms | **81.1%** |
| Direct-reference engine, component harness | 0.2465 ms | 0.1041 ms | **57.8%** |

The fully uncached comparison disables both the extraction cache and the lazy
corpus indexes. The component harness comparison warms the module and measures
the normal steady state. Both use the same candidate rows. Repeated final runs
ranged from 0.144–0.214 ms to 0.045–0.112 ms for `classify_reference`, so the
table uses the conservative endpoint; the direction and exact-result checks
were stable across runs.

### Application final transcript -> presentation

| Path | Before | After | Reduction |
|---|---:|---:|---:|
| Final `"Turn with me to Romans chapter eight verse twenty eight"` -> `Romans 8:28` | 2.522 ms median / 4.245 ms P95 | 1.925 ms median / 2.550 ms P95 | **23.7% median** |
| Ordinary final with semantic retrieval (after only) | — | 51.0 ms median / 66.0 ms P95 | unchanged engine |
| First ordinary final, semantic pack load (one-time) | — | 6,341 ms | one-time resource cost |

The presentation reference was `Romans 8:28` in both runs. The ordinary-final
distribution excludes the one-time load after warming it explicitly; its
previous 6.27 s P99 was the first-load outlier, not steady state.

## 3. Allocation and memory

| Item | Before | After | Note |
|---|---:|---:|---|
| Noise suppressor peak temporary, one 100 ms block | 94,481 B | 56,705 B | -40.0% |
| Resampler peak temporary, 48 kHz 100 ms | 142,744 B | 103,008 B | -27.8% |
| `_enqueue` peak scan temporary | 528 B | 3,490 B | +2,962 B; trade for 24.5x lower scan time |
| Classification peak temporary | 10,478 B | 10,223 B | -2.4% |
| Direct-engine peak temporary | 10,900 B | 10,503 B | -3.6% |

Retained buffers remain bounded:

- ASR queue: 65 slots and at most 3.0 s / 96,000 B of PCM16;
- one 3,200-byte in-flight block;
- VAD pre-roll: 3,200 B;
- channel consumer: 16 packets;
- transcript finals: 200 entries;
- reference extraction cache: at most 256 small parsed tuples;
- corpus chapter indexes: at most the corpus’s 1,189 chapter tuples and 66
  chapter lists, holding references to existing records.

The semantic pack is a process-wide one-time resource: **~219.6 MB RSS
increase** on this host (56.5 MB -> 276.0 MB) for the 95.5 MB memory-mapped
matrix, 20 MB tokenizer, model and ONNX Runtime. It is not reloaded per query.

## 4. Semantic retrieval

| Metric | Value |
|---|---:|
| Pack load | 1.98–2.01 s in the component harness |
| First ordinary-final load through the app | 6.34 s (includes app startup work) |
| Search median | 24.4–25.0 ms |
| Embedding median | 18.8–19.9 ms |
| Matrix scan | ~5.3–5.8 ms |
| Search P95 | 25.9–27.3 ms |

No semantic code was changed. The scan is chunked at 4,096 rows and the matrix
is a read-only `np.memmap`; a slice shares memory with the map rather than
copying it.

## 5. Throughput / CPU interpretation

The audio figures are per 100 ms block. At real-time cadence:

- optional-noise-suppression path: ~0.28% of one core for suppressor + level +
  VAD + enqueue;
- default-off path: ~0.13% of one core for level + VAD + enqueue.

These are arithmetic estimates from measured medians. A separate 120 s loop
(6,000 x 20 ms speech blocks, 100-block warm-up) measured with
`time.process_time` reported **0.625% of one core** with the suppressor and
**0.130%** without it, i.e. 0.125 and 0.026 ms of CPU per block. That loop
included suppressor + VAD + level RMS, but excluded the capture read, queue
enqueue, trace formatting, Qt callbacks and the ASR model. The two views use
different scopes and suppressor-bypass state; they are an order-of-magnitude
cross-check, not a complete-pipeline CPU figure. The resampler figure is
separate and applies only to callers that need rate conversion.

The reference and presentation path is event-driven: a final reference reaches
presentation in ~1.9 ms median in the offscreen application harness, excluding
ASR recognition and the audio capture block that precedes it.

## 6. End-to-end result and limitations

The complete audio-capture-to-ASR-to-presentation path was **not** measured
with a live microphone and Nemotron model. Therefore this report does not claim
an end-to-end speech-to-screen latency improvement. What is measured is:

1. the per-block audio DSP/handoff cost;
2. the reference parse and corpus lookup cost;
3. the final-transcript-to-presentation cost through the real application;
4. the semantic retrieval cost.

The audio changes cannot make the complete pipeline slower at the measured
per-block level; the direct-reference application path improved by 23.7% median
and produced the same presentation. The semantic path is unchanged.

## 7. Conclusion

The retained changes reduce the measured repeated cost of the audio
suppressor, resampler bookkeeping, event-loop peak scan, reference parse,
corpus lookup and direct-reference dispatch. They preserve exact audio output
on the test corpus, identical reference decisions, identical direct-reference
candidate rows, and the same presentation result. The remaining unverified
part is live audio/ASR/hardware behaviour, which is reported explicitly rather
than inferred from these component measurements.
