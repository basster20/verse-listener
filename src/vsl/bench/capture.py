"""Capture operator and output-window screenshots at the required sizes.

Every capture is a real grab of a live Qt Quick window. The runner also compares
the two outputs for pixel identity at the same size (synchronization evidence)
and records the image hashes in ``manifest.json``.
"""

from __future__ import annotations

from .samples import SAMPLE_VERSES

import json
import platform
import sys
import time
from pathlib import Path

from PySide6.QtCore import QTimer, qVersion

from .samples import GENESIS_1_1, GENESIS_1_1_5
from .util import pump, qimage_hash

PRACTICAL_SIZES = [(1920, 1080), (1280, 720), (1024, 768), (800, 600)]
ASPECT_SIZES = [(1000, 563), (1000, 750), (1000, 422), (563, 1000)]
ASPECTS = ["16:9", "4:3", "2.37:1", "9:16"]
THEME_SWEEP = [
    "selah",
    "stage-monitor",
    "uptc",
    "uptl",
    "lower-third",
    "traditional",
    "modern",
    "youth",
]


def _grab(view, path: Path) -> dict:
    image = view.grabWindow()
    image.save(str(path), "PNG")
    return {
        "path": str(path),
        "width": image.width(),
        "height": image.height(),
        "device_pixel_ratio": view.devicePixelRatio(),
        "hash": qimage_hash(image),
    }


