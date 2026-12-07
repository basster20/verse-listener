"""Launch LVX (internal package name: ``vsl``).

Examples::

    python -m vsl                      # operator window; output mode is selected in Outputs
    python -m vsl --no-outputs         # operator window only
    python -m vsl --screens            # print Qt's display enumeration
    python -m vsl --bench-latency 40   # measured latency matrix, then exit
    python -m vsl --bench-memory       # measured memory timeline, then exit
    python -m vsl --capture bench_out/captures
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
from pathlib import Path

#: Installed resources live beside the executable; a source checkout resolves
#: them from the project directory. Nothing depends on the working directory.
def _resource_root() -> Path:
    if getattr(sys, "frozen", False):
        # PyInstaller onedir keeps datas under ``_internal`` (sys._MEIPASS).
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    return Path(__file__).resolve().parents[2]


ROOT_DIR = _resource_root()


#: Product name. Qt derives the settings folder from it (``<base>/<org>/<app>``).
APP_NAME = "LVX"
#: Name of every build before the LVX rename; its settings folder is
#: copied once so operators keep their themes, outputs and preferences.
LEGACY_APP_NAME = "VSL"


def legacy_config_dir(config_dir: Path) -> Path | None:
    """The pre-rename settings folder that corresponds to ``config_dir``."""

    if config_dir.name != APP_NAME or config_dir.parent.name != APP_NAME:
        return None
    return config_dir.parent.parent / LEGACY_APP_NAME / LEGACY_APP_NAME


def migrate_legacy_config(config_dir: Path, legacy_dir: Path | None) -> bool:
    """Copy the old settings folder into ``config_dir`` once.

    Runs only when the new folder does not exist yet and the old one does. The
    old folder is left in place, so an older build installed beside this one
    keeps working. The copy goes to a temporary sibling and is renamed into
    place, so an interrupted copy is retried on the next launch instead of
    leaving a half-filled settings folder behind.
    """

    import shutil

    if legacy_dir is None or config_dir.exists() or not legacy_dir.is_dir():
        return False
    config_dir.parent.mkdir(parents=True, exist_ok=True)
    staging = config_dir.with_name(config_dir.name + ".migrating")
    shutil.rmtree(staging, ignore_errors=True)
    try:
        shutil.copytree(legacy_dir, staging)
        os.replace(staging, config_dir)
    except OSError as exc:
        shutil.rmtree(staging, ignore_errors=True)
        print(f"Could not copy settings from {legacy_dir}: {exc}", file=sys.stderr)
        return False
    return True


def _data_dir(override: str | None) -> Path:
    if override:
        return Path(override).expanduser()
    from PySide6.QtCore import QStandardPaths

    base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppConfigLocation)
    if not base:
        return ROOT_DIR / "data"
    config_dir = Path(base)
    if migrate_legacy_config(config_dir, legacy_config_dir(config_dir)):
        print(f"Settings copied from the previous {LEGACY_APP_NAME} folder to {config_dir}")
    return config_dir


def _register_fonts(assets_dir: Path) -> str:
    """Register bundled fonts and return the family to use for UI chrome."""

    from PySide6.QtGui import QFont, QFontDatabase

    families: list[str] = []
    font_dir = assets_dir / "fonts"
    if font_dir.exists():
        for path in sorted(font_dir.glob("*.ttf")):
            font_id = QFontDatabase.addApplicationFont(str(path))
            if font_id >= 0:
                families.extend(QFontDatabase.applicationFontFamilies(font_id))
    from .application.design import resolve_ui_family

    family = resolve_ui_family()
    application_font = QFont(family, 10)
    from PySide6.QtGui import QGuiApplication

    QGuiApplication.setFont(application_font)
    return family


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="vsl", description="LVX Scripture presentation")
    parser.add_argument("--fullscreen", action="store_true", help="open output windows full-screen")
    parser.add_argument("--no-outputs", action="store_true", help="do not open output windows at startup")
    parser.add_argument("--data-dir", default=None, help="where user themes are stored")
    parser.add_argument("--screens", action="store_true", help="print the display list and exit")
    parser.add_argument("--software", action="store_true", help="force Qt Quick's software renderer")
    parser.add_argument("--debug-hud", action="store_true", help="show revision/frame HUD in output windows")
    parser.add_argument("--bench-latency", nargs="?", type=int, const=30, metavar="TRIALS")
    parser.add_argument("--bench-memory", action="store_true")
    parser.add_argument("--bench-retrieval", nargs="?", type=int, const=5, metavar="TRIALS",
                        help="measure each retrieval path and exit")
    parser.add_argument("--corpus-align", metavar="PATH",
                        help="compare the bundled corpus with the semantic matrix and exit")
    parser.add_argument("--capture", metavar="DIR", help="capture operator/output screenshots and exit")
    parser.add_argument(
        "--fidelity",
        metavar="DIR",
        help="capture the reference-size shell, measure fidelity and exit non-zero on drift",
    )
    parser.add_argument("--audit", metavar="DIR", help="run the interactive UI walkthrough and exit")
    parser.add_argument("--audit-deep", metavar="DIR", help="run the full interactive and layout audit and exit")
    parser.add_argument("--ndi-verify", metavar="DIR", help="verify real NDI transmission and exit")
    parser.add_argument("--persist-audit", metavar="DIR", help="run one persistence phase and exit")
    parser.add_argument("--persist-phase", choices=("create", "verify"), default="create")
    parser.add_argument("--reliability", metavar="DIR", help="run the output reliability audit and exit")
    parser.add_argument("--out", default="bench_out", help="benchmark output directory")
    return parser


def create_application(software: bool = False):
    if software:
        os.environ.setdefault("QT_QUICK_BACKEND", "software")

    from PySide6.QtCore import QCoreApplication, Qt
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQuickControls2 import QQuickStyle

    # Before numpy, scipy and the app are imported: PySide6's import hook would
    # otherwise keep ~38 MB of their source text in linecache.
    from .services.memory import quiet_pyside_import_hook

    quiet_pyside_import_hook()
    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_UseHighDpiPixmaps, True)
    QQuickStyle.setStyle("Basic")
    from . import __version__

    application = QGuiApplication(sys.argv[:1])
    application.setApplicationName(APP_NAME)
    application.setApplicationDisplayName(APP_NAME)
    application.setApplicationVersion(__version__)
    application.setOrganizationName(APP_NAME)
    application.setOrganizationDomain("vsl.local")
    # Title bar and taskbar use the LVX mark even when run from source
    # (a frozen build also carries it as the executable's own icon).
    icon_path = ROOT_DIR / "assets" / "icon" / "lvx.ico"
    if icon_path.is_file():
        from PySide6.QtGui import QIcon

        application.setWindowIcon(QIcon(str(icon_path)))
    return application


def create_operator_view(controller):
    from PySide6.QtCore import QEvent, QUrl
    from PySide6.QtQuick import QQuickView

    class _OperatorView(QQuickView):
        """Closing the operator window also shuts every output down."""

        def event(self, event):
            if event.type() == QEvent.Type.Close:
                # The broadcast canvas host is a second visible top-level window,
                # so Qt will not emit lastWindowClosed when this one closes.
                # Shut the instance down explicitly and quit when it is done.
                controller.requestShutdown()
            return super().event(event)

    view = _OperatorView()
    view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    view.setTitle(APP_NAME)
    context = view.rootContext()
    context.setContextProperty("App", controller)
    context.setContextProperty("Design", controller.design)
    view.setSource(QUrl.fromLocalFile(str(controller.qml_dir / "Main.qml")))
    if view.status() == QQuickView.Status.Error:
        for error in view.errors():
            print(f"QML error: {error.toString()}", file=sys.stderr)
        raise SystemExit(2)
    view.frameSwapped.connect(controller.startupScreen.markFirstFrame)
    view.resize(1720, 1000)
    view.show()
    return view


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.corpus_align:
        # Headless: the alignment report reads files only, so no Qt app is built.
        from .retrieval.alignment import main as align_main

        return align_main(["--out", args.corpus_align])

    if args.software:
        os.environ.setdefault("QT_QUICK_BACKEND", "software")
    if args.bench_memory:
        import tracemalloc

        tracemalloc.start()

    application = create_application(args.software)

    if args.screens:
        from .displays.screens import enumerate_screens

        for screen in enumerate_screens():
            print(screen.label, f"dpr={screen.device_pixel_ratio}", f"logical={screen.logical_width}×{screen.logical_height}")
        return 0

    family = _register_fonts(ROOT_DIR / "assets")
    import PySide6
    from PySide6.QtCore import qVersion

    print(f"{APP_NAME} · Qt {qVersion()} · PySide6 {PySide6.__version__} · UI font {family}")

    from .application.app import AppController

    data_dir = _data_dir(args.data_dir)
    if (args.audit or args.audit_deep) and not args.data_dir:
        # An audit mutates themes/outputs as part of its checks. Give every run
        # a clean store so a previous audit cannot change which cards, colours
        # or shadow states the next run sees, and never touch operator data.
        data_dir = Path(tempfile.mkdtemp(prefix="vsl-audit-data-"))

    controller = AppController(
        ROOT_DIR,
        data_dir,
        open_outputs=not args.no_outputs
        and not (
            args.capture
            or args.fidelity
            or args.bench_latency
            or args.bench_memory
            or args.bench_retrieval
            or args.persist_audit
            or args.reliability
        ),
    )
    application.aboutToQuit.connect(controller.on_about_to_quit)
    if args.debug_hud:
        controller.ui.toggleDebugHud()
    if args.fullscreen:
        # Legacy flag: full-screen VSL direct output on the operator's display.
        controller.output.setFullscreen(True)
        controller.output.activate("direct")

    # Benchmarks, audits and screenshot runs need the workspace itself and must
    # not spawn a model server. A normal launch loads the model before the
    # workspace becomes usable.
    interactive = not any((
        args.audit, args.audit_deep, args.ndi_verify, args.capture,
        args.fidelity, args.persist_audit, args.reliability,
        args.bench_latency, args.bench_memory, args.bench_retrieval,
    ))
    if interactive:
        controller.startup.prepare()

    operator = create_operator_view(controller)

    if interactive:
        from PySide6.QtCore import QTimer

        QTimer.singleShot(0, controller.startup.start)

    if args.audit:
        from .bench.audit_ui import run_audit

        return run_audit(application, controller, operator, Path(args.audit))
    if args.audit_deep:
        from .bench.audit_deep import run_interactive_audit

        return run_interactive_audit(application, controller, operator, Path(args.audit_deep))
    if args.ndi_verify:
        from .bench.ndi_verify import run_ndi_verify

        return run_ndi_verify(application, controller, operator, Path(args.ndi_verify))
    if args.persist_audit:
        from .bench.persist import run_persist_audit

        return run_persist_audit(application, controller, operator, Path(args.persist_audit), args.persist_phase)
    if args.reliability:
        from .bench.reliability import run_reliability

        return run_reliability(application, controller, operator, Path(args.reliability))
    if args.fidelity:
        from .bench.fidelity import run_fidelity

        return run_fidelity(application, controller, operator, Path(args.fidelity))
    if args.capture:
        from .bench.capture import run_capture

        return run_capture(application, controller, operator, Path(args.capture))
    if args.bench_latency:
        from .bench.latency import run_latency_bench

        return run_latency_bench(application, controller, operator, trials=args.bench_latency, out_dir=Path(args.out))
    if args.bench_memory:
        from .bench.memory import run_memory_bench

        return run_memory_bench(application, controller, operator, out_dir=Path(args.out))
    if args.bench_retrieval:
        from .bench.retrieval_perf import run_retrieval_bench

        return run_retrieval_bench(Path(args.out), trials=args.bench_retrieval)

    return application.exec()


if __name__ == "__main__":
    raise SystemExit(main())
