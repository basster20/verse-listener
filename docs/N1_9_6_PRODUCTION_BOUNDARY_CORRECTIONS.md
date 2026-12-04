# N-1.9.6 — Production Retrieval Boundary Corrections

> **Historical record (N-1.9.x).** This report records the state at its original
> milestone. Later work, including ASR/Follow integration and the expanded alias
> catalogue, supersedes specific counts and limitations here. Current
> architecture: `README.md`, `docs/ARCHITECTURE.md` and
> `docs/N1_8_RETRIEVAL_ENGINE.md`.

**Date:** 2026-11-24  
**Inputs:** `docs/N1_9_5_RETRIEVAL_ACCEPTANCE_AUDIT.md`,
`docs/N1_9_4_EVIDENCE_BASED_RETRIEVAL_CORRECTIONS.md`  
**Status:** **Corrections implemented and locally verified. Retrieval is not
marked accepted in this phase; N-1.9.7 remains the independent final audit.**

No retrieval scoring, ranking, reference parsing, aliases, semantic resources,
themes, renderer, NDI, VSL Direct, HDMI or broadcast settings were changed.

---

## 1. The three N-1.9.5 blocking findings

| Finding | Before N-1.9.6 | After N-1.9.6 |
|---|---|---|
| `autoEligible` was not propagated or enforced | Candidate had no field; `WorkspaceState` selected row 0 and remembered it; `presentRow` accepted an explicit false | Candidate carries the value; only `is True` is auto-selected/remembered; automatic presentation has its own guard; manual presentation remains possible |
| Production search bypassed `DispatchGate` | `engine.search(query)` had no utterance; claims stayed empty; repeated searches both succeeded | Workspace owns a request ID, calls `gate.begin`/`search(..., utterance=rid)`, snapshots and ends the scope |
| Semantic evidence was discarded | `presentRow` built a three-field `Verse`; `PresentationService` exposed no identity | `Verse.evidence` and `PresentationService` expose all seven identity fields; the displayed reference remains canonical |

---

## 2. Root causes

### A. Eligibility

`RetrievalEngine._reference` created `result["autoEligible"]`, but the candidate
rows produced by `mapping.verse_row` did not include it. `WorkspaceState` could
therefore only see ranked rows, selected `rows[0]`, and called `_remember` on it.
`AppController.presentRow` treated every retrieval row as presentable and had no
manual/automatic distinction.

### B. Dispatch

`DispatchGate` was correctly wired inside `RetrievalEngine._finish`, but only when
an `utterance` argument was supplied. `WorkspaceState.runRetrieval` called
`self._engine.search(query)` without one. The production request therefore had no
gate scope; `lastGateState` was the only observable evidence and remained `{}`.

### C. Semantic evidence

The workspace candidate row already contained the seven semantic identity fields
(the N-1.9.4 mapping correction). `AppController.presentRow` discarded everything
except `reference`, `text` and `translation` when it constructed `Verse`.
`PresentationService` had no property for the discarded evidence.

---

## 3. Exact files and functions modified

| File | Functions / area | Change |
|---|---|---|
| `src/vsl/retrieval/engine.py` | `_finish`, `_result` | Add an explicit result-level `autoEligible` default and copy the value onto every candidate row |
| `src/vsl/retrieval/mapping.py` | `map_candidates` | Preserve a candidate-supplied `autoEligible` field when mapping |
| `src/vsl/application/workspace.py` | `runRetrieval`, new `beginRequest`, `endRequest`, `_eligibility`, `lastRequestId`, `lastGateState` | Create a unique request scope, run the gate, select only eligible rows, suppress automatic remembering of diagnostics, clean up |
| `src/vsl/application/app.py` | `sendSelected`, `presentRow`, new `presentManualRow`, new `presentAutomatic`, new `_present_row`, `searchScriptures` | Separate manual and automatic presentation; pass evidence into `Verse`; allow an optional future request ID |
| `src/vsl/presentation/models.py` | `PresentationOrigin`, `Verse` | Strongly typed origin and optional immutable evidence copy on the presentation value |
| `src/vsl/presentation/state.py` | `PresentationService` | Expose evidence plus `semanticId`, `semanticRow`, `semanticLabel`, `canonicalBookId`, `corpusRow`, `corpusVerseId`, `presentationId`, `hasEvidence` |
| `qml/workspaces/BookSearchPanel.qml` | row click | Calls `presentManualRow` |
| `qml/workspaces/LiveDisplayPanel.qml` | row click | Calls `presentManualRow` |
| `qml/workspaces/DetectionsPanel.qml` | row click | Calls `presentManualRow` |
| `qml/workspaces/QueuePanel.qml` | row click | Calls `presentManualRow` |
| `tests/test_retrieval_n196_boundaries.py` | new | 18 production-boundary regression tests |

