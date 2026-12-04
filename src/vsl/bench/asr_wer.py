"""Word error rate for the ASR baseline phrases.

References are the exact texts the WAVs were synthesized from (see
``bench_out/n110_nemotron/run_n110.py`` stage 3). Normalisation is lowercase,
punctuation removed, whitespace collapsed, so a capitalisation-only difference
is not counted as an error.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

REFERENCES = {
    "_phrase_john3_16": "For God so loved the world that he gave his only begotten Son.",
    "_phrase_ordinary": "We will now take the offering.",
    "_phrase_psalm32_11": "Please turn to Psalm chapter thirty two verse eleven.",
    "_phrase_romans8_28": "Turn with me to Romans chapter eight verse twenty eight.",
}


def words(text: str) -> list[str]:
    cleaned = re.sub(r"[^a-z0-9' ]+", " ", str(text or "").casefold())
    return cleaned.split()


def edit_distance(reference: list[str], hypothesis: list[str]) -> int:
    previous = list(range(len(hypothesis) + 1))
    for i, ref_word in enumerate(reference, start=1):
        current = [i]
        for j, hyp_word in enumerate(hypothesis, start=1):
            current.append(min(
                previous[j] + 1,
                current[j - 1] + 1,
                previous[j - 1] + (0 if ref_word == hyp_word else 1),
            ))
        previous = current
    return previous[-1]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--summary", default="bench_out/asr_follow_latency/asr_summary.json")
    ap.add_argument("--dir", default=None, help="read per-phrase result JSONs from this directory")
    ap.add_argument("--out", default="bench_out/asr_follow_latency/wer.json")
    args = ap.parse_args()
    if args.dir:
        summary = []
        for path in sorted(Path(args.dir).glob("_phrase_*.json")):
            if "repeat" in path.stem:
                continue
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("finals") is not None:
                summary.append(data)
    else:
        summary = json.loads(Path(args.summary).read_text(encoding="utf-8"))
    rows = []
    for entry in summary:
        if entry.get("repeats", 1) != 1:
            continue
        label = entry.get("label") or Path(entry["wav"]).stem
        reference = REFERENCES.get(label)
        if reference is None:
            continue
        finals = entry.get("finals") or []
        hypothesis = finals[-1]["text"] if finals else ""
        ref_words = words(reference)
        hyp_words = words(hypothesis)
        errors = edit_distance(ref_words, hyp_words)
        rows.append({
            "label": label,
            "reference": reference,
            "hypothesis": hypothesis,
            "reference_words": len(ref_words),
            "errors": errors,
            "wer": round(errors / len(ref_words), 3) if ref_words else None,
            "exact_match": ref_words == hyp_words,
        })
    total_ref = sum(row["reference_words"] for row in rows)
    total_errors = sum(row["errors"] for row in rows)
    payload = {
        "phrases": rows,
        "corpus_wer": round(total_errors / total_ref, 3) if total_ref else None,
        "note": "Synthesized Windows SAPI en-US phrases, not live speakers.",
    }
    Path(args.out).write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps(payload, indent=2))


if __name__ == "__main__":
    main()
