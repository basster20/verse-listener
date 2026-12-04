"""Font discovery and safe fallback resolution.

Qt exposes the installed font families through ``QFontDatabase``. A theme may
name a family that is not installed on this machine (themes travel between
machines), so every family goes through :func:`resolve_family`, which returns a
family that is guaranteed to exist. The chosen fallback is deterministic and is
reported in the UI so the operator is not silently looking at a different face.
"""

from __future__ import annotations

from typing import Iterable, Sequence

from PySide6.QtCore import Property, QObject, Signal, Slot

#: Preferred fallbacks, in order, for a family that is not installed.
FALLBACK_FAMILIES: tuple[str, ...] = (
    "Inter Variable",
    "Figtree",
    "Segoe UI",
    "Helvetica Neue",
    "DejaVu Sans",
    "Arial",
    "Sans Serif",
)


def resolve_family(requested: str, available: Iterable[str], fallbacks: Sequence[str] = FALLBACK_FAMILIES) -> str:
    """Return ``requested`` when installed, else the first available fallback.

    The comparison is case-insensitive because ``QFontDatabase`` reports the
    canonical casing while theme files may not. An empty request also falls
    through to the fallback chain, so a malformed theme can never produce a
    fontless text item.
    """

    installed = {name.casefold(): name for name in available}
    key = (requested or "").strip().casefold()
    if key and key in installed:
        return installed[key]
    for candidate in fallbacks:
        name = installed.get(candidate.casefold())
        if name:
            return name
    # Last resort: whatever the platform calls its default UI font.
    return next(iter(installed.values()), requested or "")


class FontCatalog(QObject):
    """QML-facing list of installed families plus fallback resolution."""

    changed = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._families: list[str] = []
        self.refresh()

    def refresh(self) -> None:
        from PySide6.QtGui import QFontDatabase

        families = sorted({name for name in QFontDatabase.families() if name and not name.startswith("@")})
        if families != self._families:
            self._families = families
            self.changed.emit()

    @Property(list, notify=changed)
    def families(self) -> list[str]:
        return self._families

    def _available(self) -> list[str]:
        return self._families

    @Slot(str, result=str)
    def resolve(self, family: str) -> str:
        return resolve_family(family, self._available())

    @Slot(str, result=bool)
    def isAvailable(self, family: str) -> bool:
        key = (family or "").strip().casefold()
        return any(name.casefold() == key for name in self._families)

    @Slot(result=str)
    def defaultFamily(self) -> str:
        return self.resolve("")
