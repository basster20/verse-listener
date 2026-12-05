"""N-1.14.4 acceptance: voice-controlled translation recognition and switching.

The tests exercise the production resolver, command parser, ASR final boundary
and application controller. Every assertion is text or state based; no test
claims real microphone accuracy, which needs a human speaker.
"""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from vsl.application.app import AppController
from vsl.asr.adapter import FINAL, PARTIAL
from vsl.asr.navigation_commands import parse_command as parse_navigation
from vsl.asr.service import AsrService
from vsl.asr.translation_commands import parse_command
from vsl.retrieval import translations
from vsl.retrieval.corpus import available_translations, corpus

ROOT = Path(__file__).resolve().parents[1]

ALL_EIGHT = ["kjv", "nkjv", "niv", "nlt", "esv", "nasb", "yoruba", "igbo"]

CANONICAL = [
    ("King James Version", "kjv"),
    ("New King James Version", "nkjv"),
    ("New International Version", "niv"),
    ("New Living Translation", "nlt"),
    ("English Standard Version", "esv"),
    ("New American Standard Bible", "nasb"),
    ("Yoruba Bible", "yoruba"),
    ("Igbo Bible", "igbo"),
]

ABBREVIATIONS = [
    ("KJV", "kjv"), ("NKJV", "nkjv"), ("NIV", "niv"),
    ("NLT", "nlt"), ("ESV", "esv"), ("NASB", "nasb"),
]

ALIASES = [
    ("King James", "kjv"),
    ("Authorized Version", "kjv"),
    ("Authorised Version", "kjv"),
    ("AV", "kjv"),
    ("New King James", "nkjv"),
    ("New International", "niv"),
    ("New Living", "nlt"),
    ("English Standard", "esv"),
    ("New American Standard", "nasb"),
    ("Yoruba", "yoruba"),
    ("Yoruba Bible", "yoruba"),
    ("Igbo", "igbo"),
    ("Igbo Bible", "igbo"),
]

ASR_VARIANTS = [
    ("Yuba", "yoruba"),
    ("Yuba Bible", "yoruba"),
    ("yuba version", "yoruba"),
    ("Yorooba", "yoruba"),
    ("Youruba", "yoruba"),
    ("Yoroba", "yoruba"),
    ("King Jamez Version", "kjv"),
    ("New King Jame Version", "nkjv"),
    ("new international verson", "niv"),
    ("K J V", "kjv"),
    ("N K J V", "nkjv"),
]

NIGERIAN_COMMANDS = [
    ("Make it King James Version.", "kjv"),
    ("Change am to Yoruba.", "yoruba"),
    ("Put the Bible for New King James.", "nkjv"),
    ("Let's use NIV.", "niv"),
    ("I want New Living Translation.", "nlt"),
    ("Bring Yoruba Bible.", "yoruba"),
    ("Use Igbo version.", "igbo"),
    ("Go to Yoruba Bible.", "yoruba"),
    ("Select King James Version.", "kjv"),
    ("Switch to New King James Version.", "nkjv"),
    ("Change Bible to New International Version.", "niv"),
    ("Use English Standard Version.", "esv"),
    ("Open New Living Translation.", "nlt"),
    ("Change translation to New American Standard Bible.", "nasb"),
    ("Select Yoruba.", "yoruba"),
    ("Switch to Igbo Bible.", "igbo"),
]

COMMENTARY = [
    "The NIV says God so loved the world",
    "Some people prefer the King James Version",
    "We read the Yoruba Bible last week",
    "In Yoruba culture",
    "The Igbo people",
    "The ASV is a good translation",
    "NIV and that is powerful",
    "King James or New King James",
    "The New Living Translation is easy to read",
]


def _controller(data_dir: Path) -> AppController:
    return AppController(ROOT, data_dir, open_outputs=False)


