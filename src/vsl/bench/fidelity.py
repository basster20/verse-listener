"""Reference-size visual-fidelity capture and gate (1919x1079).

The reference VSL layout was measured at **1919x1079** (shot 15,
``design/DESIGN_SPEC.md`` §9), so that is the reference size used here. The
runner captures the native shell at exactly that size, measures panel columns
from the screenshot and toolbar, theme-card, inspector-section and
settings-sheet geometry from QML, then gates every **reference** dimension.
Drift beyond tolerance fails the run (exit status 1) instead of only printing.

    python -m vsl --fidelity bench_out/fidelity

Organisation, in file order: evidence constants and ``SOURCES`` (the only place
an expectation or its provenance is written); ``CheckSpec``/``CheckResult`` (one
value object per check — identifier, expected, tolerance, source, outcome — with
all comparison rules inside ``CheckSpec.evaluate``); ``collect_*`` probes (read
the QML tree or screenshot into a manifest section plus flat ``facts``; they
measure, never judge); ``build_specs`` (the declarative check list); and
``run_fidelity`` (capture, evaluate, manifest, exit status). Dimensions the
reference material does not fix are recorded under ``not_gated`` and never given
an invented target.
"""

from __future__ import annotations

from .samples import SAMPLE_VERSES

import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

from PySide6.QtCore import QPointF, QTimer

from ..application.design import round_half_up
from .util import pump

REFERENCE_WIDTH = 1919
REFERENCE_HEIGHT = 1079

# Reference A panel x-ranges at y=0.30H in the 1919x1079 window: the reference
# grid measures 16 / 32 / 23 / 28 % across the workspace, separated by the
# workspace gutters. These are the expected ranges produced by that grid.
REFERENCE_COLUMNS = ((8, 308), (315, 916), (922, 1353), (1361, 1910))
# DESIGN_SPEC §13: 1366x843 sheet with a 435 px navigation column.
REFERENCE_SHEET = {"width": 1366, "height": 843, "nav": 435}
# Reference tool-group geometry: w-[56px], icon 16 px,
# 10 px label. Five buttons remain after Studio's intentional removal. The
# earlier ~22 px target came from measuring the 150 % screenshot; the shipped
# component is 16 CSS px, which is what VSL renders in logical pixels.
REFERENCE_TOOL_GROUP = {"color": "#1e1c1c", "buttons": 5, "icon": 16, "caption": 10, "width": 56}
# DESIGN_SPEC §3 and §4.8: 56 px caption row, card radius ~10 px.
REFERENCE_THEME_CARD = {"caption": 56, "radius": 10}
# DESIGN_SPEC §3: 56 px section header, 24 px padding and 16 px row spacing on
# the 8/12/16/24/32 grid.
REFERENCE_SECTION_HEADER = 56
REFERENCE_SECTION_BODY = {"topPadding": 24, "bottomPadding": 24, "spacing": 16}

# Reference columns are fractional shares rounded to whole pixels, so their
# measured deltas reach 5 px (see the inventory's fidelity section).
COLUMN_TOLERANCE = 5
TOLERANCE = 2

NUMERIC = "numeric"  # |measured - expected| <= tolerance
EXACT = "exact"  # case-insensitive string equality

SOURCES = {
    "columns": "design_spec §9 panel columns (fractional shares)",
    "sheet": "design_spec §13 sheet 1366x843",
    "sheet_nav": "design_spec §13 435 px navigation column",
    "tool_buttons": "N-1.11: five buttons after intentional Studio removal",
    "tool_icon": "reference Zc IconLabelButton size-[16px]",
    "tool_caption": "design_spec §9 caption ~10 px (approximate)",
    "tool_box": "reference Zc IconLabelButton w-[56px]",
    "tool_fill": "reference Zc --dark-200 (#1e1c1c), recorded not gated (theme palette)",
    "card_caption": "design_spec §3 56 px caption row",
    "card_radius": "design_spec §3 card radius ~10 px (approximate)",
    "card_composition": "layout invariant: card height = thumbnail + caption",
    "section_header": "design_spec §3 56 px section header",
    "section_padding": "design_spec §3 section padding 24",
    "section_spacing": "design_spec §3 spacing grid 16 px step",
}

APP = "#0d0c0c"


# --------------------------------------------------------------------- checks


def _number(value: Any) -> float | None:
    """``value`` as a number, or ``None``. ``bool`` is not a measurement."""

    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


