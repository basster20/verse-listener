"""N-1.11.0H focused acceptance: translation library, modes, navigation, slides."""

from __future__ import annotations

from pathlib import Path

import pytest

from vsl.application.app import AppController
from vsl.asr.navigation_commands import parse_command as parse_navigation
from vsl.asr.translation_commands import parse_command as parse_translation
from vsl.presentation.state import PresentationService
from vsl.retrieval import translations
from vsl.retrieval.corpus import corpus

ROOT = Path(__file__).resolve().parents[1]


def _controller(data_dir: Path) -> AppController:
    return AppController(ROOT, data_dir, open_outputs=False)


def _open(controller: AppController, book: str, chapter: int, verse_id: str) -> None:
    workspace = controller.workspace
    workspace.openBibleBrowser()
    assert workspace.selectBibleBook(book) is True
    assert workspace.selectBibleChapter(chapter) is True
    assert workspace.previewBibleVerse(verse_id) is True
    assert controller.presentBibleVerse() is True


def test_nigerian_editions_are_bundled_and_switch_keeps_the_reference(
        qapp, data_dir: Path):
    controller = _controller(data_dir)
    _open(controller, "John", 3, "John.3.16")
    reference = controller.presentation.reference
    english = controller.presentation.text
    assert controller.setBibleTranslation("yoruba") is True
    assert controller.presentation.reference == reference
    assert controller.presentation.translation == "YORUBA"
    assert controller.presentation.text != english
    yoruba = controller.presentation.text
    assert controller.setBibleTranslation("igbo") is True
    assert controller.presentation.reference == reference
    assert controller.presentation.text != yoruba
    restarted = _controller(data_dir)
    assert restarted.workspace.bibleTranslation == "IGBO"
    assert restarted.workspace.bibleRowForReference(reference)["text"] != yoruba


def test_language_names_resolve_without_technical_identifiers():
    assert translations.resolve_name("Yoruba") == "yoruba"
    assert translations.resolve_name("Yoruba Bible") == "yoruba"
    assert translations.resolve_name("OYCB") == "yoruba"
    assert translations.resolve_name("Igbo") == "igbo"
    assert translations.resolve_name("BIUO") == "igbo"
    assert translations.resolve_name("Hausa Bible") == "hausa"
    assert translations.resolve_name("BSRK") == "hausa"
    for phrase in ("Open the Yoruba version", "Show this verse in Yoruba",
                   "Give me the Igbo version", "Change to Hausa Bible"):
        command = parse_translation(phrase, ["kjv", "asv", "yoruba", "igbo", "hausa"])
        assert command is not None and command.installed is True
    assert parse_translation("We read the Yoruba Bible last week",
                             ["kjv", "yoruba"]) is None


def test_missing_verse_is_unavailable_and_the_live_text_is_not_substituted(
        qapp, data_dir: Path):
    controller = _controller(data_dir)
    _open(controller, "John", 5, "John.5.4")
    before = controller.presentation.text
    assert controller.setBibleTranslation("yoruba") is True
    assert controller.workspace.bibleRowForReference("John 5:4") == {}
    assert controller.presentation.reference == "John 5:4"
    assert controller.presentation.text == before
    assert "not present" in controller.message.casefold()


def test_detection_modes_are_independent_and_persisted(qapp, data_dir: Path):
    controller = _controller(data_dir)
    controller.ui.setSemanticMode("manual")
    controller.ui.setExplicitMode("auto")
    restarted = _controller(data_dir)
    assert restarted.ui.semanticMode == "manual"
    assert restarted.ui.explicitMode == "auto"
    assert restarted.ui.displayMode == "manual"

    row = {
        "id": "reference-1", "kind": "retrieval", "path": "reference",
        "autoEligible": True, "reference": "Romans 8:28",
        "text": "And we know that all things work together for good",
        "translation": "KJV", "requestId": 1,
    }
    controller = _controller(data_dir)
    controller.ui.setSemanticMode("auto")
    controller.ui.setExplicitMode("auto")
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(controller.workspace, "rowById", lambda _row_id: row)
    monkeypatch.setattr(controller.workspace, "canPresentAutomatically", lambda _row: True)
    monkeypatch.setattr(controller.workspace, "recordRow", lambda _row: None)
    try:
        assert controller.presentAutomatic(row) is True
        controller.ui.setExplicitMode("manual")
        assert controller.presentAutomatic(row) is False
        controller.ui.setSemanticMode("manual")
        assert controller.presentAutomatic(row) is False
    finally:
        monkeypatch.undo()


