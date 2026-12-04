"""Bounded, thread-safe, monotonic event recording.

The recorder is deliberately a ring of small dictionaries.  Event emission does
no formatting, logging, file I/O or expensive correlation; correlation and
percentiles happen after the measured operation, outside audio/ASR/Qt
callbacks.  If diagnostics are not started every hook is a cheap no-op.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from typing import Callable, Iterable

from . import models


#: Keys whose values may contain spoken transcript content.  This is a
#: conservative list: when a field is not recognised it is retained, but every
#: known transcript-bearing key is replaced by a character count in privacy
#: mode.  Nested evidence dictionaries are filtered recursively so a future
#: adapter cannot leak text through `evidence` or `referenceContext`.
_TRANSCRIPT_KEYS = frozenset({
    "text", "fullText", "hypothesis", "spoken", "sentence", "transcript",
    "asrOriginal", "asrCorrected", "recognizedText", "normalizedText",
    "rawText", "spokenText", "originalText", "correctedText", "reasonText",
    "full_text", "raw_text", "recognized_text", "normalized_text",
    "spoken_text", "original_text", "corrected_text", "transcript_text",
    "asr_original", "asr_corrected",
})


def redact_value(key: str, value, privacy: bool):
    """Return a privacy-safe value for one event field.

    The function preserves the shape of ordinary metadata but never retains a
    value under a known transcript key.  It is used both by :class:`LatencyTrace`
    and by transition recording, so every export path uses the same policy.
    """

    if not privacy:
        return value
    if key in _TRANSCRIPT_KEYS:
        return None
    if isinstance(value, dict):
        clean = {}
        for sub_key, sub_value in value.items():
            filtered = redact_value(str(sub_key), sub_value, True)
            if filtered is None and str(sub_key) in _TRANSCRIPT_KEYS:
                clean[f"{sub_key}Chars"] = len(str(sub_value))
            elif filtered is not None:
                clean[str(sub_key)] = filtered
        return clean
    if isinstance(value, (list, tuple)):
        return [redact_value("", item, True) for item in value]
    return value


class LatencyTrace:
    """One bounded diagnostic session trace.

    ``clock`` is injectable so tests can prove that all calculations use one
    monotonic timeline.  Production always uses ``time.perf_counter_ns``.
    """

    def __init__(
        self,
        session_id: str = "",
        *,
        capacity: int = 20_000,
        privacy: bool = True,
        clock: Callable[[], int] | None = None,
    ) -> None:
        self.session_id = str(session_id or "")
        self.capacity = max(1, int(capacity))
        self.privacy = bool(privacy)
        self._clock = clock or time.perf_counter_ns
        self._events: deque[dict] = deque(maxlen=self.capacity)
        self._lock = threading.Lock()
        self._enabled = False
        self._dropped = 0
        self._started_ns = 0
        self._stopped_ns = 0

    @property
    def enabled(self) -> bool:
        return self._enabled

    @property
    def dropped(self) -> int:
        with self._lock:
            return self._dropped

    @property
    def event_count(self) -> int:
        with self._lock:
            return len(self._events)

    def start(self) -> "LatencyTrace":
        with self._lock:
            self._events.clear()
            self._enabled = True
            self._dropped = 0
            self._started_ns = self._clock()
            self._stopped_ns = 0
        return self

    def stop(self) -> None:
        with self._lock:
            if self._enabled:
                self._stopped_ns = self._clock()
            self._enabled = False

    def reset(self) -> None:
        with self._lock:
            self._events.clear()
            self._dropped = 0

    def now_ns(self) -> int:
        return int(self._clock())

    def record(
        self,
        event: str,
        *,
        at_ns: int | None = None,
        session_id: str | None = None,
        correlation_id: str = "",
        utterance_id: str = "",
        revision: int | None = None,
        stable_revision: int | None = None,
        follow_generation: int | None = None,
        translation: str = "",
        reference: str = "",
        candidate: str = "",
        mode: str = "",
        text: str = "",
        **fields,
    ) -> bool:
        """Append one event.  Returns False when disabled or dropped.

        No exception may escape: a diagnostic failure must never interrupt an
        ASR, Follow or broadcast path.
        """

        if not self._enabled:
            return False
        try:
            stamp = int(at_ns) if at_ns is not None else int(self._clock())
            payload: dict = {"event": str(event), "at_ns": stamp}
            sid = self.session_id if not session_id else str(session_id)
            if sid:
                payload["session_id"] = sid
            if correlation_id:
                payload["correlation_id"] = str(correlation_id)
            if utterance_id:
                payload["utterance_id"] = str(utterance_id)
            if revision is not None:
                payload["revision"] = int(revision)
            if stable_revision is not None:
                payload["stable_revision"] = int(stable_revision)
            if follow_generation is not None:
                payload["follow_generation"] = int(follow_generation)
            if translation:
                payload["translation"] = str(translation)
            if reference:
                payload["reference"] = str(reference)
            if candidate:
                payload["candidate"] = str(candidate)
            if mode:
                payload["mode"] = str(mode)
            if text:
                if self.privacy:
                    payload["textChars"] = len(str(text))
                else:
                    payload["text"] = str(text)
            for key, value in fields.items():
                if value is None:
                    continue
                if self.privacy and str(key) in _TRANSCRIPT_KEYS:
                    payload[f"{key}Chars"] = len(str(value))
                    continue
                filtered = redact_value(str(key), value, self.privacy)
                if filtered is not None:
                    payload[key] = filtered
            with self._lock:
                if not self._enabled:
                    return False
                if len(self._events) >= self.capacity:
                    self._dropped += 1
                self._events.append(payload)
            return True
        except Exception:  # noqa: BLE001 - diagnostics must be inert on failure
            return False

    def events(self) -> list[dict]:
        with self._lock:
            return list(self._events)

    def snapshot(self, *, include_events: bool = True) -> dict:
        with self._lock:
            events = list(self._events) if include_events else []
            return {
                "sessionId": self.session_id,
                "enabled": self._enabled,
                "capacity": self.capacity,
                "dropped": self._dropped,
                "eventCount": len(self._events),
                "startedNs": self._started_ns,
                "stoppedNs": self._stopped_ns,
                "privacy": self.privacy,
                "clock": "perf_counter_ns",
                "events": events,
            }

    def names(self) -> dict[str, int]:
        counts = {name: 0 for name in models.EVENT_NAMES}
        for event in self.events():
            name = str(event.get("event") or "")
            if name:
                counts[name] = counts.get(name, 0) + 1
        return counts


def merge_event_streams(streams: Iterable[Iterable[dict]]) -> list[dict]:
    """Merge event streams without assuming a shared clock domain."""

    merged = []
    for stream in streams:
        merged.extend(dict(event) for event in stream)
    merged.sort(key=lambda item: int(item.get("at_ns") or 0))
    return merged
