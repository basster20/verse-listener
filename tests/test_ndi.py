"""NDI output tests: lifecycle, wire format, latest-frame behaviour, failures.

A fake backend stands in for the NDI runtime here. Real transmission is verified
separately by ``--ndi-verify``, which drives the live sender and a local receiver
through the actual runtime.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QColor, QImage
from PySide6.QtQuick import QQuickView
from PySide6.QtTest import QTest

from vsl.application.app import AppController
from vsl.ndi import (
    DEFAULT_SOURCE_NAME,
    Frame,
    NdiOutput,
    NdiSender,
    WindowFrameSource,
    image_to_frame,
    sanitize_source_name,
)
from vsl.ndi.sender import STATE_ERROR, STATE_RECONNECTING, STATE_SENDING, STATE_STOPPED
from vsl.ndi.service import FRESHNESS_NS
from vsl.bench.samples import SAMPLE_VERSES

ROOT = Path(__file__).resolve().parents[1]
QML = ROOT / "qml"


# --------------------------------------------------------------------- helpers


def make_frame(seq: int, *, revision: int = 1, width: int = 64, height: int = 36) -> Frame:
    return Frame(
        data=bytes([seq % 256]) * (width * height * 4),
        width=width,
        height=height,
        stride=width * 4,
        revision=revision,
        grabbed_ns=time.perf_counter_ns(),
    )


def wait_until(predicate, timeout: float = 3.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        QTest.qWait(10)
        if predicate():
            return True
    return bool(predicate())


class FakeBackend:
    """Records what the sender asked of NDI."""

    def __init__(self, fail_open: str | None = None, gate: threading.Event | None = None) -> None:
        self.fail_open = fail_open
        self.gate = gate
        self.opened: tuple[str, int, int] | None = None
        self.frames: list[Frame] = []
        self.closed = False
        self.submit_started = threading.Event()

    def open(self, name: str, fps_n: int, fps_d: int) -> None:
        if self.fail_open:
            raise RuntimeError(self.fail_open)
        self.opened = (name, fps_n, fps_d)

    def submit(self, frame: Frame) -> None:
        self.submit_started.set()
        if self.gate is not None:
            self.gate.wait(3.0)
        self.frames.append(frame)

    def close(self) -> None:
        self.closed = True


class FakeSource:
    """A frame source that reports the current presentation revision."""

    def __init__(self, presentation, width: int = 64, height: int = 36) -> None:
        self._presentation = presentation
        self.width = width
        self.height = height
        self.grabs = 0

    def grab(self) -> Frame:
        self.grabs += 1
        return Frame(
            data=b"\x20" * (self.width * self.height * 4),
            width=self.width,
            height=self.height,
            stride=self.width * 4,
            revision=int(self._presentation.revision),
            grabbed_ns=time.perf_counter_ns(),
        )

    def describe(self) -> str:
        return "fake"


class HangingSource:
    """An asynchronous source that accepts a grab but never reports back."""

    last_successful_ns = 0
    last_error = "broadcast grab did not report"

    def request(self, callback) -> bool:
        return True

    def available(self) -> bool:
        return True

    def describe(self) -> str:
        return "hanging"


class RecoveringSource:
    """Fails the first grab the way a null QQuickItemGrabResult does, then works."""

    def __init__(self, presentation) -> None:
        self._presentation = presentation
        self.calls = 0
        self.last_successful_ns = 0
        self.last_error = ""

    def request(self, callback) -> bool:
        self.calls += 1
        if self.calls == 1:
            self.last_error = "Qt returned no grab result for the broadcast canvas"
            return False
        frame = make_frame(self.calls, revision=int(self._presentation.revision))
        self.last_successful_ns = frame.grabbed_ns
        self.last_error = ""
        QTimer.singleShot(0, lambda: callback(frame))
        return True

    def available(self) -> bool:
        return True

    def describe(self) -> str:
        return "recovering"


def make_service(controller, source=None, backends=None, availability=(True, "")) -> NdiOutput:
    def factory():
        backend = FakeBackend()
        if backends is not None:
            backends.append(backend)
        return backend

    return NdiOutput(
        controller,
        source=source or FakeSource(controller.presentation),
        sender=NdiSender(factory),
        availability=availability,
        ensure_output=lambda: True,
    )


# ------------------------------------------------------------------ frame model


def test_image_to_frame_reports_bgra_bytes_and_stride() -> None:
    image = QImage(6, 4, QImage.Format.Format_ARGB32)
    image.fill(0xFF102030)
    frame = image_to_frame(image)
    assert frame is not None
    assert (frame.width, frame.height) == (6, 4)
    assert frame.stride == image.bytesPerLine() >= 6 * 4
    assert len(frame.data) == frame.stride * 4
    # ARGB32 is stored BGRA on little-endian: b=0x30 g=0x20 r=0x10 a=0xff.
    assert frame.data[0:4] == bytes([0x30, 0x20, 0x10, 0xFF])
    assert frame.fps_n == 30000 and frame.fps_d == 1001


def test_image_to_frame_rejects_empty_images() -> None:
    assert image_to_frame(QImage()) is None


def test_image_to_frame_views_the_grab_instead_of_copying_it() -> None:
    """A 1080p frame is 8.3 MB: the frame views the image's pixels, no copy.

    The render host's grab is RGBA8888 premultiplied on Direct3D 11. It is
    converted in place (same depth) to the BGRA bytes NDI expects, and the frame
    holds the image so its view stays valid after the caller lets go.
    """

    import gc

    import numpy as np

    image = QImage(64, 36, QImage.Format.Format_RGBA8888_Premultiplied)
    image.fill(QColor(16, 32, 48, 200))
    # constBits() is a view, not a reference: keep the converted image alive
    # while reading it (the frame's ``owner`` exists for the same reason).
    converted = image.convertToFormat(QImage.Format.Format_ARGB32)
    expected = bytes(converted.constBits())
    del converted
    frame = image_to_frame(image)
    assert frame is not None
    assert frame.owner is image and image.format() == QImage.Format.Format_ARGB32
    assert bytes(frame.data) == expected
    pixels = np.frombuffer(frame.data, dtype=np.uint8)
    assert pixels.ctypes.data == np.frombuffer(image.constBits(), dtype=np.uint8).ctypes.data
    del image, pixels
    gc.collect()
    assert bytes(frame.data) == expected

    bgra = QImage(8, 4, QImage.Format.Format_ARGB32)
    bgra.fill(0xFF102030)
    view = image_to_frame(bgra)
    assert view is not None and view.owner is bgra
    assert (np.frombuffer(view.data, dtype=np.uint8).ctypes.data
            == np.frombuffer(bgra.constBits(), dtype=np.uint8).ctypes.data)


# ---------------------------------------------------------------- source naming


def test_source_name_is_validated() -> None:
    assert sanitize_source_name("") == DEFAULT_SOURCE_NAME
    assert sanitize_source_name("   ") == DEFAULT_SOURCE_NAME
    assert sanitize_source_name(None) == DEFAULT_SOURCE_NAME
    assert sanitize_source_name("  Verse\n Altar  ") == "Verse Altar"
    assert len(sanitize_source_name("x" * 80)) == 48
    assert DEFAULT_SOURCE_NAME == "LVX"


# --------------------------------------------------------------------- sender


def test_sender_publishes_bgra_frames_with_declared_format() -> None:
    backend = FakeBackend()
    sender = NdiSender(lambda: backend)
    assert sender.start("LVX")
    sender.push(make_frame(1))
    assert wait_until(lambda: bool(backend.frames))
    assert backend.opened == ("LVX", 30000, 1001)
    sent = backend.frames[0]
    assert (sent.width, sent.height, sent.stride) == (64, 36, 64 * 4)
    assert len(sent.data) == sent.stride * sent.height
    stats = sender.stats()
    assert stats.frames_submitted >= 1
    assert stats.width == 64 and stats.height == 36
    assert stats.state == STATE_SENDING
    sender.stop()
    assert not sender.running
    assert backend.closed
    assert sender.stats().state == STATE_STOPPED


def test_sender_start_failure_surfaces_an_error() -> None:
    sender = NdiSender(lambda: FakeBackend(fail_open="The NDI runtime refused to create a sender."))
    assert sender.start() is False
    stats = sender.stats()
    assert stats.state == STATE_ERROR
    assert "refused" in stats.error
    assert not sender.running


def test_latest_frame_wins_and_superseded_frames_are_counted() -> None:
    gate = threading.Event()
    backend = FakeBackend(gate=gate)
    sender = NdiSender(lambda: backend)
    assert sender.start()
    sender.push(make_frame(1))
    # Wait until the worker is inside submit() with frame 1, so the next pushes
    # really are "arrived while the sender was busy".
    assert backend.submit_started.wait(2.0)
    for seq in range(2, 8):
        sender.push(make_frame(seq))
    gate.set()
    assert wait_until(lambda: len(backend.frames) >= 2)
    assert backend.frames[-1].data[0] == 7  # newest wins
    assert len(backend.frames) == 2  # one in flight, one newest; no queue
    assert sender.stats().frames_superseded >= 4
    sender.stop()


def test_stop_is_idempotent_and_joins_the_worker() -> None:
    backend = FakeBackend()
    sender = NdiSender(lambda: backend)
    assert sender.start()
    sender.stop()
    sender.stop()
    assert not sender.running
    assert backend.closed


# -------------------------------------------------------------------- service


def _controller(data_dir: Path) -> AppController:
    return AppController(ROOT, data_dir, open_outputs=False)


def test_service_reaches_sending_and_publishes_the_presented_verse(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    backends: list[FakeBackend] = []
    service = make_service(controller, backends=backends)
    try:
        assert service.start() is True
        assert service.state == STATE_SENDING
        controller.presentation.present(SAMPLE_VERSES[2])
        expected = controller.presentation.revision
        assert wait_until(
            lambda: bool(backends[-1].frames) and backends[-1].frames[-1].revision == expected
        )
        assert wait_until(lambda: service.frames >= 1)
        assert service.sourceName == DEFAULT_SOURCE_NAME
        assert service.available is True
        assert wait_until(lambda: service.resolution == "64×36")
    finally:
        service.stop()
        controller.deleteLater()


def test_stop_keeps_the_presentation_and_restart_publishes_it(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    backends: list[FakeBackend] = []
    service = make_service(controller, backends=backends)
    try:
        controller.presentation.present(SAMPLE_VERSES[3])
        assert service.start()
        assert wait_until(lambda: bool(backends[-1].frames))
        service.stop()
        assert backends[-1].closed
        revision = controller.presentation.revision
        assert controller.presentation.reference == SAMPLE_VERSES[3].reference  # stopping never touches the verse
        controller.presentation.present(SAMPLE_VERSES[4])
        assert service.start()
        assert wait_until(lambda: bool(backends[-1].frames) and backends[-1].frames[-1].revision > revision)
        assert backends[-1].frames[-1].revision == controller.presentation.revision
    finally:
        service.stop()
        controller.deleteLater()


def test_source_name_change_recreates_a_live_sender(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    backends: list[FakeBackend] = []
    service = make_service(controller, backends=backends)
    try:
        assert service.start()
        first = backends[-1]
        assert service.setSourceName("  Altar   Camera ") is True
        assert service.sourceName == "Altar Camera"
        assert first.closed  # the old sender was destroyed, not leaked
        assert backends[-1].opened[0] == "Altar Camera"
        assert controller.presentation.revision >= 0
    finally:
        service.stop()
        controller.deleteLater()


def test_missing_binding_is_reported_without_raising(qapp, data_dir: Path, monkeypatch) -> None:
    controller = _controller(data_dir)
    service = make_service(controller)
    monkeypatch.setattr(
        "vsl.ndi.service.probe_availability",
        lambda: (False, "ndi-python is not installed."),
    )
    try:
        assert service.start() is False
        assert service.state == STATE_ERROR
        assert service.available is False
        assert "not installed" in service.lastError
        # Presentation keeps working with NDI unavailable.
        assert controller.presentation.present(SAMPLE_VERSES[1]) is True
    finally:
        service.stop()
        controller.deleteLater()


def test_sender_failure_moves_the_service_to_error(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    service = NdiOutput(
        controller,
        source=FakeSource(controller.presentation),
        sender=NdiSender(lambda: FakeBackend(fail_open="runtime missing")),
        availability=(True, ""),
        ensure_output=lambda: True,
    )
    try:
        assert service.start() is False
        assert service.state == STATE_ERROR
        assert "runtime missing" in service.lastError
        assert not service.running
    finally:
        service.shutdown()
        controller.deleteLater()


def test_shutdown_stops_the_sender(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    backends: list[FakeBackend] = []
    service = make_service(controller, backends=backends)
    try:
        assert service.start()
        service.shutdown()
        assert service.state == STATE_STOPPED
        assert not service.running
        assert backends[-1].closed
    finally:
        controller.deleteLater()


def test_a_grab_that_never_reports_is_not_reported_as_healthy(
    qapp, data_dir: Path
) -> None:
    controller = _controller(data_dir)
    service = make_service(controller, source=HangingSource())
    try:
        assert service.start()
        # Start a grab that will never call back.
        service._dirty = True
        service._tick()
        assert service._grab_pending is True
        service._grab_requested_ns = time.perf_counter_ns() - FRESHNESS_NS - 1
        service._tick()
        assert service.sourceOk is False
        assert service.state == STATE_RECONNECTING
        assert service._sender._keepalive_enabled is False
        assert "not available" in service.lastError.lower()
    finally:
        service.stop()
        controller.deleteLater()


def test_a_failed_grab_is_retried_and_the_sender_returns_to_sending(
    qapp, data_dir: Path
) -> None:
    """The HDMI-to-NDI restart path: one null grab must not wedge the pump."""

    controller = _controller(data_dir)
    source = RecoveringSource(controller.presentation)
    service = make_service(controller, source=source)
    try:
        assert service.start()
        assert wait_until(lambda: source.calls >= 2)
        assert wait_until(lambda: service.frames >= 1)
        assert service.state == STATE_SENDING
        assert service.sourceOk is True
        assert service._sender._keepalive_enabled is True
    finally:
        service.stop()
        controller.deleteLater()


def test_only_a_change_earns_a_settle_frame(qapp, data_dir: Path) -> None:
    """A static slide is grabbed at the keepalive, not in a settle loop.

    The settle frame used to schedule another settle frame, so a 1080p canvas
    was grabbed about three times a second with nothing on it changing.
    """

    controller = _controller(data_dir)
    source = FakeSource(controller.presentation)
    service = make_service(controller, source=source)
    service._keepalive = 10.0  # out of the way: count change and settle grabs
    service._settle.setInterval(100)
    try:
        assert service.start()
        QTest.qWait(700)
        assert source.grabs == 2  # the start frame and its one settle frame
        controller.presentation.present(SAMPLE_VERSES[1])
        QTest.qWait(700)
        assert source.grabs == 4  # the change and its one settle frame
        service._keepalive = 0.2
        before = source.grabs
        QTest.qWait(700)
        assert 2 <= source.grabs - before <= 4  # keepalive alone, nothing on top
    finally:
        service.stop()
        controller.deleteLater()


# ------------------------------------------------------- program window frames


def _brightness(frame: Frame) -> float:
    """Mean of the sampled blue/green/red channels, 0..255."""

    data = frame.data
    total = 0
    count = 0
    step = max(4, frame.stride // 16)
    for y in range(0, frame.height, max(1, frame.height // 8)):
        row = y * frame.stride
        for x in range(0, frame.width * 4 - 4, step):
            offset = row + x
            total += data[offset] + data[offset + 1] + data[offset + 2]
            count += 3
    return total / max(1, count)


def test_program_frames_follow_black_clear_and_restore(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    controller.presentation.present(SAMPLE_VERSES[0])
    view = QQuickView()
    view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    view.rootContext().setContextProperty("App", controller)
    view.rootContext().setContextProperty("Design", controller.design)
    view.rootContext().setContextProperty(
        "channel", controller.presentation.channel("presentation")
    )
    view.setSource(QUrl.fromLocalFile(str(QML / "outputs" / "OutputWindow.qml")))
    assert view.status() == QQuickView.Status.Ready, [error.toString() for error in view.errors()]
    view.resize(320, 180)
    view.show()
    QTest.qWait(350)

    channel = controller.presentation.channel("presentation")
    source = WindowFrameSource(None, "presentation", view_provider=lambda: view)

    live = source.grab()
    assert live is not None and live.size == (320, 180)
    assert live.stride >= 320 * 4
    live_brightness = _brightness(live)
    assert live_brightness > 10

    channel.black()
    QTest.qWait(250)
    black = source.grab()
    assert black is not None
    assert _brightness(black) < 4

    channel.clear()
    QTest.qWait(250)
    cleared = source.grab()
    assert cleared is not None
    assert _brightness(cleared) < 4

    channel.restore()
    QTest.qWait(250)
    restored = source.grab()
    assert restored is not None
    assert abs(_brightness(restored) - live_brightness) < 4

    view.close()
    view.deleteLater()
    controller.deleteLater()


def test_window_source_reports_no_frame_without_a_window(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    source = WindowFrameSource(controller.outputs, "presentation")
    assert source.grab() is None
    assert source.available() is False
    controller.deleteLater()
