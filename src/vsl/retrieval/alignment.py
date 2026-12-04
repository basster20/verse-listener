"""Corpus alignment: the bundled KJV against the semantic matrix.

The semantic pack holds **31 078** rows while VSL's corpus holds 31 102 KJV
verses. This module establishes the relationship instead of assuming the 24-row
difference is 24 missing verses.

Measured facts (``--corpus-align`` writes the JSON, the tests assert them):

* the matrix's row ids are exactly ``NKJV ids ∩ NLT ids`` — set equality, not
  an estimate;
* the excluded 24 are two contiguous runs, ``Numbers 1:43-54`` and
  ``Numbers 2:23-34``, which exist in NKJV/KJV but not in the shipped NLT
  corpus (NLT's Numbers 1 ends at 42, Numbers 2 at 22);
* the NLT corpus has two ids the NKJV lacks (``3 John 1:15``,
  ``Revelation 12:18``), which the intersection excludes;
* row order is *mapsorted*: neither ``index`` nor ``original_index`` is
  canonical Bible order, so only the ids are positional authority.

Nothing here modifies the KJV corpus. The report describes the semantic pack,
and every list it emits is computed from files it names.
"""

from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from . import semantic
from .corpus import BOOK_EQUIVALENTS, Corpus, corpus, corpus_id

#: Verses of the Protestant canon that the shipped NLT text does not carry.
KNOWN_EXCLUSIONS = tuple(
    [f"Numbers.1.{verse}" for verse in range(43, 55)]
    + [f"Numbers.2.{verse}" for verse in range(23, 35)]
)

#: Ids present in neither NKJV nor KJV but in the shipped NLT file.
KNOWN_NLT_ONLY = ("3 John.1.15", "Revelation.12.18")


def translations_dir() -> Path | None:
    """The VSL translation payload, if this machine has it."""

    local = os.environ.get("LOCALAPPDATA")
    candidates = []
    if local:
        candidates.append(Path(local) / "VSL" / "_up_" / "BibleTranslations")
        candidates.append(Path(local) / "VSL" / "BibleTranslations")
    for candidate in candidates:
        if candidate.is_dir():
            return candidate
    return None


def translation_verses(name: str, directory: Path | None = None) -> dict[str, str] | None:
    """``{"Book.C.V": text}`` for one shipped translation, or ``None``."""

    base = directory or translations_dir()
    if base is None:
        return None
    path = base / name / f"{name}_bible.json"
    if not path.is_file():
        return None
    payload = json.loads(path.read_text(encoding="utf-8"))
    return {f"{book}.{chapter}.{verse}": str(text)
            for book, chapters in payload.items()
            for chapter, verses in chapters.items()
            for verse, text in verses.items()}


def _sorted(ids) -> list[str]:
    def key(value: str):
        book, chapter, verse = value.rsplit(".", 2)
        try:
            return (book, int(chapter), int(verse))
        except ValueError:
            return (book, 0, 0)

    return sorted(ids, key=key)


def _canonical_monotonic(ids: list[str], store: Corpus) -> bool:
    """True when the ids appear in the corpus's own order."""

    positions = []
    for verse_id in ids:
        record = store.by_id.get(verse_id)
        if record is None:
            return False
        positions.append(record.row)
    return positions == sorted(positions)


