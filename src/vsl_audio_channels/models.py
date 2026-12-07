"""Immutable data models shared across the audio-channel pipeline.

Channel numbering convention (used consistently across the whole package):

* Internal channel indices are zero-based (``0 .. channel_count-1``).
* Human-facing "channel numbers" are one-based: index ``0`` is displayed as
  "Channel 1", index ``1`` as "Channel 2", and so on.  ``ChannelInfo.number``
  and all diagnostic output use one-based numbers.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Optional

import numpy as np

DB_FLOOR = -120.0


def _to_db(value: float) -> float:
    """Convert a linear amplitude value to dBFS, clamped at DB_FLOOR."""
    if value <= 1e-10:
        return DB_FLOOR
    return max(20.0 * float(np.log10(value)), DB_FLOOR)


# ---------------------------------------------------------------------------
# Device models
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class DeviceInfo:
    """A snapshot of one audio input/output device's capabilities.

    ``supported_samplerates`` is best-effort: it lists rates that the audio
    backend explicitly validated.  It may be empty when probing was skipped
    or the backend does not expose the information.
    """

    index: int
    name: str
    hostapi_name: str
    max_input_channels: int
    max_output_channels: int = 0
    default_samplerate: float = 0.0
    supported_samplerates: tuple = ()
    is_default: bool = False
    available: bool = True

    @property
    def fingerprint(self) -> str:
        """Best-effort stable identifier that survives device-index changes.

        Composed of name, host API and channel count.  It is *not* guaranteed
        to uniquely identify a device when two identical interfaces are
        plugged in; it is used for graceful reconnection, never as a security
        identity.
        """
        return f"{self.name}|{self.hostapi_name}|in{self.max_input_channels}"

    @property
    def is_multichannel(self) -> bool:
        return self.max_input_channels > 2

    def to_dict(self) -> dict:
        return {
            "index": self.index,
            "name": self.name,
            "hostapi": self.hostapi_name,
            "max_input_channels": self.max_input_channels,
            "max_output_channels": self.max_output_channels,
            "default_samplerate": self.default_samplerate,
            "supported_samplerates": list(self.supported_samplerates),
            "is_default": self.is_default,
            "available": self.available,
            "fingerprint": self.fingerprint,
        }


# ---------------------------------------------------------------------------
# Channel models
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class ChannelInfo:
    """Static description of one input channel exposed by the open device."""

    index: int                      # zero-based internal index
    number: int                     # one-based, operator-facing number
    label: str                      # operator-facing label
    available: bool = True

    def to_dict(self) -> dict:
        return {
            "index": self.index,
            "number": self.number,
            "label": self.label,
            "available": self.available,
        }


@dataclass(frozen=True)
class ChannelMetrics:
    """A thread-safe snapshot of one channel's live signal measurements."""

    index: int
    number: int
    rms: float                      # linear RMS of the last analyzed block
    peak: float                     # linear peak of the last analyzed block
    rms_db: float
    peak_db: float
    level_db: float                 # smoothed level used for meter display
    active: bool                    # activity detection (with hold time)
    silent: bool                    # sustained-silence detection
    clipping: bool                  # clipping detected in the last block
    clip_count: int                 # cumulative blocks with clipping
    blocks_analyzed: int
    last_update: float              # wall-clock time of the last block
    available: bool = True
    #: Zero-based index of a lower channel carrying the same waveform, or
    #: None.  Distinct microphones never match; a match means the input path
    #: (the Windows shared audio engine, a summed mixer bus) mixed or copied
    #: the channels before capture, so they cannot be separated here.
    duplicate_of: Optional[int] = None

    def to_dict(self) -> dict:
        return {
            "index": self.index,
            "number": self.number,
            "rms": self.rms,
            "peak": self.peak,
            "rms_db": self.rms_db,
            "peak_db": self.peak_db,
            "level_db": self.level_db,
            "active": self.active,
            "silent": self.silent,
            "clipping": self.clipping,
            "clip_count": self.clip_count,
            "blocks_analyzed": self.blocks_analyzed,
            "last_update": self.last_update,
            "available": self.available,
            "duplicate_of": self.duplicate_of,
        }


