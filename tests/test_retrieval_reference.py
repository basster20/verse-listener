"""Direct reference retrieval: the VSL parser and its tables.

Expectations come from the parser contract (book aliases, fuzzy matching,
normalisation and phrase aliases). Shared acceptance cases live in
``fixtures/retrieval_queries.json``.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from vsl.retrieval.reference import (
    BOOK_EQUIVALENTS,
    parse_reference,
    pattern,
    pattern_names,
    resolve_reference,
)

FIXTURES = Path(__file__).parent / "fixtures" / "retrieval_queries.json"


def _cases(kinds: set[str]) -> list[dict]:
    data = json.loads(FIXTURES.read_text(encoding="utf-8"))
    return [case for case in data["cases"] if case["kind"] in kinds]


def test_seven_lazy_patterns_exist():
    names = pattern_names()
    assert len(names) == 7
    assert len(set(names)) == 7
    for name in names:
        assert pattern(name) is not None


def test_unknown_pattern_name_is_rejected():
    with pytest.raises(KeyError):
        pattern("not-a-pattern")


def test_compiled_patterns_are_cached():
    first = pattern("plain")
    assert pattern("plain") is first


@pytest.mark.parametrize("case", _cases({"exact"}), ids=lambda case: case["query"])
def test_exact_references(case):
    reference = parse_reference(case["query"])
    assert reference is not None
    assert reference.label == case["first"]
    assert reference.score == 1.0


@pytest.mark.parametrize("case", _cases({"numbered", "abbreviated"}), ids=lambda case: case["query"])
def test_numbered_and_abbreviated_references(case):
    reference = parse_reference(case["query"])
    assert reference is not None
    assert reference.label == case["first"]


@pytest.mark.parametrize("case", _cases({"joined"}), ids=lambda case: case["query"])
def test_joined_references(case):
    reference = parse_reference(case["query"])
    assert reference is not None
    assert reference.label == case["first"]


@pytest.mark.parametrize("case", _cases({"misspelled"}), ids=lambda case: case["query"])
def test_misspelled_books_still_resolve(case):
    reference = parse_reference(case["query"])
    assert reference is not None
    assert reference.label == case["first"]
    assert 0.0 < reference.score < 1.0


@pytest.mark.parametrize("case", _cases({"spanish", "french"}), ids=lambda case: case["query"])
def test_chapter_verse_terminology(case):
    reference = parse_reference(case["query"])
    assert reference is not None
    assert reference.book == "John"
    assert (reference.chapter, reference.verse) == (3, 16)


@pytest.mark.parametrize("case", _cases({"voice-command"}), ids=lambda case: case["query"])
def test_voice_reference_forms(case):
    reference = parse_reference(case["query"])
    assert reference is not None
    assert reference.label == case["first"]


def test_range_is_capped_at_two_hundred_verses():
    reference = parse_reference("Psalm 119:1-300")
    assert reference is not None
    # The cap is 200 verses, not "verse 200": 1..200 stays intact.
    assert (reference.chapter, reference.verse, reference.end_verse) == (119, 1, 200)


def test_range_accepts_comma_and_dash():
    assert parse_reference("Psalm 23:1,4").end_verse == 4
    assert parse_reference("Psalm 23:1-4").end_verse == 4


def test_phrase_alias_yields_a_chapter():
    reference = parse_reference("the lord is my shepherd")
    assert reference is not None
    assert reference.book == "Psalms"
    assert reference.chapter == 23


def test_parser_retains_the_requested_verse_without_validating_maxima():
    # The parser checks the book only; validation belongs to the
    # corpus layer, and the requested number must survive parsing for it.
    reference = parse_reference("John 3:99")
    assert reference is not None
    assert (reference.chapter, reference.verse) == (3, 99)


def test_singular_psalm_and_song_of_solomon_books_are_mapped():
    assert BOOK_EQUIVALENTS["Psalm"] == "Psalms"
    assert parse_reference("Song of Solomon 2:1").book == "Solomon's Song"


@pytest.mark.parametrize("case", _cases({"non-scriptural", "empty"}), ids=lambda case: case["query"])
def test_non_scriptural_text_is_not_a_reference(case):
    assert parse_reference(case["query"]) is None


def test_resolve_returns_canonical_display_row():
    row = resolve_reference("Psalm 23:1-2")
    assert row is not None
    assert row["reference"] == "Psalms 23:1-2"
    assert row["text"].startswith("The LORD is my shepherd")
    assert row["book"] == "Psalms"


def test_resolve_rejects_an_explicit_verse_this_corpus_lacks():
    # John 3 has 36 verses. The parser retains 99 for diagnostics, but the
    # resolver must reject it rather than clamp to 36 or 1.
    reference = parse_reference("John 3:99")
    assert reference is not None and reference.verse == 99
    assert resolve_reference("John 3:99") is None


def test_resolve_returns_the_exact_requested_verse():
    row = resolve_reference("John 3:16")
    assert row is not None
    assert row["verse"] == 16
    assert row["reference"] == "John 3:16"


def test_resolve_rejects_unknown_books():
    assert resolve_reference("zzz 3:16") is None
