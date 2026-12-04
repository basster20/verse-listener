"""Desktop hand-offs used by feedback and microphone guidance.

Keeping these calls in one service means the operator-facing application module
does not contain any arbitrary external navigation of its own.
"""

from __future__ import annotations

import sys

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices


def open_external(url: str) -> bool:
    return bool(QDesktopServices.openUrl(QUrl(str(url))))


def open_sound_settings() -> bool:
    if sys.platform != "win32":
        return False
    return open_external("ms-settings:sound")
