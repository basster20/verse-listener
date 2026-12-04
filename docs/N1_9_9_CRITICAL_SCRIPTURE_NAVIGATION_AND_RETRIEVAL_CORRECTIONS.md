# VSL N-1.9.9 — Critical Scripture Navigation and Retrieval Corrections

**Date:** 25 November 2026  
**Scope:** the six critical defects from the N-1.9.8 Comprehensive Product and Retrieval Audit  
**Decision:** **ACCEPTED — six critical corrections verified**  
**Machine-readable evidence:** `bench_out/n199_critical/`  
**Report:** `docs/N1_9_9_CRITICAL_SCRIPTURE_NAVIGATION_AND_RETRIEVAL_CORRECTIONS.md`

This phase repaired the six defects through the production controller, workspace, retrieval engine, QML delegate and final presentation boundary. It did not rebuild the corpus, retrieval, semantic resources or renderer.

---

## 1. Root cause of each defect

### N198-A1 — Manual Bible browser missing

The KJV corpus was complete, but there was no user-facing book/chapter/verse browser. The Scriptures book control was wired as an inert icon with no overlay or model behind it. There was no `BibleBrowser.qml`, no production browser model in `WorkspaceState`, and no browser-specific preview/present route. The corpus existed; the navigation interface did not.

### N198-A4 — `v` and `vs` lost the requested verse

`normalise_reference_text()` recognises the catalogued verse words (`verse`, `verses`, `vs`, `v`) only when the verse form rewrites them into `chapter:verse`. The abbreviations were also being consumed by the later generic verse-word removal after that rewrite had failed to apply, leaving a chapter-only string. The parser then correctly parsed the reduced query as chapter-only and returned verse 1. Whitespace around `:` was a separate parsing hole: `Psalm 32 : 11` was not normalised to a digit-colon-digit form.

The fix adds `vs` and `v` to the consumed verse forms only when followed by a number, keeps the long forms, collapses whitespace only when it occurs between digits and a colon, and retains the parsed `verse` component separately from the canonical reference.

### N198-A5 — Invalid verse silently replaced by another verse

`Corpus.resolve()` intentionally keeps historical nearest-neighbour/resolved-versification behaviour for display compatibility. The explicit-reference path used that tolerant lookup (or a mapping layer with the same assumption), so `Psalm 32:15` returned Psalm 32:11 and `John 3:99` returned John 3:36. The catalogued regex layer does not validate maxima, and no corpus validation step existed between parsing and lookup.

The fix adds corpus-backed validation in `_validate_parsed_reference()` and exact lookup through `Corpus.verse()` / the new `Corpus.resolve_exact()` on every manual reference path. `Corpus.resolve()` is deliberately unchanged for legacy versification display, but it is no longer used for explicit manual verse resolution.

### N198-A7 — Substituted verse received 100% confidence

The reference fast path assigned `CONFIDENCE_FAST_PATH` (1.0) whenever the parsed alias score was 1.0, without proving that the requested verse was the verse actually returned. A clamped/substituted record therefore inherited the certainty of the alias, and automatic eligibility was derived from that score. The result could be represented as a certain, eligible success even though the requested verse did not exist.

The fix defines `exact` as: score is 1.0 **and** the requested verse equals the resolved verse **and** every requested range end exists. Only that case receives 1.0 and automatic eligibility. Invalid verses produce no row, no confidence, no eligibility and no presentation change. A valid fuzzy reference keeps its uncalibrated evidence but receives `confidence=None` and `autoEligible=False`.

### N197-B1 — First QML click selected but did not present

The row handler in `BookSearchPanel.qml` called `workspace.selectRow(modelData)` first. Selection emits `rowsChanged`, which can reset the list model and destroy the delegate that is currently executing. The handler then used the now-invalid `modelData` for `presentManualRow(...)`; the presentation call could fail, and only a second click (on the rebuilt delegate) succeeded.

The fix captures an immutable `rowId` on the delegate before any state change, presents by that stable id through `App.presentManualRowById(rowId)`, and then performs selection. The controller re-reads the current row by id, so the selected row and presented row are necessarily the same candidate. Presentation is intentionally before selection because `selectRow()` can synchronously destroy the delegate and abort the remainder of the handler.

