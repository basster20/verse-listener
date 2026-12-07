"""Bible translation catalogue, validation and local installer.

Only translations with a verified public-domain / redistribution basis are
listed as installable here. Copyrighted editions are reported with their real
rights status and are never fetched, scraped or downloaded by this module. The
five English editions recovered in N-1.14.2 are packaged under the publisher
authorization recorded in docs/V1_0_1_PUBLICATION_AUTHORIZATION.md, with their
source and edition recorded; their copyright lines are retained.

An operator-supplied file is validated against the same canonical 66-book,
1,189-chapter identity the retrieval corpus uses. Missing verses are reported,
never filled from another translation. The normalized corpus and a metadata
sidecar are written atomically only after every check passes.
"""

from __future__ import annotations

import datetime as _dt
import json
import os
import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

from .corpus import add_search_dir, available_translations, search_dirs, unload

#: Shipped or importable translations. ``bundled`` means the JSON is part of
#: the application; an installed import lives in the writable translation dir.
#:
#: The three Nigerian editions are complete, lawfully redistributable eBible
#: USFM editions. Their verse text lives in ``assets/bible`` and is served by
#: the one corpus interface; no separate Bible database is used. The
#: copyrighted English editions remain catalogue-only until written rights
#: authorization is obtained (see docs/BIBLE_TRANSLATION_RIGHTS_REGISTER.md).
CATALOG: tuple[dict, ...] = (
    {
        "id": "kjv", "name": "King James Version", "abbreviation": "KJV",
        "language": "English", "licence": "Public domain", "status": "installed",
        "bundled": True, "source": "Bundled with LVX",
        "attribution": "King James Version, public domain.",
        "copyright": "Public domain", "coverage": "full",
        "rights_status": "public-domain",
        "note": "Default translation. 66 books, 31,102 verses.",
    },
    {
        "id": "asv", "name": "American Standard Version", "abbreviation": "ASV",
        "language": "English", "licence": "Public domain (1901)", "status": "installed",
        "bundled": True, "source": "scrollmapper/bible_databases (ASV.json)",
        "attribution": "American Standard Version, public domain (1901).",
        "copyright": "Public domain (1901)", "coverage": "full",
        "rights_status": "public-domain",
        "note": "66 books, 31,086 verses. Some editions omit verses the KJV numbers.",
    },
    {
        "id": "web", "name": "World English Bible", "abbreviation": "WEB",
        "language": "English", "licence": "Public domain", "status": "importable",
        "bundled": False, "source": "Install an authorised public-domain JSON file",
        "attribution": "World English Bible, public domain.",
        "copyright": "Public domain", "coverage": "full",
        "rights_status": "public-domain",
        "note": "Use Install from file with a validated WEB corpus.",
    },
    {
        "id": "nkjv", "name": "New King James Version", "abbreviation": "NKJV",
        "language": "English", "licence": "Copyrighted; publisher-authorized distribution", "status": "installed",
        "bundled": True,
        "source": "Recovered from Pewbeam _up_/BibleTranslations/NKJV/NKJV_bible.json (N-1.14.2)",
        "source_identity": "NKJV",
        "source_edition": "Pewbeam NKJV translation dump",
        "attribution": "New King James Version, © 1982 Thomas Nelson. Distributed in VSL 1.0.1 under publisher authorization; copyright notice retained.",
        "copyright": "© 1982 Thomas Nelson.", "coverage": "full",
        "rights_status": "publisher-authorized-distribution",
        "note": "66 books, 1,189 chapters, 31,102 verse records; KJV-numbered in full. Bundled in VSL 1.0.1.",
    },
    {
        "id": "niv", "name": "New International Version", "abbreviation": "NIV",
        "language": "English", "licence": "Copyrighted; publisher-authorized distribution", "status": "installed",
        "bundled": True,
        "source": "Recovered from Pewbeam _up_/BibleTranslations/NIV/NIV_bible.json (N-1.14.2)",
        "source_identity": "NIV",
        "source_edition": "Pewbeam NIV translation dump",
        "attribution": "New International Version, © 1973, 1978, 1984, 2011 Biblica, Inc. Distributed in VSL 1.0.1 under publisher authorization; copyright notice retained.",
        "copyright": "© 1973, 1978, 1984, 2011 Biblica, Inc.", "coverage": "full",
        "rights_status": "publisher-authorized-distribution",
        "note": "66 books, 1,189 chapters, 31,087 verse records; 16 KJV-numbered verses are absent from this edition and are reported, never substituted. Bundled in VSL 1.0.1.",
    },
    {
        "id": "nlt", "name": "New Living Translation", "abbreviation": "NLT",
        "language": "English", "licence": "Copyrighted; publisher-authorized distribution", "status": "installed",
        "bundled": True,
        "source": "Recovered from Pewbeam _up_/BibleTranslations/NLT/NLT_bible.json (N-1.14.2)",
        "source_identity": "NLT",
        "source_edition": "Pewbeam NLT translation dump",
        "attribution": "New Living Translation, © 1996, 2004, 2015 Tyndale House Foundation. Distributed in VSL 1.0.1 under publisher authorization; copyright notice retained.",
        "copyright": "© 1996, 2004, 2015 Tyndale House Foundation.", "coverage": "full",
        "rights_status": "publisher-authorized-distribution",
        "note": "66 books, 1,189 chapters, 31,064 verse records; 40 KJV-numbered verses are absent from this edition, 2 edition verses fall outside the KJV numbering and are preserved. Bundled in VSL 1.0.1.",
    },
    {
        "id": "esv", "name": "English Standard Version", "abbreviation": "ESV",
        "language": "English", "licence": "Copyrighted; publisher-authorized distribution", "status": "installed",
        "bundled": True,
        "source": "Recovered from Pewbeam _up_/BibleTranslations/ESV/ESV_bible.json (N-1.14.2)",
        "source_identity": "ESV",
        "source_edition": "Pewbeam ESV translation dump",
        "attribution": "English Standard Version, © 2001 Crossway, a publishing ministry of Good News Publishers. Distributed in VSL 1.0.1 under publisher authorization; copyright notice retained.",
        "copyright": "© 2001 Crossway, a publishing ministry of Good News Publishers.", "coverage": "full",
        "rights_status": "publisher-authorized-distribution",
        "note": "66 books, 1,189 chapters, 31,086 verse records; 17 KJV-numbered verses are absent. Bundled in VSL 1.0.1 and included in semantic indexing.",
    },
    {
        "id": "nasb", "name": "New American Standard Bible", "abbreviation": "NASB",
        "language": "English", "licence": "Copyrighted; publisher-authorized distribution", "status": "installed",
        "bundled": True,
        "source": "Recovered from Pewbeam _up_/BibleTranslations/NASB/NASB_bible.json (N-1.14.2)",
        "source_identity": "NASB",
        "source_edition": "Pewbeam NASB translation dump",
        "attribution": "New American Standard Bible, © 1960, 1971, 1977, 1995, 2020 The Lockman Foundation. Distributed in VSL 1.0.1 under publisher authorization; copyright notice retained.",
        "copyright": "© 1960, 1971, 1977, 1995, 2020 The Lockman Foundation.", "coverage": "full",
        "rights_status": "publisher-authorized-distribution",
        "note": "66 books, 1,189 chapters, 31,090 verse records; 13 KJV-numbered verses are absent from this edition and are reported, never substituted. Bundled in VSL 1.0.1.",
    },
    {
        "id": "yoruba", "name": "Yoruba Bible", "abbreviation": "OYCB",
        "full_title": "Biblica® Open Yoruba Contemporary Bible™",
        "language": "Yoruba", "native_language": "Yorùbá", "language_code": "yor",
        "licence": "CC BY-SA 4.0", "status": "installed", "bundled": True,
        "source": "https://ebible.org/Scriptures/yor_usfm.zip",
        "source_page": "https://ebible.org/details.php?id=yor",
        "source_identity": "YORBIB / yor",
        "copyright": "© 2009, 2017 Biblica, Inc.",
        "attribution": "Biblica® Open Yoruba Contemporary Bible™, © 2009, 2017 Biblica, Inc. Used under CC BY-SA 4.0.",
        "coverage": "full", "rights_status": "open-licence-verified",
        "note": "Complete 66-book OYCB corpus; 16 KJV-numbered verses are absent from the edition and are reported, never substituted.",
    },
    {
        "id": "igbo", "name": "Igbo Bible", "abbreviation": "BIUO",
        "full_title": "Biblica® Baịbụlụ Nsọ nʼIgbo Ndị Ugbu a nke dịrị onye ọbụla ịgụ",
        "language": "Igbo", "native_language": "Igbo", "language_code": "ibo",
        "licence": "CC BY-SA 4.0", "status": "installed", "bundled": True,
        "source": "https://ebible.org/Scriptures/ibo_usfm.zip",
        "source_page": "https://ebible.org/details.php?id=ibo",
        "source_identity": "IBOBIB / ibo",
        "copyright": "© 1980, 1988, 2019, 2020 Biblica, Inc.",
        "attribution": "Biblica® Baịbụlụ Nsọ nʼIgbo Ndị Ugbu a nke dịrị onye ọbụla ịgụ, © 1980, 1988, 2019, 2020 Biblica, Inc. Used under CC BY-SA 4.0.",
        "coverage": "full", "rights_status": "open-licence-verified",
        "note": "Complete 66-book BIUO corpus; 31,103 verse records aligned to the canonical book order.",
    },
    {
        "id": "hausa", "name": "Hausa Bible", "abbreviation": "BSRK",
        "full_title": "Biblica® Buɗaɗɗen Littafi Mai Tsarki, Sabon Rai Don Kowa™",
        "language": "Hausa", "native_language": "Hausa", "language_code": "hau",
        "licence": "CC BY-SA 4.0", "status": "installed", "bundled": True,
        "source": "https://ebible.org/Scriptures/hausa_usfm.zip",
        "source_page": "https://ebible.org/details.php?id=hausa",
        "source_identity": "HAUBIB / hausa",
        "copyright": "© 2009, 2020 Biblica, Inc.",
        "attribution": "Biblica® Buɗaɗɗen Littafi Mai Tsarki, Sabon Rai Don Kowa™, © 2009, 2020 Biblica, Inc. Used under CC BY-SA 4.0.",
        "coverage": "full", "rights_status": "open-licence-verified",
        "note": "Complete 66-book BSRK corpus; 16 KJV-numbered verses are absent from the edition and are reported, never substituted.",
    },
)

