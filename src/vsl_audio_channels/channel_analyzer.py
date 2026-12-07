"""Independent per-channel signal analysis.

All measurements are computed on the processing-worker thread (never in the
real-time capture callback) and published through a thread-safe snapshot
interface: :meth:`ChannelAnalyzer.get_metrics` can be called from any number
of GUI/monitor threads without blocking capture.

Measurements per channel:

* RMS and peak of the most recent block (linear + dBFS);
* a smoothed display level (exponential moving average) used for meters;
* activity detection with hysteresis and a hold time, so ordinary
  low-volume speech between words is not classified as inactive/silent;
* sustained-silence detection (below the silence threshold for a configured
  duration, not instantaneously);
* clipping detection (fraction of samples at or above the clip threshold).

The analyzer deliberately does NOT attempt to identify the lead speaker by
comparing channel volumes: identifying the main microphone is an
operator-driven testing task (see the channel-testing facility).
"""
from __future__ import annotations

import threading
from typing import Any, Dict, List, Optional

import numpy as np

from .configuration import ChannelRouterConfig
from .models import AudioBlock, ChannelMetrics, DB_FLOOR, _to_db

__all__ = ["ChannelAnalyzer"]

#: Correlation at which a channel is flagged as a copy of a lower channel,
#: and below which the flag clears again (hysteresis).
_COPY_SET = 0.999
_COPY_CLEAR = 0.99


class _ChannelState:
    __slots__ = (
        "index",
        "rms",
        "peak",
        "level_sq",
        "active",
        "active_until",
        "silent_since",
        "silent",
        "clip_count",
        "blocks",
        "last_update",
        "clipping",
        "duplicate_of",
    )

    def __init__(self, index: int) -> None:
        self.index = index
        self.rms = 0.0
        self.peak = 0.0
        self.level_sq = 0.0
        self.active = False
        self.active_until = 0.0
        self.silent_since: Optional[float] = None
        self.silent = True
        self.clip_count = 0
        self.blocks = 0
        self.last_update = 0.0
        self.clipping = False
        self.duplicate_of: Optional[int] = None

    def metrics(self) -> ChannelMetrics:
        level = float(np.sqrt(self.level_sq)) if self.level_sq > 0 else 0.0
        return ChannelMetrics(
            index=self.index,
            number=self.index + 1,
            rms=self.rms,
            peak=self.peak,
            rms_db=_to_db(self.rms),
            peak_db=_to_db(self.peak),
            level_db=_to_db(level),
            active=self.active,
            silent=self.silent,
            clipping=self.clipping,
            clip_count=self.clip_count,
            blocks_analyzed=self.blocks,
            last_update=self.last_update,
            available=True,
            duplicate_of=self.duplicate_of,
        )


