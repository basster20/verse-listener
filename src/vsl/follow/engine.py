"""The chapter-anchored Follow session and match stabilizer.

The engine never renders or owns a second presentation cursor.  It asks the
existing navigation/presentation seam to present one exact canonical verse and
updates its own alignment metadata only after that presentation succeeds.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable

from .aligner import ChapterAligner, ChapterModel, MatchCandidate, build_chapter_model
from .declarations import ReadingDeclaration

# Thresholds are deliberately conservative and are stated in the verification
# evidence.  They are not claimed to be universal constants: the important rule
# is that commentary cannot clear them and an exact distinctive verse can.
LOCAL_ACCEPT = 0.56
SMALL_JUMP_ACCEPT = 0.66
LARGE_JUMP_ACCEPT = 0.72
AMBIGUITY_MARGIN = 0.035
BUFFER_FINALS = 4
BUFFER_TOKENS = 260

STATE_DISABLED = "disabled"
STATE_LISTENING = "listening"
STATE_INITIALIZING = "initializing"
STATE_ALIGNING = "aligning"
STATE_FOLLOWING = "following"
STATE_RANGE_COMPLETE = "range_complete"
STATE_REACQUIRING = "reacquiring"
STATE_MANUAL = "manual_override"
STATE_PAUSED = "paused"

RANGE_OPEN = "open"
RANGE_ACTIVE = "active"
RANGE_COMPLETE = "complete"
RANGE_SUPERSEDED = "superseded"


@dataclass(frozen=True)
class FollowAlignmentRequest:
    """Immutable snapshot handed to the alignment worker.

    The worker never receives the mutable Follow session, navigation object or
    presentation seam.  Results are accepted only when every identity below
    still matches the current main-thread state.
    """

    generation: int
    session_id: str
    utterance_id: str
    revision: int
    sequence: int
    text: str
    current: int
    book: str
    chapter: int
    translation: str
    model: ChapterModel
    submitted_at: float = 0.0
    asr_timestamp: float = 0.0
    received_at: float = 0.0
    partial: bool = True
    correlation_id: str = ""


@dataclass
class FollowSession:
    book: str
    chapter: int
    model: ChapterModel
    generation: int
    translation: str
    declared_start: int
    declared_end: int | None
    actual_current: int
    range_status: str = RANGE_ACTIVE
    initial_reference: str = ""

    @property
    def scope(self) -> str:
        return f"{self.book} {self.chapter}"

    @property
    def reference(self) -> str:
        return f"{self.book} {self.chapter}:{self.actual_current}"

    @property
    def range_reference(self) -> str:
        if self.declared_end is None:
            return ""
        return (f"{self.book} {self.chapter}:"
                f"{self.declared_start}-{self.declared_end}")


class ChapterFollow:
    """Own one active chapter declaration and its alignment cursor."""

    def __init__(
        self,
        present: Callable[[str], bool],
        translation: str = "kjv",
    ) -> None:
        self._present = present
        self._translation = str(translation or "kjv")
        self._session: FollowSession | None = None
        self._aligner: ChapterAligner | None = None
        self._state = STATE_LISTENING
        self._status = "Reading follow listening for a chapter declaration"
        self._generation = 0
        self._buffer: list[dict] = []
        self._last_key = ""
        self._last_revision = -1
        self._last_sequence = -1
        self._partial_key = ""
        self._partial_revision = -1
        self._partial_sequence = -1
        self._partial_utterance = ""
        self._partial_text = ""
        self._no_match = 0
        self._manual = False
        self._last_candidate: dict = {}
        self._last_second: dict = {}
        self._last_rejection = ""

    # ------------------------------------------------------------- properties

    @property
    def session(self) -> FollowSession | None:
        return self._session

    @property
    def active(self) -> bool:
        return self._session is not None and not self._manual

    @property
    def manual(self) -> bool:
        return self._manual

    @property
    def state(self) -> str:
        return self._state

    @property
    def status_text(self) -> str:
        return self._status

    @property
    def generation(self) -> int:
        return self._generation

    @property
    def range_status(self) -> str:
        return self._session.range_status if self._session else ""

    @property
    def range_reference(self) -> str:
        return self._session.range_reference if self._session else ""

    @property
    def current_reference(self) -> str:
        return self._session.reference if self._session else ""

    @property
    def scope_reference(self) -> str:
        return self._session.scope if self._session else ""

    @property
    def translation(self) -> str:
        return self._translation

    @property
    def needs_recovery(self) -> bool:
        """Local chapter matching has failed repeatedly; controlled recovery is allowed."""

        return (self._session is not None
                and self._no_match >= 3
                and not self._manual
                and self._state != STATE_PAUSED)

    def diagnostics(self) -> dict:
        session = self._session
        return {
            "state": self._state,
            "generation": self._generation,
            "book": session.book if session else "",
            "chapter": session.chapter if session else 0,
            "declaredStart": session.declared_start if session else 0,
            "declaredEnd": session.declared_end if session else None,
            "actualCurrent": session.actual_current if session else 0,
            "rangeStatus": session.range_status if session else "",
            "manual": self._manual,
            "bufferedFinals": len(self._buffer),
            "noMatchFinals": self._no_match,
            "lastCandidate": dict(self._last_candidate),
            "lastSecond": dict(self._last_second),
            "lastRejection": self._last_rejection,
        }

    # ---------------------------------------------------------------- session

    def _set_status(self, text: str, state: str | None = None) -> None:
        self._status = str(text or "").strip()
        if state is not None:
            self._state = state

    def _reset_buffer(self) -> None:
        self._buffer.clear()
        self._no_match = 0
        self._last_key = ""
        self._last_revision = -1
        self._last_sequence = -1
        self._partial_key = ""
        self._partial_revision = -1
        self._partial_sequence = -1
        self._partial_utterance = ""
        self._partial_text = ""

    def _ensure_model(self, declaration: ReadingDeclaration) -> bool:
        if (self._session is not None
                and self._session.book == declaration.book
                and self._session.chapter == declaration.chapter
                and self._session.translation == self._translation):
            return True
        try:
            model = build_chapter_model(declaration.book, declaration.chapter,
                                        self._translation)
        except (LookupError, ValueError) as exc:
            self._set_status(f"Reading declaration rejected: {exc}", STATE_ALIGNING)
            return False
        self._generation += 1
        self._session = FollowSession(
            book=model.book,
            chapter=model.chapter,
            model=model,
            generation=self._generation,
            translation=self._translation,
            declared_start=declaration.start_verse,
            declared_end=declaration.end_verse,
            actual_current=declaration.start_verse,
            range_status=(RANGE_ACTIVE if declaration.end_verse is not None else RANGE_OPEN),
            initial_reference=declaration.initial_reference,
        )
        self._aligner = ChapterAligner(model)
        self._reset_buffer()
        self._manual = False
        return True

    def start(self, declaration: ReadingDeclaration) -> bool:
        """Apply a declaration and display its starting verse immediately."""

        same_chapter = (self._session is not None
                        and self._session.book == declaration.book
                        and self._session.chapter == declaration.chapter)
        previous_session = self._session
        previous_aligner = self._aligner
        previous_generation = self._generation
        if not self._ensure_model(declaration):
            return False
        session = self._session
        assert session is not None
        self._manual = False
        if same_chapter and not declaration.explicit_start and declaration.end_verse is None:
            # A repeated chapter-only mention is not a reason to throw away the
            # confirmed cursor or an active announced range.
            self._update_range_state()
            if session.range_status == RANGE_COMPLETE:
                self._set_status(
                    f"Range complete · {session.reference}", STATE_RANGE_COMPLETE
                )
            else:
                self._set_status(f"Following {session.scope} · {session.reference}",
                                 STATE_FOLLOWING)
            return True
        if (same_chapter and declaration.explicit_start
                and session.actual_current == declaration.start_verse
                and session.declared_end == declaration.end_verse):
            # A final reference after a stable partial already moved to the
            # same verse must not publish a duplicate presentation.
            self._update_range_state()
            self._set_status(
                (f"Range complete · {session.reference}")
                if session.range_status == RANGE_COMPLETE
                else f"Following {session.scope} · {session.reference}",
                STATE_RANGE_COMPLETE if session.range_status == RANGE_COMPLETE
                else STATE_FOLLOWING,
            )
            return True
        if same_chapter:
            session.declared_start = declaration.start_verse
            session.declared_end = declaration.end_verse
            if declaration.end_verse is None:
                session.range_status = RANGE_OPEN
            elif session.actual_current >= declaration.end_verse:
                session.range_status = RANGE_COMPLETE
            else:
                session.range_status = RANGE_ACTIVE
            # An end-only refinement ("continue down to verse 10") keeps the
            # actual cursor; an explicit start moves it immediately.
            if declaration.end_only:
                self._reset_buffer()
                self._set_status(
                    f"Following {session.scope} · range through verse {declaration.end_verse}",
                    STATE_FOLLOWING,
                )
                return True
        self._set_status(f"Initializing {session.scope}", STATE_INITIALIZING)
        if not self._present(declaration.initial_reference):
            # The corpus row could not be placed on air.  Keep the last
            # confirmed chapter rather than moving Follow's metadata ahead of
            # the presentation service.
            self._session = previous_session
            self._aligner = previous_aligner
            self._generation = previous_generation
            self._set_status(
                f"{declaration.initial_reference} could not be presented",
                STATE_ALIGNING,
            )
            return False
        session.actual_current = declaration.start_verse
        session.initial_reference = declaration.initial_reference
        self._reset_buffer()
        self._update_range_state()
        if session.range_status == RANGE_COMPLETE:
            self._set_status(
                f"Range complete · {session.reference}", STATE_RANGE_COMPLETE
            )
        else:
            self._set_status(f"Following {session.scope}", STATE_FOLLOWING)
        return True

    def pause(self) -> None:
        if self._session is not None:
            self._set_status(self._status, STATE_PAUSED)

    def begin_recovery(self) -> None:
        """Expose controlled reacquisition while existing retrieval runs."""

        if self._session is not None:
            self._set_status("Reacquiring passage…", STATE_REACQUIRING)

    def end_recovery(self) -> None:
        """Return to the confirmed chapter status when recovery found nothing."""

        if self._session is None or self._state != STATE_REACQUIRING:
            return
        self._update_range_state()
        if self._session.range_status == RANGE_COMPLETE:
            self._set_status(
                f"Range complete · {self._session.reference}", STATE_RANGE_COMPLETE
            )
        else:
            self._set_status(f"Following {self._session.scope}", STATE_FOLLOWING)

    def source_changed(self) -> None:
        """A new ASR session invalidates buffered transcript context."""

        self._reset_buffer()
        self._last_key = ""
        self._last_revision = -1
        self._last_sequence = -1
        if self._session is None:
            return
        self._generation += 1
        self._session.generation = self._generation
        if self._state not in (STATE_PAUSED, STATE_MANUAL):
            self._set_status(self._status, self._state)

    def resume(self) -> None:
        self._manual = False
        if self._session is None:
            self._set_status("Reading follow listening for a chapter declaration",
                             STATE_LISTENING)
            return
        self._update_range_state()
        self._set_status(
            ("Range complete · " + self._session.reference)
            if self._session.range_status == RANGE_COMPLETE
            else f"Following {self._session.scope}",
            STATE_RANGE_COMPLETE if self._session.range_status == RANGE_COMPLETE
            else STATE_FOLLOWING,
        )

    def manual_override(self) -> None:
        if self._session is None:
            return
        self._manual = True
        self._set_status(
            f"Manual override · {self._session.reference}",
            STATE_MANUAL,
        )

    def adopt_manual_position(self, book: str, chapter: int, verse: int) -> None:
        """Keep a manual selection authoritative and usable after an explicit resume.

        Selecting another chapter ends the old alignment scope; selecting a
        verse in the same chapter only moves the confirmed position.  A manual
        selection never publishes anything itself.
        """

        session = self._session
        if session is None:
            return
        if (str(book).casefold() != session.book.casefold()
                or int(chapter) != session.chapter):
            try:
                number = int(verse)
                model = build_chapter_model(str(book), int(chapter),
                                            self._translation)
                span = model.verse(number)
            except (LookupError, TypeError, ValueError):
                span = None
            if span is not None:
                self._generation += 1
                self._session = FollowSession(
                    book=model.book,
                    chapter=model.chapter,
                    model=model,
                    generation=self._generation,
                    translation=self._translation,
                    declared_start=number,
                    declared_end=None,
                    actual_current=number,
                    range_status=RANGE_OPEN,
                    initial_reference=f"{model.book} {model.chapter}:{number}",
                )
                self._aligner = ChapterAligner(model)
                self._reset_buffer()
                self._manual = True
                self._set_status("Manual override · new passage selected", STATE_MANUAL)
                return
            self._session = None
            self._aligner = None
            self._reset_buffer()
            self._generation += 1
            self._manual = True
            self._set_status("Manual override · new passage selected", STATE_MANUAL)
            return
        try:
            number = int(verse)
        except (TypeError, ValueError):
            return
        if session.model.verse(number) is None:
            return
        session.actual_current = number
        self._update_range_state()

    def stop(self) -> None:
        self._session = None
        self._aligner = None
        self._reset_buffer()
        self._manual = False
        self._generation += 1
        self._set_status("Reading follow stopped", STATE_DISABLED)

    def set_translation(self, translation: str) -> None:
        value = str(translation or "kjv")
        if value == self._translation:
            return
        session = self._session
        if session is None:
            self._translation = value
            return
        try:
            model = build_chapter_model(session.book, session.chapter, value)
        except (LookupError, ValueError) as exc:
            self._set_status(f"Translation reference unavailable: {exc}", self._state)
            return
        self._translation = value
        # Old worker results carry the previous model/translation snapshot and
        # must not be allowed to overwrite the refreshed session.
        self._generation += 1
        session.generation = self._generation
        session.model = model
        session.translation = value
        self._aligner = ChapterAligner(model)
        self._reset_buffer()

    def reacquire(self, book: str, chapter: int, verse: int) -> bool:
        """Adopt a strong existing-retrieval result as a new chapter scope.

        This is called only after sustained local alignment failure and a
        retrieval row that already carries its own evidence.  It publishes one
        canonical verse through the same navigation seam and increments the
        generation, so older results cannot overwrite the new scope.
        """

        try:
            model = build_chapter_model(book, int(chapter), self._translation)
        except (LookupError, ValueError) as exc:
            self._set_status(f"Reacquisition rejected: {exc}", self._state)
            return False
        number = int(verse)
        if model.verse(number) is None:
            return False
        reference = f"{model.book} {model.chapter}:{number}"
        if not self._present(reference):
            return False
        self._generation += 1
        self._session = FollowSession(
            book=model.book,
            chapter=model.chapter,
            model=model,
            generation=self._generation,
            translation=self._translation,
            declared_start=number,
            declared_end=None,
            actual_current=number,
            range_status=RANGE_OPEN,
            initial_reference=reference,
        )
        self._aligner = ChapterAligner(model)
        self._manual = False
        self._reset_buffer()
        self._set_status(f"Reacquired · {reference}", STATE_FOLLOWING)
        return True

    # --------------------------------------------------------------- matching

    def prepare_partial(self, event: dict) -> FollowAlignmentRequest | None:
        """Validate one stable partial and snapshot it for a worker.

        The stable prefix, not the full hypothesis, is the evidence.  The
        partial is not appended to the final buffer: a later final must add the
        utterance exactly once, and successive revisions of the same utterance
        must not accumulate copies.
        """

        if self._session is None or self._manual or self._state == STATE_PAUSED:
            return None
        payload = dict(event or {})
        stable = bool(payload.get("stable") or payload.get("isStable"))
        kind = str(payload.get("kind") or "")
        if kind != "partial" or not stable:
            return None
        text = " ".join(str(payload.get("text") or "").split())
        if len(text.split()) < 2:
            return None
        session = str(payload.get("sessionId") or payload.get("session_id") or "")
        utterance = str(payload.get("utteranceId") or payload.get("utterance_id") or "")
        if not utterance:
            return None
        try:
            revision = int(payload.get("revision") or 0)
            sequence = int(payload.get("sequence") or 0)
        except (TypeError, ValueError):
            return None
        key = f"{session}:{utterance}"
        if key == self._last_key and revision <= self._last_revision:
            return None
        if key == self._partial_key and revision <= self._partial_revision:
            return None
        if sequence > 0 and self._partial_sequence > 0 and sequence <= self._partial_sequence:
            return None
        self._partial_key = key
        self._partial_revision = revision
        self._partial_sequence = sequence
        self._partial_utterance = utterance
        self._partial_text = text
        now = time.monotonic()
        try:
            asr_timestamp = float(payload.get("timestamp") or 0.0)
        except (TypeError, ValueError):
            asr_timestamp = 0.0
        try:
            received_at = float(payload.get("receivedAt") or 0.0)
        except (TypeError, ValueError):
            received_at = 0.0
        return FollowAlignmentRequest(
            generation=self._generation,
            session_id=session,
            utterance_id=utterance,
            revision=revision,
            sequence=sequence,
            text=text,
            current=int(self._session.actual_current),
            book=self._session.book,
            chapter=int(self._session.chapter),
            translation=self._translation,
            model=self._session.model,
            submitted_at=now,
            asr_timestamp=asr_timestamp,
            received_at=received_at or now,
            partial=True,
            correlation_id=key,
        )

    def accept_partial(self, request: FollowAlignmentRequest | None,
                       candidates: list[MatchCandidate]) -> bool:
        """Apply a worker result only while its snapshot is still current."""

        session = self._session
        if (request is None or session is None or self._manual
                or self._state == STATE_PAUSED):
            return False
        request_key = f"{request.session_id}:{request.utterance_id}"
        if (request.generation != self._generation
                or request.translation != self._translation
                or session.translation != self._translation
                or request.model is not session.model
                or request.book != session.book
                or request.chapter != session.chapter
                or request.current != session.actual_current
                or (request.revision < self._partial_revision
                    and not self._partial_text.startswith(request.text))
                or (request_key == self._last_key
                    and self._last_revision >= request.revision)
                or request.utterance_id != self._partial_utterance):
            return False
        return self._apply_candidates(candidates, request.text, partial=True)

    def observe_partial(self, event: dict,
                        candidates: list[MatchCandidate] | None = None) -> bool:
        """Synchronously consume a stable partial (worker-free callers/tests)."""

        request = self.prepare_partial(event)
        if request is None:
            return False
        if candidates is None:
            candidates = self._candidates(request.text, request.current)
        return self.accept_partial(request, candidates)

    def _event_key(self, event: dict) -> tuple[str, str, int, int, str] | None:
        payload = dict(event or {})
        if not payload.get("final") and str(payload.get("kind") or "") != "final":
            return None
        text = " ".join(str(payload.get("text") or "").split())
        if len(text.split()) < 2:
            return None
        session = str(payload.get("sessionId") or payload.get("session_id") or "")
        utterance = str(payload.get("utteranceId") or payload.get("utterance_id") or "")
        revision = int(payload.get("revision") or 0)
        sequence = int(payload.get("sequence") or 0)
        if not utterance:
            return None
        return (session, utterance, revision, sequence, text)

    def _seen(self, event: dict) -> bool:
        key = self._event_key(event)
        if key is None:
            return True
        session, utterance, revision, sequence, _text = key
        if (sequence > 0 and self._last_sequence > 0
                and sequence <= self._last_sequence):
            return True
        combined = f"{session}:{utterance}"
        if combined == self._last_key and revision <= self._last_revision:
            return True
        self._last_key = combined
        self._last_revision = revision
        if sequence > 0:
            self._last_sequence = sequence
        return False

    def _buffer_text(self) -> str:
        return " ".join(str(item.get("text") or "") for item in self._buffer)

    def _add_buffer(self, text: str) -> None:
        self._buffer.append({"text": text})
        while len(self._buffer) > BUFFER_FINALS:
            self._buffer.pop(0)
        while (len(self._buffer) > 1
               and len(self._buffer_text().split()) > BUFFER_TOKENS):
            self._buffer.pop(0)

    def _candidates(self, latest: str, current: int | None = None) -> list[MatchCandidate]:
        if self._aligner is None:
            return []
        latest_candidates = self._aligner.candidates(latest, near=current)
        if (latest_candidates
                and latest_candidates[0].score >= 0.82
                and latest_candidates[0].exact_anchor):
            # A complete distinctive verse is already decisive.  Avoid a second
            # full-chapter pass over the rolling context on every normal final.
            return latest_candidates
        combined = self._buffer_text()
        if combined and combined != latest:
            combined_candidates = self._aligner.candidates(combined, near=current)
            # The combined buffer helps when a verse is split across finals or
            # crosses a verse boundary.  Keep the better score for each verse.
            by_verse = {row.verse: row for row in latest_candidates}
            for row in combined_candidates:
                current = by_verse.get(row.verse)
                if current is None or row.score > current.score:
                    by_verse[row.verse] = row
            return sorted(by_verse.values(), key=lambda item: (-item.score, item.verse))
        return latest_candidates

    def _threshold(self, candidate: MatchCandidate, current: int) -> float:
        session = self._session
        assert session is not None
        distance = abs(int(candidate.verse) - int(current))
        if distance <= 2:
            return LOCAL_ACCEPT
        if distance <= 4:
            return SMALL_JUMP_ACCEPT
        return LARGE_JUMP_ACCEPT

    def _in_declared_range(self, verse: int) -> bool:
        session = self._session
        if session is None or session.declared_end is None:
            return True
        return int(session.declared_start) <= int(verse) <= int(session.declared_end)

    def _update_range_state(self) -> None:
        session = self._session
        if session is None:
            return
        if session.declared_end is None:
            session.range_status = RANGE_OPEN
            return
        if not self._in_declared_range(session.actual_current):
            session.range_status = RANGE_SUPERSEDED
        elif session.actual_current == session.declared_end:
            session.range_status = RANGE_COMPLETE
        else:
            session.range_status = RANGE_ACTIVE

    def _move(self, verse: int, reason: str) -> bool:
        session = self._session
        if session is None or verse == session.actual_current:
            return False
        reference = f"{session.book} {session.chapter}:{verse}"
        if not self._present(reference):
            self._set_status(f"Could not present {reference}", STATE_ALIGNING)
            return False
        session.actual_current = int(verse)
        self._update_range_state()
        if session.range_status == RANGE_COMPLETE:
            self._set_status(f"Range complete · {reference}", STATE_RANGE_COMPLETE)
        elif session.range_status == RANGE_SUPERSEDED:
            self._set_status(f"Extended beyond range · {reference}", STATE_FOLLOWING)
        else:
            self._set_status(f"Following · {reference}", STATE_FOLLOWING)
        return True

    def observe(self, event: dict) -> bool:
        """Consume one final transcript event and move only on sufficient evidence."""

        if self._session is None or self._manual or self._state == STATE_PAUSED:
            return False
        if self._seen(event):
            return False
        payload = dict(event or {})
        text = " ".join(str(payload.get("text") or "").split())
        if not text:
            return False
        session = self._session
        self._add_buffer(text)
        self._partial_text = ""
        candidates = self._candidates(text, current=session.actual_current)
        return self._apply_candidates(candidates, text, partial=False)

    def _apply_candidates(self, candidates: list[MatchCandidate], latest: str,
                          *, partial: bool) -> bool:
        """Shared stabilizer for final and stable-partial evidence.

        A stable partial is exploratory evidence until it clears the same
        sequence/ambiguity/threshold rules as a final.  It additionally needs a
        chapter-unique anchor, so a generic phrase cannot move the display just
        because the ASR happened to stop changing it.
        """

        session = self._session
        if session is None:
            return False
        if not candidates:
            self._last_candidate = {}
            self._last_second = {}
            self._last_rejection = "no candidate"
            self._no_match += 1
            if self._no_match >= 3:
                self._set_status(
                    f"Following {session.scope} · waiting for reliable reading",
                    STATE_FOLLOWING,
                )
            return False
        top = candidates[0]
        second = candidates[1] if len(candidates) > 1 else None
        self._last_candidate = top.as_dict()
        self._last_second = second.as_dict() if second is not None else {}
        if (second is not None and top.score - second.score < AMBIGUITY_MARGIN
                and top.verse != session.actual_current):
            self._last_rejection = "ambiguous candidate separation"
            self._no_match += 1
            return False
        # A declared range sets the starting point and status only.  Reading
        # outside it is followed under the same evidence rules as any other
        # in-chapter move, so verse 8 after a "3 to 7" range advances normally.
        if partial and top.verse != session.actual_current and not top.exact_anchor:
            self._last_rejection = "stable partial without distinctive anchor"
            self._no_match += 1
            return False
        threshold = self._threshold(top, session.actual_current)
        if top.score < threshold:
            self._last_rejection = "below threshold"
            self._no_match += 1
            return False
        if top.verse == session.actual_current:
            self._no_match = 0
            self._last_rejection = "already current"
            self._update_range_state()
            if session.range_status == RANGE_COMPLETE:
                self._set_status(
                    f"Range complete · {session.reference}", STATE_RANGE_COMPLETE
                )
            else:
                self._set_status(f"Following · {session.reference}", STATE_FOLLOWING)
            return False
        # Large jumps and movement beyond the announced end need a distinctive
        # sequence, not just a loose overlap.
        if top.verse != session.actual_current:
            distance = abs(int(top.verse) - int(session.actual_current))
            if distance > 4 and not top.exact_anchor:
                self._last_rejection = "large jump without distinctive anchor"
                self._no_match += 1
                return False
        self._no_match = 0
        self._last_rejection = ""
        return self._move(top.verse, "alignment candidate")
