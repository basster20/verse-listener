"""Test fixtures: one offscreen QGuiApplication with the bundled font loaded."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
QML = ROOT / "qml"


@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtGui import QFontDatabase, QGuiApplication
    from PySide6.QtQuickControls2 import QQuickStyle

    QQuickStyle.setStyle("Basic")
    application = QGuiApplication.instance() or QGuiApplication([])
    for path in sorted((ASSETS / "fonts").glob("*.ttf")):
        QFontDatabase.addApplicationFont(str(path))
    yield application


@pytest.fixture()
def data_dir(tmp_path: Path) -> Path:
    target = tmp_path / "config"
    target.mkdir()
    return target
