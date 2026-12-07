"""The NDI sender: one worker thread, one frame slot, no backlog.

The GUI thread never calls NDI. It pushes the newest frame into a single slot
(``push``); the worker takes it, submits it, and drops anything that was
superseded meanwhile. A slow receiver or a slow send therefore costs frames, not
memory and not UI responsiveness.

The backend is injected so unit tests can exercise the lifecycle, pacing and
format contract without the NDI runtime, and so the real runtime stays isolated
in :class:`RuntimeNdiBackend`.
"""

from __future__ import annotations

import threading
import time
from dataclasses import asdict, dataclass
from typing import Callable, Protocol

from .frame import FPS_NTSC, Frame

DEFAULT_SOURCE_NAME = "LVX"
#: The default before the LVX rename. A saved name equal to it was never
#: chosen by the operator, so it follows the new default.
LEGACY_DEFAULT_SOURCE_NAME = "VSL"
MAX_SOURCE_NAME = 48

STATE_STOPPED = "stopped"
STATE_STARTING = "starting"
STATE_SENDING = "sending"
STATE_RECONNECTING = "reconnecting"
STATE_ERROR = "error"


def sanitize_source_name(name: str | None) -> str:
    """Return a name NDI can advertise, or the default when nothing usable is left."""

    text = "".join(ch for ch in str(name or "") if ch.isprintable())
    text = " ".join(text.split())[:MAX_SOURCE_NAME].strip()
    return text or DEFAULT_SOURCE_NAME


def probe_availability() -> tuple[bool, str]:
    """Is the binding importable and will the runtime initialise?"""

    try:
        import NDIlib  # noqa: F401
    except Exception as exc:  # noqa: BLE001 - absence is a normal state
        return False, (
            "ndi-python is not installed. Install the optional extra "
            "(pip install 'vsl-native[ndi]') and the NDI runtime."
        ) + (f" ({exc})" if str(exc) else "")
    try:
        if not NDIlib.initialize():
            return False, "The NDI runtime refused to initialise."
        NDIlib.destroy()
    except Exception as exc:  # noqa: BLE001 - missing runtime DLLs land here
        return False, f"The NDI runtime is unavailable: {exc}"
    return True, ""


class NdiBackend(Protocol):
    """The slice of NDI the sender needs."""

    def open(self, name: str, fps_n: int, fps_d: int) -> None:  # pragma: no cover - protocol
        ...

    def submit(self, frame: Frame) -> None:  # pragma: no cover - protocol
        ...

    def close(self) -> None:  # pragma: no cover - protocol
        ...


class RuntimeNdiBackend:
    """Real NDI sender through ``ndi-python``.

    BGRA progressive frames, synthesised timecode, video clock on, audio off —
    the standard NDI wire format, sent through the official
    runtime.
    """

    def __init__(self) -> None:
        self._ndi = None
        self._sender = None
        self._video = None
        self.width = 0
        self.height = 0
        self.sent = 0
        self._buffer = None
        self._frame: Frame | None = None

    def open(self, name: str, fps_n: int, fps_d: int) -> None:
        import NDIlib as ndi

        if not ndi.initialize():
            raise RuntimeError("The NDI runtime refused to initialise.")
        self._ndi = ndi
        settings = ndi.SendCreate()
        settings.ndi_name = name
        settings.groups = ""
        settings.clock_video = True
        settings.clock_audio = False
        sender = ndi.send_create(settings)
        if sender is None:
            ndi.destroy()
            self._ndi = None
            raise RuntimeError("The NDI runtime refused to create a sender.")
        self._sender = sender
        video = ndi.VideoFrameV2()
        video.FourCC = ndi.FOURCC_VIDEO_TYPE_BGRA
        video.frame_format_type = ndi.FRAME_FORMAT_TYPE_PROGRESSIVE
        video.frame_rate_N = int(fps_n)
        video.frame_rate_D = int(fps_d)
        video.timecode = ndi.SEND_TIMECODE_SYNTHESIZE
        self._video = video

    def submit(self, frame: Frame) -> None:
        ndi = self._ndi
        video = self._video
        if ndi is None or video is None or self._sender is None:
            raise RuntimeError("NDI sender is not open.")
        # ndi-python takes a numpy array (its pybind signature is ArrayLike of
        # uint8) and keeps a pointer to it for the synchronous send call, so the
        # array is held here as well as on the frame object. The array is a view
        # of the frame's pixels (often the QImage's own buffer), so the frame
        # that owns that memory is held for exactly as long as the array.
        import numpy as np

        buffer = np.frombuffer(frame.data, dtype=np.uint8).reshape(frame.height, frame.stride)
        self._frame = frame
        self._buffer = buffer
        video.data = buffer
        video.xres = frame.width
        video.yres = frame.height
        video.line_stride_in_bytes = frame.stride
        video.picture_aspect_ratio = frame.width / frame.height if frame.height else 16 / 9
        ndi.send_send_video_v2(self._sender, video)
        self.width, self.height = frame.width, frame.height
        self.sent += 1

    def close(self) -> None:
        ndi = self._ndi
        sender = self._sender
        self._sender = None
        self._video = None
        self._buffer = None
        self._frame = None
        if ndi is not None and sender is not None:
            try:
                ndi.send_destroy(sender)
            except Exception:  # noqa: BLE001 - teardown must not raise
                pass
        if ndi is not None:
            try:
                ndi.destroy()
            except Exception:  # noqa: BLE001
                pass
        self._ndi = None


