"""Deliberate streaming-to-retrieval trigger policy.

Streaming recognition and retrieval are coordinated here with one first-claim
gate:

* a partial transcript may invoke **direct reference recognition** as soon as it
  contains a complete, explicit verse reference (the fast path);
* shingle/semantic/text retrieval waits for a **stable** partial or the final
  utterance, so a growing hypothesis is not searched on every token;
* an unchanged query is not searched again, but a new utterance with identical
  text **is** a new request;
* later revisions supersede earlier ones inside the same utterance.

The policy returns a decision; it never retrieves, presents or scores anything.
VSL's retrieval engine remains the only place that decides eligibility.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass

from ..retrieval.reference import REFERENCE_VALID, classify_reference

PARTIAL = "partial"
FINAL = "final"

#: A partial must hold still this long before paraphrase retrieval runs.
PARTIAL_STABLE_S = 0.65
#: Minimum words for a stable-partial paraphrase search.
MIN_STABLE_WORDS = 5
#: Minimum characters for any retrieval.
MIN_QUERY_CHARS = 8


def _norm(text: str) -> str:
    """Query identity used for unchanged-query suppression.

    Punctuation and casing from successive ASR hypotheses must not turn one
    reference into several searches.
    """

    return " ".join(
        "".join(ch if ch.isalnum() else " " for ch in str(text or "").casefold()).split()
    )


@dataclass(frozen=True)
class RetrievalDecision:
    run: bool
    path: str = "none"
    query: str = ""
    reason: str = ""
    allow_presentation: bool = False
    stable: bool = False

    def as_dict(self) -> dict:
        return {
            "run": self.run,
            "path": self.path,
            "query": self.query,
            "reason": self.reason,
            "allowPresentation": self.allow_presentation,
            "stable": self.stable,
        }


_NO_RUN = RetrievalDecision(False, "none", "", "", False, False)

_TOKEN = re.compile(r"[^\W_]+(?:['\u2019][^\W_]+)?", re.UNICODE)


def _tokens(text: str) -> tuple[str, ...]:
    """Comparison tokens for an evolving ASR hypothesis.

    Punctuation and case are presentation details; they must not make a stable
    prefix look retracted.  The original words are kept for the emitted text.
    """

    return tuple(_TOKEN.findall(str(text or "")))


@dataclass(frozen=True)
class StableHypothesis:
    """The unchanged prefix of one evolving utterance hypothesis.

    ``text`` is safe to use as reading evidence.  ``full_text`` is the current
    complete hypothesis and must be used when an intent (such as a standalone
    translation name) has to be exact.  A first partial has no prior revision
    to compare against, so ``stable`` is false then.
    """

    utterance_id: str
    revision: int
    text: str
    full_text: str
    stable: bool
    changed: bool

    def as_dict(self) -> dict:
        return {
            "utteranceId": self.utterance_id,
            "revision": self.revision,
            "text": self.text,
            "fullText": self.full_text,
            "stable": self.stable,
            "changed": self.changed,
        }


class StablePrefixTracker:
    """Bounded stable-prefix tracking for an ASR stream with no stability flag.

    Nemotron sends growing complete hypotheses.  A word is considered stable
    after it appears unchanged in two consecutive revisions of the same
    utterance.  A correction that changes an earlier word retracts the prefix
    until a new common prefix is observed; superseded text is never appended.
    """

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._utterance = ""
        self._previous: tuple[str, ...] = ()
        self._stable: tuple[str, ...] = ()
        self._last_revision = -1

    @staticmethod
    def _common(left: tuple[str, ...], right: tuple[str, ...]) -> tuple[str, ...]:
        limit = min(len(left), len(right))
        index = 0
        while index < limit and left[index].casefold() == right[index].casefold():
            index += 1
        return right[:index]

    def observe(self, text: str, utterance_id: str, revision: int) -> StableHypothesis:
        utterance = str(utterance_id or "")
        current = _tokens(text)
        if utterance != self._utterance:
            self._utterance = utterance
            self._previous = ()
            self._stable = ()
            self._last_revision = -1
        common = self._common(self._previous, current) if self._previous else ()
        # A revised earlier word retracts the old prefix.  Building it again
        # requires fresh consecutive evidence.
        next_stable = common if len(common) >= len(self._stable) else ()
        changed = bool(next_stable) and next_stable != self._stable
        self._stable = next_stable
        self._previous = current
        try:
            numeric_revision = int(revision)
        except (TypeError, ValueError):
            numeric_revision = 0
        if numeric_revision > self._last_revision:
            self._last_revision = numeric_revision
        return StableHypothesis(
            utterance_id=utterance,
            revision=numeric_revision,
            text=" ".join(next_stable),
            full_text=" ".join(current),
            stable=bool(next_stable),
            changed=changed,
        )

    def observe_event(self, event) -> StableHypothesis:
        return self.observe(
            str(getattr(event, "text", "") or ""),
            str(getattr(event, "utterance_id", "") or ""),
            int(getattr(event, "revision", 0) or 0),
        )


class RetrievalTriggerPolicy:
    """Per-utterance trigger and unchanged-query suppression state."""

    def __init__(self, stable_seconds: float = PARTIAL_STABLE_S,
                 min_words: int = MIN_STABLE_WORDS) -> None:
        self.stable_seconds = max(0.1, float(stable_seconds))
        self.min_words = max(1, int(min_words))
        self.reset()

    def reset(self) -> None:
        self._utterance = ""
        self._revision = 0
        self._last_query = ""
        self._last_path = ""
        self._last_text = ""
        self._last_change = 0.0
        self._final_seen = False
        self._direct_reference = False
        self._suppressed = 0

    @property
    def utterance_id(self) -> str:
        return self._utterance

    @property
    def suppressed(self) -> int:
        return self._suppressed

    # ---------------------------------------------------------------- helpers

    @staticmethod
    def _reference(text: str) -> tuple[bool, bool]:
        """Return ``(valid, has_explicit_verse)`` for the whole transcript."""

        attempt = classify_reference(text, "kjv", "en")
        if attempt.status != REFERENCE_VALID or attempt.reference is None:
            return False, False
        return True, attempt.reference.verse is not None

    def _begin(self, event) -> None:
        if event.utterance_id != self._utterance:
            # A new logical utterance resets query suppression: saying the same
            # reference twice must search twice.
            self._utterance = event.utterance_id
            self._revision = 0
            self._last_query = ""
            self._last_path = ""
            self._last_text = ""
            self._last_change = 0.0
            self._final_seen = False
            self._direct_reference = False

    def note(self, event) -> None:
        """Record revision/progress without deciding anything."""

        self._begin(event)
        if event.revision > self._revision:
            self._revision = event.revision
        if event.text != self._last_text:
            self._last_text = event.text
            self._last_change = event.timestamp or time.monotonic()

    # --------------------------------------------------------------- decisions

    def decide(self, event, now: float | None = None) -> RetrievalDecision:
        """Decide for one event as it arrives."""

        if event is None:
            return _NO_RUN
        self._begin(event)
        text = " ".join(str(getattr(event, "reference_text", "")
                             or getattr(event, "text", "") or "").split())
        original = " ".join(str(getattr(event, "text", "") or "").split())
        if not text or len(text) < MIN_QUERY_CHARS:
            return _NO_RUN
        if event.revision < self._revision:
            return RetrievalDecision(False, reason="older transcript revision")
        moment = time.monotonic() if now is None else float(now)
        changed = original != self._last_text
        if changed:
            self._last_text = original
            self._last_change = moment
        self._revision = max(self._revision, event.revision)

        if event.kind == FINAL:
            self._final_seen = True
            if _norm(text) == _norm(self._last_query) and self._last_path:
                self._suppressed += 1
                return RetrievalDecision(False, reason="unchanged final query")
            return RetrievalDecision(
                True, "auto", text,
                "final transcript", allow_presentation=True, stable=True,
            )

        if event.kind != PARTIAL:
            return _NO_RUN

        valid, explicit_verse = self._reference(text)
        if valid and explicit_verse:
            self._direct_reference = True
            if _norm(text) == _norm(self._last_query) and self._last_path == "reference":
                self._suppressed += 1
                return RetrievalDecision(False, reason="unchanged direct reference")
            # A complete verse reference is the fast path. It may be
            # presented only when the reference is exact (the engine decides
            # eligibility; this flag only says the text was complete).
            return RetrievalDecision(
                True, "reference", text,
                "complete reference in partial transcript",
                allow_presentation=True, stable=False,
            )

        if not changed:
            return RetrievalDecision(False, reason="no transcript change")

        if self.stable_seconds and moment - self._last_change < self.stable_seconds:
            return RetrievalDecision(
                False, "auto", text,
                f"waiting for {int(self.stable_seconds * 1000)} ms of stability",
            )
        return self._stable_decision(text, moment)

    def decide_stable(self, event, now: float | None = None) -> RetrievalDecision:
        """Called by the stability timer: search a partial that stopped changing."""

        if event is None or event.kind != PARTIAL:
            return _NO_RUN
        self._begin(event)
        if self._final_seen or event.utterance_id != self._utterance:
            return _NO_RUN
        original = " ".join(str(getattr(event, "text", "") or "").split())
        text = " ".join(str(getattr(event, "reference_text", "")
                             or getattr(event, "text", "") or "").split())
        if original != self._last_text or len(text) < MIN_QUERY_CHARS:
            return _NO_RUN
        moment = time.monotonic() if now is None else float(now)
        if moment - self._last_change < self.stable_seconds:
            return RetrievalDecision(False, "auto", text, "not yet stable")
        return self._stable_decision(text, moment)

    def _stable_decision(self, text: str, moment: float) -> RetrievalDecision:
        if _norm(text) == _norm(self._last_query) and self._last_path:
            self._suppressed += 1
            return RetrievalDecision(False, reason="unchanged query searched recently")
        if len(text.split()) < self.min_words:
            return RetrievalDecision(
                False, "auto", text,
                f"partial below {self.min_words} words",
            )
        return RetrievalDecision(
            True, "auto", text,
            "stable partial transcript",
            allow_presentation=False, stable=True,
        )

    def record(self, decision: RetrievalDecision, event=None) -> None:
        """Remember the query this policy actually submitted."""

        if decision.run:
            self._last_query = decision.query
            self._last_path = decision.path
            if event is not None:
                self._begin(event)
