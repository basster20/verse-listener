"""Operator workspace state for the Scriptures screen.

Only *interface* state lives here: the list of verses the reference browser and
the retrieval engine show, the detections an operator may queue, and the
reference filter. The presented verse itself stays in the shared
:class:`PresentationService`; this object never keeps a second copy of what is
on air, it only keeps history and queue rows that point back to a passage.

Two lists feed the browser:

* the six demonstration passages, filtered by substring while the search
  field holds no submitted query;
* the retrieval engine's ranked results once a query is submitted (Enter in the
  search field). Those rows carry their canonical id, measured confidence and
  the retrieval path that produced them.

A row is either ``kind == "sample"`` (``index`` is a sample index) or
``kind == "retrieval"`` (``index`` is ``-1`` and ``id`` is
``Book.Chapter.Verse``). Everything downstream reads the row, not the list.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from PySide6.QtCore import Property, QObject, Signal, Slot

from ..retrieval import translations
from ..retrieval.corpus import add_search_dir, available_translations, corpus
from ..retrieval.engine import (
    MATCH_THRESHOLD_DEFAULT,
    PATH_SPOKEN,
    RetrievalEngine,
    prewarm,
)
from ..retrieval.reference import REFERENCE_VALID, classify_reference
from .detection import DETECTED, SIMULATED, Detection


def _preview(text: str, limit: int = 96) -> str:
    return text if len(text) <= limit else text[: limit - 3].rstrip() + "…"


def _identity(row: dict) -> str:
    return str(row.get("id") or row.get("index"))


class WorkspaceState(QObject):
    """Reference browser, retrieval results, detections and queue."""

    changed = Signal()
    queryChanged = Signal()
    selectionChanged = Signal()
    rowsChanged = Signal()
    retrievalChanged = Signal()
    browserChanged = Signal()
    #: References from a spoken list that were just added to the queue.
    listQueued = Signal(list)
    #: Emitted only when the operator changes the browser's book, chapter or
    #: verse selection.  Translation refresh and mere opening/closing do not
    #: retire a spoken reference anchor.
    bibleSelectionChanged = Signal()
    # The browser's three list models notify only when their contents change.
    # Selection and status live on browserChanged, so picking a book cannot
    # replace the list model and reset the operator's scroll position.
    bibleBooksChanged = Signal()
    bibleChaptersChanged = Signal()
    bibleVersesChanged = Signal()

    def __init__(self, parent: QObject | None = None,
                 engine: RetrievalEngine | None = None,
                 translation_dir: Path | None = None,
                 preference_path: Path | None = None) -> None:
        super().__init__(parent)
        self._translation_dir = Path(translation_dir) if translation_dir else None
        if self._translation_dir is not None:
            add_search_dir(self._translation_dir)
        self._preference_path = Path(preference_path) if preference_path else None
        self._translation = str(getattr(engine, "translation", "kjv") or "kjv").lower()
        stored = self._read_preference()
        if engine is None and stored in available_translations():
            self._translation = stored
        self._translation_notice = ""
        self._detections: list[dict] = []
        self._live: list[dict] = []
        self._queue: list[dict] = []
        self._query = ""
        self._selected = -1
        self._engine = engine or RetrievalEngine()
        # Operator setting for automatic semantic/quotation sends. It lives
        # here, not on the engine, because a translation switch replaces the
        # engine; it is applied to whichever engine runs the next search.
        self._match_threshold = float(getattr(self._engine, "match_threshold",
                                              MATCH_THRESHOLD_DEFAULT))
        self._retrieval_rows: list[dict] = []
        self._retrieval_active = False
        self._retrieval_path = ""
        self._retrieval_source = ""
        self._retrieval_reason = ""
        self._selected_retrieval = ""
        self._request_counter = 0
        self._active_request = 0
        self._accepted_request = 0
        self._request_open = False
        self._last_request = 0
        self._last_gate_state: dict = {}
        # Provenance of the candidate-producing session. Operator searches are
        # "operator"; live ASR is "live"; explicit replay/benchmark callers may
        # use their own value. Demo rows are always "simulated".
        self._source_origin = "operator"
        self._live_session = ""
        # Manual Bible browser state. The corpus is loaded lazily on first open;
        # it is the same authoritative store retrieval uses, never a copy.
        self._bible_books: list[dict] | None = None
        self._bible_open = False
        self._bible_book_filter = ""
        self._bible_book = ""
        self._bible_chapter = 0
        self._bible_selected = ""
        self._bible_preview: dict = {}
        self._bible_verses: list[dict] = []
        self._bible_stage = "books"

    # ------------------------------------------------------- translation memory

    def _read_preference(self) -> str:
        if self._preference_path is None:
            return ""
        try:
            payload = json.loads(self._preference_path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            return ""
        return str((payload or {}).get("translation") or "").lower() if isinstance(payload, dict) else ""

    def _save_preference(self) -> bool:
        if self._preference_path is None:
            return True
        self._preference_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self._preference_path.with_suffix(".json.part")
        try:
            temporary.write_text(json.dumps({"translation": self._translation},
                                            separators=(",", ":")), encoding="utf-8")
            os.replace(temporary, self._preference_path)
            return True
        except OSError:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass
            return False

    # ------------------------------------------------------------- properties

    @Property(list, notify=changed)
    def detections(self) -> list[dict]:
        return self._detections

    @Property(list, notify=changed)
    def liveVerses(self) -> list[dict]:
        return self._live

    @Property(list, notify=changed)
    def queue(self) -> list[dict]:
        return self._queue

    @Property(bool, constant=True)
    def transcriptionAvailable(self) -> bool:
        """The streaming ASR integration exists; runtime readiness is `App.asr`."""

        return True

    @Property(str, notify=queryChanged)
    def referenceQuery(self) -> str:
        return self._query

    @Property(list, notify=rowsChanged)
    def verseRows(self) -> list[dict]:
        if self._retrieval_active:
            return self._retrieval_rows
        return self._rows()

    def _rows(self) -> list[dict]:
        """Corpus rows for the manual reference query.

        The list is empty until the query resolves to a real reference in the
        authoritative corpus. There is no demonstration list, no default
        passage and no sample content in a shipped surface.
        """

        needle = self._query.strip()
        if not needle:
            return []
        attempt = classify_reference(needle, self._translation, "en")
        if attempt.status != REFERENCE_VALID or attempt.reference is None:
            return []
        reference = attempt.reference
        store = corpus(self._translation)
        if reference.verse is None:
            records = store.verses_in(reference.book, reference.chapter)
        elif reference.end_verse and reference.end_verse != reference.verse:
            # A spoken range is one result row covering the passage, not a
            # chapter list truncated to its first verse.
            span = [store.verse(reference.book, reference.chapter, number)
                    for number in range(reference.verse, reference.end_verse + 1)]
            span = [record for record in span if record is not None]
            if not span:
                return []
            row = self._bible_row(span[0])
            row.update({
                "id": f"{reference.book}.{reference.chapter}."
                        f"{reference.verse}-{reference.end_verse}",
                "reference": reference.label,
                "text": " ".join(record.text for record in span),
                "preview": _preview(" ".join(record.text for record in span)),
                "endVerse": reference.end_verse,
            })
            row["selected"] = (str(row["id"]) == self._selected_retrieval)
            return [row]
        else:
            record = store.verse(reference.book, reference.chapter, reference.verse)
            records = [record] if record is not None else []
        rows = [self._bible_row(record) for record in records]
        for position, row in enumerate(rows):
            row["selected"] = (
                str(row.get("id")) == self._selected_retrieval
                or (not self._selected_retrieval and position == self._selected))
        return rows

    # --------------------------------------------------------- retrieval view

    @Property(list, notify=retrievalChanged)
    def retrievalRows(self) -> list[dict]:
        return self._retrieval_rows

    @Property(bool, notify=retrievalChanged)
    def hasRetrieval(self) -> bool:
        return bool(self._retrieval_rows)

    @Property(str, notify=retrievalChanged)
    def retrievalPath(self) -> str:
        return self._retrieval_path

    @Property(str, notify=retrievalChanged)
    def retrievalSource(self) -> str:
        return self._retrieval_source

    @Property(str, notify=retrievalChanged)
    def retrievalReason(self) -> str:
        return self._retrieval_reason

    @Property(str, notify=retrievalChanged)
    def retrievalSummary(self) -> str:
        if not self._retrieval_rows:
            return self._retrieval_reason or "No results"
        return f"{len(self._retrieval_rows)} result(s) · {self._retrieval_path}"

    @Slot(result="QVariantMap")
    def retrievalStatus(self) -> dict:
        return self._engine.status()

    @Property(int, notify=retrievalChanged)
    def lastRequestId(self) -> int:
        """The most recently completed production retrieval request."""

        return self._last_request

    @Property(int, notify=retrievalChanged)
    def currentRequestId(self) -> int:
        """The request whose result the workspace currently accepts.

        Zero while a new request is in flight and after the list is cleared. The
        automatic presentation boundary compares a candidate against this, not
        against a caller-supplied value.
        """

        return self._accepted_request

    @Slot(int, result=bool)
    def isCurrentRequest(self, request_id: int) -> bool:
        value = int(request_id or 0)
        return (value > 0 and value == self._accepted_request
                and value == self._active_request)

    @Slot(str, result="QVariantMap")
    def rowById(self, row_id: str) -> dict:
        """Fetch the current row by stable id, never by a stale delegate value."""

        wanted = str(row_id or "")
        if not wanted:
            return {}
        for row in self._retrieval_rows:
            if str(row.get("id")) == wanted:
                return dict(row)
        for row in self._rows():
            if str(row.get("id")) == wanted:
                return dict(row)
        return {}

    @Slot("QVariantMap", result=bool)
    def canPresentAutomatically(self, row: dict) -> bool:
        """The final stale/forged-candidate check for automatic presentation.

        A candidate must carry the accepted request id, that request must still
        be current, and the candidate must be one of the rows that request
        produced. Eligibility is checked by the controller after this.
        """

        if not row:
            return False
        identity = str(row.get("id") or "")
        request_id = row.get("requestId")
        if not identity or not isinstance(request_id, int) or request_id <= 0:
            return False
        if not self.isCurrentRequest(request_id):
            return False
        origin = str(row.get("sourceOrigin") or "")
        if origin == "simulated":
            return False
        # While a live microphone session owns the workspace, only a row that
        # the live ASR path produced may be presented automatically. An
        # operator search or an old session's row remains manually available.
        if self._source_origin == "live":
            if origin != "live":
                return False
            session = str(row.get("sourceSession") or "")
            if self._live_session and session != self._live_session:
                return False
        return any(str(candidate.get("id")) == identity
                   and candidate.get("requestId") == request_id
                   for candidate in self._retrieval_rows)

    @Property(dict, notify=retrievalChanged)
    def lastGateState(self) -> dict:
        """Snapshot of the gate after the most recent request, for diagnostics."""

        return dict(self._last_gate_state)

    def beginRequest(self, request_id: int | None = None) -> int:
        """Open one logical retrieval request and initialize its gate scope.

        A caller may supply a stable identity for future ASR transcript
        revisions. Reusing it keeps one utterance context; omitting it creates
        a new independent operator search.
        """

        if request_id is None:
            self._request_counter += 1
            request_id = self._request_counter
        else:
            request_id = int(request_id)
            self._request_counter = max(self._request_counter, request_id)
        if self._request_open and self._active_request == request_id:
            return request_id
        if self._request_open and self._active_request != request_id:
            self._engine.gate.end(self._active_request)
        # A new request immediately supersedes the previously accepted result;
        # nothing from it may be presented while this request is in flight.
        if request_id != self._active_request:
            self._accepted_request = 0
        self._active_request = request_id
        self._request_open = True
        self._engine.gate.begin(request_id)
        return request_id

    def prewarmSearch(self) -> bool:
        """Start building the active edition's search indexes off the GUI thread.

        Only the production engine is warmed; injected test/fake engines are
        left untouched.
        """

        if type(self._engine) is not RetrievalEngine:
            return False
        return prewarm(self._engine.translation)

    def endRequest(self, request_id: int | None = None) -> None:
        """Close a request scope and release its gate state."""

        wanted = self._active_request if request_id is None else int(request_id)
        self._engine.gate.end(wanted)
        if wanted == self._active_request:
            self._request_open = False

    def _eligibility(self, row: dict) -> bool:
        """Only an explicit engine yes is eligible for automatic selection."""

        return row.get("autoEligible") is True

    @property
    def matchThreshold(self) -> float:
        return self._match_threshold

    def setMatchThreshold(self, value: float) -> None:
        """Set the 0..1 value a semantic/quotation match needs to go live."""

        self._match_threshold = max(0.0, min(1.0, float(value)))

    @Slot(str, result=bool)
    def runRetrieval(self, text: str = "", request_id: int | None = None) -> bool:
        """Submit one operator query through the request and dispatch lifecycle."""

        return self.runRetrievalPath(text, "auto", request_id)

    def runRetrievalPath(self, text: str = "", path: str = "auto",
                         request_id: int | None = None) -> bool:
        """Submit one query through an explicit path and the shared lifecycle.

        The streaming coordinator uses this to run the fast path (a complete
        reference in a partial transcript) without creating a second
        request/dispatch framework. Ineligible rows remain visible as diagnostic
        candidates; only an explicitly eligible row is selected.
        """

        query = str(text or "").strip() or self._query.strip()
        if not query:
            return False
        path = str(path or "auto")
        spoken = path == PATH_SPOKEN
        if spoken and not isinstance(self._engine, RetrievalEngine):
            # Injected test/benchmark engines implement only the original
            # search contract; for them a spoken search is the automatic one.
            path = "auto"
        if hasattr(self._engine, "match_threshold"):
            self._engine.match_threshold = self._match_threshold
        owns_request = request_id is None
        rid = self.beginRequest(request_id)
        try:
            if path == "auto":
                # Keep compatibility with engines/tests that implement the
                # original search(query, utterance=...) contract.
                result = self._engine.search(query, utterance=rid)
            else:
                result = self._engine.search(query, path=str(path), utterance=rid)
        finally:
            self._last_request = rid
            self._last_gate_state = self._engine.gate.state(rid)
            if owns_request:
                self.endRequest(rid)

        # A re-entrant/newer request owns the workspace now; discard this stale
        # response rather than letting it overwrite newer state.
        if rid != self._active_request or (
                owns_request and self._request_open):
            return False

        # A typed list ("Romans 8:28, Romans 12:1-2"): the first is the result
        # and the rest wait in the queue. A spoken list is queued by the ASR
        # service when the sentence ends, not on every partial, so a revision
        # in mid-sentence cannot leave half-heard entries behind.
        if owns_request and result.get("referenceList"):
            self._queue_rows([dict(row) for row in result["referenceList"]])

        rows = [dict(row) for row in result.get("candidates", [])]
        if spoken and not rows and self._retrieval_rows:
            # Ordinary talk between Scripture found nothing. Keep the last real
            # candidates on screen instead of blanking the list on every pause;
            # they still belong to their own, older request, so none of them
            # can go live automatically. Present still sends any of them.
            self._accepted_request = rid
            self._retrieval_reason = str(result.get("reason") or "no-match")
            self.retrievalChanged.emit()
            return False
        eligibility = result.get("autoEligible")
        for row in rows:
            # Preserve a candidate's value if a future path supplies one.
            row.setdefault("autoEligible", eligibility)
            # Stable provenance for the automatic boundary. This is stamped by
            # the workspace that accepted the request, not by the caller.
            row["requestId"] = rid
            row.setdefault("sourceOrigin", self._source_origin)
            row.setdefault("sourceSession", self._live_session
                           if self._source_origin == "live" else "")
            row.setdefault("sourceUtterance", "")
        self._accepted_request = rid
        self._retrieval_rows = rows
        self._retrieval_active = bool(rows)
        self._retrieval_path = str(result.get("path") or "none")
        self._retrieval_source = str(result.get("source") or "")
        self._retrieval_reason = str(result.get("reason") or "")
        self._selected_retrieval = ""
        self._selected = -1
        eligible = next((row for row in rows if self._eligibility(row)), None)
        if eligible is None and rows and rows[0].get("chapterOnly"):
            # A chapter-only result is selectable for an explicit manual send,
            # but it remains auto-ineligible: the first verse is never a
            # fabricated automatic choice.
            eligible = rows[0]
        if eligible is not None:
            self._selected_retrieval = str(eligible["id"])
            self._mark_selection()
            self._remember(eligible)
        self.retrievalChanged.emit()
        self.selectionChanged.emit()
        self.rowsChanged.emit()
        return bool(rows)

    def beginLiveSession(self, session_id: str = "") -> None:
        """Start one live ASR session and remove every inherited candidate.

        Demo detections, queued rows and retrieval results from an earlier
        session are not live evidence. They remain available through explicit
        operator search, but a new listening session starts empty.
        """

        session = str(session_id or "")
        if session == self._live_session and self._source_origin == "live":
            return
        self._live_session = session
        self._source_origin = "live"
        self._retrieval_rows = []
        self._retrieval_active = False
        self._retrieval_path = ""
        self._retrieval_source = ""
        self._retrieval_reason = ""
        self._selected_retrieval = ""
        self._accepted_request = 0
        self._detections = []
        self._queue = []
        self.retrievalChanged.emit()
        self.selectionChanged.emit()
        self.rowsChanged.emit()
        self.changed.emit()

    def invalidateAutomatic(self, reason: str = "") -> None:
        """Revoke automatic permission for every existing candidate."""

        if self._accepted_request or self._selected_retrieval:
            self._accepted_request = 0
            self._selected_retrieval = ""
            self._mark_selection()
            self.retrievalChanged.emit()
            self.selectionChanged.emit()

    def noteSource(self, origin: str, session_id: str = "",
                   utterance_id: str = "") -> None:
        """Stamp the accepted rows with the session that produced them."""

        value = str(origin or "unknown")
        self._source_origin = value
        if value == "live":
            self._live_session = str(session_id or self._live_session)
        for row in self._retrieval_rows:
            row["sourceOrigin"] = value
            row["sourceSession"] = str(session_id or "")
            row["sourceUtterance"] = str(utterance_id or "")

    def noteReferenceContext(self, context: dict | None) -> None:
        """Attach a cross-segment reference join to the accepted rows."""

        payload = dict(context or {})
        if not payload:
            return
        for row in self._retrieval_rows:
            row["referenceContext"] = payload

    def noteCorrection(self, correction: dict | None) -> None:
        """Attach the original and repaired ASR forms to the accepted rows."""

        payload = dict(correction or {})
        if not payload or not payload.get("changed"):
            return
        for row in self._retrieval_rows:
            row["asrOriginal"] = str(payload.get("original") or "")
            row["asrCorrected"] = str(payload.get("corrected") or "")
            row["correctionReason"] = str(payload.get("reason") or "")

    @Slot()
    def clearRetrieval(self) -> None:
        if self._retrieval_rows or self._retrieval_active:
            self._retrieval_rows = []
            self._retrieval_active = False
            self._retrieval_path = ""
            self._retrieval_source = ""
            self._retrieval_reason = ""
            self._selected_retrieval = ""
            self._accepted_request = 0
            self.retrievalChanged.emit()
            self.rowsChanged.emit()

    # ------------------------------------------------------------- selection

    @Property(int, notify=selectionChanged)
    def selectedIndex(self) -> int:
        return self._selected

    @Property(bool, notify=selectionChanged)
    def hasSelection(self) -> bool:
        return self._selected >= 0 or bool(self._selected_retrieval)

    @Property(str, notify=selectionChanged)
    def selectedReference(self) -> str:
        row = self.selectedRow()
        return str(row.get("reference") or "") if row else ""

    @Property(str, notify=selectionChanged)
    def selectedId(self) -> str:
        """The selected row's id, whichever list it came from."""

        if self._selected_retrieval:
            return self._selected_retrieval
        rows = self._rows()
        if 0 <= self._selected < len(rows):
            return str(rows[self._selected].get("id") or "")
        return ""

    @Slot(result="QVariantMap")
    def selectedRow(self) -> dict:
        if self._selected_retrieval:
            for row in self._retrieval_rows:
                if str(row.get("id")) == self._selected_retrieval:
                    return row
            for row in self._rows():
                if str(row.get("id")) == self._selected_retrieval:
                    return row
        rows = self._rows()
        if 0 <= self._selected < len(rows):
            return rows[self._selected]
        return {}

    @Slot(int, result=bool)
    def select(self, index: int) -> bool:
        """Highlight one row of the current result list. Selecting never presents."""

        value = int(index)
        if not 0 <= value < len(self._rows()):
            return False
        changed = value != self._selected or bool(self._selected_retrieval)
        self._selected = value
        self._selected_retrieval = ""
        self._mark_selection()
        if changed:
            self.selectionChanged.emit()
            self.rowsChanged.emit()
        return True

    @Slot(str, result=bool)
    def selectRetrieval(self, row_id: str) -> bool:
        wanted = str(row_id or "")
        if not any(str(row.get("id")) == wanted for row in self._retrieval_rows):
            return False
        changed = wanted != self._selected_retrieval or self._selected >= 0
        self._selected_retrieval = wanted
        self._selected = -1
        self._mark_selection()
        if changed:
            self.selectionChanged.emit()
            self.rowsChanged.emit()
        return True

    @Slot("QVariantMap", result=bool)
    def selectRow(self, row: dict) -> bool:
        """Select whichever row the interface clicked, corpus or retrieval."""

        if not row:
            return False
        row_id = str(row.get("id") or "")
        if row_id and any(str(item.get("id")) == row_id
                          for item in self._retrieval_rows):
            return self.selectRetrieval(row_id)
        for position, item in enumerate(self._rows()):
            if row_id and str(item.get("id")) == row_id:
                return self.select(position)
        try:
            return self.select(int(row.get("index", -1)))
        except (TypeError, ValueError):
            return False

    def _mark_selection(self) -> None:
        for row in self._retrieval_rows:
            row["selected"] = str(row.get("id")) == self._selected_retrieval

    @Slot()
    def clearSelection(self) -> None:
        if self._selected != -1 or self._selected_retrieval:
            self._selected = -1
            self._selected_retrieval = ""
            self._mark_selection()
            self.selectionChanged.emit()
            self.rowsChanged.emit()

    # --------------------------------------------------------- Bible browser

    @Property(list, notify=bibleBooksChanged)
    def bibleBooks(self) -> list[dict]:
        self._ensure_bible()
        needle = self._bible_book_filter.strip().casefold()
        books = self._bible_books or []
        if needle:
            books = [book for book in books if needle in book["name"].casefold()]
        # The highlight is the live bibleBook binding in QML; the model carries
        # book metadata only, so a selection never has to rebuild it.
        return list(books)

    @Property(list, notify=bibleChaptersChanged)
    def bibleChapters(self) -> list[int]:
        entry = self._bible_entry()
        return list(entry.get("chapterList") or []) if entry else []

    @Property(list, notify=bibleVersesChanged)
    def bibleVerses(self) -> list[dict]:
        return self._bible_verses

    @Property(str, notify=browserChanged)
    def bibleStage(self) -> str:
        """The current manual-navigation stage: books, chapters or verses."""

        return self._bible_stage

    @Property(bool, notify=browserChanged)
    def bibleOpen(self) -> bool:
        return self._bible_open

    @Property(str, notify=browserChanged)
    def bibleBook(self) -> str:
        return self._bible_book

    @Property(int, notify=browserChanged)
    def bibleChapter(self) -> int:
        return self._bible_chapter

    @Property(str, notify=browserChanged)
    def bibleSelectedId(self) -> str:
        return self._bible_selected

    @Property(dict, notify=browserChanged)
    def biblePreview(self) -> dict:
        return dict(self._bible_preview)

    @Property(str, notify=browserChanged)
    def bibleStatus(self) -> str:
        if not self._bible_book:
            return "Choose a book"
        count = len(self._bible_verses)
        return (f"{self._bible_book} {self._bible_chapter} · {count} verses · "
                f"{self._translation.upper()}")

    @Property(str, notify=browserChanged)
    def bibleTranslation(self) -> str:
        return self._translation.upper()

    @Property(list, notify=browserChanged)
    def bibleTranslationOptions(self) -> list[dict]:
        installed = set(available_translations())
        return [{"value": row["id"], "language": row["language"],
                 "label": f"{row['abbreviation']} · {row['name']} · {row['language']}"}
                for row in translations.catalog(sorted(installed))
                if row["id"] in installed]

    @Property(list, notify=browserChanged)
    def bibleTranslationCatalog(self) -> list[dict]:
        return translations.catalog(available_translations())

    @Property(dict, notify=browserChanged)
    def bibleTranslationMeta(self) -> dict:
        rows = translations.catalog(available_translations())
        return next((dict(row) for row in rows if row["id"] == self._translation), {})

    @Property(str, notify=browserChanged)
    def bibleLanguage(self) -> str:
        return str(self.bibleTranslationMeta.get("language") or "Unknown")

    @Property(str, notify=browserChanged)
    def bibleTranslationNotice(self) -> str:
        return self._translation_notice

    @Slot()
    def refreshTranslations(self) -> None:
        installed = set(available_translations())
        if self._translation not in installed:
            self._translation = "kjv"
            self._engine = RetrievalEngine(self._translation)
            self._bible_books = None
            self._bible_book = ""
            self._bible_chapter = 0
            self._bible_selected = ""
            self._bible_preview = {}
            self._bible_verses = []
            self._translation_notice = "The selected translation was removed; KJV is active."
            self._save_preference()
            self.bibleBooksChanged.emit()
            self.bibleChaptersChanged.emit()
            self.bibleVersesChanged.emit()
        self.browserChanged.emit()

    @Slot(str, result=bool)
    def setBibleTranslation(self, translation: str) -> bool:
        """Switch the one authoritative corpus while preserving the reference."""

        key = str(translation or "").lower()
        if key == self._translation:
            return True
        if key not in available_translations():
            self._translation_notice = (
                f"{key.upper()} is not installed. Import an authorised translation "
                "from Settings → Language; the current translation did not change.")
            self.browserChanged.emit()
            return False
        try:
            store = corpus(key)
        except (LookupError, ValueError):
            return False
        old_book = self._bible_book
        old_chapter = self._bible_chapter
        old_selected = self._bible_selected
        self._translation = key
        self._translation_notice = ""
        self._save_preference()
        # Retrieval reads its corpus through the engine's translation identity;
        # replacing the engine is the existing seam, not a second retrieval path.
        self._engine = RetrievalEngine(key)
        self.clearRetrieval()
        self._bible_books = None
        self._bible_book = ""
        self._bible_chapter = 0
        self._bible_selected = ""
        self._bible_preview = {}
        self._bible_verses = []
        self._ensure_bible()
        entry = self._bible_entry(old_book) if old_book else None
        if entry is not None:
            self._bible_book = entry["name"]
            chapters = list(entry.get("chapterList") or [])
            self._bible_chapter = old_chapter if old_chapter in chapters else (chapters[0] if chapters else 0)
            self._load_bible_chapter()
            if old_selected in {str(row.get("id")) for row in self._bible_verses}:
                self._preview_bible_verse(old_selected)
            else:
                self._bible_stage = "verses" if chapters else "chapters"
                self._translation_notice = (
                    f"{old_selected.replace('.', ' ')} is not present in {key.upper()}."
                    if old_selected else "")
        self.bibleBooksChanged.emit()
        self.bibleChaptersChanged.emit()
        # The verse model was rebuilt (and notified) by _load_bible_chapter when
        # the reference was restored; with no book to restore it is still empty.
        self.browserChanged.emit()
        return True

    def _ensure_bible(self) -> bool:
        """Load the canonical book list once; return True when it was built."""

        if self._bible_books is not None:
            return False
        store = corpus(self._translation)
        books: list[dict] = []
        for index, name in enumerate(store.books):
            chapters = store.chapters(name)
            books.append({
                "index": index,
                "name": name,
                "testament": "Old Testament" if index < 39 else "New Testament",
                "chapterCount": len(chapters),
                "chapterList": chapters,
            })
        self._bible_books = books
        return True

    def _bible_entry(self, name: str | None = None) -> dict | None:
        wanted = self._bible_book if name is None else str(name)
        for book in self._bible_books or []:
            if book["name"] == wanted:
                return book
        return None

    def _load_bible_chapter(self) -> None:
        self._bible_selected = ""
        self._bible_preview = {}
        entry = self._bible_entry()
        chapters = list(entry.get("chapterList") or []) if entry else []
        if not chapters:
            self._bible_chapter = 0
            self._bible_verses = []
            self.bibleVersesChanged.emit()
            return
        if self._bible_chapter not in chapters:
            self._bible_chapter = chapters[0]
        store = corpus(self._translation)
        self._bible_verses = [self._bible_row(record)
                              for record in store.verses_in(self._bible_book,
                                                            self._bible_chapter)]
        self.bibleVersesChanged.emit()

    def _bible_row(self, record) -> dict:
        return {
            "index": -1,
            "row": record.row,
            "id": record.id,
            "kind": "retrieval",
            "book": record.book,
            "chapter": record.chapter,
            "verse": record.verse,
            "endVerse": None,
            "reference": record.reference,
            "text": record.text,
            "preview": _preview(record.text),
            "translation": self._translation.upper(),
            "source": "corpus",
            "sourceOrigin": "operator",
            "sourceSession": "",
            "sourceUtterance": "",
            "path": "bible",
            "score": None,
            "confidence": None,
            "hasConfidence": False,
            "current": False,
            "autoEligible": False,
            "requestId": 0,
        }

    def _emit_browser(self) -> None:
        self.browserChanged.emit()

    @Slot()
    def openBibleBrowser(self) -> None:
        """Open at the book list with no book chosen on the operator's behalf.

        The browser is a manual picker: it never silently selects Genesis (or
        any other book) as a fallback. Genesis becomes the selection only when
        the operator chooses it, and a valid earlier pick is kept on reopen.
        """

        # Only a first build changes the model; reopening must not reset the
        # list (and the operator's scroll position) to the top.
        if self._ensure_bible():
            self.bibleBooksChanged.emit()
        if not self._bible_stage:
            self._bible_stage = "books"
        if not self._bible_open:
            self._bible_open = True
            self._emit_browser()

    @Slot()
    def closeBibleBrowser(self) -> None:
        if self._bible_open:
            self._bible_open = False
            self._emit_browser()

    @Slot(str)
    def setBibleBookFilter(self, text: str) -> None:
        value = str(text or "")
        if value != self._bible_book_filter:
            self._bible_book_filter = value
            self.bibleBooksChanged.emit()
            self._emit_browser()

    @Slot(str, result=bool)
    def selectBibleBook(self, book: str) -> bool:
        if self._ensure_bible():
            self.bibleBooksChanged.emit()
        entry = self._bible_entry(book)
        if entry is None:
            return False
        if entry["name"] != self._bible_book:
            self._bible_book = entry["name"]
            self._bible_chapter = 1
            self._load_bible_chapter()
            self.bibleChaptersChanged.emit()
            self._emit_browser()
        self._bible_stage = "chapters"
        self._emit_browser()
        self.bibleSelectionChanged.emit()
        return True

    @Slot(int, result=bool)
    def selectBibleChapter(self, chapter: int) -> bool:
        self._ensure_bible()
        entry = self._bible_entry()
        chapters = list(entry.get("chapterList") or []) if entry else []
        value = int(chapter)
        if value not in chapters:
            return False
        self._bible_chapter = value
        self._load_bible_chapter()
        self._bible_stage = "verses"
        self._emit_browser()
        self.bibleSelectionChanged.emit()
        return True

    @Slot(result=bool)
    def bibleBack(self) -> bool:
        """Step back one stage without losing the parent selection."""

        if self._bible_stage == "verses":
            self._bible_stage = "chapters"
            self._bible_selected = ""
            self._bible_preview = {}
            self._emit_browser()
            return True
        if self._bible_stage == "chapters":
            self._bible_stage = "books"
            self._emit_browser()
            return True
        return False

    @Slot(str, result=bool)
    def previewBibleVerse(self, verse_id: str) -> bool:
        if not self._preview_bible_verse(verse_id):
            return False
        self.bibleSelectionChanged.emit()
        return True

    def _preview_bible_verse(self, verse_id: str) -> bool:
        """Select a preview without signalling operator intent."""

        wanted = str(verse_id or "")
        row = next((item for item in self._bible_verses
                    if str(item.get("id")) == wanted), None)
        if row is None:
            return False
        self._bible_selected = wanted
        self._bible_preview = dict(row)
        self._emit_browser()
        return True

    @Slot(result="QVariantMap")
    def selectedBibleRow(self) -> dict:
        return dict(self._bible_preview) if self._bible_preview else {}

    @Slot(str, result="QVariantMap")
    def bibleRowForReference(self, reference: str) -> dict:
        """Return the exact verse a display reference names, if it exists."""

        import re

        match = re.match(r"^(.*)\s+(\d+):(\d+)(?:-\d+)?$", str(reference or "").strip())
        if not match:
            return {}
        try:
            store = corpus(self._translation)
            record = store.verse(match.group(1), int(match.group(2)), int(match.group(3)))
        except (LookupError, ValueError):
            return {}
        return self._bible_row(record) if record is not None else {}

    # ---------------------------------------------------------------- actions

    @Slot(str)
    def setReferenceQuery(self, text: str) -> None:
        value = str(text or "")
        if value == self._query:
            return
        self._query = value
        # A new browse query leaves the previous retrieval list behind; an
        # emptied field returns to the demonstration passages.
        if self._retrieval_active and not value.strip():
            self.clearRetrieval()
        self.queryChanged.emit()
        self.rowsChanged.emit()
        # A selection that no longer appears in the results is not a selection
        # any more: Enter must not send a hidden passage.
        rows = self._rows()
        if self._selected >= 0 and self._selected >= len(rows):
            self.clearSelection()
        if self._selected_retrieval and not any(
                str(row.get("id")) == self._selected_retrieval
                for row in self._retrieval_rows):
            self.clearSelection()

    @Slot(int)
    def queueDetection(self, index: int) -> None:
        rows = self._rows()
        if index is None or not 0 <= index < len(rows):
            return
        self._enqueue(rows[index])

    @Slot("QVariantMap")
    def queueRow(self, row: dict) -> None:
        if row:
            self._enqueue(dict(row))

    def _enqueue(self, row: dict) -> bool:
        identity = _identity(row)
        if any(_identity(entry) == identity for entry in self._queue):
            return False
        row["selected"] = False
        self._queue.append(row)
        self.changed.emit()
        return True

    def queueReferences(self, references: list[str]) -> list[str]:
        """Queue references by label ("Genesis 9:8-17"); returns those added.

        Used for the rest of a list of references said in one breath. Rows
        come from the same reference path as a search, so a range is one row.
        """

        build = getattr(self._engine, "rows_for_references", None)
        if build is not None:
            rows = build([str(label) for label in references])
        else:  # injected test engines: single-verse rows from the corpus
            rows = [row for row in (self.bibleRowForReference(str(label))
                                    for label in references) if row]
        return self._queue_rows(rows)

    def _queue_rows(self, rows: list[dict]) -> list[str]:
        live = _identity(self._live[0]) if self._live else ""
        added = []
        for row in rows:
            if _identity(row) != live and self._enqueue(dict(row)):
                added.append(str(row.get("reference") or ""))
        if added:
            self.listQueued.emit(added)
        return added

    @Slot()
    def clearDetections(self) -> None:
        if self._detections:
            self._detections = []
            self.changed.emit()

    @Slot()
    def clearQueue(self) -> None:
        if self._queue:
            self._queue = []
            self.changed.emit()

    # ------------------------------------------------------------------ input

    def recordRow(self, row: dict) -> None:
        """Called when a retrieved passage is presented."""

        if row:
            self._remember(dict(row))

    def _remember(self, row: dict) -> None:
        identity = _identity(row)
        row = dict(row)
        row["selected"] = False
        self._live = [entry for entry in self._live if _identity(entry) != identity]
        self._live.insert(0, row)
        del self._live[20:]

        retrieval = str(row.get("kind")) == "retrieval"
        measured = retrieval and row.get("confidence") is not None
        detection = Detection(
            reference=str(row.get("reference") or ""),
            text=str(row.get("text") or ""),
            # A demo row has no engine measurement; a retrieved row carries the
            # confidence the path measured. Neither invents a score.
            confidence=float(row["confidence"]) if measured else None,
            source=str(row.get("path") or "retrieval") if retrieval else "demo",
            status=DETECTED if measured else SIMULATED,
            index=row.get("index") if not retrieval else None,
        ).row()
        detection["id"] = identity
        detection["kind"] = row.get("kind")
        detection["path"] = row.get("path")
        detection["sourceOrigin"] = row.get("sourceOrigin") or "operator"
        detection["sourceSession"] = row.get("sourceSession") or ""
        detection["sourceUtterance"] = row.get("sourceUtterance") or ""
        self._detections = [entry for entry in self._detections
                            if str(entry.get("id")) != identity]
        self._detections.insert(0, detection)
        del self._detections[30:]

        self._queue = [entry for entry in self._queue if _identity(entry) != identity]
        self.changed.emit()
