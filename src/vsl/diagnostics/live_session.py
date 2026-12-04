"""Live-session metadata and low-overhead process observations."""

from __future__ import annotations

import os
import platform
import sys
import time
from pathlib import Path
from typing import Any

from .recorder import DiagnosticsService


def _safe(getter, default=None):
    try:
        return getter()
    except Exception:  # noqa: BLE001 - environment collection is optional
        return default


def collect_environment(app=None) -> dict:
    """Collect non-secret configuration for a report.

    Values that are not exposed by an existing production component are left
    absent or marked unavailable; this function never probes hardware or
    changes application state.
    """

    metadata: dict[str, Any] = {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "environment": f"{platform.system()} {platform.release()} · {platform.machine()}",
        "pid": os.getpid(),
    }
    if app is None:
        return metadata
    metadata["version"] = _safe(lambda: str(app.version), "")
    asr = getattr(app, "asr", None)
    if asr is not None:
        runtime = _safe(lambda: dict(asr.runtimeStatus), {}) or {}
        metadata.update({
            "asrModel": runtime.get("modelName") or "",
            "asrEndpoint": runtime.get("endpoint") or "",
            "audioDevice": _safe(lambda: str(asr.microphoneName), ""),
            "audioChannel": _safe(lambda: int(asr.inputChannelNumber), None),
            "audioHostApi": _safe(lambda: str(asr.inputDeviceHostApi), ""),
            "noiseSuppression": _safe(lambda: bool(asr.noiseSuppressionEnabled), None),
            "microphoneSensitivity": _safe(lambda: int(asr.microphoneSensitivity), None),
            "vad": _safe(lambda: dict(asr.vadSummary), {}),
            "micCheck": _safe(lambda: dict(asr.micCheck), {}),
        })
    try:
        from ..asr import nemo_asr
        metadata["rightContext"] = int(nemo_asr.RNNT_RIGHT_CONTEXT)
        metadata["asrModelName"] = str(nemo_asr.MODEL_NAME)
    except Exception:  # noqa: BLE001
        pass
    presentation = getattr(app, "presentation", None)
    if presentation is not None:
        metadata.update({
            "translation": _safe(lambda: str(presentation.translation), ""),
            "presentedReference": _safe(lambda: str(presentation.reference), ""),
        })
    navigation = getattr(app, "navigation", None)
    if navigation is not None:
        metadata["followState"] = _safe(lambda: str(navigation.followState), "")
        metadata["followStatus"] = _safe(lambda: str(navigation.statusText), "")
        metadata["followRetainedAfterTranslation"] = _safe(
            lambda: str(navigation.followRetainedAfterTranslation or ""), "")
        metadata["followStateLostAfterTranslation"] = _safe(
            lambda: navigation.followStateLostAfterTranslation, None)
        metadata["translationSelections"] = _safe(
            lambda: int(navigation.translationSelections), None)
    output = getattr(app, "output", None)
    if output is not None:
        metadata.update({
            "outputMode": _safe(lambda: str(output.mode), ""),
            "outputResolution": _safe(
                lambda: f"{int(output.width)}x{int(output.height)}", ""),
        })
    try:
        from PySide6.QtGui import QGuiApplication
        screens = QGuiApplication.screens()
        metadata["screens"] = [
            {
                "name": str(screen.name()),
                "width": int(screen.geometry().width()),
                "height": int(screen.geometry().height()),
                "refreshRate": round(float(screen.refreshRate()), 3),
                "devicePixelRatio": round(float(screen.devicePixelRatio()), 3),
            }
            for screen in screens
        ]
    except Exception:  # noqa: BLE001 - environment collection is optional
        metadata["screens"] = []
    ndi = getattr(app, "ndi", None)
    if ndi is not None:
        metadata.update({
            "ndiState": _safe(lambda: str(ndi.state), ""),
            "ndiSource": _safe(lambda: str(ndi.sourceName), ""),
            "ndiResolution": _safe(lambda: str(ndi.resolution), ""),
            "ndiFrameRate": _safe(lambda: str(ndi.frameRateText), ""),
        })
    return metadata


def _memory_mb(value: int | float) -> float:
    return round(float(value) / (1024 * 1024), 3)


def resource_sample(process=None) -> dict:
    """Sample CPU/memory without adding a production dependency.

    ``cpu_percent`` is a delta since the previous sample for the same process.
    A single sample is explicitly reported as an instantaneous observation, not
    a sermon-long average.  On Windows ``processCount`` is the number of OS
    processes visible to ``psutil.pids()``; it is not a thread or handle count.
    """

    try:
        import psutil
        proc = process or psutil.Process(os.getpid())
        memory = proc.memory_info()
        sample = {
            "cpuPercent": round(float(proc.cpu_percent(interval=None)), 3),
            "cpuSampleMethod": "psutil.Process.cpu_percent(interval=None); "
                                "first call for a process may report 0.0",
            "memoryWorkingSetMb": _memory_mb(memory.rss),
            "memoryPeakMb": _memory_mb(getattr(memory, "peak_wset", memory.rss)),
            "threadCount": int(proc.num_threads()),
            "processCount": len(psutil.pids()),
            "processCountScope": "operating-system processes visible to psutil.pids()",
            "childProcesses": len(proc.children(recursive=True)),
            "sampleIsInstantaneous": True,
            "sampledWall": time.time(),
        }
        try:
            sample["handleCount"] = int(proc.num_handles())
        except (AttributeError, NotImplementedError, OSError):
            sample["handleCount"] = None
        return sample
    except Exception as exc:  # noqa: BLE001
        return {"error": f"{exc.__class__.__name__}: {exc}"}


