"""Several references said in one breath.

Preachers often list the passages for a point before reading one of them:

    "Genesis chapter eight verse one, Genesis chapter nine verse eight to
     seventeen, you will see all I'm talking about there in Genesis chapter
     six seventeen to eighteen"

``classify_reference`` reads one reference per utterance and deliberately
refuses a second one rather than silently dropping it. This module reads the
whole list instead, so the first reference can go live and the others can wait
in the operator's queue: nothing is dropped and nothing is guessed.

It reuses the reference parser's own normalisation, book tables and corpus
validation. Every reference returned has a book named outright (no fuzzy
guess), an explicit verse, and exists in the corpus. A chapter-only mention is
never a list entry.

Spoken shapes it reads after each book (after number words become digits and
"chapter"/"verse" words are normalised away):

* ``8:1``, ``9:8-17``                       chapter and verse (range)
* ``6 17 to 18``, ``39 2 to 3``              chapter, then verse range
* ``26 from 12``, ``26 from 1 to 5``         "from verse twelve"
* ``2 26 from 12``                           "chapter two chapter twenty six":
                                             the speaker corrected the chapter
* ``... and 21 to 23`` / ``... and 9:8``     more verses of the same book
* ``21 to 3``                                spoken shorthand for 21-23
"""

from __future__ import annotations

import re
from functools import lru_cache

from . import book_names, spoken_variants
from .reference import (
    REFERENCE_VALID,
    Reference,
    ReferenceAttempt,
    classify_reference,
    normalise_reference_text,
)

#: At most this many references are read from one utterance.
MAX_REFERENCES = 8

_CV = re.compile(r"^(\d+):(\d+)(?:-(\d+))?$")
_RANGE = re.compile(r"^(\d+)-(\d+)$")
_NUM = re.compile(r"^\d+$")
_CONJUNCTIONS = frozenset({"and", "then", "also", "plus", "to"})
_RANGE_WORDS = frozenset({"to", "through", "till", "until", "-"})


def _is_number(token: str) -> bool:
    return bool(_NUM.match(token) or _RANGE.match(token) or _CV.match(token))


def _names_book(phrase: str) -> bool:
    """Whether ``phrase`` is exactly a book name (no fuzzy guess, no prose)."""

    hit = book_names.resolve(phrase)
    if hit is not None and not getattr(hit, "ambiguous_with", None):
        return True
    if spoken_variants.resolve(phrase) is not None:
        return True
    samuel = book_names.samuel_psalms(phrase)
    return bool(samuel and samuel[0])


def _book_at(tokens: list[str], index: int) -> int:
    """Tokens taken by a book name starting at ``index`` and followed by a number."""

    for size in (4, 3, 2, 1):
        end = index + size
        if end >= len(tokens) or not _is_number(tokens[end]):
            continue
        words = tokens[index:end]
        # A book number is a lone 1-3 in front of the name ("1 john"); any
        # other number, or a number inside the name, is not part of a book.
        if any(_is_number(word) for word in words[1:]):
            continue
        if _is_number(words[0]) and (words[0] not in ("1", "2", "3") or size == 1):
            continue
        if _names_book(" ".join(words)):
            return size
    return 0


def _join_ranges(tokens: list[str]) -> list[str]:
    """``17 to 18`` -> ``17-18`` and ``9:8 to 17`` -> ``9:8-17``."""

    joined: list[str] = []
    for token in tokens:
        if (len(joined) >= 2 and joined[-1] in _RANGE_WORDS and _NUM.match(token)
                and (_NUM.match(joined[-2]) or (_CV.match(joined[-2])
                                                and "-" not in joined[-2]))):
            joined.pop()
            joined[-1] = f"{joined[-1]}-{token}"
            continue
        joined.append(token)
    return joined


def _span(start: int, end: int | None) -> tuple[int, int | None] | None:
    """A verse span, reading "twenty one to three" as 21-23."""

    if end is None or end == start:
        return start, None
    if end < start and end < 10 <= start:
        end = start - start % 10 + end
    if end <= start:
        return None
    return start, end


def _numbers(token: str) -> tuple[int, int | None]:
    match = _RANGE.match(token)
    if match:
        return int(match.group(1)), int(match.group(2))
    return int(token), None


