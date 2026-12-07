"""Semantic Auto: a real match value, a threshold, and a calm candidate list.

Before this change a semantic or quotation match could never go live in Auto
mode (its eligibility was always "unknown"), the percentage shown for a
semantic match was a ranking value that was 75% for every top match, and every
pause in ordinary talk replaced the candidate list with keyword matches.
"""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from vsl.application.app import AppController
from vsl.application.ui_state import UiState
from vsl.retrieval import semantic
from vsl.retrieval.engine import MATCH_THRESHOLD_DEFAULT, SPOKEN_TOP_K, RetrievalEngine

ROOT = Path(__file__).resolve().parents[1]

PARAPHRASE = ("the bible says trust in the Lord with all your heart "
              "and lean not on your own understanding amen")
ORDINARY = "good morning church it is good to see everyone here today"


@pytest.fixture(scope="module")
def semantic_ready():
    state = semantic.index()
    if state.detail or not state.ensure():
        pytest.skip(f"semantic resources unavailable: {state.reason}")
    return state


def _engine(threshold: float = MATCH_THRESHOLD_DEFAULT) -> RetrievalEngine:
    engine = RetrievalEngine("kjv")
    engine.match_threshold = threshold
    return engine


# ------------------------------------------------------------------ engine


def test_semantic_value_is_the_real_similarity(semantic_ready):
    close = _engine().search(PARAPHRASE, path="semantic")["candidates"][0]
    loose = _engine().search("the Lord is my shepherd and I will not lack anything",
                             path="semantic")["candidates"][0]
    assert close["reference"] == "Proverbs 3:5"
    assert loose["reference"] == "Psalms 23:1"
    for top in (close, loose):
        assert top["confidence"] == pytest.approx(top["evidence"]["similarity"], abs=1e-4)
    # The old value was the fused rank score: exactly 0.75 for every top hit,
    # so two different matches could never show two different percentages.
    assert abs(close["confidence"] - loose["confidence"]) > 0.03


def test_threshold_and_margin_decide_eligibility(semantic_ready):
    sent = _engine(0.70).search(PARAPHRASE, path="semantic")
    assert sent["candidates"][0]["autoEligible"] is True
    assert all(row["autoEligible"] is False for row in sent["candidates"][1:])

    strict = _engine(0.90).search(PARAPHRASE, path="semantic")
    assert strict["candidates"][0]["reference"] == "Proverbs 3:5"
    assert strict["candidates"][0]["autoEligible"] is False


def test_word_for_word_quote_is_eligible(semantic_ready):
    result = _engine().search("in the beginning God created the heaven and the earth",
                              path="spoken")
    top = result["candidates"][0]
    assert result["path"] == "shingle"
    assert top["reference"] == "Genesis 1:1"
    assert top["autoEligible"] is True


def test_a_phrase_several_verses_share_is_never_sent_alone(semantic_ready):
    # Psalm 106:1, 107:1, 118:1, 136:1 and 1 Chronicles 16:34 all say it.
    result = _engine(0.60).search("give thanks unto the Lord for he is good",
                                  path="spoken")
    assert result["ok"] is True
    assert result["candidates"][0]["autoEligible"] is False


def test_spoken_search_has_no_keyword_noise(semantic_ready):
    typed = _engine().search(ORDINARY, path="auto")
    spoken = _engine().search(ORDINARY, path="spoken")
    # A typed search still offers keyword results; speech does not.
    assert typed["ok"] is True and typed["path"] == "text"
    assert spoken["ok"] is False
    assert spoken["candidates"] == []


def test_spoken_search_lists_at_most_five(semantic_ready):
    query = "in the beginning God created the heaven and the earth"
    typed = _engine().search(query, path="auto")
    spoken = _engine().search(query, path="spoken")
    assert len(typed["candidates"]) > SPOKEN_TOP_K
    assert len(spoken["candidates"]) == SPOKEN_TOP_K
    assert ([row["id"] for row in spoken["candidates"]]
            == [row["id"] for row in typed["candidates"][:SPOKEN_TOP_K]])


# -------------------------------------------------------------- live speech


