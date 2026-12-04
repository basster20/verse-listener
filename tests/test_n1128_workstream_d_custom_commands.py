"""Workstream D: the custom-command UI, runtime registry and execution path.

The tests intentionally use the real QML controls and the production
``AsrService._handle_raw`` final-transcript path.  They do not call a navigation
or translation service directly in place of recognition.
"""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from PySide6.QtCore import QMetaObject, QPoint, QPointF, QUrl, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtQuick import QQuickItem, QQuickView
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from vsl.application.app import AppController
from vsl.asr import voice_commands
from vsl.asr.service import AsrService

ROOT = Path(__file__).resolve().parents[1]
QML = ROOT / "qml"
RESOLUTIONS = [(1920, 1080), (1600, 900), (1366, 768), (1280, 720)]


def controller_for(data_dir: Path, root: Path = ROOT) -> AppController:
    return AppController(root, data_dir, open_outputs=False)


def qml_view(controller: AppController, width: int = 1440,
             height: int = 900) -> QQuickView:
    view = QQuickView()
    view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    view.rootContext().setContextProperty("App", controller)
    view.rootContext().setContextProperty("Design", controller.design)
    view.setSource(QUrl.fromLocalFile(str(QML / "Main.qml")))
    assert view.status() == QQuickView.Status.Ready, [
        error.toString() for error in view.errors()
    ]
    view.resize(width, height)
    view.show()
    QTest.qWait(250)
    return view


def find(root: QQuickItem, name: str):
    return root.findChild(QQuickItem, name)


def walk_items(item: QQuickItem):
    if item is None:
        return
    yield item
    for child in item.childItems():
        yield from walk_items(child)


def find_item(root: QQuickItem, name: str):
    for item in walk_items(root):
        if item.objectName() == name:
            return item
    return None


def click(view: QQuickView, item: QQuickItem) -> None:
    scene = item.mapToScene(QPointF(item.width() / 2, item.height() / 2))
    QTest.mouseClick(view, Qt.LeftButton, Qt.NoModifier,
                     QPoint(round(scene.x()), round(scene.y())))
    QTest.qWait(180)


def raw(kind: str, text: str, *, segment: int = 1,
        sequence: int | None = None) -> dict:
    return {
        "type": kind,
        "text": text,
        "session_id": "session-workstream-d",
        "segment_id": segment,
        "sequence": sequence or segment,
        "language": "en-US",
        "origin": "live",
        "timestamp": time.monotonic(),
    }


def open_audio_settings(controller: AppController, view: QQuickView) -> None:
    controller.ui.openOverlay("settings")
    controller.ui.setSettingsPage(2)
    QTest.qWait(300)


def settings_flick(view: QQuickView) -> QQuickItem:
    scroll = find(view.rootObject(), "settingsScroll")
    assert scroll is not None
    for item in walk_items(scroll):
        if item.metaObject().className() == "QQuickFlickable":
            return item
    raise AssertionError("settings ScrollView has no Flickable content")


def wheel(view: QQuickView, *, dy: int = -1200, at: QPointF | None = None,
          count: int = 1) -> None:
    if at is None:
        at = QPointF(view.width() / 2, view.height() / 2)
    for _ in range(count):
        event = QWheelEvent(
            at, at, QPoint(), QPoint(0, dy), Qt.NoButton, Qt.NoModifier,
            Qt.NoScrollPhase, False,
        )
        QApplication.sendEvent(view, event)
        QTest.qWait(12)


def touchpad_wheel(view: QQuickView, *, dy: int = -120,
                   at: QPointF | None = None) -> None:
    if at is None:
        at = QPointF(view.width() / 2, view.height() / 2)
    event = QWheelEvent(
        at, at, QPoint(0, dy), QPoint(0, dy), Qt.NoButton, Qt.NoModifier,
        Qt.NoScrollPhase, False,
    )
    QApplication.sendEvent(view, event)
    QTest.qWait(25)