@dataclass(frozen=True)
class CheckSpec:
    """One check: what is expected, how close, and on what evidence."""

    check_id: str
    expected: Any
    source: str
    tolerance: float = TOLERANCE
    comparison: str = NUMERIC

    def evaluate(self, measured: Any) -> "CheckResult":
        reason: str | None = None
        if measured is None:
            reason = "not measured"
        elif self.expected is None:
            reason = "expectation unavailable"
        elif self.comparison == EXACT:
            if str(measured).strip().lower() != str(self.expected).strip().lower():
                reason = "value differs"
        else:
            actual, wanted = _number(measured), _number(self.expected)
            if actual is None:
                reason = "non-numeric measurement"
            elif wanted is None:
                reason = "non-numeric expectation"
            elif abs(actual - wanted) > self.tolerance:
                reason = "drift beyond tolerance"
        return CheckResult(self, measured, reason is None, reason)


@dataclass(frozen=True)
class CheckResult:
    spec: CheckSpec
    measured: Any
    passed: bool
    reason: str | None = None

    @property
    def check_id(self) -> str:
        return self.spec.check_id

    def row(self) -> dict:
        """Manifest row: identifier, evidence, values, tolerance, outcome."""

        row = {
            "id": self.spec.check_id,
            "source": self.spec.source,
            "measured": self.measured,
            "expected": self.spec.expected,
            "tolerance": self.spec.tolerance,
            "passed": self.passed,
        }
        if self.reason:
            row["reason"] = self.reason
        return row

    def message(self) -> str:
        """One attributable failure line: component, values, tolerance, source."""

        spec = self.spec
        bounds = "exact match required" if spec.comparison == EXACT else f"tolerance ±{spec.tolerance}"
        measured = "" if self.measured is None else f"measured {self.measured}, "
        return f"{spec.check_id} [{spec.source}]: {self.reason} — {measured}expected {spec.expected} ({bounds})"


def evaluate_all(specs: Iterable[CheckSpec], facts: Mapping[str, Any]) -> list[CheckResult]:
    """Evaluate every spec; one failing check never stops the remaining ones."""

    return [spec.evaluate(facts.get(spec.check_id)) for spec in specs]


# ------------------------------------------------------------------ measuring


def _runs(image, y: int, keep: Callable[[str], bool]) -> list[list[int]]:
    """Contiguous x-ranges at row ``y`` whose pixels satisfy ``keep``."""

    runs: list[list[int]] = []
    start: int | None = None
    for x in range(image.width()):
        hit = keep(image.pixelColor(x, y).name())
        if hit and start is None:
            start = x
        elif not hit and start is not None:
            runs.append([start, x - 1])
            start = None
    if start is not None:
        runs.append([start, image.width() - 1])
    return [run for run in runs if run[1] - run[0] >= 100]


def _measured_columns(image) -> list[list[int]]:
    # y=100 is inside the 57 px panel headers, below the 64 px navigation bar;
    # panels are flat #171414 there and the gutters are flat #0d0c0c.
    return _runs(image, 100, lambda name: name != APP)


def _column_report(measured: list[list[int]]) -> list[dict]:
    report = []
    for left, right in REFERENCE_COLUMNS:
        if not measured:
            report.append({"reference": [left, right], "measured": None})
            continue
        run = min(measured, key=lambda item: abs(item[0] - left) + abs(item[1] - right))
        report.append(
            {"reference": [left, right], "measured": list(run), "delta": [run[0] - left, run[1] - right]}
        )
    return report


def _find_all(item, name: str) -> list:
    """Every item in the subtree whose objectName is ``name``, in tree order."""

    found: list = []
    if item is None:
        return found
    if item.property("objectName") == name:
        found.append(item)
    for child in item.childItems():
        found.extend(_find_all(child, name))
    return found


def _find(item, name: str):
    return next(iter(_find_all(item, name)), None)


def _prop(item, name: str) -> Any:
    """Read one QML property, treating an unreadable value as not measured."""

    if item is None:
        return None
    try:
        return item.property(name)
    except (RuntimeError, TypeError):
        return None


def _measure(item, name: str) -> int | None:
    value = _prop(item, name)
    return round(float(value)) if isinstance(value, (int, float)) else None


def _font_pixel_size(item) -> int | None:
    """Read a Text item's font.pixelSize, tolerating PySide's font variants."""

    font = _prop(item, "font")
    pixel_size = getattr(font, "pixelSize", None)
    if callable(pixel_size):
        return round(float(pixel_size()))
    if isinstance(font, dict) and font.get("pixelSize") is not None:
        return round(float(font["pixelSize"]))
    return None


