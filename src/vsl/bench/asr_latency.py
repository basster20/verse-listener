"""ASR streaming latency baseline for VSL (Nemotron 0.6B).

Replays a WAV file through NemotronListener(use_mic=False) in 100 ms blocks,
optionally at real-time cadence, and records first-partial/final latency plus
queue/backlog, CPU and memory samples. No production configuration is changed:
same model, same 16 kHz PCM16 100 ms blocks, same listener.

The resource sampler is diagnostic only. It samples the listener's own backlog
counters and the CPU/RSS of this process and the Nemotron server process; it
never feeds, drops or reorders audio.
"""
from __future__ import annotations

import argparse
import json
import os
import threading
import time
import wave
from pathlib import Path

import numpy as np

from ..asr import dsp, nemo_asr

BLOCK_SAMPLES = 1600
BLOCK_SECONDS = BLOCK_SAMPLES / 16000.0
SILENCE_BLOCK = bytes(BLOCK_SAMPLES * 2)


def load_wav_16k(path: str) -> bytes:
    with wave.open(path, "rb") as w:
        channels = w.getnchannels()
        rate = w.getframerate()
        frames = w.readframes(w.getnframes())
    samples = np.frombuffer(frames, dtype=np.int16)
    if channels > 1:
        samples = samples.reshape(-1, channels).mean(axis=1).astype(np.int16)
    pcm = samples.astype("<i2").tobytes()
    if rate != 16000:
        pcm = dsp.resample_pcm16(pcm, rate, 16000)
    return pcm


def build_blocks(pcm: bytes, repeats: int = 1, gap_s: float = 0.0) -> list[bytes]:
    """Split PCM into 100 ms blocks and optionally repeat with silence gaps.

    Silence blocks are real PCM16 silence on the same single stream, which is
    what a paused speaker looks like to the listener. They are not a second
    microphone or a separate stream.
    """
    blocks = [pcm[i:i + BLOCK_SAMPLES * 2] for i in range(0, len(pcm), BLOCK_SAMPLES * 2)]
    if blocks and len(blocks[-1]) < 2:
        blocks = blocks[:-1]
    repeats = max(1, int(repeats))
    gap_blocks = max(0, int(round(float(gap_s) / BLOCK_SECONDS)))
    out: list[bytes] = []
    for index in range(repeats):
        out.extend(blocks)
        if index + 1 < repeats and gap_blocks:
            out.extend([SILENCE_BLOCK] * gap_blocks)
    return out


def _rss_mb(proc) -> float | None:
    try:
        return round(proc.memory_info().rss / (1024 * 1024), 1)
    except Exception:  # noqa: BLE001 - diagnostics must never break a run
        return None


def _server_process():
    """Return a psutil process for the Nemotron server, or None."""
    try:
        import psutil
    except Exception:  # noqa: BLE001 - psutil is optional
        return None
    pid = None
    proc = getattr(nemo_asr, "_process", None)
    try:
        if proc is not None and proc.poll() is None:
            pid = proc.pid
    except Exception:  # noqa: BLE001
        pid = None
    if pid is None:
        owner = getattr(nemo_asr, "_port_owner", None)
        if callable(owner):
            try:
                value = owner()
                pid = int(value) if value else None
            except Exception:  # noqa: BLE001
                pid = None
    if not pid:
        return None
    try:
        return psutil.Process(pid)
    except Exception:  # noqa: BLE001
        return None


