# N1 — Multichannel Audio: Root Cause

## 1. Scope and working instructions

The task is to make one physical input channel (the preacher's) reach
Nemotron alone, as mono 16 kHz PCM16, with independent per-channel
inspection, live switching, persistence and safe disconnect handling.

Operator instructions that override the original brief:

* **No sustained real-hardware tests.** Validation is synthetic and lasts a
  few minutes (see `N1_MULTICHANNEL_CHANNEL_ISOLATION_TESTS.md`).
* **"The audio is coming from a mixer engine already."** This report reads
  that as follows: before VSL receives the audio, it has already passed
  through a mixer. That mixer is the Windows shared audio engine for every
  MME, DirectSound and shared-mode WASAPI entry. It can also be the
  operator's mixer: a console's USB interface or a software mixer. Any of
  them can deliver channels that are already mixed or copied. VSL cannot
  separate signals that arrive mixed. What it can do is:
  - take exactly the channel the operator selects, without changing it;
  - show when the channels it receives are copies of each other.

## 2. Symptom

The operator selects the preacher's channel, and the transcript still
contains other sources, or switching channels makes no audible difference.

## 3. Evidence

### 3.1 The channel module isolates correctly

The synthetic tests run the real module and VSL's adapter end to end.
`tests/test_n1190_multichannel_isolation.py` covers capture rates of 16,
44.1 and 48 kHz and devices with 1, 2, 4 and 8 channels, selecting every
channel in turn. In every case:

* The selected channel's tone dominates.
* Every other channel's tone is more than 70 dB down.
* The RMS level is preserved within 3 %.
* A silent channel stays exactly silent (no sample larger than 1 LSB).

A downmix would put the other tones about 6 to 12 dB down, so none
happens. A source search finds a channel average only in the two offline
benchmark WAV loaders (`vsl/bench/asr_latency.py`, `vsl/bench/asr_pipeline.py`),
never in the live path.

### 3.2 The real device's channels are made by the Windows engine

The probe was read-only: about 1.5 s of room sound was held in memory per
entry and nothing was saved. The same method is kept as
`scripts/n1_multichannel_probe.py`. Device: the laptop's Realtek 4-capsule
array, which PortAudio lists once per host API.

| Entry | Host API | Channels @ rate | Channel RMS (dBFS) | ch1↔ch2 correlation |
|---|---|---|---|---|
| [2] | MME | 4 @ 44.1 kHz | -36.8, -36.8, -96.7, -96.7 | 1.000 |
| [7] | DirectSound | 4 @ 44.1 kHz | -39.8, -39.8, -96.7, -96.7 | 1.000 |
| [12] | WASAPI (shared) | 2 @ 48 kHz | -37.7, -37.7 | 1.000 |
| [17] | WDM-KS | 4 @ 16 kHz | -180 on all four (digital zero) | n/a |

What the shared paths deliver:

* Channels 1 and 2 are the same signal, sample for sample (correlation
  1.000). Two physical capsules never correlate that closely.
* Channels 3 and 4 are filler at -96.7 dBFS.

So the "4 channels" are the engine's processed (beamformed) mono, copied,
plus padding. The direct WDM-KS entry, which goes to the array's SST DSP
pin, delivered digital silence in this read. On this laptop there is
therefore no path that exposes the separate capsules.

### 3.3 VSL could not tell the entries apart, and defaulted to the mixed path

* The microphone list showed only the device name. The entries share that
  name (MME truncates it to 31 characters), so the operator could not see
  which path was selected.
* With no explicit choice, `capture.preferred_device()` takes the first
  non-virtual entry in PortAudio's order. On Windows that is the MME entry,
  which goes through the shared engine.
* Per-channel meters existed only during channel testing, never while
  listening, and nothing flagged identical channels.

## 4. Root cause

**Primary.** The channels VSL receives can be mixed or copied before
capture. This happens in the Windows shared engine, and in a mixer that
sends one bus to several outputs. Selecting such a channel correctly
isolates a channel that is itself the mix. VSL gave the operator no means to
see this: the entries were indistinguishable, there were no meters while
listening, and nothing detected copies.

**Secondary defects found on the way** (all repaired; see the integration
report):

1. **Host API ignored when reconnecting.** `DeviceRegistry.resolve_device`
   accepted an index whose *name* matched and ignored the host API. After an
   index shift it could reopen the same-named entry on another host API,
   which has a different path and a different channel layout.
2. **No live switching.** `AsrService.selectInputChannel` refused every
   change while listening. To change the preacher's channel the operator had
   to stop transcription.
3. **Latent mixed block at a switch.** `ChannelCapture` coalesces 100 ms
   blocks in a `pending` buffer. That buffer would have carried the old
   channel's partial block into the first block of the new channel, and
   nothing filtered packets from an older selection generation. A mutation
   test confirms the mixed block is real: removing the discard makes the
   switch test fail (see the tests report).
4. **Channel test clamped the channel.** `startChannelTest` clamped the saved
   channel into the opened range, so it silently tested a different channel
   when a device opened with fewer channels than it listed.
5. **Stale device list.** PortAudio enumerates devices once, at
   initialisation, so **Refresh** could never see an interface plugged in
   (or back in) after VSL started.
6. **Mic check measures the wrong thing on multichannel inputs.** The
   one-second "Test input" opens its own mono stream. On a multichannel
   input it measures the device's mono signal, not the selected channel,
   and the page did not say so.

## 5. What is not the cause

* **The router:** `samples[:, i].copy()`, exact; tested bit-exact.
* **The converter:** rational polyphase; the tone isolation holds through
  44.1 → 16 kHz and 48 → 16 kHz.
* **Consumer queues:** bounded, and flushed on a switch.
* **The Nemotron model, its Q8_0 quantization and RNNT right context:** all
  untouched.
