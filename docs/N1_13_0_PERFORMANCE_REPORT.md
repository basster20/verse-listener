# N-1.13.0 — Performance Report

**Machine:** Dell Latitude 5401 · Intel Core i5-9400H (4C/8T) · 16.95 GB RAM · Intel UHD 630 · Windows 11 Pro 10.0.26300 · Python 3.13.7 · Qt 6.12.0
**Display:** 1920×1080 physical, 1536×864 logical, DPR 1.25, 60 Hz
**Evidence:** `native-prototype/bench_out/n1130/`

All figures are from this target machine. No result from a faster development machine is substituted.

---

## 1. Startup

Measured from real application launches by the lifecycle harness (child-process stage timestamps).

| Stage | Run 1 | Run 2 | Run 3 |
|---|---:|---:|---:|
| Process launch → operator window shown | **0.66 s** | 0.70 s | 0.69 s |
| → Nemotron model ready | **6.98 s** | 6.01 s | 5.99 s |
| → microphone listening | **7.18 s** | 6.21 s | 6.20 s |

* UI readiness is independent of model loading: the window appears at ~0.7 s while `nemo-speech.exe` loads the Q8_0 model on a worker.
* Cold vs warm: these are warm restarts of the same session; a cold start after boot was **NOT MEASURED** separately (the model file is in the OS file cache).
* Packaged build (`dist/VSL/VSL.exe`) startup was not instrumented stage-by-stage; its benchmark run completed normally (§7).

---

## 2. Presentation and navigation latency (synthetic transcript path)

`--bench-latency 30`, one and two output windows, 540 samples, no timeouts.

| Case | Outputs | n | median | p95 | max |
|---|---|---:|---:|---:|---:|
| initial present, short verse | one | 30 | 10.2 ms | 16.4 ms | 18.1 ms |
| consecutive present, short verse | one | 30 | 17.3 ms | 20.3 ms | 25.7 ms |
| long passage | one | 30 | 24.2 ms | 47.4 ms | 59.6 ms |
| background colour | one | 30 | 12.0 ms | 17.3 ms | 17.3 ms |
| font family | one | 30 | 26.0 ms | 36.8 ms | 62.9 ms |
| font size | one | 30 | 33.7 ms | 47.4 ms | 76.3 ms |
| initial present, short verse | two | 60 | 11.0 ms | 17.2 ms | 20.5 ms |
| consecutive present, short verse | two | 60 | 17.8 ms | 20.9 ms | 21.1 ms |
| long passage | two | 60 | 38.3 ms | 48.4 ms | 54.7 ms |
| background colour | two | 60 | 11.9 ms | 14.6 ms | 16.9 ms |
| font family | two | 60 | 30.2 ms | 41.1 ms | 84.5 ms |
| font size | two | 60 | 28.7 ms | 35.0 ms | 43.6 ms |

**Overall: n = 540, median 18.6 ms, p95 43.8 ms, p99 ≈ 60 ms, max 84.5 ms, timeouts 0.**

This is the **presentation path only** (apply a verse/theme change and let the window render one frame). It is not microphone-to-display latency.

---

## 3. NDI submission latency

From the real NDI audit (`ndi/ndi_verify.json`), measured presentation signal → `send_send_video_v2` return:

* **median 35 ms, max 46 ms** (software timing; excludes network and receiver display).
* Sender grab: ~13–18 ms; submission: 4–12 ms at 1280×720; 1080p frame conversion ~1.5 ms, submit ~4.2 ms for an 8,294,400-byte frame.
* Sender frame rate under continuous changes: 4.7–7.9 fps (frames are sent on change plus a 1 s keepalive, not at 29.97 fps; `frameRateText` describes the advertised wire rate, not the repaint cadence).

---

## 4. Recognition latency (real model, replayed human speech)

`vsl.bench.asr_pipeline --mode replay --no-ui`, production Nemotron Q8_0 / RNNT / right-context 1.

| Clip (real recording) | Duration | Segments | Words | First partial | Speech end → final | Partials |
|---|---:|---:|---:|---:|---:|---:|
| `john_reference.wav` | 3.05 s ×2 | 2 | 10 | 649 ms | **802 ms** | 13 |
| `romans_range.wav` | 4.32 s ×2 | 2 | 10 | 469 ms | **770 ms** | 25 |
| `_stim_john3_16.wav` | 4.58 s ×2 | 2 | 10 | 949 ms | **864 ms** | 27 |

