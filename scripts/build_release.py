"""Build the complete Windows x64 VSL bundle and its manifest.

Runs PyInstaller with ``packaging/vsl.spec``, then verifies every required
payload component and writes ``dist/VSL/bundle-manifest.json``.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-clean", action="store_true")
    parser.add_argument("--public", action="store_true",
                        help="stage only the allowlisted Bible corpora (public release)")
    args = parser.parse_args(argv)
    if sys.version_info[:2] != (3, 13):
        print(f"release builds require Python 3.13, got {sys.version.split()[0]}", file=sys.stderr)
        return 2
    dist = ROOT / "dist"
    build = ROOT / "build"
    if not args.skip_clean:
        for path in (dist / "VSL", build / "vsl"):
            if path.exists():
                shutil.rmtree(path)
    environment = dict(os.environ)
    if args.public:
        staged = build / "public" / "assets"
        staging = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "stage_public_assets.py"),
             "--out", str(staged),
             "--report", str(build / "public" / "allowlist-report.json")],
            check=False, cwd=ROOT,
        )
        if staging.returncode != 0:
            print("public asset staging failed; bundle not built", file=sys.stderr)
            return staging.returncode
        environment["VSL_ASSETS_DIR"] = str(staged)
    command = [
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
        "--distpath", str(dist), "--workpath", str(build),
        str(ROOT / "packaging" / "vsl.spec"),
    ]
    print(" ".join(command))
    subprocess.run(command, check=True, cwd=ROOT, env=environment)
    manifest = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "make_bundle_manifest.py"),
         "--dist", str(dist / "VSL")],
        check=False, cwd=ROOT,
    )
    size = sum(item.stat().st_size for item in (dist / "VSL").rglob("*") if item.is_file())
    print(f"bundle: {dist / 'VSL'} ({size / (1 << 20):.1f} MiB)")
    return manifest.returncode


if __name__ == "__main__":
    raise SystemExit(main())
