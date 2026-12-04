# N-1.13.0 — Whole-Application Reliability Report

**Machine:** Dell Latitude 5401 · i5-9400H · 16.95 GB · Windows 11 Pro 10.0.26300 · Python 3.13.7 · Qt/PySide6 6.12.0
**Evidence root:** `native-prototype/bench_out/n1130/`
**Baseline:** 9 failed / 1677 passed / 25 skipped (identical failure set to N-1.12.6; all nine are the absent optional semantic pack).

Status vocabulary: **PASS**, **FAIL**, **PARTIAL**, **NOT RUN**, **NOT MEASURED**, **BLOCKED**.

---

## 1. Summary table

| # | Area | Status | Evidence |
|---|---|---|---|
| 1 | Startup and shutdown | **PASS** | `lifecycle/` 8/8 scenarios, 0 survivors each; startup timings below |
| 2 | Audio discovery and selection | **PARTIAL** | Real device + channel-2 selection persisted (`settings_*`); existing routing tests; live speech NOT RUN |
| 3 | ASR lifecycle and recovery | **PASS** (replay) / **NOT RUN** (live speech) | `asr_replay/` real model, 2 finals/clip, reconnect recovery in `lifecycle_dual` |
| 4 | Bible corpus and translation integrity | **PASS** | `corpus_integrity.json`, 0 failures |
| 5 | Manual navigation | **PASS** | Full suite; `N1_12_6` manual-navigation tests retained |
| 6 | Progressive reference recognition | **PASS** | `test_n1126_progressive_reference.py` (suite) |
| 7 | Follow | **PASS** (synthetic) / **NOT RUN** (live reading) | Follow/alignment/Focus tests in suite |
| 8 | Voice and custom commands | **PASS** | Custom-command create/persist/delete/restart tests in suite |
| 9 | Slides and alerts | **PASS** (state) / **NOT MEASURED** (visual marquee) | Slide tests + 3 new ownership tests; alert lifecycle tests |
| 10 | Presentation ownership | **PASS** (after F1 fix) | `repro_presentation_ownership.json` before/after |
| 11 | Settings persistence | **PASS** | `persist/` 22+16 checks; `settings_*` 19/19 |
| 12 | NDI output | **PASS** with documented limitation | `ndi/ndi_verify.json` 47/48; resolution-shrink receiver loss |
| 13 | HDMI output | **PARTIAL** | Internal window/fullscreen/black/clear verified; external display NOT RUN |
| 14 | Packaging and portability | **PARTIAL** | Bundle + manifest + no hardcoded paths; packaged launch test below |
| 15 | CPU, memory, long-run stability | **PASS** with caveat | `memory/`, `latency/`, 30-minute `stability_*` (see §13.1) |

---

## 2. Startup and shutdown

### 2.1 Startup measurements (real application, real Nemotron model, real microphone)

Captured by the lifecycle harness from stage timestamps in `lifecycle/<scenario>/child.jsonl` (launch → stage).

| Stage | normal | repeat | stop_restart |
|---|---:|---:|---:|
| Process launch → operator window shown | 0.66 s | 0.70 s | 0.69 s |
| → ASR model ready | 6.98 s | 6.01 s | 5.99 s |
| → microphone listening | 7.18 s | 6.21 s | 6.20 s |

* The operator window is usable in **0.66–0.70 s**; model loading runs on the startup worker and does not block the GUI thread.
* `nemo-speech.exe` is spawned and reports `serve session started` in `%LOCALAPPDATA%\VSL\logs\nemo-speech.log` with the production configuration logged as `rnnt_right_context=1`, `mode=streaming head=rnnt left=70 center=1 right=1`, `head=rnnt backend=CPU`. This matches the approved production configuration; nothing was changed.
* First **processed audio block** and first **partial transcript** for real speech were not captured at startup (the operator starts listening, and no speech existed at launch). Replay measurements in §4 cover the partial/final stages.

