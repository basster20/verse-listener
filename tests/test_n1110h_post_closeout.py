"""N-1.11.0H post-closeout corrections: empty state, voice grammar, Habakkuk.

Covers the three foundational corrections from the post-closeout specification:

* §4  no generic filler Scripture at startup and no Genesis fallback;
* §6  compact and natural-language navigation grammar;
* §7  ``herbakuk`` resolves to canonical Habakkuk.

The empty-state tests assert the *absence* of content, so they can never pass
by accident on a build that still seeds a demonstration passage.
"""

from __future__ import annotations

import pytest

from vsl.asr.navigation_commands import parse_command
from vsl.presentation.models import EMPTY_VERSE, Verse
from vsl.presentation.state import MODE_BLACK, MODE_CLEARED, MODE_LIVE, PresentationService
from vsl.retrieval.reference import (
    REFERENCE_ORDINARY,
    REFERENCE_VALID,
    classify_reference,
)

# --------------------------------------------------------------- §4 empty state


def test_a_fresh_presentation_service_holds_no_scripture(qapp) -> None:
    service = PresentationService()

    assert service.hasContent is False
    assert service.reference == ""
    assert service.text == ""
    assert service.translation == ""
    assert service.origin == "empty"
    assert service.source == "none"
    assert service.referenceLabel == ""


def test_the_sample_playlist_api_is_gone(qapp) -> None:
    """No shipped surface can step through or present a sample passage."""

    from vsl.application.app import AppController
    from vsl.presentation import models

    assert not hasattr(PresentationService, "presentIndex")
    assert not hasattr(PresentationService, "nextVerse")
    assert not hasattr(PresentationService, "previousVerse")
    assert not hasattr(PresentationService, "dismissStartup")
    assert not hasattr(AppController, "presentIndex")
    assert not hasattr(AppController, "verseList")
    assert not hasattr(models, "SAMPLE_VERSES")
    assert not hasattr(models, "DEFAULT_VERSE")


def test_clearing_a_real_passage_returns_to_empty_not_to_filler(qapp) -> None:
    service = PresentationService()
    service.present(Verse(reference="Exodus 12:3", text="Speak ye unto all the congregation",
                          source="reference", origin="manual"))
    assert service.hasContent is True

    service.present(EMPTY_VERSE)
    assert service.hasContent is False
    assert service.reference == ""
    assert service.origin == "empty"


def test_empty_state_stays_distinct_from_black_and_cleared_outputs(qapp) -> None:
    service = PresentationService()
    channel = service.channel("presentation")
    assert channel is not None
    assert channel.mode == MODE_LIVE

    service.blackAll()
    assert channel.mode == MODE_BLACK
    assert service.hasContent is False

    service.clearAll()
    assert channel.mode == MODE_CLEARED
    assert service.hasContent is False

    service.restoreAll()
    assert channel.mode == MODE_LIVE
    assert service.hasContent is False


def test_sample_fixtures_are_not_the_startup_value(qapp) -> None:
    service = PresentationService()

    assert service.snapshot() is EMPTY_VERSE
    assert service.snapshot().reference != "Genesis 1:1"


# ------------------------------------------------------------ §6 reference forms

#: ``spoken`` -> canonical label. Genesis 23:33 does not exist (Genesis 23 has
#: 20 verses), so the specification's illustrative example is exercised with
#: Genesis 24:33 and Exodus 12:3, which both exist in the corpus.
REFERENCE_MATRIX = (
    ("Exodus 12:3", "Exodus 12:3"),
    ("Exodus 12 verse 3", "Exodus 12:3"),
    ("Exodus 12 verses 3", "Exodus 12:3"),
    ("Exodus 12 vs 3", "Exodus 12:3"),
    ("Exodus 12 v 3", "Exodus 12:3"),
    ("Exodus 12 versus 3", "Exodus 12:3"),
    ("Exodus twelve verse three", "Exodus 12:3"),
    ("Exodus twelve verses three", "Exodus 12:3"),
    ("Exodus twelve versus three", "Exodus 12:3"),
    ("Exodus twelve vs three", "Exodus 12:3"),
    ("Exodus twelve v three", "Exodus 12:3"),
    ("Exodus chapter 12 verse 3", "Exodus 12:3"),
    ("Exodus chapter 12", "Exodus 12"),
    ("Numbers 12", "Numbers 12"),
    ("Numbers 12 12", "Numbers 12:12"),
    ("Numbers chapter 12 verse 12", "Numbers 12:12"),
    ("Herbakuk 3:17", "Habakkuk 3:17"),
    ("Herbakuk chapter three", "Habakkuk 3"),
    ("Herbakuk three seventeen", "Habakkuk 3:17"),
)


