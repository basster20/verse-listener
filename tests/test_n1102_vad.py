"""N-1.10.2: VAD, anti-aliased resampling and the real ASR thread flag."""

from __future__ import annotations

import math
import os
import time

import numpy as np
import pytest

from vsl.asr import dsp, nemo_asr
from vsl.asr.vad import EnergyVAD, VADConfig


def _tone(seconds: float, amplitude: float = 4000.0, rate: int = 16_000,
          frequency: float = 440.0) -> bytes:
    t = np.arange(int(seconds * rate)) / rate
    data = np.sin(2 * np.pi * frequency * t) * amplitude
    return np.rint(data).astype("<i2").tobytes()


def _silence(seconds: float, rate: int = 16_000) -> bytes:
    return np.zeros(int(seconds * rate), dtype="<i2").tobytes()


def test_vad_detects_speech_start_and_natural_endpoint_with_pre_roll() -> None:
    vad = EnergyVAD(VADConfig(silence_ms=100, pre_roll_ms=100))
    events = []
    events += vad.process(_silence(0.3))
    assert vad.active is False
    events += vad.process(_tone(1.0))
    assert vad.active is True
    events += vad.process(_silence(0.3))
    kinds = [event.kind for event in events]
    assert kinds[0] == "speech_start"
    assert "endpoint" in kinds
    start = next(event for event in events if event.kind == "speech_start")
    assert start.pre_roll_ms == pytest.approx(100.0)
    assert vad.active is False
    assert vad.summary()["segments"] == 1


def test_vad_emits_max_segment_but_never_ends_the_stream() -> None:
    vad = EnergyVAD(VADConfig(max_segment_ms=200, silence_ms=500))
    events = []
    for _ in range(20):
        events += vad.process(_tone(0.1, amplitude=6000))
    kinds = [event.kind for event in events]
    assert "max_segment" in kinds
    assert "endpoint" not in kinds  # continuous speech keeps one stream
    assert vad.active is True
    assert vad.summary()["maxSegments"] == 1


def test_vad_adapts_its_floor_and_ignores_quiet_room_noise() -> None:
    vad = EnergyVAD(VADConfig(absolute_floor=170.0))
    for _ in range(100):
        vad.process(_silence(0.05))
    assert vad.noise_floor < 170.0
    assert vad.active is False


def test_vad_partial_frames_are_buffered_across_blocks() -> None:
    vad = EnergyVAD(VADConfig(frame_ms=20))
    pcm = _tone(0.03)  # 1.5 frames
    first = vad.process(pcm)
    assert first == [] or all(e.kind for e in first)
    vad.process(pcm)
    assert vad.frames == 3


def test_resampler_rejects_out_of_band_alias_energy() -> None:
    source_rate = 48_000
    # 10 kHz is above the 8 kHz target Nyquist. Naive decimation folds it to
    # 6 kHz; the anti-aliased path must suppress it substantially.
    t = np.arange(int(0.5 * source_rate)) / source_rate
    high = np.rint(np.sin(2 * np.pi * 10_000 * t) * 8000).astype("<i2")
    converted = np.frombuffer(dsp.resample_pcm16(high.tobytes(), source_rate),
                              dtype=np.int16).astype(np.float64)
    naive = high[::3].astype(np.float64)
    rms_converted = math.sqrt(float(np.mean(converted ** 2)))
    rms_naive = math.sqrt(float(np.mean(naive ** 2)))
    assert rms_converted < rms_naive * 0.2
    assert abs(converted.size - high.size / 3) <= 2


def test_resampler_preserves_speech_band_tone() -> None:
    source_rate = 48_000
    t = np.arange(int(0.5 * source_rate)) / source_rate
    speech = np.rint(np.sin(2 * np.pi * 1000 * t) * 8000).astype("<i2")
    out = np.frombuffer(dsp.resample_pcm16(speech.tobytes(), source_rate),
                        dtype=np.int16)
    rms = math.sqrt(float(np.mean(out.astype(np.float64) ** 2)))
    assert 5000 < rms < 6500


def test_serve_command_separates_http_workers_from_asr_threads(monkeypatch) -> None:
    monkeypatch.setenv("VSL_NEMOTRON_HTTP_THREADS", "2")
    monkeypatch.setenv("VSL_NEMOTRON_ASR_THREADS", "3")
    command = nemo_asr.serve_command("nemo-speech.exe")
    assert command[command.index("--threads") + 1] == "2"
    assert command[command.index("--asr.backend.threads") + 1] == "3"
    assert "--asr.backend.gpu" in command


def test_serve_command_uses_measured_default_and_can_restore_runtime(monkeypatch) -> None:
    monkeypatch.delenv("VSL_NEMOTRON_ASR_THREADS", raising=False)
    monkeypatch.delenv("VERSE_NEMOTRON_ASR_THREADS", raising=False)
    command = nemo_asr.serve_command("nemo-speech.exe")
    assert command[command.index("--asr.backend.threads") + 1] == "3"
    monkeypatch.setenv("VSL_NEMOTRON_ASR_THREADS", "0")
    command = nemo_asr.serve_command("nemo-speech.exe")
    assert "--asr.backend.threads" not in command
