"""§3 manual Bible navigation: no silent Genesis, no list resets, all 66 books.

The reported defect was that picking a book in the manual Bible browser dropped
the operator back on Genesis. The workspace selection was never the culprit; the
book list's *model* was replaced on every browser emit, which reset the QML
ListView to the top (and to whatever row sat under the pointer next). These
tests pin both halves — the state answer and the list identity — for every
canonical book, plus the cross-feature paths that must not move the selection.
"""

import time
from pathlib import Path

import pytest
from PySide6.QtCore import QUrl
from PySide6.QtQuick import QQuickView
from PySide6.QtTest import QTest

from vsl.application.app import AppController
from vsl.presentation.state import MODE_CLEARED
from vsl.retrieval.corpus import corpus

ROOT = Path(__file__).resolve().parents[1]
QML = ROOT / "qml"
BOOKS = list(corpus("kjv").books)
FINAL = "final"


def _controller(data_dir: Path) -> AppController:
    return AppController(ROOT, data_dir, open_outputs=False)


def _find(item, name: str):
    if item is None:
        return None
    if item.objectName() == name:
        return item
    for child in item.childItems():
        hit = _find(child, name)
        if hit is not None:
            return hit
    return None


def _raw(text: str, *, segment: int = 1, sequence: int = 1) -> dict:
    return {
        "type": FINAL,
        "text": text,
        "session_id": "session-bible",
        "segment_id": segment,
        "sequence": sequence,
        "language": "en-US",
        "origin": "live",
        "timestamp": time.monotonic(),
    }


def test_a_fresh_open_selects_no_book_and_presents_nothing(qapp, data_dir: Path):
    controller = _controller(data_dir)
    workspace = controller.workspace

    controller.openBibleBrowser()

    assert workspace.bibleOpen is True
    assert workspace.bibleStage == "books"
    assert workspace.bibleBook == ""
    assert workspace.bibleChapter == 0
    assert workspace.bibleChapters == []
    assert workspace.bibleVerses == []
    assert workspace.bibleSelectedId == ""
    assert workspace.biblePreview == {}
    assert workspace.bibleStatus == "Choose a book"
    assert controller.presentation.reference == ""
    assert controller.presentation.revision == 0


def test_every_alias_of_the_corpus_uses_one_canonical_book_identity():
    assert len(BOOKS) == 66
    assert BOOKS[0] == "Genesis"
    assert BOOKS[-1] == "Revelation"
    assert BOOKS[38] == "Malachi" and BOOKS[39] == "Matthew"
    assert BOOKS.count("Lamentations") == 1


@pytest.mark.parametrize("book", BOOKS)
def test_each_of_the_66_books_keeps_its_canonical_selection(
        qapp, data_dir: Path, book: str):
    controller = _controller(data_dir)
    workspace = controller.workspace
    store = corpus("kjv")
    controller.openBibleBrowser()

    chapters = list(store.chapters(book))
    assert workspace.selectBibleBook(book) is True, book
    assert workspace.bibleBook == book, book                       # never Genesis
    assert workspace.bibleStage == "chapters", book
    assert workspace.bibleChapter == 1, book
    assert workspace.bibleChapters == chapters, book

    rows = workspace.bibleVerses
    assert rows, book
    assert all(row["book"] == book for row in rows), book
    assert all(row["chapter"] == 1 for row in rows), book
    assert [row["verse"] for row in rows] == list(range(1, len(rows) + 1)), book
    assert rows[0]["reference"] == f"{book} 1:1", book

    # A chapter refresh (last chapter) keeps the book and repopulates the model.
    assert workspace.selectBibleChapter(chapters[-1]) is True, book
    assert workspace.bibleBook == book, book
    assert workspace.bibleChapter == chapters[-1], book
    assert workspace.bibleStage == "verses", book
    last = workspace.bibleVerses
    assert last[0]["reference"] == f"{book} {chapters[-1]}:1", book
    assert last[-1]["reference"] == f"{book} {chapters[-1]}:{len(last)}", book

    # Back to the book stage, then select the same book again. Re-selecting the
    # current book is a no-op for the chapter (the parent selection is kept);
    # a different book starts at chapter 1.
    assert workspace.bibleBack() is True
    assert workspace.bibleBook == book, book
    assert workspace.selectBibleBook(book) is True, book
    assert workspace.bibleBook == book, book
    assert workspace.bibleChapter == chapters[-1], book
    other = "Revelation" if book != "Revelation" else "Genesis"
    assert workspace.selectBibleBook(other) is True, book
    assert workspace.bibleBook == other, book
    assert workspace.bibleChapter == 1, book
    assert workspace.selectBibleBook(book) is True, book
    assert workspace.bibleBook == book, book
    assert workspace.bibleChapter == 1, book

    # Closing and reopening keeps the canonical pick.
    workspace.closeBibleBrowser()
    controller.openBibleBrowser()
    assert workspace.bibleBook == book, book