def _chain(tokens: list[str]) -> list[tuple[int, int, int | None, bool]]:
    """The chapter/verse items that follow one book name.

    The last field says the verse was introduced by "from" or followed a
    corrected chapter: a form the single-reference parser does not read.
    """

    tokens = _join_ranges(tokens)
    items: list[tuple[int, int, int | None, bool]] = []
    count = len(tokens)

    def add(chapter: int, start: int, end: int | None, cue: bool = False) -> bool:
        span = _span(start, end)
        if span is None:
            return False
        items.append((chapter, span[0], span[1], cue))
        return True

    lead: list[int] = []
    index = 0
    while index < count and _NUM.match(tokens[index]) and len(lead) < 3:
        lead.append(int(tokens[index]))
        index += 1
    following = tokens[index] if index < count else ""
    if not lead:
        match = _CV.match(following)
        if not match:
            return []
        chapter = int(match.group(1))
        if not add(chapter, int(match.group(2)),
                   int(match.group(3)) if match.group(3) else None):
            return []
        index += 1
    elif (following == "from" and index + 1 < count
          and (_NUM.match(tokens[index + 1]) or _RANGE.match(tokens[index + 1]))):
        # "chapter twenty six from verse twelve"; with two numbers before
        # "from" the first was a chapter the speaker corrected.
        chapter = lead[-1]
        if not add(chapter, *_numbers(tokens[index + 1]), cue=True):
            return []
        index += 2
    elif _CV.match(following):
        # "chapter two, chapter twenty six verse twelve": the numbers before
        # the full chapter and verse were abandoned.
        match = _CV.match(following)
        chapter = int(match.group(1))
        if not add(chapter, int(match.group(2)),
                   int(match.group(3)) if match.group(3) else None, cue=True):
            return []
        index += 1
    elif len(lead) == 1 and _RANGE.match(following):
        # "chapter six seventeen to eighteen": a range with no verse word.
        chapter = lead[0]
        if not add(chapter, *_numbers(following), cue=True):
            return []
        index += 1
    elif len(lead) == 2 and not _is_number(following):
        chapter = lead[0]
        add(chapter, lead[1], None)
    else:
        # A chapter on its own is not a verse, and three loose numbers
        # ("psalm one one nine") are not something to guess at.
        return []

    while index < count:
        position = index
        joined = tokens[position] in _CONJUNCTIONS
        if joined:
            position += 1
        if position >= count:
            break
        token = tokens[position]
        match = _CV.match(token)
        if match:
            chapter = int(match.group(1))
            if not add(chapter, int(match.group(2)),
                       int(match.group(3)) if match.group(3) else None):
                break
            index = position + 1
            continue
        if _RANGE.match(token):
            if not add(chapter, *_numbers(token)):
                break
            index = position + 1
            continue
        if _NUM.match(token):
            if not joined:
                # A bare number straight after a reference ("verse one one")
                # means the verse was still being said: trust none of it.
                items.pop()
                break
            after = tokens[position + 1] if position + 1 < count else ""
            if after and after not in _CONJUNCTIONS:
                break
            add(chapter, int(token), None)
            index = position + 1
            continue
        break
    return items


def _tokens(text: str, language: str) -> list[str]:
    value = normalise_reference_text(text, language)
    # The normaliser turns "from verse twelve" into "from:12"; a colon after
    # a word is not a chapter-and-verse separator.
    value = re.sub(r"(?<=[^\W\d_]):(?=\d)", " ", value)
    # "verse one and verse four" becomes "23:1:4": a second verse of the same
    # chapter, not a chapter-and-verse of its own.
    previous = None
    while previous != value:
        previous = value
        value = re.sub(r"(?<![\d:])(\d+):(\d+(?:-\d+)?):(?=\d)", r"\1:\2 and ", value)
    return value.split()


