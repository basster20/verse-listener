"""Public service facade: the integration boundary for host applications.

``AudioChannelService`` ties together device discovery, multichannel
capture, per-channel analysis, channel testing, isolated monitoring,
selection/routing and format conversion behind ONE simple API:

    service = AudioChannelService(config)
    service.open(device)             # one managed capture stream
    service.get_channel_metrics()    # live per-channel meters
    service.start_channel_test(0)    # operator tests Channel 1
    service.start_monitoring()       # listen to it in isolation
    service.stop_channel_test()
    consumer = service.add_audio_consumer()   # or callback-based
    service.select_channel(0)        # lead-speaker channel (0-based)
    packet = consumer.get_packet()   # mono PCM16 16 kHz
    service.close()

Threading model
---------------
* PortAudio callback thread: copies buffers into a bounded queue. Nothing
  else happens there.
* One processing worker thread: analysis, channel extraction, monitoring
  feed, resampling, PCM16 conversion and fan-out to consumer queues.
* One dispatcher thread (created lazily): invokes user callbacks for
  packets and selection events OUTSIDE both the callback and worker
  threads.
* GUI/operator threads: call ``select_channel`` and control methods.  The
  actual routing mutation is executed by the worker via a command queue,
  synchronised with a completion event, so routing state is never mutated
  unsafely and stale buffered audio from the previous selection is flushed
  in order.

Channel selection safety: on every switch the service (a) increments the
selection generation, (b) flushes pending packets from every consumer queue
(counted in diagnostics, never silently), (c) pushes a selection event, and
(d) resets the resampler state so no filter tail of the old selection leaks
into the new selection's output.
"""
from __future__ import annotations

import queue
import threading
import time
from dataclasses import dataclass, field, replace
from typing import Any, Callable, Dict, List, Optional, Union

import numpy as np

from . import __version__
from .audio_converter import StreamingAudioConverter
from .channel_analyzer import ChannelAnalyzer
from .channel_monitor import IsolatedChannelMonitor
from .channel_router import ChannelRouter
from .capture import CaptureState, MultichannelCapture
from .configuration import ChannelRouterConfig
from .devices import DeviceRegistry, get_default_input_device
from .exceptions import (
    AudioChannelError,
    CaptureError,
    ChannelTestError,
    ConfigurationError,
    DeviceNotFoundError,
    InvalidChannelSelectionError,
    MonitoringError,
    NoInputDeviceError,
    ServiceStateError,
)
from .models import (
    AudioPacket,
    ChannelInfo,
    ChannelMetrics,
    DeviceInfo,
    SelectionEvent,
    TestState,
)

__all__ = ["AudioChannelService", "AudioConsumer", "SessionInfo", "ServiceState"]

import enum


class ServiceState(enum.Enum):
    CLOSED = "closed"
    RUNNING = "running"
    ERROR = "error"


@dataclass(frozen=True)
class SessionInfo:
    """Description of the active capture session (returned by ``open``)."""

    device: DeviceInfo
    channels: int
    samplerate: int
    dtype: str
    blocksize: int

    def to_dict(self) -> dict:
        out = self.device.to_dict()
        out.update(
            {
                "channels": self.channels,
                "samplerate": self.samplerate,
                "dtype": self.dtype,
                "blocksize": self.blocksize,
                "output_samplerate": 16000,
                "output_dtype": "int16",
            }
        )
        return out


@dataclass
class _Command:
    kind: str
    payload: Any = None
    done: threading.Event = field(default_factory=threading.Event)
    result: Any = None
    error: Optional[BaseException] = None


