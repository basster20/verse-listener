"""Opt-in, bounded, monotonic event tracing for the speech pipeline.

The recorder is a diagnostic seam, not a log. When no trace is active every
hook is a single call that returns immediately, so production audio, inference
and transcript delivery are unchanged and normal logging is untouched. When a
diagnostic activates it, events are appended as small dicts to a bounded
in-process deque with ``time.perf_counter_ns()`` stamps. Nothing is written to
disk, formatted or logged from an audio, inference or Qt thread; the benchmark
drains the buffer after the timing window has closed.

All events in one process share ``perf_counter`` and are therefore directly
comparable. The NeMo-Speech.cpp server is a separate process, so its internal
timings are never inferred by subtracting its clock: server-side durations are
derived from parent-process send/receive stamps only (see the benchmark).
"""
from __future__ import annotations

import threading
import time
from collections import deque

MAX_EVENTS = 400_000

_BUFFER: deque | None = None
_STARTED_NS = 0
_DROPPED = 0
_LOCK = threading.Lock()


def start(maxlen: int = MAX_EVENTS) -> None:
    """Begin recording into a fresh bounded buffer."""
    global _BUFFER, _STARTED_NS, _DROPPED
    with _LOCK:
        _BUFFER = deque(maxlen=int(maxlen))
        _STARTED_NS = time.perf_counter_ns()
        _DROPPED = 0


def active() -> bool:
    return _BUFFER is not None


def now_ns() -> int:
    return time.perf_counter_ns()


def record(kind: str, **fields) -> None:
    """Append one event. A no-op with negligible cost when inactive."""
    buf = _BUFFER
    if buf is None:
        return
    try:
        buf.append({"k": kind, "t": time.perf_counter_ns(), **fields})
    except Exception:  # noqa: BLE001 - diagnostics must never break audio
        pass


def stop() -> list[dict]:
    """Stop recording and return the events in append order."""
    global _BUFFER
    with _LOCK:
        buf = _BUFFER
        _BUFFER = None
    return list(buf) if buf is not None else []


def take() -> list[dict]:
    """Return a copy of the events recorded so far without stopping."""
    buf = _BUFFER
    return list(buf) if buf is not None else []


def info() -> dict:
    buf = _BUFFER
    return {
        "active": buf is not None,
        "events": len(buf) if buf is not None else 0,
        "capacity": buf.maxlen if buf is not None else 0,
        "started_ns": _STARTED_NS,
    }
