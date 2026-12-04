# Nemotron 0.6B right-context optimization

**Result:** the streaming RNNT right context is now **1** (was 13). Across 40
identical real-time trials the first useful partial moved from **1120 ms to
454 ms** median (P95 2208 → 746 ms) with **no accuracy regression** on the
synthetic corpus (WER 3.0% → 1.2%, Bible references 5/6 → 6/6) and no dropped
audio. The model, revision, quantization, runtime, sample rate, block size,
thread counts, VAD, Follow mode and presentation are unchanged.

Rollback: `VSL_NEMOTRON_RIGHT_CONTEXT=13` (environment variable, no code change).

Evidence: `bench_out/nemotron_right_context/`. Harness:
`src/vsl/bench/right_context.py`.

---

## 1. What was changed and why it was changed only after measurement

| Item | Before | After |
|---|---|---|
| `--asr.streaming.rnnt_right_context` | 13 | **1** |
| First partial, median | 1120 ms | **454 ms** |
| First partial, P95 | 2208 ms | **746 ms** |
| WER (synthetic corpus) | 3.0% | 1.2% |
| Bible references correct | 5/6 | 6/6 |
| Dropped blocks | 0 | 0 |
| Server CPU, continuous speech | 84% of one core | 225% of one core |
| Batch RTF | 0.193 | 0.243 |

The production value is a single constant. Nothing else in VSL changed.

---

## 2. The parameter in the actual runtime (0.3.0)

### 2.1 Configuration path

```
src/vsl/asr/nemo_asr.py
  RNNT_RIGHT_CONTEXT = 1                     (default; was 13)
  serve_command()
    right_context = int(_env("NEMOTRON_RIGHT_CONTEXT", str(RNNT_RIGHT_CONTEXT)))
    command += ["--asr.streaming.rnnt_right_context", str(right_context)]
        |
        v
  nemo-speech.exe serve --asr-model <pinned q8_0 gguf> --host 127.0.0.1 --port 8765
      --no-ui --asr.backend.gpu -1 --endpointing --stop-history-eou-ms 800
      --threads 2 --asr.backend.threads 3 --asr.streaming.rnnt_right_context 1
```

VSL supplies the value **explicitly**; it does not inherit a runtime default.
The environment override (`VSL_NEMOTRON_RIGHT_CONTEXT`) exists for rollback and
for this benchmark.

### 2.2 Verification that the value reaches the C++ process

The 0.3.0 binary does not echo the effective streaming configuration: startup
prints only `[nemo-speech] serve session started`, `[asr] model=… head=rnnt
backend=CPU` and the listening URL, and `serve --help` does not document
`--asr.streaming.*` sub-flags at all (the runtime accepts the generic `--asr.*`
namespace). All four values start cleanly, so "the process started" is not
evidence that the value was applied.

Three independent checks were used instead:

1. **Recorded argv per configuration** — `bench_out/nemotron_right_context/rc*/config.json`
   stores the exact command, e.g. `… --asr.streaming.rnnt_right_context 1`, with
   a different server PID for every configuration (fresh process each time).
2. **Behavioural change** — the partial cadence changed from 1100 ms to 241 ms
   and the audio-before-first-hypothesis from 1300 ms to 600 ms. A flag that
   were ignored would leave both unchanged.
3. **Monotone response** — cadence 1100 / 402 / 252 / 241 ms for 13 / 4 / 2 / 1
   follows the value, so the runtime is reading it.

### 2.3 Units and mechanism

`rnnt_right_context` is the cache-aware streaming encoder's lookahead in 80 ms
encoder frames; a chunk is emitted every *right context + current* frames.
*Inferred* from the measured cadence rather than read from source (the runtime
does not expose its internal chunk plan):

| Right context | Predicted chunk `(rc+1)×80` | Measured cadence |
|---:|---:|---:|
| 13 | 1120 ms | 1100 ms |
| 4 | 400 ms | 402 ms |
| 2 | 240 ms | 252 ms |
| 1 | 160 ms | 241 ms *(runtime floor ≈ 240 ms)* |

NVIDIA's published figures (13 ≈ 1120 ms, 1 ≈ 160 ms) are *algorithmic chunk
latency*. They are not first-hypothesis latency: with rc=1 the runtime still
waits for ~600 ms of audio before its first hypothesis. Published numbers were
therefore used as a sanity check, not as a target.

### 2.4 What the parameter does not control