`DispatchGate` itself was **not** modified. Its claim, release, emission and
suppression rules remain the N-1.9.4 behaviour.

---

## 4. Before and after production execution flows

### Before

```text
QML search Enter
  → AppController.searchScriptures
  → WorkspaceState.runRetrieval
  → engine.search(query)                 # no request identity
  → candidate rows                       # no autoEligible
  → select rows[0]
  → _remember(rows[0])                   # even for love 1
  → later QML click/Enter
  → presentRow                           # no eligibility concept
  → Verse(reference, text, translation)  # evidence lost
```

### After

```text
QML search Enter
  → AppController.searchScriptures
  → WorkspaceState.runRetrieval
  → beginRequest()                       # unique integer request ID
  → DispatchGate.begin(request_id)
  → engine.search(query, utterance=request_id)
  → reference / shingle / text / semantic collection
  → arbitration
  → candidate.autoEligible               # True / False / None
  → DispatchGate.note_emit
  → WorkspaceState:
       first row where autoEligible is True becomes selected and remembered
       all other rows remain diagnostic candidates
  → DispatchGate.end(request_id)
  → later explicit QML click/Enter
  → presentManualRow                     # manual origin is explicit
  → Verse(..., evidence=row.evidence)
  → PresentationService                   # preserves identity
```

Automatic presentation has a separate `presentAutomatic` route. It accepts only
a retrieval row whose `autoEligible` is exactly `True`; it does not treat a
missing value as permission.

---

## 5. Automatic versus manual presentation

### Automatic

- `WorkspaceState.runRetrieval` selects the first row with
  `autoEligible is True`.
- Only that row is passed to `_remember` and can appear in `liveVerses` or
  promoted detections.
- An ineligible or missing-eligibility row remains visible in
  `retrievalRows` as a diagnostic candidate.
- `AppController.presentAutomatic(row)` independently checks
  `kind == "retrieval"` and `autoEligible is True`.
- If both checks pass, the shared presentation path runs and preserves evidence.

### Manual

- QML row clicks call `presentManualRow` explicitly.
- Enter uses `sendSelected`, which calls `presentManualRow`.
- `presentRow` remains a compatibility alias for an explicit user action; it
  does not claim to be automatic.
- Manual presentation is allowed for a valid retrieval row with
  `autoEligible=False`, without changing the row's `autoEligible`, confidence or
  `hasConfidence`.
- Manual presentation does not turn a diagnostic row into an automatically
  accepted detection.

### Compatibility

`PresentationOrigin` is an explicit string enum:

```text
AUTOMATIC = "automatic"
MANUAL    = "manual"
```

Sample/demo presentation continues through `presentIndex`/`sendSelected`; no
synthetic `autoEligible` or confidence is added to sample rows.

---

## 6. `autoEligible` propagation and enforcement evidence

### `love 1`

```text
engine result:
  path              reference
  candidate.id      Luke.1.1
  score             0.17
  confidence        None
  hasConfidence     False
  result.autoEligible  False
  candidate.autoEligible False

workspace:
  requestId         1
  selectedId        "" (no selection)
  hasSelection      False
  liveVerses        []
  detections        []
  presentation.revision unchanged

gate snapshot (before cleanup):
  claim=132, direct=True, streamed=Luke.1.1, emitted=["reference"]

manual:
  presentManualRow  True
  reference         Luke 1:1
  row unchanged     True
  eligibility       still False
  confidence        still None

automatic:
  presentAutomatic  False
  revision unchanged
```

