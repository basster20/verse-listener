"""Memory timeline for VSL.

Samples total process memory (working set / private bytes) and the Python heap
(tracemalloc) after each realistic step. GPU/driver allocations are not visible
to these APIs and are reported as unavailable.
"""

from __future__ import annotations

import gc
import json
import platform
import sys
import time
import traceback
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, qVersion

from .samples import SAMPLE_VERSES
from ..services.memory import process_memory
from ..themes.builtin import DEMO_BACKGROUND
from .util import pump


class MemoryBench(QObject):
    def __init__(self, app, controller, operator, out_dir: Path) -> None:
        super().__init__()
        self.app = app
        self.controller = controller
        self.operator = operator
        self.out_dir = Path(out_dir)
        self.steps: list[dict] = []
        self.exit_code = 0

    def run(self) -> None:
        try:
            self._run()
        except BaseException:
            traceback.print_exc()
            self.exit_code = 1
        finally:
            QTimer.singleShot(50, self.app.quit)

    def _sample(self, label: str) -> None:
        gc.collect()
        pump(40)
        memory = process_memory()
        entry = {"step": label, "time": time.strftime("%H:%M:%S"), **memory.as_dict()}
        self.steps.append(entry)
        print(f"{label:26} " + "  ".join(f"{k}={v}" for k, v in memory.as_dict().items() if v is not None))

    def _run(self) -> None:
        pump(600)
        self._sample("startup")

        for index in range(len(self.controller.themes.all_themes())):
            self.controller.themes.select(index)
            pump(120)
        self._sample("theme_library_loaded")

        self.controller.outputs.openDefaultOutputs()
        pump(900)
        self._sample("two_output_windows")

        self.controller.outputs.closeOutput("hdmi")
        pump(600)
        self._sample("one_output_window")
        self.controller.outputs.openOutput("hdmi", True)
        pump(900)
        self._sample("output_reopened")

        theme = self.controller.themes.activeTheme
        theme.backgroundType = 2  # ThemeModel enum: solid / gradient / image
        theme.backgroundImage = DEMO_BACKGROUND
        pump(500)
        self._sample("image_background")

        for iteration in range(100):
            self.controller.presentation.present(SAMPLE_VERSES[iteration % len(SAMPLE_VERSES)])
            pump(4)
        self._sample("after_100_verse_changes")

        theme = self.controller.themes.activeTheme
        for iteration in range(40):
            theme.fontSize = 40 + (iteration % 5) * 6
            theme.backgroundColor = "#002fc6" if iteration % 2 else "#123f6d"
            theme.lineSpacing = 1.1 + (iteration % 3) * 0.2
            pump(6)
        for iteration in range(6):
            theme.backgroundType = 2 if iteration % 2 else 1
            theme.backgroundImage = DEMO_BACKGROUND
            pump(120)
        self._sample("after_image_toggles")
        self._sample("after_40_theme_changes")

        self.controller.themes.selectById("selah")
        self.controller.presentation.present(SAMPLE_VERSES[0])
        pump(3500)
        self._sample("idle")
        pump(6000)
        self._sample("idle_plus_6s")

        metadata = {
            "generated": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "platform": platform.platform(),
            "python": sys.version.split()[0],
            "qt": qVersion(),
            "environment": self.controller.environmentInfo(),
            "notes": "Samples taken after gc.collect(); GPU/driver memory is not measurable here.",
        }
        self.out_dir.mkdir(parents=True, exist_ok=True)
        (self.out_dir / "memory.json").write_text(
            json.dumps({"metadata": metadata, "steps": self.steps}, indent=2), encoding="utf-8"
        )
        print(f"wrote {self.out_dir / 'memory.json'}")


def run_memory_bench(app, controller, operator, *, out_dir: Path) -> int:
    """Entry point used by ``python -m vsl --bench-memory``."""

    bench = MemoryBench(app, controller, operator, out_dir)
    QTimer.singleShot(300, bench.run)
    app.exec()
    return bench.exit_code
