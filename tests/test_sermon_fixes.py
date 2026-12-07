"""Fixes from replaying a real sermon (2026-12-06) through LVX.

1. Short fragments ("his faithfulness", "let me go to") were sent as 100%
   quotations. In live speech a quotation now needs about five or six words.
2. "verse twenty" went live as verse 20 just before "... two" arrived.
3. "Psalm one one" went live as Psalms 1:1 before "... nine" (119); a chapter
   and verse said without the book did nothing.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from vsl.application.app import AppController
from vsl.asr.navigation_commands import parse_command
from vsl.asr.policy import number_may_continue
from vsl.retrieval.engine import PATH_SPOKEN, RetrievalEngine

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def engine() -> RetrievalEngine:
    return RetrievalEngine()


# ------------------------------------------------------------- 1. quotations


@pytest.mark.parametrize("fragment", [
    "his faithfulness", "everlasting Father", "let me go to", "every other thing",
    "bear a child", "from all our enemies", "and the Lord bless him",
    "abides to all generations", "but you and your house",
])
def test_short_fragments_heard_in_speech_are_not_quotations(engine, fragment):
    result = engine.search(fragment, top_k=5, path=PATH_SPOKEN)
    rows = result.get("candidates") or []
    assert result.get("path") != "shingle"
    assert not any(row.get("autoEligible") for row in rows)


@pytest.mark.parametrize("quote,reference", [
    ("through the Lord's mercy we are not consumed", "Lamentations 3:22"),
    ("all that Ishmael might live before you", "Genesis 17:18"),
    ("behold I have received a command to bless", "Numbers 23:20"),
])
def test_real_quotations_still_go_live(engine, quote, reference):
    result = engine.search(quote, top_k=5, path=PATH_SPOKEN)
    top = (result.get("candidates") or [{}])[0]
    assert result.get("path") == "shingle"
    assert top.get("reference") == reference
    assert top.get("autoEligible") is True


def test_typed_search_still_finds_a_short_phrase(engine):
    """The rule is for speech only; the operator typing a phrase still finds it."""

    result = engine.search("his faithfulness", top_k=5, path="auto")
    assert result.get("ok")


# ------------------------------------------------------------- 2. numbers


@pytest.mark.parametrize("text", [
    "lamentations chapter three verse twenty",
    "Joshua twenty one verse forty",
    "Genesis thirty seven verse twenty",
    "Psalm one hundred",
    "psalm one one",
    "John 3 20",
])
def test_a_number_that_may_continue_is_held(text):
    assert number_may_continue(text) is True


@pytest.mark.parametrize("text", [
    "lamentations chapter three verse twenty two",
    "Joshua twenty one verse forty five",
    "John three sixteen",
    "Genesis chapter one verse one",
    "Romans eight twenty eight",
    "Deuteronomy chapter seven verse nine",
])
def test_a_finished_reference_is_not_held(text):
    assert number_may_continue(text) is False


def _partial(text: str, *, revision: int, utterance: str = "u1"):
    from types import SimpleNamespace

    return SimpleNamespace(kind="partial", text=text, reference_text="",
                           utterance_id=utterance, revision=revision, timestamp=0.0)


def test_policy_waits_for_the_rest_of_the_number_then_sends():
    from vsl.asr.policy import RetrievalTriggerPolicy

    policy = RetrievalTriggerPolicy()
    held = policy.decide(_partial("lamentations chapter three verse twenty", revision=1),
                         now=10.0)
    assert held.run is False and held.reason == "verse number may continue"
    sent = policy.decide(_partial("lamentations chapter three verse twenty two",
                                  revision=2), now=10.3)
    assert sent.run is True and sent.path == "reference"


def test_policy_sends_a_held_number_when_the_speaker_stops_on_it():
    from vsl.asr.policy import RetrievalTriggerPolicy

    policy = RetrievalTriggerPolicy()
    event = _partial("John three twenty", revision=1)
    assert policy.decide(event, now=10.0).run is False
    later = policy.decide_stable(event, now=10.0 + policy.stable_seconds + 0.05)
    assert later.run is True and later.allow_presentation is True


# --------------------------------------------------- 3. chapter and verse


@pytest.mark.parametrize("spoken,chapter,verse", [
    ("chapter twenty six verse two to five", 26, 2),
    ("twenty eight verse thirteen", 28, 13),
    ("chapter thirty one verse three", 31, 3),
    ("give me chapter seventeen verse fifteen", 17, 15),
])
def test_chapter_and_verse_without_a_book(spoken, chapter, verse):
    command = parse_command(spoken)
    assert command is not None and command.action == "go_to_chapter_verse"
    assert (command.chapter, command.value) == (chapter, verse)


@pytest.mark.parametrize("spoken", [
    "Genesis twenty eight verse thirteen",
    "John chapter three verse sixteen",
    "verse thirteen",
    "the next verse",
])
def test_other_commands_are_unchanged(spoken):
    command = parse_command(spoken)
    assert command is None or command.action != "go_to_chapter_verse"


def test_chapter_and_verse_use_the_book_on_screen(qapp, data_dir: Path):
    controller = AppController(ROOT, data_dir, open_outputs=False)
    controller.presentManualRow(controller.workspace.bibleRowForReference("Genesis 21:1"))
    command = parse_command("chapter twenty six verse two").as_dict()
    assert controller._on_navigation_command(command) is True
    assert controller.presentation.reference == "Genesis 26:2"

    # Hebrews has 13 chapters: "twenty eight verse thirteen" meant another
    # book, so nothing moves rather than a wrong verse going live.
    controller.presentManualRow(controller.workspace.bibleRowForReference("Hebrews 13:8"))
    command = parse_command("twenty eight verse thirteen").as_dict()
    assert controller._on_navigation_command(command) is False
    assert controller.presentation.reference == "Hebrews 13:8"
