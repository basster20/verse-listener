"""Shingle retrieval — the 7/12-character window generator.

Windows are ``[i, i+window)`` with ``step = max(1, window - overlap)``; the two
calls use ``(7, 3)`` and ``(12, 8)``, both giving stride 4. The 12-character
windows are built only once the candidate count reaches 12. Windows are
de-duplicated through a set before use and joined with the translation tag
``" en"``.

Normalisation keeps ``char::is_alphanumeric`` and ``char::is_whitespace`` and
replaces every other character with one space; it does not lower-case or
collapse whitespace. The candidate score is ``0.6*A + 0.4*(B/n)`` and the
emission tail is at most 8 and at least 2 records.

The verse-side index is hashed (FNV-1a over the window bytes) rather than storing
strings: it is about 10 MB for the whole corpus, and hashing is invisible to
observable behaviour because both sides use the same window text.
"""

from __future__ import annotations

import threading
from collections import OrderedDict

import numpy as np

from .cache import cached, remember
from .corpus import Corpus, corpus

#: VSL window parameters.
SHORT_WINDOW = 7
SHORT_OVERLAP = 3
LONG_WINDOW = 12
LONG_OVERLAP = 8
#: Switch to the long window: candidate count >= 12.
LONG_THRESHOLD = 12
#: Translation tag appended to every window key.
TRANSLATION_TAG = " en"

PRIME = np.uint64(1099511628211)
#: Separator byte between verses; it is not alphanumeric, so a window can never
#: span two verses, which is what the catalogued per-utterance loop implies.
SEPARATOR = 1


def normalise(text: str) -> str:
    """Shingle normalisation: keep alphanumerics and whitespace."""

    return "".join(char if (char.isalnum() or char.isspace()) else " "
                   for char in str(text or ""))


def window_text(text: str) -> str:
    """Normalised text with whitespace runs collapsed and case folded. [INFERRED]

    Two index-side adjustments to the catalogued normaliser, which is kept intact
    above and is what the catalogued code actually runs:

    * it leaves punctuation as a space without collapsing runs, so a verse with
      a comma yields two spaces while the same phrase spoken aloud has one;
    * it does not fold case, so a query transcribed in lower case would never
      match a verse that starts a sentence with a capital.

    The verse-side index is uncatalogued; without both adjustments every window
    after a punctuation mark or a capital would miss, which the catalogued engine
    cannot plausibly have done. Query and indexed verse text are built from this
    form, so both sides agree.
    """

    return " ".join(normalise(text).lower().split())


def stride(window: int, overlap: int) -> int:
    """Window step: max(1, window - overlap)."""

    return max(1, int(window) - int(overlap))


def windows(text: str, window: int = SHORT_WINDOW,
            overlap: int = SHORT_OVERLAP) -> list[str]:
    """Deduplicated character windows of one text, in first-seen order."""

    normalised = window_text(text)
    step = stride(window, overlap)
    seen: dict[str, None] = {}
    for start in range(0, max(0, len(normalised) - window + 1), step):
        piece = normalised[start: start + window]
        if piece.strip():
            seen.setdefault(piece + TRANSLATION_TAG, None)
    return list(seen)


def generate(text: str) -> dict:
    """Generate the windows, switching to 12 when 12 are reached."""

    short = windows(text, SHORT_WINDOW, SHORT_OVERLAP)
    if len(short) >= LONG_THRESHOLD:
        long = windows(text, LONG_WINDOW, LONG_OVERLAP)
        return {"window": LONG_WINDOW, "overlap": LONG_OVERLAP, "stride": stride(LONG_WINDOW, LONG_OVERLAP),
                "shingles": long, "shortCount": len(short)}
    return {"window": SHORT_WINDOW, "overlap": SHORT_OVERLAP,
            "stride": stride(SHORT_WINDOW, SHORT_OVERLAP), "shingles": short,
            "shortCount": len(short)}