ALIASES = {
    "kjv": "kjv", "king james": "kjv", "king james version": "kjv",
    "king james bible": "kjv", "authorised version": "kjv",
    "authorized version": "kjv", "authorised king james": "kjv",
    "av": "kjv", "authorized king james": "kjv",
    "asv": "asv", "american standard": "asv",
    "american standard version": "asv", "web": "web", "world english": "web",
    "world english bible": "web", "nkjv": "nkjv", "new king james": "nkjv",
    "new king james version": "nkjv", "niv": "niv",
    "new international": "niv", "new international version": "niv",
    "nlt": "nlt", "new living": "nlt",
    "new living translation": "nlt", "esv": "esv",
    "english standard": "esv", "english standard version": "esv",
    "nasb": "nasb", "new american standard": "nasb",
    "new american standard bible": "nasb", "yoruba": "yoruba",
    "yoruba bible": "yoruba", "yoruba version": "yoruba",
    "igbo": "igbo", "igbo bible": "igbo", "igbo version": "igbo",
    "hausa": "hausa", "hausa bible": "hausa", "hausa version": "hausa",
    "oycb": "yoruba", "yorbib": "yoruba", "yor": "yoruba",
    "open yoruba": "yoruba", "open yoruba contemporary": "yoruba",
    "open yoruba contemporary bible": "yoruba",
    "yoruba contemporary": "yoruba", "yoruba contemporary bible": "yoruba",
    "biuo": "igbo", "ibobib": "igbo", "ibo": "igbo",
    "open igbo": "igbo", "open igbo contemporary": "igbo",
    "open igbo contemporary bible": "igbo",
    "igbo contemporary": "igbo", "igbo contemporary bible": "igbo",
    "bsrk": "hausa", "haubib": "hausa",
    "sabon rai don kowa": "hausa",
    "open hausa": "hausa", "open hausa contemporary": "hausa",
    "open hausa contemporary bible": "hausa",
    "hausa contemporary": "hausa", "hausa contemporary bible": "hausa",
}

