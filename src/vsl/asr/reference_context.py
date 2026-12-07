"""Bounded multi-segment completion of a spoken Bible reference.

Nemotron's endpointing can split one announcement across finals:

    "Malachi"  -> pause ->  "Two, verse five"

Neither final is a complete reference, but together they are ``Malachi 2:5``.
This module keeps one small pending reference anchor and advances it only when
the next final is a compact chapter/verse declaration that the authoritative
``classify_reference`` resolver accepts against the installed corpus. It also
keeps the older chapter-only context (``"John chapter 3"`` -> ``"verse 16"``).

The accumulator is deliberately conservative:

* only finals create or advance context; partial hypotheses never do;
* the same ASR session is required;
* the anchor expires after :data:`MAX_GAP_SECONDS` of silence;
* continuation text may contain only reference words (numbers, chapter/verse
  markers and the conjunctions that join them), so ordinary commentary such as
  "two verses remain" cannot complete a reference;
* the resolved book/chapter/verse must exist in the installed corpus;
* a different book, a complete reference, or manual navigation replaces or
  invalidates the anchor.

No second book catalogue or parser lives here. Book identity, aliases, number
words, ranges and corpus bounds all come from ``vsl.retrieval.reference``.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass

from ..retrieval import book_names
from ..retrieval.reference import (
    CHAPTER_WORDS,
    NUMBER_WORDS,
    REFERENCE_VALID,
    VERSE_WORDS,
    classify_reference,
)

#: A five-second pause is the required minimum support, not an expiry point.
#: Twelve seconds retains the older chapter-only behaviour, which already used
#: a twelve-second bound, while remaining short enough that stale sermon
#: numbers cannot silently complete an old book name. Six-second pauses are
#: intentionally valid; context older than this is expired.
MAX_GAP_SECONDS = 12.0

#: The shortest pause the milestone requires; exposed so tests and reports can
#: state the policy without duplicating a magic number.
REQUIRED_MINIMUM_GAP_SECONDS = 5.0

#: Lead-ins that can introduce a book name without making the utterance a
#: complete reference. The book itself must still be the entire remainder, so
#: "Malachi was a prophet" is commentary, not an anchor.
_ANCHOR_LEAD_INS = (
    "we are reading from the book of",
    "we are reading from",
    "we're reading from",
    "we are reading",
    "we're reading",
    "our reading is from",
    "our text today is",
    "our text is",
    "we are looking at",
    "we're looking at",
    "we will be in",
    "we are in",
    "we're in",
    "let us go to",
    "let's go to",
    "lets go to",
    "go to",
    "turn with me to",
    "turn to",
    "open",
    "reading from",
    "reading",
    "the book of",
    "book of",
)

_ANCHOR_LEADINS = tuple(
    sorted({re.sub(r"\s+", " ", item).strip() for item in _ANCHOR_LEAD_INS},
           key=len, reverse=True)
)

_VERSE_CUE = re.compile(
    r"^(?:and\s+)?(?:verses?|vs\.?|v\.?)\s+(?P<span>.+)$",
    re.IGNORECASE,
)
_CHAPTER_CUE = re.compile(r"^chapters?\b", re.IGNORECASE)
_TRAILING_PUNCTUATION = " \t\r\n.,!?;:"
_JOINERS = {"and", "to", "through", "thru", "colon", "point"}
_NUMBER_TOKEN = re.compile(r"^\d{1,4}$")

#: Words a compact continuation may contain. Anything else (``remain``,
#: ``points``, ``another``, ``book`` ...) makes it commentary instead.
_ALLOWED_CUE_WORDS = (
    set(NUMBER_WORDS["en"])
    | {word.casefold() for word in CHAPTER_WORDS["en"]}
    | {word.casefold() for word in VERSE_WORDS["en"]}
    | {"hundred", "thousand", "the"}
    | _JOINERS
)


def _now(now: float | None = None) -> float:
    return time.monotonic() if now is None else float(now)


def _normalise(text: str) -> str:
    """Normalize only presentation punctuation/whitespace, never words."""

    value = str(text or "").strip()
    value = re.sub(r"[\u2010-\u2015]", "-", value)
    value = value.replace("...", " ").replace("\u2026", " ")
    value = re.sub(r"[-/]+", " ", value)
    value = re.sub(r"[.,!?;:]+", " ", value)
    return " ".join(value.split())


def _strip_lead_in(text: str) -> str:
    value = str(text or "").strip(_TRAILING_PUNCTUATION)
    lowered = value.casefold()
    changed = True
    while changed and value:
        changed = False
        for lead in _ANCHOR_LEADINS:
            if lowered == lead:
                return ""
            if lowered.startswith(lead + " "):
                value = value[len(lead):].strip(_TRAILING_PUNCTUATION)
                lowered = value.casefold()
                changed = True
                break
    return value


def _spoken_book(text: str) -> str:
    """Canonical book for one spoken book phrase, or ``""``.

    Bare Sam/Samuel has deliberately no alias; it goes through the same
    ordinal-aware classifier the reference resolver uses, so "Sam" anchors
    Psalms and "First Sam" anchors 1 Samuel exactly as in a full reference.
    """

    try:
        book = str(book_names.canonical(text) or "")
        if book:
            return book
        special = book_names.samuel_psalms(text)
    except Exception:  # noqa: BLE001 - a missing catalogue is not a match
        return ""
    return special[0] if special else ""


def book_anchor(text: str) -> str:
    """Return a canonical book when ``text`` is a standalone book mention.

    ``"Malachi"`` and ``"We are reading Malachi"`` are anchors.
    ``"Malachi was a prophet"`` is not: the remainder must be exactly a
    catalogued book identity.
    """

    candidate = _strip_lead_in(text)
    if not candidate:
        return ""
    return _spoken_book(candidate)


def _looks_like_cue(text: str) -> bool:
    """True when text is made only of reference words, not commentary."""

    words = _normalise(text).casefold().split()
    if not words:
        return False
    for word in words:
        if word in _ALLOWED_CUE_WORDS or _NUMBER_TOKEN.match(word):
            continue
        return False
    return True


def _mentions_book(text: str, book: str) -> bool:
    if not book:
        return False
    pattern = r"\b" + re.escape(book).replace(r"\ ", r"\s+") + r"\b"
    return re.search(pattern, _normalise(text), re.IGNORECASE) is not None


@dataclass(frozen=True)
class PendingReference:
    """One live book or chapter anchor, never a complete verse reference."""

    book: str
    chapter: int | None
    session_id: str
    text: str
    created: float
    generation: int
    translation: str = "kjv"

    @property
    def segment(self) -> str:
        return "chapter" if self.chapter is not None else "book"

    def as_dict(self) -> dict:
        return {
            "book": self.book,
            "chapter": self.chapter,
            "sessionId": self.session_id,
            "generation": self.generation,
            "translation": self.translation,
            "segment": self.segment,
        }


@dataclass(frozen=True)
class Continuation:
    """One accepted continuation and its authoritative resolved label."""

    query: str
    reason: str
    previous: str
    current: str
    book: str
    chapter: int | None
    segment: str
    gap_seconds: float
    generation: int
    complete: bool

    def as_dict(self) -> dict:
        return {
            "kind": "reference-continuation",
            "previous": self.previous,
            "current": self.current,
            "query": self.query,
            "reason": self.reason,
            "book": self.book,
            "chapter": self.chapter,
            "segment": self.segment,
            "gapSeconds": self.gap_seconds,
            "generation": self.generation,
            "complete": self.complete,
        }


@dataclass(frozen=True)
class Observation:
    """Outcome of feeding one final transcript to the accumulator."""

    action: str
    resume: int
    pending: PendingReference | None = None
    continuation: Continuation | None = None
    expired: bool = False
    had_pending: bool = False
    previous_book: str = ""
    reason: str = ""
    gap_seconds: float | None = None
    anchor_book: str = ""
    segment: str = ""
    resolved: str = ""

    @property
    def generation(self) -> int:
        return self.resume


@dataclass(frozen=True)
class _Anchor:
    book: str
    chapter: int | None
    label: str


@dataclass(frozen=True)
class _Resolved:
    label: str
    book: str
    chapter: int
    verse: int | None


def _resolve(text: str, translation: str, *, require_verse: bool = False) -> _Resolved | None:
    attempt = classify_reference(_normalise(text), str(translation or "kjv"), "en")
    reference = attempt.reference
    if attempt.status != REFERENCE_VALID or reference is None:
        return None
    if require_verse and reference.verse is None:
        return None
    return _Resolved(label=reference.label, book=reference.book,
                     chapter=reference.chapter, verse=reference.verse)


def _compact_after_book(text: str, book: str) -> bool:
    """True when only reference words follow the spoken book name.

    The resolver itself tolerates trailing prose in some chapter-only forms.
    The accumulator must not turn "Malachi chapter two points" into an anchor,
    so the remainder after the actual spoken book is checked lexically.
    """

    candidate = _strip_lead_in(text)
    words = candidate.split()
    for index in range(1, min(6, len(words)) + 1):
        spoken_book = _spoken_book(" ".join(words[:index]))
        if spoken_book != book:
            continue
        remainder = " ".join(words[index:])
        return bool(remainder) and _looks_like_cue(remainder)
    return False


def _anchor_for(text: str, translation: str) -> _Anchor | None:
    book = book_anchor(text)
    if book:
        return _Anchor(book=book, chapter=None, label=book)
    resolved = _resolve(text, translation)
    if resolved is None or resolved.verse is not None:
        return None
    if not _compact_after_book(text, resolved.book):
        return None
    return _Anchor(book=resolved.book, chapter=resolved.chapter,
                   label=resolved.label)


class ReferenceAccumulator:
    """One bounded book/chapter/verse context per ASR service."""

    def __init__(self, max_gap: float = MAX_GAP_SECONDS) -> None:
        self.max_gap = float(max_gap)
        self._pending: PendingReference | None = None
        self._generation = 0

    @property
    def pending(self) -> PendingReference | None:
        return self._pending

    @property
    def generation(self) -> int:
        return self._generation

    def reset(self) -> None:
        """Clear without producing a lifecycle event (new session/clear)."""

        self._pending = None
        # A reset is a hard ownership boundary too: callbacks created against
        # the old session must not satisfy a generation check after restart.
        self._generation += 1

    def invalidate(self, reason: str, *, now: float | None = None) -> Observation:
        previous = self._pending
        if previous is None:
            self._generation += 1
            return Observation(action="none", resume=self._generation)
        self._pending = None
        self._generation += 1
        return Observation(
            action="invalidated", resume=self._generation,
            expired=bool(now is not None
                         and _now(now) - previous.created > self.max_gap),
            had_pending=True, previous_book=previous.book,
            reason=str(reason or "reference context invalidated"),
            gap_seconds=(round(_now(now) - previous.created, 3)
                         if now is not None else None),
        )

    def remember_book(self, book: str, *, session_id: str = "",
                      translation: str = "kjv", text: str = "",
                      now: float | None = None) -> Observation:
        """Anchor an explicitly navigated standalone book.

        ``"Open Malachi"`` already reaches book navigation through the command
        grammar. Recording the anchor here lets the next final refine that
        accepted book without opening it a second time.
        """

        try:
            canonical_book = str(book_names.canonical(book) or "")
        except Exception:  # noqa: BLE001 - an unknown book is not an anchor
            canonical_book = ""
        if not canonical_book:
            return Observation(action="none", resume=self._generation)
        moment = _now(now)
        previous = self._pending
        if (previous is not None
                and previous.book == canonical_book
                and previous.chapter is None
                and moment - previous.created <= self.max_gap):
            return Observation(
                action="none", resume=self._generation, pending=previous,
                had_pending=True, previous_book=previous.book,
                anchor_book=canonical_book, segment="book",
                reason="book anchor already active",
            )
        self._generation += 1
        self._pending = PendingReference(
            book=canonical_book, chapter=None,
            session_id=str(session_id or ""), text=str(text or book),
            created=moment, generation=self._generation,
            translation=str(translation or "kjv"),
        )
        action = "anchor_replaced" if previous is not None else "anchor_created"
        return Observation(
            action=action, resume=self._generation, pending=self._pending,
            had_pending=previous is not None,
            previous_book=previous.book if previous is not None else "",
            reason="explicit book navigation anchor",
            anchor_book=canonical_book, segment="book",
            resolved=canonical_book,
        )

    def observe(self, text: str, *, session_id: str = "",
                translation: str = "kjv",
                now: float | None = None) -> Observation:
        """Feed one final transcript; partials must never call this."""

        moment = _now(now)
        raw = str(text or "")
        previous = self._pending
        expired = bool(previous is not None
                       and moment - previous.created > self.max_gap)
        if expired:
            self._pending = None
            self._generation += 1
        # An expired anchor is historical evidence, not live context. Anything
        # in this final starts a fresh generation.
        prior = None if expired else previous

        # A complete reference is already self-contained. It supersedes any
        # pending context and is left to the existing navigation path.
        complete = _resolve(raw, translation, require_verse=True)
        if complete is not None:
            if prior is not None:
                self._pending = None
                self._generation += 1
            return Observation(
                action="complete_reference", resume=self._generation,
                expired=expired, had_pending=previous is not None,
                previous_book=previous.book if previous is not None else "",
                reason=("complete reference superseded pending context"
                        if prior is not None else "complete reference"),
                gap_seconds=(round(moment - previous.created, 3)
                             if previous is not None else None),
                anchor_book=complete.book, segment="complete",
                resolved=complete.label,
            )

        anchor = _anchor_for(raw, translation)
        if anchor is not None:
            return self._observe_anchor(anchor, prior, expired, moment,
                                        raw, session_id, translation)

        if expired:
            return Observation(
                action="expired", resume=self._generation, expired=True,
                had_pending=True, previous_book=previous.book,
                reason="reference context exceeded the bounded lifetime",
                gap_seconds=round(moment - previous.created, 3),
            )

        if self._pending is None:
            return Observation(action="none", resume=self._generation)

        continuation = _complete(self._pending, raw, translation=translation,
                                 now=moment)
        if continuation is not None:
            old = self._pending
            if continuation.complete:
                self._pending = None
                self._generation += 1
                action = "continuation"
                reason = continuation.reason
            else:
                # A chapter declaration is still only an anchor. Keep it so a
                # following "verse five" can finish the same reference.
                self._pending = PendingReference(
                    book=old.book, chapter=continuation.chapter or old.chapter,
                    session_id=old.session_id, text=raw, created=moment,
                    generation=self._generation + 1, translation=translation,
                )
                self._generation += 1
                action = "continuation"
                reason = continuation.reason
            continuation = Continuation(
                query=continuation.query, reason=reason,
                previous=continuation.previous, current=continuation.current,
                book=continuation.book, chapter=continuation.chapter,
                segment=continuation.segment,
                gap_seconds=continuation.gap_seconds,
                generation=self._generation,
                complete=continuation.complete,
            )
            return Observation(
                action=action, resume=self._generation,
                pending=self._pending, continuation=continuation,
                expired=expired, had_pending=True, previous_book=old.book,
                reason=reason, gap_seconds=continuation.gap_seconds,
                anchor_book=continuation.book,
                segment=continuation.segment,
                resolved=continuation.query,
            )

        if _mentions_book(raw, self._pending.book):
            old = self._pending
            self._pending = None
            self._generation += 1
            return Observation(
                action="invalidated", resume=self._generation,
                expired=False, had_pending=True, previous_book=old.book,
                reason="commentary about the anchored book superseded the anchor",
                gap_seconds=round(moment - old.created, 3),
                anchor_book=old.book, segment="commentary",
            )

        if _looks_like_cue(raw):
            return Observation(
                action="continuation_rejected", resume=self._generation,
                pending=self._pending, expired=False, had_pending=True,
                previous_book=self._pending.book,
                reason="compact cue did not resolve against the anchored book",
                gap_seconds=round(moment - self._pending.created, 3),
                anchor_book=self._pending.book, segment="cue",
            )
        return Observation(
            action="commentary", resume=self._generation,
            pending=self._pending, expired=False, had_pending=True,
            previous_book=self._pending.book,
            reason="ordinary commentary did not advance the anchor",
            gap_seconds=round(moment - self._pending.created, 3),
            anchor_book=self._pending.book, segment="commentary",
        )

    def _observe_anchor(self, anchor: _Anchor, previous: PendingReference | None,
                        expired: bool, moment: float, raw: str,
                        session_id: str, translation: str) -> Observation:
        # A same-book chapter declaration is a continuation of the book anchor,
        # not a replacement. It is kept pending for the following verse.
        if (previous is not None and anchor.chapter is not None
                and previous.chapter is None
                and previous.book == anchor.book):
            self._pending = PendingReference(
                book=anchor.book, chapter=anchor.chapter,
                session_id=previous.session_id or str(session_id or ""),
                text=raw, created=moment, generation=self._generation + 1,
                translation=str(translation or "kjv"),
            )
            self._generation += 1
            continuation = Continuation(
                query=anchor.label,
                reason=(f"chapter declaration follows book-only anchor "
                        f"{previous.book}"),
                previous=previous.text, current=str(raw),
                book=anchor.book, chapter=anchor.chapter, segment="chapter",
                gap_seconds=round(moment - previous.created, 3),
                generation=self._generation, complete=False,
            )
            return Observation(
                action="continuation", resume=self._generation,
                pending=self._pending, continuation=continuation,
                expired=expired, had_pending=True, previous_book=previous.book,
                reason=continuation.reason,
                gap_seconds=continuation.gap_seconds,
                anchor_book=anchor.book, segment="chapter",
                resolved=anchor.label,
            )

        if (previous is not None and previous.book == anchor.book
                and previous.chapter == anchor.chapter):
            action = "anchor_updated"
            reason = "book anchor refreshed"
        elif previous is not None:
            action = "anchor_replaced"
            reason = "a new book anchor superseded the previous one"
        else:
            action = "anchor_created"
            reason = ("book anchor created" if anchor.chapter is None
                      else "chapter anchor created")
        session = previous.session_id if previous is not None else str(session_id or "")
        self._generation += 1
        self._pending = PendingReference(
            book=anchor.book, chapter=anchor.chapter,
            session_id=session, text=str(raw), created=moment,
            generation=self._generation,
            translation=str(translation or "kjv"),
        )
        return Observation(
            action=action, resume=self._generation, pending=self._pending,
            expired=expired, had_pending=previous is not None,
            previous_book=previous.book if previous is not None else "",
            reason=reason,
            gap_seconds=(round(moment - previous.created, 3)
                         if previous is not None else None),
            anchor_book=anchor.book,
            segment="book" if anchor.chapter is None else "chapter",
            resolved=anchor.label,
        )


def _complete(pending: PendingReference, text: str, *, translation: str,
              now: float | None = None) -> Continuation | None:
    moment = _now(now)
    raw = str(text or "").strip()
    if not _looks_like_cue(raw):
        return None
    cue = _normalise(raw)
    if not cue:
        return None
    gap = round(moment - pending.created, 3)

    if pending.chapter is not None:
        chapter_cue = _CHAPTER_CUE.match(cue)
        if chapter_cue:
            query = f"{pending.book} {cue}"
        else:
            span = cue
            verse_cue = _VERSE_CUE.match(cue)
            if verse_cue:
                span = verse_cue.group("span").strip()
            if not span:
                return None
            query = f"{pending.book} {pending.chapter} verses {span}"
    else:
        if _VERSE_CUE.match(cue):
            return None
        query = (f"{pending.book} {cue}" if _CHAPTER_CUE.match(cue)
                 else f"{pending.book} chapter {cue}")

    resolved = _resolve(query, translation)
    if resolved is None or resolved.book != pending.book or resolved.chapter < 1:
        return None
    complete = resolved.verse is not None
    segment = "verse" if complete else "chapter"
    reason = (
        f"{segment} declaration follows {'book-only' if pending.chapter is None else 'chapter-only'} "
        f"{pending.book}"
        + (f" {pending.chapter}" if pending.chapter is not None else "")
        + f" within {MAX_GAP_SECONDS:.0f}s in the same ASR session"
    )
    return Continuation(
        query=resolved.label, reason=reason, previous=pending.text,
        current=raw, book=resolved.book, chapter=resolved.chapter,
        segment=segment, gap_seconds=gap, generation=pending.generation,
        complete=complete,
    )


# --------------------------------------------------------- compatibility API


def remember(text: str, session_id: str = "", now: float | None = None,
             translation: str = "kjv") -> PendingReference | None:
    """Return a pending book/chapter anchor for a standalone final."""

    anchor = _anchor_for(text, translation)
    if anchor is None:
        return None
    moment = _now(now)
    return PendingReference(
        book=anchor.book, chapter=anchor.chapter, session_id=str(session_id or ""),
        text=str(text), created=moment, generation=1,
        translation=str(translation or "kjv"),
    )


def complete(pending: PendingReference | None, text: str, *,
             session_id: str = "", now: float | None = None,
             translation: str = "kjv") -> Continuation | None:
    """Compatibility wrapper around :func:`_complete` with session/expiry."""

    if pending is None:
        return None
    moment = _now(now)
    if session_id and pending.session_id and session_id != pending.session_id:
        return None
    if moment - pending.created > MAX_GAP_SECONDS:
        return None
    return _complete(pending, text, now=moment, translation=translation)
