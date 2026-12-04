# N-1.9.5 — Retrieval Acceptance Audit and Behaviour Lock

> **Historical record (N-1.9.x).** This report records the state at its original
> milestone. Later work, including ASR/Follow integration and the expanded alias
> catalogue, supersedes specific counts and limitations here. Current
> architecture: `README.md`, `docs/ARCHITECTURE.md` and
> `docs/N1_8_RETRIEVAL_ENGINE.md`.

**Date:** 2026-11-24  
**Inputs:** `docs/N1_9_4_EVIDENCE_BASED_RETRIEVAL_CORRECTIONS.md`,
`docs/N1_9_3_INDEPENDENT_RETRIEVAL_REVIEW.md`  
**Scope:** independent acceptance verification only. No production retrieval,
UI, presentation or output code was modified.

## Status

# **NOT ACCEPTED — blocking defects remain**

The N-1.9.4 engine-level corrections are real and independently reproducible,
but the production application does not enforce `autoEligible`, does not use
`DispatchGate` in its search path, and does not carry semantic identity into
`PresentationService`.

This report distinguishes:

* **Independently verified** — exercised through the real `AppController` or a
  new independent audit, not only an existing unit test.
* **Existing-suite evidence** — the 604-test suite and existing fixtures.
* **Not verified / blocked** — a command or environment limitation.

---

## 1. N-1.9.4 claim

N-1.9.4 claimed:

| Claim | Independent result |
|---|---|
| 604 tests pass | **Verified:** 604 passed, exit 0 |
| 59 new regression tests | **Verified:** `tests/test_retrieval_n194_corrections.py` contains 59 tests |
| Eight protected resources byte-identical | **Verified:** all eight SHA-256 hashes match |
| Semantic configuration preserved | **Verified:** 31,078 rows, 768 dims, 0.6, 60, 50, 20 |
| H-1 corrected | **Verified at engine level:** `Romans.5.8` and `Isaiah.40.29` |
| H-2/H-3 corrected | **Verified at engine level:** rejected and ambiguous forms return no candidates on every path |
| H-4 corrected | **Partially verified:** mapping and workspace rows preserve identity; `PresentationService` does not |
| M-1 through M-3 corrected | **M-1/M-2 verified; M-3 only at engine level with an utterance, not in production** |
| M-4 documented, not changed | **Verified** |
| M-5 confidence corrected | **Verified for confidence, FAILED for production eligibility enforcement** |

The four N-1.9.4 files required for this audit exist and are readable:

```text
docs/N1_9_4_EVIDENCE_BASED_RETRIEVAL_CORRECTIONS.md   25,621 bytes
bench_out/n194_reproduction_evidence.json              47,126 bytes
bench_out/n194_bench/retrieval.json                     3,310 bytes
bench_out/n194_alignment.json                          10,430 bytes
```

The seven N-1.9.4 reproduction cases were re-run through the current tree; the
`auto` path, first id and arbitration trace matched the recorded file with no
mismatches.

---

## 2. Independent verification method

1. Read the N-1.9.4 report, N-1.9.3 review, all changed retrieval modules, the
   59 new tests and the existing retrieval/integration tests.
2. Checked Git state: repository at `1fe239d`; `native-prototype` is gitignored;
   pre-existing unrelated `.gitignore` and `verse/` modifications remain
   untouched.
3. Ran the full suite before and after the audit: **604 passed, exit 0**.
4. Re-hashed the eight protected semantic resources and re-read the semantic
   configuration.
5. Ran a new independent script against the actual application:
   `AppController → WorkspaceState → RetrievalEngine → map_candidates →
   presentRow → PresentationService`, plus the QML search/list paths.
6. Ran all 2,578 affected semantic rows through the mapping and workspace-row
   contract and checked the real presentation boundary.
7. Ran existing fidelity, UI walkthrough, reliability and NDI verification
   commands, plus the selected subsystem test modules.

New audit artifacts are under `bench_out/n195_acceptance/`. The production tree
was not edited by this phase.

---

## 3. Pass/fail matrix