_META_KEYS = {
    "title": "title", "name": "title", "translation": "title",
    "language": "language", "licence": "licence", "license": "licence",
    "source": "source", "attribution": "attribution", "copyright": "attribution",
    "note": "note", "abbreviation": "abbreviation", "abbr": "abbreviation",
    "full_title": "full_title", "native_language": "native_language",
    "language_code": "language_code", "iso": "language_code",
    "source_identity": "source_identity", "source_page": "source_page",
    "copyright": "copyright", "coverage": "coverage",
    "rights_status": "rights_status",
}


def _catalog_entry(translation: str) -> dict:
    key = str(translation or "").lower()
    for row in CATALOG:
        if row["id"] == key:
            return dict(row)
    return {"id": key, "name": key.upper(), "abbreviation": key.upper(),
            "language": "Unknown", "licence": "Unknown", "status": "importable",
            "bundled": False, "source": "Imported file",
            "attribution": "", "note": ""}


def _sidecar_path(key: str) -> Path | None:
    for directory in search_dirs():
        path = Path(directory) / f"{key}.meta.json"
        if path.is_file():
            return path
    return None


def _imported_metadata(key: str) -> dict:
    path = _sidecar_path(key)
    if path is None:
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}
    meta = dict(raw.get("metadata") or {}) if isinstance(raw.get("metadata"), dict) else {}
    meta.update({key: value for key, value in raw.items() if key != "metadata"})
    return meta


