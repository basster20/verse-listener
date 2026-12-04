"""Independent, serializable configuration for the audio-channel component.

The configuration is deliberately decoupled from any host persistence system:
it is a plain dataclass with JSON serialization helpers.  A future host (VSL)
can store the dictionary in its own settings system and pass it back later.

Device persistence uses the *device fingerprint* (name + host API + channel
count) in addition to the numeric index, because PortAudio indices change
across reboots and reconnections.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field, fields
from typing import Any, Dict, Optional

from .exceptions import ConfigurationError

#: Sample formats accepted for capture.  float32 is the recommended default.
CAPTURE_DTYPES = ("float32", "int16", "int32")

#: Output formats currently supported by the converter.
OUTPUT_DTYPES = ("int16",)

_COMMON_RATES = (8000, 11025, 16000, 22050, 24000, 32000, 44100, 48000, 88200, 96000)


@dataclass
class ChannelRouterConfig:
    """Complete configuration for :class:`AudioChannelService`."""

    # --- input device -----------------------------------------------------
    input_device_index: Optional[int] = None
    input_device_name: Optional[str] = None
    input_hostapi: Optional[str] = None

    # --- capture ----------------------------------------------------------
    selected_channel: Optional[int] = None   # zero-based index
    capture_sample_rate: Optional[int] = None  # None = device default
    capture_dtype: str = "float32"
    capture_blocksize: int = 1024            # frames per callback block
    capture_queue_blocks: int = 32           # bounded capture queue size

    # --- output / ASR interface -------------------------------------------
    output_sample_rate: int = 16000
    output_dtype: str = "int16"

    # --- channel labels (zero-based index -> operator label) --------------
    channel_labels: Dict[int, str] = field(default_factory=dict)

    # --- monitoring ---------------------------------------------------------
    monitoring_enabled: bool = False         # monitoring off by default
    monitoring_output_device: Optional[int] = None
    monitoring_buffer_seconds: float = 2.0

    # --- signal-analysis thresholds -----------------------------------------
    activity_threshold_db: float = -40.0
    silence_threshold_db: float = -55.0
    activity_hold_s: float = 0.5
    silence_duration_s: float = 3.0
    clip_threshold: float = 0.995
    analyzer_smoothing: float = 0.5          # EMA alpha (1.0 = no smoothing)

    # --- consumer queues ----------------------------------------------------
    consumer_queue_size: int = 64
    consumer_drop_oldest: bool = True

    # --- resilience ----------------------------------------------------------
    auto_reconnect: bool = True
    reconnect_max_attempts: int = 5
    stall_timeout_s: float = 2.5
    max_callback_errors: int = 8

    # ------------------------------------------------------------------
    def validate(self) -> None:
        """Validate all fields, raising :class:`ConfigurationError`."""
        if self.capture_dtype not in CAPTURE_DTYPES:
            raise ConfigurationError(
                f"capture_dtype must be one of {CAPTURE_DTYPES}, got {self.capture_dtype!r}"
            )
        if self.output_dtype not in OUTPUT_DTYPES:
            raise ConfigurationError(
                f"output_dtype must be one of {OUTPUT_DTYPES}, got {self.output_dtype!r}"
            )
        if self.capture_blocksize < 0:
            raise ConfigurationError("capture_blocksize must be >= 0 (0 = device default)")
        if self.capture_queue_blocks < 1:
            raise ConfigurationError("capture_queue_blocks must be >= 1")
        if self.output_sample_rate <= 0:
            raise ConfigurationError("output_sample_rate must be positive")
        if self.capture_sample_rate is not None and self.capture_sample_rate <= 0:
            raise ConfigurationError("capture_sample_rate must be positive when set")
        if self.selected_channel is not None and self.selected_channel < 0:
            raise ConfigurationError("selected_channel must be a zero-based index >= 0")
        if not 0.0 < self.analyzer_smoothing <= 1.0:
            raise ConfigurationError("analyzer_smoothing must be in (0, 1]")
        if self.silence_threshold_db > self.activity_threshold_db:
            raise ConfigurationError(
                "silence_threshold_db must be below activity_threshold_db"
            )
        if self.activity_hold_s < 0 or self.silence_duration_s < 0:
            raise ConfigurationError("hold/duration values must be >= 0")
        if not 0.0 < self.clip_threshold <= 1.0:
            raise ConfigurationError("clip_threshold must be in (0, 1]")
        if self.monitoring_buffer_seconds <= 0:
            raise ConfigurationError("monitoring_buffer_seconds must be positive")
        if self.consumer_queue_size < 1:
            raise ConfigurationError("consumer_queue_size must be >= 1")
        if self.reconnect_max_attempts < 0:
            raise ConfigurationError("reconnect_max_attempts must be >= 0")
        if self.stall_timeout_s <= 0:
            raise ConfigurationError("stall_timeout_s must be positive")
        if self.max_callback_errors < 1:
            raise ConfigurationError("max_callback_errors must be >= 1")
        for idx, label in self.channel_labels.items():
            if not isinstance(idx, int) or idx < 0:
                raise ConfigurationError(
                    f"channel_labels keys must be zero-based integer indices, got {idx!r}"
                )
            if not isinstance(label, str):
                raise ConfigurationError("channel_labels values must be strings")

    # ------------------------------------------------------------------
    def to_dict(self) -> Dict[str, Any]:
        """Serialize to a JSON-compatible dictionary (round-trip safe)."""
        d = {}
        for f in fields(self):
            value = getattr(self, f.name)
            if f.name == "channel_labels":
                d[f.name] = {str(k): v for k, v in value.items()}
            else:
                d[f.name] = value
        return d

    @classmethod
    def from_dict(cls, data: Optional[Dict[str, Any]]) -> "ChannelRouterConfig":
        """Build a config from a dictionary; unknown keys are ignored for
        forward compatibility, known keys are validated."""
        cfg = cls()
        if not data:
            return cfg
        valid = {f.name for f in fields(cls)}
        for key, value in data.items():
            if key == "channel_labels" and isinstance(value, dict):
                cfg.channel_labels = {
                    int(k): str(v) for k, v in value.items()
                }
            elif key in valid:
                setattr(cfg, key, value)
        cfg.validate()
        return cfg

    # ------------------------------------------------------------------
    def save_json(self, path: str) -> None:
        """Write the configuration to a JSON file (atomic replace)."""
        self.validate()
        tmp = f"{path}.tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(self.to_dict(), fh, indent=2, sort_keys=True)
        os.replace(tmp, path)

    @classmethod
    def load_json(cls, path: str) -> "ChannelRouterConfig":
        """Load and validate a configuration from a JSON file."""
        try:
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except json.JSONDecodeError as exc:
            raise ConfigurationError(f"invalid JSON in {path}: {exc}") from exc
        return cls.from_dict(data)

    def copy(self) -> "ChannelRouterConfig":
        return ChannelRouterConfig.from_dict(self.to_dict())

    @staticmethod
    def common_sample_rates() -> tuple:
        """Rates probed when determining device support (best effort)."""
        return _COMMON_RATES
