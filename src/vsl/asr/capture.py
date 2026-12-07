"""Microphone capture and input diagnostics for VSL.

The one live ASR engine is :class:`vsl.asr.nemo_asr.NemotronListener`, which owns
the persistent NeMo-Speech.cpp server and its realtime WebSocket. This module
supplies what it needs: 16 kHz microphone capture, input-device discovery and a
diagnostic read that reports silence, clipping and device loss. There is no
Vosk, Parakeet, Whisper or hosted fallback.
"""
from __future__ import annotations

import logging
import os
import sys
import threading
import time
from functools import lru_cache

import numpy as np

from . import dsp, trace

log = logging.getLogger(__name__)

NEMOTRON_NAME = "Nemotron Speech Streaming English 0.6B (Q8_0)"
NEMOTRON_EXPECTED_MB = 667.4
NEMOTRON_VARIANTS = {"nemotron": (NEMOTRON_NAME, "streaming")}

MODEL_NAMES = {"nemotron": NEMOTRON_NAME}
EXPECTED_MB = {"nemotron": NEMOTRON_EXPECTED_MB}

SAMPLE_RATE = 16000
# 100 ms at 16 kHz, the microphone delivery block. Smaller blocks reach the
# listener sooner; below this the per-call overhead cancels the gain.
BLOCK = 1600

# How loud a block has to be before it counts as speech: a multiple of the
# measured room noise, with an absolute floor for a silent room. These are the
# values the engine has always used and are deliberately not a setting. The
# optional Noise cancellation stage runs before the listener, and defaults off
# so raw microphone audio remains the baseline for accented speech.
VOICE_NOISE = 3.0
VOICE_FLOOR = 170.0


# ── where things live ────────────────────────────────────────────────────────


def _app_dir() -> str:
    base = os.environ.get("LOCALAPPDATA")  # Windows; unchanged
    if base:
        return os.path.join(base, "VSL")
    home = os.path.expanduser("~")
    legacy = os.path.join(home, "VSL")  # where earlier builds put it
    if os.path.isdir(legacy):
        return legacy
    if sys.platform == "darwin":
        return os.path.join(home, "Library", "Application Support", "VSL")
    data = os.environ.get("XDG_DATA_HOME") or os.path.join(home, ".local", "share")
    return os.path.join(data, "VSL")


def models_dir() -> str:
    return os.path.join(_app_dir(), "models")


# ── the model ────────────────────────────────────────────────────────────────


def model_ready(engine: str = "nemotron") -> bool:
    if engine not in NEMOTRON_VARIANTS:
        return False
    try:
        from . import nemo_asr

        return bool(nemo_asr.model_ready())
    except Exception:
        return False


def model_size_mb(engine: str = "nemotron") -> float:
    if engine not in NEMOTRON_VARIANTS:
        return 0.0
    try:
        from . import nemo_asr

        return nemo_asr.model_size_mb()
    except Exception:
        return 0.0


def model_info(engine: str = "nemotron") -> dict:
    engine = engine if engine in MODEL_NAMES else "nemotron"
    ready = model_ready(engine)
    return {
        "engine": engine,
        "ready": ready,
        "mb": model_size_mb(engine) if ready else 0,
        "name": MODEL_NAMES[engine],
        "expected_mb": EXPECTED_MB[engine],
    }


def download_for(engine: str, progress=None, cancelled=None) -> str:
    """The pinned model is a VSL resource: the app never downloads it."""
    raise RuntimeError(
        "The speech model is missing from the LVX installation. "
        "Reinstall LVX; model downloads are disabled."
    )


# ── input devices ────────────────────────────────────────────────────────────

# Names that mean "not the room microphone": virtual cameras, streaming
# cables and the Windows alias that just forwards to the default.
VIRTUAL_HINTS = (
    "iriiun", "webcam", "obs", "virtual", "vb-audio", "cable",
    "voicemeeter", "ndi", "midi", "sound mapper",
)


def device_name(index=None) -> str:
    try:
        import sounddevice as sd

        if index is None:
            return sd.query_devices(kind="input")["name"]
        return sd.query_devices()[index]["name"]
    except Exception:
        return ""


_RESCAN_LOCK = threading.Lock()


def rescan_devices() -> bool:
    """Re-read the operating system's device list.

    PortAudio enumerates devices once, when it initialises, so an interface
    plugged in (or back in) after VSL started stays invisible until PortAudio
    re-initialises.  Re-initialising closes every open PortAudio stream, so the
    caller must own none: VSL calls this only for the operator's Refresh, with
    listening, channel testing and the microphone check all idle.
    """
    try:
        import sounddevice as sd
    except Exception:  # noqa: BLE001 - no PortAudio is a reported state elsewhere
        return False
    with _RESCAN_LOCK:
        try:
            sd._terminate()
            sd._initialize()
        except Exception as exc:  # noqa: BLE001 - the old list stays in use
            log.warning("audio device rescan failed: %s", exc)
            return False
    return True


