"""N-1.12.5.1 multi-segment Bible-reference recognition.

Every case feeds separate final transcript events through the real
``AsrService`` and ``AppController``. The fake clock advances the reference
context only; it does not pretend that a microphone or speaker was present.
"""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from vsl.application.app import AppController
from vsl.asr import reference_context
from vsl.asr.navigation_commands import parse_command
from vsl.diagnostics import models

ROOT = Path(__file__).resolve().parents[1]
SESSION = "progressive-reference"


def _controller(data_dir: Path) -> AppController:
    return AppController(ROOT, data_dir, open_outputs=False)


def _clock(monkeypatch, start: float = 100.0) -> list[float]:
    now = [start]

    def fake_now(value=None):
        return float(value) if value is not None else now[0]

    monkeypatch.setattr(reference_context, "_now", fake_now)
    return now


def _send(controller: AppController, text: str, segment: int,
          *, session: str = SESSION, sequence: int | None = None) -> None:
    controller.asr._handle_raw({
        "type": "final",
        "text": text,
        "session_id": session,
        "segment_id": segment,
        "sequence": segment if sequence is None else sequence,
        "language": "en-US",
        "origin": "test",
        "timestamp": time.monotonic(),
    })


def _send_partial(controller: AppController, text: str, segment: int,
                  sequence: int, *, session: str = SESSION) -> None:
    controller.asr._handle_raw({
        "type": "partial",
        "text": text,
        "session_id": session,
        "segment_id": segment,
        "sequence": sequence,
        "language": "en-US",
        "origin": "test",
        "timestamp": time.monotonic(),
    })


def _start_diagnostics(controller: AppController, data_dir: Path) -> None:
    controller._diagnostics.session_root = data_dir / "reference-diagnostics"
    assert controller.startDiagnosticSession("live") is True


def _event_count(controller: AppController, event: str) -> int:
    return int(controller._diagnostics.snapshot()["eventCounts"].get(event, 0))


def _events(controller: AppController, event: str) -> list[dict]:
    return [row for row in controller._diagnostics.snapshot()["trace"]["events"]
            if row.get("event") == event]


# ------------------------------------------------------- required examples


@pytest.mark.parametrize("book,cue,expected", [
    ("Malachi", "Two, verse five", "Malachi 2:5"),
    ("Genesis", "Twenty, verse three", "Genesis 20:3"),
    ("John", "Three, verse sixteen", "John 3:16"),
    ("Romans", "Eight, verse one", "Romans 8:1"),
    ("Exodus", "Twelve, verse three", "Exodus 12:3"),
    ("Habakkuk", "Two, verse four", "Habakkuk 2:4"),
    ("Song of Solomon", "Four, verse five", "Solomon's Song 4:5"),
])
def test_book_then_chapter_verse_after_one_second(
        qapp, data_dir: Path, monkeypatch, book: str, cue: str,
        expected: str) -> None:
    clock = _clock(monkeypatch)
    controller = _controller(data_dir)
    _send(controller, book, 1)
    assert controller.presentation.reference == ""
    assert controller.asr._reference_context.pending is not None

    clock[0] += 1.0
    _send(controller, cue, 2)
    assert controller.presentation.reference == expected
    assert controller.presentation.text.strip()
    assert controller.asr._reference_context.pending is None


def test_psalms_twenty_three_completes_as_a_chapter(
        qapp, data_dir: Path, monkeypatch) -> None:
    clock = _clock(monkeypatch)
    controller = _controller(data_dir)
    _send(controller, "Psalms", 1)
    clock[0] += 1.0
    _send(controller, "Twenty-three", 2)
    assert controller.presentation.reference == "Psalms 23:1"
    assert controller.asr._reference_context.pending.chapter == 23


@pytest.mark.parametrize("segments,expected", [
    (("Malachi", "chapter two, verse five"), "Malachi 2:5"),
    (("Malachi", "chapter two", "verse five"), "Malachi 2:5"),
    (("Malachi", "two", "five"), "Malachi 2:5"),
    (("We are reading Malachi", "two, verse five"), "Malachi 2:5"),
    (("Let's go to Genesis", "twenty", "verse three"), "Genesis 20:3"),
])
def test_natural_lead_ins_and_three_segment_declarations(
        qapp, data_dir: Path, monkeypatch, segments: tuple[str, ...],
        expected: str) -> None:
    clock = _clock(monkeypatch)
    controller = _controller(data_dir)
    for index, text in enumerate(segments, start=1):
        if index > 1:
            clock[0] += 0.8
        _send(controller, text, index)
    assert controller.presentation.reference == expected


# --------------------------------------------------------- pause boundaries


