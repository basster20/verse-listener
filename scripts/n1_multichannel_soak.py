"""Few-minute synthetic soak of the multichannel path (no hardware).

Real module (AudioChannelService: capture, analyzer, router, converter,
consumers) + VSL ChannelCapture adapter, fed by an 8-channel 48 kHz synthetic
stream at real-time cadence (one 100 ms block every 100 ms).  A pump thread
pulls 100 ms 16 kHz PCM16 blocks like NemotronListener's capture thread; a
meter thread polls channel metrics at 10 Hz like the Qt timer; the channel
switches every ``switch_every`` seconds.  Every delivered block is checked to
carry exactly one channel's tone (20 ms segment fits).

The pipeline's CPU figure excludes the harness's own work (tone synthesis and
the block checks), which is timed per thread and subtracted.

usage (from native-prototype, with PYTHONPATH=src):
    python scripts/n1_multichannel_soak.py <seconds> <out_json> [switch_every]
"""
import json
import random
import sys
import threading
import time
from pathlib import Path

import numpy as np
import psutil

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
import test_n1190_multichannel_isolation as t  # noqa: E402

SECONDS = float(sys.argv[1])
OUT = sys.argv[2]
SWITCH_EVERY = float(sys.argv[3]) if len(sys.argv) > 3 else 5.0
RATE = 48000
TONES = (300.0, 440.0, 600.0, 880.0, 1200.0, 1500.0, 1800.0, 2200.0)

backend = t.ToneBackend([t._raw("Synthetic 8ch Mixer", 3, 8, float(RATE))])
streams: list = []
factory = t._module_factory(backend, streams, tones=TONES, amps=(0.25,) * 8)
source = t._source(factory, channel=0, rate=RATE, name="Synthetic 8ch Mixer")
proc = psutil.Process()

stop = threading.Event()
blocks_seen = 0
mixed: list[dict] = []
labels: list[int] = []
pump_gaps: list[float] = []
errors: list[str] = []
harness_cpu = [0.0, 0.0]   # block checks, tone synthesis (excluded from pipeline CPU)


def pump() -> None:
    global blocks_seen
    last = None
    try:
        for block in source.blocks(stop):
            now = time.perf_counter()
            if last is not None:
                pump_gaps.append(now - last)
            last = now
            harness0 = time.thread_time()
            samples = np.frombuffer(block, dtype=np.int16).astype(np.float64) / 32768.0
            segs, worst = t._segment_labels(samples, list(TONES))
            harness_cpu[0] += time.thread_time() - harness0
            label = next(iter(segs)) if len(segs) == 1 else -1
            if len(segs) != 1 or worst >= -50.0:
                mixed.append({"block": blocks_seen, "segments": sorted(segs), "worst_db": worst})
            labels.append(label)
            blocks_seen += 1
    except Exception as exc:  # noqa: BLE001
        errors.append(f"pump: {exc!r}")


def feed() -> None:
    """Real-time cadence: block k is pushed at t0 + k * 100 ms."""
    while not streams or not streams[-1].running:
        if stop.is_set():
            return
        time.sleep(0.002)
    stream = streams[-1]
    t0 = time.perf_counter()
    k = 0
    while not stop.is_set():
        due = t0 + k * 0.1
        delay = due - time.perf_counter()
        if delay > 0:
            time.sleep(delay)
        if stream.running:
            # Tone synthesis is the stand-in microphone, not the pipeline:
            # timed apart.  The callback itself (push) is the pipeline.
            harness0 = time.thread_time()
            block = stream.next_block()
            harness_cpu[1] += time.thread_time() - harness0
            t_cb = time.perf_counter()
            stream.callback(block, block.shape[0], {}, None)
            stream.push_seconds.append(time.perf_counter() - t_cb)
        k += 1


meter_seconds: list[float] = []


def meters() -> None:
    while not stop.is_set():
        started = time.perf_counter()
        try:
            source.channel_metrics()
        except Exception as exc:  # noqa: BLE001
            errors.append(f"meters: {exc!r}")
        meter_seconds.append(time.perf_counter() - started)
        time.sleep(0.1)


threads = [threading.Thread(target=f, daemon=True, name=f.__name__) for f in (pump, feed, meters)]
proc.cpu_percent(None)
cpu0 = proc.cpu_times()
for th in threads:
    th.start()
while source.session is None and not errors:
    time.sleep(0.01)

rng = random.Random(1190)
switches: list[dict] = []
samples: list[dict] = []
started = time.monotonic()
next_switch = started + SWITCH_EVERY
next_sample = started
rss0 = None
while time.monotonic() - started < SECONDS and not errors:
    now = time.monotonic()
    if now >= next_sample:
        diag = source.diagnostics().get("module") or {}
        cap = diag.get("capture") or {}
        worker = diag.get("worker") or {}
        consumers = diag.get("consumers") or [{}]
        rss = proc.memory_info().rss
        rss0 = rss0 or rss
        samples.append({
            "t": round(now - started, 1), "rss_mb": round(rss / 2**20, 2),
            "threads": proc.num_threads(), "blocks": blocks_seen,
            "capture_queue_depth": cap.get("queue_depth"),
            "capture_dropped_blocks": cap.get("dropped_blocks"),
            "capture_overflows": cap.get("overflows"),
            "consumer": consumers[0] if consumers else {},
        })
        next_sample = now + 10.0
    if now >= next_switch:
        current = source.channel_index
        target = rng.choice([c for c in range(8) if c != current])
        t_req = time.perf_counter()
        result = source.select_channel(target)
        switches.append({"to": target, "generation": result["generation"],
                         "flushed": result["flushed_packets"],
                         "call_ms": round((time.perf_counter() - t_req) * 1000, 3),
                         "at_block": blocks_seen})
        next_switch = now + SWITCH_EVERY
    time.sleep(0.02)

