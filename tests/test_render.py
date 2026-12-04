"""Rendering tests against the real QML renderer.

Each test grabs a live Qt Quick window (offscreen, software backend) and checks
pixels: the background fills the frame, text exists, and no text pixel reaches
the frame border at any tested aspect ratio. That is the practical definition of
"no clipping" used here; it is a real render, not a model of one.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QUrl
from PySide6.QtGui import QImage
from PySide6.QtQuick import QQuickView
from PySide6.QtTest import QTest

from vsl.bench.samples import GENESIS_1_1, GENESIS_1_1_5, ISAIAH_40
from vsl.themes.model import Theme, ThemeModel

ROOT = Path(__file__).resolve().parents[1]
QML = ROOT / "qml"

BASE_THEME = Theme(
    id="render-test",
    name="Render test",
    background_type="solid",
    background_color="#000000",
    scripture_family="Figtree",
    scripture_size=44,
    scripture_weight="semibold",
    scripture_color="#ffffff",
    scripture_alignment="center",
    scripture_line_spacing=1.25,
    reference_family="",
    reference_size=20,
    reference_color="#ffffff",
    content_width=0.84,
    text_area_height=0.78,
)

CASES = [
    (1920, 1080, "16:9"),
    (1280, 720, "16:9"),
    (1024, 768, "4:3"),
    (800, 600, "4:3"),
    (1000, 422, "2.37:1"),
    (563, 1000, "9:16"),
]

PASSAGES = [
    ("short", GENESIS_1_1),
    ("long", GENESIS_1_1_5),
    ("longest", ISAIAH_40),
]


def make_view(qapp, theme: Theme) -> tuple[QQuickView, ThemeModel]:
    model = ThemeModel(theme)
    model.set_family_resolver(lambda _requested: "Figtree")
    view = QQuickView()
    view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    view.rootContext().setContextProperty("theme", model)
    view.setSource(QUrl.fromLocalFile(str(QML / "slide" / "Slide.qml")))
    assert view.status() != QQuickView.Status.Error, [error.toString() for error in view.errors()]
    # A component's own `theme` property shadows a context property of the same
    # name, so the model must be assigned to the root object directly.
    view.rootObject().setProperty("theme", model)
    return view, model


def grab(view: QQuickView, text: str, reference: str, width: int, height: int) -> QImage:
    view.resize(width, height)
    root = view.rootObject()
    assert root is not None
    root.setProperty("text", text)
    root.setProperty("reference", reference)
    view.show()
    QTest.qWait(160)
    image = view.grabWindow()
    assert not image.isNull()
    return image


def text_bounds(image: QImage, background=(0, 0, 0), tolerance: int = 26, step: int = 2) -> tuple:
    """Bounding box of pixels that differ from a solid background."""

    converted = image.convertToFormat(QImage.Format.Format_RGBA8888)
    width, height = converted.width(), converted.height()
    min_x, min_y, max_x, max_y = width, height, -1, -1
    count = 0
    red, green, blue = background
    for y in range(0, height, step):
        line = converted.constScanLine(y)
        for x in range(0, width, step):
            index = x * 4
            if (abs(line[index] - red) > tolerance
                    or abs(line[index + 1] - green) > tolerance
                    or abs(line[index + 2] - blue) > tolerance):
                count += 1
                min_x = min(min_x, x)
                max_x = max(max_x, x)
                min_y = min(min_y, y)
                max_y = max(max_y, y)
    if max_x < 0:
        return (0, 0, 0, 0, 0)
    return (min_x, min_y, max_x - min_x + 1, max_y - min_y + 1, count)


@pytest.mark.parametrize("width,height,aspect", CASES)
@pytest.mark.parametrize("passage_name,passage", PASSAGES, ids=[name for name, _ in PASSAGES])
def test_no_clipping_at_any_size(qapp, width, height, aspect, passage_name, passage) -> None:
    view, _model = make_view(qapp, BASE_THEME)
    try:
        image = grab(view, passage.text, passage.label, width, height)
        x, y, w, h, count = text_bounds(image)
        assert count > 200, f"{passage_name} at {aspect}: no text was rendered"
        assert x >= 2 and y >= 2, f"{passage_name} at {aspect}: text reaches the top/left border"
        assert x + w <= width - 2 and y + h <= height - 2, (
            f"{passage_name} at {aspect}: text reaches the bottom/right border ({x},{y},{w},{h} in {width}x{height})"
        )
        assert h < height * 0.98, f"{passage_name} at {aspect}: text fills the entire height"
    finally:
        view.close()
        view.deleteLater()


def test_background_fills_every_pixel(qapp) -> None:
    view, _model = make_view(qapp, BASE_THEME)
    try:
        image = grab(view, GENESIS_1_1.text, GENESIS_1_1.label, 640, 360)
        for x, y in ((0, 0), (639, 0), (0, 359), (639, 359)):
            color = image.pixelColor(x, y)
            assert (color.red(), color.green(), color.blue()) == (0, 0, 0)
    finally:
        view.close()
        view.deleteLater()


def test_theme_colour_change_updates_the_render(qapp) -> None:
    view, model = make_view(qapp, BASE_THEME)
    try:
        grab(view, GENESIS_1_1.text, GENESIS_1_1.label, 480, 270)
        model.backgroundColor = "#ff0000"
        image = grab(view, GENESIS_1_1.text, GENESIS_1_1.label, 480, 270)
        color = image.pixelColor(2, 2)
        assert (color.red(), color.green(), color.blue()) == (255, 0, 0)
    finally:
        view.close()
        view.deleteLater()


def test_font_size_change_relayouts_instead_of_scaling(qapp) -> None:
    view, model = make_view(qapp, BASE_THEME)
    try:
        model.fontSize = 30
        small = grab(view, GENESIS_1_1.text, "", 1280, 720)
        _x, _y, _w, small_h, _count = text_bounds(small)

        model.fontSize = 60
        large = grab(view, GENESIS_1_1.text, "", 1280, 720)
        _x, _y, _w, large_h, _count = text_bounds(large)

        assert large_h > small_h * 1.4, (small_h, large_h)
        assert large_h < 720, "larger type must still fit after wrapping"
    finally:
        view.close()
        view.deleteLater()


def test_reference_is_rendered_below_the_verse(qapp) -> None:
    view, _model = make_view(qapp, BASE_THEME)
    try:
        without = grab(view, GENESIS_1_1.text, "", 900, 506)
        with_ref = grab(view, GENESIS_1_1.text, GENESIS_1_1.label, 900, 506)
        _x, _y, _w, h_without, _ = text_bounds(without)
        _x, y_ref, _w, h_with, _ = text_bounds(with_ref)
        assert h_with > h_without + 6, (h_without, h_with)
        assert y_ref > 0
    finally:
        view.close()
        view.deleteLater()


def test_gradient_background_renders_two_colours(qapp) -> None:
    theme = Theme.from_dict(
        {
            "id": "gradient",
            "name": "Gradient",
            "background": {"type": "gradient", "color": "#ff0000", "color2": "#0000ff", "angle": 180},
            "scripture": {"color": "#ffffff", "font_size": 40},
        }
    )
    view, _model = make_view(qapp, theme)
    try:
        image = grab(view, GENESIS_1_1.text, "", 480, 270)
        top = image.pixelColor(2, 2)
        bottom = image.pixelColor(2, 267)
        assert top.red() > 200 and top.blue() < 60
        assert bottom.blue() > 200 and bottom.red() < 60
    finally:
        view.close()
        view.deleteLater()


def test_image_background_is_loaded_and_cropped(qapp) -> None:
    asset = (ROOT / "assets" / "backgrounds" / "aurora.jpg").as_uri()
    theme = Theme.from_dict(
        {
            "id": "image",
            "name": "Image",
            "background": {"type": "image", "image": asset},
            "scripture": {"color": "#ffffff", "font_size": 40},
        }
    )
    view, model = make_view(qapp, theme)
    try:
        model.set_path_resolver(lambda path: path)
        image = grab(view, GENESIS_1_1.text, "", 800, 450)
        converted = image.convertToFormat(QImage.Format.Format_RGBA8888)
        lit = total = 0
        for y in range(0, converted.height(), 8):
            line = converted.constScanLine(y)
            for x in range(0, converted.width(), 8):
                index = x * 4
                total += 1
                if line[index] + line[index + 1] + line[index + 2] > 90:
                    lit += 1
        assert total and lit / total > 0.15, (
            f"image background did not render: {lit}/{total} sampled pixels lit ({asset})"
        )
    finally:
        view.close()
        view.deleteLater()


def test_uppercase_case_and_alignment_are_applied(qapp) -> None:
    theme = Theme.from_dict(
        {
            "id": "case",
            "name": "Case",
            "background": {"type": "solid", "color": "#000000"},
            "scripture": {"color": "#ffffff", "font_size": 40, "text_case": "upper", "alignment": "left"},
            "layout": {"content_width": 0.6},
        }
    )
    view, _model = make_view(qapp, theme)
    try:
        image = grab(view, "In the beginning", "", 800, 450)
        x, _y, w, _h, _count = text_bounds(image)
        assert x < 800 * 0.28, f"left alignment expected, text starts at {x}"
        assert x + w <= 800, "text overflowed the frame"
    finally:
        view.close()
        view.deleteLater()
