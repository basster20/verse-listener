"""Built-in themes shipped with VSL.

VSL ships nine built-in Scripture themes assigned to three style presets
(traditional / modern / youth), with defined gradients, fonts, colours, sizes,
line height and reference spacing.

The names, ids and per-card text colours/alignment come from the VSL built-in
theme records; the style fields come from the VSL style preset table.
"""

from __future__ import annotations

from dataclasses import replace

from .model import Theme

#: Background image shipped with VSL, relative to the asset root.
DEMO_BACKGROUND = "backgrounds/aurora.jpg"


def _theme(**overrides) -> Theme:
    base = replace(Theme(), built_in=True)
    return replace(base, **overrides)


def _merge(preset: dict, **overrides) -> dict:
    merged = dict(preset)
    merged.update(overrides)
    return merged


#: traditional: linear-gradient(135deg, #2d1810 0%, #4a3728 100%), Figtree, #f4f4f4, 48/36.
TRADITIONAL = {
    "background_type": "gradient",
    "background_angle": 135.0,
    "background_color": "#2d1810",
    "background_color2": "#4a3728",
    "scripture_family": "Figtree",
    "scripture_size": 48,
    "scripture_color": "#f4f4f4",
    "scripture_line_spacing": 1.625,
    "reference_size": 36,
    "reference_gap": 32,
    "content_width": 0.86,
    "text_area_height": 0.8,
    "shadow_enabled": False,
}

#: modern: linear-gradient(135deg, #0f0f0f 0%, #2a2a2a 100%), Figtree, #ffffff, 60/36.
MODERN = {
    "background_type": "gradient",
    "background_angle": 135.0,
    "background_color": "#0f0f0f",
    "background_color2": "#2a2a2a",
    "scripture_family": "Figtree",
    "scripture_size": 60,
    "scripture_color": "#ffffff",
    "scripture_line_spacing": 1.625,
    "reference_size": 36,
    "reference_gap": 32,
    "content_width": 0.86,
    "text_area_height": 0.8,
    "shadow_enabled": False,
}

#: youth: linear-gradient(135deg, #1e3a8a 0%, #3b82f6 100%), Figtree, #ffffff, 72/48.
YOUTH = {
    "background_type": "gradient",
    "background_angle": 135.0,
    "background_color": "#1e3a8a",
    "background_color2": "#3b82f6",
    "scripture_family": "Figtree",
    "scripture_size": 72,
    "scripture_color": "#ffffff",
    "scripture_line_spacing": 1.625,
    "reference_size": 48,
    "reference_gap": 32,
    "content_width": 0.86,
    "text_area_height": 0.8,
    "shadow_enabled": False,
}


BUILT_IN_THEMES: tuple[Theme, ...] = (
    _theme(id="selah", name="Selah", **TRADITIONAL),
    _theme(
        id="stage-monitor",
        name="Stage monitor",
        **_merge(
            MODERN,
            scripture_color="#111010",
            scripture_alignment="center",
            scripture_case="upper",
        ),
    ),
    _theme(
        id="selah-2",
        name="Selah_2",
        **_merge(
            MODERN,
            scripture_color="#111010",
            scripture_alignment="center",
            scripture_case="upper",
        ),
    ),
    _theme(
        id="uptc",
        name="UPTC",
        **_merge(
            YOUTH,
            scripture_color="#111010",
            scripture_alignment="center",
            scripture_case="upper",
        ),
    ),
    _theme(id="uptl", name="UPTL", **_merge(TRADITIONAL, scripture_case="upper")),
    _theme(id="lower-third", name="Lower third", **_merge(MODERN, scripture_alignment="center")),
    _theme(id="traditional", name="Traditional", **_merge(TRADITIONAL, scripture_alignment="center")),
    _theme(id="modern", name="Modern", **_merge(MODERN, scripture_alignment="center")),
    _theme(id="youth", name="Youth", **_merge(YOUTH, scripture_alignment="center")),
)


def built_in_copy(theme_id: str) -> Theme | None:
    for theme in BUILT_IN_THEMES:
        if theme.id == theme_id:
            return theme.copy()
    return None
