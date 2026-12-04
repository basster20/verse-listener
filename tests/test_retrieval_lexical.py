"""Text/BM25 retrieval.

Text/BM25 retrieval is implemented locally. These tests pin VSL's deterministic
behaviour.
"""

from __future__ import annotations

import pytest

from vsl.retrieval import lexical
from vsl.retrieval.corpus import corpus


@pytest.fixture(scope="module")
def index():
    return lexical.index_for("kjv")


def test_bm25_constants_are_recorded():
    assert (lexical.K1, lexical.B) == (1.2, 0.75)


def test_index_is_built_once_and_can_be_unloaded():
    first = lexical.index_for("kjv")
    assert lexical.index_for("kjv") is first
    assert first.report()["terms"] > 10_000
    lexical.unload()
    assert lexical.index_for("kjv") is not first
    lexical.unload()


def test_quotation_ranks_the_verse_first(index):
    hits = index.search("for god so loved the world", 10)
    assert hits
    assert corpus().by_row(hits[0]["row"]).id == "John.3.16"


def test_exact_mode_requires_the_contiguous_phrase(index):
    hits = index.search("the lord is my shepherd", 10, mode="exact")
    assert hits
    assert corpus().by_row(hits[0]["row"]).id == "Psalms.23.1"
    assert index.search("shepherd lord my", 10, mode="exact") == []


def test_scores_are_relative_ordered_and_bounded(index):
    hits = index.search("grace and truth", 20)
    assert hits[0]["relative"] == pytest.approx(1.0)
    rows = [hit["relative"] for hit in hits]
    assert rows == sorted(rows, reverse=True)
    assert all(0.0 < hit["confidence"] <= 1.0 for hit in hits)


def test_empty_and_non_scriptural_queries(index):
    assert index.search("") == []
    assert index.search("   ") == []
    assert index.search("qqqzzz", mode="exact") == []
    assert lexical.search("") == []


def test_tokenisation_folds_case_and_punctuation():
    assert lexical.tokens("God's love, 2x!") == ["god", "s", "love", "2x"]
