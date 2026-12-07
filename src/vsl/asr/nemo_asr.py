"""Nemotron Speech Streaming English 0.6B through one NeMo-Speech.cpp server.

One persistent local server owns the model; one realtime WebSocket per active
listener owns the audio and transcript stream. This module also verifies the
VSL-managed model/runtime installation. There is deliberately no ASR fallback.

Public API retained for the VSL application:
    ensure_server()      reuse a healthy local server or start one
    server_status()      inspect readiness without starting anything
    NemotronListener     microphone/replay PCM16 -> WebSocket -> transcript
    shutdown()           stop only a server started by this process

Compatibility:
    * NemotronListener(on_text=..., on_state=..., on_level=..., ...)
    * on_text(text, final) is still called as before.
    * feed(), finish_input(), wait_ready(), stop(), running(), stats() remain.
    * optional on_event(event_dict) adds ordered, segment-aware transcript
      events without forcing existing callers to change immediately.

The code uses the NeMo-Speech.cpp realtime transcription protocol documented
at /v1/audio/transcriptions/realtime.  It does not use the unrelated VoiceChat
protocol at /v1/realtime.
"""
from __future__ import annotations

import asyncio
import atexit
import hashlib
import json
import logging
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from collections import deque
from pathlib import Path
from typing import Any, Callable

import numpy as np
from websockets.asyncio.client import connect

from ..process_ownership import (
    acquire_startup_guard,
    install_process_job,
    job_status,
    release_startup_guard,
)
from . import trace
from .vad import EnergyVAD

log = logging.getLogger(__name__)


def _env(name: str, default: str = "") -> str:
    """Read one VSL-owned environment override."""

    value = os.environ.get(f"VSL_{name}")
    return default if value is None else value


# Pinned English checkpoint and VSL-managed runtime. Any change to these values
# requires a new checksum, licence review and streaming verification.
MODEL_REPO = "nvidia/nemotron-speech-streaming-en-0.6b"
MODEL_REVISION = "ebe59e5a817142986528bbbee5dba8db7b38ed50"
MODEL_FILE = "nemotron-speech-streaming-en-0.6b.q8_0.gguf"
MODEL_BYTES = 699_872_960
MODEL_SHA256 = "d9a01898d2a611c8764e23a1c2f45e70bbd5a425dc4de93692ac951dd603812d"
MODEL_NAME = "Nemotron Speech Streaming English 0.6B (Q8_0)"
MODEL_EXPECTED_MB = round(MODEL_BYTES / 1048576, 1)
DEFAULT_LANGUAGE = "en"
# Streaming right context in 80 ms encoder frames. Measured on this machine
# (bench_out/nemotron_right_context, 40 trials per value): 13 -> 1120 ms median
# first partial, 4 -> 674 ms, 2 -> 558 ms, 1 -> 454 ms, with no WER regression
# and no dropped blocks. 1 is the fastest value that keeps every Bible
# reference in the synthetic corpus correct. Roll back with
# VSL_NEMOTRON_RIGHT_CONTEXT=13 (no code change needed).
RNNT_RIGHT_CONTEXT = 1
RUNTIME_VERSION = "0.3.0"
RUNTIME_REVISION = "69154fdf9de0e77f7c62d4472245fff7c79fd8f5"
REQUIRED_RUNTIME_FILES = (
    "nemo-speech.exe",
    "nemo_speech_asr.dll",
    "ggml.dll",
    "ggml-base.dll",
    "ggml-cpu.dll",
    "llama.dll",
    "llama-common.dll",
)
LANGUAGES = ({"code": "en", "name": "English", "tier": "ready"},)

# Resources live beside the application, not in a global cache. ``VSL_RESOURCE_ROOT``
# exists for a packaged build or an isolated test; the default is relocatable.
_PROJECT_ROOT = Path(__file__).resolve().parents[3]


def resource_root() -> Path:
    override = _env("RESOURCE_ROOT")
    if override:
        return Path(os.path.abspath(os.path.expandvars(os.path.expanduser(override))))
    candidates = [
        _PROJECT_ROOT,
        _PROJECT_ROOT / "resources",
        Path(sys.executable).resolve().parent,
        Path(sys.executable).resolve().parent / "resources",
    ]
    frozen_root = getattr(sys, "_MEIPASS", "")
    if frozen_root:
        # PyInstaller onedir: models/ and runtime/ sit directly under _MEIPASS.
        candidates.insert(0, Path(frozen_root))
        candidates.insert(0, Path(frozen_root) / "resources")
    for candidate in candidates:
        if (candidate / "models").is_dir() or (candidate / "runtime").is_dir():
            return candidate
    return _PROJECT_ROOT


def model_directory() -> Path:
    return (resource_root() / "models" / "nvidia"
            / MODEL_REPO.split("/")[-1] / MODEL_REVISION)


def runtime_directory() -> Path:
    return resource_root() / "runtime" / "nemo-speech" / RUNTIME_VERSION / "bin"


# ------------------------------------------------------- NVIDIA acceleration
#
# The CPU runtime above is always installed and is always the fallback. A
# computer with an NVIDIA GPU can run the official CUDA build of the *same*
# runtime release (same tag, same model, same server protocol) placed in
# runtime/nemo-speech/0.3.0-cuda/bin. It is not bundled with LVX: the Windows
# CUDA archive is about 485 MB. Measured on an integrated Intel GPU (Vulkan
# build), a GPU only frees the CPU; it did not make first words faster, so the
# option exists for NVIDIA cards, not for integrated graphics.
ACCELERATION_CPU = "cpu"
ACCELERATION_NVIDIA = "nvidia"
ACCELERATIONS = (ACCELERATION_CPU, ACCELERATION_NVIDIA)
CUDA_RUNTIME_ASSET = f"nemo-speech-{RUNTIME_VERSION}-windows-x86_64-cuda.zip"
CUDA_RUNTIME_BYTES = 508_625_181
CUDA_RUNTIME_SHA256 = "d0d32ae1bf6ee0534767a47b2aa0e9e2ff6fe39643465c0baae9301d04f6ed42"
REQUIRED_CUDA_RUNTIME_FILES = (
    "nemo-speech.exe",
    "nemo_speech_asr.dll",
    "ggml.dll",
    "ggml-base.dll",
    "ggml-cuda.dll",
)
#: A GPU server that is not ready by then is abandoned for the CPU runtime.
GPU_READY_TIMEOUT = 60.0

_acceleration = ACCELERATION_CPU
#: Why this process stopped using the GPU runtime ("" while it may use it).
_gpu_fallback = ""
#: Whether the server this process started is the GPU runtime.
_running_gpu = False
_nvidia_cache: dict | None = None
_nvidia_lock = threading.Lock()


def cuda_runtime_directory() -> Path:
    return (resource_root() / "runtime" / "nemo-speech"
            / f"{RUNTIME_VERSION}-cuda" / "bin")


def cuda_binary_path() -> str:
    override = _env("NEMOTRON_CUDA_BIN")
    if override:
        return os.path.abspath(os.path.expandvars(os.path.expanduser(override)))
    name = "nemo-speech.exe" if os.name == "nt" else "nemo-speech"
    return str(cuda_runtime_directory() / name)


def cuda_runtime_installed() -> bool:
    exe = cuda_binary_path()
    if _env("NEMOTRON_CUDA_BIN"):
        return os.path.isfile(exe)
    folder = os.path.dirname(exe)
    return all(os.path.isfile(os.path.join(folder, name))
               for name in REQUIRED_CUDA_RUNTIME_FILES)


def _nvidia_smi() -> str:
    found = shutil.which("nvidia-smi")
    if found:
        return found
    candidate = os.path.join(os.environ.get("SystemRoot") or r"C:\Windows",
                             "System32", "nvidia-smi.exe")
    return candidate if os.path.isfile(candidate) else ""


def parse_nvidia_smi(output: str) -> dict:
    """The first GPU from ``--query-gpu=name,memory.total --format=csv,noheader,nounits``."""

    for line in str(output or "").splitlines():
        parts = [part.strip() for part in line.split(",")]
        if parts and parts[0]:
            try:
                memory = int(float(parts[1])) if len(parts) > 1 else 0
            except ValueError:
                memory = 0
            return {"found": True, "name": parts[0], "memoryMb": memory, "error": ""}
    return {"found": False, "name": "", "memoryMb": 0, "error": "no NVIDIA GPU listed"}