def catalog(imported: list[str] | None = None,
            directory: Path | None = None) -> list[dict]:
    """Return the catalogue with current install state filled in."""

    installed = set(imported if imported is not None else available_translations())
    rows = []
    for row in CATALOG:
        item = dict(row)
        if item["id"] in installed:
            item["status"] = "installed"
            metadata = _imported_metadata(item["id"])
            item.update({key: value for key, value in metadata.items()
                         if key in _META_KEYS.values() and value})
            if metadata.get("title"):
                item["name"] = str(metadata["title"])
        elif item["status"] == "installed":
            item["status"] = "available"
        rows.append(item)
    known = {item["id"] for item in rows}
    for key in sorted(installed - known):
        item = _catalog_entry(key)
        item["status"] = "installed"
        item.update({name: value for name, value in _imported_metadata(key).items()
                     if name in _META_KEYS.values() and value})
        item["name"] = str(item.get("title") or item["name"])
        rows.append(item)
    return rows


#: Validated recognitions of what Nemotron returns for a spoken edition name.
#: They resolve only inside a translation-selection command (see
#: ``vsl.asr.translation_commands``), so a coincidental word is never rewritten.
VARIANTS: dict[str, str] = {
    "yuba": "yoruba",
    "yuba bible": "yoruba",
    "yuba version": "yoruba",
    "yorooba": "yoruba",
    "youruba": "yoruba",
    "yoroba": "yoruba",
    # Nigerian-English "Yoruba" as Nemotron writes it.  These two are ordinary
    # words, so they are also listed in COMMAND_ONLY_VARIANTS below.
    "yoga": "yoruba",
    "yoga bible": "yoruba",
    "yoga version": "yoruba",
    "yuga": "yoruba",
    "yuga bible": "yoruba",
    "yuga version": "yoruba",
}

#: Variants that are also everyday words ("we are doing yoga tomorrow").  On
#: their own they never select an edition: they need an explicit selection
#: verb ("give me", "switch to", "use", "display in", …) or an explicit edition
#: word ("Yoga Bible").  See ``vsl.asr.translation_commands``.
COMMAND_ONLY_VARIANTS = frozenset({"yoga", "yuga"})

