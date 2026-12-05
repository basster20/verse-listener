"""Every Bible book: catalogued aliases, spoken adaptations, and the negatives.

Three layers are tested apart, because they must stay distinguishable:

* the **catalogue** alias table (``book_names``, provenance
  ``catalog:table``/``-phrase``) and the catalogued fuzzy scorer
  (``catalog:fuzzy``);
* the **corpus/semantic** spellings (``Psalm``, ``Song Of Solomon``;
  ``corpus``/``semantic-map``);
* the **VSL adaptation** for Nigerian spoken forms
  (``adaptation:nigerian-spoken``).

A test that only checked "a result came back" would not notice an alias being
silently rewritten to another book, so every case asserts the canonical book,
the chapter, the verse and the resolved corpus row.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from vsl.retrieval import book_names, book_replacements, provenance, reference, spoken_variants
from vsl.retrieval.corpus import corpus, corpus_id
from vsl.retrieval.engine import RetrievalEngine
from vsl.retrieval.mapping import map_candidates
from vsl.retrieval.reference import (
    FUZZY_CERTAIN,
    parse_reference,
    resolve_reference,
)

FIXTURE = Path(__file__).with_name("fixtures") / "semantic_manifest.json"
BOOKS = book_names.books()
NAMES = [book.corpus_name for book in BOOKS]


@pytest.fixture(scope="module")
def store():
    return corpus("kjv")


# ------------------------------------------------------------------ inventory


def test_inventory_covers_the_sixty_six_books_in_canonical_order(store):
    assert len(BOOKS) == 66
    assert [book.order for book in BOOKS] == list(range(1, 67))
    assert NAMES == list(store.books)
    assert sum(1 for book in BOOKS if book.testament == "OT") == 39
    assert sum(1 for book in BOOKS if book.testament == "NT") == 27


def test_every_alias_has_a_category_and_a_provenance():
    payload = book_names.inventory()
    assert payload["ambiguous_alias_keys"] == {}
    assert payload["catalog_table_entries"] == 269
    for book in payload["per_book"]:
        assert book["alias_count"] >= 2, book["canonical_name"]
        for entry in book["aliases"]:
            assert entry["category"] in book_names.CATEGORIES, entry
            assert entry["provenance"], entry


def test_the_catalogued_aliases_are_all_preserved():
    """No catalogued alias may be dropped, renamed or re-pointed."""

    payload = json.loads((Path(book_names.__file__).resolve().parents[3]
                          / "assets" / "bible" / "book_aliases.json").read_text(encoding="utf-8"))
    by_name = {book.corpus_name: book for book in BOOKS}
    for alias, english in payload["aliases"].items():
        expected = book_names.corpus_name(english)
        hit = book_names.resolve(alias)
        assert hit is not None, alias
        assert hit.canonical_id == expected, (alias, hit.canonical_id, expected)
        # The catalogued alias must still be in that book's inventory. A
        # canonical spelling is legitimately reported as ``corpus``, and a
        # permission variant as ``catalog:table``; either way the
        # catalogued entry itself is never dropped.
        assert alias in {entry.alias for entry in by_name[expected].aliases}, alias
        assert hit.provenance in {"corpus", "semantic-map"} or \
            hit.provenance.startswith("catalog:"), (alias, hit.provenance)


def test_semantic_labels_are_not_rewritten():
    """The catalogue map keeps ``Psalm``/``Song Of Solomon``; only lookup adapts."""

    assert book_names.semantic_name("Psalms") == "Psalm"
    assert book_names.semantic_name("Solomon's Song") == "Song Of Solomon"
    assert book_names.corpus_name("Psalm") == "Psalms"
    assert book_names.corpus_name("Song Of Solomon") == "Solomon's Song"
    assert correlation_id_preserved()


def correlation_id_preserved() -> bool:
    mapping = json.loads(FIXTURE.read_text(encoding="utf-8"))["files"]["map"]
    from vsl.retrieval import semantic

    if semantic.missing_resources():
        return True  # nothing to corrupt on a machine without the pack
    parsed = semantic.read_map(semantic.resource_root() / semantic.RESOURCES["map"])
    # Row order and the label text come from the catalogue file, untouched.
    return parsed["rows"][0] == "Numbers.13.4" and parsed["rows"][1] == "1 Samuel.10.12"


# ------------------------------------------------------------- canonical names


@pytest.mark.parametrize("name", NAMES)
def test_every_book_parses_by_canonical_name(name, store):
    reference = parse_reference(f"{name} 1:1")
    assert reference is not None, name
    assert (reference.book, reference.chapter, reference.verse) == (name, 1, 1)
    record = store.record_for_id(f"{name}.1.1")
    assert record is not None, f"{name} 1:1 is missing from the corpus"
    assert reference.canonical_book_id == name


@pytest.mark.parametrize("name", NAMES)
def test_case_and_whitespace_variants(name):
    for query in (f"{name.upper()} 1:1", f"{name.lower()} 1:1",
                  f"  {name}   1:1  ", f"{name.replace(' ', '  ')} 1:1"):
        reference = parse_reference(query)
        assert reference is not None and reference.book == name, query


@pytest.mark.parametrize("name", [name for name in NAMES if name[0] in "123"])
def test_numbered_books_accept_dotted_and_joined_forms(name):
    digit, base = name[0], name[2:]
    for query in (f"{digit}. {base} 1:1", f"{digit}{base} 1:1", f"{digit} {base} 1:1"):
        reference = parse_reference(query)
        assert reference is not None and reference.book == name, query


@pytest.mark.parametrize("name", [name for name in NAMES if " " not in name])
def test_single_word_books_accept_joined_references(name):
    reference = parse_reference(f"{name}1:1")
    assert reference is not None, name
    assert reference.book == name


# ------------------------------------------------------------- every alias


def test_every_inventory_alias_resolves_to_its_own_book():
    failures = []
    for book in BOOKS:
        for entry in book.aliases:
            reference = parse_reference(f"{entry.alias} 1:1")
            if reference is None or reference.book != book.corpus_name:
                failures.append((book.corpus_name, entry.alias,
                                 None if reference is None else reference.book))
    assert failures == []


def test_alias_evidence_is_recorded_on_the_reference():
    reference = parse_reference("Revelations 1:1")
    assert reference is not None
    assert reference.book == "Revelation"
    assert reference.recognised_alias == "revelations"
    assert reference.alias_category == "transcription_variant"
    assert reference.alias_provenance == "catalog:table"
    assert reference.raw_input == "Revelations 1:1"  # never overwritten
    assert reference.canonical_book_id == "Revelation"

    resolved = resolve_reference("Song 2:1")
    assert resolved is not None
    assert (resolved["book"], resolved["chapter"], resolved["verse"]) == (
        "Solomon's Song", 2, 1)
    assert resolved["row"] == corpus("kjv").record_for_id("Solomon's Song.2.1").row
    assert resolved["rawQuery"] == "Song 2:1"
    assert resolved["recognisedAlias"] == "song"


def test_required_alias_cases_resolve_to_canonical_identities():
    cases = {
        "Psalm 23:1": ("Psalms", "Psalms.23.1"),
        "Psalms 23:1": ("Psalms", "Psalms.23.1"),
        "Song 2:1": ("Solomon's Song", "Solomon's Song.2.1"),
        "Song of Solomon 2:1": ("Solomon's Song", "Solomon's Song.2.1"),
        "Canticles 2:1": ("Solomon's Song", "Solomon's Song.2.1"),
        "Revelation 1:1": ("Revelation", "Revelation.1.1"),
        "Revelations 1:1": ("Revelation", "Revelation.1.1"),
    }
    for query, (book, verse_id) in cases.items():
        reference = parse_reference(query)
        assert reference is not None, query
        assert reference.canonical_book_id == book, query
        resolved = resolve_reference(query)
        assert resolved is not None and resolved["book"] == book, query
        assert corpus("kjv").record_for_id(verse_id) is not None, query


# -------------------------------------------------------- spoken adaptations


def test_adaptation_table_is_small_and_traceable():
    payload = spoken_variants.inventory()
    assert payload["variants"] == len(spoken_variants.ADAPTATIONS)
    assert payload["provenance"] == "adaptation:nigerian-spoken"
    for variant, (book, category, basis) in spoken_variants.ADAPTATIONS.items():
        assert book in NAMES, variant
        assert category in spoken_variants.CATEGORIES, variant
        assert basis in {"phonetic", "transliteration", "misnomer"}, variant


@pytest.mark.parametrize("variant", sorted(spoken_variants.ADAPTATIONS))
def test_spoken_variants_resolve_with_their_own_provenance(variant):
    book = spoken_variants.ADAPTATIONS[variant][0]
    reference = parse_reference(f"{variant} 2:4")
    assert reference is not None, variant
    assert reference.book == book
    # The catalogue alias table is authoritative and outranks the VSL adaptation
    # layer (see test_catalogued_recognition_keeps_precedence). One spelling,
    # "abakuk", is catalogued as "Abakuk" as well as declared as an adaptation;
    # that spelling must keep its catalogued provenance, and the adaptation must
    # still name the same book rather than relabel catalogued evidence.
    catalogued = book_names.aliases().get(variant)
    if catalogued is not None:
        assert catalogued.canonical_id == book, variant
        assert reference.alias_provenance == "catalog:table", variant
    else:
        assert reference.alias_provenance == "adaptation:nigerian-spoken", variant
    assert reference.recognised_alias == variant


def test_ambiguous_and_unsupported_variants_stay_unresolved():
    for variant in spoken_variants.NOT_ADAPTED:
        assert parse_reference(f"{variant} 4:16") is None, variant
    assert parse_reference("Ecclesiasticus 1:1") is None
    # The adaptation layer is exact-match only: a truncated spoken form is not
    # expanded by it. (The catalogue scorer is prefix-based by design and may
    # still recognise ``Abak``; that is catalogued behaviour, preserved.)
    assert spoken_variants.resolve("Abak") is None
    assert spoken_variants.resolve("Felipi") is None


def test_catalogued_recognition_keeps_precedence():
    """A confident catalogued match must not be re-labelled by the adaptation."""

    reference = parse_reference("Habakkuk 2:4")
    assert reference is not None
    assert reference.alias_provenance == "corpus"
    guess = parse_reference("Jhon 3:16")  # catalogue edit-distance match
    assert guess is not None and guess.book == "John"
    assert guess.alias_provenance == "catalog:fuzzy"
    assert guess.score < FUZZY_CERTAIN


# ---------------------------------------------------------------- negatives


NEGATIVE_PHRASES = [
    "the job is done",
    "mark my words",
    "acts of kindness",
    "the numbers game",
    "a song of praise",
    "grace and truth",
    "let us pray",
    "the book of life",
    "judge not",
    "the quick brown fox",
    "zzz qqq",
    "  ",
]

NEGATIVE_REFERENCES = [
    "ecclesiasticus 1:1",
    "4 john 1:1",
    "1 acts 1:1",
    "2 psalms 1:1",
    "revalation 1:1",
    "pslam 23:1",
    "ju 1:1",     # Judges/Jude tie: ambiguous, not a guess
    "ma 5:1",     # Matthew/Mark tie
]


@pytest.mark.parametrize("query", NEGATIVE_PHRASES)
def test_ordinary_speech_is_not_a_reference(query):
    assert parse_reference(query) is None


@pytest.mark.parametrize("query", NEGATIVE_REFERENCES)
def test_unsafe_or_ambiguous_forms_are_refused(query):
    assert parse_reference(query) is None


def test_false_positive_rate_on_the_negative_corpus():
    accepted = [query for query in NEGATIVE_PHRASES + NEGATIVE_REFERENCES
                if parse_reference(query) is not None]
    rate = len(accepted) / len(NEGATIVE_PHRASES + NEGATIVE_REFERENCES)
    assert rate == 0.0, accepted


# ------------------------------------------------------------- cross-engine


def test_alias_resolution_reaches_the_corpus_and_the_display_row(store):
    assert store.resolve("Psalm", 23, 1).id == "Psalms.23.1"
    assert store.resolve("Canticles", 2, 1).id == "Solomon's Song.2.1"
    assert store.chapters("Psalm") == store.chapters("Psalms")
    rows = map_candidates([{"book": "Revelations", "chapter": 1, "verse": 1}], store,
                          translation="kjv", source="x", path="text")
    assert rows and rows[0]["id"] == "Revelation.1.1"


def test_semantic_identifiers_survive_the_alias_layer():
    """The map's own namespace is still addressable, unchanged."""

    if __import__("vsl.retrieval.semantic", fromlist=["x"]).missing_resources():
        pytest.skip("semantic pack not installed")
    assert corpus_id("Psalm.23.1") == "Psalms.23.1"
    assert corpus_id("Song Of Solomon.2.1") == "Solomon's Song.2.1"
    assert corpus_id("Numbers.13.4") == "Numbers.13.4"


