"""N-1.16.0 hardening of the multichannel splitter (vsl_audio_channels).

Covers the defects fixed in this pass:

* the isolated-channel monitor stored one Python object per sample and popped
  them one by one inside the PortAudio output callback;
* ``IsolatedChannelMonitor.stop`` held the buffer lock across
  ``stream.stop()``, which waits for an in-flight callback that needs the lock;
* the reconnect backoff was a blocking ``time.sleep`` (up to 5 s) that delayed
  ``close()`` and queued channel selections;
* a capture rebuilt by ``_reopen_capture`` restarts its epoch at 1, so the
  worker could miss the resampler reset/discontinuity after reconnection;
* the callback dispatcher polled every 5 ms while idle.
"""

from __future__ import annotations

import threading
import time

import numpy as np

from vsl_audio_channels import AudioChannelService, ChannelRouterConfig
from vsl_audio_channels.capture import CaptureState
from vsl_audio_channels.channel_monitor import IsolatedChannelMonitor, _RingBuffer

from test_n1130_audio_channel_integration import SyntheticBackend, SyntheticStream


# --------------------------------------------------------------- ring buffer


def test_ring_buffer_preserves_order_across_wraparound() -> None:
    ring = _RingBuffer(8)
    out = np.zeros(5, dtype=np.float32)
    assert ring.write(np.arange(6, dtype=np.float32)) == 0
    assert ring.read_into(out) == 5
    np.testing.assert_array_equal(out, [0, 1, 2, 3, 4])
    # Write across the physical end of the array.
    assert ring.write(np.arange(10, 16, dtype=np.float32)) == 0
    out = np.zeros(7, dtype=np.float32)
    assert ring.read_into(out) == 7
    np.testing.assert_array_equal(out, [5, 10, 11, 12, 13, 14, 15])
    assert len(ring) == 0


def test_ring_buffer_drops_oldest_and_counts_them() -> None:
    ring = _RingBuffer(4)
    ring.write(np.array([1, 2, 3], dtype=np.float32))
    assert ring.write(np.array([4, 5, 6], dtype=np.float32)) == 2
    out = np.zeros(4, dtype=np.float32)
    assert ring.read_into(out) == 4
    np.testing.assert_array_equal(out, [3, 4, 5, 6])
    # A single write larger than capacity keeps only the newest samples.
    ring.write(np.array([7], dtype=np.float32))
    assert ring.write(np.arange(20, 30, dtype=np.float32)) == 7
    assert ring.read_into(out) == 4
    np.testing.assert_array_equal(out, [26, 27, 28, 29])


# ------------------------------------------------------------------- monitor


class _OutputStream:
    def __init__(self, monitor_ref: list, *, check_lock: bool = False) -> None:
        self.monitor_ref = monitor_ref
        self.check_lock = check_lock
        self.lock_free_during_stop: bool | None = None
        self.started = False

    def start(self) -> None:
        self.started = True

    def stop(self) -> None:
        # PortAudio's stop() waits for an in-flight callback; the callback
        # takes the monitor lock, so the lock must be free here.
        if self.check_lock:
            lock = self.monitor_ref[0]._lock
            free = lock.acquire(blocking=False)
            if free:
                lock.release()
            self.lock_free_during_stop = free

    def close(self) -> None:
        pass


def _monitor(check_lock: bool = False):
    ref: list = []
    streams: list[_OutputStream] = []

    def factory(device, samplerate, channels, dtype, callback):
        stream = _OutputStream(ref, check_lock=check_lock)
        streams.append(stream)
        return stream

    monitor = IsolatedChannelMonitor(buffer_seconds=0.01, output_factory=factory)
    ref.append(monitor)
    return monitor, streams


def test_monitor_plays_fed_audio_in_order_and_zero_fills_underrun() -> None:
    monitor, _ = _monitor()
    monitor.start(sample_rate=1000)            # capacity: 10 samples
    monitor.feed(np.arange(1, 7, dtype=np.float32), 1000)
    out = np.full((4, 1), 9.0, dtype=np.float32)
    monitor._on_output(out, 4, None, None)
    np.testing.assert_array_equal(out[:, 0], [1, 2, 3, 4])
    monitor._on_output(out, 4, None, None)
    np.testing.assert_array_equal(out[:, 0], [5, 6, 0, 0])
    stats = monitor.diagnostics()
    assert stats["played_frames"] == 6
    assert stats["underruns"] == 1


