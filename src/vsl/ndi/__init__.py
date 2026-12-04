"""NDI broadcast output.

The native app keeps one authoritative presentation state and one rendering of
it per output surface. NDI consumes exactly that: a :class:`FrameSource` hands
over the program surface as it is displayed, and :class:`NdiSender` publishes it
on a worker thread. Nothing here owns a second verse, theme or renderer.
"""

from __future__ import annotations

from .frame import Frame, image_to_frame
from .sender import (
    DEFAULT_SOURCE_NAME,
    MAX_SOURCE_NAME,
    NdiBackend,
    NdiSender,
    RuntimeNdiBackend,
    SenderStats,
    probe_availability,
    sanitize_source_name,
)
from .service import NdiOutput
from .source import FrameSource, NullFrameSource, WindowFrameSource

__all__ = [
    "DEFAULT_SOURCE_NAME",
    "Frame",
    "FrameSource",
    "MAX_SOURCE_NAME",
    "NdiBackend",
    "NdiOutput",
    "NdiSender",
    "NullFrameSource",
    "RuntimeNdiBackend",
    "SenderStats",
    "WindowFrameSource",
    "image_to_frame",
    "probe_availability",
    "sanitize_source_name",
]
