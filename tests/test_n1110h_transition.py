"""N-1.11.0H shared presentation transition: continuous frames, preserved state."""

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


def _brightness(image) -> float:
    total = 0
    count = 0
    for y in range(0, image.height(), 6):
        for x in range(0, image.width(), 6):
            colour = image.pixelColor(x, y)
            total += (colour.red() + colour.green() + colour.blue()) / 3
            count += 1
    return total / max(1, count)


def _digest(image) -> bytes:
    return image.bits().tobytes()


def test_crossfade_keeps_every_program_frame_visible(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    controller.presentation.present(SAMPLE_VERSES[0])
    view = QQuickView()
    view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    view.rootContext().setContextProperty("App", controller)
    view.rootContext().setContextProperty("Design", controller.design)
    view.rootContext().setContextProperty(
        "channel", controller.presentation.channel("presentation")
    )
    view.setSource(QUrl.fromLocalFile(str(QML / "outputs" / "OutputWindow.qml")))
    assert view.status() == QQuickView.Status.Ready, [e.toString() for e in view.errors()]
    view.resize(320, 180)
    view.show()
    QTest.qWait(350)

    before = view.grabWindow()
    old_text = controller.presentation.text
    controller.presentation.present(SAMPLE_VERSES[5])
    QTest.qWait(40)
    early = view.grabWindow()
    QTest.qWait(100)
    middle = view.grabWindow()
    QTest.qWait(220)
    after = view.grabWindow()

    # No frame in the transition is black/empty, and the outgoing verse is
    # still composed underneath the incoming one.
    assert min(_brightness(before), _brightness(early),
               _brightness(middle), _brightness(after)) > 10.0
    assert _digest(early) != _digest(after)
    assert _digest(before) != _digest(after)

    # State, not just pixels, changed once and the prior verse was not reset.
    assert controller.presentation.text != old_text
    controller.presentation.present(SAMPLE_VERSES[0])
    assert controller.presentation.text == old_text
    assert controller.presentation.channel("presentation").mode == "live"


def test_black_and_clear_preserve_the_same_underlying_verse(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    controller.presentation.present(SAMPLE_VERSES[3])
    reference = controller.presentation.reference
    text = controller.presentation.text

    controller.blackAll()
    assert controller.presentation.channel("presentation").mode == "black"
    assert (controller.presentation.reference, controller.presentation.text) == (reference, text)
    controller.restoreAll()
    assert (controller.presentation.reference, controller.presentation.text) == (reference, text)

    controller.clearAll()
    assert controller.presentation.channel("presentation").mode == "cleared"
    assert (controller.presentation.reference, controller.presentation.text) == (reference, text)
    controller.goLive()
    assert controller.presentation.channel("presentation").mode == "live"
    assert (controller.presentation.reference, controller.presentation.text) == (reference, text)
