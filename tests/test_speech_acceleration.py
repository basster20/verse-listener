"""NVIDIA GPU acceleration for the speech server.

The CPU runtime is always installed and always the fallback. The NVIDIA
(CUDA) build of the same runtime release is used only when the operator chose
it, an NVIDIA GPU is present and that runtime is installed. A GPU server that
crashes or is not ready in time is replaced by the CPU server automatically.
No real GPU is used here: the server process is faked at ``subprocess.Popen``.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from vsl.asr import nemo_asr
from vsl.asr.service import AsrService

GPU_FOUND = {"found": True, "name": "NVIDIA GeForce RTX 3060", "memoryMb": 12288,
             "error": ""}
GPU_MISSING = {"found": False, "name": "", "memoryMb": 0,
               "error": "no NVIDIA driver found"}


@pytest.fixture
def runtimes(tmp_path: Path, monkeypatch):
    """A fake CPU runtime and a fake CUDA runtime, and clean module state."""

    cpu = tmp_path / "runtime" / "nemo-speech" / nemo_asr.RUNTIME_VERSION / "bin"
    gpu = tmp_path / "runtime" / "nemo-speech" / f"{nemo_asr.RUNTIME_VERSION}-cuda" / "bin"
    for folder, names in ((cpu, nemo_asr.REQUIRED_RUNTIME_FILES),
                          (gpu, nemo_asr.REQUIRED_CUDA_RUNTIME_FILES)):
        folder.mkdir(parents=True)
        for name in names:
            (folder / name).write_bytes(b"")
    monkeypatch.setenv("VSL_RESOURCE_ROOT", str(tmp_path))
    monkeypatch.delenv("VSL_NEMOTRON_BIN", raising=False)
    monkeypatch.delenv("VSL_NEMOTRON_CUDA_BIN", raising=False)
    monkeypatch.setattr(nemo_asr, "_acceleration", nemo_asr.ACCELERATION_CPU)
    monkeypatch.setattr(nemo_asr, "_gpu_fallback", "")
    monkeypatch.setattr(nemo_asr, "_running_gpu", False)
    monkeypatch.setattr(nemo_asr, "_nvidia_cache", dict(GPU_FOUND))
    return {"cpu": cpu / "nemo-speech.exe", "gpu": gpu / "nemo-speech.exe"}


def _value(command: list[str], flag: str) -> str:
    return command[command.index(flag) + 1]


# ------------------------------------------------------------- detection


def test_nvidia_smi_output_is_parsed():
    info = nemo_asr.parse_nvidia_smi("NVIDIA GeForce RTX 3060, 12288\n")
    assert info == {"found": True, "name": "NVIDIA GeForce RTX 3060",
                    "memoryMb": 12288, "error": ""}
    assert nemo_asr.parse_nvidia_smi("")["found"] is False


def test_no_nvidia_driver_means_no_gpu(monkeypatch):
    monkeypatch.setattr(nemo_asr, "_nvidia_cache", None)
    monkeypatch.setattr(nemo_asr, "_nvidia_smi", lambda: "")
    assert nemo_asr.detect_nvidia_gpu(refresh=True)["found"] is False


# ------------------------------------------------------- runtime choice


def test_cpu_is_the_default_and_unchanged(runtimes):
    command = nemo_asr.serve_command()
    assert Path(command[0]) == runtimes["cpu"]
    assert _value(command, "--asr.backend.gpu") == "-1"
    assert "--asr.batching.enabled=false" not in command


def test_nvidia_uses_the_cuda_runtime_on_gpu_zero(runtimes):
    nemo_asr.set_acceleration("nvidia")
    assert Path(nemo_asr.binary_path()) == runtimes["gpu"]
    command = nemo_asr.serve_command()
    assert Path(command[0]) == runtimes["gpu"]
    assert _value(command, "--asr.backend.gpu") == "0"
    # One live stream needs no batching; with it the GPU build aborted.
    assert "--asr.batching.enabled=false" in command


@pytest.mark.parametrize("problem", ["no gpu", "no runtime", "override"])
def test_nvidia_falls_back_to_cpu_when_it_cannot_run(runtimes, monkeypatch, problem):
    nemo_asr.set_acceleration("nvidia")
    if problem == "no gpu":
        monkeypatch.setattr(nemo_asr, "_nvidia_cache", dict(GPU_MISSING))
    elif problem == "no runtime":
        (runtimes["gpu"].parent / "ggml-cuda.dll").unlink()
    else:
        monkeypatch.setenv("VSL_NEMOTRON_BIN", str(runtimes["cpu"]))
    assert nemo_asr.gpu_selected() is False
    assert Path(nemo_asr.binary_path()) == runtimes["cpu"]
    assert _value(nemo_asr.serve_command(), "--asr.backend.gpu") == "-1"


# ------------------------------------------------- start-up fallback


class _FakeServer:
    """A server process; the GPU one fails the way the test asks."""

    def __init__(self, command, gpu_behaviour: str, spawned: list) -> None:
        self.command = list(command)
        self.gpu = _value(self.command, "--asr.backend.gpu") == "0"
        self.pid = 5000 + len(spawned)
        self.returncode = 1 if (self.gpu and gpu_behaviour == "crash") else None
        spawned.append(self)

    def poll(self):
        return self.returncode

    def terminate(self):
        self.returncode = -15

    def kill(self):
        self.returncode = -9

    def wait(self, timeout=None):
        return self.returncode


def _fake_server_environment(monkeypatch, tmp_path: Path, gpu_behaviour: str) -> list:
    spawned: list[_FakeServer] = []
    monkeypatch.setattr(nemo_asr, "install_process_job", lambda: True)
    monkeypatch.setattr(nemo_asr, "_verify_model_file", lambda progress=None: None)
    monkeypatch.setattr(nemo_asr, "_local_appdata", lambda: str(tmp_path))
    monkeypatch.setattr(nemo_asr, "acquire_startup_guard", lambda port, timeout=0: None)
    monkeypatch.setattr(nemo_asr, "release_startup_guard", lambda token: None)
    monkeypatch.setattr(nemo_asr, "_port_is_open", lambda: False)
    monkeypatch.setattr(nemo_asr, "_port_owner", lambda: None)
    monkeypatch.setattr(nemo_asr, "_process", None)
    monkeypatch.setattr(nemo_asr, "_owned", False)
    monkeypatch.setattr(nemo_asr, "_shutting_down", False)
    monkeypatch.setattr(nemo_asr.subprocess, "Popen",
                        lambda command, **kwargs: _FakeServer(command, gpu_behaviour, spawned))

    def probe(timeout=1.0):
        # Only a running CPU server ever answers.
        live = spawned[-1] if spawned else None
        if live is not None and not live.gpu and live.poll() is None:
            return {"ready": True, "state": "ready"}
        return {"ready": False, "state": "closed"}

    monkeypatch.setattr(nemo_asr, "_probe", probe)
    return spawned


@pytest.mark.parametrize("gpu_behaviour", ["crash", "hang"])
def test_a_failed_gpu_server_is_replaced_by_the_cpu(runtimes, monkeypatch, tmp_path,
                                                    gpu_behaviour):
    spawned = _fake_server_environment(monkeypatch, tmp_path, gpu_behaviour)
    monkeypatch.setattr(nemo_asr, "GPU_READY_TIMEOUT", 0.3)
    nemo_asr.set_acceleration("nvidia")

    result = nemo_asr.ensure_server(timeout=10)

    assert result["ok"] is True
    assert [server.gpu for server in spawned] == [True, False]
    assert spawned[0].poll() is not None          # the GPU server was stopped
    assert nemo_asr.gpu_running() is False
    reason = nemo_asr.acceleration_status()["fallbackReason"]
    assert ("exited" in reason) if gpu_behaviour == "crash" else ("not ready" in reason)
    # This process does not try the GPU again.
    assert nemo_asr.gpu_selected() is False
    nemo_asr._process = None
    nemo_asr._owned = False


# ---------------------------------------------------------- the setting


def test_setting_is_refused_without_a_gpu(qapp, runtimes, tmp_path, monkeypatch):
    monkeypatch.setattr(nemo_asr, "_nvidia_cache", dict(GPU_MISSING))
    service = AsrService(preference_path=tmp_path / "asr.json")
    assert service.speechAcceleration == "cpu"
    assert service.setSpeechAcceleration("nvidia") is False
    assert service.speechAcceleration == "cpu"
    assert "none was found" in service.accelerationDescription


def test_setting_is_saved_and_restored(qapp, runtimes, tmp_path):
    path = tmp_path / "asr.json"
    service = AsrService(preference_path=path)
    assert service.setSpeechAcceleration("nvidia") is True
    assert json.loads(path.read_text(encoding="utf-8"))["speech_acceleration"] == "nvidia"
    assert nemo_asr.acceleration() == "nvidia"
    assert "next time LVX starts" in service.accelerationDescription

    nemo_asr.set_acceleration("cpu")
    restored = AsrService(preference_path=path)
    assert restored.speechAcceleration == "nvidia"
    assert nemo_asr.acceleration() == "nvidia"