def input_devices() -> list[dict]:
    """Every device that can record, with the system default marked.

    A laptop often has several — the built-in array, a headset, and whatever
    virtual cable a streaming tool installed — so the operator needs to see and
    choose rather than trust the default.
    """
    try:
        import sounddevice as sd

        devices = sd.query_devices()
        default_in = sd.default.device[0]
    except Exception:
        return []

    return [
        {
            "index": index,
            "name": dev.get("name", f"Input {index}"),
            "default": index == default_in,
            "channels": dev.get("max_input_channels", 1),
        }
        for index, dev in enumerate(devices)
        if dev.get("max_input_channels", 0) >= 1
    ]


def preferred_device():
    """The input to use when nobody has chosen one.

    Windows happily makes a phone-as-webcam the default recording device, and
    then the local engine hears silence — so skip the obvious virtual ones and
    take the first real microphone. None means "whatever the OS picked".
    """
    for dev in input_devices():
        name = dev["name"].lower()
        if not any(hint in name for hint in VIRTUAL_HINTS):
            return dev["index"]
    return None


# ── the microphone ───────────────────────────────────────────────────────────


def _level(pcm: bytes) -> float:
    """0..1 loudness of one block, shaped so speech is visible on a bar."""
    samples = np.frombuffer(pcm, dtype=np.int16)
    if samples.size == 0:
        return 0.0
    floats = samples.astype(np.float32)
    rms = float(np.sqrt(np.dot(floats, floats) / floats.size))
    return max(0.0, min(1.0, (rms / 6000.0) ** 0.6))


def _apply_gain(pcm: bytes, gain: float) -> bytes:
    """Apply the input-volume gain, clipping instead of wrapping.

    The 0–100 volume control is a ±10 dB trim: 50 is unity and the
    endpoints are 10**-0.5 and 10**0.5. Keeping it in software means the one
    capture stream, VAD and level meter all see the same processed samples.
    """

    factor = max(0.1, min(4.0, float(gain)))
    if abs(factor - 1.0) < 1e-4:
        return pcm
    samples = np.frombuffer(pcm, dtype=np.int16)
    if samples.size == 0:
        return pcm
    scaled = np.clip(samples.astype(np.float32) * factor, -32768.0, 32767.0)
    return scaled.astype(np.int16).tobytes()


def gain_for_sensitivity(value: int | float) -> float:
    """Map 0–100 input volume to a ±10 dB linear trim."""

    return 10.0 ** ((max(0.0, min(100.0, float(value))) - 50.0) / 100.0)


def sensitivity_label(value: int | float) -> str:
    """The dB readout, including its typographic minus sign."""

    decibels = (max(0.0, min(100.0, float(value))) - 50.0) / 5.0
    if abs(decibels) < 0.05:
        return "0 dB"
    sign = "+" if decibels > 0 else "−"
    return f"{sign}{abs(decibels):.1f} dB"


