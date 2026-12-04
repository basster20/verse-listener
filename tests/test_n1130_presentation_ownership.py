"""N-1.13.0 presentation ownership: slide sessions must never win by staleness.

The deck is an authoring surface, not a second presentation owner. Once manual
navigation (or Follow) puts a different passage live, the deck's session is over:
it must stop reporting that it is presenting and must never restore a verse that
predates the newer manual selection.
"""

from __future__ import annotations

from pathlib import Path

from vsl.application.app import AppController

ROOT = Path(__file__).resolve().parents[1]


def _controller(data_dir: Path) -> AppController:
    return AppController(ROOT, data_dir, open_outputs=False)


def _open(controller: AppController, verse_id: str) -> None:
    workspace = controller.workspace
    workspace.openBibleBrowser()
    assert workspace.selectBibleBook("John") is True
    assert workspace.selectBibleChapter(3) is True
    assert workspace.previewBibleVerse(verse_id) is True
    assert controller.presentBibleVerse() is True


def _deck_with_two_slides(controller: AppController):
    deck = controller.slides
    for title, body in (("First", "First body"), ("Second", "Second body")):
        assert deck.addSlide() is True
        assert deck.setSlideTitle(title) is True
        assert deck.setSlideBody(body) is True
    return deck


def test_manual_navigation_ends_the_slide_session(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    _open(controller, "John.3.16")
    deck = _deck_with_two_slides(controller)
    assert deck.presentSlide(0) is True
    assert deck.presenting is True

    _open(controller, "John.3.17")
    assert deck.presenting is False
    assert deck.stopPresentation() is False
    assert controller.presentation.reference == "John 3:17"


def test_deck_advanced_after_manual_navigation_restores_that_selection(
    qapp, data_dir: Path
) -> None:
    controller = _controller(data_dir)
    _open(controller, "John.3.16")
    deck = _deck_with_two_slides(controller)
    assert deck.presentSlide(0) is True

    _open(controller, "John.3.17")
    assert deck.nextSlide() is True
    assert controller.presentation.text == "Second body"
    assert deck.stopPresentation() is True
    assert controller.presentation.reference == "John 3:17"


def test_stopping_an_untouched_session_restores_the_previous_verse(
    qapp, data_dir: Path
) -> None:
    controller = _controller(data_dir)
    _open(controller, "John.3.16")
    before = controller.presentation.snapshot()
    deck = _deck_with_two_slides(controller)
    assert deck.presentSlide(0) is True
    assert deck.stopPresentation() is True
    assert controller.presentation.reference == before.reference
    assert controller.presentation.text == before.text
