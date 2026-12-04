"""End-to-end speech-to-visible-transcript latency diagnostic for VSL.

Two modes, one pipeline:

``replay``
    A known WAV is fed in 100 ms blocks at real-time cadence through the
    production path. With ``--ui`` the blocks go through ``AsrService`` and the
    real QML transcript panel exactly as live audio does; without ``--ui`` only
    ``NemotronListener`` runs, which reproduces the earlier 1.22 s baseline.

``mic``
    The production microphone listener runs unchanged; the stimulus is played
    into the room through the default output and captured by the selected input.
    The waveform is kept only because the operator explicitly runs this
    diagnostic, and speech onset is measured inside the captured stream rather
    than from the file or the playback call.

Instrumentation is ``vsl.asr.trace``: opt-in, bounded, monotonic, and inert
when not started. Nothing here changes the model, quantization, block size,
sample rate, threads, VAD, Follow or presentation.

Usage::

    python -m vsl.bench.asr_pipeline --mode replay --ui --trials 5 \
        --wav ../bench_out/n110_nemotron/_phrase_john3_16.wav
    python -m vsl.bench.asr_pipeline --mode mic --trials 1 \
        --wav bench_out/asr_pipeline_latency/audio/_stim_amen.wav
    python -m vsl.bench.asr_pipeline --analyze bench_out/asr_pipeline_latency
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import wave
from pathlib import Path

import numpy as np

from ..asr import capture, nemo_asr, trace

RATE = 16_000
BLOCK_SAMPLES = 1_600
BLOCK_SECONDS = BLOCK_SAMPLES / RATE
BLOCK_NS = int(BLOCK_SECONDS * 1e9)
SILENCE_BLOCK = bytes(BLOCK_SAMPLES * 2)
FRAME_SAMPLES = 320  # 20 ms, the EnergyVAD frame
PROJECT = Path(__file__).resolve().parents[3]
DEFAULT_OUT = PROJECT / "bench_out" / "asr_pipeline_latency"


# --------------------------------------------------------------------- audio


def load_pcm(path: str | Path) -> bytes:
    with wave.open(str(path), "rb") as handle:
        rate = handle.getframerate()
        channels = handle.getnchannels()
        pcm = np.frombuffer(handle.readframes(handle.getnframes()), dtype=np.int16)
    if channels > 1:
        pcm = pcm.reshape(-1, channels).mean(axis=1).astype(np.int16)
    if rate != RATE and pcm.size:
        count = int(round(pcm.size * RATE / rate))
        pcm = np.interp(
            np.linspace(0, pcm.size - 1, count), np.arange(pcm.size), pcm
        ).astype(np.int16)
    return pcm.astype("<i2").tobytes()


def pcm_seconds(pcm: bytes) -> float:
    return len(pcm) / (RATE * 2)


def blocklist(pcm: bytes, repeats: int = 1, gap_s: float = 0.0) -> list[bytes]:
    body = [pcm[i:i + BLOCK_SAMPLES * 2]
            for i in range(0, len(pcm), BLOCK_SAMPLES * 2)]
    if body and len(body[-1]) < 4:
        body.pop()
    gap = [SILENCE_BLOCK] * max(0, int(round(gap_s / BLOCK_SECONDS)))
    out: list[bytes] = []
    for index in range(max(1, int(repeats))):
        out.extend(body)
        if index + 1 < max(1, int(repeats)):
            out.extend(gap)
    return out


def frame_rms(pcm: bytes) -> tuple[np.ndarray, float]:
    samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float32)
    count = samples.size // FRAME_SAMPLES
    if count == 0:
        return np.zeros(0), 0.0
    frames = samples[:count * FRAME_SAMPLES].reshape(count, FRAME_SAMPLES)
    rms = np.sqrt(np.mean(frames * frames, axis=1))
    floor = float(np.median(rms[:50])) if rms.size else 0.0
    return rms, floor


def onset_scan(pcm: bytes, *, floor_samples: int = 0, min_gap_ms: float = 250.0) -> dict:
    """Locate speech onsets in a waveform at 20 ms resolution.

    The threshold keeps VSL's own absolute 170 voice floor. For the microphone
    it also requires three times the measured room floor and 8 % of the
    95th-percentile frame energy, so a noisy room cannot trigger on its own
    noise. Prerecorded stimuli have digital silence rather than a room floor, so
    only the absolute floor applies and a quiet fricative still counts. Two
    consecutive frames must cross it, which rejects a single click.

    This is onset *evidence*, not sample-accurate voice activity: the resolution
    is one 20 ms frame plus the 100 ms block that carried it.
    """

    rms, _ = frame_rms(pcm)
    if rms.size == 0:
        return {"sample": None, "floor": None, "threshold": None}
    floor = 0.0
    if floor_samples > 0:
        prefix = np.frombuffer(pcm[:floor_samples * 2], dtype=np.int16).astype(np.float32)
        count = prefix.size // FRAME_SAMPLES
        if count:
            frames = prefix[:count * FRAME_SAMPLES].reshape(count, FRAME_SAMPLES)
            floor = float(np.median(np.sqrt(np.mean(frames * frames, axis=1))))
    peak = float(np.percentile(rms, 95)) if rms.size else 0.0
    threshold = max(170.0, 3.0 * floor, 0.08 * peak) if floor > 0 else 170.0
    above = rms >= threshold
    hits = np.nonzero(above[:-1] & (rms[1:] >= 0.6 * threshold))[0] \
        if above.size > 1 else np.nonzero(above)[0]
    if hits.size == 0:
        return {"sample": None, "floor": round(floor, 2),
                "threshold": round(threshold, 2), "peak": round(peak, 2)}
    first = int(hits[0]) * FRAME_SAMPLES
    onsets = [first]
    gap_frames = max(1, int(min_gap_ms / 20.0))
    previous = int(hits[0])
    for index in hits[1:]:
        # A new onset only after real silence: the previous voiced frame must be
        # at least ``min_gap_ms`` earlier. Continuous speech therefore stays one
        # onset instead of restarting every window.
        if int(index) - previous >= gap_frames:
            onsets.append(int(index) * FRAME_SAMPLES)
        previous = int(index)
    voiced = np.nonzero(above)[0]
    last = int(voiced[-1]) * FRAME_SAMPLES + FRAME_SAMPLES
    return {
        "sample": first,
        "sample_ms": round(first / RATE * 1000.0, 1),
        "onsets": [int(value) for value in onsets],
        "speech_end_sample": last,
        "speech_end_ms": round(last / RATE * 1000.0, 1),
        "floor": round(floor, 2),
        "threshold": round(threshold, 2),
        "peak": round(peak, 2),
        "frames": int(rms.size),
    }


def percentiles(values: list[float] | list[int]) -> dict:
    clean = sorted(float(v) for v in values if v is not None)
    if not clean:
        return {"n": 0}
    def pick(q: float) -> float:
        if len(clean) == 1:
            return clean[0]
        position = (len(clean) - 1) * q
        low = int(position)
        high = min(low + 1, len(clean) - 1)
        weight = position - low
        return clean[low] * (1 - weight) + clean[high] * weight
    return {
        "n": len(clean),
        "min": round(clean[0], 1),
        "median": round(pick(0.5), 1),
        "p95": round(pick(0.95), 1),
        "p99": round(pick(0.99), 1),
        "max": round(clean[-1], 1),
        "mean": round(statistics.fmean(clean), 1),
    }


# ----------------------------------------------------------------- resources


class ResourceSampler(threading.Thread):
    """Backlog, CPU and RSS samples at 25 ms; never touches the audio path."""

    def __init__(self, provider, interval_s: float = 0.025, server_pid=None) -> None:
        super().__init__(name="vsl-pipeline-sampler", daemon=True)
        self.provider = provider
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
            pid = server_pid
            if pid is None:
                pid = nemo_asr.server_status().get("pid")
            if pid:
                self._server_proc = psutil.Process(int(pid))
                self._server_proc.cpu_percent(None)
        except Exception:  # noqa: BLE001 - sampling is optional
            self._server_proc = None

    def run(self) -> None:
        start = time.perf_counter()
        while not self._stop.wait(self.interval_s):
            listener = None
            try:
                listener = self.provider()
            except Exception:  # noqa: BLE001
                listener = None
            now = time.perf_counter()
            sample = {
                "t_ms": round((now - start) * 1000.0, 1),
                "backlog_blocks": int(getattr(listener, "backlog", 0) or 0),
                "backlog_ms": round(float(getattr(listener, "backlog_ms", 0.0) or 0.0), 1),
                "blocks": int(getattr(listener, "blocks", 0) or 0),
                "dropped": int(getattr(listener, "dropped", 0) or 0),
                "self_cpu_pct": None,
                "self_rss_mb": None,
                "server_cpu_pct": None,
                "server_rss_mb": None,
                "server_threads": None,
            }
            if self._self_proc is not None:
                try:
                    sample["self_cpu_pct"] = round(self._self_proc.cpu_percent(None), 1)
                    sample["self_rss_mb"] = round(
                        self._self_proc.memory_info().rss / 1048576.0, 1)
                except Exception:  # noqa: BLE001
                    pass
            if self._server_proc is not None:
                try:
                    sample["server_cpu_pct"] = round(self._server_proc.cpu_percent(None), 1)
                    sample["server_rss_mb"] = round(
                        self._server_proc.memory_info().rss / 1048576.0, 1)
                    sample["server_threads"] = int(self._server_proc.num_threads())
                except Exception:  # noqa: BLE001
                    self._server_proc = None
            self.samples.append(sample)

    def stop(self) -> None:
        self._stop.set()

    def summary(self) -> dict:
        def values(key: str) -> list[float]:
            return [float(s[key]) for s in self.samples if s.get(key) is not None]

        def stat(key: str, fn) -> float | None:
            vals = values(key)
            return round(fn(vals), 1) if vals else None

        return {
            "samples": len(self.samples),
            "window_ms": self.samples[-1]["t_ms"] if self.samples else 0.0,
            "backlog_blocks_peak": stat("backlog_blocks", max),
            "backlog_ms_peak": stat("backlog_ms", max),
            "dropped_peak": stat("dropped", max),
            "self_cpu_pct_mean": stat("self_cpu_pct", statistics.fmean),
            "self_cpu_pct_peak": stat("self_cpu_pct", max),
            "self_rss_mb_first": values("self_rss_mb")[0] if values("self_rss_mb") else None,
            "self_rss_mb_peak": stat("self_rss_mb", max),
            "server_cpu_pct_mean": stat("server_cpu_pct", statistics.fmean),
            "server_cpu_pct_peak": stat("server_cpu_pct", max),
            "server_rss_mb_first": (values("server_rss_mb")[0]
                                    if values("server_rss_mb") else None),
            "server_rss_mb_peak": stat("server_rss_mb", max),
            "server_threads_peak": stat("server_threads", max),
            "server_sampled": self._server_proc is not None,
        }


# ------------------------------------------------------------------ Qt probe


class UiSession:
    """The production operator window, rendered offscreen, plus a frame probe."""

    def __init__(self, data_dir: Path) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        os.environ.setdefault("QT_QUICK_BACKEND", "software")
        from PySide6.QtCore import QObject

        from ..application.app import AppController
        from ..main import ROOT_DIR, create_application, create_operator_view

        self.app = create_application(software=True)
        self.app.setQuitOnLastWindowClosed(False)
        data_dir.mkdir(parents=True, exist_ok=True)
        self.controller = AppController(ROOT_DIR, data_dir, open_outputs=False)
        self.view = create_operator_view(self.controller)
        root = self.view.rootObject()
        self.partial = root.findChild(QObject, "asrPartial") if root else None
        self.status = root.findChild(QObject, "asrStatus") if root else None
        self.frames: list[tuple[int, int]] = []
        self.view.frameSwapped.connect(self._on_frame)

    def _on_frame(self) -> None:
        try:
            text = str(self.partial.property("text") or "") if self.partial else ""
        except Exception:  # noqa: BLE001 - a closing window is not an error
            text = ""
        stamp = trace.now_ns()
        self.frames.append((stamp, len(text)))
        trace.record("frame", chars=len(text))

    def pump(self, seconds: float, until=None) -> bool:
        end = time.perf_counter() + max(0.0, float(seconds))
        while time.perf_counter() < end:
            self.app.processEvents()
            if until is not None and until():
                return True
            time.sleep(0.002)
        return bool(until is not None and until())

    def close(self) -> None:
        try:
            self.controller.prepare_shutdown()
        except Exception:  # noqa: BLE001
            pass


# ------------------------------------------------------------------- analysis


def _first(events: list[dict], kind: str, after_ns: int | None = None) -> dict | None:
    for event in events:
        if event["k"] == kind and (after_ns is None or event["t"] >= after_ns):
            return event
    return None


def _block_event(events: list[dict], kind: str, seq: int) -> dict | None:
    for event in events:
        if event["k"] == kind and event.get("seq") == seq:
            return event
    return None


def derive(events: list[dict], *, onset_ns: int, last_voice_ns: int | None,
           speech_end_ns: int | None = None,
           onset_block_seq: int | None = None) -> dict:
    """Turn one trial's raw events into stage durations, all in milliseconds."""

    events = sorted(events, key=lambda item: item["t"])
    enqueues = [e for e in events if e["k"] == "enqueue"]
    sent = [e for e in events if e["k"] == "sent"]
    partials = [e for e in events if e["k"] == "partial"]
    finals = [e for e in events if e["k"] == "final"]
    capture_blocks = [e for e in events if e["k"] == "capture_block"]
    frames = [e for e in events if e["k"] == "frame"]
    result: dict = {"partials": len(partials), "finals": len(finals)}

    if not partials:
        result["error"] = "no partial transcript"
        return result

    first_partial = partials[0]
    # The block that carries the speech onset, and its enqueue stamp.
    if enqueues:
        candidate = (_block_event(events, "enqueue", onset_block_seq)
                     if onset_block_seq is not None
                     else min(enqueues, key=lambda e: abs(e["t"] - onset_ns)))
        if candidate is not None:
            result["onset_to_block_enqueue_ms"] = round(
                (candidate["t"] - onset_ns) / 1e6, 1)

    prior_sent = [e for e in sent if e["t"] <= first_partial["t"]]
    if prior_sent:
        result["audio_written_at_partial_ms"] = int(first_partial.get("blocks_sent", 0)) * 100
        result["last_write_to_partial_ms"] = round(
            (first_partial["t"] - prior_sent[-1]["t"]) / 1e6, 1)

    result["onset_to_partial_ms"] = round((first_partial["t"] - onset_ns) / 1e6, 1)
    result["first_partial_chars"] = int(first_partial.get("chars", 0))
    result["first_partial_preview"] = str(first_partial.get("preview") or "")

    service_rx = _first(events, "service_rx", first_partial["t"])
    if service_rx is not None:
        result["partial_to_service_rx_ms"] = round(
            (service_rx["t"] - first_partial["t"]) / 1e6, 1)
        emit = _first(events, "service_emit", service_rx["t"])
        if emit is not None:
            result["service_rx_to_emit_ms"] = round((emit["t"] - service_rx["t"]) / 1e6, 1)
            frame = next((f for f in frames
                          if f["t"] >= emit["t"] and int(f.get("chars", 0)) > 0), None)
            if frame is not None:
                result["emit_to_frame_ms"] = round((frame["t"] - emit["t"]) / 1e6, 1)
                result["partial_to_frame_ms"] = round((frame["t"] - first_partial["t"]) / 1e6, 1)
                result["onset_to_frame_ms"] = round((frame["t"] - onset_ns) / 1e6, 1)
    thread_rx = _first(events, "service_thread_rx", first_partial["t"])
    if thread_rx is not None:
        result["partial_to_qt_signal_ms"] = round(
            (thread_rx["t"] - first_partial["t"]) / 1e6, 1)

    # Queue wait and send cost per block (matching by sequence number).
    by_seq = {e.get("seq"): e for e in enqueues}
    waits, sends, gaps = [], [], []
    for event in sent:
        queued = by_seq.get(event.get("seq"))
        if queued is not None:
            waits.append((event["t"] - queued["t"]) / 1e6)
        if event.get("send_ms") is not None:
            sends.append(float(event["send_ms"]))
    for previous, current in zip(enqueues, enqueues[1:]):
        gaps.append((current["t"] - previous["t"]) / 1e6 - BLOCK_SECONDS * 1000.0)
    if waits:
        result["queue_wait_ms"] = percentiles(waits)
    if sends:
        result["ws_send_ms"] = percentiles(sends)
    if gaps:
        result["feed_jitter_ms"] = percentiles(gaps)
    if capture_blocks:
        result["capture_read_ms"] = percentiles(
            [float(e["read_ms"]) for e in capture_blocks if e.get("read_ms") is not None])
        result["capture_dsp_ms"] = percentiles(
            [float(e["dsp_ms"]) for e in capture_blocks if e.get("dsp_ms") is not None])
        cadence = [float(e["gap_ms"]) for e in capture_blocks
                   if e.get("gap_ms") is not None]
        if cadence:
            result["capture_interval_ms"] = percentiles(cadence)
    vad = [float(e["ms"]) for e in events if e["k"] == "vad" and e.get("ms") is not None]
    if vad:
        result["vad_ms"] = percentiles(vad)

    if finals and last_voice_ns:
        result["last_voice_to_final_ms"] = round((finals[-1]["t"] - last_voice_ns) / 1e6, 1)
    if finals and speech_end_ns:
        result["speech_end_to_final_ms"] = round((finals[-1]["t"] - speech_end_ns) / 1e6, 1)
    commit = next((e for e in events if e["k"] == "commit"), None)
    if commit is not None:
        result["commit_after_last_write_ms"] = round(
            (commit["t"] - sent[-1]["t"]) / 1e6, 1) if sent else None
        if finals and finals[-1]["t"] >= commit["t"]:
            result["commit_to_final_ms"] = round((finals[-1]["t"] - commit["t"]) / 1e6, 1)
    if len(partials) > 1:
        result["partial_intervals_ms"] = percentiles([
            (b["t"] - a["t"]) / 1e6 for a, b in zip(partials, partials[1:])])
    result["partial_count"] = len(partials)
    return result


