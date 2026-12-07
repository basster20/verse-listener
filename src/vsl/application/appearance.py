"""Persisted application appearance: chrome palette and workspace mode.

This is the authoritative appearance store. It owns one small JSON document
(``appearance.json``) in the application data directory and applies the chosen
palette to :class:`DesignTokens` before dependent UI is constructed.

The Scripture presentation theme remains in ``themes.json`` and is deliberately
not touched here.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from PySide6.QtCore import Property, QObject, Signal, Slot

from .design import DesignTokens
from .palettes import (
    COLOUR_THEMES,
    DEFAULT_PALETTE_ID,
    PALETTES,
    WORKSPACE_MODES,
    normalize_theme_id,
    normalize_workspace_mode,
)

SCHEMA_VERSION = 1


class AppearanceSettings(QObject):
    """Live appearance selection with validated, atomic persistence."""

    colourThemeChanged = Signal()
    workspaceModeChanged = Signal()
    patternEnabledChanged = Signal()
    messageChanged = Signal()
    saved = Signal()

    def __init__(
        self,
        data_dir: Path,
        design: DesignTokens,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._data_dir = Path(data_dir)
        self._path = self._data_dir / "appearance.json"
        self._design = design
        self._colour_theme = DEFAULT_PALETTE_ID
        self._workspace_mode = "standard"
        self._pattern_enabled = True
        self._message = ""
        self._dirty = False
        self._loaded = False
        self._load()

    # ------------------------------------------------------------------ view

    @Property(list, constant=True)
    def colourThemes(self) -> list[dict]:
        return COLOUR_THEMES

    @Property(list, constant=True)
    def workspaceModes(self) -> list[dict]:
        return WORKSPACE_MODES

    @Property(str, notify=colourThemeChanged)
    def colourTheme(self) -> str:
        return self._colour_theme

    @Property(str, notify=colourThemeChanged)
    def colourThemeName(self) -> str:
        for theme in COLOUR_THEMES:
            if theme["id"] == self._colour_theme:
                return theme["name"]
        return COLOUR_THEMES[0]["name"]

    @Property(str, notify=workspaceModeChanged)
    def workspaceMode(self) -> str:
        return self._workspace_mode

    @Property(str, notify=workspaceModeChanged)
    def workspaceModeName(self) -> str:
        for mode in WORKSPACE_MODES:
            if mode["id"] == self._workspace_mode:
                return mode["name"]
        return WORKSPACE_MODES[0]["name"]

    @Property(bool, notify=patternEnabledChanged)
    def patternEnabled(self) -> bool:
        """Whether the colour theme's pattern is drawn behind the surfaces."""
        return self._pattern_enabled

    @Property(str, notify=messageChanged)
    def message(self) -> str:
        return self._message

    @Property(str, constant=True)
    def path(self) -> str:
        return str(self._path)

    # --------------------------------------------------------------- actions

    @Slot(str)
    def setColourTheme(self, theme_id: str) -> None:
        normalized = normalize_theme_id(theme_id)
        if normalized == self._colour_theme:
            return
        self._colour_theme = normalized
        self._design.set_palette(PALETTES[normalized], normalized)
        self._colour_theme_changed(persist=True)

    @Slot(str)
    def setWorkspaceMode(self, mode_id: str) -> None:
        normalized = normalize_workspace_mode(mode_id)
        if normalized == self._workspace_mode:
            return
        self._workspace_mode = normalized
        self._design.set_workspace_mode(normalized)
        self._workspace_mode_changed(persist=True)

    @Slot(bool)
    def setPatternEnabled(self, enabled: bool) -> None:
        enabled = bool(enabled)
        if enabled == self._pattern_enabled:
            return
        self._pattern_enabled = enabled
        self._design.set_pattern_enabled(enabled)
        self._dirty = True
        self._save()
        self.patternEnabledChanged.emit()

    @Slot()
    def reset(self) -> None:
        self.setColourTheme(DEFAULT_PALETTE_ID)
        self.setWorkspaceMode("standard")
        self.setPatternEnabled(True)

    def flush(self) -> None:
        """Write pending state during an orderly shutdown."""

        if self._dirty:
            self._save()

    # -------------------------------------------------------------- internals

    def _colour_theme_changed(self, *, persist: bool) -> None:
        if persist:
            self._dirty = True
            self._save()
        self.colourThemeChanged.emit()

    def _workspace_mode_changed(self, *, persist: bool) -> None:
        if persist:
            self._dirty = True
            self._save()
        self.workspaceModeChanged.emit()

    def _set_message(self, message: str) -> None:
        self._message = message
        self.messageChanged.emit()

    def _load(self) -> None:
        theme = DEFAULT_PALETTE_ID
        mode = "standard"
        pattern = True
        issue = ""
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError("appearance settings must be a JSON object")
            version = raw.get("schema_version", SCHEMA_VERSION)
            if not isinstance(version, int) or version < 1:
                raise ValueError("invalid appearance schema version")
            theme_value = raw.get("colour_theme", raw.get("color_theme", raw.get("theme")))
            if theme_value is not None:
                theme = normalize_theme_id(theme_value)
            mode_value = raw.get("workspace_mode", raw.get("display_mode"))
            if mode_value is not None:
                mode = normalize_workspace_mode(mode_value)
            pattern_value = raw.get("theme_pattern")
            if isinstance(pattern_value, bool):
                pattern = pattern_value
            if version > SCHEMA_VERSION:
                issue = "Appearance settings came from a newer build; known values were loaded."
        except FileNotFoundError:
            issue = ""
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as error:
            issue = f"Appearance settings could not be read; defaults restored ({error})."

        self._colour_theme = theme
        self._workspace_mode = mode
        self._pattern_enabled = pattern
        self._design.set_palette(PALETTES[theme], theme)
        self._design.set_workspace_mode(mode)
        self._design.set_pattern_enabled(pattern)
        self._loaded = True
        if issue:
            self._set_message(issue)

    def _save(self) -> None:
        payload = {
            "schema_version": SCHEMA_VERSION,
            "colour_theme": self._colour_theme,
            "workspace_mode": self._workspace_mode,
            "theme_pattern": self._pattern_enabled,
        }
        try:
            self._data_dir.mkdir(parents=True, exist_ok=True)
            temporary = self._path.with_name(self._path.name + ".tmp")
            data = json.dumps(payload, indent=2, sort_keys=True) + "\n"
            with temporary.open("w", encoding="utf-8", newline="\n") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, self._path)
        except OSError as error:
            self._set_message(f"Appearance could not be saved: {error}")
            return
        self._dirty = False
        self.saved.emit()
