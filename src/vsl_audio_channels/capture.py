"""Multichannel audio capture built on SoundDevice.

Architecture
------------
ONE physical audio interface = ONE managed input capture stream.  The full
multichannel input is captured and handed to a single processing worker
thread through a *bounded* queue; individual channels are extracted
downstream, never mixed before extraction.

Real-time discipline in the PortAudio callback:

* the incoming buffer is copied once and enqueued (non-blocking);
* on a full queue the block is dropped and counted (never blocks, never
  grows memory);
* no logging, no allocation-heavy NumPy work, no resampling and no ASR
  processing happen in the callback;
* the callback takes only the short-lived data lock, never the lifecycle
  lock, and never blocks on a lock, an enqueue or a listener.

Locking protocol (deadlock-free by construction)
------------------------------------------------
``_stream_lock`` (reentrant) serialises lifecycle operations -- ``start`` /
``stop`` / ``restart`` -- and guards ``_stream`` and ``_closed``.  It is
NEVER acquired by the audio callback.

``_data_lock`` guards the callback-side state, counters, timestamps and
statistics.  It is only ever held for short, bounded, non-blocking critical
sections.

The one rule that makes the protocol safe: ``_data_lock`` is NEVER held
across ``stream.stop()`` / ``stream.close()``.  Those calls block until an
in-flight PortAudio callback returns, and the callback must always be able
to acquire ``_data_lock`` in order to finish.  (Holding a lock the callback
needs while waiting for the callback is the classic PortAudio deadlock;
it is regression-tested in ``tests/test_regressions.py``.)

Lock order: ``_stream_lock`` -> ``_data_lock`` (never the reverse).

Sample-accurate timestamps: the first callback of every capture "epoch"
records a monotonic base time; every block's timestamp is
``t0 + frames_before_block / sample_rate``.  The epoch counter increments on
stream restart (reconnection), which lets downstream consumers distinguish
audio before and after a capture interruption.

No hard real-time guarantees are claimed: Python + PortAudio callbacks give
best-effort timing; the bounded queue and explicit drop accounting are the
safety net.  See README (Threading and buffering) for details.
"""
from __future__ import annotations

import enum
import queue
import threading
import time
from typing import Any, Callable, Dict, Optional

import numpy as np

from .exceptions import CaptureError
from .models import AudioBlock

__all__ = ["MultichannelCapture", "CaptureStats", "CaptureStopped", "CaptureState"]


class CaptureState(enum.Enum):
    CREATED = "created"
    RUNNING = "running"
    STOPPED = "stopped"
    ERROR = "error"


class CaptureStopped(CaptureError):
    """Raised by :meth:`MultichannelCapture.get_block` when capture stopped."""


class CaptureStats:
    """Mutable, lock-protected capture statistics."""

    def __init__(self) -> None:
        self.frames: int = 0
        self.blocks: int = 0
        self.dropped_frames: int = 0
        self.dropped_blocks: int = 0
        self.overflows: int = 0          # PortAudio input overflows
        self.callback_errors: int = 0
        self.callback_duration_total: float = 0.0
        self.callback_duration_max: float = 0.0
        self.callback_count: int = 0
        self.last_block_monotonic: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        avg = (
            self.callback_duration_total / self.callback_count
            if self.callback_count
            else 0.0
        )
        return {
            "frames": self.frames,
            "blocks": self.blocks,
            "dropped_frames": self.dropped_frames,
            "dropped_blocks": self.dropped_blocks,
            "overflows": self.overflows,
            "callback_errors": self.callback_errors,
            "callback_duration_avg_s": avg,
            "callback_duration_max_s": self.callback_duration_max,
            "last_block_age_s": (
                max(0.0, time.monotonic() - self.last_block_monotonic)
                if self.last_block_monotonic
                else None
            ),
        }


_SENTINEL = None  # queue item signalling orderly shutdown


def _default_stream_factory(device, channels, samplerate, blocksize, dtype, callback):
    """Open a real SoundDevice InputStream."""
    import sounddevice

    return sounddevice.InputStream(
        device=device,
        channels=channels,
        samplerate=samplerate,
        blocksize=blocksize,
        dtype=dtype,
        callback=callback,
    )


