"""The retrieval engine: four paths behind one coordination point.

``search()`` is the operator-facing entry point. It keeps the four paths
separate — each one can be called directly and tested on its own — and only the
coordination in ``path="auto"`` arbitrates them:

1. **direct** — :mod:`vsl.retrieval.reference`, direct reference extraction.
2. **shingle** — 7/12-character windows with the candidate admission gate.
3. **text** — BM25; an exact query phrase keeps priority.
4. **semantic** — embeddinggemma, consulted for non-exact queries before the
   text fallback is allowed to win.

The ordering (direct pre-empts shingle; semantic is gated on a direct reference,
an unchanged query, concurrency and the already-streamed verse) lives in
:class:`vsl.retrieval.dispatch.DispatchGate`, which this module drives when a
caller supplies an utterance id. Invalid, unsupported and ambiguous explicit
references do not fall through to another path.

Every stage is timed separately so the performance report measures the engine
rather than the UI.
"""

from __future__ import annotations

import threading
import time

from . import lexical, semantic, shingle
from .corpus import Corpus, corpus
from .dispatch import (
    CANDIDATE_FLOOR,
    CONFIDENCE_FAST_PATH,
    EVENT_FAST_PATH,
    EVENT_SEMANTIC,
    EVENT_SHINGLE,
    SHINGLE_MIN_CANDIDATES,
    SOURCE_TEXT,
    DispatchGate,
    EmitDeduplicator,
)
from .mapping import map_candidates, merge_consecutive, verse_row
from .reference import (
    FUZZY_CERTAIN,
    REFERENCE_AMBIGUOUS,
    REFERENCE_INVALID,
    REFERENCE_UNSUPPORTED,
    REFERENCE_VALID,
    classify_reference,
)


def _ms(started: float) -> float:
    return round((time.perf_counter() - started) * 1000.0, 3)


def _attempt_payload(attempt) -> dict:
    """Parsed components retained with a rejected reference, for diagnostics."""

    parsed = attempt.reference
    if parsed is None:
        return {"status": attempt.status, "reason": attempt.reason}
    return {
        "status": attempt.status,
        "reason": attempt.reason,
        "book": parsed.book,
        "chapter": parsed.chapter,
        "requestedVerse": parsed.verse,
        "requestedEndVerse": parsed.end_verse,
        "normalised": parsed.normalised,
        "rawQuery": parsed.raw_input,
    }


