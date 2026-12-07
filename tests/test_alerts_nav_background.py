"""The Alerts tool surface is theme-editable without changing other tools."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QColor
from PySide6.QtQuick import QQuickItem, QQuickView
from PySide6.QtTest import QTest

from vsl.application.app import AppController
from vsl.themes.model import Theme, ThemeModel
from vsl.themes.store import ThemeRepository, ThemeStore

ROOT = Path(__file__).resolve().parents[1]
QML = ROOT / "qml"


def _controller(data_dir: Path) -> AppController:
    return AppController(ROOT, data_dir, open_outputs=False)


def _view(controller: AppController) -> QQuickView:
    view = QQuickView()
    view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    view.rootContext().setContextProperty("App", controller)
    view.rootContext().setContextProperty("Design", controller.design)
    view.setSource(QUrl.fromLocalFile(str(QML / "Main.qml")))
    assert view.status() == QQuickView.Status.Ready, [error.toString() for error in view.errors()]
    view.resize(1440, 900)
    view.show()
    QTest.qWait(350)
    return view


def _tool(view: QQuickView, label: str):
    for item in view.rootObject().findChildren(QQuickItem):
        if item.objectName() != "navToolButton":
            continue
        texts = [
            child.property("text")
            for child in item.findChildren(QQuickItem)
            if child.objectName() == "navToolLabel"
        ]
        if label in texts:
            return item
    return None


def _child(tool, name: str):
    for item in tool.findChildren(QQuickItem):
        if item.objectName() == name:
            return item
    return None


def _surface_name(tool) -> str:
    return _child(tool, "navToolSurface").property("color").name()


def _surface_argb(tool) -> str:
    # N-1.16: tools rest on a transparent surface, so compare alpha as well.
    return _child(tool, "navToolSurface").property("color").name(QColor.NameFormat.HexArgb)


def _contrast(first: str, second: str) -> float:
    def luminance(name: str) -> float:
        colour = QColor(name)

        def channel(value: int) -> float:
            c = value / 255.0
            return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

        return 0.2126 * channel(colour.red()) + 0.7152 * channel(colour.green()) + 0.0722 * channel(colour.blue())

    high, low = sorted((luminance(first), luminance(second)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def test_model_notifies_and_clears_to_the_shared_surface(qapp) -> None:
    model = ThemeModel(Theme())
    seen: list[str] = []
    model.alertsNavColorChanged.connect(lambda: seen.append(model.alertsNavColor))

    model.alertsNavColor = "#336699"
    model.alertsNavColor = "#336699"  # unchanged: no second emission
    model.alertsNavColor = "not-a-colour"  # rejected, never stored
    assert seen == ["#336699"]
    assert model.dirty is True

    model.alertsNavColor = ""
    assert seen[-1] == ""
    assert model.to_theme().alerts_nav_color == ""


def test_value_survives_save_and_a_store_restart(qapp, tmp_path: Path) -> None:
    repository = ThemeRepository(tmp_path / "themes.json")
    store = ThemeStore(repository)
    store.create(name="Navigation")
    store.activeTheme.alertsNavColor = "#123456"
    store.saveActive()

    restarted = ThemeStore(ThemeRepository(tmp_path / "themes.json"))
    assert restarted.activeTheme.alertsNavColor == "#123456"


def test_unsaved_designer_edit_also_survives_restart(qapp, tmp_path: Path) -> None:
    repository = ThemeRepository(tmp_path / "themes.json")
    store = ThemeStore(repository)
    store.activeTheme.alertsNavColor = "#445566"
    store.flush()  # the shutdown path

    restarted = ThemeStore(ThemeRepository(tmp_path / "themes.json"))
    assert restarted.activeTheme.alertsNavColor == "#445566"


def test_alerts_surface_uses_the_theme_value_and_leaves_other_tools_alone(
    qapp, data_dir: Path
) -> None:
    controller = _controller(data_dir)
    view = _view(controller)
    try:
        alerts = _tool(view, "Alerts")
        outputs = _tool(view, "Outputs")
        assert alerts is not None and outputs is not None
        # No override: Alerts rests on the same shared surface as every tool.
        assert _surface_argb(alerts) == _surface_argb(outputs)
        outputs_before = _surface_name(outputs)
        icon_before = _child(alerts, "navToolIcon").property("color").name()

        controller.themes.activeTheme.alertsNavColor = "#123456"
        QTest.qWait(280)

        assert controller.themes.activeTheme.alertsNavColor == "#123456"
        assert _surface_name(alerts) == "#123456"
        assert _surface_name(outputs) == outputs_before, "unrelated tools must not change"
        assert _child(alerts, "navToolIcon").property("color").name() == icon_before

        # Active (the Alerts sheet is open) keeps the override and steps lighter.
        controller.ui.openOverlay("alerts")
        QTest.qWait(280)
        active = _surface_name(alerts)
        assert active != "#123456"
        controller.ui.closeOverlay()
        QTest.qWait(280)
        assert _surface_name(alerts) == "#123456"

        # Keyboard focus draws the ring without changing the fill.
        alerts.forceActiveFocus()
        QTest.qWait(80)
        assert alerts.property("activeFocus") is True
        assert _surface_name(alerts) == "#123456"  # focus adds a ring, not a fill

        # Disabled dims the whole tool, including the surface.
        alerts.setProperty("enabled", False)
        QTest.qWait(80)
        assert abs(alerts.property("opacity") - 0.45) < 0.001
        alerts.setProperty("enabled", True)

        # Clearing the override returns this tool to the shared navigation token.
        controller.themes.activeTheme.alertsNavColor = ""
        QTest.qWait(280)
        assert _surface_argb(alerts) == _surface_argb(outputs)
    finally:
        view.close()
        view.deleteLater()


def test_switching_themes_applies_each_themes_alerts_background(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    view = _view(controller)
    try:
        alerts = _tool(view, "Alerts")
        outputs = _tool(view, "Outputs")
        assert alerts is not None and outputs is not None
        shared = _surface_argb(outputs)

        controller.themes.activeTheme.alertsNavColor = "#204060"
        QTest.qWait(280)
        assert _surface_name(alerts) == "#204060"

        # A theme without an override returns to the shared surface.
        controller.themes.selectById("selah")
        QTest.qWait(300)
        assert controller.themes.activeTheme.alertsNavColor == ""
        assert _surface_argb(alerts) == shared

        # Editing the newly selected theme changes the Alerts tool again.
        controller.themes.activeTheme.alertsNavColor = "#600020"
        QTest.qWait(280)
        assert _surface_name(alerts) == "#600020"
    finally:
        view.close()
        view.deleteLater()


def test_warm_sand_keeps_the_icon_legible_on_a_custom_surface(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    view = _view(controller)
    try:
        alerts = _tool(view, "Alerts")
        controller.themes.activeTheme.alertsNavColor = "#123456"
        controller.appearance.setColourTheme("warm-sand")
        QTest.qWait(380)
        surface = _surface_name(alerts)
        glyph = _child(alerts, "navToolIcon").property("color").name()
        assert surface == "#123456"
        assert _contrast(surface, glyph) >= 4.5
    finally:
        view.close()
        view.deleteLater()
