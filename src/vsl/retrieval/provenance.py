"""The one provenance record schema shared by the alias layers.

Every provenance record — a catalogued book alias or a VSL spoken adaptation —
is a plain ``dict`` with exactly the fields in :data:`PROVENANCE_FIELDS`, built
through :func:`provenance_record` so a misspelt key or an unknown evidence
status fails at construction rather than in an audit.

The schema is deliberately narrow. A record says *what* was recorded, *where*
it came from, *how* the evidence was established, how confident that evidence
is, and whether it is direct. Audit presentation (category, basis, tests) is
computed from the inventory that produced the record, not stored on it.

This module imports nothing from :mod:`vsl.retrieval`, so both
:mod:`vsl.retrieval.book_names` and :mod:`vsl.retrieval.spoken_variants` can use
it without a dependency cycle.
"""

from __future__ import annotations

#: The allowed evidence statuses. An unresolved record is never marked
#: ``Catalogued``, and a VSL addition is never presented as implementation evidence.
EVIDENCE_STATUSES = (
    "Catalogued",
    "Directly observed",
    "Inferred from implementation evidence",
    "VSL-only addition",
    "Unresolved",
)

#: The canonical record fields, in canonical order.
PROVENANCE_FIELDS = (
    "alias",
    "book",
    "semantic_label",
    "source_type",
    "source_location",
    "evidence_method",
    "provenance_confidence",
    "evidence_status",
    "is_direct_evidence",
)


def provenance_record(
    *,
    alias: str,
    book: str,
    semantic_label: str,
    source_type: str,
    source_location: str,
    evidence_method: str,
    provenance_confidence: float,
    evidence_status: str,
    is_direct_evidence: bool,
) -> dict:
    """Build one provenance record in the canonical schema."""

    if evidence_status not in EVIDENCE_STATUSES:
        raise ValueError(
            f"unknown evidence status {evidence_status!r} for alias {alias!r}; "
            f"expected one of {EVIDENCE_STATUSES}"
        )
    return {
        "alias": alias,
        "book": book,
        "semantic_label": semantic_label,
        "source_type": source_type,
        "source_location": source_location,
        "evidence_method": evidence_method,
        "provenance_confidence": provenance_confidence,
        "evidence_status": evidence_status,
        "is_direct_evidence": is_direct_evidence,
    }
