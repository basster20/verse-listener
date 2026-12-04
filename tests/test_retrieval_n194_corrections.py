"""N-1.9.4 regressions: identity, arbitration, rejection, provenance.

These tests exercise the public engine and the semantic-pack path, not only
isolated helpers. The semantic sweep is skipped only when the semantic pack is
not installed; every other correction is always exercised.
"""

from __future__ import annotations

import re

import pytest

from vsl.retrieval import book_names, book_replacements, semantic, shingle, spoken_variants
from vsl.retrieval.book_names import _vf_matching_entry
from vsl.retrieval.corpus import corpus, corpus_id
from vsl.retrieval.dispatch import DispatchGate
from vsl.retrieval.engine import RetrievalEngine
from vsl.retrieval.mapping import map_candidates
from vsl.retrieval.reference import (
    REFERENCE_AMBIGUOUS,
    REFERENCE_INVALID,
    REFERENCE_ORDINARY,
    REFERENCE_UNSUPPORTED,
    classify_reference,
    parse_reference,
)


# ---------------------------------------------------------------- H-2 / H-3


@pytest.mark.parametrize("query,status", [
    ("4 john 1:1", REFERENCE_INVALID),
    ("1 acts 1:1", REFERENCE_INVALID),
    ("2 psalms 1:1", REFERENCE_INVALID),
    ("Genesis 100:1", REFERENCE_INVALID),
    ("John 99:1", REFERENCE_INVALID),
    ("ecclesiasticus 1:1", REFERENCE_UNSUPPORTED),
    ("tesalonians 1:1", REFERENCE_AMBIGUOUS),
    ("ju 1:1", REFERENCE_AMBIGUOUS),
    ("the job is done", REFERENCE_ORDINARY),
])
def test_reference_status_is_explicit(query, status):
    attempt = classify_reference(query)
    assert attempt.status == status
    assert attempt.reason
    # Invalid chapter/verse attempts retain the parsed request for diagnostics;
    # unsupported and ambiguous forms never resolved to a reference at all.
    if status != REFERENCE_INVALID:
        assert attempt.reference is None


def test_valid_numbered_thessalonians_remain_valid():
    for query, book in (("1 thessalonians 1:1", "1 Thessalonians"),
                        ("2 thessalonians 1:1", "2 Thessalonians")):
        attempt = classify_reference(query)
        assert attempt.status == "valid"
        assert attempt.reference is not None
        assert attempt.reference.book == book


def test_parser_maximum_is_none_but_corpus_resolution_rejects_absent_verse():
    # The reference parser does not validate verse maxima. The corpus
    # layer does: 3:99 is retained by the parser, then rejected explicitly.
    parsed = parse_reference("John 3:99")
    assert parsed is not None and parsed.verse == 99
    attempt = classify_reference("John 3:99")
    assert attempt.status == REFERENCE_INVALID
    assert attempt.reference is not None and attempt.reference.verse == 99
    result = RetrievalEngine().search("John 3:99", path="reference")
    assert result["ok"] is False
    assert result["candidates"] == []
    assert result["referenceStatus"] == REFERENCE_INVALID


@pytest.mark.parametrize("query", [
    "4 john 1:1", "ecclesiasticus 1:1", "tesalonians 1:1", "Genesis 100:1",
])
@pytest.mark.parametrize("path", ["reference", "shingle", "text", "semantic", "auto"])
def test_rejected_and_ambiguous_forms_cannot_fall_through(query, path):
    result = RetrievalEngine().search(query, path=path)
    assert result["ok"] is False, (query, path)
    assert result["candidates"] == [], (query, path)
    assert result["reason"]


def test_ordinary_sermon_text_is_still_allowed():
    result = RetrievalEngine().search("For God so loved the world, that he gave his only begotten Son")
    assert result["ok"] is True
    assert result["candidates"][0]["id"] == "John.3.16"