### Eligible reference

```text
John 3:16
  row.autoEligible   True
  selectedId         John.3.16
  presentAutomatic   True
  reference          John 3:16
```

### Missing eligibility

```text
put off the old man
  shingle path
  row.autoEligible   None
  no selection
  presentAutomatic   False
  manual presentation remains available
```

### Mixed candidates

The audit used a controlled workspace result with a false-eligibility row
followed by a true-eligibility row:

```text
autoEligible values: [False, True]
selected id:         B.1.1
live ids:            ["B.1.1"]
```

The ineligible first row was neither selected nor remembered.

All values are in `bench_out/n196_boundary/eligibility.json`.

---

## 7. Request identity and `DispatchGate` lifecycle

`WorkspaceState` now owns a monotonic request counter. A normal search creates a
new integer request ID; an external caller can pass a stable ID through
`beginRequest(request_id)` and `runRetrieval(..., request_id=...)`. Reusing the
same open ID models successive future ASR transcript revisions; omitting it
creates a new independent operator search. A different ID ends the old scope
before beginning the new one.

Production evidence:

```text
two independent `love 1` searches:
  first request id  1
  second request id 2
  both returned     True
  gate after each   {}
```

```text
same request, duplicate reference emission:
  first             True
  second            False
  reason            emitted suppression; gate streamed=John.3.16
  after end         {}
```

```text
cross-path in one request:
  shingle first     Colossians.3.9
  text second       emit suppressed (cross-path)
```

```text
semantic automatic:
  query             God demonstrated his love for us at the cross
  path              semantic
  candidate         Romans.5.8
  gate semantic_query recorded
  gate emitted      ["semantic"]
```

```text
request cleanup:
  gateClaimsAfterCompletedSearch {}
  lastRequestId 4
```

The engine keeps arbitration ahead of emission; the workspace does not create a
first-claim suppression before candidate collection. The gate is only used at
the existing engine emission boundary.

---

## 8. Semantic evidence through `PresentationService`

`Verse` now carries an optional copied `evidence` mapping. `PresentationService`
exposes:

```text
semanticId
semanticRow
semanticLabel
canonicalBookId
corpusRow
corpusVerseId
presentationId
evidence
hasEvidence
```

The seven fields stay distinct from the canonical display reference. No label
was normalized and no semantic resource was changed.

### Psalm 23:1

```text
display reference  Psalms 23:1
semanticId         Psalm.23.1
semanticRow        18,642
semanticLabel      Psalm
canonicalBookId    Psalms
corpusRow          14,236
corpusVerseId      Psalms.23.1
presentationId     Psalms.23.1
```

### Song Of Solomon 1:1

```text
display reference  Solomon's Song 1:1
semanticId         Song Of Solomon.1.1
semanticRow        19,189
semanticLabel      Song Of Solomon
canonicalBookId    Solomon's Song
corpusRow          17,538
corpusVerseId      Solomon's Song.1.1
presentationId     Solomon's Song.1.1
```

### Full affected population

`semantic_evidence.json` checks every remapped semantic row through the actual
presentation boundary:

```text
rows checked                    2,578
mapping omissions               0
presentation mismatches         0
```

The two representative traces remain identical after:

* BLACK (`afterBlack`);
* CLEAR (`afterClear`);
* RESTORE (`afterRestore`);
* a theme selection (`afterTheme`).

A normal sample verse (`Genesis 1:2`) presents with:

```text
evidence          None
semanticId        None
semanticRow       None
semanticLabel     None
canonicalBookId   None
corpusRow         None
corpusVerseId     None
presentationId    None
hasEvidence       False
```

No evidence is manufactured for an ordinary verse. The renderer was not given
the new metadata and the slide design is unchanged.

---

## 9. Protected resource integrity

All eight protected resources remain byte-identical:

