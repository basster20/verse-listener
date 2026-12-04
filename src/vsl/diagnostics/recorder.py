"""Diagnostic session ownership, bounded storage and safe lifecycle."""

from __future__ import annotations

import queue
import threading
import time
import uuid
from pathlib import Path

from . import metrics, models
from .trace import LatencyTrace, redact_value


class DiagnosticSession:
    """One bounded diagnostic session.

    The session is usable without Qt.  The application owns one active session;
    tests and offline tools may create several independent sessions at once.
    """

    def __init__(
        self,
        session_id: str = "",
        *,
        mode: str = "synthetic",
        capacity: int = 20_000,
        privacy: bool = True,
        metadata: dict | None = None,
        transition_capacity: int = 2_000,
        clock=None,
    ) -> None:
        self.session_id = str(session_id or f"diag-{uuid.uuid4().hex[:12]}")
        self.mode = str(mode or "synthetic")
        self.metadata = dict(metadata or {})
        self.started_wall = time.time()
        self.started_monotonic_ns = time.perf_counter_ns()
        self.trace = LatencyTrace(
            self.session_id, capacity=capacity, privacy=privacy, clock=clock,
        ).start()
        self._transitions: list[dict] = []
        self._transition_capacity = max(1, int(transition_capacity))
        self._transition_dropped = 0
        self._lock = threading.Lock()
        self._stopped_wall = 0.0
        self._stopped_monotonic_ns = 0

    @property
    def enabled(self) -> bool:
        return self.trace.enabled

    @property
    def transition_dropped(self) -> int:
        with self._lock:
            return self._transition_dropped

    def record(self, event: str, **fields) -> bool:
        return self.trace.record(event, **fields)

    def record_transition(self, record) -> None:
        payload = record.as_dict() if hasattr(record, "as_dict") else dict(record or {})
        if self.trace.privacy:
            payload = redact_value("transition", payload, True)
        with self._lock:
            if len(self._transitions) >= self._transition_capacity:
                # The buffer is bounded: count the drop instead of appending.
                # Counting without refusing used to make the list unbounded,
                # so a long live session grew with every transition.
                self._transition_dropped += 1
                return
            self._transitions.append(payload)

    def transitions(self) -> list[dict]:
        with self._lock:
            return [dict(row) for row in self._transitions]

    def stop(self) -> dict:
        if self.enabled:
            self._stopped_wall = time.time()
            self._stopped_monotonic_ns = time.perf_counter_ns()
            self.trace.stop()
        return self.snapshot(include_events=True)

    def snapshot(self, *, include_events: bool = True) -> dict:
        events = self.trace.events() if include_events else []
        transitions = self.transitions()
        stage_summaries = metrics.summarize_stages(events) if include_events else {}
        accuracy = metrics.evaluate_transitions(transitions)
        return {
            "schema": "vsl-diagnostics/1",
            "sessionId": self.session_id,
            "mode": self.mode,
            "startedWall": self.started_wall,
            "stoppedWall": self._stopped_wall,
            "startedMonotonicNs": self.started_monotonic_ns,
            "stoppedMonotonicNs": self._stopped_monotonic_ns,
            "metadata": dict(self.metadata),
            "trace": self.trace.snapshot(include_events=include_events),
            "eventCounts": self.trace.names(),
            "stageSummaries": stage_summaries,
            "accuracy": accuracy,
            "transitions": transitions,
            "transitionDropped": self.transition_dropped,
        }