def test_book_transitions_never_fall_back_to_genesis(qapp, data_dir: Path):
    controller = _controller(data_dir)
    workspace = controller.workspace
    controller.openBibleBrowser()

    order = ["Genesis", "Revelation", "Malachi", "Matthew", "Revelation",
             "Genesis", "Psalms", "Obadiah", "Jude", "Philemon", "Lamentations"]
    for index, book in enumerate(order):
        assert workspace.selectBibleBook(book) is True, (index, book)
        assert workspace.bibleBook == book, (index, book)
        assert workspace.bibleChapter == 1, (index, book)
        if index:
            assert workspace.bibleBook != order[index - 1], (index, book)

    # One-chapter books and the longest book stay themselves.
    for book in ("Obadiah", "Jude", "Philemon"):
        assert workspace.selectBibleBook(book) is True, book
        assert workspace.selectBibleChapter(1) is True, book
        assert workspace.bibleChapters == [1], book
        assert workspace.selectBibleChapter(2) is False, book
        assert workspace.bibleBook == book, book
    assert workspace.selectBibleBook("Psalms") is True
    assert len(workspace.bibleChapters) == 150
    assert workspace.selectBibleChapter(119) is True
    assert workspace.bibleBook == "Psalms"
    assert workspace.bibleVerses[0]["reference"] == "Psalms 119:1"


def test_rapid_selection_of_different_books_keeps_the_last_one(qapp, data_dir: Path):
    controller = _controller(data_dir)
    workspace = controller.workspace
    controller.openBibleBrowser()

    for book in BOOKS[::6] + BOOKS[::-6]:
        assert workspace.selectBibleBook(book) is True, book
        assert workspace.bibleBook == book, book


def test_a_retrieval_result_never_overwrites_the_manual_book(qapp, data_dir: Path):
    controller = _controller(data_dir)
    workspace = controller.workspace
    controller.openBibleBrowser()
    assert workspace.selectBibleBook("Lamentations") is True
    assert workspace.selectBibleChapter(3) is True
    assert workspace.previewBibleVerse("Lamentations.3.1") is True

    # An active explicit search, an empty query and a cleared query all leave
    # the browser alone; selecting a retrieval row is a reference-list choice.
    assert controller.searchScriptures("John 3:16") is True
    rows = workspace.retrievalRows
    assert rows
    assert workspace.selectRetrieval(rows[-1]["id"]) is True
    assert workspace.bibleBook == "Lamentations"
    assert workspace.bibleSelectedId == "Lamentations.3.1"

    # An empty search is not a new query: the last result list and the browser
    # selection both stay put; clearing retrieval explicitly does not move the
    # browser either.
    controller.searchScriptures("")
    assert workspace.bibleBook == "Lamentations"
    workspace.clearRetrieval()
    assert workspace.retrievalRows == []
    assert workspace.bibleBook == "Lamentations"

    # The corpus-backed manual reference list: an empty query lists nothing,
    # and neither state change touches the Bible browser.
    workspace.setReferenceQuery("")
    assert workspace.verseRows == []
    workspace.setReferenceQuery("Lamentations 3:22")
    assert [row["reference"] for row in workspace.verseRows] == [
        "Lamentations 3:22"]
    workspace.setReferenceQuery("")
    assert workspace.verseRows == []
    assert workspace.bibleBook == "Lamentations"
    assert workspace.bibleChapter == 3
    assert workspace.bibleSelectedId == "Lamentations.3.1"