class MicCapture:
    """The room microphone, as a generator of PCM blocks.

    A four-hour service outlives a lot of hardware. A USB microphone is
    unplugged, Windows suspends the audio endpoint when the screen locks, and a
    driver can stop returning audio without reporting an error. Reopening the
    stream is the only way back from all three, and it keeps the loaded model —
    the expensive part — rather than making the operator press Listen again in
    the middle of a sermon.

    The stall watchdog covers the worst case: a ``read`` that never returns.
    Every block stamps a clock; if twenty seconds pass with no block, the stream
    is aborted from a helper thread so the outer loop can reopen it.

    PortAudio reports an input overflow when it lost samples *before* the block
    it hands back. That block is still good audio, so it is delivered and the
    event is counted in ``overflows`` instead of being thrown away.
    """

    REOPEN_S = 1.0
    MAX_REOPEN_S = 5.0
    STALL_S = 20.0
    WATCH_S = 5.0

    def __init__(self, device=None, on_state=None, on_level=None, block=None,
                 on_audio=None, gain=1.0, noise_suppression=False):
        self.device = device
        self.block = int(block or BLOCK)
        self.active_device = device
        self.error: Exception | None = None
        self.reconnects = 0
        self.overflows = 0
        self._failed = False
        self._on_state = on_state or (lambda *_: None)
        self._on_level = on_level or (lambda *_: None)
        # Passive diagnostic tap on the same blocks the listener sends. It is
        # never a second capture stream and cannot alter the audio.
        self._on_audio = on_audio
        self.gain = max(0.1, min(4.0, float(gain)))
        self.noise_suppression = bool(noise_suppression)
        self._suppressor = dsp.NoiseSuppressor(SAMPLE_RATE)
        self._stream = None
        self._last_block = 0.0

    def blocks(self, stop):
        """Yield blocks until ``stop`` is set, reopening on failure."""
        try:
            import sounddevice as sd
        except Exception as exc:  # noqa: BLE001 - surfaced through the listener
            raise RuntimeError("sounddevice is not installed") from exc

        finished = threading.Event()
        threading.Thread(
            target=self._watch, args=(finished,), name="verse-mic-watch", daemon=True
        ).start()

        delay = self.REOPEN_S
        attempts = 0
        try:
            while not stop.is_set():
                try:
                    with sd.RawInputStream(
                        samplerate=SAMPLE_RATE,
                        blocksize=self.block,
                        dtype="int16",
                        channels=1,
                        device=self.device,
                    ) as stream:
                        self._stream = stream
                        self.active_device = self.device
                        self.error = None
                        self._suppressor.reset()
                        self._last_block = time.monotonic()
                        delay = self.REOPEN_S
                        attempts = 0
                        if self._failed:
                            # Count reopens, not failed attempts: the health row
                            # says how often the session came back.
                            self.reconnects += 1
                            self._failed = False
                        self._on_state("listening", "Listening")
                        block_seq = 0
                        previous_read = 0.0
                        while not stop.is_set():
                            read_started = time.perf_counter()
                            data, overflowed = stream.read(self.block)
                            read_done = time.perf_counter()
                            self._last_block = time.monotonic()
                            if overflowed:
                                self.overflows += 1
                                if self.overflows == 1:
                                    log.warning("microphone input overflowed; audio was lost "
                                                "before a block, which is still delivered")
                            dsp_started = time.perf_counter()
                            pcm = _apply_gain(bytes(data), self.gain)
                            if self.noise_suppression:
                                pcm = self._suppressor.process(pcm)
                            level = _level(pcm)
                            dsp_done = time.perf_counter()
                            self._on_level(level)
                            if self._on_audio is not None:
                                try:
                                    self._on_audio(pcm)
                                except Exception:  # noqa: BLE001 - diagnostics never stop audio
                                    log.exception("audio diagnostic callback failed")
                            trace.record(
                                "capture_block",
                                seq=block_seq,
                                bytes=len(pcm),
                                read_ms=round((read_done - read_started) * 1000.0, 3),
                                dsp_ms=round((dsp_done - dsp_started) * 1000.0, 3),
                                gap_ms=(round((read_done - previous_read) * 1000.0, 3)
                                        if previous_read else None),
                            )
                            previous_read = read_done
                            block_seq += 1
                            yield pcm
                except GeneratorExit:
                    return
                except Exception as exc:  # noqa: BLE001 - reopen and carry on
                    if stop.is_set():
                        return
                    self.error = exc
                    self._failed = True
                    attempts += 1
                    log.warning("microphone stream lost (%s); reopening in %.0fs", exc, delay)
                    self._on_state(
                        "reconnecting",
                        "Microphone lost — reconnecting…" if attempts < 4
                        else "No microphone found — retrying…",
                    )
                    stop.wait(delay)
                    delay = min(self.MAX_REOPEN_S, delay * 2)
                finally:
                    self._stream = None
        finally:
            finished.set()

    def set_noise_suppression(self, enabled: bool) -> None:
        """Enable or bypass the suppressor without reopening the stream."""

        value = bool(enabled)
        if value == self.noise_suppression:
            return
        self.noise_suppression = value
        self._suppressor.reset()

    def abort(self) -> None:
        """Unblock a capture thread waiting in ``stream.read`` during shutdown.

        PortAudio's abort is safe to call from another thread and makes the
        pending read return immediately; without it a close can wait for the
        next audio block or for the stall watchdog.
        """

        stream = self._stream
        if stream is not None:
            try:
                stream.abort()
            except Exception:  # noqa: BLE001 - teardown must continue
                pass

    def _watch(self, finished):
        """Abort a read that never returns, so ``blocks`` can reopen the device.

        Sleeps on the ``finished`` event, so it costs nothing between checks.
        """
        while not finished.wait(self.WATCH_S):
            stream = self._stream
            if stream is None or time.monotonic() - self._last_block < self.STALL_S:
                continue
            try:
                stream.abort()
            except Exception:
                pass


# ── small helpers shared with nemo_asr ───────────────────────────────────────


