"""N-1.12.7 accept: randomised, contrast-aware startup wallpaper screen."""

from __future__ import annotations

import json
import random
from pathlib import Path

import pytest
from PySide6.QtCore import Property, QObject, QUrl, Signal, Slot
from PySide6.QtGui import QColor, QImage
from PySide6.QtQuick import QQuickView
from PySide6.QtTest import QTest

from vsl.application import startup_screen
from vsl.application.startup_screen import StartupScreen

ROOT = Path(__file__).resolve().parents[1]
WALLPAPER_DIR = ROOT / "assets" / "backgrounds" / "startup"


def _image(path: Path, colour: str, size: tuple[int, int] = (48, 27)) -> None:
    image = QImage(size[0], size[1], QImage.Format_RGB32)
    image.fill(QColor(colour))
    path.parent.mkdir(parents=True, exist_ok=True)
    assert image.save(str(path), path.suffix.lstrip(".").upper() or "PNG")


def _screen(
    wallpaper_dir: Path,
    data_dir: Path,
    *,
    seed: int = 0,
) -> StartupScreen:
    return StartupScreen(
        wallpaper_dir,
        data_dir / "startup-screen.json",
        rng=random.Random(seed),
    )


# --------------------------------------------------------------------- discovery


def test_discovers_supported_images_and_ignores_broken_and_unsupported(
    qapp, tmp_path: Path,
) -> None:
    walls = tmp_path / "wallpapers"
    walls.mkdir()
    _image(walls / "one.png", "#203040")
    _image(walls / "nested" / "two.jpg", "#D0C0A0")
    (walls / "broken.jpg").write_bytes(b"not an image")
    (walls / "empty.png").write_bytes(b"")
    (walls / "notes.txt").write_text("not a wallpaper", encoding="utf-8")

    screen = _screen(walls, tmp_path / "data")

    assert screen.wallpaperCount == 2
    assert not screen.fallback
    assert Path(QUrl(screen.wallpaperSource).toLocalFile()).is_file()
    assert screen.wallpaperName in {"one.png", "nested/two.jpg"}


def test_empty_directory_uses_the_clean_fallback(qapp, tmp_path: Path) -> None:
    walls = tmp_path / "wallpapers"
    walls.mkdir()
    screen = _screen(walls, tmp_path / "data")

    assert screen.wallpaperCount == 0
    assert screen.fallback
    assert screen.wallpaperSource == ""
    assert screen.wallpaperName == ""
    assert not screen.analysisFailed
    assert screen.headlineColor.startswith("#")
    assert screen.supportingColor.startswith("#")


def test_missing_directory_uses_the_clean_fallback(qapp, tmp_path: Path) -> None:
    screen = _screen(tmp_path / "does-not-exist", tmp_path / "data")

    assert screen.wallpaperCount == 0
    assert screen.fallback
    assert screen.wallpaperSource == ""


def test_invalid_only_directory_uses_the_clean_fallback(qapp, tmp_path: Path) -> None:
    walls = tmp_path / "wallpapers"
    walls.mkdir()
    (walls / "bad.jpg").write_bytes(b"broken")
    (walls / "bad.png").write_bytes(b"also broken")
    screen = _screen(walls, tmp_path / "data")

    assert screen.wallpaperCount == 0
    assert screen.fallback
    assert screen.wallpaperSource == ""


# ---------------------------------------------------------------- randomisation


def test_random_selection_can_reach_every_valid_wallpaper(
    qapp, tmp_path: Path,
) -> None:
    walls = tmp_path / "wallpapers"
    walls.mkdir()
    for index, colour in enumerate(("#102030", "#405060", "#A0B0C0")):
        _image(walls / f"{index}.png", colour)

    chosen = {
        _screen(walls, tmp_path / f"data-{seed}", seed=seed).wallpaperName
        for seed in range(12)
    }

    assert chosen <= {"0.png", "1.png", "2.png"}
    assert len(chosen) > 1


