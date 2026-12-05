"""Measure real Nemotron startup readiness for N-1.14.2.

This runs the same boot sequence as ``python -m vsl``: the welcome surface is
prepared, the real speech runtime is verified, the 0.6B model is loaded by
``nemo-speech.exe`` and a realtime session is opened.  Nothing is stubbed, so the
printed timings are measurements of this machine, not estimates.

The Qt window is created on the offscreen platform so the measurement does not
open or steal a window on the operator's desktop.

    .venv/Scripts/python.exe scripts/measure_startup_readiness.py
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from PySide6.QtCore import QObject, QTimer, QUrl  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtQuick import QQuickView  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from vsl.application.app import AppController  # noqa: E402
from vsl.asr import nemo_asr  # noqa: E402


def speech_processes() -> list[int]:
    try:
        import psutil
    except Exception:  # noqa: BLE001
        return []
    pids = []
    for proc in psutil.process_iter(["name"]):
        try:
            if str(proc.info.get("name") or "").lower().startswith("nemo-speech"):
                pids.append(proc.pid)
        except Exception:  # noqa: BLE001
            continue
    return sorted(pids)


def main() -> int:
    started = time.perf_counter()
    app = QGuiApplication(sys.argv[:1])
    data_dir = Path(tempfile.mkdtemp(prefix="vsl-startup-measure-"))
    controller = AppController(ROOT, data_dir, open_outputs=False)

    view = QQuickView()
    view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    view.rootContext().setContextProperty("App", controller)
    view.rootContext().setContextProperty("Design", controller.design)
    view.setSource(QUrl.fromLocalFile(str(ROOT / "qml" / "Main.qml")))
    if view.status() != QQuickView.Status.Ready:
        print("QML failed:", [error.toString() for error in view.errors()])
        return 2
    view.resize(1440, 900)
    view.show()

    overlay = view.rootObject().findChild(QObject, "startupOverlay")

    startup = controller.startup
    transitions: list[dict] = []
    last_state = ""
    overlay_hidden_ms = -1
    baseline_pids = speech_processes()

    def poll() -> None:
        nonlocal last_state, overlay_hidden_ms
        state = startup.state
        if state != last_state:
            last_state = state
            transitions.append({
                "state": state,
                "ms": int((time.perf_counter() - started) * 1000),
                "detail": startup.detail,
            })
        if startup.ready and overlay is not None and overlay_hidden_ms < 0:
            if float(overlay.property("opacity")) == 0.0:
                overlay_hidden_ms = int((time.perf_counter() - started) * 1000)

    timer = QTimer()
    timer.setInterval(20)
    timer.timeout.connect(poll)
    timer.start()

    startup.prepare()
    QTimer.singleShot(0, startup.start)

    deadline = time.monotonic() + 300.0
    while time.monotonic() < deadline:
        QTest.qWait(20)
        if startup.ready or startup.failed:
            break
    poll()

    # Wait for the fade-out the QML overlay performs after READY.
    fade_deadline = time.monotonic() + 5.0
    while time.monotonic() < fade_deadline:
        QTest.qWait(20)
        poll()
        if overlay_hidden_ms >= 0:
            break

    report: dict = {
        "ready": startup.ready,
        "failed": startup.failed,
        "error": startup.error,
        "timeline": startup.timeline,
        "transitions": transitions,
        "overlayHiddenMs": overlay_hidden_ms,
        "nemoSpeechPidsAfterStartup": speech_processes(),
        "nemoSpeechPidsBefore": baseline_pids,
    }

    if startup.ready:
        # Press Listen: the startup runtime instance must be reused.  A second
        # ensure_server on an already-ready server must not spawn a process.
        pids_before_listen = speech_processes()
        listen_started = time.perf_counter()
        listen_result = controller.asr.startListening()
        listen_ms = int((time.perf_counter() - listen_started) * 1000)
        QTest.qWait(400)
        report["listen"] = {
            "accepted": listen_result,
            "returnMs": listen_ms,
            "phase": controller.asr.phase,
            "status": controller.asr.statusText,
            "error": controller.asr.error,
            "pidsBefore": pids_before_listen,
            "pidsAfter": speech_processes(),
        }
        reuse_started = time.perf_counter()
        try:
            nemo_asr.ensure_server(timeout=10.0)
            report["ensureServerReuseMs"] = int(
                (time.perf_counter() - reuse_started) * 1000
            )
        except Exception as exc:  # noqa: BLE001
            report["ensureServerReuseError"] = str(exc)
        controller.asr.stopListening()

    print(json.dumps(report, indent=2))
    try:
        nemo_asr.shutdown()
    except Exception:  # noqa: BLE001
        pass
    view.close()
    app.quit()
    return 0 if startup.ready else 1


if __name__ == "__main__":
    sys.exit(main())
