"""Live design tokens for the operator interface.

The original VSL chrome was a monochrome charcoal shell with one orange
interaction accent. This module keeps that identity as the default palette and
adds the semantic roles needed for consistent elevation across themes.

``DesignTokens`` is a live Qt object: changing the palette emits
``paletteChanged`` so every QML binding updates immediately, without rebuilding
the workspace or restarting the application.
"""

from __future__ import annotations

import math

from PySide6.QtCore import Property, QObject, Signal, Slot

from .palettes import DEFAULT_PALETTE_ID, PALETTES, THEME_ART

#: UI chrome font, first installed family wins. Segoe UI Variable is the
#: Windows 11 system UI face (optical sizes, true Semibold); Windows 10 has the
#: classic Segoe UI with the same weights. Inter is bundled for every other
#: platform. Scripture presets keep their own theme fonts.
UI_FAMILY_CANDIDATES = (
    "Segoe UI Variable",
    "Segoe UI",
    "Inter Variable",
    "Inter",
    "Figtree",
    "Helvetica Neue",
    "DejaVu Sans",
    "Arial",
)

#: Interface scale bounds. 1.05 is the floor because Segoe UI sets about 6%
#: narrower than Inter at the same pixel size; the cap keeps a 1080p window
#: from turning chrome into signage.
UI_SCALE_MIN = 1.05
UI_SCALE_MAX = 1.25
#: Windows narrower than this keep the original metrics: the compact layouts
#: were tuned for them and have no width to give.
UI_SCALE_NARROW_WIDTH = 1000
#: The window size at which the scale is 1.0. The smaller ratio wins, so a
#: short wide window does not get type that crowds its panels vertically.
UI_SCALE_BASE_WIDTH = 1200
UI_SCALE_BASE_HEIGHT = 660
#: Scale steps. A continuous scale would re-shape every label on each pixel of
#: a window drag; 0.05 steps change it a handful of times across a resize.
UI_SCALE_STEP = 0.05

_resolved_family: str | None = None


def resolve_ui_family() -> str:
    """The first available :data:`UI_FAMILY_CANDIDATES` family.

    Needs a ``QGuiApplication``; bundled fonts should be registered first so
    the Inter fallback is visible. The answer is cached once a font database
    is available.
    """

    global _resolved_family
    if _resolved_family is not None:
        return _resolved_family
    from PySide6.QtGui import QFont, QFontDatabase, QGuiApplication

    if QGuiApplication.instance() is None:
        return "Inter Variable"
    available = {name.casefold(): name for name in QFontDatabase.families()}
    for candidate in UI_FAMILY_CANDIDATES:
        if candidate.casefold() in available:
            _resolved_family = available[candidate.casefold()]
            break
    else:
        _resolved_family = QFont().family()
    return _resolved_family


def round_half_up(value: float) -> int:
    """JavaScript ``Math.round`` semantics, so Python and QML agree."""

    return int(math.floor(value + 0.5))


def scale_for_viewport(width: float, height: float) -> float:
    """Interface scale for an operator window of ``width`` x ``height``."""

    if width <= 0 or height <= 0:
        return UI_SCALE_MIN
    if width < UI_SCALE_NARROW_WIDTH:
        return 1.0
    raw = min(width / UI_SCALE_BASE_WIDTH, height / UI_SCALE_BASE_HEIGHT)
    raw = max(UI_SCALE_MIN, min(UI_SCALE_MAX, raw))
    return round(round(raw / UI_SCALE_STEP) * UI_SCALE_STEP, 2)


