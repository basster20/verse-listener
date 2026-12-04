"""Output modes, configurable resolution, display selection and Enter-to-live.

Hardware-dependent parts (a real HDMI monitor, a real NDI receiver) are exercised
by the bench runners; here the monitors and backends are fakes so the state
machine, validation and focus rules can be tested deterministically.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest

from PySide6.QtCore import QObject, QSize, QUrl, Qt, QTimer, Signal
from PySide6.QtQml import QQmlComponent
from PySide6.QtGui import QImage
from PySide6.QtQuick import QQuickView
from PySide6.QtTest import QTest

from vsl.application.app import AppController
from vsl.displays.screens import DisplayManager, ScreenInfo
from vsl.ndi.sender import STATE_SENDING
from vsl.outputs.canvas import CanvasFrameSource, logical_canvas_size
from vsl.outputs.config import (
    DEFAULT_HEIGHT,
    DEFAULT_WIDTH,
    MAX_HEIGHT,
    MAX_WIDTH,
    MIN_WIDTH,
    MODE_DIRECT,
    MODE_HDMI,
    MODE_NDI,
    MODE_NONE,
    PRESETS,
    OutputConfiguration,
    OutputRepository,
    preset_value,
    validate_resolution,
)
from vsl.outputs.manager import NdiOutputBackend, WindowOutputBackend
from vsl.bench.samples import SAMPLE_VERSES


def _select_reference(controller, reference: str) -> None:
    """The manual list is corpus-backed: query the reference, select its row."""

    controller.workspace.setReferenceQuery(reference)
    assert controller.workspace.select(0) is True


ROOT = Path(__file__).resolve().parents[1]
QML = ROOT / "qml"


# --------------------------------------------------------------------- helpers


def _controller(data_dir: Path) -> AppController:
    return AppController(ROOT, data_dir, open_outputs=False)


def _config(data_dir: Path) -> OutputConfiguration:
    return OutputConfiguration(OutputRepository(data_dir / "outputs.json"))


def _wait(predicate, timeout: float = 4.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        QTest.qWait(10)
        if predicate():
            return True
    return bool(predicate())


def _screens(*specs) -> list[ScreenInfo]:
    return [
        ScreenInfo(
            index=index,
            name=name,
            width=width,
            height=height,
            logical_width=width,
            logical_height=height,
            device_pixel_ratio=dpr,
            primary=primary,
            refresh_hz=60.0,
        )
        for index, (name, width, height, dpr, primary) in enumerate(specs)
    ]


class FakeBackend:
    """Records lifecycle calls; the log proves the exclusivity ordering."""

    def __init__(self, mode: str, log: list, *, fail: bool = False) -> None:
        self.mode = mode
        self.log = log
        self.fail = fail
        self.active = False

    def start(self) -> tuple[bool, str]:
        self.log.append(("start", self.mode))
        if self.fail:
            return False, f"{self.mode} refused to start"
        self.active = True
        return True, ""

    def stop(self) -> None:
        self.active = False
        self.log.append(("stop", self.mode))

    def describe(self) -> str:
        return self.mode

    def resolution_changed(self) -> None:
        self.log.append(("resolution", self.mode))


class FakeController:
    """The slice of OutputWindowController the display backends use."""

    def __init__(self) -> None:
        self.message = ""
        self.opened: list[tuple] = []
        self.closed = 0
        self.fullscreen: dict[str, bool] = {}
        self.screens: dict[str, int] = {}
        self.resized: list[tuple] = []

    def openOutput(self, channel_id, windowed=True, screen_index=-1, width=0, height=0) -> bool:
        self.opened.append((channel_id, windowed, screen_index, width, height))
        return True

    def closeOutput(self, channel_id) -> None:
        self.closed += 1

    def closeAll(self) -> None:
        self.closed += 1

    def view(self, channel_id):
        class _View:
            def setTitle(self, title):
                pass

        return _View() if self.opened else None

    def state(self, channel_id):
        class _State:
            fullScreen = False
            screenIndex = 0

        return _State()

    def setFullScreen(self, channel_id, enabled) -> None:
        self.fullscreen[channel_id] = bool(enabled)

    def assignScreen(self, channel_id, index) -> None:
        self.screens[channel_id] = int(index)

    def resizeWindow(self, channel_id, width, height) -> None:
        self.resized.append((channel_id, width, height))


def _fake_backends(controller, failures=()) -> list:
    log: list = []
    controller.output._backend_factory = lambda mode: FakeBackend(mode, log, fail=mode in failures)
    return log


def _main_view(controller) -> QQuickView:
    view = QQuickView()
    view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    view.rootContext().setContextProperty("App", controller)
    view.rootContext().setContextProperty("Design", controller.design)
    view.setSource(QUrl.fromLocalFile(str(QML / "Main.qml")))
    assert view.status() == QQuickView.Status.Ready, [e.toString() for e in view.errors()]
    view.resize(1440, 900)
    view.show()
    QTest.qWait(300)
    return view


def _find(view: QQuickView, object_name: str):
    stack = [view.contentItem()]
    while stack:
        item = stack.pop()
        if item is None:
            continue
        if item.objectName() == object_name:
            return item
        stack.extend(item.childItems())
    return None


# ------------------------------------------------------------------ resolution


def test_default_resolution_is_1080p(data_dir: Path) -> None:
    config = _config(data_dir)
    assert (config.width, config.height) == (DEFAULT_WIDTH, DEFAULT_HEIGHT) == (1920, 1080)


def test_every_required_preset_loads(data_dir: Path) -> None:
    config = _config(data_dir)
    required = [
        (640, 480),
        (800, 600),
        (1024, 768),
        (1280, 720),
        (1366, 768),
        (1600, 900),
        (1920, 1080),
        (2560, 1440),
        (3840, 2160),
    ]
    assert required == list(PRESETS)
    for width, height in required:
        assert config.selectPreset(preset_value(width, height)) is True
        assert (config.width, config.height) == (width, height)
        assert config.preset == preset_value(width, height)


def test_custom_resolution_is_validated(data_dir: Path) -> None:
    config = _config(data_dir)
    for width, height in ((0, 720), (1280, 0), (-1, 720), (1280, -1)):
        assert validate_resolution(width, height)[0] is False
        assert config.applyResolution(width, height) is False
        assert config.validationError
    assert validate_resolution(MIN_WIDTH - 1, 720)[0] is False
    assert validate_resolution(MAX_WIDTH + 1, 720)[0] is False
    assert validate_resolution(1920, MAX_HEIGHT + 1)[0] is False
    assert validate_resolution("wide", 720)[0] is False
    assert (config.width, config.height) == (DEFAULT_WIDTH, DEFAULT_HEIGHT)


def test_custom_resolution_applies(data_dir: Path) -> None:
    config = _config(data_dir)
    assert config.applyResolution(1500, 844) is True
    assert (config.width, config.height) == (1500, 844)
    assert config.preset == "custom"
    assert config.validationError == ""


def test_configuration_survives_restart(data_dir: Path) -> None:
    first = _config(data_dir)
    first.setMode(MODE_HDMI)
    first.applyResolution(1280, 720)
    first.setCustomWidth(1440)
    first.setCustomHeight(810)
    first.setDisplay(1, "Studio")
    first.setFullscreen(True)
    first.setNdiName("Altar Feed")
    first.setStartOnLaunch(True)

    second = _config(data_dir)
    assert second.mode == MODE_HDMI
    assert (second.width, second.height) == (1280, 720)
    assert (second.customWidth, second.customHeight) == (1440, 810)
    assert (second.displayIndex, second.displayName) == (1, "Studio")
    assert second.fullscreen is True
    assert second.ndiName == "Altar Feed"
    assert second.startOnLaunch is True


def test_corrupt_configuration_falls_back_to_defaults(data_dir: Path) -> None:
    path = data_dir / "outputs.json"
    path.write_text("{not json", encoding="utf-8")
    config = _config(data_dir)
    assert (config.width, config.height) == (DEFAULT_WIDTH, DEFAULT_HEIGHT)
    assert config.mode == MODE_NONE


def test_logical_canvas_follows_resolution_not_operator_window() -> None:
    assert logical_canvas_size(1920, 1080, 1.0) == (1920, 1080)
    assert logical_canvas_size(1920, 1080, 1.25) == (1536, 864)
    assert logical_canvas_size(1280, 720, 1.25) == (1024, 576)


# --------------------------------------------------------------- exclusive modes


def test_backends_are_mutually_exclusive(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    manager = controller.output
    _fake_backends(controller)
    for mode in (MODE_NDI, MODE_DIRECT, MODE_HDMI):
        assert manager.activate(mode) is True
        assert manager.mode == mode
        assert manager._backend is not None and manager._backend.active is True
        assert controller._outputs.openCount == 0 or mode != MODE_NDI
        manager.deactivate()
        assert manager.mode == MODE_NONE
        assert manager._backend is None
    controller.deleteLater()


def test_switching_tears_down_the_previous_mode_first(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    manager = controller.output
    log = _fake_backends(controller)
    assert manager.activate(MODE_NDI)
    assert manager.activate(MODE_DIRECT)
    assert ("stop", MODE_NDI) in log
    ndi_stop = log.index(("stop", MODE_NDI))
    direct_start = log.index(("start", MODE_DIRECT))
    assert ndi_stop < direct_start
    assert manager.mode == MODE_DIRECT
    manager.deactivate()
    controller.deleteLater()


def test_failed_transition_returns_to_a_safe_none(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    manager = controller.output
    _fake_backends(controller, failures=(MODE_HDMI,))
    assert manager.activate(MODE_DIRECT) is True
    assert manager.activate(MODE_HDMI) is False
    assert manager.mode == MODE_NONE
    assert manager.error
    assert manager._backend is None
    assert controller._output_config.mode == MODE_NONE
    controller.deleteLater()


def test_rapid_switching_leaves_no_orphans(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    manager = controller.output
    _fake_backends(controller)
    for mode in (MODE_NDI, MODE_DIRECT, MODE_HDMI, MODE_NDI, MODE_HDMI, MODE_DIRECT, MODE_NONE):
        assert manager.activate(mode) is True
    assert manager.mode == MODE_NONE
    assert manager._backend is None
    assert controller._outputs.openCount == 0
    controller.deleteLater()


def test_shutdown_stops_every_backend(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    manager = controller.output
    _fake_backends(controller)
    assert manager.activate(MODE_NDI)
    backend = manager._backend
    manager.shutdown()
    assert backend.active is False
    assert manager.mode == MODE_NONE
    assert controller.ndi.running is False
    assert controller._outputs.openCount == 0
    controller.deleteLater()


def test_switching_away_from_ndi_stops_the_sender(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    manager = controller.output

    class _Source:
        def grab(self):
            from vsl.ndi.frame import Frame

            return Frame(data=b"\x10" * (32 * 18 * 4), width=32, height=18, stride=32 * 4, revision=1)

        def describe(self):
            return "fake"

    class _Stats:
        state = STATE_SENDING
        error = ""
        frames_submitted = 1
        frames_superseded = 0
        fps = 1.0
        width = 32
        height = 18
        submit_ms_last = 0.0
        last_submit_ns = 0
        last_grabbed_ns = 0
        last_revision = 0

    class _Sender:
        def __init__(self):
            self.running = False
            self.started = 0
            self.stopped = 0

        def start(self, name=None):
            self.running = True
            self.started += 1
            return True

        def stop(self):
            self.running = False
            self.stopped += 1

        def stats(self):
            return _Stats()

        def push(self, frame):
            pass

    sender = _Sender()
    controller.ndi._sender = sender
    controller.ndi._source = _Source()
    controller.ndi._ensure_output = lambda: True
    log: list = []
    manager._backend_factory = lambda mode: (
        NdiOutputBackend(controller.ndi, controller._output_config)
        if mode == MODE_NDI
        else FakeBackend(mode, log)
    )
    try:
        assert manager.activate(MODE_NDI) is True
        assert sender.started == 1
        assert manager.activate(MODE_DIRECT) is True
        assert sender.stopped >= 1
        assert sender.running is False
        assert manager.mode == MODE_DIRECT
    finally:
        manager.shutdown()
        controller.ndi.shutdown()
        controller.deleteLater()


# --------------------------------------------------------------------- displays


def test_monitor_enumeration_reports_names_and_refresh() -> None:
    displays = DisplayManager(
        provider=lambda: _screens(("DELL", 1536, 864, 1.25, True), ("HDMI-1", 1920, 1080, 1.0, False))
    )
    labels = [option["label"] for option in displays.options]
    assert len(labels) == 2
    assert "DELL" in labels[0] and "primary" in labels[0]
    assert "HDMI-1" in labels[1] and "60 Hz" in labels[1]
    assert displays.displays[0]["refresh_hz"] == 60.0


def test_missing_display_falls_back_to_the_primary() -> None:
    displays = DisplayManager(provider=lambda: _screens(("DELL", 1536, 864, 1.25, True)))
    screen, note = displays.resolve(4, "Projector")
    assert screen is not None and screen.name == "DELL"
    assert "not connected" in note


def test_display_selection_by_name_survives_reindexing() -> None:
    screens = _screens(("DELL", 1536, 864, 1.25, True), ("Projector", 1920, 1080, 1.0, False))
    displays = DisplayManager(provider=lambda: screens)
    screen, note = displays.resolve(0, "Projector")
    assert screen is not None and screen.index == 1
    assert note == ""


def test_disconnecting_the_active_display_closes_the_output_safely(qapp, data_dir: Path) -> None:
    screens = _screens(("DELL", 1536, 864, 1.25, True), ("Projector", 1920, 1080, 1.0, False))
    displays = DisplayManager(provider=lambda: list(screens))
    controller = _controller(data_dir)
    manager = controller.output
    config = controller._output_config
    config.setDisplay(1, "Projector")
    fake = FakeController()
    manager._controller = fake
    manager._displays = displays
    displays.removed.connect(manager._on_display_removed)
    manager._backend_factory = lambda mode: WindowOutputBackend(mode, fake, displays, config)

    assert manager.activate(MODE_HDMI) is True
    assert fake.opened and fake.opened[-1][2] == 1
    assert fake.fullscreen["presentation"] is True

    screens.pop(1)
    displays.refresh()
    assert manager.mode == MODE_NONE
    assert "disconnected" in manager.error.lower()
    assert fake.closed >= 1
    assert config.mode == MODE_NONE
    controller.deleteLater()


def test_direct_output_opens_windowed_on_the_selected_display(qapp, data_dir: Path) -> None:
    screens = _screens(("DELL", 1536, 864, 1.25, True), ("Studio", 1920, 1080, 1.0, False))
    displays = DisplayManager(provider=lambda: screens)
    controller = _controller(data_dir)
    manager = controller.output
    controller._output_config.setDisplay(1, "Studio")
    fake = FakeController()
    manager._controller = fake
    manager._displays = displays
    manager._backend_factory = lambda mode: WindowOutputBackend(mode, fake, displays, controller._output_config)

    assert manager.activate(MODE_DIRECT) is True
    channel, windowed, screen_index, width, height = fake.opened[-1]
    assert channel == "presentation" and windowed is True and screen_index == 1
    assert fake.fullscreen["presentation"] is False
    assert (width, height) != (1920, 1080)  # fitted to the display
    assert width < 1920
    controller.deleteLater()


# ------------------------------------------------------------------------ NDI


class _FakeGrabResult(QObject):
    ready = Signal()

    def __init__(self, image: QImage) -> None:
        super().__init__()
        self._image = image

    def image(self) -> QImage:
        return self._image


class _FakeWindow:
    def __init__(self, dpr: float) -> None:
        self._dpr = dpr

    def devicePixelRatio(self) -> float:
        return self._dpr


class _FakeCanvas:
    """A canvas whose grab mirrors Qt: the raster is target x devicePixelRatio."""

    def __init__(self, width: int, height: int, dpr: float) -> None:
        self._width = width
        self._height = height
        self._dpr = dpr

    def width(self) -> float:
        return self._width

    def height(self) -> float:
        return self._height

    def window(self) -> _FakeWindow:
        return _FakeWindow(self._dpr)

    def grabToImage(self, target: QSize) -> _FakeGrabResult:
        image = QImage(
            round(target.width() * self._dpr),
            round(target.height() * self._dpr),
            QImage.Format.Format_ARGB32,
        )
        image.fill(0xFF101010)
        result = _FakeGrabResult(image)
        QTimer.singleShot(0, result.ready.emit)
        return result


class _HangingCanvas(_FakeCanvas):
    """A canvas whose grab never reports back, like a lost render window."""

    def grabToImage(self, target: QSize) -> _FakeGrabResult:
        image = QImage(target.width(), target.height(), QImage.Format.Format_ARGB32)
        image.fill(0xFF101010)
        return _FakeGrabResult(image)  # no ready signal: the callback is lost


def test_canvas_grab_is_configured_raster_on_a_fractional_dpr(qapp) -> None:
    """A 1280x720 canvas on a 125% display must not become a 1600x900 frame."""

    canvas = _FakeCanvas(1024, 576, 1.25)
    source = CanvasFrameSource(lambda: canvas, resolution_provider=lambda: (1280, 720))
    frames: list = []
    assert source.request(lambda frame: frames.append(frame)) is True
    assert _wait(lambda: bool(frames))
    assert frames[0] is not None, "grab at a fractional DPR produced no frame"
    assert frames[0].size == (1280, 720)
    assert frames[0].stride >= 1280 * 4


@pytest.mark.skipif(sys.platform != "win32", reason="Win32 taskbar style")
def test_broadcast_renderer_host_is_offscreen_and_not_taskbar(qapp, data_dir) -> None:
    """The NDI render host must not paint a desktop window or taskbar entry."""

    import ctypes
    import ctypes.wintypes

    root = Path(__file__).resolve().parents[1]
    controller = AppController(root, data_dir, open_outputs=False)
    try:
        view = controller._broadcast_renderer.view
        assert view is not None and view.isVisible()
        hwnd = int(view.winId())
        style = ctypes.windll.user32.GetWindowLongW(hwnd, -20)
        if not style:
            pytest.skip("the offscreen Qt platform has no native taskbar style")
        assert style & 0x00000080  # WS_EX_TOOLWINDOW
        assert not style & 0x00040000  # WS_EX_APPWINDOW
        assert style & 0x08000000  # WS_EX_NOACTIVATE
        rect = ctypes.wintypes.RECT()
        assert ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rect))
        assert rect.left <= -30000 and rect.top <= -30000
        assert controller._broadcast_renderer.grab_image().width() == controller.output.width
    finally:
        controller._broadcast_renderer.stop()


def test_canvas_source_tracks_frame_freshness(qapp) -> None:
    canvas = _FakeCanvas(1024, 576, 1.25)
    source = CanvasFrameSource(lambda: canvas, resolution_provider=lambda: (1280, 720))
    frames: list = []
    assert source.request(lambda frame: frames.append(frame)) is True
    assert _wait(lambda: bool(frames))
    assert source.last_successful_ns > 0
    assert source.last_size == (1280, 720)
    assert source.consecutive_failures == 0
    assert source.healthy() is True
    assert 0.0 <= source.frame_age_ms() < 1000.0


def test_canvas_source_replaces_a_grab_that_never_reports(qapp) -> None:
    canvas = _HangingCanvas(1024, 576, 1.25)
    source = CanvasFrameSource(lambda: canvas, resolution_provider=lambda: (1280, 720))
    assert source.request(lambda frame: None) is True
    # Pretend the first grab has been outstanding beyond the stale window.
    source._pending_since -= 5.0
    # The next request must drop it, record the failure and try again.
    assert source.request(lambda frame: None) is True
    assert source.consecutive_failures == 1
    assert source.failures == 1
    assert "did not report" in source.last_error
    assert source.healthy() is False


def test_canvas_source_rejects_a_null_grab_result(qapp) -> None:
    """An item without a window returns a null grab pointer, not None.

    Qt/PySide hands back a QSharedPointer object whose .ready raises
    AttributeError. The source must treat that as a failed grab so the sender
    pump retries, rather than leaving a grab that can never report.
    """

    from PySide6.QtQuick import QQuickItem

    item = QQuickItem()
    item.setWidth(64)
    item.setHeight(36)
    source = CanvasFrameSource(lambda: item, resolution_provider=lambda: (64, 36))
    frames: list = []
    assert source.request(lambda frame: frames.append(frame)) is False
    assert frames == []
    assert source._pending is None
    assert source.consecutive_failures == 1
    assert "no grab result" in source.last_error
    # A second request must try again instead of reporting a pending grab.
    assert source.request(lambda frame: frames.append(frame)) is False
    assert source.consecutive_failures == 2


def test_canvas_source_session_start_discards_previous_freshness(qapp) -> None:
    canvas = _FakeCanvas(1024, 576, 1.25)
    source = CanvasFrameSource(lambda: canvas, resolution_provider=lambda: (1280, 720))
    frames: list = []
    assert source.request(lambda frame: frames.append(frame)) is True
    assert _wait(lambda: bool(frames))
    assert source.last_successful_ns > 0
    source.begin_session()
    assert source.last_successful_ns == 0
    assert source.healthy() is False
    frames.clear()
    assert source.request(lambda frame: frames.append(frame)) is True
    assert _wait(lambda: bool(frames))
    assert source.last_successful_ns > 0


def test_ndi_frames_use_the_configured_canvas_resolution(qapp, data_dir: Path) -> None:
    """The frame is rendered at the configuration's size, not the window's."""

    controller = _controller(data_dir)
    controller.output.applyResolution(1280, 720)
    view = QQuickView()
    view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    view.rootContext().setContextProperty("App", controller)
    view.rootContext().setContextProperty("Design", controller.design)
    view.setSource(QUrl.fromLocalFile(str(QML / "outputs" / "BroadcastCanvas.qml")))
    assert view.status() == QQuickView.Status.Ready, [e.toString() for e in view.errors()]
    view.resize(640, 360)  # deliberately operator-sized
    view.show()
    QTest.qWait(250)

    component = QQmlComponent(view.engine(), QUrl.fromLocalFile(str(QML / "outputs" / "BroadcastCanvas.qml")))
    canvas = component.create()
    assert canvas is not None
    canvas.setParentItem(view.contentItem())
    canvas.setProperty("visible", False)
    canvas.setProperty("width", controller.output.canvasWidth)
    canvas.setProperty("height", controller.output.canvasHeight)
    controller.output.attachCanvas(canvas)
    QTest.qWait(150)

    source = CanvasFrameSource(
        controller.output.canvas_item,
        resolution_provider=lambda: (controller.output.width, controller.output.height),
        revision_provider=lambda: controller.presentation.revision,
    )
    frames: list = []
    assert source.request(lambda frame: frames.append(frame)) is True
    assert _wait(lambda: bool(frames))
    frame = frames[0]
    assert frame is not None, "canvas grab produced no frame"
    assert frame.size == (1280, 720)
    assert frame.stride >= 1280 * 4
    assert len(frame.data) == frame.stride * frame.height

    # A resolution change changes the raster with no window resize at all.
    frames.clear()
    controller.output.applyResolution(1920, 1080)
    canvas.setProperty("width", controller.output.canvasWidth)
    canvas.setProperty("height", controller.output.canvasHeight)
    QTest.qWait(100)
    assert source.request(lambda frame: frames.append(frame)) is True
    assert _wait(lambda: bool(frames))
    assert frames[0] is not None and frames[0].size == (1920, 1080)

    controller.output.detachCanvas()
    view.close()
    controller.deleteLater()


def test_output_window_letterboxes_the_canvas_without_stretching(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    controller.presentation.present(SAMPLE_VERSES[0])
    controller.output.applyResolution(1920, 1080)
    view = QQuickView()
    view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    view.rootContext().setContextProperty("App", controller)
    view.rootContext().setContextProperty("Design", controller.design)
    view.rootContext().setContextProperty("channel", controller.presentation.channel("presentation"))
    view.setSource(QUrl.fromLocalFile(str(QML / "outputs" / "OutputWindow.qml")))
    assert view.status() == QQuickView.Status.Ready, [e.toString() for e in view.errors()]
    view.show()
    QTest.qWait(300)

    canvas = _find(view, "outputCanvas")
    assert canvas is not None
    assert canvas.width() == controller.output.canvasWidth
    assert canvas.height() == controller.output.canvasHeight

    # Wider than 16:9: pillarboxed, no side stretch.
    view.resize(1400, 600)
    QTest.qWait(200)
    assert abs(canvas.property("scale") - min(1400 / canvas.width(), 600 / canvas.height())) < 0.001
    assert view.grabWindow().pixelColor(4, 300).name() == "#000000"
    assert view.grabWindow().pixelColor(700, 300).name() != "#000000"

    # Taller than 16:9: letterboxed.
    view.resize(600, 700)
    QTest.qWait(200)
    assert view.grabWindow().pixelColor(300, 4).name() == "#000000"

    view.close()
    controller.deleteLater()


# ------------------------------------------------------------------ enter live


def test_enter_sends_the_selected_scripture(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    view = _main_view(controller)
    try:
        assert controller.workspace.hasSelection is False
        _select_reference(controller, SAMPLE_VERSES[2].reference)
        _find(view, "scripturesWorkspace").forceActiveFocus()
        QTest.qWait(80)
        before = controller.presentation.revision
        QTest.keyClick(view, Qt.Key_Return)
        QTest.qWait(120)
        assert controller.presentation.reference == SAMPLE_VERSES[2].reference
        assert controller.presentation.revision > before
    finally:
        view.close()
        controller.deleteLater()


def test_enter_does_nothing_when_nothing_is_selected(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    view = _main_view(controller)
    try:
        controller.workspace.clearSelection()
        _find(view, "scripturesWorkspace").forceActiveFocus()
        before = controller.presentation.revision
        QTest.keyClick(view, Qt.Key_Return)
        QTest.qWait(120)
        assert controller.presentation.revision == before
    finally:
        view.close()
        controller.deleteLater()


def test_enter_does_not_send_while_typing_in_search(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    view = _main_view(controller)
    try:
        _select_reference(controller, SAMPLE_VERSES[1].reference)
        search = _find(view, "referenceSearch")
        assert search is not None
        search.forceActiveFocus()
        QTest.qWait(80)
        before = controller.presentation.revision
        for key in (Qt.Key_G, Qt.Key_E, Qt.Key_N):
            QTest.keyClick(view, key)
        QTest.keyClick(view, Qt.Key_Return)
        QTest.qWait(150)
        assert controller.presentation.revision == before
        assert controller.workspace.referenceQuery == "Genesis 1:2gen"
    finally:
        view.close()
        controller.deleteLater()


def test_enter_does_not_send_from_overlay_text_fields(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    view = _main_view(controller)
    try:
        _select_reference(controller, SAMPLE_VERSES[1].reference)
        controller.output.selectPreset("custom")
        controller.ui.openOverlay("outputs")
        QTest.qWait(250)
        field = _find(view, "customWidthField")
        assert field is not None and field.isVisible()
        field.forceActiveFocus()
        QTest.qWait(80)
        before = controller.presentation.revision
        QTest.keyClick(view, Qt.Key_Return)
        QTest.qWait(120)
        assert controller.presentation.revision == before
    finally:
        view.close()
        controller.deleteLater()


def test_enter_is_blocked_while_a_dialog_is_open(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    view = _main_view(controller)
    try:
        _select_reference(controller, SAMPLE_VERSES[3].reference)
        _find(view, "scripturesWorkspace").forceActiveFocus()
        controller.ui.openOverlay("outputs")
        QTest.qWait(150)
        before = controller.presentation.revision
        QTest.keyClick(view, Qt.Key_Return)
        QTest.qWait(120)
        assert controller.presentation.revision == before
    finally:
        controller.ui.closeOverlay()
        view.close()
        controller.deleteLater()


def test_enter_sends_while_ndi_or_hdmi_is_active_without_a_restart(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)

    class Windowless:
        """Stands in for a live backend; counts starts so a restart is visible."""

        def __init__(self, mode):
            self.mode = mode
            self.starts = 0
            self.stops = 0

        def start(self):
            self.starts += 1
            return True, ""

        def stop(self):
            self.stops += 1

        def describe(self):
            return self.mode

        def resolution_changed(self):
            pass

    for mode in (MODE_NDI, MODE_HDMI):
        backend = Windowless(mode)
        manager = controller.output
        manager._backend_factory = lambda value, backend=backend: backend
        assert manager.activate(mode) is True
        view = _main_view(controller)
        try:
            _select_reference(controller, SAMPLE_VERSES[4].reference)
            _find(view, "scripturesWorkspace").forceActiveFocus()
            before = controller.presentation.revision
            QTest.keyClick(view, Qt.Key_Return)
            QTest.qWait(120)
            assert controller.presentation.revision > before
            assert controller.presentation.reference == SAMPLE_VERSES[4].reference
            assert backend.starts == 1  # sending never restarts the output
            assert manager.mode == mode
        finally:
            view.close()
            manager.shutdown()
    controller.deleteLater()


def test_enter_updates_the_visible_output(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    controller.presentation.present(SAMPLE_VERSES[0])
    out = QQuickView()
    out.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    out.rootContext().setContextProperty("App", controller)
    out.rootContext().setContextProperty("Design", controller.design)
    out.rootContext().setContextProperty("channel", controller.presentation.channel("presentation"))
    out.setSource(QUrl.fromLocalFile(str(QML / "outputs" / "OutputWindow.qml")))
    assert out.status() == QQuickView.Status.Ready, [e.toString() for e in out.errors()]
    out.resize(640, 360)
    out.show()
    QTest.qWait(300)
    before = out.grabWindow()

    _select_reference(controller, SAMPLE_VERSES[1].reference)
    assert controller.sendSelected() is True
    QTest.qWait(250)
    after = out.grabWindow()
    assert controller.presentation.reference == SAMPLE_VERSES[1].reference
    assert before != after

    out.close()
    controller.deleteLater()


def test_send_selected_is_false_without_a_selection(qapp, data_dir: Path) -> None:
    controller = _controller(data_dir)
    before = controller.presentation.revision
    assert controller.sendSelected() is False
    assert controller.presentation.revision == before
    controller.deleteLater()
