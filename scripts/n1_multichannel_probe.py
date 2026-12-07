"""Are an input's channels separate microphones? Read-only, in memory.

Windows lists one interface once per host API (MME, DirectSound, WASAPI,
WDM-KS, ASIO) under the same name.  The shared-engine entries (MME,
DirectSound, shared WASAPI) deliver the Windows audio engine's mix format, so
their "channels" can be copies of one processed signal; a mixer that sends
one bus to several outputs does the same.  This probe records a short
stretch from each entry, keeps it in memory only, and prints each channel's
level and whether it repeats a lower channel (correlation >= 0.999, the
threshold VSL's channel meters use).  Nothing is written to disk.

usage:
    python scripts/n1_multichannel_probe.py --list
    python scripts/n1_multichannel_probe.py --name "Microphone Array"
    python scripts/n1_multichannel_probe.py 2 7 12 17 [--seconds 1.5]
"""
from __future__ import annotations

import argparse
import sys

import numpy as np

COPY = 0.999


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("indices", nargs="*", type=int, help="PortAudio input indices")
    parser.add_argument("--name", help="probe every input entry whose name contains this")
    parser.add_argument("--list", action="store_true", help="list input entries and exit")
    parser.add_argument("--seconds", type=float, default=1.5)
    args = parser.parse_args()

    import sounddevice as sd

    apis = sd.query_hostapis()
    devices = sd.query_devices()
    inputs = [(i, d) for i, d in enumerate(devices) if d["max_input_channels"] > 0]
    if args.list or not (args.indices or args.name):
        for index, dev in inputs:
            print(f"[{index:3d}] {apis[dev['hostapi']]['name']:20s} "
                  f"{dev['max_input_channels']:2d} ch @ {int(dev['default_samplerate'])} Hz  {dev['name']}")
        return 0
    chosen = list(args.indices)
    if args.name:
        needle = args.name.lower()
        chosen += [i for i, d in inputs if needle in d["name"].lower()]
    for index in chosen:
        dev = devices[index]
        api = apis[dev["hostapi"]]["name"]
        channels = int(dev["max_input_channels"])
        rate = int(dev["default_samplerate"])
        try:
            data = sd.rec(int(rate * (args.seconds + 0.3)), samplerate=rate, channels=channels,
                          device=index, dtype="float32", blocking=True)
        except Exception as exc:  # noqa: BLE001 - reported per entry
            print(f"[{index}] {api}: could not open: {exc}")
            continue
        data = data[int(rate * 0.3):].astype(np.float64)   # skip the opening transient
        rms = np.sqrt(np.mean(data ** 2, axis=0))
        print(f"[{index}] {api} · {dev['name']} · {channels} ch @ {rate} Hz")
        print("    rms dBFS:", " ".join(f"{20 * np.log10(max(r, 1e-9)):7.1f}" for r in rms))
        live = np.flatnonzero(rms > 1e-6)
        if live.size == 0:
            print("    verdict: digital silence on every channel (this path delivers no audio)")
            continue
        corr = np.corrcoef(data[:, live].T) if live.size > 1 else np.ones((1, 1))
        for pos, ch in enumerate(live):
            lower = corr[pos, :pos]
            if lower.size and lower.max() >= COPY:
                print(f"    ch{ch + 1}: copy of ch{live[int(lower.argmax())] + 1} "
                      f"(correlation {lower.max():.4f})")
            else:
                print(f"    ch{ch + 1}: distinct signal")
        dead = sorted(set(range(channels)) - set(live.tolist()))
        if dead:
            print("    no signal:", ", ".join(f"ch{c + 1}" for c in dead))
    return 0


if __name__ == "__main__":
    sys.exit(main())
