"""Workspace split ratios for the VSL operator window.

The default geometry targets a 1919 px reference window. It keeps the
Scriptures workspace readable at narrower widths and preserves the operator's
saved proportions between sessions:

    transcript 16 %   | detections 32 % | live 23 % | main output 28 %
    browser    48 %   (spans transcript + detections)
    preview    23 %   (aligned with the live display column)
    queue      28 %   (aligned with the main output column)
    upper row  55 % / lower row 45 %, one shared boundary

Every boundary stays draggable and persists through ``workspace-layout.json``.
The browser/preview split is expressed relative to the left area so the
browser's right edge lands on the live column's left edge at every width.
"""

from __future__ import annotations

import json
import math
import os
import tempfile
from pathlib import Path

from PySide6.QtCore import Property, QObject, Signal, Slot

SCHEMA_VERSION = 2
FILE_NAME = "workspace-layout.json"

# Reference A column shares of the whole workspace, before the left area is
# re-normalised: 16 / 32 / 23 / 28.
_REFERENCE_COLUMNS = (0.16, 0.32, 0.23, 0.28)
_LEFT_SHARE = _REFERENCE_COLUMNS[0] + _REFERENCE_COLUMNS[1] + _REFERENCE_COLUMNS[2]

DEFAULT_OUTER = _LEFT_SHARE
DEFAULT_LEFT_ROWS = 0.55
# Transcript, detections and live display as shares of the left area.
DEFAULT_TOP = tuple(
    round(column / _LEFT_SHARE, 6) for column in _REFERENCE_COLUMNS[:3]
)
# Browser share of the left bottom row: 48 / (48 + 23), so the browser ends on
# the live column's left edge.
DEFAULT_BOTTOM = round(
    (_REFERENCE_COLUMNS[0] + _REFERENCE_COLUMNS[1])
    / (_REFERENCE_COLUMNS[0] + _REFERENCE_COLUMNS[1] + _REFERENCE_COLUMNS[2]),
    6,
)
# The queue shares the upper/lower boundary with the Bible browser, so the
# right column's split is the same value as the left rows split.
DEFAULT_RIGHT_ROWS = DEFAULT_LEFT_ROWS


def _number(value) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _share(value, fallback: float, low: float = 0.05, high: float = 0.95) -> float:
    number = _number(value)
    if number is None:
        return fallback
    return max(low, min(high, number))


def _top_columns(value, fallback: tuple[float, float, float]) -> list[float]:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        return list(fallback)
    numbers = [_number(item) for item in value]
    if any(number is None or number <= 0 for number in numbers):
        return list(fallback)
    return [max(0.04, min(0.92, number)) for number in numbers]


def _normalise_top(columns: list[float]) -> list[float]:
    total = sum(columns)
    if total <= 0:
        return list(DEFAULT_TOP)
    return [column / total for column in columns]


class _LayoutStore:
    """Reads/writes ``workspace-layout.json`` atomically, like the other stores."""

    def __init__(self, data_dir: Path) -> None:
        self.path = Path(data_dir) / FILE_NAME
        self.load_error = ""

    def load(self) -> dict:
        self.load_error = ""
        if not self.path.exists():
            return {}
        try:
            document = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            self.load_error = f"could not read {self.path.name}: {error}"
            return {}
        return document if isinstance(document, dict) else {}

    def save(self, document: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        handle = tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=self.path.parent, delete=False, suffix=".tmp"
        )
        try:
            json.dump(document, handle, indent=2)
            handle.write("\n")
            handle.close()
            os.replace(handle.name, self.path)
        except BaseException:
            handle.close()
            leftover = Path(handle.name)
            if leftover.exists():
                leftover.unlink()
            raise