def scroll_settings_to_bottom(view: QQuickView) -> QQuickItem:
    flick = settings_flick(view)
    # The QML Column recalculates its implicit height after the command-list
    # Repeater settles.  Keep testing the live maximum instead of capturing
    # one that is still growing.
    for _ in range(6):
        QTest.qWait(150)
        maximum = float(flick.property("contentHeight")) - float(flick.height())
        if float(flick.property("contentY")) >= maximum - 1:
            break
        for _ in range(420):
            maximum = (float(flick.property("contentHeight"))
                       - float(flick.height()))
            if float(flick.property("contentY")) >= maximum - 1:
                break
            wheel(view, dy=-1200, at=QPointF(view.width() * 0.5,
                                            view.height() * 0.5))
    QTest.qWait(200)
    return flick


def scroll_settings_to_item(view: QQuickView, item: QQuickItem) -> None:
    flick = settings_flick(view)
    scene = item.mapToScene(QPointF(0, 0))
    origin = flick.mapToScene(QPointF(0, 0))
    maximum = max(0.0, float(flick.property("contentHeight")) - float(flick.height()))
    target = max(0.0, min(maximum, float(flick.property("contentY"))
                          + scene.y() - origin.y() - 180))
    flick.setProperty("contentY", target)
    QTest.qWait(180)


def phase2_commands(controller: AppController, count: int = 18) -> None:
    for number in range(count):
        assert controller.asr.addCustomCommand(
            f"workstream phrase {number}", "next_verse"
        ), controller.asr.customCommandError


def inside_view(view: QQuickView, item: QQuickItem) -> bool:
    top_left = item.mapToScene(QPointF(0, 0))
    bottom_right = item.mapToScene(QPointF(item.width(), item.height()))
    return (top_left.x() >= -0.5 and top_left.y() >= -0.5
            and bottom_right.x() <= view.width() + 0.5
            and bottom_right.y() <= view.height() + 0.5)


# ---------------------------------------------------------------- scrolling


@pytest.mark.parametrize("width,height", RESOLUTIONS)
def test_custom_list_and_action_dropdown_stay_accessibly_inside_the_window(
    qapp, data_dir: Path, width: int, height: int
) -> None:
    controller = controller_for(data_dir)
    view = qml_view(controller, width, height)
    open_audio_settings(controller, view)
    phase2_commands(controller)
    QTest.qWait(350)

    flick = settings_flick(view)
    flick.setProperty("contentY", 0.0)
    QTest.qWait(100)
    scroll_settings_to_bottom(view)

    command = controller.asr.customCommands[-1]
    row = find_item(view.rootObject(), f"customCommandRow:{command['id']}")
    assert row is not None
    label = find_item(view.rootObject(),
                      f"customCommandPhraseLabel:{command['id']}")
    assert label is not None and label.property("width") > 0
    assert command["phrase"] in label.property("text")
    assert inside_view(view, row), (
        width, height, row.mapToScene(QPointF(0, 0)),
        flick.property("contentY"), flick.property("contentHeight"),
        flick.height(), flick,
    )

    select = find(view.rootObject(), "customCommandAction")
    assert select is not None
    scroll_settings_to_item(view, select)
    click(view, select)
    rows = [item for item in walk_items(view.contentItem())
            if item.objectName().startswith("selectOption:")]
    assert len(rows) == len(controller.asr.customCommandActions)
    assert all(inside_view(view, option) for option in rows), (
        width, height,
        [(option.objectName(), option.mapToScene(QPointF(0, 0)))
         for option in rows],
    )
    listing = find_item(view.contentItem(), "customCommandActionList")
    settings = find(view.rootObject(), "settingsSheet")
    assert listing is not None and settings.property("customAction") == "next_verse"
    assert listing.property("currentIndex") == 0
    QTest.keyClick(view, Qt.Key_Down)
    assert listing.property("currentIndex") == 1
    QTest.keyClick(view, Qt.Key_PageDown)
    assert listing.property("currentIndex") == 4
    QTest.keyClick(view, Qt.Key_PageUp)
    assert listing.property("currentIndex") == 0
    QTest.keyClick(view, Qt.Key_End)
    assert listing.property("currentIndex") == 4
    QTest.keyClick(view, Qt.Key_Return)
    QTest.qWait(150)
    assert settings.property("customAction") == "switch_translation"

    click(view, select)
    QTest.qWait(120)
    QTest.keyClick(view, Qt.Key_Home)
    QTest.keyClick(view, Qt.Key_Return)
    QTest.qWait(150)
    assert settings.property("customAction") == "next_verse"

    click(view, select)
    QTest.qWait(120)
    QTest.keyClick(view, Qt.Key_Down)
    QTest.keyClick(view, Qt.Key_Return)
    QTest.qWait(150)
    assert settings.property("customAction") == "previous_verse"


