"""Semantic retrieval — embeddinggemma resources, vector scan and fusion.

VSL loads an optional semantic resource bundle with this layout:

* ``onnx_models/embeddinggemma/onnx/model_q4.onnx``
* ``onnx_models/embeddinggemma/tokenizer.json``
* ``vectors/verses_mapsorted_f32.bin``
* ``mappings/dual_embeddinggemma_map.json``

The loader parses the verse map first and validates the matrix against the
map's row count (``rows * 768`` float32 values). The session's tensor names are
``input_ids``, ``attention_mask`` and ``sentence_embedding``. The shipped graph
already pools and L2-normalises the sentence embedding, so the metric is an
inner product and no pooling is done here. Verse records beside the matrix are
rendered as ``book.chapter.verse`` (see :func:`SemanticIndex.record`).

The fusion constants are RRF ``k = 60.0``, list weighting ``0.75``/``0.25``,
secondary scoring ``1.5``/``2.5``, ``topK = 50`` before fusion, cap ``20``
after, and a default ``minScore`` of ``0.6``. The matrix is translation-agnostic:
each row fuses the NKJV and NLT embeddings of one verse id
(``method: dual_translation_fusion``, ``reduction_factor: 0.5``), so the
translation argument selects display text downstream rather than filtering rows.

An optional semantic pack is resolved under the application resource root
(``<resource-root>/semantic`` or ``VSL_SEMANTIC_ROOT``); when it is absent the
path reports ``resources-missing`` and never substitutes another model.
Importing this module is free: numpy is imported here, ``onnxruntime`` and
``tokenizers`` only when a search actually runs.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import threading
import time
from pathlib import Path

import numpy as np

ROWS = 31_078
DIM = 768
BYTES_PER_ROW = DIM * 4
RRF_K = 60.0
FUSION_PRIMARY = 0.75
FUSION_SECONDARY = 0.25
SECONDARY_SCALE = 1.5
SECONDARY_OFFSET = 2.5
TOP_K = 50
CAP = 20
MIN_SCORE = 0.6
CHUNK = 4096

#: The semantic resource layout, relative to the resource root.
RESOURCES = {
    "model": "onnx_models/embeddinggemma/onnx/model_q4.onnx",
    "tokenizer": "onnx_models/embeddinggemma/tokenizer.json",
    "matrix": "vectors/verses_mapsorted_f32.bin",
    "map": "mappings/dual_embeddinggemma_map.json",
}

#: The model's pooled output, exposed by the model graph beside the resource paths.
EMBEDDING_OUTPUT = "sentence_embedding"

_ENV_VARS = ("VSL_SEMANTIC_ROOT",)


class ResourcesMissing(RuntimeError):
    """Raised when the semantic resource pack is absent or incomplete."""

    def __init__(self, root: str, missing: list[str]) -> None:
        self.root = root
        self.missing = missing
        super().__init__(f"semantic resources missing under {root}: {', '.join(missing)}")


def resource_root(explicit: str | Path | None = None) -> Path:
    """Where the semantic pack lives, in documented probe order.

    Explicit root, the environment override, then the application resource
    root. VSL never reads another application's installation or user data.
    """

    if explicit:
        return Path(explicit)
    for name in _ENV_VARS:
        value = os.environ.get(name)
        if value:
            return Path(value)
    app_root = (Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
                if getattr(sys, "frozen", False)
                else Path(__file__).resolve().parents[3])
    for candidate in (app_root / "semantic", app_root / "assets" / "semantic"):
        if (candidate / RESOURCES["map"]).is_file():
            return candidate
    return app_root / "semantic"


def missing_resources(root: str | Path | None = None) -> list[str]:
    base = resource_root(root)
    return [rel for rel in RESOURCES.values() if not (base / rel).is_file()]


def sha256_file(path: Path, chunk: int = 1 << 20) -> str:
    """Content hash of one resource file (integrity manifest, never hot path)."""

    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(chunk), b""):
            digest.update(block)
    return digest.hexdigest()


# ------------------------------------------------------------- pure ranking


def normalise_rows(matrix: np.ndarray) -> np.ndarray:
    """L2-normalise rows so a dot product is cosine similarity. [INFERRED]"""

    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    return matrix / np.maximum(norms, 1e-12)


def rank_vectors(query: np.ndarray, matrix: np.ndarray, *, top_k: int = TOP_K,
                 min_score: float = MIN_SCORE, chunk: int = CHUNK) -> list[tuple[int, float]]:
    """Chunked cosine scan: the shape a 31 078 x 768 store permits."""

    vector = np.asarray(query, dtype=np.float32).reshape(-1)
    norm = float(np.linalg.norm(vector))
    if not np.isfinite(norm) or norm <= 0:
        return []
    vector = vector / norm
    best: list[tuple[int, float]] = []
    for start in range(0, matrix.shape[0], chunk):
        block = np.asarray(matrix[start: start + chunk], dtype=np.float32)
        scores = block @ vector
        take = min(int(top_k), scores.size)
        top = np.argpartition(-scores, take - 1)[:take]
        for offset in top:
            score = float(scores[offset])
            if score >= min_score:
                best.append((start + int(offset), score))
    best.sort(key=lambda item: -item[1])
    return best[: int(top_k)]


def reciprocal_rank_fusion(primary: list[int], secondary: list[int],
                           k: float = RRF_K) -> list[tuple[int, float]]:
    """RRF with the configured ``k = 60``; ties keep first-seen order."""

    scores: dict[int, float] = {}
    for ranking in (primary, secondary):
        for rank, item in enumerate(ranking, start=1):
            scores[item] = scores.get(item, 0.0) + 1.0 / (rank + k)
    return sorted(scores.items(), key=lambda item: -item[1])


def fuse(primary: list[tuple[int, float]], secondary: list[tuple[int, float]],
         *, cap: int = CAP) -> list[dict]:
    """Fuse two candidate lists with the configured weights and truncate.

    List A is the vector ranking; list B is the secondary (hashbrown) list whose
    scoring constants were ``1.5``/``2.5``. Both are normalised to 0..1 before
    the ``0.75``/``0.25`` blend so a raw cosine and a raw secondary score cannot
    be compared directly.
    """

    def normalised(items: list[tuple[int, float]]) -> dict[int, float]:
        if not items:
            return {}
        peak = max(value for _, value in items) or 1.0
        return {key: value / peak for key, value in items}

    left, right = normalised(primary), normalised(secondary)
    order = list(dict.fromkeys([key for key, _ in primary] + [key for key, _ in secondary]))
    blended = []
    for key in order:
        score = FUSION_PRIMARY * left.get(key, 0.0) + FUSION_SECONDARY * right.get(key, 0.0)
        if key in right and key not in left:
            score += SECONDARY_SCALE / (SECONDARY_OFFSET + len(blended) + 1)
        blended.append((key, score))
    blended.sort(key=lambda item: -item[1])
    return [{"row": key, "score": round(score, 6), "confidence": round(min(1.0, score), 4)}
            for key, score in blended[: int(cap)]]


# ------------------------------------------------------------------- the map


def read_map(path: Path) -> dict:
    """Parse the dual map into its three views.

    ``index`` is the **matrix row** and is what a search result refers to.
    ``original_index`` restores the id-ordered list the rows were shuffled out
    of, which is *not* canonical Bible order either. Neither ordering may be
    used as a corpus position, so the ids are kept explicitly.
    """

    with open(path, encoding="utf-8") as handle:
        payload = json.load(handle)
    entries = payload.get("verses") if isinstance(payload, dict) else payload
    if not isinstance(entries, list):
        raise ValueError("dual map has no verse list")
    rows = [str(item.get("id") or "") for item in entries]
    order = []
    for position, item in enumerate(entries):
        original = item.get("original_index")
        order.append(int(original) if isinstance(original, int) else position)
    if any(not row for row in rows):
        raise ValueError("dual map entry without an id")
    return {
        "rows": rows,
        "original": order,
        "texts": [dict(item.get("translations") or {}) for item in entries],
    }


# ------------------------------------------------------------------- the index


class SemanticIndex:
    """Lazy ONNX + vector-matrix index over the semantic resource pack."""

    def __init__(self, root: str | Path | None = None) -> None:
        self.root = resource_root(root)
        self.available = False
        self.reason = "resources-missing"
        self.detail: list[str] = missing_resources(self.root)
        self.rows = 0
        self.dim = DIM
        self.output_name = ""
        self._matrix: np.ndarray | None = None
        self._session = None
        self._tokenizer = None
        self._ids: list[str] = []
        self._order: list[int] = []
        self._row_of: dict[str, int] = {}
        self.load_ms = 0.0
        self.embed_ms = 0.0
        self._load_lock = threading.Lock()

    # ------------------------------------------------------------------ load

    def ensure(self) -> bool:
        """Load the pack once, in the required validation order.

        Resource presence, then the map (which yields the row count), then the
        matrix size check against ``rows * 768 * 4``, then the runtimes. A
        mis-sized matrix is a resource problem and is reported as one even when
        ``onnxruntime``/``tokenizers`` happen to be absent.
        """

        if self.available:
            return True
        # The startup prewarm and a live search may both arrive here; only one
        # may load the tokenizer/ONNX session (each ~70-90 MB).
        with self._load_lock:
            return self._ensure_locked()

    def _ensure_locked(self) -> bool:
        if self.available:
            return True
        if self.detail:
            self.reason = "resources-missing"
            return False
        started = time.perf_counter()
        try:
            parsed = read_map(self.root / RESOURCES["map"])
        except Exception as exc:  # noqa: BLE001 - reported, never raised
            self.reason = f"map-invalid: {exc.__class__.__name__}"
            return False
        rows = len(parsed["rows"])
        matrix_path = self.root / RESOURCES["matrix"]
        expected = rows * BYTES_PER_ROW
        try:
            size = matrix_path.stat().st_size
        except OSError as exc:
            self.reason = f"load-failed: {exc.__class__.__name__}"
            return False
        if size != expected:
            self.reason = f"matrix-size-mismatch: {size} != {expected} ({rows} rows)"
            return False
        try:
            import onnxruntime
            from tokenizers import Tokenizer
        except Exception as exc:  # noqa: BLE001 - reported to the caller
            self.reason = f"runtime-missing: {exc.__class__.__name__}"
            return False
        try:
            self._matrix = np.memmap(matrix_path, dtype=np.float32, mode="r",
                                     shape=(rows, DIM))
            self._tokenizer = Tokenizer.from_file(str(self.root / RESOURCES["tokenizer"]))
            self._session = onnxruntime.InferenceSession(
                str(self.root / RESOURCES["model"]),
                providers=["CPUExecutionProvider"],
            )
        except Exception as exc:  # noqa: BLE001 - never crash retrieval
            self.reason = f"load-failed: {exc.__class__.__name__}: {exc}"
            self._matrix = None
            return False
        names = [item.name for item in self._session.get_outputs()]
        self.output_name = EMBEDDING_OUTPUT if EMBEDDING_OUTPUT in names else names[0]
        self._ids = parsed["rows"]
        self._order = parsed["original"]
        self._row_of = {verse_id: row for row, verse_id in enumerate(self._ids)}
        self.available = True
        self.reason = "ready"
        self.rows = rows
        self.load_ms = round((time.perf_counter() - started) * 1000.0, 3)
        return True

    # ---------------------------------------------------------------- search

    def embed(self, query: str) -> np.ndarray | None:
        """Query embedding from the model's pooled ``sentence_embedding``.

        The tensor name is ``sentence_embedding`` and the shipped
        graph returns it already pooled and unit-norm, so no mean pooling is
        applied. A graph without that output falls back to token-mask mean
        pooling; the shipped graph already returns the pooled sentence
        embedding.
        """

        if not self.ensure():
            return None
        started = time.perf_counter()
        encoding = self._tokenizer.encode(str(query or ""))
        ids = np.asarray([encoding.ids], dtype=np.int64)
        mask = np.asarray([encoding.attention_mask], dtype=np.int64)
        feeds = {"input_ids": ids}
        available = {item.name for item in self._session.get_inputs()}
        if "attention_mask" in available:
            feeds["attention_mask"] = mask
        if "token_type_ids" in available:
            feeds["token_type_ids"] = np.zeros_like(ids)
        names = [item.name for item in self._session.get_outputs()]
        outputs = self._session.run(None, feeds)
        chosen = outputs[names.index(self.output_name)] if self.output_name in names \
            else outputs[0]
        hidden = np.asarray(chosen, dtype=np.float32)
        if hidden.ndim == 3:
            weights = mask[0][:, None].astype(np.float32)
            pooled = (hidden[0] * weights).sum(axis=0) / max(1.0, float(weights.sum()))
        else:
            pooled = hidden.reshape(-1)
        self.embed_ms = round((time.perf_counter() - started) * 1000.0, 3)
        return pooled

    def search(self, query: str, limit: int = 10, min_score: float = MIN_SCORE,
               secondary: list[dict] | None = None) -> dict:
        if not str(query or "").strip():
            return {"ok": False, "reason": "empty", "candidates": []}
        if not self.ensure():
            return {"ok": False, "reason": self.reason, "detail": self.detail,
                    "candidates": []}
        vector = self.embed(query)
        hits = rank_vectors(vector, self._matrix, top_k=TOP_K, min_score=min_score)
        if not hits:
            return {"ok": True, "reason": "no-match", "candidates": []}
        second = []
        for rank, item in enumerate(secondary or []):
            row = self.row_for(str(item.get("id") or ""))
            if row is not None:
                second.append((row, float(item.get("score") or 0.0)))
        fused = fuse([(row, score) for row, score in hits], second, cap=CAP)
        similarity = dict(hits)
        rows = []
        for item in fused[: max(1, int(limit))]:
            record = self.record(item["row"])
            if record is None:
                continue
            rows.append({
                "row": item["row"],
                "id": self._ids[item["row"]],
                "book": record[0],
                "chapter": record[1],
                "verse": record[2],
                "score": item["score"],
                "confidence": item["confidence"],
                "similarity": round(float(similarity.get(item["row"], 0.0)), 6),
            })
        return {"ok": True, "reason": "hit", "candidates": rows,
                "rows": self.rows, "dim": self.dim, "output": self.output_name}

    # ------------------------------------------------------------------ maps

    def record(self, row: int) -> tuple[str, int, int] | None:
        """``book.chapter.verse`` for one matrix row, or ``None``."""

        if not 0 <= row < len(self._ids):
            return None
        parts = str(self._ids[row]).rsplit(".", 2)
        if len(parts) != 3:
            return None
        try:
            return parts[0], int(parts[1]), int(parts[2])
        except ValueError:
            return None

    def verse_id(self, row: int) -> str | None:
        if not 0 <= row < len(self._ids):
            return None
        return self._ids[row]

    def row_for(self, verse_id: str) -> int | None:
        return self._row_of.get(str(verse_id))

    def original_order(self) -> list[int]:
        """``original_index`` of every row, in row order."""

        return list(self._order)

    def manifest(self) -> dict:
        """Integrity record of the semantic pack (hashes on demand only)."""

        base = self.root
        files = {}
        for role, rel in RESOURCES.items():
            path = base / rel
            entry: dict = {"path": rel, "present": path.is_file()}
            if entry["present"]:
                try:
                    entry["bytes"] = path.stat().st_size
                    entry["sha256"] = sha256_file(path)
                except OSError as exc:
                    entry["error"] = exc.__class__.__name__
            files[role] = entry
        matrix = files.get("matrix", {})
        size = matrix.get("bytes")
        rows = self.rows or ROWS
        state_path = base.parent / "state.json"
        pack = None
        if state_path.is_file():
            try:
                payload = json.loads(state_path.read_text(encoding="utf-8"))
                pack = (payload.get("packs") or {}).get("embeddings")
            except (OSError, ValueError):
                pack = None
        return {
            "root": str(base),
            "files": files,
            "rows": rows,
            "dim": DIM,
            "matrix_bytes": size,
            "expected_bytes": rows * BYTES_PER_ROW,
            "size_ok": size == rows * BYTES_PER_ROW,
            "output": self.output_name or EMBEDDING_OUTPUT,
            "pack": pack,
        }

    def report(self) -> dict:
        return {
            "available": self.available,
            "reason": self.reason,
            "root": str(self.root),
            "missing": list(self.detail),
            "rows": self.rows,
            "dim": self.dim,
            "output": self.output_name,
            "load_ms": round(self.load_ms, 2),
            "embed_ms": round(self.embed_ms, 2),
            "constants": {"rrf_k": RRF_K, "top_k": TOP_K, "cap": CAP,
                          "min_score": MIN_SCORE},
        }


_lock = threading.Lock()
_index: SemanticIndex | None = None


def index(root: str | Path | None = None) -> SemanticIndex:
    global _index
    if _index is not None:
        return _index
    with _lock:
        if _index is None:
            _index = SemanticIndex(root)
        return _index


def search(query: str, limit: int = 10, min_score: float = MIN_SCORE,
           secondary: list[dict] | None = None) -> dict:
    return index().search(query, limit, min_score, secondary)


def unload() -> None:
    global _index
    with _lock:
        _index = None
