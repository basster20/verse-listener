"""Explicit spoken Scripture-navigation commands.

Only a *final* transcript may run a navigation command. The grammar is anchored
to the whole utterance, so ordinary preaching that mentions a phrase inside a
longer sentence ("we are moving to the next chapter") does not match. Partial
transcript revisions never reach this module.

The parser does not rewrite the transcript. It returns an action and an
optional number; the service keeps the original text for the panel.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_POLITE = r"(?:(?:please|can you|could you|would you|will you)\s+)?"
_NUMBER = r"(?P<number>\d{1,3}|[a-z]+(?:[ -][a-z]+){0,3})"
_REFERENCE_PREFIX = (
    r"(?:open|go\s+to|take\s+me\s+to|turn\s+to|give\s+me|show\s+me|show|read"
    r"|start\s+from|begin\s+from|start\s+at|begin\s+at)"
)

#: A bare "previous"/"last" is accepted only as a whole utterance, so
#: ordinary preaching ("the previous point") never navigates.
_BARE_PREVIOUS = re.compile(
    rf"^{_POLITE}(?:the\s+)?(?:previous|last)$",
    re.IGNORECASE,
)

_NEXT_VERSE = re.compile(
    rf"^{_POLITE}(?:go\s+to\s+|move\s+to\s+|read\s+|turn\s+to\s+)?(?:the\s+)?next\s+verse$",
    re.IGNORECASE,
)
_PREVIOUS_VERSE = re.compile(
    rf"^{_POLITE}(?:go\s+to\s+|move\s+to\s+|read\s+|turn\s+to\s+)?(?:the\s+)?"
    r"(?:previous|last)\s+verse$",
    re.IGNORECASE,
)
_NEXT_CHAPTER = re.compile(
    rf"^{_POLITE}(?:go\s+to\s+|move\s+to\s+)?(?:the\s+)?next\s+chapter$",
    re.IGNORECASE,
)
_PREVIOUS_CHAPTER = re.compile(
    rf"^{_POLITE}(?:go\s+to\s+|move\s+to\s+)?(?:the\s+)?previous\s+chapter$",
    re.IGNORECASE,
)
_GO_VERSE = re.compile(
    rf"^{_POLITE}(?:go\s+to|move\s+to|turn\s+to|open|read|take\s+me\s+to|give\s+me"
    rf"|show\s+me|show)\s+(?:the\s+)?verse\s+{_NUMBER}$",
    re.IGNORECASE,
)
_START_VERSE = re.compile(
    rf"^{_POLITE}(?:start|begin)\s+(?:from|at)\s+(?:the\s+)?verse\s+{_NUMBER}$",
    re.IGNORECASE,
)
_GO_CHAPTER = re.compile(
    rf"^{_POLITE}(?:go\s+to|move\s+to|turn\s+to|open|take\s+me\s+to|give\s+me|show\s+me|show)\s+(?:the\s+)?"
    rf"chapter\s+{_NUMBER}$",
    re.IGNORECASE,
)
_BARE_CHAPTER = re.compile(rf"^{_POLITE}(?:the\s+)?chapter\s+{_NUMBER}$",
                           re.IGNORECASE)
_BARE_VERSE = re.compile(rf"^{_POLITE}(?:the\s+)?verse\s+{_NUMBER}$",
                         re.IGNORECASE)
_BARE_NUMBER = re.compile(rf"^{_NUMBER}$", re.IGNORECASE)
#: "chapter twenty six verse two (to five)", "twenty eight verse thirteen":
#: a chapter and verse with the book left out, as a whole utterance. The book
#: on screen supplies it. A range starts at its first verse.
_CHAPTER_VERSE = re.compile(
    rf"^{_POLITE}(?:(?:go\s+to|turn\s+to|open|read|give\s+me|show\s+me|show)\s+)?"
    r"(?:the\s+)?(?:chapter\s+)?(?P<chapter>\d{1,3}|[a-z]+(?:[ -][a-z]+){0,2}?)"
    r"\s+(?:verse|verses|versus)\s+(?P<number>\d{1,3}|[a-z]+(?:[ -][a-z]+){0,2}?)"
    r"(?:\s+(?:to|through|and)\s+(?P<end>\d{1,3}|[a-z]+(?:[ -][a-z]+){0,2}))?$",
    re.IGNORECASE,
)
_REFERENCE = re.compile(
    rf"^{_POLITE}{_REFERENCE_PREFIX}\s+(?:the\s+)?(?:book\s+of\s+)?(?P<reference>.+)$",
    re.IGNORECASE,
)
_GO_BACK = re.compile(
    rf"^{_POLITE}(?:go\s+back(?:\s+one\s+step)?"
    rf"(?:\s+to\s+(?:the\s+)?(?:last|previous)\s+verse)?"
    r"|return\s+to\s+(?:the\s+)?(?:last|previous)\s+verse)$",
    re.IGNORECASE,
)
#: "Genesis 24 start from verse 33" and "give me Genesis 23, start from
#: verse 33" put the navigation verb after the reference. The reference before
#: the phrase is the passage, and the trailing verse is its starting verse.
_START_FROM_TAIL = re.compile(
    rf"^(?P<body>.+?)\s*,?\s*(?:start(?:ing)?\s+(?:from|at)|begin(?:ning)?\s+(?:from|at))"
    rf"\s+(?:the\s+)?(?:verse|verses|versus|vs|v|line|lines)\s+{_NUMBER}$",
    re.IGNORECASE,
)


#: One leading command verb (plus the polite opener) in front of a reference.
_LEADING_COMMAND = re.compile(
    rf"^{_POLITE}(?:{_REFERENCE_PREFIX})\s+(?:the\s+)?(?:book\s+of\s+)?",
    re.IGNORECASE,
)

_START_FOLLOW = re.compile(
    rf"^{_POLITE}(?:start|begin)\s+(?:the\s+)?(?:reading\s+follow|following|"
    r"continuous\s+reading|reading)$",
    re.IGNORECASE,
)
_PAUSE_FOLLOW = re.compile(
    rf"^{_POLITE}pause\s+(?:the\s+)?(?:reading\s+follow|following|reading)$",
    re.IGNORECASE,
)
_RESUME_FOLLOW = re.compile(
    rf"^{_POLITE}resume\s+(?:the\s+)?(?:reading\s+follow|following|reading)$",
    re.IGNORECASE,
)
_STOP_FOLLOW = re.compile(
    rf"^{_POLITE}stop\s+(?:the\s+)?(?:reading\s+follow|following|reading)$",
    re.IGNORECASE,
)
_CONTINUE = re.compile(
    rf"^{_POLITE}(?:continue|keep)\s+reading$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class NavigationCommand:
    action: str
    value: int | None = None
    spoken: str = ""
    reference: str = ""
    book: str = ""
    chapter: int | None = None

    def as_dict(self) -> dict:
        return {
            "kind": "navigation-command",
            "action": self.action,
            "value": self.value,
            "spoken": self.spoken,
            "reference": self.reference,
            "book": self.book,
            "chapter": self.chapter,
        }


def _number(token: str, *, spoken_digits: bool = False) -> int | None:
    text = " ".join(str(token or "").replace("-", " ").casefold().split())
    if text.isdigit():
        value = int(text)
        return value if 1 <= value <= 200 else None
    try:
        from ..retrieval.reference import expand_number_words

        # A standalone "one one two" has no preceding word for the digit-run
        # rule; the chapter grammar supplies that context explicitly.
        source = f"chapter {text}" if spoken_digits else text
        expanded = expand_number_words(source, "en")
        if spoken_digits:
            expanded = expanded.removeprefix("chapter ")
        match = re.fullmatch(r"\s*(\d{1,3})\s*", expanded)
        return int(match.group(1)) if match else None
    except Exception:  # noqa: BLE001 - a missing helper must not invent a number
        return None


def parse_natural_reference(text: str, translation: str = "kjv") -> NavigationCommand | None:
    """Recognise a complete book/chapter/verse reference without a command.

    This is intentionally separate from :func:`parse_command`.  Explicit
    commands keep their anchored grammar; ordinary sentences are allowed here
    because the authoritative resolver proves that a *complete* reference is
    present.  A book name alone or a chapter-only mention is not enough: those
    belong to the Follow declaration path, which requires reading intent.

    A conjoined second reference is rejected by the shared resolver rather than
    navigating to the first and silently dropping the rest.
    """

    from ..retrieval.reference import REFERENCE_VALID, classify_reference

    phrase = " ".join(str(text or "").strip().strip(" .,!?:;").split())
    if not phrase:
        return None
    attempt = classify_reference(phrase, str(translation or "kjv"), "en")
    reference = attempt.reference
    if (attempt.status != REFERENCE_VALID or reference is None
            or reference.verse is None):
        return None
    return NavigationCommand(
        action="go_to_reference",
        spoken=phrase,
        reference=reference.label,
    )


def parse_command(text: str) -> NavigationCommand | None:
    phrase = " ".join(str(text or "").strip().strip(" .,!?:;").split())
    if not phrase:
        return None
    for pattern, action in (
        (_NEXT_VERSE, "next_verse"),
        (_PREVIOUS_VERSE, "previous_verse"),
        (_BARE_PREVIOUS, "previous_verse"),
        (_NEXT_CHAPTER, "next_chapter"),
        (_PREVIOUS_CHAPTER, "previous_chapter"),
        (_START_FOLLOW, "start_follow"),
        (_PAUSE_FOLLOW, "pause_follow"),
        (_RESUME_FOLLOW, "resume_follow"),
        (_STOP_FOLLOW, "stop_follow"),
        (_CONTINUE, "continue_follow"),
        (_GO_BACK, "go_back"),
    ):
        if pattern.fullmatch(phrase):
            return NavigationCommand(action=action, spoken=phrase)
    # Before the chapter-only forms, whose number group would otherwise read
    # "thirty one verse three" as one (invalid) chapter number.
    match = _CHAPTER_VERSE.fullmatch(phrase)
    if match:
        chapter = _number(match.group("chapter"), spoken_digits=True)
        verse = _number(match.group("number"))
        if chapter is not None and verse is not None:
            return NavigationCommand(action="go_to_chapter_verse", value=verse,
                                     chapter=chapter, spoken=phrase)
    for pattern, action in ((_GO_VERSE, "go_to_verse"),
                            (_START_VERSE, "go_to_verse"),
                            (_GO_CHAPTER, "go_to_chapter")):
        match = pattern.fullmatch(phrase)
        if match:
            value = _number(match.group("number"),
                            spoken_digits=action == "go_to_chapter")
            if value is None:
                return None
            return NavigationCommand(action=action, value=value, spoken=phrase)
    for pattern, action in ((_BARE_CHAPTER, "go_to_chapter"),
                            (_BARE_VERSE, "go_to_verse")):
        match = pattern.fullmatch(phrase)
        if match:
            value = _number(match.group("number"),
                            spoken_digits=action == "go_to_chapter")
            if value is None:
                return None
            return NavigationCommand(action=action, value=value, spoken=phrase)
    match = _BARE_NUMBER.fullmatch(phrase)
    if match:
        value = _number(match.group("number"))
        if value is not None:
            return NavigationCommand(action="go_to_bare_number", value=value,
                                     spoken=phrase)
    # "<reference>, start from verse N" carries its verb after the passage, so
    # it is read before the leading-verb reference form.
    tail = _START_FROM_TAIL.fullmatch(phrase)
    if tail:
        body = _LEADING_COMMAND.sub("", tail.group("body").strip(" ,"))
        number = _number(tail.group("number"))
        if body and number is not None:
            from ..retrieval.reference import REFERENCE_VALID, classify_reference

            attempt = classify_reference(f"{body} verse {number}", "kjv", "en")
            if attempt.status == REFERENCE_VALID and attempt.reference is not None:
                return NavigationCommand(
                    action="go_to_reference",
                    spoken=phrase,
                    reference=attempt.reference.label,
                )
            # The utterance asked for a specific starting verse. The chapter on
            # its own is a different request, so an invalid verse is rejected
            # rather than silently remapped to chapter 1 or the chapter itself.
            return None
    match = _REFERENCE.fullmatch(phrase)
    if match:
        target = " ".join(match.group("reference").strip(" .,!?:;").split())
        from ..retrieval.book_names import canonical, samuel_psalms
        from ..retrieval.reference import REFERENCE_VALID, classify_reference

        attempt = classify_reference(target, "kjv", "en")
        if attempt.status == REFERENCE_VALID and attempt.reference is not None:
            return NavigationCommand(
                action="go_to_reference",
                spoken=phrase,
                reference=attempt.reference.label,
            )
        book = canonical(target)
        if book is None:
            # "Open Sam" is a deliberate book call without an ordinal, so it
            # takes the same agreed Psalms fallback as "Sam 23". A bare
            # "Samuel" in ordinary speech never reaches this parser.
            special = samuel_psalms(target)
            book = special[0] if special else None
        if book:
            return NavigationCommand(action="go_to_book", spoken=phrase, book=book)
    # A compact reference without a command verb ("Numbers 12 12", "Herbakuk 3
    # 17") is a *spoken reference*, not a navigation command: it belongs to the
    # existing retrieval/reference path, which validates it, keeps its evidence
    # and decides eligibility. Intercepting it here would bypass that evidence
    # and turn a chapter-only cue into a fabricated verse 1.
    return None