def test_consecutive_startups_do_not_repeat_a_wallpaper(
    qapp, tmp_path: Path,
) -> None:
    walls = tmp_path / "wallpapers"
    walls.mkdir()
    for index, colour in enumerate(("#102030", "#405060", "#A0B0C0")):
        _image(walls / f"{index}.png", colour)
    data = tmp_path / "data"

    first = _screen(walls, data, seed=1)
    second = _screen(walls, data, seed=2)
    third = _screen(walls, data, seed=3)

    assert first.wallpaperName != second.wallpaperName
    assert second.wallpaperName != third.wallpaperName
    state = json.loads((data / "startup-screen.json").read_text(encoding="utf-8"))
    assert state["last_wallpaper"] == third.wallpaperName


def test_one_wallpaper_is_allowed_to_repeat(qapp, tmp_path: Path) -> None:
    walls = tmp_path / "wallpapers"
    walls.mkdir()
    _image(walls / "only.png", "#203040")
    data = tmp_path / "data"

    first = _screen(walls, data)
    second = _screen(walls, data)

    assert first.wallpaperName == second.wallpaperName == "only.png"
    assert not first.fallback and not second.fallback


# ---------------------------------------------------------------- contrast/treatment


def test_dark_and_light_wallpapers_get_different_text_treatments(
    qapp, tmp_path: Path,
) -> None:
    dark_dir = tmp_path / "dark"
    light_dir = tmp_path / "light"
    _image(dark_dir / "dark.png", "#101010")
    _image(light_dir / "light.png", "#F4F0E8")

    dark = _screen(dark_dir, tmp_path / "dark-data")
    light = _screen(light_dir, tmp_path / "light-data")

    assert dark.textTone == "light"
    assert light.textTone == "dark"
    assert dark.headlineColor != light.headlineColor
    assert dark.headlineColor != "#FFFFFF"
    assert light.headlineColor != "#000000"


def test_contrast_math_is_wcag_and_targets_are_met(qapp, tmp_path: Path) -> None:
    assert startup_screen.contrast_ratio("#000000", "#FFFFFF") == pytest.approx(21.0)
    assert startup_screen.relative_luminance("#FFFFFF") == pytest.approx(1.0)
    assert startup_screen.relative_luminance("#000000") == pytest.approx(0.0)

    walls = tmp_path / "wallpapers"
    walls.mkdir()
    _image(walls / "mid.png", "#7A7468")
    screen = _screen(walls, tmp_path / "data")
    contrast = screen.contrast

    assert contrast["brand"] >= 3.0
    assert contrast["headline"] >= 3.0
    assert contrast["supporting"] >= 4.5
    assert contrast["status"] >= 4.5
    assert contrast["accent"] >= 3.0


def test_treatment_is_deterministic_and_cached_between_launches(
    qapp, tmp_path: Path,
) -> None:
    walls = tmp_path / "wallpapers"
    walls.mkdir()
    _image(walls / "only.png", "#24384C")
    data = tmp_path / "data"

    first = _screen(walls, data)
    second = _screen(walls, data)

    assert first.cacheHit is False
    assert second.cacheHit is True
    assert second.decodeMs == 0
    assert second.wallpaperName == first.wallpaperName
    for name in (
        "headlineColor", "supportingColor", "statusColor", "accentColor",
        "scrimStrongColor", "scrimColor",
    ):
        assert getattr(second, name) == getattr(first, name)
    assert second.contrast == first.contrast


def test_corrupt_preference_file_is_ignored_and_replaced(
    qapp, tmp_path: Path,
) -> None:
    walls = tmp_path / "wallpapers"
    walls.mkdir()
    _image(walls / "only.png", "#203040")
    data = tmp_path / "data"
    data.mkdir()
    preference = data / "startup-screen.json"
    preference.write_text("{not json", encoding="utf-8")

    screen = _screen(walls, data)

    assert not screen.fallback
    assert "could not be read" in screen.lastError
    state = json.loads(preference.read_text(encoding="utf-8"))
    assert state["schema_version"] >= 2
    assert state["last_wallpaper"] == "only.png"


