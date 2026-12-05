"""Stage a public-safe ``assets`` tree for a release build.

Reads ``packaging/public_allowlist.json``, copies every non-corpus asset, copies
only the approved Bible corpora, regenerates ``assets/bible/SHA256SUMS`` for the
staged files, verifies the staged corpora are byte-identical to the private
copies and fails if an excluded corpus (or an unknown corpus file) is present.

The private checkout is never modified: the staged tree lives under
``build/public/assets`` and is passed to PyInstaller with ``VSL_ASSETS_DIR``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ALLOWLIST = ROOT / "packaging" / "public_allowlist.json"
NON_CORPUS = {"book_aliases.json"}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def load_allowlist(path: Path) -> dict:
    payload = json.loads(path.read_text(encoding="utf-8"))
    approved = [row["file"] for row in payload.get("approved", [])]
    excluded = [row["file"] for row in payload.get("excluded", [])]
    if not approved:
        raise SystemExit("allowlist has no approved corpora")
    overlap = set(approved) & set(excluded)
    if overlap:
        raise SystemExit(f"allowlist both approves and excludes: {sorted(overlap)}")
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(ROOT / "build" / "public" / "assets"))
    parser.add_argument("--report", default=str(ROOT / "build" / "public" / "allowlist-report.json"))
    parser.add_argument("--allowlist", default=str(ALLOWLIST))
    args = parser.parse_args(argv)

    allowlist = load_allowlist(Path(args.allowlist))
    approved = {row["file"]: row for row in allowlist["approved"]}
    excluded = {row["file"]: row for row in allowlist["excluded"]}
    source = ROOT / "assets"
    out = Path(args.out)

    if out.exists():
        shutil.rmtree(out)
    out.parent.mkdir(parents=True, exist_ok=True)

    source_bible = source / "bible"
    copied: list[dict] = []
    digests: dict[str, str] = {}

    def ignore(directory: str, names: list[str]) -> set[str]:
        skipped = set()
        if Path(directory) == source_bible:
            for name in names:
                path = source_bible / name
                if not path.is_file():
                    continue
                if name in NON_CORPUS:
                    continue
                if name not in approved:
                    skipped.add(name)
        return skipped

    shutil.copytree(source, out, ignore=ignore)

    # Every staged corpus must be approved, byte-identical to the private copy,
    # and listed in the regenerated checksum file.
    for path in sorted((out / "bible").glob("*.json")):
        if path.name in NON_CORPUS:
            continue
        if path.name not in approved:
            raise SystemExit(f"excluded or unknown corpus staged: {path.name}")
        staged = sha256(path)
        private = sha256(source_bible / path.name)
        if staged != private:
            raise SystemExit(f"staged corpus differs from the private copy: {path.name}")
        digests[path.name] = staged
        copied.append({"file": path.name, "id": approved[path.name]["id"],
                       "bytes": path.stat().st_size, "sha256": staged})

    missing = sorted(set(approved) - set(digests))
    if missing:
        raise SystemExit(f"approved corpus missing from the checkout: {missing}")

    (out / "bible" / "SHA256SUMS").write_text(
        "".join(f"{digest}  {name}\n" for name, digest in sorted(digests.items())),
        encoding="ascii",
    )

    leaked = sorted(name for name in excluded if (out / "bible" / name).exists())
    if leaked:
        raise SystemExit(f"excluded corpora present in the staged tree: {leaked}")

    report = {
        "schemaVersion": 1,
        "version": allowlist.get("version", ""),
        "stagedFrom": str(source),
        "stagedTo": str(out),
        "approved": copied,
        "excluded": [
            {"file": row["file"], "id": row["id"],
             "rights_status": row["rights_status"], "reason": row["reason"]}
            for row in allowlist["excluded"]
        ],
        "checksumFile": str((out / "bible" / "SHA256SUMS").relative_to(out).as_posix()),
    }
    report_path = Path(args.report)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"staged {len(copied)} approved corpora into {out}")
    print(f"excluded: {', '.join(sorted(excluded))}")
    print(f"report: {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
