# N1 — Multichannel Audio: Performance Report

**Machine:**

* Intel Core i5-9400H (4 cores / 8 threads), 15.8 GB RAM, Windows 11.
* Python 3.13.7 (project `.venv`).

**Scope:** all figures are synthetic, per the operator's instruction. No
real-hardware runs.

## 1. Three-minute synthetic soak

Script: `scripts/n1_multichannel_soak.py 180 … 5`.

* Source: an 8-channel, 48 kHz synthetic stream at real-time cadence (one
  100 ms block every 100 ms).
* Path: the real module and VSL's `ChannelCapture`, pulled by a pump thread
  the way `NemotronListener` pulls it.
* Meters polled at 10 Hz.
* A live switch every 5 s.

The harness's own CPU (tone synthesis and the per-block checks) is timed
per thread and subtracted. Two short pytest runs overlapped the first
minutes; they do not affect the per-process CPU figure, but may lift the
latency maxima.

| Measure | Value |
|---|---|
| Duration | 180.0 s |
| Pipeline CPU (process total − harness) | 7.09 s = **3.94 % of one core** (includes worker, coalescing, per-packet health checks, meter polling) |
| Real-time callback (copy into the bounded queue) | avg 0.071 ms, p99 0.153 ms, max 0.342 ms (module's own figure: avg 0.064, max 0.329 ms) |
| Worker per 100 ms block (analyze 8 ch + route + resample) | avg 1.50 ms, max 6.70 ms |
| Capture → packet latency | avg 2.1 ms, max 35.5 ms |
| Capture queue depth (sampled every 10 s) | 0 |
| Dropped blocks / dropped frames / overflows / consumer drops | 0 / 0 / 0 / 0 |
| Delivered block gap | avg 102.9 ms; max 303.8 ms (at a switch: discarded partial block plus flushed packets) |
| Live switch call (`select_channel`, off the GUI thread) | avg 27.6 ms, max 59.6 ms over 35 switches |
| Meter snapshot (`channel_metrics()`) | avg 0.124 ms, max 3.9 ms |
| RSS | 114.3 MB at start → 116.5 MB at 10 s (warm-up) → 116.59 MB at 170 s; flat after warm-up (+0.07 MB over 160 s) |
| Threads | 25 → 19 (no growth) |

## 2. Copy detection cost

Copy detection is the one new per-block computation. Analyzer cost per
100 ms block (`ChannelAnalyzer.update`, 400 iterations, random signal):

| Channels @ rate | `update` total | Copy detection, first version (float64) | Copy detection, shipped (centred float32) |
|---|---:|---:|---:|
| 2 @ 48 kHz | 0.38–0.45 ms | 0.20–0.23 ms | 0.12–0.25 ms |
| 4 @ 48 kHz | 0.50–0.52 ms | 0.27 ms | 0.17 ms |
| 8 @ 48 kHz | 0.96 ms | 0.46–0.50 ms | 0.25–0.28 ms |
| 16 @ 48 kHz | 1.8–2.0 ms | 0.74–0.79 ms | 0.52–0.55 ms |

The shipped version computes one centred float32 Gram matrix. It returned
the same verdicts as float64 on copies, scaled copies, a correlated second
capsule, independent noise and a +0.3 DC offset, with a maximum correlation
difference of 2.4e-7.

At 8 channels it costs 0.25 % of one core.

## 3. GUI thread cost

* **Production meter polling** runs only while Settings → Audio shows the
  meters (100 ms timer). With the overlay closed or another page open the
  timer is stopped (verified in
  `test_audio_page_shows_live_meters_only_while_on_screen`). The Repeater's
  model is bound to an empty list when the meters are hidden, so no
  delegates are rebuilt off screen.
* **A live switch** costs the GUI thread one property update when requested
  and one queued handler when done. The module round trip (up to one block)
  runs on `vsl-channel-switch`.
* **Refresh rescan** (`capture.rescan_devices`, PortAudio re-initialisation
  on the GUI thread) takes **34–44 ms**, measured 5 times on this machine
  with 18 devices.

## 4. Memory bounds

Unchanged queue bounds:

* capture queue: 32 blocks;
* consumers: 16 packets;
* listener queue to Nemotron: unchanged.

New state is bounded:

* `_generation_channels` keeps only the newest generations;
* the partial block is under 3,200 bytes;
* meter rows: one dictionary per channel.

## 5. Voice parsers (Parts B and C of the brief)

The translation-command parser runs on every final transcript, so its cost
was measured. 300 runs each after warm-up, on the same machine, while a
pytest run was active:

| Utterance | Median | p95 |
|---|---|---|
| A 26-word sermon sentence with many "and"/"in" | 0.13–0.15 ms | 0.15–0.31 ms |
| Switch to Yoga | 0.010 ms | 0.011 ms |
| Give me Yuba and open John 3:16 | 0.040 ms | 0.061 ms |
| Display John chapter three verse sixteen in Yoruba | 0.13–0.17 ms | 0.15–0.31 ms |

A first draft ran the fuzzy edition matcher on every "and" split. That put
the sermon sentence at 3.1 ms median. Review caught it and restored the
cheap checks first. `test_parse_stays_fast` now guards against a recurrence.

The Psalms/Sam change adds a set lookup to `samuel_psalms`. That function
returns at once for any book other than Sam/Samuel.
