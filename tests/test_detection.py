"""Detection honesty: no invented confidence, optional measured confidence."""

from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtQuick import QQuickView
from PySide6.QtTest import QTest

from vsl.application.app import AppController
from vsl.application.detection import DETECTED, SIMULATED, Detection
from vsl.application.workspace import WorkspaceState
from vsl.bench.samples import SAMPLE_VERSES

ROOT = Path(__file__).resolve().parents[1]
QML = ROOT / "qml"


def test_simulated_detection_carries_no_confidence() -> None:
    row = Detection(reference="Genesis 1:1", text="In the beginning God created").row()

    assert row["confidence"] is None
    assert row["hasConfidence"] is False
    assert row["confidenceText"] == "—"
    assert row["simulated"] is True
    assert row["status"] == SIMULATED
    assert row["source"] == "demo"
    assert "%" not in json.dumps(row)


def test_measured_confidence_from_a_real_engine_is_representable() -> None:
    row = Detection(
        reference="John 3:16",
        text="For God so loved the world",
        confidence=0.93,
        source="engine:asr",
        status=DETECTED,
    ).row()

    assert row["confidence"] == 0.93
    assert row["hasConfidence"] is True
    assert row["confidenceText"] == "93%"
    assert row["simulated"] is False
    assert row["status"] == DETECTED
    assert row["source"] == "engine:asr"


def test_confidence_is_never_out_of_range() -> None:
    for value in (-0.01, 1.01):
        try:
            Detection(reference="Genesis 1:1", text="x", confidence=value)
        except ValueError:
            continue
        raise AssertionError(f"confidence {value} should be rejected")


def _corpus_row(index: int) -> dict:
    verse = SAMPLE_VERSES[index]
    return {"id": verse.reference.replace(" ", ".").replace(":", "."),
            "kind": "retrieval", "reference": verse.reference,
            "text": verse.text, "translation": verse.translation,
            "path": "bible", "source": "corpus"}


def test_workspace_detections_are_simulated_and_scoreless() -> None:
    workspace = WorkspaceState()

    workspace.recordRow(_corpus_row(3))

    assert len(workspace.detections) == 1
    row = workspace.detections[0]
    assert row["reference"] == SAMPLE_VERSES[3].reference
    assert row["confidence"] is None
    assert row["hasConfidence"] is False
    assert row["simulated"] is True
    assert "%" not in json.dumps(row)


def test_detection_queue_workflow() -> None:
    # Queue rows are the presented corpus row, keeping its stable id.
    workspace = WorkspaceState()
    row = _corpus_row(2)
    workspace.recordRow(row)

    workspace.queueRow(row)
    assert [entry["id"] for entry in workspace.queue] == [row["id"]]
    assert workspace.queue[0]["reference"] == SAMPLE_VERSES[2].reference

    workspace.queueRow(row)  # duplicates are ignored
    assert len(workspace.queue) == 1

    workspace.clearQueue()
    assert workspace.queue == []

    workspace.clearDetections()
    assert workspace.detections == []
    assert len(workspace.liveVerses) == 1


def _visible_texts(item) -> list[str]:
    if item is None:
        return []
    texts: list[str] = []
    value = item.property("text")
    if isinstance(value, str) and value and item.isVisible():
        texts.append(value)
    for child in item.childItems():
        texts.extend(_visible_texts(child))
    return texts


def test_rendered_detections_show_no_percentage(qapp, data_dir: Path) -> None:
    controller = AppController(ROOT, data_dir, open_outputs=False)
    controller.presentation.present(SAMPLE_VERSES[1])
    controller.workspace.recordRow(_corpus_row(1))

    view = QQuickView()
    view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    view.rootContext().setContextProperty("App", controller)
    view.rootContext().setContextProperty("Design", controller.design)
    view.setSource(QUrl.fromLocalFile(str(QML / "Main.qml")))
    assert view.status() == QQuickView.Status.Ready, [e.toString() for e in view.errors()]
    view.resize(1500, 950)
    view.show()
    QTest.qWait(400)

    texts = _visible_texts(view.rootObject())
    assert any("SIMULATED" in text for text in texts)
    assert not any("%" in text for text in texts), [t for t in texts if "%" in t]

    view.close()
    view.deleteLater()
