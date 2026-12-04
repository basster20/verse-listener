"""N-1.12.4 — responsive Follow, natural references and spoken translations.

The tests drive the production ``AppController``/``AsrService`` seam, the real
corpus and ``PresentationService``.  Transcript events are synthetic and are
identified as such in the final report; no live microphone result is claimed.
"""

from __future__ import annotations

import time
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication

from vsl.application.app import AppController
from vsl.asr.navigation_commands import (
    parse_command as parse_navigation,
    parse_natural_reference,
)
from vsl.asr.policy import StablePrefixTracker
from vsl.asr.translation_commands import parse_command as parse_translation
from vsl.follow.declarations import parse_declaration
from vsl.follow.engine import ChapterFollow
from vsl.retrieval.corpus import corpus

ROOT = Path(__file__).resolve().parents[1]
INSTALLED = ["kjv", "asv", "yoruba", "igbo", "hausa"]


def _controller(data_dir: Path) -> AppController:
    return AppController(ROOT, data_dir, open_outputs=False)


def _raw(kind: str, text: str, *, sequence: int, segment: int,
         session: str = "n1124") -> dict:
    return {
        "type": kind,
        "text": text,
        "session_id": session,
        "segment_id": segment,
        "sequence": sequence,
        "language": "en-US",
        "timestamp": time.monotonic(),
    }


