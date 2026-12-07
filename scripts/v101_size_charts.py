"""Render the V1.0.1 size charts from the measured inventory summary.

Uses Qt (already a project dependency) so no extra packages are installed.
Outputs: docs/images/v101_size_treemap.png, v101_size_bars.png, v101_size_pie.png
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter, QPen

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "images"

SHORT = {
    "ASR model (Nemotron 0.6B Q8_0)": "ASR model",
    "Semantic retrieval": "Semantic retrieval",
    "Qt framework": "Qt framework",
    "Python dependencies": "Python deps",
    "ASR runtime (NeMo-Speech.cpp)": "ASR runtime",
    "Bible corpora": "Bible corpora",
    "NDI": "NDI",
    "Python runtime": "Python runtime",
    "Application files": "Application",
    "Visual assets": "Visual assets",
    "Other dependencies": "Other deps",
    "Fonts": "Fonts",
    "Licences and notices": "Notices",
    "Documentation": "Docs",
}
COLORS = [
    "#1f4e79", "#2e75b6", "#548235", "#c55a11", "#7030a0", "#bf9000",
    "#0f7b6c", "#a03030", "#5b6b7a", "#7f6000", "#3a5f8a", "#8e6c8a",
    "#4d4d4d", "#9c9c9c",
]


def human_mb(b: int) -> str:
    return f"{b / 1e6:.0f} MB" if b >= 1e6 else f"{b / 1e3:.0f} KB"


def squarify(values, x, y, w, h):
    """Binary-split treemap layout; returns rects in the same order as values."""
    rects = []
    items = list(values)

    def split(seq, x, y, w, h):
        if not seq:
            return
        if len(seq) == 1:
            rects.append(QRectF(x, y, w, h))
            return
        total = sum(v for _, v in seq) or 1
        acc, cut = 0.0, 1
        for i, (_, v) in enumerate(seq[:-1], start=1):
            acc += v
            cut = i
            if acc >= total / 2:
                break
        left, right = seq[:cut], seq[cut:]
        frac = sum(v for _, v in left) / total
        if w >= h:
            split(left, x, y, w * frac, h)
            split(right, x + w * frac, y, w * (1 - frac), h)
        else:
            split(left, x, y, w, h * frac)
            split(right, x, y + h * frac, w, h * (1 - frac))

    indexed = list(enumerate(items))
    indexed.sort(key=lambda pair: -pair[1])
    split(indexed, x, y, w, h)
    ordered = [None] * len(items)
    for order, (original, _) in enumerate(indexed):
        pass
    # rects are produced in descending-value order; map back to input order
    result = [None] * len(items)
    for (original, _), rect in zip(indexed, rects):
        result[original] = rect
    return result


def draw_treemap(components, path: Path) -> None:
    img = QImage(1600, 900, QImage.Format.Format_ARGB32)
    img.fill(QColor("#ffffff"))
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    p.setFont(QFont("Segoe UI", 22, QFont.Weight.Bold))
    p.setPen(QColor("#111111"))
    p.drawText(QRectF(30, 16, 1540, 40), Qt.AlignmentFlag.AlignLeft, "VSL 1.0.1 — extracted application size by component (1,789,130,501 bytes)")
    values = [c["bytes"] for c in components]
    rects = squarify(values, 30, 70, 1540, 800)
    for i, (c, rect) in enumerate(zip(components, rects)):
        color = QColor(COLORS[i % len(COLORS)])
        p.fillRect(rect, color)
        p.setPen(QPen(QColor("#ffffff"), 2))
        p.drawRect(rect)
        if rect.width() > 120 and rect.height() > 46:
            p.setPen(QColor("#ffffff"))
            p.setFont(QFont("Segoe UI", 15, QFont.Weight.Bold))
            p.drawText(rect.adjusted(8, 6, -8, -8), Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft,
                       SHORT.get(c["name"], c["name"]))
            p.setFont(QFont("Segoe UI", 13))
            p.drawText(rect.adjusted(8, 30, -8, -8), Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft,
                       f"{c['bytes'] / 1e9:.3f} GB · {c['percent']:.1f}%")
    p.end()
    img.save(str(path))


def draw_bars(components, path: Path) -> None:
    width, row = 1600, 46
    height = 120 + row * len(components)
    img = QImage(width, height, QImage.Format.Format_ARGB32)
    img.fill(QColor("#ffffff"))
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setFont(QFont("Segoe UI", 22, QFont.Weight.Bold))
    p.drawText(QRectF(30, 16, 1540, 40), Qt.AlignmentFlag.AlignLeft, "Component size (GB, binary GiB shown in labels)")
    maxb = max(c["bytes"] for c in components)
    bar_x, bar_w = 330, 980
    for i, c in enumerate(components):
        y = 80 + i * row
        color = QColor(COLORS[i % len(COLORS)])
        length = int(bar_w * c["bytes"] / maxb)
        p.fillRect(QRectF(bar_x, y + 8, length, 26), color)
        p.setPen(QColor("#111111"))
        p.setFont(QFont("Segoe UI", 13))
        p.drawText(QRectF(30, y + 6, 290, 30), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                   SHORT.get(c["name"], c["name"]))
        p.setFont(QFont("Segoe UI", 13, QFont.Weight.Bold))
        p.drawText(QRectF(bar_x + length + 12, y + 6, 260, 30), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   f"{c['bytes'] / (1 << 30):.3f} GiB · {c['percent']:.2f}%")
    p.end()
    img.save(str(path))


def draw_pie(components, path: Path) -> None:
    img = QImage(1200, 760, QImage.Format.Format_ARGB32)
    img.fill(QColor("#ffffff"))
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setFont(QFont("Segoe UI", 22, QFont.Weight.Bold))
    p.drawText(QRectF(30, 16, 1140, 40), Qt.AlignmentFlag.AlignLeft, "Share of the 1.789 GB extracted payload")
    side = 560
    rect = QRectF(40, 100, side, side)
    start = 90 * 16
    for i, c in enumerate(components):
        span = int(-c["percent"] * 3.6 * 16)
        p.setBrush(QColor(COLORS[i % len(COLORS)]))
        p.setPen(QPen(QColor("#ffffff"), 2))
        p.drawPie(rect, start, span)
        start += span
    p.setFont(QFont("Segoe UI", 12))
    x, y = 660, 110
    for i, c in enumerate(components):
        p.fillRect(QRectF(x, y + 3, 16, 16), QColor(COLORS[i % len(COLORS)]))
        p.setPen(QColor("#111111"))
        p.drawText(QRectF(x + 26, y, 460, 24), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   f"{SHORT.get(c['name'], c['name'])} — {c['percent']:.2f}%")
        y += 34
    p.end()
    img.save(str(path))


def main() -> int:
    app = QGuiApplication(sys.argv)  # noqa: F841 - required for fonts/painting
    OUT.mkdir(parents=True, exist_ok=True)
    data = json.loads((ROOT / "logs" / "v101_size_summary.json").read_text(encoding="utf-8"))
    components = [{"name": k, **v} for k, v in
                  sorted(data["components"].items(), key=lambda kv: -kv[1]["bytes"])]
    draw_treemap(components, OUT / "v101_size_treemap.png")
    draw_bars(components, OUT / "v101_size_bars.png")
    draw_pie(components, OUT / "v101_size_pie.png")
    print("charts written to", OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
