"""N-1.9.9 acceptance: the six critical Scripture corrections.

These tests exercise the production controller, workspace and real QML. They do
not replace the N-1.9.8 evidence: the old clamping behaviour is now asserted to
be gone, and every correction is proven through the boundary operators use.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt, QUrl
from PySide6.QtQuick import QQuickView
from PySide6.QtTest import QTest

from vsl.application.app import AppController
from vsl.retrieval import semantic
from vsl.retrieval.corpus import corpus
from vsl.retrieval.engine import RetrievalEngine
from vsl.retrieval.reference import (
    REFERENCE_INVALID,
    REFERENCE_ORDINARY,
    classify_reference,
    parse_reference,
    resolve_reference,
)

ROOT = Path(__file__).resolve().parents[1]
QML = ROOT / "qml"


def _controller(data_dir: Path) -> AppController:
    return AppController(ROOT, data_dir, open_outputs=False)


def _view(controller: AppController) -> QQuickView:
    view = QQuickView()
    view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    view.rootContext().setContextProperty("App", controller)
    view.rootContext().setContextProperty("Design", controller.design)
    view.setSource(QUrl.fromLocalFile(str(QML / "Main.qml")))
    assert view.status() == QQuickView.Status.Ready, [e.toString() for e in view.errors()]
    view.resize(1440, 900)
    view.show()
    QTest.qWait(350)
    controller.ui.setFeature("scriptures")
    QTest.qWait(120)
    return view


def _walk(item):
    if item is None:
        return
    yield item
    for child in item.childItems():
        if child is not None:
            yield from _walk(child)


def _find(view: QQuickView, name: str):
    for item in _walk(view.contentItem()):
        if item.objectName() == name:
            return item
    return None


def _point(item) -> QPoint:
    scene = item.mapToScene(QPointF(item.width() / 2, item.height() / 2))
    return QPoint(round(scene.x()), round(scene.y()))


def _click(view: QQuickView, item) -> None:
    assert item is not None
    QTest.mouseClick(view, Qt.LeftButton, Qt.NoModifier, _point(item))
    QTest.qWait(250)


# ------------------------------------------------------------------- corpus


def test_corpus_is_the_same_complete_authoritative_store(qapp):
    store = corpus("kjv")
    report = store.report()
    assert report["books"] == 66
    assert report["chapters"] == 1189
    assert report["verses"] == 31102
    assert report["duplicate_ids"] == 0
    assert report["empty_verses"] == 0
    assert store.books[0] == "Genesis"
    assert store.books[-1] == "Revelation"
    assert len(store.chapters("Psalms")) == 150
    assert len(store.chapters("Obadiah")) == 1
    assert len(store.chapters("Revelation")) == 22
    total = sum(len(store.verses_in(book, chapter))
                for book in store.books for chapter in store.chapters(book))
    assert total == 31102
    assert all(store.verses_in(book, chapter)[0].verse == 1
               for book in store.books for chapter in store.chapters(book))


def test_every_chapter_has_contiguous_verses_and_resolves_to_itself(qapp):
    store = corpus("kjv")
    for book in store.books:
        for chapter in store.chapters(book):
            records = store.verses_in(book, chapter)
            assert [record.verse for record in records] == list(
                range(1, len(records) + 1))
            for record in (records[0], records[-1]):
                assert store.resolve_exact(book, chapter, record.verse) == record


# ------------------------------------------------------------------ browser


def test_browser_exposes_all_66_books_in_canonical_order(qapp, data_dir: Path):
    controller = _controller(data_dir)
    controller.openBibleBrowser()
    workspace = controller.workspace

    books = workspace.bibleBooks
    assert len(books) == 66
    assert books[0]["name"] == "Genesis"
    assert books[-1]["name"] == "Revelation"
    assert books[0]["testament"] == "Old Testament"
    assert books[39]["testament"] == "New Testament"
    assert all(book["chapterCount"] > 0 for book in books)
    assert next(book for book in books if book["name"] == "Psalms")["chapterCount"] == 150
    # Opening the browser chooses nothing: the book column is the only stage
    # populated until the operator picks (no silent Genesis fallback).
    assert workspace.bibleBook == ""
    assert workspace.bibleChapters == []
    assert workspace.bibleVerses == []

    assert workspace.selectBibleBook("Genesis") is True
    assert workspace.bibleChapters == list(range(1, 51))
    assert len(workspace.bibleVerses) == 31
    assert workspace.bibleVerses[0]["reference"] == "Genesis 1:1"


@pytest.mark.parametrize("book,chapter,first,last", [
    ("Genesis", 1, "Genesis 1:1", "Genesis 1:31"),
    ("Psalms", 23, "Psalms 23:1", "Psalms 23:6"),
    ("Psalms", 32, "Psalms 32:1", "Psalms 32:11"),
    ("John", 3, "John 3:1", "John 3:36"),
    ("1 Corinthians", 13, "1 Corinthians 13:1", "1 Corinthians 13:13"),
    ("Revelation", 22, "Revelation 22:1", "Revelation 22:21"),
])
def test_six_required_chapter_workflows_present_exact_verses(
        qapp, data_dir: Path, book: str, chapter: int, first: str, last: str):
    controller = _controller(data_dir)
    workspace = controller.workspace
    controller.openBibleBrowser()
    assert workspace.selectBibleBook(book) is True
    assert workspace.selectBibleChapter(chapter) is True

    rows = workspace.bibleVerses
    assert [row["reference"] for row in rows][0] == first
    assert [row["reference"] for row in rows][-1] == last
    assert [row["verse"] for row in rows] == list(range(1, len(rows) + 1))
    assert all(row["text"] == corpus("kjv").record_for_id(row["id"]).text
               for row in rows)

    assert workspace.previewBibleVerse(rows[-1]["id"]) is True
    assert workspace.biblePreview["reference"] == last
    assert workspace.biblePreview["text"] == corpus("kjv").record_for_id(
        rows[-1]["id"]).text
    assert controller.presentation.revision == 0  # preview is not presentation

    assert controller.presentBibleVerse() is True
    service = controller.presentation
    assert service.reference == last
    assert service.text == workspace.biblePreview["text"]
    assert service.translation == "KJV"
    assert service.revision == 1
    assert service.evidence is None
    assert service.semanticId is None
    assert service.corpusRow is None


def test_browser_first_last_switching_invalid_selection_and_state(qapp, data_dir: Path):
    controller = _controller(data_dir)
    workspace = controller.workspace
    controller.openBibleBrowser()

    assert workspace.bibleBook == ""
    assert workspace.bibleChapters == []
    assert workspace.selectBibleBook("Revelation") is True
    assert workspace.selectBibleChapter(22) is True
    assert workspace.bibleVerses[-1]["id"] == "Revelation.22.21"
    assert workspace.selectBibleBook("Obadiah") is True
    assert workspace.bibleChapters == [1]
    assert workspace.selectBibleChapter(2) is False
    assert workspace.selectBibleBook("NotABook") is False
    assert workspace.previewBibleVerse("Genesis.1.1") is False

    for name in ("Genesis", "Psalms", "John", "1 Corinthians", "Revelation", "Psalms"):
        assert workspace.selectBibleBook(name) is True
    assert workspace.selectBibleChapter(150) is True
    assert workspace.previewBibleVerse("Psalms.150.6") is True
    assert workspace.selectBibleChapter(1) is True
    assert workspace.previewBibleVerse("Psalms.1.1") is True

    workspace.closeBibleBrowser()
    assert workspace.bibleOpen is False
    assert workspace.biblePreview["reference"] == "Psalms 1:1"
    controller.openBibleBrowser()
    assert workspace.bibleBook == "Psalms"
    assert workspace.bibleChapter == 1


def test_manual_browser_does_not_need_semantic_or_asr(qapp, data_dir: Path, monkeypatch):
    controller = _controller(data_dir)

    def unavailable(*_args, **_kwargs):
        raise RuntimeError("semantic model unavailable")

    monkeypatch.setattr(semantic, "index", unavailable)
    controller.openBibleBrowser()
    assert controller.workspace.selectBibleBook("John") is True
    assert controller.workspace.selectBibleChapter(3) is True
    assert controller.workspace.previewBibleVerse("John.3.16") is True
    assert controller.presentBibleVerse() is True
    assert controller.presentation.reference == "John 3:16"
    # N-1.10 added the streaming ASR feature; this assertion only records that
    # the Bible browser path does not depend on the semantic model.
    assert controller.workspace.transcriptionAvailable is True


# --------------------------------------------------------------- reference


@pytest.mark.parametrize("query,label", [
    ("Psalm 32:11", "Psalms 32:11"),
    ("Psalm 32 verse 11", "Psalms 32:11"),
    ("Psalm 32 vs 11", "Psalms 32:11"),
    ("Psalm 32 v 11", "Psalms 32:11"),
    ("Psalm 32 : 11", "Psalms 32:11"),
    ("Psalm 32: 11", "Psalms 32:11"),
    ("John   3 : 16", "John 3:16"),
    ("John 3:16", "John 3:16"),
    ("1 Corinthians 13:4", "1 Corinthians 13:4"),
    ("Revelation 22:21", "Revelation 22:21"),
    ("Psalm 119:105", "Psalms 119:105"),
    ("Jude 1:25", "Jude 1:25"),
])
def test_valid_reference_forms_keep_the_requested_verse(query, label):
    reference = parse_reference(query)
    assert reference is not None
    assert reference.label == label
    assert classify_reference(query).status == "valid"
    resolved = resolve_reference(query)
    assert resolved is not None
    assert resolved["reference"] == label


def test_chapter_only_stays_distinct_from_a_verse_reference():
    chapter = parse_reference("Ps 23")
    verse = parse_reference("Ps 23:1")
    assert chapter is not None and chapter.verse is None
    assert chapter.label == "Psalms 23"
    assert verse is not None and verse.verse == 1
    assert verse.label == "Psalms 23:1"
    row = resolve_reference("Ps 23")
    assert row is not None and row["verse"] == 1
    assert row["reference"] == "Psalms 23"


def test_ordinary_speech_with_verse_and_v_is_not_reference():
    for text in ("we will read verse 3 and verse 4",
                 "the v chip is not a Bible reference"):
        assert classify_reference(text).status == REFERENCE_ORDINARY


@pytest.mark.parametrize("query,requested", [
    ("Psalm 32:15", 15),
    ("Psalm 32 verse 15", 15),
    ("Psalm 32 vs 15", 15),
    ("Psalm 32 v 15", 15),
    ("Psalm 32 : 15", 15),
    ("Psalm 32:0", 0),
    ("John 3:99", 99),
    ("Psalm 32:15-20", 15),
])
def test_absent_explicit_verse_is_rejected_and_request_is_retained(query, requested):
    parsed = parse_reference(query)
    assert parsed is not None
    assert parsed.verse == requested
    attempt = classify_reference(query)
    assert attempt.status == REFERENCE_INVALID
    assert attempt.reason
    assert attempt.reference is not None
    assert attempt.reference.verse == requested
    assert resolve_reference(query) is None

    result = RetrievalEngine().search(query)
    assert result["ok"] is False
    assert result["candidates"] == []
    assert result["referenceStatus"] == REFERENCE_INVALID
    assert result["referenceAttempt"]["requestedVerse"] == requested


def test_invalid_reference_cannot_change_live_state_or_evidence(qapp, data_dir: Path):
    controller = _controller(data_dir)
    controller.workspace.previewBibleVerse  # keep the browser import used
    controller.openBibleBrowser()
    controller.workspace.selectBibleBook("John")
    controller.workspace.selectBibleChapter(3)
    controller.workspace.previewBibleVerse("John.3.16")
    assert controller.presentBibleVerse() is True
    reference = controller.presentation.reference
    revision = controller.presentation.revision
    detections = list(controller.workspace.detections)
    live = list(controller.workspace.liveVerses)

    for query in ("Psalm 32:15", "Psalm 32 vs 15", "John 3:99", "Psalm 32:15-20"):
        assert controller.searchScriptures(query) is False
        assert controller.workspace.retrievalRows == []
        assert controller.presentation.reference == reference
        assert controller.presentation.revision == revision
        assert controller.workspace.detections == detections
        assert controller.workspace.liveVerses == live


def test_valid_reference_keeps_certainty_and_invalid_reference_has_none():
    valid = RetrievalEngine().search("John 3:16", path="reference")
    assert valid["ok"] is True
    assert valid["candidates"][0]["confidence"] == 1.0
    assert valid["candidates"][0]["id"] == "John.3.16"
    assert valid["autoEligible"] is True
    assert valid["evidence"]["requestedVerse"] == 16
    assert valid["evidence"]["resolvedVerse"] == 16
    assert valid["evidence"]["substituted"] is False

    invalid = RetrievalEngine().search("Psalm 32:15", path="reference")
    assert invalid["ok"] is False
    assert invalid["confidence"] is None
    assert invalid["autoEligible"] is None
    assert invalid["candidates"] == []


def test_fuzzy_diagnostic_keeps_no_fake_certainty_and_no_auto_eligibility():
    result = RetrievalEngine().search("love 1", path="reference")
    assert result["ok"] is True
    row = result["candidates"][0]
    assert row["id"] == "Luke.1.1"
    assert row["confidence"] is None
    assert result["autoEligible"] is False


# ------------------------------------------------------------------- stale


def test_stale_automatic_candidate_cannot_overwrite_newer_search(qapp, data_dir: Path):
    controller = _controller(data_dir)
    assert controller.searchScriptures("John 3:16") is True
    old = dict(controller.workspace.selectedRow())
    assert old["requestId"] > 0

    assert controller.searchScriptures("Psalms 23:1") is True
    new = dict(controller.workspace.selectedRow())
    assert new["requestId"] > old["requestId"]
    assert controller.workspace.currentRequestId == new["requestId"]

    assert controller.presentAutomatic(new) is True
    assert controller.presentation.reference == "Psalms 23:1"
    revision = controller.presentation.revision

    assert controller.presentAutomatic(old) is False
    assert controller.presentation.reference == "Psalms 23:1"
    assert controller.presentation.revision == revision


def test_missing_request_identity_and_forged_payload_are_rejected(qapp, data_dir: Path):
    controller = _controller(data_dir)
    assert controller.searchScriptures("Psalms 23:1") is True
    row = dict(controller.workspace.selectedRow())

    missing = dict(row)
    missing.pop("requestId", None)
    assert controller.presentAutomatic(missing) is False

    forged = dict(row)
    forged["reference"] = "Bad 999:1"
    forged["text"] = "forged text"
    assert controller.presentAutomatic(forged) is False
    assert controller.presentation.revision == 0

    unrelated = dict(row)
    unrelated["requestId"] = row["requestId"] + 1
    assert controller.presentAutomatic(unrelated) is False


def test_current_ineligible_candidate_is_not_automatic_but_manual_is(qapp, data_dir: Path):
    controller = _controller(data_dir)
    assert controller.searchScriptures("love 1") is True
    row = dict(controller.workspace.retrievalRows[0])
    assert row["autoEligible"] is False
    assert controller.presentAutomatic(row) is False
    assert controller.presentation.revision == 0

    assert controller.presentManualRow(row) is True
    assert controller.presentation.reference == "Luke 1:1"
    assert controller.presentation.revision == 1
    assert controller.presentation.evidence["matchScore"] == 0.17


def test_identical_independent_searches_replace_request_identity(qapp, data_dir: Path):
    controller = _controller(data_dir)
    assert controller.searchScriptures("John 3:16") is True
    old = dict(controller.workspace.selectedRow())
    assert controller.searchScriptures("John 3:16") is True
    new = dict(controller.workspace.selectedRow())
    assert new["requestId"] > old["requestId"]
    assert controller.presentAutomatic(old) is False
    assert controller.presentAutomatic(new) is True
    assert controller.presentation.reference == "John 3:16"


def test_manual_presentation_of_an_explicitly_selected_old_row_remains_allowed(
        qapp, data_dir: Path):
    controller = _controller(data_dir)
    assert controller.searchScriptures("John 3:16") is True
    old = dict(controller.workspace.selectedRow())
    assert controller.searchScriptures("Psalms 23:1") is True
    assert controller.presentAutomatic(old) is False
    assert controller.presentManualRow(old) is True
    assert controller.presentation.reference == "John 3:16"


# --------------------------------------------------------------------- QML


def test_one_real_click_selects_and_presents_the_same_candidate(qapp, data_dir: Path):
    controller = _controller(data_dir)
    view = _view(controller)
    try:
        search = _find(view, "referenceSearch")
        search.forceActiveFocus()
        search.setProperty("text", "love 1")
        QTest.qWait(80)
        QTest.keyClick(view, Qt.Key.Key_Return)
        QTest.qWait(350)

        luke = next(item for item in _walk(_find(view, "verseResults"))
                    if item.property("text") == "Luke 1:1")
        before = controller.presentation.revision
        _click(view, luke)

        assert controller.workspace.selectedId == "Luke.1.1"
        assert controller.presentation.revision == before + 1
        assert controller.presentation.reference == "Luke 1:1"
        assert controller.presentation.evidence["matchScore"] == 0.17
        assert controller.presentation.evidence["matchQuality"] == "fuzzy"

        # A second click on the settled row presents it again, by the same route.
        luke = next(item for item in _walk(_find(view, "verseResults"))
                    if item.property("text") == "Luke 1:1")
        _click(view, luke)
        assert controller.presentation.revision == before + 2
        assert controller.presentation.reference == "Luke 1:1"
    finally:
        view.close()
        view.deleteLater()


def test_qml_click_switches_between_different_candidates(qapp, data_dir: Path):
    controller = _controller(data_dir)
    view = _view(controller)
    try:
        search = _find(view, "referenceSearch")
        search.forceActiveFocus()
        search.setProperty("text", "put off the old man")
        QTest.qWait(80)
        QTest.keyClick(view, Qt.Key.Key_Return)
        QTest.qWait(350)

        rows = controller.workspace.retrievalRows
        assert len(rows) >= 2
        first = next(item for item in _walk(_find(view, "verseResults"))
                     if item.property("text") == rows[0]["reference"])
        _click(view, first)
        assert controller.presentation.reference == rows[0]["reference"]

        second = next(item for item in _walk(_find(view, "verseResults"))
                      if item.property("text") == rows[1]["reference"])
        _click(view, second)
        assert controller.presentation.reference == rows[1]["reference"]
        assert controller.presentation.revision == 2
    finally:
        view.close()
        view.deleteLater()


def test_real_qml_browser_navigates_books_chapters_previews_and_presents(
        qapp, data_dir: Path):
    controller = _controller(data_dir)
    view = _view(controller)
    try:
        _click(view, _find(view, "bibleBookButton"))
        assert controller.workspace.bibleOpen is True

        def choose(book: str, chapter: int, verse_id: str, reference: str):
            revision_before = controller.presentation.revision
            filter_field = _find(view, "bibleBookFilter")
            filter_field.forceActiveFocus()
            filter_field.setProperty("text", book)
            QTest.qWait(250)
            _click(view, _find(view, "bibleBook_" + book))
            assert controller.workspace.bibleBook == book
            _click(view, _find(view, "bibleChapter_" + str(chapter)))
            assert controller.workspace.bibleChapter == chapter
            _click(view, _find(view, "bibleVerse_" + verse_id))
            assert controller.workspace.biblePreview["reference"] == reference
            # Preview never advances the live presentation.
            assert controller.presentation.revision == revision_before

        choose("Genesis", 1, "Genesis.1.1", "Genesis 1:1")
        _click(view, _find(view, "biblePresentButton"))
        assert controller.presentation.reference == "Genesis 1:1"
        assert controller.presentation.revision == 1

        choose("Psalms", 32, "Psalms.32.1", "Psalms 32:1")
        _click(view, _find(view, "biblePresentButton"))
        assert controller.presentation.reference == "Psalms 32:1"
        assert controller.presentation.revision == 2

        choose("Revelation", 22, "Revelation.22.1", "Revelation 22:1")
        _click(view, _find(view, "biblePresentButton"))
        assert controller.presentation.reference == "Revelation 22:1"
        assert controller.presentation.revision == 3

        _click(view, _find(view, "bibleCloseButton"))
        assert controller.workspace.bibleOpen is False
    finally:
        view.close()
        view.deleteLater()
