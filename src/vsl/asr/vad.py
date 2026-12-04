"""Energy VAD and segment diagnostics for the live microphone.

VSL uses a local energy VAD with RMS speech start, natural endpoints, forced
maximum segments and a pre-DSP RMS. The thresholds, frame size and timings are
the measured VSL values; they are not borrowed from another application.

Crucially, this VAD **does not finalize utterances and does not gate audio**.
Nemotron's continuous stream and its own endpoint/completed events remain the
authority for transcript boundaries. The VAD supplies speech state, pre-roll
measurement, segment timing and diagnostics only.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from collections import deque
import numpy as np

SAMPLE_RATE = 16_000


@dataclass
class VADConfig:
    frame_ms: int = 20
    onset_factor: float = 3.0          # VSL's existing VOICE_NOISE
    absolute_floor: float = 170.0      # VSL's existing VOICE_FLOOR
    silence_ms: int = 700              # natural-endpoint observation window
    pre_roll_ms: int = 300
    max_segment_ms: int = 15_000
    floor_alpha: float = 0.05
    initial_floor: float = 60.0

    @property
    def frame_samples(self) -> int:
        return max(1, int(SAMPLE_RATE * self.frame_ms / 1000))


@dataclass
class VADEvent:
    kind: str
    t: float
    rms: float
    threshold: float
    segment_ms: float
    pre_roll_ms: float = 0.0
    index: int = 0

    def as_dict(self) -> dict:
        return {
            "kind": self.kind,
            "t": round(self.t, 4),
            "rms": round(self.rms, 2),
            "threshold": round(self.threshold, 2),
            "segmentMs": round(self.segment_ms, 1),
            "preRollMs": round(self.pre_roll_ms, 1),
            "index": self.index,
        }


class EnergyVAD:
    """Frame-wise RMS VAD with adaptive floor and pre-roll.

    Frames are 20 ms. ``process`` accepts arbitrary PCM16 blocks and buffers a
    partial frame, so a 100 ms capture block is analysed as five frames without
    losing alignment.
    """

    def __init__(self, config: VADConfig | None = None, clock=None) -> None:
        import time

        self.config = config or VADConfig()
        self._clock = clock or time.monotonic
        self._buffer = bytearray()
        self._frame_index = 0
        self._noise_floor = float(self.config.initial_floor)
        self._active = False
        self._segment_samples = 0
        self._silence_samples = 0
        self._last_voice_at = 0.0
        self._segment_started_at = 0.0
        self._max_emitted = False
        self._pre_roll: deque[bytes] = deque(
            maxlen=max(1, int(self.config.pre_roll_ms / self.config.frame_ms))
        )
        self.events: list[dict] = []
        self.frames = 0
        self.speech_frames = 0
        self.segments = 0
        self.max_segments = 0
        self.last_rms = 0.0
        self.last_threshold = self._threshold()

    # ------------------------------------------------------------------ state

    @property
    def active(self) -> bool:
        return self._active

    @property
    def noise_floor(self) -> float:
        return float(self._noise_floor)

    @property
    def segment_ms(self) -> float:
        return self._segment_samples / SAMPLE_RATE * 1000.0

    def _threshold(self) -> float:
        return max(float(self.config.absolute_floor),
                   float(self._noise_floor) * float(self.config.onset_factor))

    # ---------------------------------------------------------------- process

    def process(self, pcm: bytes) -> list[VADEvent]:
        self._buffer.extend(pcm)
        size = self.config.frame_samples * 2
        emitted: list[VADEvent] = []
        while len(self._buffer) >= size:
            frame = bytes(self._buffer[:size])
            del self._buffer[:size]
            emitted.extend(self._frame(frame))
        return emitted

    def _frame(self, frame: bytes) -> list[VADEvent]:
        samples = np.frombuffer(frame, dtype=np.int16)
        if samples.size == 0:
            return []
        rms = float(np.sqrt(np.mean(samples.astype(np.float64) ** 2)))
        self.frames += 1
        self._frame_index += 1
        self.last_rms = rms
        threshold = self._threshold()
        self.last_threshold = threshold
        now = self._clock()
        out: list[VADEvent] = []

        if rms >= threshold:
            self.speech_frames += 1
            self._silence_samples = 0
            self._last_voice_at = now
            if not self._active:
                self._active = True
                self._segment_started_at = now
                self._segment_samples = 0
                self._max_emitted = False
                self.segments += 1
                out.append(self._event("speech_start", now, rms, threshold, 0.0,
                                       pre_roll=len(self._pre_roll) * self.config.frame_ms))
            self._segment_samples += samples.size
            if not self._max_emitted and self.segment_ms >= self.config.max_segment_ms:
                self._max_emitted = True
                self.max_segments += 1
                # Diagnostic only: Nemotron is still receiving the same stream.
                out.append(self._event("max_segment", now, rms, threshold,
                                       self.segment_ms))
        else:
            if self._active:
                self._silence_samples += samples.size
                self._segment_samples += samples.size
                silence_ms = self._silence_samples / SAMPLE_RATE * 1000.0
                if silence_ms >= self.config.silence_ms:
                    self._active = False
                    out.append(self._event("endpoint", now, rms, threshold,
                                           self.segment_ms))
                    self._segment_samples = 0
                    self._silence_samples = 0
            else:
                # Track the quiet floor only while nobody is speaking. A slow
                # EMA ignores a door slam but follows a noisy room.
                self._noise_floor = (
                    (1.0 - self.config.floor_alpha) * self._noise_floor
                    + self.config.floor_alpha * rms
                )
        self._pre_roll.append(frame)
        for event in out:
            self.events.append(event.as_dict())
            if len(self.events) > 200:
                del self.events[:100]
        return out

    def _event(self, kind: str, now: float, rms: float, threshold: float,
               segment_ms: float, pre_roll: float = 0.0) -> VADEvent:
        return VADEvent(kind, now, rms, threshold, segment_ms, pre_roll,
                        self._frame_index)

    def reset(self) -> None:
        self.__init__(self.config, self._clock)

    def summary(self) -> dict:
        return {
            "scheme": "energy-rms (VSL local energy VAD)",
            "frameMs": self.config.frame_ms,
            "onsetFactor": self.config.onset_factor,
            "absoluteFloor": self.config.absolute_floor,
            "silenceMs": self.config.silence_ms,
            "preRollMs": self.config.pre_roll_ms,
            "maxSegmentMs": self.config.max_segment_ms,
            "frames": self.frames,
            "speechFrames": self.speech_frames,
            "segments": self.segments,
            "maxSegments": self.max_segments,
            "noiseFloor": round(self._noise_floor, 2),
            "threshold": round(self._threshold(), 2),
            "lastRms": round(self.last_rms, 2),
            "active": self._active,
            "events": list(self.events[-40:]),
        }
