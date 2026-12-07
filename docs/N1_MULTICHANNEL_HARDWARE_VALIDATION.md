# N1 — Multichannel Audio: Hardware Validation

## 1. Status

**Real-device validation was not performed, by the operator's instruction:**
"ignore the real life sustained tests, just fix and use few mins of synthetic
tests only."

* No sustained or 15-minute real-hardware runs were made.
* No mixer or multichannel USB interface was connected.
* All acceptance evidence is synthetic; see the tests report.

The only real-device contact was one read-only diagnostic probe. Each host
API entry of the laptop's built-in array was recorded for about 1.5 s; the
audio was held in memory only and nothing was saved. Its purpose was to
explain the root cause, not to validate the repair.

## 2. Read-only probe of the built-in Realtek array

Method: `scripts/n1_multichannel_probe.py` (the same procedure). Each entry
was recorded at its default rate and channel count, the 0.3 s opening
transient discarded, and each channel's level and the channel-to-channel
correlation printed.

| Entry (at probe time) | Host API | Channels @ rate | Channel RMS (dBFS) | Verdict |
|---|---|---|---|---|
| [2] Microphone Array (Realtek(R) Au | MME | 4 @ 44.1 kHz | -36.8, -36.8, -96.7, -96.7 | ch2 copy of ch1 (1.000); ch3/4 padding |
| [7] Microphone Array (Realtek(R) Audio) | DirectSound | 4 @ 44.1 kHz | -39.8, -39.8, -96.7, -96.7 | ch2 copy of ch1 (1.000); ch3/4 padding |
| [12] Microphone Array (Realtek(R) Audio) | WASAPI (shared) | 2 @ 48 kHz | -37.7, -37.7 | ch2 copy of ch1 (1.000) |
| [17] Microphone Array 2 (Realtek HD Audio Mic input with SST) | WDM-KS | 4 @ 16 kHz | digital zero on all four | this path delivered no audio |

Conclusions:

1. The shared-engine entries deliver one processed signal copied into
   several channels. Selecting "Channel 2" of these entries gives exactly
   the same audio as Channel 1. That is correct isolation of an
   already-mixed channel, and the new meters flag it as "Same as Ch 1".
2. The WDM-KS pin of the array's SST DSP returned silence in this read. On
   this laptop, no entry exposes the separate capsules. This is a property
   of the device and driver, not of VSL.
3. Between this probe and a later read-only listing the same session, the
   PortAudio indices of these entries changed:

   | Entry | Earlier index | Later index |
   |---|---:|---:|
   | MME | 2 | 1 |
   | WASAPI | 12 | 9 |
   | WDM-KS array 2 | 17 | 14 |

   This is the index shift the host-API-exact resolution now handles.

## 3. What a real-hardware validation should cover (not done)

These steps are recorded for whoever validates on the production mixer.
None of them was run.

1. Connect the mixer's multichannel interface. In Settings → Audio, list its
   entries; the labels show the host API and channel count. Run
   `python scripts/n1_multichannel_probe.py --name "<interface name>"`. A
   direct entry whose channels read "distinct signal" is the path to use.
2. Start listening on that entry. Speak into each microphone in turn, and
   confirm only its meter moves, with no "Same as Ch N".
3. Select the preacher's channel. Confirm the transcript follows the
   preacher, while other microphones (music, the congregation) do not appear.
4. Switch channels live several times while speaking, and confirm the
   transcript follows each switch.
5. Unplug the interface while listening, and confirm VSL reports the loss.
   Plug it back, press Refresh, and confirm the same entry and channel
   return.
6. Optionally, a sustained run (the brief's 15 minutes) watching the
   diagnostics counters: drops, overflows, reconnects.

## 4. Risk carried by skipping it

* **Driver and path behaviour of the real mixer is unknown.** The synthetic
  tests show VSL delivers exactly the selected channel. They cannot show
  what the mixer and the driver put into each channel.
* **In-session reconnect behaviour on a real unplug is unexercised.** The
  module reconnects with PortAudio's start-up device list.
* **Long-run memory and CPU stability is shown for 3 minutes, synthetically**
  (see the performance report), not for a full service.
