"""N1 multichannel isolation: synthetic tests of the real module + VSL path.

Every test here drives the real ``vsl_audio_channels.AudioChannelService``
(capture, analyzer, router, converter, consumers) and VSL's ``ChannelCapture``
adapter; only PortAudio is replaced, by a stream that plays one distinct tone
per physical channel.  The selected channel is identified from the delivered
16 kHz PCM16 itself (its spectrum), never from the packet metadata alone.
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

import numpy as np
import pytest

from vsl.asr import nemo_asr
from vsl.asr.channel_capture import ChannelCapture, hostapi_label, input_path
from vsl.asr.service import AsrService
from vsl_audio_channels import AudioChannelService, AudioPacket, ChannelRouterConfig
from vsl_audio_channels.channel_analyzer import ChannelAnalyzer
from vsl_audio_channels.devices import DeviceRegistry
from vsl_audio_channels.exceptions import InvalidChannelSelectionError
from vsl_audio_channels.models import AudioBlock

OUT_RATE = 16000
# One tone per physical channel; channel 3 is deliberately silent.
TONES = (440.0, 880.0, 0.0, 1200.0, 300.0, 1500.0, 600.0, 1800.0)
AMPS = (0.30, 0.25, 0.0, 0.20, 0.35, 0.15, 0.28, 0.22)
HOSTAPIS = ("MME", "Windows DirectSound", "Windows WASAPI", "Windows WDM-KS")


# --------------------------------------------------------------------- fakes


def _raw(name: str, hostapi: int, channels: int, rate: float = 48000.0) -> dict:
    return {"name": name, "hostapi": hostapi, "max_input_channels": channels,
            "max_output_channels": 0, "default_samplerate": rate, "available": True}


class ToneBackend:
    """A device list as PortAudio reports it: one interface per host API."""

    def __init__(self, raw: list[dict]) -> None:
        self.raw = list(raw)

    def query_devices(self):
        return list(self.raw)

    def query_hostapi(self, index):
        return {"name": HOSTAPIS[index]}

    def default_input_device(self):
        return 0 if self.raw else None

    def default_output_device(self):
        return None

    def check_input_settings(self, device, channels, samplerate, dtype):
        if device is None or device >= len(self.raw):
            raise ValueError("Invalid device")
        if channels > self.raw[device]["max_input_channels"]:
            raise ValueError("Invalid number of channels")

    def check_output_settings(self, *args):
        pass


class ToneStream:
    """PortAudio stand-in: continuous-phase tones, one per channel."""

    def __init__(self, device, channels, samplerate, blocksize, dtype, callback,
                 tones=TONES, amps=AMPS) -> None:
        self.channels = int(channels)
        self.rate = float(samplerate)
        self.blocksize = int(blocksize) or int(round(self.rate * 0.1))
        self.callback = callback
        self.freqs = np.array(tones[:self.channels], dtype=np.float64)
        self.amps = np.array(amps[:self.channels], dtype=np.float64)
        self.frame = 0
        self.running = False
        self.closed = False
        self.push_seconds: list[float] = []

    def start(self):
        self.running = True

    def stop(self):
        self.running = False

    def close(self):
        self.closed = True
        self.running = False

    def next_block(self) -> np.ndarray:
        t = (self.frame + np.arange(self.blocksize)) / self.rate
        self.frame += self.blocksize
        return (self.amps * np.sin(2.0 * np.pi * np.outer(t, self.freqs))).astype(np.float32)

    def push(self) -> None:
        block = self.next_block()
        started = time.perf_counter()
        self.callback(block, block.shape[0], {}, None)
        self.push_seconds.append(time.perf_counter() - started)


class Feeder(threading.Thread):
    """Plays the newest stream faster than real time, a few blocks ahead.

    Credits keep it at most ``ahead`` blocks in front of the consumer, so no
    bounded queue overflows (and no block is lost) however fast the test runs.
    A credit that does not arrive within 50 ms is not waited for, so packets a
    channel switch flushes can never stall the feed.
    """

    def __init__(self, streams: list, ahead: int = 4) -> None:
        super().__init__(daemon=True)
        self.streams = streams
        self.credits = threading.Semaphore(ahead)
        self.halt = threading.Event()

    def consumed(self) -> None:
        self.credits.release()

    def run(self) -> None:
        while not self.halt.is_set():
            stream = self.streams[-1] if self.streams else None
            if stream is None or not stream.running:
                time.sleep(0.002)
                continue
            self.credits.acquire(timeout=0.05)
            if stream.running:
                stream.push()

    def finish(self) -> None:
        self.halt.set()
        self.join(timeout=2.0)


def _module_factory(backend: ToneBackend, streams: list, **tone_kwargs):
    def make_stream(*args):
        stream = ToneStream(*args, **tone_kwargs)
        streams.append(stream)
        return stream

    def factory(config: ChannelRouterConfig | None = None):
        return AudioChannelService(config or ChannelRouterConfig(), backend=backend,
                                   stream_factory=make_stream)

    return factory


def _source(factory, *, channel: int, rate: float, index: int = 0,
            name: str = "Synthetic Mixer", hostapi: str = "Windows WDM-KS") -> ChannelCapture:
    return ChannelCapture(
        device_index=index, device_name=name, device_hostapi=hostapi,
        channel_index=channel, capture_blocksize=int(round(rate * 0.1)),
        service_factory=factory,
    )


def _collect(source: ChannelCapture, feeder: Feeder, count: int) -> list[np.ndarray]:
    stop = threading.Event()
    iterator = source.blocks(stop)
    blocks = []
    try:
        for block in iterator:
            blocks.append(np.frombuffer(block, dtype=np.int16).astype(np.float64) / 32768.0)
            feeder.consumed()
            if len(blocks) >= count:
                break
    finally:
        stop.set()
        iterator.close()
    return blocks


def _tone_power(signal: np.ndarray, freq: float, width: float) -> float:
    window = np.hanning(signal.size)
    spectrum = np.abs(np.fft.rfft(signal * window)) ** 2
    bins = np.fft.rfftfreq(signal.size, 1.0 / OUT_RATE)
    return float(spectrum[np.abs(bins - freq) <= width].sum())


def _classify(signal: np.ndarray, tones: list[float], width: float) -> tuple[int, float]:
    """Index of the dominant tone, and the loudest other tone in dB below it."""

    powers = np.array([_tone_power(signal, tone, width) for tone in tones])
    best = int(np.argmax(powers))
    others = np.delete(powers, best)
    worst = float(others.max()) if others.size else 0.0
    if worst <= 0.0:
        return best, -300.0
    return best, 10.0 * np.log10(worst / powers[best])


def _segment_labels(block: np.ndarray, tones: list[float],
                    segment: int = 320) -> tuple[set[int], float]:
    """Tone of every 20 ms segment, and the loudest foreign tone in any of them.

    A joint least-squares fit of all tones per segment, with no window: a
    mixed block keeps the other channel's samples at its start or its end,
    exactly where a tapered whole-block spectrum is least sensitive.
    """

    labels: set[int] = set()
    worst = -300.0
    k = np.arange(segment) / OUT_RATE
    columns = [np.ones(segment)]
    for tone in tones:
        columns += [np.sin(2 * np.pi * tone * k), np.cos(2 * np.pi * tone * k)]
    basis = np.stack(columns, axis=1)
    for start in range(0, block.size - segment + 1, segment):
        coef, *_ = np.linalg.lstsq(basis, block[start:start + segment], rcond=None)
        amps = np.hypot(coef[1::2], coef[2::2])
        best = int(np.argmax(amps))
        labels.add(best)
        foreign = float(np.delete(amps, best).max())
        worst = max(worst, 20.0 * np.log10(max(foreign, 1e-12) / amps[best]))
    return labels, worst


@pytest.fixture()
def ready_runtime(monkeypatch):
    monkeypatch.setattr(nemo_asr, "binary_path", lambda: __file__)
    monkeypatch.setattr(nemo_asr, "model_ready", lambda: True)


# ------------------------------------------------------ isolation per channel


@pytest.mark.parametrize("rate", [16000, 44100, 48000])
@pytest.mark.parametrize("channels", [1, 2, 4, 8])
def test_every_channel_is_delivered_alone_at_16k(rate: int, channels: int) -> None:
    """Each physical channel reaches the VSL block contract alone, unmixed."""

    backend = ToneBackend([_raw("Synthetic Mixer", 3, channels, float(rate))])
    streams: list = []
    factory = _module_factory(backend, streams)
    feeder = Feeder(streams)
    feeder.start()
    try:
        for channel in range(channels):
            blocks = _collect(_source(factory, channel=channel, rate=rate), feeder, 7)
            assert all(block.size == 1600 for block in blocks)   # 100 ms @ 16 kHz
            signal = np.concatenate(blocks[2:])                   # past resampler warm-up
            tone, amp = TONES[channel], AMPS[channel]
            if tone == 0.0:
                # A silent channel stays exactly silent: nothing leaks in.
                assert float(np.max(np.abs(signal))) <= 1.0 / 32768.0
                continue
            present = [t for t in TONES[:channels] if t > 0.0]
            best, others_db = _classify(signal, present, width=6.0)
            assert present[best] == tone, (rate, channels, channel)
            # Every other channel's tone is absent (> 70 dB down); a downmix
            # would put each at roughly -6 to -12 dB.
            assert others_db < -70.0, (rate, channels, channel, others_db)
            # Amplitude preserved: no 1/N downmix scaling, no gain change.
            rms = float(np.sqrt(np.mean(signal ** 2)))
            assert rms == pytest.approx(amp / np.sqrt(2.0), rel=0.03)
    finally:
        feeder.finish()


def test_saved_channel_beyond_the_device_is_refused_without_fallback() -> None:
    backend = ToneBackend([_raw("Synthetic Mixer", 3, 4)])
    streams: list = []
    source = _source(_module_factory(backend, streams), channel=5, rate=48000)
    # The module refuses the saved selection when it opens the device.
    with pytest.raises(InvalidChannelSelectionError, match="selected_channel 5"):
        next(source.blocks(threading.Event()))
    assert source.last_packet is None   # nothing was delivered from channel 1
    assert streams == [] or all(stream.closed for stream in streams)


# ------------------------------------------------------------ live switching


def test_live_switching_never_mixes_channels_in_one_block() -> None:
    tones = (440.0, 880.0, 1200.0, 1600.0)
    amps = (0.3, 0.3, 0.3, 0.3)
    backend = ToneBackend([_raw("Synthetic Mixer", 3, 4)])
    streams: list = []
    factory = _module_factory(backend, streams, tones=tones, amps=amps)
    feeder = Feeder(streams)
    source = _source(factory, channel=0, rate=48000)
    stop = threading.Event()
    blocks: list[np.ndarray] = []
    errors: list[BaseException] = []

    def consume() -> None:
        try:
            for block in source.blocks(stop):
                blocks.append(np.frombuffer(block, dtype=np.int16).astype(np.float64) / 32768.0)
                feeder.consumed()
        except BaseException as exc:  # noqa: BLE001 - reported by the assertion
            errors.append(exc)

    consumer = threading.Thread(target=consume, daemon=True)
    feeder.start()
    consumer.start()

    def wait_blocks(count: int) -> None:
        target = len(blocks) + count
        deadline = time.monotonic() + 5.0
        while len(blocks) < target and time.monotonic() < deadline:
            time.sleep(0.002)
        assert len(blocks) >= target, "capture stalled"

    order = [1, 3, 0, 2, 1, 0, 3, 2, 1, 3, 2, 0]
    try:
        wait_blocks(3)
        for channel in order:
            result = source.select_channel(channel)
            assert result["channel"] == channel
            with pytest.raises(ValueError):
                source.select_channel(4)        # never clamped to the last channel
            with pytest.raises(ValueError):
                source.select_channel(-1)       # never falls back to channel 1
            wait_blocks(3)
    finally:
        stop.set()
        consumer.join(timeout=3.0)
        source.abort()
        feeder.finish()
    assert not errors, errors

    labels = []
    for block in blocks:
        # One block, one channel.  Measured margins (see the N1 test report):
        # clean blocks reach -110 dB whole-block and -69 dB per segment (the
        # resampler's restart at a switch); a block holding the old channel's
        # partial block measured -46 dB whole-block and fails the segment check.
        best, others_db = _classify(block, list(tones), width=25.0)
        assert others_db < -80.0, (len(labels), others_db)
        segments, segment_db = _segment_labels(block, list(tones))
        assert segments == {best}, (len(labels), segments)
        assert segment_db < -50.0, (len(labels), segment_db)
        labels.append(best)
    runs = [labels[0]] + [b for a, b in zip(labels, labels[1:]) if b != a]
    assert runs == [0] + order
    assert source.switches == len(order)
    assert source.channel_index == order[-1]


class _QueueConsumer:
    def __init__(self) -> None:
        import queue as _queue

        self.queue = _queue.Queue()

    def get_packet(self, timeout=None):
        return self.queue.get(timeout=timeout)


class _GenerationService:
    """Module stand-in whose packets the test injects one by one."""

    def __init__(self, config=None) -> None:
        from types import SimpleNamespace

        self.config = config
        self.consumer = _QueueConsumer()
        self.session = SimpleNamespace(
            device=SimpleNamespace(index=0, name="Mixer", to_dict=lambda: {}),
            channels=4, samplerate=16000, dtype="float32", blocksize=1600)
        self.selected_channel = config.selected_channel if config else None
        self.selection_generation = 1
        self.closed = False

    def open(self, **kwargs):
        return self.session

    def select_channel(self, index):
        from types import SimpleNamespace

        self.selected_channel = index
        self.selection_generation += 1
        return SimpleNamespace(generation=self.selection_generation, flushed_packets=0)

    def add_audio_consumer(self, **kwargs):
        return self.consumer

    def get_channel_metrics(self):
        return {}

    def diagnostics(self):
        return {"state": "running", "worker": {"reconnects": 0}, "capture": {"overflows": 0}}

    def close(self):
        self.closed = True


def _packet(channel: int, generation: int, frames: int, value: int) -> AudioPacket:
    return AudioPacket(samples=np.full(frames, value, dtype=np.int16), sample_rate=16000,
                       frame_count=frames, source_channel_index=channel,
                       generation=generation)


def test_adapter_drops_stale_generations_and_the_partial_block_at_a_switch() -> None:
    services: list = []

    def factory(config):
        services.append(_GenerationService(config))
        return services[-1]

    source = ChannelCapture(device_index=0, channel_index=0, capture_blocksize=1600,
                            service_factory=factory)
    stop = threading.Event()
    out: list[np.ndarray] = []
    consumer = threading.Thread(
        target=lambda: out.extend(np.frombuffer(b, dtype=np.int16) for b in source.blocks(stop)),
        daemon=True)
    consumer.start()
    deadline = time.monotonic() + 2.0
    while not services or source.session is None:
        assert time.monotonic() < deadline
        time.sleep(0.005)
    feed = services[0].consumer.queue
    feed.put(_packet(0, 1, 800, 1000))          # half a block of channel 1
    while not feed.empty():
        time.sleep(0.002)
    time.sleep(0.02)
    assert source.select_channel(1)["generation"] == 2
    feed.put(_packet(1, 2, 1600, 2000))         # first packet of channel 2
    feed.put(_packet(0, 1, 1600, 1000))         # late packet of the old selection
    feed.put(_packet(1, 2, 1600, 2000))
    deadline = time.monotonic() + 2.0
    while len(out) < 2 and time.monotonic() < deadline:
        time.sleep(0.005)
    stop.set()
    consumer.join(timeout=2.0)
    assert len(out) == 2
    for block in out:
        assert np.all(block == 2000)            # channel 2 only, never 1000
    assert source.discarded_switch_bytes == 1600
    assert source.stale_packets == 1
    assert source.diagnostics()["stale_packets_dropped"] == 1


# --------------------------------------------------------- meters and copies


def _analyze(samples: np.ndarray, blocks: int = 1, rate: int = 48000) -> ChannelAnalyzer:
    analyzer = ChannelAnalyzer(samples.shape[1])
    frames = samples.shape[0]
    for index in range(blocks):
        analyzer.update(AudioBlock(samples=samples, frame_count=frames,
                                   channels=samples.shape[1], sample_rate=rate,
                                   sequence=index, timestamp=index * frames / rate,
                                   wall_time=time.time()))
    return analyzer


def test_meters_measure_each_channel_independently() -> None:
    rate, frames = 48000, 4800
    t = np.arange(frames) / rate
    rng = np.random.default_rng(7)
    samples = np.stack([
        0.1 * np.sqrt(2) * np.sin(2 * np.pi * 440 * t),     # -20 dBFS rms
        np.zeros(frames),                                    # silent
        0.01 * np.sqrt(2) * np.sin(2 * np.pi * 1000 * t),    # -40 dBFS rms
        rng.normal(0.0, 0.05, frames),                       # about -26 dBFS noise
    ], axis=1).astype(np.float32)
    # Long enough for the configured sustained-silence duration to elapse.
    blocks = int(np.ceil(ChannelRouterConfig().silence_duration_s / 0.1)) + 2
    metrics = _analyze(samples, blocks=blocks).get_metrics()
    assert metrics[0].rms_db == pytest.approx(-20.0, abs=0.2)
    assert metrics[1].rms_db <= -119.0 and metrics[1].silent
    assert metrics[2].rms_db == pytest.approx(-40.0, abs=0.2)
    assert metrics[3].rms_db == pytest.approx(20 * np.log10(0.05), abs=0.5)
    assert metrics[0].active and not metrics[1].active
    assert all(m.duplicate_of is None for m in metrics.values())


def test_copied_channels_are_flagged_and_separate_microphones_are_not() -> None:
    rate, frames = 48000, 4800
    t = np.arange(frames) / rate
    rng = np.random.default_rng(11)
    speech = (0.2 * np.sin(2 * np.pi * 220 * t) + 0.1 * np.sin(2 * np.pi * 530 * t)
              + rng.normal(0.0, 0.02, frames))
    # Two capsules of one array hear the same talker: delayed, filtered by the
    # room, each with its own noise.  Related, but never 0.999.
    capsule = 0.8 * np.roll(speech, 3) + rng.normal(0.0, 0.02, frames)
    samples = np.stack([
        speech,
        speech,                     # exact copy (Windows engine upmix)
        0.5 * speech,               # scaled copy (a summed bus fed twice)
        capsule,                    # separate microphone, correlated
        rng.normal(0.0, 0.05, frames),
        np.zeros(frames),           # dead channel: no verdict at all
    ], axis=1).astype(np.float32)
    metrics = _analyze(samples).get_metrics()
    assert metrics[1].duplicate_of == 0
    assert metrics[2].duplicate_of == 0
    assert metrics[3].duplicate_of is None
    assert metrics[4].duplicate_of is None
    assert metrics[5].duplicate_of is None
    assert metrics[0].duplicate_of is None


def test_copy_verdict_holds_through_silence_and_clears_on_distinct_signal() -> None:
    rate, frames = 48000, 4800
    t = np.arange(frames) / rate
    tone = 0.2 * np.sin(2 * np.pi * 300 * t)
    analyzer = ChannelAnalyzer(2)

    def feed(left, right, sequence):
        analyzer.update(AudioBlock(
            samples=np.stack([left, right], axis=1).astype(np.float32),
            frame_count=frames, channels=2, sample_rate=rate, sequence=sequence,
            timestamp=sequence * 0.1, wall_time=time.time()))
        return analyzer.get_metrics()[1].duplicate_of

    assert feed(tone, tone, 0) == 0
    assert feed(np.zeros(frames), np.zeros(frames), 1) == 0     # silence keeps it
    other = 0.2 * np.sin(2 * np.pi * 1700 * t)
    assert feed(tone, other, 2) is None                           # distinct clears it


# ------------------------------------------------------------- discovery


def test_discovery_reports_each_layout_and_resolves_across_an_index_shift() -> None:
    before = ToneBackend([
        _raw("Mic Array", 0, 2),            # MME (shared engine)
        _raw("Mic Array", 2, 4),            # WASAPI (shared engine)
        _raw("Mic Array", 3, 4),            # WDM-KS (direct)
        _raw("Headset", 2, 1),              # mono
        _raw("USB Mixer", 3, 8),            # 8 channels
        {**_raw("Speakers", 2, 0), "max_output_channels": 2},
    ])
    listed = DeviceRegistry(before).list_input_devices()
    assert [(d.name, d.hostapi_name, d.max_input_channels) for d in listed] == [
        ("Mic Array", "MME", 2), ("Mic Array", "Windows WASAPI", 4),
        ("Mic Array", "Windows WDM-KS", 4), ("Headset", "Windows WASAPI", 1),
        ("USB Mixer", "Windows WDM-KS", 8),
    ]
    saved = listed[2]                       # the direct entry, at index 2

    # A new interface is plugged in ahead of it: every index shifts by one,
    # and the WASAPI entry of the same name now sits at the saved index.
    after = ToneBackend([_raw("Webcam", 0, 1)] + before.raw)
    registry = DeviceRegistry(after)
    resolved = registry.resolve_device(saved.index, saved.name, saved.hostapi_name)
    assert (resolved.index, resolved.hostapi_name) == (3, "Windows WDM-KS")
    assert resolved.max_input_channels == 4
    assert registry.find_by_fingerprint(saved.fingerprint).index == 3

    # Disconnected: refused, never substituted by the shared-engine entry.
    gone = ToneBackend([r for r in before.raw if not (r["name"] == "Mic Array"
                                                       and r["hostapi"] == 3)])
    with pytest.raises(Exception, match="not currently connected"):
        DeviceRegistry(gone).resolve_device(saved.index, saved.name, saved.hostapi_name)


def test_input_path_classification() -> None:
    assert input_path("MME") == "shared"
    assert input_path("Windows DirectSound") == "shared"
    assert input_path("Windows WASAPI") == "shared"
    assert input_path("Windows WDM-KS") == "direct"
    assert input_path("ASIO") == "direct"
    assert input_path("") == ""
    assert hostapi_label("Windows WDM-KS") == "WDM-KS"
    assert hostapi_label("MME") == "MME"


# ------------------------------------------------------ AsrService (Qt side)


class _Recorder:
    def __init__(self) -> None:
        self.events: list[tuple[str, dict]] = []

    def record(self, event: str, **fields) -> None:
        self.events.append((event, fields))


class PumpListener:
    """Pulls the capture source like NemotronListener's capture thread does."""

    instances: list["PumpListener"] = []
    on_block = None

    def __init__(self, **kwargs) -> None:
        self.kwargs = kwargs
        self.source = kwargs["audio_source"]
        self.blocks: list[bytes] = []
        self._stop = threading.Event()
        self.thread: threading.Thread | None = None
        PumpListener.instances.append(self)

    def start(self) -> dict:
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()
        return {"ok": True, "session_id": "pump"}

    def _run(self) -> None:
        try:
            for block in self.source.blocks(self._stop):
                self.blocks.append(block)
                if PumpListener.on_block is not None:
                    PumpListener.on_block()
        except Exception:  # noqa: BLE001 - the test inspects source.error
            pass

    def running(self) -> bool:
        return self.thread is not None and self.thread.is_alive()

    def stop(self, timeout: float = 20.0) -> dict:
        self._stop.set()
        self.source.abort()
        if self.thread is not None:
            self.thread.join(timeout)
        return {"ok": True, "finalized": 0}

    def set_mic_gain(self, gain: float) -> None:
        pass

    def set_noise_suppression(self, enabled: bool) -> None:
        pass


