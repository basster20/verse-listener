"""Render the VSL application icon.

Produces a multi-resolution Windows ICO (16-256 px) plus a 512 px PNG preview.
The mark is the VSL nav logo: an accent rounded square carrying the VSL
wordmark, so the executable, shortcuts and installer share one identity.
"""

from __future__ import annotations

import struct
import sys
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QGuiApplication, QImage, QPainter

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "assets" / "icon"
ACCENT = QColor("#ff5700")
SIZES = (16, 24, 32, 48, 64, 128, 256)


def render(size: int) -> QImage:
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
    radius = size * 0.22
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(ACCENT)
    painter.drawRoundedRect(QRectF(size * 0.03, size * 0.03, size * 0.94, size * 0.94),
                            radius, radius)
    font = QFont(UI_FAMILY[0])
    font.setBold(True)
    font.setPixelSize(max(5, int(size * 0.30)))
    font.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 96)
    painter.setFont(font)
    painter.setPen(QColor("#ffffff"))
    painter.drawText(QRectF(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, "VSL")
    painter.end()
    return image


def png_bytes(image: QImage) -> bytes:
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QBuffer.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    buffer.close()
    return bytes(data)


def write_ico(path: Path, images: list[QImage]) -> None:
    payloads = [png_bytes(image) for image in images]
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries = b""
    for image, payload in zip(images, payloads):
        dimension = 0 if image.width() >= 256 else image.width()
        entries += struct.pack("<BBBBHHII", dimension, dimension, 0, 0, 1, 32,
                               len(payload), offset)
        offset += len(payload)
    path.write_bytes(header + entries + b"".join(payloads))


UI_FAMILY = ["Segoe UI"]


def _register_ui_font() -> None:
    for path in sorted((ROOT / "assets" / "fonts").glob("*.ttf")):
        font_id = QFontDatabase.addApplicationFont(str(path))
        if font_id >= 0:
            families = QFontDatabase.applicationFontFamilies(font_id)
            if families:
                UI_FAMILY[0] = families[0]
                return


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    app = QGuiApplication(sys.argv[:1])
    _register_ui_font()
    images = [render(size) for size in SIZES]
    write_ico(OUT / "vsl.ico", images)
    render(512).save(str(OUT / "vsl-512.png"), "PNG")
    print(f"wrote {OUT / 'vsl.ico'} and {OUT / 'vsl-512.png'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
