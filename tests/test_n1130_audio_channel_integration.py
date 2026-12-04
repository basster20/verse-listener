"""VSL integration tests for the existing multichannel channel module."""

from __future__ import annotations

import json
import queue
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from vsl.asr import nemo_asr
from vsl.asr.channel_capture import ChannelCapture
from vsl.asr.service import AsrService
from vsl_audio_channels import (
    AudioBlock,
    AudioChannelService,
    AudioPacket,
    ChannelMetrics,
    ChannelRouter,
    ChannelRouterConfig,
    DeviceInfo,
)


class FakeListener:
    instances: list["FakeListener"] = []

    def __init__(self, **kwargs) -> None:
        self.kwargs = kwargs
        self.started = False
        self.running_flag = False
        FakeListener.instances.append(self)

    def start(self) -> dict:
        self.started = True
        self.running_flag = True
        return {"ok": True}

    def running(self) -> bool:
        return self.running_flag

    def stop(self, timeout: float = 20.0) -> dict:
        self.running_flag = False
        return {"ok": True, "finalized": 1}

    def set_mic_gain(self, gain: float) -> None:
        pass

    def set_noise_suppression(self, enabled: bool) -> None:
        pass


def _device(index: int, name: str, channels: int = 4,
            hostapi: str = "Windows WASAPI") -> DeviceInfo:
    return DeviceInfo(
        index=index,
        name=name,
        hostapi_name=hostapi,
        max_input_channels=channels,
        max_output_channels=0,
        default_samplerate=48000.0,
        supported_samplerates=(16000, 48000),
        is_default=index == 0,
        available=True,
    )


class FakeConsumer:
    def __init__(self, packets: list[AudioPacket]) -> None:
        self.packets = list(packets)

    def get_packet(self, timeout=None):
        if self.packets:
            return self.packets.pop(0)
        raise queue.Empty


class FakeChannelService:
    """Small host-side fake; the real extraction is covered by ChannelRouter."""

    def __init__(self, config: ChannelRouterConfig | None = None,
                 devices: list[DeviceInfo] | None = None,
                 packets: list[AudioPacket] | None = None) -> None:
        self.config = config
        self.devices = devices or [_device(0, "USB 4-Channel Mixer")]
        self.packets = packets or []
        self.session = None
        self.selected_channel = None
        self.closed = False
        self.test_channel = None
        self.test_active = False
        self.consumer = FakeConsumer(self.packets)

    def list_input_devices(self, probe_rates=False):
        return list(self.devices)

    def open(self, **kwargs):
        channels = 4
        self.session = SimpleNamespace(
            device=self.devices[0],
            channels=channels,
            samplerate=48000,
            dtype="float32",
            blocksize=4800,
        )
        self.selected_channel = (
            self.config.selected_channel if self.config is not None else None
        )
        return self.session

    @property
    def channel_count(self):
        return self.session.channels

    @property
    def selected_channel(self):
        return self._selected

    @selected_channel.setter
    def selected_channel(self, value):
        self._selected = value

    def select_channel(self, index):
        self._selected = index
        return SimpleNamespace(generation=1, new_channel=index)

    def add_audio_consumer(self, **kwargs):
        return self.consumer

    def start_channel_test(self, index):
        self.test_channel = index
        self.test_active = True
        return SimpleNamespace(active=True, channel_index=index)

    def stop_channel_test(self):
        self.test_active = False
        return SimpleNamespace(active=False)

    def get_channel_metrics(self):
        return {
            index: ChannelMetrics(
                index=index, number=index + 1, rms=0.1, peak=0.2,
                rms_db=-20.0, peak_db=-14.0, level_db=-20.0 + index,
                active=index == 1, silent=index != 1, clipping=False,
                clip_count=0, blocks_analyzed=10, last_update=time.time(),
            )
            for index in range(4)
        }

    def diagnostics(self):
        return {
            "state": "running", "last_error": None,
            "worker": {"reconnects": 0, "last_error": None},
            "capture": {"overflows": 0},
        }

    def close(self):
        self.closed = True


class ServiceFactory:
    def __init__(self, devices: list[DeviceInfo] | None = None,
                 packets: list[AudioPacket] | None = None) -> None:
        self.devices = devices
        self.packets = packets
        self.instances: list[FakeChannelService] = []

    def __call__(self, config=None):
        service = FakeChannelService(config, self.devices, self.packets)
        self.instances.append(service)
        return service


