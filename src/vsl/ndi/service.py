"""The QML-facing NDI output.

This is the only piece the operator sees. It owns the pacing timer that decides
*when* a frame is worth grabbing (a verse, theme, blackout or resize — plus a
one-second keepalive so a static slide stays alive), hands the frame to the
sender thread, and reports the sender's own counters. Nothing here invents a
frame count or an fps: those are read from the worker.
"""

from __future__ import annotations

import time

from PySide6.QtCore import Property, QObject, Qt, QTimer, Signal, Slot

from .sender import (
    DEFAULT_SOURCE_NAME,
    STATE_ERROR,
    STATE_RECONNECTING,
    STATE_SENDING,
    STATE_STARTING,
    STATE_STOPPED,
    NdiSender,
    probe_availability,
    sanitize_source_name,
)
from ..outputs.canvas import CanvasFrameSource
from .source import FrameSource

#: Pacing window, not a frame clock. Frames are only grabbed when something
#: changed (plus the keepalive), so a short window only shortens how long a
#: presentation change can wait before it is picked up — 16 ms keeps
#: present-to-submission well inside the 100 ms software target.
PUMP_MS = 16
POLL_MS = 250
SETTLE_MS = 320  # one extra frame so async assets (images, fonts) land
#: A grab that never reports back, or a render that has not succeeded recently,
#: means the pipeline is stale. Stop the keepalive so NDI cannot keep resending
#: the last frame while claiming to be healthy.
FRESHNESS_NS = 2_500_000_000

#: Every theme property that changes what the output looks like.
_THEME_SIGNALS = (
    "backgroundColorChanged",
    "backgroundColor2Changed",
    "backgroundTypeChanged",
    "backgroundAngleChanged",
    "backgroundImageChanged",
    "overlayColorChanged",
    "overlayOpacityChanged",
    "fontFamilyChanged",
    "fontSizeChanged",
    "fontWeightChanged",
    "textColorChanged",
    "textAlignmentChanged",
    "lineSpacingChanged",
    "letterSpacingChanged",
    "textCaseChanged",
    "refFamilyChanged",
    "refSizeChanged",
    "refWeightChanged",
    "refColorChanged",
    "refPositionChanged",
    "refGapChanged",
    "contentWidthChanged",
    "textAreaHeightChanged",
    "verticalAlignChanged",
    "shadowEnabledChanged",
    "shadowOffsetXChanged",
    "shadowOffsetYChanged",
    "shadowColorChanged",
    "shadowOpacityChanged",
)

_STATE_TEXT = {
    STATE_STOPPED: "Stopped",
    STATE_STARTING: "Starting…",
    STATE_SENDING: "Sending",
    STATE_RECONNECTING: "Reconnecting",
    STATE_ERROR: "Error",
}


def quick_availability() -> tuple[bool, str]:
    """Cheap check used at startup: is the binding importable at all?"""

    try:
        import NDIlib  # noqa: F401
    except Exception:  # noqa: BLE001 - absence is expected without the extra
        return False, (
            "ndi-python is not installed. Install the optional extra: "
            "pip install 'vsl-native[ndi]', then the NDI runtime."
        )
    return True, ""


