# N-1.9.7 — Independent Final Retrieval Acceptance

> **Historical record (N-1.9.x).** This report records the state at its original
> milestone, including its then-open decision. Later work, including ASR/Follow
> integration and the expanded alias catalogue, supersedes specific counts and
> limitations here. Current architecture: `README.md`, `docs/ARCHITECTURE.md`
> and `docs/N1_8_RETRIEVAL_ENGINE.md`.

**Date:** 2026-11-24  
**Repository:** `native-prototype`  
**Decision:** **NOT ACCEPTED — BLOCKING DEFECTS REMAIN**

This is an independent audit of the N-1.9.6 production retrieval corrections. It exercises the real application, workspace, retrieval engine, presentation service, output backends, and QML entry points. It does not accept claims merely because an earlier report or an existing test says they are true.

No production source, retrieval behavior, presentation behavior, QML, test assertion encoding production behavior, semantic resource, theme, renderer, NDI/HDMI/Direct implementation, or ASR implementation was changed. The added audit scripts and evidence are under `bench_out/n197_acceptance/`; the report itself is this document.

## 1. Scope and evidence labels

The following labels are used below:

| Label | Meaning |
|---|---|
| **Observed** | Independently executed in this audit through the stated production entry point. |
| **Source-inspected** | Read from the current production source but not used as a substitute for execution. |
| **Existing suite** | The repository's existing test or system-check suite was run; this is not an independent behavioral test of the new boundary. |
| **Not tested** | Not established by this audit; it must not be reported as passing. |

Primary entry points exercised:

- `vsl.application.app.AppController`
- `vsl.application.workspace.WorkspaceState.runRetrieval`, `DispatchGate`, and request lifecycle
- `vsl.retrieval.engine.RetrievalEngine`
- `vsl.presentation.service.PresentationService` and `vsl.presentation.state`
- real output activation APIs for Direct, NDI, and HDMI
- a real `QQuickView` loading `qml/Main.qml`, with an actual `QTest.mouseClick` on the rendered `Luke 1:1` row

Commands used (from `native-prototype`):

```text
QT_QPA_PLATFORM=offscreen PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe bench_out/n197_acceptance/run_n197.py
QT_QPA_PLATFORM=offscreen PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe bench_out/n197_acceptance/qml_probe.py
QT_QPA_PLATFORM=offscreen PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m pytest --junitxml=bench_out/n197_acceptance/pytest.xml
```

The independent harness completed with exit 0. Its evidence is in:

```text
automatic_eligibility.json
manual_presentation.json
dispatch_lifecycle.json
utterance_revision_tests.json
semantic_identity.json
presentation_lifecycle.json
combined_boundary_tests.json
resource_integrity.json
system_regression.json
performance.json
acceptance_summary.json
```

## 2. N-1.9.6 claims and independent disposition

| N-1.9.6 area | Independent finding | Disposition |
|---|---|---|
| Only explicitly eligible rows are selected automatically | `love 1` (Luke 1.1, score 0.17, confidence `null`, `autoEligible=False`) is visible but neither selected nor presented; `John 3:16` is selected and presented; missing eligibility is rejected. | **Core eligibility passes observed.** |
| Manual diagnostics remain usable | `presentManualRow` accepts the diagnostic Luke 1.1 row without changing its eligibility, confidence, or score. | **Passes observed.** |
| Actual QML row interaction presents the selected verse | The first real QML click selects Luke 1.1 but leaves Genesis 1:1 presented at revision 0. A second click presents Luke 1.1. | **FAIL — blocking defect N197-B1.** |
| Real workspace dispatch lifecycle and suppression | Independent request IDs, duplicate suppression, cross-path suppression, exception cleanup, stale-search rejection, and zero gate claims after 120 searches all pass. | **Passes observed.** |
| Stale retrieval results cannot reach presentation | Search-result stale protection works, but a saved eligible John 3:16 row from request 1 is accepted by `presentAutomatic` after request 2 returns Psalms 23:1. | **FAIL — blocking defect N197-B2.** |
| Utterance identity/revision semantics | Only a request ID is represented. There is no utterance ID or revision number; reusing an old request ID can make it active again. | **Documented limitation; not implemented.** |
| Seven semantic fields survive presentation | All 2,578 affected rows match their semantic evidence through `PresentationService`; zero mismatches. | **Passes observed.** |
| Psalm and Song Of Solomon remain distinct | Both representative identities and corpus/presentation identities are distinct and correct. | **Passes observed.** |
| Semantic lifecycle evidence survives | Re-presentation, verse changes, BLACK, CLEAR, RESTORE, theme, Direct, NDI, HDMI, and return all retain the expected evidence; 17/17 independent lifecycle checks. | **Passes observed.** |
| Protected resources unchanged | All eight protected SHA-256 values match; configuration remains 31,078 rows, 768 dimensions, `min_score=0.6`, `rrf_k=60`, `top_k=50`, `cap=20`, `output=sentence_embedding`. | **Passes observed.** |
| No regression in the wider system | Full suite 622 passed; fidelity 26/26; UI audit 76/76; NDI 47/47. Reliability remains 46/49 and audit-deep still fails at `settingsNav`. | **Mixed; reported below, not presented as all green.** |
| NDI display-receiver latency | Only a local loopback sender/receiver was exercised. | **Not tested.** |
| Performance improvement | Measurements were taken, but the differences from N-1.9.6 are host/run variance. | **No speed-up claim.** |

