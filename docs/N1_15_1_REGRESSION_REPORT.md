# N-1.15.1 — Regression Report

**Run date:** 2026-12-05.
**Environment:** Windows 11, Python 3.13.7, project venv
`.venv/Scripts/python.exe`, offscreen Qt for application tests.
**Exit status:** preserved with `set -o pipefail` and recorded as
`pytest_exit=0`.

## 1. Full suite

Command:

```bash
cd native-prototype
set -o pipefail
.venv/Scripts/python.exe -m pytest -q tests \
  > bench_out/n1151_pytest_final.log 2>&1
echo "pytest_exit=$?" >> bench_out/n1151_pytest_final.log
```

Result:

| Metric | Count |
|---|---:|
| Collected | **1,886** |
| Passed | **1,876** |
| Skipped | **10** |
| Failed | **0** |
| Errors | **0** |
| Exit | **0** |

Final log: `bench_out/n1151_pytest_final.log`. The suite includes the eight new
N-1.15.1 tests. The run reported 10 skips;
they are not counted as passes and were not investigated individually. No
pre-existing failures were observed in this run.

## 2. Focused audio/reference/semantic run

Command included:

```bash
.venv/Scripts/python.exe -m pytest -q \
  tests/test_n1151_efficiency.py \
  tests/test_n1102_vad.py \
  tests/test_n1128_voice_alerts_noise.py \
  tests/test_retrieval_reference.py \
  tests/test_n1104_reference_accuracy.py \
  tests/test_retrieval_semantic.py
```

Result: **115 passed, 0 failed** (final rerun log:
`bench_out/n1151_focused_final.log`, exit 0).

Also run during the corpus-index change:

```bash
.venv/Scripts/python.exe -m pytest -q \
  tests/test_n1151_efficiency.py tests/test_n199_critical.py \
  tests/test_retrieval_book_aliases.py tests/test_retrieval_reference.py \
  tests/test_n1104_reference_accuracy.py
```

Result: **pass** (the focused test file plus the corpus/book/reference suites).

## 3. New N-1.15.1 tests

`tests/test_n1151_efficiency.py` adds:

1. `test_biquad_matches_the_difference_equation_across_blocks` — equivalent
   scipy filter output across block boundaries.
2. `test_noise_suppression_is_exactly_repeatable_with_persistent_filter_state`
   — repeatable output and persistent state.
3. `test_resampler_is_identical_after_filter_and_grid_caches_are_cleared` —
   cache reuse cannot change bytes.
4. `test_resampler_handles_empty_and_one_sample_blocks_at_the_boundary` —
   short-block boundary correctness.
5. `test_vad_frame_buffer_wraps_across_odd_sized_blocks` — partial-frame
   carry/wraparound.
6. `test_reference_parse_cache_is_bounded_and_result_identical` — 256-entry
   bound and exact cache/oracle equality.
7. `test_audio_queue_stays_bounded_and_counts_dropped_blocks` — queue
   overflow/backpressure accounting.
8. `test_semantic_rank_scan_is_identical_for_memmap_and_in_memory_matrix` —
   memory-mapped and in-memory ranking equivalence.

Existing coverage relied on by this audit:

- audio device/block contract: `test_n1110h_audio.py`,
  `test_n1130_audio_channel_integration.py`;
- VAD/resampling: `test_n1102_vad.py`;
- reference aliases, all books, Nigerian-English variants, ambiguous and
  progressive references: `test_retrieval_reference.py`,
  `test_n1104_reference_accuracy.py`, `test_n1126_progressive_reference.py`;
- manual navigation and Follow isolation: `test_n1126_manual_navigation_audit.py`,
  `test_n1112_chapter_follow.py`, `test_n1110h_bible_navigation.py`;
- semantic resources, memmap and repeated queries:
  `test_retrieval_semantic.py`, `test_retrieval_semantic_resources.py`;
- transcript partial/final/duplicate handling: `test_n110_asr.py`,
  `test_n1110h_transition.py`.

## 4. Equivalence evidence

| Check | Result |
|---|---|
| Noise suppressor, speech/room/harmonic, 2 s each | 32,000/32,000 samples identical, max delta 0 |
| Resampler, 22.05/44.1/48/96 kHz, whole and chunked | byte-identical |
| Peak magnitude | exact equality |
| Reference snapshot, 20 cases | 20/20 identical status/reason/reference fields |
| Direct-reference engine candidates | identical rows/scores |
| Application presentation | `Romans 8:28` in both before/after app-path runs |
| Semantic scoring | no code change; existing suite passes |

## 5. Existing failures

None. The 10 skips are not reported as passes and were not investigated as
regressions.

## 6. Checks that could not be run

These are limitations, not passes:

- **Live microphone / device switching:** no physical microphone or audio
  interface was opened; no device unplug/replug/reconnect test.
- **Live Nemotron:** no model server or WebSocket session was run; no WER,
  partial/final timing, or ASR acceptance against real speech.
- **Multichannel hardware:** no real multichannel interface or channel switch.
- **NDI/HDMI:** no receiver or sink; presentation integration was exercised
  only through offscreen Qt state.
- **Long soak / concurrent semantic load:** no multi-hour session or live
  concurrent audio + semantic stress run.
- **GPU/provider comparison:** semantic measurements use the CPU execution
  provider only.
- **Cross-hardware performance:** all timings are from this host; no claim is
  made for the target presentation machine.

## 7. Artifacts

The raw probes and logs are under the git-ignored
`native-prototype/bench_out/` directory:

- `n1151/baseline_audio.npz`, `n1151/baseline_references.json`;
- `n1151/compare.json`, `compare_1..3.json`, `compare_final_1..3.json`;
- `n1151/components.json`, `components_after_stdout.json`;
- `n1151/app_path.json`, `app_before_after.json`;
- `n1151/engine_corpus_compare.json`, `n1151/cpu_final.json`;
- `n1151_pytest.log`, `n1151_pytest_final.log`, and
  `n1151_focused_final.log`.

They are evidence for this audit and are not production resources.
