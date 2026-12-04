"""Latency and Follow-accuracy calculations for N-1.12.5.

All durations are calculated from monotonic ``at_ns`` values in one process.
Percentiles use linear interpolation between adjacent sorted samples; the
method is ``(n-1) * fraction`` (the same convention as the existing
``services.latency`` recorder).  Empty samples are reported as an explicit
zero-count result, never as a zero-millisecond success.
"""

from __future__ import annotations

import statistics
from collections import defaultdict
from typing import Iterable

from . import models


STAGES = (
    "audio_to_first_partial",
    "first_partial_to_stable",
    "stable_to_submission",
    "queue_delay",
    "alignment",
    "delivery",
    "gui_validation",
    "presentation",
    "stable_to_visible",
    "speech_to_visible",
)

EVENT_FOR_STAGE = {
    "audio_to_first_partial": models.EVENT_ASR_PARTIAL,
    "first_partial_to_stable": models.EVENT_STABLE_PREFIX,
    "stable_to_submission": models.EVENT_FOLLOW_SUBMITTED,
    "queue_delay": models.EVENT_ALIGNMENT_STARTED,
    "alignment": models.EVENT_ALIGNMENT_COMPLETED,
    "delivery": models.EVENT_RESULT_DELIVERED,
    "gui_validation": models.EVENT_RESULT_ACCEPTED,
    "presentation": models.EVENT_PRESENTATION_COMPLETED,
    "stable_to_visible": models.EVENT_PRESENTATION_COMPLETED,
    "speech_to_visible": models.EVENT_PRESENTATION_COMPLETED,
}


def percentile(values: Iterable[float], fraction: float) -> float:
    """Linear-interpolated percentile over sorted finite samples."""

    data = sorted(float(value) for value in values if value is not None)
    if not data:
        return 0.0
    if len(data) == 1:
        return data[0]
    position = max(0.0, min(1.0, float(fraction))) * (len(data) - 1)
    low = int(position)
    high = min(low + 1, len(data) - 1)
    weight = position - low
    return float(data[low] * (1.0 - weight) + data[high] * weight)


def summarize(values: Iterable[float]) -> dict:
    """Return count/min/median/P90/P95/P99/max/mean/stdev in milliseconds.

    ``stdev`` is the sample standard deviation (n-1); a single sample reports
    zero rather than an undefined value.
    """

    data = sorted(float(value) for value in values if value is not None)
    if not data:
        return {
            "count": 0, "min": None, "median": None, "p90": None,
            "p95": None, "p99": None, "max": None, "mean": None,
            "stdev": None,
        }
    return {
        "count": len(data),
        "min": round(data[0], 3),
        "median": round(statistics.median(data), 3),
        "p90": round(percentile(data, 0.90), 3),
        "p95": round(percentile(data, 0.95), 3),
        "p99": round(percentile(data, 0.99), 3),
        "max": round(data[-1], 3),
        "mean": round(statistics.fmean(data), 3),
        "stdev": round(statistics.stdev(data), 3) if len(data) > 1 else 0.0,
    }


def _first(group: list[dict], name: str) -> dict | None:
    for event in group:
        if event.get("event") == name:
            return event
    return None


def _at(event: dict | None) -> int | None:
    if event is None:
        return None
    try:
        return int(event.get("at_ns"))
    except (TypeError, ValueError):
        return None


def _delta_ms(later: dict | None, earlier: dict | None) -> float | None:
    end, start = _at(later), _at(earlier)
    if end is None or start is None or end < start:
        return None
    return (end - start) / 1_000_000.0


