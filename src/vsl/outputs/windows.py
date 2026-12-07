"""Independent output windows.

Each logical output (presentation, HDMI) is its own native ``QQuickView``. The
views are created and owned by Python so VSL can move them between screens,
enter and leave full-screen, resize them for layout tests and time their render
milestones. Both views bind to the same presentation and theme
objects, so synchronization is a property of the data model, not a message
protocol.
"""

from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import Property, QEvent, QObject, QSize, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtQuick import QQuickView

from ..displays.screens import ScreenInfo, enumerate_screens, screen_options, screens_as_dicts
from ..presentation.state import OutputChannel, PresentationService
from ..services.latency import LatencyRecorder


class _OutputQuickView(QQuickView):
    """QQuickView that reports a window-manager close before it is destroyed."""

    def __init__(self, on_close=None) -> None:
        super().__init__()
        self._on_close = on_close

    def event(self, event):
        if event.type() == QEvent.Type.Close and self._on_close is not None:
            callback, self._on_close = self._on_close, None
            # Never re-enter QML from inside the close event; report it after
            # the event has been handled.
            QTimer.singleShot(0, callback)
        return super().event(event)


class OutputViewState(QObject):
    """Reactive open/screen/full-screen state for one output window."""

    openChanged = Signal()
    fullScreenChanged = Signal()
    screenChanged = Signal()
    sizeChanged = Signal()

    def __init__(self, channel: OutputChannel, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._channel = channel
        self._open = False
        self._full_screen = False
        self._screen_index = 0
        self._width = 1280
        self._height = 720

    @Property(str, constant=True)
    def channelId(self) -> str:
        return self._channel.channelId

    @Property(str, constant=True)
    def label(self) -> str:
        return self._channel.label

    @Property(bool, notify=openChanged)
    def open(self) -> bool:
        return self._open

    def _set_open(self, value: bool) -> None:
        if value != self._open:
            self._open = value
            self.openChanged.emit()

    @Property(bool, notify=fullScreenChanged)
    def fullScreen(self) -> bool:
        return self._full_screen

    def _set_full_screen(self, value: bool) -> None:
        if value != self._full_screen:
            self._full_screen = value
            self.fullScreenChanged.emit()

    @Property(int, notify=screenChanged)
    def screenIndex(self) -> int:
        return self._screen_index

    def _set_screen(self, index: int) -> None:
        if index != self._screen_index:
            self._screen_index = index
            self.screenChanged.emit()

    @Property(int, notify=sizeChanged)
    def width(self) -> int:
        return self._width

    @Property(int, notify=sizeChanged)
    def height(self) -> int:
        return self._height

    @Property(str, notify=sizeChanged)
    def sizeLabel(self) -> str:
        return f"{self._width}×{self._height}"

    def _set_size(self, width: int, height: int) -> None:
        if (width, height) != (self._width, self._height):
            self._width, self._height = width, height
            self.sizeChanged.emit()


class OutputWindowController(QObject):
    """Creates, places and closes the output windows."""

    changed = Signal()
    screensChanged = Signal()
    messageChanged = Signal()

    def __init__(
        self,
        qml_dir: Path,
        context: dict[str, QObject],
        presentation: PresentationService,
        recorder: LatencyRecorder,
        parent: QObject | None = None,
        *,
        diagnostics=None,
    ) -> None:
        super().__init__(parent)
        self._qml_dir = Path(qml_dir)
        self._context = context
        self._presentation = presentation
        self._recorder = recorder
        self._diagnostics = diagnostics
        self._views: dict[str, QQuickView] = {}
        self._states: dict[str, OutputViewState] = {}
        # A Qt frameSwapped signal can run at display refresh rate.  Recording
        # every swap would evict every other diagnostic event from the bounded
        # trace, so one sampled event per second carries the count.
        self._frame_samples: dict[str, tuple[int, int]] = {}
        self._sizes: dict[str, tuple[int, int]] = {
            "presentation": (1280, 720),
            "hdmi": (1280, 720),
        }
        self._offsets: dict[str, tuple[int, int]] = {
            "presentation": (48, 48),
            "hdmi": (120, 120),
        }
        self._message = ""
        for channel in presentation.channels:
            self._states[channel.channelId] = OutputViewState(channel, self)
        application = QGuiApplication.instance()
        if application is not None:
            application.screenAdded.connect(lambda _screen: self._refresh_screens())
            application.screenRemoved.connect(lambda _screen: self._refresh_screens())

    # ------------------------------------------------------------------ state

    @Property(list, constant=True)
    def views(self) -> list[OutputViewState]:
        return list(self._states.values())

    @Property(list, notify=screensChanged)
    def screens(self) -> list[dict]:
        return screens_as_dicts(self._screens())

    @Property(list, notify=screensChanged)
    def screenOptions(self) -> list[dict]:
        return screen_options(self._screens())

    def _screens(self) -> list[ScreenInfo]:
        return enumerate_screens()

    def _refresh_screens(self) -> None:
        self.screensChanged.emit()

    def state(self, channel_id: str) -> OutputViewState | None:
        return self._states.get(channel_id)

    @Slot(str, result=QObject)
    def viewState(self, channel_id: str):
        return self._states.get(channel_id)

    @Property(str, notify=messageChanged)
    def message(self) -> str:
        return self._message

    def _set_message(self, text: str) -> None:
        if text != self._message:
            self._message = text
            self.messageChanged.emit()

    @Property(list, notify=changed)
    def openChannels(self) -> list[str]:
        return [channel_id for channel_id, view in self._views.items() if view.isVisible()]

    def view(self, channel_id: str) -> QQuickView | None:
        return self._views.get(channel_id)

    @Property(int, notify=changed)
    def openCount(self) -> int:
        return len(self.openChannels)

    # --------------------------------------------------------------- lifecycle

    def window_size(self, width: int, height: int, screen_index: int = -1) -> tuple[int, int]:
        """Fit a canvas on a display without exceeding its usable area."""

        screens = QGuiApplication.screens()
        if not screens:
            return max(320, int(width)), max(180, int(height))
        index = max(0, min(screen_index, len(screens) - 1)) if screen_index >= 0 else 0
        screen = screens[index]
        geometry = screen.availableGeometry()
        scale = min(
            (geometry.width() * 0.86) / max(1, width),
            (geometry.height() * 0.86) / max(1, height),
            1.0,
        )
        return max(320, round(width * scale)), max(180, round(height * scale))

    @Slot(str, result=bool)
    def openOutput(
        self,
        channel_id: str,
        windowed: bool = True,
        screen_index: int = -1,
        width: int = 0,
        height: int = 0,
    ) -> bool:
        channel = self._presentation.channel(channel_id)
        state = self._states.get(channel_id)
        if channel is None or state is None:
            return False
        if width > 0 and height > 0:
            self._sizes[channel_id] = (int(width), int(height))
        existing = self._views.get(channel_id)
        if existing is not None:
            existing.show()
            existing.raise_()
            state._set_open(True)
            self.changed.emit()
            return True

        view = _OutputQuickView(lambda cid=channel_id: self._handle_closed(cid))
        view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
        view.setColor(QColor("#000000"))
        view.setTitle(f"LVX · {channel.label}")
        root_context = view.rootContext()
        for name, value in self._context.items():
            root_context.setContextProperty(name, value)
        root_context.setContextProperty("channel", channel)
        source = self._qml_dir / "outputs" / "OutputWindow.qml"
        view.setSource(QUrl.fromLocalFile(str(source)))
        if view.status() == QQuickView.Status.Error:
            details = "; ".join(error.toString() for error in view.errors())
            self._set_message(f"Could not open {channel.label}: {details}")
            view.deleteLater()
            return False

        self._recorder.attach_view(view, channel_id)
        self._frame_samples[channel_id] = (0, 0)
        if self._diagnostics is not None:
            view.frameSwapped.connect(
                lambda cid=channel_id: self._diagnostic_frame(cid))
        self._views[channel_id] = view

        target_screen = screen_index if screen_index >= 0 else (1 if channel_id == "hdmi" else 0)
        self._place(view, channel_id, target_screen, windowed)
        state._set_open(True)
        self.changed.emit()
        return True

    def _place(self, view: QQuickView, channel_id: str, screen_index: int, windowed: bool) -> None:
        screens = QGuiApplication.screens()
        index = max(0, min(screen_index, len(screens) - 1)) if screens else 0
        screen = screens[index] if screens else None
        state = self._states[channel_id]
        if screen is not None:
            view.setScreen(screen)
        state._set_screen(index)
        width, height = self._sizes.get(channel_id, (1280, 720))
        if windowed:
            offset_x, offset_y = self._offsets.get(channel_id, (48, 48))
            x = (screen.geometry().x() if screen else 0) + offset_x
            y = (screen.geometry().y() if screen else 0) + offset_y
            fit = self.window_size(width, height, index)
            view.setGeometry(x, y, *fit)
            view.show()
            state._set_full_screen(False)
        else:
            view.showFullScreen()
            state._set_full_screen(True)
        state._set_size(view.width(), view.height())

    def _handle_closed(self, channel_id: str) -> None:
        state = self._states.get(channel_id)
        if state is not None:
            state._set_open(False)
        self.changed.emit()

    def _diagnostic_frame(self, channel_id: str) -> None:
        """Record a sampled Qt frame-swap milestone, never physical scanout.

        The first swap is recorded immediately; subsequent swaps are aggregated
        into one event per second with ``swapsInWindow`` and ``swapCount``.  A
        60 Hz output therefore contributes roughly 60 records per minute, not
        3,600, and cannot crowd out ASR/navigation evidence in the ring.
        """

        service = self._diagnostics
        if service is None:
            return
        try:
            count, last_ns = self._frame_samples.get(channel_id, (0, 0))
            count += 1
            now_ns = time.perf_counter_ns()
            self._frame_samples[channel_id] = (count, last_ns)
            if last_ns and now_ns - last_ns < 1_000_000_000:
                return
            event = ("hdmi_frame_submitted" if channel_id == "hdmi"
                     else "renderer_frame_submitted")
            service.record(
                event, at_ns=now_ns, channel=channel_id,
                frameRate="Qt frameSwapped (sampled 1 Hz)",
                swapCount=count, swapsInWindow=count,
                sampleWindowMs=round((now_ns - (last_ns or now_ns)) / 1e6, 3),
                sampled=True,
            )
            self._frame_samples[channel_id] = (0, now_ns)
        except Exception:  # noqa: BLE001 - diagnostics must not affect rendering
            pass

    @Slot(str)
    def closeOutput(self, channel_id: str) -> None:
        view = self._views.pop(channel_id, None)
        state = self._states.get(channel_id)
        if state is not None:
            state._set_open(False)
        if view is not None:
            view.close()
            view.deleteLater()
        self.changed.emit()

    @Slot()
    def closeAll(self) -> None:
        for channel_id in list(self._views):
            self.closeOutput(channel_id)

    @Slot(str)
    def toggleOutput(self, channel_id: str) -> None:
        if channel_id in self._views:
            self.closeOutput(channel_id)
        else:
            self.openOutput(channel_id, True)

    @Slot(result=bool)
    def openDefaultOutputs(self) -> bool:
        ok = self.openOutput("presentation", True, 0)
        ok = self.openOutput("hdmi", True, 1) and ok
        return ok

    # -------------------------------------------------------------- placement

    @Slot(str, int)
    def assignScreen(self, channel_id: str, screen_index: int) -> None:
        view = self._views.get(channel_id)
        screens = QGuiApplication.screens()
        if not screens:
            return
        index = max(0, min(screen_index, len(screens) - 1))
        state = self._states.get(channel_id)
        if state is not None:
            state._set_screen(index)
        if view is None:
            return
        view.setScreen(screens[index])
        if state is not None and state.fullScreen:
            # Recreate full-screen geometry on the new screen.
            view.showNormal()
            view.setScreen(screens[index])
            view.showFullScreen()
        else:
            screen = screens[index]
            offset_x, offset_y = self._offsets.get(channel_id, (48, 48))
            width, height = self._sizes.get(channel_id, (1280, 720))
            fit = self.window_size(width, height, index)
            view.setGeometry(
                screen.geometry().x() + offset_x,
                screen.geometry().y() + offset_y,
                *fit,
            )
        self.changed.emit()

    @Slot(str, bool)
    def setFullScreen(self, channel_id: str, enabled: bool) -> None:
        view = self._views.get(channel_id)
        state = self._states.get(channel_id)
        if view is None or state is None:
            return
        if enabled:
            view.showFullScreen()
            state._set_full_screen(True)
        else:
            view.showNormal()
            state._set_full_screen(False)
        state._set_size(view.width(), view.height())
        self.changed.emit()

    @Slot(str)
    def toggleFullScreen(self, channel_id: str) -> None:
        state = self._states.get(channel_id)
        if state is not None:
            self.setFullScreen(channel_id, not state.fullScreen)

    @Slot(str, int, int)
    def resizeWindow(self, channel_id: str, width: int, height: int) -> None:
        view = self._views.get(channel_id)
        state = self._states.get(channel_id)
        if view is None or state is None:
            return
        if state.fullScreen:
            view.showNormal()
            state._set_full_screen(False)
        size = QSize(max(240, int(width)), max(200, int(height)))
        self._sizes[channel_id] = (size.width(), size.height())
        view.resize(size)
        state._set_size(size.width(), size.height())
        self.changed.emit()

    @Slot()
    def refreshScreens(self) -> None:
        self._refresh_screens()