def test_long_select_dropdown_wheel_reaches_and_selects_the_final_option(
    qapp, data_dir: Path
) -> None:
    from PySide6.QtQml import QQmlComponent

    controller = controller_for(data_dir)
    view = qml_view(controller, 1280, 720)
    component = QQmlComponent(
        view.engine(), QUrl.fromLocalFile(str(QML / "components" / "Select.qml"))
    )
    select = component.create(view.rootContext())
    assert select is not None, component.errorString()
    select.setParentItem(view.contentItem())
    select.setObjectName("longSelect")
    select.setProperty("options", [
        {"value": f"option-{i}", "label": f"Option {i}"} for i in range(24)
    ])
    select.setProperty("value", "option-0")
    select.setX(120)
    select.setY(100)
    select.setWidth(240)
    select.setHeight(40)
    QTest.qWait(200)
    click(view, select)

    rows = [item for item in walk_items(view.contentItem())
            if item.objectName().startswith("selectOption:")]
    # A long list is virtualised: only the visible delegates exist at first,
    # which is exactly why the old clipped popup could not reach the tail.
    assert 0 < len(rows) < 24
    assert inside_view(view, rows[0])
    assert find_item(view.contentItem(), "selectOption:option-23") is None

    selected = []
    select.selected.connect(selected.append)
    wheel(view, dy=-1200, at=QPointF(220, 260), count=80)
    QTest.qWait(250)
    last = find_item(view.contentItem(), "selectOption:option-23")
    assert last is not None
    assert inside_view(view, last), last.mapToScene(QPointF(0, 0))
    click(view, last)
    assert selected == ["option-23"]
    assert select.property("value") == "option-0"  # Select never overwrites value
    QTest.qWait(100)
    assert find_item(view.contentItem(), "selectOption:option-23") is None

    # Reopening on the final value scrolls that selected row into view.
    select.setProperty("value", "option-23")
    click(view, select)
    listing = next(item for item in walk_items(view.contentItem())
                   if item.objectName() == "longSelectList")
    assert listing.property("currentIndex") == 23
    last = find_item(view.contentItem(), "selectOption:option-23")
    assert last is not None and inside_view(view, last)
    QTest.keyClick(view, Qt.Key_Escape)


def test_settings_touchpad_wheel_reaches_the_last_command(
    qapp, data_dir: Path
) -> None:
    controller = controller_for(data_dir)
    view = qml_view(controller, 1280, 720)
    open_audio_settings(controller, view)
    phase2_commands(controller)
    QTest.qWait(250)
    flick = settings_flick(view)
    flick.setProperty("contentY", 0.0)
    touchpad_wheel(view, dy=-120)
    assert float(flick.property("contentY")) > 0
    for _ in range(300):
        maximum = (float(flick.property("contentHeight"))
                   - float(flick.property("height")))
        if float(flick.property("contentY")) >= maximum - 1:
            break
        touchpad_wheel(view, dy=-360)
    final = controller.asr.customCommands[-1]
    row = find_item(view.rootObject(), f"customCommandRow:{final['id']}")
    assert row is not None and inside_view(view, row)