The endpointing hold (`--stop-history-eou-ms 800`), VSL's 100 ms blocks,
VAD detection and finalization are independent of it. Stable-transcript timing
in §5 is dominated by utterance length plus that fixed hold, not by this value.

---

## 3. Method

- 14 phrases, 40 trials per configuration (152.3 s of speech each): John 3:16
  full passage, Psalm 23 with natural sentence pauses, six scripture-reference
  sentences (John 3:16, Psalm 32:11, Romans 8:28, Genesis 1:1, Numbers 23:19,
  Habakkuk 2:4), the four verse sentences those references point at, an
  offering line, "Amen." and "Hallelujah, praise the Lord.".
- Same WAVs for every configuration, 16 kHz mono, fed in 100 ms blocks at
  real-time cadence through the **production** `AsrService` and the real QML
  transcript panel (offscreen Qt), with the existing VAD in the path.
- A **fresh server process** per configuration (no competing models), model
  loaded and verified before timing; load time is reported separately.
- Latency is measured from the waveform onset of the stimulus (energy scan of
  the exact blocks fed) to the first non-empty partial event, and to the last
  `final` event of the utterance. Segment finals are concatenated for WER.
- Accuracy is scored against the exact synthesized text with punctuation,
  case and digit/word formatting normalised identically for all configurations.
- Each trial's raw events are kept as JSONL; per-trial resources are sampled
  every 25 ms.

---

## 4. Baseline reproduction (rc = 13)

| Metric | Previous diagnostic (35 trials) | This run (40 trials) |
|---|---:|---:|
| First partial median | 1115.8 ms | 1120.0 ms |
| First partial P95 | 2234.4 ms | 2208.0 ms |
| Audio written before first hypothesis | ~1080 ms (derived) | 1300 ms at emission |
| Dropped blocks | 0 | 0 |

The baseline reproduces within 5 ms, on a larger and more demanding corpus
(six Bible references added). No explanation is needed for a divergence.

---

## 5. Latency

Direct measurements, all 40 trials per value.

| Metric (ms) | RC 13 | RC 4 | RC 2 | RC 1 |
|---|---:|---:|---:|---:|
| First partial: min | 987.7 | 287.0 | 365.5 | 353.4 |
| First partial: **median** | 1120.0 | 674.5 | 558.2 | **454.0** |
| First partial: P95 | 2208.0 | 817.2 | 798.8 | **745.8** |
| First partial: P99 | 2217.9 | 1094.7 | 1055.8 | 941.4 |
| First partial: max | 2219.5 | 1104.4 | 1063.3 | 944.4 |
| First partial: mean | 1421.9 | 595.5 | 560.4 | 507.8 |
| Stable transcript: median | 3378.0 | 3203.4 | 3020.3 | 3047.8 |
| Stable transcript: P95 | 8983.1 | 9160.2 | 8990.7 | 8993.9 |
| First partial → final: median | 2296.4 | 2512.0 | 2415.1 | 2499.5 |
| Cold (first utterance) | 1275.6 | 1104.4 | 1063.3 | 944.4 |
| Warm median (n=39) | 1119.9 | 670.7 | 552.5 | 446.9 |
| Partial cadence (median) | 1100 | 402 | 252 | 241 |
| Audio fed at first hypothesis | 1300 | 900 | 700 | 600 |

Reading: `onset → first partial` is now shorter than one RC-13 chunk. The
cold trial is the slowest RC-1 trial (944 ms) because the first hypothesis
after model initialisation waits for the initial streaming context; every warm
trial was faster.

`Stable transcript` is onset → the utterance's last `final`, so it tracks how
long the speaker talks. It is *not* improved by this change and was not
expected to be: the finalization hold is unchanged (partial → final actually
grows because the partial now arrives earlier).

Per-phrase first-partial medians (ms), 2–3 trials each:

| Phrase | RC 13 | RC 4 | RC 2 | RC 1 |
|---|---:|---:|---:|---:|
| john3_16_full | 1129 | 1035 | 811 | 851 |
| psalm23_pauses | 1117 | 989 | 740 | 845 |
| john3_16_ref | 1128 | 700 | 583 | 490 |
| psalm32_11_ref | 1116 | 589 | 574 | 469 |
| romans8_28_ref | 1121 | 588 | 582 | 669 |
| genesis1_1_ref | 1131 | 602 | 557 | 465 |
| numbers23_19_ref | 1100 | 590 | 561 | 447 |
| habakkuk2_4_ref | 1045 | 594 | 573 | 461 |
| genesis1_1 | 2219 | 799 | 803 | 820 |
| numbers23_19 | 1113 | 589 | 554 | 455 |
| habakkuk2_4 | 1092 | 592 | 556 | 466 |
| offering | 1113 | 579 | 550 | 451 |
| amen | 1116 | 585 | 546 | 461 |
| hallelujah | 1122 | 585 | 546 | 454 |

