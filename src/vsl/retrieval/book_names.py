"""Bible book identities and alias resolution for every retrieval path.

A speaker may name a book in several ways and still mean one book. This module
keeps those two things apart:

* the **alias** that was actually said — ``Psalm``, ``Song``, ``Canticles``,
  ``Revelations``, ``1st John``, ``Solomon's Song``;
* the **canonical book** the corpus stores — ``Psalms``, ``Solomon's Song``,
  ``Revelation``, ``1 John``.

Nothing here rewrites a query. :func:`resolve` returns both the recognised alias
and the canonical identity, so callers can keep the words the speaker used while
looking verses up by the canonical name.

Evidence and provenance
-----------------------
``catalog:table``
    The VSL alias catalogue stored in
    ``assets/bible/book_aliases.json``. Those aliases are **preserved**, never
    regenerated.
``catalog:phrase``
    A phrase rewrite applied before alias lookup (``canticles``,
    ``apocalypse``, ``book of psalms``, ``gospel of X``, ``epistle to the …``).
    The authoritative list is :data:`vsl.retrieval.book_replacements.BOOK_REPLACEMENTS`,
    applied by :mod:`vsl.retrieval.reference`; this module cites that same tuple
    rather than keeping a copy.
``corpus``
    A book name this project's KJV corpus uses (``Psalms``,
    ``Solomon's Song``).
``semantic-map``
    A book name the semantic matrix uses (``Psalm``, ``Song Of Solomon``) — see
    :mod:`vsl.retrieval.alignment`.
``external-convention``
    A standard English name outside the catalogue (``song of songs``,
    ``revelation of john``). Clear and unambiguous, but not catalogue evidence.
``inferred``
    Introduced here for a spoken form that is mechanically clear (``one john``
    for ``1 John``). Not catalogued behaviour.

Deliberately **not** aliases: ``ecclesiastic``/``ecclesiasticus`` (a different,
deuterocanonical book), ``4 john`` (no fourth epistle), ``1 acts``, and
misspellings such as ``revalation``. They are recorded in :data:`REJECTED` with
the reason, so a future change has to argue with the record rather than repeat
the mistake.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from . import book_replacements
from .provenance import EVIDENCE_STATUSES, provenance_record

#: Alias categories. ``canonical`` is the book's own name; the rest describe how
#: an alternative name departs from it.
CATEGORIES = (
    "canonical",
    "traditional",
    "abbreviation",
    "singular_plural",
    "spoken_variant",
    "transcription_variant",
    "numbered_variant",
    "verified_historical_name",
    "inferred",
)

#: The evidence-status vocabulary and the record schema live once, in
#: :mod:`vsl.retrieval.provenance`; ``EVIDENCE_STATUSES`` is re-exported here so
#: the inventory and the tests read the same tuple.

#: The 66 books, in canonical order, with their testament.
CANONICAL_BOOKS: tuple[tuple[str, str], ...] = (
    ("Genesis", "OT"), ("Exodus", "OT"), ("Leviticus", "OT"), ("Numbers", "OT"),
    ("Deuteronomy", "OT"), ("Joshua", "OT"), ("Judges", "OT"), ("Ruth", "OT"),
    ("1 Samuel", "OT"), ("2 Samuel", "OT"), ("1 Kings", "OT"), ("2 Kings", "OT"),
    ("1 Chronicles", "OT"), ("2 Chronicles", "OT"), ("Ezra", "OT"),
    ("Nehemiah", "OT"), ("Esther", "OT"), ("Job", "OT"), ("Psalms", "OT"),
    ("Proverbs", "OT"), ("Ecclesiastes", "OT"), ("Solomon's Song", "OT"),
    ("Isaiah", "OT"), ("Jeremiah", "OT"), ("Lamentations", "OT"),
    ("Ezekiel", "OT"), ("Daniel", "OT"), ("Hosea", "OT"), ("Joel", "OT"),
    ("Amos", "OT"), ("Obadiah", "OT"), ("Jonah", "OT"), ("Micah", "OT"),
    ("Nahum", "OT"), ("Habakkuk", "OT"), ("Zephaniah", "OT"), ("Haggai", "OT"),
    ("Zechariah", "OT"), ("Malachi", "OT"),
    ("Matthew", "NT"), ("Mark", "NT"), ("Luke", "NT"), ("John", "NT"),
    ("Acts", "NT"), ("Romans", "NT"), ("1 Corinthians", "NT"),
    ("2 Corinthians", "NT"), ("Galatians", "NT"), ("Ephesians", "NT"),
    ("Philippians", "NT"), ("Colossians", "NT"), ("1 Thessalonians", "NT"),
    ("2 Thessalonians", "NT"), ("1 Timothy", "NT"), ("2 Timothy", "NT"),
    ("Titus", "NT"), ("Philemon", "NT"), ("Hebrews", "NT"), ("James", "NT"),
    ("1 Peter", "NT"), ("2 Peter", "NT"), ("1 John", "NT"), ("2 John", "NT"),
    ("3 John", "NT"), ("Jude", "NT"), ("Revelation", "NT"),
)

#: Corpus name -> the name the semantic map uses. Only two books
#: differ; the alignment report measures exactly these two.
CORPUS_TO_SEMANTIC = {
    "Psalms": "Psalm",
    "Solomon's Song": "Song Of Solomon",
}

#: The inverse, plus the catalogue's alternative spellings.
SEMANTIC_TO_CORPUS = {
    "Psalm": "Psalms",
    "Psalms": "Psalms",
    "Song Of Solomon": "Solomon's Song",
    "Song of Solomon": "Solomon's Song",
    "Canticles": "Solomon's Song",
}

#: Aliases added to the catalogue. Each entry is
#: ``(alias, category, provenance)``; the catalogue aliases are loaded
#: separately and are never rewritten.
EXTRA_ALIASES: dict[str, tuple[tuple[str, str, str], ...]] = {
    "Psalms": (
        ("book of psalms", "traditional", "catalog:phrase"),
        ("book of psalm", "traditional", "catalog:phrase"),
        ("psalter", "verified_historical_name", "external-convention"),
    ),
    "Solomon's Song": (
        ("solomons song", "canonical", "corpus"),
        ("songs of solomon", "traditional", "external-convention"),
        ("song of songs", "traditional", "external-convention"),
        ("canticles", "traditional", "catalog:phrase"),
        ("canticle of canticles", "traditional", "external-convention"),
    ),
    "Revelation": (
        ("apocalypse", "traditional", "catalog:phrase"),
        ("apocalypse of john", "traditional", "external-convention"),
        ("revelation of john", "traditional", "external-convention"),
    ),
    "Acts": (
        ("acts of the apostles", "traditional", "external-convention"),
    ),
    "Matthew": (("gospel of matthew", "traditional", "catalog:phrase"),),
    "Mark": (("gospel of mark", "traditional", "catalog:phrase"),),
    "Luke": (("gospel of luke", "traditional", "catalog:phrase"),),
    "John": (("gospel of john", "traditional", "catalog:phrase"),),
}

#: Spoken forms of the numbered books: "one John" is what a transcriber writes
#: when the speaker says "1 John". Mechanically unambiguous once a chapter
#: follows, and marked ``inferred`` because the catalogue does not carry them.
_SPOKEN_NUMBERS = {"1": "one", "2": "two", "3": "three"}
for _book, _testament in CANONICAL_BOOKS:
    if _book[0] in _SPOKEN_NUMBERS and _book[1] == " ":
        _base = _book[2:]
        EXTRA_ALIASES.setdefault(_book, ())
        EXTRA_ALIASES[_book] += (
            (f"{_SPOKEN_NUMBERS[_book[0]]} {_base.lower()}", "spoken_variant", "inferred"),
        )

#: Ordinal + Sam forms the catalogue does not spell out. The full
#: ``ordinal + samuel`` forms are already covered by the catalogue or the
#: corpus name; only the short forms need adding. A bare ``sam``/``samuel`` is
#: deliberately **not** an alias here, because that would turn any mention of
#: Samuel into a book selection. :func:`samuel_psalms` applies the agreed
#: fallback only inside a Bible-reference frame.
for _book, _ordinals in (("1 Samuel", ("first", "1st", "one", "1")),
                         ("2 Samuel", ("second", "2nd", "two", "2"))):
    EXTRA_ALIASES.setdefault(_book, ())
    for _ordinal in _ordinals:
        EXTRA_ALIASES[_book] += (
            (f"{_ordinal} sam", "numbered_variant", "inferred"),
        )

#: Names that must not become aliases, with the reason kept next to them.
REJECTED: dict[str, str] = {
    "ecclesiasticus": "deuterocanonical book (Sirach), not Ecclesiastes",
    "4 john": "John has three epistles; there is no fourth",
    "1 acts": "Acts has no numbered edition",
    "1 romans": "Romans has no numbered edition",
    "revalation": "misspelling; the catalogue carries 'revelation'/'revelations'",
    "pslam": "misspelling; the catalogue carries 'psalm'/'psalms'",
}

#: ``judas`` is the Spanish form of Jude and still arrives through the localised
#: table in :mod:`vsl.retrieval.reference`; it is not offered as an English
#: alias. The constant that used to hold this note (``AMBIGUOUS_IN_ENGLISH``)
#: had no references and was removed; the note is kept here in prose.

#: Catalogue aliases that are neither canonical, numbered, nor abbreviations.
_CATEGORY_OVERRIDES = {
    "song": "spoken_variant",
    "song of solomon": "traditional",
    "revelations": "transcription_variant",
    "roman": "singular_plural",
}

_NUMBER_PREFIX = re.compile(
    r"^(?:[123]\s|[123]st\s|[123]nd\s|[123]rd\s|i{1,3}\s|first\s|second\s|third\s)"
)


@dataclass(frozen=True)
class BookAlias:
    alias: str
    category: str
    provenance: str


@dataclass(frozen=True)
class BookIdentity:
    order: int
    testament: str
    corpus_name: str
    semantic_name: str
    aliases: tuple[BookAlias, ...] = ()

    @property
    def id(self) -> str:
        return self.corpus_name

    @property
    def name(self) -> str:
        return self.corpus_name


@dataclass(frozen=True)
class Resolution:
    """What a book name resolved to, keeping the alias and the identity apart."""

    canonical_id: str
    canonical_name: str
    semantic_name: str
    alias: str
    category: str
    provenance: str
    score: float = 1.0
    ambiguous_with: tuple[str, ...] = field(default_factory=tuple)

    @property
    def ambiguous(self) -> bool:
        return bool(self.ambiguous_with)


def normalise(text: str) -> str:
    """Lower-case, strip accents and collapse whitespace."""

    import unicodedata

    folded = unicodedata.normalize("NFD", str(text or ""))
    folded = "".join(char for char in folded if not unicodedata.combining(char))
    return re.sub(r"\s+", " ", folded.lower()).strip()


# --------------------------------------------------------------------- tables

_built: tuple[tuple[BookIdentity, ...], dict[str, Resolution]] | None = None


def _classify(alias: str, canonical: str) -> str:
    key, canonical_key = normalise(alias), normalise(canonical)
    if key in _CATEGORY_OVERRIDES:
        return _CATEGORY_OVERRIDES[key]
    if key == canonical_key:
        return "canonical"
    if _NUMBER_PREFIX.match(key):
        return "numbered_variant"
    if len(key) > 2 and key.rstrip("s") == canonical_key.rstrip("s"):
        return "singular_plural"
    if key.replace(" ", "").isdigit():
        return "numbered_variant"
    if len(key.replace(" ", "")) <= 4:
        return "abbreviation"
    return "spoken_variant"


def _catalog_table_size() -> int:
    """How many aliases the catalogue holds, before de-duplication."""

    return len(_book_aliases_payload()["aliases"])


@lru_cache(maxsize=1)
def _book_aliases_payload() -> dict:
    """The VSL alias catalogue, loaded once (read-only)."""

    import json

    frozen = getattr(sys, "_MEIPASS", "")
    root = Path(frozen) if frozen else Path(__file__).resolve().parents[3]
    path = root / "assets" / "bible" / "book_aliases.json"
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def _vf_matching_entry(alias: str) -> tuple[int, str, str] | None:
    """The authoritative ``VF`` replacement this alias traces to, if any.

    Reads :data:`vsl.retrieval.book_replacements.BOOK_REPLACEMENTS` directly,
    so the audit can never cite a phrase the parser does not apply.
    """

    import re

    needle = normalise(alias)
    # Ask the authoritative regexes whether they would rewrite this alias. The
    # old token-subset test matched the optional leading-``the`` entry first,
    # so ``gospel of john`` cited entry 0 although the parser applies entry 1.
    for index, (pattern_text, replacement) in enumerate(book_replacements.BOOK_REPLACEMENTS):
        try:
            if re.search(pattern_text, needle, flags=re.IGNORECASE):
                return index, pattern_text, replacement
        except re.error:
            continue
    return None


def _make_provenance_record(alias, category, provenance, book, semantic_name,
                            order, testament) -> dict:
    """Build one alias-level provenance record (N-1.9.2)."""

    alias_key = normalise(alias)
    payload = _book_aliases_payload()
    catalogue_source = payload.get("source", "VSL book alias catalogue")

    if provenance == "catalog:table":
        english = payload["aliases"].get(alias)
        if english is None:
            for key, value in payload["aliases"].items():
                if normalise(key) == alias_key:
                    english = value
                    break
        source_location = (
            f'assets/bible/book_aliases.json: aliases["{alias}"] = {english!r} '
            f'(catalogue source: {catalogue_source})'
        )
        status_phrase = "Catalogued"
        source_type = "catalogued_alias_table"
        evidence_method = "catalogued alias table exported to assets/bible/book_aliases.json"
        confidence = 1.0
        direct = True
    elif provenance == "catalog:phrase":
        entry = _vf_matching_entry(alias)
        if entry is not None:
            index, pattern_text, replacement = entry
            source_location = (
                f'book_replacements.BOOK_REPLACEMENTS[{index}] = ({pattern_text!r}, {replacement!r}) '
                f'applied by reference.normalise_reference_text '
                f'(catalogued phrase rewrite; catalogue: {catalogue_source})'
            )
        else:
            source_location = (
                f'book_replacements.BOOK_REPLACEMENTS (catalogued phrase rewrite; catalogue: {catalogue_source})'
            )
        status_phrase = "Catalogued"
        source_type = "catalogue_phrase_rewrite"
        evidence_method = (
            f"catalogued book replacement "
            f"({len(book_replacements.BOOK_REPLACEMENTS)} replacements)")
        confidence = 1.0
        direct = True
    elif provenance == "corpus":
        source_location = (
            f'book_names.CANONICAL_BOOKS[{order - 1}] = ({book!r}, {testament!r}) '
            f'(project corpus book identity)'
        )
        status_phrase = "Inferred from implementation evidence"
        source_type = "corpus_canonical_name"
        evidence_method = "project corpus canonical book name (not a catalogued alias)"
        confidence = 0.8
        direct = False
    elif provenance == "semantic-map":
        source_location = (
            f'book_names.CORPUS_TO_SEMANTIC[{book!r}] = {semantic_name!r} '
            f'(and SEMANTIC_TO_CORPUS reverse; semantic-matrix label)'
        )
        status_phrase = "Directly observed"
        source_type = "semantic_matrix_label"
        evidence_method = "semantic-matrix book label (alignment module)"
        confidence = 1.0
        direct = True
    elif provenance == "external-convention":
        source_location = (
            f'book_names.EXTRA_ALIASES[{book!r}] entry ({alias!r}, {category!r}, "external-convention") '
            f'(standard English name outside the catalogue)'
        )
        status_phrase = "Inferred from implementation evidence"
        source_type = "external_convention"
        evidence_method = "standard English convention (not catalogue evidence)"
        confidence = 0.6
        direct = False
    elif provenance == "inferred":
        source_location = (
            f'book_names.EXTRA_ALIASES[{book!r}] generated by _SPOKEN_NUMBERS loop '
            f'({alias!r}, "inferred")'
        )
        status_phrase = "Inferred from implementation evidence"
        source_type = "inferred_spoken_number"
        evidence_method = "mechanical spoken-number expansion (not catalogued behaviour)"
        confidence = 0.7
        direct = False
    else:
        source_location = f'book_names.EXTRA_ALIASES[{book!r}] entry ({alias!r}, {category!r}, {provenance!r})'
        status_phrase = "Unresolved"
        source_type = "unresolved"
        evidence_method = "unresolved"
        confidence = 0.0
        direct = False

    return provenance_record(
        alias=alias,
        book=book,
        semantic_label=semantic_name,
        source_type=source_type,
        source_location=source_location,
        evidence_method=evidence_method,
        provenance_confidence=confidence,
        evidence_status=status_phrase,
        is_direct_evidence=direct,
    )


def _book_provenance_records(identity: BookIdentity) -> list[dict]:
    """Provenance records for one book's aliases, in inventory order."""

    return [_make_provenance_record(
                entry.alias, entry.category, entry.provenance,
                identity.corpus_name, identity.semantic_name,
                identity.order, identity.testament)
            for entry in identity.aliases]


