"""N-1.11.2 acceptance: chapter-anchored continuous Scripture Follow.

These tests deliberately drive the production objects: ``AppController``,
``ScriptureNavigation``, the real corpus and ``PresentationService``.  The
chapter tests use corpus-derived transcript fixtures so they prove alignment
behaviour, not acoustic recognition.
"""

from __future__ import annotations

import time
from pathlib import Path

import pytest
from PySide6.QtCore import QUrl
from PySide6.QtQuick import QQuickView
from PySide6.QtTest import QTest

from vsl.application.app import AppController
from vsl.asr.adapter import FINAL, PARTIAL
from vsl.asr.navigation_commands import parse_command as parse_navigation
from vsl.follow.declarations import parse_declaration
from vsl.retrieval.corpus import corpus

ROOT = Path(__file__).resolve().parents[1]


def _controller(data_dir: Path) -> AppController:
    return AppController(ROOT, data_dir, open_outputs=False)


def _final(text: str, *, utterance: str, sequence: int = 1,
           revision: int = 1, session: str = "follow-session") -> dict:
    return {
        "kind": "final",
        "final": True,
        "text": text,
        "sessionId": session,
        "utteranceId": utterance,
        "revision": revision,
        "sequence": sequence,
    }


def _follow(controller: AppController, text: str, *, utterance: str,
            sequence: int = 1, revision: int = 1) -> bool:
    return controller._on_follow_activity(
        _final(text, utterance=utterance, sequence=sequence, revision=revision)
    )


def _raw(kind: str, text: str, *, sequence: int = 1, segment: int = 1,
         session: str = "follow-session") -> dict:
    return {
        "type": kind,
        "text": text,
        "session_id": session,
        "segment_id": segment,
        "sequence": sequence,
        "language": "en-US",
        "timestamp": time.monotonic(),
    }


def _verse(book: str, chapter: int, verse: int, translation: str = "kjv") -> str:
    return corpus(translation).verse(book, chapter, verse).text


# ------------------------------------------------------------ declarations


@pytest.mark.parametrize("spoken,start,end", [
    ("We are reading Genesis chapter 20.", 1, None),
    ("We are reading from the book of Genesis chapter 20.", 1, None),
    ("We are reading from Genesis 20.", 1, None),
    ("Turn with me to Genesis chapter 20.", 1, None),
    ("Open your Bible to Genesis chapter 20.", 1, None),
    ("Let's go to Genesis chapter 20.", 1, None),
    ("Our text today is Genesis chapter 20.", 1, None),
    ("Our reading is from Genesis chapter 20.", 1, None),
    ("We are looking at Genesis chapter 20.", 1, None),
    ("Genesis chapter 20, starting from verse 3.", 3, None),
    ("Genesis chapter 20, beginning at verse 3.", 3, None),
    ("Start reading from Genesis 20 verse 3.", 3, None),
    ("Start at the third verse.", 3, None),
    ("Let's begin with Genesis 20:3.", 3, None),
    ("Genesis chapter 20, verses 3 to 7.", 3, 7),
    ("Genesis 20 verses 3 through 7.", 3, 7),
    ("Genesis chapter 20 from verse 3 to verse 7.", 3, 7),
    ("Let's read Genesis 20:3-7.", 3, 7),
    ("We will start at verse 3 and stop at verse 7.", 3, 7),
    ("Read from Genesis 20 verse 3 down to verse 7.", 3, 7),
    ("Begin at the third verse and continue to the seventh verse.", 3, 7),
    ("We are taking verses 3 through 7.", 3, 7),
    ("From verse 3 up to verse 7.", 3, 7),
    ("Starting at verse 3, ending at verse 7.", 3, 7),
])
def test_declaration_phrase_table(spoken: str, start: int, end: int | None) -> None:
    context = dict(current_book="Genesis", current_chapter=20,
                   current_verse=1, current_start=1)
    declaration = parse_declaration(spoken, "kjv", **context)
    assert declaration is not None, spoken
    assert (declaration.start_verse, declaration.end_verse) == (start, end)



