"""Independent measurement of each VSL retrieval path.

The numbers this prints are measurements of *this* implementation on the machine
that runs it. External timings are not a substitute for measurements from
the extracted application is available), so nothing here is a speed-up claim
against it; the report exists so a change to the engine can be measured instead
of asserted.

Run::

    python -m vsl --bench-retrieval 5

Writes ``<out>/retrieval.json`` and prints one line per path.
"""

from __future__ import annotations

import importlib
import json
import platform
import sys
import time
import tracemalloc
from datetime import datetime, timezone
from pathlib import Path

from ..retrieval import lexical, semantic, shingle
from ..retrieval.corpus import ASSET_DIR, corpus
from ..retrieval.engine import RetrievalEngine
from ..retrieval.reference import parse_reference

# ``vsl.retrieval`` re-exports a callable named ``corpus``, which shadows the
# module attribute; ask the import machinery for the module itself.
corpus_module = importlib.import_module("vsl.retrieval.corpus")

#: One query per path plus the two suppression-sensitive cases.
QUERIES = [
    ("John 3:16", "reference"),
    ("the lord is my shepherd", "reference"),
    ("put off the old man with his deeds", "shingle"),
    ("for god so loved the world", "text"),
    ("grace and truth", "text"),
    ("zzz qqq", "none"),
]


def _ms(action) -> tuple[float, object]:
    started = time.perf_counter()
    value = action()
    return (time.perf_counter() - started) * 1000.0, value


def _average(values: list[float]) -> float:
    return round(sum(values) / len(values), 3) if values else 0.0


def _corpus_report() -> dict:
    corpus_module.unload()
    tracemalloc.start()
    load_ms, store = _ms(lambda: corpus("kjv"))
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    path = ASSET_DIR / "kjv.json"
    report = store.report()
    return {
        "source": "assets/bible/kjv.json",
        "file_mb": round(path.stat().st_size / 1048576, 2) if path.is_file() else 0.0,
        "load_ms": round(load_ms, 3),
        "python_heap_peak_mb": round(peak / 1048576, 2),
        "books": report["books"],
        "chapters": report["chapters"],
        "verses": report["verses"],
        "duplicate_ids": report["duplicate_ids"],
    }


def _shingle_report() -> dict:
    shingle.unload()
    build_ms, built = _ms(lambda: shingle.index_for("kjv"))
    report = built.report()
    for _ in range(3):  # first touches page the fresh arrays in
        built.search("the lord is my shepherd", 10)
    query_ms = _average([_ms(lambda: built.search("the lord is my shepherd", 10))[0]
                         for _ in range(5)])
    shingle.unload()
    return {
        "build_ms": round(build_ms, 3),
        "query_ms": query_ms,
        "windows": report["windows"],
        "window_sizes": report["sizes"],
        "index_mb": report["mb"],
    }


def _lexical_report() -> dict:
    lexical.unload()
    build_ms, built = _ms(lambda: lexical.index_for("kjv"))
    report = built.report()
    for _ in range(3):  # first touches page the fresh structures in
        built.search("grace and truth", 10)
    query_ms = _average([
        _ms(lambda: built.search("grace and truth", 10))[0] for _ in range(5)
    ])
    lexical.unload()
    return {
        "build_ms": round(build_ms, 3),
        "query_ms": query_ms,
        "terms": report["terms"],
        "average_tokens": report["average_tokens"],
        "index": "bm25-memory (implementation)",
    }


def _reference_report() -> dict:
    cold_ms, _ = _ms(lambda: parse_reference("turn with me to romans 8 28"))
    parse_ms = _average([_ms(lambda: parse_reference("turn with me to romans 8 28"))[0]
                         for _ in range(50)])
    return {
        # The first call compiles the seven patterns and loads the alias tables;
        # every later call is the warm number the operator sees.
        "cold_ms": round(cold_ms, 3),
        "parse_ms": parse_ms,
        "patterns": 7,
        "miss_ms": _average([_ms(lambda: parse_reference("zzz qqq"))[0]
                             for _ in range(50)]),
    }


