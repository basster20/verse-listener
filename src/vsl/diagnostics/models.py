"""Shared vocabulary for the N-1.12.5 diagnostic system.

The diagnostics package is observational.  It does not own application state,
does not replace any production service and never changes a presentation
decision.  These names are intentionally plain constants/dicts so an event can
be recorded with one dictionary allocation and no formatting work.
"""

from __future__ import annotations

from dataclasses import dataclass, field


EVENT_AUDIO_ACTIVITY = "audio_activity_detected"
EVENT_ASR_PARTIAL = "asr_partial_received"
EVENT_STABLE_PREFIX = "stable_prefix_updated"
EVENT_FOLLOW_SUBMITTED = "follow_request_submitted"
EVENT_FOLLOW_QUEUED = "follow_request_queued"
EVENT_ALIGNMENT_STARTED = "follow_alignment_started"
EVENT_ALIGNMENT_COMPLETED = "follow_alignment_completed"
EVENT_RESULT_DELIVERED = "follow_result_delivered"
EVENT_RESULT_ACCEPTED = "follow_result_accepted"
EVENT_RESULT_REJECTED = "follow_result_rejected"
EVENT_CURSOR_ADVANCED = "follow_cursor_advanced"
EVENT_PRESENTATION_STARTED = "presentation_update_started"
EVENT_PRESENTATION_COMPLETED = "presentation_update_completed"
EVENT_RENDERER_FRAME = "renderer_frame_submitted"
EVENT_NDI_FRAME = "ndi_frame_submitted"
EVENT_NDI_STATUS = "ndi_sender_status_changed"
EVENT_HDMI_FRAME = "hdmi_frame_submitted"
EVENT_FINAL = "final_transcript_received"
EVENT_DUPLICATE_BLOCKED = "duplicate_transition_blocked"
EVENT_STALE_BLOCKED = "stale_result_blocked"
EVENT_CANCELLED = "transition_cancelled"
EVENT_TRANSLATION_APPLIED = "translation_applied"
EVENT_TRANSLATION_SELECTION = "translation_selection"

# Startup and recognition boundaries.  These are deliberately lifecycle
# milestones rather than a second state machine: each one marks the first time
# an existing production callback ran for the current Listen session.
EVENT_LISTEN_REQUESTED = "listen_requested"
EVENT_AUDIO_DEVICE_SELECTED = "audio_device_selected"
EVENT_AUDIO_STREAM_OPEN_REQUESTED = "audio_stream_open_requested"
EVENT_AUDIO_STREAM_OPENED = "audio_stream_opened"
EVENT_AUDIO_STREAM_REOPENED = "audio_stream_reopened"
EVENT_AUDIO_STREAM_ERROR = "audio_stream_error"
EVENT_AUDIO_FIRST_CALLBACK = "audio_first_callback"
EVENT_AUDIO_FIRST_NONEMPTY = "audio_first_nonempty"
EVENT_AUDIO_FIRST_PROCESSED = "audio_first_processed"
EVENT_ASR_BACKEND_READY = "asr_backend_ready"
EVENT_VAD_FIRST_EVENT = "vad_first_event"
EVENT_ASR_FIRST_INPUT = "asr_first_input"
EVENT_ASR_FIRST_EVENT = "asr_first_event"
EVENT_ASR_FIRST_PARTIAL = "asr_first_partial"
EVENT_ASR_FIRST_STABLE = "asr_first_stable"
EVENT_ASR_FIRST_FINAL = "asr_first_final"
EVENT_LISTEN_START_ACCEPTED = "listen_start_accepted"
EVENT_ASR_STATE_CHANGED = "asr_state_changed"
EVENT_AUDIO_FIRST_SPEECH = "audio_first_speech"
EVENT_LISTEN_FAILED = "listen_failed"
EVENT_REFERENCE_PARSE = "reference_parse_decision"
EVENT_BOOK_ONLY = "book_only_detected"
EVENT_REFERENCE_ANCHOR_CREATED = "reference_anchor_created"
EVENT_REFERENCE_ANCHOR_UPDATED = "reference_anchor_updated"
EVENT_REFERENCE_CONTINUATION = "reference_continuation_received"
EVENT_REFERENCE_CONTEXT_MATCHED = "reference_context_matched"
EVENT_REFERENCE_CONTEXT_EXPIRED = "reference_context_expired"
EVENT_REFERENCE_CONTEXT_REPLACED = "reference_context_replaced"
EVENT_REFERENCE_CONTEXT_INVALIDATED = "reference_context_invalidated"
EVENT_REFERENCE_ACCUMULATION_COMPLETED = "reference_accumulation_completed"
EVENT_REFERENCE_ACCUMULATION_REJECTED = "reference_accumulation_rejected"
EVENT_REFERENCE_NAVIGATION_REQUESTED = "reference_navigation_requested"
EVENT_REFERENCE_NAVIGATION_ACCEPTED = "reference_navigation_accepted"
EVENT_REFERENCE_NAVIGATION_REJECTED = "reference_navigation_rejected"
EVENT_MANUAL_NAVIGATION = "manual_navigation"
EVENT_TRANSLATION_PARSE = "translation_parse_decision"
EVENT_NAVIGATION_RESULT = "navigation_command_result"
EVENT_TRANSLATION_RESULT = "translation_selection_result"
EVENT_NDI_ENQUEUED = "ndi_frame_enqueued"
EVENT_NDI_ACCEPTED = "ndi_frame_accepted"