### N197-B2 — Older automatic candidate accepted after a newer search

`presentAutomatic()` checked `kind == "retrieval"` and `autoEligible == true`, but did not establish which request produced the candidate. The workspace request lifecycle existed, but the final automatic presentation boundary did not consult it. A saved John 3:16 candidate therefore remained presentable after a Psalms 23:1 search had replaced the accepted result.

The fix stamps every accepted retrieval row with the workspace-issued `requestId`, invalidates the accepted request when a new request begins, and makes `presentAutomatic()` re-read the current row and require the positive current request identity plus matching id, reference, text and eligibility. A missing request identity is a rejection, not a bypass. Manual selection remains independent: an operator may still present an older valid row by explicitly clicking it.

---

## 2. Files and functions changed

### Production

| File | Change |
|---|---|
| `src/vsl/retrieval/reference.py` | `VERSE_WORDS` includes `vs`/`v`; `normalise_reference_text()` rewrites them only when followed by digits and normalises whitespace around digit-colon-digit; new `_validate_parsed_reference()` validates chapter, verse and range against the corpus; `classify_reference()` returns distinct valid/invalid/unsupported/ambiguous/ordinary attempts; `resolve_reference()` uses exact lookup and returns `None` for invalid explicit references. |
| `src/vsl/retrieval/corpus.py` | New `resolve_exact()`; historical `resolve()` left intact and documented as the tolerant display/versification path. |
| `src/vsl/retrieval/engine.py` | `_reference()` uses the classified attempt, exact `store.verse()` lookup, exact-only confidence/eligibility, invalid `referenceStatus`/`referenceAttempt`, and attaches semantic/alias/corpus evidence to each produced row. |
| `src/vsl/application/workspace.py` | Request identity (`beginRequest`, `currentRequestId`, `isCurrentRequest`, `rowById`, `canPresentAutomatically`); accepted rows stamped with `requestId`; complete browser model (`bibleBooks`, `bibleChapters`, `bibleVerses`, `biblePreview`, `openBibleBrowser`, `selectBibleBook`, `selectBibleChapter`, `previewBibleVerse`, `selectedBibleRow`). |
| `src/vsl/application/app.py` | `presentManualRowById()`, `presentBibleVerse()`, `openBibleBrowser()`; hardened `presentAutomatic()` at the final boundary; manual presentation remains separate from automatic eligibility. |
| `qml/workspaces/BookSearchPanel.qml` | Stable delegate `rowId`; first click presents the captured candidate through `presentManualRowById` before selection. |
| `qml/workspaces/BibleBrowser.qml` | New manual browser: 66-book list with Testament sections and filter, chapter grid, verse list, preview, Present and Close. |
| `qml/Main.qml` | Instantiates the browser overlay and opens it from the Scriptures book control. |

### Tests and evidence

| File | Change |
|---|---|
| `tests/test_n199_critical.py` | 45 new tests covering the corpus, all 66 books, six chapter workflows, first/last navigation, invalid selections, 12 valid reference forms, 8 invalid forms, confidence/eligibility, first-click QML, stale/forged automatic candidates and manual exceptions. |
| `tests/test_retrieval_reference.py` | Old clamping expectations updated to the new rejection contract. |
| `tests/test_retrieval_n194_corrections.py` | Same correction to obsolete clamping assertions. |
| `src/vsl/bench/audit_deep.py` | Obsolete “book button is inert” step replaced with the N-1.9.9 contract: open the browser, verify it, close it, then verify history remains inert. No other assertion changed. |
| `bench_out/n199_critical/run_n199.py` | Evidence harness; corpus probe lookup corrected to `Corpus.verse()` before the final run. |

The working copy of `native-prototype/` is ignored by Git. Git status continues to show only the pre-existing `verse/` and `.gitignore` changes; no unrelated tracked work was overwritten.

---

## 3. Before and after

