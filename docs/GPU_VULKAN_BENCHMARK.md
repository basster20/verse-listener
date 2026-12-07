# Speech engine on the GPU (Vulkan) vs the CPU

Date: 2026-12-06. Machine: Intel Core i5-9400H (4 cores / 8 threads), Intel UHD
Graphics 630 (integrated, shares system memory), 15.8 GB RAM. No discrete GPU.

**Result: on this laptop the GPU is slower than the CPU.** First words appear
about 170 ms later (median) and up to about 600 ms later under continuous speech
(p95), whole-file compute is about 5x slower, and accuracy is identical. The
GPU's one advantage is CPU load: the speech server drops from about 2.2 cores
to under 0.2 of a core. LVX keeps the CPU build.

## What was tested

| | Runtime | Device | Server batching |
|---|---|---|---|
| CPU (as LVX runs today) | shipped `runtime/nemo-speech/0.3.0` (CPU build) | CPU, 3 threads | on (default) |
| CPU, batching off | same | CPU, 3 threads | off |
| GPU | NVIDIA NeMo-Speech.cpp v0.3.0 Vulkan build | UHD 630 (`--asr.backend.gpu 0`) | off |

The Vulkan build is the official release asset
`nemo-speech-0.3.0-windows-x86_64-vulkan.zip` (22,417,032 bytes, SHA-256
`72b3b8b4…656963ce`, matching the published digest), the same tag and version as
the shipped CPU runtime. It was used from a temporary folder only; nothing in
`runtime/` was replaced.

Everything else is identical to production: the same Nemotron Q8_0 model, right
context 1, 800 ms endpointing, the real `AsrService` + QML path, and a real-time
feeder sending 100 ms blocks. The harness is `vsl.bench.right_context`
(14 phrases, 40 trials, plus a 2-minute continuous run of 32 utterances), with
its output redirected to `bench_out/gpu_vulkan/<run>/`.

## Results

| Metric | CPU (today) | CPU, batching off | GPU (UHD 630) |
|---|---:|---:|---:|
| First words, median | 449 ms | 436 ms | **614 ms** |
| First words, p95 | 738 ms | 717 ms | **962 ms** |
| Finished line, median | 3,038 ms | 3,038 ms | 3,348 ms |
| Whole-file compute (RTF) | 0.187 | 0.178 | **1.011** |
| Word error rate | 1.19% | 1.19% | 1.19% |
| Spoken references heard correctly | 6/6 | 6/6 | 6/6 |
| Speech server CPU (phrases, median) | 163% | 135% | **12%** |
| Speech server memory (peak) | 694 MB | 901 MB | 1,067 MB |
| Dropped audio | 0 | 0 | 0 |
| 2-min run: first words median | 510 ms | 510 ms | **680 ms** |
| 2-min run: first words p95 | 663 ms | 663 ms | **1,261 ms** |
| 2-min run: speech server CPU (mean) | 221% | 217% | **18%** |

CPU percentages are per core (200% = two cores busy). The 2-minute figures are
measured in 100 ms audio blocks, which is why the two CPU runs match exactly.
Transcripts were word-for-word identical in all three runs.

## Findings

1. **The integrated GPU does not speed up recognition.** At one live stream the
   model's work per 160 ms step is small, and the UHD 630 shares memory
   bandwidth with the CPU; the GPU path is slower at every step.
2. **First words are bound by the streaming window, not by compute.** On the
   CPU the model already runs about 5x faster than real time; first words still
   take about 450 ms because the model waits for its next audio chunk. A faster
   device cannot remove that wait.
3. **The GPU build crashes as a server with default settings.** With batching
   on (the server default) it warmed up for about 5.5 minutes and then aborted
   with `GGML_ASSERT(ne1 == ne11)` in `ggml-cpu.c`. With
   `--asr.batching.enabled=false` it was ready in 6 s and ran without errors.
4. **Turning batching off on the CPU changes almost nothing**: first words are
   about 13 ms faster in short phrases and identical in continuous speech, with
   the same accuracy.

## The display already runs on the GPU

LVX already splits the work: the speech server runs on the CPU, and Qt Quick
draws the operator window and the outputs on the GPU through Direct3D 11
(`environmentInfo()` reports `renderer Direct3D11`). The software renderer is
used only when LVX is started with `--software`. NDI copies a frame back from
the GPU only when the picture changes, plus a 1 s keepalive resend.

Measured on the LVX app process alone (operator window plus Direct output, a new
verse from John 3 every 0.5 s for about 33 s, far busier than a real service):