def _raw(text: str, *, kind: str = FINAL, sequence: int = 1,
         segment: int = 1, session: str = "session-voice",
         received_generation: int | None = None) -> dict:
    payload = {
        "type": kind,
        "text": text,
        "session_id": session,
        "segment_id": segment,
        "sequence": sequence,
        "language": "en-US",
        "timestamp": time.monotonic(),
    }
    if received_generation is not None:
        # Captured when the utterance was produced, as a real stream does.
        payload["_navigationGeneration"] = received_generation
    return payload


class _Coordinator:
    """The two attributes the ASR final boundary reads from its coordinator.

    It exposes the real workspace so the service resolves installed editions
    exactly as it does in the application (``bibleTranslationOptions``), and
    implements the utterance-finish hook a consumed final calls.
    """

    def __init__(self, workspace) -> None:
        self.workspace = workspace
        self.finished: list[str] = []
        self.queries: list[dict] = []

    def finish(self, utterance_id: str) -> None:
        self.finished.append(str(utterance_id))

    def handle(self, event, decision) -> dict:
        """Record the retrieval request instead of running a corpus search."""

        self.queries.append({"query": decision.query,
                             "referenceText": event.reference_text})
        return {}


def _service(controller: AppController) -> AsrService:
    """The production ASR final boundary with the controller's own callbacks."""

    coordinator = _Coordinator(controller.workspace)
    service = AsrService(
        coordinator,
        on_translation_command=controller._on_translation_command,
        on_navigation_command=controller._on_navigation_command,
        on_voice_action=controller._on_voice_action,
        navigation_generation=lambda: controller._navigation_generation,
    )
    service._test_coordinator = coordinator
    return service


def _open(controller: AppController, reference: str) -> None:
    row = controller.workspace.bibleRowForReference(reference)
    assert row, reference
    assert controller.presentManualRow(row) is True


def _verse_text(translation: str, reference: str) -> str:
    book, rest = reference.rsplit(" ", 1)
    chapter_text, verse_text = rest.split(":")
    return corpus(translation).verse(book, int(chapter_text),
                                     int(verse_text)).text


# ------------------------------------------------- A. full-name recognition


@pytest.mark.parametrize("spoken,expected", CANONICAL)
def test_full_canonical_name_resolves(spoken: str, expected: str):
    command = parse_command(spoken, ALL_EIGHT)
    assert command is not None
    assert command.translation == expected
    assert command.installed is True
    assert command.method == "canonical"


@pytest.mark.parametrize("spoken,expected", CANONICAL)
def test_full_canonical_name_switches_the_workspace(qapp, data_dir: Path,
                                                    spoken: str, expected: str):
    controller = _controller(data_dir)
    _open(controller, "John 3:16")
    command = parse_command(spoken, ALL_EIGHT)
    assert controller._on_translation_command(command.as_dict()) is True
    assert controller.workspace.bibleTranslation.lower() == expected
    assert controller.presentation.translation.lower() == expected
    assert controller.presentation.reference == "John 3:16"


# ------------------------------------------------- B. abbreviation recognition


@pytest.mark.parametrize("spoken,expected", ABBREVIATIONS)
def test_abbreviation_resolves(spoken: str, expected: str):
    command = parse_command(spoken, ALL_EIGHT)
    assert command is not None
    assert command.translation == expected
    assert command.method in {"abbreviation", "canonical"}


@pytest.mark.parametrize("spoken,expected", ABBREVIATIONS)
def test_spoken_abbreviation_letters_resolve(spoken: str, expected: str):
    spaced = " ".join(spoken)
    command = parse_command(spaced, ALL_EIGHT)
    assert command is not None and command.translation == expected


# -------------------------------------------------------- C. alias recognition


@pytest.mark.parametrize("spoken,expected", ALIASES)
def test_registered_alias_resolves(spoken: str, expected: str):
    command = parse_command(spoken, ALL_EIGHT)
    assert command is not None and command.translation == expected


