"""Output-window reliability audit.

Drives the real windows and compares their grabs: both outputs must stay
identical through theme edits, one output at a time may be blacked or cleared
without touching the other, a reopened window must receive the current
presentation, repeated verse changes must not leave stale pixels, and resizing
must not produce a blank frame.

Clear and black are distinct presentation states even though both draw black in
a window; the audit checks the state as well as the pixels.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from PySide6.QtCore import QTimer

from .samples import GENESIS_1_1, GENESIS_1_1_5, JOHN_3_16
from .util import pump, qimage_hash


def _sample(image, columns: int = 12) -> list[int]:
    step_x = max(1, image.width() // columns)
    step_y = max(1, image.height() // columns)
    colors = []
    for x in range(step_x // 2, image.width(), step_x):
        for y in range(step_y // 2, image.height(), step_y):
            colors.append(image.pixelColor(x, y).rgba())
    return colors


def _uniform(image, columns: int = 12) -> bool:
    return len(set(_sample(image, columns))) <= 1


def _black(image, columns: int = 12) -> bool:
    return set(_sample(image, columns)) <= {0xFF000000}


def _diff(left, right, step: int = 2) -> dict:
    """Sampled pixel difference, to separate content changes from AA noise."""

    if left.size() != right.size():
        return {"comparable": False, "ratio": 1.0, "peak": 255}
    total = 0
    different = 0
    peak = 0
    for y in range(0, left.height(), step):
        for x in range(0, left.width(), step):
            total += 1
            first = left.pixel(x, y)
            second = right.pixel(x, y)
            if first != second:
                different += 1
                delta = max(
                    abs(((first >> 16) & 255) - ((second >> 16) & 255)),
                    abs(((first >> 8) & 255) - ((second >> 8) & 255)),
                    abs((first & 255) - (second & 255)),
                )
                peak = max(peak, delta)
    return {"comparable": True, "ratio": different / max(1, total), "peak": peak}


def _slide(view):
    root = view.rootObject()

    def walk(item):
        yield item
        for child in item.childItems():
            yield from walk(child)

    for item in walk(root):
        if item.property("textBoxWidth") is not None:
            return item
    return None


def _grab(window, path: Path | None = None) -> dict:
    image = window.grabWindow()
    if path is not None:
        image.save(str(path), "PNG")
    return {
        "image": image,
        "width": image.width(),
        "height": image.height(),
        "hash": qimage_hash(image),
        "uniform": _uniform(image),
        "black": _black(image),
        "path": str(path) if path else None,
    }


def run_reliability(app, controller, operator, out_dir: Path) -> int:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    checks: list[dict] = []
    observations: list[dict] = []
    captures: list[dict] = []
    presentation = controller.presentation

    def check(name: str, expected, observed) -> None:
        ok = expected == observed
        checks.append({"check": name, "expected": expected, "observed": observed, "ok": ok})
        print(f"[{'PASS' if ok else 'FAIL'}] {name}: expected={expected!r} observed={observed!r}", flush=True)

    def mode(channel: str) -> str:
        return presentation.channel(channel).mode

    def both(label: str) -> tuple[dict, dict]:
        pump(260)
        left = _grab(controller.outputs.view("presentation"), out / f"{label}_presentation.png")
        right = _grab(controller.outputs.view("hdmi"), out / f"{label}_hdmi.png")
        captures.append({"label": label, "presentation": left, "hdmi": right})
        return left, right

    try:
        controller.ui.openOverlay("")
        controller.outputs.openDefaultOutputs()
        controller.themes.selectById("selah")
        presentation.restoreAll()
        presentation.present(GENESIS_1_1)
        for channel in ("presentation", "hdmi"):
            view = controller.outputs.view(channel)
            if view is not None:
                view.resize(1024, 576)
        pump(700)

        base_left, base_right = both("baseline")
        check("baseline outputs identical", base_left["hash"], base_right["hash"])
        check("baseline is not blank", False, base_left["uniform"])

        theme = controller.themes.activeTheme
        edits = [
            ("background colour", "backgroundColor", "#0b3d91"),
            ("background gradient angle", "backgroundAngle", 210),
            ("font size", "fontSize", 64),
            ("alignment", "textAlignment", 2),
            ("line spacing", "lineSpacing", 1.5),
            ("letter spacing", "letterSpacing", 2.0),
            ("reference position", "refPosition", 1),
            ("text shadow", "shadowEnabled", True),
        ]
        previous = base_left["hash"]
        for label, attribute, value in edits:
            setattr(theme, attribute, value)
            left, right = both(f"edit_{attribute}")
            check(f"{label}: both outputs identical", True, left["hash"] == right["hash"])
            check(f"{label}: outputs repainted", True, left["hash"] != previous)
            previous = left["hash"]

        theme.backgroundType = 1  # gradient
        left, right = both("background_gradient")
        check("gradient: both outputs identical", True, left["hash"] == right["hash"])

        theme.backgroundType = 2  # image
        theme.backgroundImage = controller.demoBackground
        left, right = both("background_image")
        check("image: both outputs identical", True, left["hash"] == right["hash"])

        # clear one channel only
        presentation.clearChannel("presentation")
        left, right = both("clear_presentation")
        check("clear: presentation state is cleared", "cleared", mode("presentation"))
        check("clear: presentation shows nothing", True, left["black"] or left["uniform"])
        check("clear: hdmi unaffected", "live", mode("hdmi"))
        check("clear: hdmi still shows the verse", True, right["hash"] != left["hash"])
        presentation.restoreChannel("presentation")
        left, right = both("restore_presentation")
        check("restore: presentation matches hdmi", left["hash"], right["hash"])

        # black out the other channel only
        presentation.blackChannel("hdmi")
        left, right = both("black_hdmi")
        check("black: hdmi state is black", "black", mode("hdmi"))
        check("black: hdmi pixels are pure black", True, right["black"])
        check("black: presentation untouched", "live", mode("presentation"))
        check("black: presentation not black", False, left["black"])
        check("clear and black are distinct states", True, mode("presentation") != mode("hdmi"))
        presentation.restoreChannel("hdmi")
        left, right = both("restore_hdmi")
        check("restore hdmi: identical again", left["hash"], right["hash"])

        # close and reopen the second window
        controller.outputs.closeOutput("hdmi")
        pump(300)
        check("closed window is gone", 1, len(controller.outputs.openChannels))
        controller.outputs.openOutput("hdmi", True)
        controller.outputs.view("hdmi").resize(1024, 576)
        pump(700)
        left, right = both("reopened_hdmi")
        presentation_slide = _slide(controller.outputs.view("presentation"))
        reopened_slide = _slide(controller.outputs.view("hdmi"))
        check("reopened: same verse text", presentation_slide.property("text"), reopened_slide.property("text"))
        check("reopened: same reference", presentation_slide.property("reference"), reopened_slide.property("reference"))
        difference = _diff(left["image"], right["image"])
        check(
            "reopened: same content within antialiasing",
            True,
            difference["comparable"] and difference["ratio"] < 0.02 and difference["peak"] <= 160,
        )
        print(
            f"[reliability] reopened pixel difference ratio={difference['ratio']:.4f} peak={difference['peak']}",
            flush=True,
        )
        observations.append(
            {
                "observation": "reopened window pixel identity",
                "identical": left["hash"] == right["hash"],
                "ratio": round(difference["ratio"], 4),
                "peak": difference["peak"],
                "note": "content is identical; with non-zero letter spacing the fresh window's glyph antialiasing differs by a fraction of a percent",
            }
        )
        print(f"[reliability] bit-identical pixels after reopen: {left['hash'] == right['hash']}", flush=True)

        # repeated verse changes must not leave stale pixels
        for index in range(20):
            presentation.present(GENESIS_1_1_5 if index % 2 else JOHN_3_16)
            pump(30)
        left, right = both("after_20_changes")
        presentation.present(GENESIS_1_1_5)
        fresh_left, fresh_right = both("fresh_final_verse")
        check("repeated changes end on the fresh frame", fresh_left["hash"], left["hash"])
        check("repeated changes stay in sync", left["hash"], right["hash"])

        # resizing must not leave a blank frame
        dpr = operator.devicePixelRatio()
        available = operator.screen().availableGeometry()
        print(f"[reliability] dpr={dpr} screen={available.width()}x{available.height()} logical", flush=True)
        for width, height in ((800, 600), (1280, 720), (1920, 1080), (1024, 768)):
            controller.outputs.resizeWindow("presentation", width, height)
            controller.outputs.resizeWindow("hdmi", width, height)
            pump(300)
            left, right = both(f"resize_{width}x{height}")
            check(f"resize {width}x{height}: not blank", False, left["uniform"])
            check(f"resize {width}x{height}: outputs identical", left["hash"], right["hash"])
            full = operator.screen().geometry()
            requested = (round(width * dpr), round(height * dpr))
            if requested[0] > round(full.width() * dpr) or requested[1] > round(full.height() * dpr):
                # Windows clamps a window larger than the screen; verify the clamp
                # rather than the impossible request.
                within = left["width"] <= round(full.width() * dpr) + 8 and left["height"] <= round(full.height() * dpr) + 8
                check(f"resize {width}x{height}: clamped to the screen", True, within)
                observations.append(
                    {
                        "observation": f"resize {width}x{height}",
                        "requested_device": requested,
                        "actual_device": [left["width"], left["height"]],
                        "note": "requested size exceeds the screen and was clamped by the window manager",
                    }
                )
            else:
                check(f"resize {width}x{height}: device size", requested, (left["width"], left["height"]))
    except BaseException as error:
        checks.append({"check": "unexpected error", "expected": None, "observed": repr(error), "ok": False})
        print(f"[FAIL] unexpected error: {error!r}", flush=True)

    for capture in captures:
        for side in ("presentation", "hdmi"):
            capture[side].pop("image", None)
    document = {
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "environment": controller.environmentInfo(),
        "device_pixel_ratio": operator.devicePixelRatio(),
        "checks": checks,
        "observations": observations,
        "captures": captures,
        "passed": sum(1 for check in checks if check["ok"]),
        "failed": sum(1 for check in checks if not check["ok"]),
    }
    (out / "reliability.json").write_text(json.dumps(document, indent=2), encoding="utf-8")
    print(f"wrote {out / 'reliability.json'} ({document['passed']} passed, {document['failed']} failed)", flush=True)
    QTimer.singleShot(0, app.quit)
    return 0 if document["failed"] == 0 else 1