def test_engine_uses_the_reference_path_for_an_alias_query():
    engine = RetrievalEngine()
    result = engine.search("Canticles 2:1")
    assert result["ok"] is True
    assert result["path"] == "reference"
    assert result["source"] == "transcription_fast_path"
    assert result["candidates"][0]["id"] == "Solomon's Song.2.1"
    assert result["evidence"]["recognisedAlias"] == "Canticles"
    assert result["evidence"]["canonicalBook"] == "Solomon's Song"
    assert result["query"] == "Canticles 2:1"


def test_the_alias_layer_does_not_disturb_the_quotation_paths():
    """Shingle/text dispatch must behave as before the alias layer existed."""

    engine = RetrievalEngine()
    quotation = engine.search("put off the old man with his deeds")
    assert quotation["path"] == "shingle"
    assert quotation["candidates"][0]["id"]
    misspelt = engine.search("the lord is my shephard")
    assert misspelt["path"] in {"shingle", "text", "semantic"}
    assert misspelt["candidates"][0]["id"] == "Psalms.23.1"
    # An alias query still takes the reference fast path afterwards.
    assert engine.search("Revelations 1:1")["path"] == "reference"


def test_engine_reports_an_adaptation_as_an_adaptation():
    # "Matíu"-style forms are adaptation-only (not in the alias catalogue).
    result = RetrievalEngine().search("Matiu 5:1")
    assert result["ok"] is True
    assert result["candidates"][0]["id"] == "Matthew.5.1"
    assert result["evidence"]["aliasProvenance"] == "adaptation:nigerian-spoken"

    # The one spellings the catalogue shares with the adaptations keep the
    # catalogued provenance; the book is unchanged.
    catalogued = RetrievalEngine().search("Abakuk 2:4")
    assert catalogued["ok"] is True
    assert catalogued["candidates"][0]["id"] == "Habakkuk.2.4"
    assert catalogued["evidence"]["aliasProvenance"] == "catalog:table"