| Acceptance requirement | Result | Basis |
|---|---|---|
| **`autoEligible=False` cannot trigger automatic presentation** | **FAIL** | No production reference to `autoEligible`; flag absent from candidate rows |
| Candidate carries eligibility evidence | **FAIL** | `WorkspaceState.runRetrieval` copies candidates that do not contain it |
| Eligible candidates retain intended behaviour | **PARTIAL** | `John.3.16` works; ineligible `love 1` also auto-selects/remembers |
| No bypass through another retrieval path | **FAIL** | All candidate rows omit the flag; `presentRow` accepts an explicit false flag |
| Diagnostic results remain visible without promotion | **PARTIAL** | They remain visible; first ineligible row is also auto-selected/remembered |
| Manual selection/presentation still works | **PASS** | `sendSelected` and `presentRow` work as operator actions |
| Search does not change live presentation | **PASS** | `PresentationService.revision` stays 0 after `love 1` search |
| Semantic identity survives to workspace | **PASS** | 2,578/2,578 workspace rows contain the seven evidence fields |
| Semantic identity survives to `PresentationService` | **FAIL** | 2,578/2,578 presentation objects have no semantic fields |
| Psalm 23:1 chain | **PASS at engine, FAIL at presentation** | `Psalm.23.1 / 18,642 / Psalms.23.1 / 14,236`; presentation has only canonical reference/text |
| Song Of Solomon chain | **PASS at engine, FAIL at presentation** | `Song Of Solomon.1.1 / 19,189` preserved in row; lost at presentation |
| H-1 automatic arbitration | **PASS** | `Romans.5.8`, `Isaiah.40.29` |
| Exact quotation not displaced | **PASS** | `put off…` shingle; `grace and truth` shingle `John.1.14` |
| Strong exact text | **PASS** | `Jesus wept` → `John.11.35` |
| Direct reference priority | **PASS** | `John 3:16` → reference |
| Engine duplicate/cross/stale suppression | **PASS** | With utterance, duplicate/cross-path/stale pass |
| Production dispatch/suppression | **FAIL** | `WorkspaceState` passes no utterance; gate claims remain `{}` |
| Invalid/unsupported/ambiguous protection | **PASS** | All five paths return no candidates |
| Ordinary prose mentioning `ecclesiasticus` | **PASS** | Remains `ordinary` |
| Alias inventory | **PASS** | 262 catalogued, 66 books, 295 records, 22 adaptations |
| Provenance determinism | **PASS** | Regenerated twice identically |
| VF citations | **PASS** | 8/8 cite the applied entry |
| Shingle limitation documented, not changed | **PASS** | Report/implementation state the degeneracy |
| Protected resources/configuration | **PASS** | 8/8 hashes and all settings match |
| Full suite | **PASS** | 604 passed |
| UI walkthrough / fidelity / NDI | **PASS** | 76/0, 26/26, 47/0 |
| Reliability / deep UI audit | **PARTIAL / BLOCKED** | 46/49 screen-clamp checks under offscreen; deep audit stopped in UI harness |

---

## 4. Exact reproduction queries

| Query | Expected | Independent result |
|---|---|---|
| `God demonstrated his love for us at the cross` | semantic `Romans.5.8` | **semantic `Romans.5.8`, score 0.75** |
| `the Lord gives me strength when I am weak` | semantic `Isaiah.40.29` | **semantic `Isaiah.40.29`, score 0.75** |
| `love 1` | diagnostic, unavailable confidence, not automatic | engine `autoEligible=False`, but production candidate has no flag and is auto-selected |
| `4 john 1:1` | invalid, no fallback | **no candidates on all paths** |
| `ecclesiasticus 1:1` | unsupported, no Ecclesiastes | **no candidates on all paths** |
| `tesalonians 1:1` | ambiguous | **no candidates on all paths** |
| `1 thessalonians 1:1` | valid | **`1 Thessalonians.1.1`** |
| `2 thessalonians 1:1` | valid | **`2 Thessalonians.1.1`** |
| `Genesis 100:1` | invalid chapter | **no candidates** |
| `the book of ecclesiasticus says something about wisdom` | ordinary prose | **ordinary; text result `Acts.3.5`** |
| `Psalm 23:1` | semantic identity chain | **engine chain correct; presentation fields missing** |
| `Song Of Solomon 1:1` | semantic identity chain | **engine chain correct; presentation fields missing** |
| `Jesus wept` | exact text over ambiguous shingle tie | **`John.11.35`** |
| `put off the old man with his deeds` | catalogued shingle | **`Colossians.3.9`** |
| `grace and truth` | catalogued shingle tie retained | **`John.1.14`** |
| `John 3:16` | valid direct reference | **`John.3.16`** |

