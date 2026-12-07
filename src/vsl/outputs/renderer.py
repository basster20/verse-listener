"""Independent broadcast rendering.

The operator window used to host ``BroadcastCanvas``. That made NDI depend on
the operator window's visibility: minimizing it removed the canvas from the
scene graph and ``grabToImage()`` returned ``None``.

``BroadcastRenderer`` owns a separate, always-exposed ``QQuickView`` that hosts
the same ``BroadcastCanvas.qml``. The operator window can be minimized, hidden
or resized without touching this window, so the broadcast raster keeps being
produced at the configured resolution.
"""

from __future__ import annotations

import ctypes
import sys
from pathlib import Path

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtQuick import QQuickView

if TYPE_CHECKING:
    from ..application.app import AppController


def _configure_hidden_window(view: QQuickView, width: int, height: int) -> None:
    """Keep the render host off-screen and out of the taskbar without Qt.Tool.

    A Qt tool/popup window plus this render loop wedges Qt's nested event loop
    on Windows. ``WS_EX_TOOLWINDOW`` gives the same taskbar/Alt-Tab exclusion on
    the native HWND, while the window keeps the normal exposed behaviour that
    the window grab needs. ``WS_EX_NOACTIVATE`` keeps the operator's focus.
    """

    view.resize(int(width), int(height))
    if sys.platform != "win32" or QGuiApplication.platformName() != "windows":
        # No HWND to style (offscreen/other platforms): the Qt window itself
        # must carry the raster size, or a grab returns the 1x1 seed size.
        view.setPosition(-10000, -10000)
        return
    try:
        user32 = ctypes.windll.user32
        hwnd = int(view.winId())
        gwl_exstyle = -20
        ws_ex_toolwindow = 0x00000080
        ws_ex_appwindow = 0x00040000
        ws_ex_noactivate = 0x08000000
        style = user32.GetWindowLongW(hwnd, gwl_exstyle)
        user32.SetWindowLongW(
            hwnd, gwl_exstyle,
            (style | ws_ex_toolwindow | ws_ex_noactivate) & ~ws_ex_appwindow,
        )
        # SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED | SWP_SHOWWINDOW.
        # -32768 is Windows' lowest honoured coordinate and is outside every
        # physical monitor, so the full-size render host paints nowhere.
        user32.SetWindowPos(
            hwnd, 0, -32768, -32768, max(1, int(width)), max(1, int(height)),
            0x0004 | 0x0010 | 0x0020 | 0x0040,
        )
    except Exception:  # noqa: BLE001 - a missing Win32 surface must not stop NDI
        pass


class BroadcastRenderer:
    """Owns the off-screen window that renders the broadcast canvas."""

    def __init__(self, app: "AppController", qml_dir: Path) -> None:
        self._app = app
        self._qml_dir = Path(qml_dir)
        self._view: QQuickView | None = None
        self._canvas = None
        self._native_size = (0, 0)
        self.start()

    @property
    def view(self) -> QQuickView | None:
        return self._view

    def canvas_item(self):
        return self._canvas

    def grab_image(self):
        """Synchronously rasterise the hidden host at its native window size."""

        view = self._view
        if view is None:
            return None
        output = getattr(self._app, "output", None)
        width = int(getattr(output, "width", 1920) or 1920)
        height = int(getattr(output, "height", 1080) or 1080)
        native = sys.platform == "win32" and QGuiApplication.platformName() == "windows"
        window_size = (view.width(), view.height())
        if (width, height) != self._native_size or (not native and window_size != (width, height)):
            _configure_hidden_window(view, width, height)
            self._native_size = (width, height)
        try:
            return view.grabWindow()
        except (RuntimeError, AttributeError):
            return None

    def start(self) -> bool:
        if self._view is not None:
            return True
        try:
            view = QQuickView()
            # Let the view size itself to the canvas so the root keeps its
            # configured resolution instead of being resized to the window.
            view.setResizeMode(QQuickView.ResizeMode.SizeViewToRootObject)
            context = view.rootContext()
            context.setContextProperty("App", self._app)
            context.setContextProperty("Design", self._app.design)
            source = self._qml_dir / "outputs" / "BroadcastCanvas.qml"
            view.setSource(QUrl.fromLocalFile(str(source)))
            if view.status() != QQuickView.Status.Ready:
                details = "; ".join(error.toString() for error in view.errors())
                raise RuntimeError(details or "BroadcastCanvas.qml failed to load")
            self._canvas = view.rootObject()
            # The host must be an exposed native window for its window grab to
            # produce pixels, but it does not need to be a visible app window.
            # A frameless, no-input window is shown at 1x1, then moved outside
            # the desktop and resized to the physical output raster. Its
            # WS_EX_TOOLWINDOW style keeps it out of the taskbar; no Qt.Tool,
            # popup flag or setOpacity() is used because those wedge the nested
            # event loop on Windows.
            view.setFlags(
                Qt.WindowType.FramelessWindowHint
                | Qt.WindowType.WindowTransparentForInput
            )
            view.setColor(QColor(0, 0, 0, 0))
            view.setTitle("LVX broadcast canvas host")
            view.resize(1, 1)
            view.setPosition(-10000, -10000)
            view.show()
            output = getattr(self._app, "output", None)
            width = int(getattr(output, "width", 1920) or 1920)
            height = int(getattr(output, "height", 1080) or 1080)
            _configure_hidden_window(view, width, height)
            self._native_size = (width, height)
            self._view = view
            return True
        except Exception as error:  # noqa: BLE001 - reported by the caller
            print(f"broadcast renderer failed: {error.__class__.__name__}: {error}")
            self.stop()
            return False

    def stop(self) -> None:
        view = self._view
        self._view = None
        self._canvas = None
        if view is not None:
            try:
                view.close()
            except Exception:  # noqa: BLE001 - teardown must not raise
                pass
            try:
                view.deleteLater()
            except Exception:  # noqa: BLE001
                pass

    def shutdown(self) -> None:
        self.stop()