class DesignTokens(QObject):
    """Colour and metric tokens exposed to QML as the ``Design`` context object."""

    paletteChanged = Signal()
    workspaceModeChanged = Signal()
    #: Interface scale changed (window resized across a step).
    scaleChanged = Signal()
    #: Workspace mode or scale changed; notifies the scaled layout metrics.
    metricsChanged = Signal()
    #: The theme pattern was switched on or off (Settings -> Appearance).
    themePatternEnabledChanged = Signal()

    #: Scale before the operator window reports its size (a typical laptop).
    DEFAULT_SCALE = 1.15

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._palette_id = DEFAULT_PALETTE_ID
        self._palette = dict(PALETTES[DEFAULT_PALETTE_ID])
        self._workspace_mode = "standard"
        self._scale = self.DEFAULT_SCALE
        self._pattern_enabled = True
        self.workspaceModeChanged.connect(self.metricsChanged)
        self.scaleChanged.connect(self.metricsChanged)

    def set_workspace_mode(self, mode: str) -> None:
        if mode == self._workspace_mode:
            return
        self._workspace_mode = mode
        self.workspaceModeChanged.emit()

    # ------------------------------------------------------------------ scale
    @Slot(float, float)
    def setViewport(self, width: float, height: float) -> None:
        """Called by the operator window whenever its size changes."""

        self.set_scale(scale_for_viewport(width, height))

    def set_scale(self, scale: float) -> None:
        scale = float(scale)
        if abs(scale - self._scale) < 1e-6:
            return
        self._scale = scale
        self.scaleChanged.emit()

    @Property(float, notify=scaleChanged)
    def uiScale(self) -> float:
        """Multiplier for type and for the fixed sizes of controls that hold text."""
        return self._scale

    def scaled(self, value: float) -> int:
        """``value`` at the current scale, rounded as QML ``Math.round`` does."""
        return round_half_up(value * self._scale)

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

    @Property(int, notify=metricsChanged)
    def panelHeaderHeight(self) -> int:
        return self.scaled(46 if self.compactWorkspace else 57)

    @Property(int, notify=metricsChanged)
    def panelFooterHeight(self) -> int:
        return self.scaled(52 if self.compactWorkspace else 58)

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

    # ------------------------------------------------------------ theme art
    # The active colour theme's gradient and pattern (palettes.THEME_ART),
    # drawn faintly behind the navigation bar by ThemeArt.qml.
    def _art(self) -> dict:
        return THEME_ART.get(self._palette_id, THEME_ART[DEFAULT_PALETTE_ID])

    @Property(list, notify=paletteChanged)
    def themeGradient(self) -> list[str]:
        return list(self._art()["gradient"])

    @Property(str, notify=paletteChanged)
    def themePattern(self) -> str:
        return str(self._art()["pattern"])

    @Property(float, notify=paletteChanged)
    def themePatternScale(self) -> float:
        return float(self._art()["patternScale"])

    @Property(float, notify=paletteChanged)
    def themeBackdropStrength(self) -> float:
        return float(self._art()["backdropStrength"])

    def set_pattern_enabled(self, enabled: bool) -> None:
        enabled = bool(enabled)
        if enabled == self._pattern_enabled:
            return
        self._pattern_enabled = enabled
        self.themePatternEnabledChanged.emit()

    @Property(bool, notify=themePatternEnabledChanged)
    def themePatternEnabled(self) -> bool:
        return self._pattern_enabled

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
        # Resolved once from UI_FAMILY_CANDIDATES: Segoe UI Variable on
        # Windows 11, Segoe UI on Windows 10, bundled Inter elsewhere.
        return resolve_ui_family()

    @Property(float, constant=True)
    def trackingScale(self) -> float:
        # The negative tracking in the QML was tuned for Inter, which is
        # drawn loose for display use. Segoe UI is spaced for UI text as
        # shipped, so its tracking is left at zero.
        return 1.0 if self.uiFamily.casefold().startswith("inter") else 0.0

    # Type ramp. Each step is its original pixel size at uiScale 1.0, so the
    # hierarchy holds at every window size.
    @Property(int, notify=scaleChanged)
    def fontTiny(self) -> int:
        return self.scaled(8)

    @Property(int, notify=scaleChanged)
    def fontMicro(self) -> int:
        return self.scaled(9)

    @Property(int, notify=scaleChanged)
    def fontCaption(self) -> int:
        return self.scaled(10)

    @Property(int, notify=scaleChanged)
    def fontSmall(self) -> int:
        return self.scaled(11)

    @Property(int, notify=scaleChanged)
    def captionSize(self) -> int:
        return self.scaled(11)

    @Property(int, notify=scaleChanged)
    def fontHeading(self) -> int:
        return self.scaled(15)

    @Property(int, notify=scaleChanged)
    def fontDisplay(self) -> int:
        return self.scaled(22)

    # ---------------------------------------------------------------- motion
    # One motion vocabulary for the whole shell.  Hover and press feedback is
    # fast enough to feel immediate; surfaces that appear or move use the
    # longer durations with a decelerating curve (Easing.OutCubic for state,
    # Easing.OutQuint for entrances) so nothing snaps.
    @Property(int, constant=True)
    def motionFast(self) -> int:
        return 110

    @Property(int, constant=True)
    def motionBase(self) -> int:
        return 170

    @Property(int, constant=True)
    def motionSlow(self) -> int:
        return 240

    @Property(int, constant=True)
    def motionPage(self) -> int:
        return 300

    #: Scale applied to a control while it is pressed.
    @Property(float, constant=True)
    def pressScale(self) -> float:
        return 0.97

    # ----------------------------------------------------------- shape/type
    @Property(int, constant=True)
    def radiusPanel(self) -> int:
        # Panel bodies clip rectangularly (a rounded clip needs an offscreen
        # layer per panel); 8 px keeps full-width rows inside the corner.
        return 8

    @Property(int, constant=True)
    def radiusControl(self) -> int:
        return 9

    @Property(int, notify=scaleChanged)
    def fontTitle(self) -> int:
        return self.scaled(14)

    @Property(int, notify=scaleChanged)
    def fontBody(self) -> int:
        return self.scaled(13)

    @Property(int, notify=scaleChanged)
    def fontLabel(self) -> int:
        return self.scaled(12)