# --------------------------------------------------------------- run helpers


def server_meta() -> dict:
    try:
        status = nemo_asr.server_status(force=True)
    except Exception:  # noqa: BLE001
        status = {}
    return {
        "command": nemo_asr.serve_command(),
        "url": nemo_asr.WS_URL,
        "pid": status.get("pid"),
        "model": nemo_asr.MODEL_NAME,
        "model_bytes": nemo_asr.MODEL_BYTES,
        "model_sha256": nemo_asr.MODEL_SHA256,
        "revision": nemo_asr.MODEL_REVISION,
        "runtime_version": nemo_asr.RUNTIME_VERSION,
        "rnnt_right_context": nemo_asr.RNNT_RIGHT_CONTEXT,
        "asr_threads": os.environ.get("VSL_NEMOTRON_ASR_THREADS", "3"),
        "endpointing_ms": nemo_asr.ENDPOINTING_MS,
        "sample_rate": nemo_asr.SAMPLE_RATE,
        "block_samples": BLOCK_SAMPLES,
    }


def environment() -> dict:
    try:
        import psutil

        memory = round(psutil.virtual_memory().total / 1073741824, 1)
        cpu = psutil.cpu_count(logical=False), psutil.cpu_count(logical=True)
    except Exception:  # noqa: BLE001
        memory, cpu = None, (None, None)
    return {
        "platform": platform.platform(),
        "python": sys.version.split()[0],
        "cpu_physical": cpu[0],
        "cpu_logical": cpu[1],
        "memory_gb": memory,
        "qt_platform": os.environ.get("QT_QPA_PLATFORM", ""),
        "qt_backend": os.environ.get("QT_QUICK_BACKEND", ""),
    }