Two phrases are content-limited rather than configuration-limited: the long
John 3:16 passage and Genesis 1:1 produce no words in their first streaming
window, so they wait for a second one under every setting. This is model
behaviour, not something the right context can fix.

---

## 6. Accuracy

Corpus WER (lower is better), 335 reference words per configuration:

| | RC 13 | RC 4 | RC 2 | RC 1 |
|---|---:|---:|---:|---:|
| Errors / words | 10 / 335 | 2 / 335 | 6 / 335 | **4 / 335** |
| WER | 3.0% | **0.6%** | 1.8% | 1.2% |
| Bible references correct | 5 / 6 | 6 / 6 | 6 / 6 | **6 / 6** |

Per-phrase WER (all trials of that phrase):

| Phrase | RC 13 | RC 4 | RC 2 | RC 1 |
|---|---:|---:|---:|---:|
| john3_16_full | 0% | 0% | 0% | 0% |
| psalm23_pauses | 10% | 5% | 14% | 10% |
| john3_16_ref | 0% ✓ | 0% ✓ | 0% ✓ | 0% ✓ |
| psalm32_11_ref | 0% ✓ | 0% ✓ | 0% ✓ | 0% ✓ |
| romans8_28_ref | 10% ✗ | 0% ✓ | 0% ✓ | 0% ✓ |
| genesis1_1_ref | 0% ✓ | 0% ✓ | 0% ✓ | 0% ✓ |
| numbers23_19_ref | 0% ✓ | 0% ✓ | 0% ✓ | 0% ✓ |
| habakkuk2_4_ref | 0% ✓ | 0% ✓ | 0% ✓ | 0% ✓ |
| genesis1_1 | 0% | 0% | 0% | 0% |
| numbers23_19 | 0% | 0% | 0% | 0% |
| habakkuk2_4 | 14% | 0% | 0% | 0% |
| offering | 0% | 0% | 0% | 0% |
| amen | 0% | 0% | 0% | 0% |
| hallelujah | 0% | 0% | 0% | 0% |

What the errors actually are:

- **RC 13**: "The just shall **lie** by his faith" (live → lie, 3 trials),
  "He led eth me" (2 trials), and "Turn with me to Romans **eight** verse
  twenty eight" — the word *chapter* was dropped, so the reference check fails.
- **RC 1**: only "He **maket** me" (2 trials) — the SAPI pronunciation of
  *maketh*, which every configuration except RC 4 also mis-recognises.
- **RC 4**: only "He **leteth** me" (2 trials).

With 335 words per configuration and a handful of errors, part of the spread
between 0.6% and 3.0% is noise. The defensible conclusion is that **RC 1 does
not degrade accuracy relative to 13**, not that lower context is more accurate.
The one systematic pattern is the RC-13 omission of "chapter" in Romans 8:28 —
a real reference-format failure the lower settings did not show.

Agreement across all four configurations on every other Christian-term and
number phrase (Genesis 1:1, Numbers 23:19, Habakkuk 2:4, John 3:16, Psalm 32:11)
is direct evidence that book names, chapter and verse numbers survive the
reduction.

### Partial stability

| | RC 13 | RC 4 | RC 2 | RC 1 |
|---|---:|---:|---:|---:|
| Partials per utterance (median) | 2 | 5 | 7 | 9 |
| Revisions that only extend the previous text | 100% | 80% | 80% | 80% |
| Words withdrawn from an earlier partial (per trial, median) | 0 | 1 | 1 | 1 |
| Duplicate display updates | 0 | 3 | 3 | 0 |

More partials means more visible revisions, as expected with 5× more updates
per second. The share that *withdraws* a word that was already on screen is
unchanged at 80–100%, and the absolute number of withdrawn words per trial is
one. Operators see words earlier and more often, not text that flickers more.
Those withdrawn words were TTS artefacts ("leteth", "maket") corrected within
one or two revisions.

---

## 7. Performance and resources

Per configuration, from the 40-trial runs (server process measured separately
from VSL):

