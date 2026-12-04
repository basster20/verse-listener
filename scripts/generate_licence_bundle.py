"""Collect the licence texts of the bundled Python distributions.

The installer ships a CPython runtime plus the wheels PyInstaller collected.
Each wheel's own licence files are the authoritative texts, so this script
copies them out of the installed distributions instead of paraphrasing them.

For every distribution it:

* reads ``METADATA`` for the name, version and declared licence;
* copies every ``LICENSE*``, ``COPYING*``, ``NOTICE*`` and ``AUTHORS*`` file
  that the distribution installed, preserving the distribution name as the
  directory;
* records a row in ``INDEX.md`` so the installed bundle has an authoritative
  list, including distributions that ship no licence file (marked as such
  rather than silently omitted).

Run with the project virtual environment::

    ./.venv/Scripts/python.exe scripts/generate_licence_bundle.py
"""

from __future__ import annotations

import argparse
import importlib.metadata as metadata_api
import shutil
import sys
from email.parser import Parser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / "resources" / "licenses" / "python"

#: File name stems that carry licence text inside an installed distribution.
PATTERNS = ("LICENSE*", "LICENCE*", "COPYING*", "NOTICE*", "AUTHORS*")

#: Build-time only distributions: they are not part of the shipped payload.
EXCLUDED = {
    "pip", "setuptools", "pytest", "pluggy", "iniconfig", "pygments",
    "pyinstaller", "pyinstaller-hooks-contrib", "altgraph", "pefile",
    "pywin32-ctypes", "vsl", "vsl-native",
    # Excluded from the PyInstaller build by packaging/vsl.spec.
    "pyside6-pdf", "pyside6-webengine",
}

#: Distributions whose files are collected by PyInstaller into the bundle.
#: Anything else found here is reported, so the list cannot drift silently.
SHIPPED = {
    "pyside6", "pyside6-addons", "pyside6-essentials", "shiboken6",
    "numpy", "scipy", "psutil", "sounddevice", "cffi", "pycparser",
    "websockets", "ndi-python", "onnxruntime", "tokenizers",
    "huggingface-hub", "protobuf", "flatbuffers", "packaging", "colorama",
    "anyio", "h11", "httpcore2", "httpx2", "idna", "sniffio", "certifi",
    "filelock", "fsspec", "tqdm", "typing-extensions", "pyyaml", "hf-xet",
    "truststore", "brotli", "click", "fonttools", "yaml",
}


def metadata(dist_info: Path) -> dict[str, str]:
    path = dist_info / "METADATA"
    if not path.is_file():
        return {}
    message = Parser().parsestr(path.read_text(encoding="utf-8", errors="replace"))
    licence_files = message.get_all("License-File") or []
    return {
        "name": message.get("Name", dist_info.name.split("-")[0]),
        "version": message.get("Version", ""),
        "licence": (message.get("License-Expression")
                    or message.get("License")
                    or "").strip(),
        "classifier": "; ".join(item for item in (message.get_all("Classifier") or [])
                                if item.startswith("License")),
        "files": licence_files,
    }


def licence_files(dist_info: Path) -> list[Path]:
    """Every licence-like file the wheel installed, from its own RECORD."""

    try:
        distribution = metadata_api.Distribution.at(dist_info)
        recorded = list(distribution.files or [])
    except Exception:  # noqa: BLE001 - a broken RECORD must not stop the bundle
        recorded = []
    found: list[Path] = []
    for entry in recorded:
        name = entry.name
        if not any(name.upper().startswith(stem) for stem in
                   ("LICENSE", "LICENCE", "COPYING", "NOTICE", "AUTHORS")):
            continue
        candidate = Path(distribution.locate_file(entry)) if recorded else None
        if candidate is not None and candidate.is_file():
            found.append(candidate)
    if found:
        return sorted({item.resolve() for item in found})
    # Fallback: patterns beside the metadata and inside the package directory.
    sources: list[Path] = []
    for base in (dist_info, dist_info.parent / dist_info.name.split("-")[0]):
        if not base.is_dir():
            continue
        for pattern in PATTERNS:
            sources.extend(sorted(base.glob(pattern)))
    return sorted({item.resolve() for item in sources if item.is_file()})


def collect(site: Path, out: Path) -> tuple[list[dict], list[str], list[str]]:
    rows: list[dict] = []
    missing: list[str] = []
    unexpected: list[str] = []
    for dist_info in sorted(site.glob("*.dist-info")):
        info = metadata(dist_info)
        key = str(info.get("name") or dist_info.name.split("-")[0]).lower().replace("_", "-")
        if key in EXCLUDED:
            continue
        if key not in SHIPPED:
            unexpected.append(f"{info.get('name')} {info.get('version')}")
        sources = licence_files(dist_info)
        if not sources:
            missing.append(f"{info.get('name')} {info.get('version')}")
            rows.append({**info, "copied": 0, "target": ""})
            continue
        target = out / str(info.get("name") or key)
        target.mkdir(parents=True, exist_ok=True)
        copied = 0
        for source in sources:
            try:
                relative = source.relative_to(site)
                name = "__".join(relative.parts)
            except ValueError:
                name = source.name
            destination = target / name
            if destination.name.startswith(".."):
                continue
            shutil.copyfile(source, destination)
            copied += 1
        rows.append({**info, "copied": copied, "target": key})
    return rows, missing, unexpected


def write_index(out: Path, rows: list[dict], missing: list[str],
                unexpected: list[str]) -> None:
    lines = [
        "# Bundled Python licence bundle",
        "",
        "Generated by `scripts/generate_licence_bundle.py` from the installed",
        "distribution metadata of the build virtual environment. One directory per",
        "distribution holds the licence files that distribution itself installed.",
        "",
        "| Distribution | Version | Declared licence | Files copied |",
        "|---|---|---|---|",
    ]
    for row in sorted(rows, key=lambda item: str(item.get("name")).lower()):
        licence = " ".join(str(row.get("licence") or row.get("classifier")
                                 or "not declared").split()).replace("|", "/")
        if len(licence) > 120:
            licence = licence[:117] + "..."
        lines.append(f"| {row.get('name')} | {row.get('version')} | {licence} | {row.get('copied')} |")
    lines += [
        "",
        "## Distributions with no licence file in the wheel",
        "",
    ]
    if missing:
        lines += [f"- {item}" for item in missing]
        lines += ["", "Their declared licence is recorded above; the upstream project page",
                  "is the authoritative text for these distributions."]
    else:
        lines.append("None.")
    if unexpected:
        lines += ["", "## Distributions present but not on the shipped list", ""]
        lines += [f"- {item}" for item in unexpected]
        lines += ["", "Re-check `SHIPPED` in the generator if the bundle changes."]
    index = out / "INDEX.md"
    index.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {index}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--site-packages", default="")
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--clean", action="store_true",
                        help="remove previously generated distribution directories first")
    args = parser.parse_args(argv)
    site = Path(args.site_packages) if args.site_packages else Path(
        sys.prefix) / "Lib" / "site-packages"
    if not site.is_dir():
        print(f"site-packages not found: {site}", file=sys.stderr)
        return 2
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    if args.clean:
        for item in out.iterdir():
            if item.is_dir():
                shutil.rmtree(item)
    rows, missing, unexpected = collect(site, out)
    write_index(out, rows, missing, unexpected)
    print(f"{len(rows)} distributions, {len(missing)} without a licence file")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