@pytest.mark.parametrize("spoken,expected", REFERENCE_MATRIX)
def test_reference_forms_resolve_to_one_canonical_identity(spoken, expected) -> None:
    attempt = classify_reference(spoken, "kjv", "en")

    assert attempt.status == REFERENCE_VALID, attempt.status
    assert attempt.reference is not None
    assert attempt.reference.label == expected


def test_a_trailing_verse_marker_does_not_downgrade_to_the_chapter() -> None:
    """``versus`` used to parse as chapter-only and present verse 1."""

    chapter_only = classify_reference("Exodus 12", "kjv", "en")
    with_verse = classify_reference("Exodus 12 versus 3", "kjv", "en")

    assert chapter_only.reference.label == "Exodus 12"
    assert with_verse.reference.label == "Exodus 12:3"
    assert with_verse.reference.verse == 3


# ---------------------------------------------------------- §6 navigation commands

COMMAND_MATRIX = (
    ("Previous verse", "previous_verse", "", None),
    ("Go to previous verse", "previous_verse", "", None),
    ("Previous.", "previous_verse", "", None),
    ("Previous chapter", "previous_chapter", "", None),
    ("Go to previous chapter", "previous_chapter", "", None),
    ("Give me Genesis 23", "go_to_reference", "Genesis 23", None),
    ("Give me Genesis 24, start from verse 33", "go_to_reference", "Genesis 24:33", None),
    ("Genesis 24 start from verse 33", "go_to_reference", "Genesis 24:33", None),
    ("Start from Exodus chapter 12 verse 3", "go_to_reference", "Exodus 12:3", None),
    ("Open Genesis 23", "go_to_reference", "Genesis 23", None),
    ("Open Exodus 12 verse 3", "go_to_reference", "Exodus 12:3", None),
    ("Open Exodus 12 versus 3", "go_to_reference", "Exodus 12:3", None),
    ("Open Numbers 12 12", "go_to_reference", "Numbers 12:12", None),
    ("Go back", "go_back", "", None),
)


@pytest.mark.parametrize("spoken,action,reference,value", COMMAND_MATRIX)
def test_navigation_commands_parse_to_one_canonical_action(
        spoken, action, reference, value) -> None:
    command = parse_command(spoken)

    assert command is not None, spoken
    assert command.action == action
    assert command.reference == reference
    assert command.value == value


def test_a_standalone_open_is_not_a_reference() -> None:
    assert parse_command("Open") is None
    assert parse_command("Open the book") is None


def test_ordinary_preaching_is_not_a_navigation_command() -> None:
    for text in (
        "we are moving to the next chapter of our lives",
        "the previous point was about grace",
        "open your hearts to the Lord",
        "give me strength, Lord",
    ):
        assert parse_command(text) is None, text


def test_invalid_verse_number_is_rejected_not_remapped() -> None:
    """Genesis 23 has 20 verses; 23:33 must not silently become chapter 23."""

    assert parse_command("Open Genesis 23 verse 33") is None
    # "start from verse 33" asks for a verse that does not exist. Falling back
    # to the chapter would present Genesis 23:1 as if it were the request, so
    # the whole command is rejected and reaches no navigation at all.
    assert parse_command("Give me Genesis 23, start from verse 33") is None
    assert parse_command("Genesis 23 start from verse 33") is None
    # The valid equivalent (Genesis 24 has 33 verses) still resolves exactly.
    command = parse_command("Give me Genesis 24, start from verse 33")
    assert command is not None and command.reference == "Genesis 24:33"


# ------------------------------------------------------------- §7 Habakkuk alias


def test_herbakuk_resolves_to_canonical_habakkuk_in_every_context() -> None:
    for spoken, expected in (
        ("Herbakuk chapter three", "Habakkuk 3"),
        ("Herbakuk 3:17", "Habakkuk 3:17"),
        ("Herbakuk three seventeen", "Habakkuk 3:17"),
        ("herbakuk 1:2", "Habakkuk 1:2"),
        ("Open Herbakuk 3", "Habakkuk 3"),
    ):
        attempt = classify_reference(spoken, "kjv", "en")
        assert attempt.status == REFERENCE_VALID, spoken
        assert attempt.reference.label == expected


def test_the_alias_does_not_fire_outside_a_reference() -> None:
    assert classify_reference("herbakuk", "kjv", "en").status == REFERENCE_ORDINARY
    assert classify_reference("the herbakuk of the story", "kjv", "en").status != REFERENCE_VALID


def test_the_raw_transcript_is_not_rewritten() -> None:
    spoken = "Herbakuk 3:17"
    attempt = classify_reference(spoken, "kjv", "en")

    assert attempt.reference.label == "Habakkuk 3:17"
    assert spoken == "Herbakuk 3:17"
