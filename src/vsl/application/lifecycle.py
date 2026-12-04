"""One ordered, idempotent shutdown for a VSL instance.

Closing the operator window used to leave the Qt event loop running because a
second, deliberately off-screen broadcast window ("VSL broadcast canvas host")
is a visible top-level window.  ``lastWindowClosed`` therefore never fired, the
application never quit, ``atexit`` never ran, and the microphone thread, the
ASR WebSocket and the Nemotron server stayed alive in the background.

Every close path now goes through :class:`ShutdownCoordinator`.  It stops new
work on the GUI thread, runs the blocking audio/speech teardown on one worker
thread (a slow WebSocket finalisation must not freeze the closing window), then
finishes the Qt-owned teardown on the GUI thread and quits.  ``aboutToQuit``
waits for the same work; the Windows process job is the last-resort guarantee
if the process is killed rather than closed.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Callable

from PySide6.QtCore import QObject, Qt, Signal, Slot
from PySide6.QtGui import QGuiApplication

log = logging.getLogger(__name__)

#: A teardown step that takes longer than this is logged as suspicious.  The
#: step itself owns its timeout; this only keeps the evidence honest.
SLOW_STEP_S = 12.0


class ShutdownCoordinator(QObject):
    """Owns the one ordered teardown of one application instance."""

    finished = Signal()
    stepFinished = Signal(str, float, str)

    def __init__(self, controller, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._controller = controller
        self._guard = threading.Lock()
        self._worker_done = threading.Event()
        self._all_done = threading.Event()
        self._thread: threading.Thread | None = None
        self._state = "idle"
        self._application = None
        self._gui_done = False
        self.steps: list[dict] = []
        self.finished.connect(self._on_worker_done, Qt.ConnectionType.QueuedConnection)

    # --------------------------------------------------------------- requests

    def begin(self) -> bool:
        """Start the one shutdown; safe from repeated close/quit signals."""

        with self._guard:
            if self._state != "idle":
                return False
            self._state = "running"
        self._application = QGuiApplication.instance()
        # Runs on the GUI thread, before the worker starts: no new listening
        # session, model load or presentation work may enter the pipeline.
        try:
            self._controller._prepare_shutdown()
        except Exception:  # noqa: BLE001 - keep shutting down
            log.exception("shutdown preparation failed")
        self._thread = threading.Thread(target=self._run, name="vsl-shutdown", daemon=True)
        self._thread.start()
        return True

    def complete(self, timeout: float = 30.0) -> bool:
        """Wait for the teardown; called from ``aboutToQuit`` on the GUI thread.

        If Qt is quitting through a path that never called :meth:`begin` (an
        explicit ``application.quit()`` from a bench or a tool), the teardown
        starts here.  The Qt-owned steps then run on this thread, which is the
        only thread allowed to destroy the broadcast render window.
        """

        if self._state == "idle":
            self.begin()
        if not self._worker_done.wait(timeout=max(0.1, timeout)):
            log.error("shutdown did not finish within %.1f s; the process job will reap workers", timeout)
            return False
        self._finish_gui()
        return self._all_done.is_set()

    # ---------------------------------------------------------------- worker

    def _run(self) -> None:
        """Blocking, non-Qt teardown: audio, ASR, model server."""

        steps: list[tuple[str, Callable[[], object]]] = [
            ("stop speech listener and owned Nemotron", self._controller._asr.shutdown),
            ("join startup worker", self._controller._startup.join),
            # Idempotent: covers a shutdown that began before AsrService was
            # constructed, and verifies the server again after the listener.
            ("verify owned speech runtime stopped", self._nemo_shutdown),
        ]
        for name, action in steps:
            self._time_step(name, action)
        self._worker_done.set()
        self.finished.emit()

    def _nemo_shutdown(self) -> None:
        from ..asr import nemo_asr

        nemo_asr.shutdown()

    # ------------------------------------------------------------- GUI steps

    def _finish_gui(self) -> None:
        """Stop the Qt-owned output surfaces, then quit.  GUI thread only."""

        with self._guard:
            if self._gui_done:
                return
            self._gui_done = True
        steps: list[tuple[str, Callable[[], object]]] = [
            ("stop presentation output", self._controller._output.shutdown),
            ("stop NDI sender", self._controller._ndi.stop),
            ("close output windows", self._controller._outputs.closeAll),
            ("stop broadcast renderer", self._controller._broadcast_renderer.shutdown),
        ]
        for name, action in steps:
            self._time_step(name, action)
        with self._guard:
            self._state = "done"
        self._all_done.set()
        application = self._application or QGuiApplication.instance()
        if application is not None:
            application.quit()

    @Slot()
    def _on_worker_done(self) -> None:
        self._finish_gui()

    def _time_step(self, name: str, action: Callable[[], object]) -> None:
        started = time.monotonic()
        error = ""
        try:
            action()
        except Exception as exc:  # noqa: BLE001 - every step must run
            error = f"{exc.__class__.__name__}: {exc}"
            log.exception("shutdown step failed: %s", name)
        elapsed = time.monotonic() - started
        self.steps.append({"step": name, "seconds": round(elapsed, 3), "error": error})
        if elapsed > SLOW_STEP_S:
            log.warning("shutdown step %.1fs: %s", elapsed, name)
        try:
            self.stepFinished.emit(name, elapsed, error)
        except RuntimeError:
            pass  # the window's QML is already gone
