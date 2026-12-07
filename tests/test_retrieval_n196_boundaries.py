"""N-1.9.6 production-boundary regressions.

These tests exercise the workspace and controller paths, not only the engine
helpers: diagnostic eligibility, the real request/gate lifecycle, and semantic
evidence carried into ``PresentationService``.
"""

from __future__ import annotations

from pathlib import Path

from vsl.application.app import AppController
from vsl.presentation.models import PresentationOrigin
from vsl.retrieval.dispatch import DispatchGate
from vsl.retrieval.engine import RetrievalEngine
from vsl.bench.samples import SAMPLE_VERSES


def _select_reference(controller, reference: str) -> None:
    """The manual list is corpus-backed: query the reference, select its row."""

    controller.workspace.setReferenceQuery(reference)
    assert controller.workspace.select(0) is True


ROOT = Path(__file__).resolve().parents[1]


def _controller(data_dir: Path) -> AppController:
    return AppController(ROOT, data_dir, open_outputs=False)


def _row(**overrides) -> dict:
    row = {
        "kind": "retrieval",
        "id": "John.3.16",
        "reference": "John 3:16",
        "text": "For God so loved the world...",
        "translation": "KJV",
        "path": "reference",
        "confidence": 1.0,
        "hasConfidence": True,
        "selected": False,
        "current": False,
        "index": -1,
    }
    row.update(overrides)
    return row


class _StaticEngine:
    """Small engine double used only to create a mixed eligibility result."""

    def __init__(self, rows: list[dict]) -> None:
        self.gate = DispatchGate()
        self._rows = rows

    def status(self) -> dict:
        return {}

    def search(self, query: str, *, utterance: int | None = None) -> dict:
        return {
            "ok": bool(self._rows),
            "query": query,
            "path": "reference",
            "source": "test",
            "confidence": None,
            "autoEligible": None,
            "reason": "hit" if self._rows else "no-match",
            "candidates": [dict(row) for row in self._rows],
        }


class _SupersedingEngine(_StaticEngine):
    """Simulates a newer request starting while an older search is running."""

    workspace = None

    def search(self, query: str, *, utterance: int | None = None) -> dict:
        assert self.workspace is not None
        self.workspace.beginRequest(900)
        return super().search(query, utterance=utterance)


# ------------------------------------------------------------------ eligibility


def test_love_1_is_diagnostic_and_not_automatically_promoted(qapp, data_dir: Path):
    controller = _controller(data_dir)
    before = controller.presentation.revision

    assert controller.searchScriptures("love 1") is True
    rows = controller.workspace.retrievalRows
    assert rows
    assert rows[0]["id"] == "Luke.1.1"
    assert rows[0]["autoEligible"] is False
    assert controller.workspace.selectedId == ""
    assert controller.workspace.hasSelection is False
    assert controller.workspace.liveVerses == []
    assert controller.workspace.detections == []
    assert controller.presentation.revision == before


def test_manual_presentation_of_an_ineligible_diagnostic_is_allowed(qapp, data_dir: Path):
    controller = _controller(data_dir)
    controller.searchScriptures("love 1")
    row = dict(controller.workspace.retrievalRows[0])
    original = dict(row)

    before = controller.presentation.revision
    assert controller.presentRow(row) is True
    assert controller.presentation.revision == before + 1
    assert controller.presentation.reference == "Luke 1:1"
    assert row["autoEligible"] is False
    assert row["confidence"] is None
    assert row["hasConfidence"] is False
    assert original == row


def test_automatic_presentation_rejects_missing_or_false_eligibility(qapp, data_dir: Path):
    controller = _controller(data_dir)
    controller.searchScriptures("put off the old man")
    row = dict(controller.workspace.retrievalRows[0])
    before = controller.presentation.revision

    # A word-for-word quotation is now eligible on its own merits; a caller
    # that strips or forges the flag still gets no automatic presentation.
    row.pop("autoEligible", None)
    assert controller.presentAutomatic(row) is False
    row["autoEligible"] = None
    assert controller.presentAutomatic(row) is False
    assert controller.presentation.revision == before

    row["autoEligible"] = False
    assert controller.presentAutomatic(row) is False
    assert controller.presentation.revision == before


