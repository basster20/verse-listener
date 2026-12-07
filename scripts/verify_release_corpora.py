"""Verify the Bible corpora inside a packaged LVX build.

Runs the application's own corpus loader against the packaged
``assets/bible`` directory (no source assets), so the check reflects what the
frozen build will read.

    .venv/Scripts/python.exe scripts/verify_release_corpora.py dist/LVX/_internal
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import importlib

# ``vsl.retrieval`` re-exports a callable named ``corpus``; import the module.
corpus_module = importlib.import_module("vsl.retrieval.corpus")

EXPECTED = {
    "kjv": 31102, "asv": 31086, "yoruba": 31087, "igbo": 31103,
    "hausa": 31087, "esv": 31086, "nasb": 31090, "niv": 31087,
    "nkjv": 31102, "nlt": 31064,
}
# Sampled KJV-numbered references these editions are known to omit; recorded so a
# filled-in verse would be visible (Matthew 17:21 is absent from the recovered
# English editions, Acts 8:37 from the Biblica editions).
ABSENT = {
    "kjv": "Matthew.17.21",
    "asv": "Acts.8.37",
    "yoruba": "Acts.8.37",
    "igbo": "Acts.8.37",
    "hausa": "Acts.8.37",
    "esv": "Matthew.17.21",
    "nasb": "Matthew.17.21",
    "niv": "Matthew.17.21",
    "nkjv": "Matthew.17.21",
    "nlt": "Matthew.17.21",
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> int:
    packaged = Path(sys.argv[1]).resolve()
    bible = packaged / "assets" / "bible"
    private = ROOT / "assets" / "bible"
    report: dict = {"packageRoot": str(packaged), "editions": [], "problems": []}
    if not bible.is_dir():
        print(f"missing packaged corpus directory: {bible}")
        return 2
    corpus_module.ASSET_DIR = bible
    corpus_module.unload()

    for key, expected_rows in EXPECTED.items():
        path = bible / f"{key}.json"
        if not path.is_file():
            report["problems"].append(f"{key}: packaged file missing")
            continue
        digest = sha256(path)
        if digest != sha256(private / f"{key}.json"):
            report["problems"].append(f"{key}: packaged bytes differ from the accepted corpus")
        store = corpus_module.corpus(key)
        chapters = sum(len(store.chapters(book)) for book in store.books)
        metadata = json.loads(path.read_text(encoding="utf-8")).get("metadata", {})
        sample = ABSENT[key]
        sample_present = store.record_for_id(sample) is not None
        row = {
            "id": key,
            "title": store.title,
            "books": len(store.books),
            "chapters": chapters,
            "verses": len(store.records),
            "expectedVerses": expected_rows,
            "sha256": digest,
            "licence": metadata.get("licence", ""),
            "rightsStatus": metadata.get("rights_status", ""),
            "absentSample": {"reference": sample, "present": sample_present},
        }
        report["editions"].append(row)
        if len(store.books) != 66 or chapters != 1189:
            report["problems"].append(f"{key}: {len(store.books)} books / {chapters} chapters")
        if len(store.records) != expected_rows:
            report["problems"].append(f"{key}: {len(store.records)} rows, expected {expected_rows}")


    report["notices"] = sorted(p.name for p in (bible / "rights").glob("*")) if (bible / "rights").is_dir() else []
    target = packaged / "corpora-verification.json"
    target.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for row in report["editions"]:
        print(f"{row['id']:7} {row['books']} books {row['chapters']} ch {row['verses']} verses  "
              f"{row['sha256'][:12]}  absent-sample-present={row['absentSample']['present']}")
    print(f"problems: {report['problems'] or 'none'}")
    print(f"report: {target}")
    return 0 if not report["problems"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
