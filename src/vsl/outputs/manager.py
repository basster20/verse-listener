"""Exclusive output modes: NDI, VSL direct output, HDMI.

There is exactly one active output. The manager is the only place that starts or
stops a backend, and every transition tears the previous one down before the new
one is built. If the new backend fails to start, the manager ends in a safe
``none`` state with the error shown to the operator rather than leaving half an
output running.

Presentation state is never touched here. The backends bind to the shared
``PresentationService``, ``ThemeModel`` and program channel, so switching output
cannot change the verse, the theme, or BLACK / CLEAR / RESTORE.
"""

from __future__ import annotations

from typing import Callable, Protocol

from PySide6.QtCore import Property, QObject, QSize, Signal, Slot
from PySide6.QtGui import QGuiApplication

from ..displays.screens import DisplayManager, ScreenInfo
from ..ndi.service import NdiOutput
from .config import (
    MODE_DIRECT,
    MODE_HDMI,
    MODE_LABELS,
    MODE_NDI,
    MODE_NONE,
    OutputConfiguration,
)
from .canvas import logical_canvas_size

#: The shared channel every output mode renders. BLACK / CLEAR / RESTORE on this
#: channel therefore survive a mode switch.
PROGRAM_CHANNEL = "presentation"

#: Fraction of the display used by a windowed Direct output.
WINDOW_FIT = 0.86


def fit_window(width: int, height: int, screen: ScreenInfo | None) -> tuple[int, int]:
    """A windowed size that fits the canvas on the target display."""

    if screen is None:
        return int(width), int(height)
    available_w = max(320, int(screen.logical_width * WINDOW_FIT))
    available_h = max(180, int(screen.logical_height * WINDOW_FIT))
    scale = min(available_w / width, available_h / height, 1.0)
    return max(320, round(width * scale)), max(180, round(height * scale))


class OutputBackend(Protocol):
    """What the manager needs from a mode backend."""

    mode: str

    def start(self) -> tuple[bool, str]:  # pragma: no cover - protocol
        ...

    def stop(self) -> None:  # pragma: no cover - protocol
        ...

    def resolution_changed(self) -> None:  # pragma: no cover - protocol
        ...


class NdiOutputBackend:
    """NDI as a mode: no window, frames from the fixed-size canvas."""

    mode = MODE_NDI

    def __init__(self, ndi: NdiOutput, config: OutputConfiguration) -> None:
        self._ndi = ndi
        self._config = config

    def start(self) -> tuple[bool, str]:
        self._ndi.setSourceName(self._config.ndiName)
        if self._ndi.start():
            return True, ""
        return False, self._ndi.lastError or "The NDI sender could not start."

    def stop(self) -> None:
        self._ndi.stop()

    def resolution_changed(self) -> None:
        # The canvas changed size; the next grab is the new raster. NDI allows
        # the frame size to change mid-stream, so the sender is not restarted.
        self._ndi.markDirty()


class WindowOutputBackend:
    """A visible VSL output window — windowed (direct) or full screen (HDMI)."""

    def __init__(self, mode: str, controller, displays: DisplayManager, config: OutputConfiguration) -> None:
        self.mode = mode
        self._controller = controller
        self._displays = displays
        self._config = config

    def start(self) -> tuple[bool, str]:
        screen, note = self._displays.resolve(self._config.displayIndex, self._config.displayName)
        if screen is None:
            return False, note or "No display is available."
        if (screen.index, screen.name) != (self._config.displayIndex, self._config.displayName):
            self._config.setDisplay(screen.index, screen.name)
        windowed = self.mode == MODE_DIRECT and not self._config.fullscreen
        width, height = self._config.width, self._config.height
        if windowed:
            width, height = fit_window(width, height, screen)
        opened = self._controller.openOutput(PROGRAM_CHANNEL, windowed, screen.index, width, height)
        if not opened:
            return False, self._controller.message or "The output window could not be opened."
        view = self._controller.view(PROGRAM_CHANNEL)
        if view is not None:
            view.setTitle("VSL · HDMI output" if self.mode == MODE_HDMI else "VSL · Program output")
        self._controller.setFullScreen(PROGRAM_CHANNEL, not windowed)
        return True, note

    def stop(self) -> None:
        self._controller.closeOutput(PROGRAM_CHANNEL)

    def resolution_changed(self) -> None:
        view = self._controller.view(PROGRAM_CHANNEL)
        if view is None:
            return
        state = self._controller.state(PROGRAM_CHANNEL)
        if state is not None and state.fullScreen:
            return  # the canvas is scaled inside the full-screen window
        screen, _ = self._displays.resolve(self._config.displayIndex, self._config.displayName)
        width, height = fit_window(self._config.width, self._config.height, screen)
        self._controller.resizeWindow(PROGRAM_CHANNEL, width, height)


