"""N-1.11.0H appearance: palettes, persistence and workspace modes."""

from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtQuick import QQuickView
from PySide6.QtTest import QTest

from vsl.application.app import AppController
from vsl.application.appearance import SCHEMA_VERSION, AppearanceSettings
from vsl.application.design import DesignTokens
from vsl.application.palettes import COLOUR_THEMES, PALETTES, WORKSPACE_MODES
from vsl.bench.samples import SAMPLE_VERSES

ROOT = Path(__file__).resolve().parents[1]
QML = ROOT / "qml"

REQUIRED_ROLES = {
    "bgDeep", "bgApp", "bgPanel", "surface1", "surface2", "surface3",
    "borderSubtle", "buttonBg", "buttonHover", "buttonPressed", "buttonBorder",
    "inputBg", "inputBorder", "focusRing", "monitorBg", "monitorBorder",
    "textPrimary", "textSecondary", "textTertiary", "textDisabled",
    "accent", "accentPress", "accentDisabled", "accentSoft", "live", "success",
    "dangerBg", "dangerHover", "dangerBorder", "toolbarGroup",
}


def _relative_luminance(colour: str) -> float:
    value = colour.lstrip("#")
    channels = [int(value[index:index + 2], 16) / 255 for index in (0, 2, 4)]
    linear = [
        channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4
        for channel in channels
    ]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _contrast(first: str, second: str) -> float:
    high, low = sorted((_relative_luminance(first), _relative_luminance(second)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def _controller(data_dir: Path) -> AppController:
    return AppController(ROOT, data_dir, open_outputs=False)


def _find_all(item, prefix: str) -> list:
    found = []
    if item is None:
        return found
    if str(item.property("objectName") or "").startswith(prefix):
        found.append(item)
    for child in item.childItems():
        found.extend(_find_all(child, prefix))
    return found


def _find(item, name: str):
    found = _find_all(item, name)
    return next((entry for entry in found if entry.property("objectName") == name), None)


def test_every_palette_defines_the_full_semantic_system() -> None:
    assert [theme["id"] for theme in COLOUR_THEMES] == [
        "vsl-original", "modern-slate", "neutral-zinc", "deep-ocean", "warm-sand",
        "snow-country", "autumn-ridge", "low-tide", "fuji-morning", "yuzu-grove",
        "indigo-hour", "cedar-smoke",
    ]
    assert [mode["id"] for mode in WORKSPACE_MODES] == ["standard", "focus", "compact"]
    for theme in COLOUR_THEMES:
        palette = PALETTES[theme["id"]]
        assert REQUIRED_ROLES <= set(palette), theme["id"]
        assert palette["accent"].lower() in {"#ff5700", "#ff6b00", "#ff6600"}
        assert theme["preview"]["accent"] == palette["accent"]


DEPTH_ROLES = {
    "panelTop", "panelBottom", "buttonTop", "buttonBottom", "highlight", "shadow",
    "scrollTrack", "scrollThumb", "scrollThumbHover", "scrollThumbPress", "scrollBorder",
    "transcriptBg", "transcriptActive", "transcriptHistory", "confidence",
}


def test_restored_depth_and_scrollbar_contrast_in_every_palette() -> None:
    """The restored depth roles stay measurable, not merely declared."""

    for theme in COLOUR_THEMES:
        palette = PALETTES[theme["id"]]
        assert DEPTH_ROLES <= set(palette), theme["id"]
        # The thumb must never disappear into its track or its panel.
        assert _contrast(palette["scrollThumb"], palette["scrollTrack"]) >= 3.0, theme["id"]
        assert _contrast(palette["scrollThumb"], palette["bgPanel"]) >= 2.8, theme["id"]
        assert _contrast(palette["scrollThumbHover"], palette["scrollThumb"]) >= 1.15, theme["id"]
        assert _contrast(palette["scrollThumbPress"], palette["scrollTrack"]) >= 4.0, theme["id"]
        assert _contrast(palette["scrollBorder"], palette["scrollTrack"]) >= 1.5, theme["id"]
        # Working transcript text and confidence figures stay strongly readable.
        assert _contrast(palette["transcriptActive"], palette["transcriptBg"]) >= 12.0, theme["id"]
        assert _contrast(palette["transcriptHistory"], palette["transcriptBg"]) >= 7.0, theme["id"]
        assert _contrast(palette["confidence"], palette["bgPanel"]) >= 4.5, theme["id"]


def test_scrollbars_use_one_shared_style() -> None:
    """Every scrollbar is the shared component, never an inline anonymous one."""

    offenders = []
    for path in QML.rglob("*.qml"):
        if path.name == "VslScrollBar.qml":
            continue
        text = path.read_text(encoding="utf-8")
        if "ScrollBar.vertical: ScrollBar" in text or "ScrollBar.horizontal: ScrollBar" in text:
            offenders.append(path.name)
    assert offenders == [], offenders


def test_text_and_control_contrast_is_readable_in_every_palette() -> None:
    for theme in COLOUR_THEMES:
        palette = PALETTES[theme["id"]]
        for foreground in ("textPrimary", "textSecondary", "textTertiary"):
            assert _contrast(palette[foreground], palette["bgPanel"]) >= 4.5, (
                theme["id"], foreground, "panel",
            )
            assert _contrast(palette[foreground], palette["bgApp"]) >= 4.5, (
                theme["id"], foreground, "background",
            )
        assert _contrast(palette["textPrimary"], palette["buttonBg"]) >= 4.5
        assert _contrast(palette["textPrimary"], palette["inputBg"]) >= 4.5
        assert _contrast(palette["buttonBg"], palette["bgPanel"]) >= 1.2
        assert _contrast(palette["buttonHover"], palette["buttonBg"]) >= 1.08
        assert _contrast(palette["buttonHover"], palette["bgPanel"]) >= 1.3
        assert _contrast(palette["borderSubtle"], palette["bgPanel"]) >= 1.15
        # The program canvas keeps its own light text role; a light chrome
        # palette must not force its dark UI secondary onto that dark canvas.
        assert _contrast(palette["monitorText"], palette["monitorBg"]) >= 7.0


def test_new_install_defaults_to_vsl_original_and_standard(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    assert controller.appearance.colourTheme == "vsl-original"
    assert controller.appearance.colourThemeName == "LVX Original — Enhanced"
    assert controller.appearance.workspaceMode == "standard"
    assert controller.design.bgApp == PALETTES["vsl-original"]["bgApp"]
    assert not (data_dir / "appearance.json").exists()


def test_changing_appearance_does_not_touch_the_presentation_theme(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    controller.themes.selectById("uptc")
    presentation_theme = controller.themes.activeTheme.themeName
    controller.presentation.present(SAMPLE_VERSES[1])

    for theme in ("modern-slate", "neutral-zinc", "deep-ocean", "warm-sand", "vsl-original"):
        controller.appearance.setColourTheme(theme)

    assert controller.themes.activeTheme.themeName == presentation_theme
    assert controller.presentation.reference == SAMPLE_VERSES[1].reference


def test_selection_updates_live_tokens_and_persists_atomically(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    controller.appearance.setColourTheme("modern-slate")
    controller.appearance.setWorkspaceMode("focus")

    assert controller.design.paletteId == "modern-slate"
    assert controller.design.bgPanel == PALETTES["modern-slate"]["bgPanel"]
    assert controller.design.workspaceMode == "focus"
    assert controller.design.panelPadding == 16

    path = data_dir / "appearance.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload == {
        "schema_version": SCHEMA_VERSION,
        "colour_theme": "modern-slate",
        "workspace_mode": "focus",
        "theme_pattern": True,
    }
    assert not list(data_dir.glob("appearance.json.tmp"))

    restored = _controller(data_dir)
    assert restored.appearance.colourTheme == "modern-slate"
    assert restored.appearance.workspaceMode == "focus"
    assert restored.design.bgApp == PALETTES["modern-slate"]["bgApp"]


def test_warm_sand_is_a_complete_light_palette_with_a_dark_program_canvas() -> None:
    palette = PALETTES["warm-sand"]
    assert palette["bgApp"].lower() == "#fcfaf8"
    assert palette["bgPanel"].lower() == "#f4f0ea"
    assert palette["borderSubtle"].lower() == "#e6dfd3"
    assert palette["inputBg"].lower() == "#ebe5db"
    assert palette["buttonBg"].lower() == "#d8d0c5"
    assert palette["textPrimary"].lower() == "#2d2a26"
    assert palette["accent"].lower() == "#ff6600"
    assert palette["live"].lower() == "#e63946"
    # The congregation canvas stays matte espresso, not cream.
    assert palette["monitorBg"].lower() == "#2d2a26"
    assert _contrast(palette["monitorText"], palette["monitorBg"]) >= 7.0
    assert _contrast(palette["scrollThumb"], palette["scrollTrack"]) >= 3.0


def test_warm_sand_selection_applies_live_and_survives_restart(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    changed = []
    controller.design.paletteChanged.connect(lambda: changed.append(controller.design.paletteId))

    controller.appearance.setColourTheme("warm-sand")

    assert changed == ["warm-sand"]
    assert controller.appearance.colourThemeName == "Warm Sand"
    assert controller.design.bgApp == "#FCFAF8"
    assert controller.design.textPrimary == "#2D2A26"
    assert controller.design.monitorBg == "#2D2A26"

    payload = json.loads((data_dir / "appearance.json").read_text(encoding="utf-8"))
    assert payload["colour_theme"] == "warm-sand"

    restored = _controller(data_dir)
    assert restored.appearance.colourTheme == "warm-sand"
    assert restored.design.bgPanel == "#F4F0EA"


def test_older_keys_migrate_and_invalid_values_are_preserved_safely(qapp, data_dir: Path) -> None:
    (data_dir / "appearance.json").write_text(
        json.dumps({"theme": "Neutral Zinc", "display_mode": "Compact"}),
        encoding="utf-8",
    )
    migrated = _controller(data_dir)
    assert migrated.appearance.colourTheme == "neutral-zinc"
    assert migrated.appearance.workspaceMode == "compact"

    (data_dir / "appearance.json").write_text("{not json", encoding="utf-8")
    repaired = _controller(data_dir)
    assert repaired.appearance.colourTheme == "vsl-original"
    assert repaired.appearance.workspaceMode == "standard"
    assert repaired.appearance.message
    # The presentation theme store is independent and still loads.
    assert repaired.themes.activeTheme is not None


def test_design_tokens_reject_unknown_palette_keys_safely() -> None:
    design = DesignTokens()
    before = design.bgPanel
    design.set_palette({"buttonBg": "#123456", "unknownRole": "#ffffff"}, "test")
    assert design.buttonBg == "#123456"
    assert design.bgPanel == before
    with_unknown = DesignTokens()
    with_unknown.set_palette({"futureRole": "#ffffff"}, "test")
    assert with_unknown.bgPanel == before


def test_appearance_qml_offers_all_choices_and_switches_live(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    view = QQuickView()
    view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    view.rootContext().setContextProperty("App", controller)
    view.rootContext().setContextProperty("Design", controller.design)
    view.setSource(QUrl.fromLocalFile(str(QML / "Main.qml")))
    assert view.status() == QQuickView.Status.Ready, [error.toString() for error in view.errors()]
    view.resize(1440, 900)
    view.show()
    QTest.qWait(300)

    controller.ui.setSettingsPage(1)
    controller.ui.openOverlay("settings")
    QTest.qWait(300)
    assert _find(view.rootObject(), "appearancePage") is not None
    assert len(_find_all(view.rootObject(), "colourTheme:")) == len(COLOUR_THEMES)
    assert len(_find_all(view.rootObject(), "workspaceMode:")) == 3

    previous_background = controller.design.bgApp
    controller.appearance.setColourTheme("deep-ocean")
    QTest.qWait(220)
    assert controller.design.bgApp == PALETTES["deep-ocean"]["bgApp"]
    assert controller.design.bgApp != previous_background

    controller.appearance.setColourTheme("neutral-zinc")
    QTest.qWait(220)
    assert controller.design.bgApp == PALETTES["neutral-zinc"]["bgApp"]

    view.close()
    view.deleteLater()


def test_focus_mode_rebalances_without_resetting_selection(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    controller.ui.setFeature("scriptures")
    controller.presentation.present(SAMPLE_VERSES[2])
    controller.workspace.selectBibleBook("John")
    selected_book = controller.workspace.bibleBook
    assert selected_book

    view = QQuickView()
    view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    view.rootContext().setContextProperty("App", controller)
    view.rootContext().setContextProperty("Design", controller.design)
    view.setSource(QUrl.fromLocalFile(str(QML / "Main.qml")))
    assert view.status() == QQuickView.Status.Ready, [error.toString() for error in view.errors()]
    view.resize(1440, 900)
    view.show()
    QTest.qWait(350)

    transcript = _find(view.rootObject(), "panel:transcript")
    detections = _find(view.rootObject(), "panel:detections")
    assert transcript is not None and detections is not None
    standard_transcript = transcript.property("width")
    standard_detections = detections.property("width")

    controller.appearance.setWorkspaceMode("focus")
    QTest.qWait(350)
    focus_transcript = transcript.property("width")
    focus_detections = detections.property("width")
    assert focus_transcript > standard_transcript
    assert focus_detections < standard_detections
    assert controller.workspace.bibleBook == selected_book
    assert controller.presentation.reference == SAMPLE_VERSES[2].reference
    assert controller.ui.feature == "scriptures"

    controller.appearance.setWorkspaceMode("compact")
    QTest.qWait(350)
    assert controller.design.panelPadding == 12
    # Compact uses the same saved proportions; only margins and gutters change.
    assert abs(transcript.property("width") - standard_transcript) < 8
    assert controller.presentation.reference == SAMPLE_VERSES[2].reference
    assert controller.workspace.bibleBook == selected_book

    view.close()
    view.deleteLater()


def test_every_theme_and_mode_combination_applies_without_reloading(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    controller.ui.setFeature("scriptures")
    controller.presentation.present(SAMPLE_VERSES[2])
    original_splits = (
        controller.layout.outer,
        tuple(controller.layout.topColumns),
        controller.layout.bottom,
        controller.layout.rightRows,
    )
    view = QQuickView()
    view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    view.rootContext().setContextProperty("App", controller)
    view.rootContext().setContextProperty("Design", controller.design)
    view.setSource(QUrl.fromLocalFile(str(QML / "Main.qml")))
    assert view.status() == QQuickView.Status.Ready, [error.toString() for error in view.errors()]
    view.resize(1440, 900)
    view.show()
    QTest.qWait(300)

    for theme in COLOUR_THEMES:
        controller.appearance.setColourTheme(theme["id"])
        for mode in WORKSPACE_MODES:
            controller.appearance.setWorkspaceMode(mode["id"])
            QTest.qWait(90)
            palette = PALETTES[theme["id"]]
            assert controller.appearance.colourTheme == theme["id"]
            assert controller.appearance.workspaceMode == mode["id"]
            assert controller.design.paletteId == theme["id"]
            assert controller.design.bgPanel == palette["bgPanel"]
            assert controller.design.buttonBg == palette["buttonBg"]
            assert controller.design.workspaceGutter == (4 if mode["id"] == "compact" else 6)
            assert controller.design.panelHeaderHeight == controller.design.scaled(46 if mode["id"] == "compact" else 57)
            assert controller.presentation.reference == SAMPLE_VERSES[2].reference
            transcript = _find(view.rootObject(), "panel:transcript")
            assert transcript is not None and transcript.property("width") > 0

    assert (
        controller.layout.outer,
        tuple(controller.layout.topColumns),
        controller.layout.bottom,
        controller.layout.rightRows,
    ) == original_splits
    assert not view.errors()
    view.close()
    view.deleteLater()


def test_appearance_store_can_be_constructed_before_ui(qapp, data_dir: Path) -> None:
    design = DesignTokens()
    settings = AppearanceSettings(data_dir, design)
    settings.setColourTheme("deep-ocean")
    settings.setWorkspaceMode("compact")
    design_two = DesignTokens()
    reopened = AppearanceSettings(data_dir, design_two)
    assert reopened.colourTheme == "deep-ocean"
    assert reopened.workspaceMode == "compact"
    assert design_two.monitorBg == PALETTES["deep-ocean"]["monitorBg"]
    assert design_two.compactWorkspace