@pytest.mark.parametrize("spoken,expected", [
    ("We are reading Genesis chapter 20.", "Genesis 20:1"),
    ("We are reading from the book of Genesis chapter 20.", "Genesis 20:1"),
    ("Turn with me to Genesis chapter 20.", "Genesis 20:1"),
    ("Open Genesis 20.", "Genesis 20:1"),
    ("We are reading Psalm 119.", "Psalms 119:1"),
    ("We are reading First Samuel chapter 17.", "1 Samuel 17:1"),
    ("We are reading Second Samuel chapter 7.", "2 Samuel 7:1"),
    ("Our text today is Genesis chapter 20.", "Genesis 20:1"),
    ("Our reading is from Genesis chapter 20.", "Genesis 20:1"),
    ("We are looking at Genesis chapter 20.", "Genesis 20:1"),
])
def test_chapter_only_declaration_presents_verse_one_immediately(
        qapp, data_dir: Path, spoken: str, expected: str) -> None:
    controller = _controller(data_dir)
    assert controller.navigation.startFollow() is True
    assert controller.presentation.reference == ""
    assert _follow(controller, spoken, utterance="declaration") is True
    assert controller.presentation.reference == expected
    assert controller.presentation.translation == "KJV"
    assert controller.navigation.followState == "active"
    assert controller.navigation.followGeneration == 1


