"""N-1.10.4: live reference provenance and verse-number accuracy.

These tests use the production controller, workspace, coordinator, adapter and
presentation boundary. They do not assert that a synthetic utterance is a real
microphone session; source provenance is intentionally explicit so a test,
replay or microphone row cannot be confused with another.
"""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from vsl.application.app import AppController
from vsl.asr.adapter import FINAL, PARTIAL, TranscriptAdapter
from vsl.asr.coordinator import StreamingRetrievalCoordinator
from vsl.asr.policy import RetrievalDecision, RetrievalTriggerPolicy
from vsl.asr.reference_correction import correct_reference_transcript
from vsl.retrieval.engine import RetrievalEngine
from vsl.bench.samples import SAMPLE_VERSES
from vsl.retrieval.reference import (
    REFERENCE_INVALID,
    classify_reference,
    parse_reference,
    resolve_reference,
)

ROOT = Path(__file__).resolve().parents[1]


def _controller(data_dir: Path) -> AppController:
    return AppController(ROOT, data_dir, open_outputs=False)


def _raw(kind: str, text: str, *, segment: int = 1, sequence: int = 1,
         session: str = "session-a", origin: str = "live") -> dict:
    return {
        "type": kind,
        "text": text,
        "session_id": session,
        "segment_id": segment,
        "sequence": sequence,
        "language": "en-US",
        "origin": origin,
        "timestamp": time.monotonic(),
    }


# ------------------------------------------------------- A. source isolation


def test_a_fresh_launch_presents_nothing_and_live_start_stays_empty(
        qapp, data_dir):
    """No generic filler at startup and no Genesis fallback (N-1.11.0H §4)."""

    controller = _controller(data_dir)
    assert controller.presentation.hasContent is False
    assert controller.presentation.reference == ""
    assert controller.presentation.text == ""
    assert controller.presentation.origin == "empty"
    assert controller.presentation.source == "none"

    controller._on_asr_session_start()
    assert controller.presentation.text == ""
    assert controller.presentation.hasContent is False
    assert controller.workspace.retrievalRows == []
    assert controller.workspace.detections == []


def test_live_start_clears_demo_detections_and_inherited_rows(qapp, data_dir):
    controller = _controller(data_dir)
    controller.searchScriptures("John 3:16")
    controller.workspace.queueDetection(0)
    controller._on_asr_session_start()

    assert controller.workspace.retrievalRows == []
    assert controller.workspace.queue == []
    assert controller.workspace.detections == []


def test_a_manual_passage_survives_live_start_and_keeps_manual_provenance(
        qapp, data_dir):
    controller = _controller(data_dir)
    controller.presentation.present(SAMPLE_VERSES[4])
    assert controller.presentation.reference == "John 3:16"
    controller._on_asr_session_start()
    assert controller.presentation.reference == "John 3:16"
    assert controller.presentation.origin == "manual"
    assert controller.presentation.source != "none"


def test_simulated_row_cannot_pass_the_automatic_boundary_even_if_forged(
        qapp, data_dir):
    controller = _controller(data_dir)
    workspace = controller.workspace
    row = {
        "id": "sample.0", "kind": "retrieval", "reference": "Genesis 1:1",
        "text": "In the beginning", "autoEligible": True, "requestId": 1,
        "sourceOrigin": "simulated", "sourceSession": "", "sourceUtterance": "",
    }
    workspace._retrieval_rows = [dict(row)]
    workspace._active_request = 1
    workspace._accepted_request = 1
    assert controller.presentAutomatic(row) is False
    assert controller.presentation.origin == "empty"
    assert controller.presentation.hasContent is False


def test_operator_row_during_live_cannot_be_automatic_but_can_be_manual(
        qapp, data_dir):
    controller = _controller(data_dir)
    workspace = controller.workspace
    workspace.beginLiveSession("s1")
    workspace.noteSource("operator", "", "")
    assert workspace.runRetrievalPath("John 3:16", "reference") is True
    row = dict(workspace.retrievalRows[0])
    controller.asr._phase = "listening"
    controller.asr._origin = "live"
    controller.asr._session = "s1"

    assert controller.presentAutomatic(row) is False
    assert controller.presentManualRow(row) is True
    assert controller.presentation.reference == "John 3:16"