def provenance_records() -> list[dict]:
    """Alias-level provenance records for every alias in the 66-book inventory."""

    return [record for identity in books()
            for record in _book_provenance_records(identity)]


def _catalogued_aliases() -> dict[str, list[BookAlias]]:
    """The catalogue aliases, grouped by their corpus book."""

    payload = _book_aliases_payload()
    grouped: dict[str, list[BookAlias]] = {}
    for alias, english in payload["aliases"].items():
        corpus_name = SEMANTIC_TO_CORPUS.get(english, english)
        grouped.setdefault(corpus_name, []).append(
            BookAlias(alias, _classify(alias, corpus_name), "catalog:table"))
    return grouped


def _build() -> tuple[tuple[BookIdentity, ...], dict[str, Resolution]]:
    global _built
    if _built is not None:
        return _built
    catalogued = _catalogued_aliases()
    books: list[BookIdentity] = []
    index: dict[str, list[tuple[BookIdentity, BookAlias]]] = {}
    for order, (name, testament) in enumerate(CANONICAL_BOOKS, start=1):
        aliases: list[BookAlias] = [BookAlias(name.lower(), "canonical", "corpus")]
        seen = {normalise(name)}
        for entry in catalogued.get(name, ()):  # catalogue first, in table order
            key = normalise(entry.alias)
            if key in seen:
                continue
            seen.add(key)
            aliases.append(entry)
        for alias, category, provenance in EXTRA_ALIASES.get(name, ()):
            key = normalise(alias)
            if key in seen:
                # A catalogue alias or the canonical name always wins.
                continue
            seen.add(key)
            aliases.append(BookAlias(alias, category, provenance))
        identity = BookIdentity(order, testament, name,
                                CORPUS_TO_SEMANTIC.get(name, name), tuple(aliases))
        books.append(identity)
        for entry in aliases:
            index.setdefault(normalise(entry.alias), []).append((identity, entry))

    resolutions: dict[str, Resolution] = {}
    for key, owners in index.items():
        identity, entry = owners[0]
        resolutions[key] = Resolution(
            canonical_id=identity.corpus_name,
            canonical_name=identity.corpus_name,
            semantic_name=identity.semantic_name,
            alias=entry.alias,
            category=entry.category,
            provenance=entry.provenance,
            score=1.0,
            ambiguous_with=tuple(sorted({other.corpus_name for other, _ in owners[1:]})),
        )
    _built = (tuple(books), resolutions)
    return _built