class ResourceSampler:
    """Repeated CPU/memory sampling with a real elapsed-time denominator.

    ``resource_sample`` is intentionally a single instantaneous observation.
    A sustained validation must use this sampler, which primes the process CPU
    counters, then derives CPU percent from ``cpu_times`` deltas between calls.
    It also records process/thread/handle scope so a process count cannot be
    mistaken for a thread count later.
    """

    def __init__(self, process=None) -> None:
        import psutil

        self._psutil = psutil
        self.process = process or psutil.Process(os.getpid())
        self.started_monotonic = time.monotonic()
        self.samples: list[dict] = []
        self._last_cpu = self.process.cpu_times()
        self._last_wall = time.monotonic()
        self._prime_cpu = self.process.cpu_percent(interval=None)

    def sample(self) -> dict:
        now = time.monotonic()
        cpu = self.process.cpu_times()
        elapsed = max(1e-6, now - self._last_wall)
        # psutil.Process.cpu_percent normalizes by wall time, not by logical
        # CPU count: one fully occupied core is 100%, and a multi-threaded
        # process can exceed 100%.  Do not divide by os.cpu_count().
        total = ((cpu.user + cpu.system)
                 - (self._last_cpu.user + self._last_cpu.system))
        cpu_percent = max(0.0, total / elapsed * 100.0)
        self._last_cpu = cpu
        self._last_wall = now
        row = {
            "elapsedSeconds": round(now - self.started_monotonic, 3),
            "cpuPercent": round(cpu_percent, 3),
            "cpuSampleMethod": "cpu_times delta over wall time; 100% = one logical CPU",
            "memoryWorkingSetMb": _memory_mb(self.process.memory_info().rss),
            "memoryPeakMb": _memory_mb(getattr(
                self.process.memory_info(), "peak_wset",
                self.process.memory_info().rss)),
            "threadCount": int(self.process.num_threads()),
            "processCount": len(self._psutil.pids()),
            "processCountScope": "operating-system processes visible to psutil.pids()",
            "childProcesses": len(self.process.children(recursive=True)),
            "sampleIsInstantaneous": True,
            "sampledWall": time.time(),
        }
        try:
            row["handleCount"] = int(self.process.num_handles())
        except (AttributeError, NotImplementedError, OSError):
            row["handleCount"] = None
        self.samples.append(row)
        return dict(row)

    def summary(self) -> dict:
        rows = list(self.samples)
        if not rows:
            return {"samples": 0, "samplingMethod": "not sampled"}
        fields = ("cpuPercent", "memoryWorkingSetMb", "memoryPeakMb",
                  "threadCount", "handleCount", "childProcesses")
        summary: dict[str, Any] = {
            "samples": len(rows),
            "durationSeconds": rows[-1].get("elapsedSeconds", 0.0),
            "samplingMethod": "ResourceSampler.sample() repeated during session",
        }
        for field in fields:
            values = [float(row[field]) for row in rows
                      if row.get(field) is not None]
            if values:
                summary[field] = {
                    "min": round(min(values), 3),
                    "median": round(sorted(values)[len(values) // 2], 3),
                    "max": round(max(values), 3),
                    "mean": round(sum(values) / len(values), 3),
                    "count": len(values),
                }
        return summary


class LiveDiagnosticSession:
    """Context manager for an operator-driven live diagnostic session."""

    def __init__(
        self,
        service: DiagnosticsService,
        app=None,
        *,
        mode: str = "live",
        session_id: str = "",
        metadata: dict | None = None,
        privacy: bool = True,
    ) -> None:
        self.service = service
        self.app = app
        self.mode = mode
        self.session_id = session_id
        self.metadata = dict(metadata or {})
        self.privacy = privacy

    def start(self):
        environment = collect_environment(self.app)
        environment.update(self.metadata)
        environment.setdefault("overallResult", "INCONCLUSIVE")
        return self.service.start(
            session_id=self.session_id,
            mode=self.mode,
            metadata=environment,
            privacy=self.privacy,
        )

    def stop(self, *, export: bool = True) -> dict:
        session = self.service.session
        if session is not None:
            session.metadata.update(resource_sample())
        snapshot = self.service.stop()
        if export and self.service.enabled is False and snapshot:
            result = self.service.export()
            snapshot["export"] = result
        return snapshot

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, exc_type, exc, tb):
        self.stop()
        return False


def default_session_root(root_dir: Path | str) -> Path:
    return Path(root_dir) / "bench_out" / "n1125_validation"
