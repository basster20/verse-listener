"""Forensic size analysis of the published VSL 1.0.1 portable build.

Reads the extracted portable application (read-only), classifies every file,
writes the file inventory and component breakdown CSV files, and emits a JSON
summary used by the report and the charts.

    .venv/Scripts/python.exe scripts/v101_size_analysis.py <extracted-root> <zip>
"""

from __future__ import annotations

import csv
import hashlib
import json
import zipfile
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs"

ASR_MODEL = "ASR model (Nemotron 0.6B Q8_0)"
ASR_RUNTIME = "ASR runtime (NeMo-Speech.cpp)"
SEMANTIC = "Semantic retrieval"
BIBLE = "Bible corpora"
FONTS = "Fonts"
VISUALS = "Visual assets"
QT = "Qt framework"
PYDEPS = "Python dependencies"
PYRUNTIME = "Python runtime"
NDI = "NDI"
APP = "Application files"
OTHER = "Other dependencies"
DOCS = "Documentation"
NOTICES = "Licences and notices"

COMPONENTS = [ASR_MODEL, SEMANTIC, QT, ASR_RUNTIME, PYDEPS, NDI, BIBLE, PYRUNTIME,
              VISUALS, FONTS, APP, NOTICES, OTHER, DOCS]


def classify(rel: str) -> str:
    p = rel.replace("\\", "/")
    name = p.rsplit("/", 1)[-1].lower()
    if p.startswith("_internal/models/"):
        return ASR_MODEL
    if p.startswith("_internal/runtime/"):
        return ASR_RUNTIME
    if p.startswith("_internal/semantic/"):
        return SEMANTIC
    if p.startswith("_internal/assets/bible/"):
        return BIBLE
    if p.startswith("_internal/assets/fonts/"):
        return FONTS
    if p.startswith("_internal/assets/"):
        return VISUALS
    if p.startswith("_internal/resources/licenses/"):
        return NOTICES
    if p.startswith("_internal/qml/") or p.startswith("_internal/resources/"):
        return APP
    if p.startswith("_internal/NDIlib/"):
        return NDI
    if p.startswith("_internal/PySide6/"):
        rel_ps = p[len("_internal/PySide6/"):]
        if rel_ps.lower().endswith(".pyd") or name.startswith("pyside6"):
            return PYDEPS
        if rel_ps.startswith(("plugins/", "qml/", "translations/")):
            return QT
        if rel_ps.lower().startswith(("qt6", "qt5")):
            return QT
        if name in {"msvcp140.dll", "msvcp140_1.dll", "msvcp140_2.dll",
                    "vcruntime140.dll", "vcruntime140_1.dll"}:
            return OTHER
        return QT
    if p.startswith("_internal/shiboken6/"):
        return PYDEPS
    if p.startswith("_internal/onnxruntime/"):
        return PYDEPS
    if p.startswith("_internal/") and p.endswith(".dist-info/RECORD"):
        return PYDEPS
    if p.startswith("_internal/"):
        rel_i = p[len("_internal/"):]
        first = rel_i.split("/", 1)[0]
        if first in {"numpy", "numpy.libs", "scipy", "scipy.libs", "tokenizers",
                     "yaml", "_sounddevice_data", "onnxruntime"}:
            return PYDEPS
        if first.endswith(".dist-info") or first.endswith(".data"):
            return PYDEPS
        if rel_i.startswith(("python3", "base_library.zip")) or name.startswith(("libcrypto", "libssl")):
            return PYRUNTIME
        if name.endswith(".pyd"):
            return PYRUNTIME
        if name.startswith(("nemo_speech", "llama", "ggml", "mtmd")):
            return ASR_RUNTIME
        if name in {"msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll"}:
            return OTHER
        if first in {"fonts", "icon"}:
            return VISUALS
        return OTHER
    if name in {"vsl.exe"}:
        return APP
    if name.startswith("unins"):
        return "Installer support"
    if name.endswith((".md", ".txt")):
        return DOCS
    return APP


def role_for(component: str, name: str, ext: str) -> str:
    if component in {ASR_MODEL, SEMANTIC, BIBLE, FONTS, VISUALS}:
        return "resource"
    if component == QT:
        return "library" if ext in {".dll", ".pyd"} else "resource"
    if component == ASR_RUNTIME:
        return "executable" if ext == ".exe" else "library"
    if component in {PYDEPS, PYRUNTIME, NDI, OTHER}:
        return "library" if ext in {".dll", ".pyd", ".so"} else "data"
    if component == DOCS:
        return "documentation"
    if component == NOTICES:
        return "documentation"
    return "data"


def runtime_required(component: str, rel: str) -> bool:
    p = rel.lower()
    if component in {ASR_MODEL, SEMANTIC, BIBLE}:
        return True
    if component in {QT, PYDEPS, PYRUNTIME, NDI, ASR_RUNTIME}:
        return True
    if component == APP:
        return "resources/licenses" not in p and not p.endswith(".md")
    if component == NOTICES or component == DOCS:
        return False
    if component == OTHER:
        return True
    return True