def _colour(item) -> str | None:
    colour = _prop(item, "color")
    name = getattr(colour, "name", None)
    if callable(name):
        return name()
    return colour if isinstance(colour, str) else None


@dataclass
class Probe:
    """A measured snapshot: one manifest section plus flat check facts."""

    data: dict
    facts: dict


def collect_columns(image) -> Probe:
    runs = _measured_columns(image)
    panels = _column_report(runs)
    facts: dict[str, Any] = {}
    for index, entry in enumerate(panels, start=1):
        measured = entry.get("measured")
        facts[f"panel{index}.left"] = measured[0] if measured else None
        facts[f"panel{index}.right"] = measured[1] if measured else None
    data = {"row_y": 100, "reference": [list(pair) for pair in REFERENCE_COLUMNS], "measured": runs, "panels": panels}
    return Probe(data, facts)


def collect_toolbar(root) -> Probe:
    group = _find(root, "toolbarToolGroup")
    buttons = _find_all(root, "navToolButton")
    first = buttons[0] if buttons else None
    facts = {
        "toolbar.button_count": len(buttons) if buttons else None,
        "toolbar.icon_size": _measure(_find(first, "navToolIcon"), "size"),
        "toolbar.caption_pixel_size": _font_pixel_size(_find(first, "navToolLabel")),
        "toolbar.button_width": _measure(first, "width"),
    }
    data = {
        "button_count": facts["toolbar.button_count"],
        "button_width": facts["toolbar.button_width"],
        "button_height": _measure(first, "height"),
        "icon_size": facts["toolbar.icon_size"],
        "caption_pixel_size": facts["toolbar.caption_pixel_size"],
        "button_fill": _colour(_find(first, "navToolSurface")),
        "group_width": _measure(group, "width"),
        "group_height": _measure(group, "height"),
        "reference": REFERENCE_TOOL_GROUP,
        "not_gated": ["button_height", "button_fill", "group_width", "group_height"],
        "note": "reference box gated by width; height follows its 6+16+4+10+6 padding "
        "and the group has no reference surface of its own",
    }
    return Probe(data, facts)


def collect_theme_card(root) -> Probe:
    cards = _find_all(root, "themeCard")
    card = cards[0] if cards else None
    thumb = _find(card, "themeCardThumb")
    thumb_width, thumb_height = _measure(thumb, "width"), _measure(thumb, "height")
    card_height = _measure(card, "height")
    facts = {
        "theme_card.card_height": card_height,
        # The composition invariant evaluates the card height against the sum of
        # its parts, so this fact key matches that check's identifier.
        "theme_card.height_composition": card_height,
        "theme_card.caption_height": _measure(_find(card, "themeCardCaption"), "height"),
        "theme_card.radius": _measure(_find(card, "themeCardSurface"), "radius"),
        "theme_card.thumbnail_width": thumb_width,
        "theme_card.thumbnail_height": thumb_height,
    }
    data = {
        "card_count": len(cards) if cards else None,
        "card_width": _measure(card, "width"),
        "card_height": card_height,
        "thumbnail_width": thumb_width,
        "thumbnail_height": thumb_height,
        "thumbnail_aspect": round(thumb_width / thumb_height, 3) if thumb_width and thumb_height else None,
        "caption_height": facts["theme_card.caption_height"],
        "card_radius": facts["theme_card.radius"],
        "reference": REFERENCE_THEME_CARD,
        "not_gated": ["card_width", "card_height", "thumbnail_width", "thumbnail_height", "thumbnail_aspect"],
        "note": "the spec gives the card box only as ~420x300, which conflicts with the reference "
        "~300 px library column; the box is recorded, the caption gated",
    }
    return Probe(data, facts)


def collect_inspector(root) -> Probe:
    sections = _find_all(root, "inspectorSection")
    headers = _find_all(root, "sectionHeader")
    bodies = _find_all(root, "sectionBody")
    body = bodies[0] if bodies else None
    heights = [_measure(header, "height") for header in headers]
    facts: dict[str, Any] = {
        "inspector.section_count": len(headers) if headers else None,
        "inspector.body_top_padding": _measure(body, "topPadding"),
        "inspector.body_bottom_padding": _measure(body, "bottomPadding"),
        "inspector.body_spacing": _measure(body, "spacing"),
    }
    for index, height in enumerate(heights):
        facts[f"inspector.section{index}.header_height"] = height
    data = {
        "section_count": len(sections),
        "header_count": len(headers),
        "header_heights": heights,
        "body_count": len(bodies),
        "body_top_padding": facts["inspector.body_top_padding"],
        "body_bottom_padding": facts["inspector.body_bottom_padding"],
        "body_spacing": facts["inspector.body_spacing"],
        "reference": {"header_height": REFERENCE_SECTION_HEADER, **REFERENCE_SECTION_BODY},
    }
    return Probe(data, facts)