def align(store: Corpus, pack_root: str | Path | None = None,
          directory: Path | None = None) -> dict:
    """Build the machine-readable alignment record."""

    base = semantic.resource_root(pack_root)
    map_path = base / semantic.RESOURCES["map"]
    parsed = semantic.read_map(map_path)
    rows = parsed["rows"]
    row_ids = set(rows)

    translations = {}
    for name in ("KJV", "NKJV", "NLT"):
        verses = translation_verses(name, directory)
        if verses is not None:
            translations[name] = verses

    # The map's book namespace differs from this corpus's for exactly two
    # books, so the comparison is made in the corpus's namespace and the
    # equivalences are reported rather than papered over.
    mapped_ids = {corpus_id(verse_id) for verse_id in row_ids}
    corpus_ids = set(store.by_id)
    missing = _sorted(corpus_ids - mapped_ids)
    additional = _sorted(mapped_ids - corpus_ids)
    remapped = {raw: corpus_id(raw) for raw in row_ids if corpus_id(raw) != raw}

    per_translation = {}
    for name, verses in translations.items():
        ids = set(verses)
        per_translation[name] = {
            "verses": len(ids),
            "map_is_subset": row_ids <= ids,
            "map_minus_translation": len(row_ids - ids),
            "translation_minus_map": len(ids - row_ids),
            "excluded_ids": _sorted(ids - row_ids),
        }

    # Which shipped translations carry each id, in the corpus's book namespace.
    present_at: dict[str, set[str]] = {}
    for name, verses in translations.items():
        for verse_id in verses:
            present_at.setdefault(corpus_id(verse_id), set()).add(name)
    classification = []
    for verse_id in missing:
        present = present_at.get(verse_id, set())
        classification.append({
            "id": verse_id,
            "in_corpus": True,
            "in_semantic_map": False,
            "present_in_translations": sorted(present),
            "absent_from_translations": sorted(set(translations) - present),
            "effect": "not retrievable by the semantic path",
        })

    text_mismatches = {}
    for name in ("NKJV", "NLT"):
        verses = translations.get(name)
        if verses is None:
            continue
        mismatched = []
        for position, verse_id in enumerate(rows):
            expected = verses.get(verse_id)
            if expected is None:
                continue
            stored = str((parsed["texts"][position] or {}).get(name) or "")
            if stored.strip() != expected.strip():
                mismatched.append(verse_id)
        text_mismatches[name] = {
            "checked": len(rows),
            "mismatched": len(mismatched),
            "sample": mismatched[:10],
        }

    duplicates = len(rows) - len(row_ids)
    order = parsed["original"]
    return {
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "pack_root": str(base),
        "map": semantic.RESOURCES["map"],
        "corpus": {
            "translation": store.translation,
            "verses": len(store.records),
            "books": len(store.books),
        },
        "semantic": {
            "rows": len(rows),
            "dim": semantic.DIM,
            "duplicate_ids": duplicates,
            "unique_ids": len(row_ids),
            "row_order_canonical": _canonical_monotonic(rows, store),
            # ``original_index`` is the position each row held before the
            # shuffle, so the id-ordered list is the rows sorted *by* it.
            "original_order_canonical": _canonical_monotonic(
                [rows[position] for position in sorted(range(len(rows)), key=order.__getitem__)],
                store),
            "original_index_is_permutation": sorted(order) == list(range(len(rows))),
            "first_row_id": rows[0],
            "first_original_id": rows[order.index(0)] if order else None,
        },
        "book_name_equivalences": dict(BOOK_EQUIVALENTS),
        "remapped_ids": len(remapped),
        "remapped_books": sorted({raw.rsplit(".", 2)[0] for raw in remapped}),
        "difference": {
            "corpus_minus_map": len(missing),
            "map_minus_corpus": len(additional),
            "explained_by_translation_sets": (
                "map ids equal NKJV ∩ NLT"
                if "NKJV" in translations and "NLT" in translations
                and row_ids == set(translations["NKJV"]) & set(translations["NLT"])
                else "not verifiable: comparison translations unavailable"
            ),
        },
        "translations": per_translation,
        "missing_records": classification,
        "additional_records": additional,
        "duplicate_records": duplicates,
        "text_comparison": text_mismatches,
        "known_exclusions_match": _sorted(missing) == _sorted(KNOWN_EXCLUSIONS),
        "known_nlt_only_match": _sorted(
            set(translations.get("NLT", {})) - set(translations.get("NKJV", {}))
        ) == _sorted(KNOWN_NLT_ONLY) if "NLT" in translations and "NKJV" in translations
        else None,
        "unresolved_records": [] if _sorted(missing) == _sorted(KNOWN_EXCLUSIONS) else missing,
    }


def write_report(path: str | Path, pack_root: str | Path | None = None,
                 translation: str = "kjv") -> dict:
    report = align(corpus(translation), pack_root)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m vsl.retrieval.alignment",
        description="Compare the bundled corpus with the semantic matrix.",
    )
    parser.add_argument("--out", default="bench_out/n19_corpus_alignment.json")
    parser.add_argument("--pack", default=None,
                        help="resource root holding mappings/dual_embeddinggemma_map.json")
    parser.add_argument("--translation", default="kjv")
    args = parser.parse_args(argv)
    if semantic.missing_resources(args.pack):
        print("semantic pack not found; nothing to align")
        return 2
    report = write_report(args.out, args.pack, args.translation)
    corpus_rows = report["corpus"]["verses"]
    rows = report["semantic"]["rows"]
    difference = report["difference"]
    print(f"corpus {corpus_rows} · matrix {rows} · "
          f"corpus-minus-map {difference['corpus_minus_map']} · "
          f"map-minus-corpus {difference['map_minus_corpus']}")
    print(f"row order canonical: {report['semantic']['row_order_canonical']} · "
          f"original order canonical: {report['semantic']['original_order_canonical']}")
    print(f"difference: {difference['explained_by_translation_sets']}")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
