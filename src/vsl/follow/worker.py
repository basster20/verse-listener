"""Bounded background alignment for stable Follow partials.

This is the one Follow alignment scheduler.  It owns a single thread pool with
one worker, keeps at most one pending request (the latest useful one), and
never touches Follow state, presentation, QML, navigation or translations.
Those operations stay on the Qt main thread after :meth:`accept_partial`
validates the returned snapshot.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from .aligner import ChapterAligner, MatchCandidate
from .engine import FollowAlignmentRequest


@dataclass(frozen=True)
class FollowAlignmentResult:
    request: FollowAlignmentRequest
    candidates: tuple[MatchCandidate, ...]
    started_at: float
    finished_at: float
    error: str = ""


class _WorkerSignals(QObject):
    finished = Signal(object)


class _AlignmentJob(QRunnable):
    def __init__(self, request: FollowAlignmentRequest,
                 signals: _WorkerSignals,
                 diagnostics=None) -> None:
        super().__init__()
        self._request = request
        self._signals = signals
        self._diagnostics = diagnostics

    def run(self) -> None:  # pragma: no cover - exercised through the scheduler
        started = time.monotonic()
        started_ns = time.perf_counter_ns()
        self._record("follow_alignment_started", started_ns)
        error = ""
        candidates: list[MatchCandidate] = []
        try:
            aligner = ChapterAligner(self._request.model)
            candidates = aligner.candidates(
                self._request.text, near=self._request.current)
        except Exception as exc:  # noqa: BLE001 - a worker failure is a result
            error = f"{exc.__class__.__name__}: {exc}"
        self._record(
            "follow_alignment_completed", time.perf_counter_ns(),
            candidateCount=len(candidates), error=error,
        )
        result = FollowAlignmentResult(
            request=self._request,
            candidates=tuple(candidates),
            started_at=started,
            finished_at=time.monotonic(),
            error=error,
        )
        try:
            self._signals.finished.emit(result)
        finally:
            self._signals.deleteLater()

    def _record(self, event: str, at_ns: int, **fields) -> None:
        service = self._diagnostics
        if service is None:
            return
        try:
            service.record(
                event, at_ns=at_ns,
                correlation_id=self._request.correlation_id,
                utterance_id=self._request.utterance_id,
                revision=self._request.revision,
                follow_generation=self._request.generation,
                translation=self._request.translation,
                mode="stable_partial", **fields,
            )
        except Exception:  # noqa: BLE001 - diagnostics must never break alignment
            pass


class FollowAlignmentScheduler(QObject):
    """Latest-useful-request scheduling for stable partial alignment."""

    resultReady = Signal(object)

    def __init__(self, parent: QObject | None = None, diagnostics=None) -> None:
        super().__init__(parent)
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self._lock = threading.Lock()
        self._pending: FollowAlignmentRequest | None = None
        self._busy = False
        self._closed = False
        self._floor = -1
        self._submitted = 0
        self._superseded = 0
        self._diagnostics = diagnostics

    @property
    def queued(self) -> int:
        with self._lock:
            return (1 if self._busy else 0) + (1 if self._pending else 0)

    def submit(self, request: FollowAlignmentRequest | None) -> bool:
        if request is None:
            return False
        with self._lock:
            if self._closed or request.generation < self._floor:
                self._record_cancelled(request, "generation floor")
                return False
            if self._pending is not None:
                self._superseded += 1
                self._record_cancelled(self._pending, "superseded by newer request")
            self._pending = request
            self._submitted += 1
            queued_at = time.perf_counter_ns()
            if self._busy:
                self._record_queued(request, queued_at)
                return True
            self._busy = True
            pending, self._pending = self._pending, None
        self._record_queued(pending, queued_at)
        self._start(pending)
        return True

    def _start(self, request: FollowAlignmentRequest) -> None:
        signals = _WorkerSignals()
        signals.finished.connect(self._finished)
        self._pool.start(_AlignmentJob(request, signals, self._diagnostics))

    def _finished(self, result: FollowAlignmentResult) -> None:
        publish = False
        pending: FollowAlignmentRequest | None = None
        with self._lock:
            if not self._closed and result.request.generation >= self._floor:
                publish = True
            pending, self._pending = self._pending, None
            if pending is None:
                self._busy = False
        if publish:
            self._record(result.request, "follow_result_delivered",
                         candidateCount=len(result.candidates), error=result.error)
            self.resultReady.emit(result)
        else:
            self._record(result.request, "stale_result_blocked",
                         reason="closed or generation floor")
        if pending is not None:
            self._start(pending)

    def invalidate(self, generation: int = -1) -> None:
        """Drop pending work and reject results older than ``generation``."""

        with self._lock:
            if self._pending is not None:
                self._record_cancelled(self._pending, "invalidated")
            self._pending = None
            if generation >= 0:
                self._floor = max(self._floor, int(generation))

    def shutdown(self) -> None:
        with self._lock:
            self._closed = True
            if self._pending is not None:
                self._record_cancelled(self._pending, "shutdown")
            self._pending = None
        self._pool.clear()
        self._pool.waitForDone(2000)

    # ---------------------------------------------------------- diagnostics

    def _record(self, request: FollowAlignmentRequest, event: str, **fields) -> None:
        service = self._diagnostics
        if service is None:
            return
        try:
            service.record(
                event,
                correlation_id=request.correlation_id,
                utterance_id=request.utterance_id,
                revision=request.revision,
                follow_generation=request.generation,
                translation=request.translation,
                mode="stable_partial", **fields,
            )
        except Exception:  # noqa: BLE001
            pass

    def _record_queued(self, request: FollowAlignmentRequest, at_ns: int) -> None:
        self._record(request, "follow_request_queued", at_ns=at_ns)

    def _record_cancelled(self, request: FollowAlignmentRequest, reason: str) -> None:
        self._record(request, "transition_cancelled", reason=reason)