def collect_settings_sheet(root) -> Probe:
    sheet = _find(root, "settingsSheetPanel")
    measured = None
    if sheet is not None:
        origin = sheet.mapToScene(QPointF(0, 0))
        measured = {
            "x": round(origin.x(), 1),
            "y": round(origin.y(), 1),
            "width": _measure(sheet, "width"),
            "height": _measure(sheet, "height"),
            "nav": _measure(_find(root, "settingsNav"), "width"),
        }
    facts = {
        "settings_sheet.width": measured["width"] if measured else None,
        "settings_sheet.height": measured["height"] if measured else None,
        "settings_sheet.nav_width": measured["nav"] if measured else None,
        # The reference 843 px sheet is the target on a tall reference window;
        # on a shorter physical display the sheet's own 32 px top/bottom inset
        # must win. The expected height is therefore the smaller of the design
        # target and the available content height, never a relaxed tolerance.
        "settings_sheet.available_height": _measure(root, "height") if sheet is not None else None,
    }
    return Probe({"reference": REFERENCE_SHEET, "measured": measured}, facts)


# ---------------------------------------------------------------- check set-up


def build_specs(facts: Mapping[str, Any]) -> list[CheckSpec]:
    """The declarative check list: identifiers, evidence and tolerances only."""

    specs: list[CheckSpec] = []

    def add(
        check_id: str,
        expected: Any,
        source: str,
        tolerance: float = TOLERANCE,
        comparison: str = NUMERIC,
    ) -> None:
        specs.append(CheckSpec(check_id, expected, source, tolerance, comparison))

    # 8 checks: four columns, left and right edge each.
    for index, (left, right) in enumerate(REFERENCE_COLUMNS, start=1):
        add(f"panel{index}.left", left, SOURCES["columns"], COLUMN_TOLERANCE)
        add(f"panel{index}.right", right, SOURCES["columns"], COLUMN_TOLERANCE)

    # N-1.16: type and the controls that hold it follow Design.uiScale, which
    # steps with the operator window. Those reference sizes are expected at
    # the measured scale (rounded exactly as QML rounds them); spacing,
    # padding, radius, columns and the settings sheet are not scaled and stay
    # absolute. Facts without a scale (unit tests) evaluate at 1.0.
    scale = _number(facts.get("ui_scale"))
    scale = 1.0 if scale is None else scale

    def scaled(value: float) -> int:
        return round_half_up(value * scale)

    weights = REFERENCE_TOOL_GROUP
    add("toolbar.button_count", weights["buttons"], SOURCES["tool_buttons"])
    add("toolbar.icon_size", scaled(weights["icon"]), SOURCES["tool_icon"])
    add("toolbar.caption_pixel_size", scaled(weights["caption"]), SOURCES["tool_caption"])
    add("toolbar.button_width", scaled(weights["width"]), SOURCES["tool_box"])

    card = REFERENCE_THEME_CARD
    add("theme_card.caption_height", scaled(card["caption"]), SOURCES["card_caption"])
    add("theme_card.radius", card["radius"], SOURCES["card_radius"], 1)
    # Layout invariant: the card is a thumbnail strip plus its caption. The
    # expectation is derived from the measured parts, so a missing part leaves
    # the expectation unavailable and the check fails instead of passing void.
    thumb_height = _number(facts.get("theme_card.thumbnail_height"))
    caption_height = _number(facts.get("theme_card.caption_height"))
    add(
        "theme_card.height_composition",
        thumb_height + caption_height if None not in (thumb_height, caption_height) else None,
        SOURCES["card_composition"],
        0,
    )

    count = facts.get("inspector.section_count")
    if isinstance(count, int) and count > 0:
        for index in range(count):
            add(f"inspector.section{index}.header_height", scaled(REFERENCE_SECTION_HEADER), SOURCES["section_header"])
    else:
        # No headers measured: one attributable failure instead of a silent pass.
        add("inspector.section_headers", scaled(REFERENCE_SECTION_HEADER), SOURCES["section_header"])
    body = REFERENCE_SECTION_BODY
    add("inspector.body_top_padding", body["topPadding"], SOURCES["section_padding"])
    add("inspector.body_bottom_padding", body["bottomPadding"], SOURCES["section_padding"])
    add("inspector.body_spacing", body["spacing"], SOURCES["section_spacing"])

    add("settings_sheet.width", REFERENCE_SHEET["width"], SOURCES["sheet"])
    available = facts.get("settings_sheet.available_height")
    expected_height = REFERENCE_SHEET["height"]
    if isinstance(available, (int, float)) and available > 0:
        expected_height = min(expected_height, max(1, int(available) - 64))
    add("settings_sheet.height", expected_height, SOURCES["sheet"])
    add("settings_sheet.nav_width", REFERENCE_SHEET["nav"], SOURCES["sheet_nav"])
    return specs


