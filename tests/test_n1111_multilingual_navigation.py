"""N-1.11.1 acceptance: multilingual translations, voice navigation, reading follow.

The corpus, ASR command boundary and presentation state are the production
objects. Imported fixtures are copies of the public-domain ASV corpus with new
metadata, so validation and switching are exercised without inventing Bible
text or downloading a copyrighted edition.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt, QUrl
from PySide6.QtQuick import QQuickView
from PySide6.QtTest import QTest

from vsl.application.app import AppController
from vsl.asr.adapter import FINAL, PARTIAL
from vsl.asr.navigation_commands import parse_command as parse_navigation
from vsl.asr.service import AsrService
from vsl.asr.translation_commands import parse_command as parse_translation
from vsl.retrieval import translations
from vsl.retrieval.corpus import available_translations, corpus

ROOT = Path(__file__).resolve().parents[1]
QML = ROOT / "qml"


def _controller(data_dir: Path) -> AppController:
    return AppController(ROOT, data_dir, open_outputs=False)


def _raw(kind: str, text: str, *, segment: int = 1, sequence: int = 1,
         session: str = "session-a") -> dict:
    return {
        "type": kind,
        "text": text,
        "session_id": session,
        "segment_id": segment,
        "sequence": sequence,
        "language": "en-US",
        "timestamp": time.monotonic(),
    }


def _open(controller: AppController, book: str, chapter: int,
          verse_id: str = "") -> None:
    workspace = controller.workspace
    workspace.openBibleBrowser()
    assert workspace.selectBibleBook(book) is True
    assert workspace.selectBibleChapter(chapter) is True
    if verse_id:
        assert workspace.previewBibleVerse(verse_id) is True
        assert controller.presentBibleVerse() is True


def _payload(key: str, *, language: str = "English",
             licence: str = "Permission granted for this test",
             title: str = "Imported Test Version") -> dict:
    payload = json.loads((ROOT / "assets" / "bible" / "asv.json").read_text(encoding="utf-8"))
    payload.update({
        "id": key,
        "translation": key,
        "title": title,
        "language": language,
        "license": licence,
        "source": "unit test fixture derived from the public-domain ASV",
        "attribution": "Public-domain ASV test fixture",
    })
    return payload


def _write(tmp_path: Path, payload: dict, name: str = "corpus.json") -> Path:
    path = tmp_path / name
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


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


# --------------------------------------------------------------- catalogue


def test_required_translations_and_languages_are_accounted_for():
    rows = {row["id"]: row for row in translations.catalog()}
    assert set(rows) >= {"kjv", "asv", "web", "nkjv", "niv", "nlt", "esv", "nasb",
                         "yoruba", "igbo", "hausa"}
    assert rows["kjv"]["status"] == "installed"
    assert rows["asv"]["status"] == "installed"
    assert rows["web"]["status"] == "importable"
    # Recovered into the prototype in N-1.14.2 and published in V1.0.1 under
    # the recorded publisher authorization.
    assert rows["niv"]["status"] == "installed"
    assert rows["niv"]["rights_status"] == "publisher-authorized-distribution"
    assert rows["yoruba"]["language"] == "Yoruba"
    assert rows["igbo"]["language"] == "Igbo"
    assert rows["hausa"]["language"] == "Hausa"
    assert rows["niv"]["licence"]
    assert rows["yoruba"]["licence"]


def test_unavailable_translation_is_explained_without_switching(qapp, data_dir: Path):
    controller = _controller(data_dir)
    _open(controller, "John", 3, "John.3.16")
    before = controller.presentation.reference
    # NIV is bundled since N-1.14.2; the catalogue-only WEB corpus is still not
    # installed, so it exercises the unavailable path.
    assert "web" not in available_translations()
    assert controller.setBibleTranslation("web") is False
    assert controller.workspace.bibleTranslation == "KJV"
    assert controller.presentation.reference == before
    assert "not installed" in controller.message.casefold()


# ------------------------------------------------------------------ imports


def test_imported_translation_has_metadata_language_and_exact_lookup(
        qapp, data_dir: Path, tmp_path: Path):
    installed = tmp_path / "installed"
    source = _write(tmp_path, _payload(
        "ytest-yor", language="Yoruba", title="Yoruba Test Edition"))
    result = translations.install_file(source, installed)
    assert result["ok"] is True, result.get("error")
    assert result["metadata"]["language"] == "Yoruba"
    sidecar = json.loads((installed / "ytest-yor.meta.json").read_text(encoding="utf-8"))
    assert sidecar["language"] == "Yoruba"
    assert sidecar["validation"]["missing_verses"] >= 0

    controller = _controller(data_dir)
    controller.workspace.refreshTranslations()
    option = next(row for row in controller.workspace.bibleTranslationOptions
                  if row["value"] == "ytest-yor")
    assert option["language"] == "Yoruba"
    assert controller.setBibleTranslation("ytest-yor") is True
    row = controller.workspace.bibleRowForReference("John 3:16")
    assert row["reference"] == "John 3:16"
    assert row["translation"] == "YTEST-YOR"
    assert row["text"] == corpus("asv").verse("John", 3, 16).text


def test_missing_verse_is_reported_and_never_substituted(
        qapp, data_dir: Path, tmp_path: Path):
    payload = _payload("ytest-gap")
    payload["verses"] = [row for row in payload["verses"]
                         if row[:3] != ["Genesis", 1, 5]]
    source = _write(tmp_path, payload)
    result = translations.install_file(source, tmp_path / "installed")
    assert result["ok"] is True, result.get("error")
    assert result["validation"]["missing_verses"] >= 1
    assert "Genesis 1:5" in result["validation"]["missing_samples"]

    controller = _controller(data_dir)
    controller.workspace.refreshTranslations()
    assert controller.setBibleTranslation("ytest-gap") is True
    assert controller.workspace.bibleRowForReference("Genesis 1:5") == {}
    _open(controller, "Genesis", 1, "Genesis.1.2")
    before = controller.presentation.reference
    assert controller.setBibleTranslation("asv") is True
    assert controller.presentation.reference == before


def test_duplicate_reference_is_rejected_before_activation(tmp_path: Path):
    payload = _payload("ytest-dup")
    payload["verses"].append(list(payload["verses"][0]))
    result = translations.install_file(_write(tmp_path, payload), tmp_path / "installed")
    assert result["ok"] is False
    assert "duplicate" in result["error"].casefold()
    assert not (tmp_path / "installed" / "ytest-dup.json").exists()


def test_damaged_encoding_and_unknown_books_are_rejected(tmp_path: Path):
    damaged = _payload("ytest-encoding")
    damaged["verses"][0][3] = "In the beginning \ufffd"
    result = translations.install_file(_write(tmp_path, damaged, "damaged.json"),
                                       tmp_path / "installed")
    assert result["ok"] is False and "encoding" in result["error"].casefold()

    unknown = _payload("ytest-book")
    unknown["books"].append("Not A Bible Book")
    result = translations.install_file(_write(tmp_path, unknown, "unknown.json"),
                                       tmp_path / "installed")
    assert result["ok"] is False and "unknown book" in result["error"].casefold()


def test_import_requires_metadata(tmp_path: Path):
    payload = _payload("ytest-meta")
    payload.pop("language")
    result = translations.install_file(_write(tmp_path, payload), tmp_path / "installed")
    assert result["ok"] is False
    assert "language" in result["error"]


def test_translation_choice_persists_across_restarts(qapp, data_dir: Path):
    controller = _controller(data_dir)
    assert controller.setBibleTranslation("asv") is True
    assert (data_dir / "bible-preferences.json").is_file()
    restarted = _controller(data_dir)
    assert restarted.workspace.bibleTranslation == "ASV"


def test_removing_the_active_translation_falls_back_to_kjv(
        qapp, data_dir: Path, tmp_path: Path):
    installed = tmp_path / "installed"
    assert translations.install_file(_write(tmp_path, _payload("ytest-remove")),
                                     installed)["ok"] is True
    controller = _controller(data_dir)
    controller.workspace.refreshTranslations()
    assert controller.setBibleTranslation("ytest-remove") is True
    assert translations.remove_file("ytest-remove", installed)["ok"] is True
    controller.workspace.refreshTranslations()
    assert controller.workspace.bibleTranslation == "KJV"
    assert controller.setBibleTranslation("ytest-remove") is False


# ---------------------------------------------------------------- navigation


def test_next_verse_crosses_a_chapter_boundary(qapp, data_dir: Path):
    controller = _controller(data_dir)
    _open(controller, "John", 3, "John.3.36")
    assert controller._on_navigation_command(
        parse_navigation("Next verse").as_dict()) is True
    assert controller.presentation.reference == "John 4:1"
    assert controller.presentation.translation == "KJV"


def test_previous_verse_crosses_back_at_verse_one(qapp, data_dir: Path):
    controller = _controller(data_dir)
    _open(controller, "John", 4, "John.4.1")
    assert controller._on_navigation_command(
        parse_navigation("Previous verse").as_dict()) is True
    assert controller.presentation.reference == "John 3:36"


def test_next_verse_at_the_end_of_the_bible_is_reported_not_wrapped(
        qapp, data_dir: Path):
    controller = _controller(data_dir)
    _open(controller, "Revelation", 22, "Revelation.22.21")
    before = controller.presentation.reference
    assert controller.navigation.nextVerse() is False
    assert controller.presentation.reference == before
    assert "end of" in controller.navigation.statusText.casefold()


@pytest.mark.parametrize("book,chapter,verse_id,target", [
    ("John", 3, "John.3.16", "John 4:1"),
    ("Psalms", 23, "Psalms.23.6", "Psalms 24:1"),
    ("Genesis", 1, "Genesis.1.31", "Genesis 2:1"),
])
def test_next_chapter_starts_at_verse_one(qapp, data_dir: Path, book: str,
                                          chapter: int, verse_id: str, target: str):
    controller = _controller(data_dir)
    _open(controller, book, chapter, verse_id)
    assert controller.navigation.nextChapter() is True
    assert controller.presentation.reference == target
    assert target.endswith(":1")


def test_chapter_navigation_stays_inside_the_book(qapp, data_dir: Path):
    controller = _controller(data_dir)
    _open(controller, "Obadiah", 1, "Obadiah.1.1")
    before = controller.presentation.reference
    assert controller.navigation.nextChapter() is False
    assert controller.presentation.reference == before
    assert controller.navigation.previousChapter() is False
    assert controller.presentation.reference == before


def test_previous_chapter_starts_at_verse_one(qapp, data_dir: Path):
    controller = _controller(data_dir)
    _open(controller, "John", 4, "John.4.20")
    assert controller.navigation.previousChapter() is True
    assert controller.presentation.reference == "John 3:1"


def test_go_to_verse_validates_and_never_substitutes(qapp, data_dir: Path):
    controller = _controller(data_dir)
    _open(controller, "John", 3, "John.3.16")
    assert controller.navigation.goToVerse(12) is True
    assert controller.presentation.reference == "John 3:12"
    before = controller.presentation.reference
    assert controller.navigation.goToVerse(99) is False
    assert controller.presentation.reference == before
    assert "no verse 99" in controller.navigation.statusText


def test_go_back_restores_the_last_explicit_selection(qapp, data_dir: Path):
    controller = _controller(data_dir)
    _open(controller, "John", 3, "John.3.16")
    assert controller.navigation.nextVerse() is True
    assert controller.presentation.reference == "John 3:17"
    assert controller.navigation.goBack() is True
    assert controller.presentation.reference == "John 3:16"
    assert controller.navigation.goToChapter(4) is True
    assert controller.presentation.reference == "John 4:1"
    assert controller.navigation.goBack() is True
    assert controller.presentation.reference == "John 3:16"


@pytest.mark.parametrize("text,action,value", [
    ("Next verse.", "next_verse", None),
    ("Please go to the previous verse", "previous_verse", None),
    ("Go to verse 12", "go_to_verse", 12),
    ("Go to verse twelve", "go_to_verse", 12),
    ("Go to chapter 4", "go_to_chapter", 4),
    ("Next chapter", "next_chapter", None),
    ("Previous chapter", "previous_chapter", None),
    ("Go back to the last verse", "go_back", None),
    ("Start from verse 1", "go_to_verse", 1),
    ("Read the next verse", "next_verse", None),
    ("Continue reading", "continue_follow", None),
    ("Start reading follow", "start_follow", None),
    ("Pause reading", "pause_follow", None),
    ("Resume reading", "resume_follow", None),
    ("Stop reading", "stop_follow", None),
])
def test_navigation_grammar(text: str, action: str, value: int | None):
    command = parse_navigation(text)
    assert command is not None
    assert command.action == action
    assert command.value == value


@pytest.mark.parametrize("text", [
    "We are moving to the next chapter",
    "The next verse says that God is love",
    "Let us read the previous verse again",
    "Go back to the King James Version",
    "He said go to chapter four in his sermon",
    "Continue reading from the scroll",
])
def test_sermon_speech_does_not_trigger_navigation(text: str):
    assert parse_navigation(text) is None


# ------------------------------------------------------------ reading follow


def test_follow_advances_in_order_and_deduplicates_utterances(qapp, data_dir: Path):
    controller = _controller(data_dir)
    _open(controller, "John", 3, "John.3.16")
    navigation = controller.navigation
    assert navigation.startFollow() is True
    assert navigation.followState == "active"
    first = {"kind": "final", "final": True, "text": "For God so loved the world",
             "sessionId": "s", "utteranceId": "u1", "revision": 1, "sequence": 10}
    assert controller._on_follow_activity(first) is True
    assert controller.presentation.reference == "John 3:17"
    assert controller._on_follow_activity(first) is False
    stale = dict(first, revision=0, utteranceId="u0", text="For God so loved",
                 sequence=9)
    assert controller._on_follow_activity(stale) is False
    second = dict(first, utteranceId="u2", text="For God sent not his Son",
                  sequence=11)
    assert controller._on_follow_activity(second) is True
    assert controller.presentation.reference == "John 3:18"


def test_follow_crosses_chapters_and_stops_at_requested_end(qapp, data_dir: Path):
    controller = _controller(data_dir)
    _open(controller, "John", 3, "John.3.35")
    navigation = controller.navigation
    assert navigation.startFollow() is True
    assert controller._on_follow_activity({
        "kind": "final", "final": True,
        "text": corpus("kjv").verse("John", 3, 35).text,
        "sessionId": "s", "utteranceId": "u1", "revision": 1}) is True
    assert controller.presentation.reference == "John 3:36"
    assert controller._on_follow_activity({
        "kind": "final", "final": True,
        "text": corpus("kjv").verse("John", 3, 36).text,
        "sessionId": "s", "utteranceId": "u2", "revision": 1}) is True
    assert controller.presentation.reference == "John 4:1"


def test_follow_stops_at_a_requested_range_end(qapp, data_dir: Path):
    controller = _controller(data_dir)
    row = dict(controller.workspace.bibleRowForReference("John 3:16"))
    row.update({
        "reference": "John 3:16-18",
        "text": corpus("kjv").passage("John", 3, 16, 18),
        "translation": "KJV",
        "evidence": None,
    })
    assert controller.presentManualRow(row) is True
    assert controller.presentation.reference == "John 3:16-18"
    assert controller.navigation.startFollow() is True
    for index, (utterance, verse) in enumerate(
            (("u1", 16), ("u2", 17)), start=1):
        controller._on_follow_activity({
            "kind": "final", "final": True,
            "text": corpus("kjv").verse("John", 3, verse).text,
            "sessionId": "s", "utteranceId": utterance, "revision": 1,
            "sequence": index})
    assert controller.presentation.reference == "John 3:18"
    assert controller.navigation.followState == "stopped"
    assert "finished" in controller.navigation.statusText.casefold()


def test_follow_stops_at_end_of_book(qapp, data_dir: Path):
    controller = _controller(data_dir)
    _open(controller, "Revelation", 22, "Revelation.22.21")
    assert controller.navigation.startFollow() is True
    assert controller._on_follow_activity({
        "kind": "final", "final": True, "text": "The grace of our Lord",
        "sessionId": "s", "utteranceId": "u1", "revision": 1}) is False
    assert controller.navigation.followState == "stopped"
    assert controller.presentation.reference == "Revelation 22:21"


def test_follow_pause_resume_and_stop(qapp, data_dir: Path):
    controller = _controller(data_dir)
    _open(controller, "John", 3, "John.3.16")
    navigation = controller.navigation
    assert navigation.startFollow() is True
    assert navigation.pauseFollow() is True and navigation.followPaused is True
    assert controller._on_follow_activity({
        "kind": "final", "final": True, "text": "For God so loved the world",
        "sessionId": "s", "utteranceId": "u1", "revision": 1}) is False
    assert controller.presentation.reference == "John 3:16"
    assert navigation.resumeFollow() is True and navigation.followActive is True
    assert navigation.stopFollow() is True and navigation.followState == "stopped"


def test_manual_navigation_during_follow_moves_the_follow_position(qapp, data_dir: Path):
    controller = _controller(data_dir)
    _open(controller, "John", 3, "John.3.16")
    navigation = controller.navigation
    assert navigation.startFollow() is True
    assert navigation.goToVerse(20) is True
    assert controller.presentation.reference == "John 3:20"
    assert controller._on_follow_activity({
        "kind": "final", "final": True,
        "text": corpus("kjv").verse("John", 3, 20).text,
        "sessionId": "s", "utteranceId": "u9", "revision": 1}) is True
    assert controller.presentation.reference == "John 3:21"


def test_follow_does_not_accept_partial_or_noise_events(qapp, data_dir: Path):
    controller = _controller(data_dir)
    _open(controller, "John", 3, "John.3.16")
    assert controller.navigation.startFollow() is True
    assert controller._on_follow_activity({
        "kind": "partial", "final": False, "text": "For God so loved the world",
        "sessionId": "s", "utteranceId": "u1", "revision": 1}) is False
    assert controller._on_follow_activity({
        "kind": "final", "final": True, "text": "amen",
        "sessionId": "s", "utteranceId": "u2", "revision": 1}) is False
    assert controller.presentation.reference == "John 3:16"


def test_automatic_presentation_cannot_override_follow(qapp, data_dir: Path,
                                                       monkeypatch):
    controller = _controller(data_dir)
    _open(controller, "John", 3, "John.3.16")
    row = {
        "id": "auto-1", "kind": "retrieval", "autoEligible": True,
        "reference": "Romans 8:28", "text": "And we know that all things",
        "translation": "KJV", "requestId": 7,
    }
    monkeypatch.setattr(controller.workspace, "rowById", lambda _row_id: row)
    monkeypatch.setattr(controller.workspace, "canPresentAutomatically", lambda _row: True)
    monkeypatch.setattr(controller.workspace, "recordRow", lambda _row: None)
    controller.ui.setDisplayMode("auto")
    assert controller.navigation.startFollow() is True
    assert controller.presentAutomatic(row) is False
    assert controller.presentation.reference == "John 3:16"
    controller.navigation.pauseFollow()
    assert controller.presentAutomatic(row) is False
    controller.navigation.stopFollow()
    assert controller.presentAutomatic(row) is True
    assert controller.presentation.reference == "Romans 8:28"


# ------------------------------------------------------------- ASR boundary


def test_partial_transcript_cannot_navigate_and_final_runs_once(qapp, data_dir: Path):
    controller = _controller(data_dir)
    _open(controller, "John", 3, "John.3.16")
    handled: list[dict] = []
    service = AsrService(None, on_navigation_command=lambda command:
                         handled.append(command) or controller._on_navigation_command(command))
    service._handle_raw(_raw(PARTIAL, "Next verse", sequence=1))
    assert handled == []
    assert controller.presentation.reference == "John 3:16"
    service._handle_raw(_raw(PARTIAL, "Next verse", sequence=2))
    service._handle_raw(_raw(FINAL, "Next verse", sequence=3))
    assert len(handled) == 1
    assert controller.presentation.reference == "John 3:17"
    service._handle_raw(_raw(FINAL, "Next verse", sequence=4))
    assert len(handled) == 1
    assert controller.presentation.reference == "John 3:17"


def test_asr_follow_advances_on_final_only(qapp, data_dir: Path):
    controller = _controller(data_dir)
    _open(controller, "John", 3, "John.3.16")
    assert controller.navigation.startFollow() is True
    service = AsrService(None, on_follow_activity=controller._on_follow_activity)
    service._handle_raw(_raw(PARTIAL, "For God so loved the world", sequence=1))
    assert controller.presentation.reference == "John 3:16"
    service._handle_raw(_raw(FINAL, "For God so loved the world", sequence=2))
    assert controller.presentation.reference == "John 3:17"


def test_explicit_translation_commands_and_sermon_mentions():
    assert parse_translation("Switch to KJV", ["kjv", "asv"]) is not None
    assert parse_translation("Change translation to ASV", ["kjv", "asv"]) is not None
    assert parse_translation("Show me the Yoruba Bible", ["kjv", "yoruba"]) is not None
    assert parse_translation("Switch to Igbo", ["kjv", "igbo"]) is not None
    assert parse_translation("Use Hausa translation", ["kjv", "hausa"]) is not None
    assert parse_translation("Go back to King James", ["kjv", "asv"]) is not None
    assert parse_translation("The NIV says God so loved the world",
                             ["kjv", "asv"]) is None
    assert parse_translation("We read the Yoruba Bible last week",
                             ["kjv", "yoruba"]) is None


def test_translation_switch_reports_a_missing_verse_without_substitution(
        qapp, data_dir: Path):
    controller = _controller(data_dir)
    _open(controller, "Matthew", 17, "Matthew.17.21")
    before_text = controller.presentation.text
    command = parse_translation("Switch to ASV", ["kjv", "asv"])
    assert controller._on_translation_command(command.as_dict()) is True
    assert controller.workspace.bibleTranslation == "ASV"
    assert controller.presentation.reference == "Matthew 17:21"
    assert controller.presentation.text == before_text
    assert "not present" in controller.message.casefold()


def test_uninstalled_translation_command_preserves_presentation(qapp, data_dir: Path):
    controller = _controller(data_dir)
    _open(controller, "John", 3, "John.3.16")
    command = parse_translation("Switch to NIV", ["kjv", "asv"])
    assert command is not None and command.installed is False
    assert controller._on_translation_command(command.as_dict()) is True
    assert controller.workspace.bibleTranslation == "KJV"
    assert controller.presentation.reference == "John 3:16"
    assert "not installed" in controller.message.casefold()


# ---------------------------------------------------------------------- QML


def test_qml_bible_panel_shows_language_and_follow_controls(qapp, data_dir: Path):
    controller = _controller(data_dir)
    _open(controller, "John", 3, "John.3.16")
    view = QQuickView()
    view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    view.rootContext().setContextProperty("App", controller)
    view.rootContext().setContextProperty("Design", controller.design)
    view.setSource(QUrl.fromLocalFile(str(QML / "Main.qml")))
    assert view.status() == QQuickView.Status.Ready, [e.toString() for e in view.errors()]
    view.resize(1440, 900)
    view.show()
    QTest.qWait(250)
    status = _find(view, "readingFollowStatus")
    toggle = _find(view, "readingFollowToggle")
    assert status is not None and toggle is not None
    assert "English" in status.property("text")
    assert toggle.property("label") == "Follow"
    toggle.clicked.emit()
    QTest.qWait(220)
    assert controller.navigation.followState == "active"
    assert "active" in status.property("text").casefold()
    assert toggle.property("label") == "Pause"
    view.close()