| Renderer | LVX process CPU | GPU 3D engine (this process) |
|---|---:|---:|
| GPU, Direct3D 11 (default) | 23% of one core | 35% mean, 39% peak |
| Software (`--software`) | 91% of one core | 0% |

So drawing on the GPU already saves about 0.7 of a core under that load. The
remaining 23% covers the app's own work (verse lookup, QML logic) and preparing
frames for the GPU; this test did not separate the two. The speech server, at about 2.2 cores, is still the main CPU user.

## NVIDIA GPU option in LVX

Settings → Audio → **Speech acceleration** offers CPU or NVIDIA GPU. The CPU
runtime stays installed on every machine and is always the fallback.

- **When NVIDIA GPU can be picked:** an NVIDIA graphics card is found (through
  the driver's `nvidia-smi`), and the CUDA build of the same runtime release is
  installed in `runtime\nemo-speech\0.3.0-cuda\bin` (the files `nemo-speech.exe`,
  `nemo_speech_asr.dll`, `ggml.dll`, `ggml-base.dll`, `ggml-cuda.dll`). Otherwise the
  option is dimmed and Settings says why.
- **Runtime source:** NVIDIA's release asset
  `nemo-speech-0.3.0-windows-x86_64-cuda.zip` (508,625,181 bytes, SHA-256
  `d0d32ae1bf6ee0534767a47b2aa0e9e2ff6fe39643465c0baae9301d04f6ed42`).
  **Decision (2026-12-06): it is not bundled** (about 485 MB). NVIDIA users
  install it separately; do not place it in this repository's `runtime` folder,
  because `packaging/vsl.spec` copies the whole folder into the build.
- **Installing it on an NVIDIA computer:** download that zip from the NeMo-Speech
  v0.3.0 release, check its SHA-256
  (`Get-FileHash <zip> -Algorithm SHA256`), and copy the five files above into
  `runtime\nemo-speech\0.3.0-cuda\bin` inside the installed LVX folder (Settings
  shows the exact path). Then pick NVIDIA GPU in Settings → Audio and restart LVX.
- **What changes:** the server starts from the CUDA runtime with
  `--asr.backend.gpu 0` and `--asr.batching.enabled=false` (batching on crashed the
  GPU build tested here). Model, endpointing, threads and right context are
  unchanged.
- **When it applies:** the choice is saved with the audio settings and takes
  effect the next time LVX starts its speech server; a running server is never
  restarted mid-service.
- **Automatic fallback:** if the CUDA runtime fails its version check, exits
  during start-up, or is not ready within 60 s, LVX stops it, starts the CPU
  server and shows the reason in Settings. It does not retry the GPU in that
  session.

Verified on this laptop without NVIDIA hardware: unit tests fake the server
process (`tests/test_speech_acceleration.py`). The real start path was run with
the Vulkan build standing in for the CUDA one: it started on GPU 0 with batching
off and was ready in 14 s. A stand-in that exits immediately produced the CPU
fallback, with the CPU server ready 7 s later. **Speed on a real NVIDIA card has
not been measured.**

## When a GPU would be worth revisiting

- A machine with a discrete NVIDIA GPU and the CUDA build of the same runtime
  (not testable on this laptop).
- A machine whose CPU is saturated by other work (for example NDI at a high
  resolution): moving speech to the integrated GPU frees about two cores, at the
  cost of slower first words shown above.

## Reproduce

```powershell
# CPU (shipped runtime), GPU (Vulkan build), each in its own process
python gpu_bench.py cpu <shipped nemo-speech.exe> -1 phrases
python gpu_bench.py cpu <shipped nemo-speech.exe> -1 sustained:120
$env:BENCH_EXTRA_ARGS = "--asr.batching.enabled=false"
python gpu_bench.py vulkan_gpu <vulkan nemo-speech.exe> 0 phrases
python gpu_bench.py vulkan_gpu <vulkan nemo-speech.exe> 0 sustained:120
```

Run from `native-prototype` with `PYTHONPATH=src`; the scripts are in
`bench_out/gpu_vulkan/` (`gpu_bench.py`, and `gpu_compare.py` for the table).
`gpu_bench.py` wraps `vsl.bench.right_context`, replacing only the runtime path
(`VSL_NEMOTRON_BIN`) and the `--asr.backend.gpu` value, and writes to
`bench_out/gpu_vulkan/`. Results: `bench_out/gpu_vulkan/comparison.md` and each
run's `summary.json`.
