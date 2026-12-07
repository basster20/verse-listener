"""Build the portable LVX package from the verified release bundle.

The portable ZIP must contain exactly the same build as the installer, so this
script copies ``dist/LVX`` unchanged and adds the two files a portable user
needs: a short README and the checksum of the archive. It refuses to run when a
required bundle component is missing, so a portable package cannot be produced
from an incomplete build.

Run after ``scripts/build_release.py`` and ``scripts/make_bundle_manifest.py``::

    ./.venv/Scripts/python.exe scripts/make_portable.py
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

README = """LVX {version} - portable package
=================================

This folder is a complete, self-contained LVX installation. It does not need
Python, Git, a development environment or any separately installed runtime.

To run it
---------
1. Extract the whole archive to a folder you can write to. A path containing
   spaces is fine. Do not run LVX from inside the ZIP.
2. Double-click LVX.exe.
3. The first launch loads the bundled Nemotron speech model from
   models\\nvidia\\nemotron-speech-streaming-en-0.6b\\. Nothing is downloaded.

User settings and themes are stored per user in
%LOCALAPPDATA%\\LVX\\LVX and are not written next to LVX.exe. Moving or
deleting this folder does not delete them.

Uninstalling
------------
Delete the folder. Settings remain in %LOCALAPPDATA%\\LVX\\LVX unless you
delete that too.

Model and Bible data
--------------------
The Nemotron Streaming English 0.6B model (Q8_0) and the Bible corpora are
part of this package and are versioned and checksummed separately from the
application. Do not replace them with builds from another LVX version.

Notices
-------
See THIRD_PARTY_NOTICES.md, LICENSE_STATUS.md and resources\\licenses\\.
NDI is a registered trademark of Vizrt NDI AB.

Version: {version}
Build:   {build}
"""


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dist", default=str(ROOT / "dist" / "LVX"))
    parser.add_argument("--out", default=str(ROOT / "dist"))
    parser.add_argument("--version", default="2.0.0")
    parser.add_argument("--build", default="")
    args = parser.parse_args(argv)
    dist = Path(args.dist)
    if not dist.is_dir():
        print(f"bundle missing: {dist}", file=sys.stderr)
        return 2
    manifest_path = dist / "bundle-manifest.json"
    if not manifest_path.is_file():
        print("bundle manifest missing; run make_bundle_manifest.py first", file=sys.stderr)
        return 2
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("missingRequired"):
        print("refusing to package an incomplete bundle: "
              + ", ".join(manifest["missingRequired"]), file=sys.stderr)
        return 1
    if manifest.get("semanticPack") != "present":
        print("WARNING: semantic pack absent; retrieval is lexical only", file=sys.stderr)

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    name = f"LVX-Portable-{args.version}-x64"
    archive = out_dir / f"{name}.zip"
    if archive.exists():
        archive.unlink()
    readme_text = README.format(version=args.version,
                                build=args.build or manifest.get("version", ""))
    root_prefix = f"{name}/"
    files = sorted(item for item in dist.rglob("*") if item.is_file())
    total = sum(item.stat().st_size for item in files)
    print(f"packaging {len(files)} files ({total / (1 << 20):.1f} MiB) into {archive.name}")
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED,
                         compresslevel=6, allowZip64=True) as bundle:
        # The portable README belongs to the archive only; it is never written
        # into the shared bundle that the installer also packages.
        bundle.writestr(root_prefix + "PORTABLE-README.txt", readme_text)
        for index, item in enumerate(files, start=1):
            bundle.write(item, root_prefix + item.relative_to(dist).as_posix())
            if index % 500 == 0:
                print(f"  {index}/{len(files)}")
    digest = sha256(archive)
    checksum = archive.with_suffix(".zip.sha256")
    checksum.write_text(f"{digest}  {archive.name}\n", encoding="ascii")
    size = archive.stat().st_size
    print(f"portable: {archive} ({size / (1 << 20):.1f} MiB)")
    print(f"sha256:   {digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