def test_live_row_is_provenanced_and_can_present_automatically(qapp, data_dir):
    controller = _controller(data_dir)
    workspace = controller.workspace
    workspace.beginLiveSession("s1")
    assert workspace.runRetrievalPath("John 3:16", "reference") is True
    row = dict(workspace.retrievalRows[0])
    assert row["sourceOrigin"] == "live"
    assert row["sourceSession"] == "s1"
    controller.asr._phase = "listening"
    controller.asr._origin = "live"
    controller.asr._session = "s1"

    assert controller.presentAutomatic(row) is True
    assert controller.presentation.origin == "automatic"
    assert controller.presentation.source == "transcription_fast_path"
    assert controller.presentation.sessionId == "s1"
    assert controller.presentation.requestId == row["requestId"]


# --------------------------------------------- B. stale/new-session rejection


def test_new_utterance_invalidates_the_previous_automatic_candidate(
        qapp, data_dir):
    controller = _controller(data_dir)
    controller.asr._handle_raw(
        _raw(PARTIAL, "John chapter 3 verse 16", segment=1, sequence=1))
    old = dict(controller.workspace.retrievalRows[0])
    assert controller.presentation.reference == "John 3:16"

    decision = RetrievalDecision(False, reason="new utterance owns the session")
    from vsl.asr.adapter import TranscriptEvent

    new = TranscriptEvent(
        kind=PARTIAL, text="turn to Romans", session_id="session-a",
        utterance_id="session-a:2", segment_id=2, revision=1, sequence=2,
        reference_text="turn to Romans", origin="live",
    )
    StreamingRetrievalCoordinator(controller.workspace).handle(new, decision)
    assert controller.presentAutomatic(old) is False


def test_new_session_rejects_a_previous_session_row(qapp, data_dir):
    controller = _controller(data_dir)
    controller.asr._handle_raw(
        _raw(FINAL, "John 3:16", segment=1, sequence=1, session="session-a"))
    old = dict(controller.workspace.retrievalRows[0])

    controller.asr._handle_raw(
        _raw(PARTIAL, "Romans chapter 8 verse 28", segment=1, sequence=2,
             session="session-b"))
    assert controller.presentAutomatic(old) is False
    assert controller.workspace.retrievalRows[0]["sourceSession"] == "session-b"


def test_chapter_only_cue_never_fabricates_verse_one(qapp, data_dir):
    controller = _controller(data_dir)
    before = controller.presentation.reference
    controller.asr._handle_raw(
        _raw(FINAL, "John chapter 3", segment=1, sequence=1))
    row = controller.workspace.retrievalRows[0]
    assert row["reference"] == "John 3"
    assert row["chapterOnly"] is True
    assert row["autoEligible"] is False
    assert controller.presentation.reference == before
    assert controller.presentAutomatic(row) is False


# ------------------------------------------------- C/D. exact verse parsing


@pytest.mark.parametrize("query,reference", [
    ("John 3:16", "John 3:16"),
    ("John chapter 3 verse 16", "John 3:16"),
    ("John chapter three verse sixteen", "John 3:16"),
    ("John 3 verse 16", "John 3:16"),
    ("John chapter 3, verse 16", "John 3:16"),
    ("Psalm 32 verse 11", "Psalms 32:11"),
    ("First John chapter 2 verse 5", "1 John 2:5"),
])
def test_complete_spoken_references_keep_the_requested_verse(query, reference):
    parsed = parse_reference(query)
    assert parsed is not None
    assert parsed.label == reference
    assert parsed.verse is not None
    assert resolve_reference(query)["reference"] == reference
    result = RetrievalEngine().search(query, path="reference")
    assert result["ok"] is True
    assert result["candidates"][0]["reference"] == reference
    assert result["candidates"][0]["autoEligible"] is True


@pytest.mark.parametrize("query,reference", [
    ("Romans chapter 8 verses 28 and 29", "Romans 8:28-29"),
    ("Romans 8:28-29", "Romans 8:28-29"),
    ("Psalm 23:1,4", "Psalms 23:1-4"),
])
def test_multiple_verse_references_are_not_truncated(query, reference):
    parsed = parse_reference(query)
    assert parsed is not None
    assert parsed.label == reference
    assert parsed.end_verse > parsed.verse
    resolved = resolve_reference(query)
    assert resolved["reference"] == reference
    assert resolved["endVerse"] == parsed.end_verse
    assert resolved["text"].count(".") >= 1


