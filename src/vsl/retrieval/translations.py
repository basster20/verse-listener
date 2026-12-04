"""Bible translation catalogue, validation and local installer.

Only translations with a verified public-domain / redistribution basis are
listed as installable here. Copyrighted editions are reported as restricted and
are never fetched, scraped or activated by this module.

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
        "bundled": True, "source": "Bundled with VSL",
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
        "language": "English", "licence": "Copyrighted; licence required", "status": "restricted",
        "bundled": False, "source": "Publisher licence required",
        "attribution": "Publisher attribution required.",
        "copyright": "Copyrighted", "coverage": "full",
        "rights_status": "awaiting-authorization",
        "note": "Not redistributable with VSL and not downloaded without a licence.",
    },
    {
        "id": "niv", "name": "New International Version", "abbreviation": "NIV",
        "language": "English", "licence": "Copyrighted; licence required", "status": "restricted",
        "bundled": False, "source": "Publisher licence required",
        "attribution": "Publisher attribution required.",
        "copyright": "Copyrighted", "coverage": "full",
        "rights_status": "awaiting-authorization",
        "note": "Not redistributable with VSL and not downloaded without a licence.",
    },
    {
        "id": "nlt", "name": "New Living Translation", "abbreviation": "NLT",
        "language": "English", "licence": "Copyrighted; licence required", "status": "restricted",
        "bundled": False, "source": "Publisher licence required",
        "attribution": "Publisher attribution required.",
        "copyright": "Copyrighted", "coverage": "full",
        "rights_status": "awaiting-authorization",
        "note": "Not redistributable with VSL and not downloaded without a licence.",
    },
    {
        "id": "esv", "name": "English Standard Version", "abbreviation": "ESV",
        "language": "English", "licence": "Copyrighted; licence required", "status": "restricted",
        "bundled": False, "source": "Publisher licence required",
        "attribution": "Publisher attribution required.",
        "copyright": "Copyrighted", "coverage": "full",
        "rights_status": "not-authorized-for-ai",
        "note": "No ESV text may be sent to semantic/AI processing without written authorization.",
    },
    {
        "id": "nasb", "name": "New American Standard Bible", "abbreviation": "NASB",
        "language": "English", "licence": "Copyrighted; licence required", "status": "restricted",
        "bundled": False, "source": "Publisher licence required",
        "attribution": "Publisher attribution required.",
        "copyright": "Copyrighted", "coverage": "full",
        "rights_status": "awaiting-authorization",
        "note": "Not redistributable with VSL and not downloaded without a licence.",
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
    "asv": "asv", "american standard": "asv",
    "american standard version": "asv", "web": "web", "world english": "web",
    "world english bible": "web", "nkjv": "nkjv", "new king james": "nkjv",
    "new king james version": "nkjv", "niv": "niv",
    "new international version": "niv", "nlt": "nlt",
    "new living translation": "nlt", "esv": "esv",
    "english standard version": "esv", "nasb": "nasb",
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


def resolve_name(name: str) -> str:
    """Resolve an explicit translation name/abbreviation to its id."""

    text = " ".join(str(name or "").casefold().split())
    text = text.strip(" .,!?:;")
    text = text.removeprefix("the ").strip()
    text = re.sub(r"\s+contemporary\s+bible$", "", text).strip()
    text = re.sub(r"\s+(?:bible|translation|version)$", "", text).strip()
    if text in ALIASES:
        return ALIASES[text]
    # "K J V" and "A S V" are common Nemotron spellings of an acronym. Only
    # collapse when every token is one letter, so a multi-word edition name is
    # never joined into a different alias.
    letters = text.replace(" ", "")
    if (len(text.split()) >= 2
            and all(len(part) == 1 and part.isalpha() for part in text.split())
            and letters in ALIASES):
        return ALIASES[letters]
    text = re.sub(r"\s+(?:version|translation)$", "", text).strip()
    if text in ALIASES:
        return ALIASES[text]
    letters = text.replace(" ", "")
    if (len(text.split()) >= 2
            and all(len(part) == 1 and part.isalpha() for part in text.split())
            and letters in ALIASES):
        return ALIASES[letters]
    return ""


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
    """Validate a corpus and copy it into the writable translation directory.

    The source is never activated when validation fails, so an incomplete file
    cannot replace a working translation. Returns a result dictionary suitable
    for showing to the operator.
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
    add_search_dir(destination)
    unload()
    return {
        "ok": True,
        "id": key,
        "path": str(target),
        "verses": len(rows),
        "books": len(canonical_books),
        "metadata": dict(meta),
        "validation": validation["report"],
    }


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