---

## 5. Production execution paths inspected

### 5.1 Retrieval/search

```text
QML BookSearchPanel Enter
  → AppController.searchScriptures(text)
  → WorkspaceState.runRetrieval(text)
  → RetrievalEngine.search(query)              # no utterance argument
  → reference / shingle / text / semantic / auto
  → map_candidates(...)
  → self._retrieval_rows = [dict(row), ...]
  → self._selected_retrieval = rows[0]["id"]
  → self._remember(rows[0])
```

`WorkspaceState.runRetrieval` explicitly says it does not present; it does,
however, auto-select row 0 and call `_remember`, which writes `liveVerses` and
`detections`.

### 5.2 Manual presentation

```text
QML list click:
  App.workspace.selectRow(row)
  App.presentRow(row)
    → Verse(reference, text, translation)
    → PresentationService.present(verse)

QML Enter / App.sendSelected:
  WorkspaceState.selectedRow()
  → AppController.presentRow(row)
  → PresentationService.present(verse)
```

`AppController.presentRow` checks `kind == "retrieval"`, `reference` and `text`;
it does not check `autoEligible`, `confidence`, `hasConfidence` or evidence.

### 5.3 Gate

`RetrievalEngine._finish` calls `DispatchGate.note_emit` only when an `utterance`
is supplied. No application caller supplies one:

* `WorkspaceState.runRetrieval`: `self._engine.search(query)` — no `utterance`.
* `AppController.searchScriptures`: delegates to `runRetrieval`.
* Tests and benchmark are the only callers using `utterance=`.
* After a real `searchScriptures("love 1")`, `gate._claims == {}`.

### 5.4 Presentation model

`presentation.models.Verse` has exactly:

```text
reference: str
text: str
translation: str = "KJV"
```

`PresentationService` exposes `reference`, `text`, `translation`,
`referenceLabel`, `index`, `revision`, channels and modes. It has no semantic
evidence field.

---

## 6. Semantic identity results

### 6.1 Psalm

```text
semanticId       Psalm.23.1
semanticRow      18,642
semanticLabel    Psalm
canonicalBookId  Psalms
corpusRow        14,236
corpusVerseId    Psalms.23.1
presentationId   Psalms.23.1
```

Engine and workspace row: **all seven fields present**.

Actual `presentRow` result:

```text
revision     1
reference    Psalms 23:1
semanticId   None
hasEvidence  False
```

### 6.2 Song Of Solomon

```text
semanticId       Song Of Solomon.1.1
semanticRow      19,189
semanticLabel    Song Of Solomon
canonicalBookId  Solomon's Song
corpusRow        17,538
corpusVerseId    Solomon's Song.1.1
presentationId   Solomon's Song.1.1
```

Engine and workspace row: **all seven fields present**.

Actual `presentRow` result:

```text
revision     1
reference    Solomon's Song 1:1
semanticId   None
hasEvidence  False
```

### 6.3 Full population

`semantic_identity.json` contains **2,578 records**:

* 2,461 `Psalm` rows;
* 117 `Song Of Solomon` rows;
* **0 mapping-field omissions**;
* **0 workspace-row omissions**;
* **2,578 presentation-boundary omissions** of all seven identity fields;
* 0 duplicate semantic ids;
* 0 duplicate canonical ids;
* 0 unexpected canonical transformations.

The mapping/workspace pass is real; the presentation failure is complete, not
representative-only. The 2,578 presentation count is the projection of every
row through the actual presentation model (which accepts only
`reference`/`text`/`translation`); the Psalm and Song Of Solomon
representatives were also passed through the real `presentRow` and confirmed
to produce `semanticId=None` and `hasEvidence=False`. The production `Verse`
model is the loss point.

---

## 7. Automatic presentation eligibility

### 7.1 Engine result

For `love 1`, `RetrievalEngine.search(..., path="auto")` returns:

```text
ok=True
path=reference
candidate.id=Luke.1.1
candidate.score=0.17
candidate.confidence=None
candidate.hasConfidence=False
result.autoEligible=False
candidate.autoEligible=<absent>
```