def detect_nvidia_gpu(refresh: bool = False) -> dict:
    """Find an NVIDIA GPU through its driver's ``nvidia-smi``; cached per process.

    Every NVIDIA display driver installs ``nvidia-smi``. Without it there is no
    usable CUDA driver either, so "not found" is the right answer.
    """

    global _nvidia_cache
    with _nvidia_lock:
        if _nvidia_cache is not None and not refresh:
            return dict(_nvidia_cache)
        tool = _nvidia_smi()
        if not tool:
            info = {"found": False, "name": "", "memoryMb": 0,
                    "error": "no NVIDIA driver found"}
        else:
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
            try:
                result = subprocess.run(
                    [tool, "--query-gpu=name,memory.total",
                     "--format=csv,noheader,nounits"],
                    capture_output=True, text=True, timeout=5, creationflags=flags,
                )
            except (OSError, subprocess.SubprocessError) as exc:
                info = {"found": False, "name": "", "memoryMb": 0,
                        "error": f"nvidia-smi failed: {exc}"}
            else:
                if result.returncode == 0:
                    info = parse_nvidia_smi(result.stdout)
                else:
                    info = {"found": False, "name": "", "memoryMb": 0,
                            "error": f"nvidia-smi exited with code {result.returncode}"}
        _nvidia_cache = info
        return dict(info)


def set_acceleration(mode: str) -> str:
    """Choose the runtime for the next server this process starts."""

    global _acceleration
    value = str(mode or "").lower()
    _acceleration = value if value in ACCELERATIONS else ACCELERATION_CPU
    return _acceleration


def acceleration() -> str:
    return _acceleration


def gpu_selected() -> bool:
    """Whether the next server this process starts will be the GPU runtime."""

    if _acceleration != ACCELERATION_NVIDIA or _gpu_fallback:
        return False
    if _env("NEMOTRON_BIN"):
        # An explicit runtime override always wins (benchmarks, support).
        return False
    return cuda_runtime_installed() and detect_nvidia_gpu().get("found") is True


def gpu_running() -> bool:
    """Whether the server this process started is the GPU runtime."""

    return bool(_running_gpu)


def acceleration_status() -> dict:
    gpu = detect_nvidia_gpu()
    return {
        "requested": _acceleration,
        "gpuFound": bool(gpu.get("found")),
        "gpuName": str(gpu.get("name") or ""),
        "gpuMemoryMb": int(gpu.get("memoryMb") or 0),
        "gpuError": str(gpu.get("error") or ""),
        "runtimeInstalled": cuda_runtime_installed(),
        "runtimeFolder": str(os.path.dirname(cuda_binary_path())),
        "runtimeAsset": CUDA_RUNTIME_ASSET,
        "runtimeBytes": CUDA_RUNTIME_BYTES,
        "fallbackReason": _gpu_fallback,
        "willUseGpu": gpu_selected(),
        "usingGpu": bool(_running_gpu),
    }


def _is_gpu_binary(exe: str) -> bool:
    try:
        return (os.path.normcase(os.path.abspath(exe))
                == os.path.normcase(os.path.abspath(cuda_binary_path())))
    except (TypeError, ValueError):
        return False


HOST = "127.0.0.1"
try:
    PORT = int(_env("NEMOTRON_PORT", "8080"))
except ValueError:
    PORT = 8080
BASE_URL = f"http://{HOST}:{PORT}"
WS_URL = f"ws://{HOST}:{PORT}/v1/audio/transcriptions/realtime"
ENDPOINT = "/v1/audio/transcriptions/realtime"

SAMPLE_RATE = 16_000
SAMPLE_WIDTH_BYTES = 2
ENDPOINTING_MS = 800
START_TIMEOUT = 90.0
CONNECT_TIMEOUT = 10.0
FINALIZE_TIMEOUT = 8.0
FINALIZE_QUIET_S = 0.20
COMMIT_GRACE_S = 0.50
MAX_QUEUED_AUDIO_SECONDS = 3.0
MAX_QUEUED_BLOCKS = 64
MAX_WS_MESSAGE_BYTES = 1_048_576
LATENCY_HISTORY = 256

_END = object()
_LOCK = threading.RLock()
_process: subprocess.Popen | None = None
_owned = False
_log = None
_shutting_down = False
_last_check: tuple[float, dict | None] = (0.0, None)
last_error = ""
_verified_model_stat: tuple[str, int, int] | None = None
_ACTIVE_LISTENER_LOCK = threading.Lock()
_ACTIVE_LISTENER = None


def _claim_listener(listener) -> bool:
    """Enforce one app-wide listener/WebSocket at a time."""
    global _ACTIVE_LISTENER
    with _ACTIVE_LISTENER_LOCK:
        if _ACTIVE_LISTENER is not None and _ACTIVE_LISTENER is not listener:
            return False
        _ACTIVE_LISTENER = listener
        return True


def _release_listener(listener) -> None:
    global _ACTIVE_LISTENER
    with _ACTIVE_LISTENER_LOCK:
        if _ACTIVE_LISTENER is listener:
            _ACTIVE_LISTENER = None


def languages() -> list[dict]:
    return [dict(item) for item in LANGUAGES]


def normalize_language(language: str | None) -> str:
    """The English checkpoint accepts English only; never send ``auto``."""

    value = str(language or "").strip().casefold()
    if value in ("", "en", "en-us", "en-gb", "english"):
        return DEFAULT_LANGUAGE
    raise ValueError(f"this build supports English speech only, not {language!r}")


def default_language() -> str:
    try:
        return normalize_language(_env("NEMOTRON_LANGUAGE", DEFAULT_LANGUAGE))
    except ValueError:
        return DEFAULT_LANGUAGE


def _local_appdata() -> str:
    return os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")


def model_path() -> str:
    """Pinned VSL-owned GGUF; the application never downloads or searches caches."""

    override = _env("NEMOTRON_MODEL")
    if override:
        return os.path.abspath(os.path.expandvars(os.path.expanduser(override)))
    return str(model_directory() / MODEL_FILE)


def cpu_binary_path() -> str:
    """The always-installed CPU runtime (or an explicit runtime override)."""

    override = _env("NEMOTRON_BIN")
    if override:
        return os.path.abspath(os.path.expandvars(os.path.expanduser(override)))
    name = "nemo-speech.exe" if os.name == "nt" else "nemo-speech"
    return str(runtime_directory() / name)


def binary_path() -> str:
    """The runtime the next server will run: the NVIDIA build when selected."""

    if gpu_selected():
        return cuda_binary_path()
    return cpu_binary_path()


def model_ready() -> bool:
    try:
        return os.path.isfile(model_path()) and os.path.getsize(model_path()) == MODEL_BYTES
    except OSError:
        return False


def model_size_mb() -> float:
    try:
        return round(os.path.getsize(model_path()) / 1048576, 1)
    except OSError:
        return 0.0