## 3. Acceptance A — automatic eligibility and the real QML route

### 3.1 Workspace and engine traces

**`love 1` — Observed.**

The reference path resolves to `Luke.1.1`:

```text
id: Luke.1.1
score: 0.17
confidence: null
hasConfidence: false
autoEligible: false
```

`WorkspaceState.runRetrieval("love 1")` completed at request ID 1. The row was streamed and the gate retained the reference path (`Luke.1.1`), but the workspace made no automatic selection:

```text
selectedId: ""
hasSelection: false
liveVerses: []
detections: []
presentation unchanged
```

The diagnostic row remained usable. `presentManualRow(row)` returned true and presented Luke 1.1. The row's eligibility, confidence, and score were unchanged. The automatic route rejected the same row.

**`John 3:16` — Observed.**

The row has `autoEligible=True`. The workspace selected and remembered `John.3.16`; `liveVerses` contains John 3:16; the automatic route accepted it. This is the intended positive control.

**`put off the old man` — Observed.**

The shingle result has `autoEligible=None` (missing, not false). No selection, live verse, or detection was created. The automatic route rejected it. This confirms that missing eligibility is fail-closed.

**Invalid and ambiguous inputs — Observed.**

`4 john 1:1`, `Genesis 100:1`, and `tesalonians 1:1` produced no candidates and no workspace selection or live output.

**Mixed eligibility — Observed.**

Using the real eligibility decision path with rows `[False, True]`, only the true row (`B.1.1`) was selected and remembered. The false row remained diagnostic. `presentAutomatic` rejected false and missing eligibility directly.

The core eligibility rule is therefore working:

- an explicit `True` is required for automatic selection and automatic presentation;
- `False`, `None`, or an absent field is not permission;
- ineligible rows remain available for manual diagnostics;
- the original row payload is not mutated by presentation.

### 3.2 The actual QML route fails on the first click

This is the blocking QML result. The QML probe used the actual production controller and the real `QQuickView` tree; no QML behavior was stubbed.

Setup:

- load `qml/Main.qml` with `AppController`;
- select the Scriptures feature;
- type `love 1` into `referenceSearch`;
- press Enter through the real QML input;
- find the rendered `Luke 1:1` result row at scene point `(360, 651)`;
- perform one `QTest.mouseClick`.

First click — **Observed with a plain `AppController`** (`qml_plain.json`):

```json
{
  "point": [360, 651],
  "selectedId": "Luke.1.1",
  "hasSelection": true,
  "beforeRevision": 0,
  "afterRevision": 0,
  "presentation": "Genesis 1:1"
}
```

First click — **Observed with the recording controller** (`manual_presentation.json::qml.click`):

```text
selectedId: Luke.1.1
hasSelection: true
presentation: Genesis 1:1
revision: 0
calls: []
```

So the click reaches the row and changes selection, but does not reach presentation. Eligibility, confidence, and score remain unchanged.

Second click at the same point — **Observed**:

```text
calls: ["presentManualRow"]
presentation: Luke 1:1
revision: 1
```

Searching alone correctly makes no manual presentation call. `presentAutomatic` does not make a manual call.

### 3.3 Cause and smallest correction

Source-inspected QML:

```qml
// qml/workspaces/BookSearchPanel.qml
onClicked: {
    ...
    App.workspace.selectRow(verseRow.modelData)
    App.presentManualRow(verseRow.modelData)
}
```

