"""Versioned theme configuration and the live, QML-bound theme model.

Themes are structured data, never flattened preview images. The JSON shape is
the one documented in ``docs/ARCHITECTURE.md``:

    schema_version, id, name, background{}, scripture{}, reference{},
    layout{}, effects{}

Every value is validated on load: an out-of-range size is clamped, an unknown
enum value falls back to the default, and an invalid colour is replaced. The
loader records what it corrected so the operator can be told instead of being
shown a broken presentation.

:class:`ThemeModel` is the single live theme that the preview and every output
window bind to. Editing one property emits one change notification, which Qt
Quick propagates to all bound text items, so the same composition updates in
every window without copying state or re-presenting the verse.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field, replace
from typing import Any, Iterable

from PySide6.QtCore import Property, QObject, Signal

SCHEMA_VERSION = 1

ALIGNMENTS: tuple[str, ...] = ("left", "center", "right")
VERTICAL_ALIGNMENTS: tuple[str, ...] = ("top", "center", "bottom")
TEXT_CASES: tuple[str, ...] = ("none", "upper", "lower", "title")
BACKGROUND_TYPES: tuple[str, ...] = ("solid", "gradient", "image")
REFERENCE_POSITIONS: tuple[str, ...] = ("below", "above")

WEIGHT_VALUES: dict[str, int] = {
    "light": 300,
    "regular": 400,
    "medium": 500,
    "semibold": 600,
    "bold": 700,
    "black": 900,
}
WEIGHT_NAMES: dict[int, str] = {value: name for name, value in WEIGHT_VALUES.items()}

_COLOR_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")

SIZE_RANGE = (16, 140)
REFERENCE_SIZE_RANGE = (10, 96)
LINE_SPACING_RANGE = (0.85, 2.6)
LETTER_SPACING_RANGE = (-3.0, 16.0)
CONTENT_WIDTH_RANGE = (0.25, 1.0)
TEXT_AREA_HEIGHT_RANGE = (0.2, 1.0)
REFERENCE_GAP_RANGE = (0, 160)


def normalize_color(value: Any, default: str) -> str:
    """Return a ``#rrggbb`` colour, or ``default`` when ``value`` is invalid."""

    text = str(value or "").strip()
    if not _COLOR_RE.match(text):
        return default
    if len(text) == 4:  # #abc -> #aabbcc
        text = "#" + "".join(char * 2 for char in text[1:])
    return text.lower()