def test_long_select_touchpad_reaches_the_final_option(
    qapp, data_dir: Path
) -> None:
    from PySide6.QtQml import QQmlComponent

    controller = controller_for(data_dir)
    view = qml_view(controller, 1280, 720)
    component = QQmlComponent(
        view.engine(), QUrl.fromLocalFile(str(QML / "components" / "Select.qml"))
    )
    select = component.create(view.rootContext())
    assert select is not None, component.errorString()
    select.setParentItem(view.contentItem())
    select.setObjectName("touchSelect")
    select.setProperty("options", [
        {"value": f"option-{i}", "label": f"Option {i}"} for i in range(24)
    ])
    select.setProperty("value", "option-0")
    select.setX(120)
    select.setY(100)
    select.setWidth(240)
    select.setHeight(40)
    QTest.qWait(200)
    click(view, select)

    listing = next(item for item in walk_items(view.contentItem())
                   if item.objectName() == "touchSelectList")
    for _ in range(100):
        maximum = (float(listing.property("contentHeight"))
                   - float(listing.property("height")))
        if float(listing.property("contentY")) >= maximum - 1:
            break
        touchpad_wheel(view, dy=-240, at=QPointF(220, 260))
    last = find_item(view.contentItem(), "selectOption:option-23")
    assert last is not None and inside_view(view, last)


def test_scrollbar_drag_reaches_the_last_command(qapp, data_dir: Path) -> None:
    controller = controller_for(data_dir)
    view = qml_view(controller, 1280, 720)
    open_audio_settings(controller, view)
    phase2_commands(controller)
    QTest.qWait(250)

    scroll = find(view.rootObject(), "settingsScroll")
    bars = [item for item in walk_items(scroll)
            if item.objectName() == "vslScrollBar" and item.isVisible()]
    bar = max(bars, key=lambda item: item.height())
    thumb = bar.property("contentItem")
    assert thumb is not None
    thumb_top = thumb.mapToScene(QPointF(thumb.width() / 2, 12))
    bar_bottom = bar.mapToScene(QPointF(bar.width() / 2, bar.height() - 8))
    QTest.mousePress(view, Qt.LeftButton, Qt.NoModifier,
                     QPoint(round(thumb_top.x()), round(thumb_top.y())))
    for step in range(1, 11):
        x = thumb_top.x() + (bar_bottom.x() - thumb_top.x()) * step / 10
        y = thumb_top.y() + (bar_bottom.y() - thumb_top.y()) * step / 10
        QTest.mouseMove(view, QPoint(round(x), round(y)))
        QTest.qWait(30)
    QTest.mouseRelease(view, Qt.LeftButton, Qt.NoModifier,
                       QPoint(round(bar_bottom.x()),
                              round(bar_bottom.y())))
    QTest.qWait(250)

    flick = settings_flick(view)
    maximum = float(flick.property("contentHeight")) - float(flick.height())
    assert float(flick.property("contentY")) >= maximum - 2
    command = controller.asr.customCommands[-1]
    row = find_item(view.rootObject(), f"customCommandRow:{command['id']}")
    assert row is not None and inside_view(view, row), (
        row.mapToScene(QPointF(0, 0)), flick.property("contentY"),
        flick.property("contentHeight"), flick.height(), flick,
    )

    # Mouse wheel and touchpad share QWheelEvent.  This wheel moves from the
    # bottom back towards the top, proving the same scroll area receives it.
    wheel(view, dy=1200, at=QPointF(view.width() * 0.5,
                                    view.height() * 0.5), count=20)
    assert float(flick.property("contentY")) < maximum - 1


# ------------------------------------------------------- actual Add button


