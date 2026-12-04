"""Synthetic, repeatable diagnostics scenario using the production Follow engine.

This is a synthetic benchmark by construction: it feeds controlled transcript
events into the real ``ChapterFollow`` alignment path and records real
monotonic execution times.  It is never presented as microphone-to-display
latency and never writes a result into the live session namespace.
"""

from __future__ import annotations

import platform
import statistics
import time
from pathlib import Path

from ..follow.declarations import parse_declaration
from ..follow.engine import ChapterFollow
from ..retrieval.corpus import corpus
from . import models
from .export import export_snapshot, unique_session_dir
from .recorder import DiagnosticSession


def _verse_text(translation: str, book: str, chapter: int, verse: int) -> str:
    return corpus(translation).verse(book, chapter, verse).text


def run_synthetic_benchmark(
    *,
    book: str = "John",
    chapter: int = 3,
    start_verse: int = 1,
    transitions: int = 20,
    translation: str = "kjv",
    output_root: Path | str | None = None,
    session: DiagnosticSession | None = None,
    diagnostics_enabled: bool = True,
) -> dict:
    """Run a controlled stable-partial Follow sequence.

    The scenario exercises event correlation, scheduling/alignment timestamps,
    acceptance classification, presentation timing and exports.  ``transitions``
    is the number of expected verse advances after the initial declaration.
    """

    trace = session or DiagnosticSession(
        mode="synthetic", privacy=False,
        metadata={"environment": "synthetic controlled transcript"},
    )
    if diagnostics_enabled and not trace.enabled:
        trace.trace.start()
    if not diagnostics_enabled and trace.enabled:
        trace.trace.stop()
    trace.metadata.update({
        "scenario": "synthetic_follow",
        "book": book,
        "chapter": int(chapter),
        "translation": translation,
        "requestedTransitions": int(transitions),
    })

    correlated: dict = {"id": ""}

    def present(reference: str) -> bool:
        now = time.perf_counter_ns()
        correlation = correlated["id"]
        trace.record(models.EVENT_PRESENTATION_STARTED, at_ns=now,
                     correlation_id=correlation, reference=reference,
                     mode="stable_partial", synthetic=True)
        trace.record(models.EVENT_PRESENTATION_COMPLETED,
                     at_ns=time.perf_counter_ns(), correlation_id=correlation,
                     reference=reference, mode="stable_partial", synthetic=True)
        return True

    declaration = parse_declaration(
        f"We are reading {book} chapter {chapter} starting from verse {start_verse}.")
    if declaration is None:
        raise ValueError("synthetic declaration is not valid for the corpus")
    engine = ChapterFollow(present, translation)
    if not engine.start(declaration):
        raise RuntimeError("synthetic Follow session could not start")

    current = int(start_verse)
    revision = 0
    for offset in range(1, int(transitions) + 1):
        target = current + 1
        text = _verse_text(translation, book, chapter, target)
        revision += 1
        correlation = f"synthetic:{offset}"
        correlated["id"] = correlation
        stable_ns = time.perf_counter_ns()
        trace.record(
            models.EVENT_AUDIO_ACTIVITY, at_ns=stable_ns,
            correlation_id=correlation, mode="stable_partial", synthetic=True,
        )
        trace.record(
            models.EVENT_ASR_PARTIAL, at_ns=stable_ns,
            correlation_id=correlation, revision=revision,
            utterance_id=f"utt-{offset}", mode="stable_partial", synthetic=True,
            speech_onset_ns=stable_ns,
        )
        trace.record(
            models.EVENT_STABLE_PREFIX, at_ns=stable_ns,
            correlation_id=correlation, stable_revision=revision,
            utterance_id=f"utt-{offset}", mode="stable_partial", synthetic=True,
            reference=f"{book} {chapter}:{current}",
        )
        trace.record(
            models.EVENT_FOLLOW_SUBMITTED, at_ns=time.perf_counter_ns(),
            correlation_id=correlation, mode="stable_partial", synthetic=True,
        )
        trace.record(
            models.EVENT_FOLLOW_QUEUED, at_ns=time.perf_counter_ns(),
            correlation_id=correlation, mode="stable_partial", synthetic=True,
        )
        trace.record(
            models.EVENT_ALIGNMENT_STARTED, at_ns=time.perf_counter_ns(),
            correlation_id=correlation, mode="stable_partial", synthetic=True,
        )
        event = {
            "kind": "partial",
            "stable": True,
            "text": text,
            "sessionId": "synthetic",
            "utteranceId": f"utt-{offset}",
            "revision": revision,
            "sequence": offset,
            "timestamp": time.monotonic(),
        }
        changed = engine.observe_partial(event)
        trace.record(
            models.EVENT_ALIGNMENT_COMPLETED, at_ns=time.perf_counter_ns(),
            correlation_id=correlation, mode="stable_partial", synthetic=True,
        )
        trace.record(
            models.EVENT_RESULT_DELIVERED, at_ns=time.perf_counter_ns(),
            correlation_id=correlation, mode="stable_partial", synthetic=True,
        )
        actual = int(engine.session.actual_current) if engine.session else current
        accepted = actual if changed else current
        trace.record(
            models.EVENT_RESULT_ACCEPTED if changed else models.EVENT_RESULT_REJECTED,
            at_ns=time.perf_counter_ns(), correlation_id=correlation,
            mode="stable_partial", synthetic=True, reference=f"{book} {chapter}:{actual}",
            reason="" if changed else "synthetic alignment did not advance",
        )
        if changed:
            trace.record(
                models.EVENT_CURSOR_ADVANCED, at_ns=time.perf_counter_ns(),
                correlation_id=correlation, mode="stable_partial", synthetic=True,
                reference=f"{book} {chapter}:{actual}",
            )
        expected = f"{book} {chapter}:{target}"
        trace.record_transition({
            "expected": expected,
            "current": f"{book} {chapter}:{current}",
            "proposed": expected,
            "accepted": expected if changed else "",
            "actual": f"{book} {chapter}:{actual}" if changed else "",
            "correct": bool(changed and actual == target),
            "missed": bool(not changed),
            "mode": "stable_partial",
            "correlationId": correlation,
            "latencyMs": (time.perf_counter_ns() - stable_ns) / 1e6,
        })
        if changed:
            current = actual
        else:
            # Keep the sequence deterministic; a miss is recorded and the next
            # controlled partial still targets the next expected verse.
            current = target

    snapshot = trace.stop()
    snapshot["mode"] = "synthetic"
    if output_root is not None:
        target_dir = unique_session_dir(
            Path(output_root), f"synthetic-{trace.session_id}")
        snapshot["export"] = export_snapshot(target_dir, snapshot)
    return snapshot


