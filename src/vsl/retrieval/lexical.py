"""Text retrieval — BM25 over the bundled corpus.

Documents are canonical verses normalised with the same rule as shingle
retrieval (alphanumerics and whitespace kept, everything else becomes one
space). Tokens are split on whitespace and lower-cased for matching only, so
ranking is case-insensitive.

Scoring is Okapi BM25 with ``k1 = 1.2`` and ``b = 0.75``. ``mode="fuzzy"``
ranks by BM25; ``mode="exact"`` requires the normalised query as a contiguous
phrase. The index is built lazily on the first text query and kept in the bounded
LRU working set shared with the corpus and shingle caches.
"""

from __future__ import annotations

import math
import threading
from array import array
from collections import Counter, OrderedDict

import numpy as np

from .cache import cached, remember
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
        # Postings are stored as one compressed-sparse-row block rather than a
        # dict of per-word arrays built from (row, count) tuples.  The tuple
        # build allocated ~600k small Python objects per edition; the allocator
        # kept those pages after the build (~45 MB RSS per edition).  The
        # compact ``array`` buffers below hold machine ints, not objects.
        vocab: dict[str, int] = {}
        term_ids = array("i")
        owners = array("i")
        counts = array("H")
        lengths = np.zeros(self.rows, dtype=np.int32)
        phrases: list[str] = []
        for row, record in enumerate(store.records):
            words = tokens(record.text)
            lengths[row] = len(words)
            phrases.append(" ".join(words))
            for word, count in Counter(words).items():
                term_ids.append(vocab.setdefault(word, len(vocab)))
                owners.append(row)
                counts.append(min(count, 65535))
        self.lengths = lengths
        self.average = float(lengths.mean()) if self.rows else 0.0
        self.phrases = phrases
        self.vocab = vocab
        ids = np.frombuffer(term_ids, dtype=np.int32)
        # A stable sort keeps rows ascending inside each term, which is the
        # order the per-word arrays had and lets ``matched`` binary-search.
        order = np.argsort(ids, kind="stable")
        self._owners = np.frombuffer(owners, dtype=np.int32)[order].copy()
        self._counts = np.frombuffer(counts, dtype=np.uint16)[order].astype(np.float32)
        df = np.bincount(ids, minlength=len(vocab))
        self._indptr = np.zeros(len(vocab) + 1, dtype=np.int64)
        np.cumsum(df, out=self._indptr[1:])
        # Same float64 expression per term as before; read back as a Python
        # float so float32 scoring promotes exactly as it did.
        self._idf = [math.log(1.0 + (self.rows - float(value) + 0.5) / (float(value) + 0.5))
                     for value in df.tolist()]

    def _postings(self, word: str) -> tuple[np.ndarray, np.ndarray, float] | None:
        tid = self.vocab.get(word)
        if tid is None:
            return None
        start, end = int(self._indptr[tid]), int(self._indptr[tid + 1])
        return self._owners[start:end], self._counts[start:end], self._idf[tid]

    def _contains(self, word: str, row: int) -> bool:
        entry = self._postings(word)
        if entry is None:
            return False
        owners = entry[0]
        position = int(np.searchsorted(owners, row))
        return position < owners.size and int(owners[position]) == row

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
            entry = self._postings(word)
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
                "matched": sum(1 for word in seen if self._contains(word, int(row))),
                "relative": round(value / best, 4),
            })
        return rows

    def report(self) -> dict:
        return {
            "translation": self.translation,
            "verses": self.rows,
            "terms": len(self.vocab),
            "average_tokens": round(self.average, 2),
            "k1": K1,
            "b": B,
            "backend": "bm25-memory",
        }


_lock = threading.Lock()
_indexes: OrderedDict[str, LexicalIndex] = OrderedDict()


def index_for(translation: str = "kjv") -> LexicalIndex:
    key = (translation or "kjv").lower()
    with _lock:
        hit = cached(_indexes, key)
        if hit is not None:
            return hit
        built = LexicalIndex(corpus(key))
        remember(_indexes, key, built)
        return built


def search(text: str, translation: str = "kjv", limit: int = 10,
           mode: str = "fuzzy") -> list[dict]:
    if not str(text or "").strip():
        return []
    return index_for(translation).search(text, limit, mode)


def unload() -> None:
    with _lock:
        _indexes.clear()
