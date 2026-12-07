"""Operator-interface state that is not presentation data."""

from __future__ import annotations

import json
import os
from pathlib import Path

from PySide6.QtCore import Property, QObject, Signal, Slot

ASPECTS: dict[str, float] = {
    "16:9": 16 / 9,
    "4:3": 4 / 3,
    "2.37:1": 2.37,
    "9:16": 9 / 16,
}

FEATURES = ("scriptures", "slides", "themes")
OVERLAYS = ("", "outputs", "settings", "alerts")
SETTINGS_PAGES = 6
#: Automatic-send thresholds offered for semantic and quotation matches, in
#: percent. 70 is the measured default (see retrieval.engine).
SEMANTIC_THRESHOLDS = (60, 65, 70, 75, 80, 85, 90)
SEMANTIC_THRESHOLD_DEFAULT = 70


class UiState(QObject):
    featureChanged = Signal()
    overlayChanged = Signal()
    aspectChanged = Signal()
    zoomChanged = Signal()
    gridChanged = Signal()
    debugHudChanged = Signal()
    messageChanged = Signal()
    inspectorOpenChanged = Signal()
    settingsPageChanged = Signal()
    displayModeChanged = Signal()
    explicitModeChanged = Signal()
    semanticThresholdChanged = Signal()

    def __init__(self, parent: QObject | None = None,
                 preference_path: Path | None = None) -> None:
        super().__init__(parent)
        self._preference_path = Path(preference_path) if preference_path else None
        self._feature = "scriptures"
        self._overlay = ""
        self._aspect = "16:9"
        self._zoom = 1.0
        self._grid = True
        self._debug_hud = False
        self._message = ""
        self._inspector_open = True
        self._settings_page = 1
        # Passive detection has two independent authorities. The historical
        # ``displayMode`` remains an alias for semantic detection so existing
        # QML and callers keep working, but explicit spoken references have
        # their own persisted preference.
        self._display_mode = "auto"
        self._explicit_mode = "auto"
        self._semantic_threshold = SEMANTIC_THRESHOLD_DEFAULT
        self._load_preferences()

    # --------------------------------------------------------------- feature
    @Property(str, notify=featureChanged)
    def feature(self) -> str:
        return self._feature

    @Slot(str)
    def setFeature(self, feature: str) -> None:
        if feature in FEATURES and feature != self._feature:
            self._feature = feature
            self.featureChanged.emit()

    # --------------------------------------------------------------- overlay
    @Property(str, notify=overlayChanged)
    def overlay(self) -> str:
        return self._overlay

    @Slot(str)
    def openOverlay(self, overlay: str) -> None:
        if overlay in OVERLAYS and overlay != self._overlay:
            self._overlay = overlay
            self.overlayChanged.emit()

    @Slot()
    def closeOverlay(self) -> None:
        if self._overlay:
            self._overlay = ""
            self.overlayChanged.emit()

    # ---------------------------------------------------------------- aspect
    @Property(str, notify=aspectChanged)
    def aspect(self) -> str:
        return self._aspect

    @Property(float, notify=aspectChanged)
    def aspectRatio(self) -> float:
        return ASPECTS.get(self._aspect, 16 / 9)

    @Slot(str)
    def setAspect(self, aspect: str) -> None:
        if aspect in ASPECTS and aspect != self._aspect:
            self._aspect = aspect
            self.aspectChanged.emit()

    # ------------------------------------------------------------------ zoom
    @Property(float, notify=zoomChanged)
    def zoom(self) -> float:
        return self._zoom

    @zoom.setter
    def zoom(self, value: float) -> None:
        zoom = max(0.35, min(1.6, float(value)))
        if abs(zoom - self._zoom) > 0.001:
            self._zoom = zoom
            self.zoomChanged.emit()

    @Slot()
    def zoomIn(self) -> None:
        self.zoom = self._zoom + 0.1

    @Slot()
    def zoomOut(self) -> None:
        self.zoom = self._zoom - 0.1

    @Slot()
    def zoomReset(self) -> None:
        self.zoom = 1.0

    # ------------------------------------------------------------------ misc
    @Property(bool, notify=gridChanged)
    def grid(self) -> bool:
        return self._grid

    @Slot()
    def toggleGrid(self) -> None:
        self._grid = not self._grid
        self.gridChanged.emit()

    @Property(bool, notify=debugHudChanged)
    def debugHud(self) -> bool:
        return self._debug_hud

    @Slot()
    def toggleDebugHud(self) -> None:
        self._debug_hud = not self._debug_hud
        self.debugHudChanged.emit()

    @Property(int, notify=settingsPageChanged)
    def settingsPage(self) -> int:
        return self._settings_page

    @Slot(int)
    def setSettingsPage(self, page: int) -> None:
        page = int(page)
        if 0 <= page < SETTINGS_PAGES and page != self._settings_page:
            self._settings_page = page
            self.settingsPageChanged.emit()

    @Slot()
    def openHelp(self) -> None:
        """Open the local Help page inside Settings; there is no external URL."""

        self.setSettingsPage(4)
        self.openOverlay("settings")

    @Property(str, notify=displayModeChanged)
    def displayMode(self) -> str:
        return self._display_mode

    @Slot(str)
    def setDisplayMode(self, mode: str) -> None:
        value = str(mode or "").lower()
        if value in ("auto", "manual") and value != self._display_mode:
            self._display_mode = value
            self._save_preferences()
            self.displayModeChanged.emit()

    @Slot()
    def toggleDisplayMode(self) -> None:
        self.setDisplayMode("manual" if self._display_mode == "auto" else "auto")

    @Property(str, notify=displayModeChanged)
    def semanticMode(self) -> str:
        return self._display_mode

    @Slot(str)
    def setSemanticMode(self, mode: str) -> None:
        self.setDisplayMode(mode)

    @Property(int, notify=semanticThresholdChanged)
    def semanticThreshold(self) -> int:
        """Percent a semantic/quotation match needs before Auto sends it."""

        return self._semantic_threshold

    @Property(list, constant=True)
    def semanticThresholdOptions(self) -> list[dict]:
        return [{"value": str(value), "label": f"{value}%"}
                for value in SEMANTIC_THRESHOLDS]

    @Slot(int)
    def setSemanticThreshold(self, percent: int) -> None:
        try:
            value = int(percent)
        except (TypeError, ValueError):
            return
        if 50 <= value <= 99 and value != self._semantic_threshold:
            self._semantic_threshold = value
            self._save_preferences()
            self.semanticThresholdChanged.emit()

    @Property(str, notify=explicitModeChanged)
    def explicitMode(self) -> str:
        return self._explicit_mode

    @Slot(str)
    def setExplicitMode(self, mode: str) -> None:
        value = str(mode or "").lower()
        if value in ("auto", "manual") and value != self._explicit_mode:
            self._explicit_mode = value
            self._save_preferences()
            self.explicitModeChanged.emit()

    def _load_preferences(self) -> None:
        if self._preference_path is None:
            return
        try:
            payload = json.loads(self._preference_path.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            return
        if not isinstance(payload, dict):
            return
        semantic = str(payload.get("semantic_mode") or "").lower()
        explicit = str(payload.get("explicit_mode") or "").lower()
        if semantic in ("auto", "manual"):
            self._display_mode = semantic
        if explicit in ("auto", "manual"):
            self._explicit_mode = explicit
        try:
            threshold = int(payload.get("semantic_threshold", SEMANTIC_THRESHOLD_DEFAULT))
        except (TypeError, ValueError):
            threshold = SEMANTIC_THRESHOLD_DEFAULT
        if 50 <= threshold <= 99:
            self._semantic_threshold = threshold

    def _save_preferences(self) -> None:
        if self._preference_path is None:
            return
        self._preference_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self._preference_path.with_suffix(".json.part")
        try:
            temporary.write_text(json.dumps({
                "schema_version": 1,
                "semantic_mode": self._display_mode,
                "explicit_mode": self._explicit_mode,
                "semantic_threshold": self._semantic_threshold,
            }, indent=2) + "\n", encoding="utf-8")
            os.replace(temporary, self._preference_path)
        except OSError:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass

    @Property(bool, notify=inspectorOpenChanged)
    def inspectorOpen(self) -> bool:
        return self._inspector_open

    @Slot()
    def toggleInspector(self) -> None:
        self._inspector_open = not self._inspector_open
        self.inspectorOpenChanged.emit()

    @Property(str, notify=messageChanged)
    def message(self) -> str:
        return self._message

    @Slot(str)
    def notify(self, message: str) -> None:
        self._message = str(message or "")
        self.messageChanged.emit()
