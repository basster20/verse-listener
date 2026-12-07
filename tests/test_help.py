"""Local Help entry: reachable from the toolbar, with no obsolete external path."""

from __future__ import annotations

import re
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtQuick import QQuickView
from PySide6.QtTest import QTest

from vsl.application.app import AppController
from vsl.application.ui_state import OVERLAYS, UiState

ROOT = Path(__file__).resolve().parents[1]
QML = ROOT / "qml"


def _visible_texts(item) -> list[str]:
    if item is None:
        return []
    texts: list[str] = []
    value = item.property("text")
    if isinstance(value, str) and value and item.isVisible():
        texts.append(value)
    for child in item.childItems():
        texts.extend(_visible_texts(child))
    return texts


def test_there_is_no_separate_help_overlay() -> None:
    assert "help" not in OVERLAYS
    state = UiState()
    state.openOverlay("help")
    assert state.overlay == ""


def test_dead_legacy_help_paths_are_gone() -> None:
    assert not (QML / "panels" / "HelpOverlay.qml").exists()
    assert not (QML / "panels" / "TopToolbar.qml").exists()
    assert not (QML / "components" / "ToolbarAction.qml").exists()


def test_help_page_has_no_external_links() -> None:
    """Help is local: the QML Help surface contains no external link."""

    for path in QML.rglob("*.qml"):
        text = path.read_text(encoding="utf-8").casefold()
        assert re.findall(r"https?://[^\s\"'<>)]+", text) == [], path
        assert "openurl" not in text, path


def test_help_entry_opens_the_local_help_page(qapp, data_dir: Path) -> None:
    controller = AppController(ROOT, data_dir, open_outputs=False)
    view = QQuickView()
    view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    view.rootContext().setContextProperty("App", controller)
    view.rootContext().setContextProperty("Design", controller.design)
    view.setSource(QUrl.fromLocalFile(str(QML / "Main.qml")))
    assert view.status() == QQuickView.Status.Ready, [e.toString() for e in view.errors()]
    view.resize(1400, 900)
    view.show()
    QTest.qWait(350)

    controller.ui.openHelp()
    QTest.qWait(300)
    texts = _visible_texts(view.rootObject())
    assert controller.ui.overlay == "settings"
    assert controller.ui.settingsPage == 4
    assert any("Alt+L" in text for text in texts)
    assert any("About LVX" in text for text in texts)

    controller.ui.closeOverlay()
    QTest.qWait(250)
    assert controller.ui.overlay == ""
    assert not any("Alt+L" in text for text in _visible_texts(view.rootObject()))

    view.close()
    view.deleteLater()