def test_production_range_presentation_contains_both_verses(qapp, data_dir):
    controller = _controller(data_dir)
    controller.asr._handle_raw(
        _raw(PARTIAL, "Romans chapter 8 verses 28 and 29", sequence=1))
    assert controller.presentation.reference == "Romans 8:28-29"
    assert "foreknow" in controller.presentation.text
    assert "all things work together" in controller.presentation.text


@pytest.mark.parametrize("query,status,requested", [
    ("Psalm 32:15", REFERENCE_INVALID, 15),
    ("John 3:99", REFERENCE_INVALID, 99),
    ("Genesis 100:1", REFERENCE_INVALID, 1),
])
def test_invalid_verses_are_rejected_without_substitution(query, status, requested):
    attempt = classify_reference(query)
    assert attempt.status == status
    assert attempt.reference is not None
    assert attempt.reference.verse == requested
    assert resolve_reference(query) is None
    result = RetrievalEngine().search(query, path="reference")
    assert result["ok"] is False
    assert result["candidates"] == []


# --------------------------------------------------------- E. vast / verse


def test_vast_is_repaired_only_in_a_complete_reference_frame():
    strong = [
        ("John chapter 3 vast 16", "John chapter 3 verse 16"),
        ("First John chapter 2 vast 5", "First John chapter 2 verse 5"),
        ("turn with me to John chapter 3 vast 16",
         "turn with me to John chapter 3 verse 16"),
    ]
    for original, corrected in strong:
        change = correct_reference_transcript(original)
        assert change.changed is True
        assert change.corrected == corrected
        assert change.original == original
        assert change.changes[0]["book"] == ("1 John" if "First" in original
                                             else "John")
        assert "verse-introducer" in change.reason


@pytest.mark.parametrize("text", [
    "The vastness of God's love",
    "The pastor spoke about a vast difference",
    "John chapter 3 verse 16",
    "John chapter 3 vast",
    "a vast 16",
])
def test_ordinary_vast_and_incomplete_references_are_untouched(text):
    change = correct_reference_transcript(text)
    assert change.changed is False
    assert change.corrected == text


def test_adapter_preserves_original_and_records_corrected_form():
    adapter = TranscriptAdapter()
    event = adapter.ingest(_raw(PARTIAL, "John chapter 3 vast 16"))
    assert event.text == "John chapter 3 vast 16"
    assert event.reference_text == "John chapter 3 verse 16"
    assert event.correction["changed"] is True
    assert event.correction["original"] == event.text
    assert adapter.partial_text == "John chapter 3 vast 16"


def test_partial_and_final_vast_both_present_the_same_verse(qapp, data_dir):
    partial = _controller(data_dir)
    partial.asr._handle_raw(
        _raw(PARTIAL, "John chapter 3 vast 16", segment=1, sequence=1))
    assert partial.presentation.reference == "John 3:16"
    assert partial.presentation.evidence["asrOriginal"] == "John chapter 3 vast 16"
    assert "verse-introducer" in partial.presentation.evidence["correctionReason"]

    final = _controller(data_dir)
    final.asr._handle_raw(
        _raw(FINAL, "John chapter 3 vast 16", segment=1, sequence=1))
    assert final.presentation.reference == "John 3:16"
    assert final.presentation.evidence["asrCorrected"] == "John chapter 3 verse 16"


def test_ordinary_vast_sermon_text_does_not_change_presentation(qapp, data_dir):
    controller = _controller(data_dir)
    before = controller.presentation.reference
    controller.asr._handle_raw(_raw(FINAL, "The vastness of God's love", sequence=1))
    assert controller.presentation.reference == before
    for row in controller.workspace.retrievalRows:
        assert row["autoEligible"] is not True


# ------------------------------------------ F. partial/final consistency


def test_comma_reference_partial_and_final_resolve_identically(qapp, data_dir):
    controller = _controller(data_dir)
    controller.asr._handle_raw(
        _raw(PARTIAL, "John chapter 3, verse 16", segment=1, sequence=1))
    assert controller.presentation.reference == "John 3:16"
    controller.asr._handle_raw(
        _raw(FINAL, "John chapter 3, verse 16.", segment=1, sequence=2))
    assert controller.presentation.reference == "John 3:16"
    assert controller.asr.finalTranscript == "John chapter 3, verse 16."