### 2.2 Lifecycle results (real child processes, real process table)

`vsl.bench.process_lifecycle` — one real application process per scenario, inspected with `psutil` before and after exit.

| Scenario | Result | Child exit | Survivors | Nemotron PIDs left |
|---|---|---:|---:|---|
| normal | PASS | 0 | 0 | 0 |
| loading (close during model load) | PASS | 0 | 0 | 0 |
| stop_restart | PASS | 0 | 0 | 0 |
| repeat (repeated start/stop) | PASS | 0 | 0 | 0 |
| outputs (Direct/HDMI windows) | PASS | 0 | 0 | 0 |
| dual (two instances) | PASS (after F6 predicate fix) | 0 / 0 | 0 | 0 |
| abnormal (forced kill) | PASS | 15 (expected) | 0 | 0 |
| crash (worker crash) | PASS | 0 | 0 | 0 |

* No orphaned `python.exe`, `nemo-speech.exe` or `conhost.exe` from a closed instance remained in any scenario.
* Repeated cycles did not accumulate processes.
* Shutdown during active listening is the `normal`/`stop_restart` path: the child exits 0 with the microphone open and the model loaded.

### 2.3 Dual-instance behaviour (new evidence)

Closing instance A does **not** kill instance B. After A closed, B's tree still contained `python.exe` (279.9 MB) and `nemo-speech.exe` (899.6 MB), and B exited 0 only when asked, 37 s later.

One real behaviour was discovered: B's audio capture re-opens when A releases the shared input, producing `asr_phase: reconnecting` and returning to `listening` in **0.4 s**. That is correct recovery, not a failure, and it is now recorded (`b_reconnects_after_a`) instead of being scored as failure.

---

## 3. Audio device discovery and selection

* A real input device was present. `selectMicrophone(0)` and `selectInputChannel(2)` both succeeded on a device reporting at least two input channels, and both survived a real process restart (`settings_persistence_verify.json`: microphone index 0, channel 2).
* Device identity is persisted as index **plus** name, host API and fingerprint (`asr/service.py::_save_device_preference`, schema v3), so a re-enumerated index does not silently select a different microphone.
* Capture and channel discovery remain Python-only (`src/vsl_audio_channels/` + `src/vsl/asr/channel_capture.py`). No C++, pybind11, ctypes or Rust was added for audio; the ctypes use in `outputs/renderer.py` is Win32 window styling, not audio.
* Routing, persistence, channel test and restart are covered by `tests/test_n1130_audio_channel_integration.py` in the full suite (passing).
* **NOT RUN:** live human speech through the selected channel this session; physical unplug/replug. A shared-device teardown did force a reconnect and recovery (§2.3).

---

## 4. ASR lifecycle and recovery (real model, replayed human recordings)

Three previously captured human recordings were replayed through the production pipeline (`vsl.bench.asr_pipeline --mode replay --no-ui`). This is **real recognition with the production Q8_0 model**, not live microphone input.

| Clip | Duration | Finals | Words | First partial (after onset) | Speech end → final | Partials |
|---|---:|---:|---:|---:|---:|---:|
| `john_reference.wav` | 3.05 s ×2 | 2 | 10 | 649 ms | 802 ms | 13 |
| `romans_range.wav` | 4.32 s ×2 | 2 | 10 | 469 ms | 770 ms | 25 |
| `_stim_john3_16.wav` | 4.58 s ×2 | 2 | 10 | 949 ms | 864 ms | 27 |

* Partial interval median 206 ms; finalize timeout did not occur (`finalize_timed_out: false`); `reconnects: 0`, `unfinalized_segments: 0`.
* Server CPU during real inference: mean 246 % (peak 631 %) of one core-equivalent across the model's worker threads; server RSS stayed flat at 899.7 → 900.3 MB across the clip.
* No transcript text is stored in the evidence (by design).

