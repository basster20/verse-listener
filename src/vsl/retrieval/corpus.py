"""The Scripture corpus the retrieval engine reads.

VSL reads a bundled, public-domain KJV corpus with a translation-neutral shape:

* one ordered book list (66 books),
* positional verse records ``(book, chapter, verse)`` in canonical order,
* the verse text the display layer renders.

The file is versioned as ``assets/bible/kjv.json`` and generated from the KJV
already bundled with the Verse project, with KJV paragraph marks (``#``) and
italic brackets removed and no wording changed. Chapter/verse numbering follows
the KJV. An optional semantic resource pack may use a different row order; the
compatibility check in :mod:`vsl.retrieval.semantic` reports a mismatch rather
than guessing.

Loading is lazy: importing this module reads nothing, and the first lookup parses
the file once (about 4.7 MB of JSON).
"""

from __future__ import annotations

import json
import os
import sys
import threading
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path

from . import book_names
from .book_names import SEMANTIC_TO_CORPUS
from .cache import cached, remember


def _asset_root() -> Path:
    """Bundled assets, whether running from source or a packaged build."""

    frozen = getattr(sys, "_MEIPASS", "")
    if frozen:
        return Path(frozen)
    return Path(__file__).resolve().parents[3]


ASSET_DIR = _asset_root() / "assets" / "bible"

#: Book names that differ between the semantic map and this corpus.
#:
#: The semantic map and the shipped translation files call the psalter
#: ``Psalm`` and the song ``Song Of Solomon``; the bundled KJV corpus calls them
#: ``Psalms`` and ``Solomon's Song``. These are the only two of the 66 books that
#: differ (see :mod:`vsl.retrieval.alignment`). Alias resolution itself lives in
#: :mod:`vsl.retrieval.book_names`; this mapping is the re-export it needs.
BOOK_EQUIVALENTS = dict(SEMANTIC_TO_CORPUS)

_lock = threading.Lock()
_loaded: OrderedDict[str, "Corpus"] = OrderedDict()
_search_dirs: list[Path] = []


def add_search_dir(directory: Path | str) -> None:
    """Register a writable corpus directory (installed translations)."""

    path = Path(directory)
    if path not in _search_dirs:
        _search_dirs.append(path)


def search_dirs() -> list[Path]:
    return [ASSET_DIR, *_search_dirs]


def corpus_path(translation: str) -> Path | None:
    key = (translation or "kjv").lower()
    for directory in search_dirs():
        path = directory / f"{key}.json"
        if path.is_file():
            return path
    return None


def canonical_book(book: str) -> str:
    """Map any known book spelling onto this corpus's book name.

    Accepts the semantic spelling (``Psalm``), the corpus spelling
    (``Psalms``) and any alias the :mod:`vsl.retrieval.book_names` inventory
    recognises, so a candidate from any retrieval path can address a record.
    """

    return book_names.corpus_name(book)


def corpus_id(verse_id: str) -> str:
    """Rewrite ``Book.Chapter.Verse`` into this corpus's book namespace."""

    text = str(verse_id)
    parts = text.rsplit(".", 2)
    if len(parts) != 3:
        return text
    return f"{canonical_book(parts[0])}.{parts[1]}.{parts[2]}"


@dataclass(frozen=True)
class VerseRecord:
    """One positional verse: canonical id, ordering row and display text."""

    row: int
    book: str
    chapter: int
    verse: int
    text: str

    @property
    def id(self) -> str:
        return f"{self.book}.{self.chapter}.{self.verse}"

    @property
    def reference(self) -> str:
        return f"{self.book} {self.chapter}:{self.verse}"