@pytest.mark.parametrize("query", [
    "the book of ecclesiasticus says something about wisdom",
    "I was reading ecclesiasticus yesterday",
])
def test_ordinary_prose_mentioning_an_unsupported_book_is_not_rejected(query):
    assert classify_reference(query).status == REFERENCE_ORDINARY
    result = RetrievalEngine().search(query)
    assert result["reason"] != "unsupported book 'ecclesiasticus': deuterocanonical book (Sirach), not Ecclesiastes"
    assert result.get("referenceStatus") == REFERENCE_ORDINARY


# ---------------------------------------------------------------------- H-1


@pytest.mark.parametrize("query,expected", [
    ("God demonstrated his love for us at the cross", "Romans.5.8"),
    ("the Lord gives me strength when I am weak", "Isaiah.40.29"),
])
def test_semantic_paraphrase_is_not_suppressed_by_text(query, expected):
    engine = RetrievalEngine()
    engine.gate.begin(11)
    result = engine.search(query, path="auto", utterance=11)
    assert result["ok"] is True
    assert result["path"] == "semantic"
    assert result["candidates"][0]["id"] == expected
    assert result["arbitration"]["arbitration"]["winner"] == "semantic"
    assert result["arbitration"]["semantic"]["ok"] is True
    assert engine.gate.state(11)["semantic_query"] == query


def test_exact_text_resolves_a_tied_shingle_query():
    result = RetrievalEngine().search("Jesus wept")
    assert result["ok"] is True
    assert result["path"] == "text"
    assert result["candidates"][0]["id"] == "John.11.35"
    assert "tied shingle" in result["arbitration"]["arbitration"]["reason"]


def test_unique_shingle_quotation_keeps_priority():
    result = RetrievalEngine().search("put off the old man with his deeds")
    assert result["ok"] is True
    assert result["path"] == "shingle"
    assert result["candidates"][0]["id"] == "Colossians.3.9"


def test_exact_shingle_top_is_not_displaced_by_another_exact_text():
    # Both John 1:14 and 1:17 contain "grace and truth". The shingle
    # top already proves the phrase, so the text tie-break must not replace it.
    result = RetrievalEngine().search("grace and truth")
    assert result["ok"] is True
    assert result["path"] == "shingle"
    assert result["candidates"][0]["id"] == "John.1.14"


def test_exact_text_fallback_when_semantic_misses():
    result = RetrievalEngine().search("God gave his only son because he loved the world")
    assert result["ok"] is True
    assert result["path"] == "text"
    assert result["candidates"][0]["id"] == "John.3.16"
    assert result["arbitration"]["semantic"]["ok"] is False


def test_valid_direct_reference_keeps_fast_path():
    engine = RetrievalEngine()
    engine.gate.begin(12)
    result = engine.search("John 3:16", path="auto", utterance=12)
    assert result["ok"] is True
    assert result["path"] == "reference"
    assert result["candidates"][0]["id"] == "John.3.16"
    assert engine.gate.state(12)["direct"] is True


# ---------------------------------------------------------------------- H-4


def _semantic_pairs() -> list[tuple[str, int]]:
    if semantic.missing_resources():
        pytest.skip("semantic pack not installed")
    index = semantic.index()
    assert index.ensure(), index.reason
    pairs = []
    for row in range(index.rows):
        raw = index.verse_id(row)
        if raw and corpus_id(raw) != raw:
            pairs.append((raw, row))
    return pairs


