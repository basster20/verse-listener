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
    r"(?:select|choose|pick|use|open|display|bring(?:\s+up)?)\s+(?:me\s+|us\s+)?(?:the\s+)?"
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
#: "Show this verse in Yoruba", "display it in Yoruba", "open in Yoruba", "put
#: it in the Yoruba translation" — the edition follows "in" and there is no
#: reference for the suffix form to use.
_IN_LANGUAGE = re.compile(
    rf"^{_POLITE}(?:show|display|give|read|open|put)\s+(?:me\s+)?"
    r"(?:(?:it|this|that)\s+)?(?:(?:verse|passage|scripture)\s+)?"
    r"in\s+(?:the\s+)?(?P<target>.+)$",
    re.IGNORECASE,
)
_EXPLICIT = (_CONTROL, _VERB, _IN_LANGUAGE)

#: Constructions too loose for an edition name that is also an everyday word
#: ("go to yoga", "make it yoga", "I want yoga"). Those names need one of the
#: selection verbs above, or an explicit "Bible"/"translation"/"version".
_LOOSE_LEAD = re.compile(rf"^{_POLITE}(?:go|move|come|turn|make|i)\b", re.IGNORECASE)
_EDITION_WORD = re.compile(r"\b(?:bible|translation|version)\b", re.IGNORECASE)

#: "Use NIV for Romans 8:28": the selection comes first, the reference after.
_FOR = re.compile(r"\s+for\s+", re.IGNORECASE)

#: "… and continue from the current verse": a translation-only change.
_KEEP_CURRENT = re.compile(
    r"^(?:(?:and\s+)?then\s+|and\s+)?"
    r"(?:continue|carry\s+on|keep\s+going|stay|remain|keep)"
    r"(?:\s+(?:from|on|at|with|in))?\s+(?:the\s+)?(?:current|same|this|that)\s+"
    r"(?:verse|passage|chapter|reference|scripture|place)$",
    re.IGNORECASE,
)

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

#: A reference may select its edition with a trailing "in X" or "using X"; the
#: reference is returned so retrieval happens after the switch. The body must
#: carry a number or parse as a reference ("John chapter three verse sixteen").
_IN_SUFFIX = re.compile(
    r"^(?P<body>.+)\s+(?:in|using)\s+(?:the\s+)?"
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
            remainder: str = "", strict: bool = False) -> TranslationCommand | None:
    """Resolve one candidate phrase through the shared translation registry.

    ``strict`` refuses a bare everyday-word variant (``COMMAND_ONLY_VARIANTS``)
    that is not followed by Bible/translation/version.
    """

    from ..retrieval.translations import COMMAND_ONLY_VARIANTS, resolve_spoken

    target = _target(text)
    if not target:
        return None
    resolution = resolve_spoken(target)
    if (strict and resolution.method == "variant"
            and resolution.matched in COMMAND_ONLY_VARIANTS
            and not _EDITION_WORD.search(target)):
        # "Yoga" on its own, or after "go to"/"make it"/"I want", is the
        # exercise, not the Yoruba Bible.
        return None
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
        command = _select(phrase, installed, "standalone", strict=True)
        if command is not None:
            return command

    loose = bool(_LOOSE_LEAD.match(phrase))
    for pattern in _EXPLICIT:
        match = pattern.fullmatch(phrase)
        if match:
            command = _select(match.group("target"), installed, "command",
                              strict=loose)
            if command is not None:
                return command

    match = _NATURAL.fullmatch(phrase)
    if match:
        command = _select(match.group("target"), installed, "embedded")
        if command is not None:
            return command

    # Read as a suffix *before* treating the text as a bare reference; the body
    # must be a reference, so commentary with "in <edition>" cannot match.
    match = _IN_SUFFIX.fullmatch(phrase)
    body = match.group("body").strip(" .,!?:;") if match else ""
    # Cheap gate first: a body with no number cannot be a reference, so most
    # "… in …" sentences never reach the edition matcher or the parser.
    if match and (re.search(r"\d", body) or _SPOKEN_NUMBER.search(body)):
        target = match.group("target")
        command = _select(target, installed, "embedded", remainder=body)
        if command is not None and _is_reference(body):
            # "we did 20 minutes in yoga" has a number but no reference: an
            # everyday-word variant needs a real reference there.
            if (_parses_as_reference(body)
                    or _select(target, installed, "embedded", remainder=body,
                               strict=True) is not None):
                return command
    return None


def _parses_as_reference(text: str) -> bool:
    from ..retrieval.reference import parse_reference

    try:
        return parse_reference(text) is not None
    except Exception:  # noqa: BLE001 - a parser failure is "not a reference"
        return False


#: A phrase without digits can only be a reference if it says a number or
#: chapter/verse; this cheap check keeps ordinary sentences away from the parser.
_SPOKEN_NUMBER = re.compile(
    r"\b(?:chapter|verse|verses|one|two|three|four|five|six|seven|eight|nine|ten"
    r"|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen"
    r"|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety"
    r"|hundred)\b",
    re.IGNORECASE,
)


def _is_reference(text: str) -> bool:
    """A numbered phrase, or one the reference parser reads as a reference."""

    if re.search(r"\d", text):
        return True
    return bool(_SPOKEN_NUMBER.search(text)) and _parses_as_reference(text)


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
        # "Change to Yoruba and continue from the current verse": the edition
        # changes and the current passage stays; there is no new reference.
        if _KEEP_CURRENT.fullmatch(right):
            selection = _parse_simple(left, installed)
            if selection is not None:
                return replace(selection, remainder="")
        for candidate, reference in ((left, right), (right, left)):
            # A combined utterance is only accepted when the other half really
            # carries a reference; otherwise "use NIV and that is powerful"
            # would switch translations from commentary.
            if not _is_reference(reference):
                continue
            selection = _parse_simple(candidate, installed)
            if selection is not None:
                return replace(selection, remainder=reference)

    # "Use NIV for Romans 8:28": selection first, then the reference.
    for match in _FOR.finditer(phrase):
        left = phrase[:match.start()].strip(" .,!?:;")
        right = phrase[match.end():].strip(" .,!?:;")
        if (not left or not right or not _COMMAND_LEAD.match(left)
                or not _is_reference(right)):
            continue
        selection = _parse_simple(left, installed)
        if selection is not None and selection.mode == "command":
            return replace(selection, remainder=right)
    return None