def add_through_the_real_form(view: QQuickView, phrase: str, action: str,
                              translation: str = "") -> None:
    scroll_settings_to_bottom(view)
    main = view.rootObject()
    select = find(main, "customCommandAction")
    assert select is not None
    if action != "switch_translation":
        click(view, select)
        option = find_item(view.contentItem(), f"selectOption:{action}")
        assert option is not None and inside_view(view, option)
        click(view, option)
    else:
        click(view, select)
        option = find_item(view.contentItem(), "selectOption:switch_translation")
        assert option is not None and inside_view(view, option)
        click(view, option)
        QTest.qWait(100)

    phrase_field = find(main, "customCommandPhrase")
    assert phrase_field is not None
    click(view, phrase_field)
    # QQuickView has no QWidget keyClicks overload; setting the field's text
    # feeds the same QML property the Add handler reads, then the click below
    # exercises the real MouseArea and Add slot.
    phrase_field.setProperty("text", phrase)
    QTest.qWait(120)
    if action == "switch_translation":
        translation_field = find(main, "customCommandTranslation")
        assert translation_field is not None and translation_field.isVisible()
        click(view, translation_field)
        translation_field.setProperty("text", translation)
        QTest.qWait(120)
    add = find(main, "customCommandAdd")
    assert add is not None and add.property("enabled") is True
    scroll_settings_to_item(view, add)
    click(view, add)


def test_real_add_button_registers_each_supported_action_category(
    qapp, data_dir: Path
) -> None:
    controller = controller_for(data_dir)
    view = qml_view(controller, 1366, 768)
    controller.presentManualRow(controller.workspace.bibleRowForReference("John 3:16"))
    controller.slides.addSlide()
    controller.slides.setSlideTitle("First")
    controller.slides.setSlideBody("First body")
    controller.slides.addSlide()
    controller.slides.setSlideTitle("Second")
    controller.slides.setSlideBody("Second body")
    assert controller.slides.presentSlide(0) is True
    open_audio_settings(controller, view)

    add_through_the_real_form(view, "advance one custom verse", "next_verse")
    assert [row["phrase"] for row in controller.asr.customCommands] == [
        "advance one custom verse"
    ]
    assert controller.asr.customCommandError == ""
    assert find(view.rootObject(), "customCommandPhrase").property("text") == ""

    controller.asr._handle_raw(raw("final", "advance one custom verse", segment=1))
    assert controller.presentation.reference == "John 3:17"
    controller.asr._handle_raw(raw("final", "advance one custom verse", segment=1))
    assert controller.presentation.reference == "John 3:17"

    add_through_the_real_form(view, "forward one custom slide", "next_slide")
    assert [row["phrase"] for row in controller.asr.customCommands] == [
        "advance one custom verse", "forward one custom slide"
    ]
    controller.asr._handle_raw(raw("final", "forward one custom slide", segment=2))
    assert controller.presentation.text == "Second body"
    controller.asr._handle_raw(raw("final", "forward one custom slide", segment=2))
    assert controller.presentation.text == "Second body"

    add_through_the_real_form(view, "make it yoruba", "switch_translation",
                              "yoruba")
    assert [row["phrase"] for row in controller.asr.customCommands] == [
        "advance one custom verse", "forward one custom slide", "make it yoruba"
    ]
    controller.asr._handle_raw(raw("final", "make it yoruba", segment=3))
    assert controller.workspace.bibleTranslation == "YORUBA"
    controller.presentManualRow(controller.workspace.bibleRowForReference("John 3:17"))
    assert controller.presentation.translation == "YORUBA"


def test_failed_add_preserves_input_and_never_creates_a_partial_row(
    qapp, data_dir: Path
) -> None:
    controller = controller_for(data_dir)
    view = qml_view(controller, 1366, 768)
    open_audio_settings(controller, view)
    scroll_settings_to_bottom(view)

    phrase = find(view.rootObject(), "customCommandPhrase")
    add = find(view.rootObject(), "customCommandAdd")
    assert phrase is not None and add is not None
    phrase.setProperty("text", "   ")
    QTest.qWait(120)
    assert add.property("enabled") is False
    assert controller.asr.customCommands == []

    add_through_the_real_form(view, "advance one custom verse", "next_verse")
    assert len(controller.asr.customCommands) == 1
    phrase = find(view.rootObject(), "customCommandPhrase")
    phrase.setProperty("text", "Advance   One Custom Verse")
    QTest.qWait(120)
    add = find(view.rootObject(), "customCommandAdd")
    assert add.property("enabled") is True
    scroll_settings_to_item(view, add)
    click(view, add)
    assert len(controller.asr.customCommands) == 1
    assert "already" in controller.asr.customCommandError
    assert phrase.property("text") == "Advance   One Custom Verse"

    # A translation command with an unavailable id keeps the operator's input
    # and does not create a row that can never execute.
    select = find(view.rootObject(), "customCommandAction")
    click(view, select)
    option = find_item(view.contentItem(), "selectOption:switch_translation")
    click(view, option)
    phrase = find(view.rootObject(), "customCommandPhrase")
    translation = find(view.rootObject(), "customCommandTranslation")
    phrase.setProperty("text", "make it missing")
    translation.setProperty("text", "notreal")
    QTest.qWait(120)
    add = find(view.rootObject(), "customCommandAdd")
    assert add.property("enabled") is True
    scroll_settings_to_item(view, add)
    click(view, add)
    assert len(controller.asr.customCommands) == 1
    assert "not installed" in controller.asr.customCommandError
    assert phrase.property("text") == "make it missing"
    assert translation.property("text") == "notreal"


