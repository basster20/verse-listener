"""Latency instrumentation for the presentation path.

What is measured, in one monotonic (``perf_counter_ns``) timeline:

1. ``action_ns``   - the operator action (QML click handler or benchmark call).
2. ``dispatch_ns`` - after Python state changed and Qt emitted its change
   notifications, i.e. the work before the scene graph is asked to update.
3. ``swap_ns``     - ``QQuickWindow.frameSwapped``, i.e. the frame reached the
   end of Qt's rendering pipeline and was handed to the platform.

``frameSwapped`` is a software/presentation milestone, **not** photon output.
Physical scanout is not measured by this harness.

``frameSwapped`` is emitted on the render thread but delivered to this object on
its own (GUI) thread, so the timestamp includes event-loop delivery. A
``DirectConnection`` was tried first and deadlocked: the render thread blocked
waiting for the GIL while the GUI thread held it inside a blocking Qt call.
"""

from __future__ import annotations

import statistics
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Iterable

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

WATCH_TIMEOUT_MS = 3000


def percentile(values: Iterable[float], fraction: float) -> float:
    """Linear-interpolated percentile (0..1); 0.0 for an empty sequence."""

    data = sorted(values)
    if not data:
        return 0.0
    if len(data) == 1:
        return float(data[0])
    position = max(0.0, min(1.0, fraction)) * (len(data) - 1)
    low = int(position)
    high = min(low + 1, len(data) - 1)
    weight = position - low
    return float(data[low] * (1 - weight) + data[high] * weight)


def summarize(samples: list[dict], key: str = "total_ms") -> dict:
    values = [float(sample[key]) for sample in samples if sample.get(key) is not None]
    if not values:
        return {"count": 0}
    return {
        "count": len(values),
        "min": round(min(values), 3),
        "median": round(statistics.median(values), 3),
        "p95": round(percentile(values, 0.95), 3),
        "max": round(max(values), 3),
    }


@dataclass
class LatencyToken:
    label: str
    action_ns: int
    channels: list[str]
    dispatch_ns: int | None = None
    pending: set[str] = field(default_factory=set)
    samples: list[dict] = field(default_factory=list)
    finished: bool = False

    def __post_init__(self) -> None:
        self.pending = set(self.channels)


class LatencyRecorder(QObject):
    """Collects per-output latency samples for one action at a time."""

    statsChanged = Signal()
    sampleAdded = Signal(dict)
    tokenFinished = Signal(object)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._lock = threading.Lock()
        self._captured: dict[str, dict[str, int]] = {}
        self._token: LatencyToken | None = None
        self._samples: deque[dict] = deque(maxlen=2000)
        self._watcher: QTimer | None = None

    # ------------------------------------------------------------- view hooks

    def attach_view(self, view, channel_id: str) -> None:
        """Capture this window's render milestones.

        The connections are deliberately *queued* (Qt's default auto
        connection): running Python on the render thread while the GUI thread
        holds the GIL inside a blocking Qt call (for example
        ``grabWindow()``) deadlocks the two threads. The timestamps are
        therefore taken when the signal reaches the GUI event loop, which adds
        the event-loop delivery latency to the sample - reported as part of the
        measured number rather than hidden.
        """

        view.frameSwapped.connect(lambda: self._capture_swap(channel_id))

    def _capture(self, channel_id: str, key: str) -> None:
        stamp = time.perf_counter_ns()
        with self._lock:
            entry = self._captured.setdefault(channel_id, {})
            entry[key] = stamp

    def _capture_swap(self, channel_id: str) -> None:
        stamp = time.perf_counter_ns()
        with self._lock:
            entry = self._captured.setdefault(channel_id, {})
            entry["swap_ns"] = stamp
            entry["frames"] = entry.get("frames", 0) + 1

    def snapshot(self, channel_id: str) -> dict[str, int]:
        with self._lock:
            return dict(self._captured.get(channel_id, {}))

    @Slot(str, result=int)
    def frameCount(self, channel_id: str) -> int:
        return int(self.snapshot(channel_id).get("frames", 0))

    # ------------------------------------------------------------- collection

    def begin(self, label: str, channels: Iterable[str], action_ns: int | None = None) -> LatencyToken:
        token = LatencyToken(
            label=label,
            action_ns=action_ns if action_ns is not None else time.perf_counter_ns(),
            channels=list(channels),
        )
        self._token = token
        return token

    def markDispatch(self, token: LatencyToken | None = None) -> None:
        active = token or self._token
        if active is not None and active.dispatch_ns is None:
            active.dispatch_ns = time.perf_counter_ns()

    def poll(self, token: LatencyToken | None = None) -> bool:
        """Collect any channel whose frame has swapped since the action."""

        active = token or self._token
        if active is None or active.finished:
            return True
        captured = {channel: self.snapshot(channel) for channel in list(active.pending)}
        for channel in list(active.pending):
            entry = captured[channel]
            swap_ns = entry.get("swap_ns", 0)
            if swap_ns >= active.action_ns:
                sample = {
                    "label": active.label,
                    "channel": channel,
                    "total_ms": (swap_ns - active.action_ns) / 1e6,
                    "dispatch_ms": (
                        (active.dispatch_ns - active.action_ns) / 1e6 if active.dispatch_ns else None
                    ),
                    "render_ms": (
                        (entry["render_end_ns"] - entry["render_start_ns"]) / 1e6
                        if "render_end_ns" in entry and "render_start_ns" in entry
                        else None
                    ),
                    "queue_ms": (
                        (entry["render_start_ns"] - active.dispatch_ns) / 1e6
                        if active.dispatch_ns and "render_start_ns" in entry
                        else None
                    ),
                }
                active.pending.discard(channel)
                active.samples.append(sample)
                self._samples.append(sample)
                self.sampleAdded.emit(sample)
        if not active.pending:
            active.finished = True
            self.tokenFinished.emit(active)
            self.statsChanged.emit()
            return True
        return False

    def watch(self, token: LatencyToken) -> None:
        """Complete ``token`` from the event loop (used for operator actions)."""

        timer = QTimer(self)
        timer.setInterval(2)
        deadline = time.perf_counter_ns() + WATCH_TIMEOUT_MS * 1_000_000

        def tick() -> None:
            try:
                if self.poll(token) or time.perf_counter_ns() > deadline:
                    timer.stop()
                    timer.deleteLater()
            except RuntimeError:
                return  # the window (and the recorder's timer) is being torn down

        timer.timeout.connect(tick)
        if self._watcher is not None:
            try:
                self._watcher.stop()
                self._watcher.deleteLater()
            except RuntimeError:
                pass
        self._watcher = timer
        timer.start()

    # ------------------------------------------------------------------ stats

    def all_samples(self) -> list[dict]:
        return list(self._samples)

    @Slot()
    def reset(self) -> None:
        self._samples.clear()
        self.statsChanged.emit()

    @Property(str, notify=statsChanged)
    def statsText(self) -> str:
        samples = list(self._samples)
        if not samples:
            return "no samples yet"
        summary = summarize(samples)
        return (
            f"n={summary['count']} · median {summary['median']:.1f} ms · "
            f"p95 {summary['p95']:.1f} ms · max {summary['max']:.1f} ms"
        )

    @Property(float, notify=statsChanged)
    def lastMs(self) -> float:
        return float(self._samples[-1]["total_ms"]) if self._samples else 0.0

    @Property(int, notify=statsChanged)
    def sampleCount(self) -> int:
        return len(self._samples)