# ----------------------------------------------------------- provenance audit

def test_dead_ambiguous_constant_is_removed():
    assert not hasattr(book_names, "AMBIGUOUS_IN_ENGLISH")


def test_provenance_audit_names_every_registered_spoken_variant():
    audit = book_names.markdown_provenance_audit()
    for variant in spoken_variants.ADAPTATIONS:
        assert f"`{variant}`" in audit, variant


def test_provenance_audit_covers_all_sixty_six_books():
    audit = book_names.markdown_provenance_audit()
    assert audit.count("| ") >= 66


def test_catalogued_aliases_remain_accepted():
    # Guard: the audit must not be the only thing preserving catalogued behaviour.
    for book in book_names.books():
        for entry in book.aliases:
            if entry.provenance.startswith("catalogued:"):
                ref = parse_reference(f"{entry.alias} 1:1")
                assert ref is not None, (book.corpus_name, entry.alias)
                assert ref.canonical_book_id == book.corpus_name


# ----------------------------------------------------------- N-1.9.2 provenance


def test_every_catalogued_alias_has_a_provenance_record():
    records = book_names.provenance_records()
    assert len(records) == book_names.inventory()["aliases"]
    aliases_in_records = {r["alias"] for r in records}
    for book in book_names.books():
        for entry in book.aliases:
            assert entry.alias in aliases_in_records, entry.alias


