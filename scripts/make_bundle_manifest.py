"""Verify the built bundle and write its machine-readable manifest.

Each component records category, relative path, version/revision, required
status, file count, byte size, a SHA-256 digest (single file, or a digest over
the sorted relative-path/content hashes for a directory) and its runtime purpose.
The command fails when a required component is missing, which is what the
release build and CI use to reject an incomplete installer.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def current_version() -> str:
    source = (ROOT / "src" / "vsl" / "__init__.py").read_text(encoding="utf-8")
    match = re.search(r'__version__\s*=\s*"([^"]+)"', source)
    return match.group(1) if match else "0.0.0"


VERSION = current_version()
MODEL = ("models/nvidia/nemotron-speech-streaming-en-0.6b/"
         "ebe59e5a817142986528bbbee5dba8db7b38ed50/"
         "nemotron-speech-streaming-en-0.6b.q8_0.gguf")
RUNTIME = "runtime/nemo-speech/0.3.0/bin/nemo-speech.exe"
GGUF_SHA256 = "d9a01898d2a611c8764e23a1c2f45e70bbd5a425dc4de93692ac951dd603812d"

# name, category, relative path, version/revision, required, purpose
COMPONENTS = [
    ("LVX executable", "backend", "LVX.exe", VERSION, True, "Application entry point"),
    ("Application backend", "backend", "_internal", VERSION, False, "Python runtime and modules (PyInstaller layout)"),
    ("Qt runtime", "native", "PySide6", "6.12.0", False, "Qt 6 shared libraries and plugins"),
    ("QML frontend", "frontend", "qml", VERSION, True, "Workspaces, panels, components"),
    ("Application assets", "visuals", "assets", VERSION, True, "Fonts, backgrounds, icons, corpus"),
    ("Bible corpus", "bible", "assets/bible/kjv.json", "2026-11-27", True, "KJV licensed corpus"),
    ("Bible corpus checksums", "bible", "assets/bible/SHA256SUMS", "2026-11-27", True, "Corpus integrity"),
    ("Translation rights", "legal", "assets/bible/rights", "2026-11-27", True, "Licence notices for bundled translations"),
    ("Nemotron 0.6B model", "asr", MODEL, "ebe59e5a817142986528bbbee5dba8db7b38ed50", True, "Production streaming ASR weights"),
    ("Nemotron runtime", "asr", RUNTIME, "0.3.0", True, "NeMo-Speech.cpp server"),
    ("Model runtime manifest", "asr", "resources/model-runtime-manifest.json", "1", True, "Model/runtime pinning and checksums"),
    ("Semantic Bible pack", "semantic", "semantic", "", False, "Precomputed vector index + query encoder"),
    ("Third-party notices", "legal", "THIRD_PARTY_NOTICES.md", VERSION, True, "Distribution attribution"),
]


def file_digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def describe(path: Path) -> tuple[int, int, str]:
    if path.is_file():
        return 1, path.stat().st_size, file_digest(path)
    files = sorted(item for item in path.rglob("*") if item.is_file())
    digest = hashlib.sha256()
    size = 0
    for item in files:
        size += item.stat().st_size
        digest.update(item.relative_to(path).as_posix().encode("utf-8"))
        digest.update(b"\0")
        digest.update(file_digest(item).encode("ascii"))
    return len(files), size, digest.hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dist", default=str(ROOT / "dist" / "LVX"))
    parser.add_argument("--out", default="")
    parser.add_argument("--dev", action="store_true",
                        help="verify a source checkout; the built executable is not expected")
    args = parser.parse_args(argv)
    dist = Path(args.dist)
    out = Path(args.out) if args.out else dist / "bundle-manifest.json"
    if not dist.is_dir():
        print(f"bundle missing: {dist}", file=sys.stderr)
        return 2

    contents = "_internal" if (dist / "_internal").is_dir() else "."

    def dist_path(relative: str) -> Path:
        if relative in ("LVX.exe", "_internal"):
            return dist / relative
        return dist / contents / relative

    entries = []
    missing = []
    for name, category, relative, version, required, purpose in COMPONENTS:
        path = dist_path(relative)
        if not path.exists():
            if required and not (args.dev and relative == "LVX.exe"):
                missing.append(relative)
            entries.append({
                "name": name, "category": category, "path": path.relative_to(dist).as_posix(),
                "version": version, "required": required, "present": False,
                "purpose": purpose,
            })
            continue
        count, size, digest = describe(path)
        entries.append({
            "name": name, "category": category, "path": path.relative_to(dist).as_posix(),
            "version": version, "required": required, "present": True,
            "files": count, "bytes": size, "sha256": digest, "purpose": purpose,
        })

    model = dist_path(MODEL)
    if model.is_file() and file_digest(model) != GGUF_SHA256:
        missing.append(f"{MODEL} (checksum mismatch)")

    manifest = {
        "schemaVersion": 1,
        "product": "LVX",
        "version": VERSION,
        "platform": "windows-x64",
        "dist": str(dist),
        "components": entries,
        "missingRequired": missing,
        "semanticPack": "present" if (dist_path("semantic") / "mappings" / "dual_embeddinggemma_map.json").is_file() else "absent",
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {out}")
    if missing:
        print("MISSING REQUIRED COMPONENTS: " + ", ".join(missing), file=sys.stderr)
        return 1
    total = sum(entry.get("bytes", 0) for entry in entries)
    print(f"all required components present ({total / (1 << 20):.1f} MiB accounted)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
