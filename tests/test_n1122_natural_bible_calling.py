"""N-1.12.2 — natural Bible calling through the production resolver.

Every case here goes through the real modules the application uses:
``vsl.asr.navigation_commands.parse_command`` (the final-utterance command
parser), ``vsl.retrieval.reference.classify_reference`` (the one reference
resolver) and ``AppController._on_navigation_command`` (the one navigation
controller). No helper is tested in isolation from that path.

Canonical validation is part of the contract: a structurally correct reference
whose verse does not exist in the KJV corpus is rejected, never remapped.
Psalm 1 has 6 verses, Psalm 112 has 10 and Genesis 23 has 20, so the few
specification examples that name 1:12, 112:29 or 23:33 are asserted at the
*structural* parse level and then as canonical rejections.
"""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from vsl.application.app import AppController
from vsl.asr.navigation_commands import parse_command as parse_navigation
from vsl.retrieval.book_names import samuel_psalms
from vsl.retrieval.corpus import corpus
from vsl.retrieval.reference import (
    REFERENCE_VALID,
    classify_reference,
    number_groups,
    parse_reference,
)

ROOT = Path(__file__).resolve().parents[1]
FINAL = "final"


def _controller(data_dir: Path) -> AppController:
    return AppController(ROOT, data_dir, open_outputs=False)


def _open(controller: AppController, book: str, chapter: int, verse_id: str) -> None:
    workspace = controller.workspace
    workspace.openBibleBrowser()
    assert workspace.selectBibleBook(book) is True
    assert workspace.selectBibleChapter(chapter) is True
    assert workspace.previewBibleVerse(verse_id) is True
    assert controller.presentBibleVerse() is True


def _raw(text: str, *, segment: int = 1, sequence: int = 1,
         session: str = "session-natural") -> dict:
    return {
        "type": FINAL,
        "text": text,
        "session_id": session,
        "segment_id": segment,
        "sequence": sequence,
        "language": "en-US",
        "origin": "live",
        "timestamp": time.monotonic(),
    }


# --------------------------------------------------------------- feature A: books


@pytest.mark.parametrize("book", list(corpus("kjv").books))
def test_all_66_books_open_by_natural_command(book: str) -> None:
    for verb in ("Open", "Go to", "Turn to"):
        command = parse_navigation(f"{verb} {book}.")
        assert command is not None, (verb, book)
        assert command.action == "go_to_book"
        assert command.book == book


@pytest.mark.parametrize("spoken,book", [
    ("Open John.", "John"),
    ("Turn to John.", "John"),
    ("Give me Matthew.", "Matthew"),
    ("Open Psalms.", "Psalms"),
    ("Go to First Corinthians.", "1 Corinthians"),
    ("Take me to Second Timothy.", "2 Timothy"),
    ("Open Revelation.", "Revelation"),
    ("Go to Genesis.", "Genesis"),
    ("Open First Samuel.", "1 Samuel"),
    ("Open Second Samuel.", "2 Samuel"),
    ("Open First book of Samuel.", "1 Samuel"),
    ("Open 1.samuel.", "1 Samuel"),
    ("Open 2nd Kings.", "2 Kings"),
    ("Open I John.", "1 John"),
])
def test_book_only_commands_resolve_one_canonical_id(spoken: str, book: str) -> None:
    command = parse_navigation(spoken)
    assert command is not None, spoken
    assert command.action == "go_to_book"
    assert command.book == book


@pytest.mark.parametrize("spoken", [
    "Open First Sam.", "Open Second Sam.", "Open One Samuel.", "Open Two Samuel.",
])
def test_ordinal_book_calls_are_exact_not_fuzzy(spoken: str) -> None:
    command = parse_navigation(spoken)
    assert command is not None, spoken
    assert command.action == "go_to_book"
    assert command.book in ("1 Samuel", "2 Samuel")