`engine._automatic` only uses `autoEligible` to word its arbitration reason. It
does not suppress the candidate. Text and semantic results return
`autoEligible=None` at the result level; no engine candidate row contains the
field at all. The field is therefore neither a cross-path contract nor a
production-visible one.

### 7.2 Production row

`AppController.searchScriptures("love 1")`:

* returns **True** with one result;
* workspace path `reference`;
* selected id **`Luke.1.1`**;
* first row **does not contain** `autoEligible`;
* the row is immediately placed in `WorkspaceState.liveVerses`;
* a `simulated` detection with `confidence=None` is created;
* `PresentationService.revision` remains **0** (search itself does not go live);
* `gate._claims` remains **`{}`**.

A second identical `searchScriptures("love 1")` also returns **True**; it leaves
one retrieval row, one live verse, one simulated detection and no gate claims
(`confidence_eligibility.json`, `workspace/love 1 repeat`).

### 7.3 Presentation

* `AppController.sendSelected()` after the search returns **True** and presents
  `Luke 1:1`; `presentation.revision` goes from 0 to 1.
* Constructing the real row with an explicit `autoEligible=False` and calling
  `presentRow` returns **True** and increments revision by 1. No eligibility
  check exists at this boundary.
* Manual selection is therefore working, but automatic eligibility is not
  enforced anywhere. `autoEligible` is absent from all 21 candidate keys and
  absent from `PresentationService`.

### 7.4 Verdict

**BLOCKING FAIL.** The field is evidence-only and is not propagated into the
production candidate contract. An ineligible result is auto-selected and
remembered in the workspace; a QML row click or Enter can present it. The fact
that search does not itself call `PresentationService.present` does not satisfy
the acceptance requirement: there is no enforced automatic presentation
boundary to reject it.

---

## 8. Dispatch and arbitration

### 8.1 Engine-level arbitration passes

| Query | Winner | Result |
|---|---|---|
| `God demonstrated…` | semantic | `Romans.5.8` |
| `the Lord gives…` | semantic | `Isaiah.40.29` |
| `Jesus wept` | text | `John.11.35` |
| `put off…` | shingle | `Colossians.3.9` |
| `grace and truth` | shingle | `John.1.14` |
| `God gave his only son…` | text | `John.3.16` |
| `John 3:16` | reference | `John.3.16` |

The arbitration trace includes the winner and reason; no BM25/semantic score
probability comparison was introduced.

### 8.2 Engine dispatch passes with an utterance

* Duplicate reference: first `John.3.16`; second `emit suppressed: same top verse`.
* Shingle then text: second `emit suppressed (cross-path)`.
* Stale semantic: `superseded by a newer query`.
* Gate reset: `begin` creates state; `end` removes it.

### 8.3 Production dispatch fails

The actual application caller passes no utterance, so none of those protections
run. Two consecutive `searchScriptures("love 1")` calls both return **True**,
and `gate._claims` remains **`{}`**; the second result is not suppressed. The N-1.9.4 M-3 claim is true only of the
engine API with an utterance; it is not true of the production workspace path.

**BLOCKING FAIL** for production dispatch acceptance. A future correction must
provide an utterance/lifecycle identity from the search action and honor the
gate result in the workspace; this was not changed in N-1.9.5.

---

## 9. Invalid, unsupported and ambiguous references

`reference_protection.json` records reference, shingle, text, semantic and auto
for every query.

| Query | Status | Auto result | Fallback |
|---|---|---|---|
| `4 john 1:1` | `invalid` | no candidates | none |
| `ecclesiasticus 1:1` | `unsupported` | no candidates | none |
| `tesalonians 1:1` | `ambiguous` | no candidates | none |
| `ju 1:1` | `ambiguous` | no candidates | none |
| `Genesis 100:1` | `invalid` chapter | no candidates | none |
| `John 99:1` | `invalid` chapter | no candidates | none |
| `1 thessalonians 1:1` | `valid` | `1 Thessalonians.1.1` | reference |
| `2 thessalonians 1:1` | `valid` | `2 Thessalonians.1.1` | reference |
| `John 3:99` | `valid` (catalogued no max) | `John.3.36` | reference |
| `the job is done` | `ordinary` | `Job.34.7` | allowed text retrieval |
| `the book of ecclesiasticus says…` | `ordinary` | `Acts.3.5` | allowed text retrieval |

