"""Output configuration: exactly one mode, one canvas resolution, one destination.

VSL uses one explicit mode, a validated resolution, a target display and an NDI
source name, all persisted next to the theme library. Earlier builds opened
fixed windows and captured whichever program window was on screen; that is no
longer the output model.

Nothing here starts or stops an output. :class:`~vsl.outputs.manager.OutputManager`
owns the lifecycle; this object only says what the operator chose.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from PySide6.QtCore import Property, QObject, Signal, Slot

#: Modes are exclusive: at most one is active at a time.
MODE_NONE = "none"
MODE_NDI = "ndi"
MODE_DIRECT = "direct"
MODE_HDMI = "hdmi"
MODES = (MODE_NONE, MODE_NDI, MODE_DIRECT, MODE_HDMI)

MODE_LABELS = {
    MODE_NONE: "Disabled",
    MODE_NDI: "NDI",
    MODE_DIRECT: "LVX Direct Output",
    MODE_HDMI: "HDMI Output",
}


def mode_options() -> list[dict]:
    """Options for the output-mode ``Select`` control."""

    return [{"value": mode, "label": MODE_LABELS[mode]} for mode in MODES]


DEFAULT_WIDTH = 1920
DEFAULT_HEIGHT = 1080

#: Bounds that keep a custom resolution sane: nothing smaller than a thumbnail,
#: nothing larger than 8K, and no canvas that would need more than ~133 MB per
#: BGRA frame.
MIN_WIDTH = 160
MIN_HEIGHT = 90
MAX_WIDTH = 7680
MAX_HEIGHT = 4320
MAX_PIXELS = MAX_WIDTH * MAX_HEIGHT

PRESETS: tuple[tuple[int, int], ...] = (
    (640, 480),
    (800, 600),
    (1024, 768),
    (1280, 720),
    (1366, 768),
    (1600, 900),
    (1920, 1080),
    (2560, 1440),
    (3840, 2160),
)

CUSTOM_VALUE = "custom"


def preset_label(width: int, height: int) -> str:
    return f"{width} × {height}"


def preset_value(width: int, height: int) -> str:
    return f"{width}x{height}"


def preset_options() -> list[dict]:
    """Options for the resolution ``Select`` control."""

    return [{"value": preset_value(w, h), "label": preset_label(w, h)} for w, h in PRESETS] + [
        {"value": CUSTOM_VALUE, "label": "Custom…"}
    ]


def is_preset(width: int, height: int) -> bool:
    return (int(width), int(height)) in PRESETS


def validate_resolution(width, height) -> tuple[bool, str]:
    """Return ``(ok, message)``; the message explains a rejection."""

    try:
        w = int(width)
        h = int(height)
    except (TypeError, ValueError):
        return False, "Width and height must be whole numbers."
    if w != width and not isinstance(width, bool):
        # Reject 1920.5 and "1920.5" rather than silently truncating.
        try:
            if float(width) != w:
                return False, "Width and height must be whole numbers."
        except (TypeError, ValueError):
            return False, "Width and height must be whole numbers."
    if w <= 0 or h <= 0:
        return False, "Width and height must be greater than zero."
    if w < MIN_WIDTH or h < MIN_HEIGHT:
        return False, f"Minimum output size is {MIN_WIDTH} × {MIN_HEIGHT}."
    if w > MAX_WIDTH or h > MAX_HEIGHT:
        return False, f"Maximum output size is {MAX_WIDTH} × {MAX_HEIGHT}."
    if w * h > MAX_PIXELS:
        return False, "That canvas is too large to allocate safely."
    return True, ""


class OutputRepository:
    """Reads and writes ``outputs.json`` atomically."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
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


SCHEMA_VERSION = 1