def _hash_file(path: str, progress=None) -> str:
    digest = hashlib.sha256()
    done = 0
    last_percent = -1
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(8 * 1024 * 1024), b""):
            digest.update(block)
            done += len(block)
            percent = int(min(100, done * 100 / max(1, MODEL_BYTES)))
            # Never cross the thread boundary for every 8 MB block: the queued
            # Qt update is far more expensive than the hash itself.
            if progress is not None and (percent // 5 != last_percent // 5 or percent >= 100):
                last_percent = percent
                progress(percent / 100.0)
    return digest.hexdigest()


def _verification_cache_path() -> str:
    return os.path.join(_local_appdata(), "VSL", "model-verification.json")


def _cached_model_verification(key: tuple[str, int, int]) -> bool:
    try:
        with open(_verification_cache_path(), "r", encoding="utf-8") as fh:
            cached = json.load(fh)
    except (OSError, ValueError):
        return False
    return (
        isinstance(cached, dict)
        and cached.get("schemaVersion") == 1
        and cached.get("model") == key[0]
        and cached.get("bytes") == key[1]
        and cached.get("mtimeNs") == key[2]
        and str(cached.get("sha256") or "").lower() == MODEL_SHA256
        and cached.get("revision") == MODEL_REVISION
    )


def _write_model_verification(key: tuple[str, int, int], digest: str) -> None:
    path = _verification_cache_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        temp = path + ".tmp"
        with open(temp, "w", encoding="utf-8") as fh:
            json.dump({
                "schemaVersion": 1,
                "model": key[0],
                "bytes": key[1],
                "mtimeNs": key[2],
                "sha256": digest.lower(),
                "revision": MODEL_REVISION,
                "verifiedAt": time.strftime("%Y-%m-%dT%H:%M:%S"),
            }, fh, indent=2)
            fh.write("\n")
        os.replace(temp, path)
    except OSError:
        log.warning("could not persist model verification cache", exc_info=True)


def _runtime_version(exe: str, cwd: str | os.PathLike) -> str:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    try:
        result = subprocess.run(
            [exe, "--version"], capture_output=True, text=True, timeout=15,
            creationflags=flags, cwd=cwd,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError(f"Speech runtime could not start: {exc}") from exc
    output = f"{result.stdout or ''}\n{result.stderr or ''}".strip()
    if result.returncode != 0 or RUNTIME_VERSION not in output:
        raise RuntimeError(
            f"Speech runtime version mismatch: expected {RUNTIME_VERSION}, got {output!r}"
        )
    return output


def verify_runtime() -> dict:
    """Verify the VSL-owned native runtime and its pinned version.

    The CPU runtime is always verified: it is the fallback for every machine.
    When the NVIDIA runtime is selected it is checked too; a failure there
    switches this process back to the CPU instead of failing startup.
    """

    global _gpu_fallback
    exe = cpu_binary_path()
    runtime = runtime_directory()
    if not os.path.isfile(exe):
        raise RuntimeError(
            f"Speech runtime is missing from {runtime}. Restore the LVX runtime files."
        )
    missing = [name for name in REQUIRED_RUNTIME_FILES
               if not os.path.isfile(os.path.join(runtime, name))]
    if missing:
        raise RuntimeError(
            "Speech runtime is incomplete; missing " + ", ".join(missing)
        )
    output = _runtime_version(exe, runtime)
    report = {"binary": exe, "version": RUNTIME_VERSION, "output": output,
              "acceleration": ACCELERATION_CPU}
    if gpu_selected():
        gpu_exe = cuda_binary_path()
        try:
            gpu_output = _runtime_version(gpu_exe, os.path.dirname(gpu_exe))
        except RuntimeError as exc:
            _gpu_fallback = f"NVIDIA speech runtime check failed: {exc}"
            log.warning("%s; using the CPU runtime", _gpu_fallback)
        else:
            report.update({"binary": gpu_exe, "gpuOutput": gpu_output,
                           "acceleration": ACCELERATION_NVIDIA})
    return report


def verify_installation(progress=None) -> dict:
    """Cheap structural checks plus the full model SHA-256 for startup."""

    def report(value: float, note: str) -> None:
        if progress is not None:
            progress(max(0.0, min(1.0, value)), note)

    report(0.02, "Checking native speech runtime")
    runtime = verify_runtime()
    report(0.12, "Verifying English model integrity")
    _verify_model_file(
        lambda value: report(0.12 + 0.83 * value, "Verifying English model integrity")
    )
    report(0.98, "Speech resources verified")
    return {
        **runtime,
        "model": model_path(),
        "modelBytes": MODEL_BYTES,
        "modelSha256": MODEL_SHA256,
        "modelRevision": MODEL_REVISION,
    }


def _verify_model_file(progress=None) -> None:
    """Verify the pinned artifact once per process/stat tuple.

    Hashing 700 MB on every UI status poll would be wasteful, so the SHA-256 is
    checked only when the server is about to be spawned.  Size checks remain
    cheap and are used by status().
    """
    global _verified_model_stat
    path = model_path()
    try:
        info = os.stat(path)
    except OSError as exc:
        raise RuntimeError(f"Speech model is missing: {path}") from exc
    if info.st_size != MODEL_BYTES:
        raise RuntimeError(
            f"Speech model has {info.st_size} bytes; expected {MODEL_BYTES}: {path}"
        )
    key = (path, info.st_size, info.st_mtime_ns)
    if _verified_model_stat == key:
        if progress is not None:
            progress(1.0)
        return
    if _cached_model_verification(key):
        _verified_model_stat = key
        if progress is not None:
            progress(1.0)
        return
    actual = _hash_file(path, progress)
    if actual.lower() != MODEL_SHA256:
        raise RuntimeError(f"Speech model SHA-256 mismatch for {path}: {actual}")
    _verified_model_stat = key
    _write_model_verification(key, actual)


def _read_http_error(exc: urllib.error.HTTPError) -> dict:
    try:
        payload = json.loads(exc.read().decode("utf-8", "replace"))
    except Exception:
        payload = {}
    error = payload.get("error") if isinstance(payload, dict) else None
    message = error.get("message") if isinstance(error, dict) else None
    return {"http_status": exc.code, "error": str(message or exc.reason or exc)}


def _get(path: str, timeout: float = 1.0) -> dict:
    req = urllib.request.Request(
        BASE_URL + path, headers={"User-Agent": "VSL/1.0"}
    )
    with urllib.request.urlopen(req, timeout=timeout) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"{path} returned a non-object JSON response")
    return payload


def _probe(timeout: float = 1.0) -> dict:
    """Probe readiness and confirm the expected English streaming model."""
    try:
        ready = _get("/ready", timeout)
    except urllib.error.HTTPError as exc:
        detail = _read_http_error(exc)
        if exc.code == 503:
            return {
                "ready": False, "reachable": True, "state": "starting",
                "error": detail["error"], "http_status": 503,
            }
        return {
            "ready": False, "reachable": True, "state": "http_error",
            "error": detail["error"], "http_status": exc.code,
        }
    except (OSError, ValueError, urllib.error.URLError) as exc:
        return {"ready": False, "reachable": False, "state": "offline", "error": str(exc)}

    if not ready.get("ready"):
        return {
            "ready": False, "reachable": True, "state": "starting",
            "error": str(ready.get("error") or "server is not ready"),
        }

    try:
        models = _get("/v1/models", timeout)
    except urllib.error.HTTPError as exc:
        detail = _read_http_error(exc)
        return {
            "ready": False, "reachable": True,
            "state": "starting" if exc.code == 503 else "http_error",
            "error": detail["error"], "http_status": exc.code,
        }
    except (OSError, ValueError, urllib.error.URLError) as exc:
        return {"ready": False, "reachable": True, "state": "probe_error", "error": str(exc)}

    entries = models.get("data") if isinstance(models, dict) else None
    entries = entries if isinstance(entries, list) else []
    streaming = [
        m for m in entries
        if isinstance(m, dict) and bool(m.get("streaming"))
    ]
    if not streaming:
        return {
            "ready": False, "reachable": True, "state": "wrong_capability",
            "error": "server has no model reporting streaming=true",
        }
    chosen = streaming[0]
    served = str(chosen.get("id") or chosen.get("name") or "")
    if "nemotron-speech-streaming-en" not in served.lower():
        return {
            "ready": False, "reachable": True, "state": "wrong_model",
            "error": f"server is serving {served!r}, not the English streaming model",
        }
    return {
        "ready": True,
        "reachable": True,
        "state": "ready",
        "model": served,
        "device": str(ready.get("device") or ""),
        "capabilities": ready.get("capabilities") or [],
    }


def _port_is_open() -> bool:
    try:
        with socket.create_connection((HOST, PORT), timeout=0.25):
            return True
    except OSError:
        return False


def session_config(
    language: str = DEFAULT_LANGUAGE,
    *,
    word_timestamps: bool = False,
    endpointing_ms: int = ENDPOINTING_MS,
    speech_contexts: list[dict] | None = None,
) -> dict:
    """The English checkpoint's realtime session contract (no ``target_lang``)."""

    session: dict[str, Any] = {
        "sample_rate": SAMPLE_RATE,
        "language": normalize_language(language),
        "automatic_punctuation": True,
        "word_timestamps": bool(word_timestamps),
        "endpointing_ms": int(endpointing_ms),
    }
    if speech_contexts:
        session["speech_contexts"] = speech_contexts
    return session


def probe_streaming_context(timeout: float = 20.0) -> dict:
    """Open, configure and close a realtime session without opening the mic."""

    async def probe() -> dict:
        async with connect(
            WS_URL, open_timeout=timeout, close_timeout=2.0,
            max_size=MAX_WS_MESSAGE_BYTES,
        ) as ws:
            first = json.loads(await asyncio.wait_for(ws.recv(), timeout=timeout))
            if not isinstance(first, dict) or first.get("type") != "session.created":
                raise RuntimeError("speech server did not create a realtime session")
            await ws.send(json.dumps({
                "type": "session.update",
                "session": session_config(DEFAULT_LANGUAGE),
            }))
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                event = json.loads(await asyncio.wait_for(ws.recv(), timeout=timeout))
                if not isinstance(event, dict):
                    continue
                if event.get("type") == "session.updated":
                    return {"ok": True}
                if event.get("type") == "error":
                    raise RuntimeError(_event_error(event))
            raise RuntimeError("speech server did not acknowledge the streaming context")

    return asyncio.run(probe())


def _port_owner() -> int | None:
    try:
        import psutil
        for conn in psutil.net_connections(kind="inet"):
            if (conn.laddr and conn.laddr.port == PORT
                    and conn.status == psutil.CONN_LISTEN and conn.pid):
                return int(conn.pid)
    except Exception:
        pass
    return None


def server_status(force: bool = False) -> dict:
    global _last_check
    now = time.monotonic()
    if not force and _last_check[1] is not None and now - _last_check[0] < 1.0:
        result = dict(_last_check[1])
    else:
        result = _probe()
        result["pid"] = (
            _process.pid if _process is not None and _process.poll() is None
            else _port_owner()
        )
        result["owned"] = _owned
        result["url"] = BASE_URL
        result["error"] = result.get("error") or _last_error
        _last_check = (now, dict(result))
    result["binary"] = binary_path()
    result["model_path"] = model_path()
    result["model_bytes_ok"] = model_ready()
    return result


def _rotate_log(path: str, keep: int = 3, max_bytes: int = 5 * 1024 * 1024) -> None:
    try:
        if os.path.getsize(path) < max_bytes:
            return
    except OSError:
        return
    for index in range(keep, 0, -1):
        src = f"{path}.{index}"
        dst = f"{path}.{index + 1}"
        if index == keep:
            try:
                os.remove(src)
            except OSError:
                pass
        try:
            if os.path.exists(src):
                os.replace(src, dst)
        except OSError:
            pass
    try:
        os.replace(path, f"{path}.1")
    except OSError:
        pass


def _close_log() -> None:
    global _log
    if _log is not None:
        try:
            _log.close()
        except OSError:
            pass
        _log = None


def serve_command(exe: str | None = None) -> list[str]:
    """The exact server command, including the real ASR thread setting.

    ``--threads`` is the HTTP worker pool; ``--asr.backend.threads`` is CPU
    inference. They are kept separate on purpose.
    """

    exe = exe or binary_path()
    use_gpu = _is_gpu_binary(exe)
    command = [
        exe, "serve", "--asr-model", model_path(),
        "--host", HOST, "--port", str(PORT),
        "--no-ui",
        "--asr.backend.gpu", "0" if use_gpu else "-1",
        "--endpointing",
        "--stop-history-eou-ms", str(ENDPOINTING_MS),
        "--threads", _env("NEMOTRON_HTTP_THREADS", "2"),
    ]
    if use_gpu:
        # One live stream needs no server batching. With it on (the server
        # default) the GPU build of this release aborted after warm-up with
        # GGML_ASSERT(ne1 == ne11); off, it was ready in seconds. On the CPU
        # turning it off changed nothing measurable, so the CPU keeps the
        # shipped default. See docs/GPU_VULKAN_BENCHMARK.md.
        command.append("--asr.batching.enabled=false")
    try:
        # Measured on the reference i5: 3 inference threads cut sustained
        # machine CPU from 83% to 30-34% with identical transcripts, no drops
        # and comparable final latency. Set 0 to restore the runtime default.
        asr_threads = int(_env("NEMOTRON_ASR_THREADS", "3"))
    except ValueError:
        asr_threads = 3
    if asr_threads > 0:
        command.extend(["--asr.backend.threads", str(asr_threads)])
    try:
        right_context = int(_env("NEMOTRON_RIGHT_CONTEXT", str(RNNT_RIGHT_CONTEXT)))
    except ValueError:
        right_context = RNNT_RIGHT_CONTEXT
    command.extend(["--asr.streaming.rnnt_right_context", str(right_context)])
    return command


def _spawn() -> subprocess.Popen:
    global _log, _last_error, _running_gpu
    # The server is a child of this VSL process and must die with it even if
    # the operator kills the application instead of closing its window.
    install_process_job()
    exe = binary_path()
    if not exe or not os.path.isfile(exe):
        raise RuntimeError("Speech runtime is missing from LVX's managed runtime folder.")
    _running_gpu = _is_gpu_binary(exe)
    _verify_model_file()

    log_dir = os.path.join(_local_appdata(), "VSL", "logs")
    os.makedirs(log_dir, exist_ok=True)
    log_path = os.path.join(log_dir, "nemo-speech.log")
    _rotate_log(log_path)
    _log = open(log_path, "a", encoding="utf-8", buffering=1)

    # --threads is the HTTP worker pool, not the CPU inference thread count.
    # The measured ASR switch is --asr.backend.threads (0 = runtime default).
    command = serve_command(exe)
    try:
        right_context = command[
            command.index("--asr.streaming.rnnt_right_context") + 1]
    except ValueError:
        right_context = "runtime-default"
    _log.write(
        f"\n[{time.strftime('%Y-%m-%d %H:%M:%S')}] "
        f"starting {exe} with {MODEL_NAME}\n"
        f"acceleration={'nvidia-gpu' if _running_gpu else 'cpu'} "
        f"streaming rnnt_right_context={right_context} "
        f"(rollback: VSL_NEMOTRON_RIGHT_CONTEXT=13)\n"
    )
    _log.flush()
    log.info("Nemotron streaming right context: %s", right_context)
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    try:
        proc = subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=_log,
            stderr=subprocess.STDOUT,
            creationflags=flags,
            cwd=os.path.dirname(exe) or None,
        )
    except Exception:
        _log.close()
        _log = None
        raise
    _last_error = ""
    log.info(
        "spawned Nemotron pid=%s (process job installed=%s); %s",
        proc.pid, job_status().get("installed"), " ".join(command),
    )
    return proc