def _stage_values(group: list[dict]) -> dict[str, float]:
    """Measure each stage for one correlation group.

    Missing events are omitted.  No duration is inferred by combining events
    from different correlation groups.
    """

    first_partial = _first(group, models.EVENT_ASR_PARTIAL)
    final = _first(group, models.EVENT_FINAL)
    stable = _first(group, models.EVENT_STABLE_PREFIX)
    submitted = _first(group, models.EVENT_FOLLOW_SUBMITTED)
    queued = _first(group, models.EVENT_FOLLOW_QUEUED)
    started = _first(group, models.EVENT_ALIGNMENT_STARTED)
    completed = _first(group, models.EVENT_ALIGNMENT_COMPLETED)
    delivered = _first(group, models.EVENT_RESULT_DELIVERED)
    accepted = _first(group, models.EVENT_RESULT_ACCEPTED)
    pres_started = _first(group, models.EVENT_PRESENTATION_STARTED)
    pres_completed = _first(group, models.EVENT_PRESENTATION_COMPLETED)
    cursor = _first(group, models.EVENT_CURSOR_ADVANCED)
    audio = _first(group, models.EVENT_AUDIO_ACTIVITY)

    # The speech onset is approximately the existing VAD indication.  It is
    # propagated onto the partial so an older VAD event can correlate with a
    # partial even when the acoustic onset preceded the utterance identifier.
    speech_ns = _at(audio)
    # A final event has no partial in its correlation group.  The ASR service
    # now carries the existing VAD onset onto both partial and final events so
    # final-driven speech-to-visible latency is measurable without mixing it
    # with the stable-partial group.
    for candidate in (first_partial, final):
        if speech_ns is not None or candidate is None:
            continue
        try:
            speech_ns = int(candidate.get("speech_onset_ns") or 0) or None
        except (TypeError, ValueError):
            speech_ns = None

    values: dict[str, float] = {}

    def add(name: str, later: dict | None, earlier: dict | None) -> None:
        value = _delta_ms(later, earlier)
        if value is not None:
            values[name] = value

    if first_partial is not None and speech_ns is not None:
        end = _at(first_partial)
        if end is not None and end >= speech_ns:
            values["audio_to_first_partial"] = (end - speech_ns) / 1e6
    add("first_partial_to_stable", stable, first_partial)
    add("stable_to_submission", submitted, stable)
    add("queue_delay", started, queued or submitted)
    add("alignment", completed, started)
    add("delivery", delivered, completed)
    add("gui_validation", accepted, delivered)
    add("presentation", pres_completed, pres_started)
    visible = pres_completed or cursor
    add("stable_to_visible", visible, stable)
    if visible is not None and speech_ns is not None:
        end = _at(visible)
        if end is not None and end >= speech_ns:
            values["speech_to_visible"] = (end - speech_ns) / 1e6
    return values


def correlate(events: Iterable[dict]) -> dict[str, list[dict]]:
    groups: dict[str, list[dict]] = defaultdict(list)
    for event in events:
        correlation = str(event.get("correlation_id") or "")
        if not correlation:
            continue
        # A stable partial and the later final for the same utterance have the
        # same production identity but are different transition types.  Keep
        # their measurements separate rather than mixing stable-driven and
        # final-driven latency into one statistic.
        mode = str(event.get("mode") or "")
        groups[f"{correlation}\u241f{mode}"].append(dict(event))
    for group in groups.values():
        group.sort(key=lambda item: int(item.get("at_ns") or 0))
    return dict(groups)


def stage_samples(events: Iterable[dict], *, mode: str | None = None) -> dict[str, list[float]]:
    samples: dict[str, list[float]] = {stage: [] for stage in STAGES}
    for group in correlate(events).values():
        if mode is not None and not any(
                str(event.get("mode") or "") == mode for event in group):
            continue
        values = _stage_values(group)
        for stage, value in values.items():
            samples.setdefault(stage, []).append(float(value))
    return samples


def summarize_stages(events: Iterable[dict], *, mode: str | None = None) -> dict[str, dict]:
    samples = stage_samples(events, mode=mode)
    return {stage: summarize(values) for stage, values in samples.items()}


def classify_transition(record: dict) -> str:
    """Classify one transition without treating every rejection as an error."""

    if record.get("cancelled"):
        return models.CANCELLED_TRANSITION
    if record.get("duplicated"):
        return models.DUPLICATE_TRANSITION
    if record.get("stale"):
        return (models.STALE_RESULT_ACCEPTED
                if record.get("actual") or record.get("accepted")
                else models.STALE_RESULT_REJECTED)
    if record.get("falseNegative"):
        return models.FALSE_NEGATIVE
    if record.get("falsePositive"):
        return models.FALSE_POSITIVE
    actual = str(record.get("actual") or "")
    expected = str(record.get("expected") or "")
    if record.get("missed") or (expected and not actual and not record.get("accepted")):
        return models.MISSED_TRANSITION
    if actual and not expected:
        return models.FALSE_POSITIVE
    if expected and not actual:
        return models.FALSE_NEGATIVE
    if record.get("correct") is False:
        return models.INCORRECT_TRANSITION
    if record.get("late"):
        return models.DELAYED_TRANSITION
    if record.get("correct") is True:
        return models.CORRECT_TRANSITION
    return models.INCORRECT_TRANSITION


