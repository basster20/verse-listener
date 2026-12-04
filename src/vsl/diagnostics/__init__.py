"""N-1.12.5 end-to-end latency, accuracy and broadcast diagnostics.

The package is observational and disabled until an operator starts a session.
It has no dependency on a second audio pipeline, ASR runtime, resolver, Follow
controller, renderer or output sender.
"""

from .models import (
    CLASSIFICATIONS,
    EVENT_NAMES,
    TARGETS,
    TransitionRecord,
)
from .recorder import BackgroundReportWriter, DiagnosticSession, DiagnosticsService
from .trace import LatencyTrace

__all__ = [
    "BackgroundReportWriter",
    "CLASSIFICATIONS",
    "DiagnosticSession",
    "DiagnosticsService",
    "EVENT_NAMES",
    "LatencyTrace",
    "TARGETS",
    "TransitionRecord",
]
