"""The broadcast canvas: one fixed-resolution render target for NDI.

``BroadcastCanvas.qml`` is hosted by the independent ``BroadcastRenderer``
window. ``grabToImage()`` re-renders the item at the configured output size and
reads it back asynchronously, so the transmitted raster is not tied to the
operator window or to any output window.

``QQuickRenderControl`` would be the obvious alternative, but it crashes on
Qt 6.12's Direct3D 11 RHI backend on this machine, so it is not used (see
``docs/N1_6_OUTPUT_MODES.md``).
"""

from __future__ import annotations

import time
from typing import Callable

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QImage

from ..ndi.frame import FPS_NTSC, Frame, image_to_frame

#: A grab that never reports back must not wedge the sender forever.
STALE_PENDING_S = 2.0


def logical_canvas_size(width: int, height: int, device_pixel_ratio: float) -> tuple[int, int]:
    """Canvas size in logical pixels for a device-pixel output raster."""

    dpr = float(device_pixel_ratio) or 1.0
    return max(2, round(int(width) / dpr)), max(2, round(int(height) / dpr))


class CanvasFrameSource:
    """Grab the fixed-size canvas as NDI frames, asynchronously."""

    def __init__(
        self,
        item_provider: Callable[[], object | None],
        *,
        resolution_provider: Callable[[], tuple[int, int]],
        revision_provider: Callable[[], int] | None = None,
        fps_n: int = FPS_NTSC[0],
        fps_d: int = FPS_NTSC[1],
        image_provider: Callable[[], QImage | None] | None = None,
    ) -> None:
        self._item_provider = item_provider
        self._resolution = resolution_provider
        self._revision = revision_provider or (lambda: 0)
        self._image_provider = image_provider
        self._fps_n = fps_n
        self._fps_d = fps_d
        self._pending = None
        self._pending_since = 0.0
        self.last_grab_ms = 0.0
        self.last_size: tuple[int, int] = (0, 0)
        self.failures = 0
        self.consecutive_failures = 0
        self.last_successful_ns = 0
        self.last_revision = 0
        self.last_error = ""

    def describe(self) -> str:
        width, height = self._resolution()
        return f"canvas:{width}x{height}"

    def frame_age_ms(self) -> float:
        """Age of the last successful grab, in milliseconds."""

        if self.last_successful_ns <= 0:
            return -1.0
        return (time.perf_counter_ns() - self.last_successful_ns) / 1e6

    def healthy(self) -> bool:
        return self.consecutive_failures == 0 and self.last_successful_ns > 0

    def begin_session(self) -> None:
        """Prepare for a new sender session.

        A previous session's last grab age and any grab result still in flight
        must not make the fresh session look stale, or its first tick reports
        the canvas lost before it has had one chance to render.
        """

        self._pending = None
        self._pending_since = 0.0
        self.last_successful_ns = 0
        self.consecutive_failures = 0
        self.last_error = ""

    def set_image_provider(self, provider: Callable[[], QImage | None] | None) -> None:
        """Use the render host's synchronous window grab when one is available."""

        self._image_provider = provider

    def available(self) -> bool:
        item = self._item_provider()
        if item is None:
            return False
        try:
            return item.width() > 1 and item.height() > 1 and item.window() is not None
        except RuntimeError:  # item deleted underneath us
            return False

    # ------------------------------------------------------------------ grab

    def _fail(self, message: str) -> bool:
        self.failures += 1
        self.consecutive_failures += 1
        self.last_error = message
        return False

    def request(self, callback: Callable[[Frame | None], None]) -> bool:
        """Start one grab. Returns False when there is nothing to render."""

        if self._pending is not None:
            if time.perf_counter() - self._pending_since < STALE_PENDING_S:
                return True
            # A grab that never reported: drop it and try again.
            self._pending = None
            self._fail("broadcast grab did not report within the freshness window")
        item = self._item_provider()
        if item is None:
            return self._fail("broadcast canvas is not available")
        try:
            width, height = item.width(), item.height()
        except RuntimeError:
            return self._fail("broadcast canvas was destroyed")
        if width <= 1 or height <= 1:
            return self._fail("broadcast canvas has no size")
        revision = int(self._revision() or 0)
        began = time.perf_counter()
        began_ns = time.perf_counter_ns()
        if self._image_provider is not None:
            # The render host can rasterise synchronously through its own
            # QQuickWindow. This avoids an off-screen grab waiting forever for
            # a render that Qt only completes for a visible/active window.
            try:
                image = self._image_provider()
            except Exception as error:  # noqa: BLE001 - report the source failure
                return self._fail(f"broadcast grab failed: {error}")
            frame = self._frame(image, revision=revision, grabbed_ns=began_ns)
            self.last_grab_ms = (time.perf_counter() - began) * 1000.0
            if frame is None:
                return self._fail("broadcast grab produced no frame")
            self.consecutive_failures = 0
            self.last_successful_ns = began_ns
            self.last_revision = revision
            self.last_size = frame.size
            self.last_error = ""
            callback(frame)
            return True
        # grabToImage() scales the item to *target* logical pixels and then
        # rasterises at the window's device pixel ratio, so the target is the
        # item's logical size - multiplying by the DPR here would transmit a
        # 1600x900 frame for a 1280x720 canvas on a 125% display.
        target = QSize(round(width), round(height))
        if target.width() < 2 or target.height() < 2:
            return self._fail("broadcast canvas target is too small")
        try:
            result = item.grabToImage(target)
        except (RuntimeError, TypeError):  # pragma: no cover - deleted item
            return self._fail("broadcast canvas could not be grabbed")
        # grabToImage() also returns a null QSharedPointer (a Python object that
        # is not None) when the item has no window or no size. Reading .ready
        # from it raises AttributeError, so it must be rejected here; otherwise
        # the pump would keep a grab that can never report and go stale.
        if result is None or not result:
            return self._fail("Qt returned no grab result for the broadcast canvas")
        self._pending = result
        self._pending_since = began

        def ready() -> None:
            if self._pending is not result:
                return
            self._pending = None
            self.last_grab_ms = (time.perf_counter() - began) * 1000.0
            try:
                image = result.image()
            except RuntimeError:  # pragma: no cover - window torn down
                self._fail("broadcast canvas was torn down during the grab")
                callback(None)
                return
            frame = self._frame(image, revision=revision, grabbed_ns=began_ns)
            if frame is None:
                self._fail("broadcast grab produced no frame")
            else:
                self.consecutive_failures = 0
                self.last_successful_ns = began_ns
                self.last_revision = revision
                self.last_size = frame.size
                self.last_error = ""
            callback(frame)

        try:
            result.ready.connect(ready)
        except (AttributeError, RuntimeError, TypeError):
            self._pending = None
            self._pending_since = 0.0
            return self._fail("broadcast canvas grab result is not connectable")
        return True

    def _frame(self, image: QImage, *, revision: int, grabbed_ns: int) -> Frame | None:
        if image is None or image.isNull():
            return None
        width, height = self._resolution()
        if (image.width(), image.height()) != (width, height):
            # DPR rounding can be a pixel out (1366 px at 1.25); render at the
            # configured size rather than transmit an off-by-one raster.
            if abs(image.width() - width) > 2 or abs(image.height() - height) > 2:
                return None
            image = image.scaled(
                int(width),
                int(height),
                Qt.AspectRatioMode.IgnoreAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        return image_to_frame(
            image,
            fps_n=self._fps_n,
            fps_d=self._fps_d,
            revision=revision,
            grabbed_ns=grabbed_ns,
        )