EVENT_NAMES = (
    EVENT_AUDIO_ACTIVITY,
    EVENT_ASR_PARTIAL,
    EVENT_STABLE_PREFIX,
    EVENT_FOLLOW_SUBMITTED,
    EVENT_FOLLOW_QUEUED,
    EVENT_ALIGNMENT_STARTED,
    EVENT_ALIGNMENT_COMPLETED,
    EVENT_RESULT_DELIVERED,
    EVENT_RESULT_ACCEPTED,
    EVENT_RESULT_REJECTED,
    EVENT_CURSOR_ADVANCED,
    EVENT_PRESENTATION_STARTED,
    EVENT_PRESENTATION_COMPLETED,
    EVENT_RENDERER_FRAME,
    EVENT_NDI_FRAME,
    EVENT_NDI_STATUS,
    EVENT_HDMI_FRAME,
    EVENT_FINAL,
    EVENT_DUPLICATE_BLOCKED,
    EVENT_STALE_BLOCKED,
    EVENT_CANCELLED,
    EVENT_TRANSLATION_APPLIED,
    EVENT_TRANSLATION_SELECTION,
    EVENT_LISTEN_REQUESTED,
    EVENT_AUDIO_DEVICE_SELECTED,
    EVENT_AUDIO_STREAM_OPEN_REQUESTED,
    EVENT_AUDIO_STREAM_OPENED,
    EVENT_AUDIO_STREAM_REOPENED,
    EVENT_AUDIO_STREAM_ERROR,
    EVENT_AUDIO_FIRST_CALLBACK,
    EVENT_AUDIO_FIRST_NONEMPTY,
    EVENT_AUDIO_FIRST_PROCESSED,
    EVENT_ASR_BACKEND_READY,
    EVENT_VAD_FIRST_EVENT,
    EVENT_ASR_FIRST_INPUT,
    EVENT_ASR_FIRST_EVENT,
    EVENT_ASR_FIRST_PARTIAL,
    EVENT_ASR_FIRST_STABLE,
    EVENT_ASR_FIRST_FINAL,
    EVENT_LISTEN_START_ACCEPTED,
    EVENT_ASR_STATE_CHANGED,
    EVENT_AUDIO_FIRST_SPEECH,
    EVENT_LISTEN_FAILED,
    EVENT_REFERENCE_PARSE,
    EVENT_BOOK_ONLY,
    EVENT_REFERENCE_ANCHOR_CREATED,
    EVENT_REFERENCE_ANCHOR_UPDATED,
    EVENT_REFERENCE_CONTINUATION,
    EVENT_REFERENCE_CONTEXT_MATCHED,
    EVENT_REFERENCE_CONTEXT_EXPIRED,
    EVENT_REFERENCE_CONTEXT_REPLACED,
    EVENT_REFERENCE_CONTEXT_INVALIDATED,
    EVENT_REFERENCE_ACCUMULATION_COMPLETED,
    EVENT_REFERENCE_ACCUMULATION_REJECTED,
    EVENT_REFERENCE_NAVIGATION_REQUESTED,
    EVENT_REFERENCE_NAVIGATION_ACCEPTED,
    EVENT_REFERENCE_NAVIGATION_REJECTED,
    EVENT_MANUAL_NAVIGATION,
    EVENT_TRANSLATION_PARSE,
    EVENT_NAVIGATION_RESULT,
    EVENT_TRANSLATION_RESULT,
    EVENT_NDI_ENQUEUED,
    EVENT_NDI_ACCEPTED,
)

