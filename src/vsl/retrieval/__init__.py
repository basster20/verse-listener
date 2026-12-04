"""VSL Scripture retrieval.

The four retrieval paths are separate modules:

* :mod:`vsl.retrieval.reference` — direct reference extraction.
* :mod:`vsl.retrieval.shingle`   — 7/12-character window retrieval.
* :mod:`vsl.retrieval.lexical`   — text/BM25 retrieval.
* :mod:`vsl.retrieval.semantic`  — embeddinggemma vector retrieval.

:mod:`vsl.retrieval.engine` coordinates them through
:mod:`vsl.retrieval.dispatch`, and :mod:`vsl.retrieval.mapping` turns canonical
ids into the display records the Scriptures workspace shows. Nothing here
imports Qt or touches presentation state; the application layer owns that.
"""

from .corpus import Corpus, VerseRecord, corpus, available_translations
from .dispatch import (
    EVENT_FAST_PATH,
    EVENT_SEMANTIC,
    EVENT_SHINGLE,
    SOURCE_FAST_PATH,
    SOURCE_SEMANTIC,
    SOURCE_SHINGLE,
    DispatchGate,
    EmitDeduplicator,
    path_for_source,
)
from .engine import RetrievalEngine, engine
from .mapping import (
    canonical_id,
    display_reference,
    entry_key,
    map_candidates,
    merge_consecutive,
    verse_row,
)
from .reference import Reference, parse_reference, resolve_reference

__all__ = [
    "Corpus",
    "VerseRecord",
    "corpus",
    "available_translations",
    "EVENT_FAST_PATH",
    "EVENT_SEMANTIC",
    "EVENT_SHINGLE",
    "SOURCE_FAST_PATH",
    "SOURCE_SEMANTIC",
    "SOURCE_SHINGLE",
    "DispatchGate",
    "EmitDeduplicator",
    "path_for_source",
    "RetrievalEngine",
    "engine",
    "canonical_id",
    "display_reference",
    "entry_key",
    "map_candidates",
    "merge_consecutive",
    "verse_row",
    "Reference",
    "parse_reference",
    "resolve_reference",
]
