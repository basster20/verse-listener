"""Video frames handed to the NDI sender.

A frame is already in the wire format the sender expects: 8-bit BGRA, top-down,
with the row stride Qt produced. Keeping the conversion here means the sender and
the frame source never disagree about layout, and the unit tests can assert the
exact bytes without a window.

A frame made from a QImage does not copy its pixels: ``data`` is a read-only
view of the image's own buffer and the frame holds the image so the view stays
valid. A 1080p raster is 8.3 MB, so this saves one full copy per frame and
keeps a transition's frames from churning the Python heap.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from PySide6.QtGui import QImage

#: Frame rates the sender can declare. 30000/1001 is the broadcast default.
FPS_NTSC = (30000, 1001)
FPS_30 = (30, 1)

#: Qt's 32-bit little-endian formats already store BGRA in memory.
_BGRA_FORMATS = frozenset(
    {
        QImage.Format.Format_ARGB32,
        QImage.Format.Format_ARGB32_Premultiplied,
        QImage.Format.Format_RGB32,
    }
)


@dataclass(frozen=True)
class Frame:
    """One BGRA frame ready for submission."""

    data: bytes | memoryview
    width: int
    height: int
    stride: int
    fps_n: int = FPS_NTSC[0]
    fps_d: int = FPS_NTSC[1]
    grabbed_ns: int = 0
    revision: int = 0
    #: What owns the memory behind ``data`` when it is a view (the QImage).
    owner: object = field(default=None, repr=False, compare=False)

    @property
    def size(self) -> tuple[int, int]:
        return self.width, self.height

    @property
    def fps(self) -> float:
        return self.fps_n / self.fps_d if self.fps_d else 0.0

    def expected_bytes(self) -> int:
        return self.stride * self.height


def image_to_frame(
    image: QImage,
    *,
    fps_n: int = FPS_NTSC[0],
    fps_d: int = FPS_NTSC[1],
    revision: int = 0,
    grabbed_ns: int | None = None,
) -> Frame | None:
    """Convert a rendered image to a BGRA frame, or ``None`` for an empty image.

    The frame takes the image over: a non-BGRA image is converted in place
    (a grab is RGBA, the same depth, so Qt reuses its buffer) and the frame's
    ``data`` is a view of that buffer. Do not paint on the image afterwards.
    """

    if image is None or image.isNull() or image.width() <= 0 or image.height() <= 0:
        return None
    if image.format() not in _BGRA_FORMATS:
        image.convertTo(QImage.Format.Format_ARGB32)
        if image.format() != QImage.Format.Format_ARGB32:  # pragma: no cover - Qt refused
            return None
    stride = image.bytesPerLine()
    # A 32-bit image is four bytes per pixel; anything else would corrupt the
    # stride we advertise to NDI, so refuse it rather than send garbage.
    if stride < image.width() * 4:
        return None
    data = image.constBits()
    if not isinstance(data, memoryview):  # pragma: no cover - other bindings
        data = bytes(data)
    return Frame(
        data=data,
        owner=image,
        width=image.width(),
        height=image.height(),
        stride=stride,
        fps_n=fps_n,
        fps_d=fps_d,
        grabbed_ns=grabbed_ns if grabbed_ns is not None else time.perf_counter_ns(),
        revision=revision,
    )
