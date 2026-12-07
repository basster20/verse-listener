"""Render the LVX application icon.

Produces a multi-resolution Windows ICO (16-256 px) plus a 512 px PNG used as
the in-app label (navbar and startup screen) and as the window icon.

The colours are the original theme's ("LVX Original — Enhanced", id
``vsl-original``): charcoal surfaces warming through ember to the #FF5700
accent, the same five-stop ramp the theme card uses. The V is lit: an accent
gradient between the white L and X, with a glow rising from the bottom edge
like the startup screen.

Small sizes cannot carry that detail, so 16-32 px use a solid accent tile
with a white mark: the same identity, readable in a taskbar or title bar.
"""

from __future__ import annotations

import struct
import sys
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QPointF, QRectF, Qt
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QFontMetricsF, QGuiApplication,
                           QImage, QLinearGradient, QPainter, QPainterPath, QPen,
                           QRadialGradient)

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "assets" / "icon"
SIZES = (16, 24, 32, 48, 64, 128, 256)
#: Below this size the detailed mark is replaced by the solid accent tile.
DETAIL_MIN = 48

# The vsl-original theme ramp (palettes.THEME_ART) and its palette tokens.
CHARCOAL = QColor("#0D0C0C")
PANEL = QColor("#1F1A18")
EMBER_DARK = QColor("#3D2519")
EMBER = QColor("#A8400E")
ACCENT = QColor("#FF5700")
ACCENT_LIGHT = QColor("#FF8A4D")  # the theme's focus ring
BUTTON_BORDER = QColor("#3D3633")
WHITE = QColor("#FFFFFF")

UI_FAMILY = ["Segoe UI"]


def _tile(size: int) -> tuple[QRectF, float]:
    inset = size * 0.03
    rect = QRectF(inset, inset, size - 2 * inset, size - 2 * inset)
    return rect, size * 0.22


def _letters(size: int, scale: float) -> tuple[QFont, list[tuple[str, float]], float, float]:
    """Font and per-letter x positions that centre "LVX" in the tile."""

    font = QFont(UI_FAMILY[0])
    font.setWeight(QFont.Weight.Black)
    font.setPixelSize(max(6, round(size * scale)))
    font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, -size * 0.004)
    metrics = QFontMetricsF(font)
    widths = [metrics.horizontalAdvance(ch) for ch in "LVX"]
    gap = size * 0.006
    total = sum(widths) + gap * 2
    x = (size - total) / 2
    positions = []
    for ch, width in zip("LVX", widths):
        positions.append((ch, x))
        x += width + gap
    # Optical centre: cap height sits a little above the geometric middle.
    baseline = size / 2 + metrics.capHeight() / 2 - size * 0.01
    return font, positions, baseline, metrics.capHeight()


def _render_small(size: int) -> QImage:
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
    rect, radius = _tile(size)
    ramp = QLinearGradient(rect.topLeft(), rect.bottomRight())
    ramp.setColorAt(0.0, ACCENT_LIGHT)
    ramp.setColorAt(0.45, ACCENT)
    ramp.setColorAt(1.0, EMBER)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(ramp)
    painter.drawRoundedRect(rect, radius, radius)
    font, positions, baseline, _cap = _letters(size, 0.36)
    painter.setFont(font)
    painter.setPen(WHITE)
    for ch, x in positions:
        painter.drawText(QPointF(x, baseline), ch)
    painter.end()
    return image


def _render_detailed(size: int) -> QImage:
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
    rect, radius = _tile(size)
    tile = QPainterPath()
    tile.addRoundedRect(rect, radius, radius)
    painter.setClipPath(tile)

    # Charcoal body, lighter at the top like the theme's raised panels.
    body = QLinearGradient(rect.topLeft(), rect.bottomLeft())
    body.setColorAt(0.0, PANEL)
    body.setColorAt(1.0, CHARCOAL)
    painter.fillRect(rect, body)

    # Ember glow rising from the bottom edge: the light half of the name.
    glow = QRadialGradient(QPointF(size * 0.5, size * 1.08), size * 0.78)
    glow.setColorAt(0.0, QColor(ACCENT.red(), ACCENT.green(), ACCENT.blue(), 150))
    glow.setColorAt(0.38, QColor(EMBER.red(), EMBER.green(), EMBER.blue(), 90))
    glow.setColorAt(0.72, QColor(EMBER_DARK.red(), EMBER_DARK.green(), EMBER_DARK.blue(), 40))
    glow.setColorAt(1.0, QColor(0, 0, 0, 0))
    painter.fillRect(rect, glow)

    # The theme's dot texture, only where it can resolve as dots.
    if size >= 128:
        step = size / 16
        dot = max(1.0, size * 0.006)
        painter.setPen(Qt.PenStyle.NoPen)
        row = 0
        y = step / 2
        while y < size:
            x = step / 2 + (step / 2 if row % 2 else 0)
            fade = max(0.0, 1.0 - y / size)
            painter.setBrush(QColor(255, 255, 255, round(10 + 14 * fade)))
            while x < size:
                painter.drawEllipse(QPointF(x, y), dot, dot)
                x += step
            y += step
            row += 1

    # "LVX": white L and X, the V lit with the accent ramp.
    font, positions, baseline, cap = _letters(size, 0.40)
    painter.setFont(font)
    for ch, x in positions:
        if ch == "V":
            path = QPainterPath()
            path.addText(QPointF(x, baseline), font, ch)
            lit = QLinearGradient(QPointF(0, baseline - cap), QPointF(0, baseline))
            lit.setColorAt(0.0, ACCENT_LIGHT)
            lit.setColorAt(1.0, ACCENT)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(lit)
            painter.drawPath(path)
        else:
            painter.setPen(WHITE)
            painter.drawText(QPointF(x, baseline), ch)

    # Accent rule under the mark, echoing the startup screen's identity bar.
    bar_w = size * 0.20
    bar_h = max(1.5, size * 0.028)
    bar = QRectF((size - bar_w) / 2, baseline + size * 0.085, bar_w, bar_h)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(ACCENT)
    painter.drawRoundedRect(bar, bar_h / 2, bar_h / 2)

    # One hairline boundary, as on the theme's buttons.
    painter.setClipping(False)
    edge = QPen(BUTTON_BORDER)
    edge.setWidthF(max(1.0, size / 256))
    painter.setPen(edge)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    half = edge.widthF() / 2
    painter.drawRoundedRect(rect.adjusted(half, half, -half, -half), radius, radius)
    painter.end()
    return image


def render(size: int) -> QImage:
    return _render_detailed(size) if size >= DETAIL_MIN else _render_small(size)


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


def _register_ui_font() -> None:
    for path in sorted((ROOT / "assets" / "fonts").glob("*.ttf")):
        if "italic" in path.stem.lower():
            continue  # the mark is upright; an italic file sorts first
        font_id = QFontDatabase.addApplicationFont(str(path))
        if font_id >= 0:
            families = QFontDatabase.applicationFontFamilies(font_id)
            if families:
                UI_FAMILY[0] = families[0]
                return


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    app = QGuiApplication(sys.argv[:1])  # noqa: F841 - fonts need a GUI app
    _register_ui_font()
    images = [render(size) for size in SIZES]
    write_ico(OUT / "lvx.ico", images)
    render(512).save(str(OUT / "lvx-512.png"), "PNG")
    print(f"wrote {OUT / 'lvx.ico'} and {OUT / 'lvx-512.png'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