def test_all_affected_semantic_rows_preserve_identity():
    pairs = _semantic_pairs()
    assert len(pairs) == 2_578
    assert sum(1 for raw, _ in pairs if raw.startswith("Psalm.")) == 2_461
    assert sum(1 for raw, _ in pairs if raw.startswith("Song Of Solomon.")) == 117

    candidates = [{
        "id": raw,
        "semanticId": raw,
        "semanticRow": row,
        "semanticLabel": raw.rsplit(".", 2)[0],
    } for raw, row in pairs]
    rows = map_candidates(candidates, corpus("kjv"), translation="kjv",
                          source="transcription_semantic", path="semantic")
    assert len(rows) == len(pairs)
    store = corpus("kjv")
    for (raw, matrix_row), row in zip(pairs, rows):
        evidence = row["evidence"]
        assert evidence["semanticId"] == raw
        assert evidence["semanticRow"] == matrix_row
        assert evidence["semanticLabel"] == raw.rsplit(".", 2)[0]
        canonical = corpus_id(raw)
        assert evidence["canonicalBookId"] == canonical.rsplit(".", 2)[0]
        assert evidence["corpusVerseId"] == canonical
        assert evidence["presentationId"] == row["id"] == canonical
        assert row["text"] == store.record_for_id(canonical).text
        assert row["row"] == store.record_for_id(canonical).row


@pytest.mark.parametrize("query,canonical_id,raw_id,expected_row,label", [
    ("Psalm 23:1", "Psalms.23.1", "Psalm.23.1", 18_642, "Psalm"),
    ("Song Of Solomon 1:1", "Solomon's Song.1.1", "Song Of Solomon.1.1",
     19_189, "Song Of Solomon"),
])
def test_engine_semantic_result_keeps_semantic_identity(query, canonical_id, raw_id,
                                                         expected_row, label):
    if semantic.missing_resources():
        pytest.skip("semantic pack not installed")
    result = RetrievalEngine().search(query, path="semantic", top_k=2)
    assert result["ok"] is True
    first = result["candidates"][0]
    assert first["id"] == canonical_id
    assert first["row"] != expected_row  # row is the corpus row
    assert first["evidence"]["semanticId"] == raw_id
    assert first["evidence"]["semanticRow"] == expected_row
    assert first["evidence"]["semanticLabel"] == label
    assert first["evidence"]["canonicalBookId"] == canonical_id.rsplit(".", 2)[0]
    assert first["evidence"]["presentationId"] == canonical_id
    assert result["evidence"]["rawQuery"] == query


def test_semantic_candidate_order_is_not_rewritten():
    pairs = _semantic_pairs()
    candidates = [{"id": raw, "semanticId": raw, "semanticRow": row,
                   "semanticLabel": raw.rsplit(".", 2)[0]} for raw, row in pairs]
    rows = map_candidates(candidates, corpus("kjv"), translation="kjv",
                          source="transcription_semantic", path="semantic")
    assert [row["evidence"]["semanticRow"] for row in rows] == [row for _, row in pairs]


# ---------------------------------------------------------------------- M-1


def test_every_vf_citation_is_the_applied_replacement():
    records = [record for record in book_names.provenance_records()
               if record["source_type"] == "catalogue_phrase_rewrite"]
    assert len(records) == 8
    for record in records:
        match = re.search(r"BOOK_REPLACEMENTS\[(\d+)\]", record["source_location"])
        assert match, record["alias"]
        index = int(match.group(1))
        entry = _vf_matching_entry(record["alias"])
        assert entry is not None
        assert entry[0] == index, (record["alias"], entry[0], index)
        pattern_text, replacement = book_replacements.BOOK_REPLACEMENTS[index]
        assert re.search(pattern_text, record["alias"], flags=re.IGNORECASE)
        assert book_names.SEMANTIC_TO_CORPUS.get(replacement, replacement) == record["book"]


def test_leading_the_vf_entries_are_not_cited_for_bare_aliases():
    for alias, expected in (("gospel of john", 1), ("gospel of mark", 3),
                            ("gospel of luke", 5), ("gospel of matthew", 7)):
        assert _vf_matching_entry(alias)[0] == expected


# ---------------------------------------------------------------------- M-2


@pytest.mark.parametrize("query,book", [
    ("judas 1:1", "Jude"),
    ("juan 1:1", "John"),
    ("jean 1:1", "John"),
])
def test_localised_aliases_are_not_reported_as_fuzzy_wp(query, book):
    reference = parse_reference(query)
    assert reference is not None
    assert reference.book == book
    assert reference.alias_provenance == "localised-extension"
    assert not reference.alias_provenance.startswith("catalog:")


