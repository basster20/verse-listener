"""Corpus alignment: the 31 102-verse KJV and the 31 078-row semantic matrix.

Every expectation below is measured from the semantic pack and the translation
payload, not assumed. The tests skip when either is absent, because a machine
without those resources cannot answer the question.
"""

from __future__ import annotations

import pytest

from vsl.retrieval import alignment, semantic
from vsl.retrieval.corpus import BOOK_EQUIVALENTS, corpus, corpus_id

PACK_PRESENT = not semantic.missing_resources()
TRANSLATIONS = alignment.translations_dir()

pytestmark = pytest.mark.skipif(
    not PACK_PRESENT or TRANSLATIONS is None,
    reason="semantic pack and translation payload are needed",
)


@pytest.fixture(scope="module")
def report():
    return alignment.align(corpus("kjv"))


def test_sizes_and_the_difference_is_the_known_run(report):
    assert report["corpus"]["verses"] == 31_102
    assert report["semantic"]["rows"] == 31_078
    assert report["difference"]["corpus_minus_map"] == 24
    assert report["difference"]["map_minus_corpus"] == 0
    assert [item["id"] for item in report["missing_records"]] == list(
        alignment.KNOWN_EXCLUSIONS)
    assert report["unresolved_records"] == []


def test_the_24_are_a_versification_artefact_not_missing_verses(report):
    """They exist in KJV and NKJV; the shipped NLT text stops short of them."""

    for item in report["missing_records"]:
        assert item["absent_from_translations"] == ["NLT"]
        assert "KJV" in item["present_in_translations"]
        assert "NKJV" in item["present_in_translations"]
    assert report["known_exclusions_match"] is True
    assert report["known_nlt_only_match"] is True


def test_map_rows_are_exactly_the_intersection_of_the_two_embedded_translations(report):
    assert report["difference"]["explained_by_translation_sets"] == "map ids equal NKJV ∩ NLT"
    for name in ("NKJV", "NLT"):
        assert report["translations"][name]["map_is_subset"] is True
        assert report["translations"][name]["map_minus_translation"] == 0


def test_map_text_matches_the_shipped_translation_files(report):
    for name in ("NKJV", "NLT"):
        assert report["text_comparison"][name]["mismatched"] == 0


def test_neither_row_order_nor_original_order_is_canonical(report):
    assert report["semantic"]["duplicate_ids"] == 0
    assert report["semantic"]["original_index_is_permutation"] is True
    assert report["semantic"]["row_order_canonical"] is False
    assert report["semantic"]["original_order_canonical"] is False
    assert report["semantic"]["first_row_id"] == "Numbers.13.4"
    assert report["semantic"]["first_original_id"] == "1 Chronicles.1.1"


def test_book_namespaces_differ_for_exactly_two_books(report):
    assert report["remapped_books"] == ["Psalm", "Song Of Solomon"]
    assert report["remapped_ids"] == 2461 + 117
    for raw, target in BOOK_EQUIVALENTS.items():
        assert corpus_id(f"{raw}.1.1") == f"{target}.1.1"


def test_corpus_lookup_accepts_semantic_book_names():
    store = corpus("kjv")
    assert store.record_for_id("Psalm.23.1") is not None
    assert store.record_for_id("Psalms.23.1") is not None
    assert store.record_for_id("Song Of Solomon.1.1") == store.record_for_id(
        "Solomon's Song.1.1")
    assert store.record_for_id("Psalms.23.1").book == "Psalms"


def test_report_is_machine_readable(tmp_path):
    target = tmp_path / "align.json"
    written = alignment.write_report(target)
    assert target.is_file()
    assert written["semantic"]["rows"] == 31_078
    assert "\"missing_records\"" in target.read_text(encoding="utf-8")
