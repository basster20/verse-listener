"""Slides audit: edits land on the right slide, Next follows the screen.

Covers the operator problems found in the Slides workspace audit:

* text typed for one slide was saved onto another when the selection moved
  before the editor lost focus;
* Next/Previous moved from the slide being edited, not the one on screen, and
  Next with nothing selected skipped slide 1;
* Next stopped silently at an empty slide;
* every new slide was called "New slide" and the live slide was not marked;
* an edit to the live slide gave no hint that the screen was out of date;
* no keyboard / presenter-remote control.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtQuick import QQuickItem, QQuickView
from PySide6.QtTest import QTest

from vsl.application.app import AppController

ROOT = Path(__file__).resolve().parents[1]
QML = ROOT / "qml"


def _controller(data_dir: Path) -> AppController:
    return AppController(ROOT, data_dir, open_outputs=False)


def _deck(controller: AppController, *bodies: str):
    deck = controller.slides
    for body in bodies:
        assert deck.addSlide() is True
        assert deck.setSlideBody(body) is True
    return deck


def _ids(deck) -> list[str]:
    return [row["id"] for row in deck.slides]


# ----------------------------------------------------------------- the model


def test_edits_are_saved_to_the_slide_they_were_typed_for(qapp, data_dir: Path):
    controller = _controller(data_dir)
    deck = _deck(controller, "One", "Two")
    first, second = _ids(deck)
    assert deck.selectSlide(1) is True          # operator is now on slide 2
    assert deck.setSlideBodyById(first, "One, edited") is True
    assert deck.setSlideTitleById(first, "Opening") is True
    rows = deck.slides
    assert rows[0]["body"] == "One, edited" and rows[0]["title"] == "Opening"
    assert rows[1]["body"] == "Two" and rows[1]["title"] == ""
    assert deck.selectedId == second
    assert deck.setSlideBodyById("slide-missing", "x") is False


def test_new_slides_are_named_by_their_first_line(qapp, data_dir: Path):
    controller = _controller(data_dir)
    deck = _deck(controller, "Welcome to church\nPlease stand", "")
    long_line = "A" * 60
    assert deck.addSlide() is True
    assert deck.setSlideBody(long_line) is True
    rows = deck.slides
    assert rows[0]["title"] == ""
    assert rows[0]["label"] == "Welcome to church"
    assert rows[1]["label"] == "Slide 2" and rows[1]["empty"] is True
    assert rows[2]["label"].endswith("…") and len(rows[2]["label"]) == 48
    assert deck.presentSlide(0) is True
    assert deck.message == "Welcome to church is live"


def test_next_moves_from_the_live_slide_not_the_edited_one(qapp, data_dir: Path):
    controller = _controller(data_dir)
    deck = _deck(controller, "One", "Two", "Three", "Four")
    assert deck.presentSlide(1) is True
    assert deck.selectSlide(3) is True          # editing slide 4 while 2 is live
    assert deck.nextSlide() is True
    assert controller.presentation.text == "Three"
    assert deck.liveIndex == 2 and deck.selectedIndex == 2
    assert deck.previousSlide() is True
    assert controller.presentation.text == "Two"


def test_next_skips_empty_slides_and_says_when_it_is_the_end(qapp, data_dir: Path):
    controller = _controller(data_dir)
    deck = _deck(controller, "One", "", "Three")
    assert deck.presentSlide(0) is True
    assert deck.nextSlide() is True
    assert controller.presentation.text == "Three"
    assert deck.nextSlide() is False
    assert deck.message == "This is the last slide"
    assert controller.presentation.text == "Three"
    assert deck.previousSlide() is True
    assert controller.presentation.text == "One"
    assert deck.previousSlide() is False
    assert deck.message == "This is the first slide"


def test_next_from_a_fresh_deck_starts_at_the_selected_slide(qapp, data_dir: Path):
    controller = _controller(data_dir)
    deck = _deck(controller, "One", "Two")
    assert deck.selectSlide(0) is True
    assert deck.nextSlide() is True
    assert controller.presentation.text == "Two"


def test_live_marker_and_outdated_flag(qapp, data_dir: Path):
    controller = _controller(data_dir)
    deck = _deck(controller, "One", "Two")
    first, _second = _ids(deck)
    assert not any(row["live"] for row in deck.slides)
    assert deck.presentSlide(0) is True
    assert [row["live"] for row in deck.slides] == [True, False]
    assert deck.selectedIsLive is True and deck.liveOutdated is False

    assert deck.setSlideBodyById(first, "One, corrected") is True
    assert deck.liveOutdated is True
    assert controller.presentation.text == "One"   # screen unchanged until sent
    assert deck.presentSelected() is True
    assert controller.presentation.text == "One, corrected"
    assert deck.liveOutdated is False

    # The live slide keeps its marker when it is moved.
    assert deck.moveSlideDown(0) is True
    assert [row["live"] for row in deck.slides] == [False, True]
    assert deck.liveIndex == 1

    assert deck.stopPresentation() is True
    assert not any(row["live"] for row in deck.slides)
    assert deck.liveIndex == -1


# ----------------------------------------------------------------- the screen


def _view(controller: AppController) -> QQuickView:
    view = QQuickView()
    view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    view.rootContext().setContextProperty("App", controller)
    view.rootContext().setContextProperty("Design", controller.design)
    view.setSource(QUrl.fromLocalFile(str(QML / "Main.qml")))
    assert view.status() == QQuickView.Status.Ready, [e.toString() for e in view.errors()]
    view.resize(1440, 900)
    view.show()
    controller.ui.setFeature("slides")
    QTest.qWait(300)
    return view


def _item(view: QQuickView, name: str) -> QQuickItem:
    def walk(item):
        yield item
        for child in item.childItems():
            yield from walk(child)
    for item in walk(view.contentItem()):
        if item.objectName() == name and item.isVisible():
            return item
    raise AssertionError(f"{name} not found")


def test_typing_then_changing_slide_keeps_text_on_its_own_slide(qapp, data_dir: Path):
    controller = _controller(data_dir)
    deck = _deck(controller, "One", "Two")
    assert deck.selectSlide(0) is True
    view = _view(controller)
    body = _item(view, "slideBody")
    body.forceActiveFocus()
    QTest.qWait(50)
    body.setProperty("text", "One, typed")
    # The selection moves before the editor loses focus or the save timer
    # fires (a voice "next slide", a list click).
    assert deck.selectSlide(1) is True
    QTest.qWait(400)
    rows = deck.slides
    assert rows[0]["body"] == "One, typed"
    assert rows[1]["body"] == "Two"
    assert body.property("text") == "Two"
    view.close()


def test_typing_is_saved_without_leaving_the_editor(qapp, data_dir: Path):
    controller = _controller(data_dir)
    deck = _deck(controller, "One")
    view = _view(controller)
    body = _item(view, "slideBody")
    body.forceActiveFocus()
    QTest.qWait(50)
    body.setProperty("text", "One, still typing")
    QTest.qWait(500)
    assert body.hasActiveFocus()
    assert deck.selectedBody == "One, still typing"
    view.close()


def test_present_button_tracks_the_live_slide(qapp, data_dir: Path):
    controller = _controller(data_dir)
    deck = _deck(controller, "One", "Two")
    assert deck.selectSlide(0) is True
    view = _view(controller)
    button = _item(view, "presentSlide")
    # AppButton has its own "enabled" property (it dims rather than disables).
    assert button.property("label") == "Present" and button.property("enabled")
    assert deck.presentSelected() is True
    QTest.qWait(100)
    assert button.property("label") == "Live" and not button.property("enabled")

    body = _item(view, "slideBody")
    body.forceActiveFocus()
    body.setProperty("text", "One, corrected")
    QTest.qWait(500)
    assert button.property("label") == "Update live" and button.property("enabled")
    assert _item(view, "slideLiveHint").isVisible()
    view.close()


def test_page_down_and_page_up_drive_the_deck(qapp, data_dir: Path):
    controller = _controller(data_dir)
    deck = _deck(controller, "One", "Two", "Three")
    assert deck.presentSlide(0) is True
    view = _view(controller)
    # Shortcuts fire only in the focused window, as with a real operator.
    view.requestActivate()
    assert QTest.qWaitForWindowActive(view)
    view.contentItem().forceActiveFocus()
    QTest.qWait(50)
    QTest.keyClick(view, Qt.Key_PageDown)
    QTest.qWait(100)
    assert controller.presentation.text == "Two"
    QTest.keyClick(view, Qt.Key_Right)
    QTest.qWait(100)
    assert controller.presentation.text == "Three"
    QTest.keyClick(view, Qt.Key_PageUp)
    QTest.qWait(100)
    assert controller.presentation.text == "Two"
    QTest.keyClick(view, Qt.Key_Left)
    QTest.qWait(100)
    assert controller.presentation.text == "One"
    # Moving through the deck never rewrites a slide (the selection follows
    # the live slide, and loading the editor is not typing).
    assert [row["body"] for row in deck.slides] == ["One", "Two", "Three"]

    # While typing, the keys belong to the editor.
    body = _item(view, "slideBody")
    body.forceActiveFocus()
    QTest.qWait(50)
    QTest.keyClick(view, Qt.Key_PageDown)
    QTest.qWait(100)
    assert controller.presentation.text == "One"
    view.close()


def test_deleting_a_deck_needs_a_second_click(qapp, data_dir: Path):
    controller = _controller(data_dir)
    deck = controller.slides
    assert deck.createDeck("Sunday") is True
    view = _view(controller)
    button = _item(view, "deleteDeck")
    count = len(deck.decks)
    button.clicked.emit()
    QTest.qWait(50)
    assert len(deck.decks) == count
    assert button.property("label") == "Confirm delete"
    button.clicked.emit()
    QTest.qWait(50)
    assert len(deck.decks) == count - 1
    view.close()