class ResourceSampler(threading.Thread):
    """Sample backlog and CPU/RSS without touching the audio path."""

    def __init__(self, listener, interval_s: float = 0.025) -> None:
        super().__init__(name="vsl-resource-sampler", daemon=True)
        self.listener = listener
        self.interval_s = max(0.01, float(interval_s))
        self.samples: list[dict] = []
        self._stop = threading.Event()
        self._psutil = None
        self._self_proc = None
        self._server_proc = None
        try:
            import psutil

            self._psutil = psutil
            self._self_proc = psutil.Process()
            self._self_proc.cpu_percent(None)
        except Exception:  # noqa: BLE001
            self._psutil = None
            self._self_proc = None
        self._server_proc = _server_process()
        if self._server_proc is not None:
            try:
                self._server_proc.cpu_percent(None)
            except Exception:  # noqa: BLE001
                self._server_proc = None

    def run(self) -> None:
        start = time.perf_counter()
        while not self._stop.wait(self.interval_s):
            listener = self.listener
            now = time.perf_counter()
            sample = {
                "t_ms": round((now - start) * 1000.0, 1),
                "backlog_blocks": int(getattr(listener, "backlog", 0) or 0),
                "backlog_ms": round(float(getattr(listener, "backlog_ms", 0.0) or 0.0), 1),
                "queue_bytes": int(getattr(listener, "_queue_bytes", 0) or 0),
                "blocks": int(getattr(listener, "blocks", 0) or 0),
                "dropped": int(getattr(listener, "dropped", 0) or 0),
                "self_cpu_pct": None,
                "self_rss_mb": None,
                "server_cpu_pct": None,
                "server_rss_mb": None,
            }
            if self._self_proc is not None:
                try:
                    sample["self_cpu_pct"] = round(self._self_proc.cpu_percent(None), 1)
                except Exception:  # noqa: BLE001
                    pass
                sample["self_rss_mb"] = _rss_mb(self._self_proc)
            if self._server_proc is not None:
                try:
                    sample["server_cpu_pct"] = round(self._server_proc.cpu_percent(None), 1)
                except Exception:  # noqa: BLE001
                    self._server_proc = None
                else:
                    sample["server_rss_mb"] = _rss_mb(self._server_proc)
            self.samples.append(sample)

    def stop(self) -> None:
        self._stop.set()

    def summary(self) -> dict:
        def values(key: str) -> list[float]:
            return [float(s[key]) for s in self.samples if s.get(key) is not None]

        def peak(key: str) -> float | None:
            vals = values(key)
            return round(max(vals), 1) if vals else None

        def mean(key: str) -> float | None:
            vals = values(key)
            return round(sum(vals) / len(vals), 1) if vals else None

        def first(key: str) -> float | None:
            vals = values(key)
            return round(vals[0], 1) if vals else None

        return {
            "samples": len(self.samples),
            "window_ms": self.samples[-1]["t_ms"] if self.samples else 0.0,
            "backlog_blocks_peak": peak("backlog_blocks"),
            "backlog_ms_peak": peak("backlog_ms"),
            "queue_bytes_peak": peak("queue_bytes"),
            "dropped_peak": peak("dropped"),
            "self_cpu_pct_mean": mean("self_cpu_pct"),
            "self_cpu_pct_peak": peak("self_cpu_pct"),
            "self_rss_mb_first": first("self_rss_mb"),
            "self_rss_mb_peak": peak("self_rss_mb"),
            "server_cpu_pct_mean": mean("server_cpu_pct"),
            "server_cpu_pct_peak": peak("server_cpu_pct"),
            "server_rss_mb_first": first("server_rss_mb"),
            "server_rss_mb_peak": peak("server_rss_mb"),
            "server_sampled": self._server_proc is not None,
        }


