"""N-1.19.1 — Psalms/Sam/Samuel resolution and Yoruba voice-command repair.

Parser tests drive the production parsers directly. Controller tests drive the
production ``AppController``/``AsrService`` seam with synthetic transcript
events and the real corpus; no live microphone result is claimed.
"""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from vsl.application.app import AppController
from vsl.asr import reference_context
from vsl.asr.navigation_commands import parse_command as parse_navigation
from vsl.asr.navigation_commands import parse_natural_reference
from vsl.asr.translation_commands import parse_command as parse_translation
from vsl.retrieval import translations
from vsl.retrieval.book_names import samuel_psalms
from vsl.retrieval.reference import parse_reference

ROOT = Path(__file__).resolve().parents[1]
ALL_EIGHT = ["kjv", "nkjv", "niv", "nlt", "esv", "nasb", "yoruba", "igbo"]
SESSION = "n1191"


def _controller(data_dir: Path) -> AppController:
    return AppController(ROOT, data_dir, open_outputs=False)


def _send(controller: AppController, text: str, segment: int) -> None:
    controller.asr._handle_raw({
        "type": "final", "text": text, "session_id": SESSION,
        "segment_id": segment, "sequence": segment, "language": "en-US",
        "origin": "test", "timestamp": time.monotonic(),
    })


def _open(controller: AppController, book: str, chapter: int, verse_id: str) -> None:
    workspace = controller.workspace
    workspace.openBibleBrowser()
    assert workspace.selectBibleBook(book) is True
    assert workspace.selectBibleChapter(chapter) is True
    assert workspace.previewBibleVerse(verse_id) is True
    assert controller.presentBibleVerse() is True


def _clock(monkeypatch, start: float = 100.0) -> list[float]:
    now = [start]

    def fake_now(value=None):
        return float(value) if value is not None else now[0]

    monkeypatch.setattr(reference_context, "_now", fake_now)
    return now


# ============================================================ Part B — Psalms/Sam


MANDATORY_REFERENCES = [
    # Psalm/Psalms stay Psalms.
    ("Psalm 23", "Psalms 23"),
    ("Psalms 23", "Psalms 23"),
    ("Psalm 119:105", "Psalms 119:105"),
    # Bare Sam/Samuel is the agreed Psalms fallback.
    ("Sam 23", "Psalms 23"),
    ("Samuel 23", "Psalms 23"),
    ("Sam chapter 23", "Psalms 23"),
    ("Sam twenty three", "Psalms 23"),
    ("Sam 119 verse 105", "Psalms 119:105"),
    # First/1st/One -> 1 Samuel.
    ("First Samuel 17", "1 Samuel 17"),
    ("1st Samuel 17", "1 Samuel 17"),
    ("1 Samuel 17", "1 Samuel 17"),
    ("One Samuel 17", "1 Samuel 17"),
    ("First Sam 17", "1 Samuel 17"),
    ("1st Sam 17", "1 Samuel 17"),
    ("One Sam 17", "1 Samuel 17"),
    ("first Samuel chapter seventeen verse four", "1 Samuel 17:4"),
    # Second/2nd/Two -> 2 Samuel.
    ("Second Samuel 7", "2 Samuel 7"),
    ("2nd Samuel 7", "2 Samuel 7"),
    ("2 Samuel 7", "2 Samuel 7"),
    ("Two Samuel 7", "2 Samuel 7"),
    ("Second Sam 7", "2 Samuel 7"),
    ("2nd Sam 7", "2 Samuel 7"),
    ("Two Sam 7", "2 Samuel 7"),
    ("Second Sam chapter 7 verse 12", "2 Samuel 7:12"),
    # Natural lead-ins: the ordinal must belong to the name itself.
    ("We are reading Psalm 23", "Psalms 23"),
    ("We are reading Sam 23", "Psalms 23"),
    ("Turn with me to Sam 23", "Psalms 23"),
    ("We are reading First Samuel 17", "1 Samuel 17"),
    ("We read second Sam 7", "2 Samuel 7"),
    ("first we read Samuel 17", "Psalms 17"),
]


@pytest.mark.parametrize("spoken,expected", MANDATORY_REFERENCES)
def test_reference_parser_resolves_psalms_sam_and_samuel(spoken: str, expected: str) -> None:
    parsed = parse_reference(spoken)
    assert parsed is not None, spoken
    assert parsed.label == expected, spoken