The protection is intact across all five paths and ordinary prose is not
over-rejected. Catalogued no-verse-maximum behavior is unchanged.

**PASS.**

---

## 10. Alias and provenance lock

`alias_provenance.json`:

```text
raw catalogued aliases:             262
total inventory alias keys:        295
books:                              66
provenance records:                295
VSL adaptations:                    22
catalogued aliases resolving:       262/262
failures:                           0
regenerated twice identical:       True
```

VF citations (all eight match the applied regex and replacement):

```text
book of psalms   8
book of psalm    8
canticles       10
gospel of matthew 7
gospel of mark    3
gospel of luke    5
gospel of john    1
apocalypse        9
```

Localised provenance:

```text
judas 1:1  → Jude,  localised-extension, inferred
juan 1:1   → John,  localised-extension, inferred
jean 1:1   → John,  localised-extension, inferred
habacuc 2:4 → Habakkuk, adaptation:nigerian-spoken
```

No alias, spelling, category or catalogued table entry was added, removed or
normalized during this audit.

**PASS.**

---

## 11. Resource integrity

All eight protected resources match the N-1.9.4 baseline:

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

Configuration:

```text
available=True, reason=ready
rows=31,078, dim=768, output=sentence_embedding
rrf_k=60.0, top_k=50, cap=20, min_score=0.6
missing=[]
```

Pack-backed semantic tests pass in the full suite.

**PASS.**

---

## 12. Performance comparison

Measured with `python -m vsl --bench-retrieval 3` on this host. These are
timings, not speed-up claims. Full raw data: `performance.json`.

| Measure | N-1.9.4 | N-1.9.5 |
|---|---:|---:|
| Corpus load | 597.080 ms | 560.764 ms |
| Corpus heap peak | 18.74 MB | 18.74 MB |
| Reference cold / parse / miss | 4.876 / 0.239 / 0.073 ms | 4.911 / 0.248 / 0.074 ms |
| Shingle build / query | 3,472.006 / 19.191 ms | 3,325.792 / 16.098 ms |
| Text build / query | 1,249.173 / 3.552 ms | 1,195.176 / 4.041 ms |
| Semantic init / cold / warm | 2,725.016 / 43.776 / 33.544 ms | 2,280.327 / 41.406 / 33.215 ms |
| Semantic embed | 27.193 ms | 29.003 ms |
| Semantic rows / dim / matrix | 31,078 / 768 / 91.05 MB | same |
| Shingle windows / index | 7,264,288 / 83.1 MB | same |

Automatic retrieval (5 runs, semantic path executed for semantic cases):

```text
God demonstrated…   67.628 ms
the Lord gives…    115.126 ms
Jesus wept           5.056 ms
John 3:16            1.095 ms
love 1               8.644 ms
```

N-1.9.4 recorded 48.443 / 67.660 / 2.024 / 0.576 / 5.558 ms for the same
machine, so these single-run numbers vary materially; no performance regression
or improvement is asserted. Memory figures and corpus/semantic counts are
unchanged. Alignment remains 31,102 corpus verses, 31,078 matrix rows, a 24-row
explained gap, and the NKJV ∩ NLT relationship.

---

## 13. UI and broadcast regression

Existing commands were run under the repository's offscreen software-rendering
mode:

| Command | Result |
|---|---|
| Full suite | **604 passed** |
| Selected subsystem tests (`test_retrieval_semantic_resources`, presentation, outputs, NDI, render, fidelity, retrieval integration) | **124 passed** |
| `--fidelity` | **26/26, exit 0** |
| `--audit` | **76/76, exit 0** |
| `--ndi-verify` | **47/47, exit 0**; real NDI sender/receiver, BLACK/CLEAR/RESTORE, resolution switching and Direct/HDMI mode switches verified |
| `--reliability` | **46/49**; the 3 failures are all `clamped to the screen` under the offscreen 800×800 virtual display, not retrieval or output-content failures |
| `--audit-deep` | **Stopped in the UI harness** at `settingsNav not visible`; the log also records `nav: Slides workspace` failing first. Not attributable to retrieval changes, but not a passing verification |

The output subsystem tests (PresentationService, OutputManager, BroadcastRenderer,
NDI, VSL Direct, HDMI, BLACK/CLEAR/RESTORE) pass. No output code was changed.

---

## 14. Blocking defects

### B-1 — `autoEligible` is not enforced in production