#: Fuzzy matching is a last resort: whole-phrase similarity, a minimum length,
#: and a required margin over the runner-up edition. A close second edition is
#: reported as ambiguity, never guessed.
FUZZY_MIN_LENGTH = 6
FUZZY_THRESHOLD = 0.88
FUZZY_MARGIN = 0.06

_PUNCTUATION = re.compile(r"[^0-9a-z\u00c0-\u024f\s]")
_KIND_SUFFIX = re.compile(
    r"(?:\s+(?:contemporary\s+)?(?:bible|translation|version))+$")


@dataclass(frozen=True)
class Resolution:
    """One translation-name resolution and the evidence for it."""

    translation: str = ""
    method: str = ""
    matched: str = ""
    confidence: float = 0.0
    candidates: tuple[str, ...] = ()

    @property
    def ambiguous(self) -> bool:
        return not self.translation and bool(self.candidates)


def normalize_name(name: str) -> str:
    """Comparison form: case, punctuation, ampersands and whitespace only."""

    text = str(name or "").casefold().replace("&", " and ")
    text = _PUNCTUATION.sub(" ", text)
    text = " ".join(text.split())
    return text.removeprefix("the ").strip()


def _strip_kind(text: str) -> str:
    """Drop stacked edition suffixes: "New King James Version Bible" -> name."""

    return _KIND_SUFFIX.sub("", text).strip()


#: Built once from the static catalogue; the registry is the single source.
_CANONICAL = {normalize_name(row["name"]): row["id"] for row in CATALOG}
_ABBREVIATIONS = {normalize_name(row["abbreviation"]): row["id"]
                  for row in CATALOG}
_TABLES = ((_CANONICAL, "canonical"), (_ABBREVIATIONS, "abbreviation"),
           (ALIASES, "alias"))


def resolve_spoken(name: str) -> Resolution:
    """Resolve a spoken edition name to a canonical translation id.

    Priority is fixed: canonical name, catalogue abbreviation, approved alias,
    normalized phrase (the same lookups after dropping a trailing
    Bible/translation/version), validated ASR variant, then an unambiguous fuzzy
    match. Fuzzy never returns a guess when two editions are close.
    """

    raw = normalize_name(name)
    if not raw:
        return Resolution()
    stripped = _strip_kind(raw)
    keys = [raw, stripped]
    # "K J V": only a run of single letters is joined, so a real multi-word
    # name can never be collapsed into a different alias.
    tokens = stripped.split()
    if len(tokens) >= 2 and all(len(part) == 1 for part in tokens):
        keys.append("".join(tokens))

    for table, method in _TABLES:
        for key in keys:
            if key in table:
                return Resolution(table[key], method, key, 1.0)
    for key in keys:
        if key in VARIANTS:
            return Resolution(VARIANTS[key], "variant", key, 0.95)

    # Fuzzy: whole-phrase similarity to every registered form. Restricted to an
    # edition-name-sized phrase so contained names are never scored as one.
    probe = stripped or raw
    if (len(probe) < FUZZY_MIN_LENGTH or len(probe) > 40
            or len(probe.split()) > 4 or any(ch.isdigit() for ch in probe)):
        return Resolution()
    scored: list[tuple[float, str, str]] = []
    for table, _method in _TABLES:
        for candidate, translation in table.items():
            if len(candidate) < FUZZY_MIN_LENGTH:
                continue
            score = SequenceMatcher(None, probe, candidate, autojunk=False).ratio()
            if score >= FUZZY_THRESHOLD:
                scored.append((score, candidate, translation))
    if not scored:
        return Resolution()
    scored.sort(key=lambda item: (-item[0], item[1]))
    best_score, best_text, best_translation = scored[0]
    rivals = [(score, text, translation) for score, text, translation in scored
              if translation != best_translation]
    if rivals and best_score - rivals[0][0] < FUZZY_MARGIN:
        candidates = tuple(sorted({best_translation, rivals[0][2]}))
        return Resolution(candidates=candidates, method="fuzzy",
                          matched=best_text, confidence=best_score)
    return Resolution(best_translation, "fuzzy", best_text, best_score)


