"""Book-phrase rewrites shared by retrieval and provenance.

This module sits at the bottom of the retrieval dependency graph: it imports
nothing from :mod:`vsl.retrieval`. Both :mod:`vsl.retrieval.reference` (which
applies the phrase rewrites while parsing a query) and
:mod:`vsl.retrieval.book_names` (which cites them in the provenance audit) read
the same immutable tuple from here, so there is no circular import and no
manually maintained second copy.

``BOOK_REPLACEMENTS`` is the authoritative phrase table. Do not regenerate,
reorder or extend it when adding aliases elsewhere.
"""

from __future__ import annotations

#: VSL book replacements, in catalogue order.
BOOK_REPLACEMENTS: tuple[tuple[str, str], ...] = (
    (r"\bthe\s+gospel\s+of\s+john\b", "John"),
    (r"\bgospel\s+of\s+john\b", "John"),
    (r"\bthe\s+gospel\s+of\s+mark\b", "Mark"),
    (r"\bgospel\s+of\s+mark\b", "Mark"),
    (r"\bthe\s+gospel\s+of\s+luke\b", "Luke"),
    (r"\bgospel\s+of\s+luke\b", "Luke"),
    (r"\bthe\s+gospel\s+of\s+matthew\b", "Matthew"),
    (r"\bgospel\s+of\s+matthew\b", "Matthew"),
    (r"\bbook\s+of\s+psalms?\b", "Psalm"),
    (r"\bapocalypse\b", "Revelation"),
    (r"\bcanticles\b", "Song of Solomon"),
    (r"\b(?:the\s+)?letter\s+to\s+the\s+corinthians\b", "1 Corinthians"),
    (r"\bfirst\s+letter\s+to\s+the\s+corinthians\b", "1 Corinthians"),
    (r"\bsecond\s+letter\s+to\s+the\s+corinthians\b", "2 Corinthians"),
    (r"\bepistle\s+to\s+the\s+romans\b", "Romans"),
    (r"\bepistle\s+to\s+the\s+ephesians\b", "Ephesians"),
)