class AudioConsumer:
    """Bounded subscription to the mono PCM16 ASR output stream.

    Two usage modes:

    * **polling** (default): call :meth:`get_packet` from the host
      application's own thread;
    * **callback**: pass ``on_packet`` / ``on_event``; they are invoked from
      the service dispatcher thread (never the real-time or worker
      threads), so they must return quickly.

    The queue is strictly bounded.  On overflow the default policy drops
    the oldest packets (keeping latency low, matching live-service needs);
    ``drop_oldest=False`` drops new packets instead.  Either way, dropped
    packets are counted in :attr:`stats`.
    """

    def __init__(
        self,
        queue_size: int = 64,
        drop_oldest: bool = True,
        on_packet: Optional[Callable[[AudioPacket], None]] = None,
        on_event: Optional[Callable[[SelectionEvent], None]] = None,
        notify: Optional[Callable[[], None]] = None,
    ):
        if queue_size < 1:
            raise ValueError("queue_size must be >= 1")
        self._queue: "queue.Queue" = queue.Queue(maxsize=queue_size)
        self.drop_oldest = bool(drop_oldest)
        self.on_packet = on_packet
        self.on_event = on_event
        self._notify = notify
        self.closed = False
        self.last_event: Optional[SelectionEvent] = None
        self._lock = threading.RLock()
        # stats
        self.offered = 0
        self.dropped = 0
        self.flushed = 0
        self.delivered = 0
        self.callback_errors = 0

    # -- worker side -----------------------------------------------------
    def offer(self, item: Union[AudioPacket, SelectionEvent]) -> None:
        if self._offer(item) and self._notify is not None and self.has_callbacks:
            self._notify()

    def _offer(self, item: Union[AudioPacket, SelectionEvent]) -> bool:
        with self._lock:
            if self.closed:
                return False
            try:
                self._queue.put_nowait(item)
                self.offered += 1
                return True
            except queue.Full:
                pass
            if self.drop_oldest:
                dropped = 0
                for _ in range(2):
                    try:
                        self._queue.get_nowait()
                        dropped += 1
                    except queue.Empty:
                        break
                    try:
                        self._queue.put_nowait(item)
                        self.dropped += dropped
                        self.offered += 1
                        return True
                    except queue.Full:
                        continue
            self.dropped += 1
            return False

    def flush(self) -> int:
        """Drop all queued packets (returns how many were discarded).

        Used on selection switches so buffered audio from the previous
        selection never enters the new selection's stream.  Discards are
        counted, never silent.
        """
        with self._lock:
            count = 0
            while True:
                try:
                    self._queue.get_nowait()
                    count += 1
                except queue.Empty:
                    break
            self.flushed += count
            return count

    # -- host side ---------------------------------------------------------
    def get_packet(self, timeout: Optional[float] = None) -> AudioPacket:
        """Return the next output packet (raises ``queue.Empty`` on timeout).

        Selection events encountered while polling are stored in
        :attr:`last_event` and skipped, so this call always returns audio.
        """
        deadline = None if timeout is None else time.monotonic() + timeout
        while True:
            remaining = (
                None if deadline is None else max(0.0, deadline - time.monotonic())
            )
            item = self._queue.get(timeout=remaining)
            if isinstance(item, SelectionEvent):
                self.last_event = item
                continue
            self.delivered += 1
            return item

    def pending(self) -> int:
        return self._queue.qsize()

    @property
    def has_callbacks(self) -> bool:
        return self.on_packet is not None or self.on_event is not None

    # -- dispatcher side ----------------------------------------------------
    def dispatch(self, item: Union[AudioPacket, SelectionEvent]) -> None:
        try:
            if isinstance(item, SelectionEvent):
                self.last_event = item
                if self.on_event is not None:
                    self.on_event(item)
            else:
                self.delivered += 1
                if self.on_packet is not None:
                    self.on_packet(item)
        except Exception:
            self.callback_errors += 1

    def stats(self) -> dict:
        with self._lock:
            return {
                "pending": self._queue.qsize(),
                "queue_capacity": self._queue.maxsize,
                "drop_oldest": self.drop_oldest,
                "offered": self.offered,
                "delivered": self.delivered,
                "dropped": self.dropped,
                "flushed": self.flushed,
                "callback_errors": self.callback_errors,
                "closed": self.closed,
            }

    def close(self) -> None:
        with self._lock:
            self.closed = True