class ChannelAnalyzer:
    """Analyzes every channel of every captured block independently."""

    def __init__(self, channels: int, config: Optional[ChannelRouterConfig] = None):
        if channels < 1:
            raise ValueError("channels must be >= 1")
        cfg = config or ChannelRouterConfig()
        self.channels = int(channels)
        self.activity_threshold_db = float(cfg.activity_threshold_db)
        self.silence_threshold_db = float(cfg.silence_threshold_db)
        self.activity_hold_s = float(cfg.activity_hold_s)
        self.silence_duration_s = float(cfg.silence_duration_s)
        self.clip_threshold = float(cfg.clip_threshold)
        self.alpha = float(cfg.analyzer_smoothing)
        self._states = [_ChannelState(i) for i in range(self.channels)]
        self._lock = threading.Lock()

    # ------------------------------------------------------------------
    def update(self, block: AudioBlock) -> None:
        """Analyze one multichannel block (worker thread only).

        Vectorized per channel: cost is O(frames * channels), executed
        outside the real-time callback.
        """
        if block.channels != self.channels:
            raise ValueError(
                f"block has {block.channels} channels, analyzer configured "
                f"for {self.channels}"
            )
        samples = block.samples
        n = block.frame_count
        t = block.timestamp
        activity_linear = 10.0 ** (self.activity_threshold_db / 20.0)
        silence_linear = 10.0 ** (self.silence_threshold_db / 20.0)
        copies = self._copied_channels(samples, silence_linear) if n else {}

        for state in self._states:
            mono = samples[:, state.index]
            if n:
                rms = float(np.sqrt(np.mean(np.square(mono, dtype=np.float64))))
                peak = float(np.max(np.abs(mono)))
                clip_fraction = float(
                    np.mean(np.abs(mono) >= self.clip_threshold)
                )
            else:  # pragma: no cover - zero-frame blocks are not produced
                rms = 0.0
                peak = 0.0
                clip_fraction = 0.0

            # State mutations happen under the lock so concurrent
            # get_metrics() readers always see a consistent snapshot.
            with self._lock:
                prev_level_sq = state.level_sq
                level_sq = rms * rms
                state.level_sq = (
                    self.alpha * level_sq + (1.0 - self.alpha) * prev_level_sq
                )
                state.rms = rms
                state.peak = peak
                state.blocks += 1
                state.last_update = block.wall_time
                state.clipping = clip_fraction > 0.0
                if state.clipping:
                    state.clip_count += 1
                if state.index in copies:
                    match, best = copies[state.index]
                    # Hysteresis: set at 0.999, clear only below 0.99, and
                    # keep the verdict through blocks without signal.
                    if match is not None:
                        state.duplicate_of = match
                    elif best < _COPY_CLEAR:
                        state.duplicate_of = None

                # --- activity with hysteresis + hold ----------------------
                if rms >= activity_linear:
                    state.active = True
                    state.active_until = t + self.activity_hold_s
                    state.silent_since = None
                    state.silent = False
                else:
                    if state.active and t >= state.active_until:
                        state.active = False
                    # sustained-silence bookkeeping (independent of activity)
                    if rms < silence_linear:
                        if state.silent_since is None:
                            state.silent_since = t
                        state.silent = (
                            t - state.silent_since
                        ) >= self.silence_duration_s
                    else:
                        state.silent_since = None
                        state.silent = False

    # ------------------------------------------------------------------
    @staticmethod
    def _copied_channels(samples: np.ndarray, floor: float) -> Dict[int, tuple]:
        """Channels whose waveform repeats a lower channel's in this block.

        Separate microphones never reach a 0.999 correlation, not even two
        capsules of one array.  Channels made from one signal do: the
        Windows shared audio engine copies its mixed mono into every channel
        of a multichannel endpoint, and a summed mixer bus does the same.
        Only channels with signal above ``floor`` get a verdict:
        ``{index: (lower_index_or_None, best_correlation)}``.  Cost is one
        small Gram matrix per block (k x k for k live channels), computed in
        float32 after centring each channel (so a DC offset cannot cancel the
        signal); measured within 3e-7 of a float64 computation.
        """
        if samples.ndim != 2 or samples.shape[1] < 2:
            return {}
        power = np.einsum("ij,ij->j", samples, samples) / samples.shape[0]
        live = np.flatnonzero(power >= floor * floor)
        if live.size < 2:
            return {}
        block = samples[:, live]            # a copy (fancy indexing)
        block -= block.mean(axis=0, dtype=np.float64).astype(block.dtype)
        gram = (block.T @ block).astype(np.float64)
        norms = np.sqrt(np.diag(gram))
        norms[norms == 0.0] = np.inf
        corr = gram / np.outer(norms, norms)
        verdicts: Dict[int, tuple] = {int(live[0]): (None, 0.0)}
        for pos in range(1, live.size):
            lower = corr[pos, :pos]
            best_pos = int(np.argmax(lower))
            best = float(lower[best_pos])
            match = int(live[best_pos]) if best >= _COPY_SET else None
            verdicts[int(live[pos])] = (match, best)
        return verdicts

    # ------------------------------------------------------------------
    def get_metrics(self) -> Dict[int, ChannelMetrics]:
        """Thread-safe snapshot of all channel metrics (never blocks audio)."""
        with self._lock:
            return {s.index: s.metrics() for s in self._states}

    def get_channel_metrics(self, index: int) -> ChannelMetrics:
        if index < 0 or index >= self.channels:
            raise IndexError(f"channel index {index} out of range")
        with self._lock:
            return self._states[index].metrics()

    def reset(self) -> None:
        with self._lock:
            self._states = [_ChannelState(i) for i in range(self.channels)]

    # ------------------------------------------------------------------
    def __enter__(self) -> "ChannelAnalyzer":
        return self

    def __exit__(self, *exc) -> None:
        self.reset()