# ------------------------------- split segments emitted by real Nemotron


def test_split_chapter_and_verse_finals_are_joined(qapp, data_dir):
    controller = _controller(data_dir)
    controller.asr._handle_raw(
        _raw(FINAL, "John chapter three", segment=1, sequence=1))
    # Chapter-only is not presented as verse 1, and nothing else is invented.
    assert controller.presentation.reference == ""
    assert controller.presentation.hasContent is False
    assert controller.workspace.retrievalRows[0]["reference"] == "John 3"

    controller.asr._handle_raw(
        _raw(FINAL, "verse sixteen", segment=2, sequence=2))
    assert controller.presentation.reference == "John 3:16"
    assert controller.presentation.text.startswith("For God so loved")
    assert controller.presentation.evidence["referenceContext"]["kind"] == (
        "reference-continuation")


def test_split_range_finals_are_joined(qapp, data_dir):
    controller = _controller(data_dir)
    controller.asr._handle_raw(
        _raw(FINAL, "Romans chapter eight", segment=1, sequence=1))
    controller.asr._handle_raw(
        _raw(FINAL, "verses twenty eight and twenty nine",
             segment=2, sequence=2))
    assert controller.presentation.reference == "Romans 8:28-29"
    assert "foreknow" in controller.presentation.text


def test_bare_verse_without_a_pending_chapter_stays_ordinary(qapp, data_dir):
    controller = _controller(data_dir)
    before = controller.presentation.reference
    controller.asr._handle_raw(
        _raw(FINAL, "verse sixteen", segment=1, sequence=1))
    assert controller.presentation.reference == before
    assert not any(row.get("autoEligible") is True
                   for row in controller.workspace.retrievalRows)


def test_unanchored_verse_cue_falls_through_to_retrieval(qapp, data_dir):
    """A navigation command that cannot run must not swallow the utterance.

    ``_on_navigation_command`` used to report True unconditionally, so a bare
    "verse sixteen" with no established chapter was consumed as a failed
    navigation and never reached retrieval. It now reports the real result.
    """

    controller = _controller(data_dir)
    before = controller.workspace.lastRequestId

    assert controller._on_navigation_command(
        {"action": "go_to_verse", "value": 16}) is False
    assert controller.workspace.lastRequestId == before

    controller.asr._handle_raw(
        _raw(FINAL, "verse sixteen", segment=1, sequence=1))
    assert controller.workspace.lastRequestId == before + 1
    assert controller.presentation.hasContent is False
    assert controller.presentation.reference == ""


def test_a_successful_navigation_command_is_still_handled(qapp, data_dir):
    """The fall-through must not turn working commands into retrievals."""

    controller = _controller(data_dir)
    assert controller._on_navigation_command(
        {"action": "go_to_reference", "reference": "Exodus 12:3"}) is True
    assert controller.presentation.reference == "Exodus 12:3"
    assert controller.presentation.hasContent is True


# ---------------------------------------------------- I. automatic eligibility


def test_automatic_eligibility_is_still_the_engine_decision(qapp, data_dir):
    controller = _controller(data_dir)
    controller.asr._handle_raw(
        _raw(FINAL, "we will now take the offering", sequence=1))
    assert controller.presentation.reference == ""
    assert controller.presentation.hasContent is False
    for row in controller.workspace.retrievalRows:
        assert row["autoEligible"] is not True


def test_chapter_reference_manual_send_keeps_chapter_reference(qapp, data_dir):
    controller = _controller(data_dir)
    assert controller.searchScriptures("John 3") is True
    row = controller.workspace.retrievalRows[0]
    assert row["reference"] == "John 3"
    assert controller.presentManualRow(row) is True
    assert controller.presentation.reference == "John 3"


# ---------------------------------------- J. semantic identity preservation


def test_existing_reference_identity_is_unchanged():
    assert resolve_reference("John 3:16")["book"] == "John"
    assert resolve_reference("Psalm 23:1")["book"] == "Psalms"
    assert RetrievalEngine().search("John 3:16", path="reference")[
        "candidates"][0]["id"] == "John.3.16"
    assert RetrievalEngine().search("Psalm 23:1", path="reference")[
        "candidates"][0]["book"] == "Psalms"
