"""Drive the workspace splitters like an operator, including popup and restart."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPoint, Qt, QUrl
from PySide6.QtQuick import QQuickView
from PySide6.QtTest import QTest

from vsl.application.app import AppController
from vsl.application.layout import WorkspaceLayout

ROOT = Path(__file__).resolve().parents[1]
QML = ROOT / "qml"


def _load(data_dir: Path):
    controller = AppController(ROOT, data_dir, open_outputs=False)
    view = QQuickView()
    view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    view.rootContext().setContextProperty("App", controller)
    view.rootContext().setContextProperty("Design", controller.design)
    view.setSource(QUrl.fromLocalFile(str(QML / "Main.qml")))
    assert view.status() == QQuickView.Status.Ready, [e.toString() for e in view.errors()]
    view.resize(1440, 900)
    view.show()
    QTest.qWait(450)
    return controller, view


def _find(view: QQuickView, name: str):
    stack = [view.contentItem()]
    while stack:
        item = stack.pop()
        if item.objectName() == name:
            return item
        stack.extend(item.childItems())
    raise AssertionError(f"{name} not found")


def _panel(view: QQuickView, name: str):
    return _find(view, f"panel:{name}")


def _center(view: QQuickView, item):
    point = item.mapToItem(view.contentItem(), item.width() / 2, item.height() / 2)
    return QPoint(round(point.x()), round(point.y()))


def _drag(view: QQuickView, handle, dx: float = 0, dy: float = 0, steps: int = 5) -> None:
    start = _center(view, handle)
    window = start
    QTest.mouseMove(view, window)
    QTest.mousePress(view, Qt.LeftButton, Qt.NoModifier, window)
    for step in range(1, steps + 1):
        QTest.mouseMove(
            view,
            QPoint(round(start.x() + dx * step / steps), round(start.y() + dy * step / steps)),
        )
        QTest.qWait(12)
    QTest.mouseRelease(
        view,
        Qt.LeftButton,
        Qt.NoModifier,
        QPoint(round(start.x() + dx), round(start.y() + dy)),
    )
    QTest.qWait(140)


def _widths(view: QQuickView) -> dict[str, float]:
    return {
        name: _panel(view, name).width()
        for name in ("transcript", "detections", "live", "browser", "preview", "main", "queue")
    }


def _assert_no_overlap(view: QQuickView) -> None:
    groups = [
        (("transcript", "detections", "live"), "x"),
        (("browser", "preview"), "x"),
        (("main", "queue"), "y"),
    ]
    root = view.contentItem()
    for group, axis in groups:
        for first, second in zip(group, group[1:]):
            a, b = _panel(view, first), _panel(view, second)
            if axis == "x":
                gap = b.mapToItem(root, 0, 0).x() - (a.mapToItem(root, 0, 0).x() + a.width())
            else:
                gap = b.mapToItem(root, 0, 0).y() - (a.mapToItem(root, 0, 0).y() + a.height())
            assert gap >= 5.0, (first, second, gap)

    top = _panel(view, "transcript")
    bottom = _panel(view, "browser")
    gap = bottom.mapToItem(root, 0, 0).y() - (top.mapToItem(root, 0, 0).y() + top.height())
    assert gap >= 5.0, ("rows", gap)


def test_every_workspace_divider_resizes_its_neighbours(qapp, data_dir: Path) -> None:
    controller, view = _load(data_dir)
    try:
        initial = _widths(view)
        _assert_no_overlap(view)

        # Horizontal outer split: the right column narrows, the left grows.
        outer = _find(view, "split:outer")
        _drag(view, outer, dx=30)
        after_outer = _widths(view)
        assert after_outer["main"] < initial["main"] - 20
        assert after_outer["transcript"] > initial["transcript"] + 4
        assert controller.layout.outer > 0.71
        _assert_no_overlap(view)

        # The first top divider moves only transcript and detections.
        live_before = _widths(view)["live"]
        _drag(view, _find(view, "split:top-transcript"), dx=40)
        after_top = _widths(view)
        # The outer drag has already widened the left area, so the top-column
        # change is measured against the post-outer widths.
        assert after_top["transcript"] > after_outer["transcript"] + 30
        assert after_top["detections"] < after_outer["detections"] - 30
        assert abs(after_top["live"] - live_before) < 1.5

        # A very long drag stops at the detection minimum.
        _drag(view, _find(view, "split:top-detections"), dx=-500)
        assert 218 <= _widths(view)["detections"] <= 223
        _assert_no_overlap(view)

        # Vertical left split: the whole top row and browser row exchange height.
        top_height = _panel(view, "transcript").height()
        bottom_height = _panel(view, "browser").height()
        _drag(view, _find(view, "split:left-rows"), dy=40)
        assert _panel(view, "transcript").height() > top_height + 30
        assert _panel(view, "browser").height() < bottom_height - 30
        _assert_no_overlap(view)

        # Bottom horizontal split.
        browser_before = _widths(view)["browser"]
        preview_before = _widths(view)["preview"]
        _drag(view, _find(view, "split:bottom"), dx=-40)
        assert _widths(view)["browser"] < browser_before - 30
        assert _widths(view)["preview"] > preview_before + 30

        # Right column vertical split.
        main_before = _panel(view, "main").height()
        queue_before = _panel(view, "queue").height()
        _drag(view, _find(view, "split:right-rows"), dy=30)
        assert _panel(view, "main").height() > main_before + 20
        assert _panel(view, "queue").height() < queue_before - 20
        _assert_no_overlap(view)

        # Dragging far past either recovery minimum clamps instead of collapsing.
        _drag(view, outer, dx=2000)
        assert _widths(view)["main"] == 320 or abs(_widths(view)["main"] - 320) < 1.5
        _drag(view, outer, dx=-2000)
        left = _panel(view, "transcript").mapToItem(view.contentItem(), 0, 0).x()
        browser = _panel(view, "browser")
        left_edge = browser.mapToItem(view.contentItem(), 0, 0).x()
        right_edge = _panel(view, "main").mapToItem(view.contentItem(), 0, 0).x()
        assert right_edge - left_edge >= 594  # left minimum 600, minus rounding
        assert left >= 7
        _assert_no_overlap(view)
    finally:
        view.close()
        view.deleteLater()


def test_popup_and_keyboard_do_not_steal_the_resize_grab(qapp, data_dir: Path) -> None:
    controller, view = _load(data_dir)
    try:
        controller.ui.openOverlay("settings")
        QTest.qWait(250)
        assert controller.ui.overlay == "settings"
        controller.ui.closeOverlay()
        QTest.qWait(250)

        before = _widths(view)["transcript"]
        _drag(view, _find(view, "split:top-transcript"), dx=25)
        assert _widths(view)["transcript"] > before + 18

        controller.layout.reset()
        QTest.qWait(200)
        handle = _find(view, "split:bottom")
        view.requestActivate()
        handle.forceActiveFocus(Qt.TabFocusReason)
        QTest.qWait(100)
        assert handle.hasActiveFocus()
        browser_before = _widths(view)["browser"]
        QTest.keyClick(view, Qt.Key_Right)
        QTest.qWait(150)
        assert abs((_widths(view)["browser"] - browser_before) - 16) < 1.5
    finally:
        view.close()
        view.deleteLater()


def test_repeated_drags_narrow_windows_and_restart(qapp, data_dir: Path) -> None:
    controller, view = _load(data_dir)
    try:
        controller.layout.reset()
        QTest.qWait(200)
        handle = _find(view, "split:top-transcript")
        for step in range(8):
            _drag(view, handle, dx=12 if step % 2 == 0 else -12)
            _assert_no_overlap(view)
            top_row = _panel(view, "transcript").parentItem()
            assert abs(
                _widths(view)["transcript"]
                + _widths(view)["detections"]
                + _widths(view)["live"]
                + 12
                - top_row.width()
            ) < 2

        # Narrow window: the minima scale down and all three remain usable.
        view.resize(780, 780)
        QTest.qWait(350)
        _assert_no_overlap(view)
        for name, width in _widths(view).items():
            assert width >= 48, (name, width)
        before_main = _panel(view, "main").width()
        _drag(view, _find(view, "split:outer"), dx=-20)
        assert _panel(view, "main").width() > before_main + 10
        _assert_no_overlap(view)

        # Back to wide: ratios survive the window change.
        view.resize(1440, 900)
        QTest.qWait(350)
        _assert_no_overlap(view)
        controller.layout.reset()
        QTest.qWait(200)
        _drag(view, _find(view, "split:outer"), dx=25)
        saved = controller.layout.as_dict()
        assert saved["outer"] > 0.71
        view.close()
        view.deleteLater()

        # A new controller on the same data directory restores the split.
        restarted = AppController(ROOT, data_dir, open_outputs=False)
        try:
            restored = restarted.layout.as_dict()
            assert restored == saved
        finally:
            restarted.deleteLater()

        # The store itself is the same one a fresh process reads.
        assert WorkspaceLayout(data_dir).as_dict() == saved
    finally:
        try:
            view.close()
            view.deleteLater()
        except RuntimeError:
            pass