def _overhead_percentile(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    position = max(0.0, min(1.0, fraction)) * (len(ordered) - 1)
    low = int(position)
    high = min(low + 1, len(ordered) - 1)
    weight = position - low
    return ordered[low] * (1.0 - weight) + ordered[high] * weight


def measure_diagnostic_overhead(
    *,
    transitions: int = 5,
    repeats: int = 3,
    warmup: int = 2,
) -> dict:
    """Compare the same controlled alignment workload with diagnostics on/off.

    The same process, engine, corpus and transition count are used for both
    conditions.  Each condition is primed by a warm-up run, then the order is
    alternated per repetition to reduce drift from CPU frequency scaling or
    allocator state.  File export is disabled.  No audio, ASR, GUI, alignment
    worker, NDI or HDMI pipeline runs: this measures diagnostic recording on a
    synthetic Follow workload, not production overhead.
    """

    def one(enabled: bool, *, export: bool = False) -> dict:
        session = DiagnosticSession(
            mode="synthetic", privacy=True,
            metadata={"environment": "synthetic overhead probe"},
        )
        if not enabled:
            session.trace.stop()
        began = time.perf_counter_ns()
        snapshot = run_synthetic_benchmark(
            book="Psalms", chapter=119, start_verse=1,
            transitions=transitions,
            session=session,
            diagnostics_enabled=enabled,
        )
        elapsed_ms = (time.perf_counter_ns() - began) / 1e6
        return {
            "enabled": enabled,
            "elapsedMs": round(elapsed_ms, 6),
            "events": int(snapshot.get("trace", {}).get("eventCount", 0)),
            "dropped": int(snapshot.get("trace", {}).get("dropped", 0)),
            "accuracy": snapshot.get("accuracy", {}).get("accuracy"),
            "export": export,
        }

    # Prime both conditions.  Warm-up observations are not included in the
    # reported distribution; the first call is dominated by imports/caches.
    for _ in range(max(0, int(warmup))):
        one(False)
        one(True)
    rows: list[dict] = []
    for repeat in range(max(1, int(repeats))):
        order = (False, True) if repeat % 2 == 0 else (True, False)
        for enabled in order:
            row = one(enabled)
            row["repeat"] = repeat + 1
            rows.append(row)
    samples: dict[str, list[float]] = {"enabled": [], "disabled": []}
    for row in rows:
        samples["enabled" if row["enabled"] else "disabled"].append(
            float(row["elapsedMs"]))
    enabled_median = statistics.median(samples["enabled"])
    disabled_median = statistics.median(samples["disabled"])
    return {
        "kind": "synthetic process-local overhead; no audio/ASR/GUI/NDI/HDMI",
        "workload": {
            "transitions": int(transitions), "repeats": int(repeats),
            "warmupRunsPerCondition": int(warmup),
            "fileExport": False, "audioRunning": False, "guiRunning": False,
            "alignmentWorkerRunning": False, "ndiRunning": False,
            "hdmiRunning": False,
        },
        "environment": {
            "platform": platform.platform(), "python": platform.python_version(),
            "processor": platform.processor(),
        },
        "samples": samples,
        "rows": rows,
        "enabledMedianMs": round(enabled_median, 3),
        "disabledMedianMs": round(disabled_median, 3),
        "enabledP95Ms": round(_overhead_percentile(samples["enabled"], 0.95), 3)
        if samples["enabled"] else None,
        "disabledP95Ms": round(_overhead_percentile(samples["disabled"], 0.95), 3)
        if samples["disabled"] else None,
        "overheadMs": round(enabled_median - disabled_median, 3),
        "overheadRatio": round(enabled_median / disabled_median, 4)
        if disabled_median else None,
        "enabledEventsMedian": statistics.median(
            [row["events"] for row in rows if row["enabled"]] or [0]),
        "disabledEventsMedian": statistics.median(
            [row["events"] for row in rows if not row["enabled"]] or [0]),
    }
