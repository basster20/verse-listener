"""Theme library behaviour and JSON persistence."""

from __future__ import annotations

import json
from pathlib import Path

from vsl.themes.model import ThemeModel
from vsl.themes.store import ThemeRepository, ThemeStore


def make_store(data_dir: Path) -> ThemeStore:
    return ThemeStore(ThemeRepository(data_dir / "themes.json"), ThemeModel())


def test_built_ins_load_and_first_is_active(qapp, data_dir: Path) -> None:
    store = make_store(data_dir)
    assert store.count >= 5
    assert store.activeId == "selah"
    assert store.activeTheme.themeName == "Selah"


def test_selecting_loads_that_theme_into_the_live_model(qapp, data_dir: Path) -> None:
    store = make_store(data_dir)
    store.select(1)
    assert store.activeTheme.themeName == store.all_themes()[1].name
    assert store.activeTheme.dirty is False


def test_editing_is_live_but_requires_save(qapp, data_dir: Path) -> None:
    store = make_store(data_dir)
    store.activeTheme.fontSize = 90
    assert store.activeTheme.dirty
    assert store.all_themes()[0].scripture_size != 90

    store.saveActive()
    assert store.activeTheme.dirty is False
    saved = [theme for theme in store.all_themes() if theme.name.endswith("copy")]
    assert saved, "saving a built-in must create a user copy"
    assert saved[0].scripture_size == 90
    document = json.loads((data_dir / "themes.json").read_text(encoding="utf-8"))
    assert any(theme["scripture"]["font_size"] == 90 for theme in document["themes"])


def test_duplicate_and_delete_user_theme(qapp, data_dir: Path) -> None:
    store = make_store(data_dir)
    before = store.count
    index = store.duplicateActive()
    assert store.count == before + 1
    assert store.activeTheme.themeName.endswith("copy")
    store.remove(index)
    assert store.count == before


def test_built_in_theme_cannot_be_deleted(qapp, data_dir: Path) -> None:
    store = make_store(data_dir)
    before = store.count
    store.remove(0)
    assert store.count == before


def test_search_filters_rows_and_count(qapp, data_dir: Path) -> None:
    store = make_store(data_dir)
    total = store.count
    store.search = "modern"
    assert store.count == 1
    store.search = ""
    assert store.count == total


def test_export_then_import_round_trip(qapp, data_dir: Path, tmp_path: Path) -> None:
    store = make_store(data_dir)
    target = tmp_path / "exported.json"
    assert store.exportActive(str(target)) is True
    payload = json.loads(target.read_text(encoding="utf-8"))
    assert payload["id"] == "selah"

    before = store.count
    assert store.importFile(str(target)) is True
    assert store.count == before + 1
    assert store.activeTheme.themeName == "Selah"


def test_repository_survives_a_broken_file(qapp, data_dir: Path) -> None:
    path = data_dir / "themes.json"
    path.write_text("{not json", encoding="utf-8")
    store = make_store(data_dir)
    assert store.count >= 5
    assert "could not read" in store.message
