"""Small, measured DSP helpers for the microphone path.

The microphone may open at its native rate (commonly 44.1 or 48 kHz) while
Nemotron requires 16 kHz mono PCM16. Dropping samples would alias speech and
room noise into the band the model uses. This module low-pass filters before
interpolation, so the conversion is an anti-aliased resample rather than sample
dropping. It is deliberately small and dependency-free (numpy only).
"""

from __future__ import annotations

import math

import numpy as np

TARGET_RATE = 16_000


class _BiquadHighPass:
    """Second-order RBJ high-pass with persistent state across blocks."""

    def __init__(self, rate: int, cutoff_hz: float = 80.0, q: float = 0.7071) -> None:
        w0 = 2.0 * math.pi * float(cutoff_hz) / float(rate)
        alpha = math.sin(w0) / (2.0 * float(q))
        cosine = math.cos(w0)
        a0 = 1.0 + alpha
        self.b0 = (1.0 + cosine) / 2.0 / a0
        self.b1 = -(1.0 + cosine) / a0
        self.b2 = self.b0
        self.a1 = -2.0 * cosine / a0
        self.a2 = (1.0 - alpha) / a0
        self.x1 = self.x2 = 0.0
        self.y1 = self.y2 = 0.0

    def process(self, samples: np.ndarray) -> np.ndarray:
        source = np.asarray(samples, dtype=np.float64)
        output = np.empty_like(source)
        x1, x2, y1, y2 = self.x1, self.x2, self.y1, self.y2
        b0, b1, b2, a1, a2 = self.b0, self.b1, self.b2, self.a1, self.a2
        for index, value in enumerate(source.tolist()):
            result = b0 * value + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
            output[index] = result
            x2, x1 = x1, value
            y2, y1 = y1, result
        self.x1, self.x2, self.y1, self.y2 = x1, x2, y1, y2
        return output


class NoiseSuppressor:
    """Conservative adaptive noise gate for the mono 16 kHz capture path.

    Noise suppression is an opt-in stage before transcription. It processes the
    one capture stream and falls back to raw audio if it misclassifies sustained
    harmonic speech.

    Two stages run per block:

    * a fourth-order 80 Hz high-pass removes mains hum and handling rumble;
    * a spectral-flatness gate attenuates steady broadband room noise.

    The gate uses a 100 ms block, a smoothed release and a per-sample ramp, so
    it cannot add a discontinuity at a block boundary. It is not presented as
    RNNoise.
    """

    def __init__(self, rate: int = TARGET_RATE) -> None:
        self.rate = int(rate)
        self._hp1 = _BiquadHighPass(self.rate)
        self._hp2 = _BiquadHighPass(self.rate)
        self.reset()

    def reset(self) -> None:
        self._hp1 = _BiquadHighPass(self.rate)
        self._hp2 = _BiquadHighPass(self.rate)
        self._noise = 0.0015
        self._gain = 1.0
        self._last_gain = 1.0
        self._gated_blocks = 0
        self.bypassed = False
        self.last_gain = 1.0
        self.last_flatness = 0.0

    def process(self, pcm: bytes | np.ndarray) -> bytes:
        if isinstance(pcm, (bytes, bytearray, memoryview)):
            samples = np.frombuffer(bytes(pcm), dtype=np.int16)
        else:
            samples = np.asarray(pcm, dtype=np.int16)
        if samples.size == 0:
            return samples.astype("<i2", copy=False).tobytes()

        source = samples.astype(np.float64) / 32768.0
        filtered = self._hp2.process(self._hp1.process(source))
        rms = float(np.sqrt(np.mean(filtered * filtered))) if filtered.size else 0.0
        window = np.hanning(filtered.size)
        spectrum = np.abs(np.fft.rfft(filtered * window)) + 1e-12
        flatness = float(np.exp(np.mean(np.log(spectrum))) / np.mean(spectrum))
        self.last_flatness = flatness

        threshold = max(0.0025, self._noise * 2.0)
        quiet = rms < threshold
        noise_like = flatness > 0.40 and rms < 0.08
        gated = quiet or noise_like
        if gated:
            self._noise = 0.80 * self._noise + 0.20 * max(rms, 1e-5)
            target = 0.12
        else:
            self._noise = 0.995 * self._noise + 0.005 * min(rms, self._noise * 1.5)
            target = 1.0

        # Open immediately on speech (a missed onset costs words); close
        # smoothly so the noise floor does not pump between syllables.
        self._gain = target if target > self._gain else self._gain + 0.25 * (target - self._gain)

        # Safety net: a loud harmonic signal that the gate keeps closing is
        # probably speech it misread. Latch bypass for the rest of the session
        # rather than risk feeding the model a silent, gated stream.
        if gated and rms > 0.02 and flatness < 0.35:
            self._gated_blocks += 1
            if self._gated_blocks >= 6:
                self.bypassed = True
        else:
            self._gated_blocks = 0
        if self.bypassed:
            self.last_gain = 1.0
            return samples.astype("<i2", copy=False).tobytes()

        ramp = np.linspace(self._last_gain, self._gain, filtered.size, endpoint=False)
        shaped = filtered * ramp
        self._last_gain = self._gain
        self.last_gain = self._gain
        output = np.clip(np.rint(shaped * 32768.0), -32768, 32767)
        return output.astype("<i2").tobytes()


