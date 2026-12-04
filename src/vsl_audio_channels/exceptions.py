"""Structured exception hierarchy for the vsl_audio_channels package.

Every error raised by the public API is a subclass of :class:`AudioChannelError`,
so a host application can catch a single base class.  Exceptions carry the
diagnostic context needed to build operator-facing messages without the host
application needing to understand internal capture or routing details.
"""
from __future__ import annotations

from typing import Any, Dict, Optional


class AudioChannelError(Exception):
    """Base class for all errors raised by this package."""

    def __init__(self, message: str, details: Optional[Dict[str, Any]] = None):
        super().__init__(message)
        self.details: Dict[str, Any] = dict(details or {})

    def __str__(self) -> str:  # pragma: no cover - cosmetic only
        if self.details:
            rendered = ", ".join(f"{k}={v!r}" for k, v in self.details.items())
            return f"{super().__str__()} ({rendered})"
        return super().__str__()


# ---------------------------------------------------------------------------
# Device level errors
# ---------------------------------------------------------------------------
class AudioDeviceError(AudioChannelError):
    """Base class for audio-device related errors."""


class DeviceNotFoundError(AudioDeviceError):
    """A requested audio device does not exist or cannot be resolved."""


class DeviceUnavailableError(AudioDeviceError):
    """A device exists but cannot currently be opened (in use, disconnected)."""


class NoInputDeviceError(AudioDeviceError):
    """The system has no usable audio input device."""


class UnsupportedSampleRateError(AudioDeviceError):
    """The requested sample rate is not supported by the device."""


class UnsupportedChannelCountError(AudioDeviceError):
    """The requested input channel count is not supported by the device."""


class UnsupportedCaptureFormatError(AudioDeviceError):
    """The requested capture sample format is not supported by the device."""


# ---------------------------------------------------------------------------
# Channel level errors
# ---------------------------------------------------------------------------
class ChannelSelectionError(AudioChannelError):
    """Base class for channel-selection problems."""


class InvalidChannelSelectionError(ChannelSelectionError):
    """The requested channel index is out of range for the open device."""


class ChannelTestError(AudioChannelError):
    """The channel-testing subsystem could not perform the request."""


# ---------------------------------------------------------------------------
# Capture / runtime errors
# ---------------------------------------------------------------------------
class CaptureError(AudioChannelError):
    """The audio capture stream failed or could not be started."""


class CaptureNotRunningError(CaptureError):
    """An operation requires a running capture stream."""


class ServiceStateError(AudioChannelError):
    """An operation was requested in an invalid service state."""


class MonitoringError(AudioChannelError):
    """The isolated-monitoring (playback) subsystem failed."""


class ConversionError(AudioChannelError):
    """Audio format conversion failed."""


class UnsupportedResamplingError(ConversionError):
    """The requested source/destination sample-rate pair cannot be resampled
    reliably with the built-in streaming resampler."""


class ConfigurationError(AudioChannelError):
    """The supplied configuration is invalid."""
