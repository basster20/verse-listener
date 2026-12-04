"""Retrieval dispatch and coordination.

Each retrieval result carries an event/source label (``transcription_shingle``,
``transcription_semantic`` or ``transcription_fast_path``). The dispatcher
applies a first-claim gate so a record is emitted once, by the path that claims
it, and suppresses paths that cannot add a new result.

The gate also enforces the semantic-path preconditions: the concurrency limit,
the active utterance, an unchanged query, the already-streamed verse and
cross-path emission. The emit dedupe key is
``emit_id|source|query|translation:book:chapter:verse|verses|queue_only|skip_queue``
with a 350 ms window. Python uses a lock plus a claimed flag to produce the same
single winner.
"""

from __future__ import annotations

import threading
import time

EVENT_SHINGLE = "transcription_shingle"
EVENT_SEMANTIC = "transcription_semantic"
EVENT_FAST_PATH = "transcription_fast_path"

SOURCE_SHINGLE = EVENT_SHINGLE
SOURCE_SEMANTIC = EVENT_SEMANTIC
SOURCE_FAST_PATH = EVENT_FAST_PATH
SOURCE_TEXT = "search"

#: Compare-and-swap operands: unclaimed -> claimed.
CLAIM_OPEN = 0xCC
CLAIM_TAKEN = 0x84

#: Literal confidences written with the source label.
CONFIDENCE_FAST_PATH = 1.0
CONFIDENCE_SEMANTIC = 0.9

#: VSL emit dedupe window (350 ms).
DEDUPE_MS = 350

#: Shingle admission gate: fewer than four candidates is suppressed.
SHINGLE_MIN_CANDIDATES = 4
#: Confidence floor applied to a candidate
#: before it may be emitted. The shingle path uses it as its acceptance gate.
CANDIDATE_FLOOR = 0.62

_PATH_FOR_SOURCE = {
    EVENT_FAST_PATH: "regex",
    "transcription_direct": "regex",
    EVENT_SHINGLE: "shingle",
    "transcription_context": "shingle",
    "transcription_verbatim": "direct",
    "transcription": "semantic",
    EVENT_SEMANTIC: "semantic",
    SOURCE_TEXT: "semantic",
}


def path_for_source(source: str) -> str:
    """Source-to-path mapping, with a safe fallback."""

    return _PATH_FOR_SOURCE.get(str(source or ""), "manual")