def test_analysis_failure_falls_back_without_hiding_the_wallpaper(
    qapp, monkeypatch, tmp_path: Path,
) -> None:
    walls = tmp_path / "wallpapers"
    walls.mkdir()
    _image(walls / "only.png", "#203040")

    def fail(_path):
        raise ValueError("synthetic decode failure")

    monkeypatch.setattr(startup_screen, "_analyse_image", fail)
    screen = _screen(walls, tmp_path / "data")

    assert not screen.fallback
    assert screen.analysisFailed
    assert screen.wallpaperSource
    assert "synthetic decode failure" in screen.lastError
    assert screen.headlineColor == startup_screen.FALLBACK_TREATMENT["primary"]


def test_every_shipped_wallpaper_meets_the_contrast_targets(
    qapp, tmp_path: Path,
) -> None:
    wallpapers = sorted(
        path for path in WALLPAPER_DIR.iterdir()
        if path.suffix.lower() in startup_screen.SUPPORTED_SUFFIXES
    )
    assert len(wallpapers) >= 2

    for index, path in enumerate(wallpapers):
        walls = tmp_path / f"wall-{index}"
        walls.mkdir()
        (walls / path.name).write_bytes(path.read_bytes())
        screen = _screen(walls, tmp_path / f"data-{index}")
        assert not screen.fallback, path.name
        assert screen.wallpaperCount == 1
        assert screen.contrast["brand"] >= 3.0, path.name
        assert screen.contrast["headline"] >= 3.0, path.name
        assert screen.contrast["supporting"] >= 4.5, path.name
        assert screen.contrast["status"] >= 4.5, path.name
        assert screen.contrast["accent"] >= 3.0, path.name


# -------------------------------------------------------------------- QML surface


class _FakeStartup(QObject):
    activeChanged = Signal()
    failedChanged = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._active = True
        self._failed = False
        self.retries = 0

    @Property(bool, notify=activeChanged)
    def active(self) -> bool:
        return self._active

    def set_active(self, value: bool) -> None:
        self._active = value
        self.activeChanged.emit()

    @Property(bool, constant=True)
    def ready(self) -> bool:
        return False

    @Property(bool, notify=failedChanged)
    def failed(self) -> bool:
        return self._failed

    def set_failed(self, value: bool) -> None:
        self._failed = value
        self.failedChanged.emit()

    @Property(str, notify=failedChanged)
    def error(self) -> str:
        return "Synthetic startup failure" if self._failed else ""

    @Property(int, constant=True)
    def progress(self) -> int:
        return -1

    @Slot()
    def retry(self) -> None:
        self.retries += 1


class _FakeDesign(QObject):
    @Property(str, constant=True)
    def uiFamily(self) -> str:
        return "Figtree"


class _FakeApp(QObject):
    startupScreenChanged = Signal()
    quitRequested = Signal()

    def __init__(self, screen: StartupScreen) -> None:
        super().__init__()
        self._startup = _FakeStartup(self)
        self._screen = screen

    @Property(QObject, constant=True)
    def startup(self) -> _FakeStartup:
        return self._startup

    @Property(QObject, notify=startupScreenChanged)
    def startupScreen(self) -> StartupScreen:
        return self._screen

    @Slot()
    def quit(self) -> None:
        self.quitRequested.emit()


def _view(qapp, screen: StartupScreen) -> tuple[QQuickView, _FakeApp]:
    view = QQuickView()
    view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    app = _FakeApp(screen)
    context = view.rootContext()
    context.setContextProperty("App", app)
    context.setContextProperty("Design", _FakeDesign())
    view.setSource(QUrl.fromLocalFile(str(ROOT / "qml" / "StartupOverlay.qml")))
    assert view.status() == QQuickView.Status.Ready, [
        error.toString() for error in view.errors()
    ]
    view.resize(1280, 720)
    view.show()
    QTest.qWait(120)
    return view, app