def _wait(condition, timeout: float = 5.0) -> bool:
    from PySide6.QtTest import QTest

    deadline = time.monotonic() + timeout
    while not condition():
        if time.monotonic() > deadline:
            return False
        QTest.qWait(10)
    return True


def test_service_switches_the_live_channel_and_meters_every_channel(
    qapp, data_dir, ready_runtime
) -> None:
    tones = (440.0, 880.0, 1200.0, 1600.0)
    backend = ToneBackend([_raw("Mic Array", 2, 4), _raw("Mic Array", 3, 4)])
    streams: list = []
    factory = _module_factory(backend, streams, tones=tones, amps=(0.3,) * 4)
    feeder = Feeder(streams)
    feeder.start()
    PumpListener.instances.clear()
    PumpListener.on_block = feeder.consumed
    recorder = _Recorder()
    path = data_dir / "audio-preferences.json"
    service = AsrService(listener_factory=PumpListener, preference_path=path,
                         channel_service_factory=factory, diagnostics=recorder)
    try:
        labels = [row["label"] for row in service.microphoneOptions]
        assert labels == ["Default", "Mic Array · WASAPI · 4 ch", "Mic Array · WDM-KS · 4 ch"]
        assert service.selectMicrophone(1) is True
        assert "(direct)" in service.inputDeviceStatus
        assert "without the Windows mixer" in service.inputPathNote
        assert service.selectInputChannel(2) is True
        assert service.startListening() is True
        listener = PumpListener.instances[-1]
        assert _wait(lambda: len(listener.blocks) >= 3)

        # Meters of every channel while listening, polled only when watched.
        assert service.channelMetersActive is True
        assert service.channelMetrics == []
        service.setChannelMetersWatched(True)
        assert _wait(lambda: len(service.channelMetrics) == 4)
        assert [row["selected"] for row in service.channelMetrics] == [False, True, False, False]
        assert all(row["duplicateOf"] == 0 for row in service.channelMetrics)
        assert service.channelDuplicateWarning == ""

        # Live switch: refused out of range, applied in range, persisted.
        assert service.selectInputChannel(5) is False
        assert service.selectInputChannel(4) is True
        assert _wait(lambda: not service.inputChannelSwitching)
        assert service.inputChannelNumber == 4
        assert service.inputChannelNotice == ""
        assert json.loads(path.read_text(encoding="utf-8"))["input_channel"] == 4
        assert any(event == "input_channel_switched" and fields["channel"] == 4
                   and fields["previousChannel"] == 2 for event, fields in recorder.events)
        mark = len(listener.blocks)
        assert _wait(lambda: len(listener.blocks) >= mark + 3)
        latest = np.frombuffer(listener.blocks[-1], dtype=np.int16).astype(np.float64) / 32768.0
        assert _classify(latest, list(tones), width=25.0)[0] == 3
        assert _wait(lambda: service.channelMetrics
                     and service.channelMetrics[3]["selected"] is True)

        # Hidden meters stop polling and clear.
        service.setChannelMetersWatched(False)
        assert service.channelMetrics == []
        assert service._channel_timer.isActive() is False

        assert service.stopListening() is True
        assert _wait(lambda: service.phase == "idle")
        assert service.channelMetersActive is False
        assert service.inputChannelNumber == 4
    finally:
        PumpListener.on_block = None
        service.shutdown()
        feeder.finish()