def evaluate_transitions(records: Iterable) -> dict:
    """Calculate transition precision, recall and error rates.

    Denominators:
    * precision: correct / accepted-or-attempted transitions;
    * recall: correct / records with an expected transition;
    * accuracy: correct / all evaluated records.

    Unattempted and intentionally rejected transitions are visible in the
    classification counts but are never counted as correct.
    """

    rows = [record.as_dict() if hasattr(record, "as_dict") else dict(record)
            for record in records]
    classifications: dict[str, int] = {name: 0 for name in models.CLASSIFICATIONS}
    for row in rows:
        classifications[classify_transition(row)] += 1

    correct = classifications[models.CORRECT_TRANSITION]
    expected_rows = [row for row in rows if row.get("expected")]
    attempted = [row for row in rows
                 if row.get("actual") or row.get("accepted")]
    misses = sum(1 for row in rows if row.get("missed")
                 or classify_transition(row) == models.MISSED_TRANSITION)
    false_positives = classifications[models.FALSE_POSITIVE]
    duplicates = classifications[models.DUPLICATE_TRANSITION]
    latencies = [float(row["latencyMs"]) for row in rows
                 if row.get("correct") and row.get("latencyMs") is not None]
    total = len(rows)
    return {
        "total": total,
        "expected": len(expected_rows),
        "attempted": len(attempted),
        "correct": correct,
        "classifications": classifications,
        "precision": round(correct / len(attempted), 6) if attempted else None,
        "recall": round(correct / len(expected_rows), 6) if expected_rows else None,
        "accuracy": round(correct / total, 6) if total else None,
        "missRate": round(misses / len(expected_rows), 6) if expected_rows else None,
        "falsePositiveRate": round(false_positives / len(attempted), 6) if attempted else None,
        "duplicateRate": round(duplicates / total, 6) if total else None,
        "correctLatencyMs": summarize(latencies),
    }


def meets_targets(
    stages: dict[str, dict],
    accuracy: dict,
    *,
    state_lost_after_translation: int | None = None,
) -> dict:
    """Compare measured values with the milestone's engineering targets.

    A zero-error target is not awarded merely because no evidence exists.  It
    is measured only when at least one transition was evaluated; state loss
    after translation is measured only when the caller supplies an explicit
    count.  Unmeasured targets are reported as ``NOT MEASURED`` by the report.
    """

    stable = stages.get("stable_to_visible") or {}
    speech = stages.get("speech_to_visible") or {}
    stable_p95 = stable.get("p95")
    speech_p95 = speech.get("p95")
    total = int(accuracy.get("total") or 0)
    checks = {
        "stable_to_visible_p95": {
            "target": models.TARGETS["stable_to_visible"]["p95_ms"],
            "actual": stable_p95,
            "measured": bool(stable.get("count") and stable_p95 is not None),
            "pass": bool(stable.get("count") and stable_p95 is not None
                        and stable_p95 <= 50.0),
        },
        "speech_to_visible_p95": {
            "target": models.TARGETS["speech_to_visible"]["p95_ms"],
            "actual": speech_p95,
            "measured": bool(speech.get("count") and speech_p95 is not None),
            "pass": bool(speech.get("count") and speech_p95 is not None
                        and speech_p95 <= 1500.0),
        },
        "incorrect_transitions": {
            "target": 0,
            "actual": (accuracy.get("classifications") or {}).get(
                models.INCORRECT_TRANSITION, 0),
            "measured": total > 0,
        },
        "duplicate_transitions": {
            "target": 0,
            "actual": (accuracy.get("classifications") or {}).get(
                models.DUPLICATE_TRANSITION, 0),
            "measured": total > 0,
        },
        "stale_results_accepted": {
            "target": 0,
            "actual": (accuracy.get("classifications") or {}).get(
                models.STALE_RESULT_ACCEPTED, 0),
            "measured": total > 0,
        },
        "follow_state_lost_after_translation": {
            "target": 0,
            "actual": (None if state_lost_after_translation is None
                       else int(state_lost_after_translation)),
            "measured": state_lost_after_translation is not None,
        },
    }
    for key in ("incorrect_transitions", "duplicate_transitions",
                "stale_results_accepted", "follow_state_lost_after_translation"):
        checks[key]["pass"] = bool(
            checks[key]["measured"] and checks[key]["actual"] == 0)
    return checks