def _final(text: str, segment: int) -> dict:
    return {"type": "final", "text": text, "session_id": "s", "segment_id": segment,
            "sequence": segment, "language": "en-US", "origin": "live",
            "timestamp": time.monotonic()}


def _partial(text: str, segment: int, sequence: int) -> dict:
    return {"type": "partial", "text": text, "session_id": "s", "segment_id": segment,
            "sequence": sequence, "language": "en-US", "origin": "live",
            "timestamp": time.monotonic()}


def _controller(data_dir: Path, *, semantic_mode: str, threshold: int = 70) -> AppController:
    controller = AppController(ROOT, data_dir, open_outputs=False)
    controller.ui.setSemanticMode(semantic_mode)
    controller.ui.setExplicitMode("auto")
    controller.ui.setSemanticThreshold(threshold)
    return controller


def test_semantic_auto_sends_a_clear_paraphrase(qapp, data_dir: Path, semantic_ready):
    controller = _controller(data_dir, semantic_mode="auto")
    controller.asr._handle_raw(_final(PARAPHRASE, 1))
    assert controller.presentation.reference == "Proverbs 3:5"


def test_semantic_manual_lists_but_never_sends(qapp, data_dir: Path, semantic_ready):
    controller = _controller(data_dir, semantic_mode="manual")
    before = controller.presentation.revision
    controller.asr._handle_raw(_final(PARAPHRASE, 1))
    assert controller.presentation.revision == before
    rows = controller.workspace.verseRows
    assert rows[0]["reference"] == "Proverbs 3:5"
    assert len(rows) <= SPOKEN_TOP_K


def test_below_the_threshold_stays_a_candidate(qapp, data_dir: Path, semantic_ready):
    controller = _controller(data_dir, semantic_mode="auto", threshold=90)
    before = controller.presentation.revision
    controller.asr._handle_raw(_final(PARAPHRASE, 1))
    assert controller.presentation.revision == before
    top = controller.workspace.verseRows[0]
    assert top["reference"] == "Proverbs 3:5"
    assert top["autoEligible"] is False


def test_ordinary_talk_keeps_the_last_candidates(qapp, data_dir: Path, semantic_ready):
    controller = _controller(data_dir, semantic_mode="manual")
    controller.asr._handle_raw(_final(PARAPHRASE, 1))
    listed = [row["id"] for row in controller.workspace.verseRows]
    before = controller.presentation.revision

    controller.asr._handle_raw(_final(ORDINARY, 2))
    # No keyword matches replace the list, and nothing goes live.
    assert [row["id"] for row in controller.workspace.verseRows] == listed
    assert controller.presentation.revision == before
    # The kept rows belong to an older request: none may go live on its own.
    kept = controller.workspace.verseRows[0]
    assert controller.workspace.canPresentAutomatically(kept) is False


def test_threshold_setting_is_saved_and_applied(qapp, data_dir: Path):
    controller = AppController(ROOT, data_dir, open_outputs=False)
    assert controller.ui.semanticThreshold == 70
    controller.ui.setSemanticThreshold(80)
    assert controller.workspace.matchThreshold == pytest.approx(0.80)
    reloaded = UiState(preference_path=data_dir / "detection-preferences.json")
    assert reloaded.semanticThreshold == 80


def test_a_spoken_reference_goes_live_on_the_partial(qapp, data_dir: Path):
    """The book is picked up as the words arrive, not at the end of the sentence."""

    controller = _controller(data_dir, semantic_mode="manual")
    controller.presentManualRow(controller.workspace.bibleRowForReference("Psalms 77:8"))
    words = ("let's first of all go to the book of Deuteronomy "
             "chapter seven verse nine").split()
    live_at = None
    for count in range(1, len(words) + 1):
        controller.asr._handle_raw(_partial(" ".join(words[:count]), 2, count))
        if controller.presentation.reference != "Psalms 77:8" and live_at is None:
            live_at = count
            assert controller.presentation.reference == "Deuteronomy 7:9"
    # Live on the very partial that completed the reference, before any final.
    assert live_at == len(words)
