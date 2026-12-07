"""Normalize Nemotron realtime events into utterance-aware transcript events.

The Nemotron runtime sends one growing hypothesis per spoken segment as
``conversation.item.input_audio_transcription.delta`` (partial) followed by a
``...completed`` event (final). Deltas are appended to the active segment, not
sent as a full snapshot, and the backend supplies no utterance id of its own.

This adapter is the only place that turns that protocol into the identities the
rest of VSL uses:

* ``session_id`` — one WebSocket/ASR session (supplied by the backend client).
* ``utterance_id`` — one logical spoken utterance; derived from the client's
  monotonic ``segment_id`` inside the session, because the backend has none.
* ``revision`` — the accepted transcript revision inside that utterance.

It never invents confidence, never merges utterances, and never lets a late
partial overwrite a finalized utterance.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from .reference_correction import ReferenceCorrection, correct_reference_transcript

PARTIAL = "partial"
FINAL = "final"
DISCARDED = "discarded"
UNFINALIZED = "unfinalized"


def _clean(text: str) -> str:
    return " ".join(str(text or "").split())


@dataclass(frozen=True)
class TranscriptEvent:
    """One normalized transcript event, with backend metadata preserved."""

    kind: str
    text: str
    session_id: str
    utterance_id: str
    segment_id: int
    revision: int
    sequence: int
    provider: str = "nemotron"
    language: str = ""
    timestamp: float = 0.0
    words: tuple = ()
    reason: str = ""
    #: Original transcript is ``text``. ``reference_text`` is the separately
    #: repaired form used only for reference extraction, and ``correction``
    #: records why it differs. Neither replaces the displayed transcript.
    reference_text: str = ""
    correction: dict = field(default_factory=dict, compare=False)
    reference_context: dict = field(default_factory=dict, compare=False)
    origin: str = "unknown"
    raw: dict = field(default_factory=dict, compare=False)

    @property
    def final(self) -> bool:
        return self.kind == FINAL

    def as_dict(self) -> dict:
        return {
            "kind": self.kind,
            "text": self.text,
            "sessionId": self.session_id,
            "utteranceId": self.utterance_id,
            "segmentId": self.segment_id,
            "revision": self.revision,
            "sequence": self.sequence,
            "provider": self.provider,
            "language": self.language,
            "timestamp": self.timestamp,
            "words": list(self.words),
            "reason": self.reason,
            "referenceText": self.reference_text or self.text,
            "correction": dict(self.correction),
            "referenceContext": dict(self.reference_context),
            "origin": self.origin,
        }


class TranscriptAdapter:
    """One ordered transcript stream per listener session."""

    def __init__(self, provider: str = "nemotron") -> None:
        self.provider = provider
        self._session_id = ""
        self._utterance_segment = 0
        self._utterance_id = ""
        self._revision = 0
        self._last_sequence = -1
        self._last_text = ""
        self._final_text = ""
        self._finalized: dict[str, dict] = {}
        self._final_order: list[str] = []
        self._current_text = ""
        self._late_events = 0
        self._duplicate_events = 0
        self._accepted_events = 0

    # ------------------------------------------------------------------ input

    def ingest(self, raw: dict) -> TranscriptEvent | None:
        """Normalize one backend event or return ``None`` for a no-op."""

        if not isinstance(raw, dict):
            return None
        kind = str(raw.get("type") or raw.get("kind") or "")
        if kind not in (PARTIAL, FINAL, DISCARDED, UNFINALIZED):
            return None
        text = _clean(raw.get("text"))
        if kind in (PARTIAL, FINAL) and not text:
            return None

        session = str(raw.get("session_id") or raw.get("sessionId") or "")
        if session != self._session_id:
            # A new runtime session cannot continue the previous utterance.
            self._session_id = session
            self._utterance_id = ""
            self._utterance_segment = 0
            self._revision = 0
            self._last_sequence = -1
            self._last_text = ""
            self._final_text = ""
            self._current_text = ""

        segment = int(raw.get("segment_id") or raw.get("segmentId") or 0)
        if segment <= 0:
            segment = self._utterance_segment or 1
        utterance = f"{session}:{segment}" if session else f"segment:{segment}"

        finalized = self._finalized.get(utterance)
        if finalized is not None:
            # Once an utterance is final, its text is immutable. A late partial
            # or duplicate final is evidence, never a display update.
            self._late_events += 1
            return None

        sequence = int(raw.get("sequence") or 0)
        if sequence and sequence <= self._last_sequence:
            self._duplicate_events += 1
            return None

        if utterance != self._utterance_id:
            self._utterance_id = utterance
            self._utterance_segment = segment
            self._revision = 0
            self._last_text = ""
            self._current_text = ""

        if kind == PARTIAL:
            if text == self._last_text:
                self._duplicate_events += 1
                return None
            self._revision += 1
            self._last_text = text
            self._current_text = text
        elif kind == FINAL:
            # A final event completes the same segment; it is the next revision
            # even when its punctuation differs from the last partial.
            self._revision += 1
            self._last_text = text
            self._current_text = text
            self._final_text = text
            self._finalized[utterance] = {
                "utteranceId": utterance,
                "text": text,
                "revision": self._revision,
                "language": str(raw.get("language") or ""),
                "segmentId": segment,
            }
            self._final_order.append(utterance)
            # Drop the committed snapshots that left the display window too;
            # keeping their dicts would make a long listening session retain one
            # entry per utterance even though only 200 can ever be shown again.
            for expired in self._final_order[:-200]:
                self._finalized.pop(expired, None)
            del self._final_order[:-200]
        else:
            # ``discarded``/``unfinalized`` close the active hypothesis without
            # committing it as a final transcript.
            self._revision += 1
            self._current_text = ""

        if sequence:
            self._last_sequence = sequence
        self._accepted_events += 1
        words = raw.get("words")
        # The correction layer sees the raw transcript and returns a separate
        # reference form. It never mutates ``text``; the panel keeps what was
        # actually heard and the parser sees the repaired form only.
        repaired: ReferenceCorrection = correct_reference_transcript(text)
        origin = str(raw.get("origin") or raw.get("source") or "unknown")
        return TranscriptEvent(
            kind=kind,
            text=text,
            session_id=session,
            utterance_id=utterance,
            segment_id=segment,
            revision=self._revision,
            sequence=sequence,
            provider=str(raw.get("provider") or self.provider),
            language=str(raw.get("language") or ""),
            timestamp=float(raw.get("timestamp") or time.monotonic()),
            words=tuple(words) if isinstance(words, (list, tuple)) else (),
            reason=str(raw.get("reason") or ""),
            reference_text=repaired.corrected,
            correction=repaired.as_dict(),
            origin=origin,
            raw=dict(raw),
        )

    # --------------------------------------------------------------- snapshot

    @property
    def session_id(self) -> str:
        return self._session_id

    @property
    def utterance_id(self) -> str:
        return self._utterance_id

    @property
    def revision(self) -> int:
        return self._revision

    @property
    def partial_text(self) -> str:
        final = self._finalized.get(self._utterance_id)
        return "" if final else self._current_text

    @property
    def final_text(self) -> str:
        return self._final_text

    @property
    def finals(self) -> list[dict]:
        return [dict(self._finalized[key]) for key in self._final_order
                if key in self._finalized]

    @property
    def transcript(self) -> str:
        parts = [entry["text"] for entry in self.finals]
        partial = self.partial_text
        if partial:
            parts.append(partial)
        return " ".join(parts)

    def snapshot(self) -> dict:
        return {
            "sessionId": self._session_id,
            "utteranceId": self._utterance_id,
            "revision": self._revision,
            "partial": self.partial_text,
            "final": self._final_text,
            "finals": self.finals,
            "accepted": self._accepted_events,
            "late": self._late_events,
            "duplicates": self._duplicate_events,
        }

    def reset(self) -> None:
        self.__init__(self.provider)