def test_chapter_declaration_through_the_existing_asr_service(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    assert controller.navigation.startFollow() is True
    controller.asr._handle_raw(_raw(FINAL, "We are reading Genesis chapter 20."))
    assert controller.presentation.reference == "Genesis 20:1"
    controller.asr._handle_raw(_raw(FINAL, _verse("Genesis", 20, 3), sequence=2,
                                   segment=2))
    assert controller.presentation.reference == "Genesis 20:3"


@pytest.mark.parametrize("spoken,expected", [
    ("We are reading Genesis chapter 20 starting from verse 3.", "Genesis 20:3"),
    ("Start from Genesis 20 verse 5.", "Genesis 20:5"),
    ("Let's begin at John chapter 3 verse 16.", "John 3:16"),
    ("Genesis chapter 20, beginning at verse 3.", "Genesis 20:3"),
])
def test_explicit_starting_verse_is_presented_immediately(
        qapp, data_dir: Path, spoken: str, expected: str) -> None:
    controller = _controller(data_dir)
    assert controller.navigation.startFollow() is True
    assert _follow(controller, spoken, utterance="start") is True
    assert controller.presentation.reference == expected
    assert controller.navigation.followRange == ""


def test_session_relative_starting_verse_needs_an_active_chapter(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    assert controller.navigation.startFollow() is True
    assert _follow(controller, "We are reading Genesis chapter 20.",
                   utterance="chapter") is True
    assert _follow(controller, "We are picking it up at verse 7.",
                   utterance="start7", sequence=2) is True
    assert controller.presentation.reference == "Genesis 20:7"
    assert controller.navigation.followState == "active"


@pytest.mark.parametrize("spoken", [
    "Genesis chapter 20 verses 3 to 7.",
    "Genesis 20 verses 3 through 7.",
    "Genesis chapter 20 from verse 3 to verse 7.",
    "Open Genesis 20:3-7.",
    "We are taking verses 3 through 7.",
])
def test_explicit_range_starts_at_the_first_verse(qapp, data_dir: Path, spoken: str) -> None:
    controller = _controller(data_dir)
    assert controller.navigation.startFollow() is True
    if spoken.startswith("We are taking"):
        assert _follow(controller, "We are reading Genesis chapter 20.",
                       utterance="scope") is True
        assert _follow(controller, spoken, utterance="range", sequence=2) is True
    else:
        assert _follow(controller, spoken, utterance="range") is True
    assert controller.presentation.reference == "Genesis 20:3"
    assert controller.navigation.followRange == "3-7"
    assert controller.navigation.followRangeActive is True


# ----------------------------------------------------- arbitrary first verse


def test_aligner_finds_genesis_20_3_without_reading_verses_1_and_2(
        qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    assert controller.navigation.startFollow() is True
    assert _follow(controller, "We are reading Genesis chapter 20.",
                   utterance="chapter") is True
    assert controller.presentation.reference == "Genesis 20:1"
    assert _follow(controller, _verse("Genesis", 20, 3), utterance="v3",
                   sequence=2) is True
    assert controller.presentation.reference == "Genesis 20:3"
    assert _follow(controller, _verse("Genesis", 20, 4), utterance="v4",
                   sequence=3) is True
    assert controller.presentation.reference == "Genesis 20:4"


def test_aligner_tolerates_asr_substitutions_and_dropped_words(
        qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    assert controller.navigation.startFollow() is True
    assert _follow(controller, "We are reading Genesis chapter 20.",
                   utterance="chapter") is True
    words = _verse("Genesis", 20, 3).split()
    corrupted = " ".join(word for index, word in enumerate(words)
                         if index % 9 != 4)
    corrupted = corrupted.replace("Abimelech", "Abimilech")
    assert _follow(controller, corrupted, utterance="corrupt3", sequence=2) is True
    assert controller.presentation.reference == "Genesis 20:3"


def test_aligner_finds_a_later_starting_verse_seven(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    assert controller.navigation.startFollow() is True
    assert _follow(controller, "We are reading Genesis chapter 20.",
                   utterance="chapter") is True
    assert _follow(controller, _verse("Genesis", 20, 7), utterance="v7",
                   sequence=2) is True
    assert controller.presentation.reference == "Genesis 20:7"


def test_arbitrary_start_works_in_a_long_chapter(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    assert controller.navigation.startFollow() is True
    assert _follow(controller, "We are reading Psalm 119.",
                   utterance="psalm") is True
    assert controller.presentation.reference == "Psalms 119:1"
    assert _follow(controller, _verse("Psalms", 119, 5), utterance="p5",
                   sequence=2) is True
    assert controller.presentation.reference == "Psalms 119:5"


def test_reading_can_start_mid_verse(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    assert controller.navigation.startFollow() is True
    assert _follow(controller, "We are reading Genesis chapter 20.",
                   utterance="chapter") is True
    opening = " ".join(_verse("Genesis", 20, 5).split()[:12])
    assert _follow(controller, opening, utterance="mid5", sequence=2) is True
    assert controller.presentation.reference == "Genesis 20:5"


def test_reading_only_a_middle_range_of_the_chapter(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    assert controller.navigation.startFollow() is True
    assert _follow(controller, "We are reading Genesis chapter 20.",
                   utterance="chapter") is True
    for sequence, verse in enumerate((5, 6, 7), start=2):
        assert _follow(controller, _verse("Genesis", 20, verse),
                       utterance=f"v{verse}", sequence=sequence) is True
    assert controller.presentation.reference == "Genesis 20:7"


def test_new_asr_session_resets_buffer_and_generation(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    assert controller.navigation.startFollow() is True
    assert _follow(controller, "We are reading Genesis chapter 20.",
                   utterance="chapter") is True
    assert _follow(controller, _verse("Genesis", 20, 3), utterance="v3",
                   sequence=2) is True
    generation = controller.navigation.followGeneration
    controller._on_asr_session_start()
    assert controller.navigation.followGeneration > generation
    # Sequence numbering restarts with the new source and may reuse low values.
    assert _follow(controller, _verse("Genesis", 20, 4), utterance="new-v4",
                   sequence=1) is True
    assert controller.presentation.reference == "Genesis 20:4"


def test_established_range_follows_each_source_verse_and_holds_the_end(
        qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    assert controller.navigation.startFollow() is True
    assert _follow(controller, "We are reading Genesis chapter 20, verses 3 to 7.",
                   utterance="range") is True
    assert controller.presentation.reference == "Genesis 20:3"
    for sequence, verse in enumerate(range(3, 8), start=2):
        _follow(controller, _verse("Genesis", 20, verse),
                utterance=f"v{verse}", sequence=sequence)
    assert controller.presentation.reference == "Genesis 20:7"
    assert controller.navigation.followRangeComplete is True
    assert controller.navigation.followState == "active"
    assert "range complete" in controller.navigation.followDetail.casefold()
    # Commentary and missing transcript events retain the confirmed end.
    assert _follow(controller,
                   "This teaches us that God is faithful in every situation.",
                   utterance="commentary", sequence=9) is False
    assert controller.presentation.reference == "Genesis 20:7"
    assert _follow(controller, "Amen. Let us receive this word today.",
                   utterance="amen", sequence=10) is False
    assert controller.presentation.reference == "Genesis 20:7"


def test_short_reading_stops_before_the_announced_end(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    assert controller.navigation.startFollow() is True
    assert _follow(controller, "We are reading Genesis chapter 20, verses 3 to 7.",
                   utterance="range") is True
    for sequence, verse in enumerate((3, 4, 5), start=2):
        _follow(controller, _verse("Genesis", 20, verse),
                utterance=f"v{verse}", sequence=sequence)
    assert controller.presentation.reference == "Genesis 20:5"
    assert controller.navigation.followRangeActive is True
    assert _follow(controller, "So we see grace and obedience together.",
                   utterance="commentary", sequence=8) is False
    assert controller.presentation.reference == "Genesis 20:5"


def test_reading_beyond_the_range_keeps_following(qapp, data_dir: Path) -> None:
    """Reading verse 8 after a "3 to 7" range advances without being announced."""
    controller = _controller(data_dir)
    assert controller.navigation.startFollow() is True
    assert _follow(controller, "We are reading Genesis chapter 20, verses 3 to 7.",
                   utterance="range") is True
    _follow(controller, _verse("Genesis", 20, 7), utterance="v7", sequence=2)
    assert controller.navigation.followRangeComplete is True
    for sequence, verse in enumerate((8, 9, 10), start=3):
        assert _follow(controller, _verse("Genesis", 20, verse),
                       utterance=f"v{verse}", sequence=sequence) is True
        assert controller.presentation.reference == f"Genesis 20:{verse}"
    assert controller.navigation.followRangeComplete is False
    assert "extended" in controller.navigation.followDetail.casefold()
    # Commentary after leaving the range still holds the current verse.
    assert _follow(controller, "So we see grace and obedience together.",
                   utterance="commentary", sequence=9) is False
    assert controller.presentation.reference == "Genesis 20:10"


def test_reading_before_the_range_start_is_followed(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    assert controller.navigation.startFollow() is True
    assert _follow(controller, "We are reading Genesis chapter 20, verses 3 to 7.",
                   utterance="range") is True
    _follow(controller, _verse("Genesis", 20, 5), utterance="v5", sequence=2)
    assert controller.presentation.reference == "Genesis 20:5"
    # Backward inside the range, and before its start, are both followed.
    assert _follow(controller, _verse("Genesis", 20, 3), utterance="v3",
                   sequence=3) is True
    assert controller.presentation.reference == "Genesis 20:3"
    assert _follow(controller, _verse("Genesis", 20, 1), utterance="v1",
                   sequence=4) is True
    assert controller.presentation.reference == "Genesis 20:1"


def test_new_declaration_leaves_a_completed_range(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    assert controller.navigation.startFollow() is True
    assert _follow(controller, "We are reading Genesis chapter 20, verses 3 to 7.",
                   utterance="range") is True
    _follow(controller, _verse("Genesis", 20, 7), utterance="v7", sequence=2)
    assert _follow(controller, "Now let us go to Genesis chapter 21.",
                   utterance="next", sequence=3) is True
    assert controller.presentation.reference == "Genesis 21:1"


def test_repeated_chapter_mention_does_not_reset_the_confirmed_cursor(
        qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    assert controller.navigation.startFollow() is True
    assert _follow(controller, "We are reading Genesis chapter 20.",
                   utterance="chapter") is True
    assert _follow(controller, _verse("Genesis", 20, 5), utterance="v5",
                   sequence=2) is True
    assert _follow(controller, "Genesis chapter 20.", utterance="repeat",
                   sequence=3) is True
    assert controller.presentation.reference == "Genesis 20:5"


def test_range_refinement_reuses_the_chapter_and_updates_the_cursor(
        qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    assert controller.navigation.startFollow() is True
    assert _follow(controller, "We are reading Genesis chapter 20.",
                   utterance="chapter") is True
    generation = controller.navigation.followGeneration
    assert _follow(controller, "Let's begin from verse 3 down to verse 7.",
                   utterance="refine", sequence=2) is True
    assert controller.presentation.reference == "Genesis 20:3"
    assert controller.navigation.followGeneration == generation
    assert controller.navigation.followRange == "3-7"
    for sequence, verse in enumerate(range(4, 8), start=3):
        _follow(controller, _verse("Genesis", 20, verse),
                utterance=f"v{verse}", sequence=sequence)
    assert controller.presentation.reference == "Genesis 20:7"
    assert controller.navigation.followRangeComplete is True


def test_end_only_refinement_keeps_the_actual_cursor(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    assert controller.navigation.startFollow() is True
    assert _follow(controller, "We are reading Genesis chapter 20, verses 3 to 7.",
                   utterance="range") is True
    _follow(controller, _verse("Genesis", 20, 7), utterance="v7", sequence=2)
    assert controller.navigation.followRangeComplete is True
    assert _follow(controller, "Let's continue reading down to verse 10.",
                   utterance="extend", sequence=3) is True
    assert controller.presentation.reference == "Genesis 20:7"
    assert controller.navigation.followRange == "3-10"
    assert controller.navigation.followRangeActive is True


# ------------------------------------------------------- movement stability


def test_repetition_skips_and_backward_movement(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    assert controller.navigation.startFollow() is True
    assert _follow(controller, "We are reading Genesis chapter 20.",
                   utterance="chapter") is True
    assert _follow(controller, _verse("Genesis", 20, 3), utterance="v3",
                   sequence=2) is True
    assert _follow(controller, _verse("Genesis", 20, 3), utterance="v3-repeat",
                   sequence=3) is False
    assert controller.presentation.reference == "Genesis 20:3"
    assert _follow(controller, _verse("Genesis", 20, 5), utterance="v5",
                   sequence=4) is True
    assert controller.presentation.reference == "Genesis 20:5"
    assert _follow(controller, _verse("Genesis", 20, 3), utterance="back3",
                   sequence=5) is True
    assert controller.presentation.reference == "Genesis 20:3"
    assert _follow(controller, _verse("Genesis", 20, 8), utterance="v8",
                   sequence=6) is True
    assert controller.presentation.reference == "Genesis 20:8"


def test_commentary_does_not_move_and_noise_does_not_invent_a_verse(
        qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    assert controller.navigation.startFollow() is True
    assert _follow(controller, "We are reading Genesis chapter 20.",
                   utterance="chapter") is True
    assert _follow(controller, _verse("Genesis", 20, 3), utterance="v3",
                   sequence=2) is True
    for sequence, text in enumerate((
        "The Lord is faithful to his promise and we can trust him.",
        "There are three lessons for us in this chapter.",
        "Verse seven teaches us something about grace.",
        "Let's discuss the meaning of this passage together.",
    ), start=3):
        assert _follow(controller, text, utterance=f"speech{sequence}",
                       sequence=sequence) is False
    assert controller.presentation.reference == "Genesis 20:3"


def test_partial_duplicate_and_out_of_order_finals_cannot_move(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    assert controller.navigation.startFollow() is True
    assert _follow(controller, "We are reading Genesis chapter 20.",
                   utterance="chapter", sequence=1) is True
    partial = _final(_verse("Genesis", 20, 4), utterance="p1", sequence=2)
    partial.update({"kind": "partial", "final": False})
    assert controller._on_follow_activity(partial) is False
    assert controller.presentation.reference == "Genesis 20:1"
    final4 = _final(_verse("Genesis", 20, 4), utterance="v4", sequence=3)
    assert controller._on_follow_activity(final4) is True
    assert controller.presentation.reference == "Genesis 20:4"
    assert controller._on_follow_activity(final4) is False
    stale = _final(_verse("Genesis", 20, 3), utterance="v3", sequence=2)
    assert controller._on_follow_activity(stale) is False
    assert controller.presentation.reference == "Genesis 20:4"


# ------------------------------------------------------ ownership, chapters


def test_asr_split_chapter_and_verse_finals_initialize_the_start(
        qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    assert controller.navigation.startFollow() is True
    controller.asr._handle_raw(_raw(FINAL, "John chapter three", sequence=1,
                                   segment=1))
    assert controller.presentation.reference == "John 3:1"
    controller.asr._handle_raw(_raw(FINAL, "verse sixteen", sequence=2,
                                   segment=2))
    assert controller.presentation.reference == "John 3:16"
    assert controller.navigation.followManualOverride is False


def test_asr_split_chapter_and_range_finals_initialize_the_range(
        qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    assert controller.navigation.startFollow() is True
    controller.asr._handle_raw(_raw(FINAL, "Romans chapter eight", sequence=1,
                                   segment=1))
    assert controller.presentation.reference == "Romans 8:1"
    controller.asr._handle_raw(_raw(FINAL, "twenty eight and twenty nine",
                                   sequence=2, segment=2))
    assert controller.presentation.reference == "Romans 8:28"
    assert controller.navigation.followRange == "28-29"


def test_invalid_range_is_rejected_without_moving_the_display(
        qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    assert controller.navigation.startFollow() is True
    assert _follow(controller, "We are reading Genesis chapter 20.",
                   utterance="chapter") is True
    assert _follow(controller, _verse("Genesis", 20, 3), utterance="v3",
                   sequence=2) is True
    before = controller.presentation.reference
    assert _follow(controller, "Genesis chapter 20 verses 7 to 3.",
                   utterance="bad-order", sequence=3) is False
    assert _follow(controller, "Genesis chapter 20 verses 3 to 99.",
                   utterance="bad-end", sequence=4) is False
    assert controller.presentation.reference == before
    assert controller.navigation.followRange == ""


def test_unannounced_passage_is_reacquired_after_sustained_local_miss(
        qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    assert controller.navigation.startFollow() is True
    assert _follow(controller, "We are reading Genesis chapter 20.",
                   utterance="chapter") is True
    # Three genuine local misses establish that the active chapter no longer
    # explains the speech.  Commentary before that point never triggers a
    # Bible-wide search.
    for sequence, text in enumerate((
        "The Lord is faithful to his promise and we can trust him.",
        "There are three lessons for us in this chapter.",
        "Let's discuss the meaning of this passage together.",
    ), start=2):
        _follow(controller, text, utterance=f"miss{sequence}",
                sequence=sequence)
    assert controller.presentation.reference == "Genesis 20:1"
    time.sleep(2.05)
    assert _follow(controller, _verse("Romans", 8, 28), utterance="romans",
                   sequence=8) is True
    assert controller.presentation.reference == "Romans 8:28"
    assert controller.navigation.followGeneration >= 2


def test_new_chapter_invalidates_the_old_alignment_scope(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    assert controller.navigation.startFollow() is True
    assert _follow(controller, "We are reading Genesis chapter 20.",
                   utterance="gen") is True
    generation = controller.navigation.followGeneration
    assert _follow(controller, "We are reading Romans chapter 8.",
                   utterance="rom", sequence=2) is True
    assert controller.presentation.reference == "Romans 8:1"
    assert controller.navigation.followGeneration > generation
    # An old in-flight result from Genesis cannot move the Roman cursor.
    assert _follow(controller, _verse("Genesis", 20, 4), utterance="old",
                   sequence=3) is False
    assert controller.presentation.reference == "Romans 8:1"
    assert _follow(controller, _verse("Romans", 8, 2), utterance="rom2",
                   sequence=4) is True
    assert controller.presentation.reference == "Romans 8:2"


def test_manual_selection_owns_the_display_until_explicit_resume(
        qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    assert controller.navigation.startFollow() is True
    assert _follow(controller, "We are reading Genesis chapter 20.",
                   utterance="chapter") is True
    assert _follow(controller, _verse("Genesis", 20, 3), utterance="v3",
                   sequence=2) is True
    row = controller.workspace.bibleRowForReference("Genesis 20:9")
    assert row
    assert controller.presentManualRow(row) is True
    assert controller.presentation.reference == "Genesis 20:9"
    assert controller.navigation.followManualOverride is True
    assert controller.navigation.followState == "paused"
    # Follow cannot reclaim the display while the manual override is active.
    assert _follow(controller, _verse("Genesis", 20, 10), utterance="ignored",
                   sequence=3) is False
    assert controller.presentation.reference == "Genesis 20:9"
    assert controller.navigation.resumeFollow() is True
    assert controller.navigation.followManualOverride is False
    assert _follow(controller, _verse("Genesis", 20, 10), utterance="v10",
                   sequence=4) is True
    assert controller.presentation.reference == "Genesis 20:10"


def test_manual_selection_of_another_chapter_resumes_from_that_selection(
        qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    assert controller.navigation.startFollow() is True
    assert _follow(controller, "We are reading Genesis chapter 20.",
                   utterance="chapter") is True
    row = controller.workspace.bibleRowForReference("John 3:16")
    assert controller.presentManualRow(row) is True
    assert controller.navigation.followState == "paused"
    assert controller.navigation.followManualOverride is True
    assert controller.navigation.resumeFollow() is True
    assert controller.presentation.reference == "John 3:16"
    assert controller.navigation._chapter_follow.session is not None
    assert controller.navigation._chapter_follow.session.chapter == 3
    assert _follow(controller, _verse("John", 3, 17), utterance="john17",
                   sequence=1) is True
    assert controller.presentation.reference == "John 3:17"


def test_explicit_voice_reference_initializes_follow_without_bypassing_it(
        qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    assert controller.navigation.startFollow() is True
    command = parse_navigation("Open Genesis 20")
    assert command is not None
    assert controller._on_navigation_command(command.as_dict()) is True
    assert controller.presentation.reference == "Genesis 20:1"
    assert controller.navigation.followGeneration == 1
    assert controller.navigation.followDetail


def test_automatic_retrieval_does_not_compete_with_a_chapter_session(
        qapp, data_dir: Path, monkeypatch) -> None:
    controller = _controller(data_dir)
    assert controller.navigation.startFollow() is True
    assert _follow(controller, "We are reading Genesis chapter 20.",
                   utterance="chapter") is True
    row = {
        "id": "auto-genesis", "kind": "retrieval", "autoEligible": True,
        "reference": "Romans 8:28", "text": "And we know that all things",
        "translation": "KJV", "requestId": 9,
    }
    monkeypatch.setattr(controller.workspace, "rowById", lambda _row_id: row)
    monkeypatch.setattr(controller.workspace, "canPresentAutomatically", lambda _row: True)
    monkeypatch.setattr(controller.workspace, "recordRow", lambda _row: None)
    controller.ui.setDisplayMode("auto")
    assert controller.presentAutomatic(row) is False
    assert controller.presentation.reference == "Genesis 20:1"


def test_explicit_voice_navigation_executes_once_and_takes_ownership(
        qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    assert controller.navigation.startFollow() is True
    assert _follow(controller, "We are reading Genesis chapter 20.",
                   utterance="chapter") is True
    command = parse_navigation("Go to verse 12")
    assert command is not None
    assert controller._on_navigation_command(command.as_dict()) is True
    assert controller.presentation.reference == "Genesis 20:12"
    assert controller.navigation.followState == "paused"
    assert controller.navigation.followManualOverride is True


def test_translation_switch_preserves_the_canonical_follow_cursor(
        qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    assert controller.navigation.startFollow() is True
    assert _follow(controller, "We are reading Genesis chapter 20.",
                   utterance="chapter") is True
    assert _follow(controller, _verse("Genesis", 20, 3), utterance="v3",
                   sequence=2) is True
    before = controller.presentation.reference
    assert controller.setBibleTranslation("asv") is True
    assert controller.workspace.bibleTranslation == "ASV"
    assert controller.presentation.reference == before
    assert controller.navigation.followState == "active"
    assert _follow(controller, _verse("Genesis", 20, 4, "asv"),
                   utterance="asv4", sequence=3) is True
    assert controller.presentation.reference == "Genesis 20:4"
    assert controller.presentation.translation == "ASV"


@pytest.mark.parametrize("spoken", [
    "Genesis chapter 20 is important.",
    "We can learn three things from Genesis 20.",
    "The third point is very important.",
    "Verse 7 teaches us something.",
    "There are seven things I want you to understand.",
    "Let's discuss the meaning of verse 3.",
])
def test_false_positive_declarations_do_not_start_a_session(
        qapp, data_dir: Path, spoken: str) -> None:
    controller = _controller(data_dir)
    assert controller.navigation.startFollow() is True
    assert _follow(controller, spoken, utterance="speech") is False
    assert controller.presentation.reference == ""
    assert controller.navigation.followGeneration == 0
    assert controller.navigation.followRange == ""


def test_yoruba_and_igbo_keep_the_canonical_cursor_and_display_text(
        qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    assert controller.navigation.startFollow() is True
    assert _follow(controller, "We are reading Genesis chapter 20.",
                   utterance="chapter") is True
    assert controller.setBibleTranslation("yoruba") is True
    assert controller.presentation.reference == "Genesis 20:1"
    assert controller.presentation.text == corpus("yoruba").verse("Genesis", 20, 1).text
    assert _follow(controller, corpus("yoruba").verse("Genesis", 20, 3).text,
                   utterance="yoruba3", sequence=2) is True
    assert controller.presentation.reference == "Genesis 20:3"
    assert controller.presentation.text == corpus("yoruba").verse("Genesis", 20, 3).text
    assert controller.setBibleTranslation("igbo") is True
    assert controller.presentation.reference == "Genesis 20:3"
    assert _follow(controller, corpus("igbo").verse("Genesis", 20, 4).text,
                   utterance="igbo4", sequence=3) is True
    assert controller.presentation.reference == "Genesis 20:4"
    assert controller.presentation.text == corpus("igbo").verse("Genesis", 20, 4).text


def test_qml_status_shows_range_and_completion(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    assert controller.navigation.startFollow() is True
    assert _follow(controller, "We are reading Genesis chapter 20, verses 3 to 7.",
                   utterance="range") is True
    view = QQuickView()
    view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    view.rootContext().setContextProperty("App", controller)
    view.rootContext().setContextProperty("Design", controller.design)
    view.setSource(QUrl.fromLocalFile(str(ROOT / "qml" / "Main.qml")))
    assert view.status() == QQuickView.Status.Ready, [e.toString() for e in view.errors()]
    view.resize(1440, 900)
    view.show()
    QTest.qWait(250)

    def find(item, name):
        if item is None:
            return None
        if item.objectName() == name:
            return item
        for child in item.childItems():
            found = find(child, name)
            if found is not None:
                return found
        return None

    status = find(view.contentItem(), "readingFollowStatus")
    assert status is not None
    assert "range 3-7" in status.property("text").casefold()
    _follow(controller, _verse("Genesis", 20, 7), utterance="v7", sequence=2)
    QTest.qWait(100)
    assert "range complete" in status.property("text").casefold()
    row = controller.workspace.bibleRowForReference("Genesis 20:9")
    assert controller.presentManualRow(row) is True
    QTest.qWait(100)
    assert "manual override" in status.property("text").casefold()
    view.close()


def test_chapter_initialization_and_alignment_are_measured(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    assert controller.navigation.startFollow() is True
    started = time.perf_counter()
    assert _follow(controller, "We are reading Genesis chapter 20.",
                   utterance="chapter") is True
    initialize_ms = (time.perf_counter() - started) * 1000
    # A twenty-verse chapter is a small in-memory model; this is a regression
    # guard, not a claim about every machine.
    assert initialize_ms < 750, initialize_ms
    samples = []
    for index in range(20):
        started = time.perf_counter()
        controller.navigation._chapter_follow.observe(
            _final(_verse("Genesis", 20, 4), utterance=f"m{index}",
                   sequence=index + 10))
        samples.append((time.perf_counter() - started) * 1000)
    samples.sort()
    assert samples[len(samples) // 2] < 100, samples[len(samples) // 2]
