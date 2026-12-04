"""Benchmark NeMo-Speech.cpp ``rnnt_right_context`` for VSL streaming ASR.

The parameter is supplied by VSL as ``--asr.streaming.rnnt_right_context N``
(see ``vsl.asr.nemo_asr.serve_command``); its default comes from the constant
``RNNT_RIGHT_CONTEXT`` and can be overridden with the ``VSL_NEMOTRON_RIGHT_CONTEXT``
environment variable, which this harness uses so production code stays untouched
while measuring.

Every configuration runs in its own process with a freshly spawned runtime, so
a model initialised with one right context is never reused for another. Audio,
block size (100 ms), sample rate (16 kHz), thread counts and feeder cadence are
identical across configurations; only the value of the parameter changes.

Usage::

    python -m vsl.bench.right_context --config 13
    python -m vsl.bench.right_context --all
    python -m vsl.bench.right_context --analyze
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path

from ..asr import nemo_asr, trace
from . import asr_pipeline as ap
from .asr_wer import edit_distance, words

PROJECT = Path(__file__).resolve().parents[3]
OUT = PROJECT / "bench_out" / "nemotron_right_context"
CONFIGS = (13, 4, 2, 1)

# Reference texts are exactly what was synthesized. `book`/`chapter`/`verse`
# mark utterances that state a scripture reference, for the reference check.
CORPUS: list[dict] = [
    {"id": "john3_16_full", "trials": 2,
     "text": "For God so loved the world that he gave his only begotten Son, "
             "that whosoever believeth in him should not perish, but have "
             "everlasting life."},
    {"id": "psalm23_pauses", "trials": 2,
     "text": "The Lord is my shepherd. He maketh me to lie down in green "
             "pastures. He leadeth me beside the still waters."},
    {"id": "john3_16_ref", "trials": 3, "book": "john", "chapter": 3, "verse": 16,
     "text": "Turn with me to John chapter three verse sixteen."},
    {"id": "psalm32_11_ref", "trials": 3, "book": "psalm", "chapter": 32, "verse": 11,
     "text": "Please turn to Psalm chapter thirty two verse eleven."},
    {"id": "romans8_28_ref", "trials": 3, "book": "romans", "chapter": 8, "verse": 28,
     "text": "Turn with me to Romans chapter eight verse twenty eight."},
    {"id": "genesis1_1_ref", "trials": 3, "book": "genesis", "chapter": 1, "verse": 1,
     "text": "Genesis chapter one verse one."},
    {"id": "numbers23_19_ref", "trials": 3, "book": "numbers", "chapter": 23, "verse": 19,
     "text": "Numbers chapter twenty three verse nineteen."},
    {"id": "habakkuk2_4_ref", "trials": 3, "book": "habakkuk", "chapter": 2, "verse": 4,
     "text": "Habakkuk chapter two verse four."},
    {"id": "genesis1_1", "trials": 3,
     "text": "In the beginning God created the heaven and the earth."},
    {"id": "numbers23_19", "trials": 3,
     "text": "God is not a man that he should lie."},
    {"id": "habakkuk2_4", "trials": 3,
     "text": "The just shall live by his faith."},
    {"id": "offering", "trials": 3, "text": "We will now take the offering."},
    {"id": "amen", "trials": 3, "text": "Amen."},
    {"id": "hallelujah", "trials": 3, "text": "Hallelujah, praise the Lord."},
]

UNITS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight",
         "nine", "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen",
         "sixteen", "seventeen", "eighteen", "nineteen"]
TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy",
        "eighty", "ninety"]


def number_words(value: int) -> list[str]:
    value = int(value)
    if 0 <= value < 20:
        return [UNITS[value]]
    if 20 <= value < 100:
        tens, unit = divmod(value, 10)
        return [TENS[tens]] + ([UNITS[unit]] if unit else [])
    raise ValueError(value)


def expand_numbers(tokens: list[str]) -> list[str]:
    """Turn digit tokens into words so formatting is not scored as an error."""
    result: list[str] = []
    for token in tokens:
        if token.isdigit() and len(token) <= 2:
            result.extend(number_words(int(token)))
        else:
            result.append(token)
    return result


# ------------------------------------------------------------------- audio


def audio_paths() -> dict[str, Path]:
    return {phrase["id"]: OUT / "audio" / f"{phrase['id']}.wav" for phrase in CORPUS}


def ensure_audio() -> dict[str, Path]:
    paths = audio_paths()
    (OUT / "audio").mkdir(parents=True, exist_ok=True)
    for phrase in CORPUS:
        path = paths[phrase["id"]]
        if path.exists() and path.stat().st_size > 10_000:
            continue
        if not ap.synthesise(phrase["text"], path):
            raise RuntimeError(f"synthesis failed for {phrase['id']}")
    return paths


# ------------------------------------------------------------------- trial


def run_trial(*, phrase: dict, wav: Path, rc: int, index: int, ui, out_dir: Path,
              cold: bool) -> dict:
    pcm = ap.load_pcm(wav)
    blocks = list(ap.blocklist(pcm))
    blocks.extend([ap.SILENCE_BLOCK] * 20)  # 2 s endpoint tail, as in the audit
    timeline = b"".join(blocks)
    onsets = ap.onset_scan(timeline, min_gap_ms=250.0)
    once: list[dict] = []

    def note(event: dict) -> None:
        kind = str(event.get("type") or "")
        if kind not in {"partial", "final"}:
            return
        once.append({"k": kind, "t": trace.now_ns(),
                     "text": str(event.get("text") or ""),
                     "segment": event.get("segment_id"),
                     "sequence": event.get("sequence")})

    def factory(**kwargs):
        kwargs.pop("use_mic", None)
        inner = kwargs.pop("on_event", None)

        def relay(event: dict) -> None:
            note(event)
            if inner is not None:
                inner(event)

        kwargs["on_event"] = relay
        return nemo_asr.NemotronListener(use_mic=False, **kwargs)

    if ui is not None:
        ui.frames.clear()
        ui.controller.asr._factory = factory
        if not ui.controller.asr.startListening():
            raise RuntimeError(f"AsrService refused to start: {ui.controller.asr.error}")
        listener = None
        deadline = time.perf_counter() + 30.0
        while listener is None and time.perf_counter() < deadline:
            ui.app.processEvents()
            listener = getattr(ui.controller.asr, "_listener", None)
            time.sleep(0.002)
    else:
        listener = nemo_asr.NemotronListener(use_mic=False, on_event=note)
        listener.start()
    if listener is None:
        raise RuntimeError("listener was not created")
    if not listener.wait_ready(30.0):
        raise RuntimeError(f"listener not ready: {listener.error}")

    sampler = ap.ResourceSampler(lambda: listener, interval_s=0.025)
    sampler.start()
    trace.start()
    feed_start_ns = trace.now_ns()

    def feed() -> None:
        for position, block in enumerate(blocks):
            target = feed_start_ns + position * ap.BLOCK_NS
            now = trace.now_ns()
            if target > now:
                time.sleep((target - now) / 1e9)
            try:
                listener.feed(block)
            except Exception:  # noqa: BLE001 - a closed listener ends the feed
                return

    feeder = threading.Thread(target=feed, name="vsl-rc-feeder", daemon=True)
    feeder.start()
    if ui is not None:
        ui.pump(len(blocks) * ap.BLOCK_SECONDS + 3.0)
        ui.controller.asr.stopListening()
        ui.pump(30.0, until=lambda: ui.controller.asr._listener is None)
        ui.pump(0.3)
    else:
        feeder.join(timeout=len(blocks) * ap.BLOCK_SECONDS + 5.0)
        listener.stop(20.0)
    feeder.join(timeout=2.0)
    sampler.stop()
    sampler.join(timeout=2.0)
    resources = sampler.summary()
    events = trace.stop()
    time.sleep(0.05)

    if onsets.get("sample") is not None:
        onset_ns = feed_start_ns + int(onsets["sample"] / ap.RATE * 1e9)
        speech_end_ns = (feed_start_ns + int(onsets["speech_end_sample"] / ap.RATE * 1e9)
                         if onsets.get("speech_end_sample") else None)
    else:
        onset_ns = feed_start_ns
        speech_end_ns = None
    onset_block_seq = (int(onsets["sample"]) // ap.BLOCK_SAMPLES + 1
                       if onsets.get("sample") is not None else None)

    metrics = ap.derive(events, onset_ns=onset_ns, last_voice_ns=speech_end_ns,
                        speech_end_ns=speech_end_ns,
                        onset_block_seq=onset_block_seq)

    partials = [e for e in once if e["k"] == "partial" and e["text"].strip()]
    finals = [e for e in once if e["k"] == "final" and e["text"].strip()]
    first_partial = partials[0] if partials else None
    # The runtime closes a streaming segment at a long internal pause, so an
    # utterance can produce several finals. The stable transcript of the
    # utterance is their concatenation, in emission order.
    stable_by_segment: dict[object, dict] = {}
    for event in finals:
        stable_by_segment[event["segment"]] = event
    stable_text = " ".join(event["text"].strip() for event in stable_by_segment.values())
    final = finals[-1] if finals else None
    if first_partial is not None:
        metrics["onset_to_partial_ms"] = round((first_partial["t"] - onset_ns) / 1e6, 1)
        metrics["first_partial_text"] = first_partial["text"]
    if final is not None:
        metrics["onset_to_final_ms"] = round((final["t"] - onset_ns) / 1e6, 1)
        metrics["final_text"] = stable_text
        metrics["final_segments"] = len(stable_by_segment)
        if first_partial is not None:
            metrics["partial_to_final_ms"] = round(
                (final["t"] - first_partial["t"]) / 1e6, 1)

    # Partial stability, measured inside each streaming segment: does each
    # revision extend the previous one, or does it drop words already shown?
    monotone = 0
    dropped = 0
    duplicates = 0
    transitions = 0
    per_segment: dict[object, list[list[str]]] = {}
    for event in partials:
        per_segment.setdefault(event["segment"], []).append(words(event["text"]))
    for sequence in per_segment.values():
        for previous, current in zip(sequence, sequence[1:]):
            transitions += 1
            common = 0
            for a, b in zip(previous, current):
                if a != b:
                    break
                common += 1
            if common == len(previous):
                monotone += 1
            dropped += len(previous) - common
            if previous == current:
                duplicates += 1

    payload = {
        "meta": {
            "config": int(rc),
            "phrase": phrase["id"],
            "trial": index,
            "cold": cold,
            "wav": str(wav),
            "wav_seconds": round(ap.pcm_seconds(pcm), 3),
            "timeline_seconds": round(len(blocks) * ap.BLOCK_SECONDS, 3),
            "blocks": len(blocks),
            "rc_received_by_runtime": nemo_asr._env(
                "NEMOTRON_RIGHT_CONTEXT", str(nemo_asr.RNNT_RIGHT_CONTEXT)),
            "server_command": nemo_asr.serve_command(),
        },
        "onset": onsets,
        "metrics": metrics,
        "stability": {
            "partials": len(partials),
            "segments": len(per_segment),
            "transitions": transitions,
            "monotone_transitions": monotone,
            "monotone_fraction": round(monotone / transitions, 3) if transitions else None,
            "dropped_words": dropped,
            "duplicate_updates": duplicates,
            "partial_texts": [e["text"] for e in partials],
        },
        "listener": {
            "finalized": listener.finalized,
            "dropped": listener.dropped,
            "blocks": listener.blocks,
            "words": listener.words,
        },
        "resources": resources,
        "prior_partials": [e for e in once if e["k"] == "partial"],
    }
    name = f"rc{rc}_{phrase['id']}_{index:02d}"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / f"{name}.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    with (out_dir / f"{name}_trace.jsonl").open("w", encoding="utf-8") as handle:
        for event in events:
            handle.write(json.dumps(event) + "\n")
    return payload


# ------------------------------------------------------------------ config


def run_config(rc: int, *, rtf: bool = True, limit: int = 0,
               only: str | None = None) -> dict:
    os.environ["VSL_NEMOTRON_RIGHT_CONTEXT"] = str(rc)
    out_dir = OUT / f"rc{rc}"
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = ensure_audio()
    started = time.perf_counter()
    if not nemo_asr.ensure_server(180.0):
        raise RuntimeError(
            f"runtime did not start: {getattr(nemo_asr, '_last_error', '')}")
    load_s = round(time.perf_counter() - started, 1)
    ui = ap.UiSession(OUT / "_qt_data" / f"rc{rc}")
    results: list[dict] = []
    try:
        order: list[tuple[dict, Path]] = []
        for phrase in CORPUS:
            if only and phrase["id"] != only:
                continue
            for _ in range(int(phrase.get("trials", 3))):
                order.append((phrase, paths[phrase["id"]]))
        if limit:
            order = order[:limit]
        for index, (phrase, wav) in enumerate(order):
            payload = run_trial(phrase=phrase, wav=wav, rc=rc, index=index, ui=ui,
                                out_dir=out_dir, cold=(index == 0))
            metrics = payload["metrics"]
            print(f"rc{rc} {index + 1:02d}/{len(order)} {phrase['id']:<18} "
                  f"partial={metrics.get('onset_to_partial_ms')} "
                  f"final={metrics.get('onset_to_final_ms')} "
                  f"w={len(words(metrics.get('final_text') or ''))}", flush=True)
            results.append(payload)
        rtf_payload = None
        if rtf:
            wavs = [paths[p["id"]] for p in CORPUS[:4]] * 2
            rtf_payload = ap.batch_rtf(wavs, repeats=2)
    finally:
        ui.close()
    meta = ap.server_meta()
    meta["model_load_s"] = load_s
    meta["rc_requested"] = rc
    meta["rc_env"] = os.environ.get("VSL_NEMOTRON_RIGHT_CONTEXT")
    (out_dir / "config.json").write_text(json.dumps({
        "config": rc, "server": meta, "rtf": rtf_payload,
        "trials": len(results),
    }, indent=2), encoding="utf-8")
    return {"config": rc, "trials": len(results), "meta": meta, "rtf": rtf_payload}


# ---------------------------------------------------------------- sustained


def sustained_trial(rc: int, seconds: float) -> dict:
    """Feed continuous audio for ``seconds`` and check stability, not just latency."""
    import wave

    os.environ["VSL_NEMOTRON_RIGHT_CONTEXT"] = str(rc)
    paths = ensure_audio()
    if not nemo_asr.ensure_server(180.0):
        raise RuntimeError(
            f"runtime did not start: {getattr(nemo_asr, '_last_error', '')}")
    order = ["john3_16_ref", "psalm23_pauses", "offering", "numbers23_19_ref",
             "habakkuk2_4_ref", "amen", "hallelujah", "genesis1_1_ref"]
    silence = b"\x00\x00" * int(1.5 * ap.RATE)
    pcm = b""
    counts: dict[str, int] = {pid: 0 for pid in order}
    while len(pcm) / 2 / ap.RATE < seconds:
        for pid in order:
            pcm += ap.load_pcm(paths[pid]) + silence
            counts[pid] += 1
            if len(pcm) / 2 / ap.RATE >= seconds:
                break
    wav = OUT / "audio" / f"_sustained_{int(seconds)}.wav"
    with wave.open(str(wav), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(ap.RATE)
        handle.writeframes(pcm)
    out_dir = OUT / f"rc{rc}"
    ui = ap.UiSession(OUT / "_qt_data" / f"rc{rc}")
    try:
        payload = run_trial(phrase={"id": "sustained"}, wav=wav, rc=rc, index=0,
                            ui=ui, out_dir=out_dir, cold=False)
    finally:
        ui.close()
    produced = out_dir / f"rc{rc}_sustained_00.json"
    trace_path = out_dir / f"rc{rc}_sustained_00_trace.jsonl"
    events = [json.loads(line) for line in trace_path.read_text(encoding="utf-8").splitlines()]
    produced.unlink()
    trace_path.unlink()

    onsets = payload["onset"].get("onsets") or []
    # Trace partial events carry `chars`/`preview`, not the full text.
    partials = [e for e in events
                if e["k"] == "partial" and int(e.get("chars") or 0) > 0]
    latencies = []
    for position, sample in enumerate(onsets):
        start = int(sample) / ap.RATE
        match = next((e for e in partials
                      if e.get("segment") == position + 1), None)
        if match is None:
            continue
        written = int(match.get("blocks_sent", 0)) * 0.1
        latencies.append(round((written - start) * 1000.0, 1))
    result = {
        "config": rc,
        "seconds": round(len(pcm) / 2 / ap.RATE, 1),
        "utterances": len(onsets),
        "phrases": counts,
        "first_partial_ms": ap.percentiles(latencies),
        "per_utterance_ms": latencies,
        "partials": len(partials),
        "segments": len({e.get("segment") for e in partials}),
        "dropped_blocks": int(payload["listener"].get("dropped") or 0),
        "resources": payload["resources"],
        "meta": payload["meta"],
    }
    (out_dir / "sustained.json").write_text(json.dumps(result, indent=2),
                                            encoding="utf-8")
    return result


# ---------------------------------------------------------------- analysis


def reference_ok(phrase: dict, hypothesis: str) -> bool | None:
    if "book" not in phrase:
        return None
    tokens = expand_numbers(words(hypothesis))
    book = phrase["book"]
    aliases = [book] if book != "psalm" else ["psalm", "psalms"]
    expected = (["chapter"] + number_words(phrase["chapter"]) +
                ["verse"] + number_words(phrase["verse"]))
    for alias in aliases:
        if alias not in tokens:
            continue
        start = tokens.index(alias)
        window = tokens[start:]
        for position in range(len(window) - len(expected) + 1):
            if window[position:position + len(expected)] == expected:
                return True
    return False


def collect(rc: int) -> dict:
    out_dir = OUT / f"rc{rc}"
    trials = []
    for path in sorted(out_dir.glob("rc*_*.json")):
        trials.append(json.loads(path.read_text(encoding="utf-8")))
    config_path = out_dir / "config.json"
    config = json.loads(config_path.read_text(encoding="utf-8")) if config_path.exists() else {}
    return {"config": rc, "trials": trials, "config_meta": config}


def summarise(rc: int) -> dict:
    data = collect(rc)
    trials = data["trials"]
    by_phrase: dict[str, list[dict]] = {}
    for trial in trials:
        by_phrase.setdefault(trial["meta"]["phrase"], []).append(trial)
    phrases = {phrase["id"]: phrase for phrase in CORPUS}

    rows = []
    total_ref = 0
    total_errors = 0
    ref_ok = 0
    ref_total = 0
    for pid, group in by_phrase.items():
        phrase = phrases[pid]
        reference = words(phrase["text"])
        errors = 0
        hypothesis = ""
        for trial in group:
            hypothesis = trial["metrics"].get("final_text") or ""
            errors += edit_distance(reference,
                                    expand_numbers(words(hypothesis)))
        total_ref += len(reference) * len(group)
        total_errors += errors
        ok = reference_ok(phrase, hypothesis) if "book" in phrase else None
        if ok is not None:
            ref_total += 1
            ref_ok += int(ok)
        rows.append({
            "phrase": pid,
            "reference": phrase["text"],
            "hypothesis": hypothesis,
            "n": len(group),
            "reference_words": len(reference),
            "wer": round(errors / (len(reference) * len(group)), 3),
            "reference_ok": ok,
        })

    def values(getter) -> list[float]:
        out = []
        for trial in trials:
            value = getter(trial)
            if value is None:
                continue
            out.append(float(value))
        return out

    partials = values(lambda t: t["metrics"].get("onset_to_partial_ms"))
    finals = values(lambda t: t["metrics"].get("onset_to_final_ms"))
    gaps = values(lambda t: t["metrics"].get("partial_to_final_ms"))
    partial_counts = values(lambda t: t["stability"].get("partials"))
    monotone = values(lambda t: t["stability"].get("monotone_fraction"))
    dropped_words = values(lambda t: t["stability"].get("dropped_words"))
    duplicates = values(lambda t: t["stability"].get("duplicate_updates"))
    server_cpu = values(lambda t: t["resources"].get("server_cpu_pct_mean"))
    server_rss = values(lambda t: t["resources"].get("server_rss_mb_peak"))
    backlog = values(lambda t: t["resources"].get("backlog_blocks_peak"))
    dropped_blocks = values(lambda t: t["listener"].get("dropped") or 0)

    cold_trials = [t for t in trials if t["meta"].get("cold")]
    warm_trials = [t for t in trials if not t["meta"].get("cold")]

    return {
        "config": rc,
        "trials": len(trials),
        "audio_seconds": round(sum(t["meta"]["wav_seconds"] for t in trials), 1),
        "load_s": data["config_meta"].get("server", {}).get("model_load_s"),
        "rtf": (data["config_meta"].get("rtf") or {}).get("rtf_median_warm"),
        "latency": {
            "partial_ms": ap.percentiles(partials),
            "final_ms": ap.percentiles(finals),
            "partial_to_final_ms": ap.percentiles(gaps),
        },
        "cold": {
            "n": len(cold_trials),
            "partial_ms": [t["metrics"].get("onset_to_partial_ms") for t in cold_trials],
        },
        "warm": {
            "n": len(warm_trials),
            "partial_ms": ap.percentiles(
                [t["metrics"]["onset_to_partial_ms"] for t in warm_trials
                 if t["metrics"].get("onset_to_partial_ms") is not None]),
        },
        "wer": {
            "corpus": round(total_errors / total_ref, 4) if total_ref else None,
            "errors": total_errors,
            "words": total_ref,
            "phrases": rows,
            "reference_accuracy": (round(ref_ok / ref_total, 3) if ref_total else None),
            "reference_correct": ref_ok,
            "reference_total": ref_total,
        },
        "stability": {
            "partials_per_utterance": ap.percentiles(partial_counts),
            "monotone_fraction": ap.percentiles(monotone),
            "dropped_words_per_trial": ap.percentiles(dropped_words),
            "duplicate_updates": sum(duplicates),
        },
        "resources": {
            "server_cpu_pct_mean": ap.percentiles(server_cpu),
            "server_rss_mb_peak": ap.percentiles(server_rss),
            "backlog_blocks_peak": max(backlog) if backlog else None,
            "dropped_blocks_total": sum(dropped_blocks),
        },
    }


def analyze() -> dict:
    summaries = [summarise(rc) for rc in CONFIGS if (OUT / f"rc{rc}" / "config.json").exists()]
    payload = {"configs": summaries,
               "model": {
                   "name": nemo_asr.MODEL_NAME,
                   "bytes": nemo_asr.MODEL_BYTES,
                   "sha256": nemo_asr.MODEL_SHA256,
                   "revision": nemo_asr.MODEL_REVISION,
                   "runtime": nemo_asr.RUNTIME_VERSION,
                   "threads": 3,
                   "block_ms": 100,
                   "rate": 16000,
               }}
    (OUT / "summary.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    write_tables(payload)
    write_charts(payload)
    return payload


def fmt(value, digits: int = 1) -> str:
    if value is None:
        return "—"
    if isinstance(value, int):
        return str(value)
    return f"{value:.{digits}f}"


def write_tables(payload: dict) -> None:
    configs = payload["configs"]
    lines = ["# RNNT right-context comparison", "",
             f"Model `{payload['model']['name']}` · revision `{payload['model']['revision'][:12]}` · "
             f"runtime {payload['model']['runtime']} · q8_0 · 16 kHz · 100 ms blocks · "
             f"{payload['model']['threads']} ASR threads", "",
             "| Metric | " + " | ".join(f"RC {c['config']}" for c in configs) + " |",
             "|---|" + "---:|" * len(configs)]
    rows = [
        ("Trials", lambda c: str(c["trials"])),
        ("Speech seconds", lambda c: fmt(c["audio_seconds"])),
        ("First partial median (ms)", lambda c: fmt(c["latency"]["partial_ms"]["median"])),
        ("First partial P95 (ms)", lambda c: fmt(c["latency"]["partial_ms"]["p95"])),
        ("First partial max (ms)", lambda c: fmt(c["latency"]["partial_ms"]["max"])),
        ("Stable transcript median (ms)", lambda c: fmt(c["latency"]["final_ms"]["median"])),
        ("Stable transcript P95 (ms)", lambda c: fmt(c["latency"]["final_ms"]["p95"])),
        ("Partial → final median (ms)", lambda c: fmt(c["latency"]["partial_to_final_ms"]["median"])),
        ("Cold first partial (ms)", lambda c: ", ".join(fmt(v) for v in c["cold"]["partial_ms"])),
        ("WER (corpus)", lambda c: f"{c['wer']['corpus'] * 100:.1f}%" if c["wer"]["corpus"] is not None else "—"),
        ("Bible reference accuracy", lambda c: f"{c['wer']['reference_correct']}/{c['wer']['reference_total']}"),
        ("Partials per utterance (median)", lambda c: fmt(c["stability"]["partials_per_utterance"]["median"])),
        ("Monotone partial share", lambda c: (f"{c['stability']['monotone_fraction']['median'] * 100:.0f}%"
                                              if c["stability"]["monotone_fraction"]["median"] is not None else "—")),
        ("Dropped words per trial (median)", lambda c: fmt(c["stability"]["dropped_words_per_trial"]["median"], 1)),
        ("Duplicate updates", lambda c: str(c["stability"]["duplicate_updates"])),
        ("Batch RTF", lambda c: fmt(c["rtf"], 3)),
        ("Server CPU mean (%)", lambda c: fmt(c["resources"]["server_cpu_pct_mean"]["median"])),
        ("Server RSS peak (MB)", lambda c: fmt(c["resources"]["server_rss_mb_peak"]["median"])),
        ("Backlog peak (blocks)", lambda c: str(c["resources"]["backlog_blocks_peak"])),
        ("Dropped blocks", lambda c: str(c["resources"]["dropped_blocks_total"])),
        ("Model load (s)", lambda c: fmt(c["load_s"])),
    ]
    for label, getter in rows:
        cells = []
        for config in configs:
            try:
                cells.append(str(getter(config)))
            except Exception:  # noqa: BLE001 - a missing metric shows as a dash
                cells.append("—")
        lines.append(f"| {label} | " + " | ".join(cells) + " |")

    lines.append("")
    lines.append("## Per-phrase WER")
    lines.append("")
    phrase_ids = [row["phrase"] for row in configs[0]["wer"]["phrases"]] if configs else []
    lines.append("| Phrase | " + " | ".join(f"RC {c['config']}" for c in configs) + " |")
    lines.append("|---|" + "---:|" * len(configs))
    for pid in phrase_ids:
        cells = []
        for config in configs:
            row = next((r for r in config["wer"]["phrases"] if r["phrase"] == pid), None)
            if row is None:
                cells.append("—")
            else:
                mark = "" if row["reference_ok"] is None else (" ✓" if row["reference_ok"] else " ✗")
                cells.append(f"{row['wer'] * 100:.0f}%{mark}")
        lines.append(f"| {pid} | " + " | ".join(cells) + " |")
    lines.append("")
    lines.append("✓ / ✗ marks Bible-reference recognition (book + chapter + verse) in the "
                 "last final transcript of that phrase.")
    (OUT / "summary_tables.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_charts(payload: dict) -> None:
    configs = payload["configs"]
    labels = [f"RC {c['config']}" for c in configs]

    # Latency bars: median and P95 of first partial.
    width, height = 760, 420
    left, bottom = 90, 70
    plot_w, plot_h = width - left - 40, height - bottom - 70
    peak = max([c["latency"]["partial_ms"]["p95"] or 0 for c in configs] + [1])
    scale = plot_h / (peak * 1.15)
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
           f'font-family="Segoe UI, Arial" font-size="13">',
           f'<rect width="{width}" height="{height}" fill="#0b0f14"/>',
           '<text x="24" y="34" fill="#e5e7eb" font-size="18">'
           'Speech onset → first partial by right context</text>',
           '<text x="24" y="56" fill="#94a3b8" font-size="12">'
           'median and P95, real-time replay through the production service</text>']
    bar_w = plot_w / max(1, len(configs)) / 2.4
    for index, config in enumerate(configs):
        median = config["latency"]["partial_ms"]["median"] or 0
        p95 = config["latency"]["partial_ms"]["p95"] or 0
        x = left + plot_w * (index + 0.25) / len(configs)
        for offset, value, colour in ((0, median, "#22c55e"), (bar_w + 6, p95, "#38bdf8")):
            bar_h = value * scale
            svg.append(f'<rect x="{x + offset:.1f}" y="{bottom + plot_h - bar_h:.1f}" '
                       f'width="{bar_w:.1f}" height="{bar_h:.1f}" fill="{colour}" rx="3"/>')
            svg.append(f'<text x="{x + offset + bar_w / 2:.1f}" y="{bottom + plot_h - bar_h - 8:.1f}" '
                       f'fill="#e5e7eb" text-anchor="middle">{value:.0f}</text>')
        svg.append(f'<text x="{x + bar_w:.1f}" y="{bottom + plot_h + 24:.1f}" fill="#cbd5e1" '
                   f'text-anchor="middle">{labels[index]}</text>')
    for ms in (0, peak / 2, peak):
        y = bottom + plot_h - ms * scale
        svg.append(f'<line x1="{left}" y1="{y:.1f}" x2="{left + plot_w}" y2="{y:.1f}" '
                   f'stroke="#1f2937"/>')
        svg.append(f'<text x="{left - 10}" y="{y + 4:.1f}" fill="#94a3b8" '
                   f'text-anchor="end">{ms:.0f} ms</text>')
    svg.append(f'<rect x="{left}" y="{bottom + plot_h + 40}" width="12" height="12" fill="#22c55e"/>'
               f'<text x="{left + 18}" y="{bottom + plot_h + 51}" fill="#cbd5e1">median</text>')
    svg.append(f'<rect x="{left + 100}" y="{bottom + plot_h + 40}" width="12" height="12" fill="#38bdf8"/>'
               f'<text x="{left + 118}" y="{bottom + plot_h + 51}" fill="#cbd5e1">P95</text>')
    svg.append("</svg>")
    (OUT / "latency_by_right_context.svg").write_text("\n".join(svg), encoding="utf-8")

    # Accuracy vs latency: WER against median first-partial latency.
    width, height = 760, 460
    left, bottom = 90, 70
    plot_w, plot_h = width - left - 60, height - bottom - 70
    wers = [(c["wer"]["corpus"] or 0) * 100 for c in configs]
    lats = [c["latency"]["partial_ms"]["median"] or 0 for c in configs]
    x_max = max(lats + [100]) * 1.15
    y_max = max(wers + [1]) * 1.4

    def px(value: float) -> float:
        return left + value / x_max * plot_w

    def py(value: float) -> float:
        return bottom + plot_h - value / y_max * plot_h

    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
           f'font-family="Segoe UI, Arial" font-size="13">',
           f'<rect width="{width}" height="{height}" fill="#0b0f14"/>',
           '<text x="24" y="34" fill="#e5e7eb" font-size="18">Accuracy vs first-partial latency</text>',
           f'<line x1="{left}" y1="{bottom + plot_h}" x2="{left + plot_w}" y2="{bottom + plot_h}" stroke="#334155"/>',
           f'<line x1="{left}" y1="{bottom}" x2="{left}" y2="{bottom + plot_h}" stroke="#334155"/>']
    for index in range(0, 5):
        value = y_max * index / 4
        svg.append(f'<text x="{left - 10}" y="{py(value) + 4:.1f}" fill="#94a3b8" text-anchor="end">'
                   f'{value:.0f}%</text>')
    for index in range(0, 4):
        value = x_max * index / 3
        svg.append(f'<text x="{px(value):.1f}" y="{bottom + plot_h + 22}" fill="#94a3b8" '
                   f'text-anchor="middle">{value:.0f} ms</text>')
    for config, x_value, y_value in zip(configs, lats, wers):
        cx, cy = px(x_value), py(y_value)
        svg.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="7" fill="#38bdf8"/>')
        svg.append(f'<text x="{cx + 12:.1f}" y="{cy + 4:.1f}" fill="#e5e7eb">'
                   f'RC {config["config"]} · {x_value:.0f} ms · {y_value:.1f}%</text>')
    svg.append(f'<text x="{left + plot_w / 2:.1f}" y="{bottom + plot_h + 50}" fill="#cbd5e1" '
               f'text-anchor="middle">median first partial (ms)</text>')
    svg.append("</svg>")
    (OUT / "wer_vs_latency.svg").write_text("\n".join(svg), encoding="utf-8")

    # CPU and memory.
    width, height = 760, 400
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
           f'font-family="Segoe UI, Arial" font-size="13">',
           f'<rect width="{width}" height="{height}" fill="#0b0f14"/>',
           '<text x="24" y="34" fill="#e5e7eb" font-size="18">Server CPU and RSS by right context</text>']
    cpu = [c["resources"]["server_cpu_pct_mean"]["median"] or 0 for c in configs]
    rss = [c["resources"]["server_rss_mb_peak"]["median"] or 0 for c in configs]
    base_y = 330
    for index, config in enumerate(configs):
        x = 90 + index * 160
        cpu_h = cpu[index] * 2.4
        rss_h = (rss[index] - 600) * 0.6
        svg.append(f'<rect x="{x}" y="{base_y - cpu_h:.1f}" width="46" height="{cpu_h:.1f}" fill="#f59e0b" rx="3"/>')
        svg.append(f'<text x="{x + 23}" y="{base_y - cpu_h - 8:.1f}" fill="#e5e7eb" text-anchor="middle">{cpu[index]:.0f}%</text>')
        svg.append(f'<rect x="{x + 56}" y="{base_y - rss_h:.1f}" width="46" height="{rss_h:.1f}" fill="#a855f7" rx="3"/>')
        svg.append(f'<text x="{x + 79}" y="{base_y - rss_h - 8:.1f}" fill="#e5e7eb" text-anchor="middle">{rss[index]:.0f}</text>')
        svg.append(f'<text x="{x + 51}" y="{base_y + 22}" fill="#cbd5e1" text-anchor="middle">RC {config["config"]}</text>')
    svg.append(f'<text x="24" y="360" fill="#94a3b8" font-size="12">orange: mean CPU % of one core · '
               f'purple: peak RSS MB (axis starts at 600 MB)</text>')
    svg.append("</svg>")
    (OUT / "cpu_memory.svg").write_text("\n".join(svg), encoding="utf-8")


# --------------------------------------------------------------------- cli


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=int, choices=CONFIGS)
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--analyze", action="store_true")
    parser.add_argument("--no-rtf", action="store_true")
    parser.add_argument("--limit", type=int, default=0, help="only the first N trials")
    parser.add_argument("--only", default=None, help="only this phrase id")
    parser.add_argument("--sustained", type=float, default=0.0,
                        help="run a continuous stability test of this many seconds")
    args = parser.parse_args(argv)
    OUT.mkdir(parents=True, exist_ok=True)
    if args.config is not None and args.sustained:
        result = sustained_trial(args.config, args.sustained)
        print(json.dumps({key: result[key] for key in
                          ("config", "seconds", "utterances", "first_partial_ms",
                           "dropped_blocks", "partials", "segments")}, indent=2))
        return 0
    if args.config is not None:
        run_config(args.config, rtf=not args.no_rtf, limit=args.limit, only=args.only)
        return 0
    if args.all:
        for rc in CONFIGS:
            print(f"=== right context {rc} ===", flush=True)
            subprocess.run([sys.executable, "-m", "vsl.bench.right_context",
                            "--config", str(rc)] + (["--no-rtf"] if args.no_rtf else []),
                           check=True, cwd=str(PROJECT))
        analyze()
        return 0
    analyze()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
