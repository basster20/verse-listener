"""Detection rows for the Scriptures workspace.

The Recent detections panel shows candidate passages. Rows produced from an
operator presentation are sample data, so they are marked ``simulated`` and
carry **no confidence score**. Confidence is optional by design: ``None`` means
"not measured" and is presented as an em dash, never as an invented percentage.
Retrieval can supply a measured ``confidence`` in 0..1 with
``status=DETECTED``; nothing else has to change.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

SIMULATED = "simulated"
DETECTED = "detected"
STATUSES = (SIMULATED, DETECTED)


@dataclass(frozen=True)
class Detection:
    """One detection row, with confidence only when a real engine measured it."""

    reference: str
    text: str
    confidence: float | None = None
    source: str = "demo"
    status: str = SIMULATED
    index: int | None = None
    created_at: float = field(default_factory=time.time)

    def __post_init__(self) -> None:
        if self.status not in STATUSES:
            raise ValueError(f"unknown detection status {self.status!r}")
        if self.confidence is not None and not 0.0 <= float(self.confidence) <= 1.0:
            raise ValueError("confidence must be a 0..1 measurement or None")

    @property
    def confidence_text(self) -> str:
        if self.confidence is None:
            return "—"
        return f"{round(float(self.confidence) * 100)}%"

    def row(self) -> dict:
        """The plain mapping QML reads; never contains a synthesised score."""

        return {
            "index": self.index,
            "reference": self.reference,
            "text": self.text,
            "confidence": self.confidence,
            "confidenceText": self.confidence_text,
            "hasConfidence": self.confidence is not None,
            "source": self.source,
            "status": self.status,
            "simulated": self.status == SIMULATED,
            "createdAt": self.created_at,
        }