def _write_trial(out_dir: Path, name: str, payload: dict, events: list[dict] | None) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / f"{name}.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    if events is not None:
        with (out_dir / f"{name}_trace.jsonl").open("w", encoding="utf-8") as handle:
            for event in events:
                handle.write(json.dumps(event) + "\n")


# ------------------------------------------------------------------ replay


def run_replay_trial(
    *,
    wav: Path,
    out_dir: Path,
    ui: UiSession | None,
    trace_enabled: bool,
    repeats: int = 1,
    gap_s: float = 0.0,
    tag: str | None = None,
    duration: float = 0.0,
    tail_s: float = 0.0,
    sample_ms: float = 50.0,
) -> dict:
    pcm = load_pcm(wav)
    blocks = blocklist(pcm, repeats=repeats, gap_s=gap_s)
    if duration > 0:
        # Extend by repeating the stimulus plus its real silence gap until the
        # requested wall duration, so each utterance has its own onset.
        target = int(duration / BLOCK_SECONDS)
        gap_blocks = [SILENCE_BLOCK] * max(0, int(round(gap_s / BLOCK_SECONDS)))
        base = list(blocks) + gap_blocks
        while len(blocks) < target:
            blocks.extend(base)
        blocks = blocks[:target]
    if tail_s > 0:
        blocks.extend([SILENCE_BLOCK] * max(1, int(round(tail_s / BLOCK_SECONDS))))
    timeline = b"".join(blocks)
    onsets = onset_scan(timeline, min_gap_ms=600.0 if duration > 0 else 250.0)
    speech_seconds = pcm_seconds(pcm) * max(1, repeats)
    holder: dict = {}
    simple: list[dict] = []

    def note(event: dict) -> None:
        simple.append({"k": str(event.get("type") or ""), "t": trace.now_ns(),
                       "chars": len(str(event.get("text") or ""))})

    def factory(**kwargs):
        kwargs.pop("use_mic", None)
        inner = kwargs.pop("on_event", None)

        def relay(event: dict) -> None:
            note(event)
            if inner is not None:
                inner(event)

        kwargs["on_event"] = relay
        listener = nemo_asr.NemotronListener(use_mic=False, **kwargs)
        holder["listener"] = listener
        return listener

    if ui is not None:
        ui.frames.clear()
    controller = ui.controller if ui is not None else None
    if controller is not None:
        controller.asr._factory = factory
    listener = None
    feed_thread = None
    feed_start_ns = 0
    stop_result: dict = {}

    if trace_enabled:
        trace.start()
    if ui is not None:
        started = controller.asr.startListening()
        if not started:
            raise RuntimeError(f"AsrService refused to start: {controller.asr.error}")
        deadline = time.perf_counter() + 30.0
        while "listener" not in holder and time.perf_counter() < deadline:
            ui.app.processEvents()
            time.sleep(0.002)
        listener = holder.get("listener")
    else:
        listener = nemo_asr.NemotronListener(use_mic=False,
                                             on_event=note, on_state=None)
        listener.start()
    if listener is None:
        raise RuntimeError("listener was not created")
    if not listener.wait_ready(30.0):
        raise RuntimeError(f"listener not ready: {listener.error}")

    sampler = ResourceSampler(lambda: holder.get("listener"), interval_s=0.025)
    sampler.start()

    def feed() -> None:
        for index, block in enumerate(blocks):
            target = feed_start_ns + index * BLOCK_NS
            now = trace.now_ns()
            if target > now:
                time.sleep((target - now) / 1e9)
            try:
                listener.feed(block)
            except Exception:  # noqa: BLE001 - a closed listener ends the feed
                return

    feed_start_ns = trace.now_ns()
    feed_thread = threading.Thread(target=feed, name="vsl-bench-feeder", daemon=True)
    feed_thread.start()
    if ui is not None:
        ui.pump(len(blocks) * BLOCK_SECONDS + 3.0)
        controller.asr.stopListening()
        # The service clears its listener only after the stop signal arrives;
        # the next trial must not reuse the old (still finalising) instance.
        ui.pump(30.0, until=lambda: controller.asr._listener is None)
    else:
        feed_thread.join(timeout=len(blocks) * BLOCK_SECONDS + 5.0)
        stop_result = listener.stop(20.0)
    if feed_thread is not None:
        feed_thread.join(timeout=2.0)
    if ui is not None:
        ui.pump(0.3)
    sampler.stop()
    sampler.join(timeout=2.0)
    resources = sampler.summary()
    events = trace.stop() if trace_enabled else []
    if not trace_enabled:
        events = simple + ([] if ui is None else
                           [{"k": "frame", "t": stamp, "chars": chars}
                            for stamp, chars in ui.frames])
    time.sleep(0.05)

    last_voice_ns = None
    speech_end_ns = None
    if onsets.get("sample") is not None:
        onset_sample = int(onsets["sample"])
        onset_ns = feed_start_ns + int(onset_sample / RATE * 1e9)
        if onsets.get("speech_end_sample"):
            speech_end_ns = feed_start_ns + int(onsets["speech_end_sample"] / RATE * 1e9)
        last_voice_ns = speech_end_ns
    else:
        onset_ns = feed_start_ns

    metrics = derive(events, onset_ns=onset_ns, last_voice_ns=last_voice_ns,
                     speech_end_ns=speech_end_ns,
                     onset_block_seq=(int(onsets["sample"]) // BLOCK_SAMPLES + 1
                                      if onsets.get("sample") is not None else None))
    first_partial_ns = next((e["t"] for e in events if e["k"] == "partial"), None)
    metrics["segment_start_to_partial_ms"] = (
        round((first_partial_ns - feed_start_ns) / 1e6, 1) if first_partial_ns else None)

    # Per-utterance latencies for a repeated/sustained timeline: each detected
    # onset is matched to the segment the runtime reported for it.
    segments: list[dict] = []
    onset_samples = onsets.get("onsets") or []
    if len(onset_samples) > 1 and events:
        partials = [e for e in events if e["k"] == "partial"]
        finals = [e for e in events if e["k"] == "final"]
        for index, sample in enumerate(onset_samples):
            start = feed_start_ns + int(sample / RATE * 1e9)
            end = (feed_start_ns + int(onset_samples[index + 1] / RATE * 1e9)
                   if index + 1 < len(onset_samples) else None)
            segment = index + 1
            partial = next((e for e in partials
                            if e.get("segment") == segment and e["t"] >= start), None)
            final = next((e for e in finals
                          if e.get("segment") == segment and e["t"] >= start), None)
            segments.append({
                "segment": segment,
                "onset_ms": round((start - feed_start_ns) / 1e6, 1),
                "first_partial_ms": round((partial["t"] - start) / 1e6, 1) if partial else None,
                "audio_written_at_partial_ms": (int(partial.get("blocks_sent", 0)) * 100
                                                if partial else None),
                "final_ms": round((final["t"] - start) / 1e6, 1) if final else None,
                "final_within_segment": bool(end is None or (final and final["t"] < end)),
            })

    name = tag or f"replay_{wav.stem}"
    payload = {
        "meta": {
            "mode": "replay" + ("_ui" if ui is not None else "_listener"),
            "wav": str(wav),
            "wav_seconds": round(pcm_seconds(pcm), 3),
            "repeats": repeats,
            "gap_s": gap_s,
            "timeline_seconds": round(len(blocks) * BLOCK_SECONDS, 3),
            "blocks": len(blocks),
            "trace_enabled": trace_enabled,
            "ui": ui is not None,
            "trace_events": len(events),
        },
        "onset": onsets,
        "metrics": metrics,
        "listener": {
            "finalized": listener.finalized,
            "dropped": listener.dropped,
            "dropped_samples": listener.dropped_samples,
            "blocks": listener.blocks,
            "words": listener.words,
            "final_latencies_ms": [round(x * 1000.0, 1)
                                   for x in list(listener._final_latencies)],
        },
        "segments": segments,
        "resources": resources,
        "stop": stop_result,
    }
    _write_trial(out_dir, name, payload, events if trace_enabled else None)
    return payload