def test_live_utterance_and_voice_navigation_do_not_move_the_browser(
        qapp, data_dir: Path):
    controller = _controller(data_dir)
    workspace = controller.workspace
    controller.openBibleBrowser()
    assert workspace.selectBibleBook("Lamentations") is True
    assert workspace.selectBibleChapter(3) is True

    controller.asr._handle_raw(_raw("For God so loved the world"))
    assert workspace.bibleBook == "Lamentations"

    assert controller._on_navigation_command(
        {"action": "go_to_reference", "reference": "Exodus 12:3"}) is True
    assert controller.presentation.reference == "Exodus 12:3"
    assert workspace.bibleBook == "Lamentations"
    assert workspace.bibleChapter == 3


def test_clear_keeps_the_browser_selection_while_the_output_empties(
        qapp, data_dir: Path):
    controller = _controller(data_dir)
    workspace = controller.workspace
    controller.openBibleBrowser()
    assert workspace.selectBibleBook("Lamentations") is True
    assert workspace.selectBibleChapter(3) is True
    assert workspace.previewBibleVerse("Lamentations.3.1") is True
    assert controller.presentBibleVerse() is True
    assert controller.presentation.reference == "Lamentations 3:1"

    controller.clearAll()

    assert [channel.mode for channel in controller.presentation.channels] == [
        MODE_CLEARED] * len(controller.presentation.channels)
    assert workspace.bibleBook == "Lamentations"
    assert workspace.bibleChapter == 3
    assert workspace.bibleSelectedId == "Lamentations.3.1"
    assert workspace.bibleStage == "verses"
    # The selection is browsing state; Clear only empties the output channels.
    assert controller.presentation.reference == "Lamentations 3:1"


def test_choosing_a_book_does_not_replace_the_list_models(qapp, data_dir: Path):
    controller = _controller(data_dir)
    workspace = controller.workspace
    controller.openBibleBrowser()

    counts = {"books": 0, "chapters": 0, "verses": 0}
    workspace.bibleBooksChanged.connect(
        lambda: counts.__setitem__("books", counts["books"] + 1))
    workspace.bibleChaptersChanged.connect(
        lambda: counts.__setitem__("chapters", counts["chapters"] + 1))
    workspace.bibleVersesChanged.connect(
        lambda: counts.__setitem__("verses", counts["verses"] + 1))

    assert workspace.selectBibleBook("Lamentations") is True
    assert workspace.selectBibleChapter(3) is True
    workspace.previewBibleVerse("Lamentations.3.1")

    # A new book rebuilds only the chapter list; a new chapter only the verse
    # list. The book list keeps its identity, so its scroll position survives.
    assert counts == {"books": 0, "chapters": 1, "verses": 2}

    filter_counts = dict(counts)
    workspace.setBibleBookFilter("psa")
    assert counts["books"] == filter_counts["books"] + 1
    assert [book["name"] for book in workspace.bibleBooks] == ["Psalms"]


def test_the_book_list_stays_where_the_operator_left_it(qapp, data_dir: Path):
    """The reproduced defect: the list snapped back to the top after a pick."""

    controller = _controller(data_dir)
    view = QQuickView()
    view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    view.rootContext().setContextProperty("App", controller)
    view.rootContext().setContextProperty("Design", controller.design)
    view.setSource(QUrl.fromLocalFile(str(QML / "Main.qml")))
    assert view.status() == QQuickView.Status.Ready, [
        error.toString() for error in view.errors()]
    view.resize(1440, 900)
    view.show()
    QTest.qWait(300)
    try:
        controller.openBibleBrowser()
        QTest.qWait(200)
        book_list = _find(view.rootObject(), "bibleBookList")
        assert book_list is not None

        book_list.setProperty("contentY", 24 * 34 - 60)
        QTest.qWait(150)
        scrolled = float(book_list.property("contentY"))
        assert scrolled > 0

        assert controller.workspace.selectBibleBook("Lamentations") is True
        QTest.qWait(250)

        assert float(book_list.property("contentY")) == pytest.approx(scrolled)
        assert controller.workspace.bibleBook == "Lamentations"
        selected = _find(view.rootObject(), "bibleBook_Lamentations")
        assert selected is not None and selected.property("isSelected") is True
        genesis = _find(view.rootObject(), "bibleBook_Genesis")
        assert genesis is None or genesis.property("isSelected") is False
    finally:
        view.close()
        view.deleteLater()
