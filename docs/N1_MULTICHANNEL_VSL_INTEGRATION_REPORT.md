# N1 — Multichannel Audio: VSL Integration Report

## 1. Outcome against the brief

| Requirement | Status |
|---|---|
| Each physical channel can be inspected on its own | Done. Independent meters per channel, during channel testing **and while listening**, with "Same as Ch N" when a channel copies another. |
| The operator selects the preacher's channel | Done. Settings → Audio → Production input channel, now also live. |
| Only that channel, mono, through the existing pipeline to Nemotron at 16 kHz PCM16 | Done and verified synthetically. Other channels' tones are > 70 dB down; no downmix; amplitude kept. |
| Safe runtime switching with generations | Done. Switches run off the GUI thread; stale packets are dropped; no 100 ms block mixes two channels. Every new-generation packet is checked against its requested channel. |
| Persistence | Done. Schema 3 unchanged. A live switch is saved only once the module has routed it. |
| Safe disconnects | Done. Reconnect matches the exact host API, an unavailable device is never substituted, Refresh rescans PortAudio, channel testing never clamps the channel. |
| Diagnostics for drops | Done. `switches`, `live_generation`, `stale_packets_dropped`, `switch_bytes_discarded`, the module's drop and flush counters, and diagnostic events `input_channel_switched` / `input_channel_switch_failed`. |
| Real-hardware sustained validation | **Not done, per the operator's instruction** (see the hardware validation report). |

## 2. Changes by file

### Channel module (`src/vsl_audio_channels`), extended, not rebuilt

* **`devices.py`.** `resolve_device` trusts a saved index only when the name
  **and the host API** still match. Otherwise it searches by name + host
  API, or refuses.
* **`models.py`.** `ChannelMetrics.duplicate_of` (zero-based lower channel,
  or `None`), also in `to_dict()`.
* **`channel_analyzer.py`.** Per-block copy detection on channels above the
  silence floor:
  - centred float32 Gram matrix;
  - set at a correlation ≥ 0.999, cleared below 0.99, kept through silence;
  - nothing else in the analyzer changed.

### VSL (`src/vsl/asr`)

* **`channel_capture.py`.**
  - Generation-safe capture: drops stale-generation packets, discards the
    partial block and resets the noise gate at a new generation, and checks
    `source_channel_index` against the channel recorded per generation.
  - `select_channel(index)`: validated, never clamped.
  - `channel_metrics()`.
  - Switch counters in `diagnostics()`.
  - `SHARED_ENGINE_HOSTAPIS`, `DIRECT_HOSTAPIS`, `input_path()` and
    `hostapi_label()`.
* **`capture.py`.** `rescan_devices()` re-initialises PortAudio, so a
  reconnected interface becomes visible.
* **`service.py`** (`AsrService`):
  - `selectInputChannel` works idle, during channel testing (moves the
    tested channel) and while listening (`_switch_live_channel` on a worker
    thread → queued `_channelSwitchSignal` → `_on_channel_switched`).
  - New properties: `channelMetersActive`, `channelDuplicateWarning`,
    `inputChannelSwitching`, `inputChannelEditable`, `inputChannelNotice`
    and `inputPathNote`.
  - Meters while listening, polled only when watched: the
    `setChannelMetersWatched` slot and `_sync_channel_meters`. Rows add
    `selected` and `duplicateOf`.
  - Microphone labels read `name · HOSTAPI · N ch`. The status line shows
    "(Windows shared mixer)" or "(direct)".
  - `startChannelTest` refuses a channel the opened stream lacks.
  - `refreshDevices` (and Start Listening with a missing device) rescans
    only when VSL owns no stream. A new `_mic_check_busy` guard serves this.
  - `_on_stopped` and `_fail` clear any switch in flight and the meters.

### QML (`qml/panels/SettingsOverlay.qml`, Audio page only)

* The channel selector is enabled while listening
  (`inputChannelEditable`). Its description shows switch notices.
* For multichannel entries, the channel row's description adds an
  input-path note: shared engine (the remedy if channels repeat), or
  direct.
* The meters are visible whenever they exist, during testing or listening.
  `onVisibleChanged` reports visibility, so production meters are polled
  only while on screen.
* Meter rows:
  - the selected channel is marked "●" in the accent colour;
  - copied channels read "Same as Ch N", with a warning line and its
    remedy above the rows.
* "Test microphone" states that on multichannel inputs it measures the
  mono signal, not one channel.

No other page, workspace, Bible, Follow, presentation or NDI file changed.

### New files

* `tests/test_n1190_multichannel_isolation.py`: 25 tests.
* `scripts/n1_multichannel_probe.py`: read-only path probe, in memory.
* `scripts/n1_multichannel_soak.py`: synthetic soak.
* The seven `docs/N1_MULTICHANNEL_*.md` reports.

## 3. Operator workflow

1. **Settings → Audio → Microphone.** Choose the interface entry. The label
   shows the host API and channel count. If the meters of a direct entry
   (WDM-KS, ASIO) move, prefer it. Shared entries (MME, DirectSound,
   WASAPI) can deliver engine-made copies.
2. **Start listening, or Test channels.** Every channel has a meter. Ask the
   preacher (or each speaker) to talk; the moving meter is that microphone.
3. **Production input channel.** Choose that channel. While listening it
   switches live (a notice shows "Switching to Channel N…"); it is saved.
4. **If a row reads "Same as Ch N"**, those channels carry one signal made
   before VSL received it. Fix it at the source: give the preacher's
   microphone its own mixer output (a direct out or separate bus), or try a
   direct entry for the interface.

## 4. Constraints kept

* Python only. No C++, Rust, pybind11 or ctypes. `rescan_devices` calls
  sounddevice's own Python functions.
* One capture stream and the existing module. No second ASR pipeline and no
  second resampler; the module's converter remains the only one.
* Nemotron model, Q8_0 quantization and RNNT right context = 1 unchanged.
  The application version is unchanged.
* No downmix before selection. No fallback to channel 0. No hardcoded
  channel numbers: every check uses the opened session's channel count.
* Qt thread ownership: audio threads never touch QML; results cross over
  through queued signals.
* Bounded queues throughout; every drop has a counter.
* Nothing was committed, pushed, published or rebuilt.

## 5. Known limits

* **Audio queued before a switch.** Blocks already in the listener's queue
  to Nemotron when the operator switches are the previous channel's audio:
  earlier, not mixed. The recognizer's stream is not reset at a switch, so
  an utterance in progress can end with the first words from the new
  channel.
* **Reconnecting during a session.** The module's own reconnect, while a
  stream is open, uses PortAudio's device list from start-up: PortAudio
  cannot be re-initialised with a stream open. Rescanning happens on
  Refresh or on the next Start Listening. This path was not exercised on
  hardware.
* **WASAPI exclusive mode is not used.** On this laptop the direct WDM-KS
  entry of the Realtek array returned digital silence (see the hardware
  report), so this machine has no verified direct path. A mixer's USB
  multichannel interface, the real target, was not available.
* **Copy detection finds copies only.** It flags channels made from one
  signal. It cannot recognise a channel that is a *mix* of several
  microphones (for example a main mix sent to one USB channel). The meters
  and the operator's speak-into-each-mic check remain the test for that.
