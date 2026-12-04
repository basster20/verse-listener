"""N-1.12.6 manual-navigation and progressive-reference concurrency tests.

The transcript events are synthetic finals; these tests verify the production
``AsrService`` -> ``AppController`` -> ``PresentationService`` path without
pretending to be microphone validation.
"""

from __future__ import annotations

import time
from pathlib import Path

import pytest
from PySide6.QtTest import QTest

from vsl.application.app import AppController
from vsl.asr import reference_context
from vsl.diagnostics import models

ROOT = Path(__file__).resolve().parents[1]
SESSION = "manual-navigation-audit"


def _controller(data_dir: Path) -> AppController:
    return AppController(ROOT, data_dir, open_outputs=False)


def _clock(monkeypatch, start: float = 200.0) -> list[float]:
    now = [start]

    def fake_now(value=None):
        return float(value) if value is not None else now[0]

    monkeypatch.setattr(reference_context, "_now", fake_now)
    return now


def _send(controller: AppController, text: str, segment: int,
          *, session: str = SESSION) -> None:
    controller.asr._handle_raw({
        "type": "final",
        "text": text,
        "session_id": session,
        "segment_id": segment,
        "sequence": segment,
        "language": "en-US",
        "origin": "test",
        "timestamp": time.monotonic(),
    })


def _present(controller: AppController, reference: str) -> bool:
    return controller.presentManualRow(
        controller.workspace.bibleRowForReference(reference)
    )


def _event_count(controller: AppController, event: str) -> int:
    return int(controller._diagnostics.snapshot()["eventCounts"].get(event, 0))


@pytest.mark.parametrize("slot,expected", [
    ("nextVerse", "John 3:17"),
    ("previousVerse", "John 3:15"),
    ("nextChapter", "John 4:1"),
    ("previousChapter", "John 2:1"),
])
def test_operator_navigation_slots_retire_the_pending_anchor(
        qapp, data_dir: Path, monkeypatch, slot: str, expected: str) -> None:
    clock = _clock(monkeypatch)
    controller = _controller(data_dir)
    assert _present(controller, "John 3:16") is True
    _send(controller, "Malachi", 1)
    assert controller.asr._reference_context.pending is not None

    getattr(controller, slot)()
    assert controller.presentation.reference == expected
    assert controller.asr._reference_context.pending is None

    clock[0] += 1.0
    _send(controller, "Two, verse five", 2)
    assert controller.presentation.reference == expected


def test_go_back_retires_the_pending_anchor(
        qapp, data_dir: Path, monkeypatch) -> None:
    clock = _clock(monkeypatch)
    controller = _controller(data_dir)
    assert _present(controller, "John 3:16") is True
    assert _present(controller, "John 3:17") is True
    _send(controller, "Malachi", 1)

    controller.goBackVerse()
    assert controller.presentation.reference == "John 3:16"
    assert controller.asr._reference_context.pending is None

    clock[0] += 1.0
    _send(controller, "Two, verse five", 2)
    assert controller.presentation.reference == "John 3:16"


