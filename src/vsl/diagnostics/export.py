"""File exports for diagnostic sessions: JSON, CSV and Markdown."""

from __future__ import annotations

import csv
import json
import re
from pathlib import Path


_SAFE = re.compile(r"[^A-Za-z0-9._-]+")


def unique_session_dir(root: Path, session_id: str) -> Path:
    """Return a never-before-used session folder below ``root``."""

    root = Path(root)
    stem = _SAFE.sub("-", str(session_id or "session")).strip("-") or "session"
    candidate = root / stem
    index = 2
    while candidate.exists():
        candidate = root / f"{stem}_{index}"
        index += 1
    candidate.mkdir(parents=True, exist_ok=False)
    return candidate


def _write_json(path: Path, payload: dict) -> None:
    with path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, sort_keys=True, default=str)
        handle.write("\n")


def _write_events_csv(path: Path, events: list[dict]) -> None:
    fieldnames: list[str] = []
    for event in events:
        for key in event:
            if key not in fieldnames:
                fieldnames.append(key)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames or ["event"])
        writer.writeheader()
        for event in events:
            writer.writerow({key: event.get(key, "") for key in fieldnames})


def _write_transitions_csv(path: Path, transitions: list[dict]) -> None:
    fieldnames = [
        "expected", "current", "proposed", "accepted", "actual", "correct",
        "late", "missed", "duplicated", "incorrectlyAdvanced", "stale",
        "cancelled", "mode", "correlationId", "latencyMs", "reason",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in transitions:
            writer.writerow({key: row.get(key, "") for key in fieldnames})


def export_snapshot(directory: Path, snapshot: dict) -> dict:
    """Write one complete snapshot and its human report."""

    from .report import build_markdown_report

    target = Path(directory)
    target.mkdir(parents=True, exist_ok=True)
    try:
        _write_json(target / "session.json", snapshot)
        _write_events_csv(target / "events.csv", list(
            (snapshot.get("trace") or {}).get("events") or []))
        _write_transitions_csv(target / "transitions.csv",
                               list(snapshot.get("transitions") or []))
        (target / "report.md").write_text(
            build_markdown_report(snapshot), encoding="utf-8")
        return {
            "ok": True,
            "directory": str(target),
            "files": ["session.json", "events.csv", "transitions.csv", "report.md"],
        }
    except Exception as exc:  # noqa: BLE001 - export failure is reported, not raised
        return {"ok": False, "error": f"{exc.__class__.__name__}: {exc}",
                "directory": str(target)}