def _forget_gpu_process() -> None:
    global _running_gpu
    _running_gpu = False


def _fall_back_to_cpu(proc: subprocess.Popen, reason: str) -> subprocess.Popen:
    """Stop a failed GPU server and start the CPU runtime in its place.

    Called with the startup lock held. The reason is kept for the operator
    (Settings shows it), and this process does not try the GPU again.
    """

    global _gpu_fallback, _process, _owned, _running_gpu
    _gpu_fallback = reason
    log.warning("%s; restarting speech on the CPU", reason)
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
    _running_gpu = False
    _close_log()
    replacement = _spawn()
    _process = replacement
    _owned = True
    return replacement


def _acquire_lock(cancel_event: threading.Event | None, timeout: float) -> bool:
    deadline = time.monotonic() + max(0.1, timeout)
    while True:
        if cancel_event is not None and cancel_event.is_set():
            return False
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return False
        if _LOCK.acquire(timeout=min(0.25, remaining)):
            return True


def ensure_server(
    timeout: float = START_TIMEOUT,
    cancel_event: threading.Event | None = None,
) -> dict:
    """Reuse a healthy server or spawn exactly one; optionally cancel waiting.

    A listening but not-yet-ready port is never treated as permission to start a
    second server.  We wait for it to become a verified Nemotron service or fail.
    """
    global _process, _owned, _last_error, _last_check
    if _shutting_down:
        raise RuntimeError("application is shutting down")
    if not _acquire_lock(cancel_event, timeout=float(timeout)):
        raise RuntimeError("server startup cancelled or another startup is still in progress")
    guard = None
    try:
        # Another VSL instance may be loading the same server right now; wait
        # for it instead of spawning a second model process that cannot bind.
        guard = acquire_startup_guard(PORT, timeout=min(25.0, float(timeout)))
        if _shutting_down:
            raise RuntimeError("application is shutting down")
        if cancel_event is not None and cancel_event.is_set():
            raise RuntimeError("server startup cancelled")

        probe = _probe(timeout=0.75)
        proc = _process if _process is not None and _process.poll() is None else None

        if _process is not None and _process.poll() is not None:
            _process = None
            _owned = False
            _close_log()
            proc = None
            _forget_gpu_process()

        if probe.get("ready"):
            if proc is None:
                # A healthy server not owned by this process must never be killed
                # by shutdown().
                _process = None
                _owned = False
            _last_error = ""
            _last_check = (
                time.monotonic(),
                {**probe, "pid": proc.pid if proc else _port_owner(),
                 "owned": _owned, "url": BASE_URL},
            )
            return {"ok": True, "reused": proc is None, **probe,
                    "url": BASE_URL, "pid": proc.pid if proc else _port_owner()}

        if probe.get("state") in {"wrong_model", "wrong_capability", "http_error"}:
            raise RuntimeError(
                f"port {PORT} is occupied by a service that is not the expected "
                f"Nemotron streaming server: {probe.get('error')}"
            )

        if proc is None and not _port_is_open():
            if _shutting_down:
                raise RuntimeError("application is shutting down")
            _close_log()
            proc = _spawn()
            _process = proc
            _owned = True
        elif proc is None:
            # Something is listening but has not exposed a verified Nemotron
            # service yet.  Wait; do not launch another process on the same port.
            log.info("port %s is open but Nemotron is not ready; waiting for it", PORT)

        deadline = time.monotonic() + float(timeout)
        # The GPU runtime gets a shorter leash: if it has not answered by then,
        # speech starts on the CPU instead of leaving the operator waiting.
        gpu_deadline = (time.monotonic() + min(float(timeout), GPU_READY_TIMEOUT)
                        if proc is not None and _running_gpu else None)
        while time.monotonic() < deadline:
            if cancel_event is not None and cancel_event.is_set():
                raise RuntimeError("server startup cancelled")
            if proc is not None and _running_gpu and proc is _process:
                failed = ""
                if proc.poll() is not None:
                    failed = f"NVIDIA speech runtime exited with code {proc.returncode}"
                elif gpu_deadline is not None and time.monotonic() > gpu_deadline:
                    failed = (f"NVIDIA speech runtime was not ready within "
                              f"{int(GPU_READY_TIMEOUT)} s")
                if failed:
                    proc = _fall_back_to_cpu(proc, failed)
                    gpu_deadline = None
                    deadline = time.monotonic() + float(timeout)
                    continue
            if proc is not None and proc.poll() is not None:
                _last_error = f"nemo-speech exited with code {proc.returncode}"
                log_path = os.path.join(_local_appdata(), "VSL", "logs", "nemo-speech.log")
                raise RuntimeError(f"{_last_error}; see {log_path}")
            probe = _probe(timeout=0.75)
            if probe.get("ready"):
                _last_error = ""
                pid = proc.pid if proc is not None else _port_owner()
                _last_check = (
                    time.monotonic(),
                    {**probe, "pid": pid, "owned": _owned, "url": BASE_URL},
                )
                return {"ok": True, "reused": proc is None, **probe,
                        "url": BASE_URL, "pid": pid}
            if probe.get("state") in {"wrong_model", "wrong_capability", "http_error"}:
                raise RuntimeError(
                    f"server is not the expected Nemotron streaming service: {probe.get('error')}"
                )
            time.sleep(0.25)

        _last_error = "timed out waiting for a ready English streaming server"
        raise RuntimeError(_last_error)
    finally:
        release_startup_guard(guard)
        _LOCK.release()