@lru_cache(maxsize=1)
def _process():
    import psutil

    return psutil.Process(os.getpid())


def _rss_mb() -> float:
    try:
        return _process().memory_info().rss / 1048576
    except Exception:
        return 0.0


def input_status(device=None) -> dict:
    """Describe the selected capture path without opening a stream.

    No Windows setting is read or changed here. The report exists so an
    operator can see the device, its native rate and the format VSL asks
    PortAudio for before blaming the model for silence.
    """

    try:
        import sounddevice as sd
    except Exception as exc:  # noqa: BLE001 - reported, not hidden
        return {"ok": False, "status": "unavailable",
                "error": f"sounddevice is not installed: {exc}"}
    try:
        chosen = device if device is not None and int(device) >= 0 else None
        info = sd.query_devices(chosen, "input") if chosen is not None else sd.query_devices(kind="input")
        default = sd.query_devices(kind="input")
        return {
            "ok": True,
            "status": "available",
            "backend": "PortAudio/WASAPI via sounddevice",
            "device": chosen if chosen is not None else "system-default",
            "name": str(info.get("name") or ""),
            "defaultName": str(default.get("name") or ""),
            "nativeSampleRate": float(info.get("default_samplerate") or 0.0),
            "maxInputChannels": int(info.get("max_input_channels") or 0),
            "requestedSampleRate": SAMPLE_RATE,
            "requestedChannels": 1,
            "requestedFormat": "int16 little-endian PCM",
            "blockSamples": BLOCK,
            "blockMs": round(BLOCK / SAMPLE_RATE * 1000.0, 1),
        }
    except Exception as exc:  # noqa: BLE001 - device loss is a real state
        return {"ok": False, "status": "no-device",
                "error": _friendly_error(exc)}


def probe_input(device=None, seconds: float = 1.0) -> dict:
    """Capture briefly and report level, silence, clipping and overflows.

    This is a diagnostic, not noise suppression: the audio path is unchanged.
    A silent device is reported with a Windows-enhancement hint; VSL never
    changes the operating system's microphone settings on its own.
    """

    info = input_status(device)
    if not info.get("ok"):
        return info
    try:
        import numpy as np
        import sounddevice as sd
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "status": "unavailable", "error": str(exc)}
    chosen = device if device is not None and int(device) >= 0 else None
    frames = max(BLOCK, int(SAMPLE_RATE * max(0.2, float(seconds))))
    collected = bytearray()
    overflows = 0
    started = time.monotonic()
    try:
        with sd.RawInputStream(samplerate=SAMPLE_RATE, blocksize=BLOCK,
                               dtype="int16", channels=1, device=chosen) as stream:
            while len(collected) < frames * 2:
                data, overflowed = stream.read(BLOCK)
                collected.extend(bytes(data))
                if overflowed:
                    overflows += 1
    except Exception as exc:  # noqa: BLE001 - reported as a capture failure
        return {"ok": False, "status": "capture-error",
                "error": _friendly_error(exc), **info}
    samples = np.frombuffer(bytes(collected), dtype=np.int16)
    if samples.size == 0:
        return {"ok": False, "status": "no-audio", **info}
    peak = int(np.max(np.abs(samples.astype(np.int32))))
    rms = float(np.sqrt(np.mean(samples.astype(np.float64) ** 2)))
    clipped = int(np.count_nonzero(np.abs(samples.astype(np.int32)) >= 32767))
    duration = samples.size / float(SAMPLE_RATE)
    if peak < 30:
        status = "silence"
        hint = (
            "No signal reached PortAudio. Check Windows Settings → Privacy → "
            "Microphone and Sound → Input enhancements; LVX does not change "
            "those settings itself."
        )
    elif clipped > samples.size * 0.01:
        status = "clipping"
        hint = "Input is clipping; lower the Windows input level or move back from the microphone."
    else:
        status = "signal"
        hint = ""
    return {
        "ok": True,
        "status": status,
        "hint": hint,
        "peak": peak,
        "rms": round(rms, 2),
        "clippedSamples": clipped,
        "overflows": overflows,
        "seconds": round(duration, 3),
        "elapsedMs": round((time.monotonic() - started) * 1000.0, 1),
        **info,
    }


def _friendly_error(exc: Exception) -> str:
    text = str(exc) or exc.__class__.__name__
    lowered = text.lower()
    if "portaudio" in lowered or "no default" in lowered or ("device" in lowered and "found" in lowered):
        return "No microphone found. Plug one in, or pick another input in Settings → Transcription."
    if "model" in lowered:
        return "The speech model is missing or damaged. Restore the LVX model files."
    return text