# ---------------------------------------------------------------- microphone


def synthesise(text: str, path: Path, rate: int = -1) -> bool:
    script = (
        "Add-Type -AssemblyName System.Speech\n"
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer\n"
        f'$s.SetOutputToWaveFile("{path}")\n'
        f"$s.Rate = {int(rate)}\n"
        f"$s.Speak(\"{text}\")\n"
        "$s.Dispose()\n"
    )
    with tempfile.NamedTemporaryFile("w", suffix=".ps1", delete=False,
                                     encoding="utf-8") as handle:
        handle.write(script)
        script_path = handle.name
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
             "-File", script_path],
            check=True, capture_output=True, timeout=120,
        )
    except Exception:  # noqa: BLE001 - reported by the caller
        return False
    finally:
        try:
            os.remove(script_path)
        except OSError:
            pass
    return path.exists()


def run_mic_trial(
    *,
    wav: Path,
    out_dir: Path,
    ui: UiSession,
    trace_enabled: bool,
    tag: str | None = None,
    play_gain: float = 1.0,
    output_device=None,
    preroll_s: float = 0.6,
) -> dict:
    captured: list[bytes] = []
    holder: dict = {}

    def tap(pcm: bytes) -> None:
        captured.append(bytes(pcm))

    def factory(**kwargs):
        kwargs.pop("use_mic", None)
        kwargs["on_audio"] = tap
        listener = nemo_asr.NemotronListener(use_mic=True, **kwargs)
        holder["listener"] = listener
        return listener

    controller = ui.controller
    controller.asr._factory = factory
    if trace_enabled:
        trace.start()
    if not controller.asr.startListening():
        raise RuntimeError(f"AsrService refused to start: {controller.asr.error}")
    deadline = time.perf_counter() + 30.0
    while "listener" not in holder and time.perf_counter() < deadline:
        ui.app.processEvents()
        time.sleep(0.002)
    listener = holder.get("listener")
    if listener is None:
        raise RuntimeError("listener was not created")
    if not listener.wait_ready(30.0):
        raise RuntimeError(f"listener not ready: {listener.error}")
    sampler = ResourceSampler(lambda: holder.get("listener"), interval_s=0.025)
    sampler.start()
    ui.pump(preroll_s)
    preroll_blocks = len(captured)

    play_start = play_done = 0
    playback = None
    playback_rate = RATE
    try:
        import sounddevice as sd

        from ..asr import dsp

        channel = (output_device if output_device is not None
                   else sd.default.device[1])
        info = sd.query_devices(channel, "output")
        playback_rate = int(round(float(info.get("default_samplerate") or RATE)))
        pcm = load_pcm(wav)
        if playback_rate != RATE:
            pcm = dsp.resample_pcm16(pcm, RATE, playback_rate)
        samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float32)
        samples = np.clip(samples * float(play_gain), -32768.0, 32767.0) / 32768.0
        trace.record("play_start", seconds=round(samples.size / playback_rate, 3))
        play_start = trace.now_ns()
        sd.play(samples, playback_rate, device=output_device)
        play_done = play_start
        playback = sd
    except Exception as exc:  # noqa: BLE001 - reported with the trial
        playback = None
        playback_error = f"{exc.__class__.__name__}: {exc}"
    else:
        playback_error = ""

    ui.pump(min(30.0, pcm_seconds(load_pcm(wav)) + 12.0),
            until=lambda: listener.finalized > 0 and not controller.asr.speechActive)
    if playback is not None:
        try:
            playback.wait()
        except Exception:  # noqa: BLE001
            pass
        play_done = trace.now_ns()
        trace.record("play_done")
        ui.pump(2.0)
    controller.asr.stopListening()
    ui.pump(30.0, until=lambda: controller.asr._listener is None)
    ui.pump(0.2)
    sampler.stop()
    sampler.join(timeout=2.0)
    events = trace.stop() if trace_enabled else []

    pcm_captured = b"".join(captured)
    onset = onset_scan(pcm_captured, floor_samples=preroll_blocks * BLOCK_SAMPLES,
                       min_gap_ms=250.0)
    # The production VAD runs on this same captured stream; its speech_start is
    # the primary onset reference for live audio. The waveform scan is kept as
    # an independent cross-check (and as a fallback when the VAD stays quiet).
    vad_onset = next((e for e in sorted(events, key=lambda item: item["t"])
                      if e["k"] == "vad_onset" and e["t"] >= play_start), None)
    wave_onset_ns = None
    onset_block_seq = None
    if onset.get("sample") is not None:
        sample = int(onset["sample"])
        seq = sample // BLOCK_SAMPLES
        within = (sample % BLOCK_SAMPLES) / RATE
        onset_block_seq = seq + 1
        block = _block_event(events, "capture_block", seq) if events else None
        if block is not None:
            wave_onset_ns = block["t"] - int((BLOCK_SECONDS - within) * 1e9)
        else:
            wave_onset_ns = play_start + int(sample / RATE * 1e9)
    onset_ns = (vad_onset["t"] if vad_onset is not None else wave_onset_ns) or play_start
    metrics = derive(events, onset_ns=onset_ns,
                     last_voice_ns=None, speech_end_ns=None,
                     onset_block_seq=onset_block_seq)
    metrics["onset_source"] = ("production VAD speech_start" if vad_onset is not None
                               else "captured-waveform threshold")
    first_partial = next((e for e in events if e["k"] == "partial"), None)
    if first_partial is not None:
        if wave_onset_ns is not None:
            metrics["waveform_onset_to_partial_ms"] = round(
                (first_partial["t"] - wave_onset_ns) / 1e6, 1)
        if vad_onset is not None and wave_onset_ns is not None:
            metrics["vad_minus_waveform_onset_ms"] = round(
                (vad_onset["t"] - wave_onset_ns) / 1e6, 1)
    metrics["playback_to_capture_onset_ms"] = round((onset_ns - play_start) / 1e6, 1)
    if play_start and events:
        first_partial = next((e for e in events if e["k"] == "partial"), None)
        if first_partial is not None:
            metrics["playback_to_partial_ms"] = round(
                (first_partial["t"] - play_start) / 1e6, 1)

    audio_dir = out_dir / "captured"
    if captured:
        audio_dir.mkdir(parents=True, exist_ok=True)
        with wave.open(str(audio_dir / f"{tag or wav.stem}.wav"), "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(RATE)
            handle.writeframes(pcm_captured)

    name = tag or f"mic_{wav.stem}"
    payload = {
        "meta": {
            "mode": "mic_ui",
            "wav": str(wav),
            "wav_seconds": round(pcm_seconds(load_pcm(wav)), 3),
            "play_gain": play_gain,
            "playback_rate": playback_rate,
            "output_device": str(output_device),
            "blocks_captured": len(captured),
            "captured_seconds": round(pcm_seconds(pcm_captured), 3),
            "preroll_blocks": preroll_blocks,
            "device": controller.asr.microphoneName,
            "input_status": capture.input_status(controller.asr.microphoneIndex
                                                 if controller.asr.microphoneIndex >= 0
                                                 else None),
            "trace_enabled": trace_enabled,
            "playback_error": playback_error,
            "trace_events": len(events),
        },
        "onset": onset,
        "metrics": metrics,
        "listener": {
            "finalized": listener.finalized,
            "dropped": listener.dropped,
            "blocks": listener.blocks,
            "words": listener.words,
            "overflows": getattr(listener._mic, "overflows", None),
            "final_latencies_ms": [round(x * 1000.0, 1)
                                   for x in list(listener._final_latencies)],
            "vad": listener.vad.summary() if listener.vad is not None else None,
        },
        "resources": sampler.summary(),
    }
    _write_trial(out_dir, name, payload, events if trace_enabled else None)
    return payload


# -------------------------------------------------------------------- batch


def batch_rtf(wavs: list[Path], repeats: int = 3) -> dict:
    """Time whole-file decoding on the same server/model for a compute RTF.

    This is the non-streaming endpoint: it measures how fast the same Q8_0 model
    with the same thread count decodes audio when it does not have to wait for a
    streaming chunk boundary. It is reported separately and never mixed into the
    streaming pipeline numbers.
    """

    import urllib.request
    import uuid

    with urllib.request.urlopen(nemo_asr.BASE_URL + "/v1/models", timeout=10) as response:
        models = json.loads(response.read().decode("utf-8"))
    model_id = str((models.get("data") or [{}])[0].get("id") or "")

    rows = []
    for wav in wavs:
        data = Path(wav).read_bytes()
        audio_seconds = pcm_seconds(load_pcm(wav))
        for index in range(max(1, repeats)):
            boundary = uuid.uuid4().hex
            body = (
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="file"; filename="{Path(wav).name}"\r\n'
                "Content-Type: audio/wav\r\n\r\n"
            ).encode() + data + (
                f"\r\n--{boundary}\r\n"
                'Content-Disposition: form-data; name="model"\r\n\r\n'
                f"{model_id}\r\n"
                f"--{boundary}--\r\n"
            ).encode()
            request = urllib.request.Request(
                nemo_asr.BASE_URL + "/v1/audio/transcriptions",
                data=body,
                headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
            )
            started = time.perf_counter()
            with urllib.request.urlopen(request, timeout=120) as response:
                payload = json.loads(response.read().decode("utf-8"))
            elapsed = time.perf_counter() - started
            rows.append({
                "wav": Path(wav).name,
                "trial": index + 1,
                "audio_seconds": round(audio_seconds, 3),
                "decode_ms": round(elapsed * 1000.0, 1),
                "rtf": round(elapsed / audio_seconds, 3),
                "text": str(payload.get("text") or "")[:80],
            })
    warm = [row for row in rows if row["trial"] > 1] or rows
    return {
        "method": "POST /v1/audio/transcriptions (whole-file decode, same server)",
        "rows": rows,
        "rtf_median_warm": round(statistics.median([r["rtf"] for r in warm]), 3),
        "decode_ms_median_warm": round(statistics.median([r["decode_ms"] for r in warm]), 1),
    }


# ------------------------------------------------------------------- summary


def summarize(out_dir: Path) -> dict:
    trials = []
    for path in sorted(out_dir.glob("trial_*.json")):
        trials.append(json.loads(path.read_text(encoding="utf-8")))
    stages = {}
    keys = (
        "onset_to_block_enqueue_ms", "queue_wait_ms", "ws_send_ms",
        "last_write_to_partial_ms", "onset_to_partial_ms", "partial_to_qt_signal_ms",
        "partial_to_service_rx_ms", "service_rx_to_emit_ms", "emit_to_frame_ms",
        "partial_to_frame_ms", "onset_to_frame_ms", "last_voice_to_final_ms",
        "capture_read_ms", "capture_dsp_ms", "capture_interval_ms", "vad_ms",
        "feed_jitter_ms", "segment_start_to_partial_ms",
    )
    for key in keys:
        values: list[float] = []
        for trial in trials:
            value = trial["metrics"].get(key)
            if isinstance(value, dict):
                if key in ("capture_read_ms", "capture_dsp_ms", "capture_interval_ms",
                           "feed_jitter_ms", "vad_ms"):
                    value = value.get("median")
                elif key == "queue_wait_ms":
                    value = value.get("p95")
                else:
                    values.extend([value.get("p95")] if value.get("p95") is not None else [])
                    continue
            if value is not None:
                values.append(float(value))
        if values:
            stages[key] = percentiles(values)
    summary = {
        "trials": len(trials),
        "modes": sorted({trial["meta"]["mode"] for trial in trials}),
        "stages": stages,
        "per_trial": [
            {
                "name": trial["meta"].get("wav", ""),
                "mode": trial["meta"]["mode"],
                **{k: v for k, v in trial["metrics"].items() if not isinstance(v, dict)},
            }
            for trial in trials
        ],
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


# ---------------------------------------------------------------------- main


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="vsl.bench.asr_pipeline")
    parser.add_argument("--mode", choices=("replay", "mic"), default="replay")
    parser.add_argument("--ui", dest="ui", action="store_true", default=True)
    parser.add_argument("--no-ui", dest="ui", action="store_false")
    parser.add_argument("--wav", action="append", default=[])
    parser.add_argument("--trials", type=int, default=1)
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--gap", type=float, default=0.0)
    parser.add_argument("--duration", type=float, default=0.0)
    parser.add_argument("--tail", type=float, default=0.0,
                        help="seconds of real silence appended after the audio",
                        )
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--no-trace", dest="trace", action="store_false", default=True)
    parser.add_argument("--play-gain", type=float, default=1.0)
    parser.add_argument("--output-device", default=None)
    parser.add_argument("--synthesize", action="store_true")
    parser.add_argument("--batch-rtf", action="store_true")
    parser.add_argument("--analyze", default="")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    out_dir = Path(args.out)

    if args.analyze:
        summary = summarize(Path(args.analyze))
        print(json.dumps(summary, indent=2))
        return 0

    out_dir.mkdir(parents=True, exist_ok=True)
    audio_dir = out_dir / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)

    if args.synthesize:
        stimuli = {
            "amen": ("Amen.", -1),
            "john3_16": ("For God so loved the world that he gave his only begotten Son.", -1),
            "pauses": ("And we know that all things work together for good. "
                       "To them that love God. To them who are the called. "
                       "According to his purpose.", -1),
            "romans8_28": ("Turn with me to Romans chapter eight verse twenty eight.", -1),
            "long": ("Beloved, let us not grow weary in well doing, for in due season "
                     "we shall reap if we faint not; therefore as we have opportunity, "
                     "let us do good unto all men, especially unto them who are of the "
                     "household of faith.", -1),
        }
        for name, (text, rate) in stimuli.items():
            path = audio_dir / f"_stim_{name}.wav"
            ok = synthesise(text, path, rate)
            print(f"{name}: {'ok' if ok else 'FAILED'} {path}")
        return 0

    nemo_asr.ensure_server(timeout=120.0)
    meta = {
        "started": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "environment": environment(),
        "server": server_meta(),
        "argv": sys.argv[1:] if argv is None else list(argv),
    }
    (out_dir / "run_config.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(json.dumps(meta["server"], indent=2))

    wavs = [Path(w) for w in args.wav]
    if not wavs:
        wavs = sorted((PROJECT / "bench_out" / "n110_nemotron").glob("_phrase_*.wav"))
    if not wavs:
        raise SystemExit("no WAV files given and no baseline phrases found")

    if args.batch_rtf:
        result = batch_rtf(wavs)
        (out_dir / "batch_rtf.json").write_text(json.dumps(result, indent=2),
                                                encoding="utf-8")
        print(json.dumps({k: v for k, v in result.items() if k != "rows"}, indent=2))

    output_device = args.output_device
    if isinstance(output_device, str) and output_device.strip().lstrip("-").isdigit():
        output_device = int(output_device)

    ui = None
    if args.ui:
        ui = UiSession(out_dir / "_qt_data")
    try:
        for wav in wavs:
            for trial in range(1, args.trials + 1):
                name = f"trial_{wav.stem}_{trial:02d}"
                if args.mode == "replay":
                    payload = run_replay_trial(
                        wav=wav, out_dir=out_dir, ui=ui,
                        trace_enabled=args.trace,
                        repeats=args.repeat, gap_s=args.gap,
                        tag=name, duration=args.duration, tail_s=args.tail,
                    )
                else:
                    payload = run_mic_trial(
                        wav=wav, out_dir=out_dir, ui=ui,
                        trace_enabled=args.trace, tag=name,
                        play_gain=args.play_gain,
                        output_device=output_device,
                    )
                print(json.dumps(payload["metrics"], indent=2))
    finally:
        if ui is not None:
            ui.close()
        nemo_asr.shutdown()
    summarize(out_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