def shutdown(timeout: float = 10.0) -> dict:
    """Stop only a server this process started; leave a reused server running.

    The startup thread can hold ``_LOCK`` while it waits for a loading server.
    Setting ``_shutting_down`` first makes that wait abort, and the bounded lock
    acquisition keeps a close from hanging if the thread is between checks.
    """
    global _process, _owned, _log, _shutting_down, _last_check
    _shutting_down = True
    acquired = _LOCK.acquire(timeout=5.0)
    if not acquired:
        log.warning("Nemotron shutdown could not take the startup lock; terminating directly")
    try:
        proc = _process
        if proc is None or not _owned:
            return {"ok": True, "stopped": False,
                    "reused": proc is not None and not _owned,
                    "job": job_status()}
        stopped = False
        forced = False
        try:
            if proc.poll() is None:
                log.info("stopping owned Nemotron pid=%s", proc.pid)
                proc.terminate()
                try:
                    proc.wait(timeout=timeout)
                except subprocess.TimeoutExpired:
                    log.warning("Nemotron pid=%s ignored terminate; killing", proc.pid)
                    proc.kill()
                    proc.wait(timeout=5)
                    forced = True
            stopped = True
            log.info("owned Nemotron pid=%s exited code=%s forced=%s",
                     proc.pid, proc.returncode, forced)
        finally:
            if acquired:
                _process = None
                _owned = False
                _last_check = (0.0, None)
                _close_log()
                _forget_gpu_process()
        return {"ok": True, "stopped": stopped, "forced": forced,
                "pid": proc.pid, "job": job_status()}
    finally:
        if acquired:
            _LOCK.release()


atexit.register(shutdown)


def _clean(text: str) -> str:
    return " ".join(str(text or "").split())


def _strip_language_tag(text: str) -> str:
    return re.sub(
        r"\s*<[a-z]{2,3}(?:-[a-z]{2,4})?>\s*$", "", str(text or ""), flags=re.I
    )


def _event_error(event: dict) -> str:
    err = event.get("error")
    if isinstance(err, dict):
        return str(err.get("message") or err.get("code") or err)
    return str(err or event.get("message") or event.get("code") or "server error")


def _validate_contexts(contexts: Any) -> list[dict]:
    """Validate explicit boosts; never enable a vocabulary by default."""
    if contexts is None:
        return []
    if not isinstance(contexts, (list, tuple)):
        raise TypeError("speech_contexts must be a list of {phrases, boost} objects")
    result: list[dict] = []
    for item in contexts:
        if not isinstance(item, dict):
            raise TypeError("each speech_context must be an object")
        phrases = item.get("phrases")
        if not isinstance(phrases, (list, tuple)):
            raise ValueError("speech_context phrases must be a list")
        clean_phrases = list(dict.fromkeys(
            _clean(str(p)) for p in phrases if _clean(str(p))
        ))
        if not clean_phrases:
            continue
        boost = float(item.get("boost", 2.5))
        if not 0.0 <= boost <= 5.0:
            raise ValueError("Nemotron RNNT phrase boost must be between 0 and 5")
        result.append({"phrases": clean_phrases, "boost": boost})
    return result


