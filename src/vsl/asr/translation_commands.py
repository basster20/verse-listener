"""Spoken translation selection.

The existing imperative grammar remains supported, but an unambiguous
translation name is itself a complete request.  This is deliberately separate
from Bible-reference resolution: a standalone alias selects an edition and a
complete reference is handled by the reference/navigation seam.

Only a final transcript, or a stable standalone hypothesis, may reach this
module through :class:`vsl.asr.service.AsrService`.  An edition name inside
ordinary commentary is not a selection unless the sentence carries a clear
selection context.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_SWITCH = re.compile(
    r"^(?:please\s+)?(?:(?:switch|change|set|go)\s+)?"
    r"(?:the\s+)?(?:bible\s+)?(?:translation|version)\s+(?:to|into)\s+(.+)$",
    re.IGNORECASE,
)
_SWITCH_SHORT = re.compile(
    r"^(?:please\s+)?(?:switch|change)\s+(?:to|into)\s+(.+)$",
    re.IGNORECASE,
)
_GIVE = re.compile(
    r"^(?:please\s+)?(?:give\s+me|use|show\s+me)\s+(?:the\s+)?(.+)$",
    re.IGNORECASE,
)
_GO_BACK = re.compile(
    r"^(?:please\s+)?(?:go|take\s+me)\s+back\s+to\s+(?:the\s+)?(.+)$",
    re.IGNORECASE,
)
_OPEN = re.compile(
    r"^(?:please\s+)?(?:open|turn\s+to|display)\s+(?:the\s+)?(.+)$",
    re.IGNORECASE,
)
_IN_LANGUAGE = re.compile(
    r"^(?:please\s+)?(?:show|display|give|read)\s+(?:me\s+)?(?:this\s+)?"
    r"(?:verse|passage)?\s*in\s+(?:the\s+)?(.+)$",
    re.IGNORECASE,
)

# Clear selection language around an edition name.  These are anchored to the
# whole utterance; a sermon sentence that merely names an edition never matches.
_NATURAL_SELECT = (
    re.compile(
        r"^(?:please\s+)?(?:let'?s|let\s+us)\s+"
        r"(?:use|read(?:\s+(?:this|it))?\s+(?:in|from)|read\s+from)\s+(?:the\s+)?(.+)$",
        re.IGNORECASE,
    ),
    re.compile(
        r"^(?:please\s+)?we(?:'ll|\s+will)?\s+"
        r"(?:use|read(?:\s+(?:this|it))?\s+(?:in|from)|read\s+from)\s+(?:the\s+)?(.+)$",
        re.IGNORECASE,
    ),
    re.compile(
        r"^(?:please\s+)?we\s+are\s+"
        r"(?:using|reading(?:\s+(?:this|it))?\s+(?:in|from)|reading\s+from)\s+"
        r"(?:the\s+)?(.+)$",
        re.IGNORECASE,
    ),
    re.compile(
        r"^(?:please\s+)?(?:the\s+)?(?:selected\s+)?"
        r"(?:bible\s+)?(?:translation|version)\s+"
        r"(?:is|should\s+be|will\s+be)\s+(?:the\s+)?(.+)$",
        re.IGNORECASE,
    ),
    re.compile(
        r"^(?:please\s+)?our\s+(?:bible\s+)?(?:translation|version)\s+"
        r"(?:is|should\s+be|will\s+be)\s+(?:the\s+)?(.+)$",
        re.IGNORECASE,
    ),
)

# A reference sentence can select its edition with a trailing "in ASV" or
# "using ASV".  The body must contain a number (the reference) or explicit
# reading/selection language; otherwise this is ordinary commentary.
_IN_SUFFIX = re.compile(
    r"^(?P<body>.+?)\s+(?:in|using)\s+(?:the\s+)?(?P<target>[A-Za-z0-9 .'\u2019-]+?)"
    r"(?:\s+for\s+this\s+reading)?$",
    re.IGNORECASE,
)
#: "John 3:16 KJV" / "Romans 8:28 ASV": a complete reference followed by an
#: edition name. A numeric form is required so this cannot turn ordinary
#: commentary with a number into a translation request.
_REFERENCE_EDITION = re.compile(
    r"^(?P<body>.+?\d(?:\s*[:.]\s*\d+|\s+(?:chapter|verse|verses|vs|v|line)\s+\d+|"
    r"\s*:\s*\d+)?(?:\s*-\s*\d+)?)\s+(?:the\s+)?"
    r"(?P<target>[A-Za-z][A-Za-z0-9 .'\u2019-]*)$",
    re.IGNORECASE,
)
_SELECTION_CONTEXT = re.compile(
    r"\b(?:read|reading|look|looking|text|passage|our\s+reading|"
    r"we\s+are|we\s+will|this\s+morning|today)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class TranslationCommand:
    requested: str
    translation: str
    installed: bool
    #: How the selection was expressed.  ``standalone`` and ``embedded`` are
    #: useful for diagnostics and do not change the authoritative translation
    #: service path.
    mode: str = "command"

    def as_dict(self) -> dict:
        return {
            "requested": self.requested,
            "translation": self.translation,
            "installed": self.installed,
            "kind": "translation-command",
            "mode": self.mode,
        }


def _target(text: str) -> str:
    value = " ".join(str(text or "").strip(" .,!?:;").split())
    value = re.sub(r"\s+for\s+this\s+reading$", "", value, flags=re.IGNORECASE)
    value = re.sub(r"\s+(?:bible|translation|version)$", "", value, flags=re.IGNORECASE)
    value = re.sub(r"^the\s+", "", value, flags=re.IGNORECASE)
    return value.strip(" .,!?:;")


def _resolve(target: str):
    from ..retrieval.translations import resolve_name

    key = resolve_name(target)
    if not key:
        return None
    return key


def _command(target: str, installed: list[str] | None, mode: str) -> TranslationCommand | None:
    key = _resolve(target)
    if not key:
        return None
    available = {str(item).lower() for item in (installed or [])}
    return TranslationCommand(requested=target, translation=key,
                              installed=key in available, mode=mode)


def parse_command(text: str, installed: list[str] | None = None) -> TranslationCommand | None:
    """Resolve one explicit or natural translation-selection utterance.

    A standalone exact supported alias is a selection intent.  A longer
    sentence must use the existing imperative grammar or a clear natural
    selection construction; naming a language or edition in commentary is not
    enough.
    """

    phrase = " ".join(str(text or "").split())
    if not phrase:
        return None

    # Standalone name/acronym: "KJV", "K J V", "Yoruba", "King James Version".
    command = _command(phrase, installed, "standalone")
    if command is not None:
        return command

    for pattern in (_SWITCH, _SWITCH_SHORT, _GIVE, _GO_BACK, _OPEN, _IN_LANGUAGE):
        match = pattern.fullmatch(phrase)
        if not match:
            continue
        command = _command(_target(match.group(1)), installed, "command")
        if command is not None:
            return command

    for pattern in _NATURAL_SELECT:
        match = pattern.fullmatch(phrase)
        if not match:
            continue
        command = _command(_target(match.group(1)), installed, "embedded")
        if command is not None:
            return command

    match = _REFERENCE_EDITION.fullmatch(phrase)
    if match:
        body = match.group("body").strip(" .,!?:;")
        # It must look like a reference, not merely contain a number.
        if (re.search(r"\d\s*[:.]\s*\d", body)
                or re.search(r"\b(?:chapter|verse|verses|vs|v|line)\s+\d", body,
                            re.IGNORECASE)):
            command = _command(_target(match.group("target")), installed,
                               "embedded")
            if command is not None:
                return command

    match = _IN_SUFFIX.fullmatch(phrase)
    if match:
        body = match.group("body").strip(" .,!?:;")
        target = _target(match.group("target"))
        # A trailing "in <edition>" is a selection only when the sentence is
        # about a reading/reference.  "The ASV has different wording" has no
        # such suffix; this guard covers other ordinary commentary forms.
        if re.search(r"\d", body) or _SELECTION_CONTEXT.search(body):
            command = _command(target, installed, "embedded")
            if command is not None:
                return command
    return None