def human(n: int) -> str:
    for unit, div in (("GB", 1 << 30), ("MB", 1 << 20), ("KB", 1 << 10)):
        if n >= div:
            return f"{n / div:.1f} {unit}"
    return f"{n} B"


def sha256(path: Path) -> str:
    d = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            d.update(block)
    return d.hexdigest()


def main() -> int:
    import sys

    root = Path(sys.argv[1]).resolve()
    zpath = Path(sys.argv[2]).resolve()
    base = root.name
    files = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        size = path.stat().st_size
        ext = ("." + rel.rsplit(".", 1)[-1].lower()) if "." in rel.rsplit("/", 1)[-1] else ""
        comp = classify(rel)
        files.append({
            "path": rel,
            "bytes": size,
            "human": human(size),
            "sha256": sha256(path),
            "component": comp,
            "ext": ext,
            "role": role_for(comp, rel.rsplit("/", 1)[-1], ext),
            "required": runtime_required(comp, rel),
        })

    total = sum(f["bytes"] for f in files)

    # ---------------------------------------------------------- inventory CSV
    with (OUT / "V1_0_1_APPLICATION_FILE_INVENTORY.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["relative_path", "bytes", "human_size", "sha256", "component",
                    "extension", "runtime_required", "role"])
        for f in files:
            w.writerow([f["path"], f["bytes"], f["human"], f["sha256"], f["component"],
                        f["ext"], "yes" if f["required"] else "no", f["role"]])

    # ------------------------------------------------------- aggregates
    agg = defaultdict(lambda: {"bytes": 0, "files": 0, "largest": []})
    for f in files:
        a = agg[f["component"]]
        a["bytes"] += f["bytes"]
        a["files"] += 1
        a["largest"].append((f["bytes"], f["path"]))
    for a in agg.values():
        a["largest"].sort(reverse=True)
        a["largest"] = a["largest"][:5]

    with (OUT / "V1_0_1_COMPONENT_SIZE_BREAKDOWN.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["component", "bytes", "megabytes_decimal", "gigabytes_decimal",
                    "megabytes_binary", "percent_of_extracted", "files",
                    "largest_files"])
        for comp in COMPONENTS:
            a = agg[comp]
            if not a["files"]:
                continue
            w.writerow([comp, a["bytes"], f"{a['bytes'] / 1e6:.2f}", f"{a['bytes'] / 1e9:.3f}",
                        f"{a['bytes'] / (1 << 20):.2f}", f"{100 * a['bytes'] / total:.2f}",
                        a["files"], "; ".join(p for _, p in a["largest"])])

    dirs = defaultdict(int)
    for f in files:
        parts = f["path"].split("/")
        for i in range(1, len(parts)):
            dirs["/".join(parts[:i])] += f["bytes"]

    # ---------------------------------------------------------- ZIP analysis
    zip_rows = {}
    with zipfile.ZipFile(zpath) as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            rel = info.filename.split("/", 1)[1] if "/" in info.filename else info.filename
            zip_rows[rel] = {"compressed": info.compress_size, "uncompressed": info.file_size}
    zip_comp = defaultdict(lambda: {"compressed": 0, "uncompressed": 0, "files": 0})
    missing = 0
    for f in files:
        z = zip_rows.get(f["path"])
        if not z:
            missing += 1
            continue
        c = zip_comp[f["component"]]
        c["compressed"] += z["compressed"]
        c["uncompressed"] += z["uncompressed"]
        c["files"] += 1
    zip_total_c = sum(v["compressed"] for v in zip_rows.values())
    zip_total_u = sum(v["uncompressed"] for v in zip_rows.values())

    summary = {
        "extracted": {"bytes": total, "files": len(files), "root": base},
        "zip": {"bytes": zpath.stat().st_size, "entries": len(zip_rows),
                "compressed_bytes": zip_total_c, "uncompressed_bytes": zip_total_u,
                "missing_from_zip": missing},
        "components": {c: {"bytes": agg[c]["bytes"], "files": agg[c]["files"],
                           "percent": 100 * agg[c]["bytes"] / total,
                           "largest": [{"path": p, "bytes": b} for b, p in agg[c]["largest"]],
                           "zip_compressed": zip_comp[c]["compressed"],
                           "zip_uncompressed": zip_comp[c]["uncompressed"]}
                       for c in COMPONENTS if agg[c]["files"]},
        "largest_files": [{"path": f["path"], "bytes": f["bytes"], "component": f["component"]}
                          for f in sorted(files, key=lambda x: -x["bytes"])[:40]],
        "largest_dirs": sorted(({"path": p, "bytes": b} for p, b in dirs.items()),
                               key=lambda x: -x["bytes"])[:25],
        "by_extension": {},
    }
    ext_agg = defaultdict(lambda: {"bytes": 0, "files": 0})
    for f in files:
        e = ext_agg[f["ext"]]
        e["bytes"] += f["bytes"]
        e["files"] += 1
    summary["by_extension"] = {k: v for k, v in sorted(ext_agg.items(), key=lambda kv: -kv[1]["bytes"])[:15]}
    (ROOT / "logs" / "v101_size_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps({"total": total, "files": len(files), "zip": summary["zip"],
                      "components": {k: v["bytes"] for k, v in summary["components"].items()}}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