@pytest.mark.parametrize("spoken,expected", [
    ("Yuba", "yoruba"),
    ("Yuba Bible", "yoruba"),
    ("Yuba.", "yoruba"),
    ("YUBA BIBLE", "yoruba"),
    ("yuba bible please", "yoruba"),
])
def test_yuba_resolves_to_yoruba_never_the_reverse(spoken: str, expected: str):
    command = parse_command(spoken, ALL_EIGHT)
    assert command is not None and command.translation == expected
    assert translations.display_name(command.translation) == "Yoruba Bible"


def test_yoruba_display_name_never_says_yuba():
    command = parse_command("Yuba Bible", ALL_EIGHT)
    assert command is not None
    assert command.alias != "yoruba bible" or command.method != "alias"
    assert translations.display_name("yoruba") == "Yoruba Bible"
    assert "yuba" not in translations.display_name("yoruba").casefold()


# ------------------------------------- D. ASR variants and Nigerian phrasing


@pytest.mark.parametrize("spoken,expected", ASR_VARIANTS)
def test_validated_asr_variant_resolves(spoken: str, expected: str):
    command = parse_command(spoken, ALL_EIGHT)
    assert command is not None and command.translation == expected


@pytest.mark.parametrize("spoken,expected", NIGERIAN_COMMANDS)
def test_nigerian_english_command_phrasing(spoken: str, expected: str):
    command = parse_command(spoken, ALL_EIGHT)
    assert command is not None and command.translation == expected


@pytest.mark.parametrize("spoken", [
    "KJV", "kjv", "K.J.V.", " k j v ", "KJV,", "King James Version!",
    "king james version", "KING JAMES VERSION",
])
def test_case_punctuation_and_spacing_normalization(spoken: str):
    command = parse_command(spoken, ALL_EIGHT)
    assert command is not None and command.translation == "kjv"


def test_stacked_suffixes_still_prefer_the_longer_name():
    assert parse_command("New King James Bible Version", ALL_EIGHT).translation == "nkjv"
    assert parse_command("New American Standard Version Bible", ALL_EIGHT).translation == "nasb"


# ------------------------------------------------------------- E. ambiguity


def test_king_james_never_becomes_nkjv():
    command = parse_command("King James Version", ALL_EIGHT)
    assert command is not None and command.translation == "kjv"


def test_king_james_short_form_never_becomes_nkjv():
    command = parse_command("King James", ALL_EIGHT)
    assert command is not None and command.translation == "kjv"


def test_new_king_james_never_becomes_kjv():
    command = parse_command("New King James", ALL_EIGHT)
    assert command is not None and command.translation == "nkjv"


@pytest.mark.parametrize("spoken", COMMENTARY)
def test_translation_mention_in_commentary_never_switches(spoken: str):
    assert parse_command(spoken, ALL_EIGHT) is None


@pytest.mark.parametrize("spoken", [
    "New King Jamez Standard", "Random words here", "King",
    "Bible version", "Yoruba and Igbo together",
])
def test_uncertain_name_is_rejected_rather_than_guessed(spoken: str):
    command = parse_command(spoken, ALL_EIGHT)
    assert command is None or not command.translation


def test_fuzzy_tie_is_reported_as_ambiguous(monkeypatch, data_dir: Path):
    def tied(_name: str) -> translations.Resolution:
        return translations.Resolution(candidates=("kjv", "nkjv"),
                                       method="fuzzy", matched="king james",
                                       confidence=0.9)

    monkeypatch.setattr(translations, "resolve_spoken", tied)
    command = parse_command("Switch to King James", ALL_EIGHT)
    assert command is not None and command.ambiguous is True
    assert command.translation == ""
    assert set(command.candidates) == {"kjv", "nkjv"}

    controller = _controller(data_dir)
    _open(controller, "John 3:16")
    assert controller._on_translation_command(command.as_dict()) is True
    assert controller.workspace.bibleTranslation.lower() == "kjv"
    assert "Did you mean King James Version or New King James Version?" \
        in controller.message