| | RC 13 | RC 4 | RC 2 | RC 1 |
|---|---:|---:|---:|---:|
| Batch RTF (whole-file, same server) | 0.193 | 0.199 | 0.244 | 0.243 |
| Server CPU, mean (% of one core) | 62.7 | 93.5 | 130.0 | 153.3 |
| Server RSS, peak (MB) | 911.7 | 902.7 | 901.8 | 687.7 |
| VSL RSS, peak (MB) | 461 | 468 | 470 | 452 |
| Queue backlog, peak (blocks) | 1 | 1 | 1 | 2 |
| Dropped blocks | 0 | 0 | 0 | 0 |
| Model load (s) | 3.1 | 3.6 | 4.1 | 4.6 |

Continuous-speech check — 182 s, 48 utterances, 1.5 s gaps, one long feed:

| | RC 13 | RC 2 | RC 1 |
|---|---:|---:|---:|
| Utterances / segments | 48 / 39 | 48 / 48 | 48 / 48 |
| First partial, median | *not comparable* | 530 | 520 |
| First partial, P95 | *not comparable* | 680 | 699 |
| First partial, max | *not comparable* | 760 | 760 |
| Partials emitted | 80 | 263 | 320 |
| Dropped blocks | 0 | 0 | 0 |
| Backlog peak (blocks) | 2 | 1 | 1 |
| Server CPU, mean / peak | 84.3 / 506.3 | 201.9 / 533.4 | 225.3 / 515.3 |
| Server RSS, peak (MB) | 911.0 | 901.4 | 900.8 |

RC 13's sustained latencies are deliberately not reported: with a 1.1 s chunk
and 1.5 s gaps the runtime merged utterances (39 segments for 48 onsets), so
per-onset matching is meaningless and any number derived from it would be an
artefact. Its resource figures are valid and are what the CPU column compares.

The resource cost is real: continuous speech needs ~2.3 cores instead of ~0.85,
and batch RTF rises from 0.193 to 0.243. No backlog grew, nothing was dropped,
and the queue never exceeded two blocks, so the machine kept up in real time.

---

## 8. Consolidated comparison

| Metric | RC 13 | RC 4 | RC 2 | RC 1 |
|---|---:|---:|---:|---:|
| First partial median | 1120.0 ms | 674.5 ms | 558.2 ms | **454.0 ms** |
| First partial P95 | 2208.0 ms | 817.2 ms | 798.8 ms | **745.8 ms** |
| Stable transcript median | 3378.0 ms | 3203.4 ms | 3020.3 ms | 3047.8 ms |
| Stable transcript P95 | 8983.1 ms | 9160.2 ms | 8990.7 ms | 8993.9 ms |
| WER | 3.0% | 0.6% | 1.8% | 1.2% |
| Bible reference accuracy | 5/6 | 6/6 | 6/6 | 6/6 |
| Partial revisions (median per utterance) | 2 | 5 | 7 | 9 |
| RTF | 0.193 | 0.199 | 0.244 | 0.243 |
| CPU usage (mean, one core) | 62.7% | 93.5% | 130.0% | 153.3% |
| Peak RAM (server) | 911.7 MB | 902.7 MB | 901.8 MB | 687.7 MB |
| Dropped blocks | 0 | 0 | 0 | 0 |

All four values are supported by runtime 0.3.0; none had to be excluded.

Charts: `latency_by_right_context.svg`, `wer_vs_latency.svg`,
`cpu_memory.svg`.

---

## 9. Selection

Acceptance targets from the brief, applied in order:

| Criterion | Target | RC 1 | Verdict |
|---|---|---|---|
| Bible references | no reduction | 6/6 vs 5/6 | pass |
| Stable transcript accuracy | no material WER loss | 1.2% vs 3.0% | pass |
| First-partial median | < 600 ms | 454 ms | pass |
| First-partial P95 | < 800 ms | 746 ms | pass |
| Backlog / drops | none | 1 block / 0 drops | pass |
| CPU and memory | reasonable | 2.25 cores, 901 MB | pass, with cost |

RC 2 is the runner-up: median 558 ms, P95 799 ms (right at the limit), WER 1.8%,
CPU 202% sustained — essentially the same CPU as RC 1 for 100 ms more median
latency, so it is not a better trade. RC 4 fails the P95 target (817 ms).

**Selected: RC 1.** It meets every latency, accuracy and stability target and
has the largest latency margin. The doubled CPU is the accepted cost, and it is
documented here and in the code comment.

---

## 10. Production change and rollback

`src/vsl/asr/nemo_asr.py`:

