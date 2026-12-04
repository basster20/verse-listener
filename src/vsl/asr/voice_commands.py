"""Custom voice-command grammar.

VSL stores a bounded list of normalized phrases, each bound to one action:

* next/previous verse
* next/previous slide
* switch translation (with a required edition)

VSL normalises a phrase by lowercasing, replacing everything except letters,
numbers and whitespace, and collapsing whitespace. It rejects an empty phrase
and a translation switch without an edition. Persistence sanitising removes
duplicate ``(phrase, action, translation)`` triples and caps the list at 50;
the Add path additionally rejects every reuse of a normalized phrase so one
spoken phrase can never mean two actions.

This module owns that grammar so the ASR service does not grow a second parser.
Built-in navigation and translation commands remain authoritative and are tried
before these custom phrases.
"""

from __future__ import annotations

import re
import uuid

ACTIONS = {
    "next_verse": "Next verse",
    "previous_verse": "Previous verse",
    "next_slide": "Next slide",
    "previous_slide": "Previous slide",
    "switch_translation": "Switch translation",
}

MAX_COMMANDS = 50
MAX_PHRASE_CHARS = 160

_NON_WORD = re.compile(r"[^\w\s]|_", re.UNICODE)
_SPACES = re.compile(r"\s+")

# Custom phrases are matched against the whole final utterance.  The only
# extra words allowed are a short, explicit politeness wrapper; an arbitrary
# longer sentence is not searched for a custom phrase because the same words
# can occur in ordinary preaching and must not run an action.
_POLITE_PREFIX = re.compile(
    r"^(?:(?:please|can you|could you|would you|will you)\s+)+"
)
_POLITE_SUFFIX = re.compile(r"(?:\s+please)+$")


def normalize_phrase(text: str) -> str:
    """Return the comparison form of a spoken or typed phrase."""

    lowered = str(text or "").strip().casefold()
    cleaned = _NON_WORD.sub(" ", lowered)
    return _SPACES.sub(" ", cleaned).strip()


def prepare_commands(rows: object) -> list[dict]:
    """Sanitize persisted rows with the VSL limits and deduplication."""

    prepared: list[dict] = []
    seen: set[tuple[str, str, str]] = set()
    for raw in list(rows or []):
        if not isinstance(raw, dict):
            continue
        phrase = str(raw.get("phrase") or "").strip()
        action = str(raw.get("action") or "")
        translation = str(raw.get("translation") or "").strip().upper()
        normalized = normalize_phrase(phrase)
        if (not normalized or action not in ACTIONS
                or (action == "switch_translation" and not translation)):
            continue
        key = (normalized, action, translation)
        if key in seen:
            continue
        seen.add(key)
        prepared.append({
            "id": str(raw.get("id") or f"voice-cmd-{uuid.uuid4()}"),
            "phrase": phrase[:MAX_PHRASE_CHARS],
            "normalized": normalized,
            "action": action,
            "translation": translation,
            "enabled": raw.get("enabled", True) is not False,
        })
        if len(prepared) >= MAX_COMMANDS:
            break
    return prepared


def parse_command(text: str, commands: object) -> dict | None:
    """Match one final transcript against the enabled custom phrases.

    The comparison is on a pointwise normal form (case, punctuation and
    whitespace are ignored).  A phrase wrapped in a short politeness opener
    or closer is also accepted; arbitrary longer sentences are rejected.
    """

    normalized = normalize_phrase(text)
    if not normalized:
        return None
    candidates = {normalized}
    unwrapped = _POLITE_SUFFIX.sub("", _POLITE_PREFIX.sub("", normalized)).strip()
    if unwrapped:
        candidates.add(unwrapped)
    for command in prepare_commands(commands):
        if not command["enabled"] or command["normalized"] not in candidates:
            continue
        return {
            "kind": "custom-voice-command",
            "id": command["id"],
            "phrase": command["phrase"],
            "action": command["action"],
            "translation": command["translation"],
            "spoken": str(text or "").strip(),
        }
    return None