@pytest.fixture()
def ready_runtime(monkeypatch):
    monkeypatch.setattr(nemo_asr, "binary_path", lambda: __file__)
    monkeypatch.setattr(nemo_asr, "model_ready", lambda: True)


def _service(path: Path, factory: ServiceFactory) -> AsrService:
    return AsrService(listener_factory=FakeListener,
                      preference_path=path,
                      channel_service_factory=factory)


class SyntheticBackend:
    def __init__(self) -> None:
        self.raw = [{
            "name": "USB 4-Channel Mixer", "hostapi": 1,
            "max_input_channels": 4, "max_output_channels": 0,
            "default_samplerate": 48000.0, "available": True,
        }]
        self.hostapis = [{"name": "MME"}, {"name": "Windows WASAPI"}]

    def query_devices(self):
        return list(self.raw)

    def query_hostapi(self, index):
        return self.hostapis[index]

    def default_input_device(self):
        return 0

    def default_output_device(self):
        return None

    def check_input_settings(self, device, channels, samplerate, dtype):
        if channels > 4:
            raise ValueError("too many channels")

    def check_output_settings(self, *args):
        pass


class SyntheticStream:
    def __init__(self, device, channels, samplerate, blocksize, dtype, callback):
        self.channels = channels
        self.callback = callback
        self.running = False
        self.closed = False

    def start(self):
        self.running = True

    def stop(self):
        self.running = False

    def close(self):
        self.closed = True

    def push(self, samples: np.ndarray):
        self.callback(samples.astype(np.float32), samples.shape[0], {}, None)


def test_router_extracts_exact_selected_channel_samples() -> None:
    frames = 160
    signals = np.stack([
        np.linspace(-0.9, 0.9, frames, dtype=np.float32),
        np.linspace(0.7, -0.7, frames, dtype=np.float32),
        np.full(frames, 0.123, dtype=np.float32),
        np.zeros(frames, dtype=np.float32),
    ], axis=1)
    block = AudioBlock(
        samples=signals, frame_count=frames, channels=4, sample_rate=48000,
        sequence=1, timestamp=0.0, wall_time=time.time(),
    )
    router = ChannelRouter(4)
    for index in range(4):
        router.select(index)
        chunk = router.process_block(block)
        assert chunk is not None
        np.testing.assert_array_equal(chunk.samples, signals[:, index])
        assert chunk.samples.shape == (frames,)
        assert chunk.samples.dtype == np.float32
        assert not np.shares_memory(chunk.samples, signals)


def test_channel_capture_feeds_only_selected_channel_as_100ms_blocks() -> None:
    frames = 1600
    signal = np.linspace(-1200, 1200, frames, dtype=np.int16)
    packet = AudioPacket(
        samples=signal, sample_rate=16000, channels=1, frame_count=frames,
        sequence=1, source_channel_index=2, generation=1,
    )
    factory = ServiceFactory(packets=[packet])
    stop = __import__("threading").Event()
    source = ChannelCapture(
        device_index=0, device_name="USB 4-Channel Mixer",
        device_hostapi="Windows WASAPI", channel_index=2,
        capture_blocksize=4800, gain=2.0, service_factory=factory,
    )
    iterator = source.blocks(stop)
    block = next(iterator)
    assert len(block) == 3200
    samples = np.frombuffer(block, dtype=np.int16)
    assert samples.size == 1600
    np.testing.assert_array_equal(samples, np.clip(signal.astype(np.int32) * 2,
                                                   -32768, 32767).astype(np.int16))
    assert source.metadata["selected_channel_index"] == 2
    assert source.metadata["selected_channel_number"] == 3
    assert source.metadata["output_block_samples"] == 1600
    stop.set()
    list(iterator)
    assert factory.instances[0].closed


