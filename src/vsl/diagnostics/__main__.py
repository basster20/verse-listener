"""CLI for synthetic diagnostics and offline report generation.

Live sessions are started/stopped by the running application (``App.diagnostics``)
so the existing audio, ASR, Follow and output services are used directly.  The
CLI deliberately cannot attach a second microphone or ASR runtime.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .export import export_snapshot, unique_session_dir
from .report import build_markdown_report
from .scenarios import measure_diagnostic_overhead, run_synthetic_benchmark


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m vsl.diagnostics")
    sub = parser.add_subparsers(dest="command", required=True)

    bench = sub.add_parser("benchmark", help="run a controlled synthetic Follow scenario")
    bench.add_argument("--book", default="John")
    bench.add_argument("--chapter", type=int, default=3)
    bench.add_argument("--start-verse", type=int, default=1)
    bench.add_argument("--transitions", type=int, default=20)
    bench.add_argument("--translation", default="kjv")
    bench.add_argument("--output-root", default="bench_out/n1125_validation")

    overhead = sub.add_parser("overhead", help="repeat the controlled overhead probe")
    overhead.add_argument("--transitions", type=int, default=60)
    overhead.add_argument("--repeats", type=int, default=15)
    overhead.add_argument("--warmup", type=int, default=3)
    overhead.add_argument("--output", default="bench_out/n1125_1_validation/overhead.json")

    report = sub.add_parser("report", help="regenerate Markdown from a session.json")
    report.add_argument("session_json")
    report.add_argument("--output", default="")

    args = parser.parse_args(argv)
    if args.command == "benchmark":
        snapshot = run_synthetic_benchmark(
            book=args.book,
            chapter=args.chapter,
            start_verse=args.start_verse,
            transitions=args.transitions,
            translation=args.translation,
        )
        target = unique_session_dir(
            Path(args.output_root), f"synthetic-{snapshot['sessionId']}")
        result = export_snapshot(target, snapshot)
        print(json.dumps({
            "ok": bool(result.get("ok")),
            "directory": result.get("directory"),
            "mode": snapshot.get("mode"),
            "stageSummaries": snapshot.get("stageSummaries"),
            "accuracy": snapshot.get("accuracy"),
        }, indent=2, default=str))
        return 0 if result.get("ok") else 1
    if args.command == "overhead":
        result = measure_diagnostic_overhead(
            transitions=args.transitions, repeats=args.repeats, warmup=args.warmup)
        target = Path(args.output)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(result, indent=2, default=str) + "\n",
                          encoding="utf-8")
        print(json.dumps(result, indent=2, default=str))
        return 0
    if args.command == "report":
        snapshot = json.loads(Path(args.session_json).read_text(encoding="utf-8"))
        text = build_markdown_report(snapshot)
        if args.output:
            Path(args.output).write_text(text, encoding="utf-8")
            print(args.output)
        else:
            print(text)
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