class WorkspaceLayout(QObject):
    """The one source of workspace split ratios, persisted on commit()."""

    changed = Signal()
    messageChanged = Signal()

    def __init__(self, data_dir: Path, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._store = _LayoutStore(data_dir)
        self._message = ""
        self._outer = DEFAULT_OUTER
        self._left_rows = DEFAULT_LEFT_ROWS
        self._top = list(DEFAULT_TOP)
        self._bottom = DEFAULT_BOTTOM
        self._right_rows = DEFAULT_RIGHT_ROWS
        self._restore(self._store.load())
        if self._store.load_error:
            self._set_message(f"Workspace layout was reset: {self._store.load_error}")

    # ------------------------------------------------------------------ load
    def _restore(self, document: dict) -> None:
        if document and document.get("schema_version") != SCHEMA_VERSION:
            # Layouts saved with an older schema describe a different panel
            # tree (separate left/right row splits). Restoring them would keep
            # the queue misaligned with the Bible row, so they are reset once,
            # with a message, instead of being silently reinterpreted.
            self._set_message(
                "Workspace layout was reset to the LVX default grid"
            )
            return
        self._outer = _share(document.get("outer"), DEFAULT_OUTER, 0.12, 0.88)
        rows = _share(document.get("leftRows"), DEFAULT_LEFT_ROWS, 0.12, 0.88)
        self._left_rows = rows
        self._top = _normalise_top(_top_columns(document.get("top"), DEFAULT_TOP))
        self._bottom = _share(document.get("bottom"), DEFAULT_BOTTOM, 0.15, 0.85)
        # One shared row boundary: the queue always starts where the browser
        # does, so a stored right-row split cannot drift out of alignment.
        self._right_rows = rows

    def as_dict(self) -> dict:
        return {
            "schema_version": SCHEMA_VERSION,
            "outer": round(self._outer, 6),
            "leftRows": round(self._left_rows, 6),
            "top": [round(value, 6) for value in self._top],
            "bottom": round(self._bottom, 6),
            "rightRows": round(self._right_rows, 6),
        }

    # ------------------------------------------------------------ properties
    @Property(float, notify=changed)
    def outer(self) -> float:
        return self._outer

    @Property(float, notify=changed)
    def leftRows(self) -> float:
        return self._left_rows

    @Property("QVariantList", notify=changed)
    def topColumns(self) -> list[float]:
        return list(self._top)

    @Property(float, notify=changed)
    def bottom(self) -> float:
        return self._bottom

    @Property(float, notify=changed)
    def rightRows(self) -> float:
        return self._right_rows

    @Property(str, notify=messageChanged)
    def message(self) -> str:
        return self._message

    def _set_message(self, message: str) -> None:
        if message != self._message:
            self._message = message
            self.messageChanged.emit()

    # ---------------------------------------------------------------- setters
    @Slot(float)
    def setOuter(self, value: float) -> None:
        share = _share(value, self._outer, 0.12, 0.88)
        if abs(share - self._outer) > 1e-4:
            self._outer = share
            self.changed.emit()

    @Slot(float)
    def setLeftRows(self, value: float) -> None:
        share = _share(value, self._left_rows, 0.12, 0.88)
        if abs(share - self._left_rows) > 1e-4:
            self._left_rows = share
            self._right_rows = share
            self.changed.emit()

    @Slot(float, float, float)
    def setTopColumns(self, first: float, second: float, third: float) -> None:
        columns = _normalise_top(_top_columns([first, second, third], tuple(self._top)))
        if any(abs(a - b) > 1e-4 for a, b in zip(columns, self._top)):
            self._top = columns
            self.changed.emit()

    @Slot(float)
    def setBottom(self, value: float) -> None:
        share = _share(value, self._bottom, 0.15, 0.85)
        if abs(share - self._bottom) > 1e-4:
            self._bottom = share
            self.changed.emit()

    @Slot(float)
    def setRightRows(self, value: float) -> None:
        share = _share(value, self._right_rows, 0.12, 0.88)
        if abs(share - self._left_rows) > 1e-4:
            self._left_rows = share
            self._right_rows = share
            self.changed.emit()

    # -------------------------------------------------------------- lifecycle
    @Slot()
    def commit(self) -> None:
        try:
            self._store.save(self.as_dict())
            self._set_message("")
        except OSError as error:
            self._set_message(f"Could not save the workspace layout: {error}")

    @Slot()
    def reset(self) -> None:
        self._outer = DEFAULT_OUTER
        self._left_rows = DEFAULT_LEFT_ROWS
        self._top = list(DEFAULT_TOP)
        self._bottom = DEFAULT_BOTTOM
        self._right_rows = DEFAULT_RIGHT_ROWS
        self.changed.emit()
        self.commit()
