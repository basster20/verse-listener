"""N-1.10 acceptance: VSL Nemotron streaming integration.

Coverage is deliberately layered, and the layers are named so a reader can tell
what was actually exercised:

* **protocol unit** — adapter/policy/coordinator against recorded event shapes;
* **production boundary** — the real ``WorkspaceState``, ``RetrievalEngine``,
  request identity and ``presentAutomatic`` eligibility;
* **QML** — the operator panel loads and exposes the listening controls;
* **runtime** — model/runtime identity only when the model artifacts are
  installed. Actual inference is proven by
  ``bench_out/n110_nemotron/run_n110.py``, not by a mocked socket here.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt, QUrl
from PySide6.QtQuick import QQuickView
from PySide6.QtTest import QTest

from vsl import asr
from vsl.application.app import AppController
from vsl.asr import capture, nemo_asr
from vsl.asr.adapter import FINAL, PARTIAL, TranscriptAdapter
from vsl.asr.coordinator import StreamingRetrievalCoordinator
from vsl.asr.policy import RetrievalDecision, RetrievalTriggerPolicy
from vsl.asr.service import AsrService
from vsl.retrieval.reference import REFERENCE_INVALID, classify_reference

ROOT = Path(__file__).resolve().parents[1]
QML = ROOT / "qml"


def _raw(kind: str, text: str, *, segment: int = 1, sequence: int = 1,
         session: str = "session-a", language: str = "en-US") -> dict:
    return {
        "type": kind,
        "text": text,
        "session_id": session,
        "segment_id": segment,
        "sequence": sequence,
        "language": language,
        "timestamp": time.monotonic(),
    }


def _event(text: str, kind: str = PARTIAL, *, utterance: str = "u1",
           revision: int = 1, timestamp: float = 100.0):
    from vsl.asr.adapter import TranscriptEvent

    return TranscriptEvent(
        kind=kind, text=text, session_id="s", utterance_id=utterance,
        segment_id=1, revision=revision, sequence=revision,
        timestamp=timestamp,
    )


def _controller(data_dir: Path) -> AppController:
    return AppController(ROOT, data_dir, open_outputs=False)


# ------------------------------------------------------------------ adapter


def test_partial_hypotheses_are_revisions_of_one_utterance() -> None:
    adapter = TranscriptAdapter()
    first = adapter.ingest(_raw(PARTIAL, "Turn to Romans", sequence=1))
    second = adapter.ingest(_raw(PARTIAL, "Turn to Romans chapter five", sequence=2))
    third = adapter.ingest(_raw(PARTIAL, "Turn to Romans chapter five verse eight",
                                sequence=3))

    assert first and second and third
    assert first.utterance_id == second.utterance_id == third.utterance_id
    assert (first.revision, second.revision, third.revision) == (1, 2, 3)
    assert adapter.partial_text == "Turn to Romans chapter five verse eight"
    assert adapter.final_text == ""


def test_delta_text_is_never_duplicated_by_the_adapter() -> None:
    adapter = TranscriptAdapter()
    adapter.ingest(_raw(PARTIAL, "For God so loved", sequence=1))
    adapter.ingest(_raw(PARTIAL, "For God so loved the world", sequence=2))
    assert adapter.partial_text == "For God so loved the world"
    assert adapter.partial_text.count("For God so loved") == 1


def test_identical_partial_is_suppressed() -> None:
    adapter = TranscriptAdapter()
    adapter.ingest(_raw(PARTIAL, "Romans eight", sequence=1))
    assert adapter.ingest(_raw(PARTIAL, "Romans eight", sequence=2)) is None
    assert adapter.snapshot()["duplicates"] == 1


def test_final_commits_and_late_partial_cannot_overwrite() -> None:
    adapter = TranscriptAdapter()
    adapter.ingest(_raw(PARTIAL, "Turn to Romans eight", sequence=1))
    final = adapter.ingest(_raw(FINAL, "Turn to Romans eight verse twenty eight.",
                                sequence=2))
    late = adapter.ingest(_raw(PARTIAL, "Turn to Romans eight verse", sequence=3))

    assert final and final.final
    assert late is None
    assert adapter.final_text == "Turn to Romans eight verse twenty eight."
    assert adapter.partial_text == ""
    assert adapter.snapshot()["late"] == 1


def test_late_sequence_order_is_rejected() -> None:
    adapter = TranscriptAdapter()
    adapter.ingest(_raw(PARTIAL, "The Lord is my shepherd", sequence=5))
    assert adapter.ingest(_raw(PARTIAL, "The Lord", sequence=4)) is None


def test_committed_finals_are_bounded_for_a_long_session() -> None:
    adapter = TranscriptAdapter()
    for segment in range(1, 251):
        adapter.ingest(_raw(FINAL, f"verse {segment}", segment=segment,
                            sequence=segment))
    assert len(adapter.finals) == 200
    assert len(adapter._finalized) == 200
    assert adapter.finals[0]["text"] == "verse 51"


def test_new_segment_is_a_new_logical_utterance() -> None:
    adapter = TranscriptAdapter()
    one = adapter.ingest(_raw(PARTIAL, "Romans eight", segment=1, sequence=1))
    adapter.ingest(_raw(FINAL, "Romans eight", segment=1, sequence=2))
    two = adapter.ingest(_raw(PARTIAL, "Romans eight", segment=2, sequence=3))

    assert one and two
    assert one.utterance_id != two.utterance_id
    assert two.revision == 1
    assert adapter.partial_text == "Romans eight"
    assert len(adapter.finals) == 1


def test_new_session_resets_utterance_identity() -> None:
    adapter = TranscriptAdapter()
    one = adapter.ingest(_raw(PARTIAL, "Psalm twenty three", session="a", sequence=1))
    two = adapter.ingest(_raw(PARTIAL, "Psalm twenty three", session="b", sequence=1))
    assert one and two
    assert one.utterance_id != two.utterance_id
    assert two.session_id == "b"


def test_empty_unknown_and_non_text_events_are_ignored() -> None:
    adapter = TranscriptAdapter()
    assert adapter.ingest({}) is None
    assert adapter.ingest(_raw(PARTIAL, "   ")) is None
    assert adapter.ingest({"type": "session.updated"}) is None
    assert adapter.snapshot()["accepted"] == 0


def test_transcript_helpers_expose_partial_in_the_full_text() -> None:
    adapter = TranscriptAdapter()
    adapter.ingest(_raw(PARTIAL, "Genesis one", segment=1, sequence=1))
    adapter.ingest(_raw(FINAL, "Genesis one.", segment=1, sequence=2))
    adapter.ingest(_raw(PARTIAL, "In the beginning", segment=2, sequence=3))
    assert adapter.transcript == "Genesis one. In the beginning"
    assert adapter.final_text == "Genesis one."


def test_event_payload_does_not_invent_confidence() -> None:
    adapter = TranscriptAdapter()
    event = adapter.ingest(_raw(PARTIAL, "John three sixteen", sequence=1))
    assert event is not None
    assert "confidence" not in event.as_dict()


# ------------------------------------------------------------------- policy


def test_incomplete_reference_does_not_run_the_fast_path() -> None:
    policy = RetrievalTriggerPolicy()
    decision = policy.decide(_event("Turn to Romans chapter five"), now=100.0)
    assert decision.path != "reference"
    assert decision.run is False


def test_complete_reference_partial_runs_direct_reference() -> None:
    policy = RetrievalTriggerPolicy()
    decision = policy.decide(_event("Turn to Romans chapter eight verse twenty eight"),
                             now=100.0)
    assert decision.run is True
    assert decision.path == "reference"
    assert decision.allow_presentation is True


def test_short_partial_waits_for_stability() -> None:
    policy = RetrievalTriggerPolicy(stable_seconds=0.65)
    event = _event("the Lord is my shepherd I shall not want", revision=1)
    assert policy.decide(event, now=100.0).run is False
    later = _event("the Lord is my shepherd I shall not want", revision=2)
    decision = policy.decide_stable(later, now=100.7)
    assert decision.run is True
    assert decision.path == "auto"
    # A stable partial may present; the engine's per-row eligibility (an
    # exact reference, or a match over the operator's threshold) decides.
    assert decision.allow_presentation is True


def test_unchanged_query_is_suppressed_even_with_new_punctuation() -> None:
    policy = RetrievalTriggerPolicy()
    first = policy.decide(_event("Turn to Romans chapter eight verse twenty eight",
                                 revision=1), now=100.0)
    policy.record(first)
    repeat = policy.decide(_event("Turn to Romans chapter eight verse twenty eight.",
                                  revision=2), now=100.2)
    assert repeat.run is False
    assert "unchanged" in repeat.reason


def test_new_utterance_with_identical_text_runs_again() -> None:
    policy = RetrievalTriggerPolicy()
    first = policy.decide(_event("Romans eight verse twenty eight", utterance="u1",
                                 revision=1), now=100.0)
    policy.record(first)
    second = policy.decide(_event("Romans eight verse twenty eight", utterance="u2",
                                  revision=1), now=101.0)
    assert second.run is True
    assert second.path == "reference"


def test_final_transcript_is_always_eligible_for_a_new_query() -> None:
    policy = RetrievalTriggerPolicy()
    decision = policy.decide(_event("For God so loved the world", kind=FINAL,
                                    revision=3), now=100.0)
    assert decision.run is True
    assert decision.path == "auto"
    assert decision.allow_presentation is True


def test_out_of_range_reference_is_not_a_direct_trigger() -> None:
    attempt = classify_reference("Psalm 32:15", "kjv", "en")
    assert attempt.status == REFERENCE_INVALID
    policy = RetrievalTriggerPolicy()
    decision = policy.decide(_event("Psalm 32:15", revision=1), now=100.0)
    assert decision.path != "reference"


def test_older_revision_is_never_processed() -> None:
    policy = RetrievalTriggerPolicy()
    policy.decide(_event("Romans eight verse twenty eight", revision=4), now=100.0)
    decision = policy.decide(_event("Romans eight verse twenty nine", revision=3),
                             now=100.1)
    assert decision.run is False


def test_tiny_transcript_is_ignored() -> None:
    policy = RetrievalTriggerPolicy()
    assert policy.decide(_event("amen", revision=1), now=100.0).run is False


# -------------------------------------------------------------- coordinator


class FakeWorkspace:
    def __init__(self, rows: list[dict] | None = None) -> None:
        self.rows = list(rows or [])
        self.reason = ""
        self.calls: list[tuple] = []
        self.ended: list[int] = []
        self.current = True
        self._id = 0

    def beginRequest(self) -> int:
        self._id += 1
        return self._id

    def runRetrievalPath(self, text: str, path: str = "auto",
                         request_id: int | None = None) -> bool:
        self.calls.append((text, path, request_id))
        return bool(self.rows)

    @property
    def retrievalRows(self) -> list[dict]:
        return list(self.rows)

    @property
    def retrievalReason(self) -> str:
        return self.reason

    def isCurrentRequest(self, request_id: int) -> bool:
        return self.current

    def endRequest(self, request_id: int) -> None:
        self.ended.append(int(request_id))


def _row(identity: str = "Romans.8.28", eligible: bool = True) -> dict:
    return {"id": identity, "reference": "Romans 8:28", "text": "And we know…",
            "kind": "retrieval", "autoEligible": eligible}


def test_coordinator_reuses_one_request_for_one_utterance() -> None:
    workspace = FakeWorkspace([_row()])
    coordinator = StreamingRetrievalCoordinator(workspace)
    decision = RetrievalDecision(True, "reference", "Romans 8:28", "fast", True)
    coordinator.handle(_event("Romans 8:28", revision=1), decision)
    coordinator.handle(_event("Romans 8:28", revision=2), decision)
    assert [call[2] for call in workspace.calls] == [1, 1]


def test_coordinator_allocates_a_new_request_for_a_new_utterance() -> None:
    workspace = FakeWorkspace([_row()])
    coordinator = StreamingRetrievalCoordinator(workspace)
    decision = RetrievalDecision(True, "reference", "Romans 8:28", "fast", True)
    coordinator.handle(_event("Romans 8:28", utterance="u1"), decision)
    coordinator.handle(_event("Romans 8:28", utterance="u2"), decision)
    assert [call[2] for call in workspace.calls] == [1, 2]


def test_coordinator_presents_only_an_eligible_row() -> None:
    presented: list[dict] = []
    workspace = FakeWorkspace([_row(eligible=False)])
    coordinator = StreamingRetrievalCoordinator(workspace, present=presented.append)
    decision = RetrievalDecision(True, "auto", "God is love", "final", True)
    activity = coordinator.handle(_event("God is love", kind=FINAL), decision)
    assert presented == []
    assert activity["accepted"]


def test_coordinator_presents_an_eligible_row_once() -> None:
    presented: list[dict] = []

    def present(row: dict) -> bool:
        presented.append(row)
        return True

    workspace = FakeWorkspace([_row()])
    coordinator = StreamingRetrievalCoordinator(workspace, present=present)
    decision = RetrievalDecision(True, "reference", "Romans 8:28", "fast", True)
    first = coordinator.handle(_event("Romans 8:28", revision=1), decision)
    second = coordinator.handle(_event("Romans 8:28", revision=2), decision)
    assert first["presented"] is True
    assert second["presented"] is False
    assert second["duplicate"] is True
    assert len(presented) == 1


def test_coordinator_never_presents_a_stale_request() -> None:
    presented: list[dict] = []
    workspace = FakeWorkspace([_row()])
    workspace.current = False
    coordinator = StreamingRetrievalCoordinator(workspace, present=presented.append)
    decision = RetrievalDecision(True, "reference", "Romans 8:28", "fast", True)
    activity = coordinator.handle(_event("Romans 8:28"), decision)
    assert activity["presented"] is False
    assert presented == []


def test_coordinator_finishes_the_request_on_a_final_event() -> None:
    workspace = FakeWorkspace([_row()])
    coordinator = StreamingRetrievalCoordinator(workspace)
    decision = RetrievalDecision(True, "auto", "God is love", "final", True)
    coordinator.handle(_event("God is love", kind=FINAL), decision)
    assert workspace.ended == [1]


def test_coordinator_records_a_suppressed_decision_without_retrieving() -> None:
    workspace = FakeWorkspace([_row()])
    coordinator = StreamingRetrievalCoordinator(workspace)
    activity = coordinator.handle(
        _event("Romans 8:28"),
        RetrievalDecision(False, "reference", "Romans 8:28", "unchanged direct reference"),
    )
    assert workspace.calls == []
    assert activity["accepted"] is False
    assert "unchanged" in activity["reason"]


def test_coordinator_rejects_events_from_a_replaced_session() -> None:
    workspace = FakeWorkspace([_row()])
    coordinator = StreamingRetrievalCoordinator(workspace)
    decision = RetrievalDecision(True, "reference", "Romans 8:28", "fast", True)
    coordinator.handle(_event("Romans 8:28", utterance="u1"), decision)
    coordinator.handle(_event("Romans 8:28", utterance="u2"), decision)
    assert workspace.ended == [1]


# -------------------------------------------------------- production boundary


def test_workspace_reference_path_preserves_request_identity(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    request = controller.workspace.beginRequest()
    assert controller.workspace.runRetrievalPath("Romans 8:28", "reference",
                                                 request_id=request) is True
    row = controller.workspace.retrievalRows[0]
    assert row["reference"] == "Romans 8:28"
    assert row["requestId"] == request
    assert row["autoEligible"] is True
    assert controller.workspace.isCurrentRequest(request) is True
    controller.workspace.endRequest(request)


def test_invalid_reference_is_rejected_without_substitution(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    request = controller.workspace.beginRequest()
    assert controller.workspace.runRetrievalPath("Psalm 32:15", "reference",
                                                 request_id=request) is False
    assert controller.workspace.retrievalRows == []
    assert "last verse is 11" in controller.workspace.retrievalReason


def test_final_transcript_presents_one_real_passage(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    controller.asr._handle_raw(_raw(FINAL, "Turn with me to Romans chapter eight "
                                          "verse twenty eight", sequence=1))
    assert controller.presentation.reference == "Romans 8:28"
    assert controller.asr.retrievalData.get("presented") is True
    assert controller.workspace.isCurrentRequest(
        int(controller.asr.retrievalData["requestId"])) is True


def test_ordinary_sermon_text_is_not_presented_automatically(qapp,
                                                             data_dir: Path) -> None:
    controller = _controller(data_dir)
    controller.asr._handle_raw(_raw(FINAL, "we will now take the offering",
                                    sequence=1))
    # The engine may return a text candidate, but it must not be eligible and
    # the presentation stays empty rather than falling back to a passage.
    assert controller.presentation.reference == ""
    assert controller.presentation.hasContent is False
    for row in controller.workspace.retrievalRows:
        assert row["autoEligible"] is not True


def test_partial_reference_uses_the_fast_path_and_presents(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    controller.asr._handle_raw(_raw(PARTIAL, "Romans chapter eight verse twenty eight",
                                    sequence=1))
    assert controller.asr.retrievalData.get("path") == "reference"
    assert controller.presentation.reference == "Romans 8:28"


def test_incomplete_partial_does_not_present(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    before = controller.presentation.reference
    controller.asr._handle_raw(_raw(PARTIAL, "Turn to Romans chapter five",
                                    sequence=1))
    assert controller.presentation.reference == before


# -------------------------------------------------------------- service/QML


class FakeListener:
    instances: list["FakeListener"] = []

    def __init__(self, **kwargs) -> None:
        self.kwargs = kwargs
        self.started = False
        self.stopped = False
        self.running_flag = False
        FakeListener.instances.append(self)

    def start(self) -> dict:
        self.started = True
        self.running_flag = True
        return {"ok": True, "starting": True}

    def running(self) -> bool:
        return self.running_flag

    def stop(self, timeout: float = 20.0) -> dict:
        self.stopped = True
        self.running_flag = False
        return {"ok": True, "finalized": 1}


def test_service_start_and_stop_use_one_listener(qapp) -> None:
    FakeListener.instances.clear()
    service = AsrService(None, listener_factory=FakeListener)
    assert service.startListening() is True
    assert service.listening is True
    listener = FakeListener.instances[-1]
    assert listener.started and listener.kwargs["use_mic"] is True
    assert service.stopListening() is True
    deadline = time.monotonic() + 3.0
    while service.phase != "idle" and time.monotonic() < deadline:
        QTest.qWait(20)
    assert listener.stopped is True
    assert service.phase == "idle"


def test_service_reports_a_missing_runtime(monkeypatch, qapp) -> None:
    # The CPU runtime is required on every machine (it is also the GPU
    # fallback), so a missing CPU runtime is what "missing" means.
    monkeypatch.setattr(nemo_asr, "binary_path", lambda: "")
    monkeypatch.setattr(nemo_asr, "cpu_binary_path", lambda: "")
    service = AsrService(None, listener_factory=FakeListener)
    assert service.startListening() is False
    assert service.phase == "error"
    assert "missing" in service.error.lower()


def test_service_microphone_selection_is_locked_while_listening(qapp) -> None:
    service = AsrService(None, listener_factory=FakeListener)
    service._devices = [{"index": 2, "name": "USB Mic"}]
    service._phase = "listening"
    assert service.selectMicrophone(2) is False


def test_service_ignores_duplicate_final_events(qapp) -> None:
    service = AsrService(None, listener_factory=FakeListener)
    service._handle_raw(_raw(FINAL, "Romans eight verse twenty eight", sequence=1))
    before = service.finalTranscript
    service._handle_raw(_raw(FINAL, "Romans eight verse twenty eight", sequence=2))
    assert service.finalTranscript == before


def test_transcript_panel_exposes_the_listening_controls(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    view = QQuickView()
    view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    view.rootContext().setContextProperty("App", controller)
    view.rootContext().setContextProperty("Design", controller.design)
    view.setSource(QUrl.fromLocalFile(str(QML / "Main.qml")))
    assert view.status() == QQuickView.Status.Ready, [e.toString() for e in view.errors()]
    view.resize(1440, 900)
    view.show()
    QTest.qWait(300)
    controller.ui.setFeature("scriptures")
    QTest.qWait(150)

    def walk(item):
        if item is None:
            return
        yield item
        for child in item.childItems():
            if child is not None:
                yield from walk(child)

    names = {item.objectName() for item in walk(view.contentItem())}
    assert {"asrStatus", "asrStartStop", "asrMicrophone", "startupOverlay"} <= names
    status = next(item for item in walk(view.contentItem())
                  if item.objectName() == "asrStatus")
    assert status.property("text") == "Idle"


# ------------------------------------------------------------ runtime assets


@pytest.mark.skipif(not nemo_asr.model_ready(), reason="English model not installed")
def test_production_english_model_identity_is_pinned() -> None:
    assert nemo_asr.MODEL_REPO == "nvidia/nemotron-speech-streaming-en-0.6b"
    assert nemo_asr.MODEL_REVISION == "ebe59e5a817142986528bbbee5dba8db7b38ed50"
    assert nemo_asr.MODEL_NAME == "Nemotron Speech Streaming English 0.6B (Q8_0)"
    assert nemo_asr.MODEL_BYTES == 699_872_960
    assert nemo_asr.MODEL_SHA256 == (
        "d9a01898d2a611c8764e23a1c2f45e70bbd5a425dc4de93692ac951dd603812d"
    )
    assert os.path.getsize(nemo_asr.model_path()) == nemo_asr.MODEL_BYTES


@pytest.mark.skipif(not os.path.isfile(nemo_asr.binary_path()), reason="NeMo-Speech not installed")
def test_managed_runtime_is_present() -> None:
    assert os.path.isfile(nemo_asr.binary_path())
    assert nemo_asr.RUNTIME_VERSION == "0.3.0"
    assert nemo_asr.binary_path().startswith(str(nemo_asr.runtime_directory()))
    assert nemo_asr.WS_URL.endswith("/v1/audio/transcriptions/realtime")


def test_source_labels_and_gate_operands() -> None:
    """The VSL source labels and gate operands are preserved verbatim."""

    from vsl.retrieval.dispatch import (
        CLAIM_OPEN, CLAIM_TAKEN, EVENT_FAST_PATH, EVENT_SEMANTIC, EVENT_SHINGLE,
        path_for_source,
    )

    assert EVENT_SHINGLE == "transcription_shingle"
    assert EVENT_SEMANTIC == "transcription_semantic"
    assert EVENT_FAST_PATH == "transcription_fast_path"
    assert (CLAIM_OPEN, CLAIM_TAKEN) == (0xCC, 0x84)
    assert path_for_source("transcription_verbatim") == "direct"
    assert path_for_source("transcription_context") == "shingle"
    assert path_for_source("transcription") == "semantic"


def test_direct_preempts_shingle_and_semantic() -> None:
    from vsl.retrieval.dispatch import (
        EVENT_FAST_PATH, EVENT_SEMANTIC, EVENT_SHINGLE, DispatchGate,
    )

    gate = DispatchGate()
    gate.begin(1)
    assert gate.claim(1, EVENT_FAST_PATH)[0] is True
    shingle, shingle_reason = gate.claim(1, EVENT_SHINGLE)
    semantic, semantic_reason = gate.claim(1, EVENT_SEMANTIC, "God is love")
    assert shingle is False and "direct reference" in shingle_reason
    assert semantic is False and "direct reference" in semantic_reason


def test_unchanged_semantic_query_is_suppressed() -> None:
    from vsl.retrieval.dispatch import EVENT_SEMANTIC, DispatchGate

    gate = DispatchGate()
    gate.begin(2)
    assert gate.claim(2, EVENT_SEMANTIC, "the Lord is my shepherd", now=10.0)[0]
    again, reason = gate.claim(2, EVENT_SEMANTIC, "the Lord is my shepherd", now=10.5)
    assert again is False
    assert "unchanged query" in reason


def test_emit_dedupe_window() -> None:
    from vsl.retrieval.dispatch import EmitDeduplicator

    dedupe = EmitDeduplicator(350)
    key = dedupe.key(emit_id="e1", source="transcription_shingle", query="God is love",
                     translation="kjv", book="1 John", chapter=4, verse=8, count=3)
    assert dedupe.seen(key, now=5.0) is False
    assert dedupe.seen(key, now=5.2) is True
    assert dedupe.seen(key, now=6.0) is False


def test_previous_nemotron_audio_contract_is_preserved() -> None:
    assert nemo_asr.SAMPLE_RATE == 16_000
    assert nemo_asr.SAMPLE_WIDTH_BYTES == 2
    assert nemo_asr.ENDPOINTING_MS == 800
    assert nemo_asr.MAX_QUEUED_AUDIO_SECONDS == 3.0
    assert nemo_asr.MAX_QUEUED_BLOCKS == 64
    assert nemo_asr.FINALIZE_TIMEOUT == 8.0
    assert capture.BLOCK == 1600
    assert capture.SAMPLE_RATE == 16_000


def test_audio_diagnostics_never_change_windows_settings() -> None:
    status = capture.input_status()
    assert "status" in status
    assert status["status"] in {"available", "no-device", "unavailable"}
    # The report is descriptive only; no setter/registry call exists.
    assert not hasattr(capture, "set_windows_enhancements")


def test_coordinator_does_not_retain_metadata_for_finished_utterances() -> None:
    """N-1.15.3: long listening sessions must not grow coordinator dicts."""
    workspace = FakeWorkspace([_row()])
    coordinator = StreamingRetrievalCoordinator(workspace, present=lambda _row: True)
    decision = RetrievalDecision(True, "auto", "God is love", "final", True)
    for index in range(250):
        coordinator.handle(
            _event("God is love", kind=FINAL, utterance=f"utterance-{index}"),
            decision,
        )

    assert coordinator._requests == {}
    assert len(coordinator._seen_revision) <= 1
    assert len(coordinator._presented) <= 1
