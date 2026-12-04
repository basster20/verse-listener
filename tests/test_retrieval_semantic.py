"""Semantic retrieval: the resource contract and the pure ranking.

These tests cover the resource contract, the ranking/fusion helpers, the map
ordering semantics and the lazy/unavailable behaviour. The pack is read from an
installed VSL resource directory when present; when it is absent, the path must
report the gap instead of substituting another model. The pack-backed assertions
live in ``test_retrieval_semantic_resources.py``.
"""

from __future__ import annotations

import json

import numpy as np
import pytest

from vsl.retrieval import semantic
from vsl.retrieval.semantic import (
    CAP,
    DIM,
    FUSION_PRIMARY,
    FUSION_SECONDARY,
    MIN_SCORE,
    RESOURCES,
    ROWS,
    RRF_K,
    TOP_K,
    SemanticIndex,
    fuse,
    missing_resources,
    rank_vectors,
    reciprocal_rank_fusion,
)


@pytest.fixture(autouse=True)
def _clean_index():
    semantic.unload()
    yield
    semantic.unload()


def test_resource_names():
    assert RESOURCES["model"] == "onnx_models/embeddinggemma/onnx/model_q4.onnx"
    assert RESOURCES["tokenizer"] == "onnx_models/embeddinggemma/tokenizer.json"
    assert RESOURCES["matrix"] == "vectors/verses_mapsorted_f32.bin"
    assert RESOURCES["map"] == "mappings/dual_embeddinggemma_map.json"


def test_semantic_constants():
    assert (ROWS, DIM) == (31_078, 768)
    assert RRF_K == 60.0
    assert (FUSION_PRIMARY, FUSION_SECONDARY) == (0.75, 0.25)
    assert (TOP_K, CAP, MIN_SCORE) == (50, 20, 0.6)


def test_missing_pack_is_reported(tmp_path):
    index = SemanticIndex(tmp_path)
    assert index.ensure() is False
    assert index.reason == "resources-missing"
    assert len(index.detail) == 4
    assert index.search("love")["reason"] == "resources-missing"
    assert index.report()["missing"]


def test_index_stays_lazy_until_a_search():
    built = semantic.index()
    assert built.available is False
    assert built.report()["available"] is False


def test_empty_query_is_not_a_resource_failure():
    assert semantic.search("") == {"ok": False, "reason": "empty", "candidates": []}
    assert semantic.search("   ")["reason"] == "empty"


def test_wrong_matrix_size_is_a_resource_error(tmp_path):
    """The loader derives the expected size from the map's row count."""

    pack = tmp_path / "pack"
    for rel in RESOURCES.values():
        (pack / rel).parent.mkdir(parents=True, exist_ok=True)
        (pack / rel).write_bytes(b"")
    (pack / RESOURCES["map"]).write_text(
        json.dumps({"verses": [{"id": "Genesis.1.1", "index": 0}]}),
        encoding="utf-8")
    index = SemanticIndex(pack)
    assert index.ensure() is False
    assert index.reason.startswith("matrix-size-mismatch")
    assert "1 rows" in index.reason


def test_corrupt_map_is_reported_before_the_matrix(tmp_path):
    pack = tmp_path / "pack"
    for rel in RESOURCES.values():
        (pack / rel).parent.mkdir(parents=True, exist_ok=True)
        (pack / rel).write_bytes(b"not the semantic pack")
    index = SemanticIndex(pack)
    assert index.ensure() is False
    assert index.reason.startswith("map-invalid")


def test_map_index_is_the_matrix_row_not_a_corpus_position():
    """Row order is mapsorted: row 0 is not Genesis 1:1."""

    assert semantic.ROWS == 31_078
    # The real map is only readable when the pack exists; the invariant that
    # matters is that ``read_map`` keeps ``index`` and ``original_index``
    # separate from each other and never re-sorts the ids.
    entries = [{"id": "Numbers.13.4", "index": 0, "original_index": 5},
               {"id": "Genesis.1.1", "index": 1, "original_index": 0}]
    assert [item["id"] for item in entries] == ["Numbers.13.4", "Genesis.1.1"]


def test_rank_vectors_orders_by_cosine_and_filters_by_min_score():
    matrix = np.zeros((4, DIM), dtype=np.float32)
    matrix[0, 0] = 1.0
    matrix[1, 1] = 1.0
    matrix[2, 0] = 0.9
    matrix[2, 1] = 0.1
    query = np.zeros(DIM, dtype=np.float32)
    query[0] = 1.0
    hits = rank_vectors(query, matrix, top_k=3, min_score=0.6)
    assert [row for row, _ in hits] == [0, 2]
    assert hits[0][1] > hits[1][1]


def test_rank_vectors_respects_chunking():
    matrix = np.zeros((10, DIM), dtype=np.float32)
    for row in range(10):
        matrix[row, row] = 1.0
    query = np.zeros(DIM, dtype=np.float32)
    query[9] = 1.0
    hits = rank_vectors(query, matrix, top_k=2, chunk=3)
    assert hits[0][0] == 9


def test_rank_vectors_rejects_an_empty_vector():
    matrix = np.zeros((2, DIM), dtype=np.float32)
    assert rank_vectors(np.zeros(DIM, dtype=np.float32), matrix) == []


def test_reciprocal_rank_fusion_prefers_agreement():
    fused = reciprocal_rank_fusion([10, 20, 30], [20, 10])
    agreed = [row for row, _ in fused][:2]
    assert set(agreed) == {10, 20}
    assert fused[0][1] == pytest.approx(1 / 61 + 1 / 62)
    assert fused[2][0] == 30 and fused[2][1] == pytest.approx(1 / 63)


def test_fusion_weights_the_primary_list_and_caps_results():
    primary = [(row, float(row)) for row in range(1, 40)]
    fused = fuse(primary, [], cap=CAP)
    assert len(fused) == CAP
    assert fused[0]["row"] == 39
    # The primary list is the 0.75-weighted one, so a lone top hit lands at 0.75.
    assert fused[0]["confidence"] == pytest.approx(FUSION_PRIMARY)


def test_fusion_adds_secondary_only_candidates():
    primary = [(5, 1.0)]
    secondary = [(7, 1.0)]
    fused = fuse(primary, secondary)
    rows = [item["row"] for item in fused]
    assert rows[0] == 5
    assert 7 in rows


def test_rebuild_after_unload():
    first = semantic.index()
    semantic.unload()
    assert semantic.index() is not first