* Partial interval median **206 ms** (p95 397 ms, p99 1307 ms).
* `finalize_timed_out: false`, `reconnects: 0`, `unfinalized_segments: 0`.
* Client self-CPU mean 12.9 % (peak 99.4 %); server CPU mean 246 %, peak 631 %; server RSS 899.7 → 900.3 MB (flat).
* **This is replay of real human recordings, not live microphone input.** The full microphone → ASR → reference → presentation chain was not measured in one trace this session; see §8.

---

## 5. Memory

`--bench-memory` (no output windows at start, then windows opened by the bench):

| Step | RSS | Private | Python heap |
|---|---:|---:|---:|
| startup | 437.7 MB | 847.3 MB | 105.1 MB |
| theme library loaded | 453.1 MB | 862.6 MB | 105.1 MB |
| two output windows | 476.5 MB | 915.9 MB | 105.1 MB |
| reopened output | 488.5 MB | 942.5 MB | 105.1 MB |
| image background | 519.0 MB | 973.4 MB | 105.1 MB |
| after 100 verse changes | 538.9 MB | 992.8 MB | 105.1 MB |
| after image toggles | 538.9 MB | 992.9 MB | 105.1 MB |
| after 40 theme changes | 538.9 MB | 992.9 MB | 105.1 MB |
| idle | 540.4 MB | 994.2 MB | 105.1 MB |
| idle + 6 s | 540.3 MB | 994.1 MB | 105.1 MB |

Python heap is **flat at 105.1 MB**. One-time costs: Qt scene graph and window surfaces (+~40 MB), first image background (+30 MB), 100 verse changes (+20 MB). No repeated-allocation growth in this workload.

---

## 6. Long-running stability — 30 minutes

`bench_out/n1130/stability.py`, one real application process with:
real NDI sender active, real microphone + Nemotron listening, presentations every ~0.4 s, translation switch every 5 presentations, theme font-size edit every 7, slide add+present every 9, alert start/stop every 11, BLACK/CLEAR/RESTORE every 13, NDI stop/start every 90 s.

| Metric | Result |
|---|---|
| Duration | **1798 s (29.97 min)**, exit 0 |
| Samples | 336 (every 5 s) |
| Presentations applied | **4,352 revisions** |
| NDI stop/start cycles | **19**, zero sender errors |
| ASR restarts | **0**; `asr_phase = listening` in **336/336** samples |
| RSS first → peak → last | 244.5 → **867.8** → 867.2 MB |
| RSS over the last 600 s | 862.7 – 867.8 MB (**flat ±5 MB**) |
| Process CPU mean / p95 / max | **21.8 % / 26.1 % / 102.2 %** (of one core) |
| System CPU mean / max | 55.0 % / 81.5 % (shared with the audit shell/terminal; not VSL alone) |
| Threads min / max | 47 / 53 |
| Handles min / max | 721 / 774 (last 765) |
| Present probe median / p95 / p99 / max | 29.7 / 51.6 / 65.6 / **219.8 ms** |
| Unresponsive samples | 0 |

### 6.1 Resource growth: what it is and what it is not

RSS rose from 244 MB to ~865 MB in discrete steps (+48 MB at startup, +148/+95 MB around 226/236 s, +100 MB at 309 s, +95/+91 MB at 699/714 s), then **held at 862.7–867.8 MB for the last 18 minutes** while presentations, slides, alerts, theme edits and 19 NDI restarts continued.

Isolation runs (`bench_out/n1130/leak_*.log`, 238–299 cycles each, 75–90 s, separate processes):

| Isolated activity | RSS growth | Python heap |
|---|---:|---:|
| presentations only | **+6.5 MB** | 3.7 MB |
| + translation switches every 5 | **+5.7 MB** | 3.7 MB |
| + slide add/present every 9 | **+6.8 MB** | 3.7 MB |
| + alert start/stop every 11 | **+6.3 MB** | 3.7 MB |
| + NDI stop/start every 12 | **+7.0 MB** | 3.8 MB |