| ID | Before | After |
|---|---|---|
| N198-A1 | Book icon did nothing; no browser. | Book button opens a modal browser using the authoritative KJV corpus; 66 books, chapter counts, verse lists, preview and Present. |
| N198-A4 | `Psalm 32 vs 15` became `Psalm 32:1`; `Psalm 32 : 11` lost the verse. | All 12 tested forms, including `vs`, `v`, long `verse`, and whitespace variants, retain verse 11/16/4/21 exactly. |
| N198-A5 | `Psalm 32:15` → Psalm 32:11; `John 3:99` → John 3:36. | Both are rejected with the requested verse retained in the diagnostic; zero rows, zero substitution. |
| N198-A7 | Substituted Psalm 32:11 could carry 1.0 and eligibility. | Only an exact existing verse can carry 1.0/eligibility. Invalid has no confidence and no eligibility; fuzzy is uncalibrated and ineligible. |
| N197-B1 | First click selected Luke 1:1 but presentation stayed at the previous verse; second click was needed. | One real QML click selects and presents Luke 1:1; revision advances 1→2; alias/score evidence is preserved. |
| N197-B2 | Old John 3:16 auto candidate overwrote Psalm 23:1. | Old, missing-id, forged-id and wrong-request candidates are rejected at `presentAutomatic`; live state stays Psalm 23:1. Manual selection of the old row still works. |

---

## 4. Bible browser implementation and interactions

`BibleBrowser.qml` is a modal in the existing VSL visual language, built from the existing `Modal`, `Field`, `Button` and design tokens. It has three working columns:

1. **Books** — all 66 canonical books in biblical order, Old Testament/New Testament section headers, chapter count, selected state, and a live filter.
2. **Chapters** — only the selected book’s chapters, a scrollable grid, direct selection, and automatic reset to chapter 1 when the book changes.
3. **Verses** — every verse in the selected chapter, canonical number, exact corpus text, selected highlight, and a preview panel.

The footer contains **Present** and **Close**. Close and Escape both call `App.workspace.closeBibleBrowser()`. Reopening preserves the selected book/chapter. Selecting a verse only previews it; it does not present or change live output. Present calls `App.presentBibleVerse()`, which reads `selectedBibleRow()` and sends it through the existing `PresentationService`.

Interactions verified through QML and the production model:

- Open from the Scriptures book control.
- Select Genesis, Psalms, John, 1 Corinthians, Revelation and every other book programmatically.
- Select first/last chapter and first/last verse of the required chapters.
- Switch books and chapters repeatedly, including one-chapter Obadiah.
- Preview verse 11 of Psalm 32 after previewing another verse.
- Present after changing the selection.
- Invalid book/chapter/verse selection is refused.
- Close and reopen preserve state.
- Manual presentation works with semantic resources unavailable; the browser reads only the corpus.

Keyboard support is the existing modal Escape/Close path plus focusable filter and buttons. No separate roving arrow-key verse grid was invented; the catalogued navigation evidence did not establish one.

---

## 5. Corpus usage and integrity

There is still one authoritative corpus and one canonical verse identity.

`WorkspaceState` reads books, chapters and verses from `vsl.retrieval.corpus.corpus("kjv")`. Browser rows carry the corpus record id, book, chapter, verse, reference and text. No second database, index or text copy was created.

`corpus_integrity.json` reports:

- 66 books, 1,189 chapters, 31,102 verse records.
- 0 duplicate ids, 0 empty texts, 0 unresolved records.
- No chapter continuity problems; every chapter’s verse numbers are contiguous from 1.
- 31,102 presentation mappings checked, 0 mismatches.
- Key chapters: Genesis 1 = 31, Psalms 23 = 6, Psalms 32 = 11, John 3 = 36, 1 Corinthians 13 = 13, Revelation 22 = 21.
- Exact probe texts for Genesis 1:1, Psalms 23:1, Psalms 32:11, John 3:16, 1 Corinthians 13:4 and Revelation 22:21.

`bible_browser.json` proves all 66 books are navigable (`all66Navigable: true`), with canonical book order, 39 Old Testament and 27 New Testament books, all 17 numbered books, all six required chapter workflows, first/last checks, switching, invalid selection, manual presentation, close/reopen and semantic independence.

---

## 6. Exact reference parsing behaviour

The parser keeps these components separately:

- Original query (`rawQuery`).
- Resolved book (`book`, `canonicalBook`, `canonicalBookName`).
- Requested chapter and requested verse.
- Optional range end.
- Resolution status and reason.
- Canonical presentation reference.