elapsed = time.monotonic() - started
cpu1 = proc.cpu_times()
final = source.diagnostics()
stop.set()
time.sleep(0.3)
source.abort()
for th in threads:
    th.join(timeout=2.0)

if not streams:
    raise SystemExit(f"no stream opened; errors={errors}")
stream = streams[-1]
mod = final.get("module") or {}
cap = mod.get("capture") or {}
worker = mod.get("worker") or {}
runs = [labels[0]] + [b for a, b in zip(labels, labels[1:]) if b != a] if labels else []
expected = [0] + [s["to"] for s in switches]
gaps = np.array(pump_gaps[5:]) if len(pump_gaps) > 5 else np.array([0.1])
push = np.array(stream.push_seconds) if stream.push_seconds else np.array([0.0])
cpu_s = (cpu1.user - cpu0.user) + (cpu1.system - cpu0.system)
report = {
    "seconds": round(elapsed, 1),
    "channels": 8, "capture_rate": RATE, "switch_every_s": SWITCH_EVERY,
    "blocks_delivered": blocks_seen,
    "blocks_expected_realtime": int(elapsed / 0.1),
    "mixed_blocks": len(mixed), "mixed_detail": mixed[:10],
    "switches": len(switches),
    "channel_runs_match_switch_order": runs == expected,
    "switch_call_ms_max": max((s["call_ms"] for s in switches), default=0.0),
    "switch_call_ms_avg": round(float(np.mean([s["call_ms"] for s in switches])), 3) if switches else 0.0,
    "flushed_packets_total": sum(s["flushed"] for s in switches),
    "stale_packets_dropped": source.stale_packets,
    "switch_bytes_discarded": source.discarded_switch_bytes,
    "cpu_seconds_process": round(cpu_s, 3),
    "cpu_seconds_harness": round(sum(harness_cpu), 3),
    "cpu_seconds_pipeline": round(cpu_s - sum(harness_cpu), 3),
    "cpu_percent_of_one_core_pipeline": round(100.0 * (cpu_s - sum(harness_cpu)) / elapsed, 2),
    "rss_mb_start": round((rss0 or 0) / 2**20, 2),
    "rss_mb_end": samples[-1]["rss_mb"] if samples else None,
    "rss_mb_max": max((s["rss_mb"] for s in samples), default=None),
    "threads_end": samples[-1]["threads"] if samples else None,
    "callback_ms_avg": round(float(push.mean()) * 1000, 4),
    "callback_ms_p99": round(float(np.percentile(push, 99)) * 1000, 4),
    "callback_ms_max": round(float(push.max()) * 1000, 4),
    "module_callback_avg_ms": round((cap.get("callback_duration_avg_s") or 0) * 1000, 4),
    "module_callback_max_ms": round((cap.get("callback_duration_max_s") or 0) * 1000, 4),
    "worker_processing_avg_ms": round((worker.get("processing_time_avg_s") or 0) * 1000, 4),
    "worker_processing_max_ms": round((worker.get("processing_time_max_s") or 0) * 1000, 4),
    "pipeline_latency_avg_ms": round((worker.get("pipeline_latency_avg_s") or 0) * 1000, 3),
    "pipeline_latency_max_ms": round((worker.get("pipeline_latency_max_s") or 0) * 1000, 3),
    "capture_dropped_blocks": cap.get("dropped_blocks"),
    "capture_dropped_frames": cap.get("dropped_frames"),
    "capture_overflows": cap.get("overflows"),
    "capture_queue_depth_max_sampled": max((s["capture_queue_depth"] or 0 for s in samples), default=0),
    "worker_errors": worker.get("errors"),
    "reconnects": worker.get("reconnects"),
    "block_gap_ms_avg": round(float(gaps.mean()) * 1000, 3),
    "block_gap_ms_max": round(float(gaps.max()) * 1000, 3),
    "meter_poll_ms_avg": round(float(np.mean(meter_seconds)) * 1000, 4) if meter_seconds else 0,
    "meter_poll_ms_max": round(float(np.max(meter_seconds)) * 1000, 4) if meter_seconds else 0,
    "errors": errors,
    "samples": samples,
    "switch_log": switches,
}
with open(OUT, "w", encoding="utf-8") as handle:
    json.dump(report, handle, indent=2, default=str)
print(json.dumps({k: v for k, v in report.items() if k not in ("samples", "switch_log", "mixed_detail")}, indent=1, default=str))
