"""N-1.14.3 startup failure probe: a broken runtime must end in FAILED, not load forever.

    .venv/Scripts/python.exe scripts/n1143_startup_failure_probe.py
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

os.environ["VSL_NEMOTRON_BIN"] = str(ROOT / "runtime/nemo-speech/0.3.0/bin/does-not-exist.exe")

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from vsl.application.app import AppController  # noqa: E402
from vsl.main import create_operator_view  # noqa: E402


def main() -> int:
    app = QGuiApplication(sys.argv[:1])
    data_dir = Path(tempfile.mkdtemp(prefix="vsl-n1143-fail-"))
    controller = AppController(ROOT, data_dir, open_outputs=False)
    create_operator_view(controller)
    started = time.perf_counter()
    controller.startup.prepare()
    QTimer.singleShot(0, controller.startup.start)
    seen: list[dict] = []
    last = ""
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline and not controller.startup.failed:
        QTest.qWait(100)
        if controller.startup.state != last:
            last = controller.startup.state
            seen.append({"state": last, "ms": int((time.perf_counter() - started) * 1000),
                         "error": controller.startup.error})
    result = {
        "failed": controller.startup.failed,
        "state": controller.startup.state,
        "error": controller.startup.error,
        "transitions": seen,
        "seconds": round(time.perf_counter() - started, 2),
    }
    print(json.dumps(result, ensure_ascii=False), flush=True)
    controller.requestShutdown()
    end = time.monotonic() + 20
    while time.monotonic() < end and controller._shutdown._state != "done":  # noqa: SLF001
        QTest.qWait(50)
    return 0 if result["failed"] else 1


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    os._exit(code)