def test_service_flags_copied_channels_with_the_shared_engine_remedy(
    qapp, data_dir, ready_runtime
) -> None:
    # The Windows shared engine's upmix: channel 2 repeats channel 1.
    backend = ToneBackend([_raw("Mic Array", 2, 4)])
    streams: list = []
    factory = _module_factory(backend, streams, tones=(440.0, 440.0, 0.0, 0.0),
                              amps=(0.3, 0.3, 0.0, 0.0))
    feeder = Feeder(streams)
    feeder.start()
    PumpListener.instances.clear()
    PumpListener.on_block = feeder.consumed
    service = AsrService(listener_factory=PumpListener,
                         preference_path=data_dir / "audio.json",
                         channel_service_factory=factory)
    try:
        assert service.selectMicrophone(0) is True
        assert "(Windows shared mixer)" in service.inputDeviceStatus
        assert "WDM-KS" in service.inputPathNote
        assert service.startListening() is True
        service.setChannelMetersWatched(True)
        assert _wait(lambda: any(row["duplicateOf"] for row in service.channelMetrics))
        rows = service.channelMetrics
        assert rows[1]["duplicateOf"] == 1
        assert rows[0]["duplicateOf"] == 0 and rows[2]["duplicateOf"] == 0
        warning = service.channelDuplicateWarning
        assert "Channel 2 = Channel 1" in warning and "WDM-KS" in warning
    finally:
        PumpListener.on_block = None
        service.shutdown()
        feeder.finish()


