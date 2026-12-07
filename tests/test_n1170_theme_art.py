"""N-1.17: gradient colour themes, theme art (gradient + pattern) and the
Settings -> Appearance card layout."""

from __future__ import annotations

import re
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtQuick import QQuickItem, QQuickView
from PySide6.QtTest import QTest

from vsl.application.app import AppController
from vsl.application.design import DesignTokens
from vsl.application.palettes import (
    COLOUR_THEMES,
    PALETTES,
    PATTERN_KINDS,
    THEME_ART,
    normalize_theme_id,
)

ROOT = Path(__file__).resolve().parents[1]
QML = ROOT / "qml"
SHADERS = QML / "components" / "shaders"
HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")

# The seven gradients the gradient themes were built from, first stop to last.
REFERENCE_GRADIENTS = {
    "snow-country": ["#D6DADF", "#C7CDD4", "#9BA2AC", "#59606B", "#252A32"],
    "autumn-ridge": ["#24160F", "#5D2E1C", "#A45631", "#D38D5C", "#EAC08C"],
    "low-tide": ["#C8D5C7", "#86B1AC", "#3E767E", "#173C4A", "#0A1A24"],
    "fuji-morning": ["#F4EAE2", "#ECC8B8", "#C0B7BE", "#7989A7", "#3E5079"],
    "yuzu-grove": ["#F3EFD2", "#E9DEA1", "#CFC770", "#99A454", "#5B6E3B"],
    "indigo-hour": ["#23284F", "#403D6E", "#826897", "#DBA29E", "#F4C09E"],
    "cedar-smoke": ["#1E1A17", "#3A312A", "#685B50", "#A09487", "#CFC8BA"],
}


def _luminance(colour: str) -> float:
    value = colour.lstrip("#")
    channels = [int(value[index:index + 2], 16) / 255 for index in (0, 2, 4)]
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _view(controller: AppController, width: int = 1539, height: int = 780) -> QQuickView:
    view = QQuickView()
    view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    view.rootContext().setContextProperty("App", controller)
    view.rootContext().setContextProperty("Design", controller.design)
    view.setSource(QUrl.fromLocalFile(str(QML / "Main.qml")))
    assert view.status() == QQuickView.Status.Ready, [error.toString() for error in view.errors()]
    view.resize(width, height)
    view.show()
    QTest.qWait(300)
    return view


def _find_all(item, prefix: str) -> list:
    found = []
    if item is None:
        return found
    if str(item.property("objectName") or "").startswith(prefix):
        found.append(item)
    for child in item.childItems():
        found.extend(_find_all(child, prefix))
    return found


def _texts(item) -> list:
    found = []
    for child in item.childItems():
        if child.metaObject().className().startswith("QQuickText"):
            found.append(child)
        found.extend(_texts(child))
    return found


# ------------------------------------------------------------------ data


def test_the_seven_gradient_themes_exist_with_their_source_gradients() -> None:
    ids = [theme["id"] for theme in COLOUR_THEMES]
    assert ids[:5] == ["vsl-original", "modern-slate", "neutral-zinc", "deep-ocean", "warm-sand"]
    for theme_id, stops in REFERENCE_GRADIENTS.items():
        assert theme_id in ids
        assert [stop.upper() for stop in THEME_ART[theme_id]["gradient"]] == stops


def test_every_theme_has_art_and_its_own_pattern() -> None:
    assert set(THEME_ART) == set(PALETTES) == {theme["id"] for theme in COLOUR_THEMES}
    patterns = []
    for theme in COLOUR_THEMES:
        art = THEME_ART[theme["id"]]
        assert len(art["gradient"]) == 5, theme["id"]
        assert all(HEX.match(stop) for stop in art["gradient"]), theme["id"]
        assert art["pattern"] in PATTERN_KINDS, theme["id"]
        assert 2 <= art["patternScale"] <= 32, theme["id"]
        assert 0.05 <= art["backdropStrength"] <= 0.3, theme["id"]
        # The theme list carries the same art for the Appearance cards.
        assert theme["gradient"] == art["gradient"]
        assert theme["pattern"] == art["pattern"]
        assert theme["patternScale"] == art["patternScale"]
        patterns.append(art["pattern"])
    # Twelve themes, twelve patterns: none is shared.
    assert sorted(patterns) == sorted(PATTERN_KINDS)


