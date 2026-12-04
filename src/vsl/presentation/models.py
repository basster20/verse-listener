"""Presentation models and the explicit empty state.

A fresh launch holds ``EMPTY_VERSE``: no reference, no text, no translation. No
passage is ever a startup default, a fallback or a placeholder — content arrives
only from a validated manual, explicit or semantic Scripture result.

Benchmark fixtures live in :mod:`vsl.bench.samples`, outside the application.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any


class PresentationOrigin(str, Enum):
    """Why a passage is being presented.

    Automatic presentation is an engine decision; manual presentation is an
    explicit operator action. They must not share an implicit default.
    """

    AUTOMATIC = "automatic"
    MANUAL = "manual"


@dataclass(frozen=True)
class Verse:
    """One presentable passage, optionally carrying retrieval evidence.

    ``evidence`` is deliberately separate from the display fields. It keeps
    the semantic identity available to diagnostics without changing
    the reference or text shown on an output.
    """

    reference: str
    text: str
    translation: str = "KJV"
    evidence: dict[str, Any] | None = None
    #: Display provenance. ``source`` is where the passage came from (reference,
    #: shingle, semantic, text, corpus, bible); ``origin`` says why it was
    #: presented. These are diagnostic fields and never change the caption.
    source: str = "reference"
    origin: str = "manual"
    session_id: str = ""
    utterance_id: str = ""
    request_id: int = 0

    def __post_init__(self) -> None:
        if self.evidence is not None:
            # Keep the presentation state independent of a caller-owned row.
            object.__setattr__(self, "evidence", dict(self.evidence))

    @property
    def label(self) -> str:
        return f"{self.reference} ({self.translation})" if self.translation else self.reference


#: The one true empty presentation state. A fresh launch holds this value, so
#: the live output, the preview, the NDI frame and the detection/queue panels
#: all start genuinely empty. It is never a fallback passage.
EMPTY_VERSE = Verse(
    reference="",
    text="",
    translation="",
    source="none",
    origin="empty",
)