#: Transition outcomes used by the accuracy evaluator.  A rejected unstable
#: candidate is not automatically an error; only an incorrect accepted
#: transition is.
CORRECT_TRANSITION = "CORRECT_TRANSITION"
MISSED_TRANSITION = "MISSED_TRANSITION"
INCORRECT_TRANSITION = "INCORRECT_TRANSITION"
DUPLICATE_TRANSITION = "DUPLICATE_TRANSITION"
STALE_RESULT_ACCEPTED = "STALE_RESULT_ACCEPTED"
STALE_RESULT_REJECTED = "STALE_RESULT_REJECTED"
FALSE_POSITIVE = "FALSE_POSITIVE"
FALSE_NEGATIVE = "FALSE_NEGATIVE"
DELAYED_TRANSITION = "DELAYED_TRANSITION"
CANCELLED_TRANSITION = "CANCELLED_TRANSITION"

CLASSIFICATIONS = (
    CORRECT_TRANSITION,
    MISSED_TRANSITION,
    INCORRECT_TRANSITION,
    DUPLICATE_TRANSITION,
    STALE_RESULT_ACCEPTED,
    STALE_RESULT_REJECTED,
    FALSE_POSITIVE,
    FALSE_NEGATIVE,
    DELAYED_TRANSITION,
    CANCELLED_TRANSITION,
)

MODES = ("stable_partial", "final", "manual", "natural_reference",
         "translation_reference")

#: Engineering targets from the milestone.  These are evaluation criteria, not
#: assumptions about the architecture.
TARGETS = {
    "stable_to_visible": {"p95_ms": 50.0},
    "speech_to_visible": {"p95_ms": 1500.0},
    "incorrect_transitions": 0,
    "duplicate_transitions": 0,
    "stale_accepted": 0,
    "follow_state_lost_after_translation": 0,
}


@dataclass
class TransitionRecord:
    """One observed Follow/navigation transition for accuracy evaluation."""

    expected: str = ""
    current: str = ""
    proposed: str = ""
    accepted: str = ""
    actual: str = ""
    correct: bool | None = None
    late: bool = False
    missed: bool = False
    duplicated: bool = False
    incorrectly_advanced: bool = False
    stale: bool = False
    cancelled: bool = False
    mode: str = ""
    correlation_id: str = ""
    latency_ms: float | None = None
    reason: str = ""
    evidence: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {
            "expected": self.expected,
            "current": self.current,
            "proposed": self.proposed,
            "accepted": self.accepted,
            "actual": self.actual,
            "correct": self.correct,
            "late": self.late,
            "missed": self.missed,
            "duplicated": self.duplicated,
            "incorrectlyAdvanced": self.incorrectly_advanced,
            "stale": self.stale,
            "cancelled": self.cancelled,
            "mode": self.mode,
            "correlationId": self.correlation_id,
            "latencyMs": self.latency_ms,
            "reason": self.reason,
            "evidence": dict(self.evidence),
        }