class DiagnosticsService:
    """The application-facing diagnostic seam.

    It is disabled by default.  Every method catches failures: a diagnostic
    problem may lose a record or a report, but must not propagate into ASR,
    Follow, navigation, presentation or broadcast output.
    """

    def __init__(
        self,
        *,
        capacity: int = 20_000,
        privacy: bool = True,
        session_root: Path | None = None,
    ) -> None:
        self.capacity = max(1, int(capacity))
        self.privacy = bool(privacy)
        self.session_root = Path(session_root) if session_root else None
        self._session: DiagnosticSession | None = None
        self._lock = threading.Lock()
        self.last_error = ""
        self.last_export = ""

    @property
    def enabled(self) -> bool:
        session = self._session
        return bool(session is not None and session.enabled)

    @property
    def session(self) -> DiagnosticSession | None:
        return self._session

    def start(
        self,
        *,
        session_id: str = "",
        mode: str = "live",
        metadata: dict | None = None,
        privacy: bool | None = None,
        capacity: int | None = None,
    ) -> DiagnosticSession | None:
        try:
            with self._lock:
                if self._session is not None:
                    self._session.stop()
                self._session = DiagnosticSession(
                    session_id,
                    mode=mode,
                    capacity=self.capacity if capacity is None else capacity,
                    privacy=self.privacy if privacy is None else privacy,
                    metadata=metadata,
                )
                return self._session
        except Exception as exc:  # noqa: BLE001 - diagnostics are inert on failure
            self.last_error = f"{exc.__class__.__name__}: {exc}"
            return None

    def stop(self) -> dict:
        session = self._session
        if session is None:
            return {}
        try:
            snapshot = session.stop()
            snapshot["mode"] = session.mode
            return snapshot
        except Exception as exc:  # noqa: BLE001
            self.last_error = f"{exc.__class__.__name__}: {exc}"
            return {}

    def record(self, event: str, **fields) -> bool:
        session = self._session
        if session is None or not session.enabled:
            return False
        try:
            # An early ASR event may carry an empty production session id.  The
            # diagnostic session id is the only stable identity available at
            # that point, and every export must retain it.
            if not fields.get("session_id"):
                fields["session_id"] = session.session_id
            return session.record(event, **fields)
        except Exception as exc:  # noqa: BLE001
            self.last_error = f"{exc.__class__.__name__}: {exc}"
            return False

    def record_transition(self, record) -> None:
        session = self._session
        if session is None or not session.enabled:
            return
        try:
            session.record_transition(record)
        except Exception as exc:  # noqa: BLE001
            self.last_error = f"{exc.__class__.__name__}: {exc}"

    def snapshot(self, *, include_events: bool = True) -> dict:
        session = self._session
        if session is None:
            return {}
        try:
            return session.snapshot(include_events=include_events)
        except Exception as exc:  # noqa: BLE001
            self.last_error = f"{exc.__class__.__name__}: {exc}"
            return {}

    def export(self, directory: Path | str | None = None) -> dict:
        """Write JSON/CSV/Markdown to a unique session folder.

        This is called outside audio/ASR callbacks.  Any failure is returned as
        an error and never raised into the application.
        """

        try:
            from .export import export_snapshot, unique_session_dir
            snapshot = self.snapshot()
            if not snapshot:
                return {"ok": False, "error": "no active diagnostic session"}
            root = Path(directory) if directory else self.session_root
            if root is None:
                root = Path("bench_out") / "n1125_validation"
            target = unique_session_dir(Path(root), str(snapshot.get("sessionId") or ""))
            result = export_snapshot(target, snapshot)
            self.last_export = str(target)
            return result
        except Exception as exc:  # noqa: BLE001
            self.last_error = f"{exc.__class__.__name__}: {exc}"
            return {"ok": False, "error": self.last_error}

    def build_report(self) -> str:
        try:
            from .report import build_markdown_report
            return build_markdown_report(self.snapshot())
        except Exception as exc:  # noqa: BLE001
            self.last_error = f"{exc.__class__.__name__}: {exc}"
            return f"# Diagnostic report unavailable\n\n{self.last_error}\n"


class BackgroundReportWriter:
    """Optional bounded background exporter for long sessions.

    The queue has a fixed capacity.  A full queue drops the newest report
    request and records a warning; it never blocks an audio, ASR or GUI path.
    Writer failures are captured and never raised into the caller.
    """

    def __init__(self, destination: Path, *, max_pending: int = 2) -> None:
        self.destination = Path(destination)
        self._queue: queue.Queue = queue.Queue(maxsize=max(1, int(max_pending)))
        self._stop = threading.Event()
        self._thread = threading.Thread(
            target=self._run, name="vsl-diagnostics-writer", daemon=True,
        )
        self.dropped = 0
        self.errors: list[str] = []
        self.written: list[str] = []
        # The writer may be inspected by a GUI thread while it runs on its own
        # thread.  All mutable result fields are guarded by this lock.
        self._state_lock = threading.Lock()
        self._thread.start()

    def submit(self, snapshot: dict) -> bool:
        try:
            if self._stop.is_set():
                return False
            self._queue.put_nowait(dict(snapshot))
            return True
        except queue.Full:
            with self._state_lock:
                self.dropped += 1
            return False
        except Exception as exc:  # noqa: BLE001
            with self._state_lock:
                self.errors.append(f"{exc.__class__.__name__}: {exc}")
            return False

    def _run(self) -> None:
        while not self._stop.is_set() or not self._queue.empty():
            try:
                snapshot = self._queue.get(timeout=0.2)
            except queue.Empty:
                continue
            try:
                from .export import export_snapshot, unique_session_dir
                target = unique_session_dir(
                    self.destination, str(snapshot.get("sessionId") or ""))
                result = export_snapshot(target, snapshot)
                if result.get("ok"):
                    with self._state_lock:
                        self.written.append(str(target))
                else:
                    with self._state_lock:
                        self.errors.append(str(result.get("error") or "export failed"))
            except Exception as exc:  # noqa: BLE001
                with self._state_lock:
                    self.errors.append(f"{exc.__class__.__name__}: {exc}")
            finally:
                self._queue.task_done()

    def close(self, timeout: float = 2.0) -> None:
        self._stop.set()
        self._thread.join(timeout)
