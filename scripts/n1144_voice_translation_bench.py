"""N-1.14.4 translation-resolver benchmark (text path, no microphone).

Run with the project venv:

    QT_QPA_PLATFORM=offscreen .venv/Scripts/python.exe scripts/n1144_voice_translation_bench.py

Reports the resolver, parser, switch and presentation-refresh timings quoted in
docs/N1_14_4_VOICE_TRANSLATION_COMMANDS.md. It uses the production resolver and
controller; no ASR model or audio device is started.
"""

from __future__ import annotations

import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from PySide6.QtGui import QGuiApplication  # noqa: E402

from vsl.application.app import AppController  # noqa: E402
from vsl.asr.translation_commands import parse_command  # noqa: E402
from vsl.presentation.models import PresentationOrigin  # noqa: E402
from vsl.retrieval import translations  # noqa: E402

INSTALLED = ["kjv", "nkjv", "niv", "nlt", "esv", "nasb", "yoruba", "igbo"]
NAMES = ["King James Version", "New King James Version", "New International Version",
         "New Living Translation", "English Standard Version",
         "New American Standard Bible", "Yoruba Bible", "Igbo Bible", "Yuba",
         "KJV", "NIV", "New King James", "King James"]


def _measure(fn, rounds: int) -> tuple[float, float]:
    samples = []
    for _ in range(rounds):
        start = time.perf_counter_ns()
        fn()
        samples.append((time.perf_counter_ns() - start) / 1e6)
    return statistics.median(samples), max(samples)


def main() -> None:
    application = QGuiApplication.instance() or QGuiApplication([])
    del application

    def lookups() -> None:
        for name in NAMES:
            translations.resolve_spoken(name)

    def parses() -> None:
        parse_command("Switch to New King James Version", INSTALLED)
        parse_command("Yuba Bible", INSTALLED)

    lookup_median, lookup_max = _measure(lookups, 200)
    parse_median, parse_max = _measure(parses, 200)
    print(f"resolver: {lookup_median / len(NAMES):.4f} ms/name median "
          f"({lookup_max:.3f} ms max for {len(NAMES)} names)")
    print(f"parser:   {parse_median / 2:.4f} ms/command median "
          f"({parse_max:.3f} ms max for 2 commands)")

    data_dir = Path(tempfile.mkdtemp(prefix="vsl-n1144-bench-"))
    controller = AppController(ROOT, data_dir, open_outputs=False)
    row = controller.workspace.bibleRowForReference("John 3:16")
    controller.presentManualRow(row)

    order = ["kjv", "nkjv", "niv", "nlt", "esv", "nasb", "yoruba", "igbo"]

    # One warm-up round: the first switch in a process also loads the corpus
    # and compiles UI bits; the live operator path is the steady state.
    for key in order:
        controller._on_translation_command(
            parse_command(translations.display_name(key), INSTALLED).as_dict())

    def switch() -> None:
        for key in order:
            command = parse_command(translations.display_name(key), INSTALLED)
            controller._on_translation_command(command.as_dict())

    switch_median, switch_max = _measure(switch, 30)
    print(f"switch:   {switch_median / len(order):.3f} ms/switch median "
          f"({switch_max:.2f} ms max for {len(order)} switches incl. presentation)")

    # Presentation-only refresh: the same reference re-presented after a switch.
    def refresh() -> None:
        current = controller.workspace.bibleTranslation.lower()
        next_key = "niv" if current != "niv" else "kjv"
        controller.workspace.setBibleTranslation(next_key)
        present = controller.workspace.bibleRowForReference("John 3:16")
        controller._present_row(present, PresentationOrigin.MANUAL,
                                manual_override=False)

    refresh_median, refresh_max = _measure(refresh, 100)
    print(f"refresh:  {refresh_median:.3f} ms/presentation median "
          f"({refresh_max:.2f} ms max)")


if __name__ == "__main__":
    main()