class MultichannelCapture:
    """One managed multichannel input stream with a bounded hand-off queue.

    Parameters
    ----------
    device_index, samplerate, channels, dtype, blocksize:
        Stream parameters (validated beforehand by :mod:`devices`).
    queue_blocks:
        Bounded queue capacity in blocks.  When full, new blocks are dropped
        and counted; memory usage stays strictly bounded.
    stream_factory:
        Callable creating the stream object (must expose ``start``/``stop``/
        ``close`` and invoke ``callback(indata, frames, time_info, status)``
        from the audio thread).  Injected by tests; defaults to
        ``sounddevice.InputStream``.
    max_callback_errors:
        Number of consecutive callback failures before the capture is marked
        ERROR (and the worker attempts reconnection).
    on_state_change:
        Optional listener invoked as ``on_state_change(state, error)`` on
        every state transition.  It is called OUTSIDE the data lock; keep it
        fast, never block in it, and never call capture lifecycle methods
        from another thread inside it.  Listener exceptions are swallowed.
    """

    def __init__(
        self,
        device_index: Optional[int],
        samplerate: int,
        channels: int,
        dtype: str = "float32",
        blocksize: int = 1024,
        queue_blocks: int = 32,
        stream_factory: Optional[Callable] = None,
        max_callback_errors: int = 8,
        on_state_change: Optional[Callable[[CaptureState, Optional[str]], None]] = None,
    ) -> None:
        if channels < 1:
            raise ValueError("channels must be >= 1")
        if samplerate <= 0:
            raise ValueError("samplerate must be positive")
        if queue_blocks < 1:
            # queue.Queue treats maxsize<=0 as UNBOUNDED; refuse it so the
            # "memory stays strictly bounded" guarantee holds.
            raise ValueError("queue_blocks must be >= 1")
        self.device_index = device_index
        self.samplerate = int(samplerate)
        self.channels = int(channels)
        self.dtype = dtype
        self.blocksize = int(blocksize)
        self._queue: "queue.Queue[Optional[AudioBlock]]" = queue.Queue(maxsize=queue_blocks)
        self._factory = stream_factory or _default_stream_factory
        self._max_callback_errors = max(1, int(max_callback_errors))
        self._on_state_change = on_state_change

        # Locking protocol: see the module docstring.
        self._stream_lock = threading.RLock()   # lifecycle only (never the callback)
        self._data_lock = threading.Lock()      # callback-side state and stats
        self._stream: Optional[Any] = None
        self._state = CaptureState.CREATED
        self._closed = False
        self._consecutive_errors = 0
        self._last_error: Optional[str] = None
        self._epoch = 0            # increments on every (re)start
        self._frames = 0           # frames since epoch start (for timestamps)
        self._t0: Optional[float] = None
        self._sequence = 0
        self.stats = CaptureStats()

    # ------------------------------------------------------------------
    # State helpers
    # ------------------------------------------------------------------
    @property
    def state(self) -> CaptureState:
        return self._state

    @property
    def epoch(self) -> int:
        return self._epoch

    @property
    def last_error(self) -> Optional[str]:
        return self._last_error

    def queue_depth(self) -> int:
        return self._queue.qsize()

    def _set_state_locked(
        self, state: CaptureState, error: Optional[str] = None
    ) -> Optional[tuple]:
        """Update state/last_error (caller holds ``_data_lock``).

        Returns ``(previous, state, error)`` when the state actually changed
        (i.e. a listener notification is due), else ``None``.
        """
        previous = self._state
        self._state = state
        if error is not None:
            self._last_error = error
        if previous == state:
            return None
        return (previous, state, error)

    def _fire_state_change(
        self, transition: Optional[tuple]
    ) -> None:
        """Invoke the state listener, never holding ``_data_lock``."""
        if transition is None or self._on_state_change is None:
            return
        _previous, state, error = transition
        try:
            self._on_state_change(state, error)
        except Exception:
            pass  # never let a listener break the capture

    # ------------------------------------------------------------------
    # Lifecycle (owner / worker thread; never the audio callback)
    # ------------------------------------------------------------------
    def start(self) -> None:
        """Open and start the underlying stream."""
        with self._stream_lock:
            if self._closed:
                raise CaptureError("capture has been closed")
            if self._state == CaptureState.RUNNING:
                return
            transition = self._start_stream_locked()
        self._fire_state_change(transition)

    def _start_stream_locked(self) -> Optional[tuple]:
        """Open and start the stream (caller holds ``_stream_lock``).

        The epoch, counters and RUNNING state are published under
        ``_data_lock`` BEFORE ``stream.start()``, so callbacks of the new
        stream are accepted from the very first block and sequence numbers
        are consistent.
        """
        try:
            stream = self._factory(
                self.device_index,
                self.channels,
                self.samplerate,
                self.blocksize,
                self.dtype,
                self._on_audio,
            )
        except Exception as exc:
            with self._data_lock:
                transition = self._set_state_locked(
                    CaptureState.ERROR, f"failed to open input stream: {exc}"
                )
            self._fire_state_change(transition)
            raise CaptureError(
                f"failed to open input stream: {exc}",
                details={"device": self.device_index, "samplerate": self.samplerate},
            ) from exc
        self._stream = stream
        with self._data_lock:
            self._epoch += 1
            self._frames = 0
            self._sequence = 0
            self._t0 = None
            self._consecutive_errors = 0
            transition = self._set_state_locked(CaptureState.RUNNING)
        try:
            stream.start()
        except Exception as exc:
            with self._data_lock:
                transition = self._set_state_locked(
                    CaptureState.ERROR, f"failed to start input stream: {exc}"
                )
                self._stream = None
            try:
                stream.close()
            except Exception:
                pass
            self._fire_state_change(transition)
            raise CaptureError(
                f"failed to start input stream: {exc}",
                details={"device": self.device_index, "samplerate": self.samplerate},
            ) from exc
        return transition

    def stop(self) -> None:
        """Stop and close the stream; wake the consumer with a sentinel."""
        with self._stream_lock:
            if self._closed:
                return
            self._closed = True
            # Flip state FIRST: an in-flight callback then exits at its next
            # state check and never touches the queue again.
            with self._data_lock:
                transition = self._set_state_locked(CaptureState.STOPPED)
            # Teardown may block until an in-flight callback returns; it must
            # NOT hold _data_lock while doing so (see module docstring).
            self._teardown_stream_locked()
            with self._data_lock:
                self._drain_queue_locked()
            # Queue is empty here and callbacks are already parked, so this
            # cannot block; the non-blocking push is defence in depth.
            self._push_sentinel_nonblocking()
        self._fire_state_change(transition)

    def _teardown_stream_locked(self) -> None:
        """Stop and close the underlying stream (caller holds ``_stream_lock``)."""
        stream, self._stream = self._stream, None
        if stream is None:
            return
        try:
            stream.stop()
        except Exception as exc:
            with self._data_lock:
                self._last_error = f"stream stop failed: {exc}"
        try:
            stream.close()
        except Exception:
            pass

    def _drain_queue_locked(self) -> None:
        while True:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                return

    def _push_sentinel_nonblocking(self) -> bool:
        """Enqueue the shutdown sentinel without ever blocking.

        Safe to call from the audio thread (the error path) where blocking
        is forbidden: if the queue is full, one queued block is sacrificed
        to make room -- the capture is failing anyway.
        """
        for _ in range(3):
            try:
                self._queue.put_nowait(_SENTINEL)
                return True
            except queue.Full:
                try:
                    self._queue.get_nowait()
                except queue.Empty:
                    pass
        return False

    def restart(self) -> None:
        """Close and reopen the stream (reconnection path).

        The worker thread must call this (never the audio callback).  The
        capture epoch increments; the time base restarts on the first new
        callback; downstream code sees the epoch change and marks a
        discontinuity.
        """
        with self._stream_lock:
            if self._closed:
                raise CaptureError("capture has been closed")
            self._teardown_stream_locked()
            with self._data_lock:
                self._drain_queue_locked()
            transition = self._start_stream_locked()
        self._fire_state_change(transition)

    # ------------------------------------------------------------------
    # Audio callback (runs on the PortAudio thread)
    # ------------------------------------------------------------------
    def _on_audio(self, indata, frames: int, time_info, status) -> None:
        started = time.monotonic()
        try:
            overflow = bool(getattr(status, "input_overflow", False)) or (
                status is not None and "overflow" in str(status).lower()
            )
            data = self._to_float32(indata)
            with self._data_lock:
                if self._state != CaptureState.RUNNING:
                    return
                if overflow:
                    self.stats.overflows += 1
                if self._t0 is None:
                    self._t0 = started
                timestamp = self._t0 + self._frames / float(self.samplerate)
                self._frames += int(frames)
                self._sequence += 1
                block = AudioBlock(
                    samples=data,
                    frame_count=int(frames),
                    channels=self.channels,
                    sample_rate=self.samplerate,
                    sequence=self._sequence,
                    timestamp=timestamp,
                    wall_time=time.time(),
                    dropped_frames_before=self.stats.dropped_frames,
                )
                try:
                    self._queue.put_nowait(block)
                except queue.Full:
                    self.stats.dropped_frames += int(frames)
                    self.stats.dropped_blocks += 1
                else:
                    self.stats.frames += int(frames)
                    self.stats.blocks += 1
                    self.stats.last_block_monotonic = time.monotonic()
                self._consecutive_errors = 0
        except Exception as exc:  # defensive: never let exceptions escape to PA
            transition: Optional[tuple] = None
            with self._data_lock:
                self.stats.callback_errors += 1
                self._consecutive_errors += 1
                self._last_error = f"{type(exc).__name__}: {exc}"
                if self._consecutive_errors >= self._max_callback_errors:
                    transition = self._set_state_locked(
                        CaptureState.ERROR,
                        f"callback failed {self._consecutive_errors} times "
                        f"in a row: {self._last_error}",
                    )
            if transition is not None:
                # Wake the consumer WITHOUT blocking the audio thread.
                self._push_sentinel_nonblocking()
                # Listeners are user code: run them off the data lock.  On
                # this path they still execute on the audio thread; keep
                # them fast.
                self._fire_state_change(transition)
        finally:
            duration = time.monotonic() - started
            with self._data_lock:
                self.stats.callback_count += 1
                self.stats.callback_duration_total += duration
                if duration > self.stats.callback_duration_max:
                    self.stats.callback_duration_max = duration

    def _to_float32(self, indata) -> np.ndarray:
        """Copy the callback buffer into an owned float32 array.

        The PortAudio callback buffer is temporary: it must be copied (and
        normalized to float32 for integer formats) before the callback
        returns.  This is the single mandatory allocation in the callback
        (integer formats normalise in place to avoid a second temporary).
        """
        if indata is None:
            raise ValueError("empty callback buffer")
        arr = np.asarray(indata)
        if arr.ndim != 2 or arr.shape[1] != self.channels:
            raise ValueError(
                f"unexpected callback buffer shape {arr.shape} "
                f"for {self.channels} channels"
            )
        if self.dtype == "float32":
            return np.array(arr, dtype=np.float32, copy=True, order="C")
        if self.dtype == "int16":
            out = arr.astype(np.float32)
            out *= np.float32(1.0 / 32768.0)   # exact power of two: no rounding
            return out
        if self.dtype == "int32":
            out = arr.astype(np.float32)
            out *= np.float32(1.0 / 2147483648.0)
            return out
        raise ValueError(f"unsupported capture dtype {self.dtype!r}")

    # ------------------------------------------------------------------
    # Consumer side (worker thread)
    # ------------------------------------------------------------------
    def get_block(self, timeout: float = 0.1) -> AudioBlock:
        """Fetch the next block; raises :class:`CaptureStopped` on shutdown."""
        item = self._queue.get(timeout=timeout)
        if item is _SENTINEL:
            raise CaptureStopped("capture stopped")
        return item

    def diagnostics(self) -> Dict[str, Any]:
        with self._data_lock:
            out = self.stats.to_dict()
            out.update(
                {
                    "state": self._state.value,
                    "epoch": self._epoch,
                    "queue_depth": self._queue.qsize(),
                    "queue_capacity": self._queue.maxsize,
                    "last_error": self._last_error,
                }
            )
        return out