class AudioChannelService:
    """Facade over the complete audio-channel discovery/test/select/route
    pipeline.  See the module docstring for the threading model.

    Parameters
    ----------
    config:
        :class:`ChannelRouterConfig` (validated).  ``None`` uses defaults.
    backend:
        Device backend (injectable simulated backend for tests; defaults to
        SoundDevice).
    stream_factory:
        Input-stream factory (tests inject simulated streams).
    output_factory:
        Monitoring output-stream factory (tests inject simulated streams).
    """

    def __init__(
        self,
        config: Optional[ChannelRouterConfig] = None,
        backend: Optional[Any] = None,
        stream_factory: Optional[Callable] = None,
        output_factory: Optional[Callable] = None,
    ):
        self._config = (config or ChannelRouterConfig()).copy()
        self._config.validate()
        self._registry = DeviceRegistry(backend=backend)
        self._stream_factory = stream_factory
        self._output_factory = output_factory

        self._state = ServiceState.CLOSED
        self._state_lock = threading.RLock()
        self._session: Optional[SessionInfo] = None
        self._capture: Optional[MultichannelCapture] = None
        self._analyzer: Optional[ChannelAnalyzer] = None
        self._router: Optional[ChannelRouter] = None
        self._converter: Optional[StreamingAudioConverter] = None
        self._monitor = IsolatedChannelMonitor(
            buffer_seconds=self._config.monitoring_buffer_seconds,
            output_factory=output_factory,
        )
        self._test_state = TestState()
        self._test_lock = threading.Lock()

        self._consumers: List[AudioConsumer] = []
        self._selection_listeners: List[Callable[[SelectionEvent], None]] = []

        self._commands: "queue.Queue[_Command]" = queue.Queue()
        self._worker: Optional[threading.Thread] = None
        self._dispatcher: Optional[threading.Thread] = None
        self._dispatch_stop = threading.Event()
        # Set by offer() whenever a callback consumer has new work, so the
        # dispatcher sleeps instead of polling every 5 ms.
        self._dispatch_wakeup = threading.Event()
        # Set by close(); the reconnect backoff waits on it so shutdown and
        # queued selection commands are not stuck behind a sleep.
        self._close_event = threading.Event()
        self._closing = False

        self._packet_sequence = 0
        self._converter_generation = 0
        self._worker_last_epoch = 0
        self._epoch_discontinuity = False
        self._reconnect_attempts = 0
        self._last_error: Optional[str] = None
        self._switch_events_emitted = 0
        # worker diagnostics
        self._worker_stats = {
            "blocks_processed": 0,
            "packets_emitted": 0,
            "errors": 0,
            "last_error": None,
            "processing_time_total": 0.0,
            "processing_time_max": 0.0,
            "latency_min": None,
            "latency_max": None,
            "latency_total": 0.0,
            "latency_samples": 0,
            "reconnects": 0,
        }
        self._opened_at = 0.0

    # ==================================================================
    # Device management
    # ==================================================================
    def list_input_devices(self, probe_rates: bool = False) -> List[DeviceInfo]:
        """Enumerate available audio input devices and capabilities."""
        return self._registry.list_input_devices(probe_rates=probe_rates)

    def list_output_devices(self) -> List[DeviceInfo]:
        """Enumerate audio output devices (for isolated monitoring)."""
        return self._registry.list_output_devices()

    @property
    def state(self) -> ServiceState:
        return self._state

    @property
    def last_error(self) -> Optional[str]:
        return self._last_error

    @property
    def config(self) -> ChannelRouterConfig:
        return self._config

    # ==================================================================
    # Lifecycle
    # ==================================================================
    def open(
        self,
        device: Union[int, DeviceInfo, None] = None,
        samplerate: Optional[int] = None,
        channels: Optional[int] = None,
        blocksize: Optional[int] = None,
        dtype: Optional[str] = None,
    ) -> SessionInfo:
        """Open one physical input device with one managed capture stream.

        Device resolution order (never silently substitutes another device):

        1. the ``device`` argument (index or DeviceInfo);
        2. the device persisted in the configuration (resolved by index and
           fingerprint);
        3. the system default input device (only when nothing was saved).

        ``channels`` defaults to every input channel the device exposes.
        The configuration's ``selected_channel`` is restored and validated;
        an invalid saved channel raises (it is never silently ignored).
        """
        with self._state_lock:
            if self._state == ServiceState.RUNNING:
                raise ServiceStateError("service is already open; call close() first")
            cfg = self._config
            if isinstance(device, DeviceInfo):
                device_info = device
            elif isinstance(device, int):
                device_info = self._registry.get_input_device(device)
            elif device is None and (
                cfg.input_device_index is not None or cfg.input_device_name
            ):
                device_info = self._registry.resolve_device(
                    cfg.input_device_index,
                    cfg.input_device_name,
                    cfg.input_hostapi,
                )
            else:
                device_info = get_default_input_device(self._registry)

            rate = (
                samplerate
                if samplerate is not None
                else cfg.capture_sample_rate
            )
            rate = int(rate) if rate is not None else int(device_info.default_samplerate)
            n_channels = int(channels) if channels is not None else device_info.max_input_channels
            block = blocksize if blocksize is not None else cfg.capture_blocksize
            use_dtype = dtype if dtype is not None else cfg.capture_dtype

            effective = self._registry.validate_capture_config(
                device_info, rate, n_channels, use_dtype
            )

            self._capture = MultichannelCapture(
                device_index=device_info.index,
                samplerate=effective["samplerate"],
                channels=effective["channels"],
                dtype=use_dtype,
                blocksize=block,
                queue_blocks=cfg.capture_queue_blocks,
                stream_factory=self._stream_factory,
                max_callback_errors=cfg.max_callback_errors,
            )
            self._analyzer = ChannelAnalyzer(n_channels, cfg)
            self._router = ChannelRouter(n_channels)
            for listener in self._selection_listeners:
                self._router.add_listener(listener)
            self._converter = StreamingAudioConverter(
                effective["samplerate"], cfg.output_sample_rate, cfg.output_dtype
            )
            self._session = SessionInfo(
                device=device_info,
                channels=n_channels,
                samplerate=effective["samplerate"],
                dtype=use_dtype,
                blocksize=block,
            )
            # Restore persisted selection BEFORE the worker starts (validating,
            # never silently ignoring an out-of-range channel).
            if cfg.selected_channel is not None:
                if cfg.selected_channel >= n_channels:
                    raise InvalidChannelSelectionError(
                        f"configured selected_channel {cfg.selected_channel} "
                        f"is out of range for {n_channels} channel(s)",
                        details={"configured": cfg.selected_channel,
                                 "channel_count": n_channels},
                    )
                self._router.select(cfg.selected_channel)

        try:
            self._capture.start()
        except CaptureError as exc:
            self._state = ServiceState.ERROR
            self._last_error = str(exc)
            raise

        self._closing = False
        self._close_event.clear()
        self._opened_at = time.monotonic()
        self._worker_last_epoch = self._capture.epoch
        self._state = ServiceState.RUNNING
        self._last_error = None
        self._worker = threading.Thread(
            target=self._worker_loop, name="vsl-audio-worker", daemon=True
        )
        self._worker.start()
        return self._session

    def close(self) -> None:
        """Stop capture, flush threads and release all resources (idempotent)."""
        with self._state_lock:
            if self._state == ServiceState.CLOSED and self._worker is None:
                return
            self._closing = True
        self._close_event.set()
        self._dispatch_stop.set()
        self._dispatch_wakeup.set()
        worker = self._worker
        if worker is not None:
            worker.join(timeout=5.0)
        self._monitor.stop()
        self._stop_dispatcher()
        with self._state_lock:
            for consumer in self._consumers:
                consumer.close()
            self._consumers = []
            if self._capture is not None:
                try:
                    self._capture.stop()
                except Exception:
                    pass
            self._worker = None
            self._dispatcher = None
            self._test_state = TestState()
            self._state = ServiceState.CLOSED

    def __enter__(self) -> "AudioChannelService":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # ==================================================================
    # Channel inspection
    # ==================================================================
    @property
    def session(self) -> Optional[SessionInfo]:
        return self._session

    @property
    def channel_count(self) -> int:
        self._require_open()
        return self._session.channels

    @property
    def channel_infos(self) -> List[ChannelInfo]:
        """Human-facing channel list (one-based numbers in metadata)."""
        self._require_open()
        cfg = self._config
        return [
            ChannelInfo(
                index=i,
                number=i + 1,
                label=cfg.channel_labels.get(i, f"Channel {i + 1}"),
                available=True,
            )
            for i in range(self._session.channels)
        ]

    def get_channel_metrics(self) -> Dict[int, ChannelMetrics]:
        """Live per-channel metrics snapshot (thread-safe, non-blocking)."""
        if self._analyzer is None or self._state == ServiceState.CLOSED:
            return {}
        return self._analyzer.get_metrics()

    def get_channel_metrics_by_number(self) -> Dict[int, ChannelMetrics]:
        """Same snapshot keyed by one-based channel number (UI convenience)."""
        return {m.number: m for m in self.get_channel_metrics().values()}

    def _require_open(self) -> None:
        if self._state != ServiceState.RUNNING:
            raise ServiceStateError(
                f"operation requires an open session (state: {self._state.value})"
            )

    # ==================================================================
    # Channel testing
    # ==================================================================
    def start_channel_test(self, channel_index: int) -> TestState:
        """Begin testing one channel (does NOT affect ASR routing).

        A channel being tested never enters the recognition stream; testing
        works with or without a selected channel.
        """
        self._require_open()
        if not isinstance(channel_index, int) or isinstance(channel_index, bool):
            raise InvalidChannelSelectionError(
                f"channel index must be an integer, got {channel_index!r}"
            )
        if channel_index < 0 or channel_index >= self._session.channels:
            raise InvalidChannelSelectionError(
                f"channel index {channel_index} out of range "
                f"(0..{self._session.channels - 1})",
                details={"channel": channel_index,
                         "channel_count": self._session.channels},
            )
        with self._test_lock:
            self._test_state = TestState(
                active=True,
                channel_index=channel_index,
                started_at=time.time(),
                monitoring_active=self._monitor.is_running,
            )
        if self._config.monitoring_enabled and not self._monitor.is_running:
            self.start_monitoring()
        return self.test_state

    def stop_channel_test(self) -> TestState:
        """Stop the active channel test (also stops monitoring)."""
        if self._monitor.is_running:
            self.stop_monitoring()
        with self._test_lock:
            self._test_state = TestState(
                active=False,
                channel_index=self._test_state.channel_index,
                started_at=self._test_state.started_at,
            )
        return self.test_state

    @property
    def test_state(self) -> TestState:
        with self._test_lock:
            state = replace(
                self._test_state,
                monitoring_active=self._monitor.is_running,
                error=self._monitor.last_error
                if self._monitor.state.value == "error"
                else self._test_state.error,
            )
            return state

    # ==================================================================
    # Isolated monitoring
    # ==================================================================
    def start_monitoring(self, output_device: Union[int, None] = None) -> None:
        """Listen to the channel under test through an output device.

        Requires an active channel test.  Use HEADPHONES when testing live
        microphones: speakers create acoustic feedback into the microphones
        under test.
        """
        self._require_open()
        test = self.test_state
        if not test.active or test.channel_index is None:
            raise ChannelTestError(
                "start a channel test before monitoring "
                "(monitoring plays the channel under test)"
            )
        device_index = (
            output_device
            if output_device is not None
            else self._config.monitoring_output_device
        )
        device_is_input = False
        if device_index is not None:
            try:
                raw = self._registry._backend.query_devices()
                if 0 <= device_index < len(raw):
                    device_is_input = int(
                        raw[device_index].get("max_input_channels", 0) or 0
                    ) > 0
            except Exception:
                device_is_input = False
        try:
            self._monitor.start(
                sample_rate=self._session.samplerate,
                channel=test.channel_index,
                device=device_index,
                device_is_input=device_is_input,
            )
        except MonitoringError:
            raise
        with self._test_lock:
            self._test_state = replace(self._test_state, monitoring_active=True)

    def stop_monitoring(self) -> None:
        """Stop isolated listening (input capture is unaffected)."""
        self._monitor.stop()
        with self._test_lock:
            self._test_state = replace(self._test_state, monitoring_active=False)

    @property
    def monitoring_diagnostics(self) -> dict:
        return self._monitor.diagnostics()

    # ==================================================================
    # Selection and routing
    # ==================================================================
    def select_channel(self, channel_index: Optional[int]) -> SelectionEvent:
        """Designate the lead-speaker listening channel (zero-based index).

        The switch is executed by the processing worker (synchronised via a
        command queue), so it is thread-safe and atomic with respect to the
        audio stream: pending old-selection packets are flushed from every
        consumer, a selection event is emitted, and only audio from the new
        channel is routed afterwards.
        """
        self._require_open()
        command = _Command(kind="select", payload=channel_index)
        self._commands.put(command)
        if not command.done.wait(timeout=5.0):
            raise ServiceStateError(
                "channel selection timed out (worker not responding)"
            )
        if command.error is not None:
            raise command.error
        return command.result

    def clear_selection(self) -> SelectionEvent:
        """Disable routing: no channel is delivered to the ASR interface."""
        return self.select_channel(None)

    @property
    def selected_channel(self) -> Optional[int]:
        return self._router.selected_channel if self._router else None

    @property
    def selection_generation(self) -> int:
        return self._router.generation if self._router else 0

    def subscribe_selection_events(
        self, listener: Callable[[SelectionEvent], None]
    ) -> Callable[[], None]:
        """Subscribe to selection-change notifications.

        Returns an unsubscribe callable.  Listeners are invoked in the
        thread calling ``select_channel`` (typically the GUI thread); keep
        them fast, or use ``add_audio_consumer(on_event=...)`` to receive
        events on the dispatcher thread instead.
        """
        with self._state_lock:
            self._selection_listeners.append(listener)
            if self._router is not None:
                self._router.add_listener(listener)

        def unsubscribe() -> None:
            with self._state_lock:
                if listener in self._selection_listeners:
                    self._selection_listeners.remove(listener)
            if self._router is not None:
                # router listeners list is rebuilt on open; remove best-effort
                try:
                    self._router._listeners.remove(listener)
                except (ValueError, AttributeError):
                    pass

        return unsubscribe

    # ==================================================================
    # ASR output interface
    # ==================================================================
    def add_audio_consumer(
        self,
        on_packet: Optional[Callable[[AudioPacket], None]] = None,
        on_event: Optional[Callable[[SelectionEvent], None]] = None,
        queue_size: Optional[int] = None,
        drop_oldest: Optional[bool] = None,
    ) -> AudioConsumer:
        """Subscribe to the mono PCM16 output stream.

        Without callbacks the returned consumer is polled with
        ``get_packet()``.  With callbacks, packets/events are delivered on
        the dispatcher thread (never the capture callback or worker).
        """
        consumer = AudioConsumer(
            queue_size=queue_size or self._config.consumer_queue_size,
            drop_oldest=(
                self._config.consumer_drop_oldest
                if drop_oldest is None
                else drop_oldest
            ),
            on_packet=on_packet,
            on_event=on_event,
            notify=self._dispatch_wakeup.set,
        )
        with self._state_lock:
            self._consumers.append(consumer)
        if consumer.has_callbacks:
            self._ensure_dispatcher()
        return consumer

    def remove_audio_consumer(self, consumer: AudioConsumer) -> None:
        consumer.close()
        with self._state_lock:
            if consumer in self._consumers:
                self._consumers.remove(consumer)

    @property
    def output_format(self) -> Dict[str, Any]:
        """The ASR output contract (default: mono 16 kHz PCM16)."""
        return {
            "sample_rate": self._config.output_sample_rate,
            "channels": 1,
            "sample_format": f"pcm_{self._config.output_dtype}",
            "delivery": "streaming bounded-queue packets",
        }

    # ==================================================================
    # Diagnostics
    # ==================================================================
    def diagnostics(self) -> Dict[str, Any]:
        with self._state_lock:
            consumers = [c.stats() for c in self._consumers]
            router = self._router.diagnostics() if self._router else {}
            converter = self._converter.diagnostics() if self._converter else {}
            capture = self._capture.diagnostics() if self._capture else {}
        latency = self._worker_stats
        n_samples = latency["latency_samples"]
        return {
            "state": self._state.value,
            "version": __version__,
            "uptime_s": (
                max(0.0, time.monotonic() - self._opened_at)
                if self._opened_at
                else 0.0
            ),
            "session": self._session.to_dict() if self._session else None,
            "selected_channel": self.selected_channel,
            "selection_generation": self.selection_generation,
            "switch_events_emitted": self._switch_events_emitted,
            "capture": capture,
            "worker": {
                "blocks_processed": latency["blocks_processed"],
                "packets_emitted": latency["packets_emitted"],
                "errors": latency["errors"],
                "last_error": latency["last_error"],
                "processing_time_avg_s": (
                    latency["processing_time_total"] / latency["blocks_processed"]
                    if latency["blocks_processed"]
                    else 0.0
                ),
                "processing_time_max_s": latency["processing_time_max"],
                "pipeline_latency_min_s": latency["latency_min"],
                "pipeline_latency_avg_s": (
                    latency["latency_total"] / n_samples if n_samples else None
                ),
                "pipeline_latency_max_s": latency["latency_max"],
                "latency_samples": n_samples,
                "reconnects": latency["reconnects"],
            },
            "router": router,
            "converter": converter,
            "monitor": self._monitor.diagnostics(),
            "test": self.test_state.to_dict(),
            "channels": [m.to_dict() for m in self.get_channel_metrics().values()],
            "consumers": consumers,
            "output_format": self.output_format,
            "last_error": self._last_error,
        }

    # ==================================================================
    # Internal: worker thread
    # ==================================================================
    def _worker_loop(self) -> None:
        while not self._closing:
            self._drain_commands()
            capture = self._capture
            if capture is None:
                break
            try:
                block = capture.get_block(timeout=0.05)
            except queue.Empty:
                self._watchdog()
                continue
            except CaptureError:
                # Capture stopped or errored: decide whether to reconnect.
                if self._closing:
                    break
                if not self._watchdog():
                    break
                continue
            try:
                self._process_block(block)
            except Exception as exc:  # keep the pipeline alive
                self._worker_stats["errors"] += 1
                self._worker_stats["last_error"] = f"{type(exc).__name__}: {exc}"
            self._reconnect_attempts = 0
            self._watchdog()
        self._drain_commands(force=True)

    def _process_block(self, block) -> None:
        started = time.monotonic()
        epoch = self._capture.epoch
        if epoch != self._worker_last_epoch:
            # Capture restarted: resampler state is stale, mark discontinuity.
            self._worker_last_epoch = epoch
            self._converter.reset()
            self._epoch_discontinuity = True

        self._analyzer.update(block)

        # Isolated monitoring feed for the channel under test.
        with self._test_lock:
            test = self._test_state
        if test.active and test.channel_index is not None:
            if block.channels > test.channel_index:
                self._monitor.feed(
                    block.channel(test.channel_index), block.sample_rate
                )
        self._monitor.check_health()

        chunk = self._router.process_block(block)
        if chunk is not None:
            if chunk.generation != self._converter_generation:
                # Selection changed: reset resampler so the previous
                # selection's filter tail cannot leak into the new output.
                self._converter.reset()
                self._converter_generation = chunk.generation
            pcm = self._converter.process(chunk.samples)
            discontinuity = chunk.discontinuity or self._epoch_discontinuity
            if pcm.size:
                self._packet_sequence += 1
                packet = AudioPacket(
                    samples=pcm,
                    sample_rate=self._config.output_sample_rate,
                    channels=1,
                    frame_count=int(pcm.size),
                    sequence=self._packet_sequence,
                    timestamp=chunk.timestamp,
                    wall_time=chunk.wall_time,
                    source_channel_index=chunk.channel_index,
                    generation=chunk.generation,
                    discontinuity=discontinuity,
                )
                self._epoch_discontinuity = False
                with self._state_lock:
                    consumers = list(self._consumers)
                for consumer in consumers:
                    consumer.offer(packet)
                self._worker_stats["packets_emitted"] += 1
                latency = max(0.0, time.monotonic() - chunk.timestamp)
                ws = self._worker_stats
                ws["latency_min"] = (
                    latency if ws["latency_min"] is None else min(ws["latency_min"], latency)
                )
                ws["latency_max"] = (
                    latency if ws["latency_max"] is None else max(ws["latency_max"], latency)
                )
                ws["latency_total"] += latency
                ws["latency_samples"] += 1
            elif discontinuity:
                self._epoch_discontinuity = True
        elif self._epoch_discontinuity and chunk is None:
            self._epoch_discontinuity = False

        elapsed = time.monotonic() - started
        self._worker_stats["blocks_processed"] += 1
        self._worker_stats["processing_time_total"] += elapsed
        if elapsed > self._worker_stats["processing_time_max"]:
            self._worker_stats["processing_time_max"] = elapsed

    # ------------------------------------------------------------------
    def _drain_commands(self, force: bool = False) -> None:
        while True:
            try:
                command = self._commands.get_nowait()
            except queue.Empty:
                return
            try:
                if command.kind == "select":
                    command.result = self._execute_selection(command.payload)
            except BaseException as exc:
                command.error = exc
            finally:
                command.done.set()
            if not force and self._closing:
                return

    def _execute_selection(self, channel_index: Optional[int]) -> SelectionEvent:
        """Worker-side selection execution (atomic with the audio stream)."""
        event = self._router.select(channel_index)
        flushed = 0
        with self._state_lock:
            consumers = list(self._consumers)
        for consumer in consumers:
            flushed += consumer.flush()
            consumer.offer(
                replace(event, flushed_packets=consumer.flushed)
            )
        self._switch_events_emitted += 1
        return replace(event, flushed_packets=flushed)

    # ------------------------------------------------------------------
    def _watchdog(self) -> bool:
        """Health check: reconnect on capture errors/stalls.

        Returns False when the worker should give up (no reconnection
        possible or configured).
        """
        capture = self._capture
        if capture is None or self._closing:
            return False
        state = capture.state
        if state == CaptureState.RUNNING:
            age = capture.stats.last_block_monotonic
            if age and (time.monotonic() - age) > self._config.stall_timeout_s:
                state = CaptureState.ERROR  # stalled: treat as disconnected
            else:
                return True
        if state == CaptureState.STOPPED:
            return False  # orderly stop
        # ERROR / stalled: attempt reconnection
        cfg = self._config
        if not cfg.auto_reconnect:
            self._set_error(
                f"capture failed: {capture.last_error or 'stalled'} "
                "(auto-reconnect disabled)"
            )
            return False
        if self._reconnect_attempts >= cfg.reconnect_max_attempts:
            self._set_error(
                f"capture failed and {cfg.reconnect_max_attempts} reconnection "
                f"attempts exhausted: {capture.last_error}"
            )
            return False
        self._reconnect_attempts += 1
        backoff = min(0.2 * (2 ** (self._reconnect_attempts - 1)), 5.0)
        # Interruptible: close() must not wait out a 5 s backoff, and a
        # pending channel selection is executed instead of queued behind it.
        if self._close_event.wait(backoff) or self._closing:
            return False
        self._drain_commands()
        try:
            capture.restart()
            self._worker_stats["reconnects"] += 1
            return True
        except CaptureError as exc:
            # The device may have moved to another index: re-resolve by
            # fingerprint and rebuild the capture stream.
            try:
                self._reopen_capture()
                self._worker_stats["reconnects"] += 1
                return True
            except (DeviceNotFoundError, NoInputDeviceError, CaptureError):
                self._last_error = f"reconnection failed: {exc}"
                return True  # keep the loop alive; attempts are bounded

    def _reopen_capture(self) -> None:
        cfg = self._config
        session = self._session
        device_info = self._registry.resolve_device(
            session.device.index if cfg.input_device_index is None else cfg.input_device_index,
            cfg.input_device_name or session.device.name,
            cfg.input_hostapi or session.device.hostapi_name,
        )
        capture = MultichannelCapture(
            device_index=device_info.index,
            samplerate=session.samplerate,
            channels=session.channels,
            dtype=session.dtype,
            blocksize=session.blocksize,
            queue_blocks=cfg.capture_queue_blocks,
            stream_factory=self._stream_factory,
            max_callback_errors=cfg.max_callback_errors,
        )
        capture.start()
        with self._state_lock:
            old = self._capture
            self._capture = capture
        if old is not None:
            try:
                old.stop()
            except Exception:
                pass
        self._session = replace(session, device=device_info)
        # A new capture object restarts its epoch at 1, which can equal the
        # old capture's epoch.  Force the next block to reset the resampler
        # and mark a discontinuity, exactly as an in-place restart does.
        self._worker_last_epoch = -1

    def _set_error(self, message: str) -> None:
        self._last_error = message
        with self._state_lock:
            if self._state == ServiceState.RUNNING:
                self._state = ServiceState.ERROR

    # ==================================================================
    # Internal: dispatcher thread
    # ==================================================================
    def _ensure_dispatcher(self) -> None:
        with self._state_lock:
            if self._dispatcher is not None and self._dispatcher.is_alive():
                return
            self._dispatch_stop.clear()
            self._dispatch_wakeup.clear()
            self._dispatcher = threading.Thread(
                target=self._dispatcher_loop,
                name="vsl-audio-dispatcher",
                daemon=True,
            )
            self._dispatcher.start()

    def _dispatcher_loop(self) -> None:
        while not self._dispatch_stop.is_set() or self._pending_dispatch():
            if not self._pending_dispatch():
                # Clear-then-recheck: an offer() between the check above and
                # clear() is caught by the recheck, so no wakeup is lost.  The
                # timeout is only a safety net, not the delivery mechanism.
                self._dispatch_wakeup.clear()
                if not self._pending_dispatch():
                    self._dispatch_wakeup.wait(0.25)
                continue
            with self._state_lock:
                consumers = [c for c in self._consumers if c.has_callbacks]
            for consumer in consumers:
                try:
                    item = consumer._queue.get_nowait()
                except queue.Empty:
                    continue
                consumer.dispatch(item)

    def _pending_dispatch(self) -> bool:
        with self._state_lock:
            return any(c.has_callbacks and c.pending() > 0 for c in self._consumers)

    def _stop_dispatcher(self) -> None:
        self._dispatch_stop.set()
        self._dispatch_wakeup.set()
        dispatcher = self._dispatcher
        if dispatcher is not None:
            dispatcher.join(timeout=2.0)