def test_qml_uses_the_actual_copy_wallpaper_and_treatment(
    qapp, tmp_path: Path,
) -> None:
    walls = tmp_path / "wallpapers"
    walls.mkdir()
    _image(walls / "only.png", "#203040")
    screen = _screen(walls, tmp_path / "data")
    view, _app = _view(qapp, screen)
    try:
        root = view.rootObject()
        headline = root.findChild(QObject, "startupHeadline")
        support = root.findChild(QObject, "startupSupport")
        wallpaper = root.findChild(QObject, "startupWallpaper")
        failure = root.findChild(QObject, "startupFailure")

        assert headline.property("text") == (
            "Your congregation shouldn't have to wait for the page."
        )
        assert support.property("text") == "LVX opens the verse as you say it."
        assert headline.property("color").name().upper() == (
            screen.headlineColor.upper()
        )
        assert support.property("color").name().upper() == (
            screen.supportingColor.upper()
        )
        assert Path(wallpaper.property("source").toLocalFile()) == (
            walls / "only.png"
        )
        assert failure.property("visible") is False
    finally:
        view.close()


def test_qml_lifecycle_closes_and_reopens_without_a_window_or_delay(
    qapp, tmp_path: Path,
) -> None:
    walls = tmp_path / "wallpapers"
    walls.mkdir()
    _image(walls / "only.png", "#203040")
    screen = _screen(walls, tmp_path / "data")
    view, app = _view(qapp, screen)
    try:
        root = view.rootObject()
        assert root.property("opacity") == pytest.approx(1.0)
        app.startup.set_active(False)
        QTest.qWait(380)
        assert root.property("opacity") == pytest.approx(0.0)
        assert root.property("visible") is False

        app.startup.set_active(True)
        QTest.qWait(380)
        assert root.property("opacity") == pytest.approx(1.0)
        assert root.property("visible") is True
    finally:
        view.close()


def test_qml_failure_keeps_an_actionable_retry_surface(
    qapp, tmp_path: Path,
) -> None:
    walls = tmp_path / "wallpapers"
    walls.mkdir()
    _image(walls / "only.png", "#203040")
    screen = _screen(walls, tmp_path / "data")
    view, app = _view(qapp, screen)
    try:
        failure = view.rootObject().findChild(QObject, "startupFailure")
        assert failure.property("visible") is False
        app.startup.set_failed(True)
        QTest.qWait(80)
        assert failure.property("visible") is True
        assert "Synthetic startup failure" in app.startup.error
    finally:
        view.close()


def test_qml_fallback_matches_the_chosen_text_tone(
    qapp, tmp_path: Path,
) -> None:
    dark_walls = tmp_path / "dark-wallpapers"
    dark_walls.mkdir()
    _image(dark_walls / "dark.png", "#101010")
    dark_screen = _screen(dark_walls, tmp_path / "dark-data")
    dark_view, _dark_app = _view(qapp, dark_screen)
    try:
        fallback = dark_view.rootObject().findChild(QObject, "startupFallback")
        assert dark_view.rootObject().property("lightText") is True
        assert dark_view.rootObject().property("fallbackBaseColor").name() == (
            "#17120f"
        )
        assert fallback is not None
    finally:
        dark_view.close()

    light_walls = tmp_path / "light-wallpapers"
    light_walls.mkdir()
    _image(light_walls / "light.png", "#F4F0E8")
    light_screen = _screen(light_walls, tmp_path / "light-data")
    light_view, _light_app = _view(qapp, light_screen)
    try:
        fallback = light_view.rootObject().findChild(QObject, "startupFallback")
        assert light_view.rootObject().property("lightText") is False
        assert light_view.rootObject().property("fallbackBaseColor").name() == (
            "#f3ede3"
        )
        assert fallback is not None
    finally:
        light_view.close()
