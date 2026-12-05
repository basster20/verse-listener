"""The operator-facing streaming ASR service.

One service object owns the one listener, the one normalized transcript stream
and the one retrieval coordinator. QML reads its properties and calls its
slots; the runtime and its WebSocket stay in a worker thread. Backend events are
marshalled onto the Qt thread before any workspace or presentation state is
touched.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import Property, QObject, QTimer, Qt, Signal, Slot

from vsl_audio_channels import AudioChannelService, ChannelRouterConfig

from . import capture, nemo_asr, navigation_commands, reference_context, trace, translation_commands, voice_commands
from .adapter import TranscriptAdapter
from .channel_capture import ChannelCapture, channel_router_config
from .coordinator import StreamingRetrievalCoordinator
from .policy import RetrievalTriggerPolicy, StablePrefixTracker

log = logging.getLogger(__name__)

PHASE_TEXT = {
    "idle": "Idle",
    "starting": "Starting speech engine…",
    "ready": "Speech engine ready",
    "listening": "Listening",
    "reconnecting": "Reconnecting…",
    "stopping": "Stopping…",
    "error": "ASR error",
}


class AsrService(QObject):
    """Live on-device English transcription for the Scriptures workspace."""

    changed = Signal()
    transcriptChanged = Signal()
    levelChanged = Signal()
    devicesChanged = Signal()
    retrievalChanged = Signal()
    _rawEvent = Signal(dict)
    _stateSignal = Signal(str, str)
    _levelSignal = Signal(float)
    _vadSignal = Signal(dict)
    _stoppedSignal = Signal(object)
    _micSignal = Signal(object)
    channelMetricsChanged = Signal()

    def __init__(self, coordinator: StreamingRetrievalCoordinator | None = None,
                 parent: QObject | None = None, *, listener_factory=None,
                 on_session_start=None, on_translation_command=None,
                 on_navigation_command=None, on_follow_activity=None,
                 on_voice_action=None, on_custom_command=None,
                 preference_path: Path | None = None,
                 channel_service_factory=None, diagnostics=None,
                 navigation_generation: Callable[[], int] | None = None) -> None:
        super().__init__(parent)
        self._preference_path = Path(preference_path) if preference_path else None
        self._coordinator = coordinator
        self._factory = listener_factory or nemo_asr.NemotronListener
        self._channel_service_factory = channel_service_factory
        self._on_session_start = on_session_start
        self._on_translation_command = on_translation_command
        self._on_navigation_command = on_navigation_command
        self._on_voice_action = on_voice_action
        self._on_follow_activity = on_follow_activity
        self._on_custom_command = on_custom_command
        self._diagnostics = diagnostics
        # The application increments this boundary on every authoritative
        # operator navigation.  Commands carry the value observed at final
        # processing so the final app acceptance check can reject stale work.
        self._navigation_generation_provider = navigation_generation
        self._last_speech_onset_ns = 0
        self._last_navigation_key = ""
        self._last_custom_key = ""
        self._custom_command_error = ""
        self._origin = "unknown"
        self._adapter = TranscriptAdapter()
        self._policy = RetrievalTriggerPolicy()
        self._partials = StablePrefixTracker()
        self._voice_handled_utterance = ""
        self._last_voice_key = ""
        self._listener = None
        self._phase = "idle"
        self._status = PHASE_TEXT["idle"]
        self._error = ""
        self._level = 0.0
        self._speech_active = False
        self._vad_summary: dict = {}
        self._device = -1
        self._mic_sensitivity = 50
        self._noise_suppression = False
        self._voice_commands_enabled = True
        self._custom_commands: list[dict] = []
        self._devices: list[dict] = []
        self._device_hostapi = ""
        self._device_fingerprint = ""
        self._device_missing = False
        self._saved_device_name = ""
        self._saved_device_hostapi = ""
        self._saved_device_fingerprint = ""
        self._preferred_index = None
        self._input_channel = 1
        self._channel_test_service = None
        self._channel_test_error = ""
        self._channel_metrics: list[dict] = []
        self._capture_source = None
        self._finals: list[dict] = []
        self._pending = None
        self._activity = ""
        self._activity_path = ""
        self._activity_data: dict = {}
        self._last_event: dict = {}
        self._session = ""
        self._utterance = ""
        self._revision = 0
        self._reference_context = reference_context.ReferenceAccumulator()
        self._mic_check: dict = {}
        self._started_at = 0.0
        self._listen_started_ns = 0
        self._listen_sequence = 0
        self._listen_marks: set[str] = set()
        self._listen_marks_lock = threading.Lock()
        self._listen_stream_opens = 0
        self._shutting_down = False
        self._refresh_devices()
        self._load_device_preference()

        self._stability = QTimer(self)
        self._stability.setSingleShot(True)
        self._stability.timeout.connect(self._on_stable)
        self._rawEvent.connect(self._handle_raw, Qt.ConnectionType.QueuedConnection)
        self._stateSignal.connect(self._apply_state, Qt.ConnectionType.QueuedConnection)
        self._levelSignal.connect(self._apply_level, Qt.ConnectionType.QueuedConnection)
        self._vadSignal.connect(self._apply_vad, Qt.ConnectionType.QueuedConnection)
        self._stoppedSignal.connect(self._on_stopped, Qt.ConnectionType.QueuedConnection)
        self._micSignal.connect(self._on_mic_check, Qt.ConnectionType.QueuedConnection)
        self._channel_timer = QTimer(self)
        self._channel_timer.setInterval(100)
        self._channel_timer.timeout.connect(self._poll_channel_metrics)

    # ------------------------------------------------------------- properties

    @Property(bool, notify=changed)
    def available(self) -> bool:
        """The ported runtime and the pinned model are both installed."""

        try:
            return (os.path.isfile(nemo_asr.binary_path())
                    and nemo_asr.model_ready())
        except OSError:
            return False

    @Property(bool, notify=changed)
    def listening(self) -> bool:
        return self._phase in {"starting", "ready", "listening", "reconnecting"}

    @Property(str, notify=changed)
    def phase(self) -> str:
        return self._phase

    @Property(str, notify=changed)
    def statusText(self) -> str:
        return self._status

    @Property(str, notify=changed)
    def error(self) -> str:
        return self._error

    @Property(float, notify=levelChanged)
    def level(self) -> float:
        return self._level

    @Property(bool, notify=changed)
    def speechActive(self) -> bool:
        """VAD speech state; diagnostic only, never a finalization command."""

        return self._speech_active

    @Property(dict, notify=changed)
    def vadSummary(self) -> dict:
        return dict(self._vad_summary)

    @Property(str, notify=transcriptChanged)
    def partialTranscript(self) -> str:
        return self._adapter.partial_text

    @Property(str, notify=transcriptChanged)
    def finalTranscript(self) -> str:
        return self._adapter.final_text

    @Property(str, notify=transcriptChanged)
    def transcript(self) -> str:
        return self._adapter.transcript

    @Property(list, notify=transcriptChanged)
    def finalLines(self) -> list[dict]:
        return list(self._finals)

    @Property(str, notify=transcriptChanged)
    def origin(self) -> str:
        """Where this event stream comes from: live, replay, test or unknown."""

        return self._origin

    @Property(str, notify=transcriptChanged)
    def sessionId(self) -> str:
        return self._session

    @Property(str, notify=transcriptChanged)
    def utteranceId(self) -> str:
        return self._utterance

    @Property(int, notify=transcriptChanged)
    def revision(self) -> int:
        return self._revision

    @Property(str, notify=retrievalChanged)
    def retrievalActivity(self) -> str:
        return self._activity

    @Property(str, notify=retrievalChanged)
    def retrievalPath(self) -> str:
        return self._activity_path

    @Property(dict, notify=retrievalChanged)
    def retrievalData(self) -> dict:
        return dict(self._activity_data)

    @Property(list, notify=devicesChanged)
    def microphoneOptions(self) -> list[dict]:
        options = [{"value": -1, "label": "Default"}]
        options.extend({"value": row["index"], "label": row["name"]}
                       for row in self._devices)
        if (self._device_missing and self._saved_device_name
                and not any(row["index"] == self._device for row in self._devices)):
            options.append({"value": self._device,
                            "label": f"{self._saved_device_name} (unavailable)"})
        return options

    @Property(int, notify=devicesChanged)
    def microphoneIndex(self) -> int:
        return self._device

    @Property(str, notify=devicesChanged)
    def microphoneName(self) -> str:
        if self._device_missing:
            return (f"{self._saved_device_name} (unavailable)"
                    if self._saved_device_name else "Saved microphone unavailable")
        info = self._current_device()
        if info is not None:
            return str(info.get("name") or f"Input {info.get('index')}")
        if self._device is not None and int(self._device) >= 0:
            return capture.device_name(int(self._device)) or f"Input {self._device}"
        return capture.device_name(None) or "Default"

    @Property(str, notify=devicesChanged)
    def inputDeviceHostApi(self) -> str:
        info = self._current_device()
        return str((info or {}).get("hostapi") or self._device_hostapi or "")

    @Property(int, notify=devicesChanged)
    def inputChannelCount(self) -> int:
        if self._device_missing:
            return 0
        info = self._current_device()
        return int((info or {}).get("channels") or 0)

    @Property(bool, notify=devicesChanged)
    def inputDeviceAvailable(self) -> bool:
        if self._device_missing:
            return False
        info = self._current_device()
        return bool(info and info.get("available", True))

    @Property(str, notify=devicesChanged)
    def inputDeviceStatus(self) -> str:
        if self._device_missing:
            return "Saved device unavailable — connect it or choose another input."
        info = self._current_device()
        if info is None:
            return "No input device is available."
        channels = int(info.get("channels") or 0)
        host = str(info.get("hostapi") or "")
        if channels <= 1:
            detail = f"1 input channel{(' · ' + host) if host else ''}"
        else:
            detail = f"{channels} input channels{(' · ' + host) if host else ''}"
        if self._input_channel > channels:
            detail += f" · saved Channel {self._input_channel} unavailable"
        return detail

    @Property(list, notify=devicesChanged)
    def inputChannelOptions(self) -> list[dict]:
        count = self.inputChannelCount
        options = [{"value": number, "label": f"Channel {number}"}
                   for number in range(1, count + 1)]
        if count > 0 and not 1 <= self._input_channel <= count:
            options.append({"value": int(self._input_channel),
                            "label": f"Channel {self._input_channel} (unavailable)"})
        return options

    @Property(int, notify=devicesChanged)
    def inputChannelNumber(self) -> int:
        return int(self._input_channel)

    @Property(str, notify=devicesChanged)
    def inputChannelLabel(self) -> str:
        return f"Channel {self._input_channel}"

    @Property(bool, notify=devicesChanged)
    def inputChannelValid(self) -> bool:
        count = self.inputChannelCount
        return bool(self.inputDeviceAvailable and count > 0
                    and 1 <= self._input_channel <= count)

    @Property(bool, notify=changed)
    def channelTestActive(self) -> bool:
        return self._channel_test_service is not None

    @Property(str, notify=changed)
    def channelTestError(self) -> str:
        return self._channel_test_error

    @Property(list, notify=channelMetricsChanged)
    def channelMetrics(self) -> list[dict]:
        return list(self._channel_metrics)

    @Property(int, notify=changed)
    def micSensitivity(self) -> int:
        return self._mic_sensitivity

    @Property(float, notify=changed)
    def micGain(self) -> float:
        return capture.gain_for_sensitivity(self._mic_sensitivity)

    @Property(str, notify=changed)
    def micGainLabel(self) -> str:
        return capture.sensitivity_label(self._mic_sensitivity)

    @Property(bool, notify=changed)
    def noiseSuppressionEnabled(self) -> bool:
        return self._noise_suppression

    @Property(bool, notify=changed)
    def voiceCommandsEnabled(self) -> bool:
        return self._voice_commands_enabled

    @Property(list, notify=changed)
    def customCommands(self) -> list[dict]:
        return [{**row, "actionLabel": voice_commands.ACTIONS[row["action"]]}
                for row in self._custom_commands]

    @Property(str, notify=changed)
    def customCommandError(self) -> str:
        """The last Add/validation message for the custom-command form."""

        return self._custom_command_error

    @Property(list, constant=True)
    def customCommandActions(self) -> list[dict]:
        return [{"value": key, "label": label}
                for key, label in voice_commands.ACTIONS.items()]

    @Property(dict, notify=changed)
    def runtimeStatus(self) -> dict:
        try:
            return {
                "binary": nemo_asr.binary_path(),
                "model": nemo_asr.model_path(),
                "modelBytesOk": nemo_asr.model_ready(),
                "modelName": nemo_asr.MODEL_NAME,
                "endpoint": nemo_asr.WS_URL,
                "port": nemo_asr.PORT,
            }
        except OSError:
            return {"binary": "", "model": "", "modelBytesOk": False,
                    "modelName": nemo_asr.MODEL_NAME,
                    "endpoint": nemo_asr.WS_URL, "port": nemo_asr.PORT}

    @Property(str, notify=changed)
    def runtimeSummary(self) -> str:
        state = self.runtimeStatus
        model = "model ready" if state.get("modelBytesOk") else "model unavailable"
        return f"On-device English speech · {model} · CPU"

    @Property(dict, notify=changed)
    def micCheck(self) -> dict:
        return dict(self._mic_check)

    # ---------------------------------------------------------------- actions

    @Slot(result=bool)
    def startListening(self) -> bool:
        if self._shutting_down or self._phase == "stopping":
            return False
        if self._listener is not None and self._listener.running():
            self._diag("listen_requested", alreadyActive=True,
                       phase=self._phase, listenSequence=self._listen_sequence)
            return True
        if not self.available:
            self._begin_listen_cycle()
            self._fail("The speech engine is unavailable: model or runtime files are missing.")
            return False
        if self._device_missing:
            # A reconnect may have restored the saved interface since launch.
            self._refresh_devices()
            row = self._find_saved_device(self._device)
            if row is not None:
                self._device = int(row["index"])
                self._device_missing = False
                self._device_hostapi = str(row.get("hostapi") or "")
                self._device_fingerprint = str(row.get("fingerprint") or "")
                self.devicesChanged.emit()
        if self._device_missing:
            self._begin_listen_cycle()
            self._fail("The saved microphone is unavailable. Select an input device in Settings → Audio.")
            return False
        info = self._current_device()
        if self._device is not None and int(self._device) >= 0 and info is None:
            self._begin_listen_cycle()
            self._fail("The selected microphone is unavailable. Choose another input in Settings → Audio.")
            return False
        if info is not None and not self.inputChannelValid:
            self._begin_listen_cycle()
            self._fail(
                f"Channel {self._input_channel} is unavailable on {info.get('name')}. "
                "Choose a valid production channel in Settings → Audio."
            )
            return False
        if info is None and self._input_channel > 1:
            self._begin_listen_cycle()
            self._fail("No multichannel input is available for the saved production channel.")
            return False
        # This is the first point at which the actual device and channel are
        # known.  Record them before any stream construction so a device-open
        # failure has a complete input context.
        self._begin_listen_cycle()
        self._diag(
            "audio_device_selected", listenSequence=self._listen_sequence,
            deviceIndex=int((info or {}).get("index", self._device if self._device is not None else -1)),
            deviceName=str((info or {}).get("name") or ""),
            hostApi=str((info or {}).get("hostapi") or ""),
            channel=int(self._input_channel), channelCount=int((info or {}).get("channels") or 0),
            sampleRate=float((info or {}).get("samplerate") or 0.0),
            micSensitivity=int(self._mic_sensitivity),
            noiseSuppression=bool(self._noise_suppression),
            elapsedMs=self._listen_elapsed_ms(), mode="live",
        )
        # Testing and production never own the interface at the same time.
        if self.channelTestActive:
            self._stop_channel_test()
        self._origin = "live"
        if self._on_session_start is not None:
            self._on_session_start()
        if self._coordinator is not None:
            self._coordinator.reset()
        self._adapter.reset()
        self._policy.reset()
        self._partials.reset()
        self._voice_handled_utterance = ""
        self._last_voice_key = ""
        self._finals = []
        self._pending = None
        self._activity = "Listening — waiting for speech"
        self._activity_path = ""
        self._activity_data = {}
        self._session = ""
        self._utterance = ""
        self._revision = 0
        self._reference_context.reset()
        self._error = ""
        self._started_at = time.monotonic()
        source = self._make_capture_source(info or {
            "index": -1, "name": "", "hostapi": "", "samplerate": 0.0,
        })
        self._capture_source = source
        source_device = getattr(source, "device", self._device)
        self._diag(
            "audio_stream_open_requested", listenSequence=self._listen_sequence,
            deviceIndex=int(source_device) if source_device is not None else -1,
            channel=int(self._input_channel),
            elapsedMs=self._listen_elapsed_ms(), mode="live",
        )
        try:
            listener = self._factory(
                on_state=self._thread_state,
                on_capture_state=self._thread_capture_state,
                on_event=self._thread_event,
                on_level=self._thread_level,
                on_audio=self._thread_audio,
                on_input=self._thread_input,
                device=self._device,
                use_mic=True,
                on_vad=self._thread_vad,
                mic_gain=capture.gain_for_sensitivity(self._mic_sensitivity),
                noise_suppression=self._noise_suppression,
                audio_source=source,
            )
            result = listener.start()
        except Exception as exc:  # noqa: BLE001 - reported through status
            source.abort()
            self._capture_source = None
            self._fail(f"{exc.__class__.__name__}: {exc}")
            return False
        if not result.get("ok"):
            source.abort()
            self._capture_source = None
            self._fail(str(result.get("error") or "listener did not start"))
            return False
        self._diag(
            "listen_start_accepted", listenSequence=self._listen_sequence,
            listenerSessionId=str(result.get("session_id") or ""),
            elapsedMs=self._listen_elapsed_ms(), mode="live",
        )
        self._listener = listener
        self._phase = "starting"
        self._status = PHASE_TEXT["starting"]
        self._speech_active = False
        self._last_speech_onset_ns = 0
        self._vad_summary = {}
        self._emit_all()
        return True

    @Slot(result=bool)
    def stopListening(self) -> bool:
        listener = self._listener
        if listener is None or self._phase == "stopping":
            return False
        self._phase = "stopping"
        self._status = PHASE_TEXT["stopping"]
        self.invalidateReferenceContext("listening stopped")
        self.changed.emit()
        self._stability.stop()
        if self._coordinator is not None:
            try:
                self._coordinator.workspace.invalidateAutomatic("listening stopped")
            except AttributeError:
                pass

        def work() -> None:
            try:
                result = listener.stop(20.0)
            except Exception as exc:  # noqa: BLE001 - reported through status
                result = {"ok": False, "error": f"{exc.__class__.__name__}: {exc}"}
            self._stoppedSignal.emit(dict(result or {}))

        threading.Thread(target=work, name="vsl-asr-stop", daemon=True).start()
        return True

    @Slot(int, result=bool)
    def selectMicrophone(self, index: int) -> bool:
        if self._production_stream_active() or self.channelTestActive:
            return False
        value = int(index)
        row = next((item for item in self._devices if item["index"] == value), None)
        if value >= 0 and row is None:
            return False
        self._device = value
        self._device_missing = False
        self._saved_device_name = str((row or {}).get("name") or "")
        self._saved_device_hostapi = str((row or {}).get("hostapi") or "")
        self._saved_device_fingerprint = str((row or {}).get("fingerprint") or "")
        self._device_hostapi = self._saved_device_hostapi
        self._device_fingerprint = self._saved_device_fingerprint
        # Keep the saved channel even when the newly selected device exposes
        # fewer inputs.  The UI shows it as invalid and Start Listening refuses;
        # silently changing the operator's saved routing preference is not safe.
        self._save_device_preference()
        self.devicesChanged.emit()
        self.changed.emit()
        return True

    @Slot(int, result=bool)
    def selectInputChannel(self, number: int) -> bool:
        """Select a one-based production channel (index = number - 1)."""

        if self._production_stream_active() or self.channelTestActive:
            return False
        if self._device_missing:
            return False
        count = self.inputChannelCount
        value = int(number)
        if count < 1 or value < 1 or value > count:
            return False
        if value != self._input_channel:
            self._input_channel = value
            self._save_device_preference()
        self.devicesChanged.emit()
        self.changed.emit()
        return True

    @Slot(int, result=bool)
    def setMicSensitivity(self, value: int) -> bool:
        """Set the input-volume trim on the one capture stream."""

        sensitivity = max(0, min(100, int(value)))
        if sensitivity == self._mic_sensitivity:
            return True
        self._mic_sensitivity = sensitivity
        gain = capture.gain_for_sensitivity(sensitivity)
        listener = self._listener
        if listener is not None and hasattr(listener, "set_mic_gain"):
            try:
                listener.set_mic_gain(gain)
            except Exception:  # noqa: BLE001 - a live listener may be stopping
                pass
        self._save_device_preference()
        self.changed.emit()
        return True

    def _load_device_preference(self) -> None:
        if self._preference_path is None:
            return
        try:
            payload = json.loads(self._preference_path.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError, AttributeError):
            return
        if not isinstance(payload, dict):
            return
        try:
            value = int(payload.get("microphone", -1))
        except (ValueError, TypeError, AttributeError):
            value = -1
        try:
            sensitivity = int(payload.get("microphone_sensitivity", 50))
        except (ValueError, TypeError, AttributeError):
            sensitivity = 50
        try:
            channel = int(payload.get("input_channel", 1))
        except (ValueError, TypeError, AttributeError):
            channel = 1
        self._input_channel = max(1, channel)

        identity = payload.get("input_device")
        if isinstance(identity, dict):
            try:
                saved_index = int(identity.get("index", value))
            except (ValueError, TypeError):
                saved_index = value
            self._saved_device_name = str(identity.get("name") or "")
            self._saved_device_hostapi = str(identity.get("hostapi") or "")
            self._saved_device_fingerprint = str(identity.get("fingerprint") or "")
            if saved_index < 0 and not self._saved_device_name:
                self._device = -1
                self._device_missing = False
                self._device_hostapi = ""
                self._device_fingerprint = ""
            else:
                row = self._find_saved_device(saved_index)
                if row is not None:
                    self._device = int(row["index"])
                    self._device_missing = False
                    self._device_hostapi = str(row.get("hostapi") or "")
                    self._device_fingerprint = str(row.get("fingerprint") or "")
                else:
                    # Preserve the operator's identity and surface unavailable.
                    self._device = saved_index
                    self._device_missing = True
                    self._device_hostapi = self._saved_device_hostapi
                    self._device_fingerprint = self._saved_device_fingerprint
        else:
            self._device = value
            found = next((row for row in self._devices if row["index"] == value), None)
            if value >= 0 and found is None:
                self._device_missing = True
            else:
                self._device_missing = False
                if found is not None:
                    self._saved_device_name = str(found.get("name") or "")
                    self._saved_device_hostapi = str(found.get("hostapi") or "")
                    self._device_hostapi = self._saved_device_hostapi

        self._mic_sensitivity = max(0, min(100, sensitivity))
        self._voice_commands_enabled = payload.get("voice_commands_enabled", True) is not False
        self._custom_commands = voice_commands.prepare_commands(
            payload.get("custom_commands", [])
        )
        self._noise_suppression = bool(payload.get("noise_suppression", False))

    def _save_device_preference(self) -> None:
        if self._preference_path is None:
            return
        self._preference_path.parent.mkdir(parents=True, exist_ok=True)
        info = self._current_device()
        if self._device is not None and int(self._device) < 0:
            # "Default" stays a live system preference, not a pinned identity.
            name = hostapi = fingerprint = ""
        else:
            name = str((info or {}).get("name") or self._saved_device_name or "")
            hostapi = str((info or {}).get("hostapi") or self._device_hostapi or "")
            fingerprint = str((info or {}).get("fingerprint")
                              or self._device_fingerprint or "")
        temporary = self._preference_path.with_suffix(".json.part")
        try:
            temporary.write_text(json.dumps({
                "schema_version": 3,
                "microphone": self._device,
                "input_device": {
                    "index": self._device,
                    "name": name,
                    "hostapi": hostapi,
                    "fingerprint": fingerprint,
                },
                "input_channel": int(self._input_channel),
                "microphone_sensitivity": self._mic_sensitivity,
                "noise_suppression": self._noise_suppression,
                "voice_commands_enabled": self._voice_commands_enabled,
                "custom_commands": [
                    {"id": row["id"], "phrase": row["phrase"],
                     "action": row["action"], "translation": row["translation"],
                     "enabled": row["enabled"]}
                    for row in self._custom_commands
                ],
            }, indent=2) + "\n", encoding="utf-8")
            os.replace(temporary, self._preference_path)
        except OSError:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass

    @Slot(bool)
    def setNoiseSuppression(self, enabled: bool) -> None:
        """Enable the opt-in suppressor on the one live capture stream."""

        value = bool(enabled)
        if value == self._noise_suppression:
            return
        self._noise_suppression = value
        listener = self._listener
        if listener is not None and hasattr(listener, "set_noise_suppression"):
            try:
                listener.set_noise_suppression(value)
            except Exception:  # noqa: BLE001 - a live listener may be stopping
                pass
        self._save_device_preference()
        self.changed.emit()

    @Slot(bool)
    def setVoiceCommandsEnabled(self, enabled: bool) -> None:
        """Gate every spoken command, including the built-in grammar."""

        value = bool(enabled)
        if value == self._voice_commands_enabled:
            return
        self._voice_commands_enabled = value
        self._last_navigation_key = ""
        self._last_custom_key = ""
        self._save_device_preference()
        self.changed.emit()

    @Slot(str, str, str, result=bool)
    def addCustomCommand(self, phrase: str, action: str,
                         translation: str = "") -> bool:
        self._custom_command_error = ""
        spoken = str(phrase or "").strip()
        if len(spoken) > voice_commands.MAX_PHRASE_CHARS:
            self._custom_command_error = (
                f"Keep the phrase under {voice_commands.MAX_PHRASE_CHARS} characters")
            self.changed.emit()
            return False
        candidate = voice_commands.prepare_commands([{
            "phrase": phrase,
            "action": action,
            "translation": translation,
            "enabled": True,
        }])
        if not candidate:
            if not str(phrase or "").strip():
                self._custom_command_error = "Enter a phrase for the command"
            elif str(action or "") not in voice_commands.ACTIONS:
                self._custom_command_error = "Choose a supported action"
            elif (str(action or "") == "switch_translation"
                  and not str(translation or "").strip()):
                self._custom_command_error = "Choose a translation to switch to"
            else:
                self._custom_command_error = "That phrase is not a usable command"
            self.changed.emit()
            return False
        row = candidate[0]
        key = (row["normalized"], row["action"], row["translation"])
        if any((existing["normalized"], existing["action"], existing["translation"]) == key
               for existing in self._custom_commands):
            self._custom_command_error = "That command already exists"
            self.changed.emit()
            return False
        if len(self._custom_commands) >= voice_commands.MAX_COMMANDS:
            self._custom_command_error = (
                f"The custom-command list is full ({voice_commands.MAX_COMMANDS})")
            self.changed.emit()
            return False
        # One phrase has one meaning.  A second action behind the same
        # normalized phrase would make recognition order-dependent and could
        # execute the wrong action, so the original row is kept and the
        # collision is reported instead of silently creating an ambiguous entry.
        if any(existing["normalized"] == row["normalized"]
               for existing in self._custom_commands):
            self._custom_command_error = (
                f"“{row['phrase']}” already has a custom command")
            self.changed.emit()
            return False
        if len(row["phrase"]) > voice_commands.MAX_PHRASE_CHARS:
            self._custom_command_error = (
                f"Keep the phrase under {voice_commands.MAX_PHRASE_CHARS} characters")
            self.changed.emit()
            return False
        if navigation_commands.parse_command(row["phrase"]) is not None:
            self._custom_command_error = (
                "That phrase is reserved by a built-in navigation command")
            self.changed.emit()
            return False
        builtin = navigation_commands.parse_natural_reference(
            row["phrase"], self._workspace_translation())
        if builtin is not None:
            self._custom_command_error = (
                "That phrase is a Bible reference; use an explicit action phrase")
            self.changed.emit()
            return False
        # Translation names and explicit selection sentences are handled before
        # custom commands by the production transcript path.  Rejecting them at
        # creation prevents a row that can be displayed but never executed.
        # A custom switch to the *same* edition the built-in grammar resolves is
        # not a conflict: whichever path wins, the operator gets that edition.
        builtin_translation = translation_commands.parse_command(
            row["phrase"], self._installed_translations())
        if builtin_translation is not None:
            same_edition = (
                row["action"] == "switch_translation"
                and builtin_translation.translation
                and builtin_translation.translation == row["translation"].lower())
            if not same_edition:
                self._custom_command_error = (
                    "That phrase is reserved by a built-in translation command")
                self.changed.emit()
                return False
        if row["action"] == "switch_translation":
            installed = self._installed_translations()
            if installed and row["translation"].lower() not in installed:
                self._custom_command_error = (
                    f"{row['translation'].upper()} is not installed")
                self.changed.emit()
                return False
        self._custom_commands.append(row)
        self._custom_command_error = ""
        self._save_device_preference()
        self.changed.emit()
        return True

    @Slot(str, result=bool)
    def removeCustomCommand(self, command_id: str) -> bool:
        key = str(command_id or "")
        kept = [row for row in self._custom_commands if row["id"] != key]
        if len(kept) == len(self._custom_commands):
            return False
        self._custom_commands = kept
        self._save_device_preference()
        self.changed.emit()
        return True

    @Slot(str, bool, result=bool)
    def setCustomCommandEnabled(self, command_id: str, enabled: bool) -> bool:
        key = str(command_id or "")
        for row in self._custom_commands:
            if row["id"] == key:
                value = bool(enabled)
                if row["enabled"] == value:
                    return True
                row["enabled"] = value
                self._save_device_preference()
                self.changed.emit()
                return True
        return False

    @Slot()
    def refreshDevices(self) -> None:
        self._refresh_devices()
        if self._device_missing:
            row = self._find_saved_device(self._device)
            if row is not None:
                self._device = int(row["index"])
                self._device_missing = False
                self._device_hostapi = str(row.get("hostapi") or "")
                self._device_fingerprint = str(row.get("fingerprint") or "")
        self.devicesChanged.emit()
        self.changed.emit()

    @Slot(result=bool)
    def startChannelTest(self) -> bool:
        """Open the one module capture session for independent channel meters."""

        if self._production_stream_active():
            self._channel_test_error = "Stop listening before testing input channels."
            self.changed.emit()
            return False
        if self.channelTestActive:
            return True
        if self._device_missing or not self.inputChannelValid:
            self._channel_test_error = ("Connect the saved input and choose a valid "
                                        "channel before testing.")
            self.changed.emit()
            return False
        info = self._current_device()
        if info is None:
            self._channel_test_error = "No input device is available."
            self.changed.emit()
            return False
        rate = float(info.get("samplerate") or 0.0)
        cfg = channel_router_config(
            device_index=int(info.get("index", -1)),
            device_name=str(info.get("name") or ""),
            device_hostapi=str(info.get("hostapi") or ""),
            selected_channel=None,
            capture_blocksize=(max(1, int(round(rate * 0.1))) if rate else 0),
        )
        cfg.monitoring_enabled = False
        cfg.consumer_queue_size = 4
        factory = self._channel_service_factory
        service = None
        try:
            service = (factory(cfg) if factory is not None
                       else AudioChannelService(cfg))
            service.open()
            service.start_channel_test(max(0, min(self._input_channel - 1,
                                                   service.channel_count - 1)))
        except Exception as exc:  # noqa: BLE001 - reported in the Audio page
            try:
                service.close()
            except Exception:  # noqa: BLE001
                pass
            self._channel_test_error = f"{exc.__class__.__name__}: {exc}"
            self.changed.emit()
            return False
        self._channel_test_service = service
        self._channel_test_error = ""
        self._poll_channel_metrics()
        self._channel_timer.start()
        self.devicesChanged.emit()
        self.changed.emit()
        return True

    @Slot(result=bool)
    def stopChannelTest(self) -> bool:
        if not self.channelTestActive:
            return False
        self._stop_channel_test()
        return True

    def _stop_channel_test(self) -> None:
        self._channel_timer.stop()
        service, self._channel_test_service = self._channel_test_service, None
        if service is not None:
            try:
                service.stop_channel_test()
            except Exception:  # noqa: BLE001 - teardown continues
                pass
            try:
                service.close()
            except Exception:  # noqa: BLE001 - teardown continues
                pass
        self._channel_metrics = []
        self._channel_test_error = ""
        self.channelMetricsChanged.emit()
        self.devicesChanged.emit()
        self.changed.emit()

    @Slot()
    def _poll_channel_metrics(self) -> None:
        service = self._channel_test_service
        if service is None:
            return
        try:
            metrics = service.get_channel_metrics()
        except Exception as exc:  # noqa: BLE001 - a failed test is a UI state
            self._channel_test_error = f"{exc.__class__.__name__}: {exc}"
            self._channel_timer.stop()
            self.changed.emit()
            return
        rows = []
        for index in sorted(metrics):
            metric = metrics[index]
            rows.append({
                "index": metric.index,
                "number": metric.number,
                "label": f"Channel {metric.number}",
                "level": max(0.0, min(1.0, (metric.level_db + 60.0) / 60.0)),
                "levelDb": round(float(metric.level_db), 1),
                "active": bool(metric.active),
                "silent": bool(metric.silent),
                "clipping": bool(metric.clipping),
                "blocks": int(metric.blocks_analyzed),
                "available": bool(metric.available),
            })
        self._channel_metrics = rows
        self.channelMetricsChanged.emit()

    @Slot(result=dict)
    def runMicCheck(self) -> dict:
        """Measure one second of real capture; never changes Windows settings."""

        if self.channelTestActive:
            return {"pending": False, "status": "busy",
                    "error": "Stop channel testing first."}
        if self._production_stream_active():
            return {"pending": False, "status": "busy",
                    "error": "Stop listening before testing the input."}
        device = self._device

        def work() -> None:
            try:
                result = capture.probe_input(device, seconds=1.0)
            except Exception as exc:  # noqa: BLE001 - surfaced to the operator
                result = {"ok": False, "status": "unavailable",
                          "error": f"{exc.__class__.__name__}: {exc}"}
            self._micSignal.emit(dict(result))

        threading.Thread(target=work, name="vsl-mic-check", daemon=True).start()
        return {"pending": True}

    @Slot()
    def clearTranscript(self) -> None:
        self._adapter.reset()
        self._partials.reset()
        self._voice_handled_utterance = ""
        self._last_voice_key = ""
        self._finals = []
        self._pending = None
        self._activity = ""
        self._activity_path = ""
        self._activity_data = {}
        self._reference_context.reset()
        self._session = self._adapter.session_id
        self._utterance = ""
        self._revision = 0
        self.transcriptChanged.emit()
        self.retrievalChanged.emit()

    def prepare_shutdown(self) -> None:
        """Refuse new listening sessions before the blocking teardown starts."""

        self._shutting_down = True
        self._stability.stop()
        self._channel_timer.stop()

    def shutdown(self, timeout: float = 8.0) -> None:
        """Stop the microphone, the WebSocket and the owned model server.

        Idempotent and bounded: the GUI can close while a WebSocket is still
        finalising, and a repeated close must not stop anything twice.
        """

        self.prepare_shutdown()
        if self.channelTestActive:
            self._stop_channel_test()
        listener = self._listener
        self._listener = None
        if listener is not None:
            try:
                result = listener.stop(timeout)
                if not (result or {}).get("ok", True):
                    log.warning("listener shutdown reported: %s", (result or {}).get("error"))
            except Exception:  # noqa: BLE001 - exit must continue
                log.exception("listener shutdown failed")
        try:
            nemo_asr.shutdown()
        except Exception:  # noqa: BLE001 - exit must continue
            log.exception("Nemotron shutdown failed")

    # -------------------------------------------------------------- callbacks

    def _thread_event(self, event: dict) -> None:
        kind = str((event or {}).get("type") or "")
        trace.record("service_thread_rx", event_type=kind)
        self._listen_mark("asr_first_event", eventType=kind)
        if kind == "partial":
            self._listen_mark("asr_first_partial",
                              utteranceId=str((event or {}).get("utterance_id") or ""))
        elif kind in {"final", "completed"}:
            self._listen_mark("asr_first_final",
                              utteranceId=str((event or {}).get("utterance_id") or ""))
        payload = dict(event or {})
        # Snapshot the authoritative manual-navigation boundary at enqueue
        # time, not when the queued Qt event eventually runs.  A final that
        # arrived before an operator selection cannot later overwrite it.
        generation = self._navigation_generation_value()
        if generation is not None:
            payload["_navigationGeneration"] = generation
        self._rawEvent.emit(payload)

    def _thread_state(self, phase: str, note: str = "") -> None:
        phase = str(phase)
        self._diag(
            "asr_state_changed", phase=phase, note=str(note),
            listenSequence=self._listen_sequence,
            elapsedMs=self._listen_elapsed_ms(), mode="live",
        )
        if phase == "ready":
            self._listen_mark("asr_backend_ready", backendNote=str(note))
        self._stateSignal.emit(phase, str(note))

    def _thread_capture_state(self, phase: str, note: str = "") -> None:
        """Capture-level state from the one selected microphone stream.

        ``on_state`` also carries the backend's WebSocket readiness, so the
        actual device-open milestone must come from this separate callback.
        This callback preserves the application state signal while adding the
        source-specific device-open milestone.
        """

        self._stateSignal.emit(str(phase), str(note))
        if str(phase) == "listening":
            opened = self._listen_mark("audio_stream_opened",
                                       captureNote=str(note))
            if not opened:
                with self._listen_marks_lock:
                    self._listen_stream_opens += 1
                    count = self._listen_stream_opens
                self._diag(
                    "audio_stream_reopened", listenSequence=self._listen_sequence,
                    openCount=count, captureNote=str(note),
                    elapsedMs=self._listen_elapsed_ms(), mode="live",
                )
        elif str(phase) == "error":
            self._diag(
                "audio_stream_error", listenSequence=self._listen_sequence,
                reason=str(note), elapsedMs=self._listen_elapsed_ms(), mode="live",
            )

    def _thread_level(self, value) -> None:
        try:
            level = float(value)
        except (TypeError, ValueError):
            return
        self._listen_mark("audio_first_callback", level=round(level, 6))
        # ``on_level`` is already called after gain/noise-suppression DSP, and
        # it is the block boundary every capture implementation exposes.  It is
        # the first processed block even when a multichannel source does not
        # implement the optional raw-PCM tap.
        self._listen_mark("audio_first_processed", level=round(level, 6),
                          source="capture_level", channels=1,
                          sampleRate=16000, format="pcm16le")
        if level > 0.0:
            self._listen_mark("audio_first_nonempty", level=round(level, 6))
        self._levelSignal.emit(level)

    def _thread_input(self, byte_count: int) -> None:
        """First PCM block that actually entered the ASR queue."""

        self._listen_mark(
            "asr_first_input", bytes=int(byte_count),
            sampleRate=16000, channels=1, format="pcm16le",
        )

    def _thread_audio(self, pcm: bytes) -> None:
        """First processed capture block; this is the existing passive tap."""

        if "audio_first_processed" in self._listen_marks:
            return
        peak = 0
        try:
            view = memoryview(pcm).cast("h")
            peak = max((abs(sample) for sample in view), default=0)
        except (TypeError, ValueError, BufferError):
            pass
        self._listen_mark(
            "audio_first_processed", bytes=len(pcm), peak=peak,
            sampleRate=16000, channels=1, format="pcm16le",
        )

    def _thread_vad(self, event: dict) -> None:
        kind = str((event or {}).get("kind") or "")
        self._listen_mark("vad_first_event", kind=kind,
                          rms=(event or {}).get("rms"),
                          threshold=(event or {}).get("threshold"))
        self._vadSignal.emit(dict(event or {}))

    @Slot(dict)
    def _handle_raw(self, raw: dict) -> None:
        raw = dict(raw or {})
        received_generation = raw.pop("_navigationGeneration", None)
        trace.record("service_rx", event_type=str(raw.get("type") or ""))
        # The production microphone is live; an explicit replay listener is
        # replay; direct adapter tests are labelled test. Callers may override
        # the origin in the raw event for a benchmark that must be explicit.
        if raw.get("origin"):
            self._origin = str(raw["origin"])
        elif self._listener is not None:
            self._origin = ("live" if getattr(self._listener, "use_mic", False)
                            else "replay")
        else:
            self._origin = "test"
        raw.setdefault("origin", self._origin)
        event = self._adapter.ingest(raw)
        if event is None:
            return
        trace.record("service_adapter", event_type=event.kind, revision=event.revision)
        current_generation = self._navigation_generation_value()
        if (event.final and received_generation is not None
                and current_generation is not None):
            try:
                stale = int(received_generation) != int(current_generation)
            except (TypeError, ValueError):
                stale = True
            if stale:
                self._diag(
                    "stale_result_blocked",
                    session_id=event.session_id,
                    correlation_id=f"{event.session_id}:{event.utterance_id}",
                    utterance_id=event.utterance_id, revision=event.revision,
                    mode="final",
                    reason="manual navigation advanced the authoritative generation",
                )
                self._consume_final(event)
                return
        # Publish the current event identity before any callback. A final may
        # invoke application navigation, which records its new book anchor in
        # this same session; using the previous session id there would make the
        # next final look like a session change.
        navigation_generation = (received_generation if received_generation is not None
                                 else current_generation)
        self._session = event.session_id
        self._utterance = event.utterance_id
        self._revision = event.revision
        observation = None
        continuation = None
        navigation_requested = False
        if event.kind == "partial":
            correlation = f"{event.session_id}:{event.utterance_id}"
            self._diag(
                "asr_partial_received",
                session_id=event.session_id,
                correlation_id=correlation,
                utterance_id=event.utterance_id,
                revision=event.revision,
                mode="stable_partial",
                speech_onset_ns=self._last_speech_onset_ns or None,
                text=event.text,
            )
            stable = self._partials.observe_event(event)
            if stable.stable and stable.changed:
                self._listen_mark("asr_first_stable",
                                  utteranceId=event.utterance_id,
                                  revision=event.revision)
                self._diag(
                    "stable_prefix_updated",
                    session_id=event.session_id,
                    correlation_id=correlation,
                    utterance_id=event.utterance_id,
                    revision=event.revision,
                    stable_revision=event.revision,
                    mode="stable_partial",
                    text=stable.text,
                    fullText=stable.full_text,
                )
                self._emit_follow_partial(event, stable)
                self._handle_partial_voice(event, stable, navigation_generation)
        if event.final:
            self._diag(
                "final_transcript_received",
                session_id=event.session_id,
                correlation_id=f"{event.session_id}:{event.utterance_id}",
                utterance_id=event.utterance_id,
                revision=event.revision,
                mode="final",
                speech_onset_ns=self._last_speech_onset_ns or None,
                listenSequence=self._listen_sequence,
                text=event.text,
            )
            # The final event above carries the onset; later utterances must
            # not inherit it.
            self._last_speech_onset_ns = 0
            self._partials.reset()
            if (self._voice_handled_utterance
                    and event.utterance_id == self._voice_handled_utterance):
                self._diag(
                    "duplicate_transition_blocked",
                    session_id=event.session_id,
                    correlation_id=f"{event.session_id}:{event.utterance_id}",
                    utterance_id=event.utterance_id,
                    revision=event.revision,
                    mode="final", reason="stable partial already handled",
                )
                # A stable standalone selection already completed this
                # utterance.  Keep the final transcript, but do not execute the
                # same translation or navigation action a second time.
                self._voice_handled_utterance = ""
                self._consume_final(event)
                return
            # A new ASR session cannot continue an anchor from the previous
            # runtime connection. Compare the anchor's own session, not the
            # service's last event, because an intervening partial may already
            # have updated the service field. This is a hard boundary,
            # independent of the time-based policy.
            pending_session = getattr(self._reference_context.pending,
                                      "session_id", "")
            if pending_session and event.session_id != pending_session:
                self._reference_context.reset()
                self._diag(
                    "reference_context_invalidated",
                    session_id=event.session_id,
                    correlation_id=f"{event.session_id}:{event.utterance_id}",
                    utterance_id=event.utterance_id, revision=event.revision,
                    mode="final", decision="invalidated",
                    reason="ASR session changed",
                    previousSession=pending_session,
                )
            # Cross-segment reference completion: a book-only or chapter-only
            # final may be completed by the next final. This runs after the
            # duplicate-final guard, so revised/duplicated ASR events cannot
            # create or advance an anchor. Only the parser-facing reference
            # text changes; the transcript panel keeps what was heard.
            observation = self._reference_context.observe(
                event.reference_text or event.text,
                session_id=event.session_id,
                translation=self._workspace_translation(),
            )
            continuation = observation.continuation
            if continuation is not None:
                event = replace(event, reference_text=continuation.query,
                                reference_context=continuation.as_dict())
            self._record_reference_observation(event, observation)
            installed = self._installed_translations()
            translation_command = None
            natural_reference = None
            if self._voice_commands_enabled:
                translation_command = translation_commands.parse_command(
                    event.text, installed)
                # "Switch to Yoruba and open John 3:16": the selection owns the
                # first half; only the remainder is a reference. Parsing it
                # before retrieval is what makes the new edition authoritative.
                if (translation_command is not None
                        and translation_command.remainder):
                    event = replace(event,
                                    reference_text=translation_command.remainder)
                    natural_reference = (navigation_commands.parse_command(
                        translation_command.remainder)
                        or navigation_commands.parse_natural_reference(
                            translation_command.remainder))
                else:
                    natural_reference = navigation_commands.parse_natural_reference(
                        event.reference_text or event.text)
                self._record_parse_decisions(
                    event, installed, translation_command, natural_reference)
            else:
                # The parse is intentionally still observable while the switch
                # is off: this is how an operator can distinguish a recognition
                # failure from a production gate that correctly declined it.
                self._record_parse_decisions(
                    event, installed, None,
                    navigation_commands.parse_natural_reference(
                        event.reference_text or event.text),
                    commands_disabled=True,
                )
            # A chapter declaration can complete a book anchor without yet
            # carrying a verse ("Malachi" -> "chapter two"). Navigate that
            # chapter through the same command seam, but keep the chapter
            # anchor alive so a following "verse five" finishes the reference.
            if (continuation is not None and not continuation.complete
                    and self._voice_commands_enabled
                    and self._on_navigation_command is not None):
                command = {
                    "action": "go_to_reference",
                    "reference": continuation.query,
                    "spoken": continuation.query,
                    "book": continuation.book,
                    "correlationId": f"{event.session_id}:{event.utterance_id}",
                    "keepReferenceContext": True,
                    "navigationGeneration": navigation_generation,
                }
                self._record_reference_navigation_requested(
                    event, action="go_to_reference",
                    reference=continuation.query,
                    generation=observation.generation,
                    reason="chapter continuation requested",
                )
                navigation_requested = True
                try:
                    handled = bool(self._on_navigation_command(command))
                except Exception:  # noqa: BLE001 - callback reports its own failure
                    handled = False
                self._record_reference_navigation(
                    event, handled, action="go_to_reference",
                    reference=continuation.query, generation=observation.generation,
                    reason=("chapter continuation presented" if handled
                            else "chapter continuation was not handled"),
                )
                if handled:
                    self._consume_final(event)
                    return
            # A single utterance may carry both a translation and a complete
            # reference.  Validate both independently, then apply them through
            # one coordinated application-controller transaction.  The
            # utterance key prevents a final from repeating work already done
            # by a stable partial or a duplicated backend event.
            if translation_command is not None:
                translation_dict = translation_command.as_dict()
                translation_dict["correlationId"] = (
                    f"{event.session_id}:{event.utterance_id}")
                translation_dict["navigationGeneration"] = navigation_generation
                navigation_dict = (natural_reference.as_dict()
                                   if natural_reference is not None else None)
                if navigation_dict is not None:
                    navigation_dict["correlationId"] = (
                        f"{event.session_id}:{event.utterance_id}")
                    navigation_dict["navigationGeneration"] = (
                        navigation_generation)
                key = (f"{event.session_id}:{event.utterance_id}:"
                       f"{(translation_dict or {}).get('translation', '')}:"
                       f"{(navigation_dict or {}).get('reference', '')}")
                if key != self._last_voice_key:
                    if navigation_dict is not None:
                        self._record_reference_navigation_requested(
                            event,
                            action=str(navigation_dict.get("action") or
                                       "go_to_reference"),
                            reference=str(navigation_dict.get("reference") or ""),
                            generation=observation.generation,
                            reason="combined translation/reference requested",
                        )
                        navigation_requested = True
                    try:
                        if translation_dict is not None and navigation_dict is not None:
                            if self._on_voice_action is not None:
                                handled = bool(self._on_voice_action({
                                    "translation": translation_dict,
                                    "navigation": navigation_dict,
                                    "spoken": event.text,
                                }))
                            else:
                                handled = bool(self._on_translation_command(
                                    translation_dict))
                                handled = bool(self._on_navigation_command(
                                    navigation_dict)) or handled
                        else:
                            handled = (self._on_translation_command is not None
                                       and bool(self._on_translation_command(
                                           translation_dict)))
                    except Exception:  # noqa: BLE001 - callback reports its own failure
                        handled = False
                    if navigation_dict is not None:
                        self._record_reference_navigation(
                            event, handled,
                            action=str(navigation_dict.get("action") or "go_to_reference"),
                            reference=str(navigation_dict.get("reference") or ""),
                            generation=observation.generation,
                            reason=("accumulated reference presented" if handled
                                    else "accumulated reference was not handled"),
                        )
                    if handled:
                        self._last_voice_key = key
                        self._consume_final(event)
                        return
            # Navigation commands use the same final-only boundary. The key
            # makes a duplicate final harmless even if a backend repeats it.
            if self._voice_commands_enabled and self._on_navigation_command is not None:
                navigation = navigation_commands.parse_command(event.text)
                if navigation is not None:
                    command = navigation.as_dict()
                    command["correlationId"] = (
                        f"{event.session_id}:{event.utterance_id}")
                    command["navigationGeneration"] = navigation_generation
                    key = (f"{event.session_id}:{event.utterance_id}:"
                           f"{command['action']}:{command.get('value')}:"
                           f"{command.get('reference')}:{command.get('book')}")
                    if key != self._last_navigation_key:
                        self._record_reference_navigation_requested(
                            event,
                            action=str(command.get("action") or ""),
                            reference=str(command.get("reference") or ""),
                            generation=observation.generation,
                            reason="navigation command requested",
                        )
                        navigation_requested = True
                        try:
                            handled = bool(self._on_navigation_command(command))
                        except Exception:  # noqa: BLE001 - the callback reports its own failure
                            handled = False
                        self._record_reference_navigation(
                            event, handled,
                            action=str(command.get("action") or ""),
                            reference=str(command.get("reference") or ""),
                            generation=observation.generation,
                            reason=("navigation command accepted" if handled
                                    else "navigation command was not handled"),
                        )
                        if handled:
                            self._last_navigation_key = key
                            self._consume_final(event)
                            return
            # Custom phrases are tried only after both built-in grammars, so a
            # custom "next verse" cannot change the meaning of a built-in
            # command. They share the same final-only and duplicate-key rules.
            if self._voice_commands_enabled and self._on_custom_command is not None:
                custom = voice_commands.parse_command(event.text, self._custom_commands)
                if custom is not None:
                    custom["navigationGeneration"] = navigation_generation
                    key = (f"{event.session_id}:{event.utterance_id}:"
                           f"{custom['id']}:{custom['action']}:{custom['translation']}")
                    if key != self._last_custom_key:
                        if str(custom.get("action") or "") in (
                                "next_verse", "previous_verse"):
                            self._record_reference_navigation_requested(
                                event,
                                action=str(custom.get("action") or ""),
                                reference=str(custom.get("reference") or ""),
                                generation=observation.generation,
                                reason="custom navigation requested",
                            )
                            navigation_requested = True
                        try:
                            handled = bool(self._on_custom_command(custom))
                        except Exception:  # noqa: BLE001 - the callback reports its own failure
                            handled = False
                        if handled:
                            self._last_custom_key = key
                            self._consume_final(event)
                            return
            # A final utterance while reading-follow is active advances at most
            # once. The navigator owns the utterance deduplication and does not
            # let stale revisions move the display backwards.
            if self._on_follow_activity is not None:
                try:
                    self._on_follow_activity(event.as_dict())
                except Exception:  # noqa: BLE001 - follow failure must not stop ASR
                    pass
        if self._coordinator is not None:
            workspace = getattr(self._coordinator, "workspace", None)
            if workspace is not None:
                if self._origin == "live":
                    workspace.beginLiveSession(event.session_id)
                else:
                    workspace.noteSource(self._origin, event.session_id,
                                         event.utterance_id)
        self._session = event.session_id
        self._utterance = event.utterance_id
        self._revision = event.revision
        self._last_event = event.as_dict()
        if event.final:
            self._finals = self._adapter.finals[-40:]
            self._stability.stop()
            self._pending = None
        elif event.kind == "partial":
            self._pending = event
            self._stability.start(int(self._policy.stable_seconds * 1000) + 25)
        self.transcriptChanged.emit()
        trace.record(
            "service_emit", revision=self._revision,
            partial_chars=len(self._adapter.partial_text),
        )

        decision = self._policy.decide(event)
        if (decision.run and decision.allow_presentation
                and not self._voice_commands_enabled
                and navigation_commands.parse_natural_reference(
                    event.reference_text or event.text) is not None):
            # Voice commands are the authority for spoken navigation.  The
            # passive reference path must not turn the same complete reference
            # into a presentation while that switch is off.
            trace.record("voice_reference_gated", event_type=event.kind)
            decision = replace(
                decision, run=False, path="none", query="",
                reason="voice commands disabled",
            )
        if (event.final and decision.run and not navigation_requested
                and (continuation is not None or natural_reference is not None
                     or decision.path == "reference")):
            self._record_reference_navigation_requested(
                event, action="go_to_reference",
                reference=(continuation.query if continuation is not None
                           else decision.query),
                generation=(observation.generation if observation is not None else 0),
                reason="reference dispatch requested",
            )
            navigation_requested = True
        dispatch_data = self._dispatch(event, decision) if decision.run else None
        if event.final and continuation is not None and decision.run:
            accepted = bool((dispatch_data or {}).get("presented"))
            self._record_reference_navigation(
                event, accepted, action="go_to_reference",
                reference=continuation.query, generation=observation.generation,
                reason=("accumulated reference presented" if accepted
                        else "accumulated reference was not presented"),
            )
        if event.final and self._coordinator is not None:
            # Even an unchanged final must close its request lifecycle.
            self._coordinator.finish(event.utterance_id)

    def _navigation_generation_value(self) -> int | None:
        """Read the app's authoritative manual-navigation generation."""

        provider = self._navigation_generation_provider
        if provider is None:
            return None
        try:
            return int(provider() or 0)
        except Exception:  # noqa: BLE001 - a missing provider is not navigation
            return None

    def _workspace_translation(self) -> str:
        workspace = getattr(self._coordinator, "workspace", None)
        if workspace is None:
            return "kjv"
        try:
            return str(workspace.bibleTranslation or "kjv").lower()
        except Exception:  # noqa: BLE001 - a missing registry is not a corpus
            return "kjv"

    def _installed_translations(self) -> list[str]:
        workspace = getattr(self._coordinator, "workspace", None)
        if workspace is None:
            return []
        try:
            return [str(row.get("value"))
                    for row in workspace.bibleTranslationOptions]
        except Exception:  # noqa: BLE001 - a missing registry is not a selection
            return []

    def _begin_listen_cycle(self) -> None:
        """Reset the once-per-Listen markers at the existing start boundary."""

        with self._listen_marks_lock:
            self._listen_marks.clear()
            self._listen_stream_opens = 0
            self._listen_sequence += 1
            self._listen_started_ns = time.perf_counter_ns()
            sequence = self._listen_sequence
        self._diag(
            "listen_requested", listenSequence=sequence,
            phase=self._phase, startedAtNs=self._listen_started_ns,
            elapsedMs=0.0, mode="live",
        )

    def _listen_elapsed_ms(self) -> float | None:
        started = self._listen_started_ns
        if not started:
            return None
        return round((time.perf_counter_ns() - started) / 1e6, 3)

    def _listen_mark(self, event: str, **fields) -> bool:
        """Record one first-occurrence milestone for the current Listen cycle.

        Audio callbacks and the ASR receive thread call this concurrently.  The
        lock covers only the set membership check; the actual diagnostic record
        happens outside it and is independently thread-safe.  No file I/O or
        formatting occurs here.
        """

        service = self._diagnostics
        if service is None or not service.enabled:
            return False
        with self._listen_marks_lock:
            if event in self._listen_marks:
                return False
            self._listen_marks.add(event)
            sequence = self._listen_sequence
            started = self._listen_started_ns
        if not fields.get("mode"):
            fields["mode"] = "live"
        fields.setdefault("listenSequence", sequence)
        if started:
            fields.setdefault("elapsedMs",
                             round((time.perf_counter_ns() - started) / 1e6, 3))
        self._diag(event, **fields)
        return True

    def _record_reference_observation(self, event, observation) -> None:
        """Record the bounded reference-context lifecycle without transcript text."""

        if observation is None:
            return
        action = str(getattr(observation, "action", "") or "")
        pending = getattr(observation, "pending", None)
        continuation = getattr(observation, "continuation", None)
        correlation = f"{event.session_id}:{event.utterance_id}"
        base = {
            "session_id": event.session_id,
            "correlation_id": correlation,
            "utterance_id": event.utterance_id,
            "revision": event.revision,
            "mode": "final",
            "generation": int(getattr(observation, "generation", 0) or 0),
            "anchorBook": str(getattr(observation, "anchor_book", "") or ""),
            "previousBook": str(getattr(observation, "previous_book", "") or ""),
            "segment": str(getattr(observation, "segment", "") or ""),
            "gapSeconds": getattr(observation, "gap_seconds", None),
            "decision": action,
            "reason": str(getattr(observation, "reason", "") or ""),
            "resolved": str(getattr(observation, "resolved", "") or ""),
            "textChars": len(str(event.reference_text or event.text or "")),
        }
        if getattr(observation, "expired", False):
            self._diag("reference_context_expired", **base)
        if action == "anchor_created":
            self._diag("reference_anchor_created", **base)
        elif action == "anchor_updated":
            self._diag("reference_anchor_updated", **base)
        elif action == "anchor_replaced":
            self._diag("reference_context_replaced", **base)
        elif action == "continuation":
            self._diag("reference_continuation_received", **base)
            if continuation is not None:
                self._diag("reference_context_matched", **base)
                self._diag("reference_accumulation_completed", **base)
        elif action == "continuation_rejected":
            self._diag("reference_accumulation_rejected", **base)
        elif action == "invalidated":
            self._diag("reference_context_invalidated", **base)
        elif action == "complete_reference" and getattr(observation,
                                                        "had_pending", False):
            self._diag("reference_context_replaced", **base)

    def _record_reference_navigation_requested(
            self, event, *, action: str, reference: str,
            generation: int, reason: str) -> None:
        """Record the dispatch request before the presentation callback."""

        self._diag(
            "reference_navigation_requested",
            session_id=event.session_id,
            correlation_id=f"{event.session_id}:{event.utterance_id}",
            utterance_id=event.utterance_id,
            revision=event.revision,
            mode="final",
            generation=int(generation or 0),
            action=str(action or ""),
            reference=str(reference or ""),
            requested=True,
            reason=str(reason or ""),
        )

    def _record_reference_navigation(self, event, accepted: bool, *, action: str,
                                     reference: str, generation: int,
                                     reason: str) -> None:
        self._diag(
            "reference_navigation_accepted" if accepted
            else "reference_navigation_rejected",
            session_id=event.session_id,
            correlation_id=f"{event.session_id}:{event.utterance_id}",
            utterance_id=event.utterance_id,
            revision=event.revision,
            mode="final",
            generation=int(generation or 0),
            action=str(action or ""),
            reference=str(reference or ""),
            accepted=bool(accepted),
            reason=str(reason or ""),
        )

    def invalidateReferenceContext(self, reason: str = "manual navigation") -> None:
        """Invalidate pending speech context after an explicit navigation."""

        observation = self._reference_context.invalidate(str(reason or "manual navigation"))
        if observation.action == "invalidated":
            correlation = f"{self._session}:{self._utterance}" if self._session else ""
            self._diag(
                "reference_context_invalidated",
                session_id=self._session, correlation_id=correlation,
                generation=observation.generation,
                previousBook=observation.previous_book,
                decision=observation.action, reason=observation.reason,
                mode="final",
            )

    def rememberExplicitBook(self, book: str, spoken: str = "") -> None:
        """Keep an explicitly opened book anchor for a following continuation."""

        observation = self._reference_context.remember_book(
            book, session_id=self._session,
            translation=self._workspace_translation(), text=spoken or book,
        )
        if observation.action in {"anchor_created", "anchor_updated", "anchor_replaced"}:
            event_name = {
                "anchor_created": "reference_anchor_created",
                "anchor_updated": "reference_anchor_updated",
                "anchor_replaced": "reference_context_replaced",
            }[observation.action]
            self._diag(
                event_name,
                session_id=self._session,
                generation=observation.generation,
                anchorBook=observation.anchor_book, segment="book",
                decision=observation.action, reason=observation.reason,
                resolved=observation.resolved, mode="manual",
                textChars=len(str(spoken or book)),
            )

    def _record_parse_decisions(self, event, installed, translation_command,
                                natural_reference, *, commands_disabled: bool = False) -> None:
        """Record parser outcomes without retaining transcript text.

        The production parsers remain the only recognition/acceptance authority.
        These events expose *why* a final did not reach navigation: a complete
        reference, a standalone book name, a translation alias, or ordinary
        commentary.  No parser result is changed here.
        """

        service = self._diagnostics
        if service is None or not service.enabled:
            return
        correlation = f"{event.session_id}:{event.utterance_id}"
        phrase = str(event.reference_text or event.text or "")
        if translation_command is not None:
            self._diag(
                "translation_parse_decision", correlation_id=correlation,
                utterance_id=event.utterance_id, revision=event.revision,
                mode="final", accepted=True,
                ambiguous=bool(getattr(translation_command, "ambiguous", False)),
                translation=str(getattr(translation_command, "translation", "") or ""),
                selectionMode=str(getattr(translation_command, "mode", "") or ""),
                resolutionMethod=str(getattr(translation_command, "method", "") or ""),
                alias=str(getattr(translation_command, "alias", "") or ""),
                confidence=round(float(getattr(translation_command,
                                              "confidence", 1.0) or 0.0), 3),
                candidates=list(getattr(translation_command, "candidates", ()) or ()),
                remainderChars=len(str(getattr(translation_command,
                                               "remainder", "") or "")),
                installed=bool(getattr(translation_command, "installed", False)),
                commandsDisabled=commands_disabled, textChars=len(phrase),
            )
        else:
            self._diag(
                "translation_parse_decision", correlation_id=correlation,
                utterance_id=event.utterance_id, revision=event.revision,
                mode="final", accepted=False,
                reason="no installed translation alias",
                installedTranslations=list(installed or []),
                commandsDisabled=commands_disabled, textChars=len(phrase),
            )
        if natural_reference is not None:
            self._diag(
                "reference_parse_decision", correlation_id=correlation,
                utterance_id=event.utterance_id, revision=event.revision,
                mode="final", accepted=True,
                reference=str(getattr(natural_reference, "reference", "") or ""),
                reason="complete natural reference",
                commandsDisabled=commands_disabled, textChars=len(phrase),
            )
            return
        try:
            book = reference_context.book_anchor(phrase)
        except Exception:  # noqa: BLE001 - a missing lookup is not a parser result
            book = ""
        if book:
            self._diag(
                "book_only_detected", correlation_id=correlation,
                utterance_id=event.utterance_id, revision=event.revision,
                mode="final", book=book, accepted=False,
                reason="standalone book name has no navigation verb or complete verse reference",
                commandsDisabled=commands_disabled, textChars=len(phrase),
            )
            reason = "standalone book name; command/reference grammar not satisfied"
        else:
            reason = "no complete natural reference"
        self._diag(
            "reference_parse_decision", correlation_id=correlation,
            utterance_id=event.utterance_id, revision=event.revision,
            mode="final", accepted=False, book=book, reason=reason,
            commandsDisabled=commands_disabled, textChars=len(phrase),
        )

    def _diag(self, event: str, **fields) -> None:
        """Emit one diagnostic event without allowing it to affect ASR."""

        service = self._diagnostics
        if service is None:
            return
        try:
            service.record(event, **fields)
        except Exception:  # noqa: BLE001 - diagnostics must never stop speech
            pass

    def _emit_follow_partial(self, event, stable) -> None:
        """Send only the stable prefix to Follow; unstable tails stay local."""

        if self._on_follow_activity is None:
            return
        payload = event.as_dict()
        payload.update({
            "kind": "partial",
            "final": False,
            "text": stable.text,
            "stableText": stable.text,
            "fullText": stable.full_text,
            "stable": True,
            "isStable": True,
            "receivedAt": time.monotonic(),
        })
        try:
            self._on_follow_activity(payload)
        except Exception:  # noqa: BLE001 - Follow failure must not stop ASR
            log.exception("stable-partial Follow callback failed")

    def _handle_partial_voice(self, event, stable,
                              navigation_generation=None) -> None:
        """Allow only a fully stable standalone translation alias here.

        A natural reference is deliberately final-only: a stable prefix such as
        "John 3:1" in a still-growing "John 3:16" must never navigate.  A
        translation alias is safe only when the *entire current hypothesis* is
        exactly that alias and the stable prefix covers it; the first suffix
        ("ASV has...") therefore cannot switch an edition.

        The command carries the same navigation-generation stamp as a final: a
        partial recognised before a newer manual selection must not change the
        edition when it is delivered afterwards.
        """

        if (not self._voice_commands_enabled
                or self._on_translation_command is None
                or event.utterance_id == self._voice_handled_utterance):
            return
        full = " ".join(str(stable.full_text or "").split())
        prefix = " ".join(str(stable.text or "").split())
        if not full or full.casefold() != prefix.casefold():
            return
        command = translation_commands.parse_command(
            full, self._installed_translations())
        if (command is None or command.mode != "standalone"
                or not command.installed):
            return
        payload = command.as_dict()
        payload["navigationGeneration"] = (
            navigation_generation if navigation_generation is not None
            else self._navigation_generation_value())
        try:
            handled = bool(self._on_translation_command(payload))
        except Exception:  # noqa: BLE001 - callback reports its own failure
            handled = False
        if handled:
            self._voice_handled_utterance = event.utterance_id
            self._last_voice_key = (
                f"{event.session_id}:{event.utterance_id}:"
                f"{command.translation}:")
            self._stability.stop()

    def _consume_final(self, event) -> None:
        """Retain a handled final without letting it reach retrieval."""

        self._session = event.session_id
        self._utterance = event.utterance_id
        self._revision = event.revision
        self._last_event = event.as_dict()
        self._finals = self._adapter.finals[-40:]
        self._stability.stop()
        self._pending = None
        self.transcriptChanged.emit()
        if self._coordinator is not None:
            self._coordinator.finish(event.utterance_id)

    def _on_stable(self) -> None:
        event = self._pending
        if event is None:
            return
        decision = self._policy.decide_stable(event)
        if decision.run:
            self._dispatch(event, decision)

    def _dispatch(self, event, decision) -> dict:
        self._policy.record(decision, event)
        if self._coordinator is None:
            self._activity = f"{decision.path}: {decision.reason}"
            self._activity_path = decision.path
            self._activity_data = {"reason": decision.reason, "query": decision.query}
            self.retrievalChanged.emit()
            return {}
        data = self._coordinator.handle(event, decision)
        self._activity_path = str(data.get("path") or "")
        self._activity_data = dict(data)
        if data.get("presented"):
            self._activity = (
                f"{data.get('presentedReference')} presented automatically"
            )
        elif data.get("accepted"):
            self._activity = (
                f"{data.get('rows')} candidate(s) · {data.get('path')}"
            )
        else:
            self._activity = f"No match · {data.get('reason') or 'no-match'}"
        self.retrievalChanged.emit()
        return dict(data or {})

    @Slot(str, str)
    def _apply_state(self, phase: str, note: str) -> None:
        self._phase = phase
        if phase == "error":
            self._error = note or "ASR error"
            self._status = self._error
        else:
            self._status = PHASE_TEXT.get(phase, note or phase.title())
            if phase == "listening":
                self._error = ""
        self.changed.emit()

    @Slot(float)
    def _apply_level(self, value: float) -> None:
        self._level = max(0.0, min(1.0, value))
        self.levelChanged.emit()

    @Slot(dict)
    def _apply_vad(self, event: dict) -> None:
        kind = str(event.get("kind") or "")
        if kind == "speech_start":
            self._speech_active = True
            self._last_speech_onset_ns = time.perf_counter_ns()
            self._listen_mark("audio_first_speech", rms=event.get("rms"),
                              threshold=event.get("threshold"))
            self._diag(
                "audio_activity_detected",
                at_ns=self._last_speech_onset_ns,
                session_id=self._session,
                correlation_id=self._session,
                listenSequence=self._listen_sequence,
                elapsedMs=self._listen_elapsed_ms(),
                mode="live",
                rms=event.get("rms"), threshold=event.get("threshold"),
            )
        elif kind == "endpoint":
            self._speech_active = False
            # Retain the onset through endpointing so the final event can still
            # be correlated with the speech that produced it.  A new
            # speech_start overwrites it; it is cleared after a final.
        self._vad_summary = dict(event)
        self.changed.emit()

    @Slot(object)
    def _on_stopped(self, result: dict) -> None:
        self._listener = None
        source, self._capture_source = self._capture_source, None
        if source is not None:
            try:
                source.abort()
            except Exception:  # noqa: BLE001 - teardown continues
                pass
        error = str((result or {}).get("error") or "")
        if error:
            self._error = error
            self._phase = "error"
            self._status = error
        else:
            self._phase = "idle"
            self._status = PHASE_TEXT["idle"]
        self._speech_active = False
        if not (result or {}).get("finalized"):
            self._activity = self._activity or "Stopped"
        self.changed.emit()

    @Slot(object)
    def _on_mic_check(self, result: dict) -> None:
        self._mic_check = dict(result or {})
        self.changed.emit()

    # ---------------------------------------------------------------- helpers

    def _refresh_devices(self) -> None:
        try:
            factory = self._channel_service_factory
            service = (factory(ChannelRouterConfig()) if factory is not None
                       else AudioChannelService(ChannelRouterConfig()))
            devices = service.list_input_devices()
            self._devices = [{
                "index": int(row.index),
                "name": str(row.name),
                "default": bool(row.is_default),
                "channels": int(row.max_input_channels),
                "hostapi": str(row.hostapi_name),
                "fingerprint": str(row.fingerprint),
                "available": bool(row.available),
                "samplerate": float(row.default_samplerate or 0.0),
            } for row in devices]
        except Exception:  # noqa: BLE001 - no audio backend is a reported state
            try:
                self._devices = [{
                    "index": int(row["index"]),
                    "name": str(row["name"]),
                    "default": bool(row.get("default")),
                    "channels": int(row.get("channels") or 1),
                    "hostapi": "",
                    "fingerprint": "",
                    "available": True,
                    "samplerate": 0.0,
                } for row in capture.input_devices()]
            except Exception:  # noqa: BLE001
                self._devices = []
        try:
            self._preferred_index = capture.preferred_device()
        except Exception:  # noqa: BLE001 - module devices remain usable
            self._preferred_index = None

    def _find_saved_device(self, index: int) -> dict | None:
        if self._saved_device_fingerprint:
            for row in self._devices:
                if (row.get("fingerprint") and row["fingerprint"]
                        == self._saved_device_fingerprint):
                    return row
        if self._saved_device_name:
            for row in self._devices:
                if row.get("name") != self._saved_device_name:
                    continue
                if (not self._saved_device_hostapi
                        or row.get("hostapi") == self._saved_device_hostapi):
                    return row
        if index >= 0 and not self._saved_device_name:
            return next((row for row in self._devices if row["index"] == index), None)
        return None

    def _current_device(self) -> dict | None:
        if self._device_missing:
            return None
        if self._device is not None and int(self._device) >= 0:
            return next((row for row in self._devices
                         if row["index"] == int(self._device)), None)
        preferred = self._preferred_index
        if preferred is not None:
            row = next((item for item in self._devices
                        if item["index"] == preferred), None)
            if row is not None:
                return row
        return next((row for row in self._devices if row.get("default")),
                    self._devices[0] if self._devices else None)

    def _production_stream_active(self) -> bool:
        """True while any production listener still owns the input device."""

        if self.listening or self._phase == "stopping":
            return True
        listener = self._listener
        if listener is None:
            return False
        try:
            return bool(listener.running())
        except Exception:  # noqa: BLE001 - a broken listener is still an owner
            return True

    def _make_capture_source(self, info: dict) -> ChannelCapture:
        rate = float(info.get("samplerate") or 0.0)
        return ChannelCapture(
            device_index=int(info.get("index", -1)),
            device_name=str(info.get("name") or ""),
            device_hostapi=str(info.get("hostapi") or ""),
            channel_index=max(0, int(self._input_channel) - 1),
            gain=capture.gain_for_sensitivity(self._mic_sensitivity),
            noise_suppression=self._noise_suppression,
            on_state=self._thread_capture_state,
            on_level=self._thread_level,
            on_audio=self._thread_audio,
            service_factory=self._channel_service_factory,
            capture_blocksize=(max(1, int(round(rate * 0.1))) if rate else 0),
        )

    def _fail(self, message: str) -> None:
        self._error = str(message)
        self._phase = "error"
        self._status = self._error
        self._listener = None
        self._diag(
            "listen_failed", reason=self._error, phase=self._phase,
            listenSequence=self._listen_sequence,
            elapsedMs=self._listen_elapsed_ms(), mode="live",
        )
        self.changed.emit()

    def _emit_all(self) -> None:
        self.changed.emit()
        self.transcriptChanged.emit()
        self.retrievalChanged.emit()
