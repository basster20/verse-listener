"""Windows process ownership for every process a VSL instance starts.

Nemotron is the only long-lived child VSL creates, but it is started from the
application process and must die with it even when the application is killed
instead of closed.  A Windows Job Object with ``KILL_ON_JOB_CLOSE`` gives that
guarantee without naming processes or searching the system: the job belongs to
this VSL process only, every child inherits it, and the kernel terminates the
members when the last handle to the job closes (normal exit, ``TerminateProcess``
or a crash).

A Nemotron server that this process *reused* was started by another VSL
instance and is therefore in that instance's job, never in this one.  Closing
this instance cannot terminate it.
"""

from __future__ import annotations

import ctypes
import logging
import os
import sys
import tempfile
import time
from ctypes import wintypes

log = logging.getLogger(__name__)

JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9

_job_handle: int | None = None
_job_error = ""
_installed = False


class _JobBasicLimitInformation(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", wintypes.LARGE_INTEGER),
        ("PerJobUserTimeLimit", wintypes.LARGE_INTEGER),
        ("LimitFlags", wintypes.DWORD),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", wintypes.DWORD),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", wintypes.DWORD),
        ("SchedulingClass", wintypes.DWORD),
    ]


class _IoCounters(ctypes.Structure):
    _fields_ = [
        ("ReadOperationCount", ctypes.c_ulonglong),
        ("WriteOperationCount", ctypes.c_ulonglong),
        ("OtherOperationCount", ctypes.c_ulonglong),
        ("ReadTransferCount", ctypes.c_ulonglong),
        ("WriteTransferCount", ctypes.c_ulonglong),
        ("OtherTransferCount", ctypes.c_ulonglong),
    ]


class _JobExtendedLimitInformation(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", _JobBasicLimitInformation),
        ("IoInfo", _IoCounters),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


def install_process_job() -> bool:
    """Put this process (and therefore its children) in a kill-on-close job.

    Idempotent: the first call creates the job and keeps its handle for the
    lifetime of the process.  Returns False on non-Windows systems or when the
    host refuses the assignment (for example a locked-down parent job); VSL
    still shuts workers down explicitly, so this is a safety net, not the only
    cleanup path.
    """

    global _job_handle, _installed, _job_error
    if _installed:
        return _job_handle is not None
    _installed = True
    if sys.platform != "win32":
        _job_error = "job objects are Windows-only"
        return False
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateJobObjectW.restype = wintypes.HANDLE
        kernel32.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
        kernel32.SetInformationJobObject.restype = wintypes.BOOL
        kernel32.SetInformationJobObject.argtypes = [
            wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD,
        ]
        kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
        kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        kernel32.GetCurrentProcess.argtypes = []

        handle = kernel32.CreateJobObjectW(None, None)
        if not handle:
            _job_error = f"CreateJobObjectW failed: {ctypes.get_last_error()}"
            log.warning("process job unavailable: %s", _job_error)
            return False
        info = _JobExtendedLimitInformation()
        info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not kernel32.SetInformationJobObject(
            handle, JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
            ctypes.byref(info), ctypes.sizeof(info),
        ):
            _job_error = f"SetInformationJobObject failed: {ctypes.get_last_error()}"
            kernel32.CloseHandle(handle)
            log.warning("process job unavailable: %s", _job_error)
            return False
        if not kernel32.AssignProcessToJobObject(handle, kernel32.GetCurrentProcess()):
            _job_error = f"AssignProcessToJobObject failed: {ctypes.get_last_error()}"
            kernel32.CloseHandle(handle)
            log.warning("process job unavailable: %s", _job_error)
            return False
        _job_handle = int(handle)
        _job_error = ""
        log.info("process job installed (kill-on-close); pid=%s", os.getpid())
        return True
    except Exception as exc:  # noqa: BLE001 - never stop workers from starting
        _job_error = f"{exc.__class__.__name__}: {exc}"
        log.warning("process job unavailable: %s", _job_error)
        return False


def job_status() -> dict:
    return {
        "installed": _job_handle is not None,
        "handle": _job_handle,
        "error": _job_error,
    }


# ── one server launch at a time, across VSL instances ───────────────────────


def acquire_startup_guard(port: int, timeout: float = 25.0) -> dict:
    """Serialise Nemotron spawning across VSL instances.

    Two instances started together both see a closed port while the first
    server is still loading, so both spawn a model process; the loser cannot
    bind the port but can remain loaded.  A named mutex makes the second wait
    for the first startup and then simply reuse the ready server.
    """

    name = f"Local\\VSL-Nemotron-{int(port)}"
    if sys.platform == "win32":
        try:
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.CreateMutexW.restype = wintypes.HANDLE
            kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
            kernel32.WaitForSingleObject.restype = wintypes.DWORD
            kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
            kernel32.ReleaseMutex.restype = wintypes.BOOL
            kernel32.ReleaseMutex.argtypes = [wintypes.HANDLE]
            kernel32.CloseHandle.restype = wintypes.BOOL
            kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
            handle = kernel32.CreateMutexW(None, False, name)
            if not handle:
                return {"acquired": False, "kind": "none"}
            result = kernel32.WaitForSingleObject(handle, int(max(0.0, timeout) * 1000))
            acquired = result in (0x00000000, 0x00000080)  # OBJECT_0 / ABANDONED
            if not acquired:
                log.warning("Nemotron startup mutex timed out after %.1fs; continuing", timeout)
            return {"acquired": acquired, "kind": "mutex", "handle": handle}
        except Exception as exc:  # noqa: BLE001 - guard is an optimisation
            log.warning("Nemotron startup mutex unavailable: %s", exc)
            return {"acquired": False, "kind": "none"}

    try:  # POSIX: the same idea with an advisory lock file
        import fcntl

        path = os.path.join(tempfile.gettempdir(), f"vsl-nemotron-{int(port)}.lock")
        handle = open(path, "a+", encoding="utf-8")
    except OSError:
        return {"acquired": False, "kind": "none"}
    deadline = time.monotonic() + max(0.0, timeout)
    while True:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            return {"acquired": True, "kind": "flock", "handle": handle}
        except OSError:
            if time.monotonic() >= deadline:
                log.warning("Nemotron startup lock timed out after %.1fs; continuing", timeout)
                return {"acquired": False, "kind": "flock", "handle": handle}
            time.sleep(0.1)


def release_startup_guard(token: dict | None) -> None:
    if not token:
        return
    if token.get("kind") == "mutex" and token.get("handle"):
        try:
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            if token.get("acquired"):
                kernel32.ReleaseMutex(token["handle"])
            # Close even a timed-out wait: no kernel handle is left per attempt.
            kernel32.CloseHandle(token["handle"])
        except Exception:  # noqa: BLE001
            pass
    elif token.get("kind") == "flock" and token.get("handle") is not None:
        try:
            import fcntl

            if token.get("acquired"):
                fcntl.flock(token["handle"].fileno(), fcntl.LOCK_UN)
        except Exception:  # noqa: BLE001
            pass
        token["handle"].close()
