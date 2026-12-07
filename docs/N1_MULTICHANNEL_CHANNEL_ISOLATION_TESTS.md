# N1 — Multichannel Channel Isolation: Tests

Per the operator's instruction, all validation is synthetic and short. No
sustained real-hardware run was made (see the hardware validation report).

## 1. Method

The tests drive the real module and VSL's real adapter:
`vsl_audio_channels.AudioChannelService` (capture, analyzer, router,
converter, consumers) and `vsl.asr.ChannelCapture`. Only PortAudio is
replaced, by `ToneStream`, which plays one continuous-phase tone per
physical channel:

* Tones: 440, 880, silent, 1200, 300, 1500, 600 and 1800 Hz.
* Amplitudes: 0.15 to 0.35, so a lost gain or a 1/N downmix would show.

The delivered channel is identified from the 16 kHz PCM16 output itself,
using a Hann-windowed spectrum and joint least-squares tone fits. Packet
metadata is never trusted on its own.

A credit-based feeder plays faster than real time but never more than four
blocks ahead of the consumer. No bounded queue can overflow, so no block is
lost by the test harness itself.

## 2. Tests (`tests/test_n1190_multichannel_isolation.py`, 25 tests)

| Test | What it proves |
|---|---|
| `test_every_channel_is_delivered_alone_at_16k` ×12 | For 16 / 44.1 / 48 kHz × 1 / 2 / 4 / 8 channels, every channel in turn: 100 ms blocks of 1600 samples; selected tone dominant; every other channel's tone **> 70 dB down** (a downmix shows them at about 6–12 dB down); RMS within 3 % of the source; a silent channel stays at ≤ 1 LSB; the last channel works. |
| `test_saved_channel_beyond_the_device_is_refused_without_fallback` | Saved channel 6 on a 4-channel device is refused when the device opens; nothing is delivered from channel 1. |
| `test_live_switching_never_mixes_channels_in_one_block` | 12 live switches under a running feeder. Every block holds one channel: whole-block foreign tones < -80 dB, and every 20 ms segment fits the same tone with foreign tones < -50 dB. The order of channel runs equals the order of switches. Out-of-range switches (4, -1) raise and the current channel continues. |
| `test_adapter_drops_stale_generations_and_the_partial_block_at_a_switch` | Exact accounting: the half block of the old channel is discarded (1600 bytes), a late old-generation packet is dropped (`stale_packets` = 1), and both delivered blocks are the new channel only. |
| `test_meters_measure_each_channel_independently` | A -20 dBFS tone, silence, a -40 dBFS tone and noise, each metered to within 0.2–0.5 dB. Sustained silence is detected. Activity is per channel. |
| `test_copied_channels_are_flagged_and_separate_microphones_are_not` | Exact and scaled copies are flagged as copies of channel 1. A correlated "second capsule" (3-sample delay plus its own noise), independent noise and a dead channel are not flagged. |
| `test_copy_verdict_holds_through_silence_and_clears_on_distinct_signal` | Hysteresis: the flag survives silent blocks and clears on a distinct signal. |
| `test_discovery_reports_each_layout_and_resolves_across_an_index_shift` | Mono, stereo, 4- and 8-channel entries are listed and output-only devices excluded. After an index shift that puts the same-named **WASAPI** entry at the saved index, the saved **WDM-KS** entry is resolved at its new index. A disconnected entry is refused, never substituted. |
| `test_input_path_classification` | MME, DirectSound and WASAPI are shared engine; WDM-KS and ASIO are direct; short host API labels. |
| `test_service_switches_the_live_channel_and_meters_every_channel` | `AsrService` with a capture pump. Labels read `name · HOSTAPI · N ch`. Meters appear only when watched and mark the selected channel. A live switch from 2 to 4 is applied off the GUI thread, persisted, and logged as the `input_channel_switched` diagnostic event. Later audio is channel 4's tone. Channel 5 is refused. Hiding the meters stops the timer. Stop keeps the channel. |
| `test_service_flags_copied_channels_with_the_shared_engine_remedy` | A WASAPI entry whose channel 2 repeats channel 1 shows `duplicateOf`, and a warning naming "Channel 2 = Channel 1" with the WDM-KS remedy. |
| `test_channel_test_is_strict_about_the_opened_channel_count` | A device listed with 4 channels that opens with 2: testing channel 3 is refused, not clamped to channel 2. |
| `test_audio_page_shows_live_meters_only_while_on_screen` | The real `Main.qml` in a `QQuickView`. While listening, the meters are not polled until Settings → Audio is open. Once it is open, the four rows, the copy warning and an enabled channel selector appear. Closing the overlay stops polling and clears the rows. |
| `test_reconnected_interface_is_found_again_with_its_channel` | Saved WDM-KS entry unplugged → unavailable and listening refused. Plugged back at a new index → **Refresh** finds the WDM-KS entry (not the WASAPI one) with channel 3 intact. |

Existing tests, re-run unchanged and passing:
`tests/test_n1130_audio_channel_integration.py` and
`tests/test_n1160_audio_channel_hardening.py`.

## 3. Measured margins and mutation check

Live-switch scenario, 4 tones, 151 blocks, measured with a one-off script
that reuses this file's helpers:

| Measure | Clean adapter (worst block) | Adapter without the partial-block discard |
|---|---|---|
| Whole-block foreign tone (Hann) | -109.9 dB | -45.9 dB |
| Per-segment foreign tone (20 ms LS fit) | -69.3 dB (the resampler restarting at a switch) | -24.7 dB (the test fails at block 3, 3 runs of 3) |

The thresholds (-80 dB whole block, -50 dB per segment) sit between the two
columns with at least 19 dB margin each way. The removed line was restored
and confirmed by a search for the marker.

Why a whole-block spectrum alone is not enough: the mixed block keeps the
other channel's samples at its start or its end, which is exactly where a
tapered window is least sensitive. Fitting per segment closes that gap.

## 4. Few-minute synthetic soak

`scripts/n1_multichannel_soak.py`, 180 s run:

* Source: an 8-channel, 48 kHz synthetic stream fed at real-time cadence
  (one 100 ms block every 100 ms).
* The real module plus `ChannelCapture`, pulled by a pump thread the way
  `NemotronListener` pulls it.
* Meters polled at 10 Hz.
* A switch to a random different channel every 5 s.
* Every delivered block checked with the per-segment fit.

| Result | Value |
|---|---|
| Blocks delivered / real-time expectation | 1,751 / 1,800 |
| Blocks holding more than one channel | **0** |
| Switches; channel order matched | 35; yes |
| Capture dropped blocks / overflows / consumer drops | 0 / 0 / 0 |
| Worker errors / reconnects / harness errors | 0 / 0 / none |

The 49 missing blocks are the price of switching:

* 35 discarded partial blocks (111,300 bytes in total, about 1 block per
  switch);
* 15 old-channel packets flushed at switches.

Performance figures are in the performance report.

## 5. How to run

```powershell
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests/test_n1190_multichannel_isolation.py tests/test_n1130_audio_channel_integration.py tests/test_n1160_audio_channel_hardening.py
```

```powershell
$env:PYTHONPATH = "src"; .\.venv\Scripts\python.exe scripts\n1_multichannel_soak.py 180 bench_out\n1_multichannel_soak.json 5
```