| Resource | SHA-256 |
|---|---|
| `vectors/verses_mapsorted_f32.bin` | `0ba94cd31caa033f18063f40fada051164f14adfab303962738c0a410e25480f` |
| `mappings/dual_embeddinggemma_map.json` | `46d29d4665be81c01c1a74dfd4feb5495938c2828a096170a4f64f77c26cb259` |
| `mappings/map.json` | `a4188f0cd72f2cb7f7d9c68203c437480aa704e927dcaa320ad2fea11c0862e6` |
| `onnx_models/embeddinggemma/onnx/model_q4.onnx` | `ad1dfee81a70f7944b9b9d1cc6e48075b832881cf33fab2f2b248be78f3f0043` |
| `onnx_models/embeddinggemma/onnx/model_q4.onnx_data` | `599962c3143b040de2dd05e5975be3e9091dd067cacc6a8f7186e3203bab9e02` |
| `onnx_models/embeddinggemma/tokenizer.json` | `4dda02faaf32bc91031dc8c88457ac272b00c1016cc679757d1c441b248b9c47` |
| `onnx_models/embeddinggemma/tokenizer_config.json` | `3ca953eea6c3c9fcda9cf3df22949ff18b216f7c74bd6459230f3f1013953f3a` |
| `mappings/dual_embeddinggemma_map_backup.json` | `5e27b33097678f1812ca4ca648f73361dfc177f2e2f05fe2f1a76f569e4f13c2` |

Configuration is unchanged:

```text
available=True, reason=ready
rows=31,078, dim=768, output=sentence_embedding
rrf_k=60.0, top_k=50, cap=20, min_score=0.6
missing=[]
```

No semantic resource was regenerated, reordered or rewritten.

---

## 10. Full test and regression results

| Check | Result |
|---|---|
| Baseline before N-1.9.6 | **604 passed, exit 0** |
| New N-1.9.6 boundary tests | **18 passed, exit 0** |
| Full suite after implementation | **622 passed, exit 0** (604 baseline + 18) |
| Focused retrieval/presentation suite after final mapping edit | **passed, exit 0** |
| Semantic pack-backed tests | included in full suite; passed |
| Alias/provenance tests | included in full suite; passed |
| `--fidelity` | **26/26, exit 0** |
| `--audit` | **76/76, exit 0** |
| `--ndi-verify` | **47/47 checks, 0 failures, exit 0** |
| `--reliability` | **46/49** — same three offscreen 800×800 screen-clamp checks as N-1.9.5 |
| `--audit-deep` | **exit 1**, same `settingsNav not visible` harness failure as N-1.9.5 |
| `--corpus-align` | exit 0; 31,102 corpus / 31,078 matrix / 24 explained gap |
| `--bench-retrieval 3` | exit 0 |

The N-1.9.6 test suite covers:

* `love 1` diagnostic, no auto promotion, manual presentation;
* exact reference automatic eligibility;
* missing eligibility fail-closed;
* mixed candidate eligibility;
* repeated automatic selection;
* independent identical and different searches;
* duplicate emission in the same request;
* cross-path suppression;
* stale result rejection after a newer request;
* cleanup and gate state reuse;
* semantic Psalm and Song Of Solomon chains;
* ordinary no-evidence verses;
* BLACK/CLEAR/RESTORE/theme preservation.

---

## 11. UI / output verification

No output subsystem implementation was modified. Existing commands were run
after the changes:

* Fidelity: **26/26**, including all reference layouts and output captures;
* UI walkthrough: **76/76**;
* NDI: **47/47**, including sender/receiver, BLACK/CLEAR/RESTORE, 1080p and
  output-mode switching;
* reliability: **46/49**, with only the three known offscreen screen-clamping
  assertions failing;
* `--audit-deep`: stopped at `settingsNav`, unchanged from N-1.9.5.

The QML change is limited to routing explicit row clicks through
`presentManualRow`; no component layout, theme, renderer or output code was
redesigned.

---

## 12. Performance

These are single-machine timings, not speed-up claims. Full values are in
`bench_out/n196_boundary/performance.json`.

