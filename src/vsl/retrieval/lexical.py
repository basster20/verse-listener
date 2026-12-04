"""Text retrieval — BM25 over the bundled corpus.

Documents are canonical verses normalised with the same rule as shingle
retrieval (alphanumerics and whitespace kept, everything else becomes one
space). Tokens are split on whitespace and lower-cased for matching only, so
ranking is case-insensitive.

Scoring is Okapi BM25 with ``k1 = 1.2`` and ``b = 0.75``. ``mode="fuzzy"``
ranks by BM25; ``mode="exact"`` requires the normalised query as a contiguous
phrase. The index is built lazily on the first text query and kept for the
process.
"""

from __future__ import annotations

import math
import threading
from collections import Counter

import numpy as np

from .corpus import Corpus, corpus
from .shingle import normalise

K1 = 1.2
B = 0.75
#: Confidence saturation for a BM25 score. [INFERRED calibration]
CONFIDENCE_SCALE = 6.0


def tokens(text: str) -> list[str]:
    return normalise(text).lower().split()


class LexicalIndex:
    """Inverted index with BM25 scoring for one corpus."""

    def __init__(self, store: Corpus) -> None:
        self.translation = store.translation
        self.rows = len(store.records)
        postings: dict[str, list[tuple[int, int]]] = {}
        lengths = np.zeros(self.rows, dtype=np.int32)
        phrases: list[str] = []
        for row, record in enumerate(store.records):
            words = tokens(record.text)
            lengths[row] = len(words)
            phrases.append(" ".join(words))
            for word, count in Counter(words).items():
                postings.setdefault(word, []).append((row, count))
        self.lengths = lengths
        self.average = float(lengths.mean()) if self.rows else 0.0
        self.phrases = phrases
        self.terms: dict[str, tuple[np.ndarray, np.ndarray, float]] = {}
        for word, entries in postings.items():
            owners = np.fromiter((row for row, _ in entries), dtype=np.int32,
                                 count=len(entries))
            counts = np.fromiter((count for _, count in entries), dtype=np.float32,
                                 count=len(entries))
            df = float(owners.size)
            idf = math.log(1.0 + (self.rows - df + 0.5) / (df + 0.5))
            self.terms[word] = (owners, counts, idf)

    # ------------------------------------------------------------------ search

    def search(self, text: str, limit: int = 10, mode: str = "fuzzy") -> list[dict]:
        words = tokens(text)
        if not words:
            return []
        if mode == "exact":
            needle = " ".join(words)
            hits = [row for row, phrase in enumerate(self.phrases) if needle in phrase]
            return [{"row": row, "score": 1.0, "confidence": 1.0, "matched": 1}
                    for row in hits[: max(1, int(limit))]]

        scores = np.zeros(self.rows, dtype=np.float32)
        seen: dict[str, None] = {}
        for word in words:
            if word in seen:
                continue
            seen[word] = None
            entry = self.terms.get(word)
            if entry is None:
                continue
            owners, counts, idf = entry
            doc_len = self.lengths[owners].astype(np.float32)
            norm = K1 * (1.0 - B + B * doc_len / (self.average or 1.0))
            weight = idf * (counts * (K1 + 1.0)) / (counts + norm)
            scores[owners] += weight.astype(np.float32)
        if not scores.any():
            return []
        order = np.argsort(-scores, kind="stable")[: max(1, int(limit))]
        best = float(scores[order[0]]) or 1.0
        rows = []
        for row in order:
            value = float(scores[row])
            if value <= 0:
                break
            rows.append({
                "row": int(row),
                "score": round(value, 4),
                "confidence": round(min(1.0, value / (value + CONFIDENCE_SCALE)), 4),
                "matched": sum(1 for word in seen if word in self.terms
                               and row in self.terms[word][0]),
                "relative": round(value / best, 4),
            })
        return rows

    def report(self) -> dict:
        return {
            "translation": self.translation,
            "verses": self.rows,
            "terms": len(self.terms),
            "average_tokens": round(self.average, 2),
            "k1": K1,
            "b": B,
            "backend": "bm25-memory",
        }


_lock = threading.Lock()
_indexes: dict[str, LexicalIndex] = {}


def index_for(translation: str = "kjv") -> LexicalIndex:
    key = (translation or "kjv").lower()
    hit = _indexes.get(key)
    if hit is not None:
        return hit
    with _lock:
        if key in _indexes:
            return _indexes[key]
        built = LexicalIndex(corpus(key))
        _indexes[key] = built
        return built


def search(text: str, translation: str = "kjv", limit: int = 10,
           mode: str = "fuzzy") -> list[dict]:
    if not str(text or "").strip():
        return []
    return index_for(translation).search(text, limit, mode)


def unload() -> None:
    with _lock:
        _indexes.clear()