@pytest.mark.parametrize("book,cue,expected", [
    ("Genesis", "Twenty, verse three", "Genesis 20:3"),
    ("John", "Three, verse sixteen", "John 3:16"),
])
def test_five_second_pause_for_other_required_books(
        qapp, data_dir: Path, monkeypatch, book: str, cue: str,
        expected: str) -> None:
    clock = _clock(monkeypatch)
    controller = _controller(data_dir)
    _send(controller, book, 1)
    clock[0] += 5.0
    _send(controller, cue, 2)
    assert controller.presentation.reference == expected


@pytest.mark.parametrize("pause", [0.3, 0.5, 1.0, 1.5, 2.0, 3.0, 4.0, 5.0, 6.0])
def test_valid_book_anchor_survives_required_pauses(
        qapp, data_dir: Path, monkeypatch, pause: float) -> None:
    clock = _clock(monkeypatch)
    controller = _controller(data_dir)
    _send(controller, "Malachi", 1)
    clock[0] += pause
    _send(controller, "Two, verse five", 2)
    assert controller.presentation.reference == "Malachi 2:5"
    assert controller.asr._reference_context.pending is None


def test_context_expires_after_the_bounded_lifetime(
        qapp, data_dir: Path, monkeypatch) -> None:
    clock = _clock(monkeypatch)
    controller = _controller(data_dir)
    _start_diagnostics(controller, data_dir)
    _send(controller, "Malachi", 1)
    clock[0] += reference_context.MAX_GAP_SECONDS + 1.0
    _send(controller, "Two, verse five", 2)
    assert controller.presentation.reference == ""
    assert controller.asr._reference_context.pending is None
    assert _event_count(controller, models.EVENT_REFERENCE_CONTEXT_EXPIRED) == 1
    assert _event_count(controller, models.EVENT_REFERENCE_NAVIGATION_ACCEPTED) == 0
    controller.stopDiagnosticSession()


# ------------------------------------------------ independent product controls