# ---------------------------------------------------------------------------
# Audio blocks and packets
# ---------------------------------------------------------------------------
@dataclass
class AudioBlock:
    """One multichannel block of freshly captured audio (internal model).

    ``samples`` is a float32 array shaped ``(frame_count, channels)``.  The
    array is always a private copy owned by this block: the capture callback
    copies PortAudio's temporary buffer before returning, so nothing aliases
    the real-time callback data.

    ``timestamp`` is the sample-accurate stream position (seconds,
    monotonic-clock based): ``t0 + frames_before_block / sample_rate``.
    """

    samples: np.ndarray
    frame_count: int
    channels: int
    sample_rate: int
    sequence: int
    timestamp: float
    wall_time: float
    dropped_frames_before: int = 0

    def channel(self, index: int) -> np.ndarray:
        """Return a *private copy* of one channel as a mono float32 array.

        ``np.ndarray.copy`` performs exactly one allocation and always
        returns an owned, C-contiguous array -- including the ``channels ==
        1`` case, where the column view itself is already contiguous and a
        plain view would alias (and expose) the block's buffer.
        """
        if index < 0 or index >= self.channels:
            raise IndexError(
                f"channel index {index} out of range for {self.channels} channels"
            )
        return self.samples[:, index].copy()


@dataclass(frozen=True)
class RoutedChunk:
    """One block of the selected channel extracted by the router."""

    channel_index: int
    samples: np.ndarray             # float32, mono, capture sample rate
    sample_rate: int
    sequence: int                   # capture block sequence
    timestamp: float
    wall_time: float
    generation: int                 # selection-generation identifier
    discontinuity: bool             # first block after a selection change


@dataclass(frozen=True)
class AudioPacket:
    """A mono PCM16 output packet ready for the ASR consumer interface.

    This is the public streaming unit delivered to host applications.  It is
    self-describing: sample rate, format, frame count, capture timestamp,
    source channel, selection generation and discontinuity metadata.
    """

    samples: np.ndarray             # int16, mono
    sample_rate: int
    channels: int = 1
    frame_count: int = 0
    sequence: int = 0               # global packet sequence (strictly increasing)
    timestamp: float = 0.0          # capture timestamp (monotonic seconds)
    wall_time: float = 0.0
    source_channel_index: int = -1
    generation: int = 0
    discontinuity: bool = False

    @property
    def bytes(self) -> bytes:
        """PCM16 little-endian byte representation of the samples."""
        return self.samples.tobytes()

    def to_dict(self) -> dict:
        return {
            "sample_rate": self.sample_rate,
            "channels": self.channels,
            "sample_format": "pcm16",
            "frame_count": self.frame_count,
            "sequence": self.sequence,
            "timestamp": self.timestamp,
            "wall_time": self.wall_time,
            "source_channel_index": self.source_channel_index,
            "generation": self.generation,
            "discontinuity": self.discontinuity,
        }


@dataclass(frozen=True)
class SelectionEvent:
    """Emitted whenever the selected listening channel changes."""

    generation: int
    old_channel: Optional[int]      # zero-based index, None = none selected
    new_channel: Optional[int]
    timestamp: float
    wall_time: float
    flushed_packets: int = 0        # consumer packets discarded on the switch

    def to_dict(self) -> dict:
        return {
            "generation": self.generation,
            "old_channel": self.old_channel,
            "new_channel": self.new_channel,
            "timestamp": self.timestamp,
            "wall_time": self.wall_time,
            "flushed_packets": self.flushed_packets,
        }


@dataclass
class TestState:
    """Snapshot of the channel-testing facility."""

    active: bool = False
    channel_index: Optional[int] = None
    started_at: float = 0.0
    monitoring_active: bool = False
    error: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "active": self.active,
            "channel_index": self.channel_index,
            "started_at": self.started_at,
            "monitoring_active": self.monitoring_active,
            "error": self.error,
        }


def monotonic_now() -> float:
    return time.monotonic()


def wall_now() -> float:
    return time.time()