def test_monitor_overflow_keeps_newest_audio() -> None:
    monitor, _ = _monitor()
    monitor.start(sample_rate=1000)            # capacity: 10 samples
    monitor.feed(np.arange(0, 8, dtype=np.float32), 1000)
    monitor.feed(np.arange(8, 14, dtype=np.float32), 1000)
    assert monitor.diagnostics()["dropped_frames"] == 4
    out = np.zeros((10, 1), dtype=np.float32)
    monitor._on_output(out, 10, None, None)
    np.testing.assert_array_equal(out[:, 0], np.arange(4, 14))


def test_monitor_stop_never_holds_the_lock_across_stream_stop() -> None:
    monitor, streams = _monitor(check_lock=True)
    monitor.start(sample_rate=1000)
    monitor.stop()
    assert streams[0].lock_free_during_stop is True
    # A callback that races with stop only emits silence.
    out = np.ones((4, 1), dtype=np.float32)
    monitor._on_output(out, 4, None, None)
    assert not out.any()


# ------------------------------------------------------------------- service


def _open_service(config: ChannelRouterConfig | None = None):
    backend = SyntheticBackend()
    streams: list[SyntheticStream] = []

    def stream_factory(device, channels, samplerate, blocksize, dtype, callback):
        stream = SyntheticStream(device, channels, samplerate, blocksize, dtype, callback)
        streams.append(stream)
        return stream

    service = AudioChannelService(config or ChannelRouterConfig(),
                                  backend=backend, stream_factory=stream_factory)
    service.open(device=0, samplerate=48000, channels=4, blocksize=480)
    return service, streams


def test_close_interrupts_a_long_reconnect_backoff() -> None:
    service, _ = _open_service(ChannelRouterConfig(reconnect_max_attempts=50))
    try:
        # Next attempt would back off for the 5 s cap.
        service._reconnect_attempts = 6
        capture = service._capture
        with capture._data_lock:
            capture._state = CaptureState.ERROR
        time.sleep(0.3)                        # worker enters the backoff
    finally:
        started = time.monotonic()
        service.close()
        elapsed = time.monotonic() - started
    assert elapsed < 1.5, f"close() waited {elapsed:.2f}s behind the backoff"


def test_reopened_capture_forces_resampler_reset_and_discontinuity() -> None:
    service, streams = _open_service()
    try:
        service.select_channel(1)
        block = np.tile(np.array([0.0, 0.25, 0.0, 0.0], dtype=np.float32), (480, 1))
        # Let the selection's own generation reset happen first, so the
        # count below can only move because of the reconnection.
        deadline = time.monotonic() + 2.0
        while service._worker_stats["packets_emitted"] == 0 and time.monotonic() < deadline:
            streams[-1].push(block)
            time.sleep(0.01)
        assert service._worker_stats["packets_emitted"] > 0
        resets_before = service._converter.resets
        # Simulate the fingerprint-reopen path on the worker's behalf.
        service._reopen_capture()
        # The new capture's epoch (1) equals the old one's; without the fix
        # the worker saw no change and kept the stale resampler state.
        assert service._capture.epoch == 1
        deadline = time.monotonic() + 2.0
        while service._converter.resets == resets_before and time.monotonic() < deadline:
            streams[-1].push(block)
            time.sleep(0.01)
        assert service._converter.resets > resets_before
    finally:
        service.close()


def test_idle_dispatcher_sleeps_instead_of_polling() -> None:
    service, _ = _open_service()
    delivered = threading.Event()
    try:
        service.add_audio_consumer(on_packet=lambda packet: delivered.set())
        calls = {"n": 0}
        original = service._pending_dispatch

        def counting():
            calls["n"] += 1
            return original()

        service._pending_dispatch = counting
        time.sleep(0.5)
        # The old loop checked ~2 x 100 times in 0.5 s; the event-driven loop
        # wakes only on the 0.25 s safety timeout.
        assert calls["n"] < 20, calls["n"]
    finally:
        service.close()