def books() -> tuple[BookIdentity, ...]:
    """The 66 book identities with their aliases, in canonical order."""

    return _build()[0]


def aliases() -> dict[str, Resolution]:
    """Normalised alias -> resolution (ambiguous entries keep their rivals)."""

    return dict(_build()[1])


def _periodless(text: str) -> str:
    """``1. samuel`` / ``1.samuel`` -> ``1 samuel``."""

    return re.sub(r"(?<=\d)\.(?=\s|[a-z]|$)", "", str(text or ""), flags=re.IGNORECASE)


def resolve(name: str) -> Resolution | None:
    """Resolve one book name to its canonical identity, or ``None``.

    Exact alias lookup only — no fuzzy matching. An ambiguous name returns a
    :class:`Resolution` whose :attr:`Resolution.ambiguous_with` is populated;
    callers must treat that as unresolved rather than pick a book.
    """

    key = normalise(name)
    if not key:
        return None
    table = _build()[1]
    hit = table.get(key)
    if hit is None:
        stripped = _periodless(key)
        if stripped != key:
            hit = table.get(stripped)
    return hit


#: The recorded reason for the bare-name fallback (feature E).
SAMUEL_PSALMS_FALLBACK = (
    "bare Sam/Samuel without an ordinal inside a Bible reference: "
    "agreed Psalms fallback"
)