@pytest.mark.parametrize("spoken,action,value", [
    ("Open John", "go_to_book", None),
    ("Take me to the book of John", "go_to_book", None),
    ("Go to First Corinthians", "go_to_book", None),
    ("Go to chapter 7", "go_to_chapter", 7),
    ("Chapter seven", "go_to_chapter", 7),
    ("Go to verse 7", "go_to_verse", 7),
    ("Read verse 7", "go_to_verse", 7),
    ("7", "go_to_bare_number", 7),
])
def test_natural_navigation_grammar(spoken: str, action: str, value):
    command = parse_navigation(spoken)
    assert command is not None
    assert command.action == action
    assert command.value == value


def test_every_canonical_book_has_an_open_command():
    store = corpus("kjv")
    assert len(store.books) == 66
    for book in store.books:
        command = parse_navigation("Open " + book)
        assert command is not None and command.action == "go_to_book"
        assert command.book == book


def test_navigation_reference_keeps_book_chapter_verse_identity():
    command = parse_navigation("Take me to John chapter 3 verse 16")
    assert command is not None and command.action == "go_to_reference"
    assert command.reference == "John 3:16"
    assert parse_navigation("We are moving to the next chapter") is None
    assert parse_navigation("I have seven points") is None


def test_bare_verse_and_number_work_once_a_chapter_is_open(qapp, data_dir: Path):
    controller = _controller(data_dir)
    _open(controller, "John", 3, "John.3.16")
    assert controller._on_navigation_command(parse_navigation("Verse 7").as_dict()) is True
    assert controller.presentation.reference == "John 3:7"
    assert controller._on_navigation_command(parse_navigation("9").as_dict()) is True
    assert controller.presentation.reference == "John 3:9"


def test_slide_deck_authors_presents_persists_and_restores(qapp, data_dir: Path):
    controller = _controller(data_dir)
    _open(controller, "John", 3, "John.3.16")
    before = controller.presentation.snapshot()
    deck = controller.slides
    assert deck.addSlide() is True
    assert deck.setSlideTitle("Welcome") is True
    assert deck.setSlideBody("Grace and peace to you.") is True
    assert deck.presentSelected() is True
    assert controller.presentation.source == "slide"
    # The slide shows its text only; the title is the operator's name for it.
    assert controller.presentation.reference == ""
    assert controller.presentation.referenceLabel == ""
    assert deck.message == "Welcome is live"
    assert deck.nextSlide() is False
    assert deck.stopPresentation() is True
    assert controller.presentation.reference == before.reference
    assert controller.presentation.text == before.text

    restarted = _controller(data_dir)
    assert restarted.slides.selectedTitle == "Welcome"
    assert restarted.slides.selectedBody == "Grace and peace to you."
    assert (data_dir / "slides.json").is_file()


def test_untitled_slides_show_no_numbered_caption(qapp, data_dir: Path):
    """No "Slide 1", "Slide 2" line under a slide: the output shows its text only."""

    controller = _controller(data_dir)
    deck = controller.slides
    for body in ("SUNDAY SCHOOL", "Welcome back"):
        assert deck.addSlide() is True
        assert deck.setSlideTitle("") is True
        assert deck.setSlideBody(body) is True
    for index, body in enumerate(("SUNDAY SCHOOL", "Welcome back")):
        assert deck.presentSlide(index) is True
        assert controller.presentation.text == body
        assert controller.presentation.reference == ""
        assert controller.presentation.referenceLabel == ""


def test_alert_style_preferences_persist_but_message_does_not(tmp_path: Path):
    path = tmp_path / "alert-preferences.json"
    first = PresentationService(preference_path=path)
    assert first.configureAlert("Correction", speed=80, font_size=44,
                                background="#112233", text_color="#eeeeee",
                                scroll=False) is True
    second = PresentationService(preference_path=path)
    assert second.alertSpeed == 80
    assert second.alertFontSize == 44
    assert second.alertBackground == "#112233"
    assert second.alertTextColor == "#EEEEEE"
    assert second.alertScroll is False
    assert second.alertText == ""


def test_settings_has_no_account_or_usage_pages(qapp):
    from vsl.application.ui_state import UiState
    ui = UiState()
    assert ui.settingsPage == 1
    ui.openHelp()
    assert ui.settingsPage == 4
    source = (ROOT / "qml" / "panels" / "SettingsOverlay.qml").read_text(encoding="utf-8")
    assert '"Account"' not in source and '"Usage"' not in source
