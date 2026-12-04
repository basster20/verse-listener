"""Context-bound repair of a misheard verse introducer.

Nemotron can hear the spoken word ``verse`` as ``vast``. A global replacement
would corrupt ordinary sermon language ("the vastness of God's love"), so this
module changes the token only when the surrounding words already prove a Bible
reference: a recognised book name, a numeric chapter and a numeric verse after
the token. The original transcript is never modified; callers receive a
separate corrected text plus every change and its reason.

This is not a pronunciation table and it does not bypass retrieval validation.
The corrected text still goes through ``classify_reference`` and the corpus
checks; an invalid chapter or verse is still rejected without substitution.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..retrieval import book_names

_VAST = re.compile(r"\bvast\b", re.IGNORECASE)

# The suffix immediately before the misheard token. The book group is allowed
# to be greedy and is then reduced to its shortest resolvable suffix, so
# "turn with me to John chapter 3 vast 16" and "First John chapter 2 vast 5"
# both work without a global book regex.
_TAIL = re.compile(
    r"(?P<book>(?:[1-3]\s+)?[^\W\d_][\w'\u2019-]*(?:\s+[^\W\d_][\w'\u2019-]*){0,4})"
    r"\s+(?:(?:chapter|chap)\.?\s+)?(?P<chapter>\d+)\s*$",
    re.IGNORECASE,
)
_AFTER = re.compile(r"\A\s+(?P<verse>\d+)\b")


@dataclass(frozen=True)
class ReferenceCorrection:
    """Original and corrected transcript, with the evidence for each change."""

    original: str
    corrected: str
    changes: tuple[dict, ...] = field(default_factory=tuple)

    @property
    def changed(self) -> bool:
        return bool(self.changes)

    @property
    def reason(self) -> str:
        return str(self.changes[0].get("reason") or "") if self.changes else ""

    def as_dict(self) -> dict:
        return {
            "original": self.original,
            "corrected": self.corrected,
            "changed": self.changed,
            "changes": [dict(change) for change in self.changes],
            "reason": self.reason,
        }


def _book_suffixes(text: str) -> list[str]:
    """Candidate book names, shortest suffix last, with a trailing 'chapter' removed."""

    words = [word for word in str(text or "").split() if word]
    out: list[str] = []
    for start in range(0, len(words)):
        candidate = " ".join(words[start:]).strip()
        candidate = re.sub(r"\s+(?:chapter|chap)\.?$", "", candidate,
                           flags=re.IGNORECASE).strip()
        if candidate and candidate not in out:
            out.append(candidate)
    return out


def correct_reference_transcript(text: str) -> ReferenceCorrection:
    """Repair ``vast`` only in a fully numeric Bible-reference frame.

    A change requires all four pieces at once: a resolved (non-ambiguous) book
    alias, a chapter number, the token ``vast``, and a verse number directly
    after it. Missing any piece leaves the original untouched.
    """

    original = str(text or "")
    if not original or not _VAST.search(original):
        return ReferenceCorrection(original, original)

    replacements: list[tuple[int, int, str]] = []
    changes: list[dict] = []
    for match in _VAST.finditer(original):
        after = _AFTER.match(original[match.end():])
        if after is None:
            continue
        tail = _TAIL.search(original[:match.start()])
        if tail is None:
            continue
        chapter = int(tail.group("chapter"))
        verse = int(after.group("verse"))
        resolved = None
        resolved_name = ""
        for candidate in _book_suffixes(tail.group("book")):
            hit = book_names.resolve(candidate)
            if hit is not None and not hit.ambiguous:
                resolved, resolved_name = hit, candidate
                break
        if resolved is None:
            continue
        # The same structural form with the ordinary word must itself parse as
        # a valid reference. This is a guard against a coincidental number in
        # prose, not a second parser.
        from ..retrieval.reference import REFERENCE_VALID, classify_reference

        repaired = (original[:match.start()] + "verse" + original[match.end():])
        attempt = classify_reference(repaired, "kjv", "en")
        if attempt.status != REFERENCE_VALID or attempt.reference is None:
            continue
        if (attempt.reference.chapter, attempt.reference.verse) != (chapter, verse):
            continue
        replacements.append((match.start(), match.end(), "verse"))
        changes.append({
            "token": "vast",
            "replacement": "verse",
            "book": attempt.reference.book,
            "recognisedBook": resolved_name,
            "chapter": chapter,
            "verse": verse,
            "span": [match.start(), match.end()],
            "reason": (
                f"book {attempt.reference.book!r}, chapter {chapter} and numeric "
                f"verse {verse} establish a Bible-reference frame; 'vast' is in "
                "the verse-introducer position"
            ),
            "parsedReference": attempt.reference.label,
        })

    if not replacements:
        return ReferenceCorrection(original, original)
    corrected = original
    for start, end, replacement in reversed(replacements):
        corrected = corrected[:start] + replacement + corrected[end:]
    return ReferenceCorrection(original, corrected, tuple(changes))
