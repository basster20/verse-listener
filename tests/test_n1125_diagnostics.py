"""N-1.12.5 diagnostics, correlation, exports and failure-isolation tests.

These tests exercise the bounded recorder, the real Follow alignment engine,
the real output event vocabulary and the application's diagnostic lifecycle.
No microphone, NDI receiver or HDMI panel is simulated as a live measurement.
"""

from __future__ import annotations

import csv
import json
import threading
import time
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from vsl.application.app import AppController
from vsl.diagnostics import models
from vsl.diagnostics.export import export_snapshot
from vsl.diagnostics.live_session import collect_environment
from vsl.diagnostics.metrics import (
    evaluate_transitions,
    meets_targets,
    percentile,
    stage_samples,
    summarize,
    summarize_stages,
)
from vsl.diagnostics.recorder import (
    BackgroundReportWriter,
    DiagnosticSession,
    DiagnosticsService,
)
from vsl.diagnostics.report import build_markdown_report
from vsl.diagnostics.scenarios import run_synthetic_benchmark
from vsl.diagnostics.trace import LatencyTrace
from vsl.follow.declarations import parse_declaration
from vsl.follow.engine import ChapterFollow
from vsl.retrieval.corpus import corpus

ROOT = Path(__file__).resolve().parents[1]


def _events() -> list[dict]:
    return [
        {"event": models.EVENT_AUDIO_ACTIVITY, "at_ns": 1_000_000, "correlation_id": "u1"},
        {"event": models.EVENT_ASR_PARTIAL, "at_ns": 201_000_000, "correlation_id": "u1"},
        {"event": models.EVENT_STABLE_PREFIX, "at_ns": 401_000_000, "correlation_id": "u1"},
        {"event": models.EVENT_FOLLOW_SUBMITTED, "at_ns": 451_000_000, "correlation_id": "u1"},
        {"event": models.EVENT_FOLLOW_QUEUED, "at_ns": 461_000_000, "correlation_id": "u1"},
        {"event": models.EVENT_ALIGNMENT_STARTED, "at_ns": 501_000_000, "correlation_id": "u1"},
        {"event": models.EVENT_ALIGNMENT_COMPLETED, "at_ns": 531_000_000, "correlation_id": "u1"},
        {"event": models.EVENT_RESULT_DELIVERED, "at_ns": 541_000_000, "correlation_id": "u1"},
        {"event": models.EVENT_RESULT_ACCEPTED, "at_ns": 561_000_000, "correlation_id": "u1"},
        {"event": models.EVENT_PRESENTATION_STARTED, "at_ns": 581_000_000, "correlation_id": "u1"},
        {"event": models.EVENT_PRESENTATION_COMPLETED, "at_ns": 601_000_000, "correlation_id": "u1"},
    ]


def _transition(**overrides) -> dict:
    row = {
        "expected": "John 3:16", "current": "John 3:15", "proposed": "John 3:16",
        "accepted": "John 3:16", "actual": "John 3:16", "correct": True,
        "mode": "stable_partial", "correlationId": "u1",
    }
    row.update(overrides)
    return row


# --------------------------------------------------------------- statistics


def test_percentile_uses_linear_interpolation() -> None:
    assert percentile([1, 2, 3, 4], 0.5) == 2.5
    assert percentile([1, 2, 3, 4], 0.95) == pytest.approx(3.85)
    assert percentile([], 0.95) == 0.0


def test_empty_summary_is_explicitly_not_measured() -> None:
    summary = summarize([])
    assert summary["count"] == 0
    assert summary["p95"] is None
    assert summary["median"] is None


def test_summary_reports_p90_p95_p99_and_sample_stdev() -> None:
    summary = summarize([1, 2, 3, 4])
    assert summary["p90"] == pytest.approx(3.7)
    assert summary["p95"] == pytest.approx(3.85)
    assert summary["p99"] == pytest.approx(3.97)
    assert summary["stdev"] > 0