**Severity: blocking.**  
`engine._reference` stores `autoEligible` only on the result-level evidence;
`mapping.verse_row` does not copy it into a candidate. Text and semantic paths
do not set it at all. `WorkspaceState` therefore cannot see it, auto-selects
row 0, and records it in `liveVerses`/detections. `AppController.presentRow`
accepts a row with `autoEligible=False` and presents it. There is no production
reference to `autoEligible` outside the engine and tests.

Smallest correction: carry the eligibility/evidence field into every candidate
row and enforce it on the automatic selection/remembering boundary. Keep manual
selection an explicit operator action.

### B-2 — the production search path bypasses `DispatchGate`

**Severity: blocking.**  
`WorkspaceState.runRetrieval` calls `self._engine.search(query)` with no
utterance. `RetrievalEngine._finish` only calls `note_emit` when an utterance is
present. Two production searches both succeed; gate claims remain empty. The
duplicate/cross-path/stale protections exist only in the engine/unit API.

Smallest correction: give each search action an utterance/lifecycle identity,
call `gate.begin`, pass the identity to `engine.search`, and honor suppression
in `WorkspaceState`.

### B-3 — semantic identity is lost at `PresentationService`

**Severity: blocking for the stated identity preservation criterion.**  
Workspace rows preserve all seven semantic/canonical fields. `presentRow`
constructs `Verse(reference, text, translation)` and `PresentationService`
exposes only those canonical display fields. Psalm and Song Of Solomon both
present with `semanticId=None`; 2,578/2,578 rows lose the catalogued identity at
this boundary.

Smallest correction: carry evidence through an optional presentation field or
an evidence-preserving presentation contract, without changing display labels.

---

## 15. Non-blocking limitations

* Search itself does not call `PresentationService.present`; it does auto-select
  and auto-remember the first row. That distinction is recorded in
  `confidence_eligibility.json`.
* M-4 remains an honest unknown: the second catalogued shingle term is not
  established, and no replacement formula was invented.
* No VSL A/B is available. N-1.9.5 does not claim parity.
* `--reliability` failures are offscreen screen-clamping checks; they do not
  demonstrate output-content regression on a real 1080p display.
* `--audit-deep` failed in its UI harness before completing; the existing
  `--audit` and fidelity runs pass, and no UI source changed.
* Semantic-latency figures are single-machine measurements and vary
  substantially run-to-run.

---

## 16. Recommendation

**Do not accept retrieval yet.** The N-1.9.4 engine corrections are verified,
but the application does not enforce the eligibility contract, does not run the
dispatch gate on its real search path, and drops catalogued semantic identity at
the presentation boundary.

Required N-1.9.6 work, with explicit approval:

1. Propagate `autoEligible`/evidence into candidate rows and enforce automatic
   selection/remembering; keep manual selection allowed.
2. Add an utterance identity and gate lifecycle to the production workspace.
3. Preserve semantic evidence through `presentRow`/`PresentationService`, or
   define and test a narrower presentation contract that retains it.
4. Re-run the N-1.9.5 acceptance evidence after those changes.

**Acceptance status: NOT ACCEPTED.**

---

## Appendix — evidence files

All under `bench_out/n195_acceptance/`:

| File | Contents |
|---|---|
| `semantic_identity.json` | All 2,578 identity records, representatives, missing fields, collisions |
| `arbitration_cases.json` | Per-path and auto results, arbitration traces, dispatch scenarios |
| `reference_protection.json` | Status and all five paths for mandatory reference queries |
| `alias_provenance.json` | 262 alias resolutions, deterministic records, VF/localised provenance |
| `confidence_eligibility.json` | Engine, workspace and presentation eligibility evidence |
| `resource_integrity.json` | Eight hashes and semantic configuration |
| `performance.json` | N-1.9.4/N-1.9.5 benchmark and automatic timings |
| `acceptance_summary.json` | Pass/fail matrix, blocking defects and recommendation |
| `full_tests_after.log` | Post-audit full suite (604 tests, exit 0) |
| `alignment.json` | Corpus/matrix alignment |
| `fidelity/`, `audit/`, `audit_deep.log`, `reliability/`, `ndi/` | Existing subsystem verification outputs |

The audit script is `bench_out/n195_acceptance/run_n195.py`; it does not modify
production modules.
