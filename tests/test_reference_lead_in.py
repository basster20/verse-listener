"""A spoken lead-in before a full reference must not hide the reference.

Number words become digits before matching, so "let's first of all go to the
book of Deuteronomy chapter seven verse nine" was matched as "let's 1" and the
whole sentence was dismissed as ordinary speech. The bare "verse nine" that
followed then navigated inside the chapter that was already live (Psalm 77),
which is what the operator saw on the output.
"""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from vsl.application.app import AppController
from vsl.asr.navigation_commands import parse_natural_reference
from vsl.retrieval.reference import (
    REFERENCE_AMBIGUOUS,
    REFERENCE_INVALID,
    REFERENCE_ORDINARY,
    REFERENCE_VALID,
    classify_reference,
    parse_reference,
)

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("spoken, expected", [
    ("let's first of all go to the book of Deuteronomy chapter seven verse nine",
     "Deuteronomy 7:9"),
    ("let's first of all go to Deuteronomy chapter seven verse nine", "Deuteronomy 7:9"),
    ("let's first go to Deuteronomy chapter seven verse nine", "Deuteronomy 7:9"),
    ("let us first of all go to Deuteronomy chapter seven verse nine", "Deuteronomy 7:9"),
    ("we will first of all read Deuteronomy 7:9", "Deuteronomy 7:9"),
    ("let's look at two things in Romans chapter eight verse twenty eight", "Romans 8:28"),
    ("secondly give me John chapter three verse sixteen", "John 3:16"),
    # Already worked; must keep working.
    ("Deuteronomy chapter seven verse nine", "Deuteronomy 7:9"),
    ("first of all go to Deuteronomy chapter seven verse nine", "Deuteronomy 7:9"),
    ("give me Deuteronomy chapter seven verse nine", "Deuteronomy 7:9"),
])
def test_lead_in_before_a_complete_reference_still_resolves(spoken: str, expected: str):
    attempt = classify_reference(spoken, "kjv", "en")
    assert attempt.status == REFERENCE_VALID, attempt.reason
    assert attempt.reference.label == expected
    # Evidence keeps the whole utterance, not the trimmed remainder.
    assert attempt.reference.raw_input == spoken
    assert parse_reference(spoken).label == expected
    command = parse_natural_reference(spoken)
    assert command is not None and command.reference == expected


@pytest.mark.parametrize("spoken, status", [
    # A conjoined second reference is still rejected, not silently split.
    ("I have three kids and John 3:16 says", REFERENCE_ORDINARY),
    ("Genesis 1 and Exodus 2", REFERENCE_ORDINARY),
    # A chapter-only mention stays with the Follow declaration path.
    ("let's first of all go to Deuteronomy chapter seven", REFERENCE_ORDINARY),
    ("let's first of all pray", REFERENCE_ORDINARY),
    # No real book later in the sentence: nothing is invented.
    ("let's first of all go to Hezekiah chapter seven verse nine", REFERENCE_ORDINARY),
    # A real but invalid numbered book keeps its own verdict.
    ("4 John 3:16", REFERENCE_INVALID),
])
def test_lead_in_rule_does_not_widen_other_verdicts(spoken: str, status: str):
    attempt = classify_reference(spoken, "kjv", "en")
    assert attempt.status == status, (attempt.status, attempt.reason)


def test_a_named_ambiguous_book_is_not_replaced_by_a_later_reference():
    # A deliberate book mention keeps its verdict even with a reference after it.
    first = classify_reference("Sam 23", "kjv", "en")
    assert first.status == REFERENCE_VALID and first.reference.label == "Psalms 23"
    assert classify_reference("us 3", "kjv", "en").status == REFERENCE_AMBIGUOUS


def _final(text: str, segment: int) -> dict:
    return {"type": "final", "text": text, "session_id": "s", "segment_id": segment,
            "sequence": segment, "language": "en-US", "origin": "live",
            "timestamp": time.monotonic()}


def test_screenshot_transcript_presents_the_declared_verse(qapp, data_dir: Path):
    controller = AppController(ROOT, data_dir, open_outputs=False)
    controller.ui.setSemanticMode("manual")
    controller.ui.setExplicitMode("auto")
    controller.presentManualRow(controller.workspace.bibleRowForReference("Psalms 77:8"))
    assert controller.presentation.reference == "Psalms 77:8"

    controller.asr._handle_raw(_final(
        "now we want to go to the characteritis of God's faithfulness", 1))
    assert controller.presentation.reference == "Psalms 77:8"
    controller.asr._handle_raw(_final(
        "let's first of all go to the book of Deuteronomy chapter seven verse nine", 2))
    assert controller.presentation.reference == "Deuteronomy 7:9"
    # The repeated "verse nine" now stays in Deuteronomy 7, not Psalm 77.
    controller.asr._handle_raw(_final("verse nine", 3))
    assert controller.presentation.reference == "Deuteronomy 7:9"
    controller.asr._handle_raw(_final("therefore know that the Lord your God", 4))
    controller.asr._handle_raw(_final("he is God", 5))
    assert controller.presentation.reference == "Deuteronomy 7:9"
