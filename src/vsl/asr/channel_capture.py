"""VSL adapter for the existing ``vsl_audio_channels`` capture module.

The standalone module owns multichannel discovery, capture, per-channel
analysis, channel selection/extraction and 16 kHz PCM16 conversion.  This
module only adapts its streaming consumer to the block contract VSL's one
Nemotron listener already consumes; it deliberately contains no device
discovery, channel routing or resampling of its own.
"""
from __future__ import annotations

import queue
import threading
import time
from typing import Any, Callable, Optional

from vsl_audio_channels import AudioChannelService, ChannelRouterConfig

from . import capture, trace

TARGET_RATE = capture.SAMPLE_RATE
TARGET_BLOCK = capture.BLOCK
_PCM_BYTES = TARGET_BLOCK * 2

#: PortAudio host APIs that capture through the Windows shared audio engine.
#: The engine converts every stream to the endpoint's mix format and runs the
#: driver's processing objects first, so the channels of a multichannel
#: endpoint can arrive as copies or mixes made before VSL receives them.
#: (PortAudio opens WASAPI in shared mode unless asked otherwise; the module
#: does not ask.)
SHARED_ENGINE_HOSTAPIS = frozenset({"MME", "Windows DirectSound", "Windows WASAPI"})
#: Host APIs that hand over the driver's channels without the shared engine.
DIRECT_HOSTAPIS = frozenset({"Windows WDM-KS", "ASIO"})


def input_path(hostapi: str) -> str:
    """``"shared"``, ``"direct"`` or ``""`` (unknown) for a host API name."""

    name = str(hostapi or "")
    if name in SHARED_ENGINE_HOSTAPIS:
        return "shared"
    if name in DIRECT_HOSTAPIS:
        return "direct"
    return ""


def hostapi_label(hostapi: str) -> str:
    """Short operator-facing host API name: ``Windows WASAPI`` -> ``WASAPI``."""

    name = str(hostapi or "")
    return name[len("Windows "):] if name.startswith("Windows ") else name


def _on_state(callback: Optional[Callable[..., None]], phase: str, note: str = "") -> None:
    if callback is None:
        return
    try:
        callback(phase, note)
    except Exception:  # noqa: BLE001 - diagnostics never stop capture
        pass


def channel_router_config(
    *,
    device_index: int = -1,
    device_name: str = "",
    device_hostapi: str = "",
    selected_channel: Optional[int] = None,
    capture_blocksize: Optional[int] = None,
) -> ChannelRouterConfig:
    """Build the module configuration from VSL's persisted identity.

    ``capture_blocksize`` defaults to 100 ms at the device's native rate so the
    module's 16 kHz output arrives in VSL's existing 100 ms blocks.  The
    converter remains responsible for rate conversion; VSL does not perform a
    second conversion.
    """

    explicit = int(device_index) >= 0
    block = capture_blocksize
    if block is None:
        block = 0
        if explicit:
            try:
                service = AudioChannelService()
                match = next(
                    (row for row in service.list_input_devices()
                     if row.index == int(device_index)),
                    None,
                )
                if match is not None and match.default_samplerate:
                    block = max(1, int(round(match.default_samplerate * 0.1)))
            except Exception:  # noqa: BLE001 - open() reports the real error
                block = 0
    return ChannelRouterConfig(
        input_device_index=int(device_index) if explicit else None,
        input_device_name=(device_name or None) if explicit else None,
        input_hostapi=(device_hostapi or None) if explicit else None,
        selected_channel=selected_channel,
        capture_sample_rate=None,
        capture_dtype="float32",
        capture_blocksize=int(block),
        capture_queue_blocks=32,
        output_sample_rate=TARGET_RATE,
        output_dtype="int16",
        monitoring_enabled=False,
        auto_reconnect=True,
        reconnect_max_attempts=5,
        stall_timeout_s=3.0,
        consumer_queue_size=16,
        consumer_drop_oldest=True,
    )


