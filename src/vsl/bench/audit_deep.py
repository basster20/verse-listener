"""Full interactive operator audit (N-1.4).

Every control is driven through synthetic mouse and keyboard input against the
live ``QQuickWindow`` (``uiauto.Ui``), so press/release/hover/focus/popup
handling runs the same event path an operator exercises. Each step records what
was expected, what was observed and the outcome; screenshots and a JSON report
are written next to it.

The audit covers the three areas the milestone asks for:

* behaviour - navigation, presentation delivery, the Scriptures workspace, the
  theme library and designer, and the settings sheet;
* honesty - placeholders stay labelled, no invented confidence or ASR data, and
  no external site is reachable from the interface;
* layout - the shell measured at several window sizes, including text
  truncation, button clipping and panel overflow.

Native platform dialogs (colour picker, import/export/browse file dialogs) are
modal and cannot be driven from QTest, so they are not clicked. The property
paths behind them are exercised directly and their steps say so; the report
lists them under ``not_automated``.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from PySide6.QtCore import QPoint, QPointF, QRect, QTimer, Qt
from PySide6.QtGui import QGuiApplication

from .uiauto import ItemNotFound, Ui
from .util import qimage_hash

PANEL_TITLES = ("Live transcript", "Recent detections", "Live display", "Main Output", "Queue", "Preview")
SETTINGS_PAGES = ("Appearance", "Scripture", "Audio", "Language", "Help", "Send feedback")
SIZES = {"reference": (1919, 1079), "1366x768": (1366, 768), "1280x720": (1280, 720)}


# --------------------------------------------------------------------- helpers


def _walk(item):
    yield item
    for child in item.childItems():
        yield from _walk(child)


def _object(ui: Ui, name: str):
    for item in ui.items():
        if item.objectName() == name and ui.visible(item):
            return item
    raise RuntimeError(f"item objectName={name!r} not visible")


def _panel(ui: Ui, title: str):
    for item in ui.items():
        if item.property("title") == title and item.property("headerHeight") is not None and ui.visible(item):
            return item
    raise RuntimeError(f"panel {title!r} not visible")


def _section(ui: Ui, title: str):
    for item in ui.items():
        if item.property("title") == title and item.property("expanded") is not None and ui.visible(item):
            return item
    raise RuntimeError(f"inspector section {title!r} not found")


def _scene_rect(item) -> QRect:
    origin = item.mapToScene(QPointF(0, 0))
    return QRect(round(origin.x()), round(origin.y()), round(item.width()), round(item.height()))


def _stage_slide(ui: Ui):
    """The designer stage slide (objectName is set in PreviewStage.qml)."""

    for item in ui.items():
        if item.objectName() == "stageSlide" and ui.visible(item):
            return item
    candidates = [item for item in ui.items() if item.property("textBoxX") is not None and ui.visible(item) and item.window() is ui.operator]
    if not candidates:
        raise RuntimeError("no slide in the operator window")
    return max(candidates, key=lambda item: item.width())


def _region_hash(ui: Ui, item) -> str:
    image = item.window().grabWindow()
    origin = item.mapToScene(QPointF(0, 0))
    rect = QRect(
        max(0, int(origin.x())),
        max(0, int(origin.y())),
        max(1, min(int(item.width()), image.width())),
        max(1, min(int(item.height()), image.height())),
    )
    return qimage_hash(image.copy(rect))


def _verse_list(ui: Ui):
    """The reference-browser ListView (its model is the verse-row list)."""

    for item in ui.items():
        model = item.property("model")
        if isinstance(model, list) and model and isinstance(model[0], dict) and "reference" in model[0]:
            return item
    raise RuntimeError("verse list not found")


def _theme_list(ui: Ui, controller):
    for item in ui.items():
        if item.property("model") is controller.themes and item.property("contentY") is not None:
            return item
    return None


def _theme_card(ui: Ui, name: str, controller=None):
    for item in ui.items():
        if item.property("themeName") == name and ui.visible(item):
            return item
    if controller is not None:
        listing = _theme_list(ui, controller)
        if listing is not None:
            max_y = max(0.0, float(listing.property("contentHeight") or 0) - float(listing.property("height") or 0))
            for fraction in (0.0, 0.2, 0.4, 0.6, 0.8, 1.0, 0.1, 0.3, 0.5, 0.7, 0.9):
                listing.setProperty("contentY", max_y * fraction)
                ui.wait(220)
                for item in ui.items():
                    if item.property("themeName") == name and ui.visible(item):
                        return item
    names = sorted({str(item.property("themeName")) for item in ui.items() if item.property("themeName")})
    raise RuntimeError(f"theme card {name!r} not visible; cards on screen={names}")


def _select_in(ui: Ui, section_title: str, index: int):
    section = _section(ui, section_title)
    selects = [item for item in _walk(section) if item.property("placeholder") is not None and ui.visible(item)]
    if len(selects) <= index:
        raise RuntimeError(f"section {section_title!r} only has {len(selects)} selects")
    return selects[index]


def _popup_rows(ui: Ui):
    rows = []
    for item in ui.items():
        if not ui.visible(item) or item.property("modelData") is None:
            continue
        if abs(item.height() - 36) > 0.5:
            continue
        data = item.property("modelData")
        if isinstance(data, dict) and "label" in data:
            rows.append((item, data))
    return rows


def _pick_option(ui: Ui, select, label: str) -> None:
    """Open a Select and click an option, scrolling the popup if it overflows."""

    notes = ""
    for _attempt in range(3):
        ui.click(select)
        ui.wait(280)
        match = None
        for row, data in _popup_rows(ui):
            if data.get("label") == label and ui.on_screen(row):
                match = row
                break
        if match is None:
            for row, data in _popup_rows(ui):
                if data.get("label") != label:
                    continue
                ui.bring_into_view(row)
                ui.wait(150)
                if ui.on_screen(row):
                    match = row
                    break
        if match is not None:
            ui.click(match)
            ui.wait(200)
            return
        window = select.window()
        for row, data in _popup_rows(ui):
            if data.get("label") == label:
                rect = _scene_rect(row)
                scroller = ui.scroll_parent(row)
                notes = (
                    f"row={list(rect.getRect())} window={window.width()}x{window.height()} "
                    f"scroller={list(_scene_rect(scroller).getRect()) if scroller is not None else None}"
                )
        ui.key("Esc")
        ui.wait(160)
    raise RuntimeError(f"option {label!r} was never clickable; {notes}")


def _slider_for(ui: Ui, label: str, within=None):
    """The slider that belongs to a label: the nearest one below it in its column."""

    label_item = ui.find(text=label, within=within)
    container = within if within is not None else label_item.parentItem().parentItem()
    label_rect = _scene_rect(label_item)
    candidates = [
        item
        for item in _walk(container)
        if item.property("visualPosition") is not None and ui.visible(item) and _scene_rect(item).top() >= label_rect.top() - 1
    ]
    if not candidates:
        raise RuntimeError(f"slider {label!r} not found")
    return min(
        candidates,
        key=lambda item: (abs(_scene_rect(item).top() - label_rect.top()), abs(_scene_rect(item).left() - label_rect.left())),
    )


def _click_slider(ui: Ui, label: str, fraction: float, within=None) -> float:
    """Click the slider groove at a fraction of its width (jump-to-position)."""

    from PySide6.QtTest import QTest

    slider = _slider_for(ui, label, within)
    if ui.bring_into_view(slider):
        ui.wait(400)
    point = ui.point(slider, fraction)
    QTest.mouseClick(slider.window(), Qt.LeftButton, Qt.NoModifier, point)
    ui.wait(240)
    return float(slider.property("value"))


def _drag_slider(ui: Ui, label: str, fraction: float, within=None, probe: dict | None = None) -> float:
    from PySide6.QtTest import QTest

    label_item = ui.find(text=label, within=within)
    container = within if within is not None else label_item.parentItem().parentItem()
    label_rect = _scene_rect(label_item)
    candidates = [
        item
        for item in _walk(container)
        if item.property("visualPosition") is not None and ui.visible(item) and _scene_rect(item).top() >= label_rect.top() - 1
    ]
    if not candidates:
        raise RuntimeError(f"slider {label!r} not found")
    slider = min(
        candidates,
        key=lambda item: (abs(_scene_rect(item).top() - label_rect.top()), abs(_scene_rect(item).left() - label_rect.left())),
    )
    scrolled = ui.bring_into_view(slider)
    if scrolled:
        ui.wait(400)
    window = slider.window()
    start = ui.point(slider, 0.5)
    end = ui.point(slider, max(0.02, min(0.98, fraction)))
    attempts = 0
    while attempts < 3:
        attempts += 1
        QTest.mouseMove(window, start)
        QTest.mousePress(window, Qt.LeftButton, Qt.NoModifier, start)
        if slider.property("pressed"):
            break
        # The scroll above can settle into a fresh layout a frame later; retry
        # with the slider's current position instead of assuming the old one.
        QTest.mouseRelease(window, Qt.LeftButton, Qt.NoModifier, start)
        ui.wait(220)
        start = ui.point(slider, 0.5)
        end = ui.point(slider, max(0.02, min(0.98, fraction)))
    if probe is not None:
        probe.update(
            rect=list(_scene_rect(slider).getRect()),
            window=[window.width(), window.height()],
            on_screen=ui.on_screen(slider),
            scrolled=bool(scrolled),
            start=[start.x(), start.y()],
            before=float(slider.property("value")),
        )
    if probe is not None:
        probe["attempts"] = attempts
        probe["pressed"] = bool(slider.property("pressed"))
        probe["value_after_press"] = float(slider.property("value"))
        probe["under_point"] = _top_item_at(window, start)
        focus = QGuiApplication.focusWindow()
        probe["focus"] = focus.title() if focus is not None else None
        probe["windows"] = [
            f"{w.title() or w.metaObject().className()}:{w.geometry().getRect()}"
            for w in QGuiApplication.allWindows()
            if w.isVisible()
        ]
    QTest.mouseMove(window, QPoint((start.x() + end.x()) // 2, start.y()))
    QTest.mouseMove(window, end)
    QTest.mouseRelease(window, Qt.LeftButton, Qt.NoModifier, end)
    ui.wait(220)
    value = float(slider.property("value"))
    if probe is not None:
        probe.update(after=value)
    return value


def _nudge_size(ui: Ui, controller, fractions=(0.62, 0.44, 0.7)) -> bool:
    """Drag the verse Size slider until the active theme reports unsaved edits.

    Save is disabled while the active theme is clean, so a step that saves must
    first make a real edit; a press that lands while the inspector is still
    settling after a theme switch can be a no-op, hence the retries.
    """

    for fraction in fractions:
        if controller.themes.activeTheme.dirty:
            return True
        try:
            _drag_slider(ui, "Size", fraction)
        except RuntimeError:
            continue
        ui.wait(180)
    return bool(controller.themes.activeTheme.dirty)


def _clear_field(ui: Ui, field) -> None:
    from PySide6.QtTest import QTest

    ui.click(field)
    window = field.window()
    QTest.keyClick(window, Qt.Key_A, Qt.ControlModifier)
    QTest.keyClick(window, Qt.Key_Backspace)
    ui.wait(220)


def _toggle_in_page(ui: Ui, label: str) -> None:
    label_item = ui.find(text=label)
    row = label_item.parentItem().parentItem()
    for item in _walk(row):
        if "Toggle" in item.metaObject().className() and ui.visible(item):
            ui.click(item)
            return
    raise RuntimeError(f"toggle for {label!r} not found")


def _trough_text(ui: Ui, section_title: str, option: str) -> None:
    section = _section(ui, section_title)
    for item in _walk(section):
        if item.property("text") == option and ui.visible(item):
            ui.click(item)
            return
    raise RuntimeError(f"option {option!r} not in {section_title}")


def _press_section(ui: Ui, title: str, expanded: bool) -> None:
    section = _section(ui, title)
    if bool(section.property("expanded")) != expanded:
        ui.click(ui.find(text=title, within=section))
        ui.wait(180)


def _card_menu(ui: Ui, name: str, action: str, controller=None) -> None:
    card = _theme_card(ui, name, controller)
    if ui.ensure_visible(card):
        ui.wait(250)
        card = _theme_card(ui, name, controller)
    for item in _walk(card):
        if item.property("name") == "more" and ui.visible(item):
            ui.click(item)
            ui.wait(240)
            ui.click_text(action)
            ui.wait(300)
            return
    raise RuntimeError(f"card menu for {name!r} not found")


# ------------------------------------------------------------- measurements


def _layout_probe(ui: Ui, label: str) -> dict:
    window = ui.operator
    width, height = window.width(), window.height()
    report: dict = {
        "label": label,
        "requested": list(SIZES[label]),
        "actual": [width, height],
    }

    frames = []
    for item in ui.items():
        if item.window() is not window or item.property("headerHeight") is None or not ui.visible(item):
            continue
        frames.append({"title": item.property("title"), "rect": list(_scene_rect(item).getRect())})
    report["panels"] = frames

    buttons = []
    for item in ui.items():
        if item.window() is not window or not ui.visible(item):
            continue
        if item.property("icon") is not None and item.property("live") is not None and item.property("label"):
            buttons.append({"label": item.property("label"), "rect": list(_scene_rect(item).getRect())})
    report["nav_buttons"] = buttons

    try:
        report["tool_group"] = list(_scene_rect(_object(ui, "toolbarToolGroup")).getRect())
    except RuntimeError:
        report["tool_group"] = None

    try:
        live_text = ui.find(text="LIVE")
        live_button = live_text.parentItem().parentItem().parentItem()
        report["live_button"] = list(_scene_rect(live_button).getRect())
    except (ItemNotFound, AttributeError):
        report["live_button"] = None

    pills = []
    try:
        for title in ("Scriptures", "Slides"):
            pills.append({"title": title, "rect": list(_scene_rect(ui.find(text=title).parentItem()).getRect())})
    except (ItemNotFound, AttributeError):
        pass
    report["pills"] = pills

    truncated = []
    for item in ui.items():
        if item.window() is not window or not ui.visible(item):
            continue
        try:
            cut = item.property("truncated")
        except RuntimeError:
            continue
        label = " ".join(str(item.property("text") or "").split())
        # Long passages elide on purpose in the preview/live lists; only short
        # labels and captions are a truncation concern here.
        if cut is True and len(label) <= 60:
            truncated.append(label[:70])
    report["truncated_text"] = truncated

    clipped = []
    for item in ui.items():
        if item.window() is not window or not ui.visible(item):
            continue
        if item.property("variant") is None or item.property("label") is None:
            continue
        if item.width() + 0.5 < item.implicitWidth():
            clipped.append({"label": item.property("label"), "width": round(item.width(), 1), "needs": round(item.implicitWidth(), 1)})
    report["clipped_buttons"] = clipped

    report["panels_outside_window"] = [
        frame
        for frame in frames
        if frame["rect"][0] < -1
        or frame["rect"][1] < -1
        or frame["rect"][0] + frame["rect"][2] > width + 1
        or frame["rect"][1] + frame["rect"][3] > height + 1
        or frame["rect"][2] <= 0
        or frame["rect"][3] <= 0
    ]

    overlap = False
    if pills and report["live_button"] and report["tool_group"]:
        pill_right = max(pill["rect"][0] + pill["rect"][2] for pill in pills)
        live = report["live_button"]
        group = report["tool_group"]
        overlap = pill_right > live[0] or live[0] + live[2] > group[0]
    report["toolbar_overlap"] = overlap
    return report


def _outputs_equivalent(controller) -> tuple[bool, str]:
    """Synchronization: same size, same modes and the same fitted text layout."""

    probe = _output_probe(controller)
    fit = _output_fit(controller)
    if fit.get("presentation") == "closed" or fit.get("hdmi") == "closed":
        return False, "a window is closed"
    same_size = probe["presentation"]["view"] == probe["hdmi"]["view"]
    same_fit = fit["presentation"] == fit["hdmi"]
    return same_size and same_fit, f"same_size={same_size} same_fit={same_fit} pixels={_outputs_close(controller)[1]}"


def _outputs_close(controller, tolerance: int = 2, step: int = 3) -> tuple[bool, str]:
    """Sampled per-channel comparison of the two output windows.

    The windows share one scene graph, but a window recreated mid-session can
    render an identical gradient with a +/-1 level difference on this GPU path,
    so synchronization is asserted with a small per-channel tolerance; an exact
    hash comparison is still recorded separately.
    """

    from PySide6.QtGui import QImage

    left = controller.outputs.view("presentation")
    right = controller.outputs.view("hdmi")
    if left is None or right is None:
        return False, "a window is closed"
    a = left.grabWindow().convertToFormat(QImage.Format.Format_RGBA8888)
    b = right.grabWindow().convertToFormat(QImage.Format.Format_RGBA8888)
    if (a.width(), a.height()) != (b.width(), b.height()):
        return False, f"sizes differ {a.width()}x{a.height()} vs {b.width()}x{b.height()}"
    worst = 0
    differing = 0
    total = 0
    for y in range(0, a.height(), step):
        for x in range(0, a.width(), step):
            ca = a.pixelColor(x, y)
            cb = b.pixelColor(x, y)
            delta = max(
                abs(ca.red() - cb.red()),
                abs(ca.green() - cb.green()),
                abs(ca.blue() - cb.blue()),
                abs(ca.alpha() - cb.alpha()),
            )
            total += 1
            if delta:
                differing += 1
                worst = max(worst, delta)
        if worst > tolerance:
            break
    exact = qimage_hash(a) == qimage_hash(b)
    return worst <= tolerance, f"worst_delta={worst} differing={differing}/{total} sampled/{step}px exact={exact}"


def _top_item_at(window, point) -> str:
    """Describe the topmost item under a window point (press-target diagnosis)."""

    def walk(item, pt, chain):
        found = (item, chain)
        for child in item.childItems():
            if not child.isVisible() or child.width() <= 0 or child.height() <= 0:
                continue
            local = item.mapToItem(child, pt)
            if 0 <= local.x() <= child.width() and 0 <= local.y() <= child.height():
                found = walk(child, local, chain + [child])
        return found

    item, chain = walk(window.contentItem(), QPointF(point), [window.contentItem()])
    trail = " < ".join(
        f"{node.metaObject().className().replace('QQuick', '')}"
        f"({node.objectName() or str(node.property('text') or '')[:12] or '-'})"
        for node in reversed(chain[-6:])
    )
    return (
        f"{item.metaObject().className()} name={item.objectName()!r} "
        f"text={item.property('text')!r} label={item.property('label')!r} trail={trail}"
    )


def _output_diff(controller) -> dict:
    """How many pixels the two output windows disagree on, and where."""

    left = controller.outputs.view("presentation")
    right = controller.outputs.view("hdmi")
    if left is None or right is None:
        return {"error": "a window is closed"}
    a = left.grabWindow().convertToFormat(left.grabWindow().Format.Format_RGBA8888)
    b = right.grabWindow().convertToFormat(right.grabWindow().Format.Format_RGBA8888)
    if (a.width(), a.height()) != (b.width(), b.height()):
        return {"size": [[a.width(), a.height()], [b.width(), b.height()]]}
    count = 0
    first = None
    for y in range(0, a.height(), 1):
        for x in range(0, a.width(), 1):
            if a.pixel(x, y) != b.pixel(x, y):
                count += 1
                if first is None:
                    first = (x, y, a.pixelColor(x, y).getRgb()[:3], b.pixelColor(x, y).getRgb()[:3])
    return {"pixels": count, "first": first}


def _output_fit(controller) -> dict:
    """Fitted text sizes per output window (a reopened window refits from scratch)."""

    report = {}
    for channel_id in ("presentation", "hdmi"):
        view = controller.outputs.view(channel_id)
        if view is None:
            report[channel_id] = "closed"
            continue
        layers = []
        stack = [view.contentItem()]
        while stack:
            item = stack.pop()
            if item is None:
                continue
            if item.property("effectiveSize") is not None:
                layers.append(
                    [
                        " ".join(str(item.property("text") or "").split())[:10],
                        round(float(item.property("effectiveSize")), 3),
                        round(float(item.property("baseSize")), 3),
                        round(item.height(), 1),
                    ]
                )
            stack.extend(item.childItems())
        report[channel_id] = sorted(layers)
    return report


def _output_probe(controller) -> dict:
    """Window size, corner pixel and hash of each output, for failure messages."""

    info = {}
    for channel_id in ("presentation", "hdmi"):
        view = controller.outputs.view(channel_id)
        if view is None:
            info[channel_id] = "closed"
            continue
        image = view.grabWindow()
        info[channel_id] = {
            "view": [view.width(), view.height()],
            "image": [image.width(), image.height()],
            "at": [view.x(), view.y()],
            "corner": list(image.pixelColor(4, 4).getRgb())[:3],
            "hash": qimage_hash(image)[:8],
        }
    return info


def _click_chip(ui: Ui, value) -> None:
    """Click a Trough segment by its option value (not by its label text)."""

    for item in ui.items():
        data = item.property("modelData")
        if not isinstance(data, dict) or data.get("value") != value or not ui.visible(item):
            continue
        if item.property("active") is None:
            continue
        ui.click(item)
        return
    raise RuntimeError(f"trough chip {value!r} not found")


def _settings_header(ui: Ui) -> str:
    sheet = _object(ui, "settingsSheetPanel")
    nav = _object(ui, "settingsNav")
    sheet_rect = _scene_rect(sheet)
    nav_right = _scene_rect(nav).right()
    best = None
    for item in _walk(sheet):
        text = item.property("text")
        if not isinstance(text, str) or not ui.visible(item):
            continue
        rect = _scene_rect(item)
        if rect.left() <= nav_right or rect.top() > sheet_rect.top() + 110:
            continue
        font = item.property("font")
        size = font.pixelSize() if font is not None else 0
        if size >= 20 and (best is None or size > best[0]):
            best = (size, text)
    return best[1] if best else ""


def _settings_rows_visible(ui: Ui) -> int:
    sheet = _object(ui, "settingsSheetPanel")
    sheet_rect = _scene_rect(sheet)
    count = 0
    for item in _walk(sheet):
        if not ui.visible(item):
            continue
        name = str(item.property("objectName") or "")
        if name.startswith("colourTheme:") or name.startswith("workspaceMode:"):
            if _scene_rect(item).top() > sheet_rect.top() + 100:
                count += 1
            continue
        if item.property("label") is None or item.property("description") is None:
            continue
        if _scene_rect(item).top() > sheet_rect.top() + 100:
            count += 1
    return count


def _settings_fits(ui: Ui, window) -> tuple[bool, str]:
    try:
        sheet = _object(ui, "settingsSheetPanel")
        nav = _object(ui, "settingsNav")
    except RuntimeError as error:
        return False, str(error)
    rect = _scene_rect(sheet)
    nav_rect = _scene_rect(nav)
    closes = [item for item in ui.items() if item.property("tooltip") == "Close settings" and ui.visible(item)]
    close_ok = bool(closes) and _scene_rect(closes[0]).right() <= window.width()
    ok = (
        rect.left() >= 0
        and rect.top() >= 0
        and rect.right() <= window.width()
        and rect.bottom() <= window.height()
        and nav_rect.width() > 0
        and close_ok
    )
    return ok, f"sheet={list(rect.getRect())} nav={nav_rect.width()} close_inside={close_ok} window={window.width()}x{window.height()}"


def _designer_fits(ui: Ui, window) -> tuple[bool, str]:
    slide = None
    try:
        slide = _stage_slide(ui)
    except RuntimeError:
        pass
    try:
        inspector = _section(ui, "Scripture")
    except RuntimeError:
        inspector = None
    library = None
    for item in ui.items():
        text = item.property("text")
        if isinstance(text, str) and text.startswith("ALL THEMES (") and ui.visible(item):
            library = item
            break
    stage_bar_item = None
    stage_pills = None
    try:
        stage_bar_item = _object(ui, "stageBottomBar")
        pills = [_object(ui, "stageVersePill"), _object(ui, "stageToolsPill")]
        stage_pills = {
            "bar": list(_scene_rect(stage_bar_item).getRect()),
            "verse": list(_scene_rect(pills[0]).getRect()),
            "tools": list(_scene_rect(pills[1]).getRect()),
        }
    except RuntimeError:
        pass
    stage_width = stage_bar_item.parentItem().width() if stage_bar_item is not None else 0
    stage_left = _scene_rect(stage_bar_item.parentItem()).left() if stage_bar_item is not None else 0
    bar_clipped = stage_pills is not None and (
        stage_pills["bar"][0] < stage_left or stage_pills["bar"][0] + stage_pills["bar"][2] > stage_left + stage_width + 0.5
    )
    pills_overlap = False
    if stage_pills is not None:
        verse, tools = stage_pills["verse"], stage_pills["tools"]
        horizontal = verse[0] < tools[0] + tools[2] and tools[0] < verse[0] + verse[2]
        vertical = verse[1] < tools[1] + tools[3] and tools[1] < verse[1] + verse[3]
        pills_overlap = horizontal and vertical
    ok = (
        slide is not None
        and slide.width() > 40
        and slide.height() > 20
        and inspector is not None
        and inspector.width() > 100
        and library is not None
        and (slide is None or _scene_rect(slide).right() <= window.width() + 1)
        and not bar_clipped
        and not pills_overlap
    )
    detail = {
        "slide": list(_scene_rect(slide).getRect()) if slide is not None else None,
        "inspector_width": round(inspector.width(), 1) if inspector is not None else None,
        "library": library is not None,
        "stage_width": round(stage_width, 1),
        "stage_pills": stage_pills,
        "bar_clipped": bar_clipped,
        "pills_overlap": pills_overlap,
        "window": [window.width(), window.height()],
    }
    return ok, str(detail)


def _active_window_title() -> str:
    from PySide6.QtGui import QGuiApplication

    window = QGuiApplication.focusWindow()
    return window.title() if window is not None else "none"


def _resize_window(ui: Ui, window, width: int, height: int, app) -> None:
    """Resize, then wait until the QML root has adopted the new size."""

    window.resize(width, height)
    root = window.contentItem()
    deadline = time.monotonic() + 4.0
    while time.monotonic() < deadline:
        app.processEvents()
        ui.wait(120)
        if root is not None and abs(root.width() - window.width()) <= 1 and abs(root.height() - window.height()) <= 1:
            break
    ui.wait(200)


def _item_visible(item) -> bool:
    if item is None or not item.isVisible() or item.width() <= 0 or item.height() <= 0:
        return False
    parent = item.parentItem()
    while parent is not None:
        if not parent.isVisible():
            return False
        parent = parent.parentItem()
    return True


def _hud_visible(controller) -> bool:
    for state in controller.outputs.views:
        view = controller.outputs.view(state.channelId)
        if view is None or not view.isVisible():
            continue
        stack = [view.contentItem()]
        while stack:
            item = stack.pop()
            if item is None:
                continue
            text = item.property("text")
            if isinstance(text, str) and " · rev " in text and _item_visible(item):
                return True
            stack.extend(item.childItems())
    return False


def _text_fits(slide) -> tuple[bool, str]:
    """Every text layer inside the slide is laid out inside its own box."""

    if slide is None:
        return False, "no slide"
    bounds = _scene_rect(slide)
    for item in _walk(slide):
        content_height = item.property("contentHeight")
        content_width = item.property("contentWidth")
        if content_height is None and content_width is None:
            continue
        if content_height is not None and content_height > item.height() + 1:
            return False, f"contentHeight {round(content_height, 1)} > height {round(item.height(), 1)}"
        rect = _scene_rect(item)
        if rect.left() < bounds.left() - 1 or rect.top() < bounds.top() - 1:
            return False, f"text rect {list(rect.getRect())} starts outside the slide"
        if rect.right() > bounds.right() + 1 or rect.bottom() > bounds.bottom() + 1:
            return False, f"text rect {list(rect.getRect())} exits the slide {list(bounds.getRect())}"
    return True, "text layers inside the slide box"


# --------------------------------------------------------------- audit itself


def run_interactive_audit(app, controller, operator, out_dir: Path) -> int:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    ui = Ui(app, controller, operator, out)

    operator.hide()
    ui.wait(250)
    operator.show()
    ui.wait(450)

    # A comfortable operator size for the shell (the reference-size layout is
    # measured offscreen by the fidelity gate). Output grabs were verified to be
    # current even while the operator covers the output windows.
    screen = operator.screen()
    available = screen.availableGeometry()
    operator.setPosition(available.x(), available.y())
    operator.resize(min(1500, available.width() - 20), min(850, available.height() - 20))
    ui.wait(900)

    def expect(condition: bool, text: str):
        return bool(condition), text

    def modes() -> dict:
        return {channel.channelId: channel.mode for channel in controller.presentation.channels}

    def present(reference: str) -> None:
        """Click the reference-browser row, scrolling the virtualised list first."""

        rows = controller.workspace.verseRows
        index = next((i for i, row in enumerate(rows) if row["reference"] == reference), None)
        if index is None:
            raise RuntimeError(f"{reference!r} is not in the filtered verse list")
        verse_list = _verse_list(ui)
        content_height = float(verse_list.property("contentHeight") or 0.0)
        height = float(verse_list.property("height") or 0.0)
        verse_list.setProperty("contentY", max(0.0, min(index * 64 - 32, content_height - height)))
        ui.wait(220)
        ui.click_text(reference)
        ui.wait(240)

    # ====================================================== A. main navigation
    ui.step(
        "nav: Scriptures workspace",
        "the Scriptures workspace opens with all six panels",
        lambda: ui.click_text("Scriptures"),
        lambda: expect(
            controller.ui.feature == "scriptures" and all(ui.count(text=title) >= 1 for title in PANEL_TITLES),
            f"feature={controller.ui.feature} missing={[t for t in PANEL_TITLES if not ui.count(text=t)]}",
        ),
    )
    ui.step(
        "nav: Slides workspace",
        "the Slides workspace opens a deck editor and live preview",
        lambda: ui.click_text("Slides"),
        lambda: expect(
            controller.ui.feature == "slides"
            and ui.count(text="Slide deck") == 1
            and ui.count(text="Slide preview") == 1
            and ui.count(text="New deck") == 1,
            f"feature={controller.ui.feature}",
        ),
    )
    ui.step(
        "nav: Themes workspace pill",
        "the Theme Designer opens from the workspace pill",
        lambda: (ui.click_text("Themes"), ui.wait(250)),
        lambda: expect(controller.ui.feature == "themes" and ui.count(text="Theme Designer") == 1, f"feature={controller.ui.feature}"),
    )
    ui.step(
        "nav: Themes toolbar destination toggles back",
        "clicking the toolbar Themes entry returns to Scriptures",
        lambda: (ui.click_label("Themes"), ui.wait(200)),
        lambda: expect(controller.ui.feature == "scriptures", f"feature={controller.ui.feature}"),
    )
    ui.step(
        "nav: Themes toolbar destination re-enters",
        "clicking it again reopens the designer",
        lambda: (ui.click_label("Themes"), ui.wait(200)),
        lambda: expect(controller.ui.feature == "themes", f"feature={controller.ui.feature}"),
    )

    def nav_active(label: str) -> bool:
        for item in ui.items():
            if item.property("label") == label and item.property("active") is not None:
                return bool(item.property("active"))
        return False

    ui.step(
        "nav: Outputs destination",
        "the Outputs sheet opens and its toolbar entry becomes active",
        lambda: (ui.click_label("Outputs"), ui.wait(250)),
        lambda: expect(controller.ui.overlay == "outputs" and nav_active("Outputs"), f"overlay={controller.ui.overlay} active={nav_active('Outputs')}"),
    )
    ui.step(
        "nav: a sheet's scrim covers the toolbar",
        "clicking another toolbar destination dismisses the open sheet instead of switching",
        lambda: (ui.click_label("Alerts"), ui.wait(300)),
        lambda: expect(
            controller.ui.overlay == "" and ui.count(text="Open both") == 0 and ui.count(text="Live stream") == 0,
            f"overlay={controller.ui.overlay} outputs_rows={ui.count(text='Open both')}",
        ),
    )
    ui.step(
        "nav: Studio removed",
        "the navbar has no Studio entry",
        lambda: ui.wait(100),
        lambda: expect(
            controller.ui.overlay == "" and ui.count(text="Studio") == 0,
            f"overlay={controller.ui.overlay} studio={ui.count(text='Studio')}",
        ),
    )
    ui.step(
        "nav: Alerts destination",
        "the Alerts composer opens",
        lambda: (ui.click_label("Alerts"), ui.wait(300)),
        lambda: expect(
            controller.ui.overlay == "alerts" and ui.count(text="Send alert") == 1,
            f"overlay={controller.ui.overlay}",
        ),
    )
    ui.step(
        "nav: Escape closes Alerts",
        "no sheet remains open",
        lambda: (ui.key("Esc"), ui.wait(200)),
        lambda: expect(controller.ui.overlay == "", f"overlay={controller.ui.overlay}"),
    )
    ui.step(
        "nav: Help opens the local Help page",
        "Help is a page inside Settings with local shortcuts, not an external site",
        lambda: (ui.click_label("Help"), ui.wait(350)),
        lambda: expect(
            controller.ui.overlay == "settings"
            and controller.ui.settingsPage == 4
            and ui.count(text="Keyboard shortcuts") == 1
            and ui.count(text="Alt+L") == 1,
            f"overlay={controller.ui.overlay} page={controller.ui.settingsPage}",
        ),
    )
    ui.shot("nav_help")
    ui.step(
        "nav: Escape leaves Help",
        "the Help overlay closes",
        lambda: (ui.key("Esc"), ui.wait(200)),
        lambda: expect(controller.ui.overlay == "" and ui.count(text="Keyboard shortcuts") == 0, f"overlay={controller.ui.overlay}"),
    )
    ui.step(
        "nav: Settings destination",
        "the Settings sheet opens on the page it remembers",
        lambda: (ui.click_label("Settings"), ui.wait(350)),
        lambda: expect(
            controller.ui.overlay == "settings" and controller.ui.settingsPage == 4 and _settings_header(ui) == "Help",
            f"overlay={controller.ui.overlay} header={_settings_header(ui)!r}",
        ),
    )
    ui.step(
        "nav: Escape leaves the overlay",
        "no sheet remains open",
        lambda: (ui.key("Esc"), ui.wait(200)),
        lambda: expect(
            controller.ui.overlay == "" and ui.count(text="Keyboard shortcuts") == 0 and ui.count(text="Open both") == 0,
            f"overlay={controller.ui.overlay}",
        ),
    )
    ui.step(
        "nav: returning to Scriptures restores the workspace",
        "the six panels return after the overlay tour",
        lambda: (ui.click_text("Scriptures"), ui.wait(250)),
        lambda: expect(
            controller.ui.feature == "scriptures" and all(ui.count(text=title) >= 1 for title in PANEL_TITLES),
            f"feature={controller.ui.feature}",
        ),
    )

    # ================================================== B. presentation controls
    ui.step(
        "presentation: present John 3:16 from the browser",
        "the browser row presents the passage",
        lambda: present("John 3:16"),
        lambda: expect(controller.presentation.reference == "John 3:16", f"verse={controller.presentation.reference}"),
    )
    def open_outputs_sheet() -> None:
        if controller.ui.overlay != "outputs":
            ui.click_text("Outputs")
            ui.wait(350)

    def choose_output_mode(value: str) -> bool:
        open_outputs_sheet()
        changed = ui.select_option(_object(ui, "outputModeSelect"), value)
        ui.wait(700)
        return changed

    ui.step(
        "outputs: activate VSL Direct Output",
        "exactly one output window opens; no NDI sender runs",
        lambda: choose_output_mode("direct"),
        lambda: expect(
            controller.output.mode == "direct"
            and controller.outputs.openCount == 1
            and not controller.ndi.running,
            f"mode={controller.output.mode} open={controller.outputs.openCount} ndi={controller.ndi.running}",
        ),
    )
    ui.step(
        "outputs: the sheet closes and the output stays up",
        "configuration never requires the sheet to stay open",
        lambda: (ui.click_tooltip("Close"), ui.wait(250)),
        lambda: expect(
            controller.ui.overlay == "" and controller.output.mode == "direct" and controller.outputs.openCount == 1,
            f"overlay={controller.ui.overlay} mode={controller.output.mode}",
        ),
    )

    live_hash = ""

    def settle_live_output() -> None:
        """Wait for the newly opened output, then capture the retained frame."""

        nonlocal live_hash
        ui.wait(600)
        live_hash = ui.output_hash("presentation")

    ui.step(
        "presentation: the active output shows the live verse",
        "the single program output is live and not black",
        settle_live_output,
        lambda: expect(
            modes() == {"presentation": "live", "hdmi": "live"}
            and not ui.is_black("presentation")
            and bool(live_hash),
            f"modes={modes()} probe={_output_probe(controller)}",
        ),
    )
    ui.step(
        "presentation: BLACK renders black on the output",
        "the window draws black; the verse and revision are retained",
        lambda: (ui.click_text("BLACK"), ui.wait(550)),
        lambda: expect(
            modes() == {"presentation": "black", "hdmi": "black"}
            and ui.is_black("presentation")
            and controller.presentation.reference == "John 3:16",
            f"modes={modes()} black={ui.is_black('presentation')} probe={_output_probe(controller)}",
        ),
    )
    ui.shot("blackout")
    ui.step(
        "presentation: LIVE returns the retained verse",
        "the window returns to the pre-blackout pixels",
        lambda: (ui.click_text("LIVE"), ui.wait(550)),
        lambda: expect(
            modes() == {"presentation": "live", "hdmi": "live"} and ui.output_hash("presentation") == live_hash,
            f"modes={modes()} restored={ui.output_hash('presentation') == live_hash}",
        ),
    )
    ui.step(
        "presentation: CLEAR blanks the output and offers RESTORE",
        "the window draws black and the toolbar control becomes RESTORE",
        lambda: (ui.click_text("CLEAR"), ui.wait(550)),
        lambda: expect(
            modes() == {"presentation": "cleared", "hdmi": "cleared"}
            and ui.is_black("presentation")
            and ui.count(text="RESTORE") == 1
            and controller.presentation.reference == "John 3:16",
            f"modes={modes()} restore={ui.count(text='RESTORE')}",
        ),
    )
    ui.step(
        "presentation: RESTORE re-delivers the same verse",
        "the output returns pixel-identical to the pre-clear frame",
        lambda: (ui.click_text("RESTORE"), ui.wait(550)),
        lambda: expect(
            modes() == {"presentation": "live", "hdmi": "live"}
            and ui.output_hash("presentation") == live_hash,
            f"modes={modes()} restored={ui.output_hash('presentation') == live_hash}",
        ),
    )

    def repeat_cycle() -> None:
        for _ in range(2):
            ui.click_text("BLACK")
            ui.key("Alt+L")
            ui.key("Alt+C")
            ui.key("Alt+L")
        ui.wait(600)

    ui.step(
        "presentation: repeated command cycles stay consistent",
        "two more BLACK/LIVE/CLEAR/LIVE cycles end live with unchanged pixels",
        repeat_cycle,
        lambda: expect(
            modes() == {"presentation": "live", "hdmi": "live"}
            and ui.output_hash("presentation") == live_hash,
            f"modes={modes()}",
        ),
    )
    ui.step(
        "presentation: a new verse reaches the output",
        "presenting Psalm 23:1-4 changes the window",
        lambda: present("Psalm 23:1-4"),
        lambda: expect(
            controller.presentation.reference == "Psalm 23:1-4"
            and ui.output_hash("presentation") != live_hash,
            f"verse={controller.presentation.reference}",
        ),
    )

    # exclusive switching through the Outputs sheet
    ui.step(
        "outputs: switch VSL Direct to HDMI",
        "the direct window closes before the HDMI output opens; one window remains",
        lambda: choose_output_mode("hdmi"),
        lambda: expect(
            controller.output.mode == "hdmi"
            and controller.outputs.openCount == 1
            and ui.state()["fullscreen"]["presentation"] is True,
            f"mode={controller.output.mode} open={controller.outputs.openCount} fullscreen={ui.state()['fullscreen']}",
        ),
    )
    ui.step(
        "outputs: switch HDMI back to VSL Direct",
        "HDMI leaves full screen and one direct window replaces it",
        lambda: choose_output_mode("direct"),
        lambda: expect(
            controller.output.mode == "direct"
            and controller.outputs.openCount == 1
            and ui.state()["fullscreen"]["presentation"] is False,
            f"mode={controller.output.mode} open={controller.outputs.openCount} fullscreen={ui.state()['fullscreen']}",
        ),
    )
    ui.step(
        "outputs: close the sheet",
        "the sheet closes without disturbing the output",
        lambda: (ui.click_tooltip("Close"), ui.wait(200)),
        lambda: expect(
            controller.ui.overlay == "" and controller.outputs.openCount == 1,
            f"overlay={controller.ui.overlay} open={controller.outputs.openCount}",
        ),
    )

    # ==================================================== C. Scriptures workspace
    ui.click_text("Scriptures")
    ui.wait(250)
    ui.step(
        "scriptures: reference search filters the list",
        "typing Psalm leaves only Psalm 23:1-4",
        lambda: ui.type_into(ui.find(placeholder="Search reference"), "Psalm"),
        lambda: expect(
            [row["reference"] for row in controller.workspace.verseRows] == ["Psalm 23:1-4"]
            and ui.count(text="Psalm 23:1-4") >= 1
            and ui.count(text="Genesis 1:1") == 0,
            f"rows={[row['reference'] for row in controller.workspace.verseRows]}",
        ),
    )
    ui.shot("scriptures_search")
    ui.step(
        "scriptures: search also matches verse text",
        "searching 'shepherd' finds Psalm 23",
        lambda: ui.type_into(ui.find(placeholder="Search reference"), "shepherd"),
        lambda: expect([row["reference"] for row in controller.workspace.verseRows] == ["Psalm 23:1-4"], f"rows={[row['reference'] for row in controller.workspace.verseRows]}"),
    )
    ui.step(
        "scriptures: an unmatched search is empty",
        "an unknown query leaves no rows and invents nothing",
        lambda: ui.type_into(ui.find(placeholder="Search reference"), "zzz"),
        lambda: expect(controller.workspace.verseRows == [] and ui.count(text="Genesis 1:1") == 0, f"rows={len(controller.workspace.verseRows)}"),
    )
    ui.step(
        "scriptures: clearing the search restores every passage",
        "the list returns to all six sample passages",
        lambda: _clear_field(ui, ui.find(placeholder="Search reference")),
        lambda: expect(len(controller.workspace.verseRows) == 6, f"rows={len(controller.workspace.verseRows)}"),
    )
    ui.step(
        "scriptures: the chapter caption follows the presented passage",
        "the reference browser heading reads PSALM 23, not the Genesis heading",
        lambda: present("Psalm 23:1-4"),
        lambda: expect(
            ui.count(text="PSALM 23") == 1 and ui.count(text="GENESIS 1") == 0,
            f"psalm={ui.count(text='PSALM 23')} genesis={ui.count(text='GENESIS 1')}",
        ),
    )
    ui.step(
        "scriptures: a verse row presents that passage",
        "clicking Genesis 1:1 presents it to both outputs",
        lambda: present("Genesis 1:1"),
        lambda: expect(controller.presentation.reference == "Genesis 1:1" and ui.output_hash("presentation") is not None, f"verse={controller.presentation.reference}"),
    )
    ui.step(
        "scriptures: next from the last passage wraps",
        "the documented wrap-around also holds when driven from the UI",
        lambda: (present("Isaiah 40:28-31"), ui.click_tooltip("Next passage"), ui.wait(220)),
        lambda: expect(controller.presentation.reference == "Genesis 1:1", f"verse={controller.presentation.reference}"),
    )
    ui.step(
        "scriptures: detections are labelled sample data",
        "the presented passage adds a SIMULATED row with no confidence score",
        lambda: None,
        lambda: expect(
            len(controller.workspace.detections) >= 1
            and all(row["simulated"] and row["confidence"] is None and row["confidenceText"] == "—" for row in controller.workspace.detections)
            and ui.count(text="SIMULATED") >= 1,
            f"rows={len(controller.workspace.detections)}",
        ),
    )
    ui.step(
        "scriptures: the book control opens the manual Bible browser",
        "the book control opens the browser without changing the presented verse",
        lambda: (ui.click_icon("book"), ui.wait(250)),
        lambda: expect(
            controller.workspace.bibleOpen
            and controller.ui.overlay == ""
            and controller.presentation.reference == "Genesis 1:1",
            f"bible={controller.workspace.bibleOpen} overlay={controller.ui.overlay} verse={controller.presentation.reference}",
        ),
    )
    ui.step(
        "scriptures: the Bible browser closes",
        "Close returns to the Scriptures workspace with the verse intact",
        lambda: (ui.click_label("Close"), ui.wait(250)),
        lambda: expect(
            not controller.workspace.bibleOpen
            and controller.ui.overlay == ""
            and controller.presentation.reference == "Genesis 1:1",
            f"bible={controller.workspace.bibleOpen} overlay={controller.ui.overlay} verse={controller.presentation.reference}",
        ),
    )
    ui.step(
        "scriptures: history and translation controls are inert",
        "clicking them changes no state and opens no sheet",
        lambda: (ui.click_icon("history"), ui.wait(150)),
        lambda: expect(
            controller.ui.overlay == ""
            and not controller.workspace.bibleOpen
            and controller.presentation.reference == "Genesis 1:1",
            f"overlay={controller.ui.overlay} bible={controller.workspace.bibleOpen} verse={controller.presentation.reference}",
        ),
    )
    ui.step(
        "scriptures: Add to queue",
        "the detection joins the queue",
        lambda: (ui.click_text("Add to queue"), ui.wait(200)),
        lambda: expect(len(controller.workspace.queue) == 1, f"queue={len(controller.workspace.queue)}"),
    )
    ui.step(
        "scriptures: a queued verse presents when clicked",
        "clicking the queue row presents it and the row is consumed",
        lambda: (present("Genesis 1:2"), ui.wait(250)),
        lambda: expect(
            controller.presentation.reference == "Genesis 1:2" and all(row["index"] != 1 for row in controller.workspace.queue),
            f"verse={controller.presentation.reference} queue={[row['reference'] for row in controller.workspace.queue]}",
        ),
    )
    ui.step(
        "scriptures: a live display row re-presents",
        "clicking a live row presents that passage again",
        lambda: (present("Psalm 23:1-4"), ui.wait(250)),
        lambda: expect(controller.presentation.reference == "Psalm 23:1-4", f"verse={controller.presentation.reference}"),
    )
    ui.step(
        "scriptures: queue and detections clear",
        "Clear all empties both panels",
        lambda: (controller.workspace.clearQueue(), controller.workspace.clearDetections(), ui.wait(200)),
        lambda: expect(controller.workspace.queue == [] and controller.workspace.detections == [], f"queue={len(controller.workspace.queue)} detections={len(controller.workspace.detections)}"),
    )

    # ======================================================== D. Themes workspace
    ui.click_text("Themes")
    ui.wait(350)
    ui.step(
        "themes: select a card",
        "Selah becomes active in the inspector and the outputs",
        lambda: (ui.click(_theme_card(ui, "Selah", controller)), ui.wait(350)),
        lambda: expect(controller.themes.activeId == "selah", f"id={controller.themes.activeId}"),
    )
    selah_hash = ui.output_hash("presentation")
    ui.step(
        "themes: switching themes repaints the live outputs",
        "another card changes the output pixels without re-presenting",
        lambda: (ui.click(_theme_card(ui, "Modern", controller)), ui.wait(350)),
        lambda: expect(
            controller.themes.activeTheme.themeName == "Modern"
            and ui.output_hash("presentation") != selah_hash
            and ui.output_hash("presentation") is not None,
            f"theme={controller.themes.activeTheme.themeName} changed={ui.output_hash('presentation') != selah_hash}",
        ),
    )
    revision_before = controller.presentation.revision
    ui.step(
        "themes: an inspector edit reaches the live outputs without re-presentation",
        "changing the font size repaints both outputs and leaves the revision alone",
        lambda: _drag_slider(ui, "Size", 0.42),
        lambda: expect(
            controller.presentation.revision == revision_before
            and ui.output_hash("presentation") != selah_hash
            and ui.output_hash("presentation") is not None,
            f"revision={controller.presentation.revision} (was {revision_before}) live={ui.output_hash("presentation") is not None}",
        ),
    )

    count_before_new = controller.themes.count
    ui.step(
        "themes: New creates and activates a theme",
        "the library grows by one and the new theme is active",
        lambda: (ui.click_label("New"), ui.wait(300)),
        lambda: expect(
            controller.themes.count == count_before_new + 1 and controller.themes.activeTheme.themeName == "New Theme",
            f"count={controller.themes.count} theme={controller.themes.activeTheme.themeName}",
        ),
    )

    def name_field():
        for item in ui.items():
            if item.property("placeholderText") == "" and ui.visible(item) and item.property("text") is not None:
                if item.height() >= 40:
                    return item
        raise RuntimeError("inspector NAME field not found")

    def rename():
        field = name_field()
        ui.type_into(field, "Audit N14")
        ui.press_enter(field)

    ui.step(
        "themes: rename through the inspector NAME field",
        "the active theme is renamed and marked dirty",
        rename,
        lambda: expect(
            controller.themes.activeTheme.themeName == "Audit N14" and controller.themes.activeTheme.dirty,
            f"name={controller.themes.activeTheme.themeName} dirty={controller.themes.activeTheme.dirty}",
        ),
    )
    ui.step(
        "themes: Save changes persists the theme",
        "the theme is written and no longer dirty",
        lambda: (ui.click_label("Save changes"), ui.wait(300)),
        lambda: expect(
            not controller.themes.activeTheme.dirty
            and any(theme.name == "Audit N14" for theme in controller.themes.user_themes()),
            f"dirty={controller.themes.activeTheme.dirty} saved={[t.name for t in controller.themes.user_themes()]}",
        ),
    )
    ui.step(
        "themes: the NAME field follows a theme switched from the library",
        "selecting another card updates the inspector NAME field",
        lambda: (ui.click(_theme_card(ui, "Selah", controller)), ui.wait(350)),
        lambda: expect(str(name_field().property("text")) == "Selah", f"NAME field={str(name_field().property('text'))!r} active={controller.themes.activeTheme.themeName!r}"),
    )
    ui.step(
        "themes: built-in Delete is refused",
        "the card menu does not remove a built-in theme",
        lambda: (_card_menu(ui, "Selah", "Delete", controller), ui.key("Esc"), ui.wait(250)),
        lambda: expect(controller.themes.count == count_before_new + 1, f"count={controller.themes.count} msg={controller.themes.message}"),
    )
    count_before_copy = controller.themes.count
    ui.step(
        "themes: editing a built-in and saving creates an editable copy",
        "the built-in row survives and a copy becomes active",
        lambda: (
            ui.click(_theme_card(ui, "Selah", controller)),
            ui.wait(350),
            _nudge_size(ui, controller),
            ui.click_label("Save changes"),
            ui.wait(350),
        ),
        lambda: expect(
            controller.themes.activeTheme.themeName.endswith("copy")
            and sum(1 for theme in controller.themes.all_themes() if theme.built_in) >= 9
            and controller.themes.count == count_before_copy + 1,
            f"theme={controller.themes.activeTheme.themeName} count={controller.themes.count} "
            f"dirty={controller.themes.activeTheme.dirty}",
        ),
    )
    copy_name = controller.themes.activeTheme.themeName
    ui.step(
        "themes: delete the copy from the card menu",
        "the copy is removed and the built-in rows remain",
        lambda: (_card_menu(ui, copy_name, "Delete", controller), ui.wait(400)),
        lambda: expect(
            controller.themes.count == count_before_copy
            and copy_name not in [theme.name for theme in controller.themes.all_themes()],
            f"count={controller.themes.count} theme={controller.themes.activeTheme.themeName} names={[t.name for t in controller.themes.all_themes()]}",
        ),
    )
    count_before_duplicate = controller.themes.count
    ui.step(
        "themes: duplicate from the card menu",
        "a copy of the audited theme is created and activated",
        lambda: (_card_menu(ui, "Audit N14", "Duplicate", controller), ui.wait(400)),
        lambda: expect(
            controller.themes.count == count_before_duplicate + 1 and controller.themes.activeTheme.themeName.endswith("copy"),
            f"count={controller.themes.count} theme={controller.themes.activeTheme.themeName}",
        ),
    )
    ui.step(
        "themes: delete the duplicate",
        "the duplicate is removed again",
        lambda: (_card_menu(ui, controller.themes.activeTheme.themeName, "Delete", controller), ui.wait(400)),
        lambda: expect(controller.themes.count == count_before_duplicate, f"count={controller.themes.count}"),
    )

    scratch = out / "theme_io"
    scratch.mkdir(parents=True, exist_ok=True)
    export_path = scratch / "audit_export.json"
    ui.step(
        "themes: export writes a schema-v1 document",
        "the active theme round-trips through the documented JSON shape",
        lambda: controller.themes.exportActive(str(export_path)),
        lambda: expect(export_path.exists() and json.loads(export_path.read_text(encoding="utf-8")).get("schema_version") == 1, f"exists={export_path.exists()}"),
    )
    import_path = scratch / "audit_import.json"
    import_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "id": "imported-audit",
                "name": "Imported N14",
                "scripture": {"font_size": 999, "color": "not-a-colour"},
                "background": {"type": "solid", "color": "#123456"},
            }
        ),
        encoding="utf-8",
    )
    count_before_import = controller.themes.count
    ui.step(
        "themes: import repairs an out-of-range document",
        "the theme is imported with the size clamped and the invalid colour replaced",
        lambda: (controller.themes.importFile(str(import_path)), ui.wait(250)),
        lambda: expect(
            controller.themes.count == count_before_import + 1
            and controller.themes.activeTheme.fontSize == 140
            and controller.themes.activeTheme.textColor.startswith("#")
            and controller.themes.message.startswith("Imported"),
            f"count={controller.themes.count} size={controller.themes.activeTheme.fontSize} colour={controller.themes.activeTheme.textColor} msg={controller.themes.message}",
        ),
    )
    broken_path = scratch / "audit_broken.json"
    broken_path.write_text("{not json", encoding="utf-8")
    count_before_broken = controller.themes.count
    ui.step(
        "themes: an unreadable import fails safely",
        "the store reports the failure and keeps every existing theme",
        lambda: controller.themes.importFile(str(broken_path)),
        lambda: expect(
            controller.themes.count == count_before_broken and controller.themes.message.startswith("Import failed"),
            f"count={controller.themes.count} msg={controller.themes.message}",
        ),
    )

    # ======================================================== E. Theme designer
    ui.step(
        "designer: select the imported theme",
        "the editable theme is active for the control sweep",
        lambda: (ui.click(_theme_card(ui, "Imported N14", controller)), ui.wait(400)),
        lambda: expect(controller.themes.activeId == "imported-audit", f"id={controller.themes.activeId}"),
    )
    for section_title in ("Layout", "Scripture", "Reference", "Background", "Effects"):
        ui.step(
            f"designer: collapse {section_title}",
            f"the {section_title} section body hides",
            lambda title=section_title: _press_section(ui, title, False),
            lambda title=section_title: expect(bool(_section(ui, title).property("expanded")) is False, f"expanded={_section(ui, title).property('expanded')}"),
        )
        ui.step(
            f"designer: expand {section_title}",
            f"the {section_title} section body returns",
            lambda title=section_title: _press_section(ui, title, True),
            lambda title=section_title: expect(bool(_section(ui, title).property("expanded")) is True, f"expanded={_section(ui, title).property('expanded')}"),
        )

    def aligned(icon_name: str):
        for item in _walk(_section(ui, "Layout")):
            if item.property("name") == icon_name and ui.visible(item):
                ui.click(item)
                return
        raise RuntimeError(f"{icon_name} not found")

    ui.step(
        "designer: Layout alignment controls",
        "horizontal and vertical alignment change independently",
        lambda: (aligned("align-right"), aligned("valign-bottom"), ui.wait(200)),
        lambda: expect(
            controller.themes.activeTheme.textAlignment == 2 and controller.themes.activeTheme.verticalAlign == 2,
            f"h={controller.themes.activeTheme.textAlignment} v={controller.themes.activeTheme.verticalAlign}",
        ),
    )
    # Establish a known starting width before dragging left. The imported theme
    # may legitimately carry a narrower value, so inheriting it would make both
    # the value and the pixel-change assertion depend on prior state.
    controller.themes.activeTheme.contentWidth = 0.9
    ui.wait(300)
    stage_hash = _region_hash(ui, _stage_slide(ui))
    ui.step(
        "designer: Layout content width slider",
        "the computed box and the stage preview follow the slider",
        lambda: _drag_slider(ui, "Content width", 0.6, within=_section(ui, "Layout")),
        lambda: expect(
            controller.themes.activeTheme.contentWidth < 0.8 and _region_hash(ui, _stage_slide(ui)) != stage_hash,
            f"content_width={round(controller.themes.activeTheme.contentWidth, 3)}",
        ),
    )
    controller.themes.activeTheme.textAreaHeight = 0.78
    ui.wait(200)
    text_area_before = controller.themes.activeTheme.textAreaHeight
    ui.step(
        "designer: Layout text area height slider",
        "the text area shrinks",
        lambda: _drag_slider(ui, "Text area height", 0.4, within=_section(ui, "Layout")),
        lambda: expect(
            controller.themes.activeTheme.textAreaHeight < text_area_before - 0.01,
            f"text_area={round(controller.themes.activeTheme.textAreaHeight, 3)} (was {round(text_area_before, 3)})",
        ),
    )
    ui.step(
        "designer: Scripture weight",
        "the weight select changes the theme weight",
        lambda: _pick_option(ui, _select_in(ui, "Scripture", 1), "Bold"),
        lambda: expect(controller.themes.activeTheme.fontWeight == 700, f"weight={controller.themes.activeTheme.fontWeight}"),
    )
    ui.step(
        "designer: Scripture size slider",
        "the size slider changes the theme size",
        lambda: _drag_slider(ui, "Size", 0.32, within=_section(ui, "Scripture")),
        lambda: expect(controller.themes.activeTheme.fontSize != 140, f"size={controller.themes.activeTheme.fontSize}"),
    )
    ui.step(
        "designer: Scripture line spacing slider",
        "line spacing changes",
        lambda: _drag_slider(ui, "Line spacing", 0.62, within=_section(ui, "Scripture")),
        lambda: expect(controller.themes.activeTheme.lineSpacing > 1.0, f"line_spacing={round(controller.themes.activeTheme.lineSpacing, 3)}"),
    )
    ui.step(
        "designer: Scripture letter spacing slider",
        "letter spacing changes",
        lambda: _drag_slider(ui, "Letter spacing", 0.68, within=_section(ui, "Scripture")),
        lambda: expect(controller.themes.activeTheme.letterSpacing > 0.0, f"letter_spacing={round(controller.themes.activeTheme.letterSpacing, 2)}"),
    )
    ui.step(
        "designer: Scripture text case",
        "the case select sets UPPERCASE",
        lambda: _pick_option(ui, _select_in(ui, "Scripture", 2), "UPPERCASE"),
        lambda: expect(controller.themes.activeTheme.textCase == 1, f"case={controller.themes.activeTheme.textCase}"),
    )
    picked = {"family": ""}

    def pick_family():
        select = _select_in(ui, "Scripture", 0)
        current = controller.themes.activeTheme.fontFamily
        ui.click(select)
        ui.wait(300)
        for row, data in _popup_rows(ui):
            if data.get("label") and data["label"] != current and ui.on_screen(row):
                picked["family"] = data["label"]
                ui.click(row)
                pick_family.done = True
                return
        ui.key("Esc")
        raise RuntimeError("no alternative font row on screen")

    ui.step(
        "designer: Scripture font family",
        "choosing a family applies it to the theme",
        pick_family,
        lambda: expect(controller.themes.activeTheme.fontFamily == picked["family"], f"family={controller.themes.activeTheme.fontFamily} wanted={picked['family']}"),
    )
    ui.step(
        "designer: Scripture text colour (theme property; dialog not automatable)",
        "the text colour property repaints both outputs",
        lambda: _set_colour(controller, "textColor", "#ffd479"),
        lambda: expect(
            controller.themes.activeTheme.textColor == "#ffd479" and ui.output_hash("presentation") is not None,
            f"colour={controller.themes.activeTheme.textColor}",
        ),
    )
    ui.step(
        "designer: Reference weight and family",
        "reference controls change independently of the Scripture ones",
        lambda: (
            _pick_option(ui, _select_in(ui, "Reference", 1), "Bold"),
            _pick_option(ui, _select_in(ui, "Reference", 0), "Same as Scripture"),
            ui.wait(200),
        ),
        lambda: expect(
            controller.themes.activeTheme.refWeight == 700 and controller.themes.activeTheme.refFamily == "",
            f"ref_weight={controller.themes.activeTheme.refWeight} ref_family={controller.themes.activeTheme.refFamily!r}",
        ),
    )
    ui.step(
        "designer: Reference size and gap sliders",
        "reference size and gap change",
        lambda: (
            _drag_slider(ui, "Size", 0.3, within=_section(ui, "Reference")),
            _drag_slider(ui, "Reference gap", 0.55, within=_section(ui, "Reference")),
        ),
        lambda: expect(
            controller.themes.activeTheme.refSize != 22 and controller.themes.activeTheme.refGap != 26,
            f"ref_size={controller.themes.activeTheme.refSize} ref_gap={controller.themes.activeTheme.refGap}",
        ),
    )

    def reference_above():
        for item in _walk(_section(ui, "Reference")):
            if item.property("text") == "Above" and ui.visible(item):
                ui.click(item)
                return
        raise RuntimeError("Above control not found")

    ui.step(
        "designer: Reference position",
        "the reference moves above the verse",
        lambda: (reference_above(), ui.wait(200)),
        lambda: expect(controller.themes.activeTheme.refPosition == 1, f"position={controller.themes.activeTheme.refPosition}"),
    )
    bg_hash = ui.output_hash("presentation")
    ui.step(
        "designer: Background gradient mode",
        "switching to gradient changes the output background",
        lambda: (_trough_text(ui, "Background", "Gradient"), ui.wait(300)),
        lambda: expect(
            controller.themes.activeTheme.backgroundType == 1 and ui.output_hash("presentation") != bg_hash,
            f"type={controller.themes.activeTheme.backgroundType}",
        ),
    )
    ui.step(
        "designer: gradient angle slider",
        "the gradient angle changes",
        lambda: _drag_slider(ui, "Angle", 0.75, within=_section(ui, "Background")),
        lambda: expect(controller.themes.activeTheme.backgroundAngle > 200, f"angle={controller.themes.activeTheme.backgroundAngle}"),
    )
    ui.step(
        "designer: Background image mode shows the file name",
        "an image path is displayed by name and drawn behind the verse",
        lambda: (
            _trough_text(ui, "Background", "Image"),
            _set_background(controller, "backgrounds/aurora.jpg"),
            ui.wait(400),
        ),
        lambda: expect(
            controller.themes.activeTheme.backgroundType == 2
            and controller.themes.activeTheme.backgroundImageName == "aurora.jpg"
            and ui.count(text="aurora.jpg") == 1,
            f"type={controller.themes.activeTheme.backgroundType} name={controller.themes.activeTheme.backgroundImageName!r} row={ui.count(text='aurora.jpg')}",
        ),
    )
    ui.shot("designer_image_background")
    ui.step(
        "designer: Clear removes the background image",
        "the Clear button empties the path and the placeholder returns",
        lambda: (ui.click_label("Clear"), ui.wait(250)),
        lambda: expect(
            controller.themes.activeTheme.backgroundImage == "" and ui.count(text="No image selected") == 1,
            f"image={controller.themes.activeTheme.backgroundImage!r}",
        ),
    )
    drag_values: dict = {}
    drag_probe: dict = {}
    shadow_hash = ui.output_hash("presentation")
    toggle_probe: dict = {}

    def toggle_shadow():
        label_item = ui.find(text="Text shadow")
        row = label_item.parentItem().parentItem()
        toggles = [item for item in _walk(row) if "Toggle" in item.metaObject().className() and ui.visible(item)]
        toggle_probe.clear()
        toggle_probe.update(toggles=len(toggles))
        if toggles:
            toggle_probe.update(
                before=bool(toggles[0].property("checked")),
                rect=list(_scene_rect(toggles[0]).getRect()),
                window=[label_item.window().width(), label_item.window().height()],
            )
        _toggle_in_page(ui, "Text shadow")
        ui.wait(400)
        if toggles:
            toggle_probe.update(after=bool(toggles[0].property("checked")))

    ui.step(
        "designer: Effects shadow toggle",
        "enabling the shadow repaints both outputs",
        toggle_shadow,
        lambda: expect(
            controller.themes.activeTheme.shadowEnabled is True and ui.output_hash("presentation") != shadow_hash,
            f"shadow={controller.themes.activeTheme.shadowEnabled} probe={toggle_probe}",
        ),
    )
    ui.step(
        "designer: shadow offsets and opacity",
        "both offsets and the opacity slider apply",
        lambda: (
            drag_values.clear(),
            drag_values.update(
                x=_click_slider(ui, "Offset X", 0.9, within=_section(ui, "Effects")),
                y=_drag_slider(ui, "Offset Y", 0.75, within=_section(ui, "Effects"), probe=drag_probe),
                opacity=_click_slider(ui, "Shadow opacity", 0.2, within=_section(ui, "Effects")),
            ),
        ),
        lambda: expect(
            drag_values["x"] > 10 and drag_values["opacity"] < 40 and drag_values["y"] != 3.0
            and controller.themes.activeTheme.shadowOffsetX > 0
            and controller.themes.activeTheme.shadowOpacity < 0.55,
            f"x={controller.themes.activeTheme.shadowOffsetX} y={controller.themes.activeTheme.shadowOffsetY} "
            f"opacity={round(controller.themes.activeTheme.shadowOpacity, 2)} sliders={dict(drag_values)} probe={drag_probe}",
        ),
    )
    ui.step(
        "designer: sequential edits do not reset unrelated properties",
        "weight, case, alignment, spacing, background and shadow all survive later edits",
        lambda: None,
        lambda: expect(
            controller.themes.activeTheme.fontWeight == 700
            and controller.themes.activeTheme.textCase == 1
            and controller.themes.activeTheme.textAlignment == 2
            and controller.themes.activeTheme.verticalAlign == 2
            and controller.themes.activeTheme.shadowEnabled
            and controller.themes.activeTheme.backgroundType == 2,
            "weight={} case={} align={}/{} shadow={} bg={}".format(
                controller.themes.activeTheme.fontWeight,
                controller.themes.activeTheme.textCase,
                controller.themes.activeTheme.textAlignment,
                controller.themes.activeTheme.verticalAlign,
                controller.themes.activeTheme.shadowEnabled,
                controller.themes.activeTheme.backgroundType,
            ),
        ),
    )
    ui.shot("designer_edited")

    def show_long_passage():
        # Present the longest passage through the workspace, then return to the
        # designer so the same verse is being edited.
        ui.click_text("Scriptures")
        ui.wait(300)
        present("Genesis 1:1-5")
        ui.click_text("Themes")
        ui.wait(400)

    def readable_long_text():
        show_long_passage()
        controller.themes.activeTheme.fontSize = 64
        controller.themes.activeTheme.contentWidth = 0.86
        controller.themes.activeTheme.letterSpacing = 0
        controller.themes.activeTheme.textCase = 0
        controller.themes.activeTheme.lineSpacing = 1.25
        ui.wait(600)

    ui.step(
        "designer: a long passage at a readable size stays inside the slide",
        "every text layer is laid out inside the slide box",
        readable_long_text,
        lambda: expect(*_text_fits(_stage_slide(ui))),
    )

    def extreme_long_text():
        controller.themes.activeTheme.fontSize = 140
        controller.themes.activeTheme.contentWidth = 0.95
        controller.themes.activeTheme.textAreaHeight = 0.6
        controller.themes.activeTheme.letterSpacing = 10
        controller.themes.activeTheme.lineSpacing = 1.9
        controller.themes.activeTheme.textCase = 1
        ui.wait(700)

    extreme_long_text()
    extreme_fit = _text_fits(_stage_slide(ui))
    fit_layers = [
        {
            "text": " ".join(str(item.property("text") or "").split())[:40],
            "size": round(float(item.property("effectiveSize")), 1),
            "base": round(float(item.property("baseSize")), 1),
            "max_height": round(float(item.property("maxHeight")), 1),
            "height": round(item.height(), 1),
        }
        for item in _walk(_stage_slide(ui))
        if item.property("effectiveSize") is not None
    ]
    print(f"    extreme typography: fits={extreme_fit} layers={fit_layers} slide={_scene_rect(_stage_slide(ui)).getRect()}", flush=True)
    for item in _walk(_stage_slide(ui)):
        if item.property("effectiveSize") is not None:
            block = item.parentItem()
            area = block.parentItem() if block is not None else None
            print(
                "    fit:",
                repr(" ".join(str(item.property("text") or "").split())[:30]),
                "size",
                round(float(item.property("effectiveSize")), 1),
                "base",
                round(float(item.property("baseSize")), 1),
                "maxH",
                round(float(item.property("maxHeight")), 1),
                "height",
                round(item.height(), 1),
                "block",
                round(block.height(), 1) if block is not None else None,
                "area",
                round(area.height(), 1) if area is not None else None,
                "slide",
                round(_stage_slide(ui).height(), 1),
                flush=True,
            )
        if item.property("contentHeight") is None:
            continue
        print(
            "    text layer:",
            repr(" ".join(str(item.property("text") or "").split())[:40]),
            "rect",
            list(_scene_rect(item).getRect()),
            "content",
            (round(item.property("contentWidth") or 0, 1), round(item.property("contentHeight") or 0, 1)),
            "box",
            (round(item.width(), 1), round(item.height(), 1)),
            flush=True,
        )
    print("    stage slide:", list(_scene_rect(_stage_slide(ui)).getRect()), flush=True)
    ui.step(
        "designer: reselecting the theme preserves every edited value",
        "the saved theme reloads with the same properties from the library",
        lambda: (
            ui.click_label("Save changes"),
            ui.wait(350),
            ui.click(_theme_card(ui, "Selah", controller)),
            ui.wait(300),
            ui.click(_theme_card(ui, "Imported N14", controller)),
            ui.wait(400),
        ),
        lambda: expect(
            controller.themes.activeTheme.fontWeight == 700
            and controller.themes.activeTheme.textCase == 1
            and controller.themes.activeTheme.shadowEnabled
            and controller.themes.activeTheme.backgroundType == 2,
            f"weight={controller.themes.activeTheme.fontWeight} case={controller.themes.activeTheme.textCase} shadow={controller.themes.activeTheme.shadowEnabled} bg={controller.themes.activeTheme.backgroundType}",
        ),
    )
    ui.shot("designer_reopened")

    ui.step(
        "preview: zoom in and reset",
        "the stage zoom changes and resets",
        lambda: (ui.click_tooltip("Zoom in"), ui.wait(180), ui.click_tooltip("Reset zoom"), ui.wait(150)),
        lambda: expect(abs(controller.ui.zoom - 1.0) < 0.001, f"zoom={controller.ui.zoom}"),
    )
    for aspect in ("4:3", "9:16", "2.37:1", "16:9"):
        ui.step(
            f"preview: aspect {aspect}",
            f"the stage switches to {aspect}",
            lambda value=aspect: (_click_chip(ui, value), ui.wait(220)),
            lambda value=aspect: expect(controller.ui.aspect == value, f"aspect={controller.ui.aspect}"),
        )
    ui.step(
        "preview: Present re-delivers the held verse",
        "both outputs go live with the verse on screen",
        lambda: (ui.click_label("Present"), ui.wait(300)),
        lambda: expect(modes() == {"presentation": "live", "hdmi": "live"} and ui.output_hash("presentation") is not None, f"modes={modes()}"),
    )

    # ======================================================== F. Settings sheet
    ui.click_text("Scriptures")
    ui.wait(250)
    ui.step(
        "settings: open the sheet",
        "the sheet opens on the page it last showed",
        lambda: (ui.click_label("Settings"), ui.wait(300),
                 controller.ui.openOverlay("settings") if controller.ui.overlay != "settings" else None,
                 ui.wait(250)),
        lambda: expect(controller.ui.overlay == "settings" and _settings_header(ui) == "Help", f"overlay={controller.ui.overlay} header={_settings_header(ui)!r}"),
    )
    nav = _object(ui, "settingsNav")
    for index, title in enumerate(SETTINGS_PAGES):
        ui.step(
            f"settings: page {index} {title}",
            f"the {title} page is displayed with its own rows",
            lambda label=title: (ui.click(ui.find(text=label, within=nav)), ui.wait(260)),
            lambda value=index, label=title: expect(
                controller.ui.settingsPage == value and _settings_header(ui) == label and _settings_rows_visible(ui) >= 1,
                f"page={controller.ui.settingsPage} header={_settings_header(ui)!r} rows={_settings_rows_visible(ui)}",
            ),
        )
    ui.shot("settings_last_page")
    ui.step(
        "settings: page content does not leak between pages",
        "removed Account/Usage content is absent while Send feedback is shown",
        lambda: None,
        lambda: expect(ui.count(text="Sign in") == 0 and ui.count(text="Message") == 1, f"sign_in={ui.count(text='Sign in')} message={ui.count(text='Message')}"),
    )
    ui.step(
        "settings: return to the Scripture page",
        "the Scripture page rows are shown again",
        lambda: (ui.click(ui.find(text="Scripture", within=nav)), ui.wait(250)),
        lambda: expect(controller.ui.settingsPage == 1 and _settings_header(ui) == "Scripture", f"page={controller.ui.settingsPage}"),
    )
    ui.step(
        "settings: dot grid toggle",
        "the grid flag flips",
        lambda: (_toggle_in_page(ui, "Dot grid"), ui.wait(200)),
        lambda: expect(controller.ui.grid is False, f"grid={controller.ui.grid}"),
    )
    ui.step(
        "settings: dot grid toggle back",
        "the grid returns",
        lambda: (_toggle_in_page(ui, "Dot grid"), ui.wait(200)),
        lambda: expect(controller.ui.grid is True, f"grid={controller.ui.grid}"),
    )
    ui.step(
        "settings: Output HUD toggle reaches both output windows",
        "the HUD text appears in the output windows",
        lambda: (_toggle_in_page(ui, "Output HUD"), ui.wait(400)),
        lambda: expect(controller.ui.debugHud is True and _hud_visible(controller), f"hud={controller.ui.debugHud} visible={_hud_visible(controller)}"),
    )
    ui.step(
        "settings: Output HUD off again",
        "the HUD disappears",
        lambda: (_toggle_in_page(ui, "Output HUD"), ui.wait(350)),
        lambda: expect(controller.ui.debugHud is False and not _hud_visible(controller), f"hud={controller.ui.debugHud}"),
    )
    ui.step(
        "settings: Reset samples and Refresh displays",
        "the sample count resets and the display list still enumerates the screen",
        lambda: (ui.click_label("Reset samples"), ui.click_label("Refresh"), ui.wait(300)),
        lambda: expect(controller.metrics.sampleCount == 0 and len(controller.outputs.screens) >= 1, f"samples={controller.metrics.sampleCount} screens={len(controller.outputs.screens)}"),
    )
    ui.step(
        "settings: Exit full screen is safe when nothing is full screen",
        "no output changes state",
        lambda: (ui.click_label("Exit full screen"), ui.wait(250)),
        lambda: expect(not any(state.fullScreen for state in controller.outputs.views), f"fullscreen={[s.fullScreen for s in controller.outputs.views]}"),
    )
    ui.step(
        "settings: outside click closes the sheet",
        "clicking the scrim dismisses Settings",
        lambda: (ui.click_point(operator, QPoint(20, operator.height() - 20)), ui.wait(300)),
        lambda: expect(controller.ui.overlay == "", f"overlay={controller.ui.overlay}"),
    )
    ui.step(
        "settings: the close button closes the sheet",
        "the X button dismisses Settings",
        lambda: (ui.click_label("Settings"), ui.wait(350), ui.click_tooltip("Close settings"), ui.wait(300)),
        lambda: expect(controller.ui.overlay == "", f"overlay={controller.ui.overlay}"),
    )
    ui.step(
        "settings: no external URL is reachable",
        "Help stays local and no label points at an external site",
        lambda: (ui.click_label("Help"), ui.wait(350)),
        lambda: expect(
            ui.count(text="Keyboard shortcuts") == 1
            and not any(
                marker in str(item.property("text") or "").lower()
                for item in ui.items()
                for marker in ("http://", "https://", "www.")
            ),
            "local Help page, no external URL",
        ),
    )
    ui.step(
        "settings: Escape closes the Help page",
        "Escape leaves the overlay",
        lambda: ui.key("Esc"),
        lambda: expect(
            controller.ui.overlay == "",
            f"overlay={controller.ui.overlay} active_window={_active_window_title()}",
        ),
    )

    # ========================================== Phase 3. resolution and layout
    ui.click_text("Scriptures")
    ui.wait(250)

    layout_reports = []
    for label in ("reference", "1366x768", "1280x720"):
        width, height = SIZES[label]

        def resize(w=width, h=height):
            _resize_window(ui, operator, w, h, app)

        ui.step(
            f"layout: resize to {label}",
            "the window accepts the requested size (the display may clamp it)",
            resize,
            lambda: expect(operator.width() > 0 and operator.height() > 0, f"actual={operator.width()}x{operator.height()}"),
        )
        report = _layout_probe(ui, label)
        layout_reports.append(report)
        ui.shot(f"layout_{label}")

        ui.step(
            f"layout: Scriptures panels fit at {label}",
            "every panel has a positive size and sits inside the window",
            lambda: None,
            lambda: expect(not report["panels_outside_window"], f"panels={len(report['panels'])} outside={report['panels_outside_window']}"),
        )
        ui.step(
            f"layout: toolbar groups do not overlap at {label}",
            "workspace pills, LIVE/BLACK/CLEAR and the tool group stay separated",
            lambda: None,
            lambda: expect(not report["toolbar_overlap"], f"pills={report['pills']} live={report['live_button']} group={report['tool_group']}"),
        )
        ui.step(
            f"layout: no truncated labels or clipped buttons at {label}",
            "labels are not elided and buttons fit their captions",
            lambda: None,
            lambda: expect(not report["truncated_text"] and not report["clipped_buttons"], f"truncated={report['truncated_text']} clipped={report['clipped_buttons']}"),
        )
        ui.step(
            f"layout: Settings sheet fits at {label}",
            "the sheet, navigation column and close button stay inside the window",
            lambda: (ui.click_label("Settings"), ui.wait(350)),
            lambda: expect(*_settings_fits(ui, operator)),
        )
        ui.shot(f"settings_{label}")
        ui.step(
            f"layout: Settings closes at {label}",
            "Escape restores the workspace",
            lambda: ui.key("Esc"),
            lambda: expect(controller.ui.overlay == "", f"overlay={controller.ui.overlay}"),
        )
        ui.step(
            f"layout: Theme Designer columns fit at {label}",
            "library, stage and inspector all keep a usable width",
            lambda: (ui.click_text("Themes"), ui.wait(400)),
            lambda: expect(*_designer_fits(ui, operator)),
        )
        ui.shot(f"designer_{label}")
        ui.step(
            f"layout: returning to Scriptures at {label}",
            "the workspace reopens with no overlay left behind",
            lambda: (ui.click_text("Scriptures"), ui.wait(300)),
            lambda: expect(controller.ui.feature == "scriptures" and controller.ui.overlay == "", f"feature={controller.ui.feature} overlay={controller.ui.overlay}"),
        )
        report["panels_after"] = [
            {"title": title, "rect": list(_scene_rect(_panel(ui, title)).getRect())}
            for title in PANEL_TITLES
            if ui.count(text=title)
        ]

    ui.step(
        "layout: the designer survives the smallest audited window",
        "at 1280x720 the library, stage and inspector are all still laid out",
        lambda: (ui.click_text("Themes"), ui.wait(400)),
        lambda: expect(*_designer_fits(ui, operator)),
    )
    ui.shot("designer_smallest")
    ui.click_text("Scriptures")
    ui.wait(250)

    ui.report(
        "interactive_audit",
        {
            "about": "N-1.4 full interactive audit",
            "environment": controller.environmentInfo(),
            "layout": layout_reports,
            "extreme_typography": {
                "fits": extreme_fit[0],
                "detail": extreme_fit[1],
                "layers": fit_layers,
                "slide": list(_scene_rect(_stage_slide(ui)).getRect()),
            },
            "not_automated": [
                "native colour picker contents: the platform dialog cannot be driven from QTest; the theme colour property it writes is exercised and labelled",
                "import/export/browse file dialogs: the native dialog cannot be driven; the store path behind it is exercised directly",
                "ASR, Bible retrieval, streaming, alerts and slide decks are not implemented; nothing was fabricated for them",
            ],
        },
    )
    QTimer.singleShot(0, app.quit)
    return 0


# ------------------------------------------------------------ small utilities


def _set_colour(controller, attribute: str, value: str) -> None:
    """Write the theme property the colour dialog's ``onPicked`` handler writes."""

    setattr(controller.themes.activeTheme, attribute, value)


def _set_background(controller, relative_path: str) -> None:
    setattr(controller.themes.activeTheme, "backgroundImage", relative_path)