def test_real_module_selected_channel_reaches_capture_source_only() -> None:
    backend = SyntheticBackend()
    stream = SyntheticStream(None, 4, 48000, 480, "float32", lambda *a: None)

    def factory(config):
        return AudioChannelService(
            config, backend=backend,
            stream_factory=lambda *args: (setattr(stream, "callback", args[-1])
                                          or stream),
        )

    levels = np.array([0.1, 0.2, -0.3, 0.0], dtype=np.float32)
    stop = threading.Event()
    source = ChannelCapture(
        device_index=0, device_name="USB 4-Channel Mixer",
        device_hostapi="Windows WASAPI", channel_index=1,
        capture_blocksize=4800, service_factory=factory,
    )
    iterator = source.blocks(stop)

    def feed():
        block = np.tile(levels, (480, 1))
        for _ in range(100):
            if stop.is_set():
                break
            stream.push(block)
            time.sleep(0.004)

    feeder = threading.Thread(target=feed, daemon=True)
    feeder.start()
    blocks = [next(iterator) for _ in range(5)]
    stop.set()
    feeder.join(timeout=2.0)
    list(iterator)

    selected = np.frombuffer(blocks[-1], dtype=np.int16).astype(np.float32) / 32767.0
    assert selected.size == 1600
    assert abs(float(selected.mean()) - 0.2) < 0.01
    assert float(selected.std()) < 0.01
    assert source.last_packet is not None
    assert source.last_packet.source_channel_index == 1
    assert source.metadata["selected_channel_number"] == 2
    assert source.session.channels == 4


class DirectLoop:
    def call_soon_threadsafe(self, callback, *args):
        callback(*args)

    def is_closed(self):
        return False


class OneBlockSource:
    device = 0

    def __init__(self) -> None:
        self.aborted = False
        self.pcm = np.full(1600, 1234, dtype=np.int16).tobytes()

    def blocks(self, stop):
        yield self.pcm
        while not stop.wait(0.05):
            pass

    def abort(self):
        self.aborted = True


def test_capture_source_surfaces_a_dead_module_stream() -> None:
    class ErrorService(FakeChannelService):
        def diagnostics(self):
            return {
                "state": "error", "last_error": "device disconnected",
                "worker": {"reconnects": 0, "last_error": None},
                "capture": {"overflows": 0},
            }

    source = ChannelCapture(
        device_index=0, channel_index=0, capture_blocksize=4800,
        service_factory=lambda config: ErrorService(config),
    )
    with pytest.raises(RuntimeError, match="device disconnected"):
        next(source.blocks(threading.Event()))
    assert source.error is not None


def test_unresponsive_module_diagnostics_surface_as_a_capture_error() -> None:
    class NoDiagnosticsService(FakeChannelService):
        def diagnostics(self):
            raise RuntimeError("worker disappeared")

    source = ChannelCapture(
        device_index=0, channel_index=0, capture_blocksize=4800,
        service_factory=lambda config: NoDiagnosticsService(config),
    )
    with pytest.raises(RuntimeError, match="diagnostics unavailable"):
        next(source.blocks(threading.Event()))
    assert source.error is not None


def test_isolated_block_reaches_the_nemotron_audio_queue() -> None:
    from vsl.asr.nemo_asr import NemotronListener

    source = OneBlockSource()
    listener = NemotronListener(audio_source=source, use_mic=True)
    listener._loop = DirectLoop()
    listener._queue = queue.Queue(maxsize=16)
    listener._stop.clear()
    listener._input_finished.clear()
    listener._end_enqueued = False
    listener._queue_bytes = 0
    listener._capture_thread = None
    listener._start_capture()
    deadline = time.monotonic() + 2.0
    received = None
    while time.monotonic() < deadline:
        try:
            received = listener._queue.get_nowait()
            break
        except queue.Empty:
            time.sleep(0.01)
    listener._stop.set()
    source.abort()
    if listener._capture_thread is not None:
        listener._capture_thread.join(timeout=2.0)
    assert received == source.pcm
    assert listener.blocks == 1


def test_service_uses_one_based_ui_channel_and_persists_device_identity(
    qapp, data_dir, ready_runtime, monkeypatch
) -> None:
    path = data_dir / "audio-preferences.json"
    factory = ServiceFactory()
    service = _service(path, factory)
    assert service.selectMicrophone(0) is True
    assert service.selectInputChannel(5) is False
    assert service.selectInputChannel(3) is True
    assert service.inputChannelNumber == 3
    assert service.inputChannelOptions[-1]["value"] == 4

    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["schema_version"] == 3
    assert payload["input_channel"] == 3
    assert payload["input_device"]["name"] == "USB 4-Channel Mixer"
    assert payload["input_device"]["hostapi"] == "Windows WASAPI"

    # The same named interface moved from PortAudio index 0 to index 7.
    moved = ServiceFactory(devices=[_device(7, "USB 4-Channel Mixer")])
    restored = _service(path, moved)
    assert restored.microphoneIndex == 7
    assert restored.inputChannelNumber == 3
    assert restored.inputChannelValid is True

    FakeListener.instances.clear()
    assert restored.startListening() is True
    listener = FakeListener.instances[-1]
    source = listener.kwargs["audio_source"]
    assert source.channel_index == 2       # zero-based module index
    assert source.device == 7
    restored.shutdown()
    assert restored.channelTestActive is False


