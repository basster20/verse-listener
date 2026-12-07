"""Isolated-channel audio monitoring (listening to one channel while testing).

The operator can hear the audio of the channel currently under test through
a computer output device (headphones strongly recommended to avoid feedback).

Design points required by the brief and honoured here:

* monitoring uses an *output* stream only — no additional hardware input
  capture stream is ever opened;
* isolated-channel data is fed through a preallocated float32 ring buffer
  from the processing worker thread, never from the capture callback;
* the output callback copies at most two contiguous slices out of the ring
  straight into PortAudio's buffer and zero-fills on underrun — no per-sample
  Python work, no allocation, no blocking beyond a short copy under the lock;
* ``stop()`` never holds the buffer lock while stopping the stream:
  ``stream.stop()`` waits for an in-flight callback, and that callback needs
  the lock (the classic PortAudio deadlock ``capture.py`` also avoids);
* monitoring failures (device errors, disconnections) are caught and turned
  into monitor state + diagnostics; they NEVER terminate input capture and
  never affect ASR routing;
* monitoring is disabled by default;
* a feedback guard warns when the selected output device is also an input
  (speakers + live microphones = howling risk).

Monitoring is coupled to the channel-testing facility (see
``AudioChannelService``): one test channel at a time, one monitor at a time.
"""
from __future__ import annotations

import threading
from typing import Any, Callable, Dict, Optional

import numpy as np

from .exceptions import MonitoringError
from .models import DeviceInfo

__all__ = ["IsolatedChannelMonitor", "MonitorState"]

import enum


class MonitorState(enum.Enum):
    IDLE = "idle"
    RUNNING = "running"
    ERROR = "error"
    STOPPED = "stopped"


def _default_output_stream_factory(device, samplerate, channels, dtype, callback):
    """Open a real SoundDevice OutputStream for monitoring."""
    import sounddevice

    return sounddevice.OutputStream(
        device=device,
        channels=channels,
        samplerate=samplerate,
        dtype=dtype,
        callback=callback,
    )


class _RingBuffer:
    """Fixed-capacity float32 FIFO.  Not thread-safe: the caller holds a lock."""

    __slots__ = ("_data", "_read", "_size")

    def __init__(self, capacity: int) -> None:
        self._data = np.zeros(max(1, int(capacity)), dtype=np.float32)
        self._read = 0
        self._size = 0

    @property
    def capacity(self) -> int:
        return self._data.size

    def __len__(self) -> int:
        return self._size

    def clear(self) -> None:
        self._read = 0
        self._size = 0

    def write(self, samples: np.ndarray) -> int:
        """Append samples, discarding the oldest on overflow; returns frames dropped."""
        cap = self._data.size
        n = samples.size
        dropped = 0
        if n >= cap:
            # Only the newest `cap` samples can survive.
            dropped = self._size + n - cap
            self._data[:] = samples[n - cap:]
            self._read = 0
            self._size = cap
            return dropped
        overflow = self._size + n - cap
        if overflow > 0:
            self._read = (self._read + overflow) % cap
            self._size -= overflow
            dropped = overflow
        start = (self._read + self._size) % cap
        first = min(n, cap - start)
        self._data[start:start + first] = samples[:first]
        if first < n:
            self._data[:n - first] = samples[first:]
        self._size += n
        return dropped

    def read_into(self, out: np.ndarray) -> int:
        """Copy up to ``out.size`` oldest samples into ``out``; returns count."""
        cap = self._data.size
        n = min(out.size, self._size)
        first = min(n, cap - self._read)
        out[:first] = self._data[self._read:self._read + first]
        if first < n:
            out[first:n] = self._data[:n - first]
        self._read = (self._read + n) % cap
        self._size -= n
        return n