class Corpus:
    """An ordered, immutable Scripture corpus for one translation."""

    def __init__(self, translation: str, title: str, books: list[str],
                 verses: list[tuple[str, int, int, str]], note: str = "",
                 licence: str = "", source: str = "", language: str = "",
                 attribution: str = "") -> None:
        self.translation = translation
        self.title = title
        self.books = tuple(books)
        self.note = note
        self.licence = licence
        self.source = source
        self.language = language
        self.attribution = attribution
        self.records: tuple[VerseRecord, ...] = tuple(
            VerseRecord(row, book, chapter, verse, text)
            for row, (book, chapter, verse, text) in enumerate(verses)
        )
        self.by_id: dict[str, VerseRecord] = {record.id: record for record in self.records}
        self.book_rows: dict[str, tuple[int, int]] = {}
        # Chapter lookups are the reference resolver's hot deterministic query.
        # Build each chapter's tuple once, lazily, so later parses do not rescan
        # the whole book.  We store references to the existing immutable
        # records; no verse text or record is duplicated.
        self._chapter_records: dict[tuple[str, int], tuple[VerseRecord, ...]] = {}
        self._book_chapters: dict[str, tuple[int, ...]] = {}
        cursor = 0
        for book in self.books:
            start = cursor
            while cursor < len(self.records) and self.records[cursor].book == book:
                cursor += 1
            self.book_rows[book] = (start, cursor)

    # ---------------------------------------------------------------- lookups

    def verse(self, book: str, chapter: int, verse: int) -> VerseRecord | None:
        return self.record_for_id(f"{book}.{int(chapter)}.{int(verse)}")

    def record_for_id(self, verse_id: str) -> VerseRecord | None:
        """Look a canonical id up, tolerating the semantic book names."""

        hit = self.by_id.get(str(verse_id))
        if hit is not None:
            return hit
        return self.by_id.get(corpus_id(verse_id))

    def by_row(self, row: int) -> VerseRecord | None:
        if 0 <= row < len(self.records):
            return self.records[row]
        return None

    def chapters(self, book: str) -> list[int]:
        key = canonical_book(book)
        cached = self._book_chapters.get(key)
        if cached is not None:
            return list(cached)
        span = self.book_rows.get(key)
        if span is None:
            return []
        cached = tuple(sorted({record.chapter
                               for record in self.records[span[0]: span[1]]}))
        self._book_chapters[key] = cached
        return list(cached)

    def verses_in(self, book: str, chapter: int) -> list[VerseRecord]:
        key = (canonical_book(book), int(chapter))
        cached = self._chapter_records.get(key)
        if cached is not None:
            return list(cached)
        span = self.book_rows.get(key[0])
        if span is None:
            self._chapter_records[key] = ()
            return []
        cached = tuple(record for record in self.records[span[0]: span[1]]
                       if record.chapter == key[1])
        self._chapter_records[key] = cached
        return list(cached)

    def resolve_exact(self, book: str, chapter: int, verse: int | None) -> VerseRecord | None:
        """The requested verse only when it exists; never a neighbour.

        ``resolve()`` below keeps its historical nearest-neighbour behaviour for
        display mapping and versification compatibility. Explicit manual
        references must use this method: a requested verse either exists exactly
        or the reference is invalid.
        """

        if verse is None:
            records = self.verses_in(book, int(chapter or 0))
            return records[0] if records else None
        return self.verse(book, int(chapter or 0), int(verse))

    def resolve(self, book: str, chapter: int, verse: int | None) -> VerseRecord | None:
        """The verse the corpus actually has at, or nearest to, the request.

        Verse numbers are not identical across translations; a reference parsed
        from another edition can name a verse this corpus folds into its
        neighbour. The nearest existing verse in the chapter keeps the passage on
        screen, and the caller can see the requested number in the reference it
        built. This mirrors ``canon.resolve_verse`` in the Verse project.
        """

        chapter = int(chapter or 1)
        records = self.verses_in(book, chapter)
        if not records:
            return None
        if verse is None:
            return records[0]
        wanted = int(verse)
        before = [record for record in records if record.verse <= wanted]
        return before[-1] if before else records[0]

    def passage(self, book: str, chapter: int, start: int, end: int | None = None) -> str:
        """The verse, or a range of verses, joined as one display string."""

        last = int(end or start)
        parts = []
        for number in range(int(start), last + 1):
            record = self.verse(book, int(chapter), number)
            if record is not None:
                parts.append(record.text)
        return " ".join(parts)

    # ----------------------------------------------------------------- report

    def report(self) -> dict:
        """Versification facts a reviewer can check, not an assertion of parity."""

        duplicates = len(self.records) - len(self.by_id)
        empty = sum(1 for record in self.records if not record.text)
        chapters = sum(len(self.chapters(book)) for book in self.books)
        return {
            "translation": self.translation,
            "title": self.title,
            "books": len(self.books),
            "chapters": chapters,
            "verses": len(self.records),
            "duplicate_ids": duplicates,
            "empty_verses": empty,
            "note": self.note,
            "language": self.language,
            "licence": self.licence,
            "source": self.source,
            "attribution": self.attribution,
        }


def available_translations() -> list[str]:
    names: set[str] = set()
    for directory in search_dirs():
        try:
            entries = os.listdir(directory)
        except OSError:
            continue
        # ``<id>.meta.json`` is the installer's metadata sidecar, not a corpus;
        # treating it as a translation would add a bogus, unselectable entry.
        names.update(name[:-5] for name in entries
                     if name.endswith(".json")
                     and name != "book_aliases.json"
                     and not name.endswith(".meta.json"))
    return sorted(names)


def load(translation: str = "kjv") -> Corpus:
    """Parse a corpus lazily, keeping only the bounded LRU working set."""

    key = (translation or "kjv").lower()
    with _lock:
        hit = cached(_loaded, key)
        if hit is not None:
            return hit
    path = corpus_path(key)
    if path is None:
        raise LookupError(f"no corpus for {key!r} in {search_dirs()}")
    with _lock:
        hit = cached(_loaded, key)
        if hit is not None:
            return hit
        with open(path, encoding="utf-8") as handle:
            payload = json.load(handle)
        rows = [(str(book), int(chapter), int(verse), str(text))
                for book, chapter, verse, text in payload["verses"]]
        built = Corpus(key, str(payload.get("title") or key.upper()),
                       [str(book) for book in payload["books"]], rows,
                       str(payload.get("note") or ""),
                       str(payload.get("license") or payload.get("licence") or ""),
                       str(payload.get("source") or ""),
                       str(payload.get("language") or ""),
                       str(payload.get("attribution") or ""))
        remember(_loaded, key, built)
        return built


def corpus(translation: str = "kjv") -> Corpus:
    return load(translation)


def unload() -> None:
    """Drop the parsed corpus (tests, and the memory benchmark)."""

    with _lock:
        _loaded.clear()