@lru_cache(maxsize=256)
def _find(text: str, translation: str,
          language: str) -> tuple[tuple[Reference, bool], ...]:
    tokens = _tokens(text, language)
    starts: list[tuple[int, int]] = []
    index = 0
    while index < len(tokens):
        size = _book_at(tokens, index)
        if size:
            starts.append((index, size))
            index += size
        else:
            index += 1
    found: list[tuple[Reference, bool]] = []
    seen: set[str] = set()
    for position, (start, size) in enumerate(starts):
        stop = starts[position + 1][0] if position + 1 < len(starts) else len(tokens)
        book = " ".join(tokens[start:start + size])
        for chapter, verse, end, cue in _chain(tokens[start + size:stop]):
            label = f"{book} {chapter}:{verse}" + (f"-{end}" if end else "")
            attempt = classify_reference(label, translation, language)
            reference = attempt.reference
            if (attempt.status != REFERENCE_VALID or reference is None
                    or reference.verse is None
                    or reference.alias_provenance == "catalog:fuzzy"):
                continue
            if reference.label in seen:
                continue
            seen.add(reference.label)
            found.append((reference, cue))
            if len(found) >= MAX_REFERENCES:
                return tuple(found)
    return tuple(found)


def find_references(text: str, translation: str = "kjv",
                    language: str = "en") -> list[Reference]:
    """Every complete, valid reference named in ``text``, in spoken order."""

    return [reference for reference, _cue in _found(text, translation, language)]


def _found(text: str, translation: str, language: str) -> list[tuple[Reference, bool]]:
    raw = " ".join(str(text or "").split())
    if not raw:
        return []
    return list(_find(raw, str(translation or "kjv").lower(), str(language or "en")))


#: How long a chapter number left at the end of one sentence may wait for the
#: "verse N" that finishes it in the next sentence.
SPLIT_GAP_SECONDS = 8.0


def dangling_chapter(text: str, translation: str = "kjv",
                     language: str = "en") -> tuple[int, str] | None:
    """A chapter number left at the end of a sentence, waiting for its verse.

    The recogniser sometimes ends a sentence in the middle of a reference:

        "in Genesis twenty eight thirteen to fifteen and thirty one" | "verse three"
        "twenty eight" | "verse thirteen"

    Returns ``(chapter, book)``. ``book`` is the corpus name when the sentence
    named it, or ``""`` for a number said on its own (the book on screen then
    applies). ``None`` when the sentence does not end on a chapter number.
    """

    tokens = _tokens(" ".join(str(text or "").split()), language)
    if not tokens or not _NUM.match(tokens[-1]):
        return None
    chapter = int(tokens[-1])
    if not 1 <= chapter <= 150:
        return None
    rest = tokens[:-1]
    if not rest or rest == ["and"]:
        return chapter, ""
    start = size = 0
    found = False
    index = 0
    while index < len(rest):
        width = _book_at(tokens, index)
        if width and index + width <= len(rest):
            start, size, found = index, width, True
            index += width
        else:
            index += 1
    if not found:
        return None
    between = rest[start + size:]
    # "... Genesis twenty eight" (the chapter is all that was said), or
    # "... Genesis 28:13-15 and thirty one" (a second chapter of that book).
    if between and not (between[-1] == "and"
                        and any(_is_number(token) for token in between[:-1])):
        return None
    attempt = classify_reference(f"{' '.join(tokens[start:start + size])} {chapter}",
                                 translation, language)
    reference = attempt.reference
    if (attempt.status != REFERENCE_VALID or reference is None
            or reference.verse is not None
            or reference.alias_provenance == "catalog:fuzzy"):
        return None
    return chapter, reference.book


def spoken_references(text: str, translation: str = "kjv", language: str = "en",
                      attempt: ReferenceAttempt | None = None) -> list[Reference]:
    """The references to use instead of the single-reference reading.

    Empty when the ordinary reading stands. Two or more references are a list:
    the first goes live and the rest are queued. One reference replaces the
    ordinary reading only where that reading found no verse and the reference
    used a form it does not read ("Genesis chapter twenty six from verse
    twelve"), or found the same book and chapter without the verse.
    """

    found = _found(text, translation, language)
    if len(found) >= 2:
        return [reference for reference, _cue in found]
    if len(found) == 1:
        reference, cue = found[0]
        attempt = attempt or classify_reference(text, translation, language)
        single = attempt.reference
        if attempt.status == REFERENCE_VALID and single is not None:
            same_chapter = (single.book == reference.book
                            and single.chapter == reference.chapter)
            if single.verse is None and (cue or same_chapter):
                return [reference]
            # "chapter six seventeen to eighteen" read as 6:17 alone: the
            # same verse, now with the end of the range that was said.
            if (same_chapter and single.verse == reference.verse
                    and single.end_verse is None and reference.end_verse):
                return [reference]
        elif cue:
            return [reference]
    return []
