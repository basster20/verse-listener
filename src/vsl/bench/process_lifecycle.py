"""Reproducible evidence that VSL owns and reaps every process it starts.

Runs the real application controller (same window, same startup worker, same
Nemotron server and microphone listener as ``python -m vsl``) in a child
process, drives it through a lifecycle scenario, then inspects the actual
Windows process table with ``psutil`` before and after the child exits.

Usage::

    PYTHONPATH=src .venv/Scripts/python.exe -m vsl.bench.process_lifecycle \
        --out bench_out/n1110h_stabilization/process_lifecycle

Each scenario writes ``<out>/<scenario>/report.json`` and a combined
``summary.json`` plus ``summary.md`` in the output root.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parents[3]

MODEL_FRAGMENT = "nemotron-speech-streaming-en-0.6b"
SCENARIOS = ("normal", "loading", "stop_restart", "repeat", "outputs", "dual", "abnormal", "crash")
CHILD_SCENARIOS = SCENARIOS + ("hold",)


# ── shared helpers ───────────────────────────────────────────────────────────


def _emit(log_path: Path, stage: str, **extra) -> None:
    payload = {"stage": stage, "t": round(time.time(), 3), "pid": os.getpid(), **extra}
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(payload) + "\n")


def _process_row(proc: psutil.Process) -> dict:
    with proc.oneshot():
        cpu = proc.cpu_percent(interval=None)
        return {
            "pid": proc.pid,
            "ppid": proc.ppid(),
            "name": proc.name(),
            "exe": proc.exe(),
            "cmdline": " ".join(proc.cmdline())[:500],
            "created": round(proc.create_time(), 3),
            "rss_mb": round(proc.memory_info().rss / 1048576, 1),
            "cpu_percent": cpu,
            "num_threads": proc.num_threads(),
        }


def tree(root_pid: int) -> list[dict]:
    """The live process tree rooted at ``root_pid`` (root first)."""

    try:
        root = psutil.Process(root_pid)
    except psutil.Error:
        return []
    rows = []
    for proc in [root] + root.children(recursive=True):
        try:
            rows.append(_process_row(proc))
        except psutil.Error:
            continue
    return rows


def system_stage() -> dict:
    """A cheap whole-machine stage: CPU sample, memory and speech processes."""

    cpu = psutil.cpu_percent(interval=0.4)
    memory = psutil.virtual_memory()
    speech = []
    for proc in psutil.process_iter(["pid", "name"]):
        try:
            name = (proc.info.get("name") or "").lower()
            if "nemo-speech" in name:
                speech.append(proc.info["pid"])
        except psutil.Error:
            continue
    return {
        "cpu_percent": cpu,
        "memory_used_mb": round(memory.used / 1048576, 1),
        "process_count": len(psutil.pids()),
        "nemo_speech_pids": speech,
    }


def stage_log(log_path: Path) -> list[dict]:
    if not log_path.exists():
        return []
    rows = []
    for line in log_path.read_text(encoding="utf-8").splitlines():
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows


def _nemo_processes(model_dir: str) -> list[dict]:
    """Every Nemotron process this test can attribute to the VSL runtime."""

    rows = []
    for proc in psutil.process_iter(["pid", "name", "cmdline"]):
        try:
            name = (proc.info.get("name") or "").lower()
            cmdline = " ".join(proc.info.get("cmdline") or [])
            if "nemo-speech" in name and MODEL_FRAGMENT in cmdline:
                rows.append({"pid": proc.pid, "cmdline": cmdline[:300]})
        except psutil.Error:
            continue
    return rows


# ── child: the real application lifecycle ────────────────────────────────────


def run_child(scenario: str, log_path: Path, data_dir: Path, close_file: Path) -> int:
    import logging

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    from PySide6.QtCore import QTimer

    from vsl.application.app import AppController
    from vsl.main import _register_fonts, create_application, create_operator_view

    application = create_application(software=True)
    _register_fonts(ROOT / "assets")
    emit = lambda stage, **extra: _emit(log_path, stage, **extra)  # noqa: E731
    emit("launching", scenario=scenario)

    controller = AppController(ROOT, data_dir, open_outputs=scenario == "outputs")
    application.aboutToQuit.connect(controller.on_about_to_quit)
    operator = create_operator_view(controller)
    emit("window_shown")

    state = {"started": time.monotonic(), "close_at": None, "closed": False, "cycles": 0}
    listen = scenario != "loading"

    controller.startup.prepare()
    QTimer.singleShot(0, controller.startup.start)

    def close() -> None:
        if state["closed"]:
            return
        state["closed"] = True
        emit("before_close", phase=controller.asr.phase, listening=controller.asr.listening,
             tree=tree(os.getpid()))
        operator.close()
        emit("close_returned", visible=operator.isVisible())

    def begin_listening() -> None:
        started = controller.asr.startListening()
        emit("listening_requested", ok=started, error=controller.asr.error)

    def tick() -> None:
        elapsed = time.monotonic() - state["started"]
        if close_file.exists() and not state["closed"]:
            close()
            return
        if scenario == "loading":
            if elapsed >= 1.2:
                close()
            return
        if controller.startup.failed:
            emit("startup_failed", error=controller.startup.error)
            close()
            return
        if not controller.startup.ready:
            return
        if "ready_at" not in state:
            state["ready_at"] = time.monotonic()
            emit("model_ready", tree=tree(os.getpid()))
            if scenario == "outputs":
                emit("output_activated", ok=controller.output.activate("direct"))
            if listen:
                begin_listening()
                state["listening_at"] = time.monotonic()
        if controller.asr.phase in {"listening", "ready"} and not state.get("listening_emitted"):
            state["listening_emitted"] = True
            emit("listening_active", phase=controller.asr.phase, tree=tree(os.getpid()))
        if controller.asr.phase != state.get("phase"):
            state["phase"] = controller.asr.phase
            emit("asr_phase", phase=controller.asr.phase, info=controller.asr.error)

        since_ready = time.monotonic() - state["ready_at"]
        if scenario == "normal":
            if since_ready > 6:
                close()
        elif scenario == "stop_restart":
            if not state.get("stopped1") and since_ready > 2:
                state["stopped1"] = True
                controller.asr.stopListening()
                emit("stop_requested")
            elif state.get("stopped1") and not state.get("restarted") and controller.asr.phase == "idle":
                state["restarted"] = True
                begin_listening()
                emit("restart_requested")
                state["restart_at"] = time.monotonic()
            elif state.get("restarted") and time.monotonic() - state.get("restart_at", 0) > 3:
                close()
        elif scenario == "repeat":
            cycles = state.get("cycles", 0)
            phase = controller.asr.phase
            if cycles >= 3 and phase == "idle":
                close()
            elif state.get("cycle") == "listening" and phase == "listening":
                if time.monotonic() - state["cycle_started"] > 1.0:
                    controller.asr.stopListening()
                    state["cycle"] = "stopping"
            elif state.get("cycle") == "stopping" and phase == "idle":
                state["cycles"] = cycles + 1
                emit("cycle_done", cycles=state["cycles"])
                state["cycle"] = "idle"
            elif state.get("cycle", "idle") == "idle" and cycles < 3:
                begin_listening()
                state["cycle"] = "listening"
                state["cycle_started"] = time.monotonic()

    timer = QTimer()
    timer.timeout.connect(tick)
    timer.start(200)
    code = application.exec()
    emit("event_loop_exit", code=code)
    emit("python_exit")
    return 0


# ── supervisor ───────────────────────────────────────────────────────────────


def _spawn(scenario: str, out_dir: Path, name: str, close_file: Path, data_dir: Path):
    out_dir.mkdir(parents=True, exist_ok=True)
    log_path = out_dir / f"{name}.jsonl"
    log_path.write_text("", encoding="utf-8")
    stdout = (out_dir / f"{name}_stdout.txt").open("w", encoding="utf-8")
    env = dict(os.environ)
    env.update({
        "LIFECYCLE_LOG": str(log_path),
        "LIFECYCLE_DATA": str(data_dir),
        "LIFECYCLE_CLOSE_FILE": str(close_file),
        "PYTHONPATH": str(ROOT / "src"),
        "PYTHONUNBUFFERED": "1",
        "QT_QPA_PLATFORM": "offscreen",
        "QT_QUICK_BACKEND": "software",
    })
    proc = subprocess.Popen(
        [sys.executable, "-m", "vsl.bench.process_lifecycle", "--child",
         "--scenario", scenario, "--log", str(log_path), "--data", str(data_dir),
         "--close-file", str(close_file)],
        env=env,
        stdout=stdout,
        stderr=subprocess.STDOUT,
        text=True,
    )
    return proc, log_path, stdout


def _wait_for(proc_log: Path, stages: set[str], timeout: float) -> dict | None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        for row in stage_log(proc_log):
            if row.get("stage") in stages:
                return row
        time.sleep(0.2)
    return None


def _track(proc: subprocess.Popen, tracked: dict[int, dict], cpu_peak: dict[int, float]) -> None:
    for row in tree(proc.pid):
        tracked[row["pid"]] = row
        if row["name"].lower() in {"nemo-speech.exe", "python.exe"}:
            cpu_peak[row["pid"]] = max(cpu_peak.get(row["pid"], 0.0), row["cpu_percent"])


def _survivors(tracked: dict[int, dict], skip: set[int]) -> list[dict]:
    alive = []
    for pid, info in tracked.items():
        if pid in skip:
            continue
        try:
            proc = psutil.Process(pid)
            if proc.is_running() and proc.status() != psutil.STATUS_ZOMBIE:
                alive.append({**info, "status": proc.status(),
                              "rss_mb": round(proc.memory_info().rss / 1048576, 1)})
        except psutil.Error:
            continue
    return alive


def _run_single(scenario: str, out_dir: Path) -> dict:
    baseline = system_stage()
    name = "child"
    close_file = out_dir / "close.flag"
    if close_file.exists():
        close_file.unlink()
    proc, log_path, stdout = _spawn(scenario, out_dir, name, close_file, out_dir / "data")
    tracked: dict[int, dict] = {}
    cpu_peak: dict[int, float] = {}
    snapshots: list[dict] = []
    started = time.time()
    killed_nemo = False
    close_sent = False
    recorded: set[str] = set()
    while proc.poll() is None and time.time() - started < 240:
        _track(proc, tracked, cpu_peak)
        stages = stage_log(log_path)
        names = {row.get("stage") for row in stages}
        app_pid = next((r["pid"] for r in stages if r["stage"] == "launching"), None)
        for marker in ("stop_requested", "restart_requested"):
            if marker in names and marker not in recorded and app_pid:
                recorded.add(marker)
                snapshots.append({"stage": marker, "tree": tree(app_pid), "system": system_stage()})
        if scenario == "abnormal" and "listening_active" in names and not killed_nemo and app_pid:
            snapshots.append({"stage": "abnormal_before_kill", "tree": tree(app_pid), "system": system_stage()})
            psutil.Process(app_pid).kill()
            killed_nemo = True
        if scenario == "crash" and "listening_active" in names and not killed_nemo and app_pid:
            nemo = next((p for p in tree(app_pid) if "nemo-speech" in p["name"].lower()), None)
            if nemo is not None:
                snapshots.append({"stage": "worker_crash", "tree": tree(app_pid), "system": system_stage()})
                psutil.Process(nemo["pid"]).kill()
                killed_nemo = True
                state_crash = time.time()
        if scenario == "crash" and killed_nemo and not close_sent and time.time() - state_crash > 8:
            close_file.write_text("close", encoding="utf-8")
            close_sent = True
        if scenario == "outputs" and "listening_active" in names and not close_sent:
            time.sleep(2.0)
            close_file.write_text("close", encoding="utf-8")
            close_sent = True
        time.sleep(0.3)
    try:
        exit_code = proc.wait(timeout=60)
    except subprocess.TimeoutExpired:
        for pid in sorted(tracked, reverse=True):
            try:
                psutil.Process(pid).kill()
            except psutil.Error:
                pass
        proc.kill()
        exit_code = proc.wait(timeout=30)
        snapshots.append({"stage": "supervisor_forced_exit", "system": system_stage()})
    stdout.close()

    time.sleep(2.0)
    after = system_stage()
    survivors = _survivors(tracked, skip={proc.pid})
    foreign_nemo = _nemo_processes(str(ROOT))
    stages = stage_log(log_path)
    report = {
        "scenario": scenario,
        "child_pid": proc.pid,
        "exit_code": exit_code,
        "duration_s": round(time.time() - started, 2),
        "baseline": baseline,
        "after": after,
        "stages": stages,
        "tracked_processes": list(tracked.values()),
        "cpu_peak": {str(pid): round(value, 2) for pid, value in cpu_peak.items()},
        "snapshots": snapshots,
        "survivors": survivors,
        "remaining_nemo_processes": foreign_nemo,
        "passed": (
            (exit_code != 0 if scenario == "abnormal" else exit_code == 0)
            and not survivors
            and not _owned_nemo_survives(after, baseline)
            and (scenario == "abnormal" or any(row["stage"] == "python_exit" for row in stages))
        ),
    }
    (out_dir / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def _owned_nemo_survives(after: dict, baseline: dict) -> bool:
    return sorted(after.get("nemo_speech_pids", [])) != sorted(baseline.get("nemo_speech_pids", []))


def _run_dual(out_dir: Path) -> dict:
    """Two instances: closing A must leave B's workers and listening alive."""

    baseline = system_stage()
    close_a = out_dir / "close_a.flag"
    close_b = out_dir / "close_b.flag"
    for path in (close_a, close_b):
        path.unlink(missing_ok=True)
    proc_a, log_a, stdout_a = _spawn("hold", out_dir, "instance_a", close_a, out_dir / "data_a")
    proc_b, log_b, stdout_b = _spawn("hold", out_dir, "instance_b", close_b, out_dir / "data_b")
    tracked_a: dict[int, dict] = {}
    tracked_b: dict[int, dict] = {}
    cpu_a: dict[int, float] = {}
    cpu_b: dict[int, float] = {}
    states: list[dict] = []
    ready_a = _wait_for(log_a, {"listening_active"}, 120)
    ready_b = _wait_for(log_b, {"listening_active"}, 120)
    deadline = time.time() + 20
    while time.time() < deadline:
        _track(proc_a, tracked_a, cpu_a)
        _track(proc_b, tracked_b, cpu_b)
        time.sleep(0.3)
    with_a = tree(proc_a.pid)
    with_b = tree(proc_b.pid)
    snapshots = [
        {"stage": "both_listening", "a": with_a, "b": with_b, "system": system_stage()},
    ]
    close_a.write_text("close", encoding="utf-8")
    closed_a_at = time.time()
    code_a = proc_a.wait(timeout=90)
    stdout_a.close()
    time.sleep(2)
    stages_a = stage_log(log_a)
    survivors_a = _survivors(tracked_a, skip={proc_a.pid})
    b_recovered = False
    b_tree_after_a = []
    deadline = time.time() + 30
    while time.time() < deadline:
        b_tree_after_a = tree(proc_b.pid)
        stages_b_now = stage_log(log_b)
        b_recovered = any(
            row.get("stage") == "asr_phase" and row.get("phase") == "listening"
            and row.get("t", 0) > closed_a_at
            for row in stages_b_now
        ) and any("nemo-speech" in row["name"].lower() for row in b_tree_after_a)
        if b_recovered:
            break
        time.sleep(0.5)
    # `b_recovered` only proves B *re-entered* listening. B must not have to
    # leave listening just because A closed: this used to require a redundant
    # `listening` phase event that a continuous session never emits, so a
    # healthy second instance was scored as a failure. The evidence below is
    # stronger and event-independent: B is alive, its own Python and speech
    # processes are still present, and it reported no listening transition
    # other than `listening` after A closed.
    stages_b_after = [row for row in stage_log(log_b) if row.get("t", 0) > closed_a_at]
    asr_after = [row for row in stages_b_after if row.get("stage") == "asr_phase"]
    # Releasing a shared audio device in A can make B's capture re-open; that
    # transient is exactly what recovery is for. What must not happen is B
    # *ending* anywhere other than listening.
    b_last_phase = str(asr_after[-1].get("phase")) if asr_after else "listening"
    b_reconnects = sum(1 for row in asr_after if row.get("phase") == "reconnecting")
    b_failed_after_a = b_last_phase != "listening"
    b_speech_alive = any("nemo-speech" in row["name"].lower() for row in b_tree_after_a)
    b_python_alive = any(row["name"].lower().startswith("python") for row in b_tree_after_a)
    b_alive = proc_b.poll() is None
    b_still_listening = bool(b_alive and b_speech_alive and b_python_alive
                             and not b_failed_after_a)
    snapshots.append({"stage": "a_closed", "a_survivors": survivors_a,
                      "b_tree": b_tree_after_a, "b_recovered": b_recovered,
                      "b_speech_alive": b_speech_alive,
                      "b_python_alive": b_python_alive,
                      "b_last_phase": b_last_phase,
                      "b_reconnects_after_a": b_reconnects,
                      "b_failed_after_a": b_failed_after_a,
                      "system": system_stage()})
    close_b.write_text("close", encoding="utf-8")
    code_b = proc_b.wait(timeout=90)
    stdout_b.close()
    time.sleep(2)
    survivors_b = _survivors(tracked_b, skip={proc_b.pid})
    after = system_stage()
    stages_b = stage_log(log_b)
    report = {
        "scenario": "dual",
        "instance_a": {"pid": proc_a.pid, "exit_code": code_a, "stages": stages_a,
                       "tracked": list(tracked_a.values()), "survivors": survivors_a},
        "instance_b": {"pid": proc_b.pid, "exit_code": code_b, "stages": stages_b,
                       "tracked": list(tracked_b.values()), "survivors": survivors_b},
        "ready_a": ready_a is not None,
        "ready_b": ready_b is not None,
        "b_survived_a_close": b_alive and b_still_listening,
        "snapshots": snapshots,
        "baseline": baseline,
        "after": after,
        "passed": (
            ready_a is not None and ready_b is not None
            and code_a == 0 and code_b == 0
            and not survivors_a and not survivors_b and b_alive and b_still_listening
            and not _owned_nemo_survives(after, baseline)
        ),
    }
    (out_dir / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def _write_summary(out_dir: Path, reports: list[dict]) -> None:
    (out_dir / "summary.json").write_text(json.dumps(reports, indent=2), encoding="utf-8")
    lines = ["# VSL process lifecycle evidence", "",
             f"Generated: {time.strftime('%Y-%m-%d %H:%M:%S')}", ""]
    for report in reports:
        lines.append(f"## {report['scenario']}")
        lines.append("")
        lines.append(f"- passed: **{report.get('passed')}**")
        if "exit_code" in report:
            lines.append(f"- child exit code: {report['exit_code']}, duration {report['duration_s']} s")
            lines.append(f"- survivors: {len(report['survivors'])}")
        lines.append(f"- remaining Nemotron PIDs: {report['after'].get('nemo_speech_pids')}")
        lines.append(f"- memory used after: {report['after'].get('memory_used_mb')} MB")
        lines.append("")
    (out_dir / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vsl-process-lifecycle")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--scenario", action="append", choices=CHILD_SCENARIOS)
    parser.add_argument("--child", action="store_true")
    parser.add_argument("--log", type=Path)
    parser.add_argument("--data", type=Path)
    parser.add_argument("--close-file", type=Path)
    args = parser.parse_args(argv)

    if args.child:
        scenario = (args.scenario or ["normal"])[-1]
        return run_child(scenario, args.log, args.data, args.close_file)
    if args.out is None:
        parser.error("--out is required unless --child is used")

    out_root = args.out
    out_root.mkdir(parents=True, exist_ok=True)
    reports = []
    for scenario in args.scenario or SCENARIOS:
        out_dir = out_root / scenario
        out_dir.mkdir(parents=True, exist_ok=True)
        started = time.time()
        if scenario == "dual":
            report = _run_dual(out_dir)
        else:
            report = _run_single(scenario, out_dir)
        report["elapsed_s"] = round(time.time() - started, 2)
        reports.append(report)
        print(f"{scenario}: passed={report.get('passed')} "
              f"exit={report.get('exit_code', report.get('instance_a', {}).get('exit_code'))} "
              f"survivors={len(report.get('survivors', []))}")
    _write_summary(out_root, reports)
    return 0 if all(report.get("passed") for report in reports) else 1


if __name__ == "__main__":
    raise SystemExit(main())
