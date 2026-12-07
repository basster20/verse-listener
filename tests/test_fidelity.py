"""Drift-regression tests for the ``--fidelity`` gate.

Two layers are covered:

* the validation layer (``CheckSpec``/``CheckResult``/``evaluate_all`` and the
  probe collectors) as pure Python, against fake item trees;
* the real runner, twice: once against the production QML and once against an
  isolated copy of the QML tree with two deliberate regressions, so the gate is
  proven to detect drift rather than merely confirming today's measurements.

The production QML is never modified: drift tests copy ``qml/`` into ``tmp_path``
and edit the copy.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from vsl.application.design import UI_SCALE_MAX, round_half_up
from vsl.bench import fidelity

ROOT = Path(__file__).resolve().parents[1]
QML = ROOT / "qml"


# ------------------------------------------------------------------- fixtures


class FakeItem:
    """Stand-in for a QQuickItem: objectName, children and readable properties."""

    def __init__(self, object_name: str = "", **props) -> None:
        self._name = object_name
        self._props = dict(props)
        self._children: list[FakeItem] = []

    def add(self, *items: "FakeItem") -> "FakeItem":
        self._children.extend(items)
        return self

    def property(self, name: str):
        return self._name if name == "objectName" else self._props.get(name)

    def childItems(self) -> list["FakeItem"]:
        return self._children

    def width(self) -> float:
        return float(self._props.get("width", 0))

    def height(self) -> float:
        return float(self._props.get("height", 0))


def _tool_button(icon: int = 16, caption: int = 10) -> FakeItem:
    return FakeItem("navToolButton", width=56, height=42).add(
        FakeItem("navToolSurface", color="#211d1c"),
        FakeItem("navToolIcon", size=icon),
        FakeItem("navToolLabel", font={"pixelSize": caption}),
    )


def _toolbar_tree(buttons: int = 5, icon: int = 16, fill: str = "#211d1c") -> FakeItem:
    return FakeItem("root").add(
        FakeItem("toolbarToolGroup", color=fill, width=288, height=42).add(
            *[_tool_button(icon=icon) for _ in range(buttons)]
        )
    )


def _card_tree(card_height: int = 245, caption: int = 56, thumb_height: int = 189) -> FakeItem:
    return FakeItem("root").add(
        FakeItem("themeCard", width=336, height=card_height).add(
            FakeItem("themeCardSurface", radius=10),
            FakeItem("themeCardThumb", width=336, height=thumb_height),
            FakeItem("themeCardCaption", height=caption),
        )
    )


def _inspector_tree(headers: int = 5, header_height: int = 56) -> FakeItem:
    body = FakeItem("sectionBody", topPadding=24, bottomPadding=24, spacing=16)
    root = FakeItem("root")
    for _ in range(headers):
        root.add(
            FakeItem("inspectorSection").add(
                FakeItem("sectionHeader", height=header_height), body
            )
        )
    return root


def _sheet_tree(width: int = 1366, height: int = 843, nav: int = 435):
    return FakeItem("root").add(
        FakeItem("settingsSheetPanel", width=width, height=height),
        FakeItem("settingsNav", width=nav),
    )


def _facts(toolbar=None, card=None, inspector=None) -> dict:
    """A complete, passing fact set (panels and sheet at their reference values)."""

    facts: dict = {}
    for index, (left, right) in enumerate(fidelity.REFERENCE_COLUMNS, start=1):
        facts[f"panel{index}.left"] = left
        facts[f"panel{index}.right"] = right
    facts["settings_sheet.width"] = fidelity.REFERENCE_SHEET["width"]
    facts["settings_sheet.height"] = fidelity.REFERENCE_SHEET["height"]
    facts["settings_sheet.nav_width"] = fidelity.REFERENCE_SHEET["nav"]
    facts.update(fidelity.collect_toolbar(toolbar if toolbar is not None else _toolbar_tree()).facts)
    facts.update(fidelity.collect_theme_card(card if card is not None else _card_tree()).facts)
    facts.update(
        fidelity.collect_inspector(inspector if inspector is not None else _inspector_tree()).facts
    )
    return facts


# ------------------------------------------------------- A. passing behaviour


def test_measurement_within_tolerance_passes() -> None:
    spec = fidelity.CheckSpec("panel1.left", 8, "design_spec §9", tolerance=5)
    result = spec.evaluate(11)

    assert result.passed is True
    assert result.reason is None
    assert result.row() == {
        "id": "panel1.left",
        "source": "design_spec §9",
        "measured": 11,
        "expected": 8,
        "tolerance": 5,
        "passed": True,
    }


def test_exact_measurement_passes() -> None:
    spec = fidelity.CheckSpec("theme_card.caption_height", 56, "design_spec §3")
    assert spec.evaluate(56).passed is True


def test_manifest_row_keeps_measurement_and_expected_value() -> None:
    facts = _facts()
    results = {result.check_id: result for result in fidelity.evaluate_all(fidelity.build_specs(facts), facts)}

    icon = results["toolbar.icon_size"].row()
    assert (icon["measured"], icon["expected"], icon["tolerance"]) == (16, 16, fidelity.TOLERANCE)
    assert icon["source"] == fidelity.SOURCES["tool_icon"]
    assert all(result.passed for result in results.values())


# ------------------------------------------------------- B. failing behaviour


def test_measurement_outside_tolerance_fails_with_specific_detail() -> None:
    spec = fidelity.CheckSpec("toolbar.icon_size", 16, fidelity.SOURCES["tool_icon"], tolerance=2)
    result = spec.evaluate(30)

    assert result.passed is False
    assert result.reason == "drift beyond tolerance"
    message = result.message()
    assert "toolbar.icon_size" in message
    assert "measured 30" in message
    assert "expected 16" in message
    assert "tolerance ±2" in message
    assert fidelity.SOURCES["tool_icon"] in message


def test_exact_check_rejects_wrong_value_case_insensitively_matched() -> None:
    spec = fidelity.CheckSpec(
        "toolbar.button_fill", "#1e1c1c", fidelity.SOURCES["tool_fill"], tolerance=0, comparison=fidelity.EXACT
    )
    assert spec.evaluate("#1E1C1C").passed is True

    wrong = spec.evaluate("#201e1e")
    assert wrong.passed is False
    assert "expected #1e1c1c" in wrong.message()


# ---------------------------------------------------------- C. multiple failures


def test_every_failure_is_reported_and_attributed() -> None:
    facts = _facts(toolbar=_toolbar_tree(icon=30), inspector=_inspector_tree(header_height=60))
    facts["theme_card.caption_height"] = 48

    results = fidelity.evaluate_all(fidelity.build_specs(facts), facts)
    failures = [result for result in results if not result.passed]
    failed_ids = {result.check_id for result in failures}

    assert "toolbar.icon_size" in failed_ids
    assert "theme_card.caption_height" in failed_ids
    assert {"inspector.section0.header_height", "inspector.section4.header_height"} <= failed_ids
    assert len(results) == len(fidelity.build_specs(facts))  # evaluation never stops early

    sources = {result.check_id: result.spec.source for result in failures}
    assert sources["toolbar.icon_size"] == fidelity.SOURCES["tool_icon"]
    assert sources["theme_card.caption_height"] == fidelity.SOURCES["card_caption"]
    assert sources["inspector.section0.header_height"] == fidelity.SOURCES["section_header"]
    assert len({result.message() for result in failures}) == len(failures)


# ------------------------------------------------------- D. boundaries and bad data


def test_tolerance_boundary_is_inclusive() -> None:
    spec = fidelity.CheckSpec("settings_sheet.width", 1366, fidelity.SOURCES["sheet"], tolerance=2)

    assert spec.evaluate(1368).passed is True, "delta exactly at tolerance must pass"
    assert spec.evaluate(1364).passed is True, "negative delta at tolerance must pass"
    assert spec.evaluate(1369).passed is False, "delta beyond tolerance must fail"


def test_missing_measurement_fails_safely() -> None:
    spec = fidelity.CheckSpec("toolbar.icon_size", 16, fidelity.SOURCES["tool_icon"])
    result = spec.evaluate(None)

    assert result.passed is False
    assert result.reason == "not measured"
    assert "expected 16" in result.message()


def test_missing_items_produce_failing_checks_instead_of_an_empty_pass() -> None:
    empty = FakeItem("root")
    facts = {
        **fidelity.collect_toolbar(empty).facts,
        **fidelity.collect_theme_card(empty).facts,
        **fidelity.collect_inspector(empty).facts,
    }
    results = fidelity.evaluate_all(fidelity.build_specs(facts), facts)

    assert results, "a missing subtree must not leave the check list empty"
    assert all(not result.passed for result in results)
    assert {result.reason for result in results} == {"not measured"}


@pytest.mark.parametrize("invalid", ["twenty", True, [24], {"size": 24}])
def test_invalid_measurements_are_rejected(invalid) -> None:
    spec = fidelity.CheckSpec("toolbar.icon_size", 16, fidelity.SOURCES["tool_icon"])
    result = spec.evaluate(invalid)

    assert result.passed is False
    assert result.reason == "non-numeric measurement"


def test_unavailable_expectation_fails() -> None:
    spec = fidelity.CheckSpec("theme_card.height_composition", None, fidelity.SOURCES["card_composition"])
    result = spec.evaluate(245)

    assert result.passed is False
    assert result.reason == "expectation unavailable"


def test_composition_invariant_depends_on_both_parts() -> None:
    facts = _facts(card=_card_tree(card_height=250, thumb_height=189, caption=56))
    results = {result.check_id: result for result in fidelity.evaluate_all(fidelity.build_specs(facts), facts)}

    assert results["theme_card.height_composition"].passed is False
    assert results["theme_card.height_composition"].spec.expected == 245


# --------------------------------------------------------- check-set integrity


def test_check_set_covers_every_measured_group_once() -> None:
    facts = _facts()
    specs = fidelity.build_specs(facts)
    identifiers = [spec.check_id for spec in specs]

    assert len(identifiers) == 26
    assert len(set(identifiers)) == len(identifiers), "check identifiers must be unique"
    assert all(spec.source for spec in specs), "every check needs an evidence source"

    prefixes = {identifier.split(".")[0] for identifier in identifiers}
    assert prefixes == {
        "panel1", "panel2", "panel3", "panel4",
        "toolbar", "theme_card", "inspector", "settings_sheet",
    }
    assert {spec.check_id for spec in specs} >= {
        "panel1.left",
        "toolbar.button_count",
        "toolbar.icon_size",
        "toolbar.caption_pixel_size",
        "toolbar.button_width",
        "theme_card.caption_height",
        "theme_card.radius",
        "inspector.section0.header_height",
        "inspector.body_top_padding",
        "settings_sheet.nav_width",
    }


def test_collectors_preserve_measurement_details() -> None:
    toolbar = fidelity.collect_toolbar(_toolbar_tree()).data
    assert (toolbar["button_count"], toolbar["button_width"], toolbar["button_height"]) == (5, 56, 42)
    assert (toolbar["button_fill"], toolbar["group_width"], toolbar["group_height"]) == ("#211d1c", 288, 42)
    assert toolbar["not_gated"] == ["button_height", "button_fill", "group_width", "group_height"]

    card = fidelity.collect_theme_card(_card_tree()).data
    assert (card["card_width"], card["card_height"], card["caption_height"]) == (336, 245, 56)
    assert card["thumbnail_aspect"] == 1.778
    assert "card_width" in card["not_gated"]

    inspector = fidelity.collect_inspector(_inspector_tree()).data
    assert inspector["header_count"] == 5
    assert inspector["header_heights"] == [56] * 5
    assert inspector["body_top_padding"] == inspector["body_bottom_padding"] == 24


# ------------------------------------------------------------- integration runs


def _operator(root: Path, data_dir: Path):
    from PySide6.QtCore import QUrl
    from PySide6.QtQuick import QQuickView

    from vsl.application.app import AppController

    controller = AppController(root, data_dir, open_outputs=False)
    view = QQuickView()
    view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    view.rootContext().setContextProperty("App", controller)
    view.rootContext().setContextProperty("Design", controller.design)
    view.setSource(QUrl.fromLocalFile(str(root / "qml" / "Main.qml")))
    assert view.status() == QQuickView.Status.Ready, [error.toString() for error in view.errors()]
    view.show()  # a hidden window has no laid-out geometry for the probe to read
    return controller, view


def _run(root: Path, qapp, data_dir: Path, out_dir: Path) -> tuple[int, dict]:
    controller, view = _operator(root, data_dir)
    try:
        code = fidelity.run_fidelity(qapp, controller, view, out_dir, quit_app=False)
    finally:
        view.close()
        view.deleteLater()
    manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
    return code, manifest


def test_runner_passes_on_production_qml(tmp_path: Path, qapp, data_dir: Path) -> None:
    code, manifest = _run(ROOT, qapp, data_dir, tmp_path / "out")

    assert code == 0
    assert manifest["passed"] is True
    assert manifest["summary"] == {"checks": 26, "passed": 26, "failed": 0}
    checks = {check["id"]: check for check in manifest["checks"]}
    # N-1.16: the reference 1919x1079 window runs at the capped interface
    # scale; scaled reference sizes are expected at that scale.
    scale = manifest["ui_scale"]
    assert scale == UI_SCALE_MAX
    assert checks["toolbar.icon_size"]["measured"] == checks["toolbar.icon_size"]["expected"] == round_half_up(16 * scale)
    assert checks["inspector.section0.header_height"]["measured"] == round_half_up(56 * scale)
    assert len(manifest["captures"]) == 6
    assert all(Path(capture["path"]).exists() for capture in manifest["captures"])


def test_runner_detects_real_qml_drift(tmp_path: Path, qapp, data_dir: Path, capsys) -> None:
    # Isolated copy of the QML tree: two deliberate regressions, production untouched.
    root = tmp_path / "root"
    shutil.copytree(QML, root / "qml")
    (root / "assets").mkdir()

    def inject(path: Path, old: str, new: str) -> None:
        text = path.read_text(encoding="utf-8")
        assert old in text, f"drift target missing from {path.name}: {old}"  # never a silent no-op
        path.write_text(text.replace(old, new, 1), encoding="utf-8")

    # Hard-coded sizes that ignore the interface scale: real regressions.
    inject(root / "qml" / "shell" / "NavButton.qml", "size: Math.round(16 * Design.uiScale)", "size: 30")
    inject(root / "qml" / "components" / "Section.qml", "height: Math.round(56 * Design.uiScale)", "height: 60")

    code, manifest = _run(root, qapp, data_dir, tmp_path / "out")
    output = capsys.readouterr().out

    assert code == 1
    assert manifest["passed"] is False
    assert manifest["summary"]["failed"] >= 6

    checks = {check["id"]: check for check in manifest["checks"]}
    icon = checks["toolbar.icon_size"]
    scale = manifest["ui_scale"]
    assert (icon["measured"], icon["expected"], icon["tolerance"], icon["passed"]) == (
        30, round_half_up(16 * scale), 2, False
    )
    assert icon["source"] == fidelity.SOURCES["tool_icon"]
    for index in range(5):
        header = checks[f"inspector.section{index}.header_height"]
        assert (header["measured"], header["expected"], header["passed"]) == (60, round_half_up(56 * scale), False)

    # Every failure is attributable and states measured, expected and tolerance.
    assert "toolbar.icon_size" in output
    assert f"measured 30, expected {round_half_up(16 * scale)} (tolerance ±2)" in output
    assert f"measured 60, expected {round_half_up(56 * scale)} (tolerance ±2)" in output
    assert fidelity.SOURCES["section_header"] in output
    assert "FIDELITY FAILED" in output

    # The drifting files are copies; the production tree is unchanged.
    assert "size: Math.round(16 * Design.uiScale)" in (QML / "shell" / "NavButton.qml").read_text(encoding="utf-8")
    assert "height: Math.round(56 * Design.uiScale)" in (QML / "components" / "Section.qml").read_text(encoding="utf-8")
