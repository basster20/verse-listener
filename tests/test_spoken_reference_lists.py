"""Several references said in one breath (2026-12-06 sermon replay).

The preacher listed passages before reading them: "Genesis chapter eight verse
one, Genesis chapter nine verse eight to seventeen, ... Genesis chapter six
seventeen to eighteen". LVX read one reference per utterance and refused the
rest, so only the first (or nothing) reached the screen. Now the first goes
live and the others wait in the Queue, where Present next / Alt+N steps
through them.
"""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from vsl.application.app import AppController
from vsl.asr.policy import RetrievalTriggerPolicy
from vsl.retrieval.engine import PATH_SPOKEN, RetrievalEngine
from vsl.retrieval.reference import REFERENCE_VALID, classify_reference
from vsl.retrieval.reference_list import find_references, spoken_references

ROOT = Path(__file__).resolve().parents[1]

# What the speech recogniser actually wrote during the sermon.
GENESIS_NOAH = ("Genesis chapter eight verse one Genesis chapter nine verse eight to "
                "seventeen you will see all things I'm talking about there in Genesis "
                "chapter six seventeen to eighteen")
GENESIS_JOSEPH = ("through all adversity Genesis chapter thirty seven verse twenty eight "
                  "Genesis chapter thirty nine two to three and twenty one to three and "
                  "Genesis chapter fifty verse twenty")
GENESIS_ISAAC = ("verse twelve to fourteen again of that same chapter Genesis chapter "
                 "twenty six from verse twelve are you there Genesis chapter two chapter "
                 "twenty six from verse twelve")


def labels(references) -> list[str]:
    return [reference.label for reference in references]


# ------------------------------------------------------------------ reading


@pytest.mark.parametrize("spoken,expected", [
    (GENESIS_NOAH, ["Genesis 8:1", "Genesis 9:8-17", "Genesis 6:17-18"]),
    # "twenty one to three" is how people say 21 to 23.
    (GENESIS_JOSEPH, ["Genesis 37:28", "Genesis 39:2-3", "Genesis 39:21-23",
                      "Genesis 50:20"]),
    ("Romans 8:28, Romans 12:1-2 and Ephesians 2:8",
     ["Romans 8:28", "Romans 12:1-2", "Ephesians 2:8"]),
    ("Open John 3 verse 16 and Romans 8 verse 28", ["John 3:16", "Romans 8:28"]),
    ("first Corinthians thirteen four and first John four eight",
     ["1 Corinthians 13:4", "1 John 4:8"]),
    ("Psalm twenty three verse one and verse four", ["Psalms 23:1", "Psalms 23:4"]),
])
def test_a_list_is_read_in_spoken_order(spoken, expected):
    assert labels(spoken_references(spoken)) == expected


@pytest.mark.parametrize("spoken,expected", [
    # "from verse twelve", and a chapter the speaker corrected mid-sentence.
    (GENESIS_ISAAC, ["Genesis 26:12"]),
    ("to Isaac in the book of Genesis chapter twenty six from one to five",
     ["Genesis 26:1-5"]),
    ("Genesis chapter six seventeen to eighteen", ["Genesis 6:17-18"]),
])
def test_forms_the_single_reading_missed(spoken, expected):
    assert labels(spoken_references(spoken)) == expected


@pytest.mark.parametrize("spoken,expected", [
    ("Genesis chapter two chapter twenty six verse twelve", "Genesis 26:12"),
    # Heard in the replay: it briefly showed Genesis 1:12.
    ("Genesis chapter one chapter twelve verse three", "Genesis 12:3"),
    ("Genesis chapter one chapter twelve", "Genesis 12"),
])
def test_a_corrected_chapter_keeps_the_last_one(spoken, expected):
    attempt = classify_reference(spoken)
    assert attempt.status == REFERENCE_VALID and attempt.reference.label == expected


@pytest.mark.parametrize("spoken", [
    "John 3:16",                              # one plain reference: unchanged path
    "Genesis 1 and Exodus 2",                 # chapters only
    "Open Psalm 23 and 24",
    "Psalm 112 verse one one",                # verse still being said
    "psalm one one nine",                     # three loose numbers: no guess
    "4 John 3:16",                            # invalid book number keeps its verdict
    "I have three kids and John 3:16 says",
    "Genesis 2:99 and Exodus 99:1",           # verses that do not exist
    "the lord is good and his mercy endures",
])
def test_everything_else_keeps_the_single_reading(spoken):
    assert spoken_references(spoken) == []


