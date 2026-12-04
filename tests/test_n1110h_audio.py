"""N-1.11.0H microphone sensitivity: real gain on the one capture stream."""

from __future__ import annotations

import numpy as np
import pytest

from vsl.asr import capture
from vsl.asr.service import AsrService


class GainListener:
    instances: list["GainListener"] = []

    def __init__(self, **kwargs) -> None:
        self.kwargs = kwargs
        self.gain_updates: list[float] = []
        self.running_flag = False
        GainListener.instances.append(self)

    def start(self) -> dict:
        self.running_flag = True
        return {"ok": True}

    def running(self) -> bool:
        return self.running_flag

    def stop(self, timeout: float = 20.0) -> dict:
        self.running_flag = False
        return {"ok": True}

    def set_mic_gain(self, gain: float) -> None:
        self.gain_updates.append(gain)


def test_sensitivity_is_a_plus_minus_ten_db_trim() -> None:
    assert capture.gain_for_sensitivity(50) == pytest.approx(1.0)
    assert capture.gain_for_sensitivity(100) == pytest.approx(10 ** 0.5)
    assert capture.gain_for_sensitivity(0) == pytest.approx(10 ** -0.5)
    assert capture.sensitivity_label(50) == "0 dB"
    assert capture.sensitivity_label(75) == "+5.0 dB"
    assert capture.sensitivity_label(25) == "−5.0 dB"


def test_gain_scales_and_clips_the_pcm_it_is_given() -> None:
    quiet = np.array([1000, -1000, 0], dtype=np.int16).tobytes()
    scaled = np.frombuffer(capture._apply_gain(quiet, 2.0), dtype=np.int16)
    assert list(scaled) == [2000, -2000, 0]

    loud = np.array([20000, -20000], dtype=np.int16).tobytes()
    clipped = np.frombuffer(capture._apply_gain(loud, 4.0), dtype=np.int16)
    assert list(clipped) == [32767, -32768]


def test_sensitivity_persists_and_reaches_the_single_listener(
    qapp, data_dir, monkeypatch
) -> None:
    monkeypatch.setattr("vsl.asr.nemo_asr.binary_path", lambda: __file__)
    monkeypatch.setattr("vsl.asr.nemo_asr.model_ready", lambda: True)
    path = data_dir / "audio-preferences.json"
    service = AsrService(listener_factory=GainListener, preference_path=path)
    assert service.micSensitivity == 50
    assert service.setMicSensitivity(80) is True
    assert service.micGain == pytest.approx(capture.gain_for_sensitivity(80))
    assert service.micGainLabel == "+6.0 dB"

    restored = AsrService(listener_factory=GainListener, preference_path=path)
    assert restored.micSensitivity == 80
    assert restored.micGainLabel == "+6.0 dB"

    GainListener.instances.clear()
    started = restored.startListening()
    assert started is True
    listener = GainListener.instances[-1]
    assert listener.kwargs["mic_gain"] == pytest.approx(capture.gain_for_sensitivity(80))

    restored.setMicSensitivity(30)
    assert listener.gain_updates[-1] == pytest.approx(capture.gain_for_sensitivity(30))
