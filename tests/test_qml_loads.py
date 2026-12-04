"""QML integration smoke tests: the real operator and output windows load."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtQuick import QQuickView
from PySide6.QtTest import QTest

from vsl.application.app import AppController
from vsl.bench.samples import SAMPLE_VERSES

ROOT = Path(__file__).resolve().parents[1]
QML = ROOT / "qml"


def _controller(data_dir: Path) -> AppController:
    return AppController(ROOT, data_dir, open_outputs=False)


def test_operator_window_loads_and_renders(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    view = QQuickView()
    view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    view.rootContext().setContextProperty("App", controller)
    view.rootContext().setContextProperty("Design", controller.design)
    view.setSource(QUrl.fromLocalFile(str(QML / "Main.qml")))

    assert view.status() == QQuickView.Status.Ready, [error.toString() for error in view.errors()]
    view.resize(1440, 900)
    view.show()
    QTest.qWait(350)
    image = view.grabWindow()
    assert not image.isNull()
    assert image.width() == 1440
    view.close()
    view.deleteLater()


def test_output_window_loads_and_follows_channel_mode(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    controller.presentation.present(SAMPLE_VERSES[2])
    view = QQuickView()
    view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    view.rootContext().setContextProperty("App", controller)
    view.rootContext().setContextProperty("Design", controller.design)
    view.rootContext().setContextProperty("channel", controller.presentation.channel("presentation"))
    view.setSource(QUrl.fromLocalFile(str(QML / "outputs" / "OutputWindow.qml")))
    assert view.status() == QQuickView.Status.Ready, [error.toString() for error in view.errors()]

    view.resize(640, 360)
    view.show()
    QTest.qWait(250)
    live = view.grabWindow()
    assert live.pixelColor(4, 4).name() == controller.themes.activeTheme.backgroundColor

    controller.presentation.clearChannel("presentation")
    QTest.qWait(250)
    cleared = view.grabWindow()
    black = cleared.pixelColor(4, 4)
    assert (black.red(), black.green(), black.blue()) == (0, 0, 0)

    controller.presentation.restoreChannel("presentation")
    QTest.qWait(250)
    restored = view.grabWindow()
    assert restored.pixelColor(4, 4).name() == controller.themes.activeTheme.backgroundColor

    view.close()
    view.deleteLater()


def _find_by_name(view: QQuickView, object_name: str):
    stack = [view.contentItem()]
    while stack:
        item = stack.pop()
        if item is None:
            continue
        if item.objectName() == object_name:
            return item
        stack.extend(item.childItems())
    return None


def test_reference_browser_caption_follows_the_presented_passage(qapp, data_dir: Path) -> None:
    """The caption above the verse list tracks the passage, not a fixed book."""

    controller = _controller(data_dir)
    view = QQuickView()
    view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    view.rootContext().setContextProperty("App", controller)
    view.rootContext().setContextProperty("Design", controller.design)
    view.setSource(QUrl.fromLocalFile(str(QML / "Main.qml")))
    assert view.status() == QQuickView.Status.Ready, [error.toString() for error in view.errors()]
    view.resize(1440, 900)
    view.show()
    QTest.qWait(300)

    controller.ui.setFeature("scriptures")
    QTest.qWait(250)

    psalm_index = next(index for index, verse in enumerate(SAMPLE_VERSES) if verse.reference == "Psalm 23:1-4")
    controller.presentation.present(SAMPLE_VERSES[psalm_index])
    QTest.qWait(250)
    caption = _find_by_name(view, "chapterCaption")
    assert caption is not None
    assert caption.property("text") == "PSALM 23"

    controller.presentation.present(SAMPLE_VERSES[0])
    QTest.qWait(250)
    assert caption.property("text") == "GENESIS 1"

    view.close()
    view.deleteLater()


def test_selecting_a_theme_changes_the_live_output_colour(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    controller.presentation.present(SAMPLE_VERSES[0])
    view = QQuickView()
    view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    view.rootContext().setContextProperty("App", controller)
    view.rootContext().setContextProperty("Design", controller.design)
    view.rootContext().setContextProperty("channel", controller.presentation.channel("hdmi"))
    view.setSource(QUrl.fromLocalFile(str(QML / "outputs" / "OutputWindow.qml")))
    view.resize(480, 270)
    view.show()
    QTest.qWait(250)

    before = view.grabWindow().pixelColor(3, 3)
    controller.themes.selectById("uptc")
    QTest.qWait(300)
    image = view.grabWindow()
    after = image.pixelColor(3, 3)
    # UPTC is the youth preset: a blue gradient (#1e3a8a -> #3b82f6).
    assert after != before
    assert after.blue() > 100 and after.blue() > after.red()

    view.close()
    view.deleteLater()