Source-inspected workspace:

```python
# src/vsl/application/workspace.py
def selectRetrieval(self, row_id: str) -> bool:
    ...
    if changed:
        self.selectionChanged.emit()
        self.rowsChanged.emit()
```

The row delegate requires `modelData` (`required property var modelData`). `selectRow` changes the row model and emits `rowsChanged` before the next expression evaluates. The delegate can be invalidated/recreated at that point, so the second `verseRow.modelData` expression does not reliably produce the clicked payload. The observed state is consistent with that lifecycle: selection is committed, presentation is not called.

**Smallest correction:** capture the row payload before changing selection, for example:

```qml
const row = verseRow.modelData
App.workspace.selectRow(row)
App.presentManualRow(row)
```

or present before selecting. A real QML single-click regression should accompany the correction.

**Acceptance A: FAIL.** The Python/controller eligibility rules pass, but the actual QML route does not present on the first operator click. Manual diagnostics are usable, and the row's original eligibility/confidence/score are preserved.

## 4. Acceptance B — real workspace dispatch lifecycle

### 4.1 Independent requests and suppression

**Observed** in `dispatch_lifecycle.json`:

- Two independent `love 1` searches received distinct request IDs 1 and 2; both returned true; gate claims were empty after completion.
- Submitting the same John 3:16 request twice: first true, second false with reason `emit suppressed: same top verse`; before the first request ended the gate retained the streamed John 3:16 state; after `endRequest` the gate claims were empty.
- A shingle path result (`Colossians.3.9`) followed by a text-path result was suppressed with `emit suppressed (cross-path)`; the gate did not emit the second path.
- A controlled exception inside search left `requestOpen=false` and gate claims `{}`; the next request succeeded and received request ID 3.
- A newer workspace request discarded an older `runRetrieval` response.
- Ending an old request ID did not remove state owned by the active newer request.
- 120 repeated searches left zero gate claims. The traced deployment state was 19,807 bytes current and 30,823 bytes peak; the request counter was 120, with one retrieval row, zero live rows, and zero detections.

### 4.2 Stale presentation is not protected

This second blocking result is at the presentation boundary, not the search-result boundary.

**Observed** in `combined_boundary_tests.json::stale_eligible_automatic`:

1. Search `John 3:16`; request 1 returns an eligible row saved by the caller.
2. Search `Psalms 23:1`; request 2 returns an eligible row and becomes the current workspace state.
3. Call `presentAutomatic(saved John row)`.

Result:

```text
oldRequestId: 1
oldId: John.3.16
oldAutoEligible: true
newRequestId: 2
newId: Psalms.23.1
newAutoEligible: true
oldAcceptedAfterNewSearch: true
staleProtected: false
presentationAfterOld: John 3:16
newAcceptedAfterOld: true
presentationAfterNew: Psalms 23:1
```

The old row is accepted and overwrites the newer presentation. The newer row can then restore Psalms 23:1, but the stale presentation has already occurred.

Source-inspected `presentAutomatic` checks only:

```python
if str(row.get("kind") or "") != "retrieval":
    return False
if row.get("autoEligible") is not True:
    return False
return self._present_row(row, PresentationOrigin.AUTOMATIC)
```

It has no request identity to compare with the workspace's current/last request. `WorkspaceState.lastRequestId` exists, but the row and the automatic presentation method are not bound to it.

### 4.3 Request identity vs. utterance revision

**Observed** in `utterance_revision_tests.json`:

- There is a request ID only.
- There is no utterance ID field and no revision field.
- Revisions U1-1, U1-2, and U1-3 all work under request ID 810001 and replace one another's live result.
- A new utterance U2 receives request ID 810002.
- Reusing the old U1 request ID after U2 calls `beginRequest(old)` and makes the old request active again.

Therefore the current implementation supports one logical request scope, but not monotonic utterance/revision ordering. An ASR consumer must not assume the request ID itself prevents an old revision from becoming active.

### 4.4 Secondary presentation-entry issues

These are not needed to establish the two blocking defects, but they are boundary gaps in the same code path:

- **`presentRow` lacks an explicit origin.** It is a compatibility alias to `presentManualRow`. Calling it with an ineligible retrieval row returns true; the audit observed this directly. The current QML uses `presentManualRow`, but the public slot can bypass the automatic/manual distinction.
- **`_present_row` rejects unknown origin only by exclusion.** It checks `origin == PresentationOrigin.AUTOMATIC`; an unknown string is treated as non-automatic. Calling `_present_row(row, "not-an-origin")` returned true. This is an internal Python method, not a current QML entry point, but it is not fail-closed.
- **`presentAutomatic` trusts a forged row's reference.** A direct row with `kind="retrieval"`, `autoEligible=True`, `reference="Bad 999:1"`, and non-empty text returned true and presented `Bad 999:1`. The real engine rejects invalid references, so this is not reachable through the current search route; it remains an application-boundary validation gap.

**Acceptance B: FAIL.** The real `DispatchGate` lifecycle, duplicate/cross-path suppression, stale-search rejection, and cleanup all pass. Presentation is not bound to request identity, so a stale eligible row can overwrite a newer result. Request identity is not utterance revision identity.

## 5. Acceptance C — Psalm, Song, and all affected semantic rows

### 5.1 Representative Psalm

**Observed** in `semantic_identity.json` and `presentation_lifecycle.json`:

```text
semanticId:      Psalm.23.1
semanticRow:     18642
semanticLabel:   Psalm
canonicalBookId: Psalms
corpusRow:       14236
corpusVerseId:   Psalms.23.1
presentationId:  Psalms.23.1
display:         Psalms 23:1
text:            The LORD is my shepherd; I shall not want.
```

The semantic label remains `Psalm`; the corpus/canonical/presentation identity is `Psalms`. The presentation reference is correctly displayed as `Psalms 23:1`.

### 5.2 Representative Song Of Solomon

**Observed** from the same semantic identity trace and the lifecycle transition:

```text
semanticId:      Song Of Solomon.1.1
semanticRow:     19189
semanticLabel:   Song Of Solomon
canonicalBookId: Solomon's Song
corpusRow:       17538
corpusVerseId:   Solomon's Song.1.1
presentationId:  Solomon's Song.1.1
display:         Solomon's Song 1:1
text:            The song of songs, which is Solomon's.
```

Psalm and Song Of Solomon are distinct semantic IDs, distinct row numbers, and distinct canonical/corpus/presentation IDs. Neither is collapsed into the other.

### 5.3 All 2,578 affected rows

**Observed** in `semantic_identity.json`:

| Measurement | Result |
|---|---:|
| semantic records | 2,578 |
| Psalm records | 2,461 |
| Song Of Solomon records | 117 |
| mapping omissions | 0 |
| presentation mismatches | 0 |
| duplicate semantic IDs | 0 |
| duplicate corpus IDs | 0 |
| inconsistent `hasEvidence` | 0 |

For every affected row, the audit presented through the real `PresentationService` and compared all seven fields:

```text
semanticId
semanticRow
semanticLabel
canonicalBookId
corpusRow
corpusVerseId
presentationId
```

The evidence payload (`scoreKind`, `calibrated`, `confidenceBasis`, plus the seven fields) was preserved for all 2,578 records. `hasEvidence` was true for every semantic presentation.

### 5.4 Lifecycle and ordinary verses

`presentation_lifecycle.json` now carries 17 independent checks; all 17 passed:

- initial Psalm presentation;
- re-presenting the same Psalm;
- changing to Song Of Solomon;
- BLACK;
- CLEAR;
- RESTORE;
- theme selection;
- returning to Psalm;
- Direct activation and evidence retention;
- NDI activation and evidence retention;
- HDMI activation and evidence retention;
- NDI start (`sending`) and stop (`stopped`);
- returning after outputs.

The presentation revision advanced as expected, while the semantic evidence stayed with the corresponding presentation. BLACK/CLEAR/RESTORE did not invent or erase evidence.

The ordinary/semantic reverse transition is in `semantic_identity.json::reverse_transition`:

- ordinary after semantic: Genesis 1:2, `evidence=null`, `hasEvidence=false`;
- semantic again: Psalms 23:1, all evidence fields present, `hasEvidence=true`;
- ordinary again: Genesis 1:1, `evidence=null`, `hasEvidence=false`.

**Acceptance C: PASS.** All affected semantic fields and identities survive the production presentation path, and ordinary verses do not inherit stale semantic evidence.

## 6. Combined boundary and output evidence

### 6.1 Workspace to presentation

**Observed** in `combined_boundary_tests.json::workspace_to_presentation`:

