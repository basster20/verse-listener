# N1 — Multichannel Audio: Architecture

The path is the existing one. No second ASR pipeline, resampler or native
extension was added, and the Nemotron model, its Q8_0 quantization and RNNT
right context = 1 are untouched.

## 1. Data path (one stream, one channel to ASR)

```text
PortAudio input stream (all channels of one device entry, native rate)
  │  real-time callback: copy the buffer → bounded capture queue (32 blocks)
  ▼
AudioChannelService worker thread                      (vsl_audio_channels)
  ├─ ChannelAnalyzer.update      every channel independently:
  │                              RMS / peak / level / activity / silence /
  │                              clipping, and copy detection (new)
  ├─ ChannelRouter.process_block samples[:, selected].copy()   (no downmix)
  │                              tags a selection generation and a discontinuity
  ├─ StreamingAudioConverter     rational polyphase → 16 kHz int16,
  │                              reset when the generation changes
  └─ consumers                   bounded (16), drop-oldest, flushed on a switch
  ▼
ChannelCapture.blocks()                                (vsl/asr/channel_capture.py)
  ├─ drops packets of an older generation (stale)                    (new)
  ├─ at the first packet of a new generation: discards the partial
  │  100 ms block and resets the noise gate                          (new)
  ├─ verifies source_channel_index against the requested channel
  ├─ gain trim, optional noise suppression
  └─ coalesces exact 100 ms blocks (1600 samples, 3200 bytes)
  ▼
NemotronListener capture thread → bounded queue → WebSocket → NeMo-Speech.cpp
```

## 2. Threads and ownership

| Thread | Owns | Never does |
|---|---|---|
| PortAudio callback | copies one buffer into the bounded capture queue | analysis, routing, Qt, locks held by the GUI |
| Module worker | analyzer, router, converter, consumer fan-out, select commands | Qt |
| Listener capture thread (`blocks()`) | coalescing, gain, generation checks | Qt |
| `vsl-channel-switch` (short-lived) | `ChannelCapture.select_channel` (blocks ≤ 5 s; measured ≤ 100 ms) | Qt; returns its result through a queued signal |
| Qt GUI thread | `AsrService` state, preferences, meter polling (`QTimer`, 100 ms) | audio I/O |

Audio callbacks never touch QML. The live switch runs off the GUI thread.
Its result reaches `AsrService._on_channel_switched` through
`_channelSwitchSignal`, a `QueuedConnection`.

## 3. Selection generations (live switching)

1. `AsrService.selectInputChannel(n)` while listening calls
   `_switch_live_channel`:
   * one switch at a time;
   * refused while stopping, or before the input has opened (with a notice);
   * out-of-range numbers are refused, never clamped.
2. On a worker thread, `ChannelCapture.select_channel(n-1)`:
   * counts the switch;
   * sends the module's `select` command;
   * records the returned generation → channel.
3. The module performs the switch between two captured blocks, then:
   * flushes queued packets of the old channel from every consumer;
   * resets the converter;
   * tags every later packet with the new generation.
4. `blocks()` then delivers only the new channel:
   * a packet older than the newest generation seen is dropped
     (`stale_packets`);
   * the first packet of a new generation discards the partial block
     (`discarded_switch_bytes`) and resets the noise gate;
   * a packet whose `source_channel_index` differs from the channel recorded
     for its generation raises, so no wrong channel is ever delivered
     quietly.
5. On success the GUI thread:
   * sets the channel;
   * saves the preference (atomic `os.replace`);
   * records the diagnostic event `input_channel_switched` (channel,
     previous, generation, flushed packets, elapsed ms).

   On failure it shows a notice that the previous channel is still live, and
   records `input_channel_switch_failed`.

**Guarantee:** every 100 ms block handed to the listener after the switch
comes from exactly one channel, the new one. Blocks already queued to
Nemotron before the switch are pre-switch audio from the previous channel.
They are not mixed, only earlier.

## 4. Per-channel meters

* Measured by the module on the raw multichannel block, before any channel
  is extracted, so the meters show every channel while one is transcribed.
* Polled at 100 ms by `AsrService._poll_channel_metrics`, from the
  channel-test session or from the production capture source.
* Production meters are polled only while the Audio page shows them. The
  meters' `onVisibleChanged` calls `setChannelMetersWatched`. A closed
  overlay or another settings page stops the timer and clears the rows.
* Each row carries `level`, `levelDb`, `active`, `silent`, `clipping`,
  `selected` and `duplicateOf` (1-based, or 0).

## 5. Copy detection (mixed-before-VSL warning)

`ChannelAnalyzer._copied_channels` runs per block on channels above the
silence floor:

* It centres each channel, then computes one k×k Gram matrix in float32 and
  the correlation from it.
* A channel whose correlation with a lower channel is ≥ 0.999 is marked
  `duplicate_of = lower`. Hysteresis: the mark clears only below 0.99, and
  is kept through silent blocks.
* Separate microphones never reach 0.999, not even two capsules of one
  array. Copies do, because they come from one signal: the Windows engine's
  upmix, or a mixer bus sent to several outputs.

The Audio page then shows "Same as Ch N" on the copied rows, and a warning
with a remedy that depends on the path:

* Shared-engine entry: try the interface's WDM-KS entry and check that its
  meters move, or give the preacher's microphone its own mixer output.
* Direct entry: route the preacher's microphone to its own output (a direct
  out or a separate bus).

## 6. Device identity

* **Listing.** Labels read `name · HOSTAPI · N ch`. The status line adds
  "(Windows shared mixer)" or "(direct)". `input_path()` sorts host APIs
  into two groups:
  - shared engine: MME, DirectSound, WASAPI;
  - direct: WDM-KS, ASIO.

  PortAudio opens WASAPI in shared mode, and the module does not ask for
  exclusive mode.
* **Persistence** (schema 3, unchanged): `input_device` {index, name,
  hostapi, fingerprint = name|hostapi|in<channels>} and `input_channel`
  (1-based).
* **Resolution.** The saved fingerprint is tried first, then name + host
  API. An index is trusted only when its name *and* host API still match. A
  missing device is shown as unavailable, never substituted, and there is no
  fallback to channel 1.
* **Rescan.** **Refresh**, and Start Listening when the saved device is
  missing, re-initialise PortAudio (`capture.rescan_devices`). This runs
  only while VSL owns no stream: not listening, not channel testing, and no
  microphone check running.

## 7. Bounded resources

| Queue | Bound | Overflow policy | Counter |
|---|---|---|---|
| Capture queue | 32 blocks | drop newest block | `capture.dropped_blocks`, `overflows` |
| Consumer queue | 16 packets | drop oldest | consumer `dropped` |
| Switch flush | old-generation packets | discarded at switch | `flushed_packets` |
| Adapter stale filter | n/a | drop | `stale_packets_dropped` |
| Adapter partial block | < 3200 bytes | discarded at switch | `switch_bytes_discarded` |
| Listener → Nemotron | existing bounded queue | unchanged | existing |

`_generation_channels` keeps only generations at or after the newest one,
so it cannot grow.