def test_vsl_adaptation_provenance_wins_over_localised_overlap():
    reference = parse_reference("habacuc 2:4")
    assert reference is not None
    assert reference.alias_provenance == "adaptation:nigerian-spoken"


# ---------------------------------------------------------------------- M-3


def test_engine_suppresses_duplicate_emission():
    engine = RetrievalEngine()
    engine.gate.begin(21)
    first = engine.search("John 3:16", path="reference", utterance=21)
    second = engine.search("John 3:16", path="reference", utterance=21)
    assert first["ok"] is True
    assert first["emission"]["verseId"] == "John.3.16"
    assert second["ok"] is False
    assert second["reason"] == "emit suppressed: same top verse"


def test_engine_suppresses_the_same_verse_across_paths():
    engine = RetrievalEngine()
    engine.gate.begin(22)
    first = engine.search("put off the old man with his deeds", path="shingle",
                          utterance=22)
    second = engine.search("put off the old man with his deeds", path="text",
                           utterance=22)
    assert first["ok"] is True
    assert second["ok"] is False
    assert second["reason"] == "emit suppressed (cross-path)"


def test_stale_result_cannot_win_after_a_newer_query():
    engine = RetrievalEngine()
    engine.gate.begin(23)
    real = engine._semantic

    def slow_semantic(*args, **kwargs):
        engine.search("John 3:16", path="reference")  # newer query
        return real(*args, **kwargs)

    engine._semantic = slow_semantic
    result = engine.search("God demonstrated his love for us at the cross",
                           path="auto", utterance=23)
    assert result["ok"] is False
    assert result["reason"] == "superseded by a newer query"


# ---------------------------------------------------------------------- M-4


def test_shingle_score_degeneracy_is_explicit():
    report = shingle.index_for("kjv").report()
    assert "matched/total == coverage" in report["scoring"]
    hit = shingle.search("put off the old man with his deeds", limit=1)[0]
    assert hit["score"] == hit["coverage"]


# ---------------------------------------------------------------------- M-5


def test_weak_fuzzy_reference_has_no_fake_certainty():
    result = RetrievalEngine().search("love 1", path="reference")
    assert result["ok"] is True
    first = result["candidates"][0]
    assert first["id"] == "Luke.1.1"
    assert first["confidence"] is None
    assert first["hasConfidence"] is False
    assert result["confidence"] is None
    assert result["autoEligible"] is False
    assert result["evidence"]["matchScore"] == 0.17
    assert result["evidence"]["matchQuality"] == "fuzzy"
    assert "not calibrated" in result["evidence"]["confidenceBasis"]


def test_exact_reference_keeps_fast_path_certainty():
    result = RetrievalEngine().search("John 3:16", path="reference")
    assert result["ok"] is True
    assert result["candidates"][0]["confidence"] == 1.0
    assert result["evidence"]["matchQuality"] == "exact"
    assert result["evidence"]["autoEligible"] is True


def test_fuzzy_book_match_below_certain_band_is_flagged():
    # Mathew resolves through the edit-distance arm at 0.2771, below
    # the existing 0.5 band. It stays a reference result but is not presented
    # as calibrated or auto-eligible evidence.
    result = RetrievalEngine().search("Mathew 5:3", path="reference")
    assert result["ok"] is True
    assert result["candidates"][0]["id"] == "Matthew.5.3"
    assert result["candidates"][0]["confidence"] is None
    assert result["evidence"]["matchScore"] == 0.2771
    assert result["evidence"]["matchQuality"] == "fuzzy"
    assert result["evidence"]["autoEligible"] is False


def test_implemented_text_confidence_is_labelled_uncalibrated():
    result = RetrievalEngine().search("God gave his only son because he loved the world",
                                      path="text")
    assert result["ok"] is True
    evidence = result["candidates"][0]["evidence"]
    assert evidence["scoreKind"] == "bm25-implemented"
    assert evidence["calibrated"] is False
    assert "inferred saturation" in evidence["confidenceBasis"]