def test_already_active_edition_is_not_reselected(qapp, data_dir: Path):
    controller = _controller(data_dir)
    _open(controller, "John 3:16")
    assert controller._on_translation_command(
        parse_command("King James Version", ALL_EIGHT).as_dict()) is True
    controller.notify("")
    assert controller._on_translation_command(
        parse_command("KJV", ALL_EIGHT).as_dict()) is True
    assert "already using" in controller.message.casefold()


# ------------------------------------------------- F. combined reference tests


@pytest.mark.parametrize("spoken,reference,expected", [
    ("Open John 3 verse 16 in King James Version.", "John 3:16", "kjv"),
    ("Give me Romans 8 verse 28 in New International Version.",
     "Romans 8:28", "niv"),
    ("Switch to Yoruba and open John 3:16.", "John 3:16", "yoruba"),
    ("Show Psalm 23 in Igbo.", "Psalms 23:1", "igbo"),
    ("Use New King James, give me Genesis 1 verse 1.", "Genesis 1:1", "nkjv"),
    ("Change to New Living Translation, then show John 3:16.",
     "John 3:16", "nlt"),
])
def test_combined_translation_and_reference_is_retrieved_from_new_edition(
        qapp, data_dir: Path, spoken: str, reference: str, expected: str):
    controller = _controller(data_dir)
    _open(controller, "John 3:16")
    service = _service(controller)
    service._handle_raw(_raw(spoken))
    assert controller.workspace.bibleTranslation.lower() == expected
    assert controller.presentation.reference == reference
    assert controller.presentation.text == _verse_text(expected, reference)


def test_translation_is_applied_before_retrieval(qapp, data_dir: Path):
    controller = _controller(data_dir)
    _open(controller, "John 3:16")
    service = _service(controller)
    service._handle_raw(_raw("Switch to Yoruba and open Romans 8:28."))
    assert controller.presentation.reference == "Romans 8:28"
    assert controller.presentation.text == _verse_text("yoruba", "Romans 8:28")
    assert controller.presentation.text != _verse_text("kjv", "Romans 8:28")


def test_combined_reference_remainder_is_parsed_as_navigation():
    command = parse_command("Switch to Yoruba and open John 3:16.", ALL_EIGHT)
    assert command is not None and command.remainder == "open John 3:16"
    navigation = parse_navigation(command.remainder)
    assert navigation is not None
    assert navigation.reference == "John 3:16"


# ------------------------------------------------------ G. switching behaviour


def test_repeated_switching_across_all_eight_editions(qapp, data_dir: Path):
    controller = _controller(data_dir)
    _open(controller, "John 3:16")
    for _round in range(2):
        for key in ALL_EIGHT:
            command = parse_command(translations.display_name(key), ALL_EIGHT)
            assert controller._on_translation_command(command.as_dict()) is True
            assert controller.workspace.bibleTranslation.lower() == key
            assert controller.presentation.reference == "John 3:16"
            assert controller.presentation.translation.lower() == key
            assert controller.presentation.text == _verse_text(key, "John 3:16")


def test_selector_options_expose_every_installed_edition(qapp, data_dir: Path):
    controller = _controller(data_dir)
    values = {row["value"] for row in controller.workspace.bibleTranslationOptions}
    assert set(ALL_EIGHT).issubset(values)
    assert set(ALL_EIGHT).issubset(set(available_translations()))


def test_subsequent_reference_uses_the_selected_translation(qapp, data_dir: Path):
    controller = _controller(data_dir)
    _open(controller, "John 3:16")
    service = _service(controller)
    service._handle_raw(_raw("Switch to Igbo.", segment=1))
    service._handle_raw(_raw("Open Romans 8 verse 28.", sequence=2, segment=2))
    assert controller.presentation.reference == "Romans 8:28"
    assert controller.presentation.text == _verse_text("igbo", "Romans 8:28")


