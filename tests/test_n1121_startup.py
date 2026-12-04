"""N-1.12.1 accept: English-only model contract and startup loading."""

from __future__ import annotations

import time

import pytest
from PySide6.QtTest import QTest

from vsl.asr import nemo_asr
from vsl.asr.startup import AsrStartup


def _wait(startup: AsrStartup, *, ready: bool = True, timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        QTest.qWait(10)
        if (startup.ready if ready else startup.failed):
            return
    pytest.fail(f"startup did not reach {'ready' if ready else 'failed'}")


def test_english_model_rejects_multilingual_and_auto_languages() -> None:
    assert nemo_asr.normalize_language("en") == "en"
    assert nemo_asr.normalize_language("en-US") == "en"
    assert nemo_asr.normalize_language("EN-GB") == "en"
    assert nemo_asr.languages() == [{"code": "en", "name": "English", "tier": "ready"}]
    for unsupported in ("auto", "es-ES", "fr-FR"):
        with pytest.raises(ValueError):
            nemo_asr.normalize_language(unsupported)


def test_session_contract_has_no_multilingual_target() -> None:
    session = nemo_asr.session_config("en")
    assert session["language"] == "en"
    assert "target_lang" not in session
    assert session["sample_rate"] == 16_000


def test_server_command_uses_english_model_right_context_and_cpu_threads() -> None:
    command = nemo_asr.serve_command("nemo-speech.exe")
    assert command[:3] == ["nemo-speech.exe", "serve", "--asr-model"]
    assert nemo_asr.model_path().endswith(nemo_asr.MODEL_FILE)
    assert "--asr.backend.gpu" in command
    assert command[command.index("--asr.backend.gpu") + 1] == "-1"
    # Measured in bench_out/nemotron_right_context: right context 1 cuts the
    # first partial from ~1120 ms to ~454 ms without a WER regression.
    assert command[command.index("--asr.streaming.rnnt_right_context") + 1] == "1"
    assert "--threads" in command
    assert "--asr.backend.threads" in command


def test_right_context_override_restores_previous_baseline(monkeypatch) -> None:
    monkeypatch.setenv("VSL_NEMOTRON_RIGHT_CONTEXT", "13")
    command = nemo_asr.serve_command("nemo-speech.exe")
    assert command[command.index("--asr.streaming.rnnt_right_context") + 1] == "13"


def test_startup_loads_model_before_reporting_ready_without_microphone(
    monkeypatch, qapp,
) -> None:
    calls: list[str] = []

    def verify(progress=None):
        calls.append("verify")
        if progress is not None:
            progress(0.5, "Verifying English model integrity")
        return {"version": nemo_asr.RUNTIME_VERSION}

    def ensure(timeout=0, cancel_event=None):
        calls.append("server")
        return {"ok": True}

    def probe(timeout=0):
        calls.append("streaming")
        return {"ok": True}

    monkeypatch.setattr(nemo_asr, "verify_installation", verify)
    monkeypatch.setattr(nemo_asr, "ensure_server", ensure)
    monkeypatch.setattr(nemo_asr, "probe_streaming_context", probe)

    startup = AsrStartup()
    startup.prepare()
    assert startup.active
    startup.start()
    _wait(startup)

    assert calls == ["verify", "server", "streaming"]
    assert startup.ready and not startup.failed
    # Initialisation is finished and the welcome surface closes immediately;
    # there is no artificial minimum-visible delay.
    assert not startup.active
    assert startup.minimumVisibleMs == 0
    assert startup.progress == 100
    assert [row["state"] for row in startup.stages] == ["done", "done", "done"]


def test_startup_failure_is_actionable_and_retryable(monkeypatch, qapp) -> None:
    monkeypatch.setattr(
        nemo_asr, "verify_installation",
        lambda progress=None: (_ for _ in ()).throw(
            RuntimeError("Speech model SHA-256 mismatch")
        ),
    )

    startup = AsrStartup()
    startup.start()
    _wait(startup, ready=False)

    assert startup.failed and startup.active and not startup.ready
    assert "SHA-256" in startup.error
    assert startup.progress == -1
    assert startup.stages[0]["state"] == "failed"

    calls: list[str] = []
    monkeypatch.setattr(nemo_asr, "verify_installation", lambda progress=None: calls.append("verify"))
    monkeypatch.setattr(nemo_asr, "ensure_server", lambda timeout=0, cancel_event=None: calls.append("server"))
    monkeypatch.setattr(nemo_asr, "probe_streaming_context", lambda timeout=0: calls.append("probe"))
    startup.retry()
    _wait(startup)
    assert startup.ready and calls == ["verify", "server", "probe"]