class ChannelCapture:
    """One production capture source backed by ``AudioChannelService``.

    The module opens exactly one multichannel input stream and extracts the
    selected channel before this adapter sees it.  The adapter coalesces the
    module's exact-rate output into VSL's established 100 ms PCM16 blocks and
    applies VSL's existing gain/noise-suppression stage before handing those
    blocks to ``NemotronListener``.
    """

    def __init__(
        self,
        *,
        device_index: int = -1,
        device_name: str = "",
        device_hostapi: str = "",
        channel_index: int = 0,
        capture_blocksize: Optional[int] = None,
        gain: float = 1.0,
        noise_suppression: bool = False,
        on_state: Optional[Callable[..., None]] = None,
        on_level: Optional[Callable[..., None]] = None,
        on_audio: Optional[Callable[[bytes], None]] = None,
        service_factory: Optional[Callable[[ChannelRouterConfig], Any]] = None,
    ) -> None:
        self.device = int(device_index)
        self.device_name = str(device_name or "")
        self.device_hostapi = str(device_hostapi or "")
        self.channel_index = int(channel_index)
        self.capture_blocksize = capture_blocksize
        self.gain = max(0.1, min(4.0, float(gain)))
        self.noise_suppression = bool(noise_suppression)
        self.active_device = self.device
        self.error: Exception | None = None
        self.reconnects = 0
        self.overflows = 0
        self.last_packet = None
        self.session = None
        self.metadata: dict = {}
        self._factory = service_factory or AudioChannelService
        self._service = None
        self._consumer = None
        self._on_state = on_state
        self._on_level = on_level
        self._on_audio = on_audio
        self._suppressor = capture.dsp.NoiseSuppressor(TARGET_RATE)
        self._closed = threading.Event()
        self._diagnostic_failures = 0
        # Runtime channel switching.  The module tags every packet with the
        # selection generation it was routed under; ``_live_generation`` is the
        # newest one seen, and ``_generation_channels`` records which channel
        # each generation this adapter requested must carry.
        self._selection_lock = threading.Lock()
        self._live_generation = 0
        self._generation_channels: dict[int, int] = {}
        self.switches = 0
        self.stale_packets = 0
        self.discarded_switch_bytes = 0

    def blocks(self, stop):
        """Yield processed mono PCM16 blocks until ``stop`` is set."""

        service = None
        try:
            config = channel_router_config(
                device_index=self.device,
                device_name=self.device_name,
                device_hostapi=self.device_hostapi,
                selected_channel=self.channel_index,
                capture_blocksize=self.capture_blocksize,
            )
            service = self._factory(config)
            self._service = service
            session = service.open()
            self.session = session
            self.device = int(session.device.index)
            self.active_device = self.device
            if self.channel_index < 0 or self.channel_index >= session.channels:
                raise RuntimeError(
                    f"selected channel {self.channel_index + 1} is unavailable; "
                    f"{session.device.name} exposes {session.channels} input channel(s)"
                )
            if service.selected_channel != self.channel_index:
                service.select_channel(self.channel_index)
            generation = getattr(service, "selection_generation", None)
            if isinstance(generation, int) and generation > 0:
                with self._selection_lock:
                    self._generation_channels[generation] = self.channel_index
            consumer = service.add_audio_consumer(queue_size=16, drop_oldest=True)
            self._consumer = consumer
            self.metadata = {
                "device": session.device.to_dict(),
                "capture_channels": session.channels,
                "capture_samplerate": session.samplerate,
                "capture_blocksize": session.blocksize,
                "capture_dtype": session.dtype,
                "selected_channel_index": self.channel_index,
                "selected_channel_number": self.channel_index + 1,
                "output_rate": TARGET_RATE,
                "output_block_samples": TARGET_BLOCK,
                "output_dtype": "int16",
                "isolation": "vsl_audio_channels.ChannelRouter before adapter",
            }
            _on_state(self._on_state, "listening", f"Channel {self.channel_index + 1}")
            pending = bytearray()
            last_reconnect = 0
            while not stop.is_set() and not self._closed.is_set():
                try:
                    packet = consumer.get_packet(timeout=0.2)
                except queue.Empty:
                    if self._closed.is_set() or stop.is_set():
                        break
                    self._check_health(service, last_reconnect)
                    last_reconnect = self.reconnects
                    continue
                generation = int(getattr(packet, "generation", 0) or 0)
                with self._selection_lock:
                    if generation < self._live_generation:
                        # Routed before a switch the module has since made:
                        # it belongs to the previous channel.  Never deliver it.
                        self.stale_packets += 1
                        continue
                    boundary = 0 < self._live_generation < generation
                    self._live_generation = generation
                    expected = self._generation_channels.get(generation)
                    if expected is None and not self.switches:
                        expected = self.channel_index
                if boundary:
                    # First packet of a new selection: the partial 100 ms block
                    # still holds the previous channel's samples and the noise
                    # gate its envelope.  Drop both so no block mixes channels.
                    self.discarded_switch_bytes += len(pending)
                    pending.clear()
                    self._suppressor.reset()
                    trace.record(
                        "channel_switch_boundary", generation=generation,
                        source_channel=packet.source_channel_index,
                    )
                self.last_packet = packet
                if expected is not None and packet.source_channel_index != expected:
                    raise RuntimeError(
                        "channel router returned channel "
                        f"{packet.source_channel_index + 1}, expected "
                        f"{expected + 1}"
                    )
                pcm = capture._apply_gain(packet.bytes, self.gain)
                if self.noise_suppression:
                    pcm = self._suppressor.process(pcm)
                pending.extend(pcm)
                while len(pending) >= _PCM_BYTES:
                    block = bytes(pending[:_PCM_BYTES])
                    del pending[:_PCM_BYTES]
                    level = capture._level(block)
                    if self._on_level is not None:
                        try:
                            self._on_level(level)
                        except Exception:  # noqa: BLE001
                            pass
                    if self._on_audio is not None:
                        try:
                            self._on_audio(block)
                        except Exception:  # noqa: BLE001
                            pass
                    trace.record(
                        "channel_block",
                        source_channel=packet.source_channel_index,
                        frames=len(block) // 2,
                        rate=TARGET_RATE,
                        packet_frames=packet.frame_count,
                        generation=packet.generation,
                    )
                    yield block
                self._check_health(service, last_reconnect)
                last_reconnect = self.reconnects
        except Exception as exc:  # noqa: BLE001 - surfaced by the listener
            self.error = exc
            raise
        finally:
            self._closed.set()
            self._consumer = None
            self._service = None
            if service is not None:
                try:
                    service.close()
                except Exception:  # noqa: BLE001 - teardown continues
                    pass

    def _check_health(self, service, last_reconnect: int) -> None:
        try:
            diagnostics = service.diagnostics()
        except Exception as exc:  # noqa: BLE001 - close may race a poll
            self._diagnostic_failures += 1
            # A service that cannot answer health checks is not a live input.
            # Surface it after ~1 s instead of appearing to listen to silence.
            if self._diagnostic_failures >= 5 and not self._closed.is_set():
                raise RuntimeError(
                    "microphone channel capture diagnostics unavailable: "
                    f"{exc}"
                ) from exc
            return
        self._diagnostic_failures = 0
        worker = diagnostics.get("worker") or {}
        self.reconnects = int(worker.get("reconnects") or 0)
        capture_stats = diagnostics.get("capture") or {}
        self.overflows = int(capture_stats.get("overflows") or 0)
        if self.reconnects != last_reconnect:
            _on_state(self._on_state, "reconnecting", "Input lost — reconnecting…")
        if str(diagnostics.get("state")) == "error":
            error = diagnostics.get("last_error") or worker.get("last_error")
            raise RuntimeError(f"microphone channel capture failed: {error}")

    def abort(self) -> None:
        """Release the module's stream and wake a blocked consumer."""

        self._closed.set()
        service = self._service
        if service is not None:
            try:
                service.close()
            except Exception:  # noqa: BLE001 - shutdown continues
                pass

    close = abort

    def select_channel(self, channel_index: int) -> dict:
        """Switch the production channel while capture runs (zero-based).

        The module performs the switch between two captured blocks: it
        flushes its queued packets of the old channel, resets its resampler
        and tags every later packet with a new selection generation.  This
        adapter then drops anything still carrying an older generation, plus
        the partial 100 ms block it was coalescing, so every block handed to
        the listener comes from exactly one channel.  Blocking for at most
        one capture block; call it off the GUI thread.
        """

        service = self._service
        session = self.session
        if service is None or session is None or self._closed.is_set():
            raise RuntimeError("channel capture is not running")
        index = int(channel_index)
        channels = int(getattr(session, "channels", 0) or 0)
        if index < 0 or index >= channels:
            raise ValueError(
                f"Channel {index + 1} is unavailable; the input exposes "
                f"{channels} channel(s)"
            )
        with self._selection_lock:
            # Counted before the module switches: its first new-generation
            # packet can reach the capture thread before the generation is
            # recorded below, and must then be taken on the module's word
            # rather than checked against the old channel.
            self.switches += 1
        event = service.select_channel(index)
        generation = int(getattr(event, "generation", 0) or 0)
        with self._selection_lock:
            if generation > 0:
                self._generation_channels[generation] = index
                # Generations older than the live one can no longer arrive.
                for old in [g for g in self._generation_channels if g < generation]:
                    del self._generation_channels[old]
            self.channel_index = index
        self.metadata["selected_channel_index"] = index
        self.metadata["selected_channel_number"] = index + 1
        trace.record("channel_switch_requested", channel=index, generation=generation)
        return {
            "channel": index,
            "generation": generation,
            "flushed_packets": int(getattr(event, "flushed_packets", 0) or 0),
        }

    def channel_metrics(self) -> dict:
        """Independent meters of every channel of the open session.

        Measured by the module on the raw multichannel blocks, before any
        channel is extracted, so they show which microphone each channel
        carries while the selected one is being transcribed.
        """

        service = self._service
        if service is None:
            return {}
        return service.get_channel_metrics()

    def set_noise_suppression(self, enabled: bool) -> None:
        value = bool(enabled)
        if value == self.noise_suppression:
            return
        self.noise_suppression = value
        self._suppressor.reset()

    def diagnostics(self) -> dict:
        switching = {
            "switches": self.switches,
            "live_generation": self._live_generation,
            "stale_packets_dropped": self.stale_packets,
            "switch_bytes_discarded": self.discarded_switch_bytes,
        }
        service = self._service
        if service is None:
            return {**self.metadata, **switching}
        try:
            return {**self.metadata, **switching, "module": service.diagnostics()}
        except Exception:  # noqa: BLE001
            return {**self.metadata, **switching}


__all__ = [
    "DIRECT_HOSTAPIS",
    "SHARED_ENGINE_HOSTAPIS",
    "ChannelCapture",
    "channel_router_config",
    "hostapi_label",
    "input_path",
]
