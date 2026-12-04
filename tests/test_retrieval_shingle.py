"""Shingle generation and shingle retrieval.

These tests pin VSL's window generation and ranking behaviour, including the
hashed verse-side index.
"""

from __future__ import annotations

import pytest

from vsl.retrieval import shingle
from vsl.retrieval.corpus import corpus


@pytest.fixture(scope="module")
def index():
    return shingle.index_for("kjv")


def test_window_parameters():
    assert (shingle.SHORT_WINDOW, shingle.SHORT_OVERLAP) == (7, 3)
    assert (shingle.LONG_WINDOW, shingle.LONG_OVERLAP) == (12, 8)
    assert shingle.LONG_THRESHOLD == 12
    assert shingle.TRANSLATION_TAG == " en"


def test_stride_is_four_for_both_windows():
    assert shingle.stride(7, 3) == 4
    assert shingle.stride(12, 8) == 4


def test_short_windows_use_the_configured_stride():
    keys = shingle.windows("abcdefghijkl", 7, 3)
    assert [key.removesuffix(shingle.TRANSLATION_TAG) for key in keys] == [
        "abcdefg", "efghijk",
    ]


def test_windows_carry_the_translation_tag_and_are_deduplicated():
    keys = shingle.windows("abcabcabcabc", 7, 3)
    assert all(key.endswith(" en") for key in keys)
    assert len(keys) == len(set(keys))


def test_only_full_windows_are_generated():
    keys = shingle.windows("abcdefghijklmn", 7, 3)
    assert [key.removesuffix(" en") for key in keys] == ["abcdefg", "efghijk"]


def test_long_window_switches_on_at_twelve_candidates():
    short = shingle.generate("love grace truth peace mercy hope faith")
    assert short["window"] == 7
    assert len(short["shingles"]) < shingle.LONG_THRESHOLD

    long = shingle.generate(" ".join(["love", "grace", "truth", "peace", "mercy",
                                      "hope", "faith", "joy", "peace", "rest",
                                      "light", "life", "word", "way", "truth"]))
    assert long["window"] == 12
    assert len(long["shingles"]) >= 3
    assert all(len(key.removesuffix(" en")) <= 12 for key in long["shingles"])


def test_adaptive_tail_matches_the_configured_expression():
    assert shingle.tail_size(6) == 2
    assert shingle.tail_size(12) == 2
    assert shingle.tail_size(24) == 5
    assert shingle.tail_size(120) == 8


def test_empty_and_short_text_generate_nothing():
    assert shingle.windows("") == []
    assert shingle.windows("   ") == []
    assert shingle.windows("love") == []
    assert shingle.search("") == []


def test_normalisation_keeps_alphanumerics_and_whitespace():
    assert shingle.normalise("God's love, 2x!") == "God s love  2x "


def test_index_is_built_once_and_can_be_unloaded():
    first = shingle.index_for("kjv")
    assert shingle.index_for("kjv") is first
    assert first.report()["windows"] > 900_000
    shingle.unload()
    assert shingle.index_for("kjv") is not first
    shingle.unload()


@pytest.mark.parametrize(
    "query, expected",
    [
        ("the lord is my shepherd i shall not want", "Psalms.23.1"),
        ("for god so loved the world that he gave his only begotten son", "John.3.16"),
        ("lie not one to another seeing that ye have put off the old man", "Colossians.3.9"),
        ("in the beginning god created the heaven and the earth", "Genesis.1.1"),
    ],
)
def test_known_quotations_rank_the_true_verse_first(index, query, expected):
    hits = index.search(query, 10)
    assert hits, query
    assert corpus().by_row(hits[0]["row"]).id == expected


def test_candidates_are_ordered_deduplicated_and_bounded(index):
    hits = index.search("put off the old man with his deeds", 40)
    rows = [hit["row"] for hit in hits]
    assert rows == list(dict.fromkeys(rows))
    scores = [hit["score"] for hit in hits]
    assert scores == sorted(scores, reverse=True)
    assert all(0.0 <= score <= 1.0 for score in scores)
    assert len(hits) <= 40


def test_non_scriptural_text_matches_nothing(index):
    assert index.search("zzz qqq", 10) == []


def test_unknown_translation_is_rejected():
    with pytest.raises(LookupError):
        shingle.index_for("not-a-translation")
