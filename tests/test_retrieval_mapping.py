"""Corpus and result mapping: canonical ids, display records and resolution."""

from __future__ import annotations

import pytest

from importlib import import_module

from vsl.retrieval.corpus import available_translations, corpus

corpus_module = import_module("vsl.retrieval.corpus")
from vsl.retrieval.mapping import (
    canonical_id,
    display_reference,
    entry_key,
    map_candidates,
    verse_row,
)


@pytest.fixture(scope="module")
def store():
    return corpus("kjv")


def test_report_counts(store):
    report = store.report()
    assert report["translation"] == "kjv"
    assert report["books"] == 66
    assert report["verses"] == 31_102
    assert report["chapters"] == 1_189
    assert report["duplicate_ids"] == 0
    assert report["empty_verses"] == 0


def test_known_verses(store):
    assert store.by_id["Genesis.1.1"].text.startswith("In the beginning God created")
    assert store.by_id["John.3.16"].text.startswith("For God so loved the world")
    assert store.by_id["Psalms.23.1"].text.startswith("The LORD is my shepherd")


def test_records_are_in_canonical_order(store):
    rows = [record.row for record in store.records]
    assert rows == list(range(len(store.records)))
    assert store.records[0].book == "Genesis"
    assert store.records[-1].book == "Revelation"


def test_resolve_keeps_a_verse_on_screen(store):
    assert store.resolve("John", 3, 16).verse == 16
    assert store.resolve("John", 3, 99).verse == 36  # nearest existing verse
    assert store.resolve("John", 3, None).verse == 1
    assert store.resolve("NotABook", 1, 1) is None


def test_passage_joins_a_range(store):
    text = store.passage("Psalms", 23, 1, 2)
    assert "He maketh me to lie down" in text


def test_unknown_translation_is_rejected():
    with pytest.raises(LookupError):
        corpus("not-a-translation")


def test_available_translations_lists_the_bundled_corpus():
    assert "kjv" in available_translations()


def test_corpus_is_parsed_once_and_can_be_unloaded():
    first = corpus_module.load("kjv")
    assert corpus_module.load("kjv") is first
    corpus_module.unload()
    assert corpus_module.load("kjv") is not first


def test_translation_caches_are_bounded_and_keep_kjv():
    from collections import OrderedDict

    from vsl.retrieval.cache import MAX_TRANSLATION_CACHES, cached, remember

    cache: OrderedDict[str, str] = OrderedDict()
    for key in ("kjv", "nkjv", "niv", "nlt", "esv"):
        remember(cache, key, key)
    assert len(cache) == MAX_TRANSLATION_CACHES
    assert list(cache) == ["kjv", "nlt", "esv"]
    # A hit promotes the edition, so the next insertion evicts the LRU entry.
    assert cached(cache, "nlt") == "nlt"
    remember(cache, "nasb", "nasb")
    assert "esv" not in cache and "nlt" in cache
    assert "kjv" in cache


def test_translation_caches_hold_at_most_the_working_set():
    installed = [name for name in ("kjv", "nkjv", "niv", "nlt", "esv")
                 if name in available_translations()]
    if len(installed) < 4:
        pytest.skip("working-set test needs at least four installed editions")
    from vsl.retrieval.cache import MAX_TRANSLATION_CACHES

    corpus_module.unload()
    for name in installed:
        corpus_module.load(name)
    assert len(corpus_module._loaded) <= MAX_TRANSLATION_CACHES
    assert "kjv" in corpus_module._loaded
    assert installed[-1] in corpus_module._loaded


def test_canonical_id_and_display_reference():
    assert canonical_id("John", 3, 16) == "John.3.16"
    assert display_reference("John", 3, 16) == "John 3:16"
    assert display_reference("Psalms", 23, 1, 4) == "Psalms 23:1-4"
    assert display_reference("Psalms", 23, 1, 1) == "Psalms 23:1"


def test_dedupe_key_shape():
    assert entry_key("kjv", "John", 3, 16) == "kjv-John-3-16"


def test_verse_row_is_a_retrieval_row(store):
    row = verse_row(store.by_id["John.3.16"], translation="kjv",
                    source="transcription_shingle", path="shingle",
                    score=1.0, confidence=1.0, rank=1)
    assert row["kind"] == "retrieval"
    assert row["index"] == -1
    assert row["id"] == "John.3.16"
    assert row["reference"] == "John 3:16"
    assert row["hasConfidence"] is True
    assert row["translation"] == "KJV"


def test_map_candidates_accepts_rows_ids_and_triples(store):
    rows = map_candidates(
        [{"row": 0, "score": 1.0}, {"id": "John.3.16", "score": 0.9},
         {"book": "Psalms", "chapter": 23, "verse": 1, "score": 0.8},
         {"id": "Nope.1.1", "score": 0.7}],
        store, translation="kjv", source="transcription_shingle", path="shingle",
    )
    assert [row["id"] for row in rows] == ["Genesis.1.1", "John.3.16", "Psalms.23.1"]
    assert [row["rank"] for row in rows] == [1, 2, 3]


def test_map_candidates_carries_the_range(store):
    rows = map_candidates([{"id": "Psalms.23.1", "score": 1.0}], store,
                          translation="kjv", source="transcription_fast_path",
                          path="reference", end_verse=4)
    assert rows[0]["reference"] == "Psalms 23:1-4"
    assert rows[0]["endVerse"] == 4