The requested verse is never implemented from a default after parsing. `reference_parsing.json` records 12/12 valid forms parsing exactly:

`Psalm 32:11`, `Psalm 32 verse 11`, `Psalm 32 vs 11`, `Psalm 32 v 11`, `Psalm 32 : 11`, `Psalm 32: 11`, `John 3:16`, `1 Corinthians 13:4`, `Revelation 22:21`, numbered-book references, multi-digit chapters/verses, and chapter-only forms kept distinct from verse forms.

Whitespace is collapsed only where a digit-colon-digit separator is present, so ordinary prose punctuation is not rewritten. `vs`/`v` are consumed only when followed by a verse number. Ordinary speech containing “verse”, “v” or “vs” remains ordinary retrieval text; it is not forced into a reference.

`reference_resolution.json` verifies the parsed attempt against the corpus: 12/12 valid references are exact, 8/8 invalid references are rejected, and requested components remain available in the attempt.

---

## 7. Invalid-reference handling

`classify_reference()` distinguishes:

- `valid`
- `invalid`
- `invalid-numbered-book`
- `unsupported`
- `ambiguous`
- `ordinary`

An explicit invalid reference does not fall through to semantic/shingle/BM25 retrieval. `invalid_reference_protection.json` drives the real `AppController.searchScriptures()` path with live John 3:16 already presented. All six invalid fixtures (`Psalm 32:15`, `Psalm 32 vs 15`, `Psalm 32 v 15`, `Psalm 32:15-20`, `John 3:99`, invalid chapter/range variants) produce:

- 0 rows.
- No accepted detection.
- No live presentation change.
- A retained reason such as “verse 15 is not in Psalms 32 (last verse is 11)”.
- `allRejected`, `allRowsEmpty`, `allStateUnchanged`, `noDetection` all true.

`Psalm 32:11` remains valid because Psalm 32 has 11 verses. `John 3:16` remains valid because John 3 has 36.

---

## 8. Confidence and automatic eligibility

`confidence_eligibility.json`:

| Case | Result |
|---|---|
| Valid exact `John 3:16` | confidence 1.0, `matchQuality=exact`, `substituted=false`, eligible |
| Valid fuzzy `love 1` → Luke 1:1 | confidence `null`, fuzzy, `autoEligible=false` |
| Invalid `Psalm 32:15` | no row, confidence `null`, eligibility `null` |
| Invalid `John 3:99` | no row, confidence `null`, eligibility `null` |
| Invalid range | no row, confidence `null`, eligibility `null` |

Invalid references are never certain (`invalidNeverCertain`), never eligible (`invalidNeverEligible`), and fuzzy diagnostic results keep no fake certainty (`fuzzyNotCertain`). The catalogued fast-path 1.0 literal is used only when the exact requested verse exists. No calibration formula was invented and no scoring parameter was changed.

---

## 9. First-click QML presentation

`test_one_real_click_selects_and_presents_the_same_candidate` renders the real QML, searches `love 1`, captures the presentation revision, performs one `QTest.mouseClick` on the Luke 1:1 delegate, and verifies:

- Selected id is `Luke.1.1`.
- Presentation reference is Luke 1:1.
- Revision advanced 1→2 on that first click.
- No second click is required.
- Evidence is preserved: `rawQuery="love 1"`, alias `love`, canonical Luke, match score 0.17, fuzzy quality, no fake confidence, `autoEligible=false`.

`first_click_presentation.json` and `screenshots/first_click_luke1.png` record the same result. `test_qml_click_switches_between_different_candidates` covers selecting another candidate and rapid switching.

The implementation order is deliberate: capture `rowId` → `presentManualRowById(rowId)` → `selectRow(modelData)`. Moving selection first would recreate the original delegate-death race.

---

## 10. Stale automatic candidate protection

`stale_candidate_protection.json` uses the actual `AppController.presentAutomatic` boundary:

1. Search John 3:16; save the eligible row and its request id.
2. Search Psalms 23:1; the newer request becomes current.
3. Present Psalms 23:1; live reference becomes Psalms 23:1.
4. Attempt the old John row automatically.

