"""N-1.11.0H tranche: settings persistence and presentation controls.

Every check here is about the *path*, not the control: authoritative model ->
persistence document -> a second object built from that document (standing in
for a fresh process) -> the runtime consumer.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from vsl.outputs.config import (
    DEFAULT_HEIGHT,
    DEFAULT_WIDTH,
    OutputConfiguration,
    OutputRepository,
)
from vsl.presentation.models import Verse
from vsl.presentation.state import PresentationService
from vsl.themes.model import ThemeModel
from vsl.themes.store import ThemeRepository, ThemeStore

ROOT = Path(__file__).resolve().parents[1]
DESIGNER_THEME = "Youth"


def make_store(data_dir: Path) -> ThemeStore:
    return ThemeStore(ThemeRepository(data_dir / "themes.json"), ThemeModel())


def make_presentation(data_dir: Path) -> PresentationService:
    return PresentationService(preference_path=data_dir / "alert-preferences.json")


def make_output(data_dir: Path) -> OutputConfiguration:
    return OutputConfiguration(OutputRepository(data_dir / "outputs.json"))


def theme_index(store: ThemeStore, name: str) -> int:
    for index, theme in enumerate(store.all_themes()):
        if theme.name == name:
            return index
    raise AssertionError(f"missing theme {name}")


# --------------------------------------------------------------- theme designer


def test_selected_theme_survives_a_new_store(qapp, data_dir: Path) -> None:
    store = make_store(data_dir)
    index = theme_index(store, DESIGNER_THEME)
    store.select(index)
    chosen = store.activeId
    assert chosen and chosen != "selah"

    reopened = make_store(data_dir)
    assert reopened.activeId == chosen
    assert reopened.activeTheme.themeName == DESIGNER_THEME


def test_designer_edit_survives_restart_through_flush(qapp, data_dir: Path) -> None:
    store = make_store(data_dir)
    index = theme_index(store, DESIGNER_THEME)
    store.select(index)
    store.activeTheme.fontSize = 92
    store.activeTheme.textColor = "#ffd9a0"
    store.activeTheme.backgroundColor = "#101418"
    shipped_size = store.all_themes()[index].scripture_size
    assert shipped_size != 92

    store.flush()

    reopened = make_store(data_dir)
    assert reopened.activeId == store.activeId
    assert reopened.activeTheme.fontSize == 92
    assert reopened.activeTheme.textColor == "#ffd9a0"
    assert reopened.activeTheme.backgroundColor == "#101418"
    # The shipped palette itself is still code: only the draft changed.
    assert reopened.all_themes()[theme_index(reopened, DESIGNER_THEME)].scripture_size == shipped_size


def test_designer_edits_are_isolated_per_theme(qapp, data_dir: Path) -> None:
    store = make_store(data_dir)
    first = theme_index(store, DESIGNER_THEME)
    other = theme_index(store, "Stage monitor")
    other_size = store.all_themes()[other].scripture_size

    store.select(first)
    store.activeTheme.fontSize = 96
    store.flush()

    store.select(other)
    assert store.activeTheme.fontSize == other_size
    store.select(first)
    assert store.activeTheme.fontSize == 96

    reopened = make_store(data_dir)
    assert reopened.activeTheme.fontSize == 96
    assert reopened.all_themes()[theme_index(reopened, "Stage monitor")].scripture_size == other_size


def test_switching_themes_keeps_each_customisation(qapp, data_dir: Path) -> None:
    store = make_store(data_dir)
    first = theme_index(store, DESIGNER_THEME)
    second = theme_index(store, "Traditional")
    store.select(first)
    store.activeTheme.fontSize = 84
    store.flush()
    store.select(second)
    store.activeTheme.backgroundColor = "#123456"
    store.flush()

    reopened = make_store(data_dir)
    reopened.select(first)
    assert reopened.activeTheme.fontSize == 84
    reopened.select(second)
    assert reopened.activeTheme.backgroundColor == "#123456"


def test_save_changes_commits_a_copy_and_clears_the_draft(qapp, data_dir: Path) -> None:
    store = make_store(data_dir)
    store.select(theme_index(store, DESIGNER_THEME))
    store.activeTheme.fontSize = 66
    store.saveActive()

    document = json.loads((data_dir / "themes.json").read_text(encoding="utf-8"))
    assert any(entry["scripture"]["font_size"] == 66 for entry in document["themes"])
    assert not document["drafts"], "a committed theme must not keep a draft"
    reopened = make_store(data_dir)
    assert reopened.activeTheme.fontSize == 66


def test_unknown_saved_theme_falls_back_to_the_first(qapp, data_dir: Path) -> None:
    (data_dir / "themes.json").write_text(
        json.dumps({"schema_version": 1, "active_id": "missing-theme", "themes": []}),
        encoding="utf-8",
    )
    store = make_store(data_dir)
    assert store.activeId == "selah"


def test_draft_for_an_unknown_theme_is_ignored(qapp, data_dir: Path) -> None:
    (data_dir / "themes.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "active_id": "selah",
                "themes": [],
                "drafts": {"ghost": {"id": "ghost", "name": "Ghost", "scripture": {"font_size": 99}}},
            }
        ),
        encoding="utf-8",
    )
    store = make_store(data_dir)
    assert store.activeId == "selah"
    assert store.activeTheme.fontSize == 48


def test_invalid_draft_values_are_normalised(qapp, data_dir: Path) -> None:
    (data_dir / "themes.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "active_id": "selah",
                "themes": [],
                "drafts": {"selah": {"id": "selah", "scripture": {"font_size": "huge", "color": "nope"}}},
            }
        ),
        encoding="utf-8",
    )
    store = make_store(data_dir)
    assert store.activeTheme.fontSize == 48  # clamped back to the shipped value
    assert store.activeTheme.textColor.startswith("#")


def test_theme_switch_does_not_touch_other_settings(qapp, data_dir: Path) -> None:
    store = make_store(data_dir)
    presentation = make_presentation(data_dir)
    output = make_output(data_dir)
    presentation.setAlertFontSize(58)
    presentation.setAlertSpeed(120.0)
    output.selectPreset("1280x720")

    store.select(theme_index(store, DESIGNER_THEME))
    store.activeTheme.fontSize = 70
    store.flush()

    assert presentation.alertFontSize == 58
    assert presentation.alertSpeed == pytest.approx(120.0)
    assert (output.width, output.height) == (1280, 720)


# ------------------------------------------------------------- output resolution


def test_preset_resolution_survives_a_new_configuration(qapp, data_dir: Path) -> None:
    output = make_output(data_dir)
    assert output.selectPreset("1280x720") is True

    reopened = make_output(data_dir)
    assert (reopened.width, reopened.height) == (1280, 720)
    assert reopened.preset == "1280x720"


def test_custom_resolution_survives_a_new_configuration(qapp, data_dir: Path) -> None:
    output = make_output(data_dir)
    assert output.applyResolution(1600, 1000) is True
    assert output.preset == "custom"

    reopened = make_output(data_dir)
    assert (reopened.width, reopened.height) == (1600, 1000)
    assert reopened.customWidth == 1600 and reopened.customHeight == 1000


def test_unsupported_saved_resolution_is_reported_and_replaced(qapp, data_dir: Path) -> None:
    (data_dir / "outputs.json").write_text(
        json.dumps({"schema_version": 1, "resolution": {"width": 99999, "height": 99999}}),
        encoding="utf-8",
    )
    output = make_output(data_dir)
    assert (output.width, output.height) == (DEFAULT_WIDTH, DEFAULT_HEIGHT)
    assert "not supported" in output.message
    # The unusable preference is not silently written back over a good one.
    document = json.loads((data_dir / "outputs.json").read_text(encoding="utf-8"))
    assert document["resolution"] == {"width": 99999, "height": 99999}


def test_resolution_change_does_not_touch_other_settings(qapp, data_dir: Path) -> None:
    store = make_store(data_dir)
    presentation = make_presentation(data_dir)
    presentation.setAlertFontSize(52)
    presentation.setAlertSpeed(95.0)
    store.select(theme_index(store, DESIGNER_THEME))
    store.activeTheme.fontSize = 68
    store.flush()
    active = store.activeId

    output = make_output(data_dir)
    output.selectPreset("3840x2160")

    reopened_store = make_store(data_dir)
    reopened_presentation = make_presentation(data_dir)
    assert reopened_store.activeId == active
    assert reopened_store.activeTheme.fontSize == 68
    assert reopened_presentation.alertFontSize == 52
    assert reopened_presentation.alertSpeed == pytest.approx(95.0)


# ------------------------------------------- scrolling text size and scroll speed


def test_text_size_and_scroll_speed_survive_a_new_service(qapp, data_dir: Path) -> None:
    presentation = make_presentation(data_dir)
    presentation.setAlertFontSize(64)
    presentation.setAlertSpeed(150.0)

    reopened = make_presentation(data_dir)
    assert reopened.alertFontSize == 64
    assert reopened.alertSpeed == pytest.approx(150.0)


def test_configuring_a_message_keeps_the_chosen_typography(qapp, data_dir: Path) -> None:
    presentation = make_presentation(data_dir)
    presentation.setAlertFontSize(64)
    presentation.setAlertSpeed(150.0)

    # The old default arguments (40 px / 80 px/s) used to overwrite both values.
    assert presentation.configureAlert("Welcome to church") is True
    assert presentation.alertFontSize == 64
    assert presentation.alertSpeed == pytest.approx(150.0)

    assert presentation.configureAlert("Second message", 200.0, 32) is True
    assert presentation.alertFontSize == 32
    assert presentation.alertSpeed == pytest.approx(200.0)


def test_text_size_and_speed_are_clamped_and_persisted(qapp, data_dir: Path) -> None:
    presentation = make_presentation(data_dir)
    presentation.setAlertFontSize(9999)
    presentation.setAlertSpeed(9999.0)
    assert presentation.alertFontSize == 96
    assert presentation.alertSpeed == pytest.approx(400.0)

    presentation.setAlertFontSize(1)
    presentation.setAlertSpeed(1.0)
    assert presentation.alertFontSize == 16
    assert presentation.alertSpeed == pytest.approx(10.0)

    reopened = make_presentation(data_dir)
    assert reopened.alertFontSize == 16
    assert reopened.alertSpeed == pytest.approx(10.0)


def test_typography_controls_never_insert_scripture(qapp, data_dir: Path) -> None:
    presentation = make_presentation(data_dir)
    assert presentation.hasContent is False

    presentation.setAlertFontSize(58)
    presentation.setAlertSpeed(135.0)
    presentation.configureAlert("Service begins soon")
    presentation.startAlert()
    presentation.stopAlert()

    assert presentation.hasContent is False
    assert presentation.reference == ""
    assert presentation.text == ""
    assert presentation.snapshot().reference == ""


# ------------------------------------------------------- runtime consumer (QML)


@pytest.fixture()
def controller(qapp, data_dir: Path):
    from vsl.application.app import AppController

    instance = AppController(ROOT, data_dir, open_outputs=False)
    yield instance
    instance._themes.flush()


def test_renderer_follows_the_configured_resolution(controller) -> None:
    assert controller.output.applyResolution(1280, 720) is True
    image = controller._broadcast_renderer.grab_image()
    assert image is not None
    assert (image.width(), image.height()) == (1280, 720)

    assert controller.output.applyResolution(1920, 1080) is True
    image = controller._broadcast_renderer.grab_image()
    assert image is not None
    assert (image.width(), image.height()) == (1920, 1080)


def test_theme_text_size_reaches_the_shared_renderer(controller) -> None:
    canvas = controller._broadcast_renderer.canvas_item()
    assert canvas is not None
    verse_item = canvas.findChild(object, "verseText")
    assert verse_item is not None

    controller.themes.activeTheme.fontSize = 64
    controller.presentation.present(Verse(reference="Psalms 23:1", text="The LORD is my shepherd."))
    qapp = controller.parent()
    del qapp
    from PySide6.QtCore import QCoreApplication

    for _ in range(40):
        QCoreApplication.processEvents()

    base_64 = float(verse_item.property("baseSize"))
    controller.themes.activeTheme.fontSize = 96
    for _ in range(40):
        QCoreApplication.processEvents()
    base_96 = float(verse_item.property("baseSize"))

    assert base_96 > base_64
    # A resolution change must not rewrite the typography setting.
    controller.output.applyResolution(1280, 720)
    for _ in range(40):
        QCoreApplication.processEvents()
    assert controller.themes.activeTheme.fontSize == 96
    assert float(verse_item.property("baseSize")) == pytest.approx(
        96 * (controller.output.canvasHeight / 1080.0), rel=0.02
    )