class OutputManager(QObject):
    """Owns the active output mode and its lifecycle."""

    changed = Signal()
    canvasChanged = Signal()

    def __init__(
        self,
        config: OutputConfiguration,
        displays: DisplayManager,
        controller,
        ndi: NdiOutput,
        parent: QObject | None = None,
        *,
        backend_factory: Callable[[str], OutputBackend] | None = None,
    ) -> None:
        super().__init__(parent)
        self._config = config
        self._displays = displays
        self._controller = controller
        self._ndi = ndi
        self._backend_factory = backend_factory or self._default_backend
        self._backend: OutputBackend | None = None
        self._mode = MODE_NONE
        self._error = ""
        self._canvas = None
        self._last_resolution = (config.width, config.height)

        config.changed.connect(self._on_config_changed)
        config.validationChanged.connect(self.changed.emit)
        displays.removed.connect(self._on_display_removed)

    # ------------------------------------------------------------ properties

    @Property(str, notify=changed)
    def mode(self) -> str:
        """The *active* mode. ``none`` when no backend is running."""

        return self._mode

    @Property(str, notify=changed)
    def selectedMode(self) -> str:
        """The mode the operator chose; remembered across restarts."""

        return self._config.mode

    @Property(str, notify=changed)
    def modeText(self) -> str:
        return MODE_LABELS[self._mode]

    @Property(bool, notify=changed)
    def active(self) -> bool:
        return self._mode != MODE_NONE

    @Property(str, notify=changed)
    def statusText(self) -> str:
        if self._mode == MODE_NONE:
            return "No output active"
        if self._mode == MODE_NDI:
            return f"NDI · {self._ndi.stateText}"
        return f"{MODE_LABELS[self._mode]} · {'full screen' if self._is_fullscreen() else 'windowed'}"

    @Property(str, notify=changed)
    def error(self) -> str:
        return self._error

    # ----------------------------------------------------------- resolution

    @Property(int, notify=changed)
    def width(self) -> int:
        return self._config.width

    @Property(int, notify=changed)
    def height(self) -> int:
        return self._config.height

    @Property(str, notify=changed)
    def resolutionText(self) -> str:
        return self._config.resolutionText

    @Property(str, notify=changed)
    def preset(self) -> str:
        return self._config.preset

    @Property(list, constant=True)
    def presetOptions(self) -> list[dict]:
        return self._config.presetOptions

    @Property(list, constant=True)
    def modeOptions(self) -> list[dict]:
        return self._config.modeOptions

    @Property(int, notify=changed)
    def customWidth(self) -> int:
        return self._config.customWidth

    @Property(int, notify=changed)
    def customHeight(self) -> int:
        return self._config.customHeight

    @Property(str, notify=changed)
    def validationError(self) -> str:
        return self._config.validationError

    def _device_pixel_ratio(self) -> float:
        item = self._canvas
        if item is not None:
            try:
                window = item.window()
                if window is not None:
                    return float(window.devicePixelRatio()) or 1.0
            except RuntimeError:
                pass
        screen = QGuiApplication.primaryScreen()
        return float(screen.devicePixelRatio()) if screen is not None else 1.0

    @Property(int, notify=canvasChanged)
    def canvasWidth(self) -> int:
        return logical_canvas_size(self._config.width, self._config.height, self._device_pixel_ratio())[0]

    @Property(int, notify=canvasChanged)
    def canvasHeight(self) -> int:
        return logical_canvas_size(self._config.width, self._config.height, self._device_pixel_ratio())[1]

    @Property(str, notify=canvasChanged)
    def canvasText(self) -> str:
        return f"{self.canvasWidth} × {self.canvasHeight} logical · {self._config.resolutionText} raster"

    # -------------------------------------------------------------- displays

    @Property(list, notify=changed)
    def displays(self) -> list[dict]:
        return self._displays.displays

    @Property(list, notify=changed)
    def displayOptions(self) -> list[dict]:
        return self._displays.options

    @Property(int, notify=changed)
    def displayIndex(self) -> int:
        return self._config.displayIndex

    @Property(str, notify=changed)
    def displayInfo(self) -> str:
        return self._displays.describe(self._config.displayIndex, self._config.displayName)

    @Property(str, notify=changed)
    def scalingNote(self) -> str:
        if self._mode not in (MODE_DIRECT, MODE_HDMI) and self._config.mode not in (MODE_DIRECT, MODE_HDMI):
            return ""
        screen, _ = self._displays.resolve(self._config.displayIndex, self._config.displayName)
        if screen is None:
            return ""
        native_w = round(screen.width * screen.device_pixel_ratio)
        native_h = round(screen.height * screen.device_pixel_ratio)
        if self._config.width <= native_w and self._config.height <= native_h:
            return ""
        return (
            f"The selected display is {native_w}×{native_h}; the "
            f"{self._config.resolutionText} canvas will be scaled to fit, not stretched."
        )

    @Property(bool, notify=changed)
    def fullscreen(self) -> bool:
        return self._config.fullscreen

    @Property(str, notify=changed)
    def windowInfo(self) -> str:
        view = self._controller.view(PROGRAM_CHANNEL)
        state = self._controller.state(PROGRAM_CHANNEL)
        if view is None or state is None or not view.isVisible():
            return "Output window closed"
        mode = "full screen" if state.fullScreen else "windowed"
        return f"{view.width()}×{view.height()} {mode} on {self._displays.describe(state.screenIndex)}"

    # --------------------------------------------------------------- canvas

    def canvas_item(self):
        return self._canvas

    @Slot(QObject)
    def attachCanvas(self, item: QObject) -> None:
        """Attached by ``AppController`` once the independent canvas exists."""

        self._canvas = item
        self.canvasChanged.emit()
        self.changed.emit()

    @Slot()
    def detachCanvas(self) -> None:
        self._canvas = None
        self.canvasChanged.emit()

    # ----------------------------------------------------------------- modes

    @Slot(str, result=bool)
    def selectMode(self, mode: str) -> bool:
        return self.activate(mode)

    @Slot(result=bool)
    def startSelected(self) -> bool:
        return self.activate(self._config.mode)

    @Slot(str, result=bool)
    def activate(self, mode: str) -> bool:
        value = str(mode or MODE_NONE)
        if value == MODE_NONE:
            self.deactivate()
            return True
        if value not in (MODE_NDI, MODE_DIRECT, MODE_HDMI):
            self._fail(f"Unknown output mode: {value}")
            return False
        if self._mode == value and self._backend is not None:
            self._config.setMode(value)
            return True

        # Tear the previous mode down first: no second window, no old sender.
        self._stop_backend()
        backend = self._backend_factory(value)
        try:
            ok, note = backend.start()
        except Exception as error:  # noqa: BLE001 - surfaced to the operator
            ok, note = False, f"{error.__class__.__name__}: {error}"

        if not ok:
            self._fail(note or "The output could not be started.", backend=backend)
            return False

        self._backend = backend
        self._mode = value
        self._error = ""
        self._config.setMode(value)
        self.changed.emit()
        return True

    @Slot()
    def deactivate(self) -> None:
        self._stop_backend()
        self._mode = MODE_NONE
        self._error = ""
        self._config.setMode(MODE_NONE)
        self.changed.emit()

    @Slot()
    def shutdown(self) -> None:
        """Stop every output. The remembered mode is kept as a preference."""

        self._stop_backend()
        self._mode = MODE_NONE
        self._error = ""
        self.changed.emit()

    # ------------------------------------------------------------ operations

    @Slot(int, int, result=bool)
    def applyResolution(self, width: int, height: int) -> bool:
        if not self._config.applyResolution(width, height):
            return False
        self._error = ""
        self.changed.emit()
        return True

    @Slot(result=bool)
    def applyCustom(self) -> bool:
        return self.applyResolution(self._config.customWidth, self._config.customHeight)

    @Slot(int)
    def setCustomWidth(self, width: int) -> None:
        self._config.setCustomWidth(width)

    @Slot(int)
    def setCustomHeight(self, height: int) -> None:
        self._config.setCustomHeight(height)

    @Slot(str, result=bool)
    def selectPreset(self, value: str) -> bool:
        ok = self._config.selectPreset(value)
        if ok:
            self._error = ""
        self.changed.emit()
        return ok

    @Slot(int)
    def setDisplay(self, index: int) -> None:
        screen = self._displays.screen(int(index))
        if screen is None:
            return
        self._config.setDisplay(screen.index, screen.name)
        view = self._controller.view(PROGRAM_CHANNEL)
        if view is not None and self._mode in (MODE_DIRECT, MODE_HDMI):
            self._controller.assignScreen(PROGRAM_CHANNEL, screen.index)
            if self._mode == MODE_HDMI or self._config.fullscreen:
                self._controller.setFullScreen(PROGRAM_CHANNEL, True)
        self.changed.emit()

    @Slot(bool)
    def setFullscreen(self, enabled: bool) -> None:
        self._config.setFullscreen(bool(enabled))
        if self._mode == MODE_DIRECT:
            self._controller.setFullScreen(PROGRAM_CHANNEL, bool(enabled))
        elif self._mode == MODE_HDMI:
            self._controller.setFullScreen(PROGRAM_CHANNEL, True)
        self.changed.emit()

    @Slot()
    def refreshDisplays(self) -> None:
        self._displays.refresh()
        self.changed.emit()

    @Slot(str, result=bool)
    def setSourceName(self, name: str) -> bool:
        self._config.setNdiName(name)
        ok = self._ndi.setSourceName(self._config.ndiName)
        if not ok:
            self._fail(self._ndi.lastError or "The NDI sender could not be renamed.")
        self.changed.emit()
        return ok

    # -------------------------------------------------------------- internals

    def _default_backend(self, mode: str) -> OutputBackend:
        if mode == MODE_NDI:
            return NdiOutputBackend(self._ndi, self._config)
        return WindowOutputBackend(mode, self._controller, self._displays, self._config)

    def _is_fullscreen(self) -> bool:
        state = self._controller.state(PROGRAM_CHANNEL)
        return bool(state is not None and state.fullScreen)

    def _stop_backend(self) -> None:
        """Stop the active backend and anything it may have left behind."""

        backend, self._backend = self._backend, None
        if backend is not None:
            try:
                backend.stop()
            except Exception:  # noqa: BLE001 - teardown must not raise
                pass
        try:
            self._ndi.stop()
        except Exception:  # noqa: BLE001
            pass
        try:
            self._controller.closeAll()
        except Exception:  # noqa: BLE001
            pass

    def _fail(self, message: str, backend: OutputBackend | None = None) -> None:
        if backend is not None:
            try:
                backend.stop()
            except Exception:  # noqa: BLE001 - teardown must not raise
                pass
        self._stop_backend()
        self._mode = MODE_NONE
        self._error = str(message or "The output could not be started.")
        self._config.setMode(MODE_NONE)
        self.changed.emit()

    def _on_config_changed(self) -> None:
        resolution = (self._config.width, self._config.height)
        if resolution != self._last_resolution:
            self._last_resolution = resolution
            self.canvasChanged.emit()
            if self._backend is not None:
                self._backend.resolution_changed()
        self.changed.emit()

    def _on_display_removed(self, name: str) -> None:
        if self._mode not in (MODE_DIRECT, MODE_HDMI):
            return
        if self._config.displayName and self._config.displayName != name:
            return  # a different display went away
        if not self._config.displayName and 0 <= self._config.displayIndex < len(self._displays.displays):
            return  # the remembered slot still resolves to a display
        self._fail(
            f"{name} was disconnected. The output was closed safely; "
            "choose another display and start it again."
        )
