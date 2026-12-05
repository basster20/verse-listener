"""Convert recovered Pewbeam translation dumps into VSL corpus files.

The Pewbeam download layout is one JSON object per translation::

    {"Genesis": {"1": {"1": "In the beginning ...", ...}, ...}, ...}

VSL's corpus format (see :mod:`vsl.retrieval.corpus`) is one object with the
canonical 66-book ``books`` list and flat ``verses`` rows::

    [[book, chapter, verse, text], ...]

This script performs that one conversion, aligning book names with the bundled
canonical corpus (``Psalm`` -> ``Psalms``, ``Song Of Solomon`` -> ``Solomon's
Song``) and *reporting* every canonical verse the edition does not contain.  It
never fills, borrows or renumbers a verse: what the source edition says is what
the corpus contains.

The output lands directly in ``assets/bible`` because that is the directory the
existing corpus loader already searches in a source checkout and in the packaged
build.  There is no second translation store.

Usage::

    python scripts/import_bible_corpora.py --report logs/n1_14_2_corpora.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets" / "bible"
DEFAULT_SOURCE = Path(
    os.environ.get("PEWBEAM_TRANSLATIONS")
    or Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Pewbeam" / "_up_"
    / "BibleTranslations"
)

#: Editions already shipped by VSL; they are never overwritten by an import.
BUNDLED = {"KJV"}

#: Pewbeam book spellings that differ from the canonical corpus identity.
BOOK_EQUIVALENTS = {
    "Psalm": "Psalms",
    "Psalms": "Psalms",
    "Song Of Solomon": "Solomon's Song",
    "Song of Solomon": "Solomon's Song",
    "Song Of Songs": "Solomon's Song",
    "Canticles": "Solomon's Song",
    "Revelation Of John": "Revelation",
}

#: Publication identity of each recovered edition.  Copyright clearance is
#: handled outside this repository; these fields record where the text came from
#: and what edition it is, so a release can be audited later.
EDITIONS = {
    "ESV": {
        "title": "English Standard Version",
        "abbreviation": "ESV",
        "edition": "ESV text as distributed in the Pewbeam translation dump",
        "copyright": "Copyright © 2001 Crossway, a publishing ministry of Good News Publishers.",
    },
    "NASB": {
        "title": "New American Standard Bible",
        "abbreviation": "NASB",
        "edition": "NASB 2020 text as distributed in the Pewbeam translation dump",
        "copyright": "Copyright © 1960, 1971, 1977, 1995, 2020 The Lockman Foundation.",
    },
    "NIV": {
        "title": "New International Version",
        "abbreviation": "NIV",
        "edition": "NIV text as distributed in the Pewbeam translation dump",
        "copyright": "Copyright © 1973, 1978, 1984, 2011 Biblica, Inc.",
    },
    "NKJV": {
        "title": "New King James Version",
        "abbreviation": "NKJV",
        "edition": "NKJV text as distributed in the Pewbeam translation dump",
        "copyright": "Copyright © 1982 Thomas Nelson.",
    },
    "NLT": {
        "title": "New Living Translation",
        "abbreviation": "NLT",
        "edition": "NLT text as distributed in the Pewbeam translation dump",
        "copyright": "Copyright © 1996, 2004, 2015 Tyndale House Foundation.",
    },
}

LICENCE = "Copyrighted; not for redistribution in this prototype build"


def _load_json(path: Path) -> tuple[object, bool]:
    raw = path.read_bytes()
    bom = raw.startswith(b"\xef\xbb\xbf")
    return json.loads(raw.decode("utf-8-sig")), bom


def canonical_identity() -> dict:
    """The book/chapter/verse identity every VSL corpus must share."""

    payload, _ = _load_json(ASSETS / "kjv.json")
    books = [str(book) for book in payload["books"]]
    chapters: dict[str, list[int]] = {book: [] for book in books}
    verses: dict[tuple[str, int], list[int]] = {}
    for book, chapter, verse, _text in payload["verses"]:
        if chapter not in chapters[book]:
            chapters[book].append(int(chapter))
        verses.setdefault((book, int(chapter)), []).append(int(verse))
    for book in books:
        chapters[book].sort()
        for chapter in chapters[book]:
            verses[(book, chapter)].sort()
    return {"books": books, "chapters": chapters, "verses": verses}


def canonical_name(name: str) -> str:
    text = " ".join(str(name or "").split())
    return BOOK_EQUIVALENTS.get(text, text)


def convert(name: str, data: dict, identity: dict) -> tuple[dict, dict]:
    """Return ``(corpus_payload, report)`` for one Pewbeam translation."""

    books = identity["books"]
    canonical_set = set(books)
    problems: list[str] = []
    rows: dict[tuple[str, int, int], str] = {}
    duplicates = 0
    unknown_books: list[str] = []
    non_ascii_rows = 0
    damaged_rows = 0
    #: The Pewbeam dumps keep a verse key with an empty string when the edition
    #: omits that verse (Matthew 17:21, Acts 8:37, ...).  Those are omissions to
    #: report, never text to invent.
    omitted_rows = 0

    for raw_book, chapters in data.items():
        book = canonical_name(raw_book)
        if book not in canonical_set:
            unknown_books.append(raw_book)
            continue
        if not isinstance(chapters, dict):
            problems.append(f"{book}: chapters are {type(chapters).__name__}")
            continue
        for raw_chapter, verses in chapters.items():
            try:
                chapter = int(raw_chapter)
            except (TypeError, ValueError):
                problems.append(f"{book}: non-numeric chapter {raw_chapter!r}")
                continue
            if not isinstance(verses, dict):
                problems.append(f"{book} {chapter}: verses are {type(verses).__name__}")
                continue
            for raw_verse, text in verses.items():
                try:
                    verse = int(raw_verse)
                except (TypeError, ValueError):
                    problems.append(f"{book} {chapter}: non-numeric verse {raw_verse!r}")
                    continue
                if not isinstance(text, str):
                    problems.append(f"{book} {chapter}:{verse}: text is not a string")
                    continue
                if not text.strip():
                    omitted_rows += 1
                    continue
                if "\x00" in text or "\ufffd" in text:
                    damaged_rows += 1
                    continue
                if any(ord(ch) < 32 and ch not in "\n\r\t" for ch in text):
                    damaged_rows += 1
                    continue
                key = (book, chapter, verse)
                if key in rows:
                    duplicates += 1
                    continue
                rows[key] = " ".join(text.split())
                if any(ord(ch) > 127 for ch in text):
                    non_ascii_rows += 1

    present_books = {book for book, _chapter, _verse in rows}
    missing_books = [book for book in books if book not in present_books]
    missing_chapters: list[str] = []
    chapter_start_gaps: list[str] = []
    for book in books:
        for chapter in identity["chapters"][book]:
            numbers = sorted(
                verse for (name_, chapter_, verse) in rows
                if name_ == book and chapter_ == chapter
            )
            if not numbers:
                missing_chapters.append(f"{book} {chapter}")
                continue
            if numbers[0] != 1:
                chapter_start_gaps.append(f"{book} {chapter} starts at {numbers[0]}")

    canonical_keys = {
        (book, chapter, verse)
        for book in books
        for chapter in identity["chapters"][book]
        for verse in identity["verses"][(book, chapter)]
    }
    missing = canonical_keys - set(rows)
    extra = set(rows) - canonical_keys
    chapters_present = sum(
        1
        for book in books
        for chapter in identity["chapters"][book]
        if any(k[0] == book and k[1] == chapter for k in rows)
    )

    if unknown_books:
        problems.append("unknown book(s): " + ", ".join(sorted(unknown_books)))
    if missing_books:
        problems.append("missing canonical book(s): " + ", ".join(missing_books))
    if missing_chapters:
        problems.append(
            f"{len(missing_chapters)} missing chapter(s): "
            + ", ".join(missing_chapters[:6])
        )
    if chapter_start_gaps:
        problems.append(
            f"{len(chapter_start_gaps)} chapter(s) do not start at verse 1: "
            + ", ".join(chapter_start_gaps[:6])
        )
    if duplicates:
        problems.append(f"{duplicates} duplicate verse reference(s)")
    if damaged_rows:
        problems.append(f"{damaged_rows} damaged verse row(s)")
    ratio = len(missing) / max(1, len(canonical_keys))
    if ratio > 0.05:
        problems.append(
            f"{len(missing)} of {len(canonical_keys)} canonical verses are absent "
            f"({ratio:.2%}); the edition looks structurally incomplete"
        )
    if problems:
        raise ValueError("; ".join(problems))

    meta = EDITIONS.get(name, {})
    key = name.lower()
    ordered: list[list] = []
    for book in books:
        for chapter in identity["chapters"][book]:
            for verse in sorted(
                verse for (name_, chapter_, verse) in rows
                if name_ == book and chapter_ == chapter
            ):
                ordered.append([book, chapter, verse, rows[(book, chapter, verse)]])

    edition = meta.get("edition") or "Pewbeam translation dump"
    payload = {
        "id": key,
        "translation": key,
        "title": meta.get("title") or name,
        "name": meta.get("title") or name,
        "abbreviation": meta.get("abbreviation") or name,
        "language": "English",
        "licence": LICENCE,
        "license": LICENCE,
        "copyright": meta.get("copyright") or "Copyrighted",
        "coverage": "full",
        "source": f"Recovered from Pewbeam _up_/BibleTranslations/{name}/{name}_bible.json",
        "source_edition": edition,
        "attribution": (
            f"{meta.get('title') or name}. {meta.get('copyright') or ''} "
            "Verse text unmodified from the recovered source file."
        ).strip(),
        "note": (
            f"{len(books)} books, {chapters_present:,} chapters, "
            f"{len(ordered):,} verse records. "
            f"{len(missing)} canonical KJV-numbered verse(s) are absent from this "
            "edition and are reported, never substituted; "
            f"{len(extra)} edition verse(s) fall outside the KJV numbering and are "
            "preserved as published."
        ),
        "books": books,
        "verses": ordered,
    }
    report = {
        "id": key,
        "source_file": str(SOURCE_DIR / name / f"{name}_bible.json")
        if SOURCE_DIR else "",
        "source_bytes": 0,
        "books": len(books),
        "chapters": chapters_present,
        "verses": len(ordered),
        "canonical_verses": len(canonical_keys),
        "missing_canonical_verses": len(missing),
        "missing_samples": sorted(f"{b} {c}:{v}" for b, c, v in missing)[:20],
        "extra_edition_verses": len(extra),
        "extra_samples": sorted(f"{b} {c}:{v}" for b, c, v in extra)[:20],
        "duplicate_references": duplicates,
        "omitted_verse_placeholders": omitted_rows,
        "damaged_rows": damaged_rows,
        "non_ascii_rows": non_ascii_rows,
        "sha256": hashlib.sha256(
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        ).hexdigest(),
    }
    return payload, report


SOURCE_DIR: Path | None = None


def write_corpus(payload: dict, target: Path) -> None:
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    temporary = target.with_suffix(target.suffix + ".part")
    temporary.write_text(text, encoding="utf-8", newline="\n")
    os.replace(temporary, target)


def update_sums(names: list[str]) -> None:
    lines = []
    for name in names:
        path = ASSETS / name
        if not path.is_file():
            continue
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        lines.append(f"{digest}  {name}")
    (ASSETS / "SHA256SUMS").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    global SOURCE_DIR
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", default=str(DEFAULT_SOURCE))
    parser.add_argument("--translations", default="", help="comma-separated ids; default all")
    parser.add_argument("--report", default="", help="write the inventory report as JSON")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    source = Path(args.source)
    if not source.is_dir():
        print(f"source directory not found: {source}", file=sys.stderr)
        return 2
    SOURCE_DIR = source
    identity = canonical_identity()

    wanted = {part.strip().upper() for part in args.translations.split(",") if part.strip()}
    available = sorted(
        path.name for path in source.iterdir()
        if path.is_dir() and (path / f"{path.name}_bible.json").is_file()
    )
    if not available:
        print(f"no <name>/<name>_bible.json translations under {source}", file=sys.stderr)
        return 2

    reports: list[dict] = []
    failures = 0
    written: list[str] = []
    for name in available:
        if wanted and name.upper() not in wanted:
            continue
        if name.upper() in BUNDLED:
            print(f"{name}: bundled by VSL already; not overwritten")
            continue
        path = source / name / f"{name}_bible.json"
        data, bom = _load_json(path)
        if not isinstance(data, dict):
            print(f"{name}: file is not a JSON object", file=sys.stderr)
            failures += 1
            continue
        try:
            payload, report = convert(name, data, identity)
        except ValueError as exc:
            print(f"{name}: REJECTED {exc}", file=sys.stderr)
            failures += 1
            continue
        report["source_bytes"] = path.stat().st_size
        report["source_bom"] = bom
        report["encoding"] = "UTF-8" + (" (BOM)" if bom else "")
        reports.append(report)
        print(
            f"{name}: {report['books']} books, {report['chapters']} chapters, "
            f"{report['verses']:,} verses; absent canonical "
            f"{report['missing_canonical_verses']}; edition-only "
            f"{report['extra_edition_verses']}; omitted placeholders "
            f"{report['omitted_verse_placeholders']}; "
            f"non-ASCII rows {report['non_ascii_rows']}"
        )
        if report["missing_samples"]:
            print("    absent samples:", ", ".join(report["missing_samples"][:6]))
        if report["extra_samples"]:
            print("    edition-only:", ", ".join(report["extra_samples"][:6]))
        target = ASSETS / f"{payload['id']}.json"
        if args.dry_run:
            print(f"    dry run: would write {target.relative_to(ROOT)}")
            continue
        write_corpus(payload, target)
        written.append(str(target.relative_to(ROOT)))
        print(f"    wrote {target.relative_to(ROOT)} ({target.stat().st_size:,} bytes)")

    if written:
        names = [path.name for path in sorted(ASSETS.glob("*.json"))
                 if path.name != "book_aliases.json"]
        update_sums(names)
        print(f"updated assets/bible/SHA256SUMS ({len(names)} corpora)")

    if args.report:
        report_path = Path(args.report)
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(
            json.dumps({"source": str(source), "translations": reports}, indent=2)
            + "\n",
            encoding="utf-8",
        )
        print(f"report: {report_path}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
