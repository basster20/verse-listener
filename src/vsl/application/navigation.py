"""Scripture navigation, last-selection history and reading-follow state.

The one authoritative verse remains :class:`PresentationService`. This object
only decides *which* exact canonical reference should be presented next; it
never stores a second copy of the verse text and never renders anything.

Navigation is corpus-driven and exact. A missing verse is reported, never
replaced with a neighbour. ``next_chapter``/``previous_chapter`` stay inside
the current book.
Verse-level movement crosses chapters and books so continuous reading works.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from difflib import SequenceMatcher

from PySide6.QtCore import Property, QObject, Signal, Slot

from ..follow.aligner import normalize_tokens
from ..follow.declarations import parse_declaration
from ..follow.engine import ChapterFollow
from ..follow.worker import FollowAlignmentScheduler
from ..retrieval.corpus import corpus

_REFERENCE = re.compile(r"^(?P<book>.+?)\s+(?P<chapter>\d+):(?P<verse>\d+)(?:-(?P<end>\d+))?$")

_RECOVERY_INTERVAL_SECONDS = 2.0

_STOP_WORDS = frozenset({
    "the", "and", "for", "that", "with", "from", "this", "shall", "unto",
    "you", "your", "his", "her", "him", "she", "they", "them", "are",
    "was", "were", "have", "has", "had", "not", "but", "all", "who",
    "will", "would", "can", "could", "into", "upon", "than", "then",
})


def _content_terms(text: str) -> set[str]:
    """Words useful for transcript-to-Scripture alignment.

    Short function words are not evidence of reading, and punctuation or case
    differences must not prevent a genuine match.
    """

    words = re.findall(r"[^\W\d_]{3,}", str(text or "").casefold())
    return {word for word in words if word not in _STOP_WORDS}


def _reading_evidence(spoken: str, verse: str) -> bool:
    """Whether a final segment contains enough of this verse to be reading.

    A short sermon sentence that happens to share one word is not enough. We
    require either broad coverage of the verse, or a strong overlap with the
    spoken words (a contiguous reading fragment). This deliberately favours
    staying on the current verse when evidence is weak.
    """

    event_terms = _content_terms(spoken)
    verse_terms = _content_terms(verse)
    if len(event_terms) < 3 or not verse_terms:
        return False
    overlap = event_terms & verse_terms
    if not overlap:
        return False
    verse_coverage = len(overlap) / len(verse_terms)
    event_coverage = len(overlap) / len(event_terms)
    # A short verse can be covered by a short reading; a long verse needs a
    # substantial portion before the display advances.
    return verse_coverage >= 0.55 or (event_coverage >= 0.70 and len(overlap) >= 3)


def _reference_parts(reference: str) -> tuple[str, int, int, int | None] | None:
    match = _REFERENCE.match(str(reference or "").strip())
    if not match:
        return None
    try:
        return (match.group("book"), int(match.group("chapter")),
                int(match.group("verse")), int(match.group("end")) if match.group("end") else None)
    except (TypeError, ValueError):
        return None


class ScriptureNavigation(QObject):
    """Exact verse navigation, history and the reading-follow state machine."""

    stateChanged = Signal()

    def __init__(self, workspace, presentation, present_row: Callable[[dict, bool], bool],
                 parent: QObject | None = None, *, diagnostics=None) -> None:
        super().__init__(parent)
        self._workspace = workspace
        self._presentation = presentation
        self._present_row = present_row
        self._diagnostics = diagnostics
        self._diag_correlation = ""
        self._diag_mode = "stable_partial"
        self._current = ""
        self._current_translation = ""
        self._history: list[str] = []
        self._follow_state = "stopped"
        self._follow_end = ""
        self._chapter_follow = ChapterFollow(
            self._present_follow,
            str(getattr(workspace, "bibleTranslation", "kjv") or "kjv").lower(),
        )
        self._follow_scheduler = FollowAlignmentScheduler(
            self, diagnostics=diagnostics)
        self._follow_scheduler.resultReady.connect(
            self._on_follow_alignment_result)
        self._last_follow_key = ""
        self._last_follow_revision = -1
        self._last_follow_sequence = -1
        self._last_recovery_attempt = 0.0
        self._follow_latency: list[dict] = []
        self._translation_selections = 0
        self._translation_follow_checks = 0
        self._translation_follow_preserved = 0
        self._translation_follow_lost = 0
        self._status = "Ready"
        self._sync_from_presentation()

    # --------------------------------------------------------------- helpers

    def _sync_from_presentation(self) -> None:
        parts = _reference_parts(self._presentation.reference)
        if parts:
            self._current = f"{parts[0]} {parts[1]}:{parts[2]}"
        self._current_translation = str(self._presentation.translation or "")

    def _store(self):
        return corpus(self._workspace.bibleTranslation.lower())

    def _diag(self, event: str, **fields) -> None:
        service = self._diagnostics
        if service is None:
            return
        try:
            service.record(event, **fields)
        except Exception:  # noqa: BLE001 - diagnostics must never stop navigation
            pass

    def _row(self, reference: str) -> dict:
        return self._workspace.bibleRowForReference(reference)

    @staticmethod
    def _canonical(reference: str) -> str:
        parts = _reference_parts(reference)
        return f"{parts[0]} {parts[1]}:{parts[2]}" if parts else ""

    def _set_status(self, text: str) -> None:
        value = str(text or "").strip()
        if value != self._status:
            self._status = value
            self.stateChanged.emit()

    def _set_follow(self, state: str) -> None:
        if state not in ("stopped", "active", "paused"):
            return
        if state != self._follow_state:
            self._follow_state = state
            self.stateChanged.emit()

    def note_presented(self, reference: str, translation: str = "",
                       *, record_history: bool = False) -> None:
        """Record the verse actually placed on air by PresentationService.

        Manual presentations append the previous reference to the last-selection
        history. Automatic detection and reading-follow advances update the
        current reference without polluting that history.
        """

        canonical = self._canonical(reference)
        if not canonical:
            return
        if record_history and self._current and self._current != canonical:
            self._history.append(self._current)
            del self._history[:-20]
        self._current = canonical
        self._current_translation = str(translation or self._current_translation or "")
        self.stateChanged.emit()

    def _present(self, reference: str, *, record_history: bool) -> bool:
        row = self._row(reference)
        if not row:
            self._set_status(f"{reference} is not present in {self._workspace.bibleTranslation}.")
            return False
        if not self._present_row(row, record_history):
            self._set_status(f"Could not present {reference}.")
            return False
        canonical = self._canonical(str(row.get("reference") or reference))
        self._current = canonical or reference
        self._current_translation = str(row.get("translation") or "")
        self.stateChanged.emit()
        return True

    def _present_follow(self, reference: str) -> bool:
        """The Follow engine's only presentation seam.

        ``_present_navigation_row`` suppresses manual-override bookkeeping for
        this route; Follow itself owns the cursor and only asks the existing
        navigation seam to place one exact validated verse on air.
        """

        correlation = self._diag_correlation
        started_ns = time.perf_counter_ns()
        self._diag(
            "presentation_update_started", at_ns=started_ns,
            correlation_id=correlation, mode=self._diag_mode,
            reference=reference,
        )
        presented = self._present(reference, record_history=False)
        if presented:
            self._diag(
                "presentation_update_completed", at_ns=time.perf_counter_ns(),
                correlation_id=correlation, mode=self._diag_mode,
                reference=reference,
            )
        return presented

    def _move_to_record(self, record, *, action: str, record_history: bool = True) -> bool:
        if record is None:
            return False
        reference = getattr(record, "reference", "")
        if not reference:
            self._set_status("No Scripture reference is available.")
            return False
        if not self._present(reference, record_history=record_history):
            return False
        self.note_manual_presentation()
        self._set_status(f"{action} · {reference}")
        return True

    # -------------------------------------------------------------- properties

    @Property(str, notify=stateChanged)
    def currentReference(self) -> str:
        return self._current

    @Property(str, notify=stateChanged)
    def currentTranslation(self) -> str:
        return self._current_translation

    @Property(str, notify=stateChanged)
    def followState(self) -> str:
        return self._follow_state

    @Property(dict, notify=stateChanged)
    def followLatency(self) -> dict:
        """Recent stable-partial/final latency samples and their distribution.

        Samples are collected on the GUI thread after the existing presentation
        seam returns.  They measure scheduling and VSL processing, not the ASR
        model's acoustic latency or physical display scanout.
        """

        samples = list(self._follow_latency)
        if not samples:
            return {"samples": 0, "metrics": {}}

        def summary(key: str) -> dict:
            values = sorted(float(row.get(key) or 0.0) * 1000.0
                            for row in samples if row.get(key) is not None)
            if not values:
                return {"median": 0.0, "p95": 0.0, "max": 0.0, "count": 0}
            index = min(len(values) - 1, max(0, int(round(0.95 * (len(values) - 1)))))
            middle = values[len(values) // 2]
            return {"median": round(middle, 3), "p95": round(values[index], 3),
                    "max": round(values[-1], 3), "count": len(values)}

        metrics = {key: summary(key) for key in (
            "asrToStable", "queue", "matching", "delivery", "stableToVisible",
            "submittedToVisible")}
        return {"samples": len(samples), "metrics": metrics,
                "last": dict(samples[-1])}

    @Property(bool, notify=stateChanged)
    def followActive(self) -> bool:
        return self._follow_state == "active"

    @Property(bool, notify=stateChanged)
    def followPaused(self) -> bool:
        return self._follow_state == "paused"

    @Property(str, notify=stateChanged)
    def followLabel(self) -> str:
        if self._follow_state == "active":
            return "Reading follow active"
        if self._follow_state == "paused":
            return "Reading follow paused"
        return "Reading follow stopped"

    @Property(str, notify=stateChanged)
    def followDetail(self) -> str:
        """Readable chapter/range status for the existing Follow status row."""

        if self._chapter_follow.session is None:
            return self._status
        return self._chapter_follow.status_text

    @Property(str, notify=stateChanged)
    def followEnd(self) -> str:
        if self._chapter_follow.session is not None:
            return self._chapter_follow.range_reference
        return self._follow_end

    @Property(str, notify=stateChanged)
    def followRange(self) -> str:
        session = self._chapter_follow.session
        if session is None or session.declared_end is None:
            return ""
        return f"{session.declared_start}-{session.declared_end}"

    @Property(bool, notify=stateChanged)
    def followRangeActive(self) -> bool:
        return self._chapter_follow.range_status == "active"

    @Property(bool, notify=stateChanged)
    def followRangeComplete(self) -> bool:
        return self._chapter_follow.range_status == "complete"

    @Property(bool, notify=stateChanged)
    def followManualOverride(self) -> bool:
        return self._chapter_follow.manual

    @Property(int, notify=stateChanged)
    def followGeneration(self) -> int:
        return self._chapter_follow.generation

    @Property("QVariant", notify=stateChanged)
    def followRetainedAfterTranslation(self) -> str:
        """Measured preserved/checked count for translation changes in Follow."""

        if not self._translation_follow_checks:
            return ""
        return (f"{self._translation_follow_preserved}/"
                f"{self._translation_follow_checks}")

    @Property("QVariant", notify=stateChanged)
    def followStateLostAfterTranslation(self):
        """Measured count, or None when no change occurred during Follow."""

        if not self._translation_follow_checks:
            return None
        return int(self._translation_follow_lost)

    @Property(int, notify=stateChanged)
    def translationSelections(self) -> int:
        return int(self._translation_selections)

    @Property("QVariantMap", notify=stateChanged)
    def followDiagnostics(self) -> dict:
        data = self._chapter_follow.diagnostics()
        data.update({
            "followState": self._follow_state,
            "current": self._current,
            "rangeReference": self.followRange,
            "status": self._status,
        })
        return data

    @Property(int, notify=stateChanged)
    def historyDepth(self) -> int:
        return len(self._history)

    @Property(str, notify=stateChanged)
    def statusText(self) -> str:
        return self._status

    # --------------------------------------------------------------- commands

    @Slot(result=bool)
    def nextVerse(self) -> bool:
        parts = _reference_parts(self._current)
        if not parts:
            self._set_status("No current verse to advance from.")
            return False
        store = self._store()
        record = store.record_for_id(f"{parts[0]}.{parts[1]}.{parts[2]}")
        if record is None:
            self._set_status(f"{self._current} is not present in {self._workspace.bibleTranslation}.")
            return False
        if record.row + 1 >= len(store.records):
            self._set_status(f"End of {record.book} {record.chapter}: no next verse.")
            return False
        return self._move_to_record(store.records[record.row + 1], action="Next verse")

    @Slot(result=bool)
    def previousVerse(self) -> bool:
        parts = _reference_parts(self._current)
        if not parts:
            self._set_status("No current verse to move back from.")
            return False
        store = self._store()
        record = store.record_for_id(f"{parts[0]}.{parts[1]}.{parts[2]}")
        if record is None:
            self._set_status(f"{self._current} is not present in {self._workspace.bibleTranslation}.")
            return False
        if record.row <= 0:
            self._set_status("Beginning of Genesis: no previous verse.")
            return False
        return self._move_to_record(store.records[record.row - 1], action="Previous verse")

    @Slot(result=bool)
    def nextChapter(self) -> bool:
        parts = _reference_parts(self._current)
        if not parts:
            self._set_status("No current chapter to advance from.")
            return False
        store = self._store()
        chapters = store.chapters(parts[0])
        if not chapters or parts[1] not in chapters:
            self._set_status(f"Chapter {parts[1]} is not present in {parts[0]}.")
            return False
        index = chapters.index(parts[1])
        if index + 1 >= len(chapters):
            self._set_status(f"End of {parts[0]}: chapter {parts[1]} is the last chapter.")
            return False
        target = store.verse(parts[0], chapters[index + 1], 1)
        if target is None:
            self._set_status(f"{parts[0]} {chapters[index + 1]} has no verse 1.")
            return False
        return self._move_to_record(target, action="Next chapter")

    @Slot(result=bool)
    def previousChapter(self) -> bool:
        parts = _reference_parts(self._current)
        if not parts:
            self._set_status("No current chapter to move back from.")
            return False
        store = self._store()
        chapters = store.chapters(parts[0])
        if not chapters or parts[1] not in chapters:
            self._set_status(f"Chapter {parts[1]} is not present in {parts[0]}.")
            return False
        index = chapters.index(parts[1])
        if index == 0:
            self._set_status(f"{parts[0]} starts at chapter 1.")
            return False
        target = store.verse(parts[0], chapters[index - 1], 1)
        if target is None:
            self._set_status(f"{parts[0]} {chapters[index - 1]} has no verse 1.")
            return False
        return self._move_to_record(target, action="Previous chapter")

    @Slot(int, result=bool)
    def goToVerse(self, verse: int) -> bool:
        parts = _reference_parts(self._current)
        if not parts:
            self._set_status("No current chapter for a verse jump.")
            return False
        try:
            number = int(verse)
        except (TypeError, ValueError):
            self._set_status("That verse number is not valid.")
            return False
        store = self._store()
        record = store.verse(parts[0], parts[1], number)
        if record is None:
            self._set_status(f"{parts[0]} {parts[1]} has no verse {number}.")
            return False
        return self._move_to_record(record, action=f"Verse {number}")

    @Slot(int, result=bool)
    def goToChapter(self, chapter: int) -> bool:
        parts = _reference_parts(self._current)
        if not parts:
            self._set_status("No current book for a chapter jump.")
            return False
        try:
            number = int(chapter)
        except (TypeError, ValueError):
            self._set_status("That chapter number is not valid.")
            return False
        store = self._store()
        record = store.verse(parts[0], number, 1)
        if record is None:
            self._set_status(f"{parts[0]} has no chapter {number}.")
            return False
        return self._move_to_record(record, action=f"Chapter {number}")

    @Slot(str, result=bool)
    def goToChapterVerse(self, chapter: int, verse: int) -> bool:
        """A chapter and verse in the book on screen ("chapter 26 verse 2").

        Preachers working through one book often leave its name out. A
        chapter the book does not have is refused, so a reference meant for
        another book never lands on a wrong verse here.
        """

        parts = _reference_parts(self._current)
        if not parts:
            self._set_status("No current book for a chapter and verse.")
            return False
        try:
            chapter_number, verse_number = int(chapter), int(verse)
        except (TypeError, ValueError):
            self._set_status("That chapter or verse number is not valid.")
            return False
        record = self._store().verse(parts[0], chapter_number, verse_number)
        if record is None:
            self._set_status(f"{parts[0]} has no {chapter_number}:{verse_number}.")
            return False
        return self._move_to_record(
            record, action=f"Chapter {chapter_number} verse {verse_number}")

    def goToReference(self, reference: str) -> bool:
        """Navigate to a validated full or chapter reference.

        The parser supplies the canonical label. This method re-reads the
        authoritative corpus, so an invalid or missing verse is reported and
        the current presentation remains untouched.
        """

        parts = _reference_parts(reference)
        if parts is None:
            chapter_match = re.match(r"^(?P<book>.+?)\s+(?P<chapter>\d+)$",
                                     str(reference or "").strip())
            if chapter_match is None:
                self._set_status(f"{reference or 'That reference'} is not valid.")
                return False
            book = chapter_match.group("book")
            chapter = int(chapter_match.group("chapter"))
            store = self._store()
            records = store.verses_in(book, chapter)
            if not records:
                self._set_status(f"{book} has no chapter {chapter}.")
                return False
            return self._move_to_record(records[0], action=f"{book} {chapter}")
        book, chapter, verse, end = parts
        store = self._store()
        record = store.verse(book, chapter, verse)
        if record is None:
            self._set_status(f"{book} {chapter}:{verse} is not present in "
                             f"{self._workspace.bibleTranslation}.")
            return False
        return self._move_to_record(record, action=str(reference))

    @Slot(str, result=bool)
    def goToBook(self, book: str) -> bool:
        """Open a book at its first chapter and verse."""

        store = self._store()
        records = store.verses_in(book, 1)
        if not records:
            self._set_status(f"{book} is not present in "
                             f"{self._workspace.bibleTranslation}.")
            return False
        return self._move_to_record(records[0], action=f"Opened {book}")

    @Slot(int, result=bool)
    def goToBareNumber(self, number: int) -> bool:
        """Use a lone spoken number as a verse only when a chapter is open.

        The command parser only emits this for an utterance that is exactly a
        number; ordinary sentences containing numbers never reach here. The
        current chapter supplies the context, so a bare number can never jump
        to an unrelated book.
        """

        if not self._current:
            self._set_status("No current chapter for a bare-number verse jump.")
            return False
        return self.goToVerse(number)

    @Slot(result=bool)
    def goBack(self) -> bool:
        while self._history:
            target = self._history.pop()
            if target == self._current:
                continue
            if self._present(target, record_history=False):
                self.note_manual_presentation()
                self._set_status(f"Returned to {target}")
                self.stateChanged.emit()
                return True
            # A missing reference cannot become a silent substitution; report
            # it and continue to the previous valid state.
            self._set_status(f"{target} is not present in {self._workspace.bibleTranslation}.")
            return False
        self._set_status("No earlier verse selection is recorded.")
        return False

    # ---------------------------------------------------------- reading follow

    def _start_follow(self) -> bool:
        if not self._current:
            self._sync_from_presentation()
        # Follow may be armed before a reading is announced.  In that case the
        # next final declaration supplies both the chapter and the initial verse;
        # do not require the operator to select a verse first.
        row = self._row(self._current) if self._current else None
        if self._current and not row:
            self._set_status("Choose a verse before starting reading follow.")
            return False
        parts = _reference_parts(str(row.get("reference") or self._current)) if row else None
        shown = _reference_parts(self._presentation.reference)
        end = 0
        if (shown and shown[3] and parts and shown[0] == parts[0]
                and shown[1] == parts[1] and shown[2] == parts[2]):
            end = shown[3]
        self._follow_end = f"{parts[0]} {parts[1]}:{end}" if parts and end else ""
        self._last_follow_key = ""
        self._last_follow_revision = -1
        self._last_follow_sequence = -1
        self._follow_scheduler.invalidate(self._chapter_follow.generation)
        if self._chapter_follow.manual or self._chapter_follow.state == "paused":
            self._chapter_follow.resume()
        self._set_follow("active")
        if self._chapter_follow.session is not None:
            self._set_status(self._chapter_follow.status_text)
        elif self._current:
            self._set_status(f"Reading follow active at {self._current}")
        else:
            self._set_status("Reading follow listening for a chapter declaration")
        return True

    @Slot(result=bool)
    def startFollow(self) -> bool:
        return self._start_follow()

    @Slot(result=bool)
    def pauseFollow(self) -> bool:
        if self._follow_state != "active":
            return False
        self._chapter_follow.pause()
        self._follow_scheduler.invalidate(self._chapter_follow.generation)
        self._set_follow("paused")
        self._set_status(f"Reading follow paused at {self._current}")
        return True

    @Slot(result=bool)
    def resumeFollow(self) -> bool:
        if self._follow_state != "paused":
            return False
        self._chapter_follow.resume()
        self._last_follow_key = ""
        self._last_follow_revision = -1
        self._last_follow_sequence = -1
        self._follow_scheduler.invalidate(self._chapter_follow.generation)
        self._set_follow("active")
        self._set_status(
            self._chapter_follow.status_text
            if self._chapter_follow.session is not None
            else f"Reading follow resumed at {self._current}"
        )
        return True

    @Slot(result=bool)
    def stopFollow(self) -> bool:
        if self._follow_state == "stopped":
            return False
        self._chapter_follow.stop()
        self._follow_scheduler.invalidate(self._chapter_follow.generation)
        self._set_follow("stopped")
        self._follow_end = ""
        self._set_status(f"Reading follow stopped at {self._current}")
        return True

    def accept_declaration(self, text: str) -> bool:
        """Initialize/refine Follow from an explicit navigation utterance.

        The ASR navigation grammar runs before the Follow callback.  When Follow
        is active, an utterance such as "Open Genesis 20" or "Start from
        Genesis 20 verse 3" must initialize the chapter session rather than
        bypass it as a one-off navigation command.
        """

        if self._follow_state != "active":
            return False
        declaration = self._declaration_for(text)
        if declaration is None:
            return False
        if self._chapter_follow.start(declaration):
            self._follow_end = ""
            self._set_status(self._chapter_follow.status_text)
            return True
        return False

    def try_recovery(self, text: str) -> bool:
        """Use existing retrieval only after sustained local alignment failure.

        A local chapter miss is common during commentary and must not trigger a
        Bible-wide search.  Recovery is therefore gated by three consecutive
        misses, a throttle, and existing retrieval evidence; the candidate is
        adopted only when it is a strong different chapter.
        """

        engine = self._chapter_follow
        session = engine.session
        if (self._follow_state != "active" or session is None
                or not engine.needs_recovery):
            return False
        now = time.monotonic()
        if now - self._last_recovery_attempt < _RECOVERY_INTERVAL_SECONDS:
            return False
        self._last_recovery_attempt = now
        query = " ".join(str(text or "").split())
        if len(query.split()) < 5:
            return False
        engine.begin_recovery()
        self.stateChanged.emit()
        try:
            self._workspace.runRetrievalPath(query, "auto")
        except Exception:  # noqa: BLE001 - recovery failure retains the display
            engine.end_recovery()
            self.stateChanged.emit()
            return False
        for row in list(getattr(self._workspace, "retrievalRows", ()) or ()):
            book = str(row.get("book") or "")
            chapter = int(row.get("chapter") or 0)
            verse = int(row.get("verse") or 0)
            if not book or chapter <= 0:
                parts = _reference_parts(str(row.get("reference") or ""))
                if parts:
                    book, chapter, verse = parts[0], parts[1], parts[2]
            if not book or chapter <= 0:
                continue
            if (book.casefold() == session.book.casefold()
                    and chapter == session.chapter):
                continue
            path = str(row.get("path") or "")
            score = float(row.get("score") or 0.0)
            evidence = dict(row.get("evidence") or {})
            coverage = float(evidence.get("coverage") or score)
            strong = path == "reference"
            if path != "reference":
                # A shingle hit on commentary can be numerically high because
                # the same common words occur across Scripture.  Confirm the
                # candidate against its own verse text as a sequence, not only
                # the retrieval coverage number.
                target = normalize_tokens(str(row.get("text") or ""))
                spoken = normalize_tokens(query)
                sequence = (SequenceMatcher(None, spoken, target, autojunk=False).ratio()
                            if len(spoken) >= 4 and len(target) >= 4 else 0.0)
                strong = (score >= 0.86 and coverage >= 0.80
                          and sequence >= 0.62)
            if not strong or verse <= 0:
                continue
            if engine.reacquire(book, chapter, verse):
                self._last_follow_key = ""
                self._last_follow_revision = -1
                self._set_status(engine.status_text)
                return True
        engine.end_recovery()
        self.stateChanged.emit()
        return False

    def note_manual_presentation(self) -> None:
        """An operator selection takes presentation ownership from Follow."""

        if self._chapter_follow.session is None:
            return
        parts = _reference_parts(self._presentation.reference)
        if parts is not None:
            self._chapter_follow.adopt_manual_position(parts[0], parts[1], parts[2])
        self._chapter_follow.manual_override()
        self._follow_scheduler.invalidate(self._chapter_follow.generation)
        self._set_follow("paused")
        self._set_status(self._chapter_follow.status_text)

    def note_translation_changed(self, translation: str, *,
                                  correlation_id: str = "") -> None:
        """Keep the canonical cursor while rebuilding matching text."""

        session = self._chapter_follow.session
        before_reference = (
            f"{session.book} {session.chapter}:{session.actual_current}"
            if session is not None else str(self._presentation.reference or "")
        )
        before_current = int(session.actual_current) if session is not None else 0
        before_state = str(self._follow_state)
        started_ns = time.perf_counter_ns()
        self._translation_selections += 1
        self._chapter_follow.set_translation(str(translation or "kjv").lower())
        self._follow_scheduler.invalidate(self._chapter_follow.generation)
        after = self._chapter_follow.session
        after_reference = (
            f"{after.book} {after.chapter}:{after.actual_current}"
            if after is not None else str(self._presentation.reference or "")
        )
        after_current = int(after.actual_current) if after is not None else 0
        follow_preserved = bool(
            before_reference == after_reference
            and before_current == after_current
            and before_state == str(self._follow_state))
        follow_was_active = bool(
            session is not None and before_state in ("active", "paused"))
        if follow_was_active:
            self._translation_follow_checks += 1
            if follow_preserved:
                self._translation_follow_preserved += 1
            else:
                self._translation_follow_lost += 1
        self._diag(
            "translation_applied", at_ns=time.perf_counter_ns(),
            correlation_id=str(correlation_id or ""),
            translation=str(translation or "").upper(),
            durationMs=round((time.perf_counter_ns() - started_ns) / 1e6, 3),
            referenceBefore=before_reference, referenceAfter=after_reference,
            cursorBefore=before_current, cursorAfter=after_current,
            followStateBefore=before_state, followStateAfter=str(self._follow_state),
            generation=self._chapter_follow.generation,
            followPreserved=follow_preserved,
            followWasActive=follow_was_active,
            mode="translation_reference",
        )
        self.stateChanged.emit()

    def note_source_changed(self) -> None:
        """Reset transcript context when the ASR session changes."""

        self._chapter_follow.source_changed()
        self._follow_scheduler.invalidate(self._chapter_follow.generation)
        self._last_follow_key = ""
        self._last_follow_revision = -1
        self._last_follow_sequence = -1
        self.stateChanged.emit()

    @Slot(result=bool)
    def continueFollow(self) -> bool:
        if self._follow_state == "paused":
            return self.resumeFollow()
        if self._follow_state == "stopped":
            if not self._start_follow():
                return False
        return self._advance_follow(record_history=False)

    def _advance_follow(self, *, record_history: bool = False) -> bool:
        if self._follow_state != "active":
            return False
        if self._follow_end and self._canonical(self._current) == self._canonical(self._follow_end):
            self._set_follow("stopped")
            self._set_status(f"Reading follow finished at {self._follow_end}")
            self._follow_end = ""
            return False
        parts = _reference_parts(self._current)
        if not parts:
            self._set_status("Reading follow has no current verse.")
            return False
        store = self._store()
        record = store.record_for_id(f"{parts[0]}.{parts[1]}.{parts[2]}")
        if record is None:
            self._set_follow("stopped")
            self._set_status(f"{self._current} is not present in {self._workspace.bibleTranslation}.")
            return False
        if record.row + 1 >= len(store.records):
            self._set_follow("stopped")
            self._set_status(f"Reading follow finished at {record.reference} (end of Bible).")
            return False
        target = store.records[record.row + 1]
        if self._follow_end and target.reference == self._follow_end:
            self._present(target.reference, record_history=False)
            self._set_follow("stopped")
            self._set_status(f"Reading follow finished at {target.reference}")
            self._follow_end = ""
            return True
        if not self._present(target.reference, record_history=record_history):
            self._set_follow("stopped")
            return False
        self._set_status(f"Reading follow · {target.reference}")
        return True

    def _declaration_for(self, text: str):
        translation = str(getattr(self._workspace, "bibleTranslation", "kjv") or "kjv").lower()
        parts = _reference_parts(self._presentation.reference) or _reference_parts(self._current)
        if parts is None:
            return parse_declaration(text, translation)
        book, chapter, verse, end = parts
        session = self._chapter_follow.session
        start = verse
        if (session is not None
                and session.book.casefold() == str(book).casefold()
                and session.chapter == int(chapter)):
            # A range refinement belongs to the announced reading session, not
            # to whichever single verse is currently displayed.
            start = session.declared_start
            end = session.declared_end
        return parse_declaration(
            text,
            translation,
            current_book=book,
            current_chapter=chapter,
            current_verse=verse,
            current_start=start,
            current_end=end,
        )

    def followActivity(self, event: dict) -> bool:
        """Route final and stable-partial Follow evidence through one seam.

        Finals keep their established synchronous path.  A stable partial is
        snapshotted on the main thread and aligned by the one bounded worker;
        its result is applied only after the main thread revalidates the
        generation, model, utterance and cursor.
        """

        payload = dict(event or {})
        if payload.get("final") or str(payload.get("kind") or "") == "final":
            return self.followFinal(payload)
        return self.followPartial(payload)

    def followPartial(self, event: dict) -> bool:
        if self._follow_state != "active":
            return False
        request = self._chapter_follow.prepare_partial(event)
        if request is None:
            return False
        self._diag_correlation = request.correlation_id
        self._diag_mode = "stable_partial"
        self._diag(
            "follow_request_submitted", correlation_id=request.correlation_id,
            utterance_id=request.utterance_id, revision=request.revision,
            follow_generation=request.generation, mode="stable_partial",
            reference=f"{request.book} {request.chapter}:{request.current}",
        )
        submitted = self._follow_scheduler.submit(request)
        if not submitted:
            self._diag(
                "transition_cancelled", correlation_id=request.correlation_id,
                utterance_id=request.utterance_id, revision=request.revision,
                follow_generation=request.generation, mode="stable_partial",
                reason="scheduler rejected request",
            )
        return submitted

    def _record_follow_latency(self, sample: dict) -> None:
        self._follow_latency.append(dict(sample))
        del self._follow_latency[:-200]

    def _on_follow_alignment_result(self, result) -> None:
        request = getattr(result, "request", None)
        if request is None:
            return
        correlation = str(getattr(request, "correlation_id", "") or "")
        self._diag_correlation = correlation
        self._diag_mode = "stable_partial"
        if getattr(result, "error", ""):
            self._diag(
                "follow_result_rejected", correlation_id=correlation,
                utterance_id=getattr(request, "utterance_id", ""),
                revision=getattr(request, "revision", 0),
                follow_generation=getattr(request, "generation", 0),
                mode="stable_partial", reason=str(result.error),
            )
            self._set_status(f"Follow alignment unavailable: {result.error}")
            return
        accepted_at = time.monotonic()
        before = int(self._chapter_follow.session.actual_current) if self._chapter_follow.session else 0
        changed = self._chapter_follow.accept_partial(
            request, list(getattr(result, "candidates", ()) or ()))
        after = int(self._chapter_follow.session.actual_current) if self._chapter_follow.session else before
        self._diag(
            "follow_result_accepted" if changed else "follow_result_rejected",
            correlation_id=correlation,
            utterance_id=getattr(request, "utterance_id", ""),
            revision=getattr(request, "revision", 0),
            follow_generation=getattr(request, "generation", 0),
            translation=getattr(request, "translation", ""),
            mode="stable_partial",
            reference=f"{getattr(request, 'book', '')} {getattr(request, 'chapter', 0)}:{after}",
            reason="" if changed else str(self._chapter_follow.diagnostics().get("lastRejection") or "no change"),
        )
        if changed:
            self._diag(
                "follow_cursor_advanced", correlation_id=correlation,
                utterance_id=getattr(request, "utterance_id", ""),
                revision=getattr(request, "revision", 0),
                follow_generation=getattr(request, "generation", 0),
                translation=getattr(request, "translation", ""),
                mode="stable_partial",
                reference=f"{getattr(request, 'book', '')} {getattr(request, 'chapter', 0)}:{after}",
                previous=f"{getattr(request, 'book', '')} {getattr(request, 'chapter', 0)}:{before}",
            )
        received = float(getattr(request, "received_at", 0.0) or 0.0)
        submitted = float(getattr(request, "submitted_at", 0.0) or 0.0)
        asr_time = float(getattr(request, "asr_timestamp", 0.0) or 0.0)
        started = float(getattr(result, "started_at", 0.0) or 0.0)
        finished = float(getattr(result, "finished_at", 0.0) or 0.0)
        self._record_follow_latency({
            "kind": "partial",
            "utterance": getattr(request, "utterance_id", ""),
            "revision": getattr(request, "revision", 0),
            "accepted": bool(changed),
            "asrToStable": max(0.0, received - asr_time) if asr_time else 0.0,
            "queue": max(0.0, started - submitted) if started and submitted else 0.0,
            "matching": max(0.0, finished - started) if started and finished else 0.0,
            "delivery": max(0.0, accepted_at - finished) if finished else 0.0,
            "stableToVisible": (max(0.0, accepted_at - received)
                                if received else 0.0),
            "submittedToVisible": (max(0.0, accepted_at - submitted)
                                   if submitted else 0.0),
        })
        self._set_status(self._chapter_follow.status_text)
        if changed:
            self.stateChanged.emit()

    def shutdownFollow(self) -> None:
        self._follow_scheduler.shutdown()

    def followFinal(self, event: dict) -> bool:
        """Advance one verse for one final spoken segment while following.

        The utterance identity makes this idempotent: duplicate finals and
        revisions cannot advance twice. Only a final with at least three spoken
        words counts as reading; short noise segments do not.
        """

        if self._follow_state != "active":
            return False
        payload = dict(event or {})
        if not payload.get("final") and str(payload.get("kind") or "") != "final":
            return False
        # A final supersedes any queued partial for this utterance.  In-flight
        # work is still validated by accept_partial on the main thread.
        self._follow_scheduler.invalidate()
        text = " ".join(str(payload.get("text") or "").split())
        if len(text.split()) < 2:
            return False
        session = str(payload.get("sessionId") or payload.get("session_id") or "")
        utterance = str(payload.get("utteranceId") or payload.get("utterance_id") or "")
        revision = int(payload.get("revision") or 0)
        sequence = int(payload.get("sequence") or 0)
        key = f"{session}:{utterance}"
        if not utterance:
            return False
        # The adapter's sequence is monotonic per listening session. A late
        # segment that arrives after a newer one must not move the display
        # backwards; revisions only order events within one utterance.
        if (sequence > 0 and self._last_follow_sequence > 0
                and sequence <= self._last_follow_sequence):
            self._diag(
                "duplicate_transition_blocked", correlation_id=key,
                utterance_id=utterance, revision=revision, mode="final",
                reason="non-monotonic segment sequence",
            )
            return False
        if key == self._last_follow_key and revision <= self._last_follow_revision:
            self._diag(
                "duplicate_transition_blocked", correlation_id=key,
                utterance_id=utterance, revision=revision, mode="final",
                reason="duplicate utterance revision",
            )
            return False
        self._last_follow_key = key
        self._last_follow_revision = revision
        self._diag_correlation = key
        self._diag_mode = "final"
        if sequence > 0:
            self._last_follow_sequence = sequence

        # The ASR service may have joined a split chapter/verse or chapter/range
        # across two finals.  Use that validated join only for declaration
        # parsing; alignment still sees the original final text.
        declaration_text = str(payload.get("referenceText") or text)
        declaration = self._declaration_for(declaration_text)
        if declaration is not None:
            if self._chapter_follow.start(declaration):
                self._follow_end = ""
                self._set_follow("active")
                self._set_status(self._chapter_follow.status_text)
                return True
            self._set_status(self._chapter_follow.status_text)
            return False

        # Once a chapter reading has been declared the constrained chapter
        # engine owns all subsequent alignment, including backward movement and
        # out-of-range recovery.  The legacy one-verse path stays untouched for
        # callers that started Follow on an already-presented verse without a
        # chapter declaration.
        if self._chapter_follow.session is not None:
            started = time.monotonic()
            before = int(self._chapter_follow.session.actual_current)
            self._diag_correlation = key
            self._diag_mode = "final"
            changed = self._chapter_follow.observe(payload)
            after = int(self._chapter_follow.session.actual_current) if self._chapter_follow.session else before
            self._diag(
                "follow_result_accepted" if changed else "follow_result_rejected",
                correlation_id=key, utterance_id=utterance, revision=revision,
                follow_generation=self._chapter_follow.generation, mode="final",
                reference=f"{self._chapter_follow.session.book} "
                          f"{self._chapter_follow.session.chapter}:{after}" if self._chapter_follow.session else "",
                reason="" if changed else str(self._chapter_follow.diagnostics().get("lastRejection") or "no change"),
            )
            if changed:
                self._diag(
                    "follow_cursor_advanced", correlation_id=key,
                    utterance_id=utterance, revision=revision,
                    follow_generation=self._chapter_follow.generation, mode="final",
                    reference=f"{self._chapter_follow.session.book} "
                              f"{self._chapter_follow.session.chapter}:{after}" if self._chapter_follow.session else "",
                    previous=f"{self._chapter_follow.session.book} "
                             f"{self._chapter_follow.session.chapter}:{before}" if self._chapter_follow.session else "",
                )
            elapsed = time.monotonic() - started
            self._record_follow_latency({
                "kind": "final",
                "utterance": utterance,
                "revision": revision,
                "accepted": bool(changed),
                "matching": elapsed,
                "submittedToVisible": elapsed,
            })
            self._set_status(self._chapter_follow.status_text)
            return changed

        # Reading-follow consumes evidence, not microphone activity. Compare
        # the final words with the current verse (or the next verse when the
        # reader has moved ahead) before changing the display.
        parts = _reference_parts(self._current)
        if not parts:
            return False
        store = self._store()
        current = store.record_for_id(f"{parts[0]}.{parts[1]}.{parts[2]}")
        if current is None:
            return False
        next_record = (store.records[current.row + 1]
                       if current.row + 1 < len(store.records) else None)
        matches_current = _reading_evidence(text, current.text)
        matches_next = (next_record is not None
                        and _reading_evidence(text, next_record.text))
        if not (matches_current or matches_next):
            self._set_status(
                f"Reading follow waiting · no sufficient alignment with {current.reference}"
            )
            return False
        return self._advance_follow(record_history=False)
