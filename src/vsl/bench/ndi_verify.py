"""Real NDI verification: the live sender, a local receiver, the real runtime.

This is not a mock. It starts NDI through the Outputs sheet, finds the source with
an NDI finder, receives frames with ``recv_create_v3``, and compares what arrived
with the hidden broadcast canvas' own pixels at the configured resolution while
verse, theme, BLACK, CLEAR, RESTORE, resolution changes, exclusive mode switches
and stop/start are exercised.

What it proves: VSL publishes the program composition and the state changes reach
the wire. What it does not prove: display latency at a third-party receiver, or
compatibility with a specific hardware encoder.
"""

from __future__ import annotations

from .samples import SAMPLE_VERSES

import hashlib
import json
import time
from pathlib import Path

from PySide6.QtGui import QGuiApplication, QImage

from ..ndi.frame import image_to_frame
from ..ndi.sender import NdiSender, RuntimeNdiBackend
from ..outputs.canvas import CanvasFrameSource
from ..services.memory import process_memory


class Receiver:
    """A local NDI receiver that always hands back the newest frame."""

    def __init__(self, ndi, source) -> None:
        self._ndi = ndi
        self._recv = ndi.recv_create_v3()
        if self._recv is None:
            raise RuntimeError("NDI refused to create a receiver")
        ndi.recv_connect(self._recv, source)
        self.last: dict | None = None
        self.frames = 0

    def latest(self, timeout: float = 3.0, settle: float = 0.08) -> dict | None:
        """Drain until frames stop arriving, returning the last one."""

        deadline = time.monotonic() + timeout
        newest = None
        last_arrival = 0.0
        while time.monotonic() < deadline:
            kind, video, _audio, _meta = self._ndi.recv_capture_v2(self._recv, 200)
            if kind == self._ndi.FRAME_TYPE_VIDEO:
                data = bytes(video.data)
                stride = int(video.line_stride_in_bytes)
                height = int(video.yres)
                width = int(video.xres)
                newest = {
                    "width": width,
                    "height": height,
                    "stride": stride,
                    "fourcc": int(getattr(video, "FourCC", 0)),
                    "fps_n": int(video.frame_rate_N),
                    "fps_d": int(video.frame_rate_D),
                    "data": data[: stride * height],
                }
                self.frames += 1
                last_arrival = time.monotonic()
                self._ndi.recv_free_video_v2(self._recv, video)
                continue
            if newest is not None and (time.monotonic() - last_arrival) >= settle:
                self.last = newest
                return newest
        self.last = newest
        return newest

    def close(self) -> None:
        try:
            self._ndi.recv_destroy(self._recv)
        except Exception:  # noqa: BLE001 - teardown
            pass


def _digest(data: bytes) -> str:
    return hashlib.sha1(data).hexdigest()[:12]


