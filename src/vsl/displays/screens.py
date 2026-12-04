"""Screen enumeration and display selection.

``QGuiApplication.screens()`` is Qt's cross-platform display list; it works on
Windows, X11/Wayland and macOS without platform code. Physical size is reported
by Qt as millimetres and is not available on every platform, so it is optional.

:class:`DisplayManager` adds the part the output modes need: a stable preference
(monitor name plus index), a safe fallback when the preferred monitor is gone,
and a notification when a monitor that an output is using is disconnected.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Callable

from PySide6.QtCore import Property, QObject, Signal
from PySide6.QtGui import QGuiApplication, QScreen


@dataclass(frozen=True)
class ScreenInfo:
    index: int
    name: str
    width: int
    height: int
    logical_width: int
    logical_height: int
    device_pixel_ratio: float
    primary: bool
    refresh_hz: float = 0.0

    @property
    def label(self) -> str:
        star = " (primary)" if self.primary else ""
        rate = f" @{self.refresh_hz:.0f} Hz" if self.refresh_hz else ""
        return f"{self.index + 1} · {self.name} · {self.width}×{self.height}{rate}{star}"


def screen_info(screen: QScreen, index: int, primary: QScreen | None = None) -> ScreenInfo:
    geometry = screen.geometry()
    try:
        refresh = float(screen.refreshRate())
    except (AttributeError, TypeError):
        refresh = 0.0
    return ScreenInfo(
        index=index,
        name=screen.name() or f"Display {index + 1}",
        width=screen.size().width(),
        height=screen.size().height(),
        logical_width=geometry.width(),
        logical_height=geometry.height(),
        device_pixel_ratio=round(screen.devicePixelRatio(), 3),
        primary=screen is primary,
        refresh_hz=round(refresh, 2),
    )


def enumerate_screens(app: QGuiApplication | None = None) -> list[ScreenInfo]:
    application = app or QGuiApplication.instance()
    if application is None:
        return []
    screens = application.screens()
    primary = application.primaryScreen()
    return [screen_info(screen, index, primary) for index, screen in enumerate(screens)]


def screen_options(screens: list[ScreenInfo]) -> list[dict]:
    """Options for the QML ``Select`` control."""

    return [{"value": screen.index, "label": screen.label} for screen in screens]


def screens_as_dicts(screens: list[ScreenInfo]) -> list[dict]:
    return [asdict(screen) | {"label": screen.label} for screen in screens]


class DisplayManager(QObject):
    """The display list, a remembered selection, and safe fallbacks."""

    changed = Signal()
    removed = Signal(str)
    messageChanged = Signal()

    def __init__(
        self,
        parent: QObject | None = None,
        *,
        provider: Callable[[], list[ScreenInfo]] | None = None,
    ) -> None:
        super().__init__(parent)
        self._provider = provider or enumerate_screens
        self._message = ""
        self._known: dict[str, ScreenInfo] = {}
        self._screens = self._provider()
        self._remember(self._screens)
        application = QGuiApplication.instance()
        if application is not None and provider is None:
            application.screenAdded.connect(lambda _screen: self._refresh())
            application.screenRemoved.connect(lambda _screen: self._refresh())

    def _remember(self, screens: list[ScreenInfo]) -> None:
        self._known = {screen.name: screen for screen in screens}

    def _refresh(self) -> None:
        screens = self._provider()
        previous = dict(self._known)
        self._screens = screens
        self._remember(screens)
        for name in previous:
            if name not in self._known:
                self._message = f"{name} was disconnected."
                self.messageChanged.emit()
                self.removed.emit(name)
        self.changed.emit()

    # ------------------------------------------------------------ properties

    @Property(list, notify=changed)
    def displays(self) -> list[dict]:
        return screens_as_dicts(self._screens)

    @Property(list, notify=changed)
    def options(self) -> list[dict]:
        return screen_options(self._screens)

    @Property(str, notify=messageChanged)
    def message(self) -> str:
        return self._message

    def screens(self) -> list[ScreenInfo]:
        return list(self._screens)

    def screen(self, index: int) -> ScreenInfo | None:
        for screen in self._screens:
            if screen.index == index:
                return screen
        return None

    def by_name(self, name: str) -> ScreenInfo | None:
        if not name:
            return None
        return next((screen for screen in self._screens if screen.name == name), None)

    def primary(self) -> ScreenInfo | None:
        return next((screen for screen in self._screens if screen.primary), self._screens[0] if self._screens else None)

    def resolve(self, index: int, name: str = "") -> tuple[ScreenInfo | None, str]:
        """Return the preferred display, or the safest available fallback."""

        if not self._screens:
            return None, "No displays are available."
        named = self.by_name(name)
        if named is not None:
            return named, ""
        if 0 <= int(index) < len(self._screens):
            return self._screens[int(index)], ""
        fallback = self.primary()
        if fallback is None:
            return None, "No displays are available."
        wanted = name or f"display {int(index) + 1}"
        return fallback, f"{wanted} is not connected; using {fallback.name} ({fallback.label})."

    def describe(self, index: int, name: str = "") -> str:
        screen, note = self.resolve(index, name)
        if screen is None:
            return note or "No displays are available."
        rate = f" · {screen.refresh_hz:.0f} Hz" if screen.refresh_hz else ""
        text = f"{screen.name} · {screen.width}×{screen.height}{rate}"
        return f"{text} — {note}" if note else text

    def refresh(self) -> None:
        self._refresh()
