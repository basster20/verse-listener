"""Reading-declaration parsing built on VSL's existing reference resolver.

No book catalog, number parser or reference resolver is duplicated here.  The
speech is reduced to the reference portion by removing the reading-intent
phrasing, then ``classify_reference`` validates the chapter/verses against the
authoritative corpus.  A declaration is deliberately stricter than a passive
reference mention: it needs reading intent, a strict bare reference, or an
active chapter context for a start/range refinement.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..retrieval.reference import (
    REFERENCE_VALID,
    classify_reference,
    expand_number_words,
)

# Reading-intent phrases.  They are used only to decide whether a sentence is
# an announcement, never to resolve a book or number.
_INTENT = re.compile(
    r"\b(?:"
    r"we\s+are\s+(?:reading|looking\s+at|in|taking)|"
    r"we're\s+(?:reading|looking\s+at|in|taking)|"
    r"our\s+(?:reading|text)(?:\s+today)?\s+is|"
    r"the\s+reading\s+is|"
    r"(?:let's|let\s+us)\s+(?:read|go\s+to|turn\s+to|begin|start|look\s+at|continue\s+reading)|"
    r"turn\s+with\s+me\s+to|"
    r"open(?:\s+your\s+bibles?)?(?:\s+to)?|"
    r"read\s+from|start\s+reading|begin\s+reading|"
    r"take\s+your\s+bibles?\s+(?:and\s+)?(?:turn\s+)?to|"
    r"we\s+will\s+(?:start|begin|be\s+in)|we\s+are\s+starting|we\s+begin|"
    r"we\s+are\s+taking|"
    r"continue\s+reading|picking\s+it\s+up|"
    r"starting\s+(?:at|from)\s+verse|from\s+verse|"
    r"start\s+(?:at|from)\s+(?:the\s+)?(?:verse\s+)?"
    r"(?:\d+|[a-z]+(?:\s+[a-z]+)?)\s+verse|"
    r"begin\s+(?:at|from)\s+(?:the\s+)?(?:verse\s+)?"
    r"(?:\d+|[a-z]+(?:\s+[a-z]+)?)\s+verse"
    r")\b",
    re.IGNORECASE,
)

# Longest first.  The loop removes an intent prefix once, then strips a leading
# connector ("from the book of", "in", ...), leaving the reference itself.
_PREFIXES = (
    "we are reading from",
    "we're reading from",
    "we are reading",
    "we're reading",
    "we are looking at",
    "we're looking at",
    "we are in",
    "we're in",
    "we are taking",
    "we're taking",
    "our reading is from",
    "our reading is",
    "our text today is",
    "our text is",
    "the reading is from",
    "the reading is",
    "we will be in",
    "we will start at",
    "we will start from",
    "we will begin at",
    "we will begin from",
    "we are starting at",
    "we are starting from",
    "we begin at",
    "we begin from",
    "let's continue reading",
    "let us continue reading",
    "continue reading",
    "let's read",
    "let us read",
    "let's go to",
    "let us go to",
    "let's turn to",
    "let us turn to",
    "let's begin with",
    "let us begin with",
    "let's begin from",
    "let us begin from",
    "let's begin at",
    "let us begin at",
    "let's start from",
    "let us start from",
    "let's start at",
    "let us start at",
    "let's look at",
    "let us look at",
    "turn with me to",
    "take your bible and turn to",
    "take your bibles and turn to",
    "take your bible to",
    "take your bibles to",
    "open your bible to",
    "open your bibles to",
    "open bible to",
    "open",
    "read from",
    "start reading from",
    "begin reading from",
    "start reading",
    "begin reading",
    "we are picking it up at",
    "we're picking it up at",
    "picking it up at",
    "starting at",
    "starting from",
    "start at",
    "start from",
    "begin at",
    "begin from",
    "from",
)

_CONNECTORS = re.compile(
    r"^(?:from\s+(?:the\s+)?(?:book\s+of\s+)?|the\s+book\s+of\s+|"
    r"in\s+|with\s+|at\s+|to\s+)",
    re.IGNORECASE,
)

# A verse marker followed/preceded by a number.  "verses 3 to 7" and
# "the third verse" both produce one marker; the expanded number words are
# supplied by the existing reference normaliser.
# The pre-marker form is restricted to "the third verse" (expanded to
# "the 3 verse").  A bare "20 verse" is the chapter number followed by the
# next verse marker in "Genesis 20 verse 3", not a second verse number.
_MARKER = re.compile(
    r"\b(?:(?:verses?|vs\.?|v\.?)\s+(\d+)|(?:\bthe\s+)(\d+)\s+(?:verses?|vs\.?|v\.?))\b",
    re.IGNORECASE,
)
_RANGE = re.compile(
    r"\b(?:verses?|vs\.?|v\.?)\s+(\d+)\s*"
    r"(?:to|through|until|up\s+to|down\s+to|and)\s*"
    r"(?:the\s+)?(?:verses?\s+)?(\d+)\b",
    re.IGNORECASE,
)
_END_CUE = re.compile(
    r"\b(?:down\s+to|up\s+to|ending\s+(?:at|with)|stop\s+at|finish\s+at|"
    r"continue\s+(?:to|through|until)|through|until)\b",
    re.IGNORECASE,
)

@dataclass(frozen=True)
class ReadingDeclaration:
    """One validated reading declaration.

    ``book`` and ``chapter`` identify the complete chapter scope.  The
    announced range is metadata only: the aligner may still re-anchor anywhere
    in the chapter when stronger evidence requires it.
    """

    book: str
    chapter: int
    start_verse: int
    end_verse: int | None
    explicit_start: bool
    explicit_end: bool
    end_only: bool
    refinement: bool
    spoken: str

    @property
    def initial_reference(self) -> str:
        return f"{self.book} {self.chapter}:{self.start_verse}"

    @property
    def range_reference(self) -> str:
        if self.end_verse is None:
            return ""
        return f"{self.book} {self.chapter}:{self.start_verse}-{self.end_verse}"

    def as_dict(self) -> dict:
        return {
            "book": self.book,
            "chapter": self.chapter,
            "startVerse": self.start_verse,
            "endVerse": self.end_verse,
            "explicitStart": self.explicit_start,
            "explicitEnd": self.explicit_end,
            "endOnly": self.end_only,
            "refinement": self.refinement,
            "initialReference": self.initial_reference,
            "rangeReference": self.range_reference,
            "spoken": self.spoken,
        }


def has_reading_intent(text: str) -> bool:
    return bool(_INTENT.search(str(text or "")))


def _normalise(text: str, language: str) -> str:
    value = " ".join(str(text or "").strip().strip(" .,!?:;").split()).casefold()
    return expand_number_words(value, language)


def _strip_intent(value: str) -> tuple[str, bool]:
    intent = has_reading_intent(value)
    for _ in range(3):
        changed = False
        for prefix in sorted(_PREFIXES, key=len, reverse=True):
            if value == prefix:
                value = ""
                changed = True
                break
            if value.startswith(prefix + " "):
                value = value[len(prefix):].strip()
                changed = True
                break
        if not changed:
            break
        new = _CONNECTORS.sub("", value).strip()
        if new != value:
            value = new
    return value, intent


def _marker_numbers(value: str) -> list[int]:
    return [int(first or second) for first, second in _MARKER.findall(value)]


def _validated(book: str, chapter: int, start: int, end: int | None,
               translation: str, language: str):
    if end is not None and end < start:
        return None
    suffix = (f"verses {start}-{end}" if end is not None
              else f"verse {start}")
    attempt = classify_reference(f"{book} {chapter} {suffix}", translation, language)
    if attempt.status != REFERENCE_VALID or attempt.reference is None:
        return None
    if attempt.reference.verse is None:
        return None
    return attempt.reference


def parse_declaration(
    text: str,
    translation: str = "kjv",
    language: str = "en",
    *,
    current_book: str = "",
    current_chapter: int = 0,
    current_verse: int = 0,
    current_start: int = 0,
    current_end: int | None = None,
) -> ReadingDeclaration | None:
    """Recognise and validate one chapter/start/range announcement.

    Returns ``None`` for ordinary speech, ambiguous refinements, and invalid
    ranges.  Validation is performed by the existing reference resolver
    against the installed corpus; no endpoint is clamped or substituted.
    """

    spoken = str(text or "").strip()
    if not spoken:
        return None
    value = _normalise(spoken, language)
    candidate, intent = _strip_intent(value)
    candidate = " ".join(candidate.split()).strip(" ,")

    attempt = classify_reference(candidate, translation, language)
    reference = (attempt.reference
                 if attempt.status == REFERENCE_VALID and attempt.reference is not None
                 else None)

    # A bare reference is acceptable only when the whole declaration is the
    # reference.  This rejects ordinary sentences that merely mention a
    # chapter; the resolver already requires an anchored match.
    if reference is None:
        if not intent or not candidate:
            return None
        if not (current_book and current_chapter):
            return None
        book, chapter = current_book, int(current_chapter)
        parsed_start = 0
        parsed_end = None
    else:
        book, chapter = reference.book, int(reference.chapter)
        parsed_start = int(reference.verse or 0)
        parsed_end = reference.end_verse

    markers = _marker_numbers(candidate)
    range_numbers = [tuple(int(item) for item in pair)
                     for pair in _RANGE.findall(candidate)]
    start = parsed_start or 0
    end = parsed_end
    explicit_start = bool(parsed_start)
    explicit_end = parsed_end is not None
    end_only = False

    if range_numbers:
        start, end = range_numbers[-1]
        explicit_start = True
        explicit_end = True
    elif len(markers) >= 2:
        start, end = markers[0], markers[-1]
        explicit_start = True
        explicit_end = True
    elif len(markers) == 1:
        number = markers[0]
        if parsed_start and parsed_start != number and _END_CUE.search(candidate):
            # "Genesis 20:3 down to verse 7" — the parsed verse is the
            # start, the marker is the announced end.
            start, end = parsed_start, number
            explicit_start = True
            explicit_end = True
        elif parsed_start and not parsed_end:
            start = parsed_start
        elif _END_CUE.search(candidate) and parsed_end is None:
            # A current-session refinement such as "continue down to verse 10".
            base = int(current_start or current_verse or 0)
            if base <= 0:
                return None
            start, end = base, number
            explicit_start = False
            explicit_end = True
            end_only = True
        else:
            start = number
            explicit_start = True

    if reference is None:
        # No explicit book/chapter: this is only a refinement of the active
        # session, and the marker supplied the position.
        if not markers:
            return None
    elif reference.verse is None and not markers:
        start = 1
        explicit_start = False
    elif reference.verse is None and markers:
        # -- explicit starting verse after a chapter reference -------------
        if start <= 0:
            start = markers[0]
            explicit_start = True
    if start <= 0:
        return None
    if end is None:
        end = parsed_end
    if end is not None:
        explicit_end = True

    validated = _validated(book, chapter, start, end, translation, language)
    if validated is None:
        return None
    return ReadingDeclaration(
        book=validated.book,
        chapter=int(validated.chapter),
        start_verse=int(start),
        end_verse=end,
        explicit_start=explicit_start,
        explicit_end=explicit_end,
        end_only=end_only,
        refinement=bool(current_book and current_chapter
                        and validated.book == current_book
                        and int(validated.chapter) == int(current_chapter)),
        spoken=spoken,
    )
