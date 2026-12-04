"""VSL Nemotron streaming ASR.

The runtime, model identity and WebSocket client form VSL's local streaming ASR
path. The adapter, trigger policy and coordinator are the integration boundary;
they do not infer speech or score Scripture.
"""

from .adapter import TranscriptAdapter, TranscriptEvent
from .coordinator import RetrievalActivity, StreamingRetrievalCoordinator
from .policy import RetrievalDecision, RetrievalTriggerPolicy

__all__ = [
    "RetrievalActivity",
    "RetrievalDecision",
    "RetrievalTriggerPolicy",
    "StreamingRetrievalCoordinator",
    "TranscriptAdapter",
    "TranscriptEvent",
]
