"""The VSL → LVX rename: settings carry over, saved choices keep working.

The Python package stays ``vsl``; only the product name operators see changes.
"""

from __future__ import annotations

import json
import struct
from pathlib import Path

import pytest

from vsl import main as entry
from vsl.application import palettes
from vsl.ndi.sender import DEFAULT_SOURCE_NAME, LEGACY_DEFAULT_SOURCE_NAME
from vsl.outputs.config import MODE_DIRECT, MODE_LABELS, OutputConfiguration, OutputRepository

ROOT = Path(__file__).resolve().parents[1]


# ------------------------------------------------------- settings migration


def _legacy_tree(base: Path) -> Path:
    legacy = base / "VSL" / "VSL"
    (legacy / "cache").mkdir(parents=True)
    (legacy / "themes.json").write_text('{"active": "deep-ocean"}', encoding="utf-8")
    (legacy / "outputs.json").write_text('{"ndi": {"source_name": "beamer"}}',
                                         encoding="utf-8")
    (legacy / "cache" / "blob.bin").write_bytes(b"\x00\x01\x02")
    return legacy


def test_legacy_folder_is_derived_from_the_new_one(tmp_path: Path) -> None:
    new = tmp_path / "LVX" / "LVX"
    assert entry.legacy_config_dir(new) == tmp_path / "VSL" / "VSL"
    # An override or an unexpected layout never guesses an old folder.
    assert entry.legacy_config_dir(tmp_path / "custom") is None
    assert entry.legacy_config_dir(tmp_path / "Other" / "LVX") is None


def test_settings_are_copied_once_and_the_old_folder_is_kept(tmp_path: Path) -> None:
    legacy = _legacy_tree(tmp_path)
    new = tmp_path / "LVX" / "LVX"

    assert entry.migrate_legacy_config(new, entry.legacy_config_dir(new)) is True
    assert json.loads((new / "themes.json").read_text(encoding="utf-8")) == {
        "active": "deep-ocean"}
    assert (new / "cache" / "blob.bin").read_bytes() == b"\x00\x01\x02"
    # The old folder is untouched, so an older build still finds its settings.
    assert (legacy / "themes.json").is_file()
    assert not (new.parent / "LVX.migrating").exists()

    # Second launch: the new folder exists, so nothing is copied over it.
    (new / "themes.json").write_text('{"active": "warm-sand"}', encoding="utf-8")
    (legacy / "themes.json").write_text('{"active": "modern-slate"}', encoding="utf-8")
    assert entry.migrate_legacy_config(new, legacy) is False
    assert "warm-sand" in (new / "themes.json").read_text(encoding="utf-8")


def test_fresh_install_without_old_settings_copies_nothing(tmp_path: Path) -> None:
    new = tmp_path / "LVX" / "LVX"
    assert entry.migrate_legacy_config(new, entry.legacy_config_dir(new)) is False
    assert not new.exists()


def test_an_interrupted_copy_is_retried_on_the_next_launch(tmp_path: Path) -> None:
    _legacy_tree(tmp_path)
    new = tmp_path / "LVX" / "LVX"
    stale = new.parent / "LVX.migrating"
    stale.mkdir(parents=True)
    (stale / "partial.json").write_text("{", encoding="utf-8")

    assert entry.migrate_legacy_config(new, entry.legacy_config_dir(new)) is True
    assert (new / "outputs.json").is_file()
    assert not (new / "partial.json").exists()
    assert not stale.exists()


def test_a_failed_copy_leaves_no_new_folder(tmp_path: Path, monkeypatch) -> None:
    legacy = _legacy_tree(tmp_path)
    new = tmp_path / "LVX" / "LVX"

    def broken_copy(*_args, **_kwargs):
        raise OSError("disk full")

    import shutil

    monkeypatch.setattr(shutil, "copytree", broken_copy)
    assert entry.migrate_legacy_config(new, legacy) is False
    # No half-made folder: the next launch tries again.
    assert not new.exists()
    assert not (new.parent / "LVX.migrating").exists()


def test_application_identity_is_lvx(qapp) -> None:
    # The settings folder Qt derives is <base>/<org>/<app>.
    assert entry.APP_NAME == "LVX"
    assert entry.LEGACY_APP_NAME == "VSL"
    parser = entry.build_parser()
    assert parser.prog == "vsl"  # the command and package are unchanged
    assert "LVX" in parser.description


