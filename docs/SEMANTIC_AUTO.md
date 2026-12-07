# Semantic detection: Auto, the threshold and the candidate list

Date: 2026-12-06.

## What was wrong

1. **Auto never sent anything.** Semantic and quotation results always carried
   "eligibility unknown", and the automatic boundary correctly treats unknown as
   no. Turning Auto on changed nothing.
2. **The percentage meant nothing.** The value shown for a semantic match was
   the fused ranking score. With one ranking list that is
   `0.75 × similarity / best similarity`, so every top match showed 75%.
3. **The list changed on every pause.** When neither a quotation nor a
   paraphrase matched, a live transcript fell back to keyword (BM25) search.
   Ordinary talk ("good morning church…") always shares words with some verse,
   so random verses at about 70% replaced the list each time the speaker paused.

## How it works now

- **The value is real.** A semantic match shows the cosine similarity between
  the transcript and the verse. A quotation shows the share of the transcript
  found in the verse (100% for word-for-word).
- **Auto sends only a clear winner.** The top match goes live only when it
  reaches the **Auto-send threshold** (Settings → Scripture; default 70%) **and**
  leads the next different verse by at least 3 points. A phrase several verses
  share ("give thanks unto the Lord, for he is good") is never sent on its own.
- **At most 5 candidates.** Speech lists the top 5. Matches below the threshold
  stay in the list (grey "NN% match"); the one that went live is green.
- **No keyword noise from speech.** Live transcripts no longer use the keyword
  fallback (typed searches still do). When ordinary talk matches nothing, the
  last real candidates stay on screen, but none of them can go live on its own.
- **Live on the pause.** A match that clears the threshold goes live when the
  speaker pauses (a stable transcript), not only at the end of the utterance.
- Manual mode is unchanged: candidates are listed and never sent automatically.
- The existing 4-second hold still applies after an automatic send.

## Why 70%

Measured on the KJV pack with the shipped embedding model:

| Speech | Similarity to the best verse |
|---|---|
| Ordinary sermon talk (24 sentences, including "God is good all the time…") | 0.35–0.67 |
| Close paraphrases (18) | 0.61–0.81, right verse ranked first in all 18 |
| Paraphrases with preacher framing ("the Bible says… amen", 5) | 0.55–0.75 |
| Word-for-word quotations | 1.0 (quotation match) |

At 70% no ordinary sentence would have been sent, and about half the
paraphrases go live by themselves; the rest wait in the list. 77% would send
only the closest paraphrases (5 of 18) plus quotations.

## Spoken references (unchanged, verified)

A complete reference goes live on the partial transcript that completes it, not
at the end of the sentence. Replaying "let's first of all go to the book of
Deuteronomy chapter seven verse nine" word by word puts Deuteronomy 7:9 live on
the word "nine" (`tests/test_semantic_auto_threshold.py`).

Tests: `tests/test_semantic_auto_threshold.py`. Screenshots:
`bench_out/semantic_auto/`.