**Conclusion:** no per-action Python leak was found in any of these paths; the Python heap stayed at ~3.7 MB while RSS moved by ~6–7 MB (Qt/native allocations). The 30-minute steps were **not** reproducible in the isolated activity phases. They coincided with 68–102 % CPU samples, consistent with the live ASR path reacting to room audio (the isolation probes ran without the microphone stream), but that attribution was **not** proven — no per-inference allocation trace was taken. Classified as **bounded but unexplained growth**, not as leak-free operation.

### 6.2 Responsiveness

Presentation changes stayed under 52 ms at p95 for 30 minutes; the single 219.8 ms maximum is a scheduling outlier under NDI restart + theme edit. No sample exceeded the 100 ms acknowledgement budget for operator feedback by more than that outlier.

---

## 7. Retrieval performance

`--bench-retrieval 5` (lexical path; semantic pack absent):

| Path | Cost |
|---|---|
| Corpus load (31,102 verses) | 594 ms, 18.6 MB heap peak |
| Reference parse | 0.20 ms (cold 5.5 ms) |
| Reference miss | 0.074 ms |
| Shingle index build | **2,870 ms**, 7,264,288 windows, 83.1 MB |
| Shingle query | 12.5 ms |
| Text index build | 1,096 ms, 12,449 terms |
| Text query | 2.7 ms |
| Semantic | `resources-missing` |
| End-to-end reference query | 0.46–0.73 ms |
| End-to-end shingle query | 3.1–3.5 ms |
| No-match query (`zzz qqq`) | 0.62 ms |

The shingle index build is a one-time 2.9 s / 83 MB cost; it is the largest single allocation in the retrieval subsystem and dominates first-query time when the shingle path is used.

---

## 8. Latency: what was measured and what was not

| Segment | Status | Value |
|---|---|---|
| Audio onset → first partial (real model, replay) | **MEASURED** | 469–949 ms |
| Speech end → final (real model, replay) | **MEASURED** | 770–864 ms |
| Final → reference resolution | **MEASURED** (synthetic) | 0.46–3.5 ms |
| Reference → navigation acceptance | **MEASURED** (synthetic) | included in presentation path |
| Navigation → presentation render | **MEASURED** (synthetic) | median 18.6 ms, p95 43.8 ms |
| Presentation → NDI submission | **MEASURED** | median 35 ms, max 46 ms |
| External receiver visibility | **NOT MEASURED** | requires OBS/Studio Monitor |
| Microphone → display, one trace | **NOT MEASURED** | needs a live speaker; synthetic and replay numbers must not be added together and presented as this figure |
| HDMI scanout latency | **NOT MEASURED** | no external display |

---

## 9. Optimisation decisions

No optimisation was implemented. The milestone's rule is that every optimisation must start from a measured bottleneck; the measurements above show:

* presentation path p95 43.8 ms — inside the existing 100 ms operator-feedback intent;
* recognition finalisation 770–864 ms after speech end — dominated by the approved streaming model and its endpointing, which must not be changed speculatively;
* no per-action memory leak;
* retrieval cold build is expensive but one-time and amortised (2.9 s).

The only measured candidate for future work is the **translation switch cost** (each switch constructs a new `RetrievalEngine`; the shingle index is 2.9 s / 83 MB when the shingle path is first used). That needs a benchmark of repeated switches before any caching change, so it is recorded, not implemented.

No ASR model, quantization, head, right context, thread count, VAD threshold, resampling, audio block size or inference context was modified.

---

## 10. Measurement conditions and caveats

* All timings are wall-clock on the target laptop with other operator processes running (audit shell, terminal, Qt). System CPU therefore overstates VSL's share; process CPU is the meaningful figure.
* Process CPU percentages are relative to one core and can exceed 100 % on multi-threaded work.
* Replay latency uses previously captured human recordings; it exercises the production model and pipeline but not the live microphone driver path.
* Semantic retrieval was not available (`semantic/` empty), so all retrieval figures describe the lexical paths.
* Memory figures use `psutil` working set and private bytes; GPU/driver allocations and Qt's internal atlases are only visible through RSS, not attributed.