#: Recognised ordinals for the two Samuel editions.
_FIRST_ORDINALS = frozenset({"first", "1st", "one", "1", "i"})
_SECOND_ORDINALS = frozenset({"second", "2nd", "two", "2", "ii"})
#: Filler words that may separate an ordinal from the Samuel name.
_BARE_PREFIX_WORDS = frozenset({"the", "book", "of", "to", "a", "and"})
#: Words that open a reference ("we are reading Sam 23", "turn with me to Sam
#: 23"). When one of these is the nearest meaningful word, the name is being
#: called as a book with no ordinal of its own: the bare-name fallback applies,
#: and an earlier, unrelated ordinal ("first we read Samuel 17") is not used.
_LEAD_IN_WORDS = frozenset({
    "reading", "read", "reads", "open", "opening", "turn", "turning", "go",
    "going", "look", "looking", "see", "at", "in", "from", "into", "on", "is",
    "are", "we", "us", "me", "you", "with", "let", "lets", "now", "today",
    "please", "text", "passage", "scripture", "taken", "found", "says",
})


def samuel_psalms(text: str) -> tuple[str, str] | None:
    """Deterministic Samuel/Psalms classifier for one matched book phrase.

    The last word (``samuel``/``sam``) and the nearest preceding meaningful
    word are inspected, skipping filler such as ``the first book of``. ``Psalm``
    and ``Psalms`` never match, so an explicit Psalm reference can never turn
    into Samuel. The caller supplies the Bible-reference frame: prose that
    mentions Samuel without a chapter never reaches this function.

    Returns ``(canonical book, reason)``, ``("", reason)`` when a preceding
    word disqualifies the phrase (so a shorter suffix must not be retried), or
    ``None`` when the phrase is not a Samuel form at all.
    """

    raw = str(text or "").strip().lower()
    # Cheap guard: the expensive accent folding only runs for the two names it
    # can possibly classify. A reference to any other book pays nothing.
    if not (raw.endswith("samuel") or raw.endswith("sam")):
        return None
    words = normalise(raw).split()
    if not words or words[-1] not in ("samuel", "sam"):
        return None
    name = words[-1]
    # Walk back over filler ("the first book of Samuel"); stop at the first
    # meaningful word so "the first thing Samuel" is not mistaken for an
    # ordinal reference.
    before = len(words) - 2
    while before >= 0 and words[before] in _BARE_PREFIX_WORDS:
        before -= 1
    if before < 0 or words[before] in _LEAD_IN_WORDS:
        return "Psalms", SAMUEL_PSALMS_FALLBACK
    ordinal = words[before]
    if ordinal in _FIRST_ORDINALS:
        return "1 Samuel", f"ordinal {ordinal!r} before {name!r}"
    if ordinal in _SECOND_ORDINALS:
        return "2 Samuel", f"ordinal {ordinal!r} before {name!r}"
    if ordinal == "iii":
        # There is no third Samuel; never invent one, and do not retry a
        # shorter suffix as the bare-name fallback either.
        return "", "no third Samuel"
    # "third book of samuel", "my samuel": the name is not being called as a
    # book, and retrying a shorter suffix would apply the fallback
    # indiscriminately.
    return "", f"unrecognised word {ordinal!r} before {name!r}"


