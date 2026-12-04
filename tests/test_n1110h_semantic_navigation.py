"""§5/§6–§12: four-second semantic stability and complete voice navigation.

Timing is driven by an injected monotonic clock, so the hold is tested at exact
milliseconds instead of with sleeps. The parser matrix uses the same
``parse_command`` the ASR service calls; nothing here adds a second parser or a
second presentation path.
"""

import time
from pathlib import Path

import pytest

from vsl.application.app import AppController
from vsl.asr.navigation_commands import parse_command
from vsl.retrieval.corpus import corpus

ROOT = Path(__file__).resolve().parents[1]
FINAL = "final"


class Clock:
    """A monotonic clock the test moves by hand."""

    def __init__(self, start: float = 1000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def _controller(data_dir: Path) -> AppController:
    return AppController(ROOT, data_dir, open_outputs=False)


def _clocked(data_dir: Path) -> tuple[AppController, Clock]:
    controller = _controller(data_dir)
    clock = Clock()
    controller._clock = clock
    return controller, clock


def _eligible(controller: AppController, text: str) -> dict:
    """Run one explicit-reference search and return its auto-eligible row."""

    assert controller.searchScriptures(text) is True, text
    row = dict(controller.workspace.selectedRow())
    assert row.get("autoEligible") is True, (text, row)
    return row


def _raw(text: str, *, sequence: int = 1, kind: str = FINAL) -> dict:
    return {
        "type": kind,
        "text": text,
        "session_id": "semantic-session",
        "segment_id": sequence,
        "sequence": sequence,
        "language": "en-US",
        "origin": "live",
        "timestamp": time.monotonic(),
    }


# ----------------------------------------------------------- parser matrix

@pytest.mark.parametrize("spoken,action,reference,value", [
    ("Go back", "go_back", "", None),
    ("Go back one step", "go_back", "", None),
    ("Previous", "previous_verse", "", None),
    ("Previous verse", "previous_verse", "", None),
    ("Previous chapter", "previous_chapter", "", None),
    ("Go to previous chapter", "previous_chapter", "", None),
    ("Give me Genesis 23", "go_to_reference", "Genesis 23", None),
    ("Give me Genesis 24 start from verse 33", "go_to_reference",
     "Genesis 24:33", None),
    ("Genesis 24 start from verse 33", "go_to_reference", "Genesis 24:33", None),
    ("Start from Exodus chapter 12 verse 3", "go_to_reference", "Exodus 12:3", None),
    ("Open Genesis 23", "go_to_reference", "Genesis 23", None),
    ("Open Genesis 24 verse 33", "go_to_reference", "Genesis 24:33", None),
    ("Open Numbers 12", "go_to_reference", "Numbers 12", None),
    ("Open Numbers 12 12", "go_to_reference", "Numbers 12:12", None),
    ("Open Herbakuk 3", "go_to_reference", "Habakkuk 3", None),
    ("Open Exodus 12 vs 3", "go_to_reference", "Exodus 12:3", None),
    ("verse sixteen", "go_to_verse", "", 16),
])
def test_spoken_navigation_matrix(spoken, action, reference, value):
    command = parse_command(spoken)
    assert command is not None, spoken
    assert command.action == action, spoken
    assert command.reference == reference, spoken
    assert command.value == value, spoken


@pytest.mark.parametrize("spoken", [
    "Open",
    "Genesis 23 start from verse 33",          # Genesis 23 has 20 verses
    "Give me Genesis 23 start from verse 33",
    "Open Genesis 23 verse 33",
    "Numbers 99 1",                            # chapter beyond the book
    "Exodus 12 verse 99",                      # verse beyond the chapter
    "we have twelve people in three groups",
    "I have seven points",
    "We are moving to the next chapter",
])
def test_unsupported_or_invalid_phrases_are_not_commands(spoken):
    command = parse_command(spoken)
    assert command is None, (spoken, command)


@pytest.mark.parametrize("spoken,reference,presented", [
    ("Numbers 12 12", "Numbers 12:12", True),
    ("Exodus 12 verse 3", "Exodus 12:3", True),
    ("Exodus 12 verses 3", "Exodus 12:3", True),
    ("Exodus 12 v 3", "Exodus 12:3", True),
    ("Exodus 12 vs 3", "Exodus 12:3", True),
    ("Exodus 12 versus 3", "Exodus 12:3", True),
    ("Exodus chapter 12 verse 3", "Exodus 12:3", True),
    ("Herbakuk 3 17", "Habakkuk 3:17", True),
    ("Herbakuk three seventeen", "Habakkuk 3:17", True),
    # A chapter-only cue opens the chapter as a candidate, never verse 1.
    ("Numbers 12", "Numbers 12", False),
    ("Herbakuk chapter three", "Habakkuk 3", False),
    ("John chapter 3", "John 3", False),
])
def test_compact_references_resolve_through_the_asr_path(
        qapp, data_dir: Path, spoken, reference, presented):
    controller = _controller(data_dir)
    controller.asr._handle_raw(_raw(spoken, sequence=1))
    rows = controller.workspace.retrievalRows
    assert rows and rows[0]["reference"] == reference, (spoken, rows[:1])
    if presented:
        assert controller.presentation.reference == reference, spoken
    else:
        assert controller.presentation.reference == "", spoken
        assert rows[0]["chapterOnly"] is True, spoken


# ------------------------------------------------------- navigation history

def _say(controller: AppController, spoken: str) -> bool:
    command = parse_command(spoken)
    assert command is not None, spoken
    return controller._on_navigation_command(command.as_dict())


def test_go_back_restores_the_previous_navigation_state(qapp, data_dir: Path):
    controller = _controller(data_dir)
    assert _say(controller, "Open John 3:16") is True
    assert _say(controller, "Open Psalms 23:1") is True
    assert controller.presentation.reference == "Psalms 23:1"
    assert controller.navigation.historyDepth == 1

    assert _say(controller, "Go back") is True
    assert controller.presentation.reference == "John 3:16"
    # The restored state is not appended again.
    assert controller.navigation.historyDepth == 0


def test_go_back_one_step_is_the_same_command(qapp, data_dir: Path):
    controller = _controller(data_dir)
    assert _say(controller, "Open John 3:16") is True
    assert _say(controller, "Open Acts 2:4") is True
    assert _say(controller, "Go back one step") is True
    assert controller.presentation.reference == "John 3:16"


def test_go_back_with_no_history_stays_put(qapp, data_dir: Path):
    controller = _controller(data_dir)
    assert controller.presentation.reference == ""
    assert _say(controller, "Open John 3:16") is True
    revision = controller.presentation.revision
    assert _say(controller, "Go back") is False
    assert controller.presentation.reference == "John 3:16"
    assert controller.presentation.revision == revision
    assert controller.workspace.bibleBook == ""       # browser untouched


def test_history_covers_books_chapters_and_manual_presentations(
        qapp, data_dir: Path):
    store = corpus("kjv")
    controller = _controller(data_dir)
    assert _say(controller, "Open Genesis 1:1") is True
    assert _say(controller, "Open Genesis 1:2") is True       # same chapter
    assert _say(controller, "Open Genesis 2:1") is True       # next chapter
    assert _say(controller, "Open Exodus 1:1") is True        # next book

    assert controller.navigation.historyDepth == 3
    assert _say(controller, "Go back") is True
    assert controller.presentation.reference == "Genesis 2:1"
    assert _say(controller, "Go back") is True
    assert controller.presentation.reference == "Genesis 1:2"
    assert _say(controller, "Go back") is True
    assert controller.presentation.reference == "Genesis 1:1"
    assert controller.navigation.historyDepth == 0

    row = controller.workspace.bibleRowForReference("Psalms 23:1")
    assert controller.presentManualRow(row) is True
    assert controller.navigation.historyDepth == 1
    assert _say(controller, "Go back") is True
    assert controller.presentation.reference == "Genesis 1:1"
    assert store.books[0] == "Genesis"


# --------------------------------------------------- previous verse/chapter

def test_previous_verse_crosses_into_the_previous_chapter(qapp, data_dir: Path):
    controller = _controller(data_dir)
    assert _say(controller, "Open John 3:1") is True
    assert _say(controller, "Previous verse") is True
    assert controller.presentation.reference == "John 2:25"
    assert _say(controller, "Previous") is True
    assert controller.presentation.reference == "John 2:24"


def test_previous_verse_at_the_first_verse_of_the_bible_is_safe(
        qapp, data_dir: Path):
    controller = _controller(data_dir)
    assert _say(controller, "Open Genesis 1:1") is True
    revision = controller.presentation.revision
    assert _say(controller, "Previous verse") is False
    assert controller.presentation.reference == "Genesis 1:1"
    assert controller.presentation.revision == revision


def test_previous_chapter_stays_inside_the_book(qapp, data_dir: Path):
    controller = _controller(data_dir)
    assert _say(controller, "Open John 3:16") is True
    assert _say(controller, "Previous chapter") is True
    assert controller.presentation.reference == "John 2:1"

    assert _say(controller, "Open John 1:1") is True
    revision = controller.presentation.revision
    assert _say(controller, "Previous chapter") is False
    assert controller.presentation.reference == "John 1:1"
    assert controller.presentation.revision == revision


def test_previous_navigation_without_a_position_does_not_invent_one(
        qapp, data_dir: Path):
    controller = _controller(data_dir)
    for spoken in ("Previous", "Previous verse", "Previous chapter", "Go back"):
        assert _say(controller, spoken) is False, spoken
        assert controller.presentation.reference == "", spoken
        assert controller.workspace.bibleBook == "", spoken


def test_previous_navigation_works_from_a_manual_selection(qapp, data_dir: Path):
    controller = _controller(data_dir)
    row = controller.workspace.bibleRowForReference("Psalms 23:2")
    assert controller.presentManualRow(row) is True
    assert _say(controller, "Previous verse") is True
    assert controller.presentation.reference == "Psalms 23:1"
    assert controller.presentation.translation == "KJV"


# ------------------------------------------------------- semantic stability

def test_the_first_accepted_result_is_presented_immediately(qapp, data_dir: Path):
    controller, clock = _clocked(data_dir)
    row = _eligible(controller, "Psalms 23:1")

    started = clock.now
    assert controller.presentAutomatic(row) is True
    assert controller.presentation.reference == "Psalms 23:1"
    assert clock.now == started                     # no delay at all
    assert controller._semantic_hold_until == started + 4.0


def test_a_second_result_is_held_for_four_seconds(qapp, data_dir: Path):
    controller, clock = _clocked(data_dir)
    first = _eligible(controller, "Psalms 23:1")
    assert controller.presentAutomatic(first) is True

    clock.advance(1.0)
    second = _eligible(controller, "John 3:16")
    assert controller.presentAutomatic(second) is False
    assert controller.presentation.reference == "Psalms 23:1"
    assert controller._pending_semantic["reference"] == "John 3:16"

    clock.advance(2.9)
    controller._on_semantic_hold_expired()
    assert controller.presentation.reference == "Psalms 23:1"

    clock.advance(0.2)
    controller._on_semantic_hold_expired()
    assert controller.presentation.reference == "John 3:16"
    assert controller._semantic_hold_until == clock.now + 4.0


def test_the_newest_pending_candidate_wins(qapp, data_dir: Path):
    controller, clock = _clocked(data_dir)
    assert controller.presentAutomatic(_eligible(controller, "Psalms 23:1")) is True

    clock.advance(1.0)
    controller.presentAutomatic(_eligible(controller, "John 3:16"))
    clock.advance(1.0)
    controller.presentAutomatic(_eligible(controller, "Genesis 1:1"))
    assert controller._pending_semantic["reference"] == "Genesis 1:1"

    clock.advance(2.1)
    controller._on_semantic_hold_expired()
    assert controller.presentation.reference == "Genesis 1:1"


def test_a_rejected_candidate_never_becomes_pending(qapp, data_dir: Path):
    controller, clock = _clocked(data_dir)
    assert controller.presentAutomatic(_eligible(controller, "Psalms 23:1")) is True

    clock.advance(1.0)
    assert controller.searchScriptures("love 1") is True
    ineligible = dict(controller.workspace.retrievalRows[0])
    assert ineligible["autoEligible"] is not True
    assert controller.presentAutomatic(ineligible) is False
    assert controller._pending_semantic is None

    clock.advance(3.1)
    controller._on_semantic_hold_expired()
    assert controller.presentation.reference == "Psalms 23:1"


def test_a_stale_pending_candidate_is_discarded(qapp, data_dir: Path):
    controller, clock = _clocked(data_dir)
    assert controller.presentAutomatic(_eligible(controller, "Psalms 23:1")) is True
    clock.advance(1.0)
    assert controller.presentAutomatic(_eligible(controller, "John 3:16")) is False
    assert controller._pending_semantic["reference"] == "John 3:16"

    # A newer request supersedes the pending candidate's request identity.
    assert controller.searchScriptures("love 1") is True
    clock.advance(3.1)
    controller._on_semantic_hold_expired()
    assert controller.presentation.reference == "Psalms 23:1"
    assert controller._pending_semantic is None


def test_a_duplicate_does_not_restart_the_hold(qapp, data_dir: Path):
    controller, clock = _clocked(data_dir)
    row = _eligible(controller, "Psalms 23:1")
    assert controller.presentAutomatic(row) is True
    deadline = controller._semantic_hold_until
    revision = controller.presentation.revision

    clock.advance(1.0)
    assert controller.presentAutomatic(dict(row)) is False
    assert controller._semantic_hold_until == deadline
    assert controller.presentation.revision == revision
    assert controller._pending_semantic is None


def test_duplicate_asr_finals_do_not_restart_the_hold(qapp, data_dir: Path):
    controller, clock = _clocked(data_dir)
    assert controller.presentAutomatic(_eligible(controller, "Psalms 23:1")) is True
    deadline = controller._semantic_hold_until

    controller.asr._handle_raw(_raw("we will now take the offering", sequence=2))
    controller.asr._handle_raw(_raw("we will now take the offering", sequence=2))
    clock.advance(1.0)
    assert controller._semantic_hold_until == deadline
    assert controller.presentation.reference == "Psalms 23:1"


def test_invalid_references_never_populate_the_display(qapp, data_dir: Path):
    controller = _controller(data_dir)
    for spoken in ("Genesis 23 start from verse 33", "Numbers 99 1",
                   "Exodus 12 verse 99", "Open"):
        command = parse_command(spoken)
        assert command is None, spoken
        assert controller.presentation.reference == "", spoken
        assert controller.presentation.revision == 0, spoken


# ------------------------------------------------ higher-priority interruption

def test_manual_presentation_preempts_a_pending_candidate(qapp, data_dir: Path):
    controller, clock = _clocked(data_dir)
    assert controller.presentAutomatic(_eligible(controller, "Psalms 23:1")) is True
    clock.advance(1.0)
    controller.presentAutomatic(_eligible(controller, "John 3:16"))
    assert controller._pending_semantic is not None

    row = controller.workspace.bibleRowForReference("Genesis 1:2")
    assert controller.presentManualRow(row) is True
    assert controller.presentation.reference == "Genesis 1:2"
    assert controller._pending_semantic is None
    assert controller._semantic_hold_until == 0.0

    clock.advance(4.0)
    controller._on_semantic_hold_expired()
    assert controller.presentation.reference == "Genesis 1:2"


def test_explicit_command_preempts_a_pending_candidate(qapp, data_dir: Path):
    controller, clock = _clocked(data_dir)
    assert controller.presentAutomatic(_eligible(controller, "Psalms 23:1")) is True
    clock.advance(1.0)
    controller.presentAutomatic(_eligible(controller, "John 3:16"))

    assert _say(controller, "Open Exodus 12 3") is True
    assert controller.presentation.reference == "Exodus 12:3"
    assert controller._pending_semantic is None

    clock.advance(4.0)
    controller._on_semantic_hold_expired()
    assert controller.presentation.reference == "Exodus 12:3"


def test_go_back_preempts_a_pending_candidate(qapp, data_dir: Path):
    controller, clock = _clocked(data_dir)
    assert _say(controller, "Open Genesis 1:1") is True
    assert _say(controller, "Open Genesis 1:2") is True
    assert controller.presentAutomatic(_eligible(controller, "John 3:16")) is True
    clock.advance(1.0)
    controller.presentAutomatic(_eligible(controller, "Psalms 23:1"))

    assert _say(controller, "Go back") is True
    assert controller.presentation.reference == "Genesis 1:1"
    assert controller._pending_semantic is None
    clock.advance(4.0)
    controller._on_semantic_hold_expired()
    assert controller.presentation.reference == "Genesis 1:1"


def test_previous_navigation_is_not_delayed_by_the_hold(qapp, data_dir: Path):
    controller, clock = _clocked(data_dir)
    assert _say(controller, "Open John 3:16") is True
    assert controller.presentAutomatic(_eligible(controller, "Psalms 23:1")) is True
    clock.advance(0.5)
    controller.presentAutomatic(_eligible(controller, "Genesis 1:1"))

    # Navigation follows whatever is actually live (the automatic result), and
    # the pending Genesis candidate is discarded by the explicit command.
    assert _say(controller, "Previous verse") is True
    assert controller.presentation.reference == "Psalms 22:31"
    assert _say(controller, "Previous chapter") is True
    assert controller.presentation.reference == "Psalms 21:1"
    assert controller._pending_semantic is None


def test_clear_discards_pending_semantic_content(qapp, data_dir: Path):
    controller, clock = _clocked(data_dir)
    assert controller.presentAutomatic(_eligible(controller, "Psalms 23:1")) is True
    clock.advance(1.0)
    controller.presentAutomatic(_eligible(controller, "John 3:16"))
    assert controller._pending_semantic is not None

    controller.clearAll()
    assert controller._pending_semantic is None
    assert controller._semantic_hold_until == 0.0

    clock.advance(4.0)
    controller._on_semantic_hold_expired()
    assert controller.presentation.reference == "Psalms 23:1"
    assert controller.workspace.bibleBook == ""


def test_black_and_live_do_not_create_content(qapp, data_dir: Path):
    controller, clock = _clocked(data_dir)
    assert controller.presentAutomatic(_eligible(controller, "Psalms 23:1")) is True
    clock.advance(1.0)
    controller.presentAutomatic(_eligible(controller, "John 3:16"))

    controller.blackAll()
    assert controller._pending_semantic is None
    controller.goLive()
    clock.advance(4.0)
    controller._on_semantic_hold_expired()
    assert controller.presentation.reference == "Psalms 23:1"

    controller.goLive()
    assert controller.presentation.reference == "Psalms 23:1"
    assert controller.presentation.hasContent is True


def test_stopping_listening_discards_pending_content(qapp, data_dir: Path):
    controller, clock = _clocked(data_dir)
    assert controller.presentAutomatic(_eligible(controller, "Psalms 23:1")) is True
    clock.advance(1.0)
    controller.presentAutomatic(_eligible(controller, "John 3:16"))
    assert controller._pending_semantic is not None

    controller.asr.changed.emit()          # listening is stopped in this instance
    assert controller._pending_semantic is None
    assert controller._semantic_hold_until == 0.0
    clock.advance(4.0)
    controller._on_semantic_hold_expired()
    assert controller.presentation.reference == "Psalms 23:1"


def test_browser_activity_discards_pending_content(qapp, data_dir: Path):
    controller, clock = _clocked(data_dir)
    assert controller.presentAutomatic(_eligible(controller, "Psalms 23:1")) is True
    clock.advance(1.0)
    controller.presentAutomatic(_eligible(controller, "John 3:16"))

    controller.openBibleBrowser()
    assert controller._pending_semantic is None
    clock.advance(4.0)
    controller._on_semantic_hold_expired()
    assert controller.presentation.reference == "Psalms 23:1"


# --------------------------------------------------- ASR event integration

def test_split_reference_segments_still_join(qapp, data_dir: Path):
    controller = _controller(data_dir)
    controller.asr._handle_raw(_raw("John chapter three", sequence=1))
    controller.asr._handle_raw(_raw("verse sixteen", sequence=2))
    assert controller.presentation.reference == "John 3:16"


def test_duplicate_final_events_do_not_present_twice(qapp, data_dir: Path):
    controller = _controller(data_dir)
    controller.asr._handle_raw(_raw("Open John 3:16", sequence=1))
    revision = controller.presentation.revision
    controller.asr._handle_raw(_raw("Open John 3:16", sequence=1))
    assert controller.presentation.revision == revision


def test_unanchored_verse_cue_falls_through_to_retrieval(qapp, data_dir: Path):
    controller = _controller(data_dir)
    before = controller.workspace.lastRequestId
    assert controller._on_navigation_command(
        {"action": "go_to_verse", "value": 16}) is False
    controller.asr._handle_raw(_raw("verse sixteen", sequence=1))
    assert controller.workspace.lastRequestId == before + 1
    assert controller.presentation.reference == ""