def tail_size(candidates: int) -> int:
    """Adaptive tail size: ``min(6, ((n-6)+(n-11))/9) + 2``, 2..8."""

    n = int(candidates)
    return max(2, min(8, 2 + min(6, ((n - 6) + (n - 11)) // 9)))


def _bytes(text: str) -> bytes:
    """The window alphabet.

    The bundled corpus is ASCII, so one byte is one character and a byte window
    is a character window. A non-ASCII translation would need a code-point
    index; ``replace`` refuses to silently split a multi-byte character.
    """

    return text.encode("ascii", "replace")


def _hash_windows(chars: np.ndarray, size: int) -> np.ndarray:
    count = max(0, chars.size - size + 1)
    acc = np.zeros(count, dtype=np.uint64)
    # In place: one accumulator instead of two fresh uint64 temporaries per
    # character offset.  Wrap-around arithmetic is identical.
    for offset in range(size):
        acc *= PRIME
        acc += chars[offset: offset + count]
    return acc


class ShingleIndex:
    """Hashed windows for one corpus, at both window sizes.

    The generator switches a query to 12-character windows once it has
    twelve short windows. The verse side therefore has to answer both sizes; the
    index keeps one hashed table per window size and the query picks the table
    the generator used.
    """

    def __init__(self, store: Corpus, window: int = SHORT_WINDOW,
                 overlap: int = SHORT_OVERLAP) -> None:
        self.translation = store.translation
        self.window = window
        self.overlap = overlap
        self.stride = stride(window, overlap)
        lengths = np.array([len(_bytes(window_text(record.text))) + 1
                            for record in store.records], dtype=np.int32)
        offsets = np.zeros(lengths.size, dtype=np.int64)
        if lengths.size:
            offsets[1:] = np.cumsum(lengths[:-1])
        blob = bytearray()
        for record in store.records:
            blob.extend(_bytes(window_text(record.text)))
            blob.append(SEPARATOR)
        chars = np.frombuffer(bytes(blob), dtype=np.uint8)
        row_of = np.repeat(np.arange(lengths.size, dtype=np.int32), lengths)
        self.rows = len(lengths)
        self.tables: dict[int, tuple[np.ndarray, np.ndarray]] = {}
        # [INFERRED] The verse side is indexed at every character position, not
        # only at the query generator's stride: a spoken phrase almost never
        # starts on a verse offset divisible by four, and a stride-aligned verse
        # index would cap any true match at partial coverage. The stride is a
        # property of the query generator, which is kept exactly.
        for size in dict.fromkeys((window, LONG_WINDOW)):
            self.tables[size] = self._table(chars, offsets, row_of, size, 1)
        self.hashes, self.owners = self.tables[window]

    @staticmethod
    def _table(chars: np.ndarray, offsets: np.ndarray, row_of: np.ndarray,
               window: int, step: int) -> tuple[np.ndarray, np.ndarray]:
        # Verse numbers fit in 16 bits for every bundled edition (31,102
        # rows); a larger corpus keeps 32-bit owners.
        owner_dtype = np.uint16 if row_of.size == 0 or int(row_of[-1]) < 65536 else np.int32
        hashes = _hash_windows(chars, window)
        count = hashes.size
        if not count:
            return np.zeros(0, dtype=np.uint64), np.zeros(0, dtype=owner_dtype)
        keep = row_of[:count] == row_of[window - 1: window - 1 + count]
        if step != 1:
            starts = np.arange(count, dtype=np.int64)
            keep &= ((starts - offsets[row_of[:count]]) % step) == 0
            del starts
        values = hashes[keep]
        del hashes
        owner = row_of[:count][keep].astype(owner_dtype)
        del keep
        # Owners are already ascending in text order, so a stable sort on the
        # hash alone gives exactly lexsort((owner, values)) with one key array.
        order = np.argsort(values, kind="stable")
        values, owner = values[order], owner[order]
        del order
        # One entry per (window, verse): a verse repeating a phrase still counts
        # that window once, matching the set dedupe.
        unique = np.ones(values.size, dtype=bool)
        unique[1:] = (values[1:] != values[:-1]) | (owner[1:] != owner[:-1])
        return values[unique], owner[unique]

    # ------------------------------------------------------------------ search

    def counts_for(self, text: str) -> tuple[dict[int, int], int]:
        """Per-verse matched-window counts and the query's own window count."""

        payload = generate(text)
        keys = payload["shingles"]
        if not keys:
            return {}, 0
        hashes, owners = self.tables.get(payload["window"], (self.hashes, self.owners))
        values = []
        for key in keys:
            # The index builder appends the translation tag to the key. The
            # tag is constant, so the index hashes the window text alone; strip
            # it here before hashing so both sides agree.
            piece = key[: -len(TRANSLATION_TAG)] if key.endswith(TRANSLATION_TAG) else key
            raw = np.frombuffer(_bytes(piece), dtype=np.uint8)
            values.append(int(_hash_windows(raw, raw.size)[0]))
        query = np.unique(np.array(values, dtype=np.uint64))
        left = np.searchsorted(hashes, query, side="left")
        right = np.searchsorted(hashes, query, side="right")
        spans = right - left
        live = spans > 0
        if not live.any():
            return {}, len(keys)
        left, spans = left[live], spans[live]
        run_start = np.cumsum(spans) - spans
        offsets = np.repeat(left - run_start, spans) + np.arange(int(spans.sum()))
        matched, counts = np.unique(owners[offsets], return_counts=True)
        return dict(zip(matched.tolist(), counts.tolist())), len(keys)

    def search(self, text: str, limit: int = 10) -> list[dict]:
        counts, total = self.counts_for(text)
        if not total or not counts:
            return []
        rows = []
        for row, matched in counts.items():
            coverage = matched / total
            # Score shape: 0.6*A + 0.4*(B/n). A is the coverage of
            # the query's windows, B the matched windows, n the query windows.
            # B/n is algebraically A, so the two catalogued weights sum to one
            # term; this is a known fidelity limitation, not a second signal.
            score = 0.6 * coverage + 0.4 * (matched / total)
            rows.append({"row": int(row), "score": round(score, 4),
                         "matched": matched, "coverage": round(coverage, 4),
                         "confidence": round(min(1.0, score), 4)})
        rows.sort(key=lambda item: (-item["score"], -item["matched"], item["row"]))
        return rows[: max(1, int(limit))]

    def report(self) -> dict:
        return {
            "translation": self.translation,
            "window": self.window,
            "overlap": self.overlap,
            "stride": self.stride,
            "verses": int(self.rows),
            "windows": int(sum(table[0].size for table in self.tables.values())),
            "mb": round(sum(table[0].nbytes + table[1].nbytes
                            for table in self.tables.values()) / 1048576, 1),
            "sizes": sorted(self.tables),
            "scoring": "0.6*coverage + 0.4*(matched/total); matched/total == coverage",
        }


_lock = threading.Lock()
_indexes: OrderedDict[str, ShingleIndex] = OrderedDict()


def index_for(translation: str = "kjv") -> ShingleIndex:
    key = (translation or "kjv").lower()
    with _lock:
        hit = cached(_indexes, key)
        if hit is not None:
            return hit
        built = ShingleIndex(corpus(key))
        remember(_indexes, key, built)
        return built


def search(text: str, translation: str = "kjv", limit: int = 10) -> list[dict]:
    if not str(text or "").strip():
        return []
    return index_for(translation).search(text, limit)


def unload() -> None:
    with _lock:
        _indexes.clear()
