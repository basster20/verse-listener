"""Latency benchmark for the presentation path.

Measures, for one output and for two outputs open simultaneously:

* initial verse presentation after a window opens
* consecutive verse changes (short passage)
* long multi-verse passage
* background colour change
* font family change
* font size change

Each trial waits for the frame that contains the change to swap, so the sample
is ``frameSwapped - operator action`` on a monotonic clock. See
``services/latency.py`` for exactly which milestone that is.
"""

from __future__ import annotations

from .samples import SAMPLE_VERSES

import gc
import json
import platform
import statistics
import sys
import time
import traceback
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Qt, qVersion

from .samples import (
    GENESIS_1_1,
    GENESIS_1_1_5,
    JOHN_3_16,
    PSALM_23,
)
from ..services.latency import summarize
from .util import pump, wait_for_frames

CONFIGS = [
    ("one_output", ["presentation"]),
    ("two_outputs", ["presentation", "hdmi"]),
]


class LatencyBench(QObject):
    def __init__(self, app, controller, operator, trials: int, out_dir: Path) -> None:
        super().__init__()
        self.app = app
        self.controller = controller
        self.operator = operator
        self.trials = max(1, int(trials))
        self.out_dir = Path(out_dir)
        self.recorder = controller.metrics
        self.theme = controller.themes.activeTheme
        self.results: list[dict] = []
        self.timeouts = 0
        self.exit_code = 0
        self.config_name = ""
        self.aborted = False

    # ------------------------------------------------------------------ flow

    def run(self) -> None:
        try:
            self._run()
        except BaseException:
            traceback.print_exc()
            self.exit_code = 1
        finally:
            QTimer.singleShot(50, self.app.quit)

    def _run(self) -> None:
        original = self.theme.to_theme()
        # The operator window is not needed for programmatic actions and would
        # let Windows mark an output as occluded (no frames, no frameSwapped).
        self.operator.hide()
        pump(250)

        # A generation-2 collection over tens of thousands of PySide wrappers
        # takes seconds and lands inside whatever sample is running; that was
        # measured as a fake multi-second "latency" spike. Freeze what already
        # exists, disable automatic collection and collect between cases.
        gc.collect()
        gc.freeze()
        gc.disable()
        try:
            for config_name, channels in CONFIGS:
                self.config_name = config_name
                self.controller.presentation.restoreAll()
                self.recorder.begin("window_open_first_frame", channels)
                self._open_channels(channels)
                self._place(channels)
                first = self.recorder._token
                self.recorder.markDispatch(first)
                self._wait(first)
                self._warmup()
                self._run_cases()
                if self.aborted:
                    break
        finally:
            gc.enable()
            gc.unfreeze()

        self.operator.show()
        self.theme.load(original)
        self.controller.presentation.present(SAMPLE_VERSES[0])
        self._write_report()

    def _open_channels(self, channels: list[str]) -> None:
        for channel_id in channels:
            self.controller.outputs.openOutput(channel_id, True)
        pump(250)

    def _place(self, channels: list[str]) -> None:
        """Tile the outputs side by side so neither can be fully occluded."""

        width = 760 if len(channels) > 1 else 1280
        height = round(width * 9 / 16)
        for index, channel_id in enumerate(channels):
            view = self.controller.outputs.view(channel_id)
            if view is None:
                continue
            if view.windowState() & Qt.WindowState.WindowFullScreen:
                self.controller.outputs.setFullScreen(channel_id, False)
            view.setPosition(index * (width + 8), 0)
            view.resize(width, height)
            view.show()
        pump(200)

    def _warmup(self) -> None:
        self.controller.presentation.present(GENESIS_1_1)
        pump(320)
        for channel_id in self.controller.outputs.openChannels:
            wait_for_frames(self.recorder, channel_id, 2, 1500)

    def _cases(self):
        font_a = self.theme.resolvedFontFamily
        families = [name for name in self.controller.fonts.families if name != font_a]
        font_b = families[0] if families else font_a

        def present(verse):
            def action(_iteration: int) -> None:
                self.controller.presentation.present(verse)

            return action

        def clear_then_present(verse):
            """A fresh presentation onto blank outputs: the 'initial' case.

            Preparation clears both outputs (the operator pressed Clear); the
            measured action delivers the verse *and* returns the outputs to
            live, which is the full first-paint path. The restore matters: a
            cleared channel keeps drawing black, so without it the rest of the
            run would be invisible and later colour changes would never
            repaint.
            """

            def prepare() -> None:
                self.controller.presentation.clearAll()
                pump(40)

            def action(_iteration: int) -> None:
                self.controller.presentation.present(verse)
                self.controller.presentation.restoreAll()

            return prepare, action

        def alternate_present(first, second):
            def action(iteration: int) -> None:
                self.controller.presentation.present(first if iteration % 2 == 0 else second)

            return action

        def set_property(name, values):
            def action(iteration: int) -> None:
                value = values[iteration % len(values)]
                if getattr(self.theme, name) == value:
                    # A property set to the value it already has schedules no frame,
                    # so the token could never observe a swap. Always apply a real
                    # change; otherwise the "timeout" measures a no-op, not latency.
                    value = values[(iteration + 1) % len(values)]
                setattr(self.theme, name, value)

            return action

        initial_prepare, initial_action = clear_then_present(GENESIS_1_1)
        return [
            ("initial_present_short", initial_action, False, initial_prepare),
            ("consecutive_present_short", alternate_present(GENESIS_1_1, JOHN_3_16), False, None),
            ("long_passage", alternate_present(GENESIS_1_1_5, PSALM_23), False, None),
            ("background_colour", set_property("backgroundColor", ["#002fc6", "#0b3d91"]), False, None),
            ("font_family", set_property("fontFamily", [font_a, font_b]), False, None),
            ("font_size", set_property("fontSize", [44, 64]), False, None),
        ]

    def _run_cases(self) -> None:
        for case_name, action, once, prepare in self._cases():
            collect_start = time.perf_counter()
            gc.collect()
            collect_ms = (time.perf_counter() - collect_start) * 1000
            count = 1 if once else self.trials
            samples: list[dict] = []
            case_timeouts = 0
            for iteration in range(count):
                if prepare is not None:
                    prepare()
                token, ok = self._measure(f"{self.config_name}:{case_name}", action, iteration)
                samples.extend(token.samples)
                if not ok:
                    case_timeouts += 1
                    if case_timeouts >= 3:
                        for channel_id in self.controller.outputs.openChannels:
                            view = self.controller.outputs.view(channel_id)
                            print(
                                f"[latency] {channel_id} visible={view.isVisible()} "
                                f"exposed={view.isExposed()} state={view.windowState()} "
                                f"frames={self.recorder.frameCount(channel_id)}",
                                flush=True,
                            )
                        print(
                            f"[latency] no frames for {case_name} ({self.config_name}); "
                            "the output windows stopped swapping, aborting",
                            flush=True,
                        )
                        self.aborted = True
                        break
                pump(2)
            self.timeouts += case_timeouts
            self.results.append(
                {
                    "case": case_name,
                    "config": self.config_name,
                    "requested_trials": count,
                    "samples": samples,
                    "timeouts": case_timeouts,
                    "gc_collect_ms": round(collect_ms, 2),
                }
            )
            if self.aborted:
                break

    def _measure(self, label: str, action, iteration: int):
        channels = [state.channelId for state in self.controller.outputs.views if state.open]
        token = self.recorder.begin(label, channels)
        action(iteration)
        self.recorder.markDispatch(token)
        deadline = time.monotonic() + 4.0
        while not self.recorder.poll(token):
            if time.monotonic() > deadline:
                return token, False
            pump(2)
        return token, True

    def _wait(self, token) -> None:
        deadline = time.monotonic() + 4.0
        while not self.recorder.poll(token):
            if time.monotonic() > deadline:
                self.timeouts += 1
                return
            pump(2)

    # ---------------------------------------------------------------- report

    def _write_report(self) -> None:
        self.out_dir.mkdir(parents=True, exist_ok=True)
        rows = []
        print()
        print(f"{'case':26} {'outputs':12} {'n':>3} {'median':>8} {'p95':>8} {'max':>8} {'state':>8}")
        print("-" * 84)
        for result in self.results:
            samples = result["samples"]
            total = summarize(samples)
            dispatch = summarize(samples, "dispatch_ms")
            rows.append(
                {
                    "case": result["case"],
                    "config": result["config"],
                    "summary": total,
                    "dispatch": dispatch,
                    "samples": samples,
                }
            )
            if total.get("count"):
                print(
                    f"{result['case']:26} {result['config']:12} {total['count']:3d} "
                    f"{total['median']:8.1f} {total['p95']:8.1f} {total['max']:8.1f} "
                    f"{dispatch.get('median', 0):8.1f}"
                )

        metadata = {
            "generated": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "platform": platform.platform(),
            "python": sys.version.split()[0],
            "qt": qVersion(),
            "processors": platform.processor(),
            "screen": self.operator.screen().name() if self.operator.screen() else "unknown",
            "device_pixel_ratio": self.operator.devicePixelRatio(),
            "operator_size": f"{self.operator.width()}x{self.operator.height()}",
            "output_sizes": {
                state.channelId: f"{state.width}x{state.height}" for state in self.controller.outputs.views
            },
            "trials": self.trials,
            "timeouts": self.timeouts,
            "aborted": self.aborted,
            "environment": self.controller.environmentInfo(),
            "metric": "frameSwapped minus operator action; queued to the GUI thread, so it includes delivery",
            "state_column": "dispatch median: operator action to Python/Qt state change (ms)",
            "timeout_definition": "no frameSwapped on any open channel within 4 s of the action; the harness always applies a value that differs from the current one, so a no-op cannot be counted as a timeout",
        }
        document = {"metadata": metadata, "results": rows}
        (self.out_dir / "latency.json").write_text(json.dumps(document, indent=2), encoding="utf-8")

        all_samples = [sample for result in self.results for sample in result["samples"]]
        overall = summarize(all_samples)
        print("-" * 84)
        print(
            f"overall n={overall.get('count', 0)} median={overall.get('median', 0):.1f} ms "
            f"p95={overall.get('p95', 0):.1f} ms max={overall.get('max', 0):.1f} ms "
            f"timeouts={self.timeouts}"
        )
        print(f"wrote {self.out_dir / 'latency.json'}")


def run_latency_bench(app, controller, operator, *, trials: int, out_dir: Path) -> int:
    """Entry point used by ``python -m vsl --bench-latency``."""

    bench = LatencyBench(app, controller, operator, trials, out_dir)
    QTimer.singleShot(300, bench.run)
    app.exec()
    return bench.exit_code