@dataclass
class SenderStats:
    state: str = STATE_STOPPED
    source_name: str = DEFAULT_SOURCE_NAME
    frames_submitted: int = 0
    frames_superseded: int = 0
    submit_ms_last: float = 0.0
    submit_ms_max: float = 0.0
    fps: float = 0.0
    width: int = 0
    height: int = 0
    last_submit_ns: int = 0
    last_grabbed_ns: int = 0
    last_revision: int = 0
    error: str = ""

    def as_dict(self) -> dict:
        return asdict(self)


class NdiSender:
    """Owns the sender lifecycle on a worker thread."""

    def __init__(
        self,
        backend_factory: Callable[[], NdiBackend] = RuntimeNdiBackend,
        *,
        keepalive_s: float = 1.0,
        fps_n: int = FPS_NTSC[0],
        fps_d: int = FPS_NTSC[1],
        diagnostics=None,
    ) -> None:
        self._backend_factory = backend_factory
        self._diagnostics = diagnostics
        self._keepalive = max(0.05, float(keepalive_s))
        self._fps_n = fps_n
        self._fps_d = fps_d
        self._lock = threading.Lock()
        self._condition = threading.Condition(self._lock)
        self._pending: Frame | None = None
        self._keepalive_enabled = True
        self._stop = threading.Event()
        self._ready = threading.Event()
        self._thread: threading.Thread | None = None
        self._stats = SenderStats()
        self._window_start = 0.0
        self._window_frames = 0

    # ------------------------------------------------------------------ state

    @property
    def running(self) -> bool:
        thread = self._thread
        return thread is not None and thread.is_alive()

    def stats(self) -> SenderStats:
        with self._lock:
            return SenderStats(**self._stats.as_dict())

    @property
    def source_name(self) -> str:
        with self._lock:
            return self._stats.source_name

    # -------------------------------------------------------------- lifecycle

    def start(self, name: str | None = None, timeout: float = 3.0) -> bool:
        """Create the sender. Returns False with ``stats().error`` set on failure."""

        with self._lock:
            if self._thread is not None:
                return True
            self._pending = None
            self._stop.clear()
            self._ready.clear()
            self._window_start = time.monotonic()
            self._window_frames = 0
            self._stats = SenderStats(
                state=STATE_STARTING,
                source_name=sanitize_source_name(name if name is not None else self._stats.source_name),
            )
            self._thread = threading.Thread(target=self._run, name="vsl-ndi", daemon=True)
            self._thread.start()
        self._ready.wait(timeout)
        with self._lock:
            return self._stats.state in (STATE_SENDING, STATE_STARTING) and not self._stats.error

    def stop(self, timeout: float = 3.0) -> None:
        with self._lock:
            thread = self._thread
            self._stop.set()
            self._condition.notify_all()
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout)
            if thread.is_alive():
                with self._lock:
                    self._stats.error = "The NDI sender thread did not stop."
                    self._stats.state = STATE_ERROR
        with self._lock:
            self._pending = None

    # ----------------------------------------------------------------- frames

    def push(self, frame: Frame) -> bool:
        """Offer the newest frame; an unconsumed older frame is superseded.

        Returns ``True`` when this frame became the pending submission.  The
        older frame is explicitly counted as superseded, not silently lost.
        """

        with self._condition:
            superseded = self._pending is not None
            if superseded:
                self._stats.frames_superseded += 1
            self._pending = frame
            self._condition.notify()
        self._record("ndi_frame_enqueued", frame, superseded=superseded)
        return True

    def _record(self, event: str, frame: Frame, **fields) -> None:
        service = self._diagnostics
        if service is None:
            return
        try:
            service.record(
                event, at_ns=time.perf_counter_ns(),
                revision=int(getattr(frame, "revision", 0) or 0),
                width=int(getattr(frame, "width", 0) or 0),
                height=int(getattr(frame, "height", 0) or 0),
                grabbedAtNs=int(getattr(frame, "grabbed_ns", 0) or 0),
                mode="ndi", **fields,
            )
        except Exception:  # noqa: BLE001 - diagnostics must not affect NDI
            pass

    def set_keepalive_enabled(self, enabled: bool) -> None:
        """Allow or forbid resubmitting the last frame while no new one arrives."""

        with self._lock:
            self._keepalive_enabled = bool(enabled)

    # ---------------------------------------------------------------- worker

    def _run(self) -> None:
        backend: NdiBackend | None = None
        last_frame: Frame | None = None
        last_submit = 0.0
        try:
            try:
                backend = self._backend_factory()
                backend.open(self._stats.source_name, self._fps_n, self._fps_d)
            except Exception as exc:  # noqa: BLE001 - surfaced as an error state
                with self._lock:
                    self._stats.error = str(exc) or exc.__class__.__name__
                    self._stats.state = STATE_ERROR
                self._ready.set()
                if backend is not None:
                    try:
                        backend.close()
                    except Exception:  # noqa: BLE001
                        pass
                return
            with self._lock:
                self._stats.state = STATE_SENDING
                self._stats.error = ""
            self._ready.set()

            while not self._stop.is_set():
                with self._condition:
                    if self._pending is None:
                        self._condition.wait(self._keepalive)
                    frame, self._pending = self._pending, None
                now = time.monotonic()
                if frame is None:
                    # Keep a static slide alive for receivers without re-rendering
                    # or re-grabbing: the same buffer goes out again. This is
                    # disabled when the render pipeline has failed, so NDI never
                    # keeps transmitting a stale frame while reporting health.
                    with self._lock:
                        keepalive_enabled = self._keepalive_enabled
                    if not keepalive_enabled:
                        continue
                    if last_frame is None or (now - last_submit) < self._keepalive:
                        continue
                    frame = last_frame
                began = time.perf_counter()
                try:
                    backend.submit(frame)
                except Exception as exc:  # noqa: BLE001 - keep the service honest
                    with self._lock:
                        self._stats.error = str(exc) or exc.__class__.__name__
                        self._stats.state = STATE_ERROR
                    break
                took = (time.perf_counter() - began) * 1000.0
                self._record("ndi_frame_accepted", frame, submitMs=round(took, 3),
                             keepalive=bool(frame is last_frame))
                last_frame = frame
                last_submit = time.monotonic()
                with self._lock:
                    self._stats.frames_submitted += 1
                    self._stats.submit_ms_last = took
                    self._stats.submit_ms_max = max(self._stats.submit_ms_max, took)
                    self._stats.width = frame.width
                    self._stats.height = frame.height
                    self._stats.last_submit_ns = time.perf_counter_ns()
                    self._stats.last_grabbed_ns = frame.grabbed_ns
                    self._stats.last_revision = frame.revision
                    self._window_frames += 1
                    elapsed = last_submit - self._window_start
                    if elapsed >= 1.0:
                        self._stats.fps = self._window_frames / elapsed
                        self._window_start = last_submit
                        self._window_frames = 0
        finally:
            if backend is not None:
                try:
                    backend.close()
                except Exception:  # noqa: BLE001 - teardown must not raise
                    pass
            with self._lock:
                self._thread = None
                if self._stats.state != STATE_ERROR:
                    self._stats.state = STATE_STOPPED
                self._stats.fps = 0.0
                self._pending = None