def test_repeated_add_submission_creates_one_row(qapp, data_dir: Path) -> None:
    controller = controller_for(data_dir)
    view = qml_view(controller, 1366, 768)
    open_audio_settings(controller, view)
    scroll_settings_to_bottom(view)
    phrase = find(view.rootObject(), "customCommandPhrase")
    phrase.setProperty("text", "rapid submission verse")
    QTest.qWait(120)
    settings = find(view.rootObject(), "settingsSheet")
    for _ in range(2):
        assert QMetaObject.invokeMethod(settings, "addCustomCommand")
    QTest.qWait(150)
    assert [row["phrase"] for row in controller.asr.customCommands] == [
        "rapid submission verse"]
    assert controller.asr.customCommandError == ""


def test_add_button_keyboard_activation_and_reopened_form_stay_single_wired(
    qapp, data_dir: Path
) -> None:
    controller = controller_for(data_dir)
    view = qml_view(controller, 1366, 768)
    open_audio_settings(controller, view)
    scroll_settings_to_bottom(view)

    phrase = find(view.rootObject(), "customCommandPhrase")
    add = find(view.rootObject(), "customCommandAdd")
    phrase.setProperty("text", "keyboard advance verse")
    add.forceActiveFocus()
    QTest.qWait(120)
    QTest.keyClick(view, Qt.Key_Return)
    QTest.qWait(200)
    assert [row["phrase"] for row in controller.asr.customCommands] == [
        "keyboard advance verse"]

    controller.ui.closeOverlay()
    QTest.qWait(150)
    open_audio_settings(controller, view)
    scroll_settings_to_bottom(view)
    add_through_the_real_form(view, "reopened custom verse", "next_verse")
    assert len(controller.asr.customCommands) == 2




