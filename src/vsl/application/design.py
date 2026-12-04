"""Live design tokens for the operator interface.

The original VSL chrome was a monochrome charcoal shell with one orange
interaction accent. This module keeps that identity as the default palette and
adds the semantic roles needed for consistent elevation across themes.

``DesignTokens`` is a live Qt object: changing the palette emits
``paletteChanged`` so every QML binding updates immediately, without rebuilding
the workspace or restarting the application.
"""

from __future__ import annotations

from PySide6.QtCore import Property, QObject, Signal

from .palettes import DEFAULT_PALETTE_ID, PALETTES


class DesignTokens(QObject):
    """Colour and metric tokens exposed to QML as the ``Design`` context object."""

    paletteChanged = Signal()
    workspaceModeChanged = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._palette_id = DEFAULT_PALETTE_ID
        self._palette = dict(PALETTES[DEFAULT_PALETTE_ID])
        self._workspace_mode = "standard"

    def set_workspace_mode(self, mode: str) -> None:
        if mode == self._workspace_mode:
            return
        self._workspace_mode = mode
        self.workspaceModeChanged.emit()

    @Property(str, notify=workspaceModeChanged)
    def workspaceMode(self) -> str:
        return self._workspace_mode

    @Property(bool, notify=workspaceModeChanged)
    def compactWorkspace(self) -> bool:
        return self._workspace_mode == "compact"

    @Property(int, notify=workspaceModeChanged)
    def workspaceGutter(self) -> int:
        return 4 if self.compactWorkspace else 6

    @Property(int, notify=workspaceModeChanged)
    def workspaceMargin(self) -> int:
        return 4 if self.compactWorkspace else 8

    @Property(int, notify=workspaceModeChanged)
    def panelPadding(self) -> int:
        return 12 if self.compactWorkspace else 16

    @Property(int, notify=workspaceModeChanged)
    def panelHeaderHeight(self) -> int:
        return 46 if self.compactWorkspace else 57

    @Property(int, notify=workspaceModeChanged)
    def panelFooterHeight(self) -> int:
        return 52 if self.compactWorkspace else 58

    # ---------------------------------------------------------------- palette

    def set_palette(self, palette: dict[str, str], palette_id: str) -> None:
        """Apply a complete, already-validated palette.

        Unknown keys are ignored and missing keys keep the current value, which
        keeps the token object resilient if a future palette adds roles.
        """

        merged = dict(self._palette)
        merged.update({str(key): str(value) for key, value in palette.items()})
        if merged == self._palette and palette_id == self._palette_id:
            return
        self._palette = merged
        self._palette_id = palette_id
        self.paletteChanged.emit()

    def _colour(self, key: str) -> str:
        return self._palette[key]

    @Property(str, notify=paletteChanged)
    def paletteId(self) -> str:
        return self._palette_id

    # ------------------------------------------------------------- background
    @Property(str, notify=paletteChanged)
    def bgDeep(self) -> str:
        return self._colour("bgDeep")

    @Property(str, notify=paletteChanged)
    def bgApp(self) -> str:
        return self._colour("bgApp")

    @Property(str, notify=paletteChanged)
    def bgPanel(self) -> str:
        return self._colour("bgPanel")

    @Property(str, notify=paletteChanged)
    def surface1(self) -> str:
        return self._colour("surface1")

    @Property(str, notify=paletteChanged)
    def surface2(self) -> str:
        return self._colour("surface2")

    @Property(str, notify=paletteChanged)
    def surface3(self) -> str:
        return self._colour("surface3")

    @Property(str, notify=paletteChanged)
    def borderSubtle(self) -> str:
        return self._colour("borderSubtle")

    # --------------------------------------------------------- control surfaces
    @Property(str, notify=paletteChanged)
    def buttonBg(self) -> str:
        return self._colour("buttonBg")

    @Property(str, notify=paletteChanged)
    def buttonHover(self) -> str:
        return self._colour("buttonHover")

    @Property(str, notify=paletteChanged)
    def buttonPressed(self) -> str:
        return self._colour("buttonPressed")

    @Property(str, notify=paletteChanged)
    def buttonBorder(self) -> str:
        return self._colour("buttonBorder")

    @Property(str, notify=paletteChanged)
    def inputBg(self) -> str:
        return self._colour("inputBg")

    @Property(str, notify=paletteChanged)
    def inputBorder(self) -> str:
        return self._colour("inputBorder")

    @Property(str, notify=paletteChanged)
    def focusRing(self) -> str:
        return self._colour("focusRing")

    @Property(str, notify=paletteChanged)
    def monitorBg(self) -> str:
        return self._colour("monitorBg")

    @Property(str, notify=paletteChanged)
    def monitorBorder(self) -> str:
        return self._colour("monitorBorder")

    @Property(str, notify=paletteChanged)
    def monitorText(self) -> str:
        return self._colour("monitorText")

    # ------------------------------------------------------------------ text
    @Property(str, notify=paletteChanged)
    def textPrimary(self) -> str:
        return self._colour("textPrimary")

    @Property(str, notify=paletteChanged)
    def textSecondary(self) -> str:
        return self._colour("textSecondary")

    @Property(str, notify=paletteChanged)
    def textTertiary(self) -> str:
        return self._colour("textTertiary")

    @Property(str, notify=paletteChanged)
    def textDisabled(self) -> str:
        return self._colour("textDisabled")

    # ---------------------------------------------------------------- accent
    @Property(str, notify=paletteChanged)
    def accent(self) -> str:
        return self._colour("accent")

    @Property(str, notify=paletteChanged)
    def accentPress(self) -> str:
        return self._colour("accentPress")

    @Property(str, notify=paletteChanged)
    def accentDisabled(self) -> str:
        return self._colour("accentDisabled")

    @Property(str, notify=paletteChanged)
    def accentSoft(self) -> str:
        return self._colour("accentSoft")

    # -------------------------------------------------------------- semantics
    @Property(str, notify=paletteChanged)
    def live(self) -> str:
        return self._colour("live")

    @Property(str, notify=paletteChanged)
    def success(self) -> str:
        return self._colour("success")

    @Property(str, notify=paletteChanged)
    def onAir(self) -> str:
        return self._colour("onAir")

    @Property(str, notify=paletteChanged)
    def keycap(self) -> str:
        return self._colour("keycap")

    @Property(str, notify=paletteChanged)
    def dangerBg(self) -> str:
        return self._colour("dangerBg")

    @Property(str, notify=paletteChanged)
    def dangerHover(self) -> str:
        return self._colour("dangerHover")

    @Property(str, notify=paletteChanged)
    def dangerBorder(self) -> str:
        return self._colour("dangerBorder")

    @Property(str, notify=paletteChanged)
    def toolbarGroup(self) -> str:
        return self._colour("toolbarGroup")

    # ------------------------------------------------------------------ depth
    @Property(str, notify=paletteChanged)
    def panelTop(self) -> str:
        return self._colour("panelTop")

    @Property(str, notify=paletteChanged)
    def panelBottom(self) -> str:
        return self._colour("panelBottom")

    @Property(str, notify=paletteChanged)
    def buttonTop(self) -> str:
        return self._colour("buttonTop")

    @Property(str, notify=paletteChanged)
    def buttonBottom(self) -> str:
        return self._colour("buttonBottom")

    @Property(str, notify=paletteChanged)
    def highlight(self) -> str:
        return self._colour("highlight")

    @Property(str, notify=paletteChanged)
    def shadow(self) -> str:
        return self._colour("shadow")

    # ------------------------------------------------------------- scrollbars
    @Property(str, notify=paletteChanged)
    def scrollTrack(self) -> str:
        return self._colour("scrollTrack")

    @Property(str, notify=paletteChanged)
    def scrollThumb(self) -> str:
        return self._colour("scrollThumb")

    @Property(str, notify=paletteChanged)
    def scrollThumbHover(self) -> str:
        return self._colour("scrollThumbHover")

    @Property(str, notify=paletteChanged)
    def scrollThumbPress(self) -> str:
        return self._colour("scrollThumbPress")

    @Property(str, notify=paletteChanged)
    def scrollBorder(self) -> str:
        return self._colour("scrollBorder")

    # ------------------------------------------------------------- transcript
    @Property(str, notify=paletteChanged)
    def transcriptBg(self) -> str:
        return self._colour("transcriptBg")

    @Property(str, notify=paletteChanged)
    def transcriptActive(self) -> str:
        return self._colour("transcriptActive")

    @Property(str, notify=paletteChanged)
    def transcriptHistory(self) -> str:
        return self._colour("transcriptHistory")

    @Property(str, notify=paletteChanged)
    def confidence(self) -> str:
        """One semantic green for every detection/confidence readout."""
        return self._colour("confidence")

    # ------------------------------------------------------ transcript meter
    # VSL transcript meter: six bottom-aligned bars, thresholds at bars 4
    # and 5.
    @Property(str, notify=paletteChanged)
    def meterIdle(self) -> str:
        return self._colour("meterIdle")

    @Property(str, notify=paletteChanged)
    def meterMuted(self) -> str:
        return self._colour("meterMuted")

    @Property(str, notify=paletteChanged)
    def meterExcellent(self) -> str:
        return self._colour("meterExcellent")

    @Property(str, notify=paletteChanged)
    def meterMid(self) -> str:
        return self._colour("meterMid")

    @Property(str, notify=paletteChanged)
    def meterPoor(self) -> str:
        return self._colour("meterPoor")

    # --------------------------------------------------------------- metrics
    @Property(int, constant=True)
    def gutter(self) -> int:
        return 7

    @Property(int, constant=True)
    def radius(self) -> int:
        return 10

    @Property(int, constant=True)
    def radiusLarge(self) -> int:
        return 14

    @Property(int, constant=True)
    def toolbarHeight(self) -> int:
        return 64

    @Property(int, constant=True)
    def headerHeight(self) -> int:
        return 86

    @Property(int, constant=True)
    def libraryWidth(self) -> int:
        return 396

    @Property(int, constant=True)
    def inspectorWidth(self) -> int:
        return 460

    @Property(str, constant=True)
    def uiFamily(self) -> str:
        # The VSL interface sets UI chrome in Inter. The font is
        # converted to TTF at build time (Inter is SIL OFL) and registered at
        # startup; Figtree stays the fallback for Scripture presets.
        return "Inter Variable"

    @Property(int, constant=True)
    def captionSize(self) -> int:
        return 11