def _as_int(value, fallback: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return fallback


def _as_bool(value, fallback: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in ("true", "yes", "1", "on"):
            return True
        if lowered in ("false", "no", "0", "off"):
            return False
    return fallback


class OutputConfiguration(QObject):
    """The operator's output choices, persisted as they change."""

    changed = Signal()
    messageChanged = Signal()
    validationChanged = Signal()

    def __init__(self, repository: OutputRepository, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._repository = repository
        self._message = ""
        self._validation = ""
        self._mode = MODE_NONE
        self._width = DEFAULT_WIDTH
        self._height = DEFAULT_HEIGHT
        self._custom_width = DEFAULT_WIDTH
        self._custom_height = DEFAULT_HEIGHT
        self._custom_mode = False
        self._display_index = 0
        self._display_name = ""
        self._fullscreen = False
        from ..ndi.sender import DEFAULT_SOURCE_NAME

        self._ndi_name = DEFAULT_SOURCE_NAME
        self._start_on_launch = False
        self._restore_issue = ""
        self._restore(repository.load())
        # A preference that cannot be restored is reported, not silently
        # replaced: the operator still sees which resolution is really active.
        self._message = repository.load_error or self._restore_issue

    # ------------------------------------------------------------------ load

    def _restore(self, document: dict) -> None:
        mode = str(document.get("mode") or MODE_NONE)
        self._mode = mode if mode in MODES else MODE_NONE
        resolution = document.get("resolution")
        if isinstance(resolution, dict):
            width = _as_int(resolution.get("width"), DEFAULT_WIDTH)
            height = _as_int(resolution.get("height"), DEFAULT_HEIGHT)
            if validate_resolution(width, height)[0]:
                self._width, self._height = width, height
            else:
                self._restore_issue = (
                    f"Saved output resolution {width} × {height} is not supported; "
                    f"using {DEFAULT_WIDTH} × {DEFAULT_HEIGHT}."
                )
        custom = document.get("custom")
        if isinstance(custom, dict):
            width = _as_int(custom.get("width"), self._width)
            height = _as_int(custom.get("height"), self._height)
            if validate_resolution(width, height)[0]:
                self._custom_width, self._custom_height = width, height
        else:
            self._custom_width, self._custom_height = self._width, self._height
        display = document.get("display")
        if isinstance(display, dict):
            self._display_index = max(0, _as_int(display.get("index"), 0))
            self._display_name = str(display.get("name") or "")
        self._custom_mode = _as_bool(document.get("custom_mode"), not is_preset(self._width, self._height))
        self._fullscreen = _as_bool(document.get("fullscreen"), False)
        ndi = document.get("ndi")
        if isinstance(ndi, dict):
            from ..ndi.sender import (DEFAULT_SOURCE_NAME, LEGACY_DEFAULT_SOURCE_NAME,
                                      sanitize_source_name)

            name = sanitize_source_name(ndi.get("source_name"))
            # The pre-rename default was saved like any other value; it moves
            # with the default. A name the operator typed is kept as typed.
            self._ndi_name = (DEFAULT_SOURCE_NAME if name == LEGACY_DEFAULT_SOURCE_NAME
                              else name)
        self._start_on_launch = _as_bool(document.get("start_on_launch"), False)

    def as_dict(self) -> dict:
        return {
            "schema_version": SCHEMA_VERSION,
            "mode": self._mode,
            "resolution": {"width": self._width, "height": self._height},
            "custom": {"width": self._custom_width, "height": self._custom_height},
            "custom_mode": self._custom_mode,
            "display": {"index": self._display_index, "name": self._display_name},
            "fullscreen": self._fullscreen,
            "ndi": {"source_name": self._ndi_name},
            "start_on_launch": self._start_on_launch,
        }

    def _flush(self) -> None:
        try:
            self._repository.save(self.as_dict())
        except OSError as error:
            self._set_message(f"Could not save output settings: {error}")

    # ------------------------------------------------------------ properties

    @Property(str, notify=changed)
    def mode(self) -> str:
        return self._mode

    @Slot(str, result=bool)
    def setMode(self, mode: str) -> bool:
        value = str(mode or MODE_NONE)
        if value not in MODES:
            value = MODE_NONE
        if value != self._mode:
            self._mode = value
            self._flush()
            self.changed.emit()
        return True

    @Property(int, notify=changed)
    def width(self) -> int:
        return self._width

    @Property(int, notify=changed)
    def height(self) -> int:
        return self._height

    @Property(str, notify=changed)
    def resolutionText(self) -> str:
        return preset_label(self._width, self._height)

    @Property(str, notify=changed)
    def preset(self) -> str:
        if self._custom_mode:
            return CUSTOM_VALUE
        return preset_value(self._width, self._height) if is_preset(self._width, self._height) else CUSTOM_VALUE

    @Property(list, constant=True)
    def presetOptions(self) -> list[dict]:
        return preset_options()

    @Property(list, constant=True)
    def modeOptions(self) -> list[dict]:
        return mode_options()

    @Property(int, notify=changed)
    def customWidth(self) -> int:
        return self._custom_width

    @Property(int, notify=changed)
    def customHeight(self) -> int:
        return self._custom_height

    @Slot(int)
    def setCustomWidth(self, width: int) -> None:
        value = _as_int(width, self._custom_width)
        if value != self._custom_width:
            self._custom_width = value
            self._flush()
            self.changed.emit()

    @Slot(int)
    def setCustomHeight(self, height: int) -> None:
        value = _as_int(height, self._custom_height)
        if value != self._custom_height:
            self._custom_height = value
            self._flush()
            self.changed.emit()

    @Slot(int, int, result=bool)
    def applyResolution(self, width: int, height: int) -> bool:
        ok, message = validate_resolution(width, height)
        if not ok:
            self._validation = message
            self._set_message(message)
            self.validationChanged.emit()
            return False
        self._validation = ""
        self._custom_width, self._custom_height = int(width), int(height)
        custom = not is_preset(int(width), int(height))
        if (int(width), int(height)) != (self._width, self._height) or custom != self._custom_mode:
            self._width, self._height = int(width), int(height)
            self._custom_mode = custom
            self._flush()
            self.changed.emit()
        return True

    @Slot(str, result=bool)
    def selectPreset(self, value: str) -> bool:
        if value == CUSTOM_VALUE:
            self._validation = ""
            self.validationChanged.emit()
            if not self._custom_mode:
                self._custom_mode = True
                self._flush()
                self.changed.emit()
            return True
        for width, height in PRESETS:
            if preset_value(width, height) == value:
                return self.applyResolution(width, height)
        return False

    @Property(str, notify=validationChanged)
    def validationError(self) -> str:
        return self._validation

    @Property(int, notify=changed)
    def displayIndex(self) -> int:
        return self._display_index

    @Property(str, notify=changed)
    def displayName(self) -> str:
        return self._display_name

    @Slot(int, str)
    def setDisplay(self, index: int, name: str = "") -> None:
        value = max(0, _as_int(index, 0))
        label = str(name or "")
        if (value, label) != (self._display_index, self._display_name):
            self._display_index, self._display_name = value, label
            self._flush()
            self.changed.emit()

    @Property(bool, notify=changed)
    def fullscreen(self) -> bool:
        return self._fullscreen

    @Slot(bool)
    def setFullscreen(self, enabled: bool) -> None:
        value = bool(enabled)
        if value != self._fullscreen:
            self._fullscreen = value
            self._flush()
            self.changed.emit()

    @Property(str, notify=changed)
    def ndiName(self) -> str:
        return self._ndi_name

    @Slot(str)
    def setNdiName(self, name: str) -> None:
        from ..ndi.sender import sanitize_source_name

        value = sanitize_source_name(name)
        if value != self._ndi_name:
            self._ndi_name = value
            self._flush()
            self.changed.emit()

    @Property(bool, notify=changed)
    def startOnLaunch(self) -> bool:
        return self._start_on_launch

    @Slot(bool)
    def setStartOnLaunch(self, enabled: bool) -> None:
        value = bool(enabled)
        if value != self._start_on_launch:
            self._start_on_launch = value
            self._flush()
            self.changed.emit()

    @Property(str, notify=messageChanged)
    def message(self) -> str:
        return self._message

    def _set_message(self, text: str) -> None:
        if text != self._message:
            self._message = text
            self.messageChanged.emit()
