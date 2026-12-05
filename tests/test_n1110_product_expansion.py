"""N-1.11.0 product expansion acceptance tests.

The tests cover the state boundaries that can be verified without a human
microphone: Bible stages, translation identity, explicit voice commands,
feedback destination safety and the scrolling alert's shared presentation
state. QML interaction is exercised for the visible display-mode control.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt, QUrl
from PySide6.QtQuick import QQuickView
from PySide6.QtTest import QTest

from vsl.application import feedback
from vsl.application.app import AppController
from vsl.asr.translation_commands import parse_command
from vsl.retrieval import translations
from vsl.retrieval.corpus import corpus

ROOT = Path(__file__).resolve().parents[1]
QML = ROOT / "qml"


def _controller(data_dir: Path) -> AppController:
    return AppController(ROOT, data_dir, open_outputs=False)


def _walk(item):
    if item is None:
        return
    yield item
    for child in item.childItems():
        if child is not None:
            yield from _walk(child)


def _find(view: QQuickView, name: str):
    for item in _walk(view.contentItem()):
        if item.objectName() == name:
            return item
    return None


def _click(view: QQuickView, item) -> None:
    assert item is not None
    scene = item.mapToScene(QPointF(item.width() / 2, item.height() / 2))
    QTest.mouseClick(view, Qt.LeftButton, Qt.NoModifier,
                     QPoint(round(scene.x()), round(scene.y())))
    QTest.qWait(220)


# ------------------------------------------------------------------ browser


def test_bible_browser_has_explicit_book_chapter_verse_stages(qapp, data_dir: Path):
    workspace = _controller(data_dir).workspace
    workspace.openBibleBrowser()
    assert workspace.bibleStage == "books"

    assert workspace.selectBibleBook("Psalms") is True
    assert workspace.bibleStage == "chapters"
    assert workspace.bibleChapters == list(range(1, 151))

    assert workspace.selectBibleChapter(119) is True
    assert workspace.bibleStage == "verses"
    assert workspace.bibleVerses[0]["reference"] == "Psalms 119:1"
    assert workspace.bibleVerses[-1]["reference"] == "Psalms 119:176"
    assert workspace.bibleSelectedId == ""
    assert workspace.bibleBack() is True
    assert workspace.bibleStage == "chapters"
    assert workspace.bibleBack() is True
    assert workspace.bibleStage == "books"


def test_verse_selection_is_exact_and_chapter_only_is_not_presented(qapp, data_dir: Path):
    controller = _controller(data_dir)
    workspace = controller.workspace
    workspace.openBibleBrowser()
    workspace.selectBibleBook("John")
    workspace.selectBibleChapter(3)
    assert workspace.bibleSelectedId == ""
    assert controller.presentBibleVerse() is False

    assert workspace.previewBibleVerse("John.3.16") is True
    assert workspace.biblePreview["reference"] == "John 3:16"
    assert controller.presentBibleVerse() is True
    assert controller.presentation.reference == "John 3:16"


@pytest.mark.parametrize("book,chapter,verse_id,reference", [
    ("Genesis", 1, "Genesis.1.1", "Genesis 1:1"),
    ("Genesis", 1, "Genesis.1.31", "Genesis 1:31"),
    ("Psalms", 119, "Psalms.119.176", "Psalms 119:176"),
    ("John", 3, "John.3.16", "John 3:16"),
    ("Revelation", 22, "Revelation.22.21", "Revelation 22:21"),
    ("Obadiah", 1, "Obadiah.1.21", "Obadiah 1:21"),
    ("Jude", 1, "Jude.1.25", "Jude 1:25"),
])
def test_boundary_verses_and_one_chapter_books(qapp, data_dir: Path, book: str,
                                               chapter: int, verse_id: str,
                                               reference: str):
    controller = _controller(data_dir)
    workspace = controller.workspace
    workspace.openBibleBrowser()
    assert workspace.selectBibleBook(book) is True
    assert workspace.selectBibleChapter(chapter) is True
    assert workspace.previewBibleVerse(verse_id) is True
    assert workspace.biblePreview["reference"] == reference
    assert controller.presentBibleVerse() is True
    assert controller.presentation.reference == reference
    assert controller.presentation.text == workspace.biblePreview["text"]


# --------------------------------------------------------------- translations


def test_two_public_domain_translations_are_available():
    ids = {row["id"] for row in translations.catalog()}
    assert "kjv" in ids
    assert "asv" in ids
    assert corpus("asv").verse("John", 3, 16).text != corpus("kjv").verse("John", 3, 16).text
    rows = {row["id"]: row for row in translations.catalog()}
    assert rows["kjv"]["licence"] == "Public domain"
    assert "Public domain" in rows["asv"]["licence"]
    # N-1.14.2 recovered the English editions into the prototype; V1.0.1
    # publishes them under the publisher authorization recorded in
    # docs/V1_0_1_PUBLICATION_AUTHORIZATION.md.
    assert rows["niv"]["status"] == "installed"
    assert rows["niv"]["rights_status"] == "publisher-authorized-distribution"


def test_switching_translation_preserves_book_chapter_and_verse(qapp, data_dir: Path):
    controller = _controller(data_dir)
    workspace = controller.workspace
    workspace.openBibleBrowser()
    workspace.selectBibleBook("John")
    workspace.selectBibleChapter(3)
    workspace.previewBibleVerse("John.3.16")

    assert controller.setBibleTranslation("asv") is True
    assert workspace.bibleTranslation == "ASV"
    assert workspace.biblePreview["reference"] == "John 3:16"
    assert workspace.biblePreview["translation"] == "ASV"
    assert workspace.biblePreview["text"] == corpus("asv").verse("John", 3, 16).text

    # ASV omits Matthew 17:21; a reference absent from the selected translation
    # must not silently show KJV text or a neighbouring verse.
    assert workspace.bibleRowForReference("Matthew 17:21") == {}


def test_translation_switch_invalidates_previous_retrieval_rows(qapp, data_dir: Path):
    controller = _controller(data_dir)
    workspace = controller.workspace
    assert workspace.runRetrieval("John chapter 3 verse 16") is True
    assert workspace.retrievalRows
    assert controller.setBibleTranslation("asv") is True
    assert workspace.retrievalRows == []
    assert workspace.bibleTranslation == "ASV"


def test_invalid_translation_file_is_rejected_before_activation(tmp_path: Path):
    broken = tmp_path / "bad.json"
    broken.write_text('{"books": ["Genesis"], "verses": []}', encoding="utf-8")
    result = translations.install_file(broken, tmp_path / "installed")
    assert result["ok"] is False
    assert not (tmp_path / "installed" / "bad.json").exists()


# ------------------------------------------------------------- voice commands


@pytest.mark.parametrize("text", [
    "Switch to ASV",
    "switch to NIV",
    "Give me the Yoruba version",
    "Please change the translation to ASV.",
    "Use KJV",
])
def test_explicit_translation_commands_resolve(text: str):
    assert parse_command(text, ["kjv", "asv"]) is not None


@pytest.mark.parametrize("text", [
    "The NIV translation says God so loved the world",
    "Some people prefer the King James Version",
    "In Yoruba culture",
    "The Igbo people",
    "The ASV is a good translation",
    "John chapter 3 verse 16",
])
def test_ordinary_sermon_speech_never_switches_translation(text: str):
    assert parse_command(text, ["kjv", "asv"]) is None


def test_voice_command_preserves_current_reference_and_uses_shared_state(
        qapp, data_dir: Path):
    controller = _controller(data_dir)
    row = controller.workspace.bibleRowForReference("John 3:16")
    assert controller.presentManualRow(row) is True
    command = parse_command("Switch to ASV", ["kjv", "asv"])
    assert command is not None
    assert controller._on_translation_command(command.as_dict()) is True
    assert controller.workspace.bibleTranslation == "ASV"
    assert controller.presentation.reference == "John 3:16"
    assert controller.presentation.translation == "ASV"
    assert controller.presentation.text == corpus("asv").verse("John", 3, 16).text


# -------------------------------------------------------------------- feedback


def test_feedback_repository_rejects_fabricated_or_non_github_destinations():
    assert feedback.repository_from("") == ""
    assert feedback.repository_from("not a repo") == ""
    assert feedback.repository_from("https://example.com/owner/repo") == ""
    assert feedback.repository_from("https://github.com/owner/repo") == "owner/repo"
    assert feedback.issue_url("", "bug", "Title", "Body") == ""


def test_feedback_issue_url_contains_only_reviewed_fields():
    url = feedback.issue_url("owner/repo", "bug", "Crash", "Steps")
    assert url.startswith("https://github.com/owner/repo/issues/new?")
    assert "Crash" in url and "Steps" in url
    assert "transcript" not in url.casefold()
    assert "api_key" not in url.casefold()


def test_unconfigured_feedback_never_opens_a_destination(
        qapp, data_dir: Path, monkeypatch):
    monkeypatch.delenv("VSL_GITHUB_REPOSITORY", raising=False)
    opened = []
    monkeypatch.setattr("vsl.application.app.desktop.open_external",
                        lambda url: opened.append(url) or True)
    controller = _controller(data_dir)
    assert controller.feedbackConfigured is False
    assert controller.openFeedback("bug", "Title", "Body", False) is False
    assert opened == []


def test_configured_feedback_opens_prefilled_issue_without_claiming_submission(
        qapp, data_dir: Path, monkeypatch):
    monkeypatch.setenv("VSL_GITHUB_REPOSITORY", "owner/repo")
    opened = []
    monkeypatch.setattr("vsl.application.app.desktop.open_external",
                        lambda url: opened.append(url) or True)
    controller = _controller(data_dir)
    assert controller.feedbackConfigured is True
    assert controller.openFeedback("feature", "Idea", "Please add this", True) is True
    assert len(opened) == 1 and opened[0].startswith("https://github.com/owner/repo/issues/new?")
    assert "has not been submitted" in controller.message


# ---------------------------------------------------------------------- alerts


def test_alert_shares_presentation_state_and_never_changes_the_verse(
        qapp, data_dir: Path):
    controller = _controller(data_dir)
    presentation = controller.presentation
    controller.presentManualRow(controller.workspace.bibleRowForReference("John 3:16"))
    reference = presentation.reference
    text = presentation.text
    assert presentation.configureAlert("Welcome — service begins in five minutes",
                                       90, 44, "#E11D2F", "#FFFFFF") is True
    assert presentation.startAlert() is True
    assert presentation.alertActive is True
    assert presentation.alertText.startswith("Welcome")
    assert (presentation.reference, presentation.text) == (reference, text)
    presentation.pauseAlert()
    assert presentation.alertPaused is True
    presentation.stopAlert()
    assert presentation.alertActive is False
    assert presentation.alertText != ""
    presentation.clearAlert()
    assert presentation.alertText == ""


def test_alert_reaches_the_shared_output_canvas(qapp, data_dir: Path):
    controller = _controller(data_dir)
    controller._output.activate("direct")
    QTest.qWait(350)
    view = controller.outputs.view("presentation")
    assert view is not None
    controller.presentManualRow(controller.workspace.bibleRowForReference("John 3:16"))
    QTest.qWait(250)
    before = view.grabWindow()
    controller.presentation.configureAlert("Service begins soon", 90, 44,
                                           "#E11D2F", "#FFFFFF")
    assert controller.presentation.startAlert() is True
    QTest.qWait(350)
    during = view.grabWindow()
    assert not before.isNull() and not during.isNull()
    assert before != during
    controller.presentation.stopAlert()
    QTest.qWait(300)
    after = view.grabWindow()
    assert after != during
    controller._output.shutdown()


# ----------------------------------------------------------------- QML control


def test_real_qml_display_mode_button_changes_shared_state(qapp, data_dir: Path):
    controller = _controller(data_dir)
    view = QQuickView()
    view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    view.rootContext().setContextProperty("App", controller)
    view.rootContext().setContextProperty("Design", controller.design)
    view.setSource(QUrl.fromLocalFile(str(QML / "Main.qml")))
    assert view.status() == QQuickView.Status.Ready, [e.toString() for e in view.errors()]
    view.resize(1440, 900)
    view.show()
    QTest.qWait(350)
    try:
        assert controller.ui.displayMode == "auto"
        _click(view, _find(view, "verseDisplayModeButton"))
        assert controller.ui.displayMode == "manual"
        _click(view, _find(view, "verseDisplayModeButton"))
        assert controller.ui.displayMode == "auto"
    finally:
        view.close()
        view.deleteLater()


def test_real_qml_bible_verse_grid_uses_three_stages(qapp, data_dir: Path):
    controller = _controller(data_dir)
    view = QQuickView()
    view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    view.rootContext().setContextProperty("App", controller)
    view.rootContext().setContextProperty("Design", controller.design)
    view.setSource(QUrl.fromLocalFile(str(QML / "Main.qml")))
    assert view.status() == QQuickView.Status.Ready, [e.toString() for e in view.errors()]
    view.resize(1440, 900)
    view.show()
    QTest.qWait(350)
    try:
        _click(view, _find(view, "bibleBookButton"))
        assert controller.workspace.bibleStage == "books"
        _click(view, _find(view, "bibleBook_Genesis"))
        assert controller.workspace.bibleStage == "chapters"
        _click(view, _find(view, "bibleChapter_1"))
        assert controller.workspace.bibleStage == "verses"
        assert _find(view, "bibleVerseGrid") is not None
        _click(view, _find(view, "bibleVerse_Genesis.1.31"))
        assert controller.workspace.biblePreview["reference"] == "Genesis 1:31"
        _click(view, _find(view, "bibleBackButton"))
        assert controller.workspace.bibleStage == "chapters"
        assert controller.workspace.bibleBook == "Genesis"
    finally:
        view.close()
        view.deleteLater()


def test_real_qml_meter_uses_measured_level_and_speech_state(qapp, data_dir: Path):
    controller = _controller(data_dir)
    view = QQuickView()
    view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    view.rootContext().setContextProperty("App", controller)
    view.rootContext().setContextProperty("Design", controller.design)
    view.setSource(QUrl.fromLocalFile(str(QML / "Main.qml")))
    assert view.status() == QQuickView.Status.Ready, [e.toString() for e in view.errors()]
    view.resize(1440, 900)
    view.show()
    QTest.qWait(350)
    try:
        controller.asr._apply_state("listening", "test")
        controller.asr._apply_level(0.65)
        controller.asr._apply_vad({"kind": "speech_start"})
        QTest.qWait(220)
        # The VSL meter now lives in the Live transcript header, not in
        # a bar under it.
        meter = _find(view, "transcriptAudioMeter")
        assert meter is not None and meter.width() > 0
        assert meter.property("listening") is True
        assert abs(meter.property("level") - 0.65) < 0.001
        # Six bars, level 0.65 -> ceil(0.65 * 6) = 4 filled, bottom aligned.
        assert meter.property("filled") == 4
        assert _find(view, "asrLevelMeter") is None
        assert abs(controller.asr.level - 0.65) < 0.001
        assert controller.asr.speechActive is True
    finally:
        view.close()
        view.deleteLater()


def test_device_switch_is_refused_while_the_one_capture_stream_is_listening(
        qapp, data_dir: Path):
    controller = _controller(data_dir)
    controller.asr._apply_state("listening", "test")
    before = controller.asr.microphoneIndex
    assert controller.asr.selectMicrophone(999) is False
    assert controller.asr.microphoneIndex == before
    controller.asr._apply_state("idle", "") 