def test_channel_test_is_strict_about_the_opened_channel_count(
    qapp, data_dir, ready_runtime
) -> None:
    # Listed with 4 channels; the stream opens with 2 (a driver that
    # advertises more than it delivers).  Testing channel 3 must not quietly
    # test channel 2 instead.
    backend = ToneBackend([_raw("Mic Array", 3, 4)])
    streams: list = []
    real = _module_factory(backend, streams)

    class TwoChannelService:
        def __init__(self, inner) -> None:
            self.inner = inner

        def __getattr__(self, name):
            return getattr(self.inner, name)

        @property
        def channel_count(self) -> int:
            return 2

    service = AsrService(listener_factory=PumpListener,
                         preference_path=data_dir / "audio.json",
                         channel_service_factory=lambda cfg=None: TwoChannelService(real(cfg)))
    try:
        assert service.selectMicrophone(0) is True
        assert service.selectInputChannel(3) is True
        assert service.startChannelTest() is False
        assert "Channel 3 is unavailable" in service.channelTestError
        assert service.channelTestActive is False
    finally:
        service.shutdown()


def test_audio_page_shows_live_meters_only_while_on_screen(qapp, data_dir) -> None:
    """The real Settings → Audio page drives production meter polling."""

    from PySide6.QtCore import QUrl
    from PySide6.QtQuick import QQuickItem, QQuickView
    from PySide6.QtTest import QTest

    from vsl.application.app import AppController
    from vsl_audio_channels import ChannelMetrics

    root = Path(__file__).resolve().parents[1]
    controller = AppController(root, data_dir, open_outputs=False)
    asr = controller.asr

    class LiveSource:
        session = object()

        def channel_metrics(self):
            return {
                index: ChannelMetrics(
                    index=index, number=index + 1, rms=0.1, peak=0.2, rms_db=-20.0,
                    peak_db=-14.0, level_db=-20.0, active=True, silent=False,
                    clipping=False, clip_count=0, blocks_analyzed=10,
                    last_update=time.time(), duplicate_of=0 if index == 1 else None)
                for index in range(4)
            }

        def abort(self):
            pass

    class Running:
        def running(self):
            return True

        def stop(self, timeout=20.0):
            return {"ok": True}

    view = QQuickView()
    try:
        view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
        view.rootContext().setContextProperty("App", controller)
        view.rootContext().setContextProperty("Design", controller.design)
        view.setSource(QUrl.fromLocalFile(str(root / "qml" / "Main.qml")))
        assert view.status() == QQuickView.Status.Ready, [e.toString() for e in view.errors()]
        view.resize(1440, 900)
        view.show()
        QTest.qWait(200)
        meters = view.rootObject().findChild(QQuickItem, "audioChannelMeters")
        assert meters is not None
        assert asr._meters_watched is False

        # Production capture is open (a stand-in source with four channels).
        asr._capture_source = LiveSource()
        asr._listener = Running()
        asr._phase = "listening"
        asr.changed.emit()
        assert asr.channelMetersActive is True
        assert asr._meters_watched is False          # overlay closed: no polling

        controller.ui.openOverlay("settings")
        controller.ui.setSettingsPage(2)
        assert _wait(lambda: asr._meters_watched and len(asr.channelMetrics) == 4)
        assert meters.isVisible()
        assert asr._channel_timer.isActive()
        warning = view.rootObject().findChild(QQuickItem, "audioChannelDuplicateWarning")
        assert warning is not None and warning.isVisible()
        assert "Channel 2 = Channel 1" in warning.property("text")
        channel = view.rootObject().findChild(QQuickItem, "audioChannel")
        assert channel.property("enabled") is True   # switchable while listening

        controller.ui.closeOverlay()
        assert _wait(lambda: not asr._meters_watched)
        assert asr._channel_timer.isActive() is False
        assert asr.channelMetrics == []
    finally:
        asr._capture_source = None
        asr._listener = None
        asr._phase = "idle"
        asr._channel_timer.stop()
        view.close()
        view.deleteLater()
        QTest.qWait(50)


