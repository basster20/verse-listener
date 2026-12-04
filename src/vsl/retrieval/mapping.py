"""Canonical ids -> display records.

VSL keeps three things apart and so does this module:

* the **positional identifier** a retrieval path returns (its row in the index),
* the **canonical verse** (``Book.Chapter.Verse``) that identifier maps to,
* the **display record** the operator interface renders (``Book Chapter:Verse[-End]``).

Keeping them apart is what lets the same candidate come from a shingle window,
a BM25 hit or an embedding row and still display identically.
"""

from __future__ import annotations

from .corpus import Corpus, VerseRecord


def canonical_id(book: str, chapter: int, verse: int) -> str:
    return f"{book}.{int(chapter)}.{int(verse)}"


def entry_key(translation: str, book: str, chapter: int, verse: int) -> str:
    """VSL dedupe key: ``translation-book-chapter-verse``."""

    return f"{translation}-{book}-{int(chapter)}-{int(verse)}"


def display_reference(book: str, chapter: int, verse: int, end_verse: int | None = None) -> str:
    """VSL reference text."""

    span = f"-{int(end_verse)}" if end_verse and int(end_verse) != int(verse) else ""
    return f"{book} {int(chapter)}:{int(verse)}{span}"


def _preview(text: str, limit: int = 96) -> str:
    return text if len(text) <= limit else text[: limit - 3].rstrip() + "…"


def verse_row(record: VerseRecord, *, translation: str, source: str, path: str,
              score: float | None = None, confidence: float | None = None,
              end_verse: int | None = None, text: str | None = None,
              rank: int = 0, evidence: dict | None = None) -> dict:
    """One QML row for a retrieved verse.

    ``index`` is ``-1`` because a retrieved verse is not one of the application's
    sample passages; the row carries its canonical ``id`` instead.
    """

    body = text if text is not None else record.text
    row = {
        "index": -1,
        "row": record.row,
        "id": record.id,
        "kind": "retrieval",
        "book": record.book,
        "chapter": record.chapter,
        "verse": record.verse,
        "endVerse": end_verse,
        "reference": display_reference(record.book, record.chapter, record.verse, end_verse),
        "text": body,
        "preview": _preview(body),
        "translation": translation.upper(),
        "source": source,
        "path": path,
        "score": None if score is None else round(float(score), 4),
        "confidence": None if confidence is None else round(float(confidence), 4),
        "hasConfidence": confidence is not None,
        "rank": rank,
        "selected": False,
        "current": False,
    }
    if evidence is not None:
        row["evidence"] = dict(evidence)
    return row


def map_candidates(candidates: list[dict], corpus: Corpus, *, translation: str,
                   source: str, path: str, end_verse: int | None = None) -> list[dict]:
    """Turn path results into display rows, dropping ids the corpus lacks.

    A path may return a positional row, a canonical id or a ``(book, chapter,
    verse)`` triple; the corpus is the authority on which of those exists and
    what text is displayed for it.
    """

    rows: list[dict] = []
    for rank, candidate in enumerate(candidates, start=1):
        record = None
        if candidate.get("row") is not None:
            record = corpus.by_row(int(candidate["row"]))
        if record is None and candidate.get("id"):
            # ``record_for_id`` also accepts the VSL book names
            # (``Psalm``, ``Song Of Solomon``) that the semantic map uses.
            record = corpus.record_for_id(str(candidate["id"]))
        if record is None and candidate.get("book") and candidate.get("chapter"):
            record = corpus.resolve(str(candidate["book"]), int(candidate["chapter"]),
                                    candidate.get("verse"))
        if record is None:
            continue
        evidence = dict(candidate.get("evidence") or {})
        semantic_id = candidate.get("semanticId")
        semantic_row = candidate.get("semanticRow")
        semantic_label = candidate.get("semanticLabel")
        if semantic_id is not None or semantic_row is not None:
            evidence.update({
                "semanticId": semantic_id,
                "semanticRow": semantic_row,
                "semanticLabel": semantic_label,
                "canonicalBookId": record.book,
                "corpusRow": record.row,
                "corpusVerseId": record.id,
                "presentationId": record.id,
            })
        row = verse_row(
            record,
            translation=translation,
            source=str(candidate.get("source") or source),
            path=str(candidate.get("path") or path),
            score=candidate.get("score"),
            confidence=candidate.get("confidence"),
            end_verse=candidate.get("endVerse", end_verse),
            rank=rank,
            evidence=evidence or None,
        )
        if "autoEligible" in candidate:
            row["autoEligible"] = candidate.get("autoEligible")
        rows.append(row)
    return rows


def merge_consecutive(rows: list[dict]) -> list[dict]:
    """Merge neighbouring verses of one direct reference into a range row.

    VSL display behaviour: consecutive verses in the same book, chapter
    and translation are joined, the last verse becomes ``endVerse`` and the
    texts are concatenated with a space.
    """

    if not rows:
        return []
    merged = [dict(rows[0])]
    for row in rows[1:]:
        head = merged[-1]
        consecutive = (
            row["book"] == head["book"]
            and row["chapter"] == head["chapter"]
            and row["translation"] == head["translation"]
            and int(row["verse"]) == int(head.get("endVerse") or head["verse"]) + 1
        )
        if not consecutive:
            merged.append(dict(row))
            continue
        head["endVerse"] = row["verse"]
        head["text"] = f"{head['text']} {row['text']}".strip()
        head["preview"] = _preview(head["text"])
    for row in merged:
        if row.get("chapterOnly"):
            # A chapter-only cue keeps its exact parsed reference. The first
            # verse supplies a preview, but the display must not claim the
            # speaker asked for verse 1.
            row["reference"] = f"{row['book']} {row['chapter']}"
            continue
        row["reference"] = display_reference(row["book"], row["chapter"], row["verse"],
                                             row.get("endVerse"))
    return merged
