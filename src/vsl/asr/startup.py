"""Startup loading for the one speech engine.

Verification, native runtime startup and the realtime-context handshake run on
a worker thread. The Qt thread only receives snapshots, so the loading screen
stays responsive. Starting this service never opens the microphone.
"""

from __future__ import annotations

import logging
import threading
import time

from PySide6.QtCore import Property, QObject, QTimer, Qt, Signal, Slot

from . import nemo_asr

log = logging.getLogger(__name__)

STAGES = (
    ("resources", "Verifying speech resources"),
    ("model", "Loading English speech model"),
    ("streaming", "Preparing live transcription"),
)

READY_TIMEOUT_S = 150.0

#: The explicit startup phases QML shows.  They are derived from real runtime
#: progress, never from elapsed time: ``READY`` is only published after the
#: streaming server acknowledged a realtime session.
PHASE_STARTING = "STARTING"
PHASE_LOADING_MODEL = "LOADING_MODEL"
PHASE_INITIALIZING_STREAMING = "INITIALIZING_STREAMING"
PHASE_READY = "READY"
PHASE_FAILED = "FAILED"


class AsrStartup(QObject):
    """One model load per application session, with truthful stage state."""

    changed = Signal()
    _snapshot = Signal(dict)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._active = False
        self._ready = False
        self._failed = False
        self._stage = 0
        self._detail = "Preparing speech engine"
        self._error = ""
        self._progress = -1
        self._started_at = 0.0
        self._elapsed_ms = 0
        #: Measured startup marks in milliseconds from AsrStartup.start().
        #: They are observations of the real runtime, not estimates.
        self._marks: dict[str, int] = {}
        self._timeline: dict[str, int] = {}
        self._overlay_hidden_ms = -1
        self._thread: threading.Thread | None = None
        self._retry_pending = False
        self._stop = threading.Event()
        self._live_lock = threading.Lock()
        self._live_progress = -1
        self._live_detail = ""
        self._snapshot.connect(self._apply, Qt.ConnectionType.QueuedConnection)
        self._poll = QTimer(self)
        self._poll.setInterval(100)
        self._poll.timeout.connect(self._tick)

    # ------------------------------------------------------------- properties

    @Property(bool, notify=changed)
    def active(self) -> bool:
        return self._active

    @Property(bool, notify=changed)
    def ready(self) -> bool:
        return self._ready

    @Property(bool, notify=changed)
    def failed(self) -> bool:
        return self._failed

    @Property(str, notify=changed)
    def state(self) -> str:
        """The explicit startup phase, derived from real runtime progress."""

        if self._failed:
            return PHASE_FAILED
        if self._ready:
            return PHASE_READY
        if self._stage >= 2:
            return PHASE_INITIALIZING_STREAMING
        if self._stage >= 1:
            return PHASE_LOADING_MODEL
        return PHASE_STARTING

    @Property(dict, notify=changed)
    def timeline(self) -> dict:
        """Measured marks; ``overlayHiddenMs`` is filled by QML when it closes."""

        marks = dict(self._timeline)
        if self._overlay_hidden_ms >= 0:
            marks["overlayHiddenMs"] = self._overlay_hidden_ms
        return marks

    @Property(int, notify=changed)
    def stage(self) -> int:
        return self._stage

    @Property(str, notify=changed)
    def detail(self) -> str:
        return self._detail

    @Property(str, notify=changed)
    def error(self) -> str:
        return self._error

    @Property(int, notify=changed)
    def progress(self) -> int:
        """0-100 for genuine progress; -1 when the runtime gives none."""

        return self._progress

    @Property(int, notify=changed)
    def elapsedMs(self) -> int:
        return self._elapsed_ms

    @Property(int, constant=True)
    def minimumVisibleMs(self) -> int:
        """No artificial hold: the welcome surface closes when VSL is ready."""

        return 0

    @Property(list, notify=changed)
    def stages(self) -> list[dict]:
        rows: list[dict] = []
        for index, (key, label) in enumerate(STAGES):
            if self._failed and index == self._stage:
                state = "failed"
            elif self._ready or index < self._stage:
                state = "done"
            elif index == self._stage:
                state = "current"
            else:
                state = "pending"
            rows.append({"key": key, "label": label, "state": state})
        return rows

    # ---------------------------------------------------------------- actions

    def prepare(self) -> None:
        """Show the loading surface before the first painted frame."""

        if self._ready or (self._thread is not None and self._thread.is_alive()):
            return
        self._active = True
        self._failed = False
        self._stage = 0
        self._detail = "Preparing speech engine"
        self._error = ""
        self._progress = -1
        self.changed.emit()

    @Slot()
    def markOverlayHidden(self) -> None:
        """Record when the loading surface actually finished fading out."""

        if not self._ready or self._overlay_hidden_ms >= 0 or self._started_at <= 0:
            return
        self._overlay_hidden_ms = int((time.monotonic() - self._started_at) * 1000)
        log.info("startup mark overlayHiddenMs=%s", self._overlay_hidden_ms)
        self.changed.emit()

    @Slot()
    def start(self) -> None:
        if self._ready:
            return
        if self._thread is not None and self._thread.is_alive():
            return
        self._active = True
        self._failed = False
        self._stage = 0
        self._detail = "Preparing speech engine"
        self._error = ""
        self._progress = -1
        self._started_at = time.monotonic()
        self._elapsed_ms = 0
        self._marks = {}
        self._timeline = {}
        self._overlay_hidden_ms = -1
        self._stop = threading.Event()
        with self._live_lock:
            self._live_progress = -1
            self._live_detail = "Preparing speech engine"
        self._poll.start()
        self.changed.emit()
        self._thread = threading.Thread(
            target=self._run, args=(self._stop,), name="vsl-asr-startup", daemon=True
        )
        self._thread.start()

    @Slot()
    def retry(self) -> None:
        # A failure snapshot can reach the UI before the worker thread has
        # actually unwound. Retrying at that instant must not be dropped: keep
        # the request and start as soon as the old worker is gone.
        if self._thread is not None and self._thread.is_alive():
            self._retry_pending = True
            return
        self._ready = False
        self.start()

    @Slot()
    def _start_after_worker(self) -> None:
        if not self._retry_pending:
            return
        if self._thread is not None and self._thread.is_alive():
            QTimer.singleShot(10, self, self._start_after_worker)
            return
        self._retry_pending = False
        self._ready = False
        self.start()

    @Slot()
    def stop(self) -> None:
        """Cancel a waiting startup; an already spawned server is shut down by AsrService."""

        self._stop.set()

    def join(self, timeout: float = 3.0) -> bool:
        """Wait for a cancelled startup worker to unwind before exit."""

        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=max(0.1, timeout))
            return not thread.is_alive()
        return True

    # --------------------------------------------------------------- worker

    def _mark(self, name: str) -> None:
        """Record one measured startup milestone, in ms from ``start()``."""

        if self._started_at <= 0:
            return
        value = int((time.monotonic() - self._started_at) * 1000)
        self._marks[name] = value
        log.info("startup mark %s=%sms", name, value)

    def _publish(self, **values) -> None:
        values.setdefault("elapsedMs", int((time.monotonic() - self._started_at) * 1000))
        if self._marks:
            values.setdefault("timeline", dict(self._marks))
        if "detail" in values or "progress" in values:
            with self._live_lock:
                if "progress" in values:
                    self._live_progress = values["progress"]
                if "detail" in values:
                    self._live_detail = values["detail"]
        self._snapshot.emit(values)

    def _set_live_progress(self, fraction: float, note: str) -> None:
        """Cheap worker-thread progress; the GUI polls it instead of a signal per block."""

        with self._live_lock:
            self._live_progress = max(0, min(100, int(fraction * 100)))
            self._live_detail = note

    @Slot()
    def _tick(self) -> None:
        if not self._active:
            return
        with self._live_lock:
            progress = self._live_progress
            detail = self._live_detail
        if progress != self._progress or (detail and detail != self._detail):
            self._progress = progress
            if detail:
                self._detail = detail
            self.changed.emit()

    @staticmethod
    def _prewarm_semantic() -> None:
        """Load the semantic pack while the startup screen waits on the model.

        ``Tokenizer.from_file`` holds the GIL for ~1 s on the reference i5.
        Run lazily inside the first live search, that pause landed right after
        the first transcript; here it overlaps the Nemotron server load, which
        runs in another process.
        """

        def work() -> None:
            try:
                from ..retrieval import semantic
                semantic.index().ensure()
            except Exception:  # noqa: BLE001 - the live search reports real errors
                log.debug("semantic prewarm failed", exc_info=True)

        threading.Thread(target=work, name="vsl-semantic-prewarm", daemon=True).start()

    def _run(self, stop: threading.Event) -> None:
        self._prewarm_semantic()
        try:
            self._publish(
                active=True, failed=False, ready=False, stage=0,
                detail="Checking runtime and model files", progress=-1, error="",
            )
            nemo_asr.verify_installation(
                lambda fraction, note: self._set_live_progress(fraction, note)
            )
            self._mark("resourcesMs")
            if stop.is_set():
                return
            self._publish(
                active=True, failed=False, ready=False, stage=1,
                detail="Loading the model into memory", progress=-1,
            )
            nemo_asr.ensure_server(timeout=READY_TIMEOUT_S, cancel_event=stop)
            self._mark("modelLoadedMs")
            if stop.is_set():
                return
            self._publish(
                active=True, failed=False, ready=False, stage=2,
                detail="Opening the streaming context", progress=-1,
            )
            nemo_asr.probe_streaming_context(timeout=20.0)
            self._mark("streamingReadyMs")
            if stop.is_set():
                return
            self._mark("readyMs")
            log.info("speech startup ready")
            self._publish(
                active=False, failed=False, ready=True, stage=len(STAGES),
                detail="Ready", progress=100, error="",
            )
        except Exception as exc:  # noqa: BLE001 - shown with retry/exit actions
            if stop.is_set():
                # Closing the window during the model load is a normal cancel,
                # not a startup failure; do not log a traceback or show an
                # error surface on a window that is already closing.
                log.info("speech startup cancelled during shutdown")
                return
            log.exception("speech startup failed")
            message = str(exc) or exc.__class__.__name__
            self._publish(
                active=True, failed=True, ready=False, stage=self._stage,
                detail="Speech engine could not start", progress=-1,
                error=message,
            )
        finally:
            if self._retry_pending:
                QTimer.singleShot(0, self, self._start_after_worker)

    @Slot(dict)
    def _apply(self, values: dict) -> None:
        if values.get("ready") or values.get("failed"):
            self._poll.stop()
        for name in (
            "_active", "_failed", "_ready", "_stage", "_detail", "_error",
            "_progress", "_elapsed_ms", "_timeline",
        ):
            key = {
                "_active": "active", "_failed": "failed", "_ready": "ready",
                "_stage": "stage", "_detail": "detail", "_error": "error",
                "_progress": "progress", "_elapsed_ms": "elapsedMs",
                "_timeline": "timeline",
            }[name]
            if key in values:
                setattr(self, name, values[key])
        self.changed.emit()