class RetrievalEngine:
    """Offline Scripture retrieval over one corpus."""

    def __init__(self, translation: str = "kjv", language: str = "en",
                 gate: DispatchGate | None = None,
                 dedupe: EmitDeduplicator | None = None) -> None:
        self.translation = translation
        self.language = language
        self.gate = gate or DispatchGate()
        self.dedupe = dedupe or EmitDeduplicator()
        self._lock = threading.Lock()
        self._generation = 0

    # ------------------------------------------------------------------ state

    def store(self) -> Corpus:
        return corpus(self.translation)

    def status(self) -> dict:
        state = semantic.index()
        return {
            "translation": self.translation,
            "language": self.language,
            "reference": {"patterns": 7, "source": "regex"},
            "shingle": {"window": shingle.SHORT_WINDOW,
                        "overlap": shingle.SHORT_OVERLAP,
                        "stride": shingle.stride(shingle.SHORT_WINDOW,
                                                 shingle.SHORT_OVERLAP),
                        "longWindow": shingle.LONG_WINDOW,
                        "longOverlap": shingle.LONG_OVERLAP,
                        "threshold": shingle.LONG_THRESHOLD},
            "text": {"backend": "bm25-memory", "k1": lexical.K1, "b": lexical.B},
            "semantic": state.report(),
            "corpus": self.store().report(),
        }

    # ----------------------------------------------------------------- search

    def search(self, query: str, path: str = "auto", *, top_k: int = 10,
               min_score: float = semantic.MIN_SCORE, mode: str = "fuzzy",
               utterance: int | None = None) -> dict:
        """Run one query through one path or through the arbitrated ordering."""

        text = str(query or "").strip()
        started = time.perf_counter()
        timings: dict[str, float] = {}
        if not text:
            return self._result(False, text, "none", "", None, "empty", [],
                                timings, started)

        token = self._next_generation()
        attempt = classify_reference(text, self.translation, self.language)
        if attempt.status in (REFERENCE_INVALID, REFERENCE_UNSUPPORTED,
                              REFERENCE_AMBIGUOUS):
            result = self._result(False, text, "reference" if path == "reference" else path,
                                  "", None, attempt.reason, [], timings, started)
            result["referenceStatus"] = attempt.status
            # Keep the requested components even though no verse is produced.
            # A rejected reference is never rewritten as ordinary text.
            result["referenceAttempt"] = _attempt_payload(attempt)
            return self._finish(result, utterance, token, text, timings, started)

        result = None
        if path == "auto":
            result = self._automatic(text, top_k, min_score, mode, utterance, timings,
                                     started)
        else:
            try:
                if path == "reference":
                    result = self._reference(text, timings, started,
                                             claim=utterance is not None,
                                             utterance=utterance)
                elif path == "shingle":
                    result = self._shingles(text, top_k, timings, started,
                                            claim=utterance is not None,
                                            utterance=utterance)
                elif path == "text":
                    result = self._text(text, top_k, mode, timings, started)
                elif path == "semantic":
                    result = self._semantic(text, top_k, min_score, timings, started,
                                            claim=utterance is not None,
                                            utterance=utterance)
            finally:
                if utterance is not None and path == "semantic":
                    self.gate.release(utterance)
        if result is None:
            result = self._result(False, text, path, "", None,
                                  f"unknown retrieval path {path!r}", [], timings, started)
        if attempt.status != REFERENCE_VALID:
            result["referenceStatus"] = attempt.status
        return self._finish(result, utterance, token, text, timings, started)

    # ------------------------------------------------------------- path: auto

    def _automatic(self, text: str, top_k: int, min_score: float, mode: str,
                   utterance: int | None, timings: dict, started: float) -> dict:
        trace: dict[str, dict] = {}

        reference = self._reference(text, timings, started, claim=utterance is not None,
                                    utterance=utterance)
        trace["reference"] = self._trace(reference)
        if reference["ok"]:
            eligible = bool((reference.get("evidence") or {}).get("autoEligible", True))
            return self._arbitrated(
                reference, trace, "reference",
                "exact direct reference" if eligible else
                "fuzzy reference; confidence unavailable")

        attempt = self._shingles(text, top_k, timings, started,
                                 claim=utterance is not None, utterance=utterance)
        trace["shingle"] = self._trace(attempt)
        shingle_tied = bool(attempt["ok"] and self._tied_top(attempt["candidates"]))
        shingle_top_exact = bool(
            attempt["ok"] and self._row_is_exact(text, attempt["candidates"][0]))
        if attempt["ok"] and (not shingle_tied or shingle_top_exact):
            # A tied shingle result is still authoritative when its
            # top candidate contains the exact query phrase; only an unproven
            # tie (e.g. a single short window matching many verses) needs the
            # exact-text check below.
            return self._arbitrated(attempt, trace, "shingle",
                                    "quotation admission gate")

        text_result = self._text(text, top_k, mode, timings, started)
        trace["text"] = self._trace(text_result)
        if text_result["ok"] and self._text_is_exact(text, text_result["candidates"]):
            return self._arbitrated(
                text_result, trace, "text",
                "exact query phrase resolves unproven tied shingle candidates"
                if shingle_tied else "exact query phrase in the candidate")

        state = semantic.index()
        if state.detail or not state.ensure():
            trace["semantic"] = {"ok": False, "reason": state.reason,
                                 "id": None, "path": "semantic"}
            if text_result["ok"]:
                return self._arbitrated(text_result, trace, "text",
                                        f"semantic unavailable: {state.reason}")
            return self._arbitrated(
                self._result(False, text, "none", "", None,
                             f"no-match (shingle {attempt['reason'] or 'miss'}; "
                             f"semantic {state.reason})", [], timings, started),
                trace, "none", "no path produced evidence")

        try:
            semantic_result = self._semantic(text, top_k, min_score, timings, started,
                                             claim=utterance is not None,
                                             utterance=utterance)
        finally:
            if utterance is not None:
                self.gate.release(utterance)
        trace["semantic"] = self._trace(semantic_result)
        if semantic_result["ok"]:
            return self._arbitrated(semantic_result, trace, "semantic",
                                    "semantic paraphrase evidence; text not an exact phrase")
        if attempt["ok"]:
            return self._arbitrated(attempt, trace, "shingle",
                                    "tied shingle evidence retained; semantic miss")
        if text_result["ok"]:
            return self._arbitrated(text_result, trace, "text",
                                    "semantic miss; implemented text fallback")
        return self._arbitrated(
            self._result(False, text, "none", "", None,
                         f"no-match (shingle {attempt['reason'] or 'miss'}; "
                         f"semantic {semantic_result['reason'] or 'miss'})",
                         [], timings, started),
            trace, "none", "no path produced evidence")

    @staticmethod
    def _trace(result: dict) -> dict:
        first = result["candidates"][0] if result.get("candidates") else {}
        return {
            "ok": bool(result.get("ok")),
            "path": result.get("path"),
            "id": first.get("id"),
            "score": first.get("score"),
            "confidence": first.get("confidence"),
            "reason": result.get("reason"),
        }

    @staticmethod
    def _arbitrated(result: dict, trace: dict, winner: str, reason: str) -> dict:
        trace["arbitration"] = {"winner": winner, "reason": reason}
        result["arbitration"] = trace
        return result

    def _row_is_exact(self, text: str, row: dict) -> bool:
        """Whether one mapped candidate contains the full query phrase."""

        position = row.get("row")
        needle = " ".join(lexical.tokens(text))
        if not needle or not isinstance(position, int):
            return False
        index = lexical.index_for(self.translation)
        return 0 <= position < len(index.phrases) and needle in index.phrases[position]

    def _text_is_exact(self, text: str, rows: list[dict]) -> bool:
        """Whether the full normalised query is a contiguous text phrase."""

        return bool(rows) and self._row_is_exact(text, rows[0])

    @staticmethod
    def _tied_top(rows: list[dict]) -> bool:
        """Whether more than one candidate shares the top score."""

        if len(rows) < 2:
            return False
        top = rows[0].get("score")
        return any(row.get("score") == top for row in rows[1:])

    # --------------------------------------------------------- path: reference

    def _reference(self, text: str, timings: dict, started: float, *, claim: bool = False,
                   utterance: int | None = None) -> dict:
        begin = time.perf_counter()
        attempt = classify_reference(text, self.translation, self.language)
        parsed = attempt.reference
        timings["parse_ms"] = _ms(begin)
        if parsed is None:
            return self._result(False, text, "reference", "", None,
                                attempt.reason or "no-reference", [], timings, started)
        if attempt.status != REFERENCE_VALID:
            result = self._result(False, text, "reference", "", None,
                                  attempt.reason, [], timings, started)
            result["referenceStatus"] = attempt.status
            result["referenceAttempt"] = _attempt_payload(attempt)
            return result
        if claim and utterance is not None:
            allowed, reason = self.gate.claim(utterance, EVENT_FAST_PATH, text)
            if not allowed:
                return self._result(False, text, "reference", "", None, reason, [],
                                    timings, started)
        begin = time.perf_counter()
        store = self.store()
        if parsed.verse is None:
            records = store.verses_in(parsed.book, parsed.chapter)
            record = records[0] if records else None
        else:
            # Exact lookup only. ``resolve()`` is intentionally tolerant for
            # translated versification, but an explicit manual reference may
            # not become a different verse just because the number is absent.
            record = store.verse(parsed.book, parsed.chapter, parsed.verse)
        if record is None:
            result = self._result(False, text, "reference", "", None,
                                  "book-not-in-corpus", [], timings, started)
            result["referenceStatus"] = REFERENCE_INVALID
            return result
        # Only a confidently resolved book/chapter cue is chapter-only. A
        # fuzzy guess such as "love 1" keeps its historical diagnostic row;
        # it is already auto-ineligible and is not an explicit chapter cue.
        chapter_only = parsed.verse is None and parsed.score >= FUZZY_CERTAIN
        end = parsed.end_verse if parsed.verse else None
        # The fast-path literal 1.0 is only meaningful for an exact
        # alias/reference whose requested verse was actually resolved. A fuzzy
        # wP score (e.g. love -> Luke at 0.17) is not a probability and must not
        # be exposed as certainty; a substitution must never reach here.
        exact = (parsed.score >= 1.0
                 and (parsed.verse is None or record.verse == parsed.verse)
                 and (end is None or store.verse(record.book, record.chapter, end) is not None))
        confidence = CONFIDENCE_FAST_PATH if exact else None
        # Evidence belongs to the candidate, not only to the result envelope:
        # a manual selection must keep the alias/score it was selected by.
        evidence = {
            "rawQuery": parsed.raw_input,
            "canonicalBook": parsed.canonical_book_id,
            "canonicalBookName": parsed.canonical_book_name,
            "recognisedAlias": parsed.recognised_alias,
            "aliasCategory": parsed.alias_category,
            "aliasProvenance": parsed.alias_provenance,
            "matchScore": parsed.score,
            "matchQuality": "exact" if exact else "fuzzy",
            "requestedVerse": parsed.verse,
            "requestedEndVerse": parsed.end_verse,
            "resolvedVerse": record.verse,
            "chapterOnly": chapter_only,
            "parsedReference": parsed.label,
            "resolutionStatus": "valid",
            "substituted": False,
            "confidenceBasis": ("fast-path literal" if exact else
                                "unavailable: fuzzy score is not calibrated"),
            # A chapter-only cue does not authorize the first verse. It is
            # retained for the manual browser and diagnostics, but it may not
            # become an automatic presentation that fabricates "chapter:1".
            "autoEligible": (parsed.score >= FUZZY_CERTAIN and not chapter_only),
        }
        rows = []
        for number in range(record.verse, (end or record.verse) + 1):
            item = store.verse(record.book, record.chapter, number)
            if item is not None:
                row = verse_row(item, translation=self.translation,
                                source=EVENT_FAST_PATH, path="reference",
                                score=parsed.score,
                                confidence=confidence,
                                evidence=evidence)
                if chapter_only:
                    # The parsed object has no verse; do not manufacture one in
                    # the display reference. The first corpus verse supplies a
                    # readable preview only, and remains non-eligible above.
                    row["reference"] = f"{record.book} {record.chapter}"
                    row["chapterOnly"] = True
                rows.append(row)
        timings["retrieval_ms"] = _ms(begin)
        begin = time.perf_counter()
        rows = merge_consecutive(rows)
        timings["ranking_ms"] = 0.0
        timings["mapping_ms"] = _ms(begin)
        confidence = rows[0]["confidence"] if rows else confidence
        result = self._result(True, text, "reference", EVENT_FAST_PATH, confidence,
                              "hit", rows, timings, started,
                              normalised=parsed.normalised)
        # The alias the speaker used is evidence, not a correction: ``query``
        # above still holds the untouched input string.
        result["evidence"] = dict(evidence)
        result["autoEligible"] = parsed.score >= FUZZY_CERTAIN and not chapter_only
        result["chapterOnly"] = chapter_only
        return result

    # ----------------------------------------------------------- path: shingle

    def _shingles(self, text: str, top_k: int, timings: dict, started: float, *,
                  claim: bool = False, utterance: int | None = None) -> dict:
        begin = time.perf_counter()
        hits = shingle.search(text, self.translation, top_k)
        timings["retrieval_ms"] = _ms(begin)
        if not hits:
            return self._result(False, text, "shingle", "", None, "no-match", [],
                                timings, started)
        timings["ranking_ms"] = 0.0
        begin = time.perf_counter()
        candidates = [dict(hit, evidence={"scoreKind": "shingle-coverage",
                                          "coverage": hit.get("coverage"),
                                          "matchedWindows": hit.get("matched"),
                                          "calibrated": False}) for hit in hits]
        rows = map_candidates(candidates, self.store(), translation=self.translation,
                              source=EVENT_SHINGLE, path="shingle")
        timings["mapping_ms"] = _ms(begin)
        if len(rows) < SHINGLE_MIN_CANDIDATES:
            return self._result(False, text, "shingle", "", None,
                                f"candidates below admission gate "
                                f"({len(rows)} < {SHINGLE_MIN_CANDIDATES})",
                                rows, timings, started)
        if (rows[0]["confidence"] or 0.0) < CANDIDATE_FLOOR:
            return self._result(False, text, "shingle", "", None,
                                f"top candidate below the {CANDIDATE_FLOOR} floor",
                                rows, timings, started)
        if claim and utterance is not None:
            allowed, reason = self.gate.claim(utterance, EVENT_SHINGLE, text)
            if not allowed:
                return self._result(False, text, "shingle", "", None, reason, rows,
                                    timings, started)
        return self._result(True, text, "shingle", EVENT_SHINGLE, rows[0]["confidence"],
                            "hit", rows, timings, started)

    # -------------------------------------------------------------- path: text

    def _text(self, text: str, top_k: int, mode: str, timings: dict,
              started: float) -> dict:
        begin = time.perf_counter()
        hits = lexical.search(text, self.translation, top_k, mode)
        timings["retrieval_ms"] = _ms(begin)
        if not hits:
            return self._result(False, text, "text", "", None, "no-match", [], timings,
                                started)
        timings["ranking_ms"] = 0.0
        begin = time.perf_counter()
        candidates = [dict(hit, evidence={
            "scoreKind": "bm25-implemented",
            "relative": hit.get("relative"),
            "matchedTerms": hit.get("matched"),
            "calibrated": False,
            "confidenceBasis": "inferred saturation: value / (value + 6)",
        }) for hit in hits]
        rows = map_candidates(candidates, self.store(), translation=self.translation,
                              source=SOURCE_TEXT, path="text")
        timings["mapping_ms"] = _ms(begin)
        if not rows:
            return self._result(False, text, "text", "", None, "no-match", [], timings,
                                started)
        result = self._result(True, text, "text", SOURCE_TEXT, rows[0]["confidence"],
                              "hit", rows, timings, started)
        if rows[0].get("evidence"):
            result["evidence"] = dict(rows[0]["evidence"], rawQuery=text)
        return result

    # ---------------------------------------------------------- path: semantic

    def _semantic(self, text: str, top_k: int, min_score: float, timings: dict,
                  started: float, *, claim: bool = False,
                  utterance: int | None = None) -> dict:
        if claim and utterance is not None:
            if not self.gate.acquire(utterance):
                return self._result(False, text, "semantic", "", None,
                                    "concurrency limit is saturated", [], timings,
                                    started)
            allowed, reason = self.gate.claim(utterance, EVENT_SEMANTIC, text)
            if not allowed:
                # The caller owns the acquisition release (search/auto finally).
                return self._result(False, text, "semantic", "", None, reason, [],
                                    timings, started)
        begin = time.perf_counter()
        payload = semantic.search(text, top_k, min_score)
        timings["retrieval_ms"] = _ms(begin)
        if not payload["ok"]:
            return self._result(False, text, "semantic", "", None,
                                str(payload.get("reason") or "unavailable"), [],
                                timings, started)
        hits = payload["candidates"]
        if not hits:
            return self._result(False, text, "semantic", "", None, "no-match", [],
                                timings, started)
        timings["ranking_ms"] = 0.0
        begin = time.perf_counter()
        # A semantic hit's ``row`` is its **matrix** row, which is shuffled
        # (row 0 is Numbers 13:4), so it must never be read as a corpus
        # position. The canonical id from the dual map is the only
        # safe key; the corpus supplies the displayed text.
        candidates = [{
            "id": hit["id"],
            "semanticId": hit["id"],
            "semanticRow": hit["row"],
            "semanticLabel": hit.get("book"),
            "score": hit.get("score"),
            "confidence": hit.get("confidence"),
            "path": "semantic",
            "evidence": {
                "scoreKind": "cosine-similarity",
                "calibrated": False,
                "confidenceBasis": "cosine similarity; not a probability",
            },
        } for hit in hits]
        rows = map_candidates(candidates, self.store(), translation=self.translation,
                              source=EVENT_SEMANTIC, path="semantic")
        timings["mapping_ms"] = _ms(begin)
        if not rows:
            return self._result(False, text, "semantic", "", None,
                                "map-mismatch: no candidate id exists in the corpus",
                                [], timings, started)
        result = self._result(True, text, "semantic", EVENT_SEMANTIC,
                              rows[0]["confidence"], "hit", rows, timings, started)
        if rows[0].get("evidence"):
            result["evidence"] = dict(rows[0]["evidence"], rawQuery=text)
        return result

    # ------------------------------------------------------------------ gates

    def _next_generation(self) -> int:
        with self._lock:
            self._generation += 1
            return self._generation

    def _is_current(self, token: int) -> bool:
        with self._lock:
            return token == self._generation

    def _finish(self, result: dict, utterance: int | None, token: int, text: str,
                timings: dict, started: float) -> dict:
        """Reject stale results, then apply the emission gate."""

        if not self._is_current(token):
            return self._result(False, text, str(result.get("path") or "none"), "", None,
                                "superseded by a newer query", [], timings, started)
        # Eligibility is part of the candidate contract. Missing eligibility is
        # represented as None and must fail closed at the automatic boundary.
        eligibility = result.get("autoEligible")
        for row in result.get("candidates") or []:
            # A future path may provide per-candidate eligibility. Preserve it;
            # otherwise use the result-level decision (None = fail closed).
            row.setdefault("autoEligible", eligibility)
        if result.get("ok") and utterance is not None and result.get("candidates"):
            verse_id = str(result["candidates"][0].get("id") or "")
            path = str(result.get("path") or "manual")
            allowed, reason = self.gate.note_emit(utterance, path, verse_id)
            if not allowed:
                suppressed = self._result(False, text, path,
                                          str(result.get("source") or ""), None,
                                          reason, [], timings, started)
                suppressed["referenceStatus"] = result.get("referenceStatus")
                return suppressed
            result["emission"] = {"verseId": verse_id, "path": path,
                                  "suppressed": False}
        return result

    # ----------------------------------------------------------------- result

    @staticmethod
    def _result(ok: bool, query: str, path: str, source: str,
                confidence: float | None, reason: str, candidates: list[dict],
                timings: dict, started: float, *, normalised: str = "") -> dict:
        timings.setdefault("parse_ms", 0.0)
        timings.setdefault("retrieval_ms", 0.0)
        timings.setdefault("ranking_ms", 0.0)
        timings.setdefault("mapping_ms", 0.0)
        timings["total_ms"] = _ms(started)
        return {
            "ok": ok,
            "query": query,
            "normalised": normalised,
            "path": path if ok else (path if path != "auto" else "none"),
            "source": source,
            "confidence": confidence,
            "autoEligible": None,
            "reason": reason,
            "candidates": candidates,
            "timings": dict(timings),
        }


_engine: RetrievalEngine | None = None
_engine_lock = threading.Lock()


def engine(translation: str = "kjv") -> RetrievalEngine:
    global _engine
    if _engine is None:
        with _engine_lock:
            if _engine is None:
                _engine = RetrievalEngine(translation)
    return _engine


def search(query: str, **kwargs) -> dict:
    return engine().search(query, **kwargs)