def test_every_provenance_record_has_valid_evidence_classification():
    valid = set(book_names.EVIDENCE_STATUSES)
    for record in book_names.provenance_records():
        assert record["evidence_status"] in valid, record["alias"]
    for record in spoken_variants.provenance_records():
        assert record["evidence_status"] in valid, record["variant"]


def test_directly_catalogued_records_have_concrete_source_references():
    vague = {"not recorded", "unknown source", "tbd"}
    for record in book_names.provenance_records():
        if record["evidence_status"] == "Catalogued":
            assert record["source_location"], record["alias"]
            for v in vague:
                assert v.lower() not in record["source_location"].lower(), record["alias"]


def test_unresolved_records_are_not_falsely_marked_catalogued():
    # spoken variants are VSL-only, never directly catalogued
    for record in spoken_variants.provenance_records():
        assert record["evidence_status"] != "Catalogued"
    # rejected forms must not appear as catalogued aliases
    records = {book_names.normalise(r["alias"]): r
               for r in book_names.provenance_records()}
    for form in book_names.inventory()["rejected_variants"]:
        rec = records.get(book_names.normalise(form))
        if rec is not None:
            assert rec["evidence_status"] != "Catalogued"


def test_every_vsl_adaptation_listed_separately():
    audit = book_names.markdown_provenance_audit()
    for variant in spoken_variants.ADAPTATIONS:
        assert f"`{variant}`" in audit
    assert "VSL-only" in audit