def run_one(
    wav: str,
    realtime: bool = False,
    out_dir: Path = Path("bench_out/asr_follow_latency"),
    *,
    repeats: int = 1,
    gap_s: float = 0.0,
    sample_ms: float = 25.0,
    tag: str | None = None,
) -> dict:
    pcm = load_wav_16k(wav)
    speech_s = len(pcm) / (16000 * 2)
    blocks = build_blocks(pcm, repeats=repeats, gap_s=gap_s)
    timeline_s = len(blocks) * BLOCK_SECONDS
    events: list[dict] = []
    first_partial_wall = None
    first_final_wall = None
    t0 = time.perf_counter()

    def on_event(e):
        nonlocal first_partial_wall, first_final_wall
        now = time.perf_counter()
        e = dict(e)
        e["_wall"] = now
        e["_rel_ms"] = (now - t0) * 1000.0
        events.append(e)
        if e.get("type") == "partial" and first_partial_wall is None:
            first_partial_wall = now
        if e.get("type") == "final" and first_final_wall is None:
            first_final_wall = now

    listener = nemo_asr.NemotronListener(
        on_state=lambda phase, note="": None,
        on_event=on_event,
        use_mic=False,
    )
    start_result = listener.start()
    if not start_result.get("ok"):
        raise RuntimeError(f"listener start failed: {start_result}")
    if not listener.wait_ready(30.0):
        raise RuntimeError("listener not ready")

    ready_wall = time.perf_counter()
    cold_start_ms = (ready_wall - t0) * 1000.0

    sampler = ResourceSampler(listener, interval_s=sample_ms / 1000.0)
    sampler.start()

    # Feed blocks. ``feed`` only marshals the block onto the listener loop, so
    # time spent inside it is feeder overhead, not inference.
    feed_start = time.perf_counter()
    feed_overhead_ms = 0.0
    for idx, blk in enumerate(blocks):
        if realtime and idx > 0:
            target = feed_start + idx * BLOCK_SECONDS
            now = time.perf_counter()
            if target > now:
                time.sleep(target - now)
        before = time.perf_counter()
        listener.feed(blk)
        feed_overhead_ms += (time.perf_counter() - before) * 1000.0
    feed_done = time.perf_counter()
    listener.finish_input()

    stop_result = listener.stop(20.0)
    end_wall = time.perf_counter()

    sampler.stop()
    sampler.join(timeout=2.0)
    resources = sampler.summary()

    first_partial_ms = (first_partial_wall - feed_start) * 1000.0 if first_partial_wall else None
    first_final_ms = (first_final_wall - feed_start) * 1000.0 if first_final_wall else None
    e2e_ms = (end_wall - feed_start) * 1000.0

    finals = [
        {
            "rel_ms": round(e.get("_rel_ms", 0.0) - (feed_start - t0) * 1000.0, 1),
            "text": e.get("text", ""),
            "sequence": e.get("sequence"),
        }
        for e in events
        if e.get("type") == "final"
    ]

    result = {
        "wav": os.path.basename(wav),
        "label": tag or Path(wav).stem,
        "repeats": int(repeats),
        "gap_s": float(gap_s),
        "audio_duration_s": round(speech_s, 3),
        "timeline_s": round(timeline_s, 3),
        "blocks": len(blocks),
        "cold_start_ms": round(cold_start_ms, 1),
        "first_partial_ms": round(first_partial_ms, 1) if first_partial_ms is not None else None,
        "first_final_ms": round(first_final_ms, 1) if first_final_ms is not None else None,
        "end_to_end_ms": round(e2e_ms, 1),
        "feed_overhead_ms": round(feed_overhead_ms, 1),
        "feed_wall_ms": round((feed_done - feed_start) * 1000.0, 1),
        "finals": finals,
        "resources": resources,
        "listener_stats": {
            "blocks": listener.blocks,
            "dropped": listener.dropped,
            "dropped_samples": listener.dropped_samples,
            "backlog_max_blocks": resources.get("backlog_blocks_peak"),
            "backlog_max_ms": resources.get("backlog_ms_peak"),
            "finalized": listener.finalized,
            "words": listener.words,
            "first_partial_internal_ms": round((listener._first_partial_at - listener._first_audio_at) * 1000.0, 1) if listener._first_partial_at and listener._first_audio_at else None,
            "final_latencies_ms": [round(x * 1000.0, 1) for x in list(listener._final_latencies)],
            "unfinalized_segments": listener.unfinalized_segments,
            "finalize_timed_out": listener.finalize_timed_out,
        },
        "events": events,
    }
    if speech_s > 0:
        result["rtf_overall"] = round((e2e_ms / 1000.0) / speech_s, 3)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = tag or Path(wav).stem
    (out_dir / f"{stem}.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    with (out_dir / f"{stem}.jsonl").open("w", encoding="utf-8") as f:
        for e in events:
            f.write(json.dumps(e) + "\n")
    with (out_dir / f"{stem}_resources.jsonl").open("w", encoding="utf-8") as f:
        for s in sampler.samples:
            f.write(json.dumps(s) + "\n")
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--wav", action="append", required=True)
    ap.add_argument("--realtime", action="store_true")
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--gap", type=float, default=0.0)
    ap.add_argument("--sample-ms", type=float, default=25.0)
    ap.add_argument("--out", default="bench_out/asr_follow_latency")
    args = ap.parse_args()
    out_dir = Path(args.out)
    nemo_asr.ensure_server(timeout=90.0)
    summary = []
    try:
        for w in args.wav:
            repeats = args.repeat
            tag = None
            if repeats > 1 or args.gap:
                tag = f"{Path(w).stem}_repeat{repeats}_gap{args.gap:g}"
            r = run_one(
                w, args.realtime, out_dir,
                repeats=repeats, gap_s=args.gap, sample_ms=args.sample_ms, tag=tag,
            )
            summary.append({
                k: r[k] for k in (
                    "wav", "label", "repeats", "audio_duration_s", "timeline_s",
                    "cold_start_ms", "first_partial_ms", "first_final_ms",
                    "end_to_end_ms", "rtf_overall", "finals", "resources",
                    "listener_stats",
                )
            })
            print(json.dumps(summary[-1], indent=2))
    finally:
        (out_dir / "asr_summary.json").write_text(
            json.dumps(summary, indent=2), encoding="utf-8"
        )
        nemo_asr.shutdown()
    print("done")


if __name__ == "__main__":
    main()