def test_gradient_themes_draw_their_chrome_from_their_gradient() -> None:
    """Light gradients make light chrome and dark ones dark chrome; the text
    colour sits at the opposite end of the gradient from the panels."""

    light = {"snow-country", "fuji-morning", "yuzu-grove"}
    for theme_id, stops in REFERENCE_GRADIENTS.items():
        palette = PALETTES[theme_id]
        panel = _luminance(palette["bgPanel"])
        text = _luminance(palette["textPrimary"])
        if theme_id in light:
            assert panel > 0.6 and text < 0.05, theme_id
        else:
            assert panel < 0.03 and text > 0.8, theme_id
        assert palette["accent"].lower() in {"#ff5700", "#ff6b00", "#ff6600"}, theme_id


def test_short_names_select_the_gradient_themes() -> None:
    for alias, theme_id in {
        "snow": "snow-country", "autumn": "autumn-ridge", "tide": "low-tide",
        "fuji": "fuji-morning", "yuzu": "yuzu-grove", "indigo": "indigo-hour",
        "cedar": "cedar-smoke", "Low Tide": "low-tide", "Cedar Smoke": "cedar-smoke",
    }.items():
        assert normalize_theme_id(alias) == theme_id


def test_design_tokens_follow_the_active_theme_art() -> None:
    design = DesignTokens()
    assert design.themePattern == THEME_ART["vsl-original"]["pattern"]
    emitted = []
    design.paletteChanged.connect(lambda: emitted.append(True))
    design.set_palette(PALETTES["indigo-hour"], "indigo-hour")
    assert emitted
    assert design.themeGradient == THEME_ART["indigo-hour"]["gradient"]
    assert design.themePattern == "hatch"
    assert design.themePatternScale == THEME_ART["indigo-hour"]["patternScale"]
    assert design.themeBackdropStrength == THEME_ART["indigo-hour"]["backdropStrength"]
    # An unknown palette id keeps working with the default art.
    design.set_palette({}, "future-theme")
    assert design.themePattern == THEME_ART["vsl-original"]["pattern"]


# --------------------------------------------------------------- shader


def test_pattern_ids_agree_between_python_qml_and_the_shader() -> None:
    expected = {kind: index + 1 for index, kind in enumerate(PATTERN_KINDS)}
    art_qml = (QML / "components" / "ThemeArt.qml").read_text(encoding="utf-8")
    in_qml = {name: int(number) for name, number in re.findall(r'"(\w+)":\s*(\d+)', art_qml)}
    assert in_qml == expected
    shader = (SHADERS / "themepattern.frag").read_text(encoding="utf-8")
    branches = {name: int(number) for number, name in re.findall(r"k == (\d+)\) \{\s*// (\w+)", shader)}
    assert branches == expected


def test_compiled_shader_ships_beside_its_source() -> None:
    source = SHADERS / "themepattern.frag"
    compiled = SHADERS / "themepattern.frag.qsb"
    assert source.exists() and compiled.exists()
    assert compiled.stat().st_size > 1000
    assert "shaders/themepattern.frag.qsb" in (QML / "components" / "ThemeArt.qml").read_text(encoding="utf-8")
    # Uniform names the ShaderEffect binds must all be declared in the shader.
    shader = source.read_text(encoding="utf-8")
    for uniform in ("stop0", "stop4", "itemSize", "cellSize", "kind", "strength", "angle",
                    "fill", "radius", "fadeStart", "canvasSize", "windowSpace", "yUp"):
        assert re.search(rf"\b{uniform};", shader), uniform


# ------------------------------------------------------------------- QML