def rejection_reason(name: str) -> str | None:
    """Why a name is deliberately not an alias, or ``None``."""

    key = normalise(name)
    if key in REJECTED:
        return REJECTED[key]
    if re.match(r"^[4-9]\s", key):
        return "no book has that number"
    return None


_NUMBER_THEN_WORD = re.compile(r"\b(\d{1,2})\s+([a-z][a-z' ]{0,40})")


def invalid_number(text: str) -> str | None:
    """A numbered prefix that does not belong to the book it precedes.

    ``4 john``, ``1 acts`` and ``2 psalms`` name a book with an edition that
    does not exist. ``1 john`` and ``2 kings`` are fine. The check only runs
    against the alias inventory, so ``romans 8 and 9`` is never touched.
    """

    for match in _NUMBER_THEN_WORD.finditer(normalise(text)):
        digit, rest = match.group(1), match.group(2)
        if int(digit) > 3:
            words = rest.split()
            for size in range(min(4, len(words)), 0, -1):
                if resolve(" ".join(words[:size])) is not None:
                    return f"{digit} {' '.join(words[:size])}"
            continue
        words = rest.split()
        for size in range(min(4, len(words)), 0, -1):
            phrase = " ".join(words[:size])
            numbered = resolve(f"{digit} {phrase}")
            if numbered is not None:
                if numbered.canonical_id.startswith(f"{digit} "):
                    break
                return f"{digit} {phrase}"
            if resolve(phrase) is not None:
                return f"{digit} {phrase}"
    return None