- Search `God demonstrated his love for us at the cross` returned the semantic Romans.5.8 row.
- The row remained visible but had `autoEligible=None`, so it was not selected or presented automatically.
- `presentAutomatic` returned false; manual presentation accepted the row and preserved the full semantic evidence.

This is the intended “diagnostic only, manual presentation” behavior for a semantic row that is not explicitly automatic-eligible.

New request handling:

- an old request row was not accepted by the new request path where ineligible;
- a new eligible row was accepted after the new request;
- old eligibility and evidence were not copied to the new row.

### 6.2 Duplicate paths

**Observed** in `combined_boundary_tests.json::duplicate_paths`:

- first identical path request accepted;
- second identical path suppressed;
- gate retained the expected state and cleaned up afterward.

### 6.3 Output modes

**Observed** in `presentation_lifecycle.json`:

- Direct activation returned true and selected Direct; Psalm evidence remained.
- NDI activation returned true and selected NDI; Psalm evidence remained.
- HDMI activation returned true and selected HDMI; Psalm evidence remained.
- NDI started with state `sending`; stopping produced `stopped`.
- NDI output activation had no error; presentation remained intact.

This verifies the mode APIs and presentation retention. It does **not** verify a display-receiver latency or a remote receiver's visual result; the NDI check is local loopback.

## 7. Resource, alias, provenance, and configuration preservation

### 7.1 Eight protected hashes

**Observed** in `resource_integrity.json`; all eight expected and actual values match:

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

No resource was missing. The semantic configuration is unchanged:

```text
rows:             31,078
dim:              768
output:           sentence_embedding
min_score:        0.6
rrf_k:            60
top_k:            50
cap:              20
```

### 7.2 Alias, adaptation, provenance, and arbitration locks

**Observed** by `build_system_regression.py` in `system_regression.json::alias_provenance_lock`:

| Check | Result |
|---|---:|
| catalogued aliases resolving through `parse_reference` | 262 / 262 |
| VSL spoken adaptations resolving | 22 / 22 |
| canonical books | 66 |
| provenance records | 295 |
| catalogued-frontend citation records checked | 8 |
| VF citation failures | 0 |

The eight catalogued-frontend citation records each matched the cited `BOOK_REPLACEMENTS` index, its regex, and its replacement target. Psalm resolves to the `Psalms` corpus identity; Song Of Solomon resolves to `Solomon's Song`.

Representative arbitration queries were independently run through the current engine:

```text
God demonstrated his love for us at the cross  -> semantic
the Lord gives me strength when I am weak      -> semantic
Jesus wept                                      -> shingle/reference behavior according to the engine
put off the old man with his deeds             -> shingle
grace and truth                                 -> shingle
for god so loved the world                     -> shingle
John 3:16                                       -> reference
```

No alias, adaptation, provenance, semantic-config, or resource change was required for this audit.

## 8. System regression and performance

### 8.1 Existing suite and system checks

**Existing suite** (`pytest.xml`):

```text
tests:    622
failures: 0
errors:   0
skipped:  0
exit:     0
```

The N-1.9.6 boundary test file contributes 18 tests by source count; those tests are included in the 622-test suite. They were not treated as independent proof of the QML click or the stale presentation boundary.

**System checks** from the completed reruns:

| Check | Result | Disposition |
|---|---:|---|
| Fidelity | 26/26, exit 0 | pass |
| UI audit | 76/76, exit 0 | pass |
| NDI | 47/47 checks, 0 failures, exit 0 | pass for loopback transport |
| Reliability | 46/49, exit 1 | 3 offscreen screen-clamp failures |
| Audit-deep | exit 1 | `RuntimeError: item objectName='settingsNav' not visible` |
| Benchmark | exit 0 | measured |
| Alignment | exit 0 | corpus 31,102; matrix 31,078; 24-row gap explained |

Reliability failures were exactly the 800×800 offscreen screen-clamp expectations for `resize 1280x720`, `resize 1920x1080`, and `resize 1024x768`. They are not converted to passes, and the N-1.9.7 decision does not depend on them. Audit-deep remains blocked by the pre-existing `settingsNav` visibility failure.

### 8.2 Performance

**Observed**, single host, warm-process measurements with no speed-up claim:

