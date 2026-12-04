"""Actual process memory measurement.

``psutil`` is deliberately not a dependency. On Windows this uses
``GetProcessMemoryInfo`` through ``ctypes``; on Linux it reads
``/proc/self/status``; on macOS it reports ``ru_maxrss`` as peak only. GPU/driver
memory is not exposed by any of these APIs, so it is reported as unavailable
rather than guessed.
"""

from __future__ import annotations

import ctypes
import sys
import tracemalloc
from dataclasses import dataclass


@dataclass(frozen=True)
class MemorySample:
    rss_bytes: int | None
    private_bytes: int | None
    peak_rss_bytes: int | None
    python_bytes: int | None
    python_peak_bytes: int | None

    def as_dict(self) -> dict:
        return {
            "rss_mb": _mb(self.rss_bytes),
            "private_mb": _mb(self.private_bytes),
            "peak_rss_mb": _mb(self.peak_rss_bytes),
            "python_mb": _mb(self.python_bytes),
            "python_peak_mb": _mb(self.python_peak_bytes),
        }


def _mb(value: int | None) -> float | None:
    return None if value is None else round(value / (1024 * 1024), 2)


class _ProcessMemoryCounters(ctypes.Structure):
    _fields_ = [
        ("cb", ctypes.c_ulong),
        ("PageFaultCount", ctypes.c_ulong),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


def _windows_memory() -> tuple[int | None, int | None, int | None]:
    counters = _ProcessMemoryCounters()
    counters.cb = ctypes.sizeof(counters)
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.GetCurrentProcess.restype = ctypes.c_void_p
        process = kernel32.GetCurrentProcess()
        # K32GetProcessMemoryInfo lives in kernel32 on Windows 7+; psapi is the
        # fallback. argtypes matter: without them the 64-bit pseudo-handle is
        # truncated to 32 bits and the call fails with an invalid handle.
        query = getattr(kernel32, "K32GetProcessMemoryInfo", None)
        if query is None:
            query = ctypes.WinDLL("psapi", use_last_error=True).GetProcessMemoryInfo
        query.argtypes = [ctypes.c_void_p, ctypes.POINTER(_ProcessMemoryCounters), ctypes.c_ulong]
        query.restype = ctypes.c_int
        if not query(process, ctypes.byref(counters), counters.cb):
            return None, None, None
    except (OSError, AttributeError):
        return None, None, None
    return int(counters.WorkingSetSize), int(counters.PagefileUsage), int(counters.PeakWorkingSetSize)


def _linux_memory() -> tuple[int | None, int | None, int | None]:
    try:
        status = open("/proc/self/status", encoding="utf-8").read().splitlines()
    except OSError:
        return None, None, None
    values: dict[str, int] = {}
    for line in status:
        if ":" not in line:
            continue
        key, _, rest = line.partition(":")
        parts = rest.split()
        if parts and parts[0].isdigit():
            values[key.strip()] = int(parts[0]) * 1024
    return values.get("VmRSS"), values.get("VmData"), values.get("VmHWM")


def _macos_memory() -> tuple[int | None, int | None, int | None]:
    import resource

    peak = int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    return None, None, peak  # ru_maxrss is bytes on macOS


def process_memory() -> MemorySample:
    rss = private = peak = None
    if sys.platform == "win32":
        rss, private, peak = _windows_memory()
    elif sys.platform.startswith("linux"):
        rss, private, peak = _linux_memory()
    elif sys.platform == "darwin":
        rss, private, peak = _macos_memory()

    python_bytes = python_peak = None
    if tracemalloc.is_tracing():
        current, peak_python = tracemalloc.get_traced_memory()
        python_bytes, python_peak = current, peak_python

    return MemorySample(
        rss_bytes=rss,
        private_bytes=private,
        peak_rss_bytes=peak,
        python_bytes=python_bytes,
        python_peak_bytes=python_peak,
    )


def format_memory(sample: MemorySample) -> str:
    values = sample.as_dict()
    parts = []
    for key, label in (
        ("rss_mb", "RSS"),
        ("private_mb", "private"),
        ("peak_rss_mb", "peak RSS"),
        ("python_mb", "Python heap"),
    ):
        value = values.get(key)
        if value is not None:
            parts.append(f"{label} {value:.1f} MB")
    return " · ".join(parts) or "memory unavailable"
