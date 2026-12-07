"""Application controller: the single ``App`` object QML talks to.

It owns the shared models (presentation, live theme, output window views) and
exposes the operator actions VSL implements. Nothing
here draws pixels; QML/Qt Quick does that.

Every object QML reads is exposed as a Qt ``Property``. Plain Python attributes
are invisible to QML, which is why the services are stored privately and
surfaced with accessors.
"""

from __future__ import annotations

import logging
import sys
import threading
import time
from pathlib import Path

from PySide6.QtCore import Property, QObject, QTimer, QUrl, Qt, Signal, Slot, qVersion
from PySide6.QtGui import QGuiApplication

from .. import __version__
from ..asr.coordinator import StreamingRetrievalCoordinator
from ..asr.service import AsrService
from ..asr.startup import AsrStartup
from ..displays.screens import DisplayManager, enumerate_screens
from ..diagnostics import models
from ..diagnostics.live_session import collect_environment, resource_sample
from ..diagnostics.recorder import DiagnosticsService
from ..ndi.service import NdiOutput
from ..outputs.config import MODE_NONE, OutputConfiguration, OutputRepository
from ..outputs.manager import OutputManager
from ..outputs.renderer import BroadcastRenderer
from ..outputs.windows import OutputWindowController
from ..presentation.models import PresentationOrigin, Verse
from ..presentation.state import PresentationService
from ..retrieval import translations
from ..services.latency import LatencyRecorder
from ..services import desktop
from ..themes.builtin import DEMO_BACKGROUND
from ..themes.fonts import FontCatalog
from ..themes.model import ThemeModel
from ..themes.store import ThemeRepository, ThemeStore
from .appearance import AppearanceSettings
from .design import DesignTokens
from . import feedback
from .layout import WorkspaceLayout
from .lifecycle import ShutdownCoordinator
from .navigation import ScriptureNavigation
from .slides import SlideDeck
from .startup_screen import StartupScreen
from .ui_state import UiState
from .workspace import WorkspaceState

log = logging.getLogger(__name__)