def test_automatic_presentation_accepts_an_eligible_reference(qapp, data_dir: Path):
    controller = _controller(data_dir)
    controller.searchScriptures("John 3:16")
    row = dict(controller.workspace.retrievalRows[0])
    assert row["autoEligible"] is True
    before = controller.presentation.revision

    assert controller.presentAutomatic(row) is True
    assert controller.presentation.revision == before + 1
    assert controller.presentation.reference == "John 3:16"


def test_workspace_selects_only_an_eligible_row(qapp, data_dir: Path):
    first = _row(id="A.1.1", reference="A 1:1", autoEligible=False)
    second = _row(id="B.1.1", reference="B 1:1", autoEligible=True)
    engine = _StaticEngine([first, second])
    from vsl.application.workspace import WorkspaceState

    workspace = WorkspaceState(engine=engine)
    assert workspace.runRetrieval("mixed") is True
    assert [row["autoEligible"] for row in workspace.retrievalRows] == [False, True]
    assert workspace.selectedId == "B.1.1"
    assert workspace.liveVerses[0]["id"] == "B.1.1"
    assert "A.1.1" not in [row["id"] for row in workspace.liveVerses]


def test_repeated_workspace_search_does_not_duplicate_an_accepted_live_row(qapp, data_dir: Path):
    controller = _controller(data_dir)
    engine = _StaticEngine([_row(autoEligible=True)])
    controller.workspace._engine = engine
    assert controller.workspace.runRetrieval("same") is True
    assert controller.workspace.runRetrieval("same") is True
    assert [row["id"] for row in controller.workspace.liveVerses] == ["John.3.16"]
    assert len(controller.workspace.detections) == 1


# ---------------------------------------------------------------- dispatch


def test_production_searches_use_distinct_request_ids_and_clean_up(qapp, data_dir: Path):
    workspace = _controller(data_dir).workspace
    assert workspace.runRetrieval("love 1") is True
    first_id = workspace.lastRequestId
    first_state = workspace.lastGateState
    assert first_id > 0
    assert first_state["streamed"] == "Luke.1.1"

    assert workspace.runRetrieval("love 1") is True
    second_id = workspace.lastRequestId
    assert second_id != first_id
    assert workspace.lastGateState["streamed"] == "Luke.1.1"
    assert workspace._engine.gate.state(first_id) == {}
    assert workspace._engine.gate.state(second_id) == {}


def test_same_request_revision_suppresses_duplicate_emission(qapp, data_dir: Path):
    workspace = _controller(data_dir).workspace
    request_id = workspace.beginRequest()
    assert workspace.runRetrieval("John 3:16", request_id=request_id) is True
    assert workspace.lastGateState["emitted"] == ["reference"]
    assert workspace.runRetrieval("John 3:16", request_id=request_id) is False
    assert workspace.retrievalRows == []
    assert workspace._engine.gate.state(request_id)["streamed"] == "John.3.16"
    workspace.endRequest(request_id)
    assert workspace._engine.gate.state(request_id) == {}


def test_gate_state_does_not_leak_into_a_new_independent_search(qapp, data_dir: Path):
    workspace = _controller(data_dir).workspace
    assert workspace.runRetrieval("John 3:16") is True
    assert workspace.runRetrieval("Psalms 23:1") is True
    assert workspace.lastRequestId > 1
    assert workspace.lastGateState["direct"] is True
    assert workspace._engine.gate._claims == {}


def test_stale_result_is_discarded_when_a_new_request_supersedes_it(qapp, data_dir: Path):
    workspace = _controller(data_dir).workspace
    engine = _SupersedingEngine([_row(autoEligible=True)])
    engine.workspace = workspace
    workspace._engine = engine

    assert workspace.runRetrieval("old") is False
    assert workspace.retrievalRows == []
    assert workspace.hasSelection is False


def test_two_different_production_searches_are_independent(qapp, data_dir: Path):
    workspace = _controller(data_dir).workspace
    assert workspace.runRetrieval("John 3:16") is True
    first_id = workspace.lastRequestId
    assert workspace.runRetrieval("Psalms 23:1") is True
    second_id = workspace.lastRequestId
    assert first_id != second_id
    assert workspace.retrievalRows[0]["id"] == "Psalms.23.1"
    assert workspace._engine.gate.state(first_id) == {}
    assert workspace._engine.gate.state(second_id) == {}