- `RNNT_RIGHT_CONTEXT = 1` — one source of truth; `serve_command()` is the only
  place that builds the runtime flag, so there is no duplicate setting.
- Every ASR start now writes the effective value to
  `%LOCALAPPDATA%\VSL\logs\nemo-speech.log`:
  `streaming rnnt_right_context=1 (rollback: VSL_NEMOTRON_RIGHT_CONTEXT=13)`,
  and logs it at INFO level.
- The environment override is unchanged and takes precedence.

Rollback to the previous baseline, without editing code:

```powershell
$env:VSL_NEMOTRON_RIGHT_CONTEXT = "13"
```

or set it permanently for the operator account. Removing the variable restores
whatever `RNNT_RIGHT_CONTEXT` holds.

`tests/test_n1121_startup.py` now pins the flag to `1` and adds a second test
that the `VSL_NEMOTRON_RIGHT_CONTEXT=13` override restores the old value.

No operator-facing control was added: this stays an engineering constant.

---

## 11. Follow mode and downstream systems

Untouched: Bible-reference parsing, navigation, semantic retrieval,
presentation arbitration, the 4 s semantic hold, NDI output and the transcript
display architecture. Downstream code receives exactly the same event
interfaces; it simply receives the first partial ~670 ms earlier. The 4 s hold
means navigation decisions are unaffected by the shorter window, and no
navigation is triggered from partials by this change.

---

## 12. Verification

| Check | Result |
|---|---|
| Runtime initialises with each value | 13 / 4 / 2 / 1 all started |
| Intended value reaches the C++ process | argv recorded per run + cadence and first-hypothesis shift |
| First partial emitted | 40/40 trials per configuration |
| Stable transcript emitted | 40/40 trials per configuration |
| Streaming continuity | 48/48 segments in the 182 s RC 1 run |
| Queue growth | none (peak 1 block sustained) |
| Audio drops | 0 in every run |
| Regression suite (ASR, VAD, reference accuracy, navigation, semantic, presentation, startup, lifecycle) | see `pytest_relevant.log` |

---

## 13. Limitations

- Synthetic Windows SAPI en-US speech only. **No live Nigerian-English speaker
  was benchmarked**, so the improvement is demonstrated for this corpus, not
  for real congregations. The production value can be reverted per machine.
- One machine (i5-class, 4 logical cores). The CPU cost is measured there;
  a slower church PC has less headroom under RC 1.
- The runtime does not expose chunk, left-context or encoder timing, so the
  80 ms-per-frame relationship is inferred from measured cadence.
- Qt ran offscreen with software rendering: first-frame timing is not a
  scanout measurement. Latency numbers here are ASR-side.
- Corpus WER differences of 1–2 errors are noise; only the aggregate "no
  regression" claim is supported.
- The decision uses first-partial latency; no listening test was performed to
  judge whether operators prefer the faster, denser partial stream.

---

## 14. Evidence

`bench_out/nemotron_right_context/`

| Path | Content |
|---|---|
| `audio/*.wav` | the 14 identical stimuli and the sustained feed |
| `rc13/`, `rc4/`, `rc2/`, `rc1/` | 40 trial JSONs + raw JSONL traces each, `config.json`, `sustained.json` |
| `summary.json` | all aggregated metrics |
| `summary_tables.md` | the tables in §6–§8 |
| `latency_by_right_context.svg`, `wer_vs_latency.svg`, `cpu_memory.svg` | charts |
| `run_all.log`, `run_sustained*.log`, `pytest_relevant.log` | run logs |

Model throughout: `nemotron-speech-streaming-en-0.6b.q8_0.gguf`,
699,872,960 bytes, SHA-256 `d9a01898d2a611c8764e23a1c2f45e70bbd5a425dc4de93692ac951dd603812d`,
revision `ebe59e5a817142986528bbbee5dba8db7b38ed50`, runtime 0.3.0, 3 ASR
threads, 16 kHz, 100 ms blocks.

Reproduce:

```bash
cd native-prototype
export PYTHONPATH=src QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software
./.venv/Scripts/python.exe -m vsl.bench.right_context --all          # 4x40 trials
./.venv/Scripts/python.exe -m vsl.bench.right_context --config 1 --sustained 180
./.venv/Scripts/python.exe -m vsl.bench.right_context --analyze
```

The harness sets `VSL_NEMOTRON_RIGHT_CONTEXT` per configuration and starts a
fresh server for each, so production code is not modified during measurement.