def _clamp(value: Any, low: float, high: float, default: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if number != number or number in (float("inf"), float("-inf")):  # NaN / inf
        return default
    return max(low, min(high, number))


def _choice(value: Any, options: Iterable[str], default: str) -> str:
    text = str(value or "").strip().lower()
    return text if text in options else default


def _weight_name(value: Any, default: str = "regular") -> str:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        number = int(value)
        closest = min(WEIGHT_VALUES, key=lambda name: abs(WEIGHT_VALUES[name] - number))
        return closest
    return _choice(value, WEIGHT_VALUES.keys(), default)


@dataclass
class Theme:
    """One serialisable theme template."""

    id: str = "theme"
    name: str = "Theme"
    schema_version: int = SCHEMA_VERSION
    built_in: bool = False

    background_type: str = "solid"
    background_color: str = "#14543f"
    background_color2: str = "#0a2a1f"
    background_angle: float = 135.0
    background_image: str = ""
    overlay_color: str = "#000000"
    overlay_opacity: float = 0.0

    #: Optional override for the Alerts tool background in the app navigation.
    #: Empty means the shared navigation surface token; a colour is
    #: an explicit per-theme override so no unrelated tool button changes.
    alerts_nav_color: str = ""

    scripture_family: str = "Figtree"
    scripture_size: int = 48
    scripture_weight: str = "semibold"
    scripture_color: str = "#ffffff"
    scripture_alignment: str = "center"
    scripture_line_spacing: float = 1.25
    scripture_letter_spacing: float = 0.0
    scripture_case: str = "none"

    reference_family: str = ""
    reference_size: int = 22
    reference_weight: str = "medium"
    reference_color: str = "#d5e8da"
    reference_position: str = "below"
    reference_gap: int = 26

    content_width: float = 0.84
    text_area_height: float = 0.78
    vertical_alignment: str = "center"

    shadow_enabled: bool = False
    shadow_offset_x: float = 0.0
    shadow_offset_y: float = 3.0
    shadow_color: str = "#000000"
    shadow_opacity: float = 0.55

    issues: list[str] = field(default_factory=list, compare=False)

    # ------------------------------------------------------------------ JSON

    def to_dict(self) -> dict[str, Any]:
        """Return the canonical nested JSON document for this theme."""

        return {
            "schema_version": SCHEMA_VERSION,
            "id": self.id,
            "name": self.name,
            "background": {
                "type": self.background_type,
                "color": self.background_color,
                "color2": self.background_color2,
                "angle": round(self.background_angle, 2),
                "image": self.background_image,
                "overlay": {
                    "color": self.overlay_color,
                    "opacity": round(self.overlay_opacity, 3),
                },
            },
            "scripture": {
                "font_family": self.scripture_family,
                "font_size": self.scripture_size,
                "font_weight": self.scripture_weight,
                "color": self.scripture_color,
                "alignment": self.scripture_alignment,
                "line_spacing": round(self.scripture_line_spacing, 3),
                "letter_spacing": round(self.scripture_letter_spacing, 3),
                "text_case": self.scripture_case,
            },
            "navigation": {
                "alerts_background": self.alerts_nav_color,
            },
            "reference": {
                "font_family": self.reference_family,
                "font_size": self.reference_size,
                "font_weight": self.reference_weight,
                "color": self.reference_color,
                "position": self.reference_position,
                "gap": self.reference_gap,
            },
            "layout": {
                "content_width": round(self.content_width, 3),
                "text_area_height": round(self.text_area_height, 3),
                "vertical_alignment": self.vertical_alignment,
            },
            "effects": {
                "shadow": {
                    "enabled": self.shadow_enabled,
                    "offset_x": round(self.shadow_offset_x, 2),
                    "offset_y": round(self.shadow_offset_y, 2),
                    "color": self.shadow_color,
                    "opacity": round(self.shadow_opacity, 3),
                }
            },
        }

    @classmethod
    def from_dict(cls, document: Any, *, built_in: bool = False) -> "Theme":
        """Build a theme from JSON, repairing invalid values.

        Missing keys take the documented defaults; unknown keys are ignored so
        a newer theme file cannot break an older build.
        """

        theme = cls(built_in=built_in)
        if not isinstance(document, dict):
            theme.issues.append("theme document is not an object; defaults used")
            return theme

        issues = theme.issues
        theme.id = str(document.get("id") or theme.id).strip() or theme.id
        theme.name = str(document.get("name") or theme.name).strip() or theme.name
        version = document.get("schema_version", SCHEMA_VERSION)
        try:
            theme.schema_version = int(version)
        except (TypeError, ValueError):
            issue = f"schema_version {version!r} is not an integer; assumed {SCHEMA_VERSION}"
            issues.append(issue)
            theme.schema_version = SCHEMA_VERSION
        if theme.schema_version > SCHEMA_VERSION:
            issues.append(
                f"theme schema_version {theme.schema_version} is newer than supported {SCHEMA_VERSION}; "
                "known fields loaded"
            )

        background = _section(document, "background", issues)
        theme.background_type = _choice(background.get("type"), BACKGROUND_TYPES, theme.background_type)
        theme.background_color = _color(background.get("color"), theme.background_color, "background.color", issues)
        theme.background_color2 = _color(background.get("color2"), theme.background_color2, "background.color2", issues)
        theme.background_angle = _clamp(
            background.get("angle", theme.background_angle), 0.0, 360.0, theme.background_angle
        )
        theme.background_image = str(background.get("image") or "").strip()
        overlay = _section(background, "overlay", issues)
        theme.overlay_color = _color(overlay.get("color"), theme.overlay_color, "background.overlay.color", issues)
        theme.overlay_opacity = _clamp(
            overlay.get("opacity", theme.overlay_opacity), 0.0, 1.0, theme.overlay_opacity
        )

        scripture = _section(document, "scripture", issues)
        theme.scripture_family = str(scripture.get("font_family") or theme.scripture_family).strip()
        theme.scripture_size = int(
            _clamp(scripture.get("font_size", theme.scripture_size), *SIZE_RANGE, theme.scripture_size)
        )
        theme.scripture_weight = _weight_name(scripture.get("font_weight"), theme.scripture_weight)
        theme.scripture_color = _color(scripture.get("color"), theme.scripture_color, "scripture.color", issues)
        theme.scripture_alignment = _choice(
            scripture.get("alignment"), ALIGNMENTS, theme.scripture_alignment
        )
        theme.scripture_line_spacing = _clamp(
            scripture.get("line_spacing", theme.scripture_line_spacing),
            *LINE_SPACING_RANGE,
            theme.scripture_line_spacing,
        )
        theme.scripture_letter_spacing = _clamp(
            scripture.get("letter_spacing", theme.scripture_letter_spacing),
            *LETTER_SPACING_RANGE,
            theme.scripture_letter_spacing,
        )
        theme.scripture_case = _choice(scripture.get("text_case"), TEXT_CASES, theme.scripture_case)

        navigation = _section(document, "navigation", issues)
        raw_alerts = navigation.get("alerts_background", "")
        if raw_alerts in (None, ""):
            theme.alerts_nav_color = ""
        else:
            resolved = normalize_color(raw_alerts, "")
            if resolved == "":
                issues.append(
                    f"navigation.alerts_background {raw_alerts!r} is not a #rrggbb colour; "
                    "the shared navigation surface is used"
                )
            theme.alerts_nav_color = resolved

        reference = _section(document, "reference", issues)
        theme.reference_family = str(reference.get("font_family") or "").strip()
        theme.reference_size = int(
            _clamp(reference.get("font_size", theme.reference_size), *REFERENCE_SIZE_RANGE, theme.reference_size)
        )
        theme.reference_weight = _weight_name(reference.get("font_weight"), theme.reference_weight)
        theme.reference_color = _color(reference.get("color"), theme.reference_color, "reference.color", issues)
        theme.reference_position = _choice(
            reference.get("position"), REFERENCE_POSITIONS, theme.reference_position
        )
        theme.reference_gap = int(
            _clamp(reference.get("gap", theme.reference_gap), *REFERENCE_GAP_RANGE, theme.reference_gap)
        )

        layout = _section(document, "layout", issues)
        theme.content_width = _clamp(
            layout.get("content_width", theme.content_width), *CONTENT_WIDTH_RANGE, theme.content_width
        )
        theme.text_area_height = _clamp(
            layout.get("text_area_height", theme.text_area_height),
            *TEXT_AREA_HEIGHT_RANGE,
            theme.text_area_height,
        )
        theme.vertical_alignment = _choice(
            layout.get("vertical_alignment"), VERTICAL_ALIGNMENTS, theme.vertical_alignment
        )

        effects = _section(document, "effects", issues)
        shadow = _section(effects, "shadow", issues)
        theme.shadow_enabled = bool(shadow.get("enabled", theme.shadow_enabled))
        theme.shadow_offset_x = _clamp(shadow.get("offset_x", theme.shadow_offset_x), -40, 40, theme.shadow_offset_x)
        theme.shadow_offset_y = _clamp(shadow.get("offset_y", theme.shadow_offset_y), -40, 40, theme.shadow_offset_y)
        theme.shadow_color = _color(shadow.get("color"), theme.shadow_color, "effects.shadow.color", issues)
        theme.shadow_opacity = _clamp(
            shadow.get("opacity", theme.shadow_opacity), 0.0, 1.0, theme.shadow_opacity
        )

        return theme

    def copy(self) -> "Theme":
        return replace(self, issues=list(self.issues))


def _section(parent: dict[str, Any], key: str, issues: list[str]) -> dict[str, Any]:
    value = parent.get(key)
    if value is None:
        return {}
    if not isinstance(value, dict):
        issues.append(f"{key} is not an object; defaults used")
        return {}
    return value


def _color(value: Any, default: str, label: str, issues: list[str]) -> str:
    resolved = normalize_color(value, default)
    if value not in (None, "") and resolved == default and str(value).strip().lower() != default:
        issues.append(f"{label} {value!r} is not a #rrggbb colour; {default} used")
    return resolved


class ThemeModel(QObject):
    """The live theme, flattened into QML-friendly properties.

    Enumerations are exposed as integers so QML can bind them directly to
    ``Text`` / ``Image`` properties without a string lookup table:

    ==================  =========================================
    ``backgroundType``  0 solid, 1 gradient, 2 image
    ``textAlignment``   0 left, 1 center, 2 right
    ``verticalAlign``   0 top, 1 center, 2 bottom
    ``textCase``        0 as typed, 1 upper, 2 lower, 3 title
    ``refPosition``     0 below, 1 above
    ==================  =========================================
    """

    themeIdChanged = Signal()
    themeNameChanged = Signal()
    builtInChanged = Signal()
    dirtyChanged = Signal()
    #: Emitted on every value edit (``dirtyChanged`` only fires on the first).
    edited = Signal()

    backgroundTypeChanged = Signal()
    backgroundColorChanged = Signal()
    backgroundColor2Changed = Signal()
    backgroundAngleChanged = Signal()
    backgroundImageChanged = Signal()
    overlayColorChanged = Signal()
    overlayOpacityChanged = Signal()
    alertsNavColorChanged = Signal()

    fontFamilyChanged = Signal()
    fontSizeChanged = Signal()
    fontWeightChanged = Signal()
    textColorChanged = Signal()
    textAlignmentChanged = Signal()
    lineSpacingChanged = Signal()
    letterSpacingChanged = Signal()
    textCaseChanged = Signal()

    refFamilyChanged = Signal()
    refSizeChanged = Signal()
    refWeightChanged = Signal()
    refColorChanged = Signal()
    refPositionChanged = Signal()
    refGapChanged = Signal()

    contentWidthChanged = Signal()
    textAreaHeightChanged = Signal()
    verticalAlignChanged = Signal()

    shadowEnabledChanged = Signal()
    shadowOffsetXChanged = Signal()
    shadowOffsetYChanged = Signal()
    shadowColorChanged = Signal()
    shadowOpacityChanged = Signal()

    resolvedFontFamilyChanged = Signal()
    resolvedRefFamilyChanged = Signal()

    def __init__(self, theme: Theme | None = None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._theme = theme.copy() if theme else Theme()
        self._dirty = False
        self._resolve_family = lambda requested: requested or "Figtree"
        self._resolve_path = lambda path: path
        self._resolved_family = self._theme.scripture_family
        self._resolved_ref_family = self._theme.reference_family or self._theme.scripture_family

    # ------------------------------------------------------------- plumbing

    def set_family_resolver(self, resolver) -> None:
        """Install the font-fallback resolver (``FontCatalog.resolve``)."""

        self._resolve_family = resolver
        self._refresh_resolved()

    def set_path_resolver(self, resolver) -> None:
        """Install an asset resolver so relative background paths load in QML."""

        self._resolve_path = resolver
        self.backgroundImageChanged.emit()

    def _refresh_resolved(self) -> None:
        resolved = self._resolve_family(self._theme.scripture_family)
        reference = self._resolve_family(self._theme.reference_family or self._theme.scripture_family)
        if resolved != self._resolved_family:
            self._resolved_family = resolved
            self.resolvedFontFamilyChanged.emit()
        if reference != self._resolved_ref_family:
            self._resolved_ref_family = reference
            self.resolvedRefFamilyChanged.emit()

    def _touch(self, changed: Signal) -> None:
        changed.emit()
        # One generic "a value changed" notification, so the theme library can
        # persist the designer's working copy without subscribing to 30
        # property signals. It fires on every change, unlike ``dirtyChanged``.
        self.edited.emit()
        if not self._dirty:
            self._dirty = True
            self.dirtyChanged.emit()

    def _notify_all(self) -> None:
        for signal in (
            self.themeIdChanged, self.themeNameChanged, self.builtInChanged,
            self.backgroundTypeChanged, self.backgroundColorChanged, self.backgroundColor2Changed,
            self.backgroundAngleChanged, self.backgroundImageChanged, self.overlayColorChanged,
            self.overlayOpacityChanged, self.alertsNavColorChanged,
            self.fontFamilyChanged, self.fontSizeChanged,
            self.fontWeightChanged, self.textColorChanged, self.textAlignmentChanged,
            self.lineSpacingChanged, self.letterSpacingChanged, self.textCaseChanged,
            self.refFamilyChanged, self.refSizeChanged, self.refWeightChanged, self.refColorChanged,
            self.refPositionChanged, self.refGapChanged, self.contentWidthChanged,
            self.textAreaHeightChanged, self.verticalAlignChanged, self.shadowEnabledChanged,
            self.shadowOffsetXChanged, self.shadowOffsetYChanged, self.shadowColorChanged,
            self.shadowOpacityChanged,
        ):
            signal.emit()
        self._refresh_resolved()

    # -------------------------------------------------------------- lifecycle

    def load(self, theme: Theme) -> None:
        """Adopt ``theme`` in place so existing QML bindings stay attached."""

        self._theme = theme.copy()
        self._dirty = False
        self._notify_all()
        self.dirtyChanged.emit()

    def to_theme(self) -> Theme:
        return self._theme.copy()

    @Property(bool, notify=dirtyChanged)
    def dirty(self) -> bool:
        return self._dirty

    def mark_saved(self) -> None:
        if self._dirty:
            self._dirty = False
            self.dirtyChanged.emit()

    @Property(str, notify=themeIdChanged)
    def themeId(self) -> str:
        return self._theme.id

    @Property(str, notify=themeNameChanged)
    def themeName(self) -> str:
        return self._theme.name

    @themeName.setter
    def themeName(self, value: str) -> None:
        name = str(value or "").strip()
        if not name or name == self._theme.name:
            return
        self._theme.name = name
        self._touch(self.themeNameChanged)

    @Property(bool, notify=builtInChanged)
    def builtIn(self) -> bool:
        return self._theme.built_in

    @Property(str, notify=resolvedFontFamilyChanged)
    def resolvedFontFamily(self) -> str:
        return self._resolved_family

    @Property(str, notify=resolvedRefFamilyChanged)
    def resolvedRefFamily(self) -> str:
        return self._resolved_ref_family

    # ------------------------------------------------------------- background

    @Property(int, notify=backgroundTypeChanged)
    def backgroundType(self) -> int:
        return BACKGROUND_TYPES.index(self._theme.background_type)

    @backgroundType.setter
    def backgroundType(self, value: int) -> None:
        kind = BACKGROUND_TYPES[max(0, min(len(BACKGROUND_TYPES) - 1, int(value)))]
        if kind != self._theme.background_type:
            self._theme.background_type = kind
            self._touch(self.backgroundTypeChanged)

    @Property(str, notify=backgroundColorChanged)
    def backgroundColor(self) -> str:
        return self._theme.background_color

    @backgroundColor.setter
    def backgroundColor(self, value: str) -> None:
        color = normalize_color(value, self._theme.background_color)
        if color != self._theme.background_color:
            self._theme.background_color = color
            self._touch(self.backgroundColorChanged)

    @Property(str, notify=backgroundColor2Changed)
    def backgroundColor2(self) -> str:
        return self._theme.background_color2

    @backgroundColor2.setter
    def backgroundColor2(self, value: str) -> None:
        color = normalize_color(value, self._theme.background_color2)
        if color != self._theme.background_color2:
            self._theme.background_color2 = color
            self._touch(self.backgroundColor2Changed)

    @Property(float, notify=backgroundAngleChanged)
    def backgroundAngle(self) -> float:
        return self._theme.background_angle

    @backgroundAngle.setter
    def backgroundAngle(self, value: float) -> None:
        angle = _clamp(value, 0.0, 360.0, self._theme.background_angle)
        if abs(angle - self._theme.background_angle) > 0.001:
            self._theme.background_angle = angle
            self._touch(self.backgroundAngleChanged)

    @Property(str, notify=backgroundImageChanged)
    def backgroundImage(self) -> str:
        return self._theme.background_image

    @Property(str, notify=backgroundImageChanged)
    def backgroundImageSource(self) -> str:
        """The image as a URL/path Qt Quick can load (relative assets resolved)."""

        return self._resolve_path(self._theme.background_image)

    @Property(str, notify=backgroundImageChanged)
    def backgroundImageName(self) -> str:
        path = self._theme.background_image
        if not path:
            return ""
        from PySide6.QtCore import QUrl

        url = QUrl(path)
        if url.isLocalFile():
            return url.fileName()
        return path.replace("\\", "/").rsplit("/", 1)[-1]

    @backgroundImage.setter
    def backgroundImage(self, value: str) -> None:
        path = str(value or "").strip()
        if path != self._theme.background_image:
            self._theme.background_image = path
            self._touch(self.backgroundImageChanged)

    @Property(str, notify=overlayColorChanged)
    def overlayColor(self) -> str:
        return self._theme.overlay_color

    @overlayColor.setter
    def overlayColor(self, value: str) -> None:
        color = normalize_color(value, self._theme.overlay_color)
        if color != self._theme.overlay_color:
            self._theme.overlay_color = color
            self._touch(self.overlayColorChanged)

    @Property(str, notify=alertsNavColorChanged)
    def alertsNavColor(self) -> str:
        """Optional Alerts tool background; empty uses the shared nav surface."""

        return self._theme.alerts_nav_color

    @alertsNavColor.setter
    def alertsNavColor(self, value: str) -> None:
        text = str(value or "").strip()
        color = normalize_color(text, "") if text else ""
        if text and color == "":
            return  # invalid input is ignored, never stored
        if color != self._theme.alerts_nav_color:
            self._theme.alerts_nav_color = color
            self._touch(self.alertsNavColorChanged)

    @Property(float, notify=overlayOpacityChanged)
    def overlayOpacity(self) -> float:
        return self._theme.overlay_opacity

    @overlayOpacity.setter
    def overlayOpacity(self, value: float) -> None:
        opacity = _clamp(value, 0.0, 1.0, self._theme.overlay_opacity)
        if abs(opacity - self._theme.overlay_opacity) > 0.001:
            self._theme.overlay_opacity = opacity
            self._touch(self.overlayOpacityChanged)

    # -------------------------------------------------------------- scripture

    @Property(str, notify=fontFamilyChanged)
    def fontFamily(self) -> str:
        return self._theme.scripture_family

    @fontFamily.setter
    def fontFamily(self, value: str) -> None:
        family = str(value or "").strip() or self._theme.scripture_family
        if family != self._theme.scripture_family:
            self._theme.scripture_family = family
            self._refresh_resolved()
            self._touch(self.fontFamilyChanged)

    @Property(int, notify=fontSizeChanged)
    def fontSize(self) -> int:
        return self._theme.scripture_size

    @fontSize.setter
    def fontSize(self, value: int) -> None:
        size = int(_clamp(value, *SIZE_RANGE, self._theme.scripture_size))
        if size != self._theme.scripture_size:
            self._theme.scripture_size = size
            self._touch(self.fontSizeChanged)

    @Property(int, notify=fontWeightChanged)
    def fontWeight(self) -> int:
        return WEIGHT_VALUES[self._theme.scripture_weight]

    @fontWeight.setter
    def fontWeight(self, value: int) -> None:
        name = _weight_name(value, self._theme.scripture_weight)
        if name != self._theme.scripture_weight:
            self._theme.scripture_weight = name
            self._touch(self.fontWeightChanged)

    @Property(str, notify=textColorChanged)
    def textColor(self) -> str:
        return self._theme.scripture_color

    @textColor.setter
    def textColor(self, value: str) -> None:
        color = normalize_color(value, self._theme.scripture_color)
        if color != self._theme.scripture_color:
            self._theme.scripture_color = color
            self._touch(self.textColorChanged)

    @Property(int, notify=textAlignmentChanged)
    def textAlignment(self) -> int:
        return ALIGNMENTS.index(self._theme.scripture_alignment)

    @textAlignment.setter
    def textAlignment(self, value: int) -> None:
        alignment = ALIGNMENTS[max(0, min(len(ALIGNMENTS) - 1, int(value)))]
        if alignment != self._theme.scripture_alignment:
            self._theme.scripture_alignment = alignment
            self._touch(self.textAlignmentChanged)

    @Property(float, notify=lineSpacingChanged)
    def lineSpacing(self) -> float:
        return self._theme.scripture_line_spacing

    @lineSpacing.setter
    def lineSpacing(self, value: float) -> None:
        spacing = _clamp(value, *LINE_SPACING_RANGE, self._theme.scripture_line_spacing)
        if abs(spacing - self._theme.scripture_line_spacing) > 0.005:
            self._theme.scripture_line_spacing = spacing
            self._touch(self.lineSpacingChanged)

    @Property(float, notify=letterSpacingChanged)
    def letterSpacing(self) -> float:
        return self._theme.scripture_letter_spacing

    @letterSpacing.setter
    def letterSpacing(self, value: float) -> None:
        spacing = _clamp(value, *LETTER_SPACING_RANGE, self._theme.scripture_letter_spacing)
        if abs(spacing - self._theme.scripture_letter_spacing) > 0.005:
            self._theme.scripture_letter_spacing = spacing
            self._touch(self.letterSpacingChanged)

    @Property(int, notify=textCaseChanged)
    def textCase(self) -> int:
        return TEXT_CASES.index(self._theme.scripture_case)

    @textCase.setter
    def textCase(self, value: int) -> None:
        case = TEXT_CASES[max(0, min(len(TEXT_CASES) - 1, int(value)))]
        if case != self._theme.scripture_case:
            self._theme.scripture_case = case
            self._touch(self.textCaseChanged)

    # -------------------------------------------------------------- reference

    @Property(str, notify=refFamilyChanged)
    def refFamily(self) -> str:
        return self._theme.reference_family

    @refFamily.setter
    def refFamily(self, value: str) -> None:
        family = str(value or "").strip()
        if family != self._theme.reference_family:
            self._theme.reference_family = family
            self._refresh_resolved()
            self._touch(self.refFamilyChanged)

    @Property(int, notify=refSizeChanged)
    def refSize(self) -> int:
        return self._theme.reference_size

    @refSize.setter
    def refSize(self, value: int) -> None:
        size = int(_clamp(value, *REFERENCE_SIZE_RANGE, self._theme.reference_size))
        if size != self._theme.reference_size:
            self._theme.reference_size = size
            self._touch(self.refSizeChanged)

    @Property(int, notify=refWeightChanged)
    def refWeight(self) -> int:
        return WEIGHT_VALUES[self._theme.reference_weight]

    @refWeight.setter
    def refWeight(self, value: int) -> None:
        name = _weight_name(value, self._theme.reference_weight)
        if name != self._theme.reference_weight:
            self._theme.reference_weight = name
            self._touch(self.refWeightChanged)

    @Property(str, notify=refColorChanged)
    def refColor(self) -> str:
        return self._theme.reference_color

    @refColor.setter
    def refColor(self, value: str) -> None:
        color = normalize_color(value, self._theme.reference_color)
        if color != self._theme.reference_color:
            self._theme.reference_color = color
            self._touch(self.refColorChanged)

    @Property(int, notify=refPositionChanged)
    def refPosition(self) -> int:
        return REFERENCE_POSITIONS.index(self._theme.reference_position)

    @refPosition.setter
    def refPosition(self, value: int) -> None:
        position = REFERENCE_POSITIONS[max(0, min(len(REFERENCE_POSITIONS) - 1, int(value)))]
        if position != self._theme.reference_position:
            self._theme.reference_position = position
            self._touch(self.refPositionChanged)

    @Property(int, notify=refGapChanged)
    def refGap(self) -> int:
        return self._theme.reference_gap

    @refGap.setter
    def refGap(self, value: int) -> None:
        gap = int(_clamp(value, *REFERENCE_GAP_RANGE, self._theme.reference_gap))
        if gap != self._theme.reference_gap:
            self._theme.reference_gap = gap
            self._touch(self.refGapChanged)

    # ----------------------------------------------------------------- layout

    @Property(float, notify=contentWidthChanged)
    def contentWidth(self) -> float:
        return self._theme.content_width

    @contentWidth.setter
    def contentWidth(self, value: float) -> None:
        width = _clamp(value, *CONTENT_WIDTH_RANGE, self._theme.content_width)
        if abs(width - self._theme.content_width) > 0.001:
            self._theme.content_width = width
            self._touch(self.contentWidthChanged)

    @Property(float, notify=textAreaHeightChanged)
    def textAreaHeight(self) -> float:
        return self._theme.text_area_height

    @textAreaHeight.setter
    def textAreaHeight(self, value: float) -> None:
        height = _clamp(value, *TEXT_AREA_HEIGHT_RANGE, self._theme.text_area_height)
        if abs(height - self._theme.text_area_height) > 0.001:
            self._theme.text_area_height = height
            self._touch(self.textAreaHeightChanged)

    @Property(int, notify=verticalAlignChanged)
    def verticalAlign(self) -> int:
        return VERTICAL_ALIGNMENTS.index(self._theme.vertical_alignment)

    @verticalAlign.setter
    def verticalAlign(self, value: int) -> None:
        alignment = VERTICAL_ALIGNMENTS[max(0, min(len(VERTICAL_ALIGNMENTS) - 1, int(value)))]
        if alignment != self._theme.vertical_alignment:
            self._theme.vertical_alignment = alignment
            self._touch(self.verticalAlignChanged)

    # ---------------------------------------------------------------- effects

    @Property(bool, notify=shadowEnabledChanged)
    def shadowEnabled(self) -> bool:
        return self._theme.shadow_enabled

    @shadowEnabled.setter
    def shadowEnabled(self, value: bool) -> None:
        enabled = bool(value)
        if enabled != self._theme.shadow_enabled:
            self._theme.shadow_enabled = enabled
            self._touch(self.shadowEnabledChanged)

    @Property(float, notify=shadowOffsetXChanged)
    def shadowOffsetX(self) -> float:
        return self._theme.shadow_offset_x

    @shadowOffsetX.setter
    def shadowOffsetX(self, value: float) -> None:
        offset = _clamp(value, -40, 40, self._theme.shadow_offset_x)
        if abs(offset - self._theme.shadow_offset_x) > 0.005:
            self._theme.shadow_offset_x = offset
            self._touch(self.shadowOffsetXChanged)

    @Property(float, notify=shadowOffsetYChanged)
    def shadowOffsetY(self) -> float:
        return self._theme.shadow_offset_y

    @shadowOffsetY.setter
    def shadowOffsetY(self, value: float) -> None:
        offset = _clamp(value, -40, 40, self._theme.shadow_offset_y)
        if abs(offset - self._theme.shadow_offset_y) > 0.005:
            self._theme.shadow_offset_y = offset
            self._touch(self.shadowOffsetYChanged)

    @Property(str, notify=shadowColorChanged)
    def shadowColor(self) -> str:
        return self._theme.shadow_color

    @shadowColor.setter
    def shadowColor(self, value: str) -> None:
        color = normalize_color(value, self._theme.shadow_color)
        if color != self._theme.shadow_color:
            self._theme.shadow_color = color
            self._touch(self.shadowColorChanged)

    @Property(float, notify=shadowOpacityChanged)
    def shadowOpacity(self) -> float:
        return self._theme.shadow_opacity

    @shadowOpacity.setter
    def shadowOpacity(self, value: float) -> None:
        opacity = _clamp(value, 0.0, 1.0, self._theme.shadow_opacity)
        if abs(opacity - self._theme.shadow_opacity) > 0.001:
            self._theme.shadow_opacity = opacity
            self._touch(self.shadowOpacityChanged)

    # ------------------------------------------------------------------ misc

    def as_summary(self) -> dict[str, Any]:
        """A small dict for logs and benchmark records."""

        return asdict(self._theme) | {"issues": list(self._theme.issues)}