def resolve_name(name: str) -> str:
    """Resolve an explicit translation name/abbreviation to its id."""

    return resolve_spoken(name).translation


def display_name(translation: str) -> str:
    """Return the catalogue name for one translation id."""

    key = str(translation or "").lower()
    for row in CATALOG:
        if row["id"] == key:
            return str(row["name"])
    return key.upper()


def canonical_structure() -> dict:
    """The KJV book/chapter/verse identity every imported corpus must share."""

    from .corpus import corpus

    store = corpus("kjv")
    chapters = {book: tuple(store.chapters(book)) for book in store.books}
    verses = {
        (book, chapter): tuple(record.verse for record in store.verses_in(book, chapter))
        for book in store.books for chapter in chapters[book]
    }
    return {
        "books": tuple(store.books),
        "chapters": chapters,
        "verses": verses,
    }


def _metadata(payload: dict) -> tuple[dict, str]:
    meta = {}
    for raw_key, target in _META_KEYS.items():
        value = payload.get(raw_key)
        if isinstance(value, str) and value.strip():
            meta.setdefault(target, value.strip())
    if not str(payload.get("id") or "").strip() and not meta.get("title"):
        return meta, "the file needs an id or title"
    if not meta.get("language"):
        return meta, "the file needs a language"
    if not meta.get("licence"):
        return meta, "the file needs a licence/license field"
    if not (meta.get("source") or meta.get("attribution")):
        return meta, "the file needs a source or attribution field"
    return meta, ""


