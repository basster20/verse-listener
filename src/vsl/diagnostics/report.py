"""Markdown reports that keep measured facts separate from estimates."""

from __future__ import annotations

from . import metrics, models


def _fmt(value, suffix: str = "") -> str:
    if value is None or value == "":
        return "NOT MEASURED"
    if isinstance(value, float):
        return f"{value:.3f}{suffix}"
    return f"{value}{suffix}"


def _stage_table(stages: dict) -> list[str]:
    lines = [
        "| Stage | n | Min ms | Median ms | P90 ms | P95 ms | P99 ms | Max ms | Mean ms | SD ms |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    any_rows = False
    for stage in metrics.STAGES:
        summary = stages.get(stage) or {}
        if not summary.get("count"):
            continue
        any_rows = True
        lines.append(
            f"| `{stage}` | {summary.get('count')} | "
            f"{_fmt(summary.get('min'))} | {_fmt(summary.get('median'))} | "
            f"{_fmt(summary.get('p90'))} | {_fmt(summary.get('p95'))} | "
            f"{_fmt(summary.get('p99'))} | {_fmt(summary.get('max'))} | "
            f"{_fmt(summary.get('mean'))} | {_fmt(summary.get('stdev'))} |"
        )
    if not any_rows:
        lines.append("| _No measurable stage samples_ | 0 | — | — | — | — | — | — | — | — |")
    return lines


def _accuracy_table(accuracy: dict) -> list[str]:
    counts = accuracy.get("classifications") or {}
    lines = [
        "| Classification | Count |",
        "|---|---:|",
    ]
    for name in models.CLASSIFICATIONS:
        lines.append(f"| {name} | {int(counts.get(name, 0))} |")
    lines.extend([
        "",
        f"- Evaluated records: **{accuracy.get('total', 0)}**",
        f"- Expected transitions: **{accuracy.get('expected', 0)}**",
        f"- Attempted transitions: **{accuracy.get('attempted', 0)}**",
        f"- Correct: **{accuracy.get('correct', 0)}**",
        f"- Precision: **{_fmt(accuracy.get('precision'))}** "
        "(correct / accepted-or-attempted)",
        f"- Recall: **{_fmt(accuracy.get('recall'))}** "
        "(correct / expected transitions)",
        f"- Accuracy: **{_fmt(accuracy.get('accuracy'))}** "
        "(correct / all evaluated records)",
        f"- Miss rate: **{_fmt(accuracy.get('missRate'))}**",
        f"- False-positive rate: **{_fmt(accuracy.get('falsePositiveRate'))}**",
        f"- Duplicate rate: **{_fmt(accuracy.get('duplicateRate'))}**",
    ])
    return lines


def _target_table(checks: dict) -> list[str]:
    lines = [
        "| Target | Proposal | Measured | Result |",
        "|---|---:|---:|---|",
    ]
    labels = {
        "stable_to_visible_p95": "Stable prefix to visible verse (P95)",
        "speech_to_visible_p95": "Speech detection to visible verse (P95)",
        "incorrect_transitions": "Incorrect Follow transitions",
        "duplicate_transitions": "Duplicate Follow transitions",
        "stale_results_accepted": "Stale result overwrites",
        "follow_state_lost_after_translation": "Follow state lost after translation change",
    }
    for key, label in labels.items():
        row = checks.get(key) or {}
        measured = row.get("measured")
        if measured is None:
            measured = row.get("actual") is not None
        if not measured:
            result = "NOT MEASURED"
        else:
            result = "PASS" if row.get("pass") else "FAIL"
        suffix = " ms" if key.endswith("_p95") else ""
        lines.append(
            f"| {label} | {_fmt(row.get('target'), suffix)} | "
            f"{_fmt(row.get('actual'), suffix)} | {result} |"
        )
    return lines


def build_markdown_report(snapshot: dict) -> str:
    """Create the human-readable A-H report for one session."""

    snapshot = dict(snapshot or {})
    metadata = dict(snapshot.get("metadata") or {})
    stages = dict(snapshot.get("stageSummaries") or {})
    accuracy = dict(snapshot.get("accuracy") or {})
    trace = dict(snapshot.get("trace") or {})
    transitions = list(snapshot.get("transitions") or [])
    mode = str(snapshot.get("mode") or "unknown")
    state_lost = metadata.get("followStateLostAfterTranslation")
    if not isinstance(state_lost, int) or isinstance(state_lost, bool):
        state_lost = None
    checks = metrics.meets_targets(
        stages, accuracy, state_lost_after_translation=state_lost)
    event_counts = dict(snapshot.get("eventCounts") or {})
    events = list(trace.get("events") or [])
    ndi_status = [event for event in events
                  if event.get("event") == models.EVENT_NDI_STATUS]
    ndi_enqueued = [event for event in events
                    if event.get("event") == models.EVENT_NDI_ENQUEUED]
    ndi_accepted = [event for event in events
                    if event.get("event") == models.EVENT_NDI_ACCEPTED]
    hdmi_swaps = sum(int(event.get("swapCount") or 0) for event in events
                     if event.get("event") == models.EVENT_HDMI_FRAME)
    latest_ndi = ndi_status[-1] if ndi_status else {}
    startup_ms = next((event.get("startupMs") for event in ndi_status
                       if event.get("startupMs") is not None), None)
    shutdown_ms = next((event.get("shutdownMs") for event in reversed(ndi_status)
                        if event.get("shutdownMs") is not None), None)
    if metadata.get("overallResult"):
        overall = str(metadata["overallResult"])
    elif mode == "synthetic":
        overall = "SYNTHETIC — not a production validation"
    elif not accuracy.get("total"):
        overall = "NOT RUN"
    else:
        overall = "INCONCLUSIVE — external receiver/display not measured"

    lines = [
        "# VSL N-1.12.5 diagnostic report",
        "",
        f"- Session: `{snapshot.get('sessionId') or 'unknown'}`",
        f"- Mode: **{mode.upper()}**",
        "- Clock: monotonic `perf_counter_ns` within this process",
        "- Latency values are stage measurements, not external photon or receiver timing.",
        "",
        "## A. Executive summary",
        "",
    ]
    lines.extend([
        f"- Environment: {metadata.get('environment') or 'NOT RECORDED'}",
        f"- Application version: {metadata.get('version') or 'NOT RECORDED'}",
        f"- Python: {metadata.get('python') or 'NOT RECORDED'}",
        f"- ASR model: {metadata.get('asrModel') or 'NOT RECORDED'}",
        f"- Right context: {metadata.get('rightContext') or 'NOT RECORDED'}",
        f"- Translation: {metadata.get('translation') or 'NOT RECORDED'}",
        f"- Follow state at start: {metadata.get('followState') or 'NOT RECORDED'}",
        f"- Audio device: {metadata.get('audioDevice') or 'NOT RECORDED'}",
        f"- Output mode: {metadata.get('outputMode') or 'NOT RECORDED'}",
        f"- Output resolution: {metadata.get('outputResolution') or 'NOT RECORDED'}",
        "",
        f"- Events recorded: **{trace.get('eventCount', 0)}** "
        f"(dropped: {trace.get('dropped', 0)})",
        f"- Evaluated transitions: **{accuracy.get('total', 0)}**",
        f"- Correct transitions: **{accuracy.get('correct', 0)}**",
        f"- Incorrect transitions: **{(accuracy.get('classifications') or {}).get(models.INCORRECT_TRANSITION, 0)}**",
        f"- Missed transitions: **{(accuracy.get('classifications') or {}).get(models.MISSED_TRANSITION, 0)}**",
        f"- Duplicate transitions: **{(accuracy.get('classifications') or {}).get(models.DUPLICATE_TRANSITION, 0)}**",
        f"- Overall result: **{overall}**",
        "",
        "## B. Latency analysis",
        "",
        "Percentiles use linear interpolation at `(n-1) * fraction`. "
        "`speech_to_visible` starts at the existing VAD indication, which is an "
        "approximation of acoustic onset, not a sample-accurate speech boundary.",
        "",
    ])
    lines.extend(_stage_table(stages))
    lines.extend([
        "",
        "### Proposed targets",
        "",
    ])
    if mode == "live":
        lines.extend(_target_table(checks))
    else:
        lines.append(
            "Target comparison is NOT AWARDED for synthetic input. Controlled "
            "transcript timing is not microphone-to-display latency."
        )
    lines.extend([
        "",
        "## C. Follow accuracy",
        "",
    ])
    lines.extend(_accuracy_table(accuracy))
    lines.extend([
        "",
        "A rejected unstable or ambiguous candidate is not automatically an error. "
        "Unattempted and intentionally rejected candidates are not counted as correct.",
        "",
        "## D. ASR observations",
        "",
        f"- First-partial event count: **{event_counts.get(models.EVENT_ASR_PARTIAL, 0)}**",
        f"- Stable-prefix event count: **{event_counts.get(models.EVENT_STABLE_PREFIX, 0)}**",
        f"- Final transcript event count: **{event_counts.get(models.EVENT_FINAL, 0)}**",
        f"- Dropped diagnostic events: **{trace.get('dropped', 0)}**",
        "",
        "Partial text is redacted by default. Set privacy off only for explicitly "
        "authorised diagnostic captures.",
        "",
        "## E. Translation validation",
        "",
        f"- Edition selections: {metadata.get('translationSelections') or 'NOT MEASURED'}",
        f"- Follow retained after translation: {metadata.get('followRetainedAfterTranslation') or 'NOT MEASURED'}",
        f"- Translation-plus-reference transactions: {metadata.get('translationReferenceTransactions') or 'NOT MEASURED'}",
        f"- Follow state lost after translation: {metadata.get('followStateLostAfterTranslation', 'NOT MEASURED')}",
        "",
        "## F. Broadcast validation",
        "",
        "### Internal pipeline",
        "",
        f"- NDI submissions offered by the output pipeline: "
        f"{event_counts.get(models.EVENT_NDI_FRAME, 0)}",
        f"- NDI frames enqueued for the sender thread: "
        f"{len(ndi_enqueued)}",
        f"- NDI frames accepted by the sender thread: "
        f"{len(ndi_accepted)}",
        f"- NDI status events: {event_counts.get(models.EVENT_NDI_STATUS, 0)}",
        f"- Renderer frame sample records: "
        f"{event_counts.get(models.EVENT_RENDERER_FRAME, 0)}",
        f"- HDMI frame sample records (1 Hz): "
        f"{event_counts.get(models.EVENT_HDMI_FRAME, 0)}",
        f"- HDMI Qt frame swaps observed (sum of samples): {hdmi_swaps}",
        f"- NDI sender: {metadata.get('ndiState') or latest_ndi.get('state') or 'NOT RECORDED'}",
        f"- NDI source name: {metadata.get('ndiSource') or latest_ndi.get('sourceName') or 'NOT RECORDED'}",
        f"- NDI configured frame rate: {metadata.get('ndiFrameRate') or '29.97 fps (configuration)'}",
        f"- NDI measured submission rate: {metadata.get('ndiSubmissionFps') or latest_ndi.get('fps') or 'NOT MEASURED'}",
        f"- NDI output resolution: {metadata.get('ndiResolution') or latest_ndi.get('resolution') or 'NOT RECORDED'}",
        f"- NDI frame format: {metadata.get('ndiFrameFormat') or 'BGRA (existing sender contract)'}",
        f"- NDI startup time: {_fmt(startup_ms, ' ms')}",
        f"- NDI shutdown time: {_fmt(shutdown_ms, ' ms')}",
        f"- NDI cumulative frames submitted by the sender: "
        f"{metadata.get('ndiFramesSubmitted') or latest_ndi.get('framesSubmitted') or len(ndi_accepted) or 'NOT MEASURED'}",
        f"- NDI cumulative frames actually received by an external consumer: "
        f"{metadata.get('ndiFramesReceived') or 'NOT MEASURED'}",
        f"- HDMI output resolution: {metadata.get('outputResolution') or 'NOT RECORDED'}",
        f"- HDMI refresh-rate configuration: {metadata.get('hdmiRefreshRate') or 'NOT MEASURED'}",
        f"- Screens observed: {metadata.get('screens') or 'NOT RECORDED'}",
        f"- HDMI output state: {metadata.get('outputMode') or 'NOT RECORDED'}",
        "",
        "A submitted NDI frame is not proof that OBS or another receiver decoded or "
        "displayed it. External receiver validation is reported separately.",
        "",
        "### External receiver",
        "",
        f"- NDI: {metadata.get('ndiExternalReceiver') or 'NOT MEASURED'}",
        f"- HDMI: {metadata.get('hdmiExternalDisplay') or 'NOT MEASURED'}",
        "",
        "Internal HDMI frame submission is not a measurement of panel response. "
        "Physical display validation requires an external capture or a second display.",
        "",
        "## G. Resource usage",
        "",
    ])
    resource_summary = metadata.get("resourceSummary") or {}
    cpu_summary = resource_summary.get("cpuPercent") or {}
    memory_summary = resource_summary.get("memoryWorkingSetMb") or {}
    lines.extend([
        f"- CPU (1 Hz samples, n={resource_summary.get('samples', 'NOT MEASURED')}): "
        f"median {_fmt(cpu_summary.get('median'), ' %')} · "
        f"max {_fmt(cpu_summary.get('max'), ' %')}",
        f"- Working set: {_fmt(metadata.get('memoryWorkingSetMb'), ' MB')} "
        f"(sample); median {_fmt(memory_summary.get('median'), ' MB')}",
        f"- Peak working set: {_fmt(metadata.get('memoryPeakMb'), ' MB')}",
        f"- Process count: {_fmt(metadata.get('processCount'))} "
        f"({metadata.get('processCountScope') or 'scope NOT RECORDED'})",
        f"- Threads: {_fmt(metadata.get('threadCount'))} · "
        f"handles: {_fmt(metadata.get('handleCount'))}",
        f"- Child processes: {_fmt(metadata.get('childProcesses'))}",
        f"- Sampling method: {resource_summary.get('samplingMethod') or metadata.get('cpuSampleMethod') or 'NOT RECORDED'}",
        f"- Shutdown: {_fmt(metadata.get('shutdown'))}",
        "",
        "A short sample is not representative of a long sermon; report the duration "
        "with any CPU or memory figure.",
    ])
    lines.extend([
        "",
        "Process count is the number of operating-system processes visible to "
        "psutil, not a thread or handle count. Threads and handles are reported "
        "separately above.",
        "",
        "## H. Failures and recommendations",
        "",
    ])
    failures = list(metadata.get("failures") or [])
    if not failures:
        lines.append("No failures were recorded in this session.")
    else:
        for index, failure in enumerate(failures, 1):
            if isinstance(failure, dict):
                lines.append(f"### Failure {index}")
                lines.append("")
                for key in ("expected", "actual", "events", "timing",
                            "subsystem", "evidence", "recommendation"):
                    value = failure.get(key)
                    if value:
                        lines.append(f"- **{key.title()}:** {value}")
                lines.append("")
            else:
                lines.append(f"- {failure}")
    lines.extend([
        "",
        "## Measurement limitations",
        "",
        "- Microphone onset is the existing VAD activity event, not a sample-accurate",
        "  acoustic boundary.",
        "- NDI submission is internal to the sender. No external receiver is implied.",
        "- HDMI frame-swap observation is not physical panel response.",
        "- Synthetic scenarios use controlled transcript input and are never reported",
        "  as microphone-to-display latency.",
        "",
    ])
    return "\n".join(lines)