class NemotronListener:
    """One microphone/replay input, one WebSocket, one transcript stream."""

    def __init__(
        self,
        on_text: Callable[[str, bool], None] | None = None,
        on_state: Callable[[str, str], None] | None = None,
        on_capture_state: Callable[[str, str], None] | None = None,
        on_level: Callable[..., None] | None = None,
        device: int = -1,
        endpointing_ms: int = ENDPOINTING_MS,
        use_mic: bool = True,
        language: str | None = None,
        on_event: Callable[[dict], None] | None = None,
        on_audio: Callable[[bytes], None] | None = None,
        on_input: Callable[[int], None] | None = None,
        on_vad: Callable[[dict], None] | None = None,
        speech_contexts: list[dict] | tuple[dict, ...] | None = None,
        word_timestamps: bool = True,
        max_queued_audio_seconds: float = MAX_QUEUED_AUDIO_SECONDS,
        finalize_timeout: float = FINALIZE_TIMEOUT,
        mic_gain: float = 1.0,
        noise_suppression: bool = False,
        audio_source=None,
    ):
        self.on_text = on_text
        self.on_state = on_state
        self.on_capture_state = on_capture_state
        self.on_level = on_level
        self.on_event = on_event
        self.on_audio = on_audio
        self.on_input = on_input
        self.on_vad = on_vad
        self.vad = EnergyVAD() if use_mic else None
        self.device = device
        self.endpointing_ms = max(100, int(endpointing_ms))
        self.use_mic = bool(use_mic)
        self.language = normalize_language(
            default_language() if language is None else language
        )
        self.speech_contexts = _validate_contexts(speech_contexts)
        self.word_timestamps = bool(word_timestamps)
        self.max_queued_audio_seconds = max(0.5, float(max_queued_audio_seconds))
        self.finalize_timeout = max(1.0, float(finalize_timeout))
        self.mic_gain = max(0.1, min(4.0, float(mic_gain)))
        self.noise_suppression = bool(noise_suppression)
        # Optional already-selected mono source (VSL's channel adapter).  It
        # supplies PCM16 blocks exactly like MicCapture, so the listener keeps
        # its VAD, queue and Nemotron path unchanged.
        self.audio_source = audio_source

        self.detected_language = ""
        self.error: str | None = None
        self.last_error: str | None = None
        self.active_device = None
        self.backend = ""
        self.blocks = 0
        self.heard_chars = 0
        self.finalized = 0
        self.words = 0
        self.reconnects = 0
        self.dropped = 0
        self.dropped_samples = 0
        self.backlog = 0
        self.backlog_ms = 0.0
        self.fallback = False  # retained for older UI; always False
        self.stream_config: tuple = ()
        self.unfinalized_segments = 0
        self.finalize_timed_out = False

        self._thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stop = threading.Event()
        self._connected = threading.Event()
        self._finished = threading.Event()
        self._queue: asyncio.Queue | None = None
        self._capture_thread: threading.Thread | None = None
        self._mic = None
        self._queue_bytes = 0
        self._sent_blocks = 0
        self._end_enqueued = False
        self._input_finished = threading.Event()
        self._started_at = 0.0
        self._first_audio_at = 0.0
        self._first_input_seen = False
        self._last_audio_at = 0.0
        self._last_voice_at = 0.0
        self._voice_at_last_final = 0.0
        self._first_partial_at = 0.0
        self._last_final_at = 0.0
        self._final_latencies: deque[float] = deque(maxlen=LATENCY_HISTORY)
        self._active = ""
        self._phase = "idle"
        self._session_id = ""
        self._segment_id = 0
        self._sequence = 0
        self._commit_sent_at = 0.0
        self._completed_after_commit = False
        self._last_completion_at = 0.0

    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def wait_ready(self, timeout: float = START_TIMEOUT) -> bool:
        """Return promptly on either connection or startup failure."""
        deadline = time.monotonic() + max(0.0, float(timeout))
        while not self._connected.is_set():
            if self._finished.is_set():
                return False
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return False
            self._finished.wait(min(0.05, remaining))
        return True

    def feed(self, pcm: bytes | bytearray | memoryview) -> None:
        """Inject mono little-endian PCM16; intended for deterministic replay tests."""
        if self._loop is None or self._queue is None:
            raise RuntimeError("listener is not connected")
        data = bytes(pcm)
        if not data:
            return
        if len(data) % SAMPLE_WIDTH_BYTES:
            raise ValueError("PCM16 data length must be a multiple of two bytes")
        try:
            self._loop.call_soon_threadsafe(self._enqueue, data)
        except RuntimeError as exc:
            raise RuntimeError("listener event loop is not available") from exc

    def finish_input(self) -> None:
        """Queue one end marker after all already-submitted audio blocks."""
        if self._input_finished.is_set():
            return
        self._input_finished.set()
        loop, queue = self._loop, self._queue
        if loop is not None and queue is not None and not loop.is_closed():
            try:
                loop.call_soon_threadsafe(self._enqueue_end)
            except RuntimeError:
                pass

    def _safe_state(self, phase: str, note: str = "") -> None:
        self._phase = phase
        if self.on_state:
            try:
                self.on_state(phase, note)
            except Exception:
                log.exception("Nemotron on_state callback failed")

    def _emit_event(self, kind: str, text: str = "", **extra: Any) -> None:
        if not self.on_event:
            return
        self._sequence += 1
        event = {
            "session_id": self._session_id,
            "segment_id": self._segment_id,
            "sequence": self._sequence,
            "type": kind,
            "text": text,
            "language": self.detected_language or self.language,
            "timestamp": time.monotonic(),
            **extra,
        }
        trace.record("emit", event_type=kind, chars=len(text))
        try:
            self.on_event(event)
        except Exception:
            log.exception("Nemotron on_event callback failed")

    def _dispatch_loop(self, callback: Callable[..., None] | None, *args: Any) -> None:
        """Run capture-thread callbacks on the listener event-loop thread."""
        if callback is None:
            return
        loop = self._loop
        if loop is not None and not loop.is_closed():
            try:
                loop.call_soon_threadsafe(callback, *args)
                return
            except RuntimeError:
                pass
        try:
            callback(*args)
        except Exception:
            log.exception("Nemotron callback failed")

    def _emit_text(self, text: str, final: bool) -> None:
        if self.on_text:
            try:
                self.on_text(text, final)
            except Exception:
                log.exception("Nemotron on_text callback failed")

    def _snapshot(self) -> dict:
        return {
            "block": self.blocks,
            "heardChars": self.heard_chars,
            "finalized": self.finalized,
            "words": self.words,
            "reconnects": self.reconnects,
            "dropped": self.dropped,
            "dropped_samples": self.dropped_samples,
            "backlog": self.backlog,
            "backlog_ms": round(self.backlog_ms, 1),
            "phase": self._phase,
            "unfinalized_segments": self.unfinalized_segments,
        }

    def start(self) -> dict:
        if self.running():
            return {"ok": True, "already": True}
        if not _claim_listener(self):
            self.error = "another NemotronListener is already active; LVX permits one live transcript stream"
            self._finished.set()
            return {"ok": False, "error": self.error}
        self._stop.clear()
        self._connected.clear()
        self._finished.clear()
        self._input_finished.clear()
        self._end_enqueued = False
        self._queue = None
        self._loop = None
        self._capture_thread = None
        self._queue_bytes = 0
        self._sent_blocks = 0
        self.error = None
        self.last_error = None
        self.blocks = self.heard_chars = self.finalized = self.words = 0
        self.reconnects = self.dropped = self.dropped_samples = self.backlog = 0
        self.backlog_ms = 0.0
        self.unfinalized_segments = 0
        self.finalize_timed_out = False
        self._started_at = time.monotonic()
        self._first_audio_at = self._last_audio_at = self._last_voice_at = 0.0
        self._first_input_seen = False
        self._voice_at_last_final = 0.0
        self._first_partial_at = self._last_final_at = 0.0
        self._final_latencies.clear()
        self._active = ""
        self._session_id = uuid.uuid4().hex
        self._segment_id = 1
        self._sequence = 0
        self._commit_sent_at = 0.0
        self._completed_after_commit = False
        self._last_completion_at = 0.0
        self.detected_language = ""
        self._thread = threading.Thread(
            target=self._run, name="verse-nemotron", daemon=True
        )
        try:
            self._thread.start()
        except Exception:
            _release_listener(self)
            self._finished.set()
            raise
        return {"ok": True, "starting": True, "session_id": self._session_id}

    def stop(self, timeout: float = 20.0) -> dict:
        self._stop.set()
        # Wake a capture thread blocked in stream.read(); otherwise close waits
        # for the next audio block (or the 20 s stall watchdog).
        mic = self._mic
        if mic is not None:
            try:
                mic.abort()
            except Exception:  # noqa: BLE001 - teardown must continue
                pass
        # In mic mode the capture worker enqueues END only after it exits, so
        # already captured audio remains ordered ahead of the sentinel.
        if not self.use_mic:
            self.finish_input()
        capture = self._capture_thread
        if capture is not None and capture is not threading.current_thread():
            capture.join(timeout=min(3.0, max(0.1, timeout)))
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=max(0.1, timeout))
        alive = bool(thread and thread.is_alive())
        if alive:
            self.error = "Nemotron did not finish finalising within the stop timeout"
            return {"ok": False, "error": self.error, **self._snapshot()}
        return {
            "ok": self.error is None,
            "finalized": self.finalized,
            "words": self.words,
            "error": self.error,
            "finalize_timed_out": self.finalize_timed_out,
            **self._snapshot(),
        }

    def _update_backlog(self) -> None:
        q = self._queue
        self.backlog = q.qsize() if q is not None else 0
        self.backlog_ms = (
            self._queue_bytes / (SAMPLE_RATE * SAMPLE_WIDTH_BYTES) * 1000.0
        )

    def _enqueue(self, data: bytes) -> None:
        q = self._queue
        if q is None or self._end_enqueued or not data:
            return
        if len(data) % SAMPLE_WIDTH_BYTES:
            self.dropped += 1
            self.dropped_samples += len(data) // SAMPLE_WIDTH_BYTES
            return

        max_bytes = int(
            self.max_queued_audio_seconds * SAMPLE_RATE * SAMPLE_WIDTH_BYTES
        )
        # Keep one queue slot reserved for _END.  When overloaded, discard the
        # oldest complete block so latency stays bounded and the newest speech
        # can still be heard.  Every discarded sample is counted explicitly.
        while q.qsize() >= MAX_QUEUED_BLOCKS or self._queue_bytes + len(data) > max_bytes:
            try:
                old = q.get_nowait()
            except asyncio.QueueEmpty:
                break
            if old is _END:
                self._end_enqueued = True
                return
            self._queue_bytes = max(0, self._queue_bytes - len(old))
            self.dropped += 1
            self.dropped_samples += len(old) // SAMPLE_WIDTH_BYTES

        if len(data) > max_bytes:
            self.dropped += 1
            self.dropped_samples += len(data) // SAMPLE_WIDTH_BYTES
            self._update_backlog()
            return

        q.put_nowait(data)
        self._queue_bytes += len(data)
        if not self._first_input_seen:
            self._first_input_seen = True
            if self.on_input is not None:
                try:
                    self.on_input(len(data))
                except Exception:
                    log.exception("Nemotron on_input callback failed")
        now = time.monotonic()
        if not self._first_audio_at:
            self._first_audio_at = now
        self._last_audio_at = now
        try:
            values = np.frombuffer(data, dtype=np.int16)
            peak = max(int(values.max()), -int(values.min()))
            if peak >= 300:
                self._last_voice_at = now
        except (TypeError, ValueError, BufferError):
            pass
        self.blocks += 1
        self._update_backlog()
        trace.record(
            "enqueue", seq=self.blocks, qdepth=q.qsize(),
            backlog_ms=round(self.backlog_ms, 3),
        )

    def _enqueue_end(self) -> None:
        q = self._queue
        if q is None or self._end_enqueued:
            return
        while q.full():
            try:
                old = q.get_nowait()
            except asyncio.QueueEmpty:
                break
            if old is not _END:
                self._queue_bytes = max(0, self._queue_bytes - len(old))
                self.dropped += 1
                self.dropped_samples += len(old) // SAMPLE_WIDTH_BYTES
        q.put_nowait(_END)
        self._end_enqueued = True
        self._update_backlog()

    async def _sender(self, ws) -> None:
        q = self._queue
        if q is None:
            raise RuntimeError("audio queue was not initialized")
        while True:
            data = await q.get()
            if data is _END:
                break
            send_started = time.perf_counter()
            await ws.send(data)
            trace.record(
                "sent", seq=self._sent_blocks + 1,
                send_ms=round((time.perf_counter() - send_started) * 1000.0, 3),
                qdepth=q.qsize(),
            )
            self._sent_blocks += 1
            self._queue_bytes = max(0, self._queue_bytes - len(data))
            self._update_backlog()
        # The explicit commit asks the server to finalise the buffered tail.
        await ws.send(json.dumps({"type": "input_audio_buffer.commit"}))
        self._commit_sent_at = time.monotonic()
        trace.record("commit", blocks_sent=self._sent_blocks)

    def _has_pending_final(self) -> bool:
        return bool(self._active.strip()) or self._last_voice_at > self._voice_at_last_final

    async def _receiver(self, ws) -> None:
        while True:
            timeout = 0.25 if self._commit_sent_at else None
            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=timeout) if timeout else await ws.recv()
            except asyncio.TimeoutError:
                if self._commit_sent_at:
                    pending = self._has_pending_final()
                    if not pending:
                        now = time.monotonic()
                        if now - self._commit_sent_at < COMMIT_GRACE_S:
                            continue
                        if (self._last_completion_at and
                                now - self._last_completion_at < FINALIZE_QUIET_S):
                            continue
                        return
                    if time.monotonic() - self._commit_sent_at >= self.finalize_timeout:
                        self.finalize_timed_out = True
                        self.unfinalized_segments = 1
                        self.error = (
                            "server accepted the final audio commit but did not deliver "
                            "the completed transcription before the finalization timeout"
                        )
                        self._emit_event("unfinalized", self._active, reason=self.error)
                        return
                continue

            trace.record("recv", bytes=len(raw), blocks_sent=self._sent_blocks)
            try:
                event = json.loads(raw)
            except (TypeError, ValueError):
                continue
            if not isinstance(event, dict):
                continue
            kind = event.get("type")

            if kind == "conversation.item.input_audio_transcription.delta":
                delta = _strip_language_tag(str(event.get("delta") or ""))
                if not delta:
                    continue
                self._remember_language(event)
                self._active += delta
                self.heard_chars += len(delta)
                if not self._first_partial_at:
                    self._first_partial_at = time.monotonic()
                trace.record(
                    "partial", blocks_sent=self._sent_blocks,
                    chars=len(self._active), segment=self._segment_id,
                    preview=self._active[:48],
                )
                self._emit_event("partial", self._active, item_id=event.get("item_id"))
                self._emit_text(self._active, False)

            elif kind == "conversation.item.input_audio_transcription.completed":
                text = _clean(event.get("transcript") or self._active)
                self._remember_language(event)
                text = _clean(_strip_language_tag(text))
                words = event.get("words")
                if isinstance(words, list):
                    self.words += len(words)
                now = time.monotonic()
                if text:
                    trace.record(
                        "final", blocks_sent=self._sent_blocks, chars=len(text),
                        segment=self._segment_id,
                        words=len(words) if isinstance(words, list) else None,
                        preview=text[:48],
                    )
                    self.finalized += 1
                    self._last_final_at = now
                    self._last_completion_at = now
                    self._completed_after_commit = bool(self._commit_sent_at)
                    if self._last_voice_at:
                        self._final_latencies.append(max(0.0, now - self._last_voice_at))
                    self._emit_event(
                        "final", text, item_id=event.get("item_id"),
                        words=words if isinstance(words, list) else None,
                    )
                    self._emit_text(text, True)
                self._active = ""
                self._voice_at_last_final = self._last_voice_at
                self._segment_id += 1

            elif kind == "input_audio_buffer.committed":
                # Acknowledgement that audio was committed, not proof that its
                # final transcription is ready.  Keep receiving.
                continue

            elif kind == "error":
                raise RuntimeError(_event_error(event))
            # session.created/session.updated and other informational events
            # are intentionally ignored after the handshake.

    async def _handshake(self, ws) -> None:
        first = json.loads(await asyncio.wait_for(ws.recv(), timeout=10.0))
        if not isinstance(first, dict):
            raise RuntimeError("server sent an invalid WebSocket greeting")
        if first.get("type") == "error":
            raise RuntimeError(_event_error(first))
        if first.get("type") != "session.created":
            raise RuntimeError(
                f"expected session.created, received {first.get('type')!r}"
            )

        session = session_config(
            self.language,
            word_timestamps=self.word_timestamps,
            endpointing_ms=self.endpointing_ms,
            speech_contexts=self.speech_contexts or None,
        )
        await ws.send(json.dumps({"type": "session.update", "session": session}))

        deadline = time.monotonic() + 10.0
        while time.monotonic() < deadline:
            event = json.loads(await asyncio.wait_for(ws.recv(), timeout=10.0))
            if not isinstance(event, dict):
                continue
            kind = event.get("type")
            if kind == "session.updated":
                self.stream_config = (
                    SAMPLE_RATE, self.language, self.endpointing_ms,
                    self.word_timestamps, bool(self.speech_contexts),
                )
                return
            if kind == "error":
                raise RuntimeError(_event_error(event))
        raise RuntimeError("server did not acknowledge the session configuration")

    def _start_capture(self) -> None:
        if not self.use_mic or (self._capture_thread and self._capture_thread.is_alive()):
            return
        # Late import avoids the speech.py <-> nemo_asr.py import cycle.
        from .capture import MicCapture, preferred_device

        source = self.audio_source
        device = (
            preferred_device()
            if source is None and (self.device is None or int(self.device) < 0)
            else (getattr(source, "device", self.device) if source is not None
                  else int(self.device))
        )
        self.active_device = device

        def capture() -> None:
            try:
                def state_from_capture(phase: str, note: str = "") -> None:
                    self._dispatch_loop(self._safe_state, phase, note)
                    if self.on_capture_state is not None:
                        self._dispatch_loop(self.on_capture_state, phase, note)

                def level_from_capture(*values: Any) -> None:
                    self._dispatch_loop(self.on_level, *values)

                if source is not None:
                    mic = source
                else:
                    mic = MicCapture(device, state_from_capture, level_from_capture,
                                     on_audio=self.on_audio, gain=self.mic_gain,
                                     noise_suppression=self.noise_suppression)
                self._mic = mic
                for block in mic.blocks(self._stop):
                    if self._stop.is_set() or self._loop is None:
                        break
                    if self.vad is not None:
                        vad_started = time.perf_counter()
                        try:
                            for vad_event in self.vad.process(bytes(block)):
                                if vad_event.kind == "speech_start":
                                    trace.record(
                                        "vad_onset",
                                        rms=round(vad_event.rms, 1),
                                        threshold=round(vad_event.threshold, 1),
                                    )
                                self._dispatch_loop(self.on_vad, vad_event.as_dict())
                        except Exception:  # noqa: BLE001 - diagnostics never stop audio
                            log.exception("VAD processing failed")
                        trace.record(
                            "vad",
                            ms=round((time.perf_counter() - vad_started) * 1000.0, 3),
                        )
                    try:
                        self._loop.call_soon_threadsafe(self._enqueue, bytes(block))
                    except RuntimeError:
                        break
            except Exception as exc:  # noqa: BLE001 - surfaced to application status
                self.error = f"microphone: {exc}"
                self._dispatch_loop(self._safe_state, "error", self.error)
                self._stop.set()
            finally:
                self._mic = None
                self.finish_input()

        self._capture_thread = threading.Thread(
            target=capture, name="verse-nemotron-mic", daemon=True
        )
        self._capture_thread.start()

    def _discard_pending(self) -> None:
        """A reconnected decoder cannot safely resume stale queued audio."""
        if self._active:
            self._emit_event("discarded", self._active, reason="WebSocket reconnected")
        self._active = ""
        self._segment_id += 1
        q = self._queue
        if q is None:
            return
        while True:
            try:
                item = q.get_nowait()
            except asyncio.QueueEmpty:
                break
            if item is not _END:
                self._queue_bytes = max(0, self._queue_bytes - len(item))
                self.dropped += 1
                self.dropped_samples += len(item) // SAMPLE_WIDTH_BYTES
        self._update_backlog()

    def set_mic_gain(self, gain: float) -> None:
        """Change sensitivity on the live capture stream, never a second stream."""

        value = max(0.1, min(4.0, float(gain)))
        self.mic_gain = value
        mic = self._mic
        if mic is not None:
            mic.gain = value

    def set_noise_suppression(self, enabled: bool) -> None:
        """Toggle suppression on the live capture stream without reopening it."""

        value = bool(enabled)
        self.noise_suppression = value
        mic = self._mic
        if mic is not None:
            mic.set_noise_suppression(value)

    async def _main(self) -> None:
        self._safe_state("starting", "loading or reusing the persistent Nemotron server")
        server = await asyncio.to_thread(ensure_server, START_TIMEOUT, self._stop)
        if self._stop.is_set():
            return
        self.backend = str(server.get("device") or "cpu")
        self._safe_state("ready", f"Nemotron server ready on {server.get('url')}")
        self._queue = asyncio.Queue(maxsize=MAX_QUEUED_BLOCKS + 1)

        failures = 0
        while not self._stop.is_set():
            if self._input_finished.is_set() and self._end_enqueued:
                break
            connected_at = time.monotonic()
            try:
                async with connect(
                    WS_URL,
                    open_timeout=CONNECT_TIMEOUT,
                    close_timeout=3,
                    ping_interval=20,
                    ping_timeout=20,
                    max_size=MAX_WS_MESSAGE_BYTES,
                    max_queue=32,
                    compression=None,
                ) as ws:
                    await self._handshake(ws)
                    self._connected.set()
                    self.error = None
                    self._safe_state("listening", "streaming 16 kHz mono PCM16")
                    self._start_capture()

                    sender = asyncio.create_task(self._sender(ws), name="nemotron-audio-sender")
                    receiver = asyncio.create_task(self._receiver(ws), name="nemotron-event-receiver")
                    try:
                        done, pending = await asyncio.wait(
                            {sender, receiver}, return_when=asyncio.FIRST_COMPLETED
                        )
                        if sender in done:
                            sender.result()
                            if receiver not in done:
                                await receiver
                        else:
                            receiver.result()
                            if not self._stop.is_set() and not self._input_finished.is_set():
                                raise ConnectionError(
                                    "realtime WebSocket closed while audio was being sent"
                                )
                            if not sender.done():
                                sender.cancel()
                                await asyncio.gather(sender, return_exceptions=True)
                    finally:
                        for task in (sender, receiver):
                            if not task.done():
                                task.cancel()
                        await asyncio.gather(sender, receiver, return_exceptions=True)

                    if self._stop.is_set() or self._input_finished.is_set():
                        break
                    raise ConnectionError("realtime stream closed unexpectedly")

            except Exception as exc:  # noqa: BLE001 - reconnect or report
                if self._stop.is_set() or self._input_finished.is_set():
                    if not isinstance(exc, asyncio.CancelledError):
                        self.last_error = str(exc)
                    if self._has_pending_final():
                        self.unfinalized_segments = 1
                        if self.error is None:
                            self.error = (
                                "connection closed before the pending transcript was finalised: "
                                f"{exc}"
                            )
                        self._emit_event("unfinalized", self._active, reason=self.error)
                    break
                runtime = time.monotonic() - connected_at
                failures = 1 if runtime >= 10.0 else failures + 1
                self.reconnects += 1
                self.last_error = str(exc)
                self.error = f"connection lost: {exc}"
                self._discard_pending()
                self._safe_state("reconnecting", f"attempt {failures} after {exc}")
                if failures >= 5:
                    self.error = f"realtime connection failed after 5 consecutive attempts: {exc}"
                    self._safe_state("error", self.error)
                    break
                await asyncio.sleep(min(2.0, 0.25 * failures))
                try:
                    await asyncio.to_thread(ensure_server, START_TIMEOUT, self._stop)
                except Exception as server_exc:  # noqa: BLE001
                    if self._stop.is_set():
                        break
                    self.error = f"server unavailable: {server_exc}"

    def _run(self) -> None:
        loop = asyncio.new_event_loop()
        self._loop = loop
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(self._main())
        except Exception as exc:  # noqa: BLE001 - surfaced through status
            if not self._stop.is_set():
                self.error = str(exc)
                self.last_error = str(exc)
                self._safe_state("error", str(exc))
        finally:
            self._stop.set()
            capture = self._capture_thread
            if capture is not None and capture is not threading.current_thread():
                capture.join(timeout=5.0)
                if capture.is_alive() and self.error is None:
                    self.error = "microphone capture thread did not stop cleanly"
            try:
                loop.run_until_complete(loop.shutdown_asyncgens())
            except Exception:
                pass
            loop.close()
            self._loop = None
            self._queue = None
            self._capture_thread = None
            self._safe_state("idle" if not self.error else "error", self.error or "")
            _release_listener(self)
            self._finished.set()

    def _remember_language(self, event: dict) -> None:
        value = event.get("language")
        if not value:
            values = event.get("languages")
            value = values[0] if isinstance(values, list) and values else values
        if value:
            self.detected_language = str(value)

    def stats(self) -> dict:
        now = time.monotonic()
        sorted_latencies = sorted(self._final_latencies)
        median = sorted_latencies[len(sorted_latencies) // 2] if sorted_latencies else None
        return {
            **self._snapshot(),
            "elapsed": round(now - self._started_at, 2) if self._started_at else 0,
            "first_partial_ms": (
                round((self._first_partial_at - self._first_audio_at) * 1000)
                if self._first_partial_at and self._first_audio_at else None
            ),
            "final_latency_ms": (
                round(self._final_latencies[-1] * 1000) if self._final_latencies else None
            ),
            "final_latency_median_ms": round(median * 1000) if median is not None else None,
            "last_final_age_ms": (
                round((now - self._last_final_at) * 1000) if self._last_final_at else None
            ),
            "backend": self.backend,
            "language": self.language,
            "detected_language": self.detected_language,
            "error": self.error,
            "last_error": self.last_error,
            "session_id": self._session_id,
            "segment_id": self._segment_id,
            "finalize_timed_out": self.finalize_timed_out,
            "stream_config": self.stream_config,
            "vad": self.vad.summary() if self.vad is not None else None,
        }


if __name__ == "__main__":
    info = ensure_server()
    print(json.dumps(info, indent=2))
    if "--stop" in sys.argv:
        print(json.dumps(shutdown(), indent=2))