def test_the_single_reference_parser_still_refuses_a_list():
    # The list is read here, beside the parser; the parser's own contract of
    # never truncating a list to its first reference is unchanged.
    spoken = "Open John 3 verse 16 and Romans 8 verse 28"
    assert classify_reference(spoken).status != REFERENCE_VALID
    assert labels(find_references(spoken)) == ["John 3:16", "Romans 8:28"]


# ------------------------------------------------------------------ engine


@pytest.fixture(scope="module")
def engine() -> RetrievalEngine:
    return RetrievalEngine()


def test_the_engine_sends_the_first_and_lists_the_rest(engine):
    result = engine.search(GENESIS_NOAH, top_k=5, path=PATH_SPOKEN)
    top = result["candidates"][0]
    assert result["path"] == "reference"
    assert top["reference"] == "Genesis 8:1" and top["autoEligible"] is True
    assert result["query"] == GENESIS_NOAH
    assert [row["reference"] for row in result["referenceList"]] == [
        "Genesis 9:8-17", "Genesis 6:17-18"]
    assert all(row["text"] for row in result["referenceList"])


def test_a_typed_list_works_the_same(engine):
    result = engine.search("Romans 8:28, Romans 12:1-2 and Ephesians 2:8")
    assert result["candidates"][0]["reference"] == "Romans 8:28"
    assert [row["reference"] for row in result["referenceList"]] == [
        "Romans 12:1-2", "Ephesians 2:8"]


def test_a_list_takes_the_fast_path_while_still_speaking():
    from types import SimpleNamespace

    policy = RetrievalTriggerPolicy()
    event = SimpleNamespace(kind="partial", text="Genesis chapter eight verse one "
                                                 "Genesis chapter nine verse eight",
                            reference_text="", utterance_id="u1", revision=1,
                            timestamp=0.0)
    decision = policy.decide(event, now=10.0)
    assert decision.run is True and decision.path == "reference"


# ------------------------------------------------------------------ app


def _final(text: str, segment: int) -> dict:
    return {"type": "final", "text": text, "session_id": "session-lists",
            "segment_id": segment, "sequence": segment, "language": "en-US",
            "origin": "live", "timestamp": time.monotonic()}


def test_spoken_list_goes_live_then_steps_through_the_queue(qapp, data_dir: Path):
    controller = AppController(ROOT, data_dir, open_outputs=False)
    controller.asr._handle_raw(_final(GENESIS_NOAH, 1))

    assert controller.presentation.reference == "Genesis 8:1"
    queue = [row["reference"] for row in controller.workspace.queue]
    assert queue == ["Genesis 9:8-17", "Genesis 6:17-18"]

    assert controller.presentNextQueued() is True
    assert controller.presentation.reference == "Genesis 9:8-17"
    assert [row["reference"] for row in controller.workspace.queue] == ["Genesis 6:17-18"]

    assert controller.presentNextQueued() is True
    assert controller.presentation.reference == "Genesis 6:17-18"
    assert controller.workspace.queue == []
    assert controller.presentNextQueued() is False


def test_a_repeated_final_does_not_queue_twice(qapp, data_dir: Path):
    controller = AppController(ROOT, data_dir, open_outputs=False)
    controller.asr._handle_raw(_final(GENESIS_JOSEPH, 1))
    controller.asr._handle_raw(_final(GENESIS_JOSEPH, 2))
    queue = [row["reference"] for row in controller.workspace.queue]
    assert queue == ["Genesis 39:2-3", "Genesis 39:21-23", "Genesis 50:20"]


def test_a_single_reference_queues_nothing(qapp, data_dir: Path):
    controller = AppController(ROOT, data_dir, open_outputs=False)
    controller.asr._handle_raw(_final("turn with me to John chapter three verse sixteen", 1))
    assert controller.presentation.reference == "John 3:16"
    assert controller.workspace.queue == []