def test_standalone_book_navigation_is_refined_by_the_next_segment(
        qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    command = parse_command("Open Malachi.")
    assert command is not None and command.action == "go_to_book"
    assert controller._on_navigation_command(command.as_dict()) is True
    assert controller.presentation.reference.startswith("Malachi 1:")

    _send(controller, "Two, verse five", 2)
    assert controller.presentation.reference == "Malachi 2:5"


def test_a_complete_reference_in_one_segment_still_works(
        qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    _send(controller, "Malachi 2:5", 1)
    assert controller.presentation.reference == "Malachi 2:5"


def test_new_book_supersedes_the_old_anchor(
        qapp, data_dir: Path, monkeypatch) -> None:
    clock = _clock(monkeypatch)
    controller = _controller(data_dir)
    _send(controller, "Malachi", 1)
    clock[0] += 0.5
    _send(controller, "Genesis", 2)
    clock[0] += 0.5
    _send(controller, "Two, verse five", 3)
    assert controller.presentation.reference == "Genesis 2:5"


def test_a_new_asr_session_cannot_complete_the_old_anchor(
        qapp, data_dir: Path, monkeypatch) -> None:
    clock = _clock(monkeypatch)
    controller = _controller(data_dir)
    _send(controller, "Malachi", 1, session="old-session")
    clock[0] += 1.0
    _send(controller, "Two, verse five", 2, session="new-session", sequence=2)
    assert controller.presentation.reference == ""
    assert controller.asr._reference_context.pending is None


def test_manual_navigation_invalidates_pending_speech_context(
        qapp, data_dir: Path, monkeypatch) -> None:
    clock = _clock(monkeypatch)
    controller = _controller(data_dir)
    _send(controller, "Malachi", 1)
    command = parse_command("Open Genesis 3.")
    assert command is not None
    assert controller._on_navigation_command(command.as_dict()) is True
    assert controller.presentation.reference == "Genesis 3:1"
    assert controller.asr._reference_context.pending is None

    clock[0] += 1.0
    _send(controller, "Two, verse five", 2)
    assert controller.presentation.reference == "Genesis 3:1"


def test_commentary_and_remaining_verses_do_not_navigate(
        qapp, data_dir: Path, monkeypatch) -> None:
    clock = _clock(monkeypatch)
    controller = _controller(data_dir)
    _send(controller, "Malachi", 1)
    clock[0] += 0.5
    _send(controller, "Malachi was a prophet.", 2)
    clock[0] += 0.5
    _send(controller, "We have two verses remaining.", 3)
    assert controller.presentation.reference == ""
    assert controller.asr._reference_context.pending is None


def test_five_second_pause_with_unrelated_commentary_does_not_complete(
        qapp, data_dir: Path, monkeypatch) -> None:
    clock = _clock(monkeypatch)
    controller = _controller(data_dir)
    _send(controller, "Malachi", 1)
    clock[0] += 5.0
    _send(controller, "We have two verses remaining.", 2)
    assert controller.presentation.reference == ""
    assert controller.asr._reference_context.pending is not None


def test_plausible_but_invalid_chapter_is_rejected(
        qapp, data_dir: Path, monkeypatch) -> None:
    clock = _clock(monkeypatch)
    controller = _controller(data_dir)
    _start_diagnostics(controller, data_dir)
    _send(controller, "Malachi", 1)
    clock[0] += 1.0
    _send(controller, "Twenty-three, verse one", 2)
    assert controller.presentation.reference == ""
    assert _event_count(controller, models.EVENT_REFERENCE_ACCUMULATION_REJECTED) == 1
    assert _event_count(controller, models.EVENT_REFERENCE_NAVIGATION_ACCEPTED) == 0
    controller.stopDiagnosticSession()


def test_translation_change_preserves_canonical_identity(
        qapp, data_dir: Path, monkeypatch) -> None:
    clock = _clock(monkeypatch)
    controller = _controller(data_dir)
    _send(controller, "Malachi", 1)
    assert controller.setBibleTranslation("asv") is True
    clock[0] += 1.0
    _send(controller, "Two, verse five", 2)
    assert controller.presentation.reference == "Malachi 2:5"
    assert controller.presentation.translation == "ASV"


def test_follow_on_voice_commands_off_keeps_follow_behavior(
        qapp, data_dir: Path, monkeypatch) -> None:
    clock = _clock(monkeypatch)
    controller = _controller(data_dir)
    assert controller.navigation.startFollow() is True
    controller.asr.setVoiceCommandsEnabled(False)
    _send(controller, "Malachi", 1)
    clock[0] += 1.0
    _send(controller, "Two, verse five", 2)
    assert controller.navigation.followState == "active"
    assert controller.presentation.reference == "Malachi 2:5"


def test_follow_off_voice_commands_off_does_not_navigate(
        qapp, data_dir: Path, monkeypatch) -> None:
    clock = _clock(monkeypatch)
    controller = _controller(data_dir)
    controller.asr.setVoiceCommandsEnabled(False)
    _send(controller, "Malachi", 1)
    clock[0] += 1.0
    _send(controller, "Two, verse five", 2)
    assert controller.presentation.reference == ""
    assert controller.asr._reference_context.pending is None


def test_follow_off_voice_commands_on_navigates(
        qapp, data_dir: Path, monkeypatch) -> None:
    clock = _clock(monkeypatch)
    controller = _controller(data_dir)
    _send(controller, "Malachi", 1)
    clock[0] += 1.0
    _send(controller, "Two, verse five", 2)
    assert controller.presentation.reference == "Malachi 2:5"
    assert controller.navigation.followState == "stopped"


# ------------------------------------------------- duplicates and diagnostics


def test_partial_book_revisions_do_not_create_duplicate_anchors(
        qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    _start_diagnostics(controller, data_dir)
    _send_partial(controller, "Mala", 1, 1)
    _send_partial(controller, "Malachi", 1, 2)
    _send(controller, "Malachi", 1, sequence=3)
    _send(controller, "Two, verse five", 2, sequence=4)
    assert controller.presentation.reference == "Malachi 2:5"
    assert _event_count(controller, models.EVENT_REFERENCE_ANCHOR_CREATED) == 1
    assert _event_count(controller, models.EVENT_REFERENCE_NAVIGATION_ACCEPTED) == 1
    controller.stopDiagnosticSession()


def test_repeated_final_events_do_not_repeat_navigation(
        qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    _start_diagnostics(controller, data_dir)
    _send(controller, "Malachi", 1)
    _send(controller, "Two, verse five", 2)
    _send(controller, "Two, verse five", 2)
    assert controller.presentation.reference == "Malachi 2:5"
    assert _event_count(controller, models.EVENT_REFERENCE_NAVIGATION_ACCEPTED) == 1
    controller.stopDiagnosticSession()


def test_diagnostics_expose_the_full_reference_context_lifecycle(
        qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    _start_diagnostics(controller, data_dir)
    _send(controller, "Malachi", 1)
    _send(controller, "Two, verse five", 2)
    assert controller.presentation.reference == "Malachi 2:5"
    for event in (
        models.EVENT_REFERENCE_ANCHOR_CREATED,
        models.EVENT_REFERENCE_CONTINUATION,
        models.EVENT_REFERENCE_CONTEXT_MATCHED,
        models.EVENT_REFERENCE_ACCUMULATION_COMPLETED,
        models.EVENT_REFERENCE_NAVIGATION_ACCEPTED,
    ):
        rows = _events(controller, event)
        assert rows, event
        for row in rows:
            assert row.get("session_id") == SESSION
            assert row.get("utterance_id")
            assert row.get("correlation_id")
            assert "text" not in row
    controller.stopDiagnosticSession()