# --------------------------------------------------------------- NDI name


def test_ndi_default_is_lvx_and_the_old_default_follows_it(tmp_path: Path) -> None:
    assert DEFAULT_SOURCE_NAME == "LVX"
    assert LEGACY_DEFAULT_SOURCE_NAME == "VSL"

    fresh = OutputConfiguration(OutputRepository(tmp_path / "fresh.json"))
    assert fresh.ndiName == "LVX"

    old = tmp_path / "old.json"
    old.write_text(json.dumps({"ndi": {"source_name": "VSL"}}), encoding="utf-8")
    assert OutputConfiguration(OutputRepository(old)).ndiName == "LVX"

    typed = tmp_path / "typed.json"
    typed.write_text(json.dumps({"ndi": {"source_name": "VSL Main"}}), encoding="utf-8")
    assert OutputConfiguration(OutputRepository(typed)).ndiName == "VSL Main"


def test_direct_output_label() -> None:
    assert MODE_LABELS[MODE_DIRECT] == "LVX Direct Output"


# ------------------------------------------------------------------ theme


def test_original_theme_keeps_its_id_and_takes_the_new_name() -> None:
    theme = palettes.theme_by_id("vsl-original")
    assert theme["name"] == "LVX Original — Enhanced"
    assert theme["shortName"] == "LVX Original"
    assert palettes.DEFAULT_PALETTE_ID == "vsl-original"


@pytest.mark.parametrize("saved", [
    "vsl-original", "VSL Original — Enhanced", "VSL Original", "vsl",
    "LVX Original — Enhanced", "LVX Original", "lvx",
])
def test_saved_theme_selections_still_resolve(saved: str) -> None:
    assert palettes.normalize_theme_id(saved) == "vsl-original"


def test_other_theme_names_are_unchanged() -> None:
    assert palettes.normalize_theme_id("Deep Ocean") == "deep-ocean"
    assert palettes.normalize_theme_id("modern slate") == "modern-slate"


# ------------------------------------------------------------------- icon


def test_icon_files_exist_with_every_size() -> None:
    icon = ROOT / "assets" / "icon" / "lvx.ico"
    data = icon.read_bytes()
    reserved, kind, count = struct.unpack("<HHH", data[:6])
    assert (reserved, kind) == (0, 1)
    sizes = sorted(data[6 + 16 * index] or 256 for index in range(count))
    assert sizes == [16, 24, 32, 48, 64, 128, 256]
    assert (ROOT / "assets" / "icon" / "lvx-512.png").is_file()


def test_qml_labels_reference_the_shipped_icon() -> None:
    navbar = (ROOT / "qml" / "shell" / "Navbar.qml").read_text(encoding="utf-8")
    startup = (ROOT / "qml" / "StartupOverlay.qml").read_text(encoding="utf-8")
    for source, relative in ((navbar, ROOT / "qml" / "shell"), (startup, ROOT / "qml")):
        marker = 'Qt.resolvedUrl("'
        start = source.index(marker) + len(marker)
        target = source[start:source.index('")', start)]
        assert (relative / target).resolve().is_file(), target


# ------------------------------------------------------------- packaging


def test_installer_upgrades_the_vsl_install_in_place() -> None:
    iss = (ROOT / "packaging" / "VSL.iss").read_text(encoding="utf-8")
    assert "AppId={{9C6B2F4E-6D1A-4A55-9E6F-2C7B5A1D3E80}" in iss
    assert '#define AppName "LVX"' in iss
    assert '#define AppExeName "LVX.exe"' in iss
    assert "OutputBaseFilename=LVX-Setup-" in iss
    assert "UsePreviousGroup=no" in iss
    assert 'Name: "{app}\\{#LegacyName}.exe"' in iss
    assert '{autodesktop}\\{#LegacyName}.lnk' in iss
    assert "lvx.ico" in iss
    spec = (ROOT / "packaging" / "vsl.spec").read_text(encoding="utf-8")
    assert spec.count('name="LVX"') == 2
    assert "lvx.ico" in spec