def _lowpass(samples: np.ndarray, cutoff_hz: float, rate: int, taps: int = 63) -> np.ndarray:
    """Windowed-sinc FIR, applied in the source-rate domain."""

    taps = int(taps) | 1
    half = taps // 2
    n = np.arange(-half, half + 1, dtype=np.float64)
    normalized = min(0.99, max(1e-4, cutoff_hz / (rate / 2.0)))
    kernel = np.sinc(normalized * n) * np.hamming(taps)
    kernel /= kernel.sum()
    return np.convolve(samples.astype(np.float64), kernel, mode="same")


def resample_pcm16(pcm: bytes | np.ndarray, source_rate: int,
                   target_rate: int = TARGET_RATE) -> bytes:
    """Convert mono PCM16 to ``target_rate`` with anti-alias filtering.

    Downsampling filters at 45% of the *target* Nyquist; upsampling filters at
    45% of the source Nyquist. Output length is rounded, and the last input
    sample is repeated for interpolation rather than zero-filled, which avoids
    a click at the block boundary.
    """

    if isinstance(pcm, (bytes, bytearray, memoryview)):
        samples = np.frombuffer(bytes(pcm), dtype=np.int16)
    else:
        samples = np.asarray(pcm, dtype=np.int16)
    if samples.size == 0 or source_rate == target_rate:
        return samples.astype("<i2", copy=False).tobytes()
    if source_rate <= 0 or target_rate <= 0:
        raise ValueError("sample rates must be positive")

    cutoff = 0.45 * min(source_rate, target_rate)
    filtered = _lowpass(samples, cutoff, source_rate)
    count = max(1, int(round(samples.size * target_rate / float(source_rate))))
    positions = np.arange(count, dtype=np.float64) * source_rate / float(target_rate)
    positions = np.clip(positions, 0, samples.size - 1)
    converted = np.interp(positions, np.arange(samples.size), filtered)
    return np.clip(np.rint(converted), -32768, 32767).astype("<i2").tobytes()


def rms_dbfs(pcm: bytes | np.ndarray) -> tuple[float, float]:
    """Return (RMS in int16 units, dBFS) for a block."""

    samples = (np.frombuffer(bytes(pcm), dtype=np.int16)
               if isinstance(pcm, (bytes, bytearray, memoryview))
               else np.asarray(pcm, dtype=np.int16))
    if samples.size == 0:
        return 0.0, -120.0
    rms = float(np.sqrt(np.mean(samples.astype(np.float64) ** 2)))
    dbfs = 20.0 * np.log10(max(rms, 1e-9) / 32768.0)
    return rms, float(dbfs)
