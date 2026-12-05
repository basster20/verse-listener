"""N-1.14.3 shutdown probe: one real app instance that shuts itself down.

Modes: ``idle`` (window close after READY), ``listening`` (Listen, then window
close), ``loading`` (window close during model load), ``quit`` (Exit command).

The parent (``n1143_shutdown_matrix.py``) checks that the process really exited,
that no VSL-owned ``nemo-speech.exe`` survived and that no worker kept Python
alive.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.pop("QT_QPA_PLATFORM", None)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from vsl.application.app import AppController  # noqa: E402
from vsl.main import create_operator_view  # noqa: E402


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else "idle"
    app = QGuiApplication(sys.argv[:1])
    data_dir = Path(tempfile.mkdtemp(prefix=f"vsl-n1143-{mode}-"))
    controller = AppController(ROOT, data_dir, open_outputs=False)
    app.aboutToQuit.connect(controller.on_about_to_quit)
    controller.startup.prepare()
    view = create_operator_view(controller)
    QTimer.singleShot(0, controller.startup.start)

    state = {"acted": False, "startedAt": time.perf_counter()}

    def act() -> None:
        if state["acted"]:
            return
        if mode == "loading":
            if controller.startup.state in {"LOADING_MODEL", "INITIALIZING_STREAMING", "STARTING"}:
                state["acted"] = True
                state["stateAtClose"] = controller.startup.state
                view.close()
            return
        if not controller.startup.ready and not controller.startup.failed:
            return
        state["acted"] = True
        state["stateAtAction"] = controller.startup.state
        if mode == "listening":
            controller.asr.startListening()
            QTest.qWait(600)
            state["phaseBeforeClose"] = controller.asr.phase
            view.close()
        elif mode == "quit":
            controller.quit()
        else:
            view.close()

    timer = QTimer()
    timer.setInterval(100)
    timer.timeout.connect(act)
    timer.start()
    if mode == "loading":
        # Guarantee the close happens while the model is still loading.
        QTimer.singleShot(900, act)

    app.exec()
    payload = {
        "mode": mode,
        "acted": state["acted"],
        "stateAtAction": state.get("stateAtAction") or state.get("stateAtClose"),
        "phaseBeforeClose": state.get("phaseBeforeClose"),
        "shutdownSteps": controller._shutdown.steps,  # noqa: SLF001 - evidence
        "shutdownState": controller._shutdown._state,  # noqa: SLF001 - evidence
        "seconds": round(time.perf_counter() - state["startedAt"], 2),
    }
    print(json.dumps(payload), flush=True)
    errors = [row for row in payload["shutdownSteps"] if row.get("error")]
    return 0 if payload["acted"] and not errors else 1


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    os._exit(code)
