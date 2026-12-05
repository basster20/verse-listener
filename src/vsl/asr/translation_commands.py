"""Spoken translation selection.

An unambiguous translation name is itself a complete request, and a short list
of natural selection constructions ("select", "switch to", "make it", "bring",
"I want", …) is accepted around it. Resolving a name is delegated to
:func:`vsl.retrieval.translations.resolve_spoken` so the catalogue stays the
single registry; this module owns only command intent, combined-utterance
splitting and ambiguity.

Only a final transcript, or a stable standalone hypothesis, may reach this
module through :class:`vsl.asr.service.AsrService`. An edition name inside
ordinary commentary is not a selection unless the sentence is an anchored
selection command.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

#: A combined utterance may join its two halves with these. They are only used
#: to split a phrase that did not parse as a whole.
_CONNECTOR = re.compile(r"(?:,\s*|\s+(?:then|and)\s+)", re.IGNORECASE)

_POLITE = r"(?:(?:please|kindly|can\s+you|could\s+you|would\s+you|will\s+you)\s+)?"

#: A verb-led sentence is a command, never a bare edition name.
_COMMAND_LEAD = re.compile(
    rf"^{_POLITE}"
    r"(?:use|select|choose|pick|switch|change|set|turn|open|display|show|give"
    r"|read|make|put|bring|go|move|come|i|we|let'?s)\b",
    re.IGNORECASE,
)

#: "Switch to X", "change the bible to X", "change am to X", "set version X".
_CONTROL = re.compile(
    rf"^{_POLITE}(?:"
    r"(?:switch|change|set|turn)\s+"
    r"(?:am|it|this|that|things?|the\s+bible|bible|the\s+translation|translation|"
    r"the\s+version|version)\s+(?:to|into|for)\s+"
    r"|(?:switch|change|set)\s+(?:to|into)\s+"
    r"|(?:(?:switch|change|set|go)\s+)?(?:the\s+)?(?:bible\s+)?"
    r"(?:translation|version)\s+(?:to|into)\s+"
    r")(?P<target>.+)$",
    re.IGNORECASE,
)
#: "Select X", "use X", "open X", "bring me X", "show me X", "go to X",
#: "make it X", "put the bible for X", "I want X".
_VERB = re.compile(
    rf"^{_POLITE}(?:"
    r"(?:select|choose|pick|use|open|display|bring)\s+(?:me\s+|us\s+)?(?:the\s+)?"
    r"|(?:give|show)\s+me\s+(?:the\s+)?"
    r"|(?:go|move|come)(?:\s+back)?\s+to\s+(?:the\s+)?"
    r"|turn\s+to\s+(?:the\s+)?"
    r"|make\s+(?:it|this|that|the\s+bible|bible|the\s+translation|translation)\s+"
    r"|put\s+(?:the\s+)?(?:bible|translation|version)\s+(?:for|to|in|on)\s+"
    r"|i\s+(?:want|need|would\s+like|will\s+like|prefer)\s+"
    r"(?:us\s+|to\s+(?:use|read|hear)\s+)?(?:the\s+)?"
    r")(?P<target>.+)$",
    re.IGNORECASE,
)
#: "Show this verse in Yoruba" — the edition follows "in" and there is no
#: numbered reference for the suffix form to use.
_IN_LANGUAGE = re.compile(
    rf"^{_POLITE}(?:show|display|give|read)\s+(?:me\s+)?(?:this\s+)?"
    r"(?:verse|passage)?\s*in\s+(?:the\s+)?(?P<target>.+)$",
    re.IGNORECASE,
)
_EXPLICIT = (_CONTROL, _VERB, _IN_LANGUAGE)

#: "Let's use X", "we will read from X", "the translation is X".
_NATURAL = re.compile(
    rf"^{_POLITE}(?:"
    r"(?:let'?s|let\s+us|we(?:'ll|\s+will)?)\s+"
    r"(?:use|read(?:\s+(?:this|it))?\s+(?:in|from))\s+"
    r"|we\s+are\s+(?:using|reading(?:\s+(?:this|it))?\s+(?:in|from))\s+"
    r"|(?:the\s+)?(?:selected\s+)?(?:bible\s+)?(?:translation|version)\s+"
    r"(?:is|should\s+be|will\s+be)\s+"
    r"|our\s+(?:bible\s+)?(?:translation|version)\s+(?:is|should\s+be|will\s+be)\s+"
    r")(?:the\s+)?(?P<target>.+)$",
    re.IGNORECASE,
)

#: A numbered reference may select its edition with a trailing "in X" or
#: "using X"; the reference is returned so retrieval happens after the switch.
_IN_SUFFIX = re.compile(
    r"^(?P<body>.+?\d.*?)\s+(?:in|using)\s+(?:the\s+)?"
    r"(?P<target>[A-Za-z0-9 .'\u2019-]+?)$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class TranslationCommand:
    requested: str
    translation: str
    installed: bool
    #: ``standalone``, ``command``, ``embedded`` or ``ambiguous``.
    mode: str = "command"
    method: str = ""
    alias: str = ""
    confidence: float = 1.0
    candidates: tuple[str, ...] = ()
    #: For "Switch to Yoruba and open John 3:16", the reference half. The
    #: translation is always applied before this reference is retrieved.
    remainder: str = ""

    @property
    def ambiguous(self) -> bool:
        return not self.translation and bool(self.candidates)

    def as_dict(self) -> dict:
        return {
            "requested": self.requested,
            "translation": self.translation,
            "installed": self.installed,
            "kind": "translation-command",
            "mode": self.mode,
            "method": self.method,
            "alias": self.alias,
            "confidence": round(float(self.confidence), 3),
            "candidates": list(self.candidates),
            "ambiguous": self.ambiguous,
            "remainder": self.remainder,
        }


def _target(text: str) -> str:
    value = " ".join(str(text or "").strip(" .,!?:;").split())
    return re.sub(r"\s+(?:please|kindly)$", "", value,
                  flags=re.IGNORECASE).strip(" .,!?:;")


def _select(text: str, installed: list[str] | None, mode: str, *,
            remainder: str = "") -> TranslationCommand | None:
    """Resolve one candidate phrase through the shared translation registry."""

    from ..retrieval.translations import resolve_spoken

    target = _target(text)
    if not target:
        return None
    resolution = resolve_spoken(target)
    if resolution.ambiguous:
        return TranslationCommand(
            requested=target, translation="", installed=False, mode="ambiguous",
            method=resolution.method, alias=resolution.matched,
            confidence=resolution.confidence,
            candidates=resolution.candidates, remainder=remainder,
        )
    if not resolution.translation:
        return None
    available = {str(item).lower() for item in (installed or [])}
    return TranslationCommand(
        requested=target, translation=resolution.translation,
        installed=resolution.translation in available, mode=mode,
        method=resolution.method, alias=resolution.matched,
        confidence=resolution.confidence, remainder=remainder,
    )


def _parse_simple(phrase: str, installed: list[str] | None) -> TranslationCommand | None:
    """Parse one utterance that contains only a selection (or a reference)."""

    # Standalone name/acronym: "KJV", "K J V", "Yoruba", "King James Version".
    if not _COMMAND_LEAD.match(phrase):
        command = _select(phrase, installed, "standalone")
        if command is not None:
            return command

    for pattern in _EXPLICIT:
        match = pattern.fullmatch(phrase)
        if match:
            command = _select(match.group("target"), installed, "command")
            if command is not None:
                return command

    match = _NATURAL.fullmatch(phrase)
    if match:
        command = _select(match.group("target"), installed, "embedded")
        if command is not None:
            return command

    # Read as a suffix *before* treating the text as a bare reference; the body
    # must contain a number, so commentary with "in <edition>" cannot match.
    match = _IN_SUFFIX.fullmatch(phrase)
    if match:
        body = match.group("body").strip(" .,!?:;")
        command = _select(match.group("target"), installed, "embedded",
                          remainder=body)
        if command is not None:
            return command
    return None


def parse_command(text: str, installed: list[str] | None = None) -> TranslationCommand | None:
    """Resolve one explicit or natural translation-selection utterance.

    A standalone exact supported name is a selection intent. A longer sentence
    must use an anchored selection construction; naming an edition in
    commentary is not enough.

    One utterance may carry both a selection and a reference ("switch to Yoruba
    and open John 3:16"). The command then reports the reference half in
    ``remainder`` so the caller retrieves it *after* the edition changes.
    """

    phrase = " ".join(str(text or "").split())
    if not phrase:
        return None

    command = _parse_simple(phrase, installed)
    if command is not None:
        return command

    for match in _CONNECTOR.finditer(phrase):
        left = phrase[:match.start()].strip(" .,!?:;")
        right = phrase[match.end():].strip(" .,!?:;")
        if not left or not right:
            continue
        right = re.sub(r"^(?:and\s+then|then|and)\s+", "", right,
                       flags=re.IGNORECASE)
        for candidate, reference in ((left, right), (right, left)):
            # A combined utterance is only accepted when the other half really
            # carries a numbered reference; otherwise "use NIV and that is
            # powerful" would switch translations from commentary.
            if not re.search(r"\d", reference):
                continue
            selection = _parse_simple(candidate, installed)
            if selection is not None:
                return replace(selection, remainder=reference)
    return None
