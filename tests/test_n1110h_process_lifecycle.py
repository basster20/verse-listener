"""Guards for VSL's ordered process shutdown and restart contract."""

from __future__ import annotations

import threading

import pytest

from vsl.application import lifecycle
from vsl.application.lifecycle import ShutdownCoordinator
from vsl.asr import nemo_asr
from vsl.asr.service import AsrService
from vsl.asr.startup import AsrStartup


class _Step:
    """One fake service: all teardown spellings the coordinator uses."""

    def __init__(self, name: str, calls: list[str], fail: bool = False) -> None:
        self.name = name
        self.calls = calls
        self.fail = fail

    def __call__(self) -> None:
        self.calls.append(self.name)
        if self.fail:
            raise RuntimeError(f"{self.name} failed")

    shutdown = __call__
    stop = __call__
    closeAll = __call__
    join = __call__


class _FakeController:
    """The exact attributes ShutdownCoordinator drives, in a controlled order."""

    def __init__(self, fail: str = "") -> None:
        self.calls: list[str] = []
        self.asr = _Step("asr", self.calls)
        self.startup = _Step("startup", self.calls)
        self.output = _Step("output", self.calls)
        self.ndi = _Step("ndi", self.calls)
        self.outputs = _Step("outputs", self.calls)
        self.broadcast = _Step("broadcast", self.calls)
        self._asr = self.asr
        self._startup = self.startup
        self._output = self.output
        self._ndi = self.ndi
        self._outputs = self.outputs
        self._broadcast_renderer = self.broadcast
        self._fail = fail

    def _prepare_shutdown(self) -> None:
        self.calls.append("prepare")

    def nemo_shutdown(self) -> None:
        self.calls.append("nemo")


@pytest.fixture()
def no_qt_quit(monkeypatch):
    monkeypatch.setattr(lifecycle.QGuiApplication, "instance", staticmethod(lambda: None))


def test_shutdown_runs_audio_then_qt_steps_once(qapp, no_qt_quit) -> None:
    controller = _FakeController()
    coordinator = ShutdownCoordinator(controller)
    coordinator._nemo_shutdown = controller.nemo_shutdown

    assert coordinator.begin() is True
    assert coordinator.complete(10.0) is True
    assert controller.calls == [
        "prepare", "asr", "startup", "nemo",
        "output", "ndi", "outputs", "broadcast",
    ]

    # A second close, a repeated quit and a late aboutToQuit must not repeat
    # any teardown step.
    assert coordinator.begin() is False
    assert coordinator.complete(1.0) is True
    assert controller.calls == [
        "prepare", "asr", "startup", "nemo",
        "output", "ndi", "outputs", "broadcast",
    ]


def test_failed_step_does_not_stop_the_rest(qapp, no_qt_quit) -> None:
    controller = _FakeController()
    controller.asr.fail = True
    coordinator = ShutdownCoordinator(controller)
    coordinator._nemo_shutdown = controller.nemo_shutdown

    assert coordinator.begin() is True
    assert coordinator.complete(10.0) is True
    assert controller.calls == [
        "prepare", "asr", "startup", "nemo",
        "output", "ndi", "outputs", "broadcast",
    ]
    assert any(step["error"].startswith("RuntimeError") for step in coordinator.steps)


def test_complete_signals_failure_when_a_worker_hangs(qapp, no_qt_quit) -> None:
    controller = _FakeController()
    release = threading.Event()

    def hang() -> None:
        release.wait(5.0)

    controller._asr = type("HangingSpeech", (), {"shutdown": staticmethod(hang)})()
    coordinator = ShutdownCoordinator(controller)
    coordinator._nemo_shutdown = controller.nemo_shutdown
    assert coordinator.begin() is True
    assert coordinator.complete(0.2) is False
    release.set()
    assert coordinator.complete(5.0) is True
    assert controller.calls[-1] == "broadcast"


def test_startup_join_is_bounded_and_safe_without_a_worker(qapp) -> None:
    startup = AsrStartup()
    assert startup.join(0.1) is True


def test_asr_refuses_a_new_session_while_shutting_down(qapp) -> None:
    service = AsrService(listener_factory=lambda **_: pytest.fail("must not create a listener"))
    service.prepare_shutdown()
    assert service.startListening() is False
    assert service.listening is False


def test_nemo_shutdown_is_idempotent(qapp, monkeypatch) -> None:
    monkeypatch.setattr(nemo_asr, "_process", None)
    monkeypatch.setattr(nemo_asr, "_owned", False)
    monkeypatch.setattr(nemo_asr, "_shutting_down", False)
    first = nemo_asr.shutdown()
    second = nemo_asr.shutdown()
    assert first["stopped"] is False
    assert second["stopped"] is False
    assert "job" in second