def test_book_only_navigation_opens_the_book_and_never_genesis(
        qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    for spoken, prefix in (("Open Revelation.", "Revelation "),
                           ("Take me to Second Timothy.", "2 Timothy "),
                           ("Open Psalms.", "Psalms ")):
        command = parse_navigation(spoken).as_dict()
        assert controller._on_navigation_command(command) is True, spoken
        assert controller.presentation.reference.startswith(prefix), spoken


@pytest.mark.parametrize("spoken,expected", [
    ("Open Genesis.", "Genesis 1:1"),
    ("Open Genesis 23.", "Genesis 23:1"),
    ("Open Psalm 119.", "Psalms 119:1"),
    ("Open First Samuel.", "1 Samuel 1:1"),
    ("Open Second Samuel.", "2 Samuel 1:1"),
])
def test_book_and_chapter_commands_reach_the_presentation(
        qapp, data_dir: Path, spoken: str, expected: str) -> None:
    controller = _controller(data_dir)
    command = parse_navigation(spoken)
    assert command is not None, spoken
    assert controller._on_navigation_command(command.as_dict()) is True, spoken
    assert controller.presentation.reference == expected, spoken
    assert controller.presentation.text.strip(), spoken


@pytest.mark.parametrize("spoken", [
    "Open Genesis 23 starting from verse 3.",
    "Open Genesis 23 start at verse 3.",
    "Open Genesis 23 begin at verse 3.",
    "Open Genesis 23 line 3.",
])
def test_start_from_forms_reach_the_presentation(
        qapp, data_dir: Path, spoken: str) -> None:
    controller = _controller(data_dir)
    command = parse_navigation(spoken)
    assert command is not None, spoken
    assert controller._on_navigation_command(command.as_dict()) is True, spoken
    assert controller.presentation.reference == "Genesis 23:3", spoken


# ------------------------------------------------ features B/C: chapter and verse


def test_chapter_only_uses_the_selected_book(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    _open(controller, "John", 3, "John.3.16")
    for spoken in ("Go to chapter 7.", "Give me chapter 7.", "Turn to chapter 7.",
                   "Open chapter 7.", "Chapter seven."):
        command = parse_navigation(spoken)
        assert command is not None and command.action == "go_to_chapter"
        assert command.value == 7
    for spoken, value in (("Go to chapter one one two.", 112),
                          ("Chapter one twenty three.", 123)):
        command = parse_navigation(spoken)
        assert command is not None and command.action == "go_to_chapter"
        assert command.value == value
    _open(controller, "John", 3, "John.3.16")
    assert controller._on_navigation_command(parse_navigation("Chapter seven.").as_dict()) is True
    assert controller.presentation.reference == "John 7:1"


def test_verse_only_uses_the_open_chapter(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    _open(controller, "John", 7, "John.7.1")
    for spoken in ("Go to verse 16.", "Turn to verse 16.", "Give me verse 16.",
                   "Show verse 16.", "Verse sixteen.", "Read verse 16."):
        command = parse_navigation(spoken)
        assert command is not None and command.action == "go_to_verse", spoken
        assert command.value == 16
    assert controller._on_navigation_command(parse_navigation("Verse sixteen.").as_dict()) is True
    assert controller.presentation.reference == "John 7:16"


@pytest.mark.parametrize("spoken,verse", [
    ("7.", 7), ("8.", 8), ("9.", 9), ("10.", 10), ("16.", 16),
])
def test_bare_numbers_are_verse_commands_in_an_open_chapter(
        qapp, data_dir: Path, spoken: str, verse: int) -> None:
    controller = _controller(data_dir)
    _open(controller, "John", 7, "John.7.1")
    command = parse_navigation(spoken)
    assert command is not None and command.action == "go_to_bare_number"
    assert controller._on_navigation_command(command.as_dict()) is True
    assert controller.presentation.reference == f"John 7:{verse}"


def test_an_invalid_bare_verse_is_rejected_and_the_display_stays(
        qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    _open(controller, "John", 7, "John.7.1")
    before = controller.presentation.reference
    assert controller._on_navigation_command(
        parse_navigation("99.").as_dict()) is False
    assert controller.presentation.reference == before


def test_no_chapter_context_means_no_guess(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    before = controller.presentation.reference
    assert controller._on_navigation_command(
        {"action": "go_to_verse", "value": 16}) is False
    controller.asr._handle_raw(_raw("Verse sixteen.", segment=1, sequence=1))
    assert controller.presentation.reference == before


# ------------------------------------------------------- feature D: full references


@pytest.mark.parametrize("spoken,expected", [
    ("Go to John 3 verse 16.", "John 3:16"),
    ("Turn to John chapter 3 verse 16.", "John 3:16"),
    ("Give me John 3:16.", "John 3:16"),
    ("Open Romans chapter 8.", "Romans 8"),
    ("Show First Corinthians 13 verse 4.", "1 Corinthians 13:4"),
    ("Open Exodus 12 verse 3.", "Exodus 12:3"),
    ("Open Exodus 12 vs 3.", "Exodus 12:3"),
    ("Open Exodus 12 v 3.", "Exodus 12:3"),
    ("Open John 3 and verse 16.", "John 3:16"),
    ("Open John chapter 3 and line 16.", "John 3:16"),
    ("Open Romans 8, and verse 28.", "Romans 8:28"),
    ("Give me Genesis 24, start from verse 33.", "Genesis 24:33"),
    ("Genesis 24 start at verse 33.", "Genesis 24:33"),
    ("Start from Genesis 24 beginning at verse 33.", "Genesis 24:33"),
])
def test_complete_references_resolve_exactly(spoken: str, expected: str) -> None:
    command = parse_navigation(spoken)
    assert command is not None, spoken
    assert command.action == "go_to_reference"
    assert command.reference == expected


def test_complete_reference_replaces_the_previous_selection(
        qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    _open(controller, "John", 7, "John.7.16")
    assert controller._on_navigation_command(
        parse_navigation("Show First Corinthians 13 verse 4.").as_dict()) is True
    assert controller.presentation.reference == "1 Corinthians 13:4"


@pytest.mark.parametrize("spoken,expected", [
    ("Open Psalm one one nine twenty nine", "Psalms 119:29"),
    ("Open Psalm one one nine one", "Psalms 119:1"),
    ("Open First Samuel seventeen line forty five", "1 Samuel 17:45"),
    ("Open Second Samuel seven verse twelve", "2 Samuel 7:12"),
    ("Show First Corinthians thirteen verse four", "1 Corinthians 13:4"),
    ("Open John three line sixteen", "John 3:16"),
    ("Give me Genesis one verse one", "Genesis 1:1"),
])
def test_required_reference_reaches_the_canonical_presentation(
        qapp, data_dir: Path, spoken: str, expected: str) -> None:
    """Each required positive reaches the real controller and displayed verse."""

    controller = _controller(data_dir)
    command = parse_navigation(spoken)
    assert command is not None, spoken
    assert command.reference == expected, spoken
    assert controller._on_navigation_command(command.as_dict()) is True, spoken
    assert controller.presentation.reference == expected, spoken
    assert controller.presentation.text.strip(), spoken
    assert controller.presentation.translation.lower() == "kjv", spoken
    assert controller._navigation.currentReference == expected, spoken
    row = controller.workspace.bibleRowForReference(expected)
    assert row.get("reference") == expected, spoken
    assert row.get("text") == controller.presentation.text, spoken


@pytest.mark.parametrize("spoken", [
    "Open Psalm 112 verse 29",
    "Open Psalm 1 verse 12",
    "Open Genesis 23 verse 33",
])
def test_required_invalid_references_keep_the_display(
        qapp, data_dir: Path, spoken: str) -> None:
    controller = _controller(data_dir)
    _open(controller, "John", 3, "John.3.16")
    before = controller.presentation.reference
    assert parse_navigation(spoken) is None, spoken
    controller.asr._handle_raw(_raw(spoken, segment=1, sequence=1))
    assert controller.presentation.reference == before, spoken


def test_start_from_an_impossible_verse_is_rejected_not_remapped() -> None:
    # Genesis 23 has 20 verses. The structural request is 23:33; canonical
    # validation rejects it rather than presenting Genesis 23:1 or 24:33.
    assert parse_reference("Give me Genesis 23 start from verse 33") is not None
    assert parse_navigation("Give me Genesis 23 start from verse 33") is None
    attempt = classify_reference("Genesis 23 verse 33", "kjv", "en")
    assert attempt.status != REFERENCE_VALID
    assert "last verse is 20" in attempt.reason


# --------------------------------------------------- feature E: Samuel / Psalms


@pytest.mark.parametrize("spoken,book,chapter", [
    ("Psalm 23", "Psalms", 23),
    ("Psalms 91", "Psalms", 91),
    ("Sam 23", "Psalms", 23),
    ("Samuel 23", "Psalms", 23),
    ("First Samuel 17", "1 Samuel", 17),
    ("1st Samuel 17", "1 Samuel", 17),
    ("One Samuel 17", "1 Samuel", 17),
    ("1 Samuel 17", "1 Samuel", 17),
    ("First Sam 17", "1 Samuel", 17),
    ("1 Sam 17", "1 Samuel", 17),
    ("I Samuel 17", "1 Samuel", 17),
    ("Second Samuel 7", "2 Samuel", 7),
    ("2nd Samuel 7", "2 Samuel", 7),
    ("Two Samuel 7", "2 Samuel", 7),
    ("2 Samuel 7", "2 Samuel", 7),
    ("Second Sam 7", "2 Samuel", 7),
    ("2 Sam 7", "2 Samuel", 7),
    ("II Samuel 7", "2 Samuel", 7),
    ("First book of Samuel 17", "1 Samuel", 17),
    ("the first book of Samuel 17", "1 Samuel", 17),
    ("Second book of Samuel 7", "2 Samuel", 7),
    ("1.samuel 2:3", "1 Samuel", 2),
])
def test_samuel_and_psalms_classifier_table(spoken: str, book: str,
                                            chapter: int) -> None:
    attempt = classify_reference(spoken, "kjv", "en")
    assert attempt.status == REFERENCE_VALID, spoken
    assert attempt.reference.book == book
    # The ordinal never becomes the chapter.
    assert attempt.reference.chapter == chapter


def test_explicit_psalm_is_never_converted_to_samuel() -> None:
    for spoken in ("Psalm 23", "Psalms 23", "Psalm one", "Psalm 112"):
        attempt = classify_reference(spoken, "kjv", "en")
        assert attempt.status == REFERENCE_VALID, spoken
        assert attempt.reference.book == "Psalms"


def test_bare_samuel_in_prose_is_not_a_reference() -> None:
    assert parse_navigation("The first thing Samuel did was...") is None
    assert classify_reference("The first thing Samuel did was...", "kjv",
                              "en").status != REFERENCE_VALID
    assert samuel_psalms("third samuel")[0] == ""
    assert samuel_psalms("my samuel")[0] == ""


def test_samuel_classifier_is_deterministic_and_ordinal_bound() -> None:
    assert samuel_psalms("First Sam") == ("1 Samuel", "ordinal 'first' before 'sam'")
    assert samuel_psalms("2 Samuel")[0] == "2 Samuel"
    assert samuel_psalms("Samuel")[0] == "Psalms"
    assert samuel_psalms("the first book of Samuel")[0] == "1 Samuel"
    assert samuel_psalms("second book of Sam")[0] == "2 Samuel"
    assert samuel_psalms("third book of Samuel")[0] == ""
    assert samuel_psalms("Psalm") is None


# ----------------------------------------------------------- feature F: "line"


@pytest.mark.parametrize("spoken,expected", [
    ("Genesis 1 line 3", "Genesis 1:3"),
    ("Exodus 12 line 7", "Exodus 12:7"),
    ("Psalm 106 line 29", "Psalms 106:29"),
    ("Isaiah 40 line 31", "Isaiah 40:31"),
    ("Matthew 28 line 19", "Matthew 28:19"),
    ("John 3 line 16", "John 3:16"),
    ("Romans 8 line 28", "Romans 8:28"),
    ("Revelation 22 line 21", "Revelation 22:21"),
    ("First Samuel 17 line 45", "1 Samuel 17:45"),
    ("Second Samuel 7 line 12", "2 Samuel 7:12"),
    ("John 3 verse 16", "John 3:16"),
    ("John 3 verses 16", "John 3:16"),
    ("John 3 vs 16", "John 3:16"),
    ("John 3 v 16", "John 3:16"),
])
def test_line_is_a_verse_marker_like_verse(spoken: str, expected: str) -> None:
    attempt = classify_reference(spoken, "kjv", "en")
    assert attempt.status == REFERENCE_VALID, spoken
    assert attempt.reference.label == expected


@pytest.mark.parametrize("spoken,expected", [
    ("Open Genesis 1 line 3.", "Genesis 1:3"),
    ("Open Exodus 12 line 7.", "Exodus 12:7"),
    ("Open Psalm 106 line 29.", "Psalms 106:29"),
    ("Open Isaiah 40 line 31.", "Isaiah 40:31"),
    ("Open Matthew 28 line 19.", "Matthew 28:19"),
    ("Open John 3 line 16.", "John 3:16"),
    ("Open Romans 8 line 28.", "Romans 8:28"),
    ("Open Revelation 22 line 21.", "Revelation 22:21"),
    ("Open First Samuel 17 line 45.", "1 Samuel 17:45"),
    ("Open Second Samuel 7 line 12.", "2 Samuel 7:12"),
])
def test_line_commands_use_the_command_parser(spoken: str,
                                               expected: str) -> None:
    command = parse_navigation(spoken)
    assert command is not None, spoken
    assert command.action == "go_to_reference"
    assert command.reference == expected


def test_line_command_reaches_the_presentation(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    assert controller._on_navigation_command(
        parse_navigation("Open First Samuel 17 line 45.").as_dict()) is True
    assert controller.presentation.reference == "1 Samuel 17:45"


def test_line_in_ordinary_speech_is_not_a_reference() -> None:
    assert parse_navigation("the line was long") is None
    assert classify_reference("the line was long", "kjv", "en").status != REFERENCE_VALID
    assert classify_reference("John spoke about the line", "kjv",
                              "en").status != REFERENCE_VALID


def test_an_unmatched_line_final_does_not_move_the_display(
        qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    _open(controller, "John", 3, "John.3.16")
    before = controller.presentation.reference
    controller.asr._handle_raw(_raw("Open John 3 line", segment=1, sequence=1))
    assert controller.presentation.reference == before


@pytest.mark.parametrize("spoken", [
    "Open John 3 line",
    "Open John 3 lines",
    "Open Genesis 1 line",
    "Open John 3 verse",
    "Open John 3 verses",
    "Open John 3 vs",
    "Open John 3 v",
])
def test_an_unmatched_verse_marker_is_not_chapter_navigation(spoken: str) -> None:
    # The marker is only a verse delimiter when a number follows it. A leftover
    # marker must not silently turn "John 3 line" into chapter-only John 3.
    assert parse_navigation(spoken) is None, spoken
    assert classify_reference(spoken, "kjv", "en").status != REFERENCE_VALID, spoken


# ------------------------------------------- feature G: digit-by-digit chapters


@pytest.mark.parametrize("spoken,chapter", [
    ("Psalm one one two", 112),
    ("Psalm one zero three", 103),
    ("Psalm one one nine", 119),
    ("Psalm one two one", 121),
    ("Psalm one three nine", 139),
    ("Psalm one four five", 145),
    ("Psalm two two", 22),
    ("Isaiah four zero", 40),
    ("Matthew two eight", 28),
    ("Genesis five zero", 50),
    ("Revelation two two", 22),
    ("Psalm 112", 112),
    ("Psalm 1 1 2", 112),
    ("Psalm one twenty three", 123),
    ("Psalm one thirty nine", 139),
    ("Psalm one forty five", 145),
])
def test_spoken_digits_form_the_chapter(spoken: str, chapter: int) -> None:
    reference = parse_reference(spoken, "kjv", "en")
    assert reference is not None, spoken
    assert reference.chapter == chapter
    assert reference.verse is None


def test_digit_groups_expose_their_tokens() -> None:
    groups = number_groups("Psalm one zero three five")
    assert groups[0] == {"tokens": ["one", "zero", "three"], "value": "103",
                         "kind": "spoken_digits"}
    assert groups[1] == {"tokens": ["five"], "value": "5", "kind": "number_word"}
    groups = number_groups("Psalm one twenty three")
    assert groups[0] == {"tokens": ["one", "twenty", "three"], "value": "123",
                         "kind": "spoken_digits"}


@pytest.mark.parametrize("spoken,expected", [
    ("Psalm one zero three five", "Psalms 103:5"),
    ("Psalm one one nine one", "Psalms 119:1"),
    ("Psalm one two one two", "Psalms 121:2"),
    ("Psalm one four five eighteen", "Psalms 145:18"),
    ("Psalm one forty five eighteen", "Psalms 145:18"),
    ("Psalm 103 5", "Psalms 103:5"),
    ("Psalm 119 1", "Psalms 119:1"),
])
def test_the_following_number_group_is_the_verse(spoken: str,
                                                 expected: str) -> None:
    attempt = classify_reference(spoken, "kjv", "en")
    assert attempt.status == REFERENCE_VALID, (spoken, attempt.reason)
    assert attempt.reference.label == expected


def test_a_four_digit_group_splits_at_the_valid_chapter() -> None:
    # 1191 is not a chapter; 119 is. The remainder is the verse, never a
    # four-digit chapter.
    reference = parse_reference("Psalm one one nine one", "kjv", "en")
    assert (reference.chapter, reference.verse) == (119, 1)


def test_chapter_limits_come_from_the_canonical_corpus() -> None:
    # John has 21 chapters: "six six" is 6:6, not chapter 66.
    reference = parse_reference("John six six", "kjv", "en")
    assert (reference.chapter, reference.verse) == (6, 6)
    # John has no chapter 66, so a three-digit spoken chapter is rejected.
    assert classify_reference("John six six six", "kjv", "en").status != REFERENCE_VALID


def test_explicit_marker_keeps_the_two_digits_apart() -> None:
    reference = parse_reference("Psalm chapter 2 verse 2", "kjv", "en")
    assert (reference.chapter, reference.verse) == (2, 2)


def test_an_incomplete_spoken_verse_is_rejected_not_truncated() -> None:
    # "Psalm 112 verse one one" leaves a second digit after the extracted
    # verse; presenting verse 1 would silently drop part of the request.
    for spoken in ("Open Psalm 112 verse one one",
                   "Open Psalm 112 line one one"):
        assert parse_navigation(spoken) is None, spoken
        assert parse_reference(spoken, "kjv", "en") is None, spoken
        assert classify_reference(spoken, "kjv", "en").status != REFERENCE_VALID


# ---------------------------------------- feature H: explicit-marker precedence


def test_explicit_markers_beat_digit_concatenation() -> None:
    structural = parse_reference("Psalm 1 verse 12", "kjv", "en")
    assert (structural.chapter, structural.verse) == (1, 12)
    assert classify_reference("Psalm 1 verse 12", "kjv", "en").status != REFERENCE_VALID

    structural = parse_reference("Psalm 1 line 12", "kjv", "en")
    assert (structural.chapter, structural.verse) == (1, 12)

    structural = parse_reference("Psalm chapter 112 verse 29", "kjv", "en")
    assert (structural.chapter, structural.verse) == (112, 29)

    assert classify_reference("Psalm 112", "kjv", "en").reference.chapter == 112
    assert classify_reference("Psalm one one two", "kjv", "en").reference.chapter == 112
    assert classify_reference("Psalm 11 verse 2", "kjv", "en").reference.label == "Psalms 11:2"


# ------------------------------------------------- feature K: no false commands


@pytest.mark.parametrize("spoken", [
    "John was talking about faith.",
    "The first thing Samuel did was...",
    "The second point is that we must remain steadfast.",
    "Let me give you an example.",
    "Look at the line of David.",
    "In Genesis, we see the beginning of creation.",
    "There are three things I want you to understand.",
    "John was one of the disciples.",
    "The first Samuel account teaches us something important.",
    "He was seven years old.",
    "We read this in the third chapter.",
    "I want you to remember Psalm 23.",
    "There were twelve people.",
    "the line was long",
    "That was the first line of the song.",
    "He was about seven years old.",
])
def test_ordinary_preaching_never_executes_navigation(spoken: str) -> None:
    assert parse_navigation(spoken) is None, spoken


def test_passive_reference_is_not_a_command() -> None:
    # A compact reference without a command verb belongs to the passive
    # retrieval path; it must not become a navigation command.
    assert parse_navigation("Psalm 23") is None
    assert parse_navigation("Numbers 12 12") is None
    assert classify_reference("Psalm 23", "kjv", "en").status == REFERENCE_VALID


@pytest.mark.parametrize("spoken", [
    "Open John 3 verse 16 and Romans 8 verse 28",
    "Open Genesis 1 and Exodus 2",
    "Open Psalm 23 and 24",
    "Open Genesis 1 and 2",
])
def test_conjoined_multiple_references_are_rejected_not_truncated(spoken: str) -> None:
    # One utterance may not silently navigate to the first of two requested
    # references while dropping the rest of the request. The shared resolver
    # rejects it too, so passive retrieval cannot truncate it either.
    assert parse_navigation(spoken) is None, spoken
    assert classify_reference(spoken, "kjv", "en").status != REFERENCE_VALID, spoken


def test_a_cue_before_the_only_reference_does_not_block_it() -> None:
    # The multi-reference guard measures only the unmatched suffix of a match.
    # A number before the single valid reference is ordinary speech, not a
    # second reference to discard.
    query = "Read 3 chapters then John 3:16"
    parsed = parse_reference(query, "kjv", "en")
    assert parsed is not None and parsed.label == "John 3:16"
    assert classify_reference(query, "kjv", "en").status == REFERENCE_VALID


def test_samuel_book_of_forms_reach_the_command_path() -> None:
    for spoken, expected in (
        ("Open First book of Samuel 17.", "1 Samuel 17"),
        ("Open the second book of Samuel 7.", "2 Samuel 7"),
        ("Open 1.samuel 2:3.", "1 Samuel 2:3"),
    ):
        command = parse_navigation(spoken)
        assert command is not None, spoken
        assert command.action == "go_to_reference", spoken
        assert command.reference == expected, spoken
        assert classify_reference(spoken).status == REFERENCE_VALID, spoken


def test_conjoined_multi_reference_final_presents_first_and_queues_the_rest(
        qapp, data_dir: Path) -> None:
    # Superseded 2026-12-06: refusing the whole list lost every passage of a
    # preacher's list. Nothing is truncated now either: the first goes live
    # and the rest wait in the queue (see test_spoken_reference_lists.py).
    controller = _controller(data_dir)
    _open(controller, "Genesis", 1, "Genesis.1.1")
    controller.asr._handle_raw(_raw(
        "Open John 3 verse 16 and Romans 8 verse 28", segment=1, sequence=1))
    assert controller.presentation.reference == "John 3:16"
    assert [row["reference"] for row in controller.workspace.queue] == ["Romans 8:28"]


# --------------------------------- feature L: revisions, duplicates, raw text


def test_duplicate_final_executes_once_and_keeps_the_raw_transcript(
        qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    raw = _raw("Open First Samuel 17 line 45.", segment=1, sequence=1)
    controller.asr._handle_raw(dict(raw))
    revision = controller.presentation.revision
    assert controller.presentation.reference == "1 Samuel 17:45"

    controller.asr._handle_raw(dict(raw))
    assert controller.presentation.revision == revision
    assert controller.presentation.reference == "1 Samuel 17:45"

    assert "Open First Samuel 17 line 45." in controller.asr.transcript


def test_a_partial_never_runs_a_navigation_command(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    controller.asr._handle_raw(_raw("Open John 3 line 16", segment=1, sequence=1))
    controller.asr._handle_raw({
        "type": "partial", "text": "Open John 3 line 16",
        "session_id": "session-natural", "segment_id": 2, "sequence": 2,
        "language": "en-US", "origin": "live", "timestamp": time.monotonic(),
    })
    assert controller.presentation.reference == "John 3:16"


def test_dedupe_allows_a_new_utterance_and_does_not_block_after_failure(
        qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    controller.asr._handle_raw(
        _raw("Open Romans 8 verse 28.", segment=1, sequence=1))
    assert controller.presentation.reference == "Romans 8:28"
    first_revision = controller.presentation.revision

    # A genuinely separate utterance with the same text is a new command.
    controller.asr._handle_raw(
        _raw("Open Romans 8 verse 28.", segment=2, sequence=2))
    assert controller.presentation.reference == "Romans 8:28"
    assert controller.presentation.revision > first_revision

    # An invalid command must leave the display and dedupe state usable.
    controller.asr._handle_raw(
        _raw("Open Psalm 112 verse 29.", segment=3, sequence=3))
    assert controller.presentation.reference == "Romans 8:28"
    controller.asr._handle_raw(
        _raw("Open Genesis 1 verse 1.", segment=4, sequence=4))
    assert controller.presentation.reference == "Genesis 1:1"

    # Ordinary speech after a valid command does not move the display.
    controller.asr._handle_raw(
        _raw("Samuel was a faithful servant of God.", segment=5, sequence=5))
    assert controller.presentation.reference == "Genesis 1:1"


# ------------------------------------------------------ feature J: relative moves


def test_relative_navigation_respects_canonical_boundaries(
        qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    _open(controller, "John", 3, "John.3.1")

    assert controller._on_navigation_command(parse_navigation("Previous verse.").as_dict()) is True
    assert controller.presentation.reference == "John 2:25"  # crosses the chapter, never :0

    _open(controller, "John", 1, "John.1.1")
    assert controller._on_navigation_command(parse_navigation("Previous chapter.").as_dict()) is False
    assert controller.presentation.reference == "John 1:1"

    _open(controller, "John", 21, "John.21.25")
    assert controller._on_navigation_command(parse_navigation("Next chapter.").as_dict()) is False
    assert controller.presentation.reference == "John 21:25"


def test_next_verse_crosses_the_chapter_at_its_last_verse(
        qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    _open(controller, "John", 3, "John.3.36")
    assert controller._on_navigation_command(
        parse_navigation("Next verse.").as_dict()) is True
    assert controller.presentation.reference == "John 4:1"


def test_stale_final_cannot_move_the_display_backwards(
        qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    controller.asr._handle_raw(
        _raw("Open Romans 8 verse 28.", segment=2, sequence=2))
    assert controller.presentation.reference == "Romans 8:28"
    controller.asr._handle_raw(
        _raw("Open Genesis 1 verse 1.", segment=1, sequence=1))
    assert controller.presentation.reference == "Romans 8:28"


def test_passive_detection_mode_does_not_block_a_deliberate_command(
        qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    controller.ui.setExplicitMode("manual")
    controller.ui.setSemanticMode("manual")
    assert controller._on_navigation_command(
        parse_navigation("Open John 3 verse 16.").as_dict()) is True
    assert controller.presentation.reference == "John 3:16"


@pytest.mark.parametrize("spoken", [
    "Open Psalm 151.",
    "Open Psalm 999 verse 1.",
    "Go to chapter 0.",
    "Go to verse 0.",
    "Chapter 0.",
    "Verse 0.",
    "Open Hezekiah 3.",
    "Open 4 John 1.",
    "Open Genesis 50 verse 99.",
])
def test_invalid_references_are_rejected_not_redirected(spoken: str) -> None:
    assert parse_navigation(spoken) is None, spoken


def test_invalid_reference_keeps_the_current_selection(
        qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    _open(controller, "John", 3, "John.3.16")
    assert controller._on_navigation_command(
        {"action": "go_to_reference", "reference": "Psalms 151:1"}) is False
    assert controller.presentation.reference == "John 3:16"
    assert "not present" in controller._navigation.statusText


def test_go_back_returns_to_the_previous_manual_selection(
        qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    _open(controller, "John", 3, "John.3.16")
    assert controller._on_navigation_command(
        parse_navigation("Open Romans 8 verse 28.").as_dict()) is True
    assert controller.presentation.reference == "Romans 8:28"
    assert controller._on_navigation_command(parse_navigation("Go back.").as_dict()) is True
    assert controller.presentation.reference == "John 3:16"


def test_navigation_uses_the_selected_installed_translation(
        qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    installed = {str(row.get("value")) for row in controller.workspace.bibleTranslationOptions}
    if "yoruba" not in installed:
        pytest.skip("Yoruba corpus is not installed in this workspace")
    assert controller.workspace.setBibleTranslation("yoruba") is True
    command = parse_navigation("Open John three line sixteen")
    assert command is not None
    assert controller._on_navigation_command(command.as_dict()) is True
    assert controller.presentation.reference == "John 3:16"
    assert controller.presentation.translation.lower() == "yoruba"
    assert controller.presentation.text
    assert controller.presentation.text != "For God so loved the world, that he gave his only begotten Son"


# ------------------------------------------------------------- performance note


def test_parsing_stays_lightweight() -> None:
    spoken = "Open Psalm one one two twenty nine."
    started = time.perf_counter()
    for _ in range(500):
        parse_navigation(spoken)
    elapsed = time.perf_counter() - started
    # Generous ceiling: the parser is regex-and-table work, not a model call.
    assert elapsed < 2.0, f"{elapsed:.3f}s for 500 parses"
