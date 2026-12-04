# N-1.13.0 — Hardware Compatibility

**Target machine:** Dell Latitude 5401 · Intel Core i5-9400H · Intel UHD Graphics 630 · 16.95 GB RAM · Windows 11 Pro 10.0.26300 · Python 3.13.7
**Evidence:** `native-prototype/bench_out/n1130/`

Status vocabulary: **PASS**, **FAIL**, **PARTIAL**, **NOT RUN**, **NOT MEASURED**, **BLOCKED**.

---

## 1. Machine inventory

| Item | Measured value |
|---|---|
| Computer | Dell Latitude 5401 |
| OS | Windows 11 Pro, build 10.0.26300 |
| CPU | Intel Core i5-9400H, 4 cores / 8 threads, 2496 MHz |
| RAM | 16,951,447,552 bytes (15.79 GiB) |
| GPU | Intel UHD Graphics 630 (integrated) |
| Panel | 1920 × 1080 physical, `\\.\DISPLAY1`, 1536 × 864 logical, **device pixel ratio 1.25**, 60 Hz |
| Python | 3.13.7 (project venv) |
| Qt | PySide6 / Qt 6.12.0, Qt Quick RHI (Direct3D 11 on this machine) |

This is the milestone's primary validation machine, so the performance figures in the performance report are target-hardware figures, not workstation figures.

---

## 2. Display and rendering compatibility

| Check | Result | Evidence |
|---|---|---|
| Display enumeration | **PASS** | `--screens` → one display, correct physical/logical size and DPR |
| Fractional DPI (125 %) | **PASS** | Canvas logical size 1024×576 for a 1280×720 raster; 1536×864 for 1920×1080 |
| Off-screen broadcast host at DPR 1.25 | **PASS** | 49/49 output-reliability checks; grabs match the configured raster |
| Two simultaneous output windows | **PASS** | `reliability/` compares both windows through theme edits, black/clear, resize |
| Window resize at 125 % | **PASS** | 800×600 → 1000×750 device px; 1280×720 → 1600×900; 1920×1080 clamped to the screen |
| Direct-window minimum-size clamping | **PASS** | Offscreen screen-clamp expectations that older milestones reported as failures now pass on real windows |
| Full-screen HDMI window (internal) | **PASS** | HDMI mode opens one full-screen window and closes the previous mode |
| External HDMI display scanout | **NOT RUN** | No second display attached (`--screens` shows one) |
| GPU/driver presentation latency | **NOT MEASURED** | No instrumentation for physical scanout |

`QQuickRenderControl` is deliberately not used (it crashed on Qt 6.12's D3D11 RHI on this machine, documented since N-1.6). The broadcast canvas is hosted by a separately exposed window, which is the configuration validated here.

---

## 3. Audio hardware

| Check | Result | Evidence |
|---|---|---|
| Input device enumeration | **PASS** | Real device present; `microphoneOptions` non-empty |
| Multi-channel device | **PASS** | Channel 2 selectable on a device with ≥ 2 input channels; persisted across restart |
| Device identity stability | **PASS** | Index + name + host API + fingerprint persisted (`audio-preferences.json` schema 3) |
| Python-only capture | **PASS** | `vsl_audio_channels` + `ChannelCapture`; no C++/pybind11/ctypes/Rust in the audio path |
| Shared input between two instances | **PASS with recovery** | Closing instance A makes B's capture re-open; B returns to `listening` in 0.4 s |
| Physical unplug / re-plug | **NOT RUN** | Would require disconnecting the operator's microphone during the audit |
| Live human speech through the selected channel | **NOT RUN** | No speaker available; replay of real human recordings used instead (§4) |

The ASR server itself ran continuously during the 30-minute stability run (`asr_phase: listening`, `asr_listening: true` in every sample) with no restart.

---

## 4. ASR hardware behaviour (real model on this CPU)

Production configuration observed in `%LOCALAPPDATA%\VSL\logs\nemo-speech.log`:

```
[asr] model=.nemotron-speech-streaming-en-0.6b.q8_0.gguf head=rnnt backend=CPU
[asr] mode=streaming head=rnnt left=70 center=1 right=1 attention=72 encoder-frames step=160ms
streaming rnnt_right_context=1 (rollback: VSL_NEMOTRON_RIGHT_CONTEXT=13)
```

Nothing in the model, quantization, head, right context, threading, VAD, resampling or block size was changed.

| Measurement (replayed human recordings) | Value |
|---|---|
| First partial after speech onset | 469–949 ms |
| Speech end → final | 770–864 ms |
| Partial interval median | 206 ms |
| Finalized segments per 3–4.6 s clip | 2 |
| `nemo-speech.exe` RSS | 899.7 → 900.3 MB (flat across a clip) |
| ASR server CPU during inference | mean 246 %, peak 631 % (multi-threaded, relative to one core) |
| Listening idle (stability run) | process 18–20 % CPU, system 47–51 % |

On a 4-core/8-thread i5-9400H the recognizer is the dominant CPU consumer while speech is being decoded; idle listening with no speech leaves the process at roughly 18–20 %.

---

## 5. NDI hardware/runtime compatibility

| Check | Result | Evidence |
|---|---|---|
| `ndi-python` 6.3.2.6 + bundled NDI runtime initialise | **PASS** | `probe_availability()` true; sender created |
| Discoverable by an NDI finder | **PASS** | `DESKTOP-5E6KMPH (VSL)` |
| Local receiver connects and receives | **PASS** | 47/48 checks |
| BGRA / stride / 30000/1001 | **PASS** | FourCC 1095911234, stride = width×4, 30000/1001 |
| 1280×720 and 1920×1080 rasters | **PASS** | Pixel equality ≤ 1.05 mean channel difference |
| Resolution increase mid-stream | **PASS** | 1280×720 → 1920×1080 received live |
| Resolution decrease mid-stream | **FAIL (receiver side)** | 1920×1080 → 1280×720 produced 0 received frames while VSL kept submitting correct frames; sender restart did not recover the connected receiver |
| External receiver (OBS / Studio Monitor) | **NOT RUN** | No third-party receiver installed |

The decrease case is a **documented interoperability limitation**, not a proven VSL defect: VSL's submission is verified correct (geometry, stride, format, pixel content) and the loss occurs after the runtime send call. Attribution needs a real third-party receiver.

---

## 6. Storage and CPU envelope on this hardware

| Resource | Observed |
|---|---|
| Install size (`dist/VSL`) | 1.4 GB (model 668 MB, `_internal` 1.43 GB uncompressed incl. Qt) |
| Process RSS, NDI-only, no windows | 334–341 MB |
| Process RSS, two output windows, after 100 verse changes | 539–540 MB |
| Private bytes | 743 MB (NDI-only) / 994 MB (two windows) |
| Python heap | 105 MB, flat |
| Threads | 49–53 with NDI + ASR listening |
| Handles | 767–774 |

---

## 7. Compatibility verdict

| Area | Status |
|---|---|
| Target Dell Latitude 5401 (CPU/RAM/OS) | **PASS** — developed and measured on the exact target hardware |
| Integrated Intel UHD 630 rendering at 125 % | **PASS** |
| Real microphone, multichannel | **PASS** |
| Real NDI runtime and sender | **PASS** |
| NDI resolution decrease to an established receiver | **PARTIAL / FAIL (documented)** |
| External HDMI display | **NOT RUN** |
| Second physical Windows machine | **NOT RUN** |

Portability to a *different* Windows computer is **not** claimed: only this machine was available. The packaging report documents the prerequisites a second machine would need.