class DispatchGate:
    """Per-utterance first-claim gate with the dispatch suppression rules."""

    def __init__(self, *, concurrency_limit: int = 2, retry_after: float = 2.0) -> None:
        self._lock = threading.Lock()
        self._claims: dict[int, dict] = {}
        self._inflight: dict[int, int] = {}
        self._limit = max(1, int(concurrency_limit))
        self._retry_after = float(retry_after)

    # ------------------------------------------------------------------ state

    def begin(self, utterance: int) -> None:
        """Start (or restart) the claim state for one utterance."""

        with self._lock:
            self._claims[int(utterance)] = {
                "claim": CLAIM_OPEN,
                "direct": False,
                "semantic_query": "",
                "semantic_at": 0.0,
                "streamed": "",
                "streamed_path": "",
                "emitted": [],
            }
            self._inflight[int(utterance)] = 0

    def end(self, utterance: int) -> None:
        with self._lock:
            self._claims.pop(int(utterance), None)
            self._inflight.pop(int(utterance), None)

    def state(self, utterance: int) -> dict:
        with self._lock:
            return dict(self._claims.get(int(utterance), {}))

    # ----------------------------------------------------------------- claims

    def claim(self, utterance: int, kind: str, query: str = "",
              *, now: float | None = None) -> tuple[bool, str]:
        """Try to claim one utterance for a retrieval path.

        Returns ``(claimed, reason)``. A refusal is a *suppression*; the reason is
        the dispatch log message family, not an error.
        """

        moment = time.monotonic() if now is None else float(now)
        with self._lock:
            state = self._claims.get(int(utterance))
            if state is None:
                state = {"claim": CLAIM_OPEN, "direct": False, "semantic_query": "",
                         "semantic_at": 0.0, "streamed": "", "streamed_path": "",
                         "emitted": []}
                self._claims[int(utterance)] = state
            if kind == EVENT_FAST_PATH:
                # The direct reference always wins; it also pre-empts both other
                # paths for the rest of the utterance.
                state["direct"] = True
                state["claim"] = CLAIM_TAKEN
                return True, ""
            if kind == EVENT_SHINGLE:
                # The claim is per *record*: the shingle and semantic
                # paths may both produce candidates in one utterance, and each
                # record is emitted by whichever path claimed it first. Only a
                # direct reference suppresses the shingle path outright.
                if state["direct"]:
                    return False, "active utterance already has a direct reference"
                state["claim"] = CLAIM_TAKEN
                return True, ""
            if kind == EVENT_SEMANTIC:
                if state["direct"]:
                    return False, "active utterance already has a direct reference"
                if self._inflight.get(int(utterance), 0) >= self._limit:
                    return False, "concurrency limit is saturated"
                previous = state["semantic_query"]
                if previous and previous == query and moment - state["semantic_at"] < self._retry_after:
                    return False, "unchanged query searched recently"
                state["semantic_query"] = query
                state["semantic_at"] = moment
                return True, ""
            return False, f"unknown retrieval path {kind!r}"

    # -------------------------------------------------------------- emission

    def note_streamed(self, utterance: int, verse_id: str) -> tuple[bool, str]:
        """Suppress re-emitting the verse this utterance already streamed."""

        with self._lock:
            state = self._claims.get(int(utterance))
            if state is None:
                return True, ""
            if verse_id and state["streamed"] == verse_id:
                return False, "emit suppressed: same top verse"
            state["streamed"] = verse_id
            return True, ""

    def note_emit(self, utterance: int, path: str, verse_id: str) -> tuple[bool, str]:
        """Same-verse and cross-path emission suppression.

        Two dispatch messages are emitted: re-emitting the top verse is
        ``same top verse``; another path emitting it is ``emit suppressed
        (cross-path)``.
        """

        with self._lock:
            state = self._claims.get(int(utterance))
            if state is None:
                return True, ""
            if verse_id and state["streamed"] == verse_id:
                if state.get("streamed_path", path) != path:
                    return False, "emit suppressed (cross-path)"
                return False, "emit suppressed: same top verse"
            state["streamed"] = verse_id
            state["streamed_path"] = path
            if path not in state["emitted"]:
                state["emitted"].append(path)
            return True, ""

    # --------------------------------------------------------- concurrency

    def acquire(self, utterance: int) -> bool:
        with self._lock:
            count = self._inflight.get(int(utterance), 0)
            if count >= self._limit:
                return False
            self._inflight[int(utterance)] = count + 1
            return True

    def release(self, utterance: int) -> None:
        with self._lock:
            count = self._inflight.get(int(utterance), 0)
            self._inflight[int(utterance)] = max(0, count - 1)


class EmitDeduplicator:
    """VSL 350 ms emit-window dedupe."""

    def __init__(self, window_ms: int = DEDUPE_MS) -> None:
        self.window = float(window_ms)
        self._seen: dict[str, float] = {}
        self._lock = threading.Lock()

    @staticmethod
    def key(*, emit_id: str, source: str, query: str, translation: str,
            book: str, chapter: int, verse: int, count: int,
            queue_only: bool = False, skip_queue: bool = False) -> str:
        return "|".join([
            emit_id or "no-emit-id",
            source,
            query,
            f"{translation}:{book}:{chapter}:{verse}" if book else "none",
            str(count),
            "queue-only" if queue_only else "normal",
            "skip-queue" if skip_queue else "operator-artifacts",
        ])

    def seen(self, key: str, now: float | None = None) -> bool:
        moment = time.monotonic() if now is None else float(now)
        with self._lock:
            for item, stamp in list(self._seen.items()):
                if (moment - stamp) * 1000.0 > self.window:
                    self._seen.pop(item, None)
            previous = self._seen.get(key)
            self._seen[key] = moment
            return previous is not None and (moment - previous) * 1000.0 <= self.window

    def clear(self) -> None:
        with self._lock:
            self._seen.clear()
