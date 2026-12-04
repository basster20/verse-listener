"""Drive the real Qt Quick windows with synthetic input.

This is not a QML-level state poke: clicks and keys are delivered to the
``QQuickWindow`` through ``QTest``, so the same event path an operator exercises
(hover, press, release, focus, popup handling) runs here. Items are located by
their visible text, button label, tooltip or placeholder, then mapped to scene
coordinates.

Only used by the audit runners; the application itself never imports it.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Iterable

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest

from .util import qimage_hash


class ItemNotFound(RuntimeError):
    pass


class Ui:
    """Synthetic operator for one application instance."""

    def __init__(self, app, controller, operator, out_dir: Path) -> None:
        self.app = app
        self.controller = controller
        self.operator = operator
        self.out_dir = Path(out_dir)
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.steps: list[dict] = []
        self._index = 0
        self.shots: list[str] = []

    # ---------------------------------------------------------------- lookup

    def _walk(self, item: QQuickItem) -> Iterable[QQuickItem]:
        # The broadcast canvas is a render target parked outside the window, not
        # operator UI: its verse text must not be found or clicked by the audits.
        if item.objectName() == "broadcastCanvas":
            return
        yield item
        for child in item.childItems():
            if isinstance(child, QQuickItem):
                yield from self._walk(child)

    def _windows(self) -> list:
        windows = [self.operator] + [
            state for state in (self.controller.outputs.view(ch.channelId) for ch in self.controller.presentation.channels) if state
        ]
        return [window for window in windows if window is not None and window.isVisible()]

    def items(self) -> list[QQuickItem]:
        found: list[QQuickItem] = []
        for window in self._windows():
            root = window.contentItem()
            if root is not None:
                found.extend(self._walk(root))
        return found

    def visible(self, item: QQuickItem) -> bool:
        if not item.isVisible() or item.width() <= 0 or item.height() <= 0:
            return False
        parent = item.parentItem()
        while parent is not None:
            if not parent.isVisible():
                return False
            parent = parent.parentItem()
        return True

    def find(
        self,
        *,
        text: str | None = None,
        label: str | None = None,
        tooltip: str | None = None,
        placeholder: str | None = None,
        icon: str | None = None,
        nth: int = 0,
        require_visible: bool = True,
        within: QQuickItem | None = None,
    ) -> QQuickItem:
        candidates = []
        pool = self._walk(within) if within is not None else self.items()
        for item in pool:
            if require_visible and not self.visible(item):
                continue
            if text is not None and str(item.property("text") or "") != text:
                continue
            if label is not None and str(item.property("label") or "") != label:
                continue
            if tooltip is not None and str(item.property("tooltip") or "") != tooltip:
                continue
            if placeholder is not None and str(item.property("placeholderText") or "") != placeholder:
                continue
            if icon is not None and str(item.property("name") or "") != icon:
                continue
            candidates.append(item)
        if len(candidates) <= nth:
            description = text or label or tooltip or placeholder or icon
            raise ItemNotFound(f"no visible item for {description!r} (found {len(candidates)})")
        return candidates[nth]

    def count(self, **kwargs) -> int:
        try:
            self.find(**kwargs)
        except ItemNotFound:
            return 0
        total = 1
        while True:
            try:
                self.find(nth=total, **kwargs)
            except ItemNotFound:
                return total
            total += 1

    # --------------------------------------------------------------- actions

    def point(self, item: QQuickItem, fx: float = 0.5, fy: float = 0.5) -> QPoint:
        scene = item.mapToScene(QPointF(item.width() * fx, item.height() * fy))
        return QPoint(int(scene.x()), int(scene.y()))

    def wait(self, ms: int = 140) -> None:
        QTest.qWait(ms)

    def click_point(self, window, point: QPoint, button=Qt.LeftButton) -> None:
        QTest.mouseMove(window, point)
        QTest.mouseClick(window, button, Qt.NoModifier, point)
        self.wait()

    def click(self, item: QQuickItem, fx: float = 0.5, fy: float = 0.5) -> None:
        if self.ensure_visible(item):
            self.wait(200)
        window = item.window()
        self.click_point(window, self.point(item, fx, fy))

    def ensure_visible(self, item: QQuickItem, margin: int = 16) -> bool:
        """Scroll the item's Flickable so the item sits in the upper third.

        Reaching an off-screen control is setup, not the behaviour under test, so
        the scroll position is set directly; the press and release still go
        through the real window event path.
        """

        scroller = self.scroll_parent(item)
        if scroller is None:
            return False
        rect = self.scene_rect(scroller)
        point = self.point(item)
        if rect.top() + margin <= point.y() <= rect.bottom() - margin:
            return False
        content_y = float(scroller.property("contentY") or 0.0)
        target = content_y + (point.y() - (rect.top() + rect.height() / 3))
        max_y = max(0.0, float(scroller.property("contentHeight") or 0.0) - float(scroller.property("height") or 0.0))
        scroller.setProperty("contentY", max(0.0, min(target, max_y)))
        self.wait(150)
        return True

    def flick(self, item: QQuickItem, distance: float, steps: int = 6) -> None:
        """Press, drag and release over a Flickable like a mouse user scrolling."""

        window = item.window()
        start = self.point(item, 0.5, 0.85)
        end = QPoint(start.x(), int(start.y() - distance))
        QTest.mousePress(window, Qt.LeftButton, Qt.NoModifier, start)
        for index in range(1, steps + 1):
            x = start.x()
            y = int(start.y() + (end.y() - start.y()) * index / steps)
            QTest.mouseMove(window, QPoint(x, y))
            self.wait(16)
        QTest.mouseRelease(window, Qt.LeftButton, Qt.NoModifier, end)
        self.wait(300)

    def scene_rect(self, item: QQuickItem):
        from PySide6.QtCore import QRectF

        origin = item.mapToScene(QPointF(0, 0))
        return QRectF(origin.x(), origin.y(), item.width(), item.height())

    def on_screen(self, item: QQuickItem) -> bool:
        window = item.window()
        if window is None:
            return False
        point = self.point(item)
        if not (0 <= point.y() <= window.height() and 0 <= point.x() <= window.width()):
            return False
        scroller = self.scroll_parent(item)
        if scroller is not None:
            rect = self.scene_rect(scroller)
            if not (rect.top() <= point.y() <= rect.bottom() and rect.left() <= point.x() <= rect.right()):
                return False
        return True

    def scroll_parent(self, item: QQuickItem):
        parent = item.parentItem()
        while parent is not None:
            if parent.property("contentY") is not None and parent.property("contentHeight") is not None:
                return parent
            parent = parent.parentItem()
        return None

    def bring_into_view(self, item: QQuickItem, margin: int = 10, attempts: int = 26) -> bool:
        """Scroll the item's nearest Flickable until its centre is on screen.

        Qt reports items inside a clipped ListView/ScrollView as visible even when
        they are scrolled out of view, so a click at their scene position would
        land outside the viewport. This wheels the nearest scrollable ancestor the
        same way an operator would.
        """

        window = item.window()
        if window is None:
            return False
        scroller = self.scroll_parent(item)
        if scroller is None:
            return False

        def in_view() -> bool:
            point = self.point(item)
            rect = self.scene_rect(scroller)
            return (
                margin <= point.y() <= window.height() - margin
                and rect.top() + margin <= point.y() <= rect.bottom() - margin
            )

        # Position the Flickable the way a wheel would, then let any reflow
        # (an expanded inspector section grows its body) settle before trusting
        # the item's scene position. Wheel bursts alone are unreliable for the
        # ~2400 px inspector and can be undone by a section expanding.
        scrolled = False
        for _ in range(attempts):
            if in_view():
                return scrolled
            rect = self.scene_rect(scroller)
            distance = self.point(item).y() - rect.center().y()
            content_y = float(scroller.property("contentY") or 0.0)
            content_height = float(scroller.property("contentHeight") or 0.0)
            limit = max(0.0, content_height - scroller.height())
            target = max(0.0, min(limit, content_y + distance))
            if abs(target - content_y) < 1.0:
                break
            scroller.setProperty("contentY", target)
            scrolled = True
            self.wait(140)
        return scrolled and in_view()

    def click_text(self, text: str, nth: int = 0, fx: float = 0.5, fy: float = 0.5) -> None:
        self.click(self.find(text=text, nth=nth), fx, fy)

    def click_label(self, label: str, nth: int = 0) -> None:
        self.click(self.find(label=label, nth=nth))

    def click_tooltip(self, tooltip: str) -> None:
        self.click(self.find(tooltip=tooltip))

    def click_icon(self, icon: str, nth: int = 0) -> None:
        self.click(self.find(icon=icon, nth=nth))

    def wheel(self, item: QQuickItem, steps: int = -3) -> None:
        self.wheel_at(item, steps, self.point(item))

    def wheel_at(self, item: QQuickItem, steps: int, at: QPointF | QPoint) -> None:
        window = item.window()
        point = QPoint(int(at.x()), int(at.y()))
        from PySide6.QtGui import QWheelEvent

        event = QWheelEvent(
            QPointF(point),
            QPointF(window.mapToGlobal(point)),
            QPoint(0, 0),
            QPoint(0, 120 * steps),
            Qt.NoButton,
            Qt.NoModifier,
            Qt.ScrollUpdate,
            False,
        )
        QGuiApplication.sendEvent(window, event)
        self.wait(120)

    def select_option(self, selector: QQuickItem, value: str, attempts: int = 3) -> bool:
        """Open a Select and click the option row for ``value``.

        Rows carry ``selectOption:<value>`` object names, so this never picks a
        status label that happens to share the option's text.
        """

        for _ in range(attempts):
            self.click(selector)
            deadline = time.monotonic() + 1.5
            row = None
            while time.monotonic() < deadline and row is None:
                for item in self.items():
                    if item.objectName() == f"selectOption:{value}" and self.visible(item):
                        row = item
                        break
                if row is None:
                    self.wait(60)
            if row is not None:
                self.click(row)
                self.wait(300)
                if selector.property("value") == value:
                    return True
        return False

    def type_into(self, item: QQuickItem, text: str, clear: bool = True) -> None:
        self.click(item)
        window = item.window()
        # A Quick TextInput only accepts keys while its window holds the
        # keyboard focus; clicking a field in a deactivated operator window
        # must activate that window or the typing goes nowhere.
        if QGuiApplication.focusWindow() is not window:
            window.requestActivate()
            for _ in range(12):
                if QGuiApplication.focusWindow() is window:
                    break
                self.wait(60)
            self.click(item)
        if clear:
            QTest.keyClick(window, Qt.Key_A, Qt.ControlModifier)
        self.type_text(window, text)

    def type_text(self, window, text: str) -> None:
        """Send printable characters as real key press/release pairs.

        PySide6 exposes only the QWidget overload of ``QTest.keyClicks``, so a
        QQuickWindow has to be driven with QKeyEvent directly.
        """

        from PySide6.QtCore import QEvent
        from PySide6.QtGui import QKeyEvent

        for character in text:
            for event_type in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
                event = QKeyEvent(event_type, Qt.Key_unknown, Qt.NoModifier, character)
                QGuiApplication.sendEvent(window, event)
            self.wait(15)
        self.wait(120)

    def key(self, sequence: str, window=None) -> None:
        window = window or self.operator
        window.requestActivate()
        self.wait(120)
        # Window shortcuts only fire for the focused window; on Windows a
        # requestActivate() can be honoured late, so wait for focus to land.
        from PySide6.QtGui import QGuiApplication

        for _ in range(10):
            focus = QGuiApplication.focusWindow()
            if focus is window:
                break
            window.raise_()
            window.requestActivate()
            self.wait(120)
        modifiers = Qt.NoModifier
        key_name = sequence
        if "+" in sequence:
            parts = sequence.split("+")
            key_name = parts[-1]
            for modifier in parts[:-1]:
                modifiers |= {
                    "Ctrl": Qt.ControlModifier,
                    "Alt": Qt.AltModifier,
                    "Shift": Qt.ShiftModifier,
                }[modifier]
        named = {"Esc": Qt.Key_Escape, "Enter": Qt.Key_Return, "Tab": Qt.Key_Tab}
        code = named.get(key_name) or getattr(Qt, f"Key_{key_name.upper()}", None)
        if code is None:
            raise ValueError(f"unknown key {sequence}")
        QTest.keyClick(window, code, modifiers)
        self.wait(160)

    def press_enter(self, item: QQuickItem) -> None:
        QTest.keyClick(item.window(), Qt.Key_Return)
        self.wait(160)

    # ----------------------------------------------------------- observation

    def grab(self, window, name: str | None = None):
        image = window.grabWindow()
        if name:
            path = self.out_dir / f"{self._index:02d}_{name}.png"
            image.save(str(path), "PNG")
            self.shots.append(str(path))
        return image

    def shot(self, name: str, window=None):
        self._index += 1
        return self.grab(window or self.operator, name)

    def output_image(self, channel_id: str, name: str | None = None):
        view = self.controller.outputs.view(channel_id)
        if view is None:
            return None
        return self.grab(view, name)

    def outputs_identical(self) -> bool:
        left = self.output_image("presentation")
        right = self.output_image("hdmi")
        if left is None or right is None:
            return False
        return qimage_hash(left) == qimage_hash(right)

    def output_hash(self, channel_id: str) -> str:
        image = self.output_image(channel_id)
        return qimage_hash(image) if image is not None else ""

    def is_black(self, channel_id: str) -> bool:
        image = self.output_image(channel_id)
        if image is None:
            return False
        converted = image.convertToFormat(image.Format.Format_RGBA8888)
        for x, y in ((4, 4), (image.width() // 2, image.height() // 2), (image.width() - 5, image.height() - 5)):
            color = converted.pixelColor(x, y)
            if color.red() + color.green() + color.blue() > 12:
                return False
        return True

    def state(self) -> dict:
        controller = self.controller
        channels = {ch.channelId: ch.mode for ch in controller.presentation.channels}
        theme = controller.themes.activeTheme
        return {
            "feature": controller.ui.feature,
            "overlay": controller.ui.overlay,
            "aspect": controller.ui.aspect,
            "zoom": round(controller.ui.zoom, 3),
            "grid": controller.ui.grid,
            "hud": controller.ui.debugHud,
            "verse": controller.presentation.reference,
            "revision": controller.presentation.revision,
            "channels": channels,
            "theme": theme.themeName,
            "theme_id": controller.themes.activeId,
            "dirty": theme.dirty,
            "theme_count": controller.themes.count,
            "open_windows": controller.outputs.openCount,
            "fullscreen": {s.channelId: s.fullScreen for s in controller.outputs.views},
            "font": theme.resolvedFontFamily,
            "size": theme.fontSize,
            "alignment": theme.textAlignment,
            "vertical": theme.verticalAlign,
            "case": theme.textCase,
            "background_type": theme.backgroundType,
            "content_width": round(theme.contentWidth, 3),
            "text_area": round(theme.textAreaHeight, 3),
            "line_spacing": round(theme.lineSpacing, 3),
            "letter_spacing": round(theme.letterSpacing, 2),
            "shadow": theme.shadowEnabled,
        }

    # ---------------------------------------------------------------- record

    def step(self, name: str, expected: str, action, verify) -> bool:
        self._index += 1
        started = time.perf_counter()
        error = ""
        observed = ""
        ok = False
        try:
            action()
            ok, observed = verify()
        except Exception as failure:  # noqa: BLE001 - every failure is recorded
            error = f"{type(failure).__name__}: {failure}"
            observed = error
        entry = {
            "step": name,
            "expected": expected,
            "observed": observed,
            "result": "pass" if ok else "fail",
            "ms": round((time.perf_counter() - started) * 1000, 1),
        }
        if error:
            entry["error"] = error
        self.steps.append(entry)
        print(f"[{'PASS' if ok else 'FAIL'}] {name} - {observed or error}", flush=True)
        return ok

    def report(self, name: str, extra: dict | None = None) -> Path:
        path = self.out_dir / f"{name}.json"
        document = {
            "generated": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "steps": self.steps,
            "screenshots": self.shots,
            "passed": sum(1 for step in self.steps if step["result"] == "pass"),
            "failed": sum(1 for step in self.steps if step["result"] == "fail"),
        }
        if extra:
            document.update(extra)
        path.write_text(json.dumps(document, indent=2), encoding="utf-8")
        print(f"wrote {path} ({document['passed']} passed, {document['failed']} failed)", flush=True)
        return path
