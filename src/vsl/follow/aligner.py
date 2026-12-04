"""Constrained chapter reference model and candidate scoring.

The chapter is tokenized once per generation.  Matching uses local sequence
alignment over verse windows, not a bag-of-words similarity: word order,
missing words and transcript chunk boundaries all affect the score.  Displayed
Scripture text is never normalized or rewritten.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from difflib import SequenceMatcher

from ..retrieval.corpus import corpus

_TOKEN = re.compile(r"[^\W_]+", re.UNICODE)
_APOSTROPHES = str.maketrans({"\u2018": "'", "\u2019": "'", "\u02bc": "'"})


def normalize_tokens(text: str) -> tuple[str, ...]:
    """Normalize only for comparison, preserving meaningful Unicode letters.

    NFC composition keeps Yoruba/Igbo diacritics intact; no accent stripping is
    performed.  Punctuation, quotes and case differences are ignored.
    """

    value = unicodedata.normalize("NFC", str(text or "")).casefold()
    value = value.translate(_APOSTROPHES)
    value = re.sub(r"[^\w'’]+", " ", value, flags=re.UNICODE)
    return tuple(token for token in _TOKEN.findall(value) if token)


_SHORT_PAIR_STOPWORDS = frozenset({
    "the", "and", "of", "to", "in", "that", "he", "she", "it", "they",
    "them", "for", "but", "with", "from", "unto", "shall", "was", "were",
    "is", "are", "be", "his", "her", "him", "you", "your", "we", "all",
    "not", "as", "at", "by", "on", "so", "then", "than", "this", "these",
    "those", "said", "saith", "say", "saying", "lord", "god",
})


@dataclass(frozen=True)
class VerseSpan:
    verse: int
    start: int
    end: int
    tokens: tuple[str, ...]

    @property
    def length(self) -> int:
        return self.end - self.start


@dataclass(frozen=True)
class ChapterModel:
    book: str
    chapter: int
    translation: str
    verses: tuple[VerseSpan, ...]
    tokens: tuple[str, ...]
    anchors: dict[int, frozenset[tuple[str, ...]]]

    def verse_at(self, offset: int) -> int | None:
        for span in self.verses:
            if span.start <= offset < span.end:
                return span.verse
        return self.verses[-1].verse if self.verses else None

    def verse(self, number: int) -> VerseSpan | None:
        return next((span for span in self.verses if span.verse == int(number)), None)

    @property
    def last_verse(self) -> int:
        return self.verses[-1].verse if self.verses else 0


@dataclass(frozen=True)
class MatchCandidate:
    verse: int
    score: float
    matched: int
    longest: int
    exact_anchor: bool
    first_verse: int
    last_verse: int
    span_count: int

    def as_dict(self) -> dict:
        return {
            "verse": self.verse,
            "score": round(self.score, 4),
            "matched": self.matched,
            "longest": self.longest,
            "exactAnchor": self.exact_anchor,
            "firstVerse": self.first_verse,
            "lastVerse": self.last_verse,
            "span": self.span_count,
        }


def build_chapter_model(book: str, chapter: int, translation: str) -> ChapterModel:
    store = corpus(translation)
    records = store.verses_in(book, int(chapter))
    if not records:
        raise LookupError(f"{book} {chapter} is not present in {translation}")

    tokens: list[str] = []
    spans: list[VerseSpan] = []
    verse_tokens: dict[int, tuple[str, ...]] = {}
    for record in records:
        normalized = normalize_tokens(record.text)
        start = len(tokens)
        tokens.extend(normalized)
        spans.append(VerseSpan(record.verse, start, len(tokens), normalized))
        verse_tokens[record.verse] = normalized

    # A 4-gram (or 3-gram for a very short verse) that occurs in only one
    # verse is genuine anchor evidence.  Generic repeated phrases never become
    # an anchor merely because they are at the start of a verse.
    counts: Counter[tuple[str, ...]] = Counter()
    grams_by_verse: dict[int, set[tuple[str, ...]]] = {}
    for number, words in verse_tokens.items():
        grams: set[tuple[str, ...]] = set()
        for size in (4, 3):
            if len(words) >= size:
                grams.update(tuple(words[index:index + size])
                             for index in range(len(words) - size + 1))
        grams_by_verse[number] = grams
        counts.update(grams)
    anchors = {
        number: frozenset(gram for gram in grams if counts[gram] == 1)
        for number, grams in grams_by_verse.items()
    }
    return ChapterModel(
        book=str(book),
        chapter=int(chapter),
        translation=str(translation),
        verses=tuple(spans),
        tokens=tuple(tokens),
        anchors=anchors,
    )


class ChapterAligner:
    """Score transcript text against every local verse window in one chapter."""

    def __init__(self, model: ChapterModel) -> None:
        self.model = model
        self._verse_position = {span.verse: index
                                for index, span in enumerate(model.verses)}

    def _window_candidates(self, spoken: tuple[str, ...],
                           near: int | None = None) -> list[MatchCandidate]:
        model = self.model
        if len(spoken) < 2 or not model.verses:
            return []
        if len(spoken) == 2:
            # A two-word phrase can identify a verse ("Jesus wept"), but only
            # when both words are content words and that ordered pair occurs in
            # exactly one verse of this chapter. Generic pairs such as "and
            # the" are not evidence.
            if any(word in _SHORT_PAIR_STOPWORDS for word in spoken):
                return []
            hits = [span for span in model.verses
                    if any(span.tokens[index:index + 2] == spoken
                           for index in range(max(0, len(span.tokens) - 1)))]
            if len(hits) != 1:
                return []
            span = hits[0]
            return [MatchCandidate(
                verse=span.verse, score=0.78, matched=2, longest=2,
                exact_anchor=True, first_verse=span.verse,
                last_verse=span.verse, span_count=1,
            )]
        spoken_grams: set[tuple[str, ...]] = set()
        for size in (4, 3):
            if len(spoken) >= size:
                spoken_grams.update(tuple(spoken[index:index + size])
                                    for index in range(len(spoken) - size + 1))
        results: dict[int, MatchCandidate] = {}
        verses = model.verses
        # Normal sequential reading is answered from a tiny neighborhood first.
        # The whole chapter is still scanned whenever that evidence is not
        # decisive, which keeps arbitrary-start discovery and large jumps.
        positions = range(len(verses))
        if near in self._verse_position:
            center = self._verse_position[near]
            positions = range(max(0, center - 2),
                              min(len(verses), center + 3))
        local_result = False
        for first_index in positions:
            for count in range(1, min(4, len(verses) - first_index) + 1):
                span = verses[first_index:first_index + count]
                start = span[0].start
                end = span[-1].end
                target = model.tokens[start:end]
                if len(target) < 3:
                    continue
                matcher = SequenceMatcher(None, spoken, target, autojunk=False)
                blocks = [block for block in matcher.get_matching_blocks()
                          if block.size]
                matched = sum(block.size for block in blocks)
                if matched < 3:
                    continue
                longest = max(block.size for block in blocks)
                if longest < 2:
                    continue
                ratio = matcher.ratio()
                spoken_coverage = matched / len(spoken)
                target_coverage = matched / len(target)
                anchor = any(gram in spoken_grams
                             for verse in span
                             for gram in model.anchors.get(verse.verse, ()))
                score = (0.44 * ratio
                         + 0.24 * spoken_coverage
                         + 0.14 * target_coverage
                         + 0.12 * (longest / max(1, min(len(spoken), len(target))))
                         + (0.06 if anchor else 0.0))
                score = min(1.0, score)
                last_block = blocks[-1]
                last_offset = start + last_block.b + last_block.size - 1
                candidate_verse = model.verse_at(last_offset)
                if candidate_verse is None:
                    continue
                current = results.get(candidate_verse)
                candidate = MatchCandidate(
                    verse=candidate_verse,
                    score=score,
                    matched=matched,
                    longest=longest,
                    exact_anchor=anchor,
                    first_verse=span[0].verse,
                    last_verse=span[-1].verse,
                    span_count=count,
                )
                if current is None or candidate.score > current.score:
                    results[candidate_verse] = candidate
        ordered = sorted(results.values(), key=lambda item: (-item.score, item.verse))
        if (near is not None
                and positions != range(len(verses))
                and ordered
                and ordered[0].score >= 0.82
                and ordered[0].exact_anchor):
            local_result = True
        if local_result or near is None or positions == range(len(verses)):
            return ordered
        # Local scoring was inconclusive: this is a skip, backward move,
        # initial-position discovery or uncertain transcript.  Use the complete
        # chapter before the stabilizer is allowed to decide.
        return self._window_candidates(spoken)

    def candidates(self, text: str, near: int | None = None) -> list[MatchCandidate]:
        return self._window_candidates(normalize_tokens(text), near)

    def best(self, text: str) -> MatchCandidate | None:
        candidates = self.candidates(text)
        return candidates[0] if candidates else None