def test_missing_verse_is_reported_without_substitution(qapp, data_dir: Path):
    controller = _controller(data_dir)
    _open(controller, "Matthew 17:21")
    before = controller.presentation.text
    service = _service(controller)
    service._handle_raw(_raw("Switch to ASV."))
    assert controller.workspace.bibleTranslation.lower() == "asv"
    assert controller.presentation.reference == "Matthew 17:21"
    assert controller.presentation.text == before
    assert "not present" in controller.message.casefold()


def test_presentation_output_receives_the_selected_edition(qapp, data_dir: Path):
    controller = _controller(data_dir)
    _open(controller, "John 3:16")
    service = _service(controller)
    service._handle_raw(_raw("Switch to Yoruba and open John 3:16."))
    assert controller.presentation.translation.lower() == "yoruba"
    assert controller.presentation.text == _verse_text("yoruba", "John 3:16")


# ---------------------------------------------------------- H. concurrency


def test_manual_translation_selection_is_authoritative(qapp, data_dir: Path):
    controller = _controller(data_dir)
    _open(controller, "John 3:16")
    assert controller.setBibleTranslation("niv") is True
    assert controller.workspace.bibleTranslation.lower() == "niv"
    assert controller.presentation.text == _verse_text("niv", "John 3:16")


def test_stale_stable_partial_cannot_override_manual_translation(
        qapp, data_dir: Path):
    controller = _controller(data_dir)
    _open(controller, "John 3:16")
    service = _service(controller)
    stale_generation = controller._navigation_generation
    assert controller.setBibleTranslation("niv") is True
    # Two consecutive hypotheses: the second makes the whole utterance stable.
    # The text differs in case only, so the adapter does not treat it as a
    # duplicate while the tracker sees identical tokens.
    for revision, text in ((1, "yoruba"), (2, "Yoruba")):
        service._handle_raw(_raw(text, kind=PARTIAL, sequence=revision,
                                 received_generation=stale_generation))
    assert controller.workspace.bibleTranslation.lower() == "niv"
    assert controller.presentation.text == _verse_text("niv", "John 3:16")
    assert "newer operator action" in controller.message.casefold()


def test_stable_partial_still_switches_without_a_stale_stamp(
        qapp, data_dir: Path):
    controller = _controller(data_dir)
    _open(controller, "John 3:16")
    service = _service(controller)
    for revision, text in ((1, "yoruba"), (2, "Yoruba")):
        service._handle_raw(_raw(text, kind=PARTIAL, sequence=revision))
    assert controller.workspace.bibleTranslation.lower() == "yoruba"
    assert controller.presentation.reference == "John 3:16"


def test_stale_queued_final_cannot_override_manual_translation(
        qapp, data_dir: Path):
    controller = _controller(data_dir)
    _open(controller, "John 3:16")
    service = _service(controller)
    stale_generation = controller._navigation_generation
    assert controller.setBibleTranslation("niv") is True
    service._navigation_generation_provider = lambda: stale_generation
    service._handle_raw(_raw("Switch to Yoruba."))
    assert controller.workspace.bibleTranslation.lower() == "niv"
    assert "newer operator action" in controller.message.casefold()


def test_stale_queued_navigation_cannot_override_manual_navigation(
        qapp, data_dir: Path):
    controller = _controller(data_dir)
    _open(controller, "John 3:16")
    stale = controller._navigation_generation
    controller._navigation_generation += 1
    handled = controller._on_navigation_command({
        "action": "go_to_reference", "reference": "Romans 8:28",
        "navigationGeneration": stale,
    })
    assert handled is False
    assert controller.presentation.reference == "John 3:16"


def test_translation_switch_does_not_present_an_incomplete_reference(
        qapp, data_dir: Path):
    controller = _controller(data_dir)
    _open(controller, "John 3:16")
    service = _service(controller)
    service._handle_raw(_raw("John", segment=1))
    assert controller.presentation.reference == "John 3:16"
    service._handle_raw(_raw("Switch to Yoruba.", sequence=2, segment=2))
    assert controller.presentation.reference == "John 3:16"
    assert controller.workspace.bibleTranslation.lower() == "yoruba"