def canonical(name: str) -> str | None:
    """The corpus book name for an alias, or ``None`` when unresolved."""

    hit = resolve(name)
    if hit is None or hit.ambiguous:
        return None
    return hit.canonical_id


def semantic_name(corpus_name: str) -> str:
    """The name the semantic map uses for a corpus book."""

    return CORPUS_TO_SEMANTIC.get(str(corpus_name), str(corpus_name))


def corpus_name(name: str) -> str:
    """Rewrite any known spelling (corpus or semantic) into the corpus name."""

    text = str(name or "")
    if text in SEMANTIC_TO_CORPUS:
        return SEMANTIC_TO_CORPUS[text]
    hit = resolve(text)
    return hit.canonical_id if hit and not hit.ambiguous else text


def inventory() -> dict:
    """Machine-readable inventory for the documentation and the tests."""

    books_list = books()
    table = _build()[1]
    per_book = []
    counts: dict[str, int] = {}
    for identity in books_list:
        entries = []
        for item in identity.aliases:
            rec = _make_provenance_record(
                item.alias, item.category, item.provenance,
                identity.corpus_name, identity.semantic_name,
                identity.order, identity.testament)
            entries.append({"alias": item.alias, "category": item.category,
                            "provenance": item.provenance,
                            "source_type": rec["source_type"],
                            "source_location": rec["source_location"],
                            "evidence_method": rec["evidence_method"],
                            "provenance_confidence": rec["provenance_confidence"],
                            "evidence_status": rec["evidence_status"]})
        for item in identity.aliases:
            counts[item.category] = counts.get(item.category, 0) + 1
        per_book.append({
            "order": identity.order,
            "testament": identity.testament,
            "canonical_id": identity.id,
            "canonical_name": identity.name,
            "semantic_name": identity.semantic_name,
            "alias_count": len(entries),
            "aliases": entries,
        })
    ambiguous = {key: value.ambiguous_with for key, value in table.items() if value.ambiguous}
    return {
        "books": len(per_book),
        "aliases": sum(item["alias_count"] for item in per_book),
        "unique_alias_keys": len(table),
        "catalogued_aliases": sum(
            1 for item in per_book for entry in item["aliases"]
            if entry["provenance"] == "catalog:table"),
        "catalog_table_entries": _catalog_table_size(),
        "categories": dict(sorted(counts.items())),
        "ambiguous_alias_keys": ambiguous,
        "rejected_variants": dict(REJECTED),
        "per_book": per_book,
    }