def _semantic_report() -> dict:
    semantic.unload()
    state = semantic.index()
    load_ms, ok = _ms(state.ensure)
    report = state.report()
    payload = {
        "available": report["available"],
        "reason": report["reason"],
        "ensure_ms": round(load_ms, 3),
        "missing": report["missing"],
        "rows": report["rows"],
        "dim": report["dim"],
        "output": report["output"],
        "constants": report["constants"],
    }
    if ok:
        # Separate initialisation from query latency: the numbers below are
        # query costs on a loaded index, never a claim about an unavailable path.
        cold_ms, cold = _ms(lambda: state.search("For God so loved the world", 10))
        embed_first = state.embed_ms
        for _ in range(2):  # warm the pages of the memmapped matrix
            state.search("the Lord is my shepherd", 10)
        warm = [_ms(lambda: state.search(text, 10))
                for text in ("For God so loved the world",
                             "the Lord is my shepherd I shall not want",
                             "I can do all things through Christ")]
        payload.update({
            "cold_query_ms": round(cold_ms, 3),
            "first_embed_ms": embed_first,
            "query_ms": _average([item for item, _ in warm]),
            "embed_ms": round(state.embed_ms, 3),
            "cold_hit": (cold.get("candidates") or [{}])[0].get("id"),
            "matrix_mb": round((state.rows * state.dim * 4) / 1048576, 2),
            "chunk": semantic.CHUNK,
        })
    else:
        payload["note"] = "no query latency is reported while the pack is unavailable"
    semantic.unload()
    return payload


def _query_report(trials: int) -> list[dict]:
    engine = RetrievalEngine()
    rows = []
    for query, expected in QUERIES:
        engine.search(query)  # warm the corpus and both indexes
        results = []
        for _ in range(max(1, int(trials))):
            results.append(engine.search(query))
        timings = [result["timings"] for result in results]
        rows.append({
            "query": query,
            "expected_path": expected,
            "path": results[-1]["path"],
            "ok": results[-1]["ok"],
            "candidates": len(results[-1]["candidates"]),
            "total_ms": _average([item["total_ms"] for item in timings]),
            "parse_ms": _average([item["parse_ms"] for item in timings]),
            "retrieval_ms": _average([item["retrieval_ms"] for item in timings]),
            "ranking_ms": _average([item["ranking_ms"] for item in timings]),
            "mapping_ms": _average([item["mapping_ms"] for item in timings]),
        })
    return rows


def measure(trials: int = 5) -> dict:
    """Measure every path; returns the report written to disk."""

    return {
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "machine": platform.machine(),
        "method": ("each path measured independently on a warm process; query rows "
                   "average the engine's own per-stage timings"),
        "corpus": _corpus_report(),
        "paths": {
            "reference": _reference_report(),
            "shingle": _shingle_report(),
            "text": _lexical_report(),
            "semantic": _semantic_report(),
        },
        "queries": _query_report(trials),
    }


def run_retrieval_bench(out_dir: Path, trials: int = 5) -> int:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    report = measure(trials)
    target = out_dir / "retrieval.json"
    target.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    corpus_row = report["corpus"]
    print(f"corpus      {corpus_row['verses']} verses · load {corpus_row['load_ms']} ms · "
          f"heap peak {corpus_row['python_heap_peak_mb']} MB")
    reference = report["paths"]["reference"]
    print(f"reference   cold {reference['cold_ms']} ms · parse {reference['parse_ms']} ms · "
          f"miss {reference['miss_ms']} ms")
    shingle_row = report["paths"]["shingle"]
    print(f"shingle     build {shingle_row['build_ms']} ms · query "
          f"{shingle_row['query_ms']} ms · {shingle_row['windows']} windows · "
          f"{shingle_row['index_mb']} MB")
    text_row = report["paths"]["text"]
    print(f"text        build {text_row['build_ms']} ms · query {text_row['query_ms']} ms · "
          f"{text_row['terms']} terms")
    semantic_row = report["paths"]["semantic"]
    if semantic_row["available"]:
        print(f"semantic    {semantic_row['rows']} rows · init {semantic_row['ensure_ms']} ms · "
              f"first query {semantic_row['cold_query_ms']} ms · warm "
              f"{semantic_row['query_ms']} ms · embed {semantic_row['embed_ms']} ms · "
              f"matrix {semantic_row['matrix_mb']} MB")
    else:
        print(f"semantic    {semantic_row['reason']} · ensure {semantic_row['ensure_ms']} ms")
    print()
    print(f"{'query':38} {'path':10} {'total':>8} {'retrieve':>9} {'map':>7}  n")
    for row in report["queries"]:
        print(f"{row['query'][:38]:38} {row['path']:10} {row['total_ms']:8.3f} "
              f"{row['retrieval_ms']:9.3f} {row['mapping_ms']:7.3f}  {row['candidates']}")
    print(f"\nwrote {target}")
    return 0