# ------------------------------------------------------------------- the runner


def run_fidelity(app, controller, operator, out_dir: Path, *, quit_app: bool = True) -> int:
    """Capture the reference size, measure it, gate it, write the manifest."""

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    controller.ui.closeOverlay()
    controller.presentation.restoreAll()
    controller.presentation.present(SAMPLE_VERSES[0])
    operator.resize(REFERENCE_WIDTH, REFERENCE_HEIGHT)
    pump(600)

    manifest: dict = {
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "reference": {
            "width": REFERENCE_WIDTH,
            "height": REFERENCE_HEIGHT,
            "source": "reference VSL main screen, design/DESIGN_SPEC.md §9 (shot 15)",
        },
        "window": {"width": operator.width(), "height": operator.height()},
        "captures": [],
        "checks": [],
        "passed": True,
    }

    def shot(label: str) -> None:
        image = operator.grabWindow()
        path = out / f"reference_{label}.png"
        image.save(str(path), "PNG")
        manifest["captures"].append(
            {"label": label, "path": str(path), "width": image.width(), "height": image.height()}
        )

    probes: dict[str, Probe] = {}

    controller.ui.setFeature("scriptures")
    pump(400)
    shot("scriptures")
    probes["columns"] = collect_columns(operator.grabWindow())

    controller.ui.setFeature("themes")
    pump(450)
    shot("themes")
    root = operator.rootObject()
    probes["toolbar"] = collect_toolbar(root)
    probes["theme_card"] = collect_theme_card(root)
    probes["inspector_sections"] = collect_inspector(root)

    controller.ui.setFeature("slides")
    pump(350)
    shot("slides")
    controller.ui.setFeature("scriptures")
    controller.ui.setSettingsPage(2)
    controller.ui.openOverlay("settings")
    pump(500)
    shot("settings_scripture")
    probes["settings_sheet"] = collect_settings_sheet(operator.rootObject())

    controller.ui.setSettingsPage(4)
    pump(300)
    shot("settings_help")
    controller.ui.openOverlay("alerts")
    pump(350)
    shot("alerts")

    facts: dict[str, Any] = {"ui_scale": float(controller.design.uiScale)}
    manifest["ui_scale"] = facts["ui_scale"]
    for name, probe in probes.items():
        manifest[name] = probe.data
        facts.update(probe.facts)

    results = evaluate_all(build_specs(facts), facts)
    failures = [result for result in results if not result.passed]
    manifest["checks"] = [result.row() for result in results]
    manifest["summary"] = {"checks": len(results), "passed": len(results) - len(failures), "failed": len(failures)}
    manifest["passed"] = not failures
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    _report(manifest, failures)
    if quit_app:
        QTimer.singleShot(0, app.quit)
    return 0 if not failures else 1


def _report(manifest: dict, failures: list[CheckResult]) -> None:
    toolbar, card, inspector = manifest["toolbar"], manifest["theme_card"], manifest["inspector_sections"]
    columns = ", ".join(
        f"{entry['measured']} (delta {entry['delta']})"
        for entry in manifest["columns"]["panels"]
        if entry.get("measured")
    )
    print(f"reference {manifest['window']['width']}x{manifest['window']['height']}")
    print(f"columns: {columns}")
    print(f"settings: {manifest['settings_sheet']['measured']}")
    print(
        f"toolbar: {toolbar['button_count']} buttons "
        f"{toolbar['button_width']}x{toolbar['button_height']}, "
        f"icon {toolbar['icon_size']}, caption {toolbar['caption_pixel_size']}"
    )
    print(f"theme card: {card['card_width']}x{card['card_height']}, caption {card['caption_height']}")
    print(f"inspector: {inspector['header_count']} sections, headers {inspector['header_heights']}")
    summary = manifest["summary"]
    if failures:
        print(f"FIDELITY FAILED: {summary['failed']} of {summary['checks']} checks")
        for failure in failures:
            print(f"  - {failure.message()}")
    else:
        print(f"fidelity checks: all {summary['checks']} passed")
