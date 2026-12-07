"""A reference split across two sentences (2026-12-06 sermon replay).

The recogniser ended sentences in the middle of a reference:

    "in Genesis twenty eight thirteen to fifteen and thirty one" | "verse three"
    "twenty eight" | "verse thirteen"   (said while Hebrews 13:8 was on screen)

"verse three" alone navigated inside the chapter on screen, so Genesis 28:3
and Hebrews 13:13 went live. The chapter number at the end of the first
sentence now finishes with the verse of the next one; when that chapter is not
in the book on screen, nothing moves.
"""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from vsl.application.app import AppController
from vsl.retrieval.reference_list import dangling_chapter

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("spoken,expected", [
    ("in Genesis twenty eight thirteen to fifteen and thirty one", (31, "Genesis")),
    ("twenty eight", (28, "")),
    ("and twenty eight", (28, "")),
    ("in Genesis twenty eight", (28, "Genesis")),
    ("first Corinthians chapter thirteen", (13, "1 Corinthians")),
])
def test_a_sentence_that_ends_on_a_chapter(spoken, expected):
    assert dangling_chapter(spoken) == expected


@pytest.mark.parametrize("spoken", [
    "we have seven loaves",           # a number in ordinary talk
    "that was in nineteen ninety",
    "John 3:16",                      # complete references end on a verse
    "Genesis twenty eight verse thirteen",
    "Hebrews thirteen eight",
    "verse thirteen",
    "Genesis 50 and 51",              # Genesis has 50 chapters
    "one one nine",                   # loose digits are not one number
])
def test_other_sentences_leave_nothing_waiting(spoken):
    assert dangling_chapter(spoken) is None


def _final(text: str, segment: int) -> dict:
    return {"type": "final", "text": text, "session_id": "session-split",
            "segment_id": segment, "sequence": segment, "language": "en-US",
            "origin": "live", "timestamp": time.monotonic()}


def _controller(data_dir: Path, reference: str) -> AppController:
    controller = AppController(ROOT, data_dir, open_outputs=False)
    row = controller.workspace.bibleRowForReference(reference)
    assert controller.presentManualRow(row) is True
    assert controller.presentation.reference == reference
    return controller


def test_a_chapter_left_at_the_end_is_finished_by_the_next_verse(qapp, data_dir: Path):
    controller = _controller(data_dir, "Genesis 28:13")
    controller.asr._handle_raw(_final(
        "in Genesis twenty eight thirteen to fifteen and thirty one", 1))
    controller.asr._handle_raw(_final("verse three", 2))
    assert controller.presentation.reference == "Genesis 31:3"


def test_a_chapter_the_book_on_screen_lacks_moves_nothing(qapp, data_dir: Path):
    # The replay, in order: Hebrews has 13 chapters, so "twenty eight" was
    # not about Hebrews; "verse thirteen" must not become Hebrews 13:13.
    controller = _controller(data_dir, "Hebrews 13:8")
    controller.asr._handle_raw(_final("twenty eight", 1))
    controller.asr._handle_raw(_final("verse thirteen", 2))
    assert controller.presentation.reference == "Hebrews 13:8"
    # Then the preacher named the book; the existing context finishes it.
    controller.asr._handle_raw(_final("Genesis", 3))
    controller.asr._handle_raw(_final("twenty eight verse thirteen", 4))
    assert controller.presentation.reference == "Genesis 28:13"


def test_a_number_that_was_a_verse_here_keeps_its_meaning(qapp, data_dir: Path):
    # Reading Romans 8: "twenty eight" is verse 28 of the chapter on screen,
    # so the next "verse twenty nine" is verse 29 of that chapter.
    controller = _controller(data_dir, "Romans 8:1")
    controller.asr._handle_raw(_final("twenty eight", 1))
    assert controller.presentation.reference == "Romans 8:28"
    controller.asr._handle_raw(_final("verse twenty nine", 2))
    assert controller.presentation.reference == "Romans 8:29"


def test_a_plain_verse_still_uses_the_chapter_on_screen(qapp, data_dir: Path):
    controller = _controller(data_dir, "John 3:1")
    controller.asr._handle_raw(_final("verse sixteen", 1))
    assert controller.presentation.reference == "John 3:16"


def test_a_named_chapter_beats_the_chapter_on_screen(qapp, data_dir: Path):
    # Found while fixing splits: with Romans 8:28 on screen, "John chapter
    # three" | "verse sixteen" showed Romans 8:16.
    controller = _controller(data_dir, "Romans 8:28")
    controller.asr._handle_raw(_final("John chapter three", 1))
    controller.asr._handle_raw(_final("verse sixteen", 2))
    assert controller.presentation.reference == "John 3:16"


def test_the_chapter_waits_only_briefly(qapp, data_dir: Path):
    controller = _controller(data_dir, "Genesis 28:13")
    controller.asr._handle_raw(_final(
        "in Genesis twenty eight thirteen to fifteen and thirty one", 1))
    controller.asr._split_chapter["at"] -= 60.0
    controller.asr._handle_raw(_final("verse three", 2))
    assert controller.presentation.reference == "Genesis 28:3"


def test_only_the_very_next_sentence_can_finish_it(qapp, data_dir: Path):
    controller = _controller(data_dir, "Genesis 28:13")
    controller.asr._handle_raw(_final(
        "in Genesis twenty eight thirteen to fifteen and thirty one", 1))
    controller.asr._handle_raw(_final("God was faithful to Jacob", 2))
    controller.asr._handle_raw(_final("verse three", 3))
    assert controller.presentation.reference != "Genesis 31:3"