def test_appearance_cards_align_and_keep_their_size_when_selected(qapp, data_dir: Path) -> None:
    controller = AppController(ROOT, data_dir, open_outputs=False)
    view = _view(controller)
    try:
        controller.ui.setSettingsPage(0)
        controller.ui.openOverlay("settings")
        QTest.qWait(300)
        cards = _find_all(view.rootObject(), "colourTheme:")
        assert len(cards) == len(COLOUR_THEMES)

        def geometry():
            rows = {}
            for card in cards:
                texts = _texts(card)
                name = next(text for text in texts if text.property("text") in {
                    theme["name"] for theme in COLOUR_THEMES})
                rows.setdefault(round(card.property("y")), []).append(
                    (card.property("height"), name.mapToItem(card, 0, 0).y()))
            return rows

        before = geometry()
        # Three cards to a row at this size, and every row is filled in order.
        assert sorted(len(row) for row in before.values()) == [3] * (len(COLOUR_THEMES) // 3)
        heights = {height for row in before.values() for height, _ in row}
        name_offsets = {round(offset, 3) for row in before.values() for _, offset in row}
        assert len(heights) == 1, heights
        assert len(name_offsets) == 1, name_offsets

        # Selecting another theme moves the check, not the text.
        controller.appearance.setColourTheme("low-tide")
        QTest.qWait(250)
        assert geometry() == before

        # The description is never cut down to one line by its reserved box.
        for card in cards:
            theme = next(t for t in COLOUR_THEMES if card.property("objectName") == "colourTheme:" + t["id"])
            description = next(text for text in _texts(card) if text.property("text") == theme["description"])
            assert description.property("lineCount") <= 2
            parent = description.parentItem()
            assert description.property("height") <= parent.property("height") + 0.5
        assert not view.errors()
    finally:
        view.close()
        view.deleteLater()


def test_navigation_bar_carries_the_active_theme_pattern(qapp, data_dir: Path) -> None:
    controller = AppController(ROOT, data_dir, open_outputs=False)
    view = _view(controller, 1280, 680)
    try:
        art = view.rootObject().findChild(QQuickItem, "navbarThemeArt")
        assert art is not None
        for theme in COLOUR_THEMES:
            controller.appearance.setColourTheme(theme["id"])
            QTest.qWait(40)
            assert art.property("pattern") == THEME_ART[theme["id"]]["pattern"]
            assert art.property("fill") is False
            # The software renderer (this test) draws no shader and no gradient.
            assert art.property("shaderCapable") is False
            assert art.property("shaderReady") is False
        assert not view.errors()
    finally:
        view.close()
        view.deleteLater()


# ------------------------------------------------------- pattern backdrop


def test_pattern_reaches_every_surface_and_one_switch_hides_it(qapp, data_dir: Path) -> None:
    controller = AppController(ROOT, data_dir, open_outputs=False)
    view = _view(controller, 1280, 680)
    try:
        root = view.rootObject()
        # Panels per workspace; the navigation bar's backdrop is checked on its own.
        for feature, panels in (("scriptures", 7), ("slides", 2), ("themes", 2)):
            controller.ui.setFeature(feature)
            QTest.qWait(120)
            backdrops = [item for item in _find_all(root, "patternBackdrop") if item.isVisible()]
            assert len(backdrops) == panels, (feature, len(backdrops))
            for backdrop in backdrops:
                assert backdrop.property("windowSpace") is True
                assert backdrop.property("fill") is False
                assert backdrop.property("enabled") is False
                assert backdrop.property("pattern") == controller.design.themePattern
        navbar = root.findChild(QQuickItem, "navbarThemeArt")
        assert navbar is not None and navbar.isVisible()

        controller.appearance.setPatternEnabled(False)
        QTest.qWait(80)
        assert not controller.design.themePatternEnabled
        assert not navbar.isVisible()
        assert not [item for item in _find_all(root, "patternBackdrop") if item.property("visible")]

        controller.appearance.setPatternEnabled(True)
        QTest.qWait(80)
        assert navbar.isVisible()
        assert not view.errors()
    finally:
        view.close()
        view.deleteLater()


def test_pattern_switch_persists_and_ignores_bad_values(qapp, data_dir: Path) -> None:
    import json

    from vsl.application.appearance import AppearanceSettings

    design = DesignTokens()
    settings = AppearanceSettings(data_dir, design)
    assert settings.patternEnabled and design.themePatternEnabled
    settings.setPatternEnabled(False)
    payload = json.loads((data_dir / "appearance.json").read_text(encoding="utf-8"))
    assert payload["theme_pattern"] is False

    reopened_design = DesignTokens()
    reopened = AppearanceSettings(data_dir, reopened_design)
    assert reopened.patternEnabled is False
    assert reopened_design.themePatternEnabled is False

    reopened.reset()
    assert reopened.patternEnabled is True

    payload["theme_pattern"] = "no"
    (data_dir / "appearance.json").write_text(json.dumps(payload), encoding="utf-8")
    assert AppearanceSettings(data_dir, DesignTokens()).patternEnabled is True


def test_appearance_page_offers_the_pattern_switch(qapp, data_dir: Path) -> None:
    controller = AppController(ROOT, data_dir, open_outputs=False)
    view = _view(controller)
    try:
        controller.ui.setSettingsPage(0)
        controller.ui.openOverlay("settings")
        QTest.qWait(250)
        toggle = view.rootObject().findChild(QQuickItem, "themePatternToggle")
        assert toggle is not None and toggle.property("checked") is True
        toggle.toggled.emit(False)
        QTest.qWait(80)
        assert controller.appearance.patternEnabled is False
        assert toggle.property("checked") is False
    finally:
        view.close()
        view.deleteLater()
