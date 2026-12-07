# N-1.15.0 — Regression Report

**Worktree:** `native-prototype/` · **Version unchanged** · **No release built or pushed**
**Test runtime:** Python 3.13.7 · PySide6 6.12.0 · offscreen Qt for the suite

---

## 1. Test execution

### 1.1 Targeted suites (changed behaviour)

Command:

```bash
.venv/Scripts/python.exe -m pytest -q \
  tests/test_retrieval_mapping.py \
  tests/test_n110_asr.py \
  tests/test_n1110h_semantic_navigation.py \
  tests/test_n1111_multilingual_navigation.py \
  tests/test_voice_translation_commands.py
```

Result: **exit 0**, all selected tests passed.

Coverage relevant to this change:

* corpus load identity and `unload()` reset;
* new LRU bound, KJV pinning, promotion on cache hit;
* real-corpus working-set bound after loading more editions than the limit;
* ASR adapter final ordering, late events and the new 200-entry bound;
* semantic/manual navigation and multilingual translation switching;
* voice translation commands.

### 1.2 Full suite

Command:

```bash
.venv/Scripts/python.exe -m pytest -q
```

Result: **exit 0 — 1,878 collected / 1,868 passed / 10 skipped / 0 failed.**

The pre-change baseline for this worktree was 1,875 collected / 1,865 passed / 10 skipped / 0 failed.
The post-change suite added three tests (two cache tests and one adapter bound test), which accounts
for the difference. No test was deselected, skipped manually or weakened.

---

## 2. Functional validation performed

| Area | Validation | Result |
|---|---|---|
| Eight translations | Loaded KJV, NKJV, NIV, NLT, ESV, NASB, Yoruba, Igbo and ran an ordinary text query against each | All returned results; caches ended at `['igbo', 'kjv', 'yoruba']` |
| Translation switching | `controller.setBibleTranslation()` for all eight, then back to KJV | No exception; corpus/index working set bounded |
| Cache eviction/rebuild | Fourth edition after eviction rebuilt its index and returned 10 candidates | Rebuild works; measured 4.2–4.5 s cold vs 31–35 ms warm |
| Semantic retrieval | 200 varied ordinary queries | Flat after the first-scan plateau; results returned |
| ASR adapter | 250 synthetic finals | Exactly 200 retained; oldest visible is utterance 51 |
| ASR runtime | Real recording, 180 s replay, 3 Listen/Stop cycles | Same server PID reused; client/server RSS flat |
| NDI | Five start/stop cycles, 1080p canvas | No errors; memory returned to baseline each cycle |
| Overlays/features | 10 open/close cycles per overlay; 10 feature switches | Stable within ~2.6 MB / ~1.2 MB |
| Presentations | 100 changes on Windows/RHI and offscreen software | Production flat after initial caches; software artefact isolated |
| Shutdown | ASR parent process exit | No orphan `nemo-speech.exe` remained |

No ASR, semantic ranking, translation content, NDI resolution or presentation output was modified.

---

## 3. Memory comparison

| Metric | Before | After | Change |
|---|---:|---:|---:|
| Startup (controller, no indexes) | 167.8 MB RSS | 168.0 MB RSS | +0.2 MB (run noise) |
| Semantic ready | 248.6 MB RSS | 248.1 MB RSS | no material change |
| 200 semantic queries | 345.2 MB RSS | 345.2 MB RSS | unchanged |
| ASR model ready (combined) | 954.2 MB RSS | 954.2 MB RSS | unchanged |
| 8 translations + semantic | **1,420.0 MB RSS** | **876.7 MB RSS** | **−543.3 MB (−38.3%)** |
| 8 translations private | **1,748.2 MB** | **1,203.6 MB** | **−544.6 MB (−31.2%)** |
| 8 translations USS | **1,255.1 MB** | **709.8 MB** | **−545.3 MB (−43.4%)** |
| 100 presentations (Windows/RHI) | 251.9 MB plateau | 251.9 MB plateau | unchanged |
| NDI live | +16.8 MB | +16.8 MB | unchanged |

Only the translation working-set result is a targeted improvement. ASR, semantic and NDI numbers were
not changed by this work.

---

## 4. Performance comparison

| Path | Before | After | Note |
|---|---:|---:|---|
| KJV first text query (also semantic load) | 6,258.7 ms | 6,258.7 ms | unchanged |
| KJV warm text query | 34.6 ms | 30.9–34.6 ms | within noise |
| First query on a new edition | 4,210–4,323 ms | 4,210–4,323 ms | unchanged for first use |
| First query after returning to an evicted edition | previously instant (retained) | **4,465 ms** | measured trade-off of the memory bound |
| Presentation latency | prior report median 18.6 ms, p95 43.8 ms | not re-benchmarked | no code path changed |
| NDI submission | prior report median 35 ms, max 46 ms | not re-benchmarked | no code path changed |

The only measurable latency regression is rebuilding an evicted translation index. It does not affect
transcription, semantic ranking, presentation latency or NDI while an edition is resident. The trade-off
and rationale are recorded in `N1_15_0_MEMORY_OPTIMIZATION_REPORT.md` §2.4.

---

## 5. Failures and classification

No test failed. The post-change run had ten skips, matching the ten skips in the pre-change baseline;
they are environment-gated (for example tests requiring an unavailable optional runtime/build
artefact) and were not introduced by this work.

No ASR, semantic-result, NDI or presentation assertion was relaxed. The cache tests assert the new
bound directly; the adapter test asserts the new 200-entry invariant.

---

## 6. Not validated in this environment

| Item | Why |
|---|---|
| Live microphone → VAD → Nemotron → transcript | No physical microphone; synthetic 16 kHz human recording used |
| External NDI receiver and reconnect | No receiver; local sender start/stop only |
| NDI resolution changes | No second display/receiver mode to switch |
| HDMI scanout | No HDMI sink/display |
| Full 30-minute live all-subsystem run | Time/hardware; prior run re-analysed and workload reproduced in shorter probes |
| Packaged `VSL.exe` memory | Source launch profiled; no release build permitted |

None of these is reported as passed. They are explicitly unvalidated, not inferred from source tests.