def test_reconnected_interface_is_found_again_with_its_channel(
    qapp, data_dir, ready_runtime
) -> None:
    backend = ToneBackend([_raw("Mic Array", 2, 4), _raw("Mic Array", 3, 4)])
    streams: list = []
    path = data_dir / "audio-preferences.json"
    service = AsrService(listener_factory=PumpListener, preference_path=path,
                         channel_service_factory=_module_factory(backend, streams))
    assert service.selectMicrophone(1) is True          # the WDM-KS entry
    assert service.selectInputChannel(3) is True
    service.shutdown()

    unplugged = ToneBackend([_raw("Webcam", 0, 1)])
    restored = AsrService(listener_factory=PumpListener, preference_path=path,
                          channel_service_factory=_module_factory(unplugged, streams))
    try:
        assert restored.inputDeviceAvailable is False
        assert restored.startListening() is False
        unplugged.raw = [_raw("Webcam", 0, 1), _raw("Mic Array", 2, 4), _raw("Mic Array", 3, 4)]
        restored.refreshDevices()
        assert restored.inputDeviceAvailable is True
        assert restored.microphoneIndex == 2            # the direct entry, re-indexed
        assert restored.inputDeviceHostApi == "Windows WDM-KS"
        assert restored.inputChannelNumber == 3
    finally:
        restored.shutdown()