| Measurement | N-1.9.7 | N-1.9.6 |
|---|---:|---:|
| corpus load | 737.094 ms | 549.787 ms |
| reference cold / parse / miss | 7.767 / 0.463 / 0.128 ms | 4.708 / 0.240 / 0.072 ms |
| shingle build / query | 4464.687 / 26.866 ms | 3117.825 / 14.318 ms |
| text build / query | 1914.019 / 3.343 ms | 1165.169 / 2.652 ms |
| semantic ensure / cold / warm / embed | 2727.711 / 50.950 / 38.651 / 35.623 ms | 2051.544 / 41.169 / 31.997 / 28.446 ms |

Automatic query medians:

```text
God demonstrated his love ...  66.494 ms
the Lord gives me strength ... 95.956 ms
Jesus wept                      2.735 ms
John 3:16                       0.774 ms
love 1                          7.198 ms
```

Presentation update median: `0.11 ms`. These differences are host/run variance, not evidence of a retrieval optimization. No performance improvement is claimed.

Memory measurements:

```text
corpus Python heap peak: 18.74 MB
semantic matrix:         91.05 MB
shingle index:           83.1 MB
```

After 120 searches the presentation/gate state remained bounded: zero gate claims, one retrieval row, zero live rows, zero detections; traced current allocation 19,807 bytes, peak 30,823 bytes. This does not imply a complete absence of all process-level allocations; it measures the audited state.

## 9. Final blocking assessment

### N197-B1 — first real QML row click selects but does not present

- **Boundary:** actual QML operator path.
- **Reproduction:** `love 1`; one real click on rendered `Luke 1:1` at `(360, 651)`.
- **Observed:** `selectedId=Luke.1.1`, `hasSelection=true`, presentation still `Genesis 1:1`, revision 0, no `presentManualRow` call.
- **Second click:** `presentManualRow` call; presentation `Luke 1:1`, revision 1.
- **Affected:** `qml/workspaces/BookSearchPanel.qml:onClicked`, `AppController.presentManualRow`, `WorkspaceState.selectRow/selectRetrieval`.
- **Likely cause:** row selection emits `rowsChanged` and invalidates the delegate's `modelData` before the following `presentManualRow` expression uses it.
- **Smallest correction:** capture the row before selecting, then present the captured row; or present before selecting. Add a single-click QML regression.

### N197-B2 — automatic presentation accepts a stale eligible row

- **Boundary:** automatic presentation after a newer request has completed.
- **Reproduction:** search `John 3:16`; save its eligible row; search `Psalms 23:1`; call `presentAutomatic(saved John row)`.
- **Observed:** returns true; presentation becomes John 3:16; `staleProtected=false`.
- **Affected:** `AppController.presentAutomatic`, row/request identity, `WorkspaceState` request lifecycle.
- **Cause:** automatic presentation checks only row kind and `autoEligible`; there is no request identity guard.
- **Smallest correction:** bind the row or the automatic call to the current accepted request and reject anything older. Keep manual presentation independent.

Neither defect has been implemented or worked around in this audit.

## 10. Non-blocking issues and explicit limitations

- **N197-B3 — `presentRow`/unknown-origin alias (high API-hardening gap):** `presentRow(ineligible)` returns true and presents; `_present_row(row, "not-an-origin")` returns true. Current QML uses the explicit manual route, but the compatibility alias and unknown origin are not fail-closed. The smallest correction is to remove the alias or require a valid explicit `PresentationOrigin`.
- **N197-B4 — forged automatic row (medium, direct malformed input):** `presentAutomatic` accepts a row with `autoEligible=True` and `reference="Bad 999:1"`. The real engine never emits that row, so it is not reachable through the current search path; it remains a validation gap.
- **Utterance revision:** no utterance ID or revision number exists. Request IDs are not revision ordering; an old request ID can be made active again. This is a documented future-ASR limitation, not an implemented acceptance.
- **NDI:** local sender/receiver loopback was verified. No display-receiver latency or remote visual parity is claimed.
- **Audit-deep:** still fails at `settingsNav` not visible; it is not reported as a pass.
- **Reliability:** 3 of 49 checks fail on offscreen 800×800 screen clamping; they are not reported as passes.
- **No external ASR:** no ASR integration was exercised.
- **No VSL A/B:** no parity claim is made.
- **QML message capture:** a Python `qInstallMessageHandler` deadlocked QML startup in the audit harness and was removed; QML findings use actual selection/presentation state, including a plain `AppController` probe, not message capture.
- **No production fixes:** no source, tests, QML, theme, renderer, resources, or output implementation was changed to make this report pass.

## Required final decision

NOT ACCEPTED — BLOCKING DEFECTS REMAIN