The old row is rejected (`acceptedOld=false`), presentation remains Psalms 23:1, and no live state or detection is overwritten. Also rejected:

- Candidate with missing request identity.
- Forged payload with altered reference/text.
- Wrong request id.
- Ineligible current candidate.

Still allowed: manual presentation of the explicitly selected old John row (`oldManualAllowed=true`), because the stale rule governs automatic presentation only. `finalBoundaryEnforces=true` confirms the check is at the final controller boundary, not only in the workspace list.

Request lifecycle:

- A new request immediately clears the accepted request while in flight.
- Each accepted row is stamped by the workspace, not by the caller.
- Only the workspace’s current accepted/active request can pass the automatic boundary.
- Identical independent searches receive distinct ids.
- Re-entrant/older responses are discarded instead of overwriting newer state.

---

## 11. Semantic resource integrity

`semantic_resource_integrity.json`: all 8 protected files match their recorded SHA-256, including:

- `vectors/verses_mapsorted_f32.bin`
- `mappings/dual_embeddinggemma_map.json`
- `mappings/map.json`
- `mappings/dual_embeddinggemma_map_backup.json`
- `onnx_models/embeddinggemma/onnx/model_q4.onnx`
- `onnx_models/embeddinggemma/onnx/model_q4.onnx_data`
- `onnx_models/embeddinggemma/tokenizer.json`
- `onnx_models/embeddinggemma/tokenizer_config.json`

The semantic configuration remains 31,078 rows × 768 dimensions; RRF 60, top-k 50, candidate cap 20, `MIN_SCORE` 0.6. No semantic resource, alias table, matrix ordering or scoring parameter changed.

Manual browser rows carry `confidence=None`, `autoEligible=False`, `requestId=0`, `source="corpus"` and no manufactured `semanticId`/`semanticRow`/`semanticLabel`. Manual presentation therefore cannot fabricate semantic evidence.

---

## 12. Retrieval regression results

`retrieval_regressions.json` preserves the N-1.9.8 baseline and the known backlog:

- 12 current cases: direct 4/4, quotation 3/3, paraphrase 2/2, ordinary 2/3 (the two ordinary false positives are still visible diagnostic rows).
- N-1.9.8 baseline: 17/20 top-one, direct 9/9, quotation 5/5, paraphrase 3/3, 2 ordinary false positives, 8 eligible/1 ineligible/11 null.
- Ordinary-language BM25 rows remain unlabelled and ineligible.
- Non-direct paths remain ineligible for automatic presentation.
- Semantic status before `ensure` still reports `resources-missing`.
- Long quotations, ambiguous names and broad paraphrases remain backlog.

No scoring, alias, RRF, `MIN_SCORE`, semantic or eligibility change was made to improve the count. The two ordinary false positives (`the quick brown fox` → 1 Peter 4:5; `we will now take the offering` → Genesis 34:16) are recorded as still-open retrieval limitations, not passed cases.

---

## 13. Full test results

All of the following were executed and exited 0. Logs and machine-readable outputs are in `bench_out/n199_critical/`.

| Check | Result | Evidence |
|---|---|---|
| Full pytest | **667 passed, 0 failed, 0 errors, 0 skipped** | `pytest.xml`, `pytest.log` |
| `--fidelity` | **26/26 passed** | `fidelity/manifest.json`, `fidelity.log` |
| `--audit` | **76/76 passed** | `audit/ui_walkthrough.json`, `audit.log` |
| `--audit-deep` | **144/144 passed** | `audit_deep/interactive_audit.json`, `audit_deep.log` |
| `--ndi-verify` | **47/47 checks passed**, 11 received frames, 49 sender frames, 0 dropped | `ndi_verify/ndi_verify.json`, `ndi_verify.log` |
| `--reliability` | **49/49 passed** | `reliability/reliability.json`, `reliability.log` |

The pytest baseline was 622; the 45 new N-1.9.9 tests bring it to 667.

The deep audit originally contained an obsolete assertion that the book button was inert. That assertion is no longer valid: N-1.9.9 makes the button open the Bible browser. The step was replaced with the new contract (open browser, verify, close, then verify history remains inert); no other audit check or production assertion was weakened.

