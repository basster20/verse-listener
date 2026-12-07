"""N-1.16 interface type: one UI font, and a scale that steps with the window."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QUrl
from PySide6.QtQuick import QQuickItem, QQuickView
from PySide6.QtTest import QTest

from vsl.application import design as design_module
from vsl.application.app import AppController
from vsl.application.design import (
    UI_FAMILY_CANDIDATES,
    UI_SCALE_MAX,
    UI_SCALE_MIN,
    DesignTokens,
    round_half_up,
    scale_for_viewport,
)

ROOT = Path(__file__).resolve().parents[1]
QML = ROOT / "qml"


@pytest.mark.parametrize(
    ("size", "expected"),
    [
        ((1280, 680), 1.05),  # small laptop: the floor
        ((1366, 690), 1.05),  # height-limited
        ((1539, 780), 1.2),  # 1920x1080 at 125 %, maximized
        ((1440, 820), 1.2),
        ((1920, 1000), 1.25),  # capped
        ((2560, 1400), 1.25),
        ((900, 700), 1.0),  # narrow windows keep the original metrics
        ((0, 0), UI_SCALE_MIN),  # before the window has a size
    ],
)
def test_scale_steps_with_the_window(size, expected) -> None:
    assert scale_for_viewport(*size) == pytest.approx(expected)


def test_scale_is_bounded_and_quantized() -> None:
    seen = {scale_for_viewport(w, h) for w in range(1000, 3000, 7) for h in range(600, 1600, 11)}
    assert min(seen) >= UI_SCALE_MIN and max(seen) <= UI_SCALE_MAX
    # 0.05 steps: a window drag re-shapes the type only a few times.
    assert all(abs(round(value / 0.05) * 0.05 - value) < 1e-9 for value in seen)
    assert len(seen) <= 5


def test_rounding_matches_qml() -> None:
    # Python's round() is half-to-even; QML's Math.round is half-up.
    assert round_half_up(12.5) == 13
    assert round_half_up(10.5) == 11
    assert round_half_up(11.49) == 11


def test_ramp_keeps_its_hierarchy_at_every_scale(qapp) -> None:
    tokens = DesignTokens()
    for scale in (1.0, UI_SCALE_MIN, 1.1, 1.15, 1.2, UI_SCALE_MAX):
        tokens.set_scale(scale)
        ramp = [
            tokens.fontTiny, tokens.fontMicro, tokens.fontCaption, tokens.fontSmall,
            tokens.fontLabel, tokens.fontBody, tokens.fontTitle, tokens.fontHeading,
            tokens.fontDisplay,
        ]
        assert ramp == sorted(ramp)
        assert len(set(ramp)) >= 7, f"steps collapsed at {scale}: {ramp}"
        assert tokens.captionSize == tokens.fontSmall
    tokens.set_scale(UI_SCALE_MIN)
    assert tokens.fontCaption >= 11, "the smallest common caption is never below 11 px"


def test_scale_notifies_once_per_step(qapp) -> None:
    tokens = DesignTokens()
    scales: list[float] = []
    metrics: list[int] = []
    tokens.scaleChanged.connect(lambda: scales.append(tokens.uiScale))
    tokens.metricsChanged.connect(lambda: metrics.append(tokens.panelHeaderHeight))

    tokens.setViewport(1539, 780)
    tokens.setViewport(1545, 784)  # same step: no relayout
    tokens.setViewport(1920, 1000)
    assert scales == [1.2, 1.25]
    assert metrics == [round_half_up(57 * 1.2), round_half_up(57 * 1.25)]

    tokens.set_workspace_mode("compact")  # workspace mode still notifies metrics
    assert metrics[-1] == round_half_up(46 * 1.25)


def test_ui_family_is_a_supported_face(qapp) -> None:
    tokens = DesignTokens()
    assert tokens.uiFamily in UI_FAMILY_CANDIDATES
    # Inter's negative tracking is kept only for Inter.
    assert tokens.trackingScale == (1.0 if tokens.uiFamily.startswith("Inter") else 0.0)
    assert design_module.resolve_ui_family() == tokens.uiFamily


def _find(view: QQuickView, name: str) -> list:
    return [item for item in view.rootObject().findChildren(QQuickItem) if item.objectName() == name]


def test_operator_shell_follows_the_window(qapp, data_dir: Path) -> None:
    controller = AppController(ROOT, data_dir, open_outputs=False)
    view = QQuickView()
    view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    view.rootContext().setContextProperty("App", controller)
    view.rootContext().setContextProperty("Design", controller.design)
    view.setSource(QUrl.fromLocalFile(str(QML / "Main.qml")))
    assert view.status() == QQuickView.Status.Ready, [error.toString() for error in view.errors()]
    try:
        view.show()
        for (width, height), scale in (((1280, 680), 1.05), ((1539, 780), 1.2), ((1920, 1000), 1.25)):
            view.resize(width, height)
            QTest.qWait(250)
            assert controller.design.uiScale == pytest.approx(scale)
            tool = _find(view, "navToolButton")[0]
            label = next(item for item in tool.findChildren(QQuickItem) if item.objectName() == "navToolLabel")
            assert tool.property("width") == round_half_up(56 * scale)
            assert tool.property("height") == round_half_up(42 * scale)
            assert label.property("font").pixelSize() == round_half_up(10 * scale)
            assert label.property("font").family() == controller.design.uiFamily
            # Every tool button still fits inside the navigation bar.
            navbar_height = view.rootObject().childItems()[0].property("height")
            assert navbar_height >= tool.property("height") + 16
    finally:
        view.close()
        view.deleteLater()