class AppController(QObject):
    """Wires the services and exposes operator actions to QML."""

    messageChanged = Signal()
    environmentChanged = Signal()
    translationInstallChanged = Signal()
    _translationInstallFinished = Signal(dict)
    diagnosticsChanged = Signal()

    def __init__(
        self,
        root_dir: Path,
        data_dir: Path,
        *,
        open_outputs: bool = True,
    ) -> None:
        super().__init__()
        self.root_dir = Path(root_dir)
        self.assets_dir = self.root_dir / "assets"
        self.qml_dir = self.root_dir / "qml"
        self.data_dir = Path(data_dir)

        self._design = DesignTokens(self)
        # Load the saved chrome palette before any dependent UI is built.
        self._appearance = AppearanceSettings(self.data_dir, self._design, self)
        self._fonts = FontCatalog(self)
        self._presentation = PresentationService(
            self, preference_path=self.data_dir / "alert-preferences.json"
        )
        # Correlates a voice-driven row that has no retrieval provenance with
        # the final ASR utterance.  It is diagnostic context only and never
        # changes presentation arbitration.
        self._diagnostic_correlation = ""
        self._slide_deck = SlideDeck(self._presentation, self.data_dir, self)
        self._ui = UiState(
            self, preference_path=self.data_dir / "detection-preferences.json"
        )
        self._layout = WorkspaceLayout(self.data_dir, self)
        self._translation_dir = self.data_dir / "bible"
        self._workspace = WorkspaceState(
            self,
            translation_dir=self._translation_dir,
            preference_path=self.data_dir / "bible-preferences.json",
        )
        # The operator's automatic-send threshold for semantic/quotation
        # matches; the engine compares the top match with it on every search.
        self._workspace.setMatchThreshold(self._ui.semanticThreshold / 100.0)
        self._ui.semanticThresholdChanged.connect(
            lambda: self._workspace.setMatchThreshold(self._ui.semanticThreshold / 100.0))
        self._diagnostics = DiagnosticsService(
            session_root=self.root_dir / "bench_out" / "n1125_validation"
        )
        # Every accepted operator navigation advances this boundary.  Voice
        # commands carry the value observed when their final was accepted, so
        # a queued command cannot cross a later manual selection.
        self._navigation_generation = 0
        self._last_navigation_rejection = ""
        self._navigation = ScriptureNavigation(
            self._workspace, self._presentation, self._present_navigation_row, self,
            diagnostics=self._diagnostics,
        )
        self._feedback_repository = feedback.load_repository(self.data_dir)
        # The one streaming ASR path: bundled Nemotron runtime + normalized
        # transcript events + VSL's existing retrieval and presentation bounds.
        self._asr = AsrService(
            StreamingRetrievalCoordinator(
                self._workspace, present=self.presentAutomatic
            ),
            self,
            on_session_start=self._on_asr_session_start,
            on_translation_command=self._on_translation_command,
            on_navigation_command=self._on_navigation_command,
            on_voice_action=self._on_voice_action,
            on_follow_activity=self._on_follow_activity,
            on_custom_command=self._on_custom_command,
            preference_path=self.data_dir / "audio-preferences.json",
            diagnostics=self._diagnostics,
            navigation_generation=lambda: self._navigation_generation,
        )
        self._startup = AsrStartup(self)
        # Created on first QML access so headless services and tests that never
        # paint the welcome surface do not pay for wallpaper decoding.
        self._startup_screen: StartupScreen | None = None
        self._metrics = LatencyRecorder(self)
        self._themes = ThemeStore(ThemeRepository(self.data_dir / "themes.json"), ThemeModel(), self)
        self._themes.set_resolvers(self._fonts.resolve, self._resolve_asset)
        self._outputs = OutputWindowController(
            self.qml_dir,
            {"App": self, "Design": self._design},
            self._presentation,
            self._metrics,
            self,
            diagnostics=self._diagnostics,
        )
        # NDI renders the hidden fixed-size broadcast canvas; it owns no verse,
        # theme or renderer of its own.
        self._ndi = NdiOutput(self, diagnostics=self._diagnostics)
        self._output_config = OutputConfiguration(
            OutputRepository(self.data_dir / "outputs.json"), self
        )
        self._displays = DisplayManager(self)
        # Exactly one output mode is active at a time; the manager owns it.
        self._output = OutputManager(
            self._output_config,
            self._displays,
            self._outputs,
            self._ndi,
            self,
        )
        # The broadcast canvas renders in its own off-screen window so NDI does
        # not depend on the operator window's visibility.
        self._broadcast_renderer = BroadcastRenderer(self, self.qml_dir)
        if self._broadcast_renderer.canvas_item() is not None:
            self._output.attachCanvas(self._broadcast_renderer.canvas_item())
            self._ndi.set_image_provider(self._broadcast_renderer.grab_image)
        # One ordered teardown for every close/quit path. It is idle until the
        # operator closes the window (or a tool calls application.quit()).
        self._shutdown = ShutdownCoordinator(self, self)
        self._message = ""
        # Translation import: validated off the GUI thread, registered on it.
        self._translation_import_busy = False
        self._translation_import_thread: threading.Thread | None = None
        self._translationInstallFinished.connect(
            self._on_translation_installed, Qt.ConnectionType.QueuedConnection
        )
        self._startup_ns = time.perf_counter_ns()
        # Semantic presentation stability: an accepted automatic result stays on
        # air for a fixed interval before another automatic result may replace
        # it. Only the newest pending candidate is retained, and the clock and
        # interval are state so tests can drive the boundary deterministically.
        self._clock = time.monotonic
        self._semantic_hold_seconds = 4.0
        self._semantic_hold_until = 0.0
        self._pending_semantic: dict | None = None
        self._asr_was_listening = False
        self._semantic_timer = QTimer(self)
        self._semantic_timer.setSingleShot(True)
        self._semantic_timer.timeout.connect(self._on_semantic_hold_expired)
        # An ASR session edge or operator browser activity is explicit intent:
        # neither may be followed by a stale passive replacement.
        self._asr.changed.connect(self._on_asr_state_changed)
        self._workspace.browserChanged.connect(self._on_browser_activity)
        self._workspace.bibleSelectionChanged.connect(self._on_bible_selection)
        self._workspace.listQueued.connect(
            lambda references: self.notify(
                "Queued " + ", ".join(references) + " · Alt+N presents the next"))
        self._themes.saved.connect(lambda: self.notify("Theme saved"))
        self._themes.messageChanged.connect(lambda: self.notify(self._themes.message))

        # Nothing starts on its own. A previously chosen mode is only restored
        # when the operator explicitly enabled startup output.
        if open_outputs and self._output_config.startOnLaunch and self._output_config.mode != MODE_NONE:
            self._output.activate(self._output_config.mode)

    # ------------------------------------------------------- QML service view

    @Property(QObject, constant=True)
    def design(self) -> DesignTokens:
        return self._design

    @Property(QObject, constant=True)
    def appearance(self) -> AppearanceSettings:
        """Colour theme and workspace display mode; persisted separately."""

        return self._appearance

    @Property(QObject, constant=True)
    def fonts(self) -> FontCatalog:
        return self._fonts

    @Property(QObject, constant=True)
    def presentation(self) -> PresentationService:
        return self._presentation

    @Property(QObject, constant=True)
    def ui(self) -> UiState:
        return self._ui

    @Property(QObject, constant=True)
    def workspace(self) -> WorkspaceState:
        return self._workspace

    @Property(QObject, constant=True)
    def slides(self) -> SlideDeck:
        """Deck authoring and shared-renderer slide presentation."""

        return self._slide_deck

    @Property(QObject, constant=True)
    def layout(self) -> WorkspaceLayout:
        """Persisted proportions for the resizable workspace splits."""

        return self._layout

    @Property(QObject, constant=True)
    def navigation(self) -> ScriptureNavigation:
        """Exact verse navigation, history and reading-follow state."""

        return self._navigation

    @Property(QObject, constant=True)
    def asr(self) -> AsrService:
        """Streaming transcript, listening controls and runtime status."""

        return self._asr

    @Property(QObject, constant=True)
    def startup(self) -> AsrStartup:
        """Model-loading progress; the normal launch keeps this above the workspace."""

        return self._startup

    @Property(QObject, constant=True)
    def startupScreen(self) -> StartupScreen:
        """The selected wallpaper and its contrast-safe text treatment."""

        if self._startup_screen is None:
            self._startup_screen = StartupScreen(
                self.assets_dir / "backgrounds" / "startup",
                self.data_dir / "startup-screen.json",
                self,
            )
        return self._startup_screen

    @Property(QObject, constant=True)
    def metrics(self) -> LatencyRecorder:
        return self._metrics

    @Property(dict, notify=diagnosticsChanged)
    def diagnosticsStatus(self) -> dict:
        """Small QML-facing status; event payloads stay out of the UI thread."""

        session = self._diagnostics.session
        return {
            "enabled": self._diagnostics.enabled,
            "sessionId": getattr(session, "session_id", ""),
            "mode": getattr(session, "mode", ""),
            "events": session.trace.event_count if session is not None else 0,
            "dropped": session.trace.dropped if session is not None else 0,
            "lastExport": self._diagnostics.last_export,
            "error": self._diagnostics.last_error,
        }

    @Slot(str, result=bool)
    def startDiagnosticSession(self, mode: str = "live") -> bool:
        """Start one live diagnostic session; disabled is the default."""

        if self._diagnostics.enabled:
            return True
        metadata = collect_environment(self)
        session = self._diagnostics.start(mode=str(mode or "live"), metadata=metadata)
        self.diagnosticsChanged.emit()
        return bool(session is not None)

    @Slot(result=dict)
    def stopDiagnosticSession(self) -> dict:
        if self._diagnostics.session is not None:
            self._diagnostics.session.metadata.update(resource_sample())
        snapshot = self._diagnostics.stop()
        self.diagnosticsChanged.emit()
        if not snapshot:
            return {"ok": False, "error": self._diagnostics.last_error}
        return {
            "ok": True,
            "sessionId": snapshot.get("sessionId", ""),
            "mode": snapshot.get("mode", ""),
            "eventCount": (snapshot.get("trace") or {}).get("eventCount", 0),
            "dropped": (snapshot.get("trace") or {}).get("dropped", 0),
            "accuracy": snapshot.get("accuracy", {}),
        }

    @Slot(result=dict)
    def exportDiagnosticSession(self) -> dict:
        result = self._diagnostics.export()
        self.diagnosticsChanged.emit()
        return result

    @Property(QObject, constant=True)
    def themes(self) -> ThemeStore:
        return self._themes

    @Property(QObject, constant=True)
    def outputs(self) -> OutputWindowController:
        return self._outputs

    @Property(QObject, constant=True)
    def ndi(self) -> NdiOutput:
        return self._ndi

    @Property(QObject, constant=True)
    def output(self) -> OutputManager:
        """The exclusive output-mode manager the Outputs sheet drives."""

        return self._output

    @Property(QObject, constant=True)
    def displays(self) -> DisplayManager:
        return self._displays

    # -------------------------------------------------------------- properties

    @Property(str, constant=True)
    def version(self) -> str:
        return __version__

    @Property(str, notify=messageChanged)
    def message(self) -> str:
        return self._message

    @Slot(str)
    def notify(self, message: str) -> None:
        self._message = str(message or "")
        self.messageChanged.emit()

    @Property(int, notify=messageChanged)
    def startupMs(self) -> int:
        return int((time.perf_counter_ns() - self._startup_ns) / 1e6)

    @Property(list, notify=environmentChanged)
    def screens(self) -> list[dict]:
        return self._outputs.screens

    @Property(list, notify=environmentChanged)
    def fontOptions(self) -> list[dict]:
        return [{"value": name, "label": name} for name in self._fonts.families]

    @Property(str, notify=environmentChanged)
    def environment(self) -> str:
        return self.environmentInfo()

    @Property(int, notify=environmentChanged)
    def openWindowCount(self) -> int:
        return self._outputs.openCount

    @Property(str, constant=True)
    def demoBackground(self) -> str:
        return DEMO_BACKGROUND

    @Slot(str, result=str)
    def resolveAsset(self, path: str) -> str:
        return self._resolve_asset(path)

    # -------------------------------------------------------------- themes

    @Slot(int)
    def selectTheme(self, visible_row: int) -> None:
        self._themes.select(visible_row)

    @Slot()
    def saveTheme(self) -> None:
        self._themes.saveActive()

    @Slot()
    def newTheme(self) -> None:
        self._themes.create("New Theme")

    @Slot()
    def duplicateTheme(self) -> None:
        self._themes.duplicateActive()

    @Slot(int)
    def deleteTheme(self, visible_row: int) -> None:
        self._themes.remove(visible_row)

    # -------------------------------------------------------- presentation

    def _timed(self, label: str, action) -> None:
        channels = self._outputs.openChannels
        token = self._metrics.begin(label, channels)
        action()
        self._metrics.markDispatch(token)
        if channels:
            self._metrics.watch(token)

    @Slot(result=bool)
    def sendSelected(self) -> bool:
        """Send the highlighted Scripture to the live presentation.

        Enter reaches this slot only from the Scriptures result list; text
        fields and dialogs keep their own Enter behaviour (see
        ``qml/workspaces/BookSearchPanel.qml``). With no selection nothing
        happens — the previously sent passage is never re-sent implicitly.
        The selection may be one of the demonstration passages or a passage the
        retrieval engine returned; both go through the same presentation state.
        """

        if not self._workspace.hasSelection:
            return False
        if self.presentManualRow(self._workspace.selectedRow()) is False:
            return False
        # Feedback only after the shared presentation state has changed, so the
        # operator never sees LIVE before the outputs can.
        self.notify(f"{self._workspace.selectedReference} is live")
        return True

    @Slot("QVariantMap", result=bool)
    def presentRow(self, row: dict) -> bool:
        """Compatibility alias for an explicit user presentation.

        New QML identifies the manual route through ``presentManualRow``.
        Automatic callers must use ``presentAutomatic``.
        """

        return self.presentManualRow(row)

    @Slot("QVariantMap", result=bool)
    def presentManualRow(self, row: dict) -> bool:
        """Present a row because the operator explicitly selected it."""

        return self._present_row(row, PresentationOrigin.MANUAL)

    @Slot(result=bool)
    def presentNextQueued(self) -> bool:
        """Present the first verse waiting in the queue (Alt+N).

        Presenting a row removes it from the queue, so pressing again steps
        through a list of references the preacher gave in one breath.
        """

        queue = list(self._workspace.queue)
        if not queue:
            self.notify("Queue is empty")
            return False
        return self.presentManualRow(dict(queue[0]))

    @Slot(str, result=bool)
    def presentManualRowById(self, row_id: str) -> bool:
        """Present by stable id, after any selection-driven model reset.

        QML captures the id before calling ``selectRow``. The row is then read
        from the current workspace state, so the candidate that is selected and
        the candidate that is presented are necessarily the same one.
        """

        row = self._workspace.rowById(row_id)
        if not row:
            return False
        return self._present_row(row, PresentationOrigin.MANUAL)

    @Slot(result=bool)
    def presentBibleVerse(self) -> bool:
        """Present the verse previewed in the manual Bible browser."""

        row = self._workspace.selectedBibleRow()
        if not row:
            return False
        if self.presentManualRow(row) is False:
            return False
        self.notify(f"{row.get('reference')} is live")
        return True

    def _automatic_candidate(self, row: dict) -> dict | None:
        """Re-read and validate one automatic candidate from the workspace.

        Missing eligibility is not treated as permission. Missing request
        identity is not treated as permission either. A candidate from an older
        request is rejected here, at the final automatic boundary, even if its
        verse and confidence were valid when it was created. Returns the current
        authoritative row, or ``None``.
        """

        candidate = dict(row or {})
        # Passive detection has two independent gates. Explicit spoken
        # references are not allowed to overwrite the display while their mode
        # is Manual; semantic/quotation candidates obey their own mode.
        path = str(candidate.get("path") or "")
        if path == "reference":
            if self._ui.explicitMode != "auto":
                return None
        elif self._ui.semanticMode != "auto":
            return None
        # Reading-follow, including its paused state, is an explicit navigation
        # choice. Passive detection must not move the display out from under it.
        if self._navigation.followState != "stopped":
            return None
        if str(candidate.get("kind") or "") != "retrieval":
            return None
        if candidate.get("autoEligible") is not True:
            return None
        # Re-read the candidate the workspace accepted for that request. This
        # also prevents a caller from changing display text after the fact.
        current = self._workspace.rowById(str(candidate.get("id") or ""))
        if not current or not self._workspace.canPresentAutomatically(current):
            return None
        if current.get("requestId") != candidate.get("requestId"):
            return None
        if str(current.get("reference")) != str(candidate.get("reference")):
            return None
        if str(current.get("text")) != str(candidate.get("text")):
            return None
        if current.get("autoEligible") is not True:
            return None
        # While a live microphone session owns the workspace, only a row the
        # live ASR path produced may be automatic. A demo/operator/old-session
        # row is still available for an explicit manual send, but it can never
        # be mistaken for something the speaker just said.
        if self._asr.listening and self._asr.origin == "live":
            if current.get("sourceOrigin") != "live":
                return None
            session = str(current.get("sourceSession") or "")
            if session and session != self._asr.sessionId:
                return None
        return current

    @Slot("QVariantMap", result=bool)
    def presentAutomatic(self, row: dict) -> bool:
        """Present only an engine-approved retrieval row from the current request.

        The first accepted result after an empty state appears immediately. For
        the following four seconds the accepted passage is held: later automatic
        candidates are validated, but only the newest eligible one is retained
        and it may replace the display once the interval expires. Manual and
        explicit navigation never pass through this method.
        """

        current = self._automatic_candidate(row)
        if current is None:
            return False
        if self._semantic_hold_active():
            active = str(self._presentation.reference or "")
            if str(current.get("reference") or "") == active:
                # Identical to what is already live: no presentation update and
                # no new hold interval.
                return False
            self._pending_semantic = dict(current)
            return False
        return self._present_row(current, PresentationOrigin.AUTOMATIC)

    # ------------------------------------------------ semantic hold internals

    def _semantic_hold_active(self) -> bool:
        return self._semantic_hold_until > self._clock()

    def _start_semantic_hold(self) -> None:
        self._semantic_hold_until = self._clock() + self._semantic_hold_seconds
        self._pending_semantic = None
        self._semantic_timer.start(int(self._semantic_hold_seconds * 1000))

    def _cancel_semantic_hold(self) -> None:
        self._semantic_hold_until = 0.0
        self._pending_semantic = None
        self._semantic_timer.stop()

    def _on_semantic_hold_expired(self) -> None:
        """Revalidate the newest pending candidate once the hold has elapsed."""

        remaining = self._semantic_hold_until - self._clock()
        if remaining > 0:
            self._semantic_timer.start(max(1, int(remaining * 1000) + 1))
            return
        self._semantic_hold_until = 0.0
        pending, self._pending_semantic = self._pending_semantic, None
        if not pending:
            return
        row = self._automatic_candidate(pending)
        if row is None:
            return
        if str(row.get("reference") or "") == str(self._presentation.reference or ""):
            return
        self._present_row(row, PresentationOrigin.AUTOMATIC)

    def _on_asr_state_changed(self) -> None:
        """A stopped or restarted listening session discards pending content."""

        listening = bool(self._asr.listening)
        if self._asr_was_listening and not listening:
            # A final queued before the session stopped cannot become live
            # navigation after the next session starts.
            self._navigation_generation += 1
        self._asr_was_listening = listening
        if not listening:
            self._cancel_semantic_hold()

    def _on_browser_activity(self) -> None:
        """Operator browsing outranks a passive replacement waiting on a timer."""

        if self._workspace.bibleOpen:
            self._cancel_semantic_hold()

    def _record_manual_navigation(self, action: str, reference: str, *,
                                  presented: bool, accepted: bool,
                                  source: str, reason: str = "") -> None:
        """Expose operator navigation separately from parser acceptance."""

        if not self._diagnostics.enabled:
            return
        asr = getattr(self, "_asr", None)
        session = str(getattr(asr, "sessionId", "") or "")
        utterance = str(getattr(asr, "utteranceId", "") or "")
        correlation = ":".join(part for part in (session, utterance) if part)
        self._diagnostics.record(
            models.EVENT_MANUAL_NAVIGATION,
            correlation_id=correlation,
            session_id=session,
            utterance_id=utterance,
            generation=int(getattr(self, "_navigation_generation", 0) or 0),
            mode="manual",
            action=str(action or ""),
            reference=str(reference or ""),
            accepted=bool(accepted),
            presented=bool(presented),
            source=str(source or "operator"),
            reason=str(reason or ""),
        )

    def _on_bible_selection(self) -> None:
        """A browser selection is operator intent even before Present.

        The preview does not change the live verse, but it must retire a
        spoken book/chapter anchor.  Otherwise the next ``Two, verse five``
        could complete an anchor the operator has already navigated away from.
        The browser's translation switch does not emit this signal.
        """

        self._cancel_semantic_hold()
        self._navigation_generation += 1
        asr = getattr(self, "_asr", None)
        if asr is not None:
            asr.invalidateReferenceContext("manual bible selection")
        preview = self._workspace.biblePreview
        reference = str((preview or {}).get("reference") or "")
        if not reference:
            book = str(self._workspace.bibleBook or "")
            chapter = int(self._workspace.bibleChapter or 0)
            reference = f"{book} {chapter}".strip() if book else ""
        self._record_manual_navigation(
            "bible_selection", reference, presented=False, accepted=True,
            source="bible_browser",
            reason="preview changed; live presentation was not changed",
        )

    def _run_manual_navigation(self, action: str, callback) -> bool:
        """Run one toolbar/bookmark navigation and retire stale speech."""

        moved = bool(callback())
        # Even a boundary/no-op click is explicit operator intent.  Retire the
        # old spoken anchor so a later number cannot complete it over the
        # current display.
        self._navigation_generation += 1
        asr = getattr(self, "_asr", None)
        if asr is not None:
            asr.invalidateReferenceContext(f"manual navigation {action}")
        self._record_manual_navigation(
            action, str(self._presentation.reference or ""),
            presented=moved, accepted=moved, source="operator",
            reason=self._navigation.statusText if not moved else "presented",
        )
        self.notify(self._navigation.statusText)
        return moved

    def _on_asr_session_start(self) -> None:
        """Enter a live session without inheriting replay or stale candidates."""

        self._navigation_generation += 1
        self._cancel_semantic_hold()
        self._navigation.note_source_changed()
        self._workspace.beginLiveSession("")
        # Build search indexes before the first transcript needs them; doing it
        # lazily inside that first search froze the GUI for several seconds.
        self._workspace.prewarmSearch()

    def _present_row(self, row: dict, origin: PresentationOrigin,
                     record_history: bool = True,
                     manual_override: bool = True) -> bool:
        """Shared presentation implementation with an explicit origin check."""

        if not row:
            return False
        if origin == PresentationOrigin.AUTOMATIC:
            if str(row.get("kind") or "") != "retrieval":
                return False
            if row.get("autoEligible") is not True:
                return False
        if str(row.get("kind")) == "retrieval":
            reference = str(row.get("reference") or "")
            text = str(row.get("text") or "")
            if not reference or not text:
                return False
            source_evidence = row.get("evidence")
            # A manual sample/Bible-browser row has no retrieval evidence and
            # must stay evidence-free. A retrieval row always has a request id,
            # so it can carry the session provenance without changing that
            # boundary.
            if source_evidence is None and not row.get("requestId"):
                evidence = None
            else:
                evidence = dict(source_evidence or {})
                evidence.update({
                    "source": str(row.get("source") or row.get("path") or "retrieval"),
                    "origin": origin.value,
                    "sourceOrigin": str(row.get("sourceOrigin") or ""),
                    "sessionId": str(row.get("sourceSession") or ""),
                    "utteranceId": str(row.get("sourceUtterance") or ""),
                    "requestId": int(row.get("requestId") or 0),
                })
                if row.get("asrOriginal"):
                    evidence["asrOriginal"] = str(row.get("asrOriginal"))
                    evidence["asrCorrected"] = str(row.get("asrCorrected") or "")
                    evidence["correctionReason"] = str(row.get("correctionReason") or "")
                if row.get("referenceContext"):
                    evidence["referenceContext"] = dict(row.get("referenceContext"))
            verse = Verse(reference=reference, text=text,
                          translation=str(row.get("translation") or "KJV"),
                          evidence=evidence,
                          source=str(row.get("source") or row.get("path") or "retrieval"),
                          origin=origin.value,
                          session_id=str(row.get("sourceSession") or ""),
                          utterance_id=str(row.get("sourceUtterance") or ""),
                          request_id=int(row.get("requestId") or 0))

            def action() -> None:
                self._presentation.restoreAll()
                self._presentation.present(verse)
                self._workspace.recordRow(row)

            correlation = ":".join(part for part in (
                str(row.get("sourceSession") or ""),
                str(row.get("sourceUtterance") or ""),
            ) if part)
            if not correlation:
                correlation = self._diagnostic_correlation
            if correlation and self._diagnostics.enabled:
                self._diagnostics.record(
                    "presentation_update_started",
                    correlation_id=correlation,
                    mode="final", reference=reference,
                )
            self._timed("present_retrieved", action)
            if correlation and self._diagnostics.enabled:
                self._diagnostics.record(
                    "presentation_update_completed",
                    correlation_id=correlation,
                    mode="final", reference=reference,
                )
            self._navigation.note_presented(
                reference, verse.translation,
                record_history=record_history and origin == PresentationOrigin.MANUAL,
            )
            # One arbitration seam owns the hold: an accepted automatic result
            # starts it, and any explicit presentation ends it together with any
            # candidate waiting behind it.
            if origin == PresentationOrigin.AUTOMATIC:
                self._start_semantic_hold()
            else:
                self._cancel_semantic_hold()
                if origin == PresentationOrigin.MANUAL and manual_override:
                    self._navigation.note_manual_presentation()
                    # An operator presentation is a new authoritative position;
                    # speech that started before it must not complete an old
                    # book/chapter anchor over the operator's selection.
                    self._navigation_generation += 1
                    asr = getattr(self, "_asr", None)
                    if asr is not None:
                        asr.invalidateReferenceContext("manual presentation")
                    self._record_manual_navigation(
                        "present_reference", reference, presented=True,
                        accepted=True, source="operator",
                        reason="manual presentation committed",
                    )
            return True
        # Nothing else is presentable: a row must be an authoritative corpus or
        # retrieval row with its own reference and text. There is no sample or
        # index-based fallback.
        return False

    def _present_navigation_row(self, row: dict, record_history: bool) -> bool:
        """Present an exact row selected by the navigation service.

        Navigation already decides whether an operator command takes ownership;
        the Follow engine's own presentations must not pause Follow.
        """

        return self._present_row(row, PresentationOrigin.MANUAL,
                                 record_history=record_history,
                                 manual_override=False)

    @Slot()
    def openBibleBrowser(self) -> None:
        self._workspace.openBibleBrowser()

    # ---------------------------------------------------------- translations

    @Property(bool, notify=translationInstallChanged)
    def translationImportBusy(self) -> bool:
        """A corpus is being validated; the import action is unavailable."""

        return self._translation_import_busy

    @Slot(str)
    def installTranslationFromPath(self, path: str) -> None:
        """Install the corpus the QML file dialog returned.

        The file chooser lives in QML (``QtQuick.Dialogs``).  A widget
        ``QFileDialog`` cannot be used here: VSL runs a ``QGuiApplication``, and
        constructing a QWidget aborts the process (``QWidget: Cannot create a
        QWidget without QApplication``) — that was the Install-from-file crash.

        Reading, parsing and canonical validation of a 4-5 MB corpus run on a
        worker thread; the result returns through a queued signal so the GUI
        thread only performs the registry change and the list refresh.
        """

        text = str(path or "").strip()
        if not text:
            return
        local = QUrl(text).toLocalFile() or text
        source = Path(local)
        if self._translation_import_busy:
            self.notify("A translation import is already running")
            return
        self._translation_import_busy = True
        self.translationInstallChanged.emit()
        self.notify(f"Validating {source.name} …")
        self._translation_import_thread = threading.Thread(
            target=self._run_translation_import,
            args=(source,),
            name="vsl-translation-import",
            daemon=True,
        )
        self._translation_import_thread.start()

    def _run_translation_import(self, source: Path) -> None:
        """Worker thread: validate and stage the file, never raise to QML."""

        try:
            result = translations.stage_file(source, self._translation_dir)
        except Exception as exc:  # noqa: BLE001 - reported, never fatal
            log.exception("translation import failed")
            result = {"ok": False,
                      "error": f"Translation import failed: {exc}"}
        self._translationInstallFinished.emit(dict(result))

    @Slot(dict)
    def _on_translation_installed(self, result: dict) -> None:
        self._translation_import_busy = False
        self._translation_import_thread = None
        self.translationInstallChanged.emit()
        if result.get("ok"):
            translations.register(self._translation_dir)
            self._workspace.refreshTranslations()
            self.notify(f"Installed {str(result.get('id', '')).upper()} · "
                        f"{int(result.get('verses', 0)):,} verses")
        elif result.get("cancelled"):
            return
        else:
            self.notify(str(result.get("error") or "Translation install failed"))

    @Slot(str, result=bool)
    def removeTranslation(self, translation: str) -> bool:
        key = str(translation or "").lower()
        if key == self._workspace.bibleTranslation.lower():
            self._workspace.setBibleTranslation("kjv")
        result = translations.remove_file(key, self._translation_dir)
        if result.get("ok"):
            self._workspace.refreshTranslations()
            self.notify(f"Removed {key.upper()}")
        else:
            self.notify(str(result.get("error") or "Translation removal failed"))
        return bool(result.get("ok"))

    @Slot(str, result=bool)
    def setBibleTranslation(self, translation: str) -> bool:
        """Switch the shared corpus and keep the live reference visible."""

        reference = str(self._presentation.reference or "")
        switched = self._workspace.setBibleTranslation(translation)
        if not switched:
            notice = self._workspace.bibleTranslationNotice
            if notice:
                self.notify(notice)
            return False
        # An operator-driven edition change is authoritative over any ASR final
        # that was already queued when it happened.
        self._navigation_generation += 1
        if reference:
            row = self._workspace.bibleRowForReference(reference)
            if row:
                self._present_row(row, PresentationOrigin.MANUAL,
                                  manual_override=False)
                self._navigation.note_translation_changed(translation)
            else:
                self.notify(f"{reference} is not present in this translation; "
                            "the live text was left unchanged")
        return True

    @Slot()
    def openWindowsSoundSettings(self) -> None:
        """Open Windows Sound settings; VSL never changes them itself."""

        if sys.platform != "win32":
            self.notify("Windows Sound settings are only available on Windows")
            return
        opened = desktop.open_sound_settings()
        self.notify("Opened Windows Sound settings" if opened else
                    "Could not open Windows Sound settings; open Settings → System → Sound manually")

    def _apply_translation_selection(self, command: dict, *,
                                     present_current: bool = True) -> bool:
        """Apply one validated translation selection with diagnostic context."""

        payload = dict(command or {})
        previous = self._diagnostic_correlation
        correlation = str(payload.get("correlationId") or "")
        if correlation:
            self._diagnostic_correlation = correlation
        before = str(self._workspace.bibleTranslation or "").lower()
        try:
            handled = self._execute_translation_selection(
                payload, present_current=present_current)
        finally:
            self._diagnostic_correlation = previous
        after = str(self._workspace.bibleTranslation or "").lower()
        if correlation and self._diagnostics.enabled:
            try:
                self._diagnostics.record(
                    "translation_selection_result", correlation_id=correlation,
                    mode="final", accepted=bool(handled),
                    ambiguous=bool(payload.get("ambiguous")),
                    translation=str(payload.get("translation") or ""),
                    requested=str(payload.get("requested") or ""),
                    installed=bool(payload.get("installed")),
                    resolutionMethod=str(payload.get("method") or ""),
                    alias=str(payload.get("alias") or ""),
                    confidence=payload.get("confidence"),
                    translationBefore=before, translationAfter=after,
                    presentationTranslation=str(
                        self._presentation.translation or "").lower(),
                    reference=str(self._presentation.reference or ""),
                    reason=("already active" if handled and before == after
                            else "applied" if handled else "not applied"),
                )
            except Exception:  # noqa: BLE001
                pass
        return handled

    def _execute_translation_selection(self, command: dict, *,
                                       present_current: bool = True) -> bool:
        """Apply one validated translation selection through the workspace.

        ``present_current=False`` is used by the combined reference/translation
        transaction so the workspace changes first and the navigation command
        performs the only presentation update.
        """

        key = str((command or {}).get("translation") or "")
        requested = str((command or {}).get("requested") or key)
        if not key:
            return False
        generation = (command or {}).get("navigationGeneration")
        if generation is not None:
            try:
                stale = int(generation) != int(self._navigation_generation)
            except (TypeError, ValueError):
                stale = True
            if stale:
                # A final queued before a newer manual action must not change
                # the edition. Consume it so the same text is not retrieved.
                self.notify("Voice translation ignored: a newer operator action "
                            "is authoritative")
                return True
        display = translations.display_name(key)
        if not command.get("installed"):
            self.notify(f"{display} is not installed. "
                        "Open Settings → Language to install an authorised translation.")
            return False
        if key == str(self._workspace.bibleTranslation or "").lower():
            # The requested edition is already active: do not re-present or
            # repeat the switch confirmation on every mention.
            self.notify(f"Already using {display}")
            return True
        reference = str(self._presentation.reference or "")
        if not self._workspace.setBibleTranslation(key):
            self.notify(f"Could not switch to {display}")
            return False
        # Refresh Follow's translation-dependent model without discarding its
        # canonical cursor or announced range.
        self._navigation.note_translation_changed(
            key, correlation_id=str((command or {}).get("correlationId") or ""))
        if not present_current:
            return True
        row = self._workspace.bibleRowForReference(reference) if reference else None
        if row:
            self._present_row(row, PresentationOrigin.MANUAL,
                              manual_override=False)
            self.notify(f"{display} selected" + (f" · {reference}" if reference else ""))
        else:
            self.notify(f"{display} selected; {reference or 'the current reference'} "
                        "is not present in this translation")
        return True

    def _on_translation_command(self, command: dict) -> bool:
        """Handle one explicit final voice command; never run a retrieval."""

        if (command or {}).get("ambiguous"):
            # Two editions matched closely enough that guessing would be unsafe.
            # Ask through the existing message channel and change nothing.
            self.notify(self._translation_clarification(command))
            return True
        key = str((command or {}).get("translation") or "")
        if key and not (command or {}).get("installed"):
            # The request was understood and consumed even though the edition
            # is unavailable.  The existing product behavior (and tests) keep
            # this as handled; it must not fall through to retrieval.
            self.notify(f"{translations.display_name(key)} is not installed. "
                        "Open Settings → Language to install an authorised translation.")
            return True
        return self._apply_translation_selection(command, present_current=True)

    def _translation_clarification(self, command: dict) -> str:
        """Ask which edition was meant instead of selecting one arbitrarily."""

        names = [translations.display_name(str(key))
                 for key in ((command or {}).get("candidates") or ())]
        if len(names) >= 2:
            return f"Did you mean {names[0]} or {names[1]}?"
        return "Which translation would you like to use?"

    def _on_voice_action(self, action: dict) -> bool:
        """Apply one coordinated reference-plus-translation utterance once.

        Both parts are validated independently by the existing parsers.  The
        translation is installed first with no presentation of the old
        reference, then the one navigation command presents the final state.
        If navigation fails, the selected translation is still reflected at the
        existing canonical reference so the two actions cannot disagree.
        """

        payload = dict(action or {})
        translation = payload.get("translation") or None
        navigation = payload.get("navigation") or None
        if translation is None and navigation is None:
            return False
        if (translation or {}).get("ambiguous"):
            # Ask about the edition before moving anywhere; a reference spoken
            # alongside an unclear name must not be retrieved from the old one.
            self.notify(self._translation_clarification(translation))
            return True
        if translation is None:
            return bool(self._on_navigation_command(navigation))
        reference = str(self._presentation.reference or "")
        switched = self._apply_translation_selection(
            translation, present_current=navigation is None)
        if navigation is None:
            return switched
        moved = bool(self._on_navigation_command(navigation))
        if not moved and switched and reference:
            # The reference command did not move (for example, it is absent
            # from the selected edition).  Keep the canonical reference visible
            # in the newly selected translation instead of leaving stale text.
            row = self._workspace.bibleRowForReference(reference)
            if row:
                self._present_row(row, PresentationOrigin.MANUAL,
                                  manual_override=False)
                self.notify(f"Switched to {str(translation.get('translation') or '').upper()}"
                            f" · {reference}")
        return bool(moved or switched)

    def _on_navigation_command(self, command: dict) -> bool:
        """Execute one explicit final navigation command, never a retrieval.

        The thin wrapper preserves the existing execution body while attaching
        diagnostic correlation and one acceptance/rejection event.  It changes
        no navigation decision.
        """

        payload = dict(command or {})
        previous = self._diagnostic_correlation
        correlation = str(payload.get("correlationId") or "")
        if not correlation:
            session = str(getattr(self._asr, "sessionId", "") or "")
            utterance = str(getattr(self._asr, "utteranceId", "") or "")
            correlation = ":".join(part for part in (session, utterance) if part)
        if correlation:
            self._diagnostic_correlation = correlation
        self._last_navigation_rejection = ""
        try:
            handled = self._execute_navigation_command(payload)
        finally:
            self._diagnostic_correlation = previous
        if correlation and self._diagnostics.enabled:
            try:
                self._diagnostics.record(
                    "navigation_command_result", correlation_id=correlation,
                    session_id=str(getattr(self._asr, "sessionId", "") or ""),
                    utterance_id=str(getattr(self._asr, "utteranceId", "") or ""),
                    generation=payload.get("navigationGeneration"),
                    mode="final", accepted=bool(handled),
                    action=str(payload.get("action") or ""),
                    value=payload.get("value"),
                    reference=str(payload.get("reference") or ""),
                    book=str(payload.get("book") or ""),
                    reason=("accepted" if handled else
                            (self._last_navigation_rejection
                             or "not handled by navigation")),
                    status=str(self._navigation.statusText or ""),
                )
            except Exception:  # noqa: BLE001 - diagnostics must not stop navigation
                pass
        return handled

    def _execute_navigation_command(self, command: dict) -> bool:
        """Execute one voice navigation at the final acceptance boundary."""

        generation = (command or {}).get("navigationGeneration")
        if generation is not None:
            try:
                stale = int(generation) != int(self._navigation_generation)
            except (TypeError, ValueError):
                stale = True
            if stale:
                self._last_navigation_rejection = (
                    "stale voice navigation: manual navigation advanced the "
                    "authoritative generation"
                )
                return False
        action = str((command or {}).get("action") or "")
        value = (command or {}).get("value")
        # Bare verse/number cues need an established reading context. A legacy
        # startup placeholder is not a user-opened chapter, so a sermon
        # sentence that merely contains "verse sixteen" must stay ordinary.
        # Every other failed navigation is reported as unhandled below, which
        # lets the same utterance fall through to retrieval.
        if (action in ("go_to_verse", "go_to_bare_number", "go_to_chapter_verse")
                and str(self._presentation.origin or "") == "startup"):
            return False
        # With Follow active, an explicit reference/start-verse command is a
        # reading declaration: initialize the chapter session through the same
        # parser and aligner instead of bypassing it as a one-off presentation.
        spoken = str((command or {}).get("spoken") or "")
        if (action in ("go_to_reference", "go_to_verse")
                and self._navigation.accept_declaration(spoken)):
            self._navigation_generation += 1
            if not (command or {}).get("keepReferenceContext"):
                asr = getattr(self, "_asr", None)
                if asr is not None:
                    asr.invalidateReferenceContext(
                        f"navigation declaration {action}")
            self.notify(self._navigation.statusText)
            return True
        # ASR can split "John chapter 3, verse 16" into two finals. The second
        # final is a bare "verse sixteen" command. While a chapter Follow
        # session is active, that is the announced starting verse, not an
        # unrelated manual jump.
        if (action == "go_to_verse" and value is not None
                and self._navigation.followState == "active"
                and spoken.strip().casefold().startswith("verse ")
                and self._navigation.accept_declaration(
                    f"start from verse {value}")):
            self._navigation_generation += 1
            asr = getattr(self, "_asr", None)
            if asr is not None:
                asr.invalidateReferenceContext("navigation declaration verse")
            self.notify(self._navigation.statusText)
            return True
        handlers = {
            "next_verse": self._navigation.nextVerse,
            "previous_verse": self._navigation.previousVerse,
            "next_chapter": self._navigation.nextChapter,
            "previous_chapter": self._navigation.previousChapter,
            "go_back": self._navigation.goBack,
            "start_follow": self._navigation.startFollow,
            "pause_follow": self._navigation.pauseFollow,
            "resume_follow": self._navigation.resumeFollow,
            "stop_follow": self._navigation.stopFollow,
            "continue_follow": self._navigation.continueFollow,
        }
        if action == "go_to_verse":
            try:
                result = self._navigation.goToVerse(int(value))
            except (TypeError, ValueError):
                result = False
        elif action == "go_to_chapter":
            try:
                result = self._navigation.goToChapter(int(value))
            except (TypeError, ValueError):
                result = False
        elif action == "go_to_bare_number":
            try:
                result = self._navigation.goToBareNumber(int(value))
            except (TypeError, ValueError):
                result = False
        elif action == "go_to_chapter_verse":
            # "chapter twenty six verse two": the book on screen.
            try:
                result = self._navigation.goToChapterVerse(
                    int((command or {}).get("chapter")), int(value))
            except (TypeError, ValueError):
                result = False
        elif action == "go_to_reference":
            result = self._navigation.goToReference(
                str((command or {}).get("reference") or ""))
        elif action == "go_to_book":
            result = self._navigation.goToBook(
                str((command or {}).get("book") or ""))
        elif action in handlers:
            result = bool(handlers[action]())
        else:
            return False
        # A command that could not move the presentation is *not* handled: the
        # caller must be free to send the same final transcript to retrieval.
        # Reporting True here is what previously swallowed "verse sixteen" and
        # broke the split chapter/verse join once the startup placeholder no
        # longer supplied a current chapter.
        if not result:
            return False
        # Speech context belongs to the position it was spoken against. A new
        # explicit reference/chapter/verse invalidates it; an explicitly opened
        # book becomes the new anchor so a later chapter/verse can refine it.
        if action == "go_to_book":
            asr = getattr(self, "_asr", None)
            if asr is not None:
                asr.rememberExplicitBook(
                    str((command or {}).get("book") or ""),
                    spoken=str((command or {}).get("spoken") or ""),
                )
        elif (action not in ("start_follow", "pause_follow", "resume_follow",
                             "stop_follow", "continue_follow")
              and not (command or {}).get("keepReferenceContext")):
            asr = getattr(self, "_asr", None)
            if asr is not None:
                asr.invalidateReferenceContext(f"navigation {action}")
        # An explicit voice navigation command is a manual presentation choice.
        # Follow may only reclaim the display when the operator explicitly
        # resumes it; stale alignment results cannot race this command.
        if action not in ("start_follow", "pause_follow", "resume_follow",
                          "stop_follow", "continue_follow"):
            self._navigation.note_manual_presentation()
            self._navigation_generation += 1
        self.notify(self._navigation.statusText)
        return True

    def _on_custom_command(self, command: dict) -> bool:
        """Execute one enabled custom phrase through the existing actions."""

        action = str((command or {}).get("action") or "")
        if action in ("next_verse", "previous_verse"):
            generation = (command or {}).get("navigationGeneration")
            if generation is not None:
                try:
                    stale = int(generation) != int(self._navigation_generation)
                except (TypeError, ValueError):
                    stale = True
                if stale:
                    self._last_navigation_rejection = (
                        "stale custom navigation: manual navigation advanced "
                        "the authoritative generation"
                    )
                    return False
        if action == "switch_translation":
            translation = str((command or {}).get("translation") or "").lower()
            installed = {str(row.get("value"))
                         for row in self._workspace.bibleTranslationOptions}
            if translation not in installed:
                self.notify(f"{translation.upper()} is not installed. "
                            "Open Settings → Language to install an authorised translation.")
                return True
            self._on_translation_command({
                "translation": translation,
                "requested": translation,
                "installed": True,
            })
            return True
        if action == "next_slide":
            if not self._slide_deck.nextSlide():
                return False
            self.notify("Next slide")
            return True
        if action == "previous_slide":
            if not self._slide_deck.previousSlide():
                return False
            self.notify("Previous slide")
            return True
        handlers = {
            "next_verse": self._navigation.nextVerse,
            "previous_verse": self._navigation.previousVerse,
        }
        handler = handlers.get(action)
        if handler is None or not handler():
            return False
        self._navigation_generation += 1
        asr = getattr(self, "_asr", None)
        if asr is not None:
            asr.invalidateReferenceContext(f"custom navigation {action}")
        self.notify(self._navigation.statusText)
        return True

    def _on_follow_activity(self, event: dict) -> bool:
        """One final spoken segment advances reading-follow at most once.

        A local miss is not a global search.  Recovery runs only after the
        chapter engine reports sustained failure, and any recovered row must
        still pass the existing retrieval evidence and the Follow generation
        boundary before it can replace the display.
        """

        payload = dict(event or {})
        changed = self._navigation.followActivity(payload)
        if changed:
            return True
        # Stable partials are exploratory evidence.  They must never trigger a
        # Bible-wide recovery search; recovery remains a final-utterance rule.
        if not payload.get("final") and str(payload.get("kind") or "") != "final":
            return False
        return self._navigation.try_recovery(str(payload.get("text") or ""))

    # -------------------------------------------------------------- feedback

    @Property(bool, notify=environmentChanged)
    def feedbackConfigured(self) -> bool:
        return bool(self._feedback_repository)

    @Property(str, notify=environmentChanged)
    def feedbackRepository(self) -> str:
        return self._feedback_repository

    @Slot(str, str, str, bool, result=bool)
    def openFeedback(self, kind: str, title: str, body: str,
                     include_diagnostics: bool = False) -> bool:
        """Open a prefilled GitHub issue page; never submits on the operator's behalf."""

        if not self._feedback_repository:
            self.notify("Feedback destination not configured. Set LVX_GITHUB_REPOSITORY "
                        "or feedback.json → repository; nothing was opened.")
            return False
        if not str(body or "").strip():
            self.notify("Write your feedback before opening GitHub")
            return False
        message = str(body).strip()
        if include_diagnostics:
            message += "\n\n" + feedback.diagnostics(
                __version__, bool(self._asr.available), self._asr.phase,
                self.environment)
        url = feedback.issue_url(self._feedback_repository, kind, title, message)
        if not url:
            self.notify("The feedback destination is not a valid GitHub repository")
            return False
        opened = desktop.open_external(url)
        self.notify("Opened a prefilled GitHub issue for review; it has not been submitted."
                    if opened else "Could not open the browser. Your feedback was not submitted.")
        return opened

    @Slot(str, result=bool)
    def searchScriptures(self, text: str, request_id: int | None = None) -> bool:
        """Submit the Scriptures search field to the retrieval engine.

        ``request_id`` is available to a future ASR caller that needs to share
        one utterance context across transcript revisions; QML omits it.
        """

        found = self._workspace.runRetrieval(text, request_id=request_id)
        if found:
            self.notify(f"{self._workspace.retrievalSummary}")
        else:
            reason = self._workspace.retrievalReason
            self.notify(reason if reason and reason != "no-match" else "No Scripture found")
        return found

    @Slot()
    def nextVerse(self) -> None:
        """Step to the next corpus verse; there is no sample playlist."""

        self._run_manual_navigation("next_verse", self._navigation.nextVerse)

    @Slot()
    def previousVerse(self) -> None:
        self._run_manual_navigation("previous_verse",
                                    self._navigation.previousVerse)

    @Slot()
    def nextChapter(self) -> None:
        self._run_manual_navigation("next_chapter",
                                    self._navigation.nextChapter)

    @Slot()
    def previousChapter(self) -> None:
        self._run_manual_navigation("previous_chapter",
                                    self._navigation.previousChapter)

    @Slot()
    def goBackVerse(self) -> None:
        self._run_manual_navigation("go_back", self._navigation.goBack)

    @Slot()
    def startReadingFollow(self) -> None:
        self._navigation.startFollow()
        self.notify(self._navigation.statusText)

    @Slot()
    def pauseReadingFollow(self) -> None:
        self._navigation.pauseFollow()
        self.notify(self._navigation.statusText)

    @Slot()
    def resumeReadingFollow(self) -> None:
        self._navigation.resumeFollow()
        self.notify(self._navigation.statusText)

    @Slot()
    def stopReadingFollow(self) -> None:
        self._navigation.stopFollow()
        self.notify(self._navigation.statusText)

    @Slot()
    def goLive(self) -> None:
        if not self._outputs.openChannels and self._output.mode == MODE_NONE:
            self._output.startSelected()

        # Going Live restores delivery only. It never presents a passage of its
        # own: with nothing selected the outputs stay on the empty state.
        self._timed("go_live", self._presentation.restoreAll)

    @Slot()
    def blackAll(self) -> None:
        # Black is not a semantic update: no pending candidate may appear later.
        self._cancel_semantic_hold()
        self._timed("blackout", self._presentation.blackAll)

    @Slot()
    def clearAll(self) -> None:
        # Clear invalidates pending passive content; it never resets the Bible
        # browser selection (that state lives in the workspace).
        self._cancel_semantic_hold()
        self._timed("clear", self._presentation.clearAll)

    @Slot()
    def restoreAll(self) -> None:
        self._timed("restore", self._presentation.restoreAll)

    @Slot(str)
    def clearChannel(self, channel_id: str) -> None:
        self._timed("clear_channel", lambda: self._presentation.clearChannel(channel_id))

    @Slot(str)
    def blackChannel(self, channel_id: str) -> None:
        self._timed("black_channel", lambda: self._presentation.blackChannel(channel_id))

    @Slot(str)
    def restoreChannel(self, channel_id: str) -> None:
        self._timed("restore_channel", lambda: self._presentation.restoreChannel(channel_id))

    # ------------------------------------------------------------- outputs

    @Slot(str)
    def toggleOutput(self, channel_id: str) -> None:
        self._outputs.toggleOutput(channel_id)

    @Slot(str)
    def openOutput(self, channel_id: str) -> None:
        self._outputs.openOutput(channel_id, True)

    @Slot(str)
    def closeOutput(self, channel_id: str) -> None:
        self._outputs.closeOutput(channel_id)

    @Slot()
    def openOutputs(self) -> None:
        """Open the one configured display output (VSL Direct by default)."""

        self._output.activate(self._output_config.mode if self._output_config.mode != "none" else "direct")

    @Slot()
    def closeOutputs(self) -> None:
        self._outputs.closeAll()

    @Slot(str, int)
    def assignScreen(self, channel_id: str, screen_index: int) -> None:
        self._outputs.assignScreen(channel_id, screen_index)

    @Slot(str)
    def toggleFullScreen(self, channel_id: str) -> None:
        self._outputs.toggleFullScreen(channel_id)

    @Slot()
    def refreshScreens(self) -> None:
        self._outputs.refreshScreens()

    @Slot()
    def exitFullScreens(self) -> None:
        for state in self._outputs.views:
            if state.fullScreen:
                self._outputs.setFullScreen(state.channelId, False)

    @Slot(result=str)
    def environmentInfo(self) -> str:
        import PySide6

        screens = enumerate_screens()
        window = next(iter(self._views()), None)
        renderer = "not started"
        if window is not None:
            try:
                api = window.rendererInterface().graphicsApi()
                renderer = getattr(api, "name", str(api))
            except (AttributeError, RuntimeError):
                renderer = "unknown"
        screen_text = ", ".join(f"{s.name} {s.width}×{s.height}@{s.device_pixel_ratio}" for s in screens)
        return (
            f"Qt {qVersion()} · PySide6 {PySide6.__version__} · platform {QGuiApplication.platformName()} · "
            f"renderer {renderer} · {len(self._fonts.families)} font families · screens: {screen_text or 'none'}"
        )

    def _views(self):
        for state in self._outputs.views:
            view = self._outputs.view(state.channelId)
            if view is not None:
                yield view

    # ---------------------------------------------------------------- view

    @Slot(str)
    def setFeature(self, feature: str) -> None:
        self._ui.setFeature(feature)

    def _prepare_shutdown(self) -> None:
        """GUI-thread part of shutdown: refuse new work, cancel the model load."""

        self._startup.stop()
        # Persist the designer's pending palette and the selected theme before
        # the (possibly slow) worker teardown starts.
        self._themes.flush()
        self._asr.prepare_shutdown()
        self._navigation.shutdownFollow()

    @Slot()
    def requestShutdown(self) -> None:
        """Close path: stop every VSL-owned worker, then quit Qt."""

        self._shutdown.begin()

    @Slot()
    def on_about_to_quit(self) -> None:
        """Qt is exiting (window close, App.quit() or application.quit()).

        Wait for the ordered teardown so no worker outlives the application,
        then persist the window palette exactly once.
        """

        self._cancel_semantic_hold()
        self._shutdown.complete(30.0)
        self._themes.flush()
        self._appearance.flush()
        if self._startup_screen is not None:
            self._startup_screen.flush()

    @Slot()
    def quit(self) -> None:
        # Stop the microphone, the WebSocket and only a runtime this app owns,
        # then the outputs. The reused-server contract is unchanged.
        self.requestShutdown()

    # -------------------------------------------------------------- helpers

    def _resolve_asset(self, path: str) -> str:
        if not path:
            return ""
        if path.startswith("file:"):
            return path
        candidate = Path(path)
        if not candidate.is_absolute():
            candidate = self.assets_dir / path
        return candidate.as_uri() if candidate.exists() else ""
