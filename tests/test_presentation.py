"""Shared presentation state and independent output delivery modes."""

from __future__ import annotations

from vsl.bench.samples import GENESIS_1_2, SAMPLE_VERSES
from vsl.presentation.state import (
    MODE_BLACK,
    MODE_CLEARED,
    MODE_LIVE,
    OutputChannel,
    PresentationService,
)


def test_present_updates_shared_content_and_revision(qapp) -> None:
    service = PresentationService()
    before = service.revision
    assert service.present(SAMPLE_VERSES[1]) is True
    assert service.reference == GENESIS_1_2.reference
    assert service.referenceLabel.endswith("(KJV)")
    assert service.revision == before + 1


def test_both_channels_read_the_same_content(qapp) -> None:
    service = PresentationService()
    service.present(SAMPLE_VERSES[2])
    assert service.channel("presentation") is not None
    assert service.channel("hdmi") is not None
    assert service.reference == SAMPLE_VERSES[2].reference
    assert service.text == SAMPLE_VERSES[2].text


def test_clearing_one_output_does_not_touch_the_other(qapp) -> None:
    service = PresentationService()
    service.clearChannel("presentation")
    assert service.channel("presentation").mode == MODE_CLEARED
    assert service.channel("hdmi").mode == MODE_LIVE
    assert service.liveCount == 1


def test_blackout_is_distinct_from_clear(qapp) -> None:
    service = PresentationService()
    service.blackChannel("hdmi")
    assert service.channel("hdmi").mode == MODE_BLACK
    assert service.channel("hdmi").isBlack
    assert not service.channel("hdmi").isCleared
    service.clearChannel("hdmi")
    assert service.channel("hdmi").mode == MODE_CLEARED
    assert not service.channel("hdmi").isBlack


def test_restore_returns_the_shared_presentation(qapp) -> None:
    service = PresentationService()
    service.present(SAMPLE_VERSES[3])
    service.clearChannel("presentation")
    assert service.channel("presentation").mode == MODE_CLEARED
    service.restoreChannel("presentation")
    assert service.channel("presentation").mode == MODE_LIVE
    assert service.reference == SAMPLE_VERSES[3].reference


def test_presenting_while_cleared_keeps_delivery_gated(qapp) -> None:
    service = PresentationService()
    service.clearAll()
    service.present(SAMPLE_VERSES[4])
    assert all(channel.mode == MODE_CLEARED for channel in service.channels)
    # The authoritative content advanced; restore shows the new passage.
    service.restoreAll()
    assert service.reference == SAMPLE_VERSES[4].reference


def test_new_channel_starts_live_with_current_state(qapp) -> None:
    service = PresentationService()
    service.present(SAMPLE_VERSES[2])
    fresh = OutputChannel("extra", "Extra output")
    assert fresh.mode == MODE_LIVE
    assert service.reference == SAMPLE_VERSES[2].reference


def test_clear_all_reports_no_live_outputs(qapp) -> None:
    service = PresentationService()
    service.clearAll()
    assert service.liveCount == 0
    assert service.statusText == "Outputs not live"