def test_a_no_op_navigation_click_still_retires_the_anchor(
        qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    _send(controller, "Malachi", 1)
    assert controller.asr._reference_context.pending is not None
    controller.nextVerse()  # no current verse; no presentation moved
    assert controller.asr._reference_context.pending is None


@pytest.mark.parametrize("book,chapter,verse", [
    ("Genesis", 1, "Genesis.1.1"),
    ("John", 5, "John.5.1"),
    ("Romans", 12, "Romans.12.1"),
])
def test_bible_browser_selection_retires_the_pending_anchor(
        qapp, data_dir: Path, monkeypatch, book: str, chapter: int,
        verse: str) -> None:
    clock = _clock(monkeypatch)
    controller = _controller(data_dir)
    workspace = controller.workspace
    _send(controller, "Malachi", 1)
    assert controller.asr._reference_context.pending is not None

    assert workspace.selectBibleBook(book) is True
    assert controller.asr._reference_context.pending is None
    assert workspace.selectBibleChapter(chapter) is True
    assert workspace.previewBibleVerse(verse) is True
    assert controller.asr._reference_context.pending is None
    assert controller.presentation.reference == ""

    clock[0] += 1.0
    _send(controller, "Two, verse five", 2)
    assert controller.presentation.reference == ""


def test_manual_navigation_rejects_a_queued_old_voice_command(
        qapp, data_dir: Path, monkeypatch) -> None:
    _clock(monkeypatch)
    controller = _controller(data_dir)
    assert _present(controller, "John 3:16") is True
    _send(controller, "Malachi", 1)
    old_generation = controller._navigation_generation

    controller.nextVerse()
    assert controller.presentation.reference == "John 3:17"
    assert controller._on_navigation_command({
        "action": "go_to_reference",
        "reference": "Malachi 2:5",
        "navigationGeneration": old_generation,
    }) is False
    assert controller.presentation.reference == "John 3:17"


def test_rapid_manual_navigation_keeps_the_latest_selection(
        qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    assert _present(controller, "Genesis 1:1") is True
    old_generation = controller._navigation_generation
    assert _present(controller, "John 3:16") is True
    assert controller._on_navigation_command({
        "action": "go_to_reference",
        "reference": "Malachi 2:5",
        "navigationGeneration": old_generation,
    }) is False
    assert controller.presentation.reference == "John 3:16"


def test_a_final_enqueued_before_manual_navigation_is_dropped(
        qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    assert _present(controller, "John 3:16") is True
    controller.asr._thread_event({
        "type": "final",
        "text": "Malachi 2:5",
        "session_id": SESSION,
        "segment_id": 1,
        "sequence": 1,
        "language": "en-US",
        "origin": "test",
        "timestamp": time.monotonic(),
    })
    controller.nextVerse()
    assert controller.presentation.reference == "John 3:17"
    QTest.qWait(30)
    assert controller.presentation.reference == "John 3:17"


def test_a_final_enqueued_before_a_new_session_is_dropped(
        qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    assert _present(controller, "John 3:16") is True
    controller.asr._thread_event({
        "type": "final",
        "text": "Malachi 2:5",
        "session_id": "old-session",
        "segment_id": 1,
        "sequence": 1,
        "language": "en-US",
        "origin": "test",
        "timestamp": time.monotonic(),
    })
    controller._on_asr_session_start()
    QTest.qWait(30)
    assert controller.presentation.reference == "John 3:16"


def test_a_new_voice_reference_works_after_manual_navigation(
        qapp, data_dir: Path, monkeypatch) -> None:
    clock = _clock(monkeypatch)
    controller = _controller(data_dir)
    _send(controller, "Malachi", 1)
    assert _present(controller, "John 3:16") is True
    assert controller.asr._reference_context.pending is None

    clock[0] += 1.0
    _send(controller, "Romans eight, verse one", 2)
    assert controller.presentation.reference == "Romans 8:1"


@pytest.mark.parametrize("translation,label", [
    ("asv", "ASV"),
    ("yoruba", "YORUBA"),
    ("igbo", "IGBO"),
])
def test_translation_change_keeps_a_pending_anchor(
        qapp, data_dir: Path, monkeypatch, translation: str,
        label: str) -> None:
    clock = _clock(monkeypatch)
    controller = _controller(data_dir)
    _send(controller, "Malachi", 1)
    assert controller.setBibleTranslation(translation) is True
    assert controller.asr._reference_context.pending is not None

    clock[0] += 1.0
    _send(controller, "Two, verse five", 2)
    assert controller.presentation.reference == "Malachi 2:5"
    assert controller.presentation.translation == label


def test_translation_change_after_completion_preserves_canonical_identity(
        qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    _send(controller, "Malachi", 1)
    _send(controller, "Two, verse five", 2)
    assert controller.presentation.reference == "Malachi 2:5"
    before = controller.presentation.text

    assert controller.setBibleTranslation("asv") is True
    assert controller.presentation.reference == "Malachi 2:5"
    assert controller.presentation.translation == "ASV"
    assert controller.presentation.text != before


def test_manual_navigation_diagnostics_distinguish_selection_and_presentation(
        qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    controller._diagnostics.session_root = data_dir / "manual-diagnostics"
    assert controller.startDiagnosticSession("live") is True
    _send(controller, "Malachi", 1)
    assert _present(controller, "John 3:16") is True
    controller.nextVerse()
    _send(controller, "Two, verse five", 2)

    trace = controller._diagnostics.snapshot()["trace"]["events"]
    manual = [row for row in trace if row.get("event") == "manual_navigation"]
    assert manual
    assert any(row.get("presented") is True for row in manual)
    assert _event_count(controller, models.EVENT_REFERENCE_CONTEXT_INVALIDATED) >= 1
    assert _event_count(controller, models.EVENT_REFERENCE_NAVIGATION_ACCEPTED) == 0
    controller.stopDiagnosticSession()


def test_browser_selection_diagnostics_are_not_a_presentation(
        qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    controller._diagnostics.session_root = data_dir / "browser-diagnostics"
    assert controller.startDiagnosticSession("live") is True
    _send(controller, "Malachi", 1)
    assert controller.workspace.selectBibleBook("Genesis") is True
    assert controller.workspace.selectBibleChapter(1) is True
    assert controller.workspace.previewBibleVerse("Genesis.1.1") is True

    trace = controller._diagnostics.snapshot()["trace"]["events"]
    manual = [row for row in trace if row.get("event") == "manual_navigation"]
    assert manual
    assert all(row.get("presented") is False for row in manual)
    assert all(row.get("source") == "bible_browser" for row in manual)
    assert controller.presentation.reference == ""
    controller.stopDiagnosticSession()


def test_present_browser_verse_retires_the_pending_anchor(
        qapp, data_dir: Path, monkeypatch) -> None:
    clock = _clock(monkeypatch)
    controller = _controller(data_dir)
    workspace = controller.workspace
    assert workspace.selectBibleBook("Genesis") is True
    assert workspace.selectBibleChapter(1) is True
    assert workspace.previewBibleVerse("Genesis.1.1") is True
    _send(controller, "Malachi", 1)
    assert controller.asr._reference_context.pending is not None

    assert controller.presentBibleVerse() is True
    assert controller.presentation.reference == "Genesis 1:1"
    assert controller.asr._reference_context.pending is None

    clock[0] += 1.0
    _send(controller, "Two, verse five", 2)
    assert controller.presentation.reference == "Genesis 1:1"


def test_voice_diagnostics_separate_request_presentation_and_acceptance(
        qapp, data_dir: Path, monkeypatch) -> None:
    _clock(monkeypatch)
    controller = _controller(data_dir)
    controller._diagnostics.session_root = data_dir / "voice-diagnostics"
    assert controller.startDiagnosticSession("live") is True
    _send(controller, "Malachi", 1)
    _send(controller, "Two, verse five", 2)

    trace = controller._diagnostics.snapshot()["trace"]["events"]
    names = [str(row.get("event") or "") for row in trace]
    assert "reference_navigation_requested" in names
    assert "presentation_update_completed" in names
    assert "reference_navigation_accepted" in names
    assert (names.index("reference_navigation_requested")
            < names.index("presentation_update_completed"))
    # The acceptance event is the callback outcome, recorded after the
    # synchronous presentation has completed; it is not a second presentation.
    assert (names.index("presentation_update_completed")
            < names.index("reference_navigation_accepted"))
    assert controller.presentation.reference == "Malachi 2:5"
    controller.stopDiagnosticSession()


def test_send_selected_retires_the_pending_anchor(
        qapp, data_dir: Path, monkeypatch) -> None:
    clock = _clock(monkeypatch)
    controller = _controller(data_dir)
    _send(controller, "Malachi", 1)
    controller.workspace.setReferenceQuery("Genesis 1:1")
    assert controller.workspace.select(0) is True
    assert controller.sendSelected() is True
    assert controller.asr._reference_context.pending is None
    selected = controller.presentation.reference

    clock[0] += 1.0
    _send(controller, "Two, verse five", 2)
    assert controller.presentation.reference == selected
