# N-1.15.1 — Semantic Retrieval Orchestration Audit

**Scope:** the existing embeddinggemma / ONNX semantic engine and the
orchestration around it. No model, vector, score, threshold, fusion constant,
translation mapping or ranking rule was changed.

## 1. Resource lifecycle

```
semantic.index()
  -> process-wide SemanticIndex singleton
       ensure()
         -> read dual map (31,078 ids)
         -> validate matrix size: rows x 768 x 4
         -> np.memmap(..., mode="r", shape=(rows, 768))
         -> tokenizer from file
         -> one CPUExecutionProvider InferenceSession
       embed(query) -> normalized 768-float vector
       rank_vectors(vector, matrix) -> chunked 4,096-row cosine scan
       fuse(candidates, secondary) -> existing RRF / 0.75 / 0.25 fusion
```

`ensure()` is idempotent. `semantic.index()` is locked and returns the same
object for the process. `unload()` drops the singleton; normal search does not
reload resources.

## 2. Measurements

Measured on the bundled semantic pack, CPU execution provider:

| Item | Value |
|---|---:|
| Pack load / session creation (`ensure`) | **2.01 s** |
| `SemanticIndex.search` median | **24.39 ms** |
| `embed` median (tokenizer + ONNX) | **18.83 ms** |
| ONNX session `run` portion | ~18.8 ms |
| Matrix scan (`rank_vectors`) | ~5.3–5.8 ms |
| `search` P95 | 25.91 ms |
| Warm RSS before load | 56.3 MB |
| RSS after load, first scan | 276.0 MB |
| Matrix file / mapped bytes | 92 MB file, 95,471,616 B virtual |
| Tokenizer JSON | 20 MB |
| Model file | 508 KB |
| Rows / dimensions | 31,078 x 768 |

The RSS increase (~219.6 MB) includes the mapped matrix pages, tokenizer,
ONNX Runtime and its session allocations. It is a one-time process cost, not a
per-query allocation.

## 3. Findings

### 3.1 Resources are not loaded twice

`semantic.index()` and `ensure()` both guard with a lock and an `available`
flag. The audit found one map parse, one memmap, one tokenizer and one session
per process. No duplicate matrix copy was observed.

### 3.2 The matrix is genuinely memory-mapped

`self._matrix` is an `np.memmap` in read-only mode. A 4,096-row slice converted
with `np.asarray(..., dtype=np.float32)` shares memory with the mapping
(`np.shares_memory` is true; `owndata` is false). The scan therefore reads the
mapped file rather than allocating a 95 MB private array.

### 3.3 Query embedding dominates

`embed` is ~77% of a semantic search. The tokenizer and feed construction are
small compared with the ONNX run. Matrix scanning is a few milliseconds and
already uses a bounded 4,096-row chunk rather than materialising all scores at
once.

### 3.4 No duplicate result transformation found

The result path builds one candidate dict per hit, one fused row per candidate,
and maps rows through the existing corpus. There is no second scoring or
ranking pass in the orchestration. Large vector resources are not copied into
Python lists.

### 3.5 Concurrency

The semantic search is called from the retrieval path, not from the audio
capture callback. The existing dispatch gate limits concurrent semantic
acquisition; this audit did not change that gate. The ONNX session is shared
per process and is invoked on the existing retrieval path. No new simultaneous
allocation or audio-thread blocking was introduced.

## 4. Changes made

**None in the semantic engine or orchestration.**

The audit found the engine already satisfies the important structural
properties:

- singleton session and tokenizer;
- read-only memory map for the 95.5 MB matrix;
- bounded chunked scan;
- no duplicate resource load;
- result objects proportional to the configured top-k/cap;
- existing thresholds, fusion constants and one-to-one translation mapping
  untouched.

Small potential changes were evaluated and rejected as unmeasured or unsafe:

| Candidate | Why not implemented |
|---|---|
| Cache session input/output names | Saves only a few microseconds per query; adds mutable session metadata state for no meaningful end-to-end gain. |
| Cache tokenizer encodings | Tokenization is a small part of the 18.8 ms embed; bounded cache complexity is not justified. |
| Cache full query embeddings | Could help repeated identical manual queries, but the policy already suppresses unchanged queries and no measured hit rate justified another cache. It would also need model/session-lifetime invalidation. |
| Full-matrix single matmul | Reduces loop overhead but raises the transient score array from ~16 KB to ~124 KB and can change floating-point summation/order near ties. Rejected because ranking equivalence is a hard requirement. |
| Change RRF/fusion or thresholds | Explicitly out of scope. |
| Reintroduce Qwen or another embedding model | Explicitly prohibited. |

## 5. Required preservation evidence

The focused semantic tests pass, including resource-missing behaviour,
memmap-backed ranking equivalence (the new N-1.15.1 test compares a memmap and
an in-memory matrix over the same query), and the existing semantic acceptance
suite. No semantic result was compared against a changed scoring path because
no scoring path was changed.

The semantic pack remains optional: missing resources still report
`resources-missing` and the retrieval engine falls back according to its
existing rules.

## 6. Outstanding validation

- No GPU execution profile; the session uses the CPU execution provider.
- No long-running concurrent semantic stress test with live retrieval and
  presentation; the existing dispatch gate is unchanged.
- No measurement of semantic latency on the target presentation hardware beyond
  this host. The 24 ms result is hardware-specific and should be re-measured
  there.
- No qualitative relevance evaluation was performed; this is an efficiency
  audit, not a retrieval-quality review.

## 7. Result

The semantic resources are already loaded once, memory-mapped and bounded. The
dominant cost is the ONNX query embedding, not Python orchestration or matrix
copying. Leaving the engine unchanged preserves identical retrieval results and
avoids a high-risk optimization whose end-to-end benefit is unproven.
