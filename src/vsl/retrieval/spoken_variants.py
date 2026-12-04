"""VSL adaptation layer: Nigerian spoken-English book-name variants.

VSL runs in Nigerian church environments where the book a speaker names and the
spelling a transcriber produces often differ from the printed English name:
``Abakuk``, ``Ishaya``, ``Felipians``, ``Malaki``. This table handles those
variants. Anything matched here is reported with
``provenance="adaptation:nigerian-spoken"`` so it can always be distinguished
from the standard alias catalogue.

Layering (see :mod:`vsl.retrieval.reference`):

1. the catalogue alias table (``book_names``, 269 raw entries and 262 unique
   and semantic-map spellings);
2. **this adaptation table** — only reached when the catalogued layers are not
   certain;
3. the fuzzy scorer, for everything else.

The adaptation never applies to a partial word, never fires without a chapter
number beside it (the parser only calls it for a matched book token), and never
maps two books to one key. A variant that is genuinely ambiguous is omitted:
``Tesalonians``/``Korinthians`` without a number could be either epistle, so
they stay unresolved rather than being guessed.

Each entry records its basis so the inventory can be audited:

``phonetic``
    A pronunciation-spelling correspondence common in Nigerian English
    (``f``/``ph``, ``k``/``c``, final-vowel addition).
``transliteration``
    A spelling used by Nigerian-language Bibles or by missionary-era printing
    (``Ishaya``, ``Zakariah``, ``Abacuc``).
``misnomer``
    A name Nigerian congregations use for a book it is not formally called
    (``Ecclesiastic`` for Ecclesiastes). Accepted only because the alternative
    book of that name is outside the 66-book canon and therefore cannot be what
    this corpus can display.
"""

from __future__ import annotations

from dataclasses import dataclass

from .book_names import normalise, semantic_name
from .provenance import EVIDENCE_STATUSES, provenance_record

#: Provenance recorded on every resolution this module produces.
PROVENANCE = "adaptation:nigerian-spoken"

#: The evidence-status vocabulary and record schema are shared with the
#: catalogued alias layer through :mod:`vsl.retrieval.provenance`.

#: Categories used by this layer, a subset of the inventory's categories plus
#: the adaptation-specific ``misnomer``.
CATEGORIES = ("spoken_variant", "transcription_variant", "misnomer")


@dataclass(frozen=True)
class Adaptation:
    book: str
    category: str
    basis: str
    variant: str

    @property
    def provenance(self) -> str:
        return PROVENANCE

    #: The table is an exact-name mapping, so the resolver is certain of *this*
    #: mapping; the number is not a measured VSL confidence.
    score: float = 1.0


#: normalised variant -> (corpus book, category, basis)
ADAPTATIONS: dict[str, tuple[str, str, str]] = {
    # Habakkuk — the example named in the standard; Hausa/Igbo/Yoruba print
    # "Habakuku"/"Habakuk", and Latin-tradition Bibles print "Habacuc".
    "abakuk": ("Habakkuk", "transcription_variant", "phonetic"),
    # Nemotron's streaming English output for "Habakkuk" is reported as
    # "herbakuk"; the r is an epenthetic consonant, not a different book.
    "herbakuk": ("Habakkuk", "transcription_variant", "phonetic"),
    "habakuk": ("Habakkuk", "transcription_variant", "transliteration"),
    "abacuc": ("Habakkuk", "transcription_variant", "transliteration"),
    "habacuc": ("Habakkuk", "transcription_variant", "transliteration"),
    # Isaiah — Hausa "Ishaya" is widely used in Nigerian preaching.
    "ishaya": ("Isaiah", "transcription_variant", "transliteration"),
    # Zechariah / Malachi — transliterated spellings.
    "zakariah": ("Zechariah", "transcription_variant", "transliteration"),
    "zekariah": ("Zechariah", "transcription_variant", "transliteration"),
    "malaki": ("Malachi", "transcription_variant", "transliteration"),
    # Philippians — Yoruba and Igbo have no /f/-/ph/ distinction in spelling.
    "felipians": ("Philippians", "spoken_variant", "phonetic"),
    "filipians": ("Philippians", "spoken_variant", "phonetic"),
    # Colossians — k/c correspondence.
    "kolosians": ("Colossians", "spoken_variant", "phonetic"),
    # Leviticus — k/c correspondence.
    "levitikus": ("Leviticus", "spoken_variant", "phonetic"),
    # Ecclesiastes — the misnomer, plus the transliterated spelling.
    "ecclesiastic": ("Ecclesiastes", "misnomer", "misnomer"),
    "eklesiastic": ("Ecclesiastes", "misnomer", "misnomer"),
    "eklesiastes": ("Ecclesiastes", "transcription_variant", "transliteration"),
    # Deuteronomy / Jeremiah / Obadiah / Zephaniah — final-vowel transliterations.
    "deuteronomi": ("Deuteronomy", "transcription_variant", "transliteration"),
    "jeremaya": ("Jeremiah", "transcription_variant", "transliteration"),
    "obadia": ("Obadiah", "transcription_variant", "transliteration"),
    "zefania": ("Zephaniah", "transcription_variant", "transliteration"),
    # Gospel names in Nigerian-language printings.
    "matiu": ("Matthew", "transcription_variant", "transliteration"),
    "marku": ("Mark", "transcription_variant", "transliteration"),
    "lukas": ("Luke", "transcription_variant", "transliteration"),
}

