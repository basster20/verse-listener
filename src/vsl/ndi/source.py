"""Where NDI frames come from.

The source is deliberately replaceable: today it grabs the program output window
that the operator is already looking at (so blackout, clear, theme edits and
verse changes are inherently included), and a future ``QQuickRenderControl``
implementation can deliver fixed-resolution frames without touching the sender,
the service or the presentation model.
"""

from __future__ import annotations

import time
from typing import Protocol

from .frame import FPS_NTSC, Frame, image_to_frame


class FrameSource(Protocol):
    """Something that can produce the frame NDI should publish right now."""

    def grab(self) -> Frame | None:  # pragma: no cover - protocol
        ...

    def describe(self) -> str:  # pragma: no cover - protocol
        ...


class NullFrameSource:
    """Source used when frames cannot be produced (tests, headless runs)."""

    def grab(self) -> Frame | None:
        return None

    def describe(self) -> str:
        return "none"


class WindowFrameSource:
    """Grab the program output window as it is rendered.

    ``QQuickWindow.grabWindow()`` renders the window's scene graph into a QImage
    synchronously, so the frame includes whatever the window currently shows:
    the slide, its theme, blackout or clear. It must run on the GUI thread, which
    is where the service's pacing timer lives.
    """

    def __init__(
        self,
        outputs,
        channel_id: str = "presentation",
        *,
        fps_n: int = FPS_NTSC[0],
        fps_d: int = FPS_NTSC[1],
        revision_provider=None,
        view_provider=None,
    ) -> None:
        self._outputs = outputs
        self._channel_id = channel_id
        self._view_provider = view_provider or (lambda: outputs.view(channel_id))
        self._fps_n = fps_n
        self._fps_d = fps_d
        self._revision = revision_provider or (lambda: 0)
        self.last_grab_ms = 0.0
        self.last_size: tuple[int, int] = (0, 0)
        self.failures = 0

    def describe(self) -> str:
        return f"window:{self._channel_id}"

    def available(self) -> bool:
        view = self._view_provider()
        return view is not None and view.isVisible() and view.width() > 0 and view.height() > 0

    def grab(self) -> Frame | None:
        view = self._view_provider()
        if view is None or not view.isVisible() or view.width() <= 0 or view.height() <= 0:
            self.failures += 1
            return None
        began = time.perf_counter()
        image = view.grabWindow()
        self.last_grab_ms = (time.perf_counter() - began) * 1000.0
        frame = image_to_frame(
            image,
            fps_n=self._fps_n,
            fps_d=self._fps_d,
            revision=int(self._revision() or 0),
        )
        if frame is None:
            self.failures += 1
            return None
        self.last_size = frame.size
        return frame