def validate_payload(payload: dict) -> dict:
    """Validate a complete corpus and return a reviewable report.

    Missing verses are counted and sampled, but not filled. Duplicate ids,
    unknown books/chapters, non-positive verse numbers, empty text, damaged
    encoding and metadata gaps are rejected before installation.
    """

    if not isinstance(payload, dict):
        return {"ok": False, "error": "the file is not a JSON object"}
    meta, error = _metadata(payload)
    if error:
        return {"ok": False, "error": error}
    books = payload.get("books")
    verses = payload.get("verses")
    if not isinstance(books, list) or not books or not all(isinstance(b, str) for b in books):
        return {"ok": False, "error": "missing a string book list"}
    if not isinstance(verses, list) or len(verses) < 1000:
        return {"ok": False, "error": "missing verse rows"}

    canonical = canonical_structure()
    canonical_books = set(canonical["books"])
    if len(set(books)) != len(books):
        return {"ok": False, "error": "the book list contains duplicates"}
    missing_books = sorted(canonical_books - set(books))
    unknown_books = sorted(set(books) - canonical_books)
    if unknown_books:
        return {"ok": False, "error": f"unknown book(s): {', '.join(unknown_books[:4])}"}
    if missing_books:
        return {"ok": False, "error": f"missing canonical book(s): {', '.join(missing_books[:4])}"}

    seen: set[tuple[str, int, int]] = set()
    by_chapter: dict[tuple[str, int], list[int]] = {}
    missing_samples: list[str] = []
    duplicate_samples: list[str] = []
    extra_samples: list[str] = []
    extra_verses = 0
    canonical_keys = {
        (book, chapter, verse)
        for book in canonical["books"]
        for chapter in canonical["chapters"][book]
        for verse in canonical["verses"][(book, chapter)]
    }
    for row in verses:
        if not isinstance(row, list) or len(row) != 4:
            return {"ok": False, "error": "each verse must be [book, chapter, verse, text]"}
        book, chapter, verse, text = row
        if book not in canonical_books:
            return {"ok": False, "error": f"verse has an unknown book: {book!r}"}
        if not isinstance(chapter, int) or isinstance(chapter, bool):
            return {"ok": False, "error": "a verse has a non-integer chapter"}
        if not isinstance(verse, int) or isinstance(verse, bool) or verse < 1:
            return {"ok": False, "error": "a verse has an invalid verse number"}
        if chapter not in canonical["chapters"][book]:
            return {"ok": False, "error": f"{book} has an invalid chapter {chapter}"}
        if not isinstance(text, str) or not text.strip():
            return {"ok": False, "error": f"{book} {chapter}:{verse} has no text"}
        if "\x00" in text or "\ufffd" in text:
            return {"ok": False, "error": f"{book} {chapter}:{verse} has damaged text encoding"}
        if any(ord(ch) < 32 and ch not in "\n\r\t" for ch in text):
            return {"ok": False, "error": f"{book} {chapter}:{verse} has control characters"}
        key = (book, chapter, verse)
        if key in seen:
            if len(duplicate_samples) < 8:
                duplicate_samples.append(f"{book} {chapter}:{verse}")
            continue
        seen.add(key)
        by_chapter.setdefault((book, chapter), []).append(verse)
        if key not in canonical_keys:
            extra_verses += 1
            if len(extra_samples) < 8:
                extra_samples.append(f"{book} {chapter}:{verse}")
    if duplicate_samples:
        return {"ok": False,
                "error": "duplicate verse references: " + ", ".join(duplicate_samples)}

    chapters = 0
    for book in canonical["books"]:
        canonical_chapters = canonical["chapters"][book]
        present_chapters = sorted(ch for (name, ch) in by_chapter if name == book)
        if present_chapters != list(canonical_chapters):
            missing = sorted(set(canonical_chapters) - set(present_chapters))
            extra = sorted(set(present_chapters) - set(canonical_chapters))
            detail = []
            if missing:
                detail.append(f"missing chapter(s) {missing[:4]}")
            if extra:
                detail.append(f"extra chapter(s) {extra[:4]}")
            return {"ok": False, "error": f"{book}: " + ", ".join(detail)}
        for chapter in canonical_chapters:
            numbers = sorted(by_chapter.get((book, chapter), []))
            if not numbers:
                return {"ok": False, "error": f"{book} {chapter} has no verses"}
            if numbers[0] != 1:
                return {"ok": False, "error": f"{book} {chapter} does not start at verse 1"}
            chapters += 1

    missing = canonical_keys - seen
    for book, chapter, verse in sorted(missing):
        if len(missing_samples) < 20:
            missing_samples.append(f"{book} {chapter}:{verse}")
    missing_ratio = len(missing) / max(1, len(canonical_keys))
    if missing_ratio > 0.05:
        return {"ok": False,
                "error": f"{len(missing)} of {len(canonical_keys)} canonical verses are missing; "
                         "this looks structurally incomplete"}

    return {
        "ok": True,
        "error": "",
        "metadata": meta,
        "report": {
            "books": len(canonical["books"]),
            "chapters": chapters,
            "verses": len(seen),
            "canonical_verses": len(canonical_keys),
            "missing_verses": len(missing),
            "missing_samples": missing_samples,
            "extra_verses": extra_verses,
            "extra_samples": extra_samples,
            "duplicate_references": 0,
            "language": meta.get("language", ""),
            "licence": meta.get("licence", ""),
            "source": meta.get("source", ""),
        },
    }


def _validate_payload(payload: dict) -> tuple[bool, str]:
    """Backward-compatible boolean form used by older callers/tests."""

    result = validate_payload(payload)
    return bool(result.get("ok")), str(result.get("error") or "")


def _safe_id(value: str) -> str:
    key = str(value or "").lower().strip()
    return "".join(ch for ch in key if ch.isalnum() or ch in "-_")


def _write_json_atomic(path: Path, payload: dict) -> None:
    temporary = path.with_suffix(path.suffix + ".part")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
                          encoding="utf-8")
    os.replace(temporary, path)


def install_file(source: Path, destination: Path, translation_id: str = "") -> dict:
    """Validate a corpus, copy it in, and make it visible to the corpus loader.

    The source is never activated when validation fails, so an incomplete file
    cannot replace a working translation. Returns a result dictionary suitable
    for showing to the operator.

    Interactive callers that must not block the Qt thread use :func:`stage_file`
    on a worker and :func:`register` on the GUI thread instead.
    """

    result = stage_file(source, destination, translation_id)
    if result.get("ok"):
        register(destination)
    return result