def test_production_auto_reaches_semantic_before_arbitration(qapp, data_dir: Path):
    workspace = _controller(data_dir).workspace
    assert workspace.runRetrieval("God demonstrated his love for us at the cross") is True
    assert workspace.retrievalPath == "semantic"
    assert workspace.retrievalRows[0]["id"] == "Romans.5.8"
    assert workspace.lastGateState["semantic_query"] == (
        "God demonstrated his love for us at the cross")
    assert workspace.lastGateState["emitted"] == ["semantic"]


def test_cross_path_emission_is_suppressed_in_the_workspace_engine(qapp, data_dir: Path):
    workspace = _controller(data_dir).workspace
    request_id = workspace.beginRequest()
    first = workspace._engine.search("put off the old man with his deeds",
                                     path="shingle", utterance=request_id)
    second = workspace._engine.search("put off the old man with his deeds",
                                      path="text", utterance=request_id)
    assert first["ok"] is True
    assert second["ok"] is False
    assert "cross-path" in second["reason"]
    workspace.endRequest(request_id)


# --------------------------------------------------------------- evidence


def _present_semantic(controller: AppController, query: str) -> dict:
    result = RetrievalEngine().search(query, path="semantic")
    assert result["ok"] is True
    row = dict(result["candidates"][0])
    # Semantic rows now carry an explicit threshold decision, never "unknown";
    # a manual presentation does not depend on it either way.
    assert row["autoEligible"] in (True, False)
    assert controller.presentManualRow(row) is True
    return row


def test_psalm_23_identity_survives_presentation(qapp, data_dir: Path):
    controller = _controller(data_dir)
    row = _present_semantic(controller, "Psalm 23:1")
    service = controller.presentation

    assert service.reference == "Psalms 23:1"
    assert service.semanticId == "Psalm.23.1"
    assert service.semanticRow == 18642
    assert service.semanticLabel == "Psalm"
    assert service.canonicalBookId == "Psalms"
    assert service.corpusRow == 14236
    assert service.corpusVerseId == "Psalms.23.1"
    assert service.presentationId == "Psalms.23.1"
    assert service.evidence["semanticId"] == "Psalm.23.1"
    assert service.hasEvidence is True


def test_song_of_solomon_identity_survives_presentation(qapp, data_dir: Path):
    controller = _controller(data_dir)
    _present_semantic(controller, "Song Of Solomon 1:1")
    service = controller.presentation

    assert service.reference == "Solomon's Song 1:1"
    assert service.semanticId == "Song Of Solomon.1.1"
    assert service.semanticRow == 19189
    assert service.semanticLabel == "Song Of Solomon"
    assert service.canonicalBookId == "Solomon's Song"
    assert service.corpusRow == 17538
    assert service.corpusVerseId == "Solomon's Song.1.1"
    assert service.presentationId == "Solomon's Song.1.1"


def test_evidence_survives_clear_black_restore_and_theme_change(qapp, data_dir: Path):
    controller = _controller(data_dir)
    _present_semantic(controller, "Psalm 23:1")
    service = controller.presentation
    expected = dict(service.evidence)

    service.blackAll()
    assert service.evidence == expected
    service.clearAll()
    assert service.evidence == expected
    service.restoreAll()
    assert service.evidence == expected
    controller.themes.select(1)
    assert service.evidence == expected


def test_ordinary_manual_verse_has_no_synthetic_evidence(qapp, data_dir: Path):
    controller = _controller(data_dir)
    _select_reference(controller, SAMPLE_VERSES[1].reference)
    assert controller.sendSelected() is True
    service = controller.presentation
    assert service.evidence is None
    assert service.semanticId is None
    assert service.hasEvidence is False


def test_evidence_origin_enum_is_explicit(qapp):
    assert PresentationOrigin.MANUAL.value == "manual"
    assert PresentationOrigin.AUTOMATIC.value == "automatic"