def test_enable_delete_voice_gating_and_restart_via_actual_controls(
    qapp, data_dir: Path
) -> None:
    controller = controller_for(data_dir)
    view = qml_view(controller, 1366, 768)
    controller.presentManualRow(controller.workspace.bibleRowForReference("John 3:16"))
    open_audio_settings(controller, view)
    add_through_the_real_form(view, "advance one custom verse", "next_verse")
    command = controller.asr.customCommands[0]

    row = find_item(view.rootObject(), f"customCommandRow:{command['id']}")
    assert row is not None
    scroll_settings_to_item(view, row)
    toggle = find_item(view.rootObject(),
                       f"customCommandEnabled:{command['id']}")
    assert toggle is not None
    click(view, toggle)
    assert controller.asr.customCommands[0]["enabled"] is False
    controller.asr._handle_raw(raw("final", "advance one custom verse", segment=1))
    assert controller.presentation.reference == "John 3:16"

    toggle = find_item(view.rootObject(),
                       f"customCommandEnabled:{command['id']}")
    click(view, toggle)
    assert controller.asr.customCommands[0]["enabled"] is True
    controller.asr._handle_raw(raw("final", "advance one custom verse", segment=2))
    assert controller.presentation.reference == "John 3:17"

    # Voice OFF gates the custom grammar without stopping manual navigation.
    voice = find(view.rootObject(), "voiceCommandsEnabled")
    assert voice is not None
    click(view, voice)
    assert controller.asr.voiceCommandsEnabled is False
    controller.presentManualRow(controller.workspace.bibleRowForReference("John 3:18"))
    controller.asr._handle_raw(raw("final", "advance one custom verse", segment=3))
    assert controller.presentation.reference == "John 3:18"
    click(view, voice)
    assert controller.asr.voiceCommandsEnabled is True
    assert len(controller.asr.customCommands) == 1
    controller.asr._handle_raw(raw("final", "advance one custom verse", segment=4))
    assert controller.presentation.reference == "John 3:19"

    row = find_item(view.rootObject(), f"customCommandRow:{command['id']}")
    scroll_settings_to_item(view, row)
    delete = find_item(view.rootObject(),
                       f"customCommandDelete:{command['id']}")
    assert delete is not None
    click(view, delete)
    assert controller.asr.customCommands == []
    controller.asr._handle_raw(raw("final", "advance one custom verse", segment=5))
    assert controller.presentation.reference == "John 3:19"

    # A fresh application controller reads the same persisted settings file.
    restarted = controller_for(data_dir)
    assert restarted.asr.customCommands == []
    restarted.presentManualRow(restarted.workspace.bibleRowForReference("John 3:16"))
    restarted.asr._handle_raw(raw("final", "advance one custom verse", segment=6))
    assert restarted.presentation.reference == "John 3:16"


# -------------------------------------------------------- validation policy


@pytest.mark.parametrize("phrase,action,translation", [
    ("", "next_verse", ""),
    ("   ", "next_verse", ""),
    ("...", "next_verse", ""),
    ("a valid phrase", "", ""),
    ("a valid phrase", "not_an_action", ""),
    ("invalid translation command", "switch_translation", ""),
    ("next chapter", "next_verse", ""),
    ("Next Verse", "next_verse", ""),
    ("give me NIV", "next_slide", ""),
    ("John 3:16", "next_verse", ""),
    ("x" * 161, "next_verse", ""),
])
def test_invalid_custom_commands_do_not_enter_the_model(
    qapp, data_dir: Path, phrase: str, action: str, translation: str
) -> None:
    controller = controller_for(data_dir)
    assert controller.asr.addCustomCommand(phrase, action, translation) is False
    assert controller.asr.customCommands == []
    assert controller.asr.customCommandError != ""


def test_duplicate_phrases_are_rejected_by_their_normalized_form(
    qapp, data_dir: Path
) -> None:
    controller = controller_for(data_dir)
    assert controller.asr.addCustomCommand(
        "Advance  one custom verse", "next_verse"
    ) is True
    original = controller.asr.customCommands[0]
    assert original["phrase"] == "Advance  one custom verse"

    for phrase in (
        "advance one custom verse",
        "  ADVANCE ONE CUSTOM VERSE!! ",
        "Advance   one   custom verse",
    ):
        assert controller.asr.addCustomCommand(phrase, "next_slide") is False
        assert controller.asr.customCommands == [original]
        assert "already" in controller.asr.customCommandError


def test_missing_or_uninstalled_translation_is_reported(
    qapp, data_dir: Path
) -> None:
    controller = controller_for(data_dir)
    assert controller.asr.addCustomCommand(
        "make it notreal", "switch_translation", "notreal"
    ) is False
    assert "not installed" in controller.asr.customCommandError
    assert controller.asr.addCustomCommand(
        "make it yoruba", "switch_translation", "yoruba"
    ) is True


# ----------------------------------------------------- recognition & dispatch