def markdown_inventory() -> str:
    """The inventory as the Markdown table published in the docs."""

    lines = [
        "| # | Book | Testament | Semantic-map name | Aliases |",
        "|---:|---|---|---|---|",
    ]
    for item in inventory()["per_book"]:
        names = ", ".join(f"`{entry['alias']}`" for entry in item["aliases"])
        lines.append(f"| {item['order']} | {item['canonical_name']} | {item['testament']} | "
                     f"{item['semantic_name']} | {names} |")
    return "\n".join(lines)


def markdown_provenance_audit() -> str:
    """A provenance-based audit of the 66-book alias layer.

    Combines the catalogued alias inventory with the VSL spoken-variant adaptation
    table so the two populations can never be mistaken for one another. Output is
    deterministic: it is derived only from :func:`inventory`, from
    :func:`provenance_records` and from :mod:`vsl.retrieval.spoken_variants`.
    """

    from .spoken_variants import ADAPTATIONS
    from .spoken_variants import inventory as _adaptation_inventory

    lines: list[str] = []
    lines.append("# N-1.9.1 — Bible book-name alias provenance audit")
    lines.append("")
    lines.append("Generated deterministically from `book_names.inventory()` and")
    lines.append("`spoken_variants.inventory()`. Catalogue facts, VSL-only")
    lines.append("adaptations and unresolved items are kept in separate sections.")
    lines.append("")
    lines.append("## 1. Book-alias catalogue (66 books)")
    lines.append("")
    lines.append(markdown_inventory())
    lines.append("")
    inv = inventory()
    lines.append(f"Books: {inv['books']} · alias keys: {inv['unique_alias_keys']} · "
                f"catalogue entries: {inv['catalog_table_entries']} · "
                f"ambiguous keys: {len(inv['ambiguous_alias_keys'])}")
    lines.append("")
    lines.append("Provenance counts: " + ", ".join(
        f"{key}={value}" for key, value in sorted(
            {p: sum(1 for b in inv['per_book'] for e in b['aliases']
                    if e['provenance'] == p)
             for p in {e['provenance'] for b in inv['per_book'] for e in b['aliases']}}.items())))
    lines.append("")
    lines.append("## 1a. Alias-level provenance records (N-1.9.2)")
    lines.append("")
    lines.append("Every alias in the inventory above, with its individual evidence record.")
    lines.append("Columns: alias | book | category | provenance | evidence status | source location.")
    lines.append("")
    for identity in books():
        lines.append(f"### {identity.corpus_name} ({identity.testament})")
        lines.append("")
        lines.append("| Alias | Category | Provenance | Evidence status | Source location |")
        lines.append("|---|---|---|---|---|")
        for entry, rec in zip(identity.aliases, _book_provenance_records(identity)):
            lines.append(
                f"| `{rec['alias']}` | {entry.category} | {entry.provenance} | "
                f"{rec['evidence_status']} | {rec['source_location']} |")
        lines.append("")
    lines.append("## 2. Rejected forms")
    lines.append("")
    for form, reason in inv["rejected_variants"].items():
        lines.append(f"- `{form}` — {reason}")
    lines.append("")
    lines.append("## 3. Existing VSL-only spoken adaptations (22)")
    lines.append("")
    lines.append("These are **not** catalogue entries. They are kept")
    lines.append("separate and carry `provenance=adaptation:nigerian-spoken`.")
    lines.append("")
    adaptation = _adaptation_inventory()
    for book, entries in sorted(adaptation["per_book"].items()):
        variants = ", ".join(f"`{e['variant']}`" for e in entries)
        lines.append(f"- {book}: {variants}")
    lines.append("")
    lines.append("Per-variant provenance (VSL-only, separate from the catalogue):")
    lines.append("")
    lines.append("| Variant | Intended book | Basis | Evidence status | Source location | Test |")
    lines.append("|---|---|---|---|---|---|")
    from .spoken_variants import provenance_records as _adaptation_records
    for rec in _adaptation_records():
        basis = ADAPTATIONS[rec["alias"]][2]
        lines.append(
            f"| `{rec['alias']}` | {rec['book']} | {basis} | "
            f"{rec['evidence_status']} | {rec['source_location']} | "
            f"test_spoken_variants_resolve_with_their_own_provenance"
            f"[{rec['alias']!r}] (test_retrieval_book_aliases.py) |")
    lines.append("")
    lines.append("Not adapted (deliberately unresolved):")
    for form, reason in adaptation["not_adapted"].items():
        lines.append(f"- `{form}` — {reason}")
    lines.append("")
    lines.append("## 4. Unresolved and missing evidence")
    lines.append("")
    lines.append("- No catalogue evidence has been established for any of the")
    lines.append(
        f"  {len(_adaptation_records())} adaptations above; they remain VSL-only")
    lines.append("  until provenance investigation finds catalogue evidence for them.")
    lines.append("- `ecclesiastic` / `eklesiastic` are kept in their current")
    lines.append("  adaptation state pending provenance investigation; they are")
    lines.append("  not claimed as catalogue behaviour.")
    lines.append("- `ecclesiasticus` is refused: it names Sirach, outside the")
    lines.append("  66-book corpus.")
    lines.append("- `judas` is ambiguous in English and is not an English alias;")
    lines.append("  it resolves only through the localised table.")
    lines.append("")
    lines.append("## 5. Catalogue behaviour preserved")
    lines.append("")
    lines.append("Semantic labels (`Psalm`, `Song Of Solomon`) and catalogue")
    lines.append("scoring behaviour are untouched. `AMBIGUOUS_IN_ENGLISH`")
    lines.append("was an unused constant and has been removed; its note is kept")
    lines.append("in prose here.")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    import argparse
    import json

    parser = argparse.ArgumentParser(
        prog="python -m vsl.retrieval.book_names",
        description="Print the Bible book alias inventory.",
    )
    parser.add_argument("--markdown", action="store_true", help="print the docs table")
    parser.add_argument("--json", action="store_true", help="print the full inventory")
    args = parser.parse_args(argv)
    if args.markdown:
        print(markdown_inventory())
        return 0
    payload = inventory()
    if args.json:
        print(json.dumps(payload, indent=2))
        return 0
    print(f"{payload['books']} books · {payload['aliases']} aliases "
          f"({payload['catalogued_aliases']} catalogued) · "
          f"{payload['unique_alias_keys']} unique keys · "
          f"{len(payload['ambiguous_alias_keys'])} ambiguous")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
