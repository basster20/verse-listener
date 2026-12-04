"""Regression coverage for the N-1.12.7 Scripture and Alerts repairs.

These tests deliberately exercise the paths an operator uses:

* the shipped Yoruba/Igbo corpora and the one corpus lookup;
* the workspace's authoritative translation switch;
* the real QML Select signal and the real Alert colour fields;
* the shared BroadcastCanvas frame, sampled from its pixels.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from PySide6.QtCore import Q_ARG, QMetaObject, QPoint, QUrl, Qt
from PySide6.QtGui import QColor
from PySide6.QtQuick import QQuickItem, QQuickView
from PySide6.QtTest import QTest

from vsl.application.app import AppController
from vsl.application.workspace import WorkspaceState
from vsl.presentation.state import PresentationService
from vsl.retrieval.corpus import corpus

ROOT = Path(__file__).resolve().parents[1]
QML = ROOT / "qml"


@pytest.fixture()
def controller(qapp, data_dir: Path):
    instance = AppController(ROOT, data_dir, open_outputs=False)
    yield instance
    instance._themes.flush()


def find(root: QQuickItem, name: str):
    return root.findChild(QQuickItem, name)


def qml_view(controller, source: str = "Main.qml") -> QQuickView:
    view = QQuickView()
    view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    view.rootContext().setContextProperty("App", controller)
    view.rootContext().setContextProperty("Design", controller.design)
    view.setSource(QUrl.fromLocalFile(str(QML / source)))
    assert view.status() == QQuickView.Status.Ready, [e.toString() for e in view.errors()]
    view.resize(1440, 900)
    view.show()
    QTest.qWait(300)
    return view


def emit_colour(field, value: str) -> None:
    assert QMetaObject.invokeMethod(
        field, "picked", Qt.DirectConnection, Q_ARG(QColor, QColor(value))
    )


def colour(item, prop: str = "color") -> str:
    return QColor(item.property(prop)).name().upper()


# --------------------------------------------------------------- Scripture data


def test_installed_corpora_are_complete_and_keep_unicode(qapp) -> None:
    expected = {"yoruba": 31_087, "igbo": 31_103}
    for translation, count in expected.items():
        store = corpus(translation)
        report = store.report()
        assert report["books"] == 66
        assert report["chapters"] == 1_189
        assert report["verses"] == count
        assert report["duplicate_ids"] == 0
        assert report["empty_verses"] == 0
        assert all("\\" not in record.text for record in store.records)
        assert all("\ufffd" not in record.text for record in store.records)

    # The exact records that used to stop after their first USFM line.
    yoruba_genesis = corpus("yoruba").verse("Genesis", 3, 15)
    igbo_genesis = corpus("igbo").verse("Genesis", 3, 15)
    assert yoruba_genesis is not None and igbo_genesis is not None
    assert yoruba_genesis.text.endswith(".”")
    assert "irú-ọmọ obìnrin náà" in yoruba_genesis.text
    assert igbo_genesis.text.endswith(".”")
    assert "mkpụrụ ya ga-etipịa gị isi" in igbo_genesis.text
    # Tone marks, underdots and the Igbo dotted vowels are intact.
    assert "ọ̀" in yoruba_genesis.text and "ẹ̀" in yoruba_genesis.text
    assert "ị" in igbo_genesis.text and "ụ" in igbo_genesis.text


def test_three_examples_per_language_match_corpus_lookup_exactly(qapp, controller) -> None:
    samples = [
        ("yoruba", "Genesis", 3, 15),
        ("yoruba", "Esther", 8, 9),
        ("yoruba", "2 Chronicles", 28, 15),
        ("igbo", "Genesis", 3, 15),
        ("igbo", "Esther", 8, 9),
        ("igbo", "2 Kings", 16, 15),
    ]
    for translation, book, chapter, verse in samples:
        record = corpus(translation).verse(book, chapter, verse)
        assert record is not None
        assert controller.setBibleTranslation(translation)
        row = controller.workspace.bibleRowForReference(record.reference)
        assert controller.presentManualRow(row) is True
        assert controller.presentation.reference == record.reference
        assert controller.presentation.text == record.text
        assert controller.presentation.text[-1] in ".!?…”’\"'"


# ------------------------------------------------------------ translation switch


def test_manual_switch_keeps_the_canonical_reference(qapp, controller) -> None:
    cases = [("Genesis", 1, 1), ("Psalms", 119, 105), ("Romans", 8, 28),
             ("John", 3, 16), ("Esther", 8, 9)]
    for book, chapter, verse in cases:
        row = controller.workspace.bibleRowForReference(f"{book} {chapter}:{verse}")
        assert row, (book, chapter, verse)
        controller.presentManualRow(row)
        reference = controller.presentation.reference
        kjv_text = controller.presentation.text
        kjv_translation = controller.presentation.translation

        for translation, marker in (("yoruba", "YORUBA"), ("igbo", "IGBO"), ("kjv", "KJV")):
            assert controller.setBibleTranslation(translation) is True
            assert controller.presentation.reference == reference
            assert controller.presentation.translation == marker
            if translation == "kjv":
                assert controller.presentation.text == kjv_text
                assert controller.presentation.translation == kjv_translation
            else:
                assert controller.presentation.text
                assert controller.presentation.text != kjv_text


def test_real_qml_dropdown_signal_reaches_the_presented_text(qapp, controller) -> None:
    view = qml_view(controller)
    controller.workspace.openBibleBrowser()
    controller.workspace.selectBibleBook("John")
    controller.workspace.selectBibleChapter(3)
    controller.workspace.previewBibleVerse("John.3.16")
    assert controller.presentBibleVerse() is True
    QTest.qWait(250)

    select = find(view.rootObject(), "bibleTranslationSelect")
    assert select is not None
    assert select.property("value") == "kjv"
    option_values = [row["value"] for row in select.property("options")]
    assert {"kjv", "yoruba", "igbo"}.issubset(set(option_values))

    # The exact signal the option delegate emits. The live probe additionally
    # clicks the popup option; this test keeps the signal-to-service contract.
    QMetaObject.invokeMethod(select, "selected", Qt.DirectConnection, Q_ARG("QVariant", "yoruba"))
    QTest.qWait(250)
    assert controller.workspace.bibleTranslation == "YORUBA"
    assert controller.presentation.reference == "John 3:16"
    assert controller.presentation.translation == "YORUBA"
    assert select.property("value") == "yoruba"

    QMetaObject.invokeMethod(select, "selected", Qt.DirectConnection, Q_ARG("QVariant", "igbo"))
    QTest.qWait(250)
    assert controller.presentation.translation == "IGBO"
    assert controller.presentation.reference == "John 3:16"

    QMetaObject.invokeMethod(select, "selected", Qt.DirectConnection, Q_ARG("QVariant", "kjv"))
    QTest.qWait(250)
    assert controller.presentation.translation == "KJV"
    assert controller.presentation.reference == "John 3:16"


def test_translation_preference_is_a_stable_id_and_restores(qapp, data_dir: Path) -> None:
    first = WorkspaceState(preference_path=data_dir / "workspace.json")
    assert first.setBibleTranslation("yoruba") is True
    second = WorkspaceState(preference_path=data_dir / "workspace.json")
    assert second.bibleTranslation == "YORUBA"
    assert "yoruba" in [row["value"] for row in second.bibleTranslationOptions]
    # An unknown saved edition falls back safely instead of breaking startup.
    (data_dir / "workspace.json").write_text('{"translation":"removed-edition"}', encoding="utf-8")
    third = WorkspaceState(preference_path=data_dir / "workspace.json")
    assert third.bibleTranslation in {"KJV", "ASV", "YORUBA", "IGBO", "HAUSA"}


# --------------------------------------------------------------------- alerts UI


def test_alert_preview_and_active_snapshot_use_independent_colours(qapp, controller) -> None:
    view = qml_view(controller)
    controller.ui.openOverlay("alerts")
    QTest.qWait(350)

    editor = find(view.rootObject(), "alertEditor")
    background = find(view.rootObject(), "alertBackgroundField")
    text_colour = find(view.rootObject(), "alertTextColorField")
    preview = find(view.rootObject(), "alertPreviewTicker")
    send = find(view.rootObject(), "alertStart")
    assert all(item is not None for item in (editor, background, text_colour, preview, send))
    editor.setProperty("text", "Welcome to church - service begins in five minutes")
    QTest.qWait(120)

    for value in ("#123456", "#000000", "#FFFFFF", "#7A1F95"):
        emit_colour(background, value)
        QTest.qWait(100)
        assert controller.presentation.alertBackground == value
        assert colour(background, "value") == value
        assert colour(preview, "background") == value
        # Choosing a background never changes the text colour.
        assert controller.presentation.alertTextColor == "#FFFFFF"

    emit_colour(text_colour, "#000000")
    QTest.qWait(100)
    assert controller.presentation.alertTextColor == "#000000"
    assert colour(preview, "textColor") == "#000000"
    assert colour(preview, "background") == "#7A1F95"

    # Send snapshots the draft and puts the same configuration on air.
    emit_colour(background, "#E11D2F")
    QTest.qWait(100)
    QMetaObject.invokeMethod(send, "clicked", Qt.DirectConnection)
    QTest.qWait(250)
    assert controller.presentation.alertActive is True
    assert controller.presentation.activeAlertBackground == "#E11D2F"
    assert controller.presentation.activeAlertTextColor == "#000000"
    assert controller.presentation.activeAlertText.startswith("Welcome")

    # A later draft colour changes the preview only; the live snapshot stays.
    emit_colour(background, "#00FF00")
    QTest.qWait(150)
    assert controller.presentation.alertBackground == "#00FF00"
    assert controller.presentation.activeAlertBackground == "#E11D2F"
    assert controller.presentation.alertLiveDiffers is True
    assert colour(preview, "background") == "#00FF00"

    # Sending again is the explicit apply action.
    QMetaObject.invokeMethod(send, "clicked", Qt.DirectConnection)
    QTest.qWait(200)
    assert controller.presentation.activeAlertBackground == "#00FF00"
    assert controller.presentation.alertLiveDiffers is False


def test_invalid_alert_colour_does_not_replace_a_working_value(qapp, controller) -> None:
    controller.presentation.setAlertBackground("#123456")
    assert controller.presentation.setAlertBackground("not-a-colour") is None
    assert controller.presentation.setAlertBackground("+12345") is None
    assert controller.presentation.setAlertBackground("#12 456") is None
    assert controller.presentation.alertBackground == "#123456"
    assert controller.presentation.configureAlert(
        "Message", 80, 40, "javascript:alert(1)", "#FFFFFF") is False
    assert controller.presentation.alertBackground == "#123456"


def test_output_frame_uses_the_selected_alert_colours(qapp, controller) -> None:
    controller.presentManualRow(controller.workspace.bibleRowForReference("John 3:16"))
    QTest.qWait(200)

    cases = [("#E11D2F", "#FFFFFF"), ("#123456", "#FFFFFF"),
             ("#000000", "#FFFFFF"), ("#FFFFFF", "#000000")]
    for background, text_colour in cases:
        assert controller.presentation.configureAlert(
            "The Lord is my shepherd", 80, 40, background, text_colour, True) is True
        assert controller.presentation.startAlert() is True
        QTest.qWait(260)
        image = controller._broadcast_renderer.grab_image()
        assert image is not None
        # Sample the band away from the moving glyphs.
        assert image.pixelColor(20, image.height() - 10).name().upper() == background
        assert controller.presentation.activeAlertTextColor == text_colour
        controller.presentation.stopAlert()
        QTest.qWait(120)


def test_alert_lifecycle_and_close_do_not_destroy_the_underlying_verse(qapp, controller) -> None:
    view = qml_view(controller)
    controller.presentManualRow(controller.workspace.bibleRowForReference("John 3:16"))
    reference = controller.presentation.reference
    text = controller.presentation.text
    controller.ui.openOverlay("alerts")
    QTest.qWait(300)
    editor = find(view.rootObject(), "alertEditor")
    editor.setProperty("text", "Service begins soon")
    QMetaObject.invokeMethod(find(view.rootObject(), "alertStart"), "clicked", Qt.DirectConnection)
    QTest.qWait(200)
    assert controller.presentation.alertActive is True
    assert (controller.presentation.reference, controller.presentation.text) == (reference, text)

    QMetaObject.invokeMethod(find(view.rootObject(), "alertPause"), "clicked", Qt.DirectConnection)
    QTest.qWait(100)
    assert controller.presentation.alertPaused is True
    QMetaObject.invokeMethod(find(view.rootObject(), "alertPause"), "clicked", Qt.DirectConnection)
    QTest.qWait(100)
    assert controller.presentation.alertPaused is False

    # Closing the composer leaves the active alert on air, as expected;
    # it is not a stop button.
    QMetaObject.invokeMethod(find(view.rootObject(), "alertClose"), "clicked", Qt.DirectConnection)
    QTest.qWait(100)
    assert controller.ui.overlay == ""
    assert controller.presentation.alertActive is True
    assert (controller.presentation.reference, controller.presentation.text) == (reference, text)

    controller.ui.openOverlay("alerts")
    QTest.qWait(250)
    QMetaObject.invokeMethod(find(view.rootObject(), "alertStop"), "clicked", Qt.DirectConnection)
    QTest.qWait(100)
    assert controller.presentation.alertActive is False
    assert (controller.presentation.reference, controller.presentation.text) == (reference, text)
    QMetaObject.invokeMethod(find(view.rootObject(), "alertClear"), "clicked", Qt.DirectConnection)
    QTest.qWait(100)
    assert controller.presentation.alertText == ""
    assert (controller.presentation.reference, controller.presentation.text) == (reference, text)


def test_pause_is_unavailable_for_a_static_alert(qapp, controller) -> None:
    assert controller.presentation.configureAlert(
        "Static", 80, 40, "#E11D2F", "#FFFFFF", False) is True
    assert controller.presentation.startAlert() is True
    controller.presentation.pauseAlert()
    assert controller.presentation.alertPaused is False


def test_alerts_composer_fits_the_supported_window_sizes(qapp, controller) -> None:
    view = qml_view(controller)
    controller.ui.openOverlay("alerts")
    QTest.qWait(300)
    editor = find(view.rootObject(), "alertEditor")
    editor.setProperty("text", "Layout probe")
    QTest.qWait(100)
    for width, height in ((1897, 985), (1920, 1080), (1600, 900), (1366, 768)):
        view.resize(width, height)
        QTest.qWait(220)
        for name in ("alertEditor", "alertPreviewTicker", "alertBackgroundField",
                     "alertTextColorField", "alertStart", "alertStop", "alertClose"):
            item = find(view.rootObject(), name)
            assert item is not None, name
            assert item.isVisible(), (name, width, height)
            point = item.mapToScene(QPoint(int(item.width() / 2), int(item.height() / 2))).toPoint()
            assert 0 <= point.x() <= width, (name, point, width, height)
            assert 0 <= point.y() <= height, (name, point, width, height)
            assert item.width() > 0 and item.height() > 0, (name, width, height)


def test_alert_style_preferences_persist_without_the_message(data_dir: Path) -> None:
    first = PresentationService(preference_path=data_dir / "alert-preferences.json")
    assert first.configureAlert("Correction", 80, 44, "#112233", "#abcdef", False) is True
    assert first.startAlert() is True
    second = PresentationService(preference_path=data_dir / "alert-preferences.json")
    assert second.alertBackground == "#112233"
    assert second.alertTextColor == "#ABCDEF"
    assert second.alertActive is False
    assert second.alertText == ""
    assert second.activeAlertText == ""