class IsolatedChannelMonitor:
    """Bounded-buffer isolated playback of one channel under test.

    Parameters
    ----------
    buffer_seconds:
        Playback buffer depth (bounded memory: rate * buffer_seconds
        float32 samples).
    output_factory:
        Callable ``(device, samplerate, channels, dtype, callback) -> stream``
        creating the output stream; injectable for automated testing.
    """

    def __init__(
        self,
        buffer_seconds: float = 2.0,
        output_factory: Optional[Callable] = None,
    ) -> None:
        self._factory = output_factory or _default_output_stream_factory
        self._buffer_seconds = float(buffer_seconds)
        self._lock = threading.Lock()
        self._buf = _RingBuffer(1)
        self._capacity = 0
        self._sample_rate = 0
        self._stream: Optional[Any] = None
        self._device: Optional[int] = None
        self._state = MonitorState.IDLE
        self._channel: Optional[int] = None
        self._last_error: Optional[str] = None
        self._stop_requested = threading.Event()
        # stats (all guarded by _lock; updated cheaply)
        self.fed_frames = 0
        self.dropped_frames = 0
        self.played_frames = 0
        self.underruns = 0
        self.errors = 0

    # ------------------------------------------------------------------
    @property
    def state(self) -> MonitorState:
        return self._state

    @property
    def is_running(self) -> bool:
        return self._state == MonitorState.RUNNING

    @property
    def channel(self) -> Optional[int]:
        return self._channel

    @property
    def last_error(self) -> Optional[str]:
        return self._last_error

    # ------------------------------------------------------------------
    def start(
        self,
        sample_rate: int,
        channel: Optional[int] = None,
        device: Optional[int] = None,
        feedback_guard: bool = True,
        device_is_input: bool = False,
    ) -> None:
        """Open the monitoring output stream.

        Raises :class:`MonitoringError` on failure; never touches input
        capture.
        """
        with self._lock:
            if self._state == MonitorState.RUNNING:
                return
            self._last_error = None
            self._stop_requested.clear()
            self._channel = channel
            self._device = device
            self._sample_rate = int(sample_rate)
            self._capacity = max(1, int(self._sample_rate * self._buffer_seconds))
            self._buf = _RingBuffer(self._capacity)
            try:
                self._stream = self._factory(
                    device, self._sample_rate, 1, "float32", self._on_output
                )
                self._stream.start()
            except Exception as exc:
                self._stream = None
                self._state = MonitorState.ERROR
                self._last_error = f"failed to open output stream: {exc}"
                self.errors += 1
                raise MonitoringError(
                    self._last_error,
                    details={"device": device, "samplerate": sample_rate},
                ) from exc
            self._state = MonitorState.RUNNING
            if feedback_guard and device_is_input:
                self._last_error = (
                    "warning: monitoring through a device that also captures "
                    "input; use headphones to avoid acoustic feedback"
                )

    def stop(self) -> None:
        """Stop monitoring and release the output stream (idempotent)."""
        # The flag is set first: an in-flight callback then zero-fills without
        # touching the buffer.  The stream is stopped OUTSIDE the lock because
        # stream.stop() blocks until that callback returns.
        self._stop_requested.set()
        with self._lock:
            stream, self._stream = self._stream, None
            self._buf.clear()
            if self._state == MonitorState.RUNNING:
                self._state = MonitorState.STOPPED
        if stream is not None:
            try:
                stream.stop()
            except Exception:
                pass
            try:
                stream.close()
            except Exception:
                pass

    # ------------------------------------------------------------------
    # Data path (processing worker thread)
    # ------------------------------------------------------------------
    def feed(self, mono: np.ndarray, sample_rate: int) -> None:
        """Feed isolated-channel audio into the bounded playback buffer.

        Called from the processing worker (never the capture callback).
        Drops the oldest buffered audio on overflow (keeps monitoring
        latency bounded) and counts the dropped frames.  Never raises.
        """
        if self._state != MonitorState.RUNNING or self._stop_requested.is_set():
            return
        if sample_rate != self._sample_rate:
            # Rate changed underneath (capture restart); ignore safely.
            return
        if mono.size == 0:
            return
        samples = np.asarray(mono, dtype=np.float32).ravel()
        with self._lock:
            if self._state != MonitorState.RUNNING:
                return
            self.dropped_frames += self._buf.write(samples)
            self.fed_frames += int(samples.size)

    # ------------------------------------------------------------------
    # Output callback (PortAudio output thread)
    # ------------------------------------------------------------------
    def _on_output(self, outdata, frames: int, time_info, status) -> None:
        """Fill the output buffer from the bounded playback queue.

        Never raises (PortAudio requirement) and never blocks: on underrun
        it emits silence and counts the event.  Errors set a flag that the
        owning worker observes and stops the stream safely.
        """
        try:
            if self._stop_requested.is_set():
                outdata.fill(0)
                return
            # Mono output: column 0 of PortAudio's (frames, 1) buffer is a
            # writable view, filled in place.
            view = outdata[:, 0] if getattr(outdata, "ndim", 1) == 2 else outdata
            with self._lock:
                got = self._buf.read_into(view)
                self.played_frames += got
                if got < frames:
                    self.underruns += 1
            if got < frames:
                view[got:] = 0.0
        except Exception as exc:
            # Never let an exception escape into PortAudio.  Record and
            # request an orderly stop from the owning thread.
            with self._lock:
                self.errors += 1
                self._last_error = f"output callback failed: {exc}"
                self._stop_requested.set()
            try:
                outdata.fill(0)
            except Exception:
                pass

    # ------------------------------------------------------------------
    def check_health(self) -> None:
        """Called by the owning worker loop: stops the stream if the output
        callback requested an abort.  Never raises."""
        if self._state == MonitorState.RUNNING and self._stop_requested.is_set():
            self.stop()
            self._state = MonitorState.ERROR

    def diagnostics(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "state": self._state.value,
                "channel": self._channel,
                "device": self._device,
                "sample_rate": self._sample_rate,
                "buffer_frames": len(self._buf),
                "buffer_capacity": self._capacity,
                "fed_frames": self.fed_frames,
                "played_frames": self.played_frames,
                "dropped_frames": self.dropped_frames,
                "underruns": self.underruns,
                "errors": self.errors,
                "last_error": self._last_error,
            }