def test_transcript_recognition_uses_safe_whole_phrase_matching(
    qapp, data_dir: Path
) -> None:
    controller = controller_for(data_dir)
    controller.presentManualRow(controller.workspace.bibleRowForReference("John 3:16"))
    controller.asr.addCustomCommand("advance one custom verse", "next_verse")
    rows = controller.asr.customCommands
    assert voice_commands.parse_command(
        "please advance one custom verse", rows
    ) is not None
    assert voice_commands.parse_command(
        "Can you please ADVANCE ONE CUSTOM VERSE, please!", rows
    ) is not None
    assert voice_commands.parse_command(
        "we are moving to the next custom verse in this sermon", rows
    ) is None
    assert voice_commands.parse_command(
        "advance one custom verse now", rows
    ) is None

    controller.asr._handle_raw(raw("final", "Please ADVANCE ONE CUSTOM VERSE!",
                                   segment=1))
    assert controller.presentation.reference == "John 3:17"


def test_similar_custom_phrases_do_not_cross_dispatch(
    qapp, data_dir: Path
) -> None:
    controller = controller_for(data_dir)
    controller.presentManualRow(controller.workspace.bibleRowForReference("John 3:16"))
    assert controller.asr.addCustomCommand("advance a verse", "next_verse")
    assert controller.asr.addCustomCommand("advance a slide", "next_slide")
    assert voice_commands.parse_command(
        "advance a verse", controller.asr.customCommands
    )["action"] == "next_verse"
    assert voice_commands.parse_command(
        "advance a slide", controller.asr.customCommands
    )["action"] == "next_slide"
    controller.asr._handle_raw(raw("final", "advance a verse", segment=1))
    assert controller.presentation.reference == "John 3:17"


# --------------------------------------------------------------- persistence


def test_restart_restores_enabled_execution_and_keeps_disabled_silent(
    qapp, data_dir: Path
) -> None:
    first = controller_for(data_dir)
    first.presentManualRow(first.workspace.bibleRowForReference("John 3:16"))
    assert first.asr.addCustomCommand("advance one saved verse", "next_verse")
    assert first.asr.addCustomCommand("go back one saved verse", "previous_verse")
    disabled = first.asr.customCommands[1]["id"]
    assert first.asr.setCustomCommandEnabled(disabled, False)

    restarted = controller_for(data_dir)
    restarted.presentManualRow(
        restarted.workspace.bibleRowForReference("John 3:17"))
    assert [row["enabled"] for row in restarted.asr.customCommands] == [True, False]
    restarted.asr._handle_raw(raw("final", "go back one saved verse", segment=1))
    assert restarted.presentation.reference == "John 3:17"
    restarted.asr._handle_raw(raw("final", "advance one saved verse", segment=2))
    assert restarted.presentation.reference == "John 3:18"


def test_saved_commands_survive_restart_with_enabled_state(qapp, data_dir: Path) -> None:
    path = data_dir / "audio.json"
    first = AsrService(preference_path=path)
    assert first.addCustomCommand("advance a custom verse", "next_verse")
    assert first.addCustomCommand("make it yoruba", "switch_translation", "yoruba")
    first.setCustomCommandEnabled(first.customCommands[1]["id"], False)
    first_id = first.customCommands[0]["id"]

    second = AsrService(preference_path=path)
    assert [row["id"] for row in second.customCommands] == [
        first_id, first.customCommands[1]["id"]
    ]
    assert second.customCommands[1]["enabled"] is False
    assert second.setCustomCommandEnabled(first_id, False) is True
    third = AsrService(preference_path=path)
    assert third.customCommands[0]["enabled"] is False
    assert third.removeCustomCommand(third.customCommands[1]["id"]) is True
    fourth = AsrService(preference_path=path)
    assert [row["id"] for row in fourth.customCommands] == [first_id]


def test_custom_commands_do_not_shadow_the_built_in_navigation(
    qapp, data_dir: Path
) -> None:
    controller = controller_for(data_dir)
    controller.presentManualRow(controller.workspace.bibleRowForReference("John 3:16"))
    assert controller.asr.addCustomCommand("next chapter", "next_verse") is False
    assert controller.asr.addCustomCommand("next verse", "next_verse") is False
    assert controller.asr.addCustomCommand("give me NIV", "next_slide") is False
    assert "translation command" in controller.asr.customCommandError
    controller.asr._handle_raw(raw("final", "next verse", segment=1))
    assert controller.presentation.reference == "John 3:17"
    assert controller.asr.customCommands == []