**State honesty:** the application distinguishes `phase=starting`, `listening`, `reconnecting`, `idle`, and `error`; a failed sender or source moves NDI to `error`/`reconnecting` and stops the keepalive rather than pretending to be healthy (`ndi/service.py::_mark_source_lost`). The audio path similarly reports `inputDeviceStatus` and `inputChannelValid` rather than claiming a missing device.

**NOT RUN:** live speech from a human speaker in this session.

---

## 5. Bible corpus and translation integrity

`bench_out/n1130/corpus_integrity.py` → `corpus_integrity.json` (**0 failures**).

| Translation | Books | Chapters | Verses | Duplicate ids | Empty text | Missing vs KJV | Extra vs KJV |
|---|---:|---:|---:|---:|---:|---:|---:|
| kjv | 66 | 1189 | 31102 | 0 | 0 | 0 | 0 |
| asv | 66 | 1189 | 31086 | 0 | 0 | 16 | 0 |
| hausa | 66 | 1189 | 31087 | 0 | 0 | 16 | 1 |
| igbo | 66 | 1189 | 31103 | 0 | 0 | 0 | 1 |
| yoruba | 66 | 1189 | 31087 | 0 | 0 | 16 | 1 |

* The 16 missing verses in ASV/Hausa/Yoruba are exactly the critical-text omissions (`Matthew 17:21, 18:11, 23:14; Mark 7:16, 9:44, 9:46, 11:26, 15:28; Luke 17:36, 23:17; John 5:4; Acts 8:37, 15:34, 24:7, 28:29; Romans 16:24`). Their absence is a versification fact, not corruption.
* The single extra verse in the three Nigerian editions is `3 John 1:15` (versification join).
* **No silent substitution:** for `Matthew 17:21` in ASV/Hausa/Yoruba the presenter's exact lookup (`Corpus.verse`) returns `None` while a nearest-neighbour resolver would return `Matthew 17:20`. The presentation path uses the exact lookup, so the application cannot label 17:20 as 17:21.
* Spoken identities resolve correctly: `Habakkuk`, `Habakuk` and `Habakkuk chapter 2 verse 5` → `Habakkuk 2:5`; `Psalm 23:1`, `Psalms 23:1`, `Psalm chapter 23 verse 1` → `Psalms 23:1`; `Song of Solomon`, `Song of Songs`, `Canticles` → the corpus identity `Solomon's Song 1:1`.
* Exact lookups (Genesis 1:1, Psalms 23:1, Solomon's Song 1:1, Habakkuk 2:5, John 3:16, Revelation 22:21) succeeded with matching ids and non-empty text in **all five** translations.

---

## 6. Manual navigation, progressive references, Follow, voice

All of these are covered by the retained suite (which passes apart from the nine semantic-path tests):

| Behaviour | Test module |
|---|---|
| Manual navigation ownership, previous/next verse/chapter, direct entry | `test_n1126_manual_navigation_audit.py`, `test_n1110h_bible_navigation.py` |
| Progressive reference: split segments, 5 s pauses, 12 s bound, new book supersedes, commentary rejection, manual invalidation, duplicates, session invalidation | `test_n1126_progressive_reference.py` |
| Follow: chapter-only, arbitrary start, skips, repeats, backward, jumps, chapter transitions, stale alignment rejection | `test_n1112_chapter_follow.py`, `test_n1124_follow_natural_language.py` |
| Voice commands: ON/OFF, translation selection, spoken navigation, aliases, prev/next | `test_n1111_multilingual_navigation.py`, `test_n1104_reference_accuracy.py` |
| Custom commands: create, persist, delete, enable/disable, restart, gating | `test_n1128_workstream_d_custom_commands.py` |

Follow and voice commands keep separate controls (`followEnabled` master vs `voiceCommandsEnabled`) and one command registry; no duplicate navigation engine was introduced.

**NOT RUN:** live Follow over a real reading; live voice commands. The recognition stages were exercised with replayed recordings, but not the end-to-end microphone → command → presentation path in this session.

---

## 7. Slides and alerts

* Slide authoring/persistence/presentation/restore covered by `test_n1110h_completion.py` and now `test_n1130_presentation_ownership.py`.
* **Defect fixed (F1):** a deck session that outlived manual navigation could restore an older verse over the newer manual selection. Probe evidence (`repro_presentation_ownership.json`): before → `John 3:16` after stopping a deck while `John 3:17` was manually selected; after → `John 3:17`, and the deck correctly reports `presenting=false` the moment manual navigation takes over.
* Alerts share `PresentationService` and the same canvas; the on-air snapshot is deliberately separate from the composer draft, so editing a colour cannot change an alert already on air. Scroll count terminates the marquee (`completeAlertPass` → `stopAlert`).
* **NOT MEASURED:** visual marquee smoothness/termination on a real display. State transitions are verified programmatically only.

---

## 8. Presentation ownership and state

* One authoritative verse, two delivery channels, one renderer path for Scripture/slides/alerts/Direct/HDMI/NDI.
* BLACK, CLEAR and RESTORE are per-channel delivery modes; clearing one output does not affect the other. `reliability/` verifies both outputs stay identical through theme edits, that one output can be blacked/cleared without touching the other, and that RESTORE republishes the retained verse.
* Stale-update protection exists at the navigation and Follow boundaries (generation counters) and now at the deck boundary.
* **Open risk (documented, not changed):** `PresentationService.present()` itself accepts any caller without a token (architecture report F2).

---

## 9. Settings persistence

### 9.1 Themes (two real processes)

`--persist-audit create` → `verify`: **22 + 16 checks, 0 failed**. Saved theme survived restart with every edited value (font size 72, colour `#ffcc00`, alignment 2, vertical align 0, background type 1, angle 200, letter spacing 1.5, ref gap 40), export produced schema v1, and corrupt/incomplete imports were rejected without disturbing the library (10 → 12 themes intact).

### 9.2 Whole application (two real processes)

`settings_persistence.py create` → `verify`: **19/19 checks passed**.

| Setting | Restored value |
|---|---|
| Microphone (real device) | index 0 |
| Input channel | 2 |
| Mic sensitivity | 70 |
| Noise suppression | True |
| Voice commands | False |
| Translation | yoruba (text identity restored) |
| Output resolution | 1600 × 900 |
| NDI source name | `VSL Audit` |
| Fullscreen | True |
| Deck name / slide title / body | `Audit Deck` / `Persisted slide` / `Body survives a restart.` |
| Alert speed / font / background / text / scroll / count | 120 / 52 / `#123456` / `#FEDCBA` / False / 3 |
| Alert message text | correctly **not** persisted (`""`) |

Paths are per-user (`%LOCALAPPDATA%\VSL\VSL`), not development-machine paths. A malformed configuration cannot prevent startup: every loader (`OutputConfiguration._restore`, `SlideDeck._load`, alert preferences, theme repository) falls back to defaults and raises a message instead of failing.

---

## 10. NDI output

`--ndi-verify`: **47 of 48 checks passed** with the real NDI runtime, a real finder and a local receiver at 1920×1080.

Verified: source discoverable (`DESKTOP-5E6KMPH (VSL)`), BGRA FourCC, 30000/1001, stride = width×4, configured resolution, pixels equal to the broadcast canvas (mean channel difference ≤ 1.05), verse/theme/BLACK/CLEAR/RESTORE reaching the wire, 1080p transmission, restart publishing the current verse (not a stale frame), exclusive mode switching NDI ↔ Direct ↔ HDMI with exactly one window, and stop releasing the runtime with zero frames after stop.

Measured present→submission: **median 35 ms, max 46 ms** (software timing; not receiver display latency).

**Failure (1/48, documented limitation):** after 1280×720 → 1920×1080 → back to 1280×720, the receiver received **no** frame. An independent raw receiver confirmed 20 frames at 1920×1080 and 0 after the shrink while VSL kept submitting correct 1280×720 frames. Cause is downstream of `send_send_video_v2`; a sender restart did not recover the already-connected receiver. No VSL change was made without external-receiver evidence.

---

## 11. HDMI output

* Internal verification only: HDMI mode opens exactly one full-screen window, closes the previous mode, supports BLACK/CLEAR/RESTORE, and returns to NDI on switch (all PASS in `ndi_verify`).
* **NOT RUN:** external display scanout, EDID/resolution negotiation, cable pull/reconnect. `--screens` reports a single display (`\\.\DISPLAY1 · 1536×864 @60 Hz dpr=1.25`); no second display was attached during this audit.
* **NOT MEASURED:** physical frame-swap timing / GPU presentation latency.

---

## 12. Packaging and portability

* PyInstaller **onedir** with `contents_directory='.'`; model (668 MB Q8_0 GGUF), NeMo runtime (`runtime/nemo-speech/0.3.0/bin/nemo-speech.exe` + DLLs), Bible, QML, assets and notices are all bundled. Inno Setup installs per-user (`{localappdata}\Programs\VSL`), no admin, no Python, no model download; user data in `%LOCALAPPDATA%` is untouched by install/uninstall.
* No hardcoded development path exists in `src/` (regex scan for drive-letter/Users/Desktop/home paths: 0 matches). `_resource_root()` resolves frozen (`sys._MEIPASS`) vs source correctly; the data directory comes from `QStandardPaths` with `applicationName="VSL"` → `C:\Users\DELL\AppData\Local\VSL\VSL`.
* The semantic pack is optional at build time and absent here — consistent with the nine pre-existing semantic test failures.
* `dist/VSL/bundle-manifest.json` records the build directory in its `dist` field; that is generated metadata inside a build artifact, not a runtime lookup.
* Packaged launch test: see the packaging report.

---

## 13. Regression status

| Suite | Result |
|---|---|
| Before edits | **9 failed, 1677 passed, 25 skipped** in 331.05 s |
| After edits | **9 failed, 1681 passed, 25 skipped** in 333.56 s |
| Failures | Exactly the same nine pre-existing semantic-pack tests; nothing new |
| Added coverage | +4 passing tests (3 slide/manual ownership, 1 bounded transition buffer) |

No test was skipped, deleted, weakened or suppressed. The semantic failures were not converted to passes.

Second product fix in this milestone: `DiagnosticSession.record_transition` counted drops but kept appending past its 2,000-entry capacity, so a long live diagnostic session grew without bound. It now refuses the append and counts the drop (`src/vsl/diagnostics/recorder.py`), guarded by a new test.

## 13.1 Sustained-run outcome (30 minutes)

The run completed with exit 0 after 1798 s: 4,352 presentations, 19 NDI stop/start cycles with zero sender errors, 0 ASR restarts, `asr_phase = listening` in all 336 samples, threads 47–53, handles 721–774, present-probe p95 51.6 ms and no unresponsive sample.

RSS rose from 244 MB to ~865 MB in discrete ~90–150 MB steps that coincided with 68–102 % CPU samples, then **remained flat at 862.7–867.8 MB for the last 18 minutes**. Isolated 75–90 s runs of presentations, translation switches, slide presentation, alert start/stop and NDI restart each grew only 6–7 MB with a flat Python heap (~3.7 MB), so no per-action Python leak was found. The step growth was **not** reproduced in isolation and is **not** attributed with certainty — it is recorded as bounded but unexplained, with the live ASR path the most likely contributor. VSL is therefore **not** claimed leak-free on the strength of having stayed open. Full data and the growth table are in `N1_13_0_PERFORMANCE_REPORT.md` §6.
