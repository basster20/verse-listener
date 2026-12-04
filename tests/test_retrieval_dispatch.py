"""Retrieval dispatch: first claim wins, suppression rules and emit dedupe."""

from __future__ import annotations

import pytest

from vsl.retrieval.dispatch import (
    CANDIDATE_FLOOR,
    CLAIM_OPEN,
    CLAIM_TAKEN,
    CONFIDENCE_FAST_PATH,
    CONFIDENCE_SEMANTIC,
    DEDUPE_MS,
    EVENT_FAST_PATH,
    EVENT_SEMANTIC,
    EVENT_SHINGLE,
    SHINGLE_MIN_CANDIDATES,
    SOURCE_TEXT,
    DispatchGate,
    EmitDeduplicator,
    path_for_source,
)


def test_dispatch_constants():
    assert (CLAIM_OPEN, CLAIM_TAKEN) == (0xCC, 0x84)
    assert (CONFIDENCE_FAST_PATH, CONFIDENCE_SEMANTIC) == (1.0, 0.9)
    assert DEDUPE_MS == 350
    assert (SHINGLE_MIN_CANDIDATES, CANDIDATE_FLOOR) == (4, 0.62)


def test_source_labels_map_to_paths():
    assert path_for_source(EVENT_FAST_PATH) == "regex"
    assert path_for_source(EVENT_SHINGLE) == "shingle"
    assert path_for_source(EVENT_SEMANTIC) == "semantic"
    assert path_for_source("transcription_verbatim") == "direct"
    assert path_for_source("something-else") == "manual"


def test_direct_reference_claims_first_and_wins():
    gate = DispatchGate()
    gate.begin(1)
    assert gate.claim(1, EVENT_FAST_PATH, "john 3:16") == (True, "")
    assert gate.state(1)["claim"] == CLAIM_TAKEN
    allowed, reason = gate.claim(1, EVENT_SHINGLE, "the lord is my shepherd")
    assert allowed is False
    assert "direct reference" in reason


def test_shingle_and_semantic_may_both_run_in_one_utterance():
    gate = DispatchGate()
    gate.begin(2)
    assert gate.claim(2, EVENT_SHINGLE, "love")[0] is True
    assert gate.claim(2, EVENT_SEMANTIC, "love", now=1.0)[0] is True


def test_semantic_suppresses_an_unchanged_recent_query():
    gate = DispatchGate()
    gate.begin(3)
    assert gate.claim(3, EVENT_SEMANTIC, "grace", now=10.0)[0] is True
    allowed, reason = gate.claim(3, EVENT_SEMANTIC, "grace", now=10.5)
    assert allowed is False
    assert reason == "unchanged query searched recently"
    assert gate.claim(3, EVENT_SEMANTIC, "mercy", now=10.6)[0] is True


def test_semantic_suppresses_when_concurrency_is_saturated():
    gate = DispatchGate(concurrency_limit=1)
    gate.begin(4)
    assert gate.acquire(4) is True
    allowed, reason = gate.claim(4, EVENT_SEMANTIC, "grace")
    assert allowed is False
    assert reason == "concurrency limit is saturated"
    gate.release(4)
    assert gate.claim(4, EVENT_SEMANTIC, "grace")[0] is True


def test_same_verse_emission_is_suppressed():
    gate = DispatchGate()
    gate.begin(5)
    assert gate.note_streamed(5, "John.3.16") == (True, "")
    assert gate.note_streamed(5, "John.3.16") == (False, "emit suppressed: same top verse")
    assert gate.note_streamed(5, "Psalms.23.1") == (True, "")


def test_cross_path_emission_is_suppressed():
    gate = DispatchGate()
    gate.begin(6)
    assert gate.note_emit(6, "shingle", "John.3.16") == (True, "")
    assert gate.note_emit(6, "semantic", "John.3.16") == (
        False, "emit suppressed (cross-path)")
    assert gate.note_emit(6, "semantic", "Psalms.23.1") == (True, "")


def test_unknown_paths_fail_closed():
    gate = DispatchGate()
    gate.begin(7)
    allowed, reason = gate.claim(7, "not-a-path")
    assert allowed is False
    assert "not-a-path" in reason


def test_begin_resets_the_utterance_and_end_forgets_it():
    gate = DispatchGate()
    gate.begin(8)
    gate.claim(8, EVENT_FAST_PATH)
    gate.begin(8)
    assert gate.state(8)["direct"] is False
    gate.end(8)
    assert gate.state(8) == {}


def test_emit_deduplicator_window():
    dedupe = EmitDeduplicator()
    key = EmitDeduplicator.key(emit_id="e1", source=EVENT_SHINGLE, query="love",
                               translation="kjv", book="John", chapter=3, verse=16,
                               count=1)
    assert dedupe.seen(key, now=100.0) is False
    assert dedupe.seen(key, now=100.1) is True
    assert dedupe.seen(key, now=101.0) is False
    dedupe.clear()
    assert dedupe.seen(key, now=101.0) is False


def test_dedupe_key_ignores_nothing_that_matters():
    first = EmitDeduplicator.key(emit_id="e1", source=EVENT_SHINGLE, query="love",
                                 translation="kjv", book="John", chapter=3, verse=16,
                                 count=1)
    second = EmitDeduplicator.key(emit_id="e1", source=EVENT_SHINGLE, query="love",
                                  translation="kjv", book="John", chapter=3, verse=17,
                                  count=1)
    assert first != second


def test_text_source_is_mapped_but_not_a_transcription_event():
    assert path_for_source(SOURCE_TEXT) == "semantic"


def test_a_repeated_shingle_claim_is_not_a_direct_reference():
    gate = DispatchGate()
    gate.begin(9)
    assert gate.claim(9, EVENT_SHINGLE, "love")[0] is True
    # The record-level CAS suppresses the duplicate *emission*; the path itself
    # is still allowed to produce the next candidate of the same utterance.
    assert gate.claim(9, EVENT_SHINGLE, "love")[0] is True
    assert gate.claim(9, EVENT_FAST_PATH, "love")[0] is True