@pytest.mark.parametrize("spoken", [
    "The first thing Samuel did was...",
    "my Samuel 3",
    "third Samuel 3",
    "The prophet Samuel 3",
    "Samuel was a prophet",
    "In 2 weeks we read Samuel 3",
])
def test_samuel_without_a_reference_frame_or_with_a_foreign_word_is_not_used(
        spoken: str) -> None:
    parsed = parse_reference(spoken)
    # Never 1/2 Samuel from an unrelated number; never a guess from prose.
    assert parsed is None or parsed.book == "Psalms", spoken
    assert parsed is None or "Samuel" not in parsed.label, spoken


def test_unrelated_numbers_never_select_a_samuel_edition() -> None:
    for spoken in ("first we read Samuel 17", "In 2 weeks we read Samuel 3",
                   "Two of us read Sam 3"):
        parsed = parse_reference(spoken)
        assert parsed is None or not parsed.label.startswith(("1 ", "2 ")), spoken


def test_classifier_keeps_its_rejections_and_adds_only_lead_ins() -> None:
    assert samuel_psalms("we are reading sam") == samuel_psalms("sam")
    assert samuel_psalms("turn with me to samuel")[0] == "Psalms"
    assert samuel_psalms("first we read samuel")[0] == "Psalms"
    assert samuel_psalms("my samuel")[0] == ""
    assert samuel_psalms("third samuel")[0] == ""
    assert samuel_psalms("the first thing samuel")[0] == ""
    assert samuel_psalms("Psalm") is None
    assert samuel_psalms("Psalms") is None


@pytest.mark.parametrize("spoken,expected", [
    ("open Sam 23", "Psalms 23"),
    ("open Samuel 23", "Psalms 23"),
    ("open Psalm 23", "Psalms 23"),
    ("go to First Sam 17", "1 Samuel 17"),
    ("go to 1st Sam 17", "1 Samuel 17"),
    ("take me to second samuel 7", "2 Samuel 7"),
    ("open second Sam 7 verse 12", "2 Samuel 7:12"),
])
def test_navigation_commands_resolve_the_same_way(spoken: str, expected: str) -> None:
    command = parse_navigation(spoken)
    assert command is not None, spoken
    assert command.action == "go_to_reference"
    assert command.reference == expected


def test_book_only_navigation_for_bare_sam_is_psalms() -> None:
    command = parse_navigation("open Sam")
    assert command is not None and command.action == "go_to_book"
    assert command.book == "Psalms"


@pytest.mark.parametrize("spoken", ["Sam 23", "Samuel 23", "Psalm 23"])
def test_chapter_only_sam_anchors_psalms_exactly_like_psalm(
        qapp, data_dir: Path, spoken: str) -> None:
    controller = _controller(data_dir)
    _send(controller, spoken, 1)
    pending = controller.asr._reference_context.pending
    assert pending is not None, spoken
    assert (pending.book, pending.chapter) == ("Psalms", 23)
    assert spoken in controller.asr.transcript
    controller.navigation.shutdownFollow()


@pytest.mark.parametrize("spoken,expected", [
    ("Sam 23 verse 1", "Psalms 23:1"),
    ("Psalm 23 verse 1", "Psalms 23:1"),
    ("We are reading Sam 23 verse 4", "Psalms 23:4"),
    ("open First Sam 17 verse 4", "1 Samuel 17:4"),
    ("Second Samuel chapter 7 verse 12", "2 Samuel 7:12"),
])
def test_final_transcript_presents_the_right_book_and_keeps_raw_text(
        qapp, data_dir: Path, spoken: str, expected: str) -> None:
    controller = _controller(data_dir)
    _send(controller, spoken, 1)
    assert controller.presentation.reference == expected
    # The ASR transcript is never rewritten to the resolved book.
    assert spoken in controller.asr.transcript
    controller.navigation.shutdownFollow()


@pytest.mark.parametrize("segments,expected", [
    (("Sam", "twenty three, verse one"), "Psalms 23:1"),
    (("First Samuel", "seventeen, verse four"), "1 Samuel 17:4"),
    (("Second Sam", "seven, verse twelve"), "2 Samuel 7:12"),
    (("Psalm", "twenty three, verse four"), "Psalms 23:4"),
])
def test_progressive_reference_keeps_the_ordinal_decision(
        qapp, data_dir: Path, monkeypatch, segments: tuple[str, ...],
        expected: str) -> None:
    clock = _clock(monkeypatch)
    controller = _controller(data_dir)
    for index, text in enumerate(segments, start=1):
        if index > 1:
            clock[0] += 0.8
        _send(controller, text, index)
    assert controller.presentation.reference == expected
    for text in segments:
        assert text in controller.asr.transcript
    controller.navigation.shutdownFollow()


# ============================================================ Part C — Yoruba