def test_all_stage_durations_use_one_monotonic_timeline() -> None:
    samples = stage_samples(_events())
    expected = {
        "audio_to_first_partial": 200.0,
        "first_partial_to_stable": 200.0,
        "stable_to_submission": 50.0,
        "queue_delay": 40.0,
        "alignment": 30.0,
        "delivery": 10.0,
        "gui_validation": 20.0,
        "presentation": 20.0,
        "stable_to_visible": 200.0,
        "speech_to_visible": 600.0,
    }
    for stage, value in expected.items():
        assert samples[stage] == pytest.approx([value])


def test_missing_events_do_not_invent_zero_durations() -> None:
    samples = stage_samples([
        {"event": models.EVENT_ASR_PARTIAL, "at_ns": 10, "correlation_id": "u1"},
    ])
    assert samples["alignment"] == []
    assert samples["stable_to_visible"] == []


def test_out_of_order_events_are_correlated_by_timestamp() -> None:
    events = list(reversed(_events()))
    samples = stage_samples(events)
    assert samples["alignment"] == pytest.approx([30.0])
    assert samples["stable_to_visible"] == pytest.approx([200.0])


def test_stable_partial_and_final_measurements_are_separate() -> None:
    events = _events()
    for event in events:
        event.setdefault("mode", "stable_partial")
    events.append({
        "event": models.EVENT_PRESENTATION_COMPLETED, "at_ns": 900_000_000,
        "correlation_id": "u1", "mode": "final",
    })
    stable = stage_samples(events, mode="stable_partial")
    final = stage_samples(events, mode="final")
    assert stable["stable_to_visible"] == pytest.approx([200.0])
    assert final["stable_to_visible"] == []


def test_stage_summaries_keep_count_and_percentiles() -> None:
    summaries = summarize_stages(_events())
    assert summaries["alignment"]["count"] == 1
    assert summaries["alignment"]["p95"] == pytest.approx(30.0)


# --------------------------------------------------------------- recorder


def test_recorder_capacity_is_bounded_and_drops_are_counted() -> None:
    trace = LatencyTrace("cap", capacity=2, privacy=True)
    trace.start()
    for index in range(5):
        trace.record("asr_partial_received", at_ns=index, correlation_id="u")
    assert len(trace.events()) == 2
    assert trace.dropped == 3


def test_recorder_redacts_text_in_privacy_mode() -> None:
    trace = LatencyTrace("private", capacity=10, privacy=True)
    trace.start()
    trace.record("asr_partial_received", text="for God so loved the world")
    event = trace.events()[0]
    assert "text" not in event
    assert event["textChars"] == len("for God so loved the world")


