"""Compile the QML fragment shaders to Qt's portable .qsb format.

usage: python scripts/build_shaders.py [--check]

Each ``qml/**/shaders/*.frag`` is compiled with PySide6's ``qsb`` for every
backend Qt Quick may pick (Direct3D 11, Metal, OpenGL / OpenGL ES) and written
beside it as ``<name>.frag.qsb``. The .qsb files are committed and shipped with
the qml/ folder, so the application never compiles shaders at run time.

``--check`` exits non-zero if a .qsb is missing or older than its source.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
QML = ROOT / "qml"


def _qsb() -> Path:
    import PySide6

    name = "qsb.exe" if sys.platform == "win32" else "qsb"
    bundled = Path(PySide6.__file__).resolve().parent / name
    if bundled.exists():
        return bundled
    found = shutil.which("pyside6-qsb") or shutil.which("qsb")
    if not found:
        raise SystemExit("qsb not found: install PySide6 (it ships qsb) or put qsb on PATH")
    return Path(found)


def sources() -> list[Path]:
    return sorted(QML.rglob("shaders/*.frag"))


def compiled(source: Path) -> Path:
    return source.with_name(source.name + ".qsb")


def build(source: Path) -> None:
    target = compiled(source)
    command = [
        str(_qsb()), "--qt6",
        "--glsl", "100 es,120,150",
        "--hlsl", "50",
        "--msl", "12",
        "-o", str(target),
        str(source),
    ]
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0:
        sys.stderr.write(result.stdout + result.stderr)
        raise SystemExit(f"qsb failed for {source.relative_to(ROOT)}")
    print(f"built {target.relative_to(ROOT)} ({target.stat().st_size} bytes)")


def stale(source: Path) -> bool:
    target = compiled(source)
    return not target.exists() or target.stat().st_mtime < source.stat().st_mtime


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="only report missing or stale .qsb files")
    args = parser.parse_args()
    if args.check:
        outdated = [source for source in sources() if stale(source)]
        for source in outdated:
            print(f"stale: {source.relative_to(ROOT)}")
        return 1 if outdated else 0
    for source in sources():
        build(source)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