def stage_file(source: Path, destination: Path, translation_id: str = "") -> dict:
    """Validate a corpus and write it, without touching the global registry.

    File reading, JSON parsing and canonical validation are the expensive part
    of an install (a full 31,000-verse corpus takes hundreds of milliseconds),
    so they are safe to run on a worker thread. Nothing here mutates module
    state; :func:`register` performs the one registry change on the GUI thread.
    """

    source = Path(source)
    destination = Path(destination)
    try:
        payload = json.loads(source.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        return {"ok": False, "error": f"Could not read the JSON corpus: {exc}"}
    validation = validate_payload(payload)
    if not validation.get("ok"):
        return {"ok": False, "error": validation.get("error") or "invalid corpus"}
    meta = dict(validation["metadata"])
    key = _safe_id(translation_id or str(payload.get("id") or meta.get("title") or source.stem))
    if not key or key in ("book_aliases",):
        return {"ok": False, "error": "The corpus needs a valid translation id"}
    if key in ("kjv", "asv"):
        return {"ok": False, "error": "The bundled translations cannot be replaced"}

    canonical = canonical_structure()
    canonical_books = list(canonical["books"])
    rows = [
        [str(book), int(chapter), int(verse), str(text)]
        for book, chapter, verse, text in payload["verses"]
    ]
    book_index = {book: index for index, book in enumerate(canonical_books)}
    rows.sort(key=lambda row: (book_index[row[0]], row[1], row[2]))
    normalized = dict(payload)
    normalized.update({
        "id": key,
        "translation": key,
        "title": meta.get("title") or key.upper(),
        "name": meta.get("title") or key.upper(),
        "language": meta["language"],
        "license": meta["licence"],
        "licence": meta["licence"],
        "source": meta.get("source") or "",
        "attribution": meta.get("attribution") or "",
        "books": canonical_books,
        "verses": rows,
    })
    normalized.setdefault("note", "Imported by the operator; licence recorded in metadata.")
    validation["report"]["translation"] = key
    validation["report"]["metadata"] = dict(meta)
    validation["report"]["validated_at"] = _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")

    destination.mkdir(parents=True, exist_ok=True)
    target = destination / f"{key}.json"
    sidecar = destination / f"{key}.meta.json"
    try:
        _write_json_atomic(target, normalized)
        sidecar_payload = dict(meta)
        sidecar_payload.update({
            "id": key,
            "validation": validation["report"],
        })
        _write_json_atomic(sidecar, sidecar_payload)
    except OSError as exc:
        for path in (target, sidecar):
            try:
                path.with_suffix(path.suffix + ".part").unlink(missing_ok=True)
            except OSError:
                pass
        return {"ok": False, "error": f"Could not install the corpus: {exc}"}
    return {
        "ok": True,
        "id": key,
        "path": str(target),
        "verses": len(rows),
        "books": len(canonical_books),
        "metadata": dict(meta),
        "validation": validation["report"],
    }


def register(directory: Path) -> None:
    """Make a staged translation directory visible to the corpus loader."""

    add_search_dir(Path(directory))
    unload()


def remove_file(translation_id: str, directory: Path) -> dict:
    key = _safe_id(translation_id)
    if key in ("kjv", "asv"):
        return {"ok": False, "error": "Bundled translations cannot be removed"}
    path = Path(directory) / f"{key}.json"
    if not path.is_file():
        return {"ok": False, "error": "That translation is not installed"}
    try:
        path.unlink()
        (Path(directory) / f"{key}.meta.json").unlink(missing_ok=True)
    except OSError as exc:
        return {"ok": False, "error": f"Could not remove the corpus: {exc}"}
    unload()
    return {"ok": True, "id": key}


def copy_directory(directory: Path) -> None:
    add_search_dir(Path(directory))
