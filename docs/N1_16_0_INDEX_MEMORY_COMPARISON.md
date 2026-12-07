# N-1.16.0 — Lexical/Shingle Index Memory Rewrite: Sustained Comparison

**Machine:** Dell Latitude 5401, Windows 11 Pro, 16 GB RAM, Python 3.13.7, Qt/PySide6 6.12.0
**Model:** Nemotron Speech Streaming English 0.6B Q8_0, `RNNT_RIGHT_CONTEXT=1`
**Workload:** unchanged N-1.15.3 harness (`bench_out/n1153_sustained.py`, defaults: model, NDI and
outputs on), 600 s, 5 s sampling, 150 finals, 300 partials, all eight translations.
**Runs compared:** `bench_out/n1153_after` (N-1.15.3) vs `bench_out/n1160_index_rewrite`.

## Change under test

- `retrieval/lexical.py`: BM25 postings stored as one CSR block (vocab dict + int32 owners + float32
  counts + indptr) built from compact `array` buffers instead of ~600k `(row, count)` tuples.
- `retrieval/shingle.py`: in-place window hashing, single-key stable sort (equivalent to the previous
  `lexsort((owner, values))` because owners are already ascending), `uint16` owners when the corpus
  has fewer than 65,536 rows.

Scoring, thresholds, ranking and outputs are unchanged: 406 queries × (BM25 fuzzy, BM25 exact,
shingle) produced byte-identical result lists before and after on KJV.

## Isolated index cost (KJV, one edition)

| Index | RSS before | RSS after | Build peak before | Build peak after | Build time before → after |
|---|---:|---:|---:|---:|---:|
| BM25 | 59.5 MB | 8.6 MB | 54.9 MB | 26.9 MB | 3.50 s → 2.29 s |
| Shingle | 83.4 MB | 69.4 MB | 283.6 MB | 156.4 MB | 4.42 s → 3.25 s |

## Sustained 10-minute comparison

| Metric | N-1.15.3 after | N-1.16.0 | Difference |
|---|---:|---:|---:|
| Workload start RSS (T0) | 812.2 MB | 760.7 MB | −51.5 MB |
| Peak VSL RSS (5 s sample) | 1,412.6 MB | 1,243.1 MB | −169.6 MB |
| Final VSL RSS (workload end) | 1,386.2 MB | 1,193.0 MB | −193.2 MB |
| VSL RSS after 30 s idle | 1,338.9 MB | 1,187.0 MB | −151.8 MB |
| VSL USS at workload end | 1,165.8 MB | 965.3 MB | −200.5 MB |
| VSL private commit (final) | 1,741.0 MB | 1,535.0 MB | −206.0 MB |
| VSL private commit (peak) | 1,781.5 MB | 1,610.8 MB | −170.7 MB |
| OS lifetime peak working set | 1,673.0 MB | 1,360.8 MB | −312.2 MB |
| Nemotron peak RSS | 899.5 MB | 899.7 MB | +0.2 MB |
| Combined process-tree peak RSS | 2,319.7 MB | 2,150.4 MB | −169.3 MB |
| Retained after workload (idle − T0) | 526.6 MB | 426.3 MB | −100.3 MB |
| Errors | 0 | 0 | — |

One run each; earlier studies observed run-to-run variation of roughly ±40 MB in VSL RSS.

## Observed difference: presentation count 107 vs 109

At one point the harness injects finals ~100 ms apart ("Hebrews 11:1" → "Psalm 23:1" → "John 3:16").
In this run the Psalm 23:1 presentation was superseded by John 3:16 before it reached the
presentation state, so two revisions fewer were counted. The same reference resolved and presented
correctly elsewhere in the run (`reference ... Psalm 23:1 ok=True`). This looks like latest-wins
behaviour under a burst no real speaker produces, but it was observed in one run and is not proven
unrelated; a repeat run would settle it.