def test_thread_safe_concurrent_recording() -> None:
    trace = LatencyTrace("threads", capacity=10_000, privacy=True)
    trace.start()
    errors: list[BaseException] = []

    def write(worker: int) -> None:
        try:
            for index in range(100):
                trace.record("asr_partial_received", correlation_id=f"{worker}:{index}")
        except BaseException as exc:  # pragma: no cover - assertion aid
            errors.append(exc)

    threads = [threading.Thread(target=write, args=(number,)) for number in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert not errors
    assert len(trace.events()) == 800


def test_multiple_simultaneous_sessions_are_independent() -> None:
    first = DiagnosticSession("first", mode="live", privacy=True)
    second = DiagnosticSession("second", mode="synthetic", privacy=True)
    first.record("asr_partial_received", correlation_id="a")
    second.record("asr_partial_received", correlation_id="b")
    assert [event["correlation_id"] for event in first.trace.events()] == ["a"]
    assert [event["correlation_id"] for event in second.trace.events()] == ["b"]
    first.stop()
    assert first.enabled is False
    assert second.enabled is True


def test_safe_shutdown_is_idempotent() -> None:
    session = DiagnosticSession("shutdown")
    session.record("asr_partial_received", correlation_id="u")
    first = session.stop()
    second = session.stop()
    assert first["sessionId"] == "shutdown"
    assert second["sessionId"] == "shutdown"


def test_queue_saturation_remains_non_blocking() -> None:
    trace = LatencyTrace("bounded", capacity=1, privacy=True)
    trace.start()
    started = time.perf_counter()
    for index in range(2_000):
        trace.record("asr_partial_received", at_ns=index, correlation_id="u")
    elapsed = time.perf_counter() - started
    assert elapsed < 1.0
    assert trace.dropped == 1_999


# --------------------------------------------------------------- accuracy


@pytest.mark.parametrize(
    "record, expected",
    [
        (_transition(), models.CORRECT_TRANSITION),
        (_transition(expected="John 3:16", actual="", accepted="", correct=None,
                     missed=True), models.MISSED_TRANSITION),
        (_transition(actual="John 3:17", correct=False), models.INCORRECT_TRANSITION),
        (_transition(duplicated=True), models.DUPLICATE_TRANSITION),
        (_transition(stale=True), models.STALE_RESULT_ACCEPTED),
        (_transition(stale=True, actual="", accepted="", correct=None),
         models.STALE_RESULT_REJECTED),
        (_transition(expected="", actual="John 3:17", correct=None),
         models.FALSE_POSITIVE),
        (_transition(late=True), models.DELAYED_TRANSITION),
        (_transition(cancelled=True), models.CANCELLED_TRANSITION),
    ],
)
def test_transition_classifications(record: dict, expected: str) -> None:
    from vsl.diagnostics.metrics import classify_transition
    assert classify_transition(record) == expected


def test_accuracy_uses_documented_denominators() -> None:
    report = evaluate_transitions([
        _transition(correlationId="a"),
        _transition(correlationId="b"),
        _transition(expected="John 3:16", actual="", accepted="", correct=None,
                    missed=True, correlationId="c"),
    ])
    assert report["expected"] == 3
    assert report["attempted"] == 2
    assert report["correct"] == 2
    assert report["precision"] == 1.0
    assert report["recall"] == pytest.approx(2 / 3)
    assert report["accuracy"] == pytest.approx(2 / 3)


def test_transition_latency_is_kept_for_correct_samples() -> None:
    report = evaluate_transitions([_transition(latencyMs=4.5)])
    assert report["correctLatencyMs"]["count"] == 1
    assert report["correctLatencyMs"]["median"] == 4.5


def test_translation_generation_and_outcome_are_correlated() -> None:
    session = DiagnosticSession("translation", mode="live", privacy=True)
    session.record(
        "translation_applied", correlation_id="tr-1", follow_generation=7,
        translation="ASV", followPreserved=True, durationMs=3.2,
    )
    event = session.trace.events()[0]
    assert event["follow_generation"] == 7
    assert event["translation"] == "ASV"
    assert event["followPreserved"] is True


def test_ndi_and_hdmi_events_are_classified_separately() -> None:
    session = DiagnosticSession("broadcast", mode="live", privacy=True)
    session.record("ndi_sender_status_changed", state="sending", startupMs=4.0)
    session.record("ndi_frame_submitted", width=1920, height=1080)
    session.record("ndi_frame_enqueued", width=1920, height=1080)
    session.record("ndi_frame_accepted", width=1920, height=1080, submitMs=2.5)
    session.record("renderer_frame_submitted", channel="ndi")
    session.record("hdmi_frame_submitted", channel="hdmi", swapCount=30)
    snapshot = session.stop()
    report = build_markdown_report(snapshot)
    assert "NDI submissions offered by the output pipeline: 1" in report
    assert "NDI frames enqueued for the sender thread: 1" in report
    assert "NDI frames accepted by the sender thread: 1" in report
    assert "NDI cumulative frames submitted by the sender: 1" in report
    assert "HDMI frame sample records (1 Hz): 1" in report
    assert "HDMI Qt frame swaps observed (sum of samples): 30" in report
    assert "NDI startup time: 4.000 ms" in report


# --------------------------------------------------------------- exports and report


def _snapshot(session: DiagnosticSession) -> dict:
    session.record("asr_partial_received", correlation_id="u1", text="private words")
    session.record("follow_alignment_started", correlation_id="u1")
    session.record("follow_alignment_completed", correlation_id="u1")
    session.record_transition(_transition())
    return session.stop()


def test_json_csv_and_markdown_exports(tmp_path: Path) -> None:
    snapshot = _snapshot(DiagnosticSession("export", mode="synthetic", privacy=True))
    result = export_snapshot(tmp_path / "export", snapshot)
    assert result["ok"] is True
    assert (tmp_path / "export" / "session.json").exists()
    assert (tmp_path / "export" / "events.csv").exists()
    assert (tmp_path / "export" / "transitions.csv").exists()
    assert (tmp_path / "export" / "report.md").exists()
    payload = json.loads((tmp_path / "export" / "session.json").read_text())
    assert payload["schema"] == "vsl-diagnostics/1"
    assert payload["mode"] == "synthetic"
    assert "private words" not in json.dumps(payload)
    with (tmp_path / "export" / "events.csv").open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert rows and rows[0]["event"] == "asr_partial_received"
    with (tmp_path / "export" / "transitions.csv").open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["expected"] == "John 3:16"


def test_markdown_contains_required_sections_and_not_measured_values() -> None:
    snapshot = _snapshot(DiagnosticSession("report", mode="live", privacy=True))
    text = build_markdown_report(snapshot)
    for section in ("## A. Executive summary", "## B. Latency analysis",
                    "## C. Follow accuracy", "## F. Broadcast validation",
                    "## H. Failures and recommendations"):
        assert section in text
    assert "NOT MEASURED" in text
    assert "Mode: **LIVE**" in text


def test_translation_follow_measurements_reach_the_export(qapp) -> None:
    navigation = SimpleNamespace(
        followState="active", statusText="Following",
        followRetainedAfterTranslation="2/2",
        followStateLostAfterTranslation=0, translationSelections=3,
    )
    metadata = collect_environment(SimpleNamespace(navigation=navigation))
    assert metadata["followRetainedAfterTranslation"] == "2/2"
    assert metadata["followStateLostAfterTranslation"] == 0
    assert metadata["translationSelections"] == 3


def test_zero_error_targets_are_not_awarded_without_evidence() -> None:
    checks = meets_targets({}, {"total": 0, "classifications": {}})
    for key in ("stable_to_visible_p95", "speech_to_visible_p95",
                "incorrect_transitions", "duplicate_transitions",
                "stale_results_accepted",
                "follow_state_lost_after_translation"):
        assert checks[key]["measured"] is False
        assert checks[key]["pass"] is False

    snapshot = _snapshot(DiagnosticSession("empty-targets", mode="live", privacy=True))
    snapshot["accuracy"] = evaluate_transitions([])
    snapshot["stageSummaries"] = {}
    text = build_markdown_report(snapshot)
    assert "| Incorrect Follow transitions | 0 | 0 | NOT MEASURED |" in text
    assert "| Follow state lost after translation change | 0 | NOT MEASURED | NOT MEASURED |" in text


def test_zero_error_targets_are_measured_when_records_exist() -> None:
    checks = meets_targets(
        {}, {"total": 1, "classifications": {}},
        state_lost_after_translation=0,
    )
    for key in ("incorrect_transitions", "duplicate_transitions",
                "stale_results_accepted",
                "follow_state_lost_after_translation"):
        assert checks[key]["measured"] is True
        assert checks[key]["pass"] is True


def test_unique_session_folders_never_overwrite(tmp_path: Path) -> None:
    snapshot = _snapshot(DiagnosticSession("same", mode="live", privacy=True))
    first = export_snapshot(tmp_path / "same", snapshot)
    second = export_snapshot(tmp_path / "same_2", snapshot)
    assert first["ok"] and second["ok"]
    assert Path(first["directory"]) != Path(second["directory"])


def test_background_report_writer_writes_and_closes(tmp_path: Path) -> None:
    writer = BackgroundReportWriter(tmp_path / "background")
    snapshot = _snapshot(DiagnosticSession("background", mode="synthetic", privacy=True))
    assert writer.submit(snapshot) is True
    writer.close(timeout=2.0)
    assert writer.written
    assert Path(writer.written[0], "report.md").exists()


def test_writer_failure_is_captured_not_raised(tmp_path: Path, monkeypatch) -> None:
    import vsl.diagnostics.export as export_module

    def fail(*args, **kwargs):
        raise OSError("simulated disk failure")

    monkeypatch.setattr(export_module, "export_snapshot", fail)
    writer = BackgroundReportWriter(tmp_path / "failure")
    snapshot = _snapshot(DiagnosticSession("writer-failure", mode="live", privacy=True))
    assert writer.submit(snapshot) is True
    writer.close(timeout=2.0)
    assert writer.errors
    assert not writer.written


# --------------------------------------------------------------- diagnostic isolation


def test_disabled_service_is_a_noop() -> None:
    service = DiagnosticsService()
    assert service.enabled is False
    assert service.record("asr_partial_received") is False
    assert service.snapshot() == {}


def test_record_failure_cannot_escape() -> None:
    service = DiagnosticsService()
    service.start(mode="live")
    assert service.session is not None

    def explode(*args, **kwargs):
        raise RuntimeError("simulated recorder failure")

    service.session.record = explode  # type: ignore[method-assign]
    assert service.record("asr_partial_received") is False
    assert "simulated recorder failure" in service.last_error


def test_export_failure_is_returned_not_raised(monkeypatch, tmp_path: Path) -> None:
    import vsl.diagnostics.export as export_module

    monkeypatch.setattr(export_module, "export_snapshot", lambda *args: (_ for _ in ()).throw(OSError("disk")))
    service = DiagnosticsService(session_root=tmp_path)
    service.start(mode="live")
    result = service.export()
    assert result["ok"] is False
    assert "disk" in result["error"]


# --------------------------------------------------------------- production integration


def test_synthetic_benchmark_uses_real_follow_engine_and_is_labelled_synthetic(tmp_path: Path) -> None:
    snapshot = run_synthetic_benchmark(
        transitions=4, output_root=tmp_path, session=None,
    )
    assert snapshot["mode"] == "synthetic"
    assert snapshot["accuracy"]["total"] == 4
    assert snapshot["trace"]["eventCount"] > 0
    assert snapshot["export"]["ok"] is True
    report = Path(snapshot["export"]["directory"], "report.md").read_text()
    assert "SYNTHETIC" in report
    assert "synthetic" in report.lower()


def test_stale_follow_result_cannot_change_actual_cursor() -> None:
    presented: list[str] = []

    def present(reference: str) -> bool:
        presented.append(reference)
        return True

    engine = ChapterFollow(present, "kjv")
    declaration = parse_declaration(
        "We are reading John chapter 3 starting from verse 1.")
    assert declaration is not None
    assert engine.start(declaration) is True
    before = engine.session.actual_current
    event = {
        "kind": "partial", "stable": True,
        "text": corpus("kjv").verse("John", 3, 16).text,
        "sessionId": "stale", "utteranceId": "u1", "revision": 1, "sequence": 1,
    }
    request = engine.prepare_partial(event)
    assert request is not None
    stale = replace(request, generation=request.generation + 1)
    assert engine.accept_partial(stale, []) is False
    assert engine.session.actual_current == before
    assert presented == ["John 3:1"]


def test_app_exposes_diagnostics_lifecycle(qapp, data_dir: Path, tmp_path: Path) -> None:
    controller = AppController(ROOT, data_dir, open_outputs=False)
    controller._diagnostics.session_root = tmp_path / "diagnostics"
    assert controller.diagnosticsStatus["enabled"] is False
    assert controller.startDiagnosticSession("live") is True
    assert controller.diagnosticsStatus["enabled"] is True
    stopped = controller.stopDiagnosticSession()
    assert stopped["ok"] is True
    assert controller.diagnosticsStatus["enabled"] is False
    assert collect_environment(controller)["version"] == controller.version


def test_early_event_uses_diagnostic_session_id_when_production_id_is_empty() -> None:
    service = DiagnosticsService()
    session = service.start(mode="live")
    assert session is not None
    assert service.record("listen_requested", session_id="") is True
    event = service.snapshot()["trace"]["events"][0]
    assert event["session_id"] == session.session_id


def test_nested_transcript_fields_are_redacted_in_privacy_mode() -> None:
    trace = LatencyTrace("nested", capacity=10, privacy=True)
    trace.start()
    trace.record(
        "reference_parse_decision",
        evidence={"asrOriginal": "Genesis teaches creation", "score": 0.9},
        referenceContext={"text": "private phrase", "kind": "join"},
    )
    payload = trace.events()[0]
    serialized = json.dumps(payload)
    assert "Genesis teaches creation" not in serialized
    assert "private phrase" not in serialized
    assert payload["evidence"]["asrOriginalChars"] == 24
    assert payload["referenceContext"]["textChars"] == 14


def test_transition_export_honours_privacy_policy() -> None:
    session = DiagnosticSession("transition-privacy", mode="live", privacy=True)
    session.record_transition({
        "expected": "Genesis 1:1", "actual": "Genesis 1:1",
        "evidence": {"asrOriginal": "private transcript words"},
        "reason": "accepted",
    })
    snapshot = session.stop()
    serialized = json.dumps(snapshot)
    assert "private transcript words" not in serialized
    assert snapshot["transitions"][0]["evidence"]["asrOriginalChars"] == 24


def test_final_event_carries_vad_onset_for_final_driven_latency() -> None:
    events = [
        {"event": models.EVENT_FINAL, "at_ns": 100_000_000,
         "speech_onset_ns": 10_000_000, "correlation_id": "u1", "mode": "final"},
        {"event": models.EVENT_PRESENTATION_COMPLETED, "at_ns": 150_000_000,
         "correlation_id": "u1", "mode": "final"},
    ]
    final = stage_samples(events, mode="final")
    assert final["speech_to_visible"] == pytest.approx([140.0])


def test_asr_production_boundary_records_vad_partial_and_stable_events(
        qapp, data_dir: Path, tmp_path: Path) -> None:
    controller = AppController(ROOT, data_dir, open_outputs=False)
    controller._diagnostics.session_root = tmp_path / "asr-diagnostics"
    assert controller.startDiagnosticSession("live") is True
    controller.asr._apply_vad({"kind": "speech_start", "rms": 12.0, "threshold": 8.0})
    base = {
        "type": "partial", "text": "for God so loved", "session_id": "asr-diag",
        "segment_id": 1, "sequence": 1, "language": "en-US",
        "timestamp": time.monotonic(),
    }
    controller.asr._handle_raw(dict(base))
    base.update({"text": "for God so loved the world", "sequence": 2})
    controller.asr._handle_raw(dict(base))
    snapshot = controller._diagnostics.snapshot()
    counts = snapshot["eventCounts"]
    assert counts[models.EVENT_AUDIO_ACTIVITY] == 1
    assert counts[models.EVENT_ASR_PARTIAL] >= 2
    assert counts[models.EVENT_STABLE_PREFIX] >= 1
    assert controller.stopDiagnosticSession()["ok"] is True


def _drive_same_follow_sequence(controller: AppController, enabled: bool) -> str:
    if enabled:
        assert controller.startDiagnosticSession("live") is True
    workspace = controller.workspace
    workspace.openBibleBrowser()
    assert workspace.selectBibleBook("John") is True
    assert workspace.selectBibleChapter(3) is True
    assert workspace.previewBibleVerse("John.3.1") is True
    assert controller.presentBibleVerse() is True
    assert controller.navigation.startFollow() is True
    controller.navigation.followActivity({
        "final": True, "kind": "final", "text": "We are reading John chapter 3 starting from verse 1.",
        "sessionId": "follow-compare", "utteranceId": "declare", "revision": 1,
        "sequence": 1,
    })
    controller.navigation.followActivity({
        "final": True, "kind": "final", "text": corpus("kjv").verse("John", 3, 2).text,
        "sessionId": "follow-compare", "utteranceId": "read-2", "revision": 1,
        "sequence": 2,
    })
    reference = controller.presentation.reference
    if enabled:
        controller.stopDiagnosticSession()
    return reference


class _RecordingListener:
    def __init__(self, **kwargs) -> None:
        self.kwargs = kwargs
        self._running = False

    def start(self) -> dict:
        self._running = True
        return {"ok": True, "starting": True, "session_id": "listener-test"}

    def running(self) -> bool:
        return self._running

    def stop(self, timeout: float = 20.0) -> dict:
        self._running = False
        return {"ok": True, "finalized": 1}


def test_listen_startup_marks_are_recorded_once_per_cycle(qapp) -> None:
    from vsl.asr.service import AsrService

    service = DiagnosticsService()
    session = service.start(mode="live")
    assert session is not None
    asr = AsrService(None, listener_factory=_RecordingListener, diagnostics=service)
    assert asr.startListening() is True
    asr._thread_state("ready", "server ready")
    asr._thread_state("listening", "backend connected")
    asr._thread_capture_state("listening", "Channel 1")
    asr._thread_level(0.25)
    asr._thread_level(0.5)
    asr._thread_audio(b"\x00\x00\x01\x00")
    asr._thread_input(320)
    asr._thread_vad({"kind": "speech_start", "rms": 20.0, "threshold": 8.0})
    asr._apply_vad({"kind": "speech_start", "rms": 20.0, "threshold": 8.0})
    asr._thread_event({
        "type": "partial", "text": "Genesis", "session_id": "listener-test",
        "segment_id": 1, "sequence": 1, "language": "en-US",
        "timestamp": time.monotonic(),
    })
    counts = service.snapshot()["eventCounts"]
    assert counts[models.EVENT_LISTEN_REQUESTED] == 1
    assert counts[models.EVENT_AUDIO_DEVICE_SELECTED] == 1
    assert counts[models.EVENT_AUDIO_STREAM_OPEN_REQUESTED] == 1
    assert counts[models.EVENT_LISTEN_START_ACCEPTED] == 1
    assert counts[models.EVENT_AUDIO_STREAM_OPENED] == 1
    assert counts.get(models.EVENT_AUDIO_STREAM_REOPENED, 0) == 0
    assert counts[models.EVENT_AUDIO_FIRST_CALLBACK] == 1
    assert counts[models.EVENT_AUDIO_FIRST_NONEMPTY] == 1
    assert counts[models.EVENT_AUDIO_FIRST_PROCESSED] == 1
    assert counts[models.EVENT_AUDIO_FIRST_NONEMPTY] == 1
    assert counts[models.EVENT_VAD_FIRST_EVENT] == 1
    assert counts[models.EVENT_ASR_FIRST_INPUT] == 1
    assert counts[models.EVENT_ASR_FIRST_EVENT] == 1
    assert counts[models.EVENT_ASR_FIRST_PARTIAL] == 1
    assert counts[models.EVENT_AUDIO_ACTIVITY] == 1


def test_standalone_book_name_is_traceable_without_navigating(qapp, data_dir: Path) -> None:
    controller = AppController(ROOT, data_dir, open_outputs=False)
    controller._diagnostics.session_root = data_dir / "book-diag"
    assert controller.startDiagnosticSession("live") is True
    controller.asr._handle_raw({
        "type": "final", "text": "Genesis", "session_id": "book-diag",
        "segment_id": 1, "sequence": 1, "language": "en-US",
        "origin": "live", "timestamp": time.monotonic(),
    })
    snapshot = controller._diagnostics.snapshot()
    assert snapshot["eventCounts"][models.EVENT_BOOK_ONLY] == 1
    event = next(row for row in snapshot["trace"]["events"]
                 if row["event"] == models.EVENT_BOOK_ONLY)
    assert event["book"] == "Genesis"
    assert event["accepted"] is False
    assert "text" not in event
    controller.stopDiagnosticSession()


def test_disabling_diagnostics_does_not_change_follow_outcome(
        qapp, data_dir: Path, tmp_path: Path) -> None:
    first_dir = tmp_path / "disabled"
    second_dir = tmp_path / "enabled"
    first_dir.mkdir()
    second_dir.mkdir()
    disabled = AppController(ROOT, first_dir, open_outputs=False)
    enabled = AppController(ROOT, second_dir, open_outputs=False)
    enabled._diagnostics.session_root = tmp_path / "enabled-diagnostics"
    assert _drive_same_follow_sequence(disabled, False) == _drive_same_follow_sequence(enabled, True)


def test_transition_buffer_is_bounded_by_its_capacity() -> None:
    """A long live session must not grow the transition list without limit."""

    session = DiagnosticSession("bounded-transitions", transition_capacity=3)
    for index in range(10):
        session.record_transition({"expected": str(index), "actual": str(index)})
    snapshot = session.stop()
    assert [row["expected"] for row in snapshot["transitions"]] == ["0", "1", "2"]
    assert snapshot["transitionDropped"] == 7