class NdiOutput(QObject):
    """NDI as a first-class output: start/stop, state, counters, source name."""

    changed = Signal()

    def __init__(
        self,
        app,
        parent: QObject | None = None,
        *,
        source: FrameSource | None = None,
        sender: NdiSender | None = None,
        availability: tuple[bool, str] | None = None,
        ensure_output=None,
        diagnostics=None,
    ) -> None:
        super().__init__(parent)
        self._app = app
        self._diagnostics = diagnostics
        self._last_diag_state = ""
        self._presentation = app.presentation
        self._outputs = app.outputs
        self._themes = app.themes
        self._channel_id = "presentation"

        self._source = source or CanvasFrameSource(
            self._canvas_item,
            resolution_provider=self._canvas_resolution,
            revision_provider=lambda: self._presentation.revision,
        )
        self._sender = sender
        self._ensure_output = ensure_output or self._canvas_ready
        self._grab_pending = False
        self._grab_requested_ns = 0
        self._available, self._availability = availability if availability is not None else quick_availability()
        self._name = DEFAULT_SOURCE_NAME

        self._state = STATE_STOPPED
        self._error = ""
        self._source_ok = True
        self._render_error = ""
        self._last_rendered_ns = 0
        self._dirty = False
        # A real change (verse, theme, output, start) earns one settle frame;
        # the settle and keepalive grabs do not, or each would schedule the next.
        self._change_pending = False
        self._grab_for_change = False
        self._last_push = -1e9
        self._keepalive = 1.0
        self._frames = 0
        self._dropped = 0
        self._fps = 0.0
        self._width = 0
        self._height = 0
        self._submit_ms = 0.0
        self._grab_ms = 0.0
        self._present_to_submit_ms = -1.0
        self._capture_to_submit_ms = -1.0
        self._action_ns = 0
        self._action_times: dict[int, int] = {}
        self._seen_submit_ns = 0
        self._signature: tuple = ()

        self._pump = QTimer(self)
        self._pump.setTimerType(Qt.TimerType.PreciseTimer)
        self._pump.setInterval(PUMP_MS)
        self._pump.timeout.connect(self._tick)

        self._poll = QTimer(self)
        self._poll.setInterval(POLL_MS)
        self._poll.timeout.connect(self._sync_stats)

        self._settle = QTimer(self)
        self._settle.setSingleShot(True)
        self._settle.setInterval(SETTLE_MS)
        self._settle.timeout.connect(self._settle_due)

        # Everything that changes the shared composition dirties the frame.
        self._presentation.verseChanged.connect(self._on_presented)
        self._presentation.statusChanged.connect(self.markDirty)
        self._themes.activeChanged.connect(self.markDirty)
        self._outputs.changed.connect(self.markDirty)
        self._connect_theme(self._themes.activeTheme)

    # ------------------------------------------------------------- properties

    @Property(QObject, constant=True)
    def app(self):
        return self._app

    @Property(bool, notify=changed)
    def available(self) -> bool:
        return self._available

    @Property(str, notify=changed)
    def availabilityNote(self) -> str:
        return self._availability

    @Property(bool, notify=changed)
    def running(self) -> bool:
        return self._state in (STATE_STARTING, STATE_SENDING, STATE_RECONNECTING)

    @Property(str, notify=changed)
    def state(self) -> str:
        return self._state

    @Property(str, notify=changed)
    def stateText(self) -> str:
        return _STATE_TEXT.get(self._state, self._state)

    @Property(str, notify=changed)
    def sourceName(self) -> str:
        return self._name

    @Property(int, notify=changed)
    def frames(self) -> int:
        # Read the worker's counter directly so the UI and measurements never
        # lag a quarter-second behind what was actually sent.
        sender = self._sender
        if sender is not None and sender.running:
            return sender.stats().frames_submitted
        return self._frames

    @Property(int, notify=changed)
    def dropped(self) -> int:
        return self._dropped

    @Property(float, notify=changed)
    def fps(self) -> float:
        return self._fps

    @Property(str, notify=changed)
    def resolution(self) -> str:
        return f"{self._width}×{self._height}" if self._width and self._height else "—"

    @Property(str, constant=True)
    def frameRateText(self) -> str:
        return "29.97 fps"

    @Property(float, notify=changed)
    def submitMs(self) -> float:
        return self._submit_ms

    @Property(float, notify=changed)
    def grabMs(self) -> float:
        return self._grab_ms

    @Property(float, notify=changed)
    def presentToSubmitMs(self) -> float:
        return self._present_to_submit_ms

    @Property(float, notify=changed)
    def captureToSubmitMs(self) -> float:
        return self._capture_to_submit_ms

    @Property(str, notify=changed)
    def lastError(self) -> str:
        return self._error

    @Property(bool, notify=changed)
    def sourceOk(self) -> bool:
        return self._source_ok

    @Property(float, notify=changed)
    def renderFrameAgeMs(self) -> float:
        if self._last_rendered_ns <= 0:
            return -1.0
        return (time.perf_counter_ns() - self._last_rendered_ns) / 1e6

    @Property(str, notify=changed)
    def renderError(self) -> str:
        return self._render_error

    @Property(float, notify=changed)
    def submitFrameAgeMs(self) -> float:
        sender = self._sender
        if sender is None:
            return -1.0
        stats = sender.stats()
        if stats.last_submit_ns <= 0:
            return -1.0
        return (time.perf_counter_ns() - stats.last_submit_ns) / 1e6

    @Property(str, constant=True)
    def channelLabel(self) -> str:
        return "Program output"

    def set_image_provider(self, provider) -> None:
        """Attach the render host's synchronous window grab for NDI frames."""

        setter = getattr(self._source, "set_image_provider", None)
        if setter is not None:
            setter(provider)

    # ------------------------------------------------------------------ slots

    @Slot(result=bool)
    def start(self) -> bool:
        if self.running:
            return True
        ok, note = probe_availability()
        self._available, self._availability = ok, note
        if not ok:
            self._fail(note)
            return False
        # NDI renders its own fixed-size canvas: it must not open a window.
        if not self._ensure_output():
            self._fail("The broadcast canvas is not available. Restart LVX and try again.")
            return False
        self._grab_pending = False
        self._grab_requested_ns = 0
        # Do not carry the previous session's last successful grab into this
        # one: its age would fail the freshness guard on the first tick.
        begin_session = getattr(self._source, "begin_session", None)
        if begin_session is not None:
            begin_session()
        if self._sender is None:
            self._sender = NdiSender(diagnostics=self._diagnostics)
        _set_keepalive = getattr(self._sender, "set_keepalive_enabled", None)
        if _set_keepalive is not None:
            _set_keepalive(True)
        started_ns = time.perf_counter_ns()
        self._sender.start(self._name)
        startup_ms = (time.perf_counter_ns() - started_ns) / 1e6
        stats = self._sender.stats()
        if stats.error:
            self._diag(
                "ndi_sender_status_changed", state="error",
                error=str(stats.error), startupMs=round(startup_ms, 3),
                sourceName=self._name,
            )
            self._fail(stats.error)
            return False
        self._state = STATE_SENDING
        self._error = ""
        self._source_ok = True
        self._dirty = True
        self._change_pending = True
        self._last_push = -1e9
        self._pump.start()
        self._poll.start()
        self._diag(
            "ndi_sender_status_changed", state=str(self._state),
            sourceName=self._name, startupMs=round(startup_ms, 3),
            frameRate="29.97",
        )
        self._last_diag_state = str(self._state)
        self._publish()
        return True

    @Slot()
    def stop(self) -> None:
        started_ns = time.perf_counter_ns()
        self._pump.stop()
        self._poll.stop()
        self._settle.stop()
        self._grab_pending = False
        self._grab_requested_ns = 0
        if self._sender is not None:
            self._sender.stop()
        self._state = STATE_STOPPED
        self._error = ""
        self._fps = 0.0
        self._diag(
            "ndi_sender_status_changed", state=STATE_STOPPED,
            shutdownMs=round((time.perf_counter_ns() - started_ns) / 1e6, 3),
            framesSubmitted=self._frames,
        )
        self._last_diag_state = STATE_STOPPED
        self._publish()

    @Slot(result=bool)
    def toggle(self) -> bool:
        if self.running:
            self.stop()
            return False
        return self.start()

    @Slot(str, result=bool)
    def setSourceName(self, name: str) -> bool:
        cleaned = sanitize_source_name(name)
        if cleaned == self._name:
            if self._sender is not None and not self.running:
                self._name = cleaned
            return True
        was_running = self.running
        self._name = cleaned
        if was_running:
            # NDI cannot rename a live sender: recreate it. Presentation state is
            # untouched, so the new sender publishes the current verse at once.
            self.stop()
            return self.start()
        self._publish()
        return True

    @Slot()
    def markDirty(self) -> None:
        self._dirty = True
        self._change_pending = True

    def _settle_due(self) -> None:
        """Grab the settle frame. It is not a change, so it schedules no other."""

        self._dirty = True

    @Slot()
    def shutdown(self) -> None:
        self.stop()

    # --------------------------------------------------------------- internals

    def _canvas_item(self):
        """The shared broadcast canvas hosted by the independent render window."""

        manager = getattr(self._app, "output", None)
        return manager.canvas_item() if manager is not None else None

    def _canvas_resolution(self) -> tuple[int, int]:
        manager = getattr(self._app, "output", None)
        if manager is None:
            return 1920, 1080
        return int(manager.width), int(manager.height)

    def _canvas_ready(self) -> bool:
        available = getattr(self._source, "available", None)
        if available is None:
            return True
        return bool(available())

    def _fail(self, message: str) -> None:
        self._state = STATE_ERROR
        self._error = message
        self._pump.stop()
        self._poll.stop()
        if self._sender is not None:
            self._sender.stop()
        self._publish()

    def _connect_theme(self, theme) -> None:
        if theme is None:
            return
        for name in _THEME_SIGNALS:
            signal = getattr(theme, name, None)
            if signal is None:
                continue
            try:
                signal.connect(self.markDirty)
            except (RuntimeError, TypeError):
                pass

    def _on_presented(self) -> None:
        revision = int(self._presentation.revision)
        self._action_ns = time.perf_counter_ns()
        self._action_times[revision] = self._action_ns
        # Only the newest presentations can still be in flight; the rest were
        # superseded by the latest-frame policy.
        while len(self._action_times) > 32:
            self._action_times.pop(next(iter(self._action_times)))
        self.markDirty()

    def _tick(self) -> None:
        sender = self._sender
        if sender is None or not sender.running:
            return
        now = time.perf_counter()
        if not self._dirty and (now - self._last_push) < self._keepalive:
            return
        # Frame-freshness guard: a pipeline that stopped reporting is not
        # healthy even if the last frame is still sitting in the sender.
        source = self._source
        now_ns = time.perf_counter_ns()
        last_successful = getattr(source, "last_successful_ns", 0)
        if self._source_ok and last_successful and (now_ns - last_successful) > FRESHNESS_NS:
            self._mark_source_lost()
        # The canvas source renders asynchronously; its callback pushes the
        # frame. A synchronous source (fixtures, older sources) is unchanged.
        request = getattr(self._source, "request", None)
        if request is not None:
            if self._grab_pending:
                # A grab can be lost with the render window (driver reset, window
                # destruction). Treat it as a stale source instead of waiting
                # forever and letting the sender's keepalive look healthy.
                if (now_ns - self._grab_requested_ns) > FRESHNESS_NS:
                    self._grab_pending = False
                    self._mark_source_lost()
                return
            self._dirty = False
            self._grab_pending = True
            self._grab_requested_ns = now_ns
            self._grab_for_change, self._change_pending = self._change_pending, False
            if not request(self._deliver_frame):
                self._grab_pending = False
                self._grab_requested_ns = 0
                self._change_pending = self._change_pending or self._grab_for_change
                self._mark_source_lost()
            return
        self._dirty = False
        changed, self._change_pending = self._change_pending, False
        frame = self._source.grab()
        if frame is None:
            self._change_pending = self._change_pending or changed
            self._mark_source_lost()
            return
        self._grab_ms = getattr(self._source, "last_grab_ms", 0.0)
        self._push_frame(sender, frame, changed=changed)

    def _deliver_frame(self, frame) -> None:
        """Callback for the asynchronous canvas grab."""

        self._grab_pending = False
        self._grab_requested_ns = 0
        sender = self._sender
        if sender is None or not sender.running:
            return
        changed = self._grab_for_change
        self._grab_for_change = False
        if frame is None:
            self._change_pending = self._change_pending or changed
            self._mark_source_lost()
            return
        self._grab_ms = getattr(self._source, "last_grab_ms", 0.0)
        self._push_frame(sender, frame, changed=changed)

    def _push_frame(self, sender: NdiSender, frame, *, changed: bool = True) -> None:
        if not self._source_ok:
            self._source_ok = True
            self._state = STATE_SENDING
            self._error = ""
            self._render_error = ""
        self._last_rendered_ns = int(getattr(frame, "grabbed_ns", 0) or time.perf_counter_ns())
        self._last_push = time.perf_counter()
        _set_keepalive = getattr(sender, "set_keepalive_enabled", None)
        if _set_keepalive is not None:
            _set_keepalive(True)
        accepted = sender.push(frame)
        self._diag(
            "ndi_frame_submitted", at_ns=time.perf_counter_ns(),
            frameRevision=int(getattr(frame, "revision", 0) or 0),
            grabbedAtNs=int(getattr(frame, "grabbed_ns", 0) or 0),
            width=int(getattr(frame, "width", 0) or 0),
            height=int(getattr(frame, "height", 0) or 0),
            sourceName=self._name, accepted=bool(accepted),
        )
        self._diag(
            "renderer_frame_submitted", at_ns=time.perf_counter_ns(),
            frameRevision=int(getattr(frame, "revision", 0) or 0),
            grabbedAtNs=int(getattr(frame, "grabbed_ns", 0) or 0),
            width=int(getattr(frame, "width", 0) or 0),
            height=int(getattr(frame, "height", 0) or 0),
            channel="ndi",
        )
        # Assets that load asynchronously (background image, font) repaint just
        # after the change; one settle frame keeps NDI in step with the window.
        # Only a change schedules it, timed from the latest change. A settle or
        # keepalive frame scheduling another would re-grab a static slide about
        # three times a second instead of once.
        if changed:
            self._settle.start()
        self._publish()

    def _mark_source_lost(self) -> None:
        if self._source_ok or self._render_error:
            self._source_ok = False
            self._state = STATE_RECONNECTING
            self._error = "The broadcast canvas is not available."
            self._render_error = getattr(self._source, "last_error", "") or self._error
            if self._sender is not None:
                _set_keepalive = getattr(self._sender, "set_keepalive_enabled", None)
                if _set_keepalive is not None:
                    _set_keepalive(False)
            self._publish()

    def _sync_stats(self) -> None:
        if self._sender is None:
            return
        stats = self._sender.stats()
        self._frames = stats.frames_submitted
        self._dropped = stats.frames_superseded
        self._fps = stats.fps
        self._width = stats.width
        self._height = stats.height
        self._submit_ms = stats.submit_ms_last
        if stats.state == STATE_ERROR:
            self._state = STATE_ERROR
            self._error = stats.error or "The NDI sender reported an error."
        elif self.running and stats.state == STATE_SENDING and self._source_ok:
            self._state = STATE_SENDING
        # Attribute the latency to the revision that was actually submitted: the
        # action time of a superseded frame would inflate the figure.
        if stats.last_submit_ns and stats.last_submit_ns != self._seen_submit_ns:
            self._seen_submit_ns = stats.last_submit_ns
            action_ns = self._action_times.pop(int(stats.last_revision), 0)
            if action_ns and stats.last_submit_ns >= action_ns:
                self._present_to_submit_ms = (stats.last_submit_ns - action_ns) / 1e6
            if stats.last_grabbed_ns and stats.last_submit_ns >= stats.last_grabbed_ns:
                self._capture_to_submit_ms = (stats.last_submit_ns - stats.last_grabbed_ns) / 1e6
        self._publish()

    def _publish(self) -> None:
        signature = (
            self._state,
            self._error,
            self._frames,
            self._dropped,
            round(self._fps, 1),
            self._width,
            self._height,
            round(self._submit_ms, 2),
            round(self._grab_ms, 2),
            round(self._present_to_submit_ms, 1),
            round(self._capture_to_submit_ms, 1),
            self._name,
            self._available,
            self._source_ok,
            self._render_error,
            round(self.renderFrameAgeMs, 1),
            round(self.submitFrameAgeMs, 1),
        )
        if signature != self._signature:
            self._signature = signature
            self.changed.emit()
        state = str(self._state)
        if state != self._last_diag_state:
            self._last_diag_state = state
            self._diag(
                "ndi_sender_status_changed", state=state,
                framesSubmitted=int(self.frames), fps=round(float(self._fps), 3),
                resolution=str(self.resolution), error=str(self._error),
                sourceOk=bool(self._source_ok),
            )

    def _diag(self, event: str, **fields) -> None:
        service = self._diagnostics
        if service is None:
            return
        try:
            service.record(event, **fields)
        except Exception:  # noqa: BLE001 - diagnostics must never block output
            pass
