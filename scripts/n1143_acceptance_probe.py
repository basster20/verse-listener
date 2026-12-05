"""N-1.14.3 acceptance probe: real Windows desktop, not the offscreen platform.

Runs the same boot path as ``python -m vsl`` (``create_operator_view`` +
``AsrStartup``), then exercises the actual translation-import dialog object,
switching across every installed edition, and a genuine NDI receiver built on
NDIlib's receiver API (the same library path OBS uses).

Writes JSON to ``logs/n1143_acceptance.json``. The operator window is shown on
the desktop during the run; nothing is clicked or typed.

    .venv/Scripts/python.exe scripts/n1143_acceptance_probe.py
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

os.environ.pop("QT_QPA_PLATFORM", None)          # a real Windows window
os.environ.pop("QT_OPENGL", None)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from PySide6.QtCore import QCoreApplication, QMetaObject, QObject, QTimer, QUrl, Qt  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from vsl.application.app import AppController  # noqa: E402
from vsl.asr import nemo_asr  # noqa: E402
from vsl.main import create_operator_view  # noqa: E402
from vsl.retrieval import translations  # noqa: E402
from vsl.retrieval.corpus import available_translations, corpus  # noqa: E402

REPORT: dict = {"startedAt": time.strftime("%Y-%m-%dT%H:%M:%S"), "steps": []}


def step(name: str, **values) -> None:
    values = {"step": name, **values}
    REPORT["steps"].append(values)
    print(json.dumps(values), flush=True)


def pids() -> list[int]:
    import psutil

    found = []
    for proc in psutil.process_iter(["name"]):
        try:
            if str(proc.info.get("name") or "").lower().startswith("nemo-speech"):
                found.append(proc.pid)
        except Exception:  # noqa: BLE001
            continue
    return sorted(found)


def wait_until(predicate, timeout: float, interval: int = 25) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        QTest.qWait(interval)
        if predicate():
            return True
    return False


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(8 * 1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def semantic_fingerprint() -> dict:
    files = {
        "map": ROOT / "semantic/mappings/dual_embeddinggemma_map.json",
        "matrix": ROOT / "semantic/vectors/verses_mapsorted_f32.bin",
        "model": ROOT / "semantic/onnx_models/embeddinggemma/onnx/model_q4.onnx",
    }
    return {name: sha(path) for name, path in files.items() if path.is_file()}


def corpus_payload(key: str) -> dict:
    return json.loads((ROOT / "assets/bible" / f"{key}.json").read_text(encoding="utf-8"))


def write_variant(directory: Path, name: str, new_id: str, title: str) -> Path:
    payload = dict(corpus_payload("kjv"))
    payload.update({"id": new_id, "translation": new_id, "title": title,
                    "language": "English", "licence": "Public domain",
                    "source": "N-1.14.3 acceptance fixture"})
    path = directory / name
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


# ------------------------------------------------------------------ NDI receiver


def find_sources(timeout_ms: int = 8000) -> list:
    import NDIlib

    settings = NDIlib.FindCreate()
    settings.show_local_sources = True
    finder = NDIlib.find_create_v2(settings)
    try:
        NDIlib.find_wait_for_sources(finder, timeout_ms)
        return list(NDIlib.find_get_current_sources(finder))
    finally:
        NDIlib.find_destroy(finder)


class Receiver:
    """A real NDI receiver connected to the VSL source."""

    def __init__(self, source) -> None:
        import NDIlib

        self._ndi = NDIlib
        settings = NDIlib.RecvCreateV3()
        settings.source_to_connect_to = source
        settings.color_format = NDIlib.RECV_COLOR_FORMAT_BGRX_BGRA
        settings.bandwidth = NDIlib.RECV_BANDWIDTH_HIGHEST
        self.instance = NDIlib.recv_create_v3(settings)
        NDIlib.recv_connect(self.instance, source)
        self.frames = 0
        self.dropped = 0
        self.blank_frames = 0
        self.last_hash = ""
        self.last_mean = 0.0
        self.resolution = ""

    def capture(self, seconds: float) -> dict:
        import numpy as np

        ndi = self._ndi
        hashes: list[str] = []
        means: list[float] = []
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            frame_type, video, audio, metadata = ndi.recv_capture_v3(
                self.instance, 250, True, False, False
            )
            if frame_type == ndi.FRAME_TYPE_VIDEO:
                try:
                    buffer = np.frombuffer(video.data, dtype=np.uint8)
                    sample = buffer[::4096]
                    digest = hashlib.sha1(sample.tobytes()).hexdigest()
                    mean = float(sample.mean())
                    self.frames += 1
                    self.last_hash = digest
                    self.last_mean = mean
                    self.resolution = f"{video.xres}x{video.yres}"
                    hashes.append(digest)
                    means.append(mean)
                    if int(sample.max()) - int(sample.min()) < 8:
                        self.blank_frames += 1
                finally:
                    ndi.recv_free_video_v2(self.instance, video)
            elif frame_type == ndi.FRAME_TYPE_AUDIO and audio is not None:
                ndi.recv_free_audio_v3(self.instance, audio)
            elif frame_type == ndi.FRAME_TYPE_METADATA and metadata is not None:
                ndi.recv_free_metadata(self.instance, metadata)
            elif frame_type == ndi.FRAME_TYPE_ERROR:
                self.dropped += 1
            QCoreApplication.processEvents()
        return {
            "frames": len(hashes),
            "uniqueFrames": len(set(hashes)),
            "lastHash": self.last_hash,
            "meanByte": round(means[-1], 2) if means else None,
            "blankFrames": self.blank_frames,
            "resolution": self.resolution,
        }

    def connections(self) -> int:
        try:
            return int(self._ndi.recv_get_no_connections(self.instance))
        except Exception:  # noqa: BLE001
            return -1

    def close(self) -> None:
        try:
            self._ndi.recv_destroy(self.instance)
        except Exception:  # noqa: BLE001
            pass


# ------------------------------------------------------------------------- main


def main() -> int:
    app = QGuiApplication(sys.argv[:1])
    REPORT["platform"] = QGuiApplication.platformName()
    REPORT["screens"] = [
        {"name": s.name(), "w": s.geometry().width(), "h": s.geometry().height(),
         "dpr": s.devicePixelRatio()}
        for s in QGuiApplication.screens()
    ]
    REPORT["model"] = {"path": Path(nemo_asr.model_path()).name,
                       "bytes": os.path.getsize(nemo_asr.model_path()),
                       "ready": nemo_asr.model_ready(),
                       "rightContext": nemo_asr.RNNT_RIGHT_CONTEXT}
    report_path = ROOT / "logs/n1143_acceptance.json"
    data_dir = Path(tempfile.mkdtemp(prefix="vsl-n1143-accept-"))
    fixture_dir = Path(tempfile.mkdtemp(prefix="vsl-n1143-files-"))

    controller = AppController(ROOT, data_dir, open_outputs=False)
    startup = controller.startup
    view = create_operator_view(controller)
    overlay = view.rootObject().findChild(QObject, "startupOverlay")
    dialog = view.rootObject().findChild(QObject, "translationInstallDialog")
    REPORT["ui"] = {"viewVisible": view.isVisible(),
                    "overlayFound": overlay is not None,
                    "dialogFound": dialog is not None,
                    "dialogClass": dialog.metaObject().className() if dialog else ""}

    # ------------------------------------------------------------ startup
    t0 = time.perf_counter()
    transitions: list[dict] = []
    last = ""
    overlay_hidden_ms = -1
    startup.prepare()
    QTimer.singleShot(0, startup.start)

    def poll() -> None:
        nonlocal last, overlay_hidden_ms
        state = startup.state
        if state != last:
            last = state
            transitions.append({"state": state,
                                "ms": int((time.perf_counter() - t0) * 1000),
                                "detail": startup.detail})
        if startup.ready and overlay is not None and overlay_hidden_ms < 0:
            if float(overlay.property("opacity")) == 0.0:
                overlay_hidden_ms = int((time.perf_counter() - t0) * 1000)

    wait_until(lambda: startup.ready or startup.failed, 240)
    poll()
    fade_deadline = time.monotonic() + 5
    while overlay_hidden_ms < 0 and time.monotonic() < fade_deadline:
        QTest.qWait(25)
        poll()

    startup_pids = pids()
    step("startup", ready=startup.ready, state=startup.state, error=startup.error,
         timeline=startup.timeline, transitions=transitions,
         overlayHiddenMs=overlay_hidden_ms, nemoPids=startup_pids,
         windowVisible=view.isVisible())
    REPORT["startup"] = {"ready": startup.ready, "state": startup.state,
                         "timeline": startup.timeline, "transitions": transitions,
                         "overlayHiddenMs": overlay_hidden_ms, "pids": startup_pids}
    if not startup.ready:
        REPORT["failed"] = startup.error
        report_path.write_text(json.dumps(REPORT, indent=2), encoding="utf-8")
        return 1

    # ------------------------------------------------------------- listen
    before = pids()
    listen_started = time.perf_counter()
    accepted = controller.asr.startListening()
    listen_return_ms = int((time.perf_counter() - listen_started) * 1000)
    wait_until(lambda: controller.asr.phase in {"listening", "ready", "error"}, 10)
    listen_pids = pids()
    QTest.qWait(600)
    listen = {
        "accepted": accepted,
        "returnMs": listen_return_ms,
        "phase": controller.asr.phase,
        "status": controller.asr.statusText,
        "error": controller.asr.error,
        "level": round(float(controller.asr.level), 4),
        "speechActive": bool(controller.asr.speechActive),
        "vadKeys": sorted(controller.asr.vadSummary)[:8],
        "pidsBefore": before,
        "pidsAfter": listen_pids,
        "startupState": startup.state,
    }
    step("listen", **listen)
    REPORT["listen"] = listen
    controller.asr.stopListening()
    QTest.qWait(300)

    # ------------------------------------------------------ import dialog
    # The chooser itself is observed while it is open. Qt's native dialog does
    # not run the QML onAccepted handler for a programmatic accept(), so the
    # import is driven by emitting `accepted` with selectedFile set — the same
    # handler a human Open click runs. A mouse click is not synthesised.
    import_result: dict = {}
    if dialog is None:
        import_result["error"] = "translationInstallDialog not found"
    else:
        def observe_open(hold_ms: int = 1200) -> dict:
            seen = {"visible": False}

            def check() -> None:
                try:
                    seen["visible"] = seen["visible"] or bool(dialog.property("visible"))
                except RuntimeError:
                    pass

            def close_soon() -> None:
                check()
                try:
                    QMetaObject.invokeMethod(dialog, "close", Qt.ConnectionType.DirectConnection)
                except RuntimeError:
                    pass

            for delay in (150, 350, 700):
                QTimer.singleShot(delay, check)
            QTimer.singleShot(hold_ms, close_soon)
            invoked = bool(QMetaObject.invokeMethod(
                dialog, "open", Qt.ConnectionType.DirectConnection))
            wait_until(lambda: not bool(dialog.property("visible")), 20)
            check()
            return {"openInvoked": invoked, "appeared": seen["visible"],
                    "closed": not bool(dialog.property("visible")),
                    "title": dialog.property("title")}

        cancelled = observe_open()
        QTest.qWait(800)  # let the native chooser settle before reopening
        cancelled["aliveAfterCancel"] = True
        import_result["cancel"] = cancelled
        step("import-cancel", **cancelled)

        valid = write_variant(fixture_dir, "Bible import – één file.json",
                              "accimport", "Acceptance import")

        def install_through_dialog(path: Path, expect_id: str) -> dict:
            before_message = controller.message
            dialog.setProperty("selectedFile", QUrl.fromLocalFile(str(path)))
            emitted = bool(QMetaObject.invokeMethod(
                dialog, "accepted", Qt.ConnectionType.DirectConnection))

            def settled() -> bool:
                ids = {row["id"] for row in controller.workspace.bibleTranslationCatalog}
                if controller.translationImportBusy:
                    return False
                return expect_id in ids or controller.message != before_message

            wait_until(settled, 30)
            QTest.qWait(500)
            installed = expect_id in {
                row["id"] for row in controller.workspace.bibleTranslationCatalog}
            return {"chooserAppeared": appeared_holder["value"],
                    "signalEmitted": emitted, "installed": installed,
                    "message": controller.message,
                    "busy": bool(controller.translationImportBusy),
                    "dialogStillOpen": bool(dialog.property("visible"))}

        appeared_holder = {"value": False}
        QMetaObject.invokeMethod(dialog, "open", Qt.ConnectionType.DirectConnection)
        appeared_holder["value"] = wait_until(
            lambda: bool(dialog.property("visible")), 20)
        QTest.qWait(900)  # let the native chooser finish opening
        accepted_result = install_through_dialog(valid, "accimport")
        accepted_result["selectable"] = controller.setBibleTranslation("accimport")
        row = controller.workspace.bibleRowForReference("John 3:16")
        accepted_result["selectRow"] = bool(row)
        accepted_result["textStartsWith"] = (row or {}).get("text", "")[:24]
        accepted_result["catalogueWithoutRestart"] = "accimport" in {
            row["id"] for row in controller.workspace.bibleTranslationCatalog}
        import_result["accepted"] = accepted_result

        bad_json = fixture_dir / "corrupt file.json"
        bad_json.write_text("{ this is not json", encoding="utf-8")
        import_result["corrupt"] = install_through_dialog(bad_json, "unused-corrupt")
        empty = fixture_dir / "empty.json"
        empty.write_bytes(b"")
        import_result["empty"] = install_through_dialog(empty, "unused-empty")
        import_result["duplicate"] = install_through_dialog(valid, "accimport")
        if dialog.property("visible"):
            QMetaObject.invokeMethod(dialog, "close", Qt.ConnectionType.DirectConnection)
            QTest.qWait(300)
        import_result["dialogClosedAtEnd"] = not bool(dialog.property("visible"))
        import_result["aliveAfterAll"] = True
        REPORT["import"] = import_result
        step("import", **{k: v for k, v in import_result.items()
                          if k not in {"accepted", "cancel"}})
        step("import-accepted", **import_result.get("accepted", {}))

    # ------------------------------------------------- translation matrix
    fingerprint_before = semantic_fingerprint()
    refs = [("Genesis", 1, 1), ("Psalms", 23, 1), ("John", 3, 16), ("Revelation", 22, 21)]
    matrix: dict[str, dict] = {}
    installed = sorted(available_translations())
    for key in installed:
        controller.setBibleTranslation("kjv")
        switched = controller.setBibleTranslation(key)
        store = corpus(key)
        rows = {}
        for book, chapter, verse in refs:
            record = store.verse(book, chapter, verse)
            rows[f"{book} {chapter}:{verse}"] = record.text[:40] if record else None
        matrix[key] = {
            "switched": switched,
            "books": len(store.books),
            "chapters": sum(len(store.chapters(b)) for b in store.books),
            "rows": len(store.records),
            "refs": rows,
            "previewTranslation": controller.workspace.bibleTranslation,
            "previewText": (controller.workspace.bibleRowForReference("John 3:16") or {}).get("text", "")[:40],
            "esvMatt1721": "present" if corpus(key).verse("Matthew", 17, 21) else "absent",
        }
    # Repeat switching to prove it is stable and text actually changes.
    texts = {}
    for key in ("kjv", "yoruba", "igbo", "esv", "nasb", "niv", "nkjv", "nlt"):
        controller.setBibleTranslation(key)
        texts[key] = (controller.workspace.bibleRowForReference("John 3:16") or {}).get("text", "")
    matrix["_switchTexts"] = {k: v[:48] for k, v in texts.items()}
    matrix["_distinctTexts"] = len(set(texts.values()))
    # Absent verse stays absent while the selected edition remains selected.
    controller.setBibleTranslation("esv")
    matrix["_esvMissing"] = {
        "exact": corpus("esv").resolve_exact("Matthew", 17, 21),
        "nearest": (corpus("esv").resolve("Matthew", 17, 21) or None) and
                   corpus("esv").resolve("Matthew", 17, 21).reference,
        "selected": controller.workspace.bibleTranslation,
    }
    fingerprint_after = semantic_fingerprint()
    matrix["_semanticUnchanged"] = fingerprint_before == fingerprint_after
    matrix["_semanticFingerprint"] = fingerprint_before
    REPORT["translations"] = matrix
    step("translations", installed=installed, distinctTexts=matrix["_distinctTexts"],
         semanticUnchanged=matrix["_semanticUnchanged"],
         esvMissing=matrix["_esvMissing"])

    # ------------------------------------------------------------- NDI
    # NDI carries the presented canvas, so a verse is made live first; the
    # translation switch is what the receiver must see change.
    ndi_report: dict = {}
    try:
        live_row = controller.workspace.bibleRowForReference("John 3:16")
        ndi_report["presented"] = controller.presentManualRow(live_row) if live_row else False
        ndi_report["presentedReference"] = str(controller.presentation.reference)
        ndi_report["presentedText"] = str(controller.presentation.text)[:40]
        controller.output.activate("ndi")
        running = wait_until(lambda: controller.ndi.running, 10)
        ndi_report["senderRunning"] = running
        ndi_report["sourceName"] = controller.ndi.sourceName
        ndi_report["frameRateText"] = controller.ndi.frameRateText
        ndi_report["state"] = controller.ndi.state
        sources = find_sources()
        ndi_report["discovered"] = [source.ndi_name for source in sources]
        match = next((source for source in sources
                      if str(controller.ndi.sourceName).lower() in source.ndi_name.lower()), None)
        receiver = None
        if match is not None:
            receiver = Receiver(match)
            wait_until(lambda: receiver.connections() > 0, 10)
            ndi_report["connected"] = receiver.connections()
            per_translation: dict[str, dict] = {}
            for key in ("kjv", "yoruba", "igbo", "esv", "nasb", "niv", "nkjv", "nlt"):
                controller.setBibleTranslation(key)
                QTest.qWait(400)
                captured = receiver.capture(2.5)
                captured["senderFrames"] = controller.ndi.frames
                captured["liveReference"] = str(controller.presentation.reference)
                captured["liveText"] = str(controller.presentation.text)[:40]
                per_translation[key] = captured
            ndi_report["perTranslation"] = per_translation
            ndi_report["senderFrames"] = controller.ndi.frames
            ndi_report["senderFps"] = round(float(controller.ndi.fps), 2)
            ndi_report["senderDropped"] = controller.ndi.dropped
            ndi_report["senderResolution"] = controller.ndi.resolution
            ndi_report["receiverResolution"] = receiver.resolution
            ndi_report["receiverConnections"] = receiver.connections()
            hashes = {k: v.get("lastHash") for k, v in per_translation.items()}
            ndi_report["distinctFrameHashes"] = len({h for h in hashes.values() if h})
            ndi_report["blankFrames"] = sum(v.get("blankFrames", 0)
                                            for v in per_translation.values())
            receiver.close()
        else:
            ndi_report["error"] = "VSL source not discovered by the NDI finder"
        step("ndi", **{k: v for k, v in ndi_report.items() if k != "perTranslation"})
    except Exception as exc:  # noqa: BLE001 - recorded, not fatal
        ndi_report["error"] = f"{exc.__class__.__name__}: {exc}"
        step("ndi-error", error=ndi_report["error"])
    REPORT["ndi"] = ndi_report

    report_path.write_text(json.dumps(REPORT, indent=2), encoding="utf-8")
    print(f"report: {report_path}", flush=True)

    # ---------------------------------------------------------- shutdown
    shutdown: dict = {}
    controller.requestShutdown()
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline and pids():
        QTest.qWait(50)
    shutdown["nemoPidsAfterShutdown"] = pids()
    shutdown["steps"] = controller._shutdown.steps  # noqa: SLF001 - acceptance evidence
    REPORT["shutdown"] = shutdown
    report_path.write_text(json.dumps(REPORT, indent=2), encoding="utf-8")
    step("shutdown", **{k: v for k, v in shutdown.items() if k != "steps"})
    for step_row in shutdown["steps"]:
        print("  shutdown step:", json.dumps(step_row), flush=True)

    shutil.rmtree(fixture_dir, ignore_errors=True)
    REPORT["done"] = True
    report_path.write_text(json.dumps(REPORT, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    os._exit(code)