#: Variants that are deliberately absent, with the reason preserved.
NOT_ADAPTED: dict[str, str] = {
    "tesalonians": "could be 1 or 2 Thessalonians; the numbered form resolves instead",
    "korinthians": "could be 1 or 2 Corinthians; the numbered form resolves instead",
    "romanian": "ordinary word, not a book name",
}


def resolve(text: str) -> Adaptation | None:
    """An adaptation for one book token, or ``None``.

    Exact key match only — no stemming, no fuzzy distance, no partial words.
    """

    key = normalise(text)
    if not key:
        return None
    entry = ADAPTATIONS.get(key)
    if entry is None:
        return None
    book, category, basis = entry
    return Adaptation(book=book, category=category, basis=basis, variant=key)


def _make_provenance_record(variant: str, book: str, category: str,
                            basis: str) -> dict:
    """Alias-level provenance record for one VSL spoken adaptation (N-1.9.2)."""

    source_location = (
        f'spoken_variants.ADAPTATIONS["{variant}"] = '
        f'({book!r}, {category!r}, {basis!r}) (VSL adaptation layer; '
        f'provenance={PROVENANCE})'
    )
    return provenance_record(
        alias=variant,
        book=book,
        semantic_label=semantic_name(book),
        source_type="vsl_adaptation",
        source_location=source_location,
        evidence_method=f"declared VSL adaptation ({basis}; provenance={PROVENANCE})",
        provenance_confidence=1.0,
        evidence_status="VSL-only addition",
        is_direct_evidence=True,
    )


def provenance_records() -> list[dict]:
    """Provenance records for every VSL spoken adaptation."""

    return [_make_provenance_record(variant, book, category, basis)
            for variant, (book, category, basis) in sorted(ADAPTATIONS.items())]


def inventory() -> dict:
    """Machine-readable record for the report and the tests."""

    per_book: dict[str, list[dict]] = {}
    for variant, (book, category, basis) in sorted(ADAPTATIONS.items()):
        rec = _make_provenance_record(variant, book, category, basis)
        per_book.setdefault(book, []).append(
            {"variant": variant, "category": category, "basis": basis,
             "source_location": rec["source_location"],
             "evidence_status": rec["evidence_status"],
             "provenance_confidence": rec["provenance_confidence"]}
        )
    return {
        "provenance": PROVENANCE,
        "books_touched": len(per_book),
        "variants": len(ADAPTATIONS),
        "categories": {name: sum(1 for entry in ADAPTATIONS.values() if entry[1] == name)
                       for name in CATEGORIES},
        "per_book": per_book,
        "not_adapted": dict(NOT_ADAPTED),
        "provenance_records": provenance_records(),
    }


def main(argv: list[str] | None = None) -> int:
    import argparse
    import json

    parser = argparse.ArgumentParser(
        prog="python -m vsl.retrieval.spoken_variants",
        description="Print the Nigerian spoken-variant adaptation table.",
    )
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    payload = inventory()
    if args.json:
        print(json.dumps(payload, indent=2))
        return 0
    print(f"{payload['variants']} variants over {payload['books_touched']} books "
          f"({payload['provenance']})")
    for book, entries in payload["per_book"].items():
        print(f"  {book:16} " + ", ".join(item["variant"] for item in entries))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
