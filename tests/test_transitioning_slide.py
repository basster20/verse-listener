"""The crossfade must settle on the live content, however quickly it changes.

A change back to the outgoing text inside one 240 ms fade (Next then Previous,
or a slide edit followed by reselecting the live slide) used to be ignored,
so the program canvas finished the fade on the wrong slide.
"""

from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtQuick import QQuickItem, QQuickView
from PySide6.QtTest import QTest

from vsl.application.app import AppController

ROOT = Path(__file__).resolve().parents[1]
QML = ROOT / "qml"


def _wait(predicate, timeout: float = 3.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        QTest.qWait(10)
        if predicate():
            return True
    return predicate()


def _transitioning_slide(item: QQuickItem) -> QQuickItem | None:
    for child in item.childItems():
        if child.property("backText") is not None and child.property("frontText") is not None:
            return child
    return None


def test_change_back_inside_one_fade_settles_on_the_live_slide(qapp, data_dir: Path):
    controller = AppController(ROOT, data_dir, open_outputs=False)
    view = QQuickView()
    view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    view.rootContext().setContextProperty("App", controller)
    view.rootContext().setContextProperty("Design", controller.design)
    view.setSource(QUrl.fromLocalFile(str(QML / "outputs" / "BroadcastCanvas.qml")))
    assert view.status() == QQuickView.Status.Ready, [e.toString() for e in view.errors()]
    view.resize(640, 360)
    view.show()
    QTest.qWait(150)

    deck = controller.slides
    for body in ("First body", "Second body"):
        assert deck.addSlide() is True
        assert deck.setSlideBody(body) is True
    assert deck.presentSlide(0) is True
    slide = _transitioning_slide(view.rootObject())
    assert slide is not None
    assert _wait(lambda: slide.property("progress") >= 1
                 and slide.property("frontText") == "First body")

    # Next then Previous with no event-loop turn between them: A -> B -> A.
    assert deck.nextSlide() is True
    assert deck.previousSlide() is True
    assert controller.presentation.text == "First body"
    assert _wait(lambda: slide.property("progress") >= 1)
    QTest.qWait(50)
    assert slide.property("backText") == "First body"
    assert slide.property("frontText") == "First body"
    view.close()
