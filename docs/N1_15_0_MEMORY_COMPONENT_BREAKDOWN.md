# N-1.15.0 — Memory Component Breakdown

**Machine:** Dell Latitude 5401 · 16.95 GB RAM · Windows 11 Pro 10.0.26300
**Runtime:** Python 3.13.7 · Qt/PySide6 6.12.0 · Nemotron Speech Streaming English 0.6B Q8_0
**Measurement:** `psutil` RSS, private commit (`PagefileUsage`), USS, peak working set. PSS is not
available on Windows and is not reported.

Figures are measured deltas on this machine. They are not additive across independent runs unless the
same baseline is named.

---

## 1. Process split

Production-backend run after the translation-cache fix, two editions loaded, semantic ready, NDI
stopped, ASR model ready and listening to replayed audio:

| Process | RSS | Private (commit) | USS | Peak WS |
|---|---:|---:|---:|---:|
| `python.exe` (VSL) | 784.8 MB | 1,100.7 MB | 592.5 MB | 948.9 MB (process peak) |
| `nemo-speech.exe` | 907.1 MB | 3,123.1 MB | 338.6 MB | 944.2 MB |
| `conhost.exe` (ASR console host) | 7.9 MB | 1.2 MB | 0.8 MB | 7.9 MB |
| **Simple RSS sum** | **1,691.8 MB** | — | **931.9 MB** | — |
| **USS sum** | — | — | **931.9 MB** | — |

**Interpretation:** the 1.69 GB RSS sum double-counts shared Qt/Python/system DLL pages and the
model's file mapping. The USS sum (932 MB) is the better estimate of physical pages that would be
freed if both VSL-owned processes exited. The server's 3.12 GB private value is Windows commit, not
3.12 GB of RAM; its working set is 907 MB and its unique physical footprint is 339 MB.

The same ASR runtime alone (without semantic/NDI) measured 954.2 MB combined RSS / ~368 MB combined
USS at model-ready. The semantic/UI layers therefore add roughly 563 MB of unique physical pages in
this two-edition combined run (931 MB combined USS minus 368 MB ASR-only USS).

---

## 2. Component contributions (measured deltas)

### 2.1 Startup and UI

| Component | Increment | Evidence |
|---|---:|---|
| Python interpreter + psutil/numpy imports | 20.5 MB RSS | process start |
| Qt/PySide6 platform, fonts, windows stack | +142.7 MB RSS (20.5 → 163.2) | `qt_ready` |
| `AppController` services + hidden broadcast `QQuickView` | +16.4 MB RSS | controller init |
| Operator `Main.qml` scene (1720×1000) | +92.4 MB RSS | `operator_qml_ready` |
| Two output windows | +6.4 MB RSS | `output_windows_open` |

Qt's private commit at `qt_ready` (573.6 MB) is much larger than its RSS (163.2 MB). This is normal
Windows reservation/commit behaviour and should not be read as 574 MB of resident memory.

### 2.2 Semantic retrieval

| Component | Increment | Notes |
|---|---:|---|
| Map parse + tokenizer + ONNX session + memmap validation | 248.6 MB RSS from bare interpreter | 207.0 MB USS |
| First full 31,078-row scan | +95.6 MB RSS | Matrix pages become resident; file-backed |
| Query 10 → 200 | +1.0 MB RSS | Arena steady state; no per-query retention |
| `unload()` | 0 MB returned to OS | References dropped; process-lifetime allocator retains pages |

The memmap is 31,078 × 768 × 4 B = **95.4 MB** of file-backed data. `rank_vectors` does **not** copy
it: `np.asarray(memmap_slice, dtype=np.float32)` shares memory with the mapping (verified with
`np.shares_memory`).

### 2.3 Translation and retrieval indexes

One ordinary text query against an edition that has no cached corpus/index:

| Resource | RSS cost | Detail |
|---|---:|---|
| Parsed corpus (`records` + `by_id`) | ~17–20 MB | 31,102 `VerseRecord`s plus dict |
| BM25 (`LexicalIndex`) | ~70–75 MB | Phrase list, lengths, posting arrays/terms |
| Shingle (`ShingleIndex`) | **83.1 MB** | 7,264,288 windows; uint64 hash + int32 owner per table |
| **Total per edition** | **~105–120 MB** | Measured steps: NKJV +123, NIV +106, NLT +114, ESV +109 |

