"""Bounded caches for translation-scoped retrieval resources.

A parsed corpus, its BM25 index and its shingle index are each tens of
megabytes.  Keeping every edition an operator has ever used resident made a
long multilingual session grow without a useful bound.  These caches now keep
the pinned default edition plus the most recently used editions; evicted
resources are rebuilt from the bundled/imported corpus on the next use.

Only the resource objects are evicted.  Nothing here changes a verse, ranking,
threshold or result: a rebuilt index is byte-for-byte the index the first load
would have produced.
"""

from __future__ import annotations

from collections import OrderedDict
from typing import TypeVar

#: KJV is the default edition and is never evicted.
PINNED = ("kjv",)

#: Default edition plus two recently used editions.  Switching between those
#: stays instant; a fourth edition is rebuilt on demand.
MAX_TRANSLATION_CACHES = 3

T = TypeVar("T")


def cached(cache: OrderedDict[str, T], key: str) -> T | None:
    """Read one entry and mark it most recently used."""

    value = cache.get(key)
    if value is not None:
        cache.move_to_end(key)
    return value


def remember(cache: OrderedDict[str, T], key: str, value: T,
             limit: int = MAX_TRANSLATION_CACHES) -> None:
    """Insert an entry, evicting the least recently used unpinned edition."""

    cache[key] = value
    cache.move_to_end(key)
    while len(cache) > max(1, int(limit)):
        victim = next((name for name in cache if name not in PINNED), None)
        if victim is None:
            return
        cache.pop(victim, None)
