"""Run the four N-1.14.3 shutdown scenarios and check for leftover processes."""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYTHON = ROOT / ".venv/Scripts/python.exe"
PROBE = ROOT / "scripts/n1143_shutdown_probe.py"


def nemo_pids() -> list:
    import psutil

    found = []
    for proc in psutil.process_iter(["name"]):
        try:
            if str(proc.info.get("name") or "").lower().startswith("nemo-speech"):
                found.append(proc.pid)
        except Exception:  # noqa: BLE001
            continue
    return sorted(found)


def main() -> int:
    before = nemo_pids()
    results = []
    for mode in ("idle", "listening", "loading", "quit"):
        started = time.monotonic()
        proc = subprocess.run(
            [str(PYTHON), str(PROBE), mode],
            capture_output=True, text=True, timeout=300, cwd=str(ROOT),
        )
        elapsed = round(time.monotonic() - started, 2)
        payload: dict = {}
        for line in reversed(proc.stdout.splitlines()):
            line = line.strip()
            if line.startswith("{"):
                try:
                    payload = json.loads(line)
                    break
                except json.JSONDecodeError:
                    continue
        left = nemo_pids()
        results.append({
            "mode": mode,
            "exitCode": proc.returncode,
            "wallSeconds": elapsed,
            "acted": payload.get("acted"),
            "stateAtAction": payload.get("stateAtAction"),
            "phaseBeforeClose": payload.get("phaseBeforeClose"),
            "shutdownSteps": payload.get("shutdownSteps"),
            "shutdownState": payload.get("shutdownState"),
            "nemoPidsLeft": left,
            "stderrTail": (proc.stderr or "").strip().splitlines()[-6:],
        })
        print(json.dumps(results[-1]), flush=True)

    report = {"pidsBefore": before, "pidsAfterAll": nemo_pids(), "scenarios": results}
    out = ROOT / "logs/n1143_shutdown.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"report: {out}")
    ok = all(r["exitCode"] == 0 and not r["nemoPidsLeft"] for r in results)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
