"""Event-loop helpers shared by the benchmark and capture runners."""

from __future__ import annotations

import time

from PySide6.QtCore import QEventLoop, QTimer


def pump(ms: int = 1) -> None:
    """Run the event loop for ``ms`` milliseconds."""

    loop = QEventLoop()
    QTimer.singleShot(max(0, int(ms)), loop.quit)
    loop.exec()


def wait_for_frames(recorder, channel_id: str, count: int = 2, timeout_ms: int = 2000) -> bool:
    """Wait until ``count`` additional frames have swapped on ``channel_id``."""

    start = recorder.frameCount(channel_id)
    deadline = time.monotonic() + timeout_ms / 1000
    while recorder.frameCount(channel_id) < start + count:
        if time.monotonic() > deadline:
            return False
        pump(2)
    return True


def qimage_hash(image) -> str:
    """Stable hash of an image's pixels (ignoring row padding)."""

    import hashlib

    from PySide6.QtGui import QImage

    converted = image.convertToFormat(QImage.Format.Format_RGBA8888)
    width, height = converted.width(), converted.height()
    digest = hashlib.sha256()
    for row in range(height):
        digest.update(bytes(converted.constScanLine(row))[: width * 4])
    return digest.hexdigest()