These are fully built only on a text query. Merely switching the displayed translation builds only the
corpus (~17–20 MB).

### 2.4 NDI

| State | Increment over stopped | Observation |
|---|---:|---|
| Sender running, 1080p canvas | +16.8 MB RSS / +15.6 MB USS | One grab buffer plus sender state |
| Sender stopped | +1.9 MB RSS over pre-start | Most resources released |
| Five start/stop cycles | 671.6 → 656.7 MB each cycle | No cumulative growth |

The 1920×1080 ARGB frame itself is ~8.3 MB; NDI SDK/runtime allocations account for the rest.

### 2.5 Presentation and output

| Backend / case | 100 changes | Behaviour |
|---|---:|---|
| Windows/RHI, hidden broadcast canvas | +52.7 MB once, then flat at 251.9 MB | KJV load + Qt text/layout caches |
| Windows/RHI, no broadcast canvas | +20.3 MB once, then flat at 209.1 MB | KJV corpus load |
| Offscreen/software, broadcast canvas | **+124.2 MB, no plateau** | Harness renderer retention (~1.24 MB/change) |

Only the Windows/RHI numbers describe production. The offscreen/software path is a measurement
artefact; it is documented so future benchmarks do not compare against it.

### 2.6 ASR runtime

| State | RSS | USS | Detail |
|---|---:|---:|---|
| `nemo-speech.exe` model-ready | 899.5–944.2 MB | 337.8–355.0 MB | Q8_0 model + runtime |
| 180 s continuous replay | +0.4 MB server | +0.4 MB | Flat |
| VSL client during replay | 48.2 MB | ~30 MB | Flat |
| 3 × Listen/Stop | same PID, same RSS | — | Runtime intentionally reused |

---

## 3. Largest contributors

Ranked by **unique physical footprint** (USS) and by **RSS** where noted:

1. **`nemo-speech.exe` model/runtime** — ~338–355 MB USS, ~900 MB RSS. Mandatory production model.
2. **Semantic pack** — ~250 MB at ready, ~344 MB after first scan (RSS); 95 MB is a read-only memmap.
3. **KJV corpus + BM25 + shingle + semantic after first query** — ~612 MB RSS from a 168 MB controller
   baseline. This is the normal single-language working set.
4. **Each additional translation used** — ~105–120 MB before the fix, ~20 MB corpus-only after
   eviction. Bound to the three most recent editions after the fix.
5. **Qt/PySide6 + operator QML** — ~255 MB RSS combined at startup; largely shared and unavoidable
   for this architecture.
6. **NDI live buffers** — ~17 MB, released on stop.
7. **Output windows** — ~6 MB.
8. **Overlays/feature switching** — ~2–3 MB, stable over 30 cycles.

---

## 4. Peak and sustained

| Scenario | RSS | Private | USS | Note |
|---|---:|---:|---:|---|
| ASR ready, no semantic/NDI | 954 MB combined | ~3.38 GB combined | ~368 MB | Server dominates |
| Semantic + KJV indexes, no ASR/NDI | 612 MB | 946 MB | 446 MB | One-language working set |
| Semantic + KJV + NKJV + NDI + ASR ready | 1.69 GB combined | ~4.23 GB commit | ~932 MB | Production-like peak in this study |
| Eight editions cycled, semantic, no ASR (after fix) | 877 MB VSL | 1.20 GB | 710 MB | Bounded at three cached editions |
| Eight editions cycled, semantic, no ASR (before fix) | 1.42 GB VSL | 1.75 GB | 1.25 GB | Unbounded retention |
| Offscreen software, 100 presentations | 645 MB VSL | 1.07 GB | 583 MB | Harness artefact, not production |

The previous report's 867.8 MB long-run figure was VSL-process RSS **without** `nemo-speech.exe`.
This study shows why that figure must never be presented as the application's total memory: the
transcription runtime alone is ~900 MB RSS.

---

## 5. Limitations

* PSS is unavailable on Windows.
* GPU/driver allocations are not visible as a separate counter; they appear only inside process RSS.
* `private` is commit charge, not "private working set".
* No physical microphone, external NDI receiver or HDMI display was available; live audio, receiver
  buffering and scanout memory are not measured.
* The packaged `VSL.exe` build was not profiled; source launches use the same PySide6/Qt/Python stack.