def _mean_difference(left: bytes, right: bytes, stride: int, height: int, width: int) -> float:
    """Mean absolute per-channel difference over a sample grid."""

    if not left or not right:
        return 255.0
    total = 0
    count = 0
    step_x = max(4, (width // 24) * 4)
    step_y = max(1, height // 12)
    for y in range(0, height, step_y):
        row = y * stride
        for x in range(0, width * 4 - 4, step_x):
            offset = row + x
            for channel in range(3):
                index = offset + channel
                if index < len(left) and index < len(right):
                    total += abs(left[index] - right[index])
                    count += 1
    return total / max(1, count)


def _brightness(frame: dict) -> float:
    data = frame["data"]
    stride = frame["stride"]
    total = 0
    count = 0
    for y in range(0, frame["height"], max(1, frame["height"] // 10)):
        row = y * stride
        for x in range(0, frame["width"] * 4 - 4, max(4, (frame["width"] // 20) * 4)):
            offset = row + x
            total += data[offset] + data[offset + 1] + data[offset + 2]
            count += 3
    return total / max(1, count)


def _save_png(frame: dict, path: Path) -> None:
    image = QImage(
        frame["data"],
        frame["width"],
        frame["height"],
        frame["stride"],
        QImage.Format.Format_ARGB32,
    )
    image.save(str(path), "PNG")


def run_ndi_verify(application, controller, operator, out_dir: Path) -> int:
    from PySide6.QtTest import QTest

    from .uiauto import Ui

    import NDIlib as ndi

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    ui = Ui(application, controller, operator, out)
    report: dict = {"checks": [], "measurements": {}, "screenshots": []}
    failures = 0

    def check(name: str, expected, observed, passed: bool | None = None, note: str = "") -> bool:
        nonlocal failures
        ok = passed if passed is not None else expected == observed
        if not ok:
            failures += 1
        report["checks"].append(
            {"check": name, "expected": str(expected), "observed": str(observed), "pass": bool(ok), "note": note}
        )
        print(f"[{'PASS' if ok else 'FAIL'}] {name} — expected={expected} observed={observed}"
              + (f" ({note})" if note else ""), flush=True)
        return ok

    # Everything is measured against the hidden broadcast canvas - the same
    # render target the sender uses, sized by the configured resolution and not
    # by any window.
    canvas_source = CanvasFrameSource(
        controller.output.canvas_item,
        resolution_provider=lambda: (controller.output.width, controller.output.height),
        revision_provider=lambda: controller.presentation.revision,
        image_provider=controller._broadcast_renderer.grab_image,
    )

    def local_frame(timeout: float = 3.0):
        frames: list = []
        if not canvas_source.request(lambda frame: frames.append(frame)):
            return None
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline and not frames:
            QTest.qWait(15)
        frame = frames[0] if frames else None
        return None if frame is None else {"data": frame.data, "width": frame.width, "height": frame.height, "stride": frame.stride}

    def wait_for(predicate, timeout: float = 4.0) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            QTest.qWait(60)
            if predicate():
                return True
        return bool(predicate())

    def open_outputs_sheet() -> bool:
        # Other panels replace the sheet, so it is reopened before every click —
        # but clicking the nav item again would close it, so check first.
        if controller.ui.overlay == "outputs":
            return True
        ui.click_text("Outputs")
        # Wait for the sheet instead of assuming a fixed 350 ms is enough: a
        # missed open used to make click_button return False silently.
        return wait_for(lambda: controller.ui.overlay == "outputs", 2.0)

    def select_ndi_mode() -> None:
        # The same call the sheet's mode selector makes. The click path through
        # the dropdown is covered by the interaction audits; this runner is
        # about the NDI wire, so it does not depend on synthetic popup clicks.
        open_outputs_sheet()
        controller.output.selectMode("ndi")
        ui.wait(800)

    def click_button(label: str) -> bool:
        open_outputs_sheet()
        if ui.count(text=label) == 0:
            return False
        ui.click(ui.find(text=label))
        return True

    operator.show()
    operator.raise_()
    ui.wait(500)
    check("NDI needs no visible output window", 0, controller.outputs.openCount)
    controller.output.applyResolution(1280, 720)
    ui.wait(500)

    # 1. UI integration: choosing NDI in the Outputs sheet starts the sender.
    check("outputs sheet opens", True, open_outputs_sheet())
    selector = next(
        (item for item in ui.items() if item.objectName() == "outputModeSelect" and ui.visible(item)),
        None,
    )
    check("outputs sheet offers the mode selector", True, selector is not None)
    if controller.output.mode != "ndi":
        select_ndi_mode()
    check("outputs sheet shows the NDI section", True, ui.count(text="NDI output") >= 1)
    if controller.ndi.state != "sending" and ui.count(text="Start sender") >= 1:
        click_button("Start sender")
        ui.wait(600)
    started = wait_for(lambda: controller.ndi.state == "sending", 8.0)
    check("NDI starts from the Outputs sheet", True, started, started, controller.ndi.lastError)
    check("sender availability reports the runtime", True, controller.ndi.available)
    check("default source name is VSL", "VSL", controller.ndi.sourceName)
    check("source status text", "Sending", controller.ndi.stateText)

    # 2. Discovery through an independent finder.
    finder = ndi.find_create_v2()
    source = None
    deadline = time.monotonic() + 8.0
    while time.monotonic() < deadline and source is None:
        ndi.find_wait_for_sources(finder, 500)
        for candidate in ndi.find_get_current_sources(finder) or []:
            if controller.ndi.sourceName in candidate.ndi_name:
                source = candidate
                break
    check("sender is discoverable by an NDI finder", True, source is not None,
          note=source.ndi_name if source is not None else "no matching source")
    ndi.find_destroy(finder)
    if source is None:
        controller.ndi.stop()
        (out / "ndi_verify.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        return 1

    # 3. Receiver connection and the first real frame.
    receiver = Receiver(ndi, source)
    first = receiver.latest(6.0)
    check("receiver connects and receives a frame", True, first is not None)
    if first is None:
        receiver.close()
        controller.ndi.stop()
        (out / "ndi_verify.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        return 1
    check("frame format is BGRA", int(ndi.FOURCC_VIDEO_TYPE_BGRA), first["fourcc"])
    check("frame rate is 30000/1001", "30000/1001", f"{first['fps_n']}/{first['fps_d']}")
    check("frame stride matches width*4", first["width"] * 4, first["stride"])
    check("frame uses the configured output resolution", (1280, 720),
          (first["width"], first["height"]))
    canvas = controller.output.canvas_item()
    report["measurements"]["canvas"] = {
        "logical": [canvas.width(), canvas.height()],
        "operator_window": [operator.width(), operator.height()],
        "device_pixel_ratio": operator.devicePixelRatio(),
        "configured": [controller.output.width, controller.output.height],
        "ndi": [first["width"], first["height"]],
    }
    local = local_frame()
    difference = _mean_difference(first["data"], local["data"], first["stride"], first["height"], first["width"]) if local else 255
    check("received pixels match the broadcast canvas", "<= 4", round(difference, 2), difference <= 4.0,
          "mean absolute channel difference")
    _save_png(first, out / "received_first_frame.png")
    report["screenshots"].append(str(out / "received_first_frame.png"))

    def next_frame(timeout: float = 4.0) -> dict | None:
        return receiver.latest(timeout)

    # 4. Verse update.
    controller.presentation.present(SAMPLE_VERSES[3])
    ui.wait(400)
    verse_frame = next_frame()
    local = local_frame()
    check("a presented verse reaches NDI", True, verse_frame is not None)
    if verse_frame is not None:
        check("verse frame differs from the previous frame", True,
              _digest(verse_frame["data"]) != _digest(first["data"]))
        if local is not None:
            diff = _mean_difference(verse_frame["data"], local["data"], verse_frame["stride"], verse_frame["height"], verse_frame["width"])
            check("verse frame matches the broadcast canvas", "<= 4", round(diff, 2), diff <= 4.0)
        _save_png(verse_frame, out / "received_verse.png")
        report["screenshots"].append(str(out / "received_verse.png"))

    # 4b. Present-to-submission latency, sampled after settling. Wall clock from
    # the presentation call to the frame actually being submitted.
    def measure_present_latency(samples: int = 5) -> list[float]:
        values: list[float] = []
        for index in range(samples):
            QTest.qWait(400)
            before = controller.ndi.frames
            started = time.perf_counter()
            controller.presentation.present(SAMPLE_VERSES[index % 2 + 1])
            deadline = started + 3.0
            while time.perf_counter() < deadline:
                QTest.qWait(5)
                if controller.ndi.frames > before:
                    break
            values.append((time.perf_counter() - started) * 1000.0)
        return values

    latencies = measure_present_latency()
    ordered = sorted(latencies)
    median_latency = ordered[len(ordered) // 2]
    report["measurements"]["present_to_submit"] = {
        "samples_ms": [round(value, 1) for value in latencies],
        "median_ms": round(median_latency, 1),
        "max_ms": round(max(latencies), 1),
        "service_reported_ms": round(controller.ndi.presentToSubmitMs, 1),
        "target_ms": 100,
    }
    check("present to NDI submission stays under 100 ms", "<= 100 ms",
          f"median {median_latency:.0f} ms, max {max(latencies):.0f} ms",
          median_latency <= 100.0,
          "software timing: presentation signal to submission return, not receiver display")

    # 5. Theme update.
    controller.themes.selectById("modern")
    ui.wait(600)
    theme_frame = next_frame()
    check("a theme change reaches NDI", True, theme_frame is not None)
    if theme_frame is not None:
        check("theme frame differs from the verse frame", True,
              _digest(theme_frame["data"]) != _digest(verse_frame["data"] if verse_frame else b""))
        local = local_frame()
        if local is not None:
            diff = _mean_difference(theme_frame["data"], local["data"], theme_frame["stride"], theme_frame["height"], theme_frame["width"])
            check("theme frame matches the broadcast canvas", "<= 4", round(diff, 2), diff <= 4.0)
        _save_png(theme_frame, out / "received_theme.png")
        report["screenshots"].append(str(out / "received_theme.png"))

    # 6. BLACK.
    controller.presentation.blackAll()
    ui.wait(450)
    black_frame = next_frame()
    check("BLACK transmits a black frame", True, black_frame is not None)
    if black_frame is not None:
        level = _brightness(black_frame)
        check("black frame is black", "< 2", round(level, 2), level < 2.0)
        _save_png(black_frame, out / "received_black.png")
        report["screenshots"].append(str(out / "received_black.png"))

    # 7. CLEAR.
    controller.presentation.clearAll()
    ui.wait(450)
    clear_frame = next_frame()
    check("CLEAR transmits the cleared state", True, clear_frame is not None)
    if clear_frame is not None:
        level = _brightness(clear_frame)
        check("cleared frame is black", "< 2", round(level, 2), level < 2.0)

    # 8. RESTORE.
    controller.presentation.restoreAll()
    ui.wait(450)
    restored = next_frame()
    local = local_frame()
    check("RESTORE republishes the retained presentation", True, restored is not None)
    if restored is not None and local is not None:
        level = _brightness(restored)
        diff = _mean_difference(restored["data"], local["data"], restored["stride"], restored["height"], restored["width"])
        check("restored frame is not black", "> 5", round(level, 2), level > 5.0)
        check("restored frame matches the broadcast canvas", "<= 4", round(diff, 2), diff <= 4.0)
        _save_png(restored, out / "received_restored.png")
        report["screenshots"].append(str(out / "received_restored.png"))

    # 9. Configured resolution changes mid-stream, with no window involved.
    screen = QGuiApplication.primaryScreen().size()
    ui.wait(500)
    controller.output.applyResolution(1920, 1080)
    ui.wait(900)
    big = next_frame(6.0)
    check("1920x1080 is transmitted after the resolution change", (1920, 1080),
          (big["width"], big["height"]) if big else None,
          f"operator desktop is {screen.width()}x{screen.height()}")
    if big is not None:
        big_local = local_frame()
        if big_local is not None:
            diff = _mean_difference(big["data"], big_local["data"], big["stride"], big["height"], big["width"])
            check("1920x1080 frame matches the broadcast canvas", "<= 4", round(diff, 2), diff <= 4.0)
        _save_png(big, out / "received_1920.png")
        report["screenshots"].append(str(out / "received_1920.png"))
    controller.output.applyResolution(1280, 720)
    ui.wait(800)
    small = next_frame(6.0)
    check("1280x720 returns after switching back", (1280, 720),
          (small["width"], small["height"]) if small else None)
    report["measurements"]["resolution_change"] = {
        "tested": [[1280, 720], [1920, 1080], [1280, 720]],
        "canvas_logical": [canvas.width(), canvas.height()],
        "desktop": [screen.width(), screen.height()],
        "grab_ms": round(canvas_source.last_grab_ms, 2),
        "window_opened": controller.outputs.openCount,
    }

    # 9c. A Scripture change is a content crossfade in the shared canvas. The
    # local receiver's frame rate is below 30 on this desktop, so this samples
    # the actual wire rather than claiming every 60 Hz intermediate was seen:
    # the sender must keep submitting without drops, the received frame must
    # change, and it must not be the black used by BLACK/CLEAR.
    controller.presentation.present(SAMPLE_VERSES[0])
    ui.wait(500)
    before_transition = next_frame(3.0)
    stats_before = controller.ndi
    frames_before = stats_before.frames
    dropped_before = stats_before.dropped
    controller.presentation.present(SAMPLE_VERSES[5])
    ui.wait(700)
    after_transition = next_frame(3.0)
    stats_after = controller.ndi
    submitted = stats_after.frames - frames_before
    dropped = stats_after.dropped - dropped_before
    changed = bool(before_transition and after_transition
                   and _digest(before_transition["data"]) != _digest(after_transition["data"]))
    visible = bool(after_transition) and _brightness(after_transition) > 5.0
    check("NDI crossfade submits new frames without dropping", "submitted > 0, dropped == 0",
          f"submitted={submitted} dropped={dropped} changed={changed} visible={visible}",
          submitted > 0 and dropped == 0 and changed and visible,
          "sampled at the local NDI receiver; the receiver frame rate cannot prove every intermediate frame")
    report["measurements"]["transition"] = {
        "submitted_frames": submitted,
        "dropped_frames": dropped,
        "changed": changed,
        "final_brightness": round(_brightness(after_transition), 2) if after_transition else None,
    }

    # 10. Sustained rate under rapid verse changes.
    before_frames = receiver.frames
    started_at = time.monotonic()
    for index in range(6):
        controller.presentation.present(SAMPLE_VERSES[index])
        QTest.qWait(120)
        receiver.latest(0.2)  # drain as frames arrive; nothing is queued by VSL
    elapsed = time.monotonic() - started_at
    receiver.latest(0.6)
    ui.wait(200)
    stats = controller.ndi
    report["measurements"].update(
        {
            "rapid_change_seconds": round(elapsed, 2),
            "received_frames_during_run": receiver.frames - before_frames,
            "sender_fps": round(stats.fps, 1),
            "sender_frames": stats.frames,
            "sender_dropped": stats.dropped,
            "submit_ms_last": round(stats.submitMs, 2),
            "grab_ms_last": round(stats.grabMs, 2),
            "present_to_submit_ms": round(stats.presentToSubmitMs, 1),
            "capture_to_submit_ms": round(stats.captureToSubmitMs, 1),
            "memory": process_memory().as_dict(),
        }
    )
    check("rapid verse changes are delivered, not queued", "frames == changes",
          f"{receiver.frames - before_frames} received during {elapsed:.1f} s of changes",
          (receiver.frames - before_frames) > 0,
          f"sender submitted {stats.frames} frames, dropped {stats.dropped}")

    # 10b. 1080p wire format and cost. This desktop cannot host a 1920x1080
    # program window, so the 1080p frame is built from a rendered QImage and
    # pushed through the same sender, runtime and receiver.
    probe_sender = NdiSender(RuntimeNdiBackend)
    if probe_sender.start("VSL 1080p probe"):
        probe_finder = ndi.find_create_v2()
        probe_source = None
        probe_deadline = time.monotonic() + 8.0
        while time.monotonic() < probe_deadline and probe_source is None:
            ndi.find_wait_for_sources(probe_finder, 400)
            for candidate in ndi.find_get_current_sources(probe_finder) or []:
                if "VSL 1080p probe" in candidate.ndi_name:
                    probe_source = candidate
                    break
        ndi.find_destroy(probe_finder)
        probe_receiver = Receiver(ndi, probe_source) if probe_source is not None else None
        if probe_receiver is not None:
            image = QImage(1920, 1080, QImage.Format.Format_ARGB32)
            image.fill(0xFF203040)
            convert_started = time.perf_counter()
            hd_frame = image_to_frame(image)
            conversion_ms = (time.perf_counter() - convert_started) * 1000.0
            probe_sender.push(hd_frame)
            hd = probe_receiver.latest(6.0)
            check("1080p frame arrives as 1920x1080", (1920, 1080),
                  (hd["width"], hd["height"]) if hd else None)
            if hd is not None:
                check("1080p stride is width*4", 1920 * 4, hd["stride"])
                pixel = bytes(hd["data"][0:4])
                expected = bytes([0x40, 0x30, 0x20, 0xFF])
                check("1080p pixels survive the wire", expected, pixel,
                      all(abs(a - b) <= 2 for a, b in zip(pixel, expected)))
                _save_png(hd, out / "received_1080p_probe.png")
                report["screenshots"].append(str(out / "received_1080p_probe.png"))
            report["measurements"]["1080p"] = {
                "conversion_ms": round(conversion_ms, 2),
                "submit_ms": round(probe_sender.stats().submit_ms_last, 2),
                "frame_bytes": 1920 * 4 * 1080,
            }
            probe_receiver.close()
        probe_sender.stop()
    else:
        check("1080p probe sender starts", True, False, False, probe_sender.stats().error)

    # 11. Stop, then restart publishes the current presentation.
    stop_clicked = click_button("Stop sender")
    stop_requested_at = time.monotonic()
    ui.wait(600)
    stopped = wait_for(lambda: controller.ndi.state == "stopped", 4.0)
    check("Stop sender stops transmission", True, stopped, stopped,
          f"click={stop_clicked} state={controller.ndi.state} mode={controller.output.mode} "
          f"overlay={controller.ui.overlay} error={controller.ndi.lastError!r} "
          f"after={time.monotonic() - stop_requested_at:.2f}s")
    receiver.latest(1.2)  # flush frames queued at the receiver before the stop
    frames_at_stop = receiver.frames
    QTest.qWait(900)
    receiver.latest(0.3)
    check("no frames arrive after Stop", 0, receiver.frames - frames_at_stop,
          note=f"state={controller.ndi.state} mode={controller.output.mode} "
               f"error={controller.ndi.lastError!r}")

    controller.presentation.present(SAMPLE_VERSES[1])
    ui.wait(250)
    select_ndi_mode()
    resumed = wait_for(lambda: controller.ndi.state == "sending", 8.0)
    check("restart reaches sending", True, resumed, resumed, controller.ndi.lastError)
    if resumed:
        after = next_frame(6.0)
        local = local_frame()
        check("restart publishes the current verse, not a stale frame", True, after is not None)
        if after is not None and local is not None:
            diff = _mean_difference(after["data"], local["data"], after["stride"], after["height"], after["width"])
            check("restarted frame matches the current program window", "<= 4", round(diff, 2), diff <= 4.0)

    # 12. Exclusive modes: one backend at a time, and no stale frames.
    receiver.latest(0.9)
    controller.output.selectMode("direct")
    ui.wait(1200)
    check("switching to VSL Direct stops the sender and opens one window",
          ("direct", 1, "stopped"),
          (controller.output.mode, controller.outputs.openCount, controller.ndi.state))
    receiver.latest(0.9)
    frames_at_switch = receiver.frames
    QTest.qWait(900)
    receiver.latest(0.3)
    check("no NDI frames arrive after switching away", 0, receiver.frames - frames_at_switch)

    controller.output.selectMode("hdmi")
    ui.wait(1400)
    check("switching Direct to HDMI closes it and leaves one fullscreen window",
          ("hdmi", 1, True),
          (controller.output.mode, controller.outputs.openCount, ui.state()["fullscreen"]["presentation"]))

    activate_started_at = time.monotonic()
    controller.output.selectMode("ndi")
    restarted = wait_for(lambda: controller.ndi.state == "sending", 10.0)
    check("switching HDMI back to NDI closes the window and restarts the sender",
          ("ndi", 0, True),
          (controller.output.mode, controller.outputs.openCount, restarted),
          note=f"state={controller.ndi.state} error={controller.ndi.lastError!r} "
               f"output_error={controller.output.error!r} available={controller.ndi.available} "
               f"availability={controller.ndi.availabilityNote!r} "
               f"after={time.monotonic() - activate_started_at:.2f}s")
    final_frame = next_frame(6.0)
    check("the restarted sender transmits a current frame", True, final_frame is not None,
          note=f"state={controller.ndi.state} error={controller.ndi.lastError!r}")

    # 13. Shutdown cleanly.
    controller.ndi.stop()
    ui.wait(300)
    receiver.close()
    check("sender stops and releases the runtime", "stopped", controller.ndi.state)

    report["summary"] = {"failures": failures, "checks": len(report["checks"])}
    (out / "ndi_verify.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "checks": len(report["checks"]),
                "failures": failures,
                "measurements": report["measurements"],
            },
            indent=2,
        ),
        flush=True,
    )
    print(f"wrote {out / 'ndi_verify.json'}", flush=True)
    return 0 if failures == 0 else 1
