"""Retrieval <-> VSL integration: workspace rows, presentation and Enter-to-live.

Nothing here creates presentation state: a retrieved passage becomes a ``Verse``
and goes through the same ``PresentationService`` and outputs as a sample one.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest
from PySide6.QtCore import Qt, QUrl
from PySide6.QtQuick import QQuickView
from PySide6.QtTest import QTest

from vsl.application.app import AppController
from vsl.application.detection import DETECTED, SIMULATED
from vsl.bench.samples import SAMPLE_VERSES

ROOT = Path(__file__).resolve().parents[1]
QML = ROOT / "qml"
FIXTURES = Path(__file__).parent / "fixtures" / "retrieval_queries.json"


def _controller(data_dir: Path) -> AppController:
    return AppController(ROOT, data_dir, open_outputs=False)


def _main_view(controller) -> QQuickView:
    view = QQuickView()
    view.rootContext().setContextProperty("App", controller)
    view.rootContext().setContextProperty("Design", controller.design)
    view.setSource(QUrl.fromLocalFile(str(QML / "Main.qml")))
    assert view.status() == QQuickView.Status.Ready, [e.toString() for e in view.errors()]
    view.resize(1440, 900)
    view.show()
    QTest.qWait(250)
    return view


def _find(view: QQuickView, object_name: str):
    stack = [view.contentItem()]
    while stack:
        item = stack.pop()
        if item is None:
            continue
        if item.objectName() == object_name:
            return item
        stack.extend(item.childItems())
    return None


# --------------------------------------------------------------------- fixtures


def test_behavioural_fixture_corpus_is_versioned():
    data = json.loads(FIXTURES.read_text(encoding="utf-8"))
    assert data["version"] == 1
    kinds = {case["kind"] for case in data["cases"]}
    assert {"exact", "numbered", "joined", "quotation", "non-scriptural"} <= kinds
    for case in data["cases"]:
        assert case["evidence"] in {"catalogued", "inferred"}


# ----------------------------------------------------------------- workspace


def test_an_empty_query_lists_nothing(qapp, data_dir: Path):
    """No demonstration list, no default passage (N-1.11.0H §4)."""

    controller = _controller(data_dir)
    assert controller.workspace.verseRows == []
    assert controller.workspace.hasSelection is False


def test_a_reference_query_lists_that_chapter_from_the_corpus(qapp, data_dir: Path):
    controller = _controller(data_dir)
    controller.workspace.setReferenceQuery("Psalm 23")
    rows = controller.workspace.verseRows
    assert rows and all(row["chapter"] == 23 for row in rows)
    assert rows[0]["book"] == "Psalms"
    assert all(row["source"] == "corpus" for row in rows)
    controller.workspace.setReferenceQuery("zzz")
    assert controller.workspace.verseRows == []


def test_submitted_reference_replaces_the_list_with_ranked_results(qapp, data_dir: Path):
    controller = _controller(data_dir)
    assert controller.searchScriptures("John 3:16") is True
    rows = controller.workspace.verseRows
    assert rows and rows[0]["kind"] == "retrieval"
    assert rows[0]["reference"] == "John 3:16"
    assert rows[0]["selected"] is True
    assert controller.workspace.retrievalPath == "reference"
    assert controller.workspace.selectedReference == "John 3:16"
    # Searching never presents.
    assert controller.presentation.revision == 0


def test_no_match_is_reported_not_presented(qapp, data_dir: Path):
    controller = _controller(data_dir)
    controller.workspace.setReferenceQuery("zzz qqq")
    assert controller.searchScriptures("zzz qqq") is False
    assert controller.workspace.verseRows == []
    assert controller.workspace.hasRetrieval is False
    assert "No Scripture found" == controller.message or "no-match" in controller.message
    assert controller.presentation.revision == 0


def test_clearing_the_query_leaves_no_list_and_no_selection(qapp, data_dir: Path):
    controller = _controller(data_dir)
    controller.workspace.setReferenceQuery("John 3:16")
    controller.searchScriptures("John 3:16")
    controller.workspace.setReferenceQuery("")
    assert controller.workspace.verseRows == []
    assert controller.workspace.hasSelection is False


def test_retrieval_selection_and_queue(qapp, data_dir: Path):
    controller = _controller(data_dir)
    controller.searchScriptures("put off the old man")
    rows = controller.workspace.retrievalRows
    assert len(rows) >= 2
    assert controller.workspace.selectRetrieval(rows[1]["id"]) is True
    assert controller.workspace.selectedRow()["id"] == rows[1]["id"]
    controller.workspace.queueRow(rows[1])
    controller.workspace.queueRow(rows[1])  # idempotent
    assert [row["id"] for row in controller.workspace.queue] == [rows[1]["id"]]


# -------------------------------------------------------------- presentation


def test_present_row_uses_the_shared_presentation_state(qapp, data_dir: Path):
    controller = _controller(data_dir)
    row = {"kind": "retrieval", "id": "John.3.16", "reference": "John 3:16",
           "text": "For God so loved the world...", "translation": "KJV",
           "path": "reference", "confidence": 1.0}
    before = controller.presentation.revision
    assert controller.presentRow(row) is True
    assert controller.presentation.revision == before + 1
    assert controller.presentation.referenceLabel.startswith("John 3:16")
    detection = controller.workspace.detections[0]
    assert detection["status"] == DETECTED
    assert detection["confidence"] == pytest.approx(1.0)


def test_send_selected_sends_the_retrieved_passage_live(qapp, data_dir: Path):
    controller = _controller(data_dir)
    controller.workspace.setReferenceQuery("John 3:16")
    controller.searchScriptures("John 3:16")
    assert controller.sendSelected() is True
    assert controller.presentation.referenceLabel.startswith("John 3:16")
    assert controller.presentation.source != "none"


def test_a_reference_query_presents_the_corpus_verse(qapp, data_dir: Path):
    """The manual list is corpus-backed; there is no sample row to present."""

    controller = _controller(data_dir)
    controller.workspace.setReferenceQuery("John 3:16")
    rows = controller.workspace.verseRows
    assert len(rows) == 1
    assert rows[0]["kind"] == "retrieval"
    assert rows[0]["source"] == "corpus"
    assert rows[0]["reference"] == "John 3:16"

    assert controller.workspace.select(0) is True
    assert controller.sendSelected() is True
    assert controller.presentation.reference == "John 3:16"
    assert controller.workspace.detections[0]["status"] == SIMULATED


def test_send_without_selection_does_nothing(qapp, data_dir: Path):
    controller = _controller(data_dir)
    before = controller.presentation.revision
    assert controller.sendSelected() is False
    assert controller.presentation.revision == before


# ----------------------------------------------------------------------- QML


def test_enter_in_search_runs_retrieval_and_enter_sends_live(qapp, data_dir: Path):
    controller = _controller(data_dir)
    view = _main_view(controller)
    try:
        search = _find(view, "referenceSearch")
        assert search is not None
        search.forceActiveFocus()
        QTest.qWait(60)
        search.setProperty("text", "John 3:16")
        QTest.qWait(60)
        before = controller.presentation.revision
        QTest.keyClick(view, Qt.Key.Key_Return)
        QTest.qWait(200)

        rows = controller.workspace.verseRows
        assert rows and rows[0]["kind"] == "retrieval"
        assert rows[0]["reference"] == "John 3:16"
        assert controller.presentation.revision == before  # search is not a send

        list_view = _find(view, "verseResults")
        assert list_view is not None
        list_view.forceActiveFocus()
        QTest.qWait(60)
        QTest.keyClick(view, Qt.Key.Key_Return)
        QTest.qWait(200)

        assert controller.presentation.referenceLabel.startswith("John 3:16")
    finally:
        view.close()
        view.deleteLater()


def test_retrieval_list_renders_selection_state(qapp, data_dir: Path):
    controller = _controller(data_dir)
    view = _main_view(controller)
    try:
        controller.searchScriptures("the lord is my shepherd")
        QTest.qWait(200)
        rows = controller.workspace.verseRows
        assert rows
        assert rows[0]["selected"] is True
        assert all(row["kind"] == "retrieval" for row in rows)
    finally:
        view.close()
        view.deleteLater()