def _arrange_for_desktop(controller, operator) -> dict:
    """Tile the three windows so a human can see them on one screen."""

    screen = operator.screen()
    available = screen.availableGeometry()
    operator_size = (min(1360, max(900, available.width() - 320)), min(850, available.height() - 60))
    operator.setPosition(available.x(), available.y())
    operator.resize(*operator_size)

    right_x = available.x() + operator_size[0] + 8
    right_width = max(320, available.x() + available.width() - right_x - 8)
    tile_height = max(180, right_width * 9 // 16)
    for index, channel_id in enumerate(("presentation", "hdmi")):
        view = controller.outputs.view(channel_id)
        if view is None:
            continue
        view.setPosition(right_x, available.y() + index * (tile_height + 8))
        view.resize(right_width, tile_height)
    return {
        "screen": screen.name(),
        "available": [available.width(), available.height()],
        "logical_dpr": screen.devicePixelRatio(),
        "operator": list(operator_size),
        "output_tile": [right_width, tile_height],
    }


def run_capture(app, controller, operator, out_dir: Path) -> int:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    manifest: dict = {
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "platform": platform.platform(),
        "qt": qVersion(),
        "python": sys.version.split()[0],
        "captures": [],
        "sync_checks": [],
    }

    controller.ui.openOverlay("")
    controller.presentation.restoreAll()
    controller.presentation.present(SAMPLE_VERSES[0])
    if not controller.outputs.openChannels:
        controller.outputs.openDefaultOutputs()

    pump(700)
    manifest["arrangement"] = _arrange_for_desktop(controller, operator)
    pump(450)

    operator.resize(1360, 850)
    pump(350)
    manifest["captures"].append({"label": "operator", **_grab(operator, out / "operator.png")})

    output = controller.outputs.view("presentation")
    hdmi = controller.outputs.view("hdmi")

    for width, height in PRACTICAL_SIZES:
        controller.outputs.resizeWindow("presentation", width, height)
        controller.outputs.resizeWindow("hdmi", width, height)
        pump(280)
        entry = _grab(output, out / f"output_short_{width}x{height}.png")
        entry.update({"label": "short_passage", "size": f"{width}x{height}"})
        manifest["captures"].append(entry)
        if hdmi is not None:
            twin = _grab(hdmi, out / f"hdmi_short_{width}x{height}.png")
            manifest["sync_checks"].append(
                {
                    "size": f"{width}x{height}",
                    "presentation": entry["hash"],
                    "hdmi": twin["hash"],
                    "identical": entry["hash"] == twin["hash"],
                }
            )

    controller.presentation.present(GENESIS_1_1_5)
    for width, height in ASPECT_SIZES:
        controller.outputs.resizeWindow("presentation", width, height)
        pump(280)
        entry = _grab(output, out / f"output_long_{width}x{height}.png")
        entry.update({"label": "long_passage", "size": f"{width}x{height}"})
        manifest["captures"].append(entry)

    # The full layout matrix. The output windows are the slide, so each aspect
    # is exercised as a window with that shape inside the practical size:
    # every size x aspect x passage, on both outputs.
    screen = operator.screen()
    available = screen.availableGeometry()
    max_width = min(1400, available.width() - 60)
    max_height = min(760, available.height() - 90)
    ratios = {"16:9": 16 / 9, "4:3": 4 / 3, "2.37:1": 2.37, "9:16": 9 / 16}
    manifest["matrix"] = []
    for passage_label, verse in (("short", GENESIS_1_1), ("long", GENESIS_1_1_5)):
        controller.presentation.present(verse)
        pump(240)
        for width, height in PRACTICAL_SIZES:
            for aspect, ratio in ratios.items():
                box_w = min(width, max_width)
                box_h = min(height, max_height)
                if box_w / box_h > ratio:
                    tile_w = int(box_h * ratio)
                    tile_h = box_h
                else:
                    tile_w = box_w
                    tile_h = int(box_w / ratio)
                controller.outputs.resizeWindow("presentation", tile_w, tile_h)
                controller.outputs.resizeWindow("hdmi", tile_w, tile_h)
                pump(320)
                tag = aspect.replace(":", "x")
                entry = _grab(output, out / f"matrix_{passage_label}_{width}x{height}_{tag}.png")
                entry.update(
                    {
                        "label": f"matrix:{passage_label}",
                        "box": f"{width}x{height}",
                        "window": f"{tile_w}x{tile_h}",
                        "aspect": aspect,
                    }
                )
                manifest["captures"].append(entry)
                manifest["matrix"].append(
                    {"passage": passage_label, "box": f"{width}x{height}", "window": f"{tile_w}x{tile_h}", "aspect": aspect}
                )
                if hdmi is not None:
                    twin = _grab(hdmi, out / f"matrix_hdmi_{passage_label}_{width}x{height}_{tag}.png")
                    identical = entry["hash"] == twin["hash"]
                    if not identical:
                        pump(350)
                        entry = _grab(output, out / f"matrix_{passage_label}_{width}x{height}_{tag}.png")
                        twin = _grab(hdmi, out / f"matrix_hdmi_{passage_label}_{width}x{height}_{tag}.png")
                        identical = entry["hash"] == twin["hash"]
                    manifest["sync_checks"].append(
                        {
                            "size": f"{tile_w}x{tile_h}",
                            "box": f"{width}x{height}",
                            "aspect": aspect,
                            "passage": passage_label,
                            "presentation": entry["hash"],
                            "hdmi": twin["hash"],
                            "identical": identical,
                        }
                    )
    controller.presentation.present(SAMPLE_VERSES[0])
    pump(200)

    controller.outputs.resizeWindow("presentation", 1280, 720)
    controller.outputs.resizeWindow("hdmi", 1280, 720)
    for theme_id in THEME_SWEEP:
        controller.themes.selectById(theme_id)
        pump(260)
        entry = _grab(output, out / f"theme_{theme_id}.png")
        entry.update({"label": f"theme:{theme_id}", "size": "1280x720"})
        manifest["captures"].append(entry)

    # Exercise the image + overlay path on the live theme (no built-in uses an
    # image: the VSL card set is all gradients).
    live = controller.themes.activeTheme
    live.backgroundType = 2  # ThemeModel enum: solid / gradient / image
    live.backgroundImage = controller.demoBackground
    pump(320)
    entry = _grab(output, out / "theme_image_background.png")
    entry.update({"label": "image_background", "size": "1280x720"})
    manifest["captures"].append(entry)

    controller.themes.selectById("selah")
    controller.presentation.present(SAMPLE_VERSES[0])
    controller.outputs.resizeWindow("presentation", 1280, 720)
    pump(320)

    if hdmi is not None:
        manifest["hdmi_size"] = f"{hdmi.width()}x{hdmi.height()}"

    (out / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"captured {len(manifest['captures'])} images into {out}")
    print(f"sync checks: {manifest['sync_checks']}")

    QTimer.singleShot(0, app.quit)
    return 0
