# N-1.15.1 — Bible Reference Parsing Audit

**Scope:** transcript text -> reference normalisation, alias resolution,
chapter/verse extraction, corpus validation, and progressive reference context.
Translation switching, manual navigation precedence, Follow isolation and all
66 books remain the existing contracts.

## 1. Resolver architecture

```
text
  -> normalise_reference_text()
       voice prefixes, catalogue phrase rewrites, number words,
       chapter/verse/colon forms, punctuation repair, joined forms
  -> one of seven lazily compiled regex patterns
  -> _extract() -> (book text, chapter, verse, end verse, raw, normalised)
  -> _from_match_attempt()
       Samuel/Psalms classifier, exact alias table, declared Nigerian variants,
       catalogued fuzzy scorer, corpus book mapping
  -> classify_reference()
       _validate_parsed_reference(): corpus chapter/verse bounds
  -> ReferenceAttempt(status, reason, Reference)
```

Progressive speech is handled by `reference_context.py`: a book-only or
chapter-only final may establish an anchor, and a following final may complete
it. Follow is a separate reading-alignment path and was not touched. Manual
navigation still owns its generation boundary.

## 2. What was already efficient

- The seven regular expressions are compiled lazily once and reused under a
  lock; no compile occurs per query after warm-up.
- The alias tables and localised extensions are loaded once.
- `_english_book` has a bounded 256-entry LRU for exact aliases.
- Declared spoken variants are checked before the fuzzy scorer.
- The parser stops at the first successful anchored form and only runs the
  direct-reference scan when the anchored forms do not match.
- Ambiguous references are rejected rather than guessed; no false-positive
  shortcut was added.

## 3. Bottlenecks found

### 3.1 Repeated extraction of identical text (implemented)

`classify_reference` is called by the trigger policy, navigation parsing, the
engine’s initial dispatch, and the engine’s reference path. Identical transcript
text can therefore be normalised and matched several times.

- Change: bounded `lru_cache(maxsize=256)` around the pure extraction body,
  keyed by exact text and language. The public `_extract` wrapper converts to
  `str` first, so the cache cannot be fed an unhashable caller object.
- The cache stores only the small parsed tuple. It never caches corpus
  validation and never caches a resolved `VerseRecord`.
- Measured `classify_reference("John 3:16")` median: **0.2137 -> 0.1123 ms**
  (-47.4%) in the same-process uncached-vs-cached comparison.
- Peak temporary allocation: **10,478 -> 10,223 bytes** (-2.4%).
- Cache size after the test: one entry; maximum 256.

### 3.2 Repeated full-book scans in corpus lookup (implemented)

The profile showed `Corpus.chapters()` and `Corpus.verses_in()` scanning the
whole book on every reference validation and lookup.

- Change: lazy per-corpus indexes:
  - `_chapter_records[(book, chapter)]` stores a tuple of references to the
    existing immutable `VerseRecord` objects;
  - `_book_chapters[book]` stores the sorted chapter tuple.
- `verses_in`/`chapters` return a fresh list of the cached entries, preserving
  the public list contract and preventing callers from mutating the cache.
- No verse record or text is duplicated. Memory grows only for chapters/books
  actually queried, capped by the corpus (1,189 chapters, 66 books).
- Repeat lookup medians:
  - `verses_in("John", 3)`: **0.0345 -> 0.0028 ms** (12.3x);
  - `chapters("John")`: **0.0235 -> 0.0027 ms** (8.7x).
- Same-process direct-reference engine, uncached parse + uncached corpus scans
  versus warm cache: **0.777 -> 0.147 ms** median (5.3x). Candidate rows and
  scores were identical.

The engine still performs its established two classification calls (initial
dispatch and reference path); the extraction cache makes the second one cheap.
No ranking, threshold, candidate ordering or verse validation was changed.

## 4. Accuracy evidence

A 20-case snapshot was captured before the changes and replayed after them with
UTF-8 I/O:

- explicit references: `John 3:16`, `1 john 4:8`, `revelation chapter twenty
  one verse four`, `Matthew 5:3-12`, `first samuel 17 45`;
- spoken/normalised forms: `open first corinthians chapter thirteen verse
  four`, `psalm twenty three verse one`, `go to john 3 16`;
- localised alias: `hébreux 11:1`;
- compact/ambiguous cases: `sam 23`, `numbers 12 12`, `love 1`;
- incomplete/invalid: `John 3 line`, `chapter two verse five`;
- conjoined references: `Genesis 1 and Exodus 2`, `numbers 12 12 and john 3
  16`;
- ordinary prose: `we will now take the offering`.

Result: **20/20 identical status, reason, book, chapter, verse, end verse,
label, score, raw/normalised text, canonical id/name, alias, alias category and
alias provenance.** The `hébreux` case also confirms that the snapshot
comparison itself must read UTF-8; a cp1252 read produces mojibake and is not a
parser result.

Existing suites additionally cover all 66 books, aliases, Nigerian-English
variants, number parsing, ranges, invalid verse numbers, progressive
accumulation, manual precedence and Follow isolation.

## 5. Cache safety

- Keys are exact text + language. Different punctuation/casing is intentionally
  a different key; the parser’s own normaliser still applies.
- Values are immutable tuples.
- Corpus validation is re-run on every call, so a changed/removed verse in the
  active corpus cannot be served from the extraction cache.
- The corpus chapter cache belongs to one immutable `Corpus` instance; a
  translation reload creates a new instance.
- The cache is process-local and bounded; no transcript content is written to
  disk or logs by this change.

## 6. Not changed

- All 66 books and the alias inventory.
- Declared Nigerian-English pronunciation/spoken variants.
- Number interpretation and the 200-verse range cap.
- Chapter/verse validation against the selected corpus.
- Progressive spoken-reference accumulation.
- Manual navigation precedence and stale-generation rejection.
- Follow behaviour.
- Ambiguity rejection and false-positive policy.

## 7. Recommendation

If future profiling shows many distinct long transcripts in one session, the
256-entry extraction cache can be lowered or keyed by a maximum text length.
It is intentionally bounded now; no further memoisation of full resolved
references is recommended because that would cache corpus-dependent results.
