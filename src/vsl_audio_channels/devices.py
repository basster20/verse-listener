"""Audio device discovery, capability inspection and validation.

This module wraps the SoundDevice library behind a small injectable backend
seam.  The production backend (:class:`SoundDeviceBackend`) imports
``sounddevice`` lazily so the rest of the package (and the test suite) can be
imported on machines without audio hardware; a simulated backend can be
injected for automated testing.

Only channels the audio backend *actually exposes* are advertised.  The
module never assumes a device is stereo, and never invents hardware
configurations.
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional, Sequence

from .configuration import ChannelRouterConfig
from .exceptions import (
    DeviceNotFoundError,
    NoInputDeviceError,
    UnsupportedCaptureFormatError,
    UnsupportedChannelCountError,
    UnsupportedSampleRateError,
)
from .models import DeviceInfo

__all__ = [
    "DeviceRegistry",
    "SoundDeviceBackend",
    "get_default_input_device",
]

#: dtype scale factors used to normalize integer capture data to float32
_INT_SCALE = {"int16": 32768.0, "int32": 2147483648.0}


class SoundDeviceBackend:
    """Thin wrapper around the sounddevice library (lazy import)."""

    def __init__(self) -> None:
        self._sd = None

    @property
    def sd(self):
        if self._sd is None:
            try:
                import sounddevice  # deferred: requires PortAudio at runtime
            except Exception as exc:  # ImportError or missing PortAudio lib
                raise NoInputDeviceError(
                    "the sounddevice library is unavailable; audio device "
                    "enumeration requires a working PortAudio installation"
                ) from exc
            self._sd = sounddevice
        return self._sd

    # -- device listing ---------------------------------------------------
    def query_devices(self) -> List[Any]:
        return list(self.sd.query_devices())

    def query_hostapi(self, index: int) -> Dict[str, Any]:
        return dict(self.sd.query_hostapi(index))

    def default_input_device(self) -> Optional[int]:
        try:
            idx = self.sd.default.device[0]
        except Exception:
            return None
        return idx if idx is not None and idx >= 0 else None

    def default_output_device(self) -> Optional[int]:
        try:
            idx = self.sd.default.device[1]
        except Exception:
            return None
        return idx if idx is not None and idx >= 0 else None

    # -- validation ---------------------------------------------------------
    def check_input_settings(
        self, device: Optional[int], channels: int, samplerate: float, dtype: str
    ) -> None:
        """Raise if the combination is unsupported; return silently if valid."""
        self.sd.check_input_settings(
            device=device, channels=channels, samplerate=samplerate, dtype=dtype
        )

    def check_output_settings(
        self, device: Optional[int], channels: int, samplerate: float, dtype: str
    ) -> None:
        self.sd.check_output_settings(
            device=device, channels=channels, samplerate=samplerate, dtype=dtype
        )


class DeviceRegistry:
    """Enumerates audio devices and validates capture configurations.

    Parameters
    ----------
    backend:
        Audio backend to query.  Defaults to :class:`SoundDeviceBackend`.
        Automated tests inject a simulated backend here.
    """

    def __init__(self, backend: Optional[SoundDeviceBackend] = None) -> None:
        self._backend = backend or SoundDeviceBackend()

    # ------------------------------------------------------------------
    def _hostapi_name(self, hostapi_index: int) -> str:
        try:
            info = self._backend.query_hostapi(hostapi_index)
        except Exception:
            return f"hostapi {hostapi_index}"
        return str(info.get("name", f"hostapi {hostapi_index}"))

    def _build_device_info(
        self,
        raw: Dict[str, Any],
        index: int,
        default_input: Optional[int],
        default_output: Optional[int],
    ) -> DeviceInfo:
        max_in = int(raw.get("max_input_channels", 0) or 0)
        max_out = int(raw.get("max_output_channels", 0) or 0)
        return DeviceInfo(
            index=index,
            name=str(raw.get("name", f"device {index}")),
            hostapi_name=self._hostapi_name(int(raw.get("hostapi", 0) or 0)),
            max_input_channels=max_in,
            max_output_channels=max_out,
            default_samplerate=float(raw.get("default_samplerate", 0.0) or 0.0),
            supported_samplerates=(),
            is_default=(index == default_input or index == default_output),
            available=bool(raw.get("available", True)),
        )

    # ------------------------------------------------------------------
    def _list_devices(self, inputs: bool, probe_rates: bool) -> List[DeviceInfo]:
        default_in = self._backend.default_input_device()
        default_out = self._backend.default_output_device()
        out: List[DeviceInfo] = []
        try:
            devices = self._backend.query_devices()
        except NoInputDeviceError:
            raise
        except Exception as exc:
            raise NoInputDeviceError(
                f"failed to query audio devices: {exc}"
            ) from exc
        for index, raw in enumerate(devices):
            try:
                info = self._build_device_info(raw, index, default_in, default_out)
            except Exception:
                continue
            if inputs and info.max_input_channels <= 0:
                continue
            if not inputs and info.max_output_channels <= 0:
                continue
            if probe_rates:
                info = self._probe_rates(info)
            out.append(info)
        return out

    def _probe_rates(self, info: DeviceInfo) -> DeviceInfo:
        """Best-effort validation of common sample rates for one device.

        Probing opens a temporary format check with one input channel; a
        device may accept fewer channels at some rates, so this list is a
        lower bound, not the full capability set.
        """
        supported = []
        for rate in ChannelRouterConfig.common_sample_rates():
            if info.default_samplerate and abs(rate - info.default_samplerate) < 1:
                supported.append(rate)
                continue
            try:
                self._backend.check_input_settings(
                    info.index, 1, float(rate), "float32"
                )
            except Exception:
                continue
            supported.append(rate)
        return DeviceInfo(
            index=info.index,
            name=info.name,
            hostapi_name=info.hostapi_name,
            max_input_channels=info.max_input_channels,
            max_output_channels=info.max_output_channels,
            default_samplerate=info.default_samplerate,
            supported_samplerates=tuple(supported),
            is_default=info.is_default,
            available=info.available,
        )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def list_input_devices(self, probe_rates: bool = False) -> List[DeviceInfo]:
        """Enumerate audio input devices with capabilities.

        Set ``probe_rates`` to explicitly validate common sample rates
        (slower; one backend format check per rate per device).
        """
        return self._list_devices(inputs=True, probe_rates=probe_rates)

    def list_output_devices(self) -> List[DeviceInfo]:
        """Enumerate audio output devices (for isolated monitoring)."""
        return self._list_devices(inputs=False, probe_rates=False)

    def get_input_device(self, index: int) -> DeviceInfo:
        """Fetch one input device by index or raise DeviceNotFoundError."""
        try:
            devices = self._backend.query_devices()
        except Exception as exc:
            raise DeviceNotFoundError(
                f"could not query devices: {exc}"
            ) from exc
        if not isinstance(index, int) or index < 0 or index >= len(devices):
            raise DeviceNotFoundError(f"no input device with index {index!r}")
        raw = devices[index]
        info = self._build_device_info(
            raw, index, self._backend.default_input_device(),
            self._backend.default_output_device(),
        )
        if info.max_input_channels <= 0:
            raise DeviceNotFoundError(
                f"device {index} ({info.name}) exposes no input channels"
            )
        return info

    # ------------------------------------------------------------------
    def validate_capture_config(
        self,
        device: DeviceInfo,
        samplerate: Optional[float],
        channels: Optional[int],
        dtype: str = "float32",
    ) -> Dict[str, Any]:
        """Validate a capture configuration against the real backend.

        Returns the effective parameters (rate, channels, dtype).  Raises
        typed errors for unsupported devices, rates, channel counts or
        formats.
        """
        if not device.available:
            from .exceptions import DeviceUnavailableError

            raise DeviceUnavailableError(
                f"device {device.index} ({device.name}) is not available",
                details={"device": device.name},
            )
        effective_channels = device.max_input_channels if channels is None else channels
        if effective_channels < 1 or effective_channels > device.max_input_channels:
            raise UnsupportedChannelCountError(
                f"device exposes {device.max_input_channels} input channels; "
                f"requested {effective_channels}",
                details={"device": device.name, "requested": effective_channels},
            )
        effective_rate = (
            device.default_samplerate if samplerate is None else float(samplerate)
        )
        if effective_rate <= 0:
            raise UnsupportedSampleRateError(
                f"invalid sample rate {samplerate!r}",
                details={"device": device.name},
            )
        if dtype not in ("float32", "int16", "int32"):
            raise UnsupportedCaptureFormatError(f"unsupported capture dtype {dtype!r}")
        try:
            self._backend.check_input_settings(
                device.index, effective_channels, effective_rate, dtype
            )
        except Exception as exc:
            message = str(exc)
            if "sample rate" in message.lower():
                raise UnsupportedSampleRateError(
                    f"sample rate {int(effective_rate)} Hz rejected by "
                    f"{device.name!r}: {message}",
                    details={"device": device.name, "samplerate": effective_rate},
                ) from exc
            if "channel" in message.lower():
                raise UnsupportedChannelCountError(
                    f"{channels} input channel(s) rejected by {device.name!r}: {message}",
                    details={"device": device.name, "channels": channels},
                ) from exc
            raise UnsupportedCaptureFormatError(
                f"capture format rejected by {device.name!r}: {message}",
                details={
                    "device": device.name,
                    "samplerate": effective_rate,
                    "channels": effective_channels,
                    "dtype": dtype,
                },
            ) from exc
        return {
            "device": device.index,
            "samplerate": int(effective_rate),
            "channels": effective_channels,
            "dtype": dtype,
        }

    # ------------------------------------------------------------------
    def find_by_fingerprint(self, fingerprint: str) -> Optional[DeviceInfo]:
        """Find an input device matching a saved fingerprint, or None."""
        for info in self.list_input_devices():
            if info.fingerprint == fingerprint:
                return info
        return None

    def resolve_device(
        self,
        index: Optional[int],
        name: Optional[str] = None,
        hostapi: Optional[str] = None,
    ) -> DeviceInfo:
        """Resolve a persisted device reference to a live device.

        Resolution order (never falls back to an arbitrary microphone):

        1. If ``index`` is valid *and* the device name still matches (or no
           name was saved), use it directly.
        2. Otherwise search all input devices by name + host API.
        3. Otherwise raise :class:`DeviceNotFoundError`.

        Raises
        ------
        DeviceNotFoundError
            If the device cannot be resolved.  The caller decides how to
            surface this to the operator; this function never silently
            substitutes another device.
        """
        candidates = self.list_input_devices()
        if not candidates:
            raise NoInputDeviceError("no audio input devices are available")
        if index is not None:
            try:
                info = self.get_input_device(index)
            except DeviceNotFoundError:
                info = None
            # Trust the index only when no name was saved or it still matches;
            # never silently substitute whatever device now sits at the index.
            # The host API must match too: Windows lists one interface under
            # MME, DirectSound, WASAPI and WDM-KS with the same name but
            # different channel layouts (the shared-mode ones go through the
            # Windows audio engine, which can mix channels), so after an index
            # shift the same name at the old index may be another path.
            if (info is not None and info.available
                    and (name is None or info.name == name)
                    and (hostapi is None or info.hostapi_name == hostapi)):
                return info
        if name is not None:
            for info in candidates:
                if not info.available:
                    continue
                if info.name == name and (hostapi is None or info.hostapi_name == hostapi):
                    return info
        raise DeviceNotFoundError(
            "saved audio input device is not currently connected",
            details={"index": index, "name": name, "hostapi": hostapi},
        )


def get_default_input_device(registry: DeviceRegistry) -> DeviceInfo:
    """Return the system default input device or raise NoInputDeviceError."""
    idx = registry._backend.default_input_device()
    devices = registry.list_input_devices()
    if idx is not None:
        for info in devices:
            if info.index == idx:
                return info
    if devices:
        raise NoInputDeviceError(
            "no default input device is configured on this system"
        )
    raise NoInputDeviceError("no audio input devices are available")