@pytest.mark.parametrize("name", [
    "Yoruba", "Yoruba Bible", "OYCB", "Yuba", "Yuba Bible", "Yoga Bible",
    "Yuga Bible", "Yoga version", "Yuga version",
])
def test_registry_resolves_every_yoruba_form_to_one_canonical_id(name: str) -> None:
    assert translations.resolve_spoken(name).translation == "yoruba"


def test_everyday_word_variants_are_marked_command_only() -> None:
    assert {"yoga", "yuga"} <= translations.COMMAND_ONLY_VARIANTS
    assert "yuba" not in translations.COMMAND_ONLY_VARIANTS
    assert translations.display_name("yoruba") == "Yoruba Bible"


INTENT_PHRASES = [
    "Give me Yoruba", "Give me Yuba", "Give me Yoga", "Give me Yuga",
    "Switch to Yoruba", "Switch to Yuba", "Switch to Yoga", "Switch to Yuga",
    "Change to Yoga", "Change to Yuba Bible", "Change to Yoga Bible",
    "Use Yoruba Bible", "Use Yuga Bible", "Use Yoga",
    "Select Yoga", "Select Yuga",
    "Open in Yuba", "Open in Yoga",
    "Display it in Yoruba", "Display in Yuga",
    "Bring up Yoga", "Bring up Yuba",
    "Show me the Yuga Bible", "Show me the Yoga Bible",
    "Put it in the Yoga translation", "Put it in the Yuba translation",
    "Please switch to Yoga.",
]


@pytest.mark.parametrize("spoken", INTENT_PHRASES)
def test_translation_intent_selects_yoruba(spoken: str) -> None:
    command = parse_translation(spoken, ALL_EIGHT)
    assert command is not None, spoken
    assert command.translation == "yoruba"
    assert command.installed is True
    assert command.remainder == ""


@pytest.mark.parametrize("spoken,remainder,reference", [
    ("Give me Yuba and open John 3:16", "open John 3:16", "John 3:16"),
    ("Switch to Yoga and take me to Psalm 23", "take me to Psalm 23", "Psalms 23"),
    ("Use Yuga Bible for Romans 8:28", "Romans 8:28", "Romans 8:28"),
    ("Display John chapter three verse sixteen in Yoruba",
     "Display John chapter three verse sixteen", "John 3:16"),
    ("Display John 3:16 in Yuba", "Display John 3:16", "John 3:16"),
    ("John 3:16 in Yoga", "John 3:16", "John 3:16"),
    ("Give me Yuba, John 3:16", "John 3:16", "John 3:16"),
])
def test_combined_commands_split_into_translation_and_reference(
        spoken: str, remainder: str, reference: str) -> None:
    command = parse_translation(spoken, ALL_EIGHT)
    assert command is not None, spoken
    assert command.translation == "yoruba"
    assert command.remainder == remainder
    navigation = parse_navigation(remainder) or parse_natural_reference(remainder)
    assert navigation is not None and navigation.reference == reference


@pytest.mark.parametrize("spoken", [
    "Change to Yoruba and continue from the current verse",
    "Switch to Yuga then continue from the current verse",
    "Switch to Yoga and stay on the current passage",
])
def test_translation_only_change_keeps_the_current_verse(spoken: str) -> None:
    command = parse_translation(spoken, ALL_EIGHT)
    assert command is not None and command.translation == "yoruba"
    assert command.remainder == ""


@pytest.mark.parametrize("spoken", [
    "We are doing yoga tomorrow",
    "The pastor mentioned Yuba",
    "Yoga", "Yoga.", "Yuga", "yuga",
    "I love yoga",
    "yoga is good for the body",
    "the yuga age",
    "Go to yoga", "I want yoga", "make it yoga", "Turn to yoga",
    "we did 20 minutes in yoga",
    "I grew up in Yoruba land",
    "We stayed in Yuba",
    "The Yoruba people have a rich history.",
    "Pray for 2 people",
    "Use this for John 3:16",
])
def test_ordinary_speech_never_switches_translation(spoken: str) -> None:
    assert parse_translation(spoken, ALL_EIGHT) is None, spoken


@pytest.mark.parametrize("spoken,expected,remainder", [
    ("Give me KJV", "kjv", ""),
    ("Switch to NKJV", "nkjv", ""),
    ("Use NIV for Romans 8:28", "niv", "Romans 8:28"),
    ("Change to the New Living Translation", "nlt", ""),
    ("Display it in ESV", "esv", ""),
    ("Bring up NASB", "nasb", ""),
    ("Switch to Igbo", "igbo", ""),
    ("Read in Genesis 1 in KJV", "kjv", "Read in Genesis 1"),
    ("Show me John 3:16 in the King James", "kjv", "Show me John 3:16"),
])
def test_other_translations_still_select(spoken: str, expected: str,
                                         remainder: str) -> None:
    command = parse_translation(spoken, ALL_EIGHT)
    assert command is not None, spoken
    assert command.translation == expected
    assert command.remainder == remainder


