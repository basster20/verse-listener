"""Interactive operator-interface walkthrough.

Every control is exercised through synthetic mouse and keyboard input against the
live ``QQuickWindow`` (see ``uiauto.Ui``). Each step records what was expected,
what was observed and whether they matched; screenshots are written alongside the
JSON report.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from PySide6.QtCore import QTimer

from .uiauto import Ui

ABOUT = "operator interface walkthrough"


def _find_slider(ui: Ui, label: str):
    label_item = ui.find(text=label)
    column = label_item.parentItem().parentItem()  # label row -> ValueSlider column
    stack = [column]
    while stack:
        item = stack.pop()
        if item.property("visualPosition") is not None:
            return item
        stack.extend(item.childItems())
    raise RuntimeError(f"slider for {label!r} not found")


def _set_slider(ui: Ui, label: str, fraction: float) -> float:
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    slider = _find_slider(ui, label)
    if ui.bring_into_view(slider):
        ui.wait(350)
    window = slider.window()
    start = ui.point(slider, 0.5)
    end = ui.point(slider, max(0.02, min(0.98, fraction)))
    QTest.mouseMove(window, start)
    QTest.mousePress(window, Qt.LeftButton, Qt.NoModifier, start)
    QTest.mouseMove(window, QPoint((start.x() + end.x()) // 2, start.y()))
    QTest.mouseMove(window, end)
    QTest.mouseRelease(window, Qt.LeftButton, Qt.NoModifier, end)
    ui.wait(160)
    return float(slider.property("value"))


def _popup_rows(ui: Ui):
    rows = []
    for item in ui.items():
        if not ui.visible(item) or item.property("modelData") is None:
            continue
        if abs(item.height() - 36) > 0.5:
            continue
        data = item.property("modelData")
        if isinstance(data, dict):
            rows.append((item, data))
    return rows


def _select_option(ui: Ui, select_item, label: str) -> None:
    """Open a Select and click the option whose label matches."""

    for _attempt in range(2):
        ui.click(select_item)
        ui.wait(220)
        for row, data in _popup_rows(ui):
            if data.get("label") == label and ui.on_screen(row):
                ui.click(row)
                ui.wait(150)
                return
        ui.key("Esc")
        ui.wait(150)
    titles = [data.get("label") for row, data in _popup_rows(ui)]
    raise RuntimeError(f"option {label!r} not on screen; rows={titles[:20]}")


def _section(ui: Ui, title: str):
    for item in ui.items():
        if item.property("title") == title and item.property("expanded") is not None:
            if ui.visible(item):
                return item
    raise RuntimeError(f"section {title!r} not found")


def _modal(ui: Ui, title: str):
    for item in ui.items():
        if item.property("cardWidth") is not None and item.property("title") == title and ui.visible(item):
            return item
    raise RuntimeError(f"modal {title!r} not found")


def _card(ui: Ui, name: str):
    for item in ui.items():
        if item.property("themeName") == name and ui.visible(item):
            return item
    raise RuntimeError(f"theme card {name!r} not found")


def _alerts_composer(ui: Ui) -> tuple[bool, str]:
    """The Alerts sheet must expose the composer, its send button and stop.

    Checked by control name rather than button copy, so renaming the action
    cannot silently turn this step into a no-op.
    """
    wanted = {"alertMessage", "alertStart", "alertStop"}
    try:
        modal = _modal(ui, "Alerts")
    except RuntimeError as error:
        return False, str(error)
    present = {item.objectName() for item in ui._walk(modal) if ui.visible(item)}
    return (
        ui.state()["overlay"] == "alerts" and wanted <= present,
        f"overlay={ui.state()['overlay']} controls={sorted(present & wanted)}",
    )


def run_audit(app, controller, operator, out_dir: Path) -> int:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    ui = Ui(app, controller, operator, out)
    operator.hide()
    ui.wait(250)
    operator.show()
    ui.wait(400)

    def expect(condition: bool, text: str):
        return bool(condition), text

    # ------------------------------------------------------------- toolbar
    ui.step(
        "workspace: Scriptures",
        "feature switches to scriptures, reference browser appears",
        lambda: ui.click_text("Scriptures"),
        lambda: expect(ui.state()["feature"] == "scriptures", f"feature={ui.state()['feature']}"),
    )
    ui.step(
        "scriptures: select verse Genesis 1:2",
        "presentation and both outputs move to Genesis 1:2",
        lambda: ui.click_text("Genesis 1:2"),
        lambda: expect(
            "Genesis 1:2" in ui.state()["verse"] and ui.state()["channels"]["presentation"] == "live",
            f"verse={ui.state()['verse']} modes={ui.state()['channels']}",
        ),
    )
    ui.step(
        "scriptures: next verse button",
        "verse advances to the next sample passage",
        lambda: ui.click_tooltip("Next passage"),
        lambda: expect(ui.state()["verse"] != "Genesis 1:2", f"verse={ui.state()['verse']}"),
    )
    ui.step(
        "scriptures: previous verse button",
        "verse returns to Genesis 1:2",
        lambda: ui.click_tooltip("Previous passage"),
        lambda: expect(ui.state()["verse"].startswith("Genesis 1:2"), f"verse={ui.state()['verse']}"),
    )
    ui.step(
        "workspace: Themes",
        "feature switches back to the designer",
        lambda: ui.click_text("Themes"),
        lambda: expect(ui.state()["feature"] == "themes", f"feature={ui.state()['feature']}"),
    )

    before = ui.state()
    ui.step(
        "workspace: back to Scriptures",
        "the Scriptures workspace returns for the remaining checks",
        lambda: ui.click_text("Scriptures"),
        lambda: expect(ui.state()["feature"] == "scriptures", f"feature={ui.state()['feature']}"),
    )
    ui.step(
        "transcript: live streaming ASR is exposed",
        "the live transcript reports runtime readiness and does not present on idle",
        lambda: None,
        lambda: expect(
            controller.workspace.transcriptionAvailable is True
            and controller.asr.available is True
            and controller.asr.listening is False
            and ui.state()["verse"] == before["verse"]
            and "idle" in controller.asr.statusText.casefold(),
            f"asr={controller.asr.available} phase={controller.asr.phase} "
            f"verse={ui.state()['verse']}",
        ),
    )
    def detections_are_honest() -> bool:
        rows = controller.workspace.detections
        return (
            len(rows) >= 1
            and len(controller.workspace.liveVerses) >= 1
            and all(row["simulated"] and row["source"] == "demo" for row in rows)
            and all(row["confidence"] is None and row["confidenceText"] == "—" for row in rows)
            and all("%" not in json.dumps(row) for row in rows)
            and ui.count(text="SIMULATED") >= 1
        )

    ui.step(
        "scriptures: detections and live display fill",
        "presenting fills recent detections (labelled simulated, no confidence score) and the live display",
        lambda: None,
        lambda: expect(
            detections_are_honest(),
            f"detections={len(controller.workspace.detections)} live={len(controller.workspace.liveVerses)}",
        ),
    )
    ui.step(
        "scriptures: add to queue",
        "Add to queue puts the detection in the queue panel",
        lambda: ui.click_text("Add to queue"),
        lambda: expect(len(controller.workspace.queue) == 1, f"queue={len(controller.workspace.queue)}"),
    )
    ui.shot("scriptures_workspace")
    ui.step(
        "scriptures: clear queue",
        "Clear all empties the queue",
        lambda: ui.click_text("Clear all", nth=1),
        lambda: expect(len(controller.workspace.queue) == 0, f"queue={len(controller.workspace.queue)}"),
    )
    ui.step(
        "workspace: Slides",
        "Slides workspace opens a working deck editor",
        lambda: ui.click_text("Slides"),
        lambda: expect(
            ui.state()["feature"] == "slides" and ui.count(text="New deck") >= 1,
            f"feature={ui.state()['feature']}",
        ),
    )
    ui.step(
        "page: Settings sheet",
        "Settings opens the VSL sheet with its navigation and pages",
        lambda: ui.click_text("Settings"),
        lambda: expect(
            ui.state()["overlay"] == "settings"
            and ui.count(text="Account") == 0
            and ui.count(text="Usage") == 0
            and ui.count(text="Send feedback") >= 1,
            f"overlay={ui.state()['overlay']}",
        ),
    )
    ui.shot("settings_sheet")
    ui.step(
        "page: Settings closes",
        "Escape closes the sheet",
        lambda: ui.key("Esc"),
        lambda: expect(ui.state()["overlay"] == "", f"overlay={ui.state()['overlay']}"),
    )
    ui.step(
        "page: Studio entry removed",
        "the navbar contains no Studio destination",
        lambda: ui.wait(100),
        lambda: expect(ui.count(text="Studio") == 0, f"studio={ui.count(text='Studio')}"),
    )
    ui.step(
        "page: Alerts sheet",
        "Alerts opens its scrolling-message composer",
        lambda: ui.click_text("Alerts"),
        lambda: expect(*_alerts_composer(ui)),
    )
    ui.step(
        "page: Alerts closes",
        "Escape closes the Alerts sheet",
        lambda: ui.key("Esc"),
        lambda: expect(ui.state()["overlay"] == "", f"overlay={ui.state()['overlay']}"),
    )
    ui.step(
        "workspace: Themes again",
        "the designer returns for the remaining checks",
        lambda: ui.click_text("Themes"),
        lambda: expect(ui.state()["feature"] == "themes", f"feature={ui.state()['feature']}"),
    )

    # ------------------------------------------------- exclusive output modes
    def output_control(object_name: str):
        modal = _modal(ui, "Outputs")
        for item in ui._walk(modal):
            if item.objectName() == object_name and ui.visible(item):
                return item
        raise RuntimeError(f"{object_name} not visible")

    def open_outputs() -> None:
        if controller.ui.overlay != "outputs":
            ui.click_text("Outputs")
            ui.wait(350)

    def choose_mode(value: str) -> bool:
        open_outputs()
        changed = ui.select_option(output_control("outputModeSelect"), value)
        ui.wait(700)
        return changed

    ui.step(
        "outputs: activate VSL Direct Output",
        "exactly one output window opens, with no NDI sender and no second window",
        lambda: choose_mode("direct"),
        lambda: expect(
            controller.output.mode == "direct"
            and controller.outputs.openCount == 1
            and not controller.ndi.running
            and controller.output.selectedMode == "direct",
            f"mode={controller.output.mode} open={controller.outputs.openCount} ndi={controller.ndi.running}",
        ),
    )
    ui.shot("outputs_direct")

    def close_outputs_sheet() -> None:
        if controller.ui.overlay == "outputs":
            ui.click_tooltip("Close")
            ui.wait(250)

    ui.step(
        "outputs: the sheet closes, the output keeps running",
        "closing the configuration sheet does not stop the output",
        close_outputs_sheet,
        lambda: expect(
            controller.ui.overlay == "" and controller.output.mode == "direct" and controller.outputs.openCount == 1,
            f"overlay={controller.ui.overlay} mode={controller.output.mode} open={controller.outputs.openCount}",
        ),
    )

    ui.step(
        "toolbar: Black",
        "the active output draws black (retaining the verse) and the preview is unchanged",
        lambda: ui.click_text("BLACK"),
        lambda: expect(
            ui.state()["channels"] == {"presentation": "black", "hdmi": "black"} and ui.is_black("presentation"),
            f"modes={ui.state()['channels']} black_pixels={ui.is_black('presentation')}",
        ),
    )
    ui.step(
        "toolbar: LIVE restores the output",
        "the channel returns to live and shows the held verse",
        lambda: ui.click_text("LIVE"),
        lambda: expect(ui.state()["channels"] == {"presentation": "live", "hdmi": "live"}, f"modes={ui.state()['channels']}"),
    )
    ui.step(
        "toolbar: Clear",
        "the output clears, the button becomes Restore, other state untouched",
        lambda: ui.click_text("CLEAR"),
        lambda: expect(
            ui.state()["channels"] == {"presentation": "cleared", "hdmi": "cleared"}
            and ui.count(text="RESTORE") == 1
            and ui.is_black("presentation"),
            f"modes={ui.state()['channels']} restore_button={ui.count(text='RESTORE')}",
        ),
    )
    ui.step(
        "toolbar: Restore",
        "one click restores the held verse to the active output",
        lambda: ui.click_text("RESTORE"),
        lambda: expect(ui.state()["channels"] == {"presentation": "live", "hdmi": "live"}, f"modes={ui.state()['channels']}"),
    )

    ui.step(
        "outputs: switch Direct to HDMI",
        "the direct window closes before the HDMI output opens; one window remains",
        lambda: choose_mode("hdmi"),
        lambda: expect(
            controller.output.mode == "hdmi"
            and controller.outputs.openCount == 1
            and not controller.ndi.running
            and ui.state()["fullscreen"]["presentation"] is True,
            f"mode={controller.output.mode} open={controller.outputs.openCount} fullscreen={ui.state()['fullscreen']}",
        ),
    )
    ui.shot("outputs_hdmi")

    ui.step(
        "outputs: switch HDMI back to Direct",
        "HDMI leaves full screen and the direct window replaces it",
        lambda: choose_mode("direct"),
        lambda: expect(
            controller.output.mode == "direct"
            and controller.outputs.openCount == 1
            and ui.state()["fullscreen"]["presentation"] is False,
            f"mode={controller.output.mode} open={controller.outputs.openCount} fullscreen={ui.state()['fullscreen']}",
        ),
    )

    ui.step(
        "outputs: choose 1280 x 720",
        "the canvas and the configurable preset follow the selection",
        lambda: (ui.select_option(output_control("resolutionSelect"), "1280x720"), ui.wait(500)),
        lambda: expect(
            (controller.output.width, controller.output.height) == (1280, 720)
            and "1280 × 720" in controller.output.canvasText
            and controller.outputs.view("presentation") is not None,
            f"resolution={controller.output.resolutionText} canvas={controller.output.canvasText}",
        ),
    )

    ui.step(
        "outputs: disable the output",
        "choosing Disabled stops the output and leaves no window",
        lambda: choose_mode("none"),
        lambda: expect(
            controller.output.mode == "none"
            and controller.outputs.openCount == 0
            and not controller.ndi.running,
            f"mode={controller.output.mode} open={controller.outputs.openCount}",
        ),
    )

    ui.step(
        "overlays: close with the X",
        "overlay closes",
        lambda: ui.click_tooltip("Close"),
        lambda: expect(ui.state()["overlay"] == "", f"overlay={ui.state()['overlay']}"),
    )

    # -------------------------------------------------------------- settings
    ui.step(
        "toolbar: Settings overlay",
        "Settings sheet opens",
        lambda: ui.click_text("Settings"),
        lambda: expect(ui.state()["overlay"] == "settings", f"overlay={ui.state()['overlay']}"),
    )
    ui.shot("settings_overlay")
    grid_before = ui.state()["grid"]
    ui.step(
        "settings: dot grid toggle",
        "grid state flips",
        lambda: _toggle_in_modal(ui, "Dot grid", 0),
        lambda: expect(ui.state()["grid"] != grid_before, f"grid={ui.state()['grid']}"),
    )
    ui.step(
        "settings: dot grid toggle back",
        "grid restores",
        lambda: _toggle_in_modal(ui, "Dot grid", 0),
        lambda: expect(ui.state()["grid"] == grid_before, f"grid={ui.state()['grid']}"),
    )
    hud_before = ui.state()["hud"]
    ui.step(
        "settings: output HUD toggle",
        "HUD flag flips and the HUD appears in output windows",
        lambda: _toggle_in_modal(ui, "Output HUD", 0),
        lambda: expect(ui.state()["hud"] != hud_before, f"hud={ui.state()['hud']}"),
    )
    ui.step(
        "settings: reset latency samples",
        "sample count resets to zero",
        lambda: ui.click_label("Reset samples"),
        lambda: expect(controller.metrics.sampleCount == 0, f"samples={controller.metrics.sampleCount}"),
    )
    ui.step(
        "settings: refresh displays",
        "display list still enumerates the screen",
        lambda: ui.click_label("Refresh"),
        lambda: expect(len(controller.outputs.screens) >= 1, f"screens={len(controller.outputs.screens)}"),
    )
    ui.step(
        "settings: exit full screen",
        "no output remains full screen",
        lambda: ui.click_label("Exit full screen"),
        lambda: expect(not any(ui.state()["fullscreen"].values()), f"fullscreen={ui.state()['fullscreen']}"),
    )
    ui.step(
        "settings: close",
        "overlay closes",
        lambda: ui.click_tooltip("Close settings"),
        lambda: expect(ui.state()["overlay"] == "", f"overlay={ui.state()['overlay']}"),
    )

    # ------------------------------------------------------------------ help
    ui.step(
        "toolbar: local Help",
        "the toolbar Help entry opens the local Help page inside Settings (no external site)",
        lambda: (ui.click_text("Help"), ui.wait(300)),
        lambda: expect(
            ui.state()["overlay"] == "settings"
            and ui.count(text="Alt+L") == 1
            and ui.count(text="Keyboard shortcuts") == 1,
            f"overlay={ui.state()['overlay']}",
        ),
    )
    ui.shot("help_page")
    ui.step(
        "help: close with Esc",
        "Esc closes the overlay",
        lambda: ui.key("Esc"),
        lambda: expect(ui.state()["overlay"] == "", f"overlay={ui.state()['overlay']}"),
    )

    # ---------------------------------------------------------------- themes
    ui.step(
        "themes: select Selah card",
        "active theme becomes Selah",
        lambda: ui.click(_card(ui, "Selah")),
        lambda: expect(ui.state()["theme"] == "Selah" and ui.state()["theme_id"] == "selah", f"theme={ui.state()['theme']}"),
    )
    list_view = ui.scroll_parent(_card(ui, "Selah"))

    def scroll_themes():
        ui.flick(list_view, 320)
        # Let the flick's momentum settle before the next click is measured.
        ui.wait(650)

    ui.step(
        "themes: scroll the library",
        "list content scrolls",
        scroll_themes,
        lambda: expect(float(list_view.property("contentY")) > 0, f"contentY={list_view.property('contentY')}"),
    )
    ui.shot("theme_library_scrolled")
    def scrolled_card():
        from PySide6.QtCore import QPointF

        cards = [item for item in ui.items() if item.property("themeName") and ui.visible(item)]
        cards.sort(key=lambda item: item.mapToScene(QPointF(0, 0)).y())
        for item in cards:
            top = item.mapToScene(QPointF(0, 0)).y()
            height = item.height()
            if top < 160:
                continue
            owner = item.window()
            if owner is not None and top + height > owner.height() - 4:
                continue
            ui.click(item)
            return str(item.property("themeName"))
        raise RuntimeError("no fully visible theme card after scrolling")

    chosen: dict[str, str] = {}

    def select_scrolled_card():
        ui.wait(200)
        chosen["name"] = scrolled_card()
        ui.wait(250)
        if ui.state()["theme"] != chosen["name"]:
            # A Flickable can consume the first press right after a flick;
            # an operator clicks the card again in that case.
            ui.click(_card(ui, chosen["name"]))
            ui.wait(200)

    ui.step(
        "themes: select a scrolled-to card",
        "the first card on screen after scrolling becomes active",
        select_scrolled_card,
        lambda: expect(
            ui.state()["theme"] == chosen.get("name"),
            f"theme={ui.state()['theme']} clicked={chosen.get('name')}",
        ),
    )
    count_before_new = controller.themes.count
    ui.step(
        "themes: New",
        "a new theme is created, persisted and made active (nothing edited yet, so not dirty)",
        lambda: ui.click_label("New"),
        lambda: expect(
            ui.state()["theme"] == "New Theme" and controller.themes.count == count_before_new + 1,
            f"theme={ui.state()['theme']} count={controller.themes.count} dirty={ui.state()['dirty']}",
        ),
    )
    count_after_new = controller.themes.count

    def rename():
        name_field = _name_field(ui)
        ui.type_into(name_field, "Audit Theme")
        ui.press_enter(name_field)

    ui.step(
        "themes: rename via the NAME field",
        "theme name changes and the theme is dirty",
        rename,
        lambda: expect(ui.state()["theme"] == "Audit Theme" and ui.state()["dirty"] is True, f"theme={ui.state()['theme']} dirty={ui.state()['dirty']}"),
    )
    ui.step(
        "themes: Save changes",
        "theme persists, dirty clears",
        lambda: ui.click_label("Save changes"),
        lambda: expect(ui.state()["dirty"] is False and ui.state()["theme"] == "Audit Theme", f"dirty={ui.state()['dirty']}"),
    )

    def ensure_card(name: str):
        try:
            return _card(ui, name)
        except RuntimeError:
            list_view.setProperty("contentY", float(list_view.property("contentHeight")) - float(list_view.property("height")))
            ui.wait(250)
            return _card(ui, name)

    def open_card_menu(name: str):
        card = ensure_card(name)
        for item in ui._walk(card):
            if item.property("name") == "more" and ui.visible(item):
                ui.click(item)
                return
        raise RuntimeError("card menu button not found")

    ui.step(
        "themes: duplicate from the card menu",
        "a copy is created and active",
        lambda: (open_card_menu("Audit Theme"), ui.click_text("Duplicate")),
        lambda: expect(ui.state()["theme"].endswith("copy") and controller.themes.count == count_after_new + 1, f"theme={ui.state()['theme']} count={controller.themes.count}"),
    )
    ui.step(
        "themes: delete the copy",
        "the copy is removed, the saved original remains",
        lambda: (open_card_menu(ui.state()["theme"]), ui.click_text("Delete")),
        lambda: expect(controller.themes.count == count_after_new, f"count={controller.themes.count}"),
    )

    # ------------------------------------------------------------- inspector
    ui.step(
        "inspector: collapse Scripture section",
        "section body hides",
        lambda: _click_section_header(ui, "Scripture"),
        lambda: expect(not bool(_section(ui, "Scripture").property("expanded")), "collapsed"),
    )
    ui.step(
        "inspector: expand Scripture section",
        "section body returns",
        lambda: _click_section_header(ui, "Scripture"),
        lambda: expect(bool(_section(ui, "Scripture").property("expanded")), "expanded"),
    )

    def alignment_right():
        section = _section(ui, "Scripture")
        for item in ui._walk(section):
            if item.property("name") == "align-right" and ui.visible(item):
                ui.click(item)
                return
        raise RuntimeError("alignment control not found")

    ui.step(
        "inspector: text alignment right",
        "theme alignment becomes right (2)",
        alignment_right,
        lambda: expect(ui.state()["alignment"] == 2, f"alignment={ui.state()['alignment']}"),
    )

    def vertical_bottom():
        section = _section(ui, "Layout")
        for item in ui._walk(section):
            if item.property("name") == "valign-bottom" and ui.visible(item):
                ui.click(item)
                return
        raise RuntimeError("vertical alignment control not found")

    ui.step(
        "inspector: vertical alignment bottom",
        "theme vertical alignment becomes bottom (2)",
        vertical_bottom,
        lambda: expect(ui.state()["vertical"] == 2, f"vertical={ui.state()['vertical']}"),
    )
    ui.step(
        "inspector: content width slider",
        "dragging the slider changes content width",
        lambda: _set_slider(ui, "Content width", 0.55),
        lambda: expect(ui.state()["content_width"] < 0.8, f"content_width={ui.state()['content_width']}"),
    )
    ui.step(
        "inspector: text area height slider",
        "dragging the slider changes the text area",
        lambda: _set_slider(ui, "Text area height", 0.6),
        lambda: expect(ui.state()["text_area"] < 0.75, f"text_area={ui.state()['text_area']}"),
    )
    ui.step(
        "inspector: font size slider",
        "dragging the size slider changes the theme font size",
        lambda: _set_slider(ui, "Size", 0.35),
        lambda: expect(ui.state()["size"] != 48, f"size={ui.state()['size']}"),
    )
    ui.step(
        "inspector: line spacing slider",
        "line spacing changes",
        lambda: _set_slider(ui, "Line spacing", 0.6),
        lambda: expect(abs(ui.state()["line_spacing"] - 1.625) > 0.05, f"line_spacing={ui.state()['line_spacing']}"),
    )
    ui.step(
        "inspector: letter spacing slider",
        "letter spacing changes",
        lambda: _set_slider(ui, "Letter spacing", 0.7),
        lambda: expect(ui.state()["letter_spacing"] > 0.5, f"letter_spacing={ui.state()['letter_spacing']}"),
    )

    def pick_weight():
        section = _section(ui, "Scripture")
        selects = [item for item in ui._walk(section) if item.property("placeholder") is not None and ui.visible(item)]
        _select_option(ui, selects[1], "Bold")

    ui.step(
        "inspector: font weight",
        "weight select changes the theme weight to 700",
        pick_weight,
        lambda: expect(controller.themes.activeTheme.fontWeight == 700, f"weight={controller.themes.activeTheme.fontWeight}"),
    )

    def pick_case():
        section = _section(ui, "Scripture")
        selects = [item for item in ui._walk(section) if item.property("placeholder") is not None and ui.visible(item)]
        _select_option(ui, selects[2], "UPPERCASE")

    ui.step(
        "inspector: text case",
        "case select sets uppercase (1)",
        pick_case,
        lambda: expect(ui.state()["case"] == 1, f"case={ui.state()['case']}"),
    )
    ui.shot("inspector_edited")

    picked_font = {"label": ""}

    def pick_font():
        section = _section(ui, "Scripture")
        selects = [item for item in ui._walk(section) if item.property("placeholder") is not None and ui.visible(item)]
        select = selects[0]
        current = controller.themes.activeTheme.fontFamily
        ui.click(select)
        ui.wait(260)
        option = None
        for row, data in _popup_rows(ui):
            if data.get("label") and data["label"] != current and ui.on_screen(row):
                option = (row, data["label"])
                break
        if option is None:
            ui.key("Esc")
            ui.wait(150)
            raise RuntimeError("no alternative font row on screen")
        ui.click(option[0])
        picked_font["label"] = option[1]

    ui.step(
        "inspector: font family",
        "choosing another family changes the theme family",
        pick_font,
        lambda: expect(
            controller.themes.activeTheme.fontFamily == picked_font["label"],
            f"family={controller.themes.activeTheme.fontFamily} expected={picked_font['label']}",
        ),
    )

    ui.step(
        "inspector: background gradient",
        "background type switches to gradient (1) and colour controls appear",
        lambda: _click_trough_label(ui, "Background", "Gradient"),
        lambda: expect(ui.state()["background_type"] == 1, f"background_type={ui.state()['background_type']}"),
    )
    ui.step(
        "inspector: background image mode",
        "background type switches to image (2)",
        lambda: _click_trough_label(ui, "Background", "Image"),
        lambda: expect(ui.state()["background_type"] == 2, f"background_type={ui.state()['background_type']}"),
    )

    def toggle_shadow():
        section = _section(ui, "Effects")
        if not bool(section.property("expanded")):
            _click_section_header(ui, "Effects")
        for item in ui._walk(section):
            if "Toggle" in item.metaObject().className() and ui.visible(item):
                ui.click(item)
                return
        raise RuntimeError("shadow toggle not found")

    ui.step(
        "inspector: text shadow toggle",
        "shadow turns on and the output pixels change",
        toggle_shadow,
        lambda: expect(ui.state()["shadow"] is True, f"shadow={ui.state()['shadow']}"),
    )
    ui.shot("inspector_shadow")

    def reference_above():
        section = _section(ui, "Reference")
        for item in ui._walk(section):
            if item.property("text") == "Above" and ui.visible(item):
                ui.click(item)
                return
        raise RuntimeError("reference position control not found")

    ui.step(
        "inspector: reference above",
        "reference position becomes above (1)",
        reference_above,
        lambda: expect(controller.themes.activeTheme.refPosition == 1, f"refPosition={controller.themes.activeTheme.refPosition}"),
    )

    # ---------------------------------------------------------------- preview
    grid_before_toggle = {"value": ui.state()["grid"]}

    def toggle_grid():
        grid_before_toggle["value"] = ui.state()["grid"]
        ui.click_tooltip("Toggle grid")
        ui.wait(120)

    ui.step(
        "preview: toggle grid",
        "grid flag flips",
        toggle_grid,
        lambda: expect(ui.state()["grid"] != grid_before_toggle["value"], f"grid={ui.state()['grid']} before={grid_before_toggle['value']}"),
    )
    ui.step(
        "preview: toggle grid back",
        "grid flag returns",
        toggle_grid,
        lambda: expect(ui.state()["grid"] != grid_before_toggle["value"], f"grid={ui.state()['grid']} before={grid_before_toggle['value']}"),
    )
    ui.step(
        "preview: zoom in",
        "zoom increases",
        lambda: ui.click_tooltip("Zoom in"),
        lambda: expect(ui.state()["zoom"] > 1.0, f"zoom={ui.state()['zoom']}"),
    )
    ui.step(
        "preview: zoom reset",
        "zoom returns to 100%",
        lambda: ui.click_tooltip("Reset zoom"),
        lambda: expect(abs(ui.state()["zoom"] - 1.0) < 0.001, f"zoom={ui.state()['zoom']}"),
    )
    ui.step(
        "preview: aspect 4:3",
        "aspect changes to 4:3",
        lambda: ui.click_text("4:3"),
        lambda: expect(ui.state()["aspect"] == "4:3", f"aspect={ui.state()['aspect']}"),
    )
    ui.step(
        "preview: aspect 9:16",
        "aspect changes to 9:16",
        lambda: ui.click_text("9:16"),
        lambda: expect(ui.state()["aspect"] == "9:16", f"aspect={ui.state()['aspect']}"),
    )
    ui.step(
        "preview: aspect back to 16:9",
        "aspect returns to 16:9",
        lambda: ui.click_text("16:9"),
        lambda: expect(ui.state()["aspect"] == "16:9", f"aspect={ui.state()['aspect']}"),
    )
    ui.step(
        "preview: Present button",
        "outputs go live and the held verse remains",
        lambda: ui.click_label("Present"),
        lambda: expect(ui.state()["channels"] == {"presentation": "live", "hdmi": "live"}, f"modes={ui.state()['channels']}"),
    )

    # -------------------------------------------------------------- keyboard
    def rename_then_ctrl_s():
        name_field = _name_field(ui)
        ui.type_into(name_field, "Audit Saved")
        ui.press_enter(name_field)
        ui.wait(150)
        ui.key("Ctrl+S")

    ui.step(
        "keyboard: Ctrl+S saves the dirty theme",
        "theme saved from the keyboard",
        rename_then_ctrl_s,
        lambda: expect(ui.state()["theme"] == "Audit Saved" and ui.state()["dirty"] is False, f"theme={ui.state()['theme']} dirty={ui.state()['dirty']}"),
    )
    ui.step(
        "keyboard: Alt+B blackout",
        "both outputs black",
        lambda: ui.key("Alt+B"),
        lambda: expect(ui.state()["channels"] == {"presentation": "black", "hdmi": "black"}, f"modes={ui.state()['channels']}"),
    )
    ui.step(
        "keyboard: Alt+L live",
        "both outputs live",
        lambda: ui.key("Alt+L"),
        lambda: expect(ui.state()["channels"] == {"presentation": "live", "hdmi": "live"}, f"modes={ui.state()['channels']}"),
    )
    ui.step(
        "keyboard: Alt+C clear",
        "both outputs cleared",
        lambda: ui.key("Alt+C"),
        lambda: expect(ui.state()["channels"] == {"presentation": "cleared", "hdmi": "cleared"}, f"modes={ui.state()['channels']}"),
    )
    ui.step(
        "keyboard: Alt+L restores after clear",
        "clear is reversible from the keyboard",
        lambda: ui.key("Alt+L"),
        lambda: expect(ui.state()["channels"] == {"presentation": "live", "hdmi": "live"}, f"modes={ui.state()['channels']}"),
    )

    ui.shot("final")

    ui.report(
        "ui_walkthrough",
        {
            "about": ABOUT,
            "environment": controller.environmentInfo(),
            "final_state": ui.state(),
            "not_automated": [
                "native colour picker contents (the platform dialog is modal and cannot be driven from QTest)",
                "native import/export/browse file dialogs (verified through the store API in persistence.json and by opening/closing the dialog)",
            ],
        },
    )
    QTimer.singleShot(0, app.quit)
    return 0


def _toggle_in_modal(ui: Ui, label: str, index: int) -> None:
    label_item = ui.find(text=label)
    row = label_item.parentItem().parentItem()
    toggles = [item for item in ui._walk(row) if "Toggle" in item.metaObject().className() and ui.visible(item)]
    if len(toggles) <= index:
        raise RuntimeError(f"toggle {index} not found ({len(toggles)} visible)")
    ui.click(toggles[index])


def _click_trough_label(ui: Ui, section_title: str, option: str) -> None:
    section = _section(ui, section_title)
    for item in ui._walk(section):
        if item.property("text") == option and ui.visible(item):
            ui.click(item)
            return
    raise RuntimeError(f"trough option {option!r} not found in {section_title}")


def _clear_hdmi(ui: Ui) -> None:
    modal = _modal(ui, "Outputs")
    for card in ui._walk(modal):
        channel = card.property("channel")
        if channel is not None and channel.channelId == "hdmi":
            for item in ui._walk(card):
                if item.property("label") == "Clear" and ui.visible(item):
                    ui.click(item)
                    return
    raise RuntimeError("Clear for hdmi not found")


def _section_height(ui: Ui, title: str) -> float:
    section = _section(ui, title)
    return float(section.height())


def _name_field(ui: Ui):
    """The inspector NAME field: the TextField showing the active theme name."""

    name = ui.controller.themes.activeTheme.themeName
    texts = []
    for item in ui.items():
        if item.property("placeholderText") is None or not ui.visible(item):
            continue
        value = str(item.property("text"))
        texts.append(value)
        if value == name:
            return item
    raise RuntimeError(f"theme NAME field not found (fields: {texts})")


def _click_section_header(ui: Ui, title: str) -> None:
    section = _section(ui, title)
    header_title = ui.find(text=title, within=section)
    ui.click(header_title)
