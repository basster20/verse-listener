"""Theme serialisation, validation and live-model behaviour."""

from __future__ import annotations

from dataclasses import replace

import pytest

from vsl.themes.builtin import BUILT_IN_THEMES
from vsl.themes.model import SCHEMA_VERSION, Theme, ThemeModel


def test_round_trip_preserves_every_property() -> None:
    source = BUILT_IN_THEMES[2]
    restored = Theme.from_dict(source.to_dict())
    assert restored.to_dict() == source.to_dict()
    assert restored.issues == []


def test_document_shape_matches_schema() -> None:
    document = BUILT_IN_THEMES[0].to_dict()
    assert document["schema_version"] == SCHEMA_VERSION
    assert set(document) == {
        "schema_version",
        "id",
        "name",
        "background",
        "navigation",
        "scripture",
        "reference",
        "layout",
        "effects",
    }
    # The Selah theme is a 135 degree gradient (traditional preset).
    assert document["background"]["type"] == "gradient"
    assert document["scripture"]["font_size"] > 0
    assert 0 < document["layout"]["content_width"] <= 1


def test_invalid_values_are_repaired_and_reported() -> None:
    theme = Theme.from_dict(
        {
            "id": "broken",
            "name": "Broken",
            "background": {"type": "video", "color": "periwinkle"},
            "scripture": {"font_size": 9000, "font_weight": 555, "alignment": "diagonal"},
            "reference": {"position": "sideways"},
            "layout": {"content_width": 4.2, "text_area_height": -1},
            "effects": {"shadow": {"opacity": 12}},
        }
    )
    assert theme.background_type == "solid"
    assert theme.background_color.startswith("#")
    assert theme.scripture_size <= 140
    assert theme.scripture_weight in {"medium", "semibold"}
    assert theme.scripture_alignment == "center"
    assert theme.reference_position == "below"
    assert theme.content_width == 1.0
    assert theme.text_area_height == 0.2
    assert theme.shadow_opacity == 1.0
    assert theme.issues, "repairs must be reported, not silent"


def test_missing_sections_use_defaults() -> None:
    theme = Theme.from_dict({"id": "minimal", "name": "Minimal"})
    default = Theme()
    assert theme.background_type == default.background_type
    assert theme.scripture_size == default.scripture_size
    assert theme.content_width == default.content_width


def test_future_schema_is_loaded_not_rejected() -> None:
    theme = Theme.from_dict({"schema_version": 99, "id": "future", "name": "Future"})
    assert theme.id == "future"
    assert theme.schema_version == 99
    assert theme.scripture_size > 0
    assert any("newer" in issue for issue in theme.issues)


def test_colour_normalisation() -> None:
    theme = Theme.from_dict({"scripture": {"color": "#ABC"}})
    assert theme.scripture_color == "#aabbcc"


def test_alerts_navigation_background_round_trips() -> None:
    theme = Theme(alerts_nav_color="#123456")
    document = theme.to_dict()
    assert document["navigation"]["alerts_background"] == "#123456"
    restored = Theme.from_dict(document)
    assert restored.alerts_nav_color == "#123456"
    assert restored.issues == []


def test_alerts_navigation_background_defaults_to_the_shared_surface() -> None:
    assert Theme().alerts_nav_color == ""
    assert Theme.from_dict({}).alerts_nav_color == ""
    repaired = Theme.from_dict({"navigation": {"alerts_background": "purple"}})
    assert repaired.alerts_nav_color == ""
    assert repaired.issues, "an invalid override must be reported, not stored"


def test_model_emits_one_signal_per_change(qapp) -> None:
    model = ThemeModel(BUILT_IN_THEMES[0])
    seen: list[int] = []
    model.fontSizeChanged.connect(lambda: seen.append(model.fontSize))
    model.fontSize = 61
    model.fontSize = 61  # unchanged: no second emission
    assert seen == [61]
    assert model.dirty is True


def test_model_clamps_and_keeps_bindings_safe(qapp) -> None:
    model = ThemeModel(BUILT_IN_THEMES[0])
    model.contentWidth = 3.0
    assert model.contentWidth == 1.0
    model.overlayOpacity = -1.0
    assert model.overlayOpacity == 0.0
    model.textAlignment = 99
    assert model.textAlignment == 2


def test_load_resets_dirty_and_all_values(qapp) -> None:
    model = ThemeModel(BUILT_IN_THEMES[0])
    model.fontSize = 80
    assert model.dirty
    original = replace(BUILT_IN_THEMES[1])
    model.load(original)
    assert model.dirty is False
    assert model.fontSize == original.scripture_size
    assert model.themeName == original.name


def test_font_fallback_is_reflected_in_model(qapp) -> None:
    theme = replace(BUILT_IN_THEMES[0], scripture_family="Georgia")
    model = ThemeModel(theme)
    model.set_family_resolver(lambda requested: "Figtree" if requested != "Figtree" else requested)
    assert model.fontFamily == "Georgia"
    assert model.resolvedFontFamily == "Figtree"


@pytest.mark.parametrize("theme", BUILT_IN_THEMES, ids=[theme.id for theme in BUILT_IN_THEMES])
def test_built_in_themes_are_valid(theme: Theme) -> None:
    document = theme.to_dict()
    restored = Theme.from_dict(document)
    assert restored.issues == []
    assert document["name"] == theme.name
    assert document["layout"]["content_width"] >= 0.25
