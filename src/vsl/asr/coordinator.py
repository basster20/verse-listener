"""Coordinate streaming transcript decisions with VSL's retrieval lifecycle.

This is the coordination boundary between streaming recognition and VSL's
existing request identity, dispatch gate and automatic eligibility. It owns no
retrieval logic and no presentation state:

* one logical utterance gets one VSL request id, reused across its revisions;
* every revision still runs through ``WorkspaceState`` so the engine's stale
  generation check and DispatchGate apply;
* only an explicitly eligible row may be presented, and only while that request
  is still current;
* a new utterance supersedes the previous one, and the same verse is not
  re-presented twice inside one utterance.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from ..retrieval.engine import PATH_SPOKEN


@dataclass
class RetrievalActivity:
    utterance_id: str = ""
    revision: int = 0
    query: str = ""
    path: str = "none"
    accepted: bool = False
    presented: bool = False
    presented_reference: str = ""
    reason: str = ""
    request_id: int = 0
    rows: int = 0
    elapsed_ms: float = 0.0
    suppressed: int = 0
    duplicate: bool = False
    source: str = "unknown"
    session_id: str = ""
    original_query: str = ""
    correction_reason: str = ""
    extra: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {
            "utteranceId": self.utterance_id,
            "revision": self.revision,
            "query": self.query,
            "path": self.path,
            "accepted": self.accepted,
            "presented": self.presented,
            "presentedReference": self.presented_reference,
            "reason": self.reason,
            "requestId": self.request_id,
            "rows": self.rows,
            "source": self.source,
            "sessionId": self.session_id,
            "originalQuery": self.original_query,
            "correctionReason": self.correction_reason,
            "elapsedMs": round(self.elapsed_ms, 3),
            "suppressed": self.suppressed,
            "duplicate": self.duplicate,
        }


class StreamingRetrievalCoordinator:
    """One utterance-scoped request per transcript, driven by the trigger policy."""

    def __init__(self, workspace, *, present=None, clock=time.monotonic) -> None:
        self.workspace = workspace
        self.present = present
        self.clock = clock
        self._requests: dict[str, int] = {}
        self._presented: dict[str, str] = {}
        self._seen_revision: dict[str, int] = {}
        self._active_session = ""
        self._active_utterance = ""
        self._activity: RetrievalActivity | None = None

    # ------------------------------------------------------------------ state

    @property
    def activity(self) -> RetrievalActivity | None:
        return self._activity

    def request_id(self, utterance_id: str) -> int:
        return int(self._requests.get(utterance_id) or 0)

    def reset(self) -> None:
        for request in list(self._requests.values()):
            try:
                self.workspace.endRequest(request)
            except Exception:  # noqa: BLE001 - a closed request is harmless
                pass
        try:
            self.workspace.invalidateAutomatic("ASR session reset")
        except AttributeError:
            pass
        self._requests.clear()
        self._presented.clear()
        self._seen_revision.clear()
        self._active_session = ""
        self._active_utterance = ""
        self._activity = None

    def finish(self, utterance_id: str) -> None:
        """Release every per-utterance entry, not just its retrieval request.

        Revisions and presented-row identities are only useful while an
        utterance can still produce another event.  A final event (or a newer
        utterance) ends that lifetime; retaining these dictionaries made a long
        listening session grow by one entry per utterance for its whole run.
        """
        request = self._requests.pop(utterance_id, None)
        if request:
            self.workspace.endRequest(request)
        self._presented.pop(utterance_id, None)
        self._seen_revision.pop(utterance_id, None)

    # ----------------------------------------------------------------- handle

    def handle(self, event, decision) -> dict:
        """Apply one policy decision; returns the recorded activity."""

        utterance = str(getattr(event, "utterance_id", "") or "")
        session = str(getattr(event, "session_id", "") or "")
        revision = int(getattr(event, "revision", 0) or 0)
        source = str(getattr(event, "origin", "") or "unknown")
        if session and self._active_session and session != self._active_session:
            # Events from an older ASR session must never reach this request.
            self.reset()
        if session:
            self._active_session = session

        # A newer utterance takes ownership immediately, before its retrieval
        # completes. The previous row remains readable but can no longer reach
        # the automatic presentation boundary.
        if utterance and utterance != self._active_utterance:
            self._active_utterance = utterance
            try:
                self.workspace.invalidateAutomatic("newer utterance owns the session")
            except AttributeError:
                pass

        # Only one logical utterance may own a request at a time. A new
        # utterance supersedes the previous one even before its own result is
        # ready; the old request stops accepting revisions here.
        for other in [key for key in self._requests if key != utterance]:
            self.finish(other)

        if not decision.run:
            return self._record(RetrievalActivity(
                utterance_id=utterance, revision=revision,
                query=str(getattr(event, "reference_text", "")
                          or getattr(event, "text", "") or ""),
                path=decision.path, reason=decision.reason,
                suppressed=int(getattr(decision, "suppressed", 0) or 0),
                source=source, session_id=session,
                original_query=str(getattr(event, "text", "") or ""),
                correction_reason=str((getattr(event, "correction", {}) or {}).get("reason") or ""),
            )).as_dict()

        if revision and revision < int(self._seen_revision.get(utterance, 0)):
            return self._record(RetrievalActivity(
                utterance_id=utterance, revision=revision, query=decision.query,
                path=decision.path, reason="older transcript revision",
            )).as_dict()
        self._seen_revision[utterance] = max(revision, self._seen_revision.get(utterance, 0))

        started = self.clock()
        request = self._requests.get(utterance)
        if not request:
            request = int(self.workspace.beginRequest())
            self._requests[utterance] = request

        # Everything here came from speech. The automatic ordering runs as the
        # engine's spoken search: at most five candidates and no keyword
        # fallback, which matched ordinary talk to unrelated verses.
        path = PATH_SPOKEN if decision.path == "auto" else decision.path
        try:
            accepted = bool(self.workspace.runRetrievalPath(
                decision.query, path, request_id=request))
        except Exception as exc:  # noqa: BLE001 - surfaced in activity, never hidden
            accepted = False
            reason = f"retrieval error: {exc.__class__.__name__}: {exc}"
        else:
            reason = "" if accepted else str(self.workspace.retrievalReason or "no-match")

        correction = dict(getattr(event, "correction", {}) or {})
        context = dict(getattr(event, "reference_context", {}) or {})
        try:
            self.workspace.noteSource(source, session, utterance)
            self.workspace.noteCorrection(correction)
            self.workspace.noteReferenceContext(context)
        except AttributeError:
            pass

        rows = list(self.workspace.retrievalRows)
        eligible = next((row for row in rows if row.get("autoEligible") is True), None)
        presented = False
        reference = ""
        if (accepted and eligible is not None and decision.allow_presentation
                and self.present is not None
                and self.workspace.isCurrentRequest(request)):
            identity = str(eligible.get("id") or "")
            already = self._presented.get(utterance)
            if identity and identity != already:
                try:
                    presented = bool(self.present(dict(eligible)))
                except Exception:  # noqa: BLE001 - presentation failure is reported
                    presented = False
                if presented:
                    self._presented[utterance] = identity
                    reference = str(eligible.get("reference") or "")

        duplicate = bool(accepted and eligible is not None
                         and str(eligible.get("id") or "") == self._presented.get(utterance))
        activity = RetrievalActivity(
            utterance_id=utterance,
            revision=revision,
            query=decision.query,
            path=decision.path,
            accepted=accepted,
            presented=presented,
            presented_reference=reference,
            reason=reason,
            request_id=request,
            rows=len(rows),
            elapsed_ms=(self.clock() - started) * 1000.0,
            duplicate=duplicate,
            source=source,
            session_id=session,
            original_query=str(getattr(event, "text", "") or ""),
            correction_reason=str(correction.get("reason") or ""),
        )
        if getattr(event, "final", False):
            # The request stops accepting new revisions now. Its accepted result
            # remains current, so the operator can still send it manually.
            self.finish(utterance)
        return self._record(activity).as_dict()

    def _record(self, activity: RetrievalActivity) -> RetrievalActivity:
        self._activity = activity
        return activity