def test_device_switch_preserves_an_invalid_channel_and_offers_a_fix(
    qapp, data_dir, ready_runtime
) -> None:
    path = data_dir / "audio-preferences.json"
    factory = ServiceFactory(devices=[
        _device(0, "USB 4-Channel Mixer"),
        _device(1, "Stereo Interface", 2),
    ])
    service = _service(path, factory)
    assert service.selectMicrophone(0) is True
    assert service.selectInputChannel(4) is True
    assert service.selectMicrophone(1) is True
    assert service.inputChannelNumber == 4
    assert service.inputChannelValid is False
    assert service.inputChannelOptions == [
        {"value": 1, "label": "Channel 1"},
        {"value": 2, "label": "Channel 2"},
        {"value": 4, "label": "Channel 4 (unavailable)"},
    ]
    assert service.selectInputChannel(2) is True
    assert service.inputChannelValid is True
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["input_channel"] == 2


def test_testing_and_probing_refuse_to_compete_with_production(
    qapp, data_dir, ready_runtime
) -> None:
    factory = ServiceFactory()
    service = _service(data_dir / "audio.json", factory)
    assert service.startListening() is True
    assert service.startChannelTest() is False
    assert "Stop listening" in service.channelTestError
    assert service.runMicCheck()["status"] == "busy"
    assert service.selectMicrophone(0) is False
    assert service.selectInputChannel(2) is False
    service.shutdown()


def test_start_is_refused_while_the_listener_is_stopping(
    qapp, data_dir, ready_runtime
) -> None:
    factory = ServiceFactory()
    service = _service(data_dir / "audio.json", factory)
    assert service.startListening() is True
    FakeListener.instances[-1].running_flag = False
    service._phase = "stopping"
    assert service.startListening() is False
    service.shutdown()


def test_missing_saved_device_stays_unavailable_without_fallback(
    qapp, data_dir, ready_runtime
) -> None:
    path = data_dir / "audio-preferences.json"
    path.write_text(json.dumps({
        "schema_version": 3,
        "microphone": 9,
        "input_device": {
            "index": 9, "name": "Missing Mixer", "hostapi": "Windows WASAPI",
            "fingerprint": "Missing Mixer|Windows WASAPI|in4",
        },
        "input_channel": 2,
    }), encoding="utf-8")
    service = _service(path, ServiceFactory([_device(0, "Laptop Microphone", 2)]))
    assert service.inputDeviceAvailable is False
    assert service.microphoneName == "Missing Mixer (unavailable)"
    assert service.startListening() is False
    assert "unavailable" in service.error.lower()


def test_channel_test_owns_then_releases_the_module_session(
    qapp, data_dir, ready_runtime
) -> None:
    factory = ServiceFactory()
    service = _service(data_dir / "audio.json", factory)
    assert service.startChannelTest() is True
    test_service = factory.instances[-1]
    assert test_service.session is not None
    assert test_service.test_active is True
    assert [row["number"] for row in service.channelMetrics] == [1, 2, 3, 4]
    assert any(row["active"] for row in service.channelMetrics)

    FakeListener.instances.clear()
    assert service.startListening() is True
    assert service.channelTestActive is False
    assert test_service.closed is True
    assert FakeListener.instances[-1].kwargs["audio_source"] is not None
    service.shutdown()


def test_stop_and_restart_keep_the_channel_and_release_capture(
    qapp, data_dir, ready_runtime
) -> None:
    factory = ServiceFactory()
    service = _service(data_dir / "audio.json", factory)
    assert service.selectInputChannel(2) is True

    FakeListener.instances.clear()
    assert service.startListening() is True
    first = FakeListener.instances[-1].kwargs["audio_source"]
    assert first.channel_index == 1
    assert service.stopListening() is True
    deadline = time.monotonic() + 3.0
    from PySide6.QtTest import QTest
    while service.phase != "idle" and time.monotonic() < deadline:
        QTest.qWait(20)
    assert service.channelTestActive is False

    assert service.startListening() is True
    second = FakeListener.instances[-1].kwargs["audio_source"]
    assert second.channel_index == 1
    service.shutdown()
