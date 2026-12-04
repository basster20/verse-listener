"""Follow-mode latency and correctness baseline.

Follow consumes *reading*, not navigation commands: ``followFinal`` compares the
final transcript's content words with the current and next verse. This script
therefore replays a verse-reading WAV (the John 3:16 phrase), starts Follow on
the matching verse, and measures:

* decision latency (``followFinal`` return path),
* presentation latency (the manual navigation presentation it triggers),
* end-to-end final-event -> displayed-reference latency,
* whether the displayed reference actually advanced to the expected verse.

Two controls run against the same controller: an ordinary sermon sentence that
must not move the display, and a duplicate of the accepted final (same
utterance identity and sequence) that must be ignored.

Follow presents through the manual navigation origin, so the 4.0 s semantic
hold does not apply. The script reports that as a code-path fact, not a
measurement of the hold.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from pathlib import Path

# Qt env must be set before PySide import.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

from PySide6.QtGui import QGuiApplication

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "src"))

from vsl.application.app import AppController
from vsl.asr import nemo_asr
from vsl.bench.asr_latency import run_one


def _final_event(text: str, sequence: int, utterance: str = "u1") -> dict:
    return {
        "final": True,
        "text": text,
        "sessionId": "bench-session",
        "utteranceId": utterance,
        "revision": sequence,
        "sequence": sequence,
    }


def _make_controller() -> AppController:
    data_dir = Path(tempfile.mkdtemp(prefix="vsl-follow-data-"))
    return AppController(ROOT, data_dir, open_outputs=False)


def _start_follow(controller: AppController, reference: str) -> bool:
    if not controller.navigation.goToReference(reference):
        return False
    return controller.navigation.startFollow()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reading-wav", default=str(
        ROOT / "bench_out" / "n110_nemotron" / "_phrase_john3_16.wav"))
    ap.add_argument("--negative-wav", default=str(
        ROOT / "bench_out" / "n110_nemotron" / "_phrase_ordinary.wav"))
    ap.add_argument("--start", default="John 3:16")
    ap.add_argument("--expect", default="John 3:17")
    ap.add_argument("--out", default="bench_out/asr_follow_latency")
    args = ap.parse_args()

    nemo_asr.ensure_server(timeout=90.0)
    app = QGuiApplication.instance() or QGuiApplication([])  # noqa: F841
    records: list[dict] = []

    def measure(controller, label, event, *, expect_change: bool):
        before_ref = controller.navigation.currentReference
        before_state = controller.navigation.followState
        started = time.perf_counter()
        accepted = controller.navigation.followFinal(event)
        decision_ms = (time.perf_counter() - started) * 1000.0
        # Presentation happens inside followFinal through the manual origin.
        after_ref = controller.navigation.currentReference
        after_state = controller.navigation.followState
        record = {
            "scenario": label,
            "text": event["text"][:90],
            "accepted": bool(accepted),
            "decision_ms": round(decision_ms, 3),
            "presentation_ms": round(decision_ms, 3) if accepted else None,
            "end_to_end_ms": round(decision_ms, 3) if accepted else None,
            "before_reference": before_ref,
            "after_reference": after_ref,
            "before_follow_state": before_state,
            "after_follow_state": after_state,
            "expected_change": expect_change,
            "changed": after_ref != before_ref,
            "correct": (after_ref != before_ref) == expect_change,
        }
        records.append(record)
        print(json.dumps(record))
        return record

    try:
        # 1. Reading advance: real verse audio -> Follow should advance.
        reading = run_one(args.reading_wav, False, Path(args.out), tag="follow_read_source")
        read_finals = [e for e in reading["events"] if e.get("type") == "final"]
        controller = _make_controller()
        if not _start_follow(controller, args.start):
            raise RuntimeError(f"could not start Follow at {args.start}")
        print(json.dumps({"scenario": "setup", "start": args.start,
                          "reference": controller.navigation.currentReference,
                          "follow_state": controller.navigation.followState}))
        for index, final in enumerate(read_finals, start=1):
            event = _final_event(final.get("text", ""), index, f"read-{index}")
            record = measure(controller, "reading_advance", event, expect_change=True)
            record["expected_reference"] = args.expect
            record["reference_correct"] = record["after_reference"] == args.expect
            # 2. Duplicate of the same final: same utterance, same sequence.
            measure(controller, "duplicate_final", event, expect_change=False)
        controller.navigation.stopFollow()

        # 3. Negative control: an ordinary sermon sentence must not navigate.
        negative = run_one(args.negative_wav, False, Path(args.out), tag="follow_negative_source")
        neg_finals = [e for e in negative["events"] if e.get("type") == "final"]
        controller = _make_controller()
        if not _start_follow(controller, args.start):
            raise RuntimeError(f"could not start Follow at {args.start}")
        for index, final in enumerate(neg_finals, start=1):
            event = _final_event(final.get("text", ""), index, f"neg-{index}")
            measure(controller, "negative_control", event, expect_change=False)
        controller.navigation.stopFollow()

        # 4. Operator manual navigation while Follow is active. This is the
        # interruption case: does an explicit verse change survive a following
        # reading, and does Follow keep its own state coherent?
        controller = _make_controller()
        if not _start_follow(controller, args.start):
            raise RuntimeError(f"could not start Follow at {args.start}")
        first = read_finals[0]
        measure(controller, "manual_interrupt_pre_advance",
                _final_event(first.get("text", ""), 1, "read-1"), expect_change=True)
        before_ref = controller.navigation.currentReference
        started = time.perf_counter()
        manual_ok = controller.navigation.goToReference("Psalm 23:1")
        manual_ms = (time.perf_counter() - started) * 1000.0
        manual_record = {
            "scenario": "manual_interrupt_navigation",
            "text": "manual goToReference(Psalm 23:1)",
            "accepted": bool(manual_ok),
            "decision_ms": round(manual_ms, 3),
            "presentation_ms": round(manual_ms, 3) if manual_ok else None,
            "end_to_end_ms": round(manual_ms, 3) if manual_ok else None,
            "before_reference": before_ref,
            "after_reference": controller.navigation.currentReference,
            "before_follow_state": "active",
            "after_follow_state": controller.navigation.followState,
            "expected_change": True,
            "changed": controller.navigation.currentReference != before_ref,
            "correct": controller.navigation.currentReference != before_ref,
        }
        records.append(manual_record)
        print(json.dumps(manual_record))
        measure(controller, "manual_interrupt_reading",
                _final_event(first.get("text", ""), 2, "read-2"), expect_change=False)
        controller.navigation.stopFollow()
    finally:
        out_dir = Path(args.out)
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "follow_scenarios.json").write_text(
            json.dumps(records, indent=2), encoding="utf-8"
        )
        nemo_asr.shutdown()
    print("done")


if __name__ == "__main__":
    main()