def test_provenance_report_is_deterministic():
    a = book_names.markdown_provenance_audit()
    b = book_names.markdown_provenance_audit()
    assert a == b


def test_spoken_variants_provenance_records_count():
    assert len(spoken_variants.provenance_records()) == len(spoken_variants.ADAPTATIONS)
    assert len(spoken_variants.provenance_records()) == 23


def test_provenance_records_use_one_canonical_schema():
    for module in (book_names, spoken_variants):
        for record in module.provenance_records():
            assert tuple(record) == provenance.PROVENANCE_FIELDS, record["alias"]
            assert record["evidence_status"] in provenance.EVIDENCE_STATUSES
            assert isinstance(record["is_direct_evidence"], bool)
            assert isinstance(record["provenance_confidence"], float)
    # 310 catalogued/established records plus the N-1.12.4 explicit
    # "Songs of Solomon" traditional alias for the same canonical book.
    assert len(book_names.provenance_records()) == 311


def test_no_synonymous_provenance_accessors_remain():
    removed = (
        "alias_provenance_records",
        "provenance_audit_records",
        "evidence_records",
        "alias_evidence_records",
        "alias_provenance",
        "adaptation_provenance",
        "PROVENANCE_RECORDS",
        "VALID_EVIDENCE_STATUSES",
        "VALID_CLASSIFICATIONS",
    )
    for module in (book_names, spoken_variants):
        for name in removed:
            assert not hasattr(module, name), (module.__name__, name)


def test_vf_replacements_have_one_authoritative_copy():
    assert reference.BOOK_REPLACEMENTS is book_replacements.BOOK_REPLACEMENTS
    assert book_names.book_replacements.BOOK_REPLACEMENTS is book_replacements.BOOK_REPLACEMENTS
    assert len(book_replacements.BOOK_REPLACEMENTS) == 16
    vf_records = [r for r in book_names.provenance_records()
                  if r["source_type"] == "catalogue_phrase_rewrite"]
    assert vf_records
    for record in vf_records:
        assert "book_replacements.BOOK_REPLACEMENTS[" in record["source_location"]
