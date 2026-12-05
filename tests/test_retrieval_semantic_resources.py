"""Semantic retrieval against the installed VSL semantic pack.

These tests read the embeddings pack (pack ``embeddings`` 2.0.2: 31 078 x 768
float32, embeddinggemma-300m q4 ONNX) and fail on a changed file: the SHA-256
values live in ``tests/fixtures/semantic_manifest.json``.

Every expected verse below is what the matrix returns for the NKJV text of that
verse, not an invented answer. Skip, never soften, when the pack or the ONNX
runtime is absent.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from vsl.retrieval import book_names, semantic
from vsl.retrieval.corpus import corpus
from vsl.retrieval.engine import RetrievalEngine

FIXTURE = Path(__file__).with_name("fixtures") / "semantic_manifest.json"
MISSING = semantic.missing_resources()

pytestmark = pytest.mark.skipif(
    bool(MISSING), reason=f"semantic pack not installed ({len(MISSING)} files)"
)

runtime_available = True
try:  # the pack can be present while the optional runtimes are not
    import onnxruntime  # noqa: F401
    import tokenizers  # noqa: F401
except Exception:  # noqa: BLE001
    runtime_available = False


@pytest.fixture(scope="module")
def index():
    if not runtime_available:
        pytest.skip("onnxruntime/tokenizers are not installed")
    state = semantic.index()
    assert state.ensure(), state.reason
    yield state
    semantic.unload()


def test_manifest_matches_the_versioned_fixture(index):
    recorded = json.loads(FIXTURE.read_text(encoding="utf-8"))
    live = index.manifest()
    assert live["rows"] == recorded["rows"] == 31_078
    assert live["dim"] == recorded["dim"] == 768
    assert live["matrix_bytes"] == recorded["matrix_bytes"] == 95_471_616
    assert live["size_ok"] is True
    assert live["output"] == recorded["output"] == "sentence_embedding"
    for role, entry in recorded["files"].items():
        assert live["files"][role]["bytes"] == entry["bytes"], role
        assert live["files"][role]["sha256"] == entry["sha256"], role


def test_pack_version_is_recorded(index):
    pack = index.manifest()["pack"]
    if pack is None:
        # semantic/state.json is written by the pack installer. A source
        # checkout has no installer record, so the honest result is "no pack
        # record"; fabricating one would make this test prove nothing.
        pytest.skip("no pack installer state in this source tree (semantic/state.json absent)")
    assert pack["pack_id"] == "embeddings"
    assert pack["version"] == "2.0.2"


def test_mapping_covers_every_matrix_row(index):
    """The stripped map must still map each row to the right corpus verse.

    The N-1.14.3 audit found the map carries no Bible text (hence 3,078,838 bytes
    instead of the 13,016,978-byte extraction), so its size alone proves nothing.
    This checks the property retrieval depends on: row ``i`` in the matrix is
    verse ``id`` in the corpus, with contiguous indices and no duplicates.
    """

    from vsl.retrieval import semantic as semantic_module

    path = Path(index.root) / semantic_module.RESOURCES["map"]
    entries = json.loads(path.read_text(encoding="utf-8"))["verses"]
    assert len(entries) == 31_078
    assert sorted(entry["index"] for entry in entries) == list(range(31_078))
    parsed = semantic_module.read_map(path)
    assert sorted(parsed["original"]) == list(range(31_078))
    # The stripped map carries no verse text; the matrix row count is the
    # authority and the ids must still resolve to the right corpus verses.
    assert all(texts == {} for texts in parsed["texts"])
    assert index.verse_id(0) == "Numbers.13.4"
    store = corpus("kjv")
    for entry in entries[:500] + entries[-500:]:
        record = store.record_for_id(entry["id"])
        assert record is not None, entry["id"]
        assert (record.chapter, record.verse) == (entry["chapter"], entry["verse"])
        assert book_names.corpus_name(entry["book"]) == record.book


def test_matrix_rows_are_unit_length(index):
    """Stored rows are L2-normalised, so inner product == cosine."""

    matrix = index._matrix
    for row in (0, 1, 15_539, 31_077):
        assert float(np.linalg.norm(np.asarray(matrix[row]))) == pytest.approx(1.0, abs=1e-3)


def test_query_embedding_comes_from_the_pooled_output(index):
    vector = index.embed("For God so loved the world")
    assert vector is not None and vector.shape == (768,)
    assert float(np.linalg.norm(vector)) == pytest.approx(1.0, abs=1e-3)
    assert index.embed_ms > 0


@pytest.mark.parametrize("query,expected", [
    ("For God so loved the world that He gave His only begotten Son", "John.3.16"),
    ("The LORD is my shepherd; I shall not want.", "Psalm.23.1"),
    ("I can do all things through Christ who strengthens me.", "Philippians.4.13"),
])
def test_matrix_ranks_the_verses_text_first(index, query, expected):
    payload = index.search(query, limit=5)
    assert payload["ok"] is True, payload.get("reason")
    assert payload["candidates"][0]["id"] == expected


def test_no_phantom_ids_and_scores_are_ordered(index):
    store = corpus("kjv")
    payload = index.search("I can do all things through Christ who strengthens me", limit=10)
    scores = [item["similarity"] for item in payload["candidates"]]
    assert scores == sorted(scores, reverse=True)
    for item in payload["candidates"]:
        assert store.record_for_id(item["id"]) is not None, item["id"]
        assert 0.0 <= item["score"] <= 1.0


def test_matrix_row_zero_is_not_a_corpus_position(index):
    """Regression: row 0 is Numbers 13:4, not the corpus's first verse."""

    assert index.verse_id(0) == "Numbers.13.4"
    assert index.record(0) == ("Numbers", 13, 4)
    assert corpus("kjv").by_row(0).id == "Genesis.1.1"


def test_engine_maps_a_semantic_hit_through_the_semantic_book_names(index):
    """``Psalm`` must reach the corpus's ``Psalms`` records."""

    text = "The LORD is my shepherd; I shall not want."
    result = RetrievalEngine().search(text, path="semantic", top_k=3)
    assert result["ok"] is True
    assert result["path"] == "semantic"
    first = result["candidates"][0]
    assert first["id"] == "Psalms.23.1"
    assert first["reference"] == "Psalms 23:1"
    assert first["kind"] == "retrieval"
    assert first["text"].startswith("The LORD is my shepherd")


def test_missing_pack_still_reports_missing_with_the_pack_present(index, tmp_path):
    """A wrong root must not silently fall back to the installed pack."""

    empty = semantic.SemanticIndex(tmp_path)
    assert empty.ensure() is False
    assert empty.reason == "resources-missing"
    assert empty.search("love")["ok"] is False