def test_progressive_reference_survives_a_translation_change(
        qapp, data_dir: Path):
    controller = _controller(data_dir)
    _open(controller, "John 3:16")
    service = _service(controller)
    service._handle_raw(_raw("Genesis", segment=1))
    service._handle_raw(_raw("Switch to Igbo.", sequence=2, segment=2))
    service._handle_raw(_raw("chapter 1 verse 1", sequence=3, segment=3))
    # The accumulator completed the pending reference after the edition change;
    # the retrieval request carries the joined reference, not the old verse.
    assert controller.workspace.bibleTranslation.lower() == "igbo"
    assert service._test_coordinator.queries[-1]["query"] == "Genesis 1:1"
    assert controller.presentation.reference == "John 3:16"


def test_repeated_selection_is_idempotent(qapp, data_dir: Path):
    controller = _controller(data_dir)
    _open(controller, "John 3:16")
    service = _service(controller)
    applied: list[str] = []
    original = controller._on_translation_command

    def counted(command: dict) -> bool:
        applied.append(str(command.get("translation") or ""))
        return original(command)

    service._on_translation_command = counted
    service._handle_raw(_raw("Switch to Yoruba.", sequence=1, segment=1))
    service._handle_raw(_raw("Switch to Yoruba.", sequence=2, segment=2))
    assert applied == ["yoruba", "yoruba"]
    assert controller.workspace.bibleTranslation.lower() == "yoruba"
    assert controller.presentation.reference == "John 3:16"
    assert "already using" in controller.message.casefold()


# ----------------------------------------------------------- I. regressions


def test_plain_bible_reference_still_navigates(qapp, data_dir: Path):
    controller = _controller(data_dir)
    _open(controller, "John 3:16")
    service = _service(controller)
    service._handle_raw(_raw("Open Romans 8 verse 28."))
    assert controller.presentation.reference == "Romans 8:28"


def test_manual_browser_navigation_still_changes_the_reference(
        qapp, data_dir: Path):
    controller = _controller(data_dir)
    _open(controller, "John 3:16")
    row = controller.workspace.bibleRowForReference("Genesis 1:1")
    assert controller.presentManualRow(row) is True
    assert controller.presentation.reference == "Genesis 1:1"


def test_custom_switch_translation_command_still_works(qapp, data_dir: Path):
    controller = _controller(data_dir)
    _open(controller, "John 3:16")
    assert controller._on_custom_command({
        "action": "switch_translation", "translation": "yoruba",
    }) is True
    assert controller.workspace.bibleTranslation.lower() == "yoruba"


def test_uninstalled_edition_is_consumed_without_changing_state(
        qapp, data_dir: Path):
    controller = _controller(data_dir)
    _open(controller, "John 3:16")
    command = parse_command("Switch to World English Bible", ["kjv", "nkjv"])
    assert command is not None and command.installed is False
    assert controller._on_translation_command(command.as_dict()) is True
    assert controller.workspace.bibleTranslation.lower() == "kjv"
    assert "not installed" in controller.message.casefold()


# ------------------------------------------------------------ performance


def test_resolver_and_parser_are_fast_enough_for_live_use():
    names = [spoken for spoken, _ in CANONICAL + ALIASES]
    start = time.perf_counter()
    rounds = 200
    for _ in range(rounds):
        for name in names:
            translations.resolve_spoken(name)
    per_lookup_ms = (time.perf_counter() - start) * 1000 / (rounds * len(names))
    assert per_lookup_ms < 1.0

    start = time.perf_counter()
    for _ in range(rounds):
        parse_command("Switch to New King James Version", ALL_EIGHT)
    per_command_ms = (time.perf_counter() - start) * 1000 / rounds
    assert per_command_ms < 5.0

    start = time.perf_counter()
    for _ in range(rounds):
        parse_command("Yuba", ALL_EIGHT)
    per_alias_ms = (time.perf_counter() - start) * 1000 / rounds
    assert per_alias_ms < 2.0