def _wait(app, predicate, timeout: float = 2.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return True
        time.sleep(0.005)
    app.processEvents()
    return bool(predicate())


def _open(controller: AppController, book: str, chapter: int, verse_id: str) -> None:
    workspace = controller.workspace
    workspace.openBibleBrowser()
    assert workspace.selectBibleBook(book) is True
    assert workspace.selectBibleChapter(chapter) is True
    assert workspace.previewBibleVerse(verse_id) is True
    assert controller.presentBibleVerse() is True


def _verse(book: str, chapter: int, verse: int, translation: str = "kjv") -> str:
    return corpus(translation).verse(book, chapter, verse).text


# ------------------------------------------------------- stable prefix tracker


def test_stable_prefix_replaces_hypotheses_and_survives_corrections() -> None:
    tracker = StablePrefixTracker()
    seen = []
    for revision, text in enumerate((
        "for God so",
        "for God so loved",
        "for God so loved the",
        "for God so loved the world",
        "for God so loved the word",
        "for God so loved the world",
    ), 1):
        hypothesis = tracker.observe(text, "session:1", revision)
        seen.append(hypothesis.text)
    assert seen[0] == ""
    assert seen[1] == "for God so"
    assert seen[2] == "for God so loved"
    assert seen[3] == "for God so loved the"
    # The changed word retracts the prefix; the corrected final revision
    # rebuilds it without appending superseded copies.
    assert seen[4] == "for God so loved the"
    assert seen[5] == "for God so loved the"


def test_two_word_phrase_is_only_accepted_when_distinctive_and_contentful() -> None:
    from vsl.follow.aligner import ChapterAligner, build_chapter_model

    john = ChapterAligner(build_chapter_model("John", 11, "kjv"))
    assert john.candidates("Jesus wept", near=1)[0].verse == 35
    genesis = ChapterAligner(build_chapter_model("Genesis", 20, "kjv"))
    assert genesis.candidates("and the", near=1) == []
    assert genesis.candidates("God said", near=1) == []


# ------------------------------------------------------- natural references


@pytest.mark.parametrize("spoken,expected", [
    ("Song of Solomon chapter 4 verse 5.", "Solomon's Song 4:5"),
    ("Songs of Solomon chapter 4 verse 5.", "Solomon's Song 4:5"),
    ("Song of Songs chapter 4 verse 5.", "Solomon's Song 4:5"),
    ("Solomon chapter 4 verse 5.", "Solomon's Song 4:5"),
    ("We are looking at Song of Solomon chapter 4 verse 5.",
     "Solomon's Song 4:5"),
    ("The pastor asked us to consider Song of Solomon chapter 4 verse 5 today.",
     "Solomon's Song 4:5"),
    ("In Romans chapter 8 verse 28, we see...", "Romans 8:28"),
    ("Our text today is First Corinthians chapter 13 verse 4.",
     "1 Corinthians 13:4"),
    ("The pastor takes us to First Samuel 17 verse 45.", "1 Samuel 17:45"),
    ("The passage in Psalms 119 verse 29 teaches...", "Psalms 119:29"),
])
def test_complete_natural_references_resolve_without_imperative(
        spoken: str, expected: str) -> None:
    command = parse_natural_reference(spoken)
    assert command is not None, spoken
    assert command.reference == expected
    # The historical command grammar remains unchanged for conjoined/multi
    # reference cues and chapter-only passive references.
    assert parse_navigation(spoken) is None or spoken.startswith(
        ("In Romans", "The passage", "Our text", "The pastor"))


@pytest.mark.parametrize("spoken", [
    "Solomon was a wise king.",
    "King Solomon was wealthy.",
    "The wisdom of Solomon is remarkable.",
    "Song of Solomon is a beautiful book.",
    "Genesis chapter 20 is important.",
    "We learned four lessons today.",
    "The fourth point is important.",
    "In John 3:16 and Romans 8:28, we see...",
])
def test_ordinary_mentions_do_not_become_natural_navigation(spoken: str) -> None:
    assert parse_natural_reference(spoken) is None, spoken


def test_natural_reference_through_the_asr_service_and_voice_toggle(
        qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    _open(controller, "John", 3, "John.3.16")
    before = controller.presentation.reference

    controller.asr._handle_raw(_raw(
        "final", "We are looking at Song of Solomon chapter 4 verse 5.",
        sequence=1, segment=1))
    assert controller.presentation.reference == "Solomon's Song 4:5"

    controller.asr._handle_raw(_raw(
        "final", "Solomon was a wise king.", sequence=2, segment=2))
    assert controller.presentation.reference == "Solomon's Song 4:5"

    controller.asr.setVoiceCommandsEnabled(False)
    controller.asr._handle_raw(_raw(
        "final", "In Romans chapter 8 verse 28, we see...",
        sequence=3, segment=3))
    assert controller.presentation.reference == "Solomon's Song 4:5"
    assert controller.presentation.reference != before

    controller.asr.setVoiceCommandsEnabled(True)
    controller.asr._handle_raw(_raw(
        "final", "In Romans chapter 8 verse 28, we see...",
        sequence=4, segment=4))
    assert controller.presentation.reference == "Romans 8:28"
    controller.navigation.shutdownFollow()


# ------------------------------------------------------- translation selection


@pytest.mark.parametrize("spoken,key", [
    ("KJV", "kjv"),
    ("K J V", "kjv"),
    ("ASV", "asv"),
    ("A S V", "asv"),
    ("Yoruba", "yoruba"),
    ("Igbo", "igbo"),
    ("King James Version", "kjv"),
    ("American Standard Version", "asv"),
    ("OYCB", "yoruba"),
    ("BIUO", "igbo"),
])
def test_standalone_translation_names_are_complete_requests(
        spoken: str, key: str) -> None:
    command = parse_translation(spoken, INSTALLED)
    assert command is not None, spoken
    assert command.translation == key
    assert command.mode == "standalone"


@pytest.mark.parametrize("spoken", [
    "The Yoruba people have a rich history.",
    "I prefer speaking Igbo.",
    "The King James translators worked carefully.",
    "The ASV uses different wording.",
    "We discussed KJV earlier.",
])
def test_translation_names_in_commentary_do_not_switch(spoken: str) -> None:
    assert parse_translation(spoken, INSTALLED) is None, spoken


def test_standalone_translation_preserves_reference_and_manual_control(
        qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    _open(controller, "John", 3, "John.3.16")
    assert controller.presentation.reference == "John 3:16"
    assert controller.presentation.translation == "KJV"

    controller.asr._handle_raw(_raw(
        "final", "ASV", sequence=1, segment=1))
    assert controller.presentation.reference == "John 3:16"
    assert controller.presentation.translation == "ASV"

    controller.asr.setVoiceCommandsEnabled(False)
    controller.asr._handle_raw(_raw(
        "final", "Yoruba", sequence=2, segment=2))
    assert controller.presentation.translation == "ASV"
    # The manual dropdown path remains independent of the voice switch.
    assert controller.setBibleTranslation("yoruba") is True
    assert controller.presentation.reference == "John 3:16"
    assert controller.presentation.translation == "YORUBA"
    controller.navigation.shutdownFollow()


def test_combined_reference_and_translation_is_one_presentation_update(
        qapp, data_dir: Path, monkeypatch) -> None:
    controller = _controller(data_dir)
    _open(controller, "John", 3, "John.3.16")
    calls: list[dict] = []
    original = controller._present_row

    def counted(row, origin, *args, **kwargs):
        calls.append(dict(row or {}))
        return original(row, origin, *args, **kwargs)

    monkeypatch.setattr(controller, "_present_row", counted)
    controller.asr._handle_raw(_raw(
        "final", "We are looking at John chapter 3 verse 16 in ASV.",
        sequence=1, segment=1))
    assert controller.presentation.reference == "John 3:16"
    assert controller.presentation.translation == "ASV"
    assert len(calls) == 1
    controller.navigation.shutdownFollow()


def test_combined_reference_and_translation_through_short_form(
        qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    _open(controller, "John", 3, "John.3.16")
    controller.asr._handle_raw(_raw(
        "final", "Romans 8:28 KJV", sequence=1, segment=1))
    assert controller.presentation.reference == "Romans 8:28"
    assert controller.presentation.translation == "KJV"
    controller.navigation.shutdownFollow()


# ------------------------------------------------------- Follow partials


def test_stable_partial_moves_before_final_and_final_does_not_repeat(
        qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    assert controller.navigation.startFollow() is True
    controller.asr._handle_raw(_raw(
        "final", "We are reading John chapter 3 starting from verse 15.",
        sequence=1, segment=1))
    assert controller.presentation.reference == "John 3:15"

    # Partial revisions of the same utterance.  The display must change from
    # stable partial evidence, before the completed event arrives.
    for sequence, text in enumerate((
        "For God so",
        "For God so loved",
        "For God so loved the",
    ), 2):
        controller.asr._handle_raw(_raw(
            "partial", text, sequence=sequence, segment=2))
        if sequence >= 4:
            assert _wait(qapp, lambda: controller.presentation.reference == "John 3:16")
    assert controller.presentation.reference == "John 3:16"

    controller.asr._handle_raw(_raw(
        "final", _verse("John", 3, 16), sequence=9, segment=2))
    qapp.processEvents()
    assert controller.presentation.reference == "John 3:16"
    diagnostics = controller.navigation._chapter_follow.diagnostics()
    assert diagnostics["actualCurrent"] == 16
    assert controller.navigation.followLatency["samples"] >= 1
    controller.navigation.shutdownFollow()


def test_fragmented_finals_accumulate_without_duplicate_words(
        qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    assert controller.navigation.startFollow() is True
    controller.asr._handle_raw(_raw(
        "final", "We are reading Genesis chapter 20.",
        sequence=1, segment=1))
    assert controller.presentation.reference == "Genesis 20:1"

    verse = _verse("Genesis", 20, 3)
    words = verse.split()
    fragments = [
        " ".join(words[:4]),
        " ".join(words[4:9]),
        " ".join(words[9:14]),
        " ".join(words[14:]),
    ]
    for sequence, fragment in enumerate(fragments, 2):
        controller.asr._handle_raw(_raw(
            "final", fragment, sequence=sequence, segment=sequence))
    assert _wait(qapp, lambda: controller.presentation.reference == "Genesis 20:3")
    controller.navigation.shutdownFollow()


def test_short_distinctive_verse_is_eligible() -> None:
    presented: list[str] = []

    def present(reference: str) -> bool:
        presented.append(reference)
        return True

    follow = ChapterFollow(present, "kjv")
    assert follow.start(parse_declaration("We are reading John chapter 11.", "kjv"))
    assert follow.observe({
        "kind": "final", "final": True, "text": "Jesus wept",
        "sessionId": "s", "utteranceId": "s:1",
        "revision": 1, "sequence": 1,
    }) is True
    assert presented[-1] == "John 11:35"


def test_translation_switch_preserves_follow_cursor_and_range(
        qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    assert controller.navigation.startFollow() is True
    controller.asr._handle_raw(_raw(
        "final", "We are reading Genesis chapter 20 verses 3 to 7.",
        sequence=1, segment=1))
    assert controller.presentation.reference == "Genesis 20:3"
    assert controller.navigation.followRange == "3-7"
    for sequence, name in enumerate(("ASV", "KJV", "Yoruba", "Igbo"), 2):
        controller.asr._handle_raw(_raw(
            "final", name, sequence=sequence, segment=sequence))
        assert controller.presentation.reference == "Genesis 20:3"
        assert controller.navigation.followRange == "3-7"
        assert controller.navigation.followState == "active"
    assert controller.presentation.translation == "IGBO"
    controller.navigation.shutdownFollow()


def test_voice_off_keeps_follow_partials_operational(
        qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    controller.asr.setVoiceCommandsEnabled(False)
    assert controller.navigation.startFollow() is True
    controller.asr._handle_raw(_raw(
        "final", "We are reading John chapter 3 starting from verse 15.",
        sequence=1, segment=1))
    for sequence, text in enumerate((
        "For God so",
        "For God so loved",
        "For God so loved the",
        "For God so loved the world",
    ), 2):
        controller.asr._handle_raw(_raw(
            "partial", text, sequence=sequence, segment=2))
        _wait(qapp, lambda: controller.presentation.reference == "John 3:16",
              timeout=0.5)
    assert _wait(qapp, lambda: controller.presentation.reference == "John 3:16")
    controller.navigation.shutdownFollow()


def test_old_partial_result_is_rejected_after_translation_change() -> None:
    presented: list[str] = []

    def present(reference: str) -> bool:
        presented.append(reference)
        return True

    follow = ChapterFollow(present, "kjv")
    assert follow.start(parse_declaration(
        "We are reading John chapter 3 starting from verse 15.", "kjv"))
    request = follow.prepare_partial({
        "kind": "partial", "stable": True, "text": "For God so loved",
        "sessionId": "s", "utteranceId": "s:2", "revision": 3, "sequence": 3,
    })
    assert request is not None
    follow.set_translation("asv")
    assert follow.accept_partial(request, []) is False