`--audit-deep` and `--reliability` were run on the normal Windows 1536×864 Direct3D11 screen. The old reliability result of 46/49 came from the three 1920×1080 cases being clamped by an 800×800 offscreen test screen; on the real screen all 49 pass. This is an environment correction, not a production change. Offscreen `--audit-deep` is not authoritative because its 800×800 screen collapses the toolbar and theme library before the checks run.

---

## 14. UI and output verification

Five real-UI screenshots were captured and visually inspected:

| Screenshot | Verified |
|---|---|
| `screenshots/bible_browser_genesis.png` | Browser open on Genesis 1; 66 books, 50 chapters, 31 verses. |
| `screenshots/bible_browser_psalm32_preview.png` | Psalms 32 has 11 verses; Psalm 32:11 previewed; live revision unchanged. |
| `screenshots/bible_browser_presented.png` | Present with Psalm 32:11; PresentationService revision 0→1. |
| `screenshots/bible_presented_psalm32.png` | Browser closed; workspace/output show Psalm 32:11, no placeholder. |
| `screenshots/first_click_luke1.png` | One click on Luke 1:1; selected and presented on that click. |

The screenshot manifest records viewport 1440×900 and the exact action, expectation and observed result for each image. Real QML click testing is in `tests/test_n199_critical.py` (`test_one_real_click_selects_and_presents_the_same_candidate`, `test_qml_click_switches_between_different_candidates`, `test_real_qml_browser_navigates_books_chapters_previews_and_presents`).

NDI verification did not merely inspect configuration: `ndi_verify.json` records received frames, a 1080p conversion at 1.45 ms and submit at 3.78 ms, zero sender drops, black/restore/theme frames and no extra output window. NDI, HDMI and VSL Direct code was not modified.

---

## 15. Remaining retrieval limitations

These are recorded as open work, not corrected in this phase:

1. **Ordinary-language false positives.** BM25 can return an unrelated verse for ordinary sermon language (`the quick brown fox`, `we will now take the offering`). These rows remain visible and ineligible.
2. **Non-direct automatic eligibility.** Only direct exact references are automatic candidates. Shingle, text and semantic results remain diagnostic/non-direct.
3. **Semantic status before lazy load.** `status()` can report `resources-missing` before `ensure()` has attempted a load.
4. **Quotation/paraphrase breadth.** Long quotations, ambiguous book names and broad paraphrases remain weaker than direct references.
5. **Manual browser keyboard model.** The browser supports filter typing, buttons, scrolling and Escape/Close; a dedicated arrow-key verse grid was not added because the catalogued evidence did not establish it.

No retrieval scoring or eligibility was expanded to hide these limitations.

---

## 16. Deferred improvements

Deferred to dedicated phases, as required:

- Slides implementation.
- Studio implementation.
- Alerts implementation.
- Nemotron/ASR integration.
- Broader retrieval-quality work: false-positive reduction, calibrated non-direct confidence, semantic readiness ordering, quotation/paraphrase expansion and an evidence-based eligibility decision.
- Any redesign of the overall Scriptures workspace, renderer, NDI, HDMI or VSL Direct.

The six critical corrections are complete and independently reproduced through the production or UI boundary. The remaining work is retrieval quality and the deferred product areas, not Scripture navigation correctness.

---

## Evidence index

All paths are relative to `native-prototype/bench_out/n199_critical/`.

- `corpus_integrity.json`
- `bible_browser.json`
- `reference_parsing.json`
- `reference_resolution.json`
- `invalid_reference_protection.json`
- `confidence_eligibility.json`
- `first_click_presentation.json`
- `stale_candidate_protection.json`
- `semantic_resource_integrity.json`
- `retrieval_regressions.json`
- `system_regression.json`
- `performance.json`
- `acceptance_summary.json`
- `screenshots/manifest.json` and five PNGs
- `pytest.xml`, `pytest.log`
- `fidelity.log`, `audit.log`, `audit_deep.log`, `ndi_verify.log`, `reliability.log`
- `fidelity/manifest.json`, `audit/ui_walkthrough.json`, `audit_deep/interactive_audit.json`, `ndi_verify/ndi_verify.json`, `reliability/reliability.json`