| Measure | N-1.9.5 | N-1.9.6 |
|---|---:|---:|
| Corpus load | 560.764 ms | 549.787 ms |
| Corpus heap peak | 18.74 MB | 18.74 MB |
| Reference cold / parse / miss | 4.911 / 0.248 / 0.074 ms | 4.708 / 0.240 / 0.072 ms |
| Shingle build / query | 3,325.792 / 16.098 ms | 3,117.825 / 14.318 ms |
| Text build / query | 1,195.176 / 4.041 ms | 1,165.169 / 2.652 ms |
| Semantic ensure / cold / warm | 2,280.327 / 41.406 / 33.215 ms | 2,051.544 / 41.169 / 31.997 ms |
| Semantic embed | 29.003 ms | 28.446 ms |
| Semantic rows / dim / matrix | 31,078 / 768 / 91.05 MB | same |
| Shingle windows / index | 7,264,288 / 83.1 MB | same |

Automatic timings (5 samples, semantic path executed for semantic cases):

```text
God demonstrated…    N-1.9.5 67.628 ms   N-1.9.6 48.957 ms
the Lord gives…     N-1.9.5 115.126 ms  N-1.9.6 65.105 ms
Jesus wept            N-1.9.5 5.056 ms   N-1.9.6 1.919 ms
John 3:16             N-1.9.5 1.095 ms   N-1.9.6 0.711 ms
love 1                N-1.9.5 8.644 ms   N-1.9.6 4.055 ms
```

The differences are host/run variance; no performance improvement is claimed.
The request gate is synchronous and adds no new retrieval work.

---

## 13. Remaining limitations

1. **No VSL A/B.** The available executable is not a scriptable retrieval
   API; no parity is claimed.
2. **Only explicit `autoEligible=True` rows auto-select.** Text and semantic
   candidates currently carry `None`; the workspace fails closed and keeps them
   as manual diagnostic candidates. This is the required safety rule, not a
   confidence calibration.
3. **`--audit-deep` remains blocked** at `settingsNav`; it is an existing
   visible/harness limitation, not a retrieval result. The ordinary UI
   walkthrough and fidelity checks pass.
4. **`--reliability` remains 46/49** because the offscreen virtual screen is
   800×800 and the three larger-window clamping checks cannot pass there. The
   identical result was recorded in N-1.9.5.
5. **No ASR integration.** `beginRequest(request_id)` and the optional request
   ID on `searchScriptures` are the compatibility hook; no Nemotron or speech
   code was added.
6. **No new display fields.** Evidence is available for diagnostics but is not
   rendered on the slide.

---

## 14. Discovered defects not fixed

No new retrieval defect was discovered during N-1.9.6. The two existing
verification limitations above (`--audit-deep` harness visibility and offscreen
reliability clamping) were not fixed because they are outside this phase's
retrieval-boundary scope; they did not change relative to N-1.9.5.

**N-1.9.6 is complete as a correction phase. Retrieval must not be marked
accepted here; the independent N-1.9.7 acceptance audit is still required.**

---

## Appendix — N-1.9.6 evidence

All under `native-prototype/bench_out/n196_boundary/`:

| File | Contents |
|---|---|
| `eligibility.json` | Engine, workspace, manual, automatic and mixed-candidate eligibility |
| `dispatch_lifecycle.json` | Independent requests, same-request duplicate, cross-path, semantic claim and cleanup |
| `semantic_evidence.json` | All 2,578 remapped rows through `PresentationService`, Psalm/Song traces, BLACK/CLEAR/RESTORE/theme, ordinary verse |
| `resource_integrity.json` | Eight hashes and semantic configuration |
| `regression_results.json` | Full suite, N-1.9.6 tests, fidelity, audit, reliability, NDI, benchmark and alignment |
| `performance.json` | N-1.9.5/N-1.9.6 benchmark and automatic timings |
| `acceptance_summary.json` | Correction A/B/C checks and limitations |
| `fidelity/`, `audit/`, `reliability/`, `ndi/`, `audit_deep.log` | Existing subsystem verification outputs |
| `alignment.json`, `bench_final/retrieval.json` | Alignment and final benchmark |
| `run_n196.py` | Independent evidence generator; does not modify production source |