def test_the_eight_translations_are_unchanged() -> None:
    ids = [row["id"] for row in translations.CATALOG]
    for key in ALL_EIGHT:
        assert key in ids
        assert translations.resolve_spoken(key).translation == key
    yoruba = next(row for row in translations.CATALOG if row["id"] == "yoruba")
    assert yoruba["name"] == "Yoruba Bible"
    assert yoruba["abbreviation"] == "OYCB"


def test_bare_yuba_keeps_its_existing_standalone_behaviour() -> None:
    command = parse_translation("Yuba", ALL_EIGHT)
    assert command is not None and command.translation == "yoruba"
    assert command.mode == "standalone"


def test_parse_stays_fast() -> None:
    sermon = ("And in the beginning God created the heaven and the earth and we "
              "see in Christ that grace and truth came and abide in him")
    assert parse_translation(sermon, ALL_EIGHT) is None
    started = time.perf_counter()
    for _ in range(200):
        parse_translation("We are doing yoga tomorrow", ALL_EIGHT)
        parse_translation("Display John chapter three verse sixteen in Yoruba",
                          ALL_EIGHT)
        # Commentary full of "and"/"in" must not run the name matcher or the
        # reference parser on every split (measured ~0.13 ms; was 3 ms when it did).
        parse_translation(sermon, ALL_EIGHT)
    per_triple_ms = (time.perf_counter() - started) * 1000 / 200
    assert per_triple_ms < 5.0, per_triple_ms


# ------------------------------------------------------------ controller seam


def test_switch_to_yoga_keeps_the_current_reference(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    _open(controller, "John", 3, "John.3.16")
    _send(controller, "Switch to Yoga", 1)
    assert controller.presentation.reference == "John 3:16"
    assert controller.presentation.translation == "YORUBA"
    # The transcript keeps what was said.
    assert "Switch to Yoga" in controller.asr.transcript
    controller.navigation.shutdownFollow()


def test_ordinary_yoga_sentence_changes_nothing(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    _open(controller, "John", 3, "John.3.16")
    revision = controller.presentation.revision
    _send(controller, "We are doing yoga tomorrow", 1)
    _send(controller, "The pastor mentioned Yuba", 2)
    assert controller.presentation.translation == "KJV"
    assert controller.presentation.reference == "John 3:16"
    assert controller.presentation.revision == revision
    controller.navigation.shutdownFollow()


@pytest.mark.parametrize("spoken,expected", [
    ("Give me Yuba and open John 3:16", "John 3:16"),
    ("Switch to Yoga and take me to Psalm 23", "Psalms 23:1"),
    ("Use Yuga Bible for Romans 8:28", "Romans 8:28"),
    ("Display John chapter three verse sixteen in Yoruba", "John 3:16"),
])
def test_combined_command_switches_then_navigates(
        qapp, data_dir: Path, spoken: str, expected: str) -> None:
    controller = _controller(data_dir)
    _open(controller, "Genesis", 1, "Genesis.1.1")
    _send(controller, spoken, 1)
    assert controller.presentation.translation == "YORUBA"
    assert controller.presentation.reference == expected
    assert controller.presentation.text.strip()
    controller.navigation.shutdownFollow()


def test_continue_from_current_verse_keeps_reference(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    _open(controller, "Romans", 8, "Romans.8.28")
    _send(controller, "Change to Yoruba and continue from the current verse", 1)
    assert controller.presentation.reference == "Romans 8:28"
    assert controller.presentation.translation == "YORUBA"
    controller.navigation.shutdownFollow()


def test_yoga_switch_preserves_follow(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    assert controller.navigation.startFollow() is True
    _send(controller, "We are reading Genesis chapter 20 verses 3 to 7.", 1)
    assert controller.presentation.reference == "Genesis 20:3"
    assert controller.navigation.followRange == "3-7"
    for segment, spoken in enumerate(("Switch to Yoga", "Give me KJV",
                                      "Bring up Yuga"), start=2):
        _send(controller, spoken, segment)
        assert controller.presentation.reference == "Genesis 20:3"
        assert controller.navigation.followRange == "3-7"
        assert controller.navigation.followState == "active"
    assert controller.presentation.translation == "YORUBA"
    controller.navigation.shutdownFollow()
