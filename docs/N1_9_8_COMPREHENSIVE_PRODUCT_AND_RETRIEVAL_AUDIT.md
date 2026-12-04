# N-1.9.8 — Product and retrieval audit

This is the current product-wide audit of VSL's operator surfaces and Scripture
retrieval. It records what is implemented, what is verified and what remains
limited.

## 1. Scope

| Area | Surfaces |
|---|---|
| Shell | window, startup overlay, navigation, workspace modes |
| Scriptures | transcript, detections, live display, Bible browser, preview, output, queue |
| Themes | library, designer, inspector, import/export |
| Slides | deck list, preview, presentation |
| Alerts | composer, ticker, pause/stop/clear |
| Settings | Appearance, Scripture, Audio, Language, Help, feedback |
| Outputs | NDI, VSL Direct, HDMI, resolution, display |
| Retrieval | direct, shingle, text, semantic |
| Lifecycle | startup, output switching, shutdown |

## 2. Shell and navigation

The operator window has three workspace entries: Scriptures, Slides and Themes.
The toolbar exposes Outputs, Alerts, Help and Settings. Studio and Referrals are
removed; no dead navigation entry or placeholder page remains.

The startup overlay loads the QML tree, reports any missing component and closes
when the controller is ready. A missing component is a startup error, not a blank
panel.

## 3. Scriptures workspace

| Panel | Implementation |
|---|---|
| Transcript | streamed partial/final text, measured level meter, VAD state, device selector, Listen/Stop |
| Recent detections | retrieved rows with path, reference and confidence when available |
| Live display | current/past verse rows; click re-presents |
| Bible browser | book → chapter → verse; exact preview/present |
| Preview | shared `Slide`, 16:9 |
| Main Output | shared `Slide`, 16:9 |
| Queue | session queue; clear all; present |

The six demonstration passages remain the empty-search state. A submitted query
replaces the list with ranked retrieval results. Selecting a row previews it;
Enter or the present action sends it live.

A retrieved row is not a second presentation object. It becomes a `Verse` and
goes through the same `PresentationService` as a browsed passage.

## 4. Bible and translations

The bundled KJV corpus has 66 books, 1,189 chapters and 31,102 verses. ASV is
bundled as a public-domain translation. Other editions are imported from a
rights-cleared local file; the rights register records the licence.

Book/chapter/verse navigation is exact. An unavailable position is reported, not
replaced with a neighbour. Translation selection persists and is shared by
browsing, retrieval and presentation.

## 5. Themes and appearance

Five UI palettes and three workspace modes are independent of Scripture themes.
Scripture themes are versioned records with live propagation, user copies,
import and export. The inspector edits background, verse, reference and effects.

There is one renderer. Theme cards and output windows draw through the same
`Slide` and presentation state; there is no thumbnail-specific renderer.

## 6. Alerts and Slides

Alerts provide a scrolling or static message with colours, Scroll count,
pause/resume, Stop and Clear. The preview and output use the same ticker.
Closing the composer leaves an active alert on air.

Slides use the deck model and the shared canvas. A deck name is editable in the
header and persists. Slide authoring is separate from Scripture presentation and
does not create a second renderer.

## 7. Outputs

NDI, VSL Direct and HDMI are exclusive. Resolution is 720p–4K or a validated
custom size. Switching closes the old output before opening the new one; verse,
theme and BLACK/CLEAR survive. NDI transmits the configured broadcast canvas, not
the operator window.

## 8. Retrieval audit

| Check | Result |
|---|---|
| 66 canonical books parse | pass |
| Catalogue aliases resolve to intended book | pass |
| Rejected forms rejected | pass |
| Direct reference exact and no fallthrough | pass |
| Range cap 200 | pass |
| Retrieved/browsed presentation identity | pass |
| Missing semantic pack reported | pass |
| Ineligible candidate not presented | pass |
| Stale result rejected | pass |

The alias inventory is 269 raw entries, 262 unique catalogue spellings and 310
provenance records. The semantic matrix has 31,078 rows against 31,102 KJV
verses; the difference is reported by `alignment.py`, never filled.

Known environment limit: the semantic pack is optional. On a machine without it,
semantic tests skip or report `resources-missing`. The three semantic paraphrase
checks in `test_retrieval_n194_corrections.py` are environment-limited in that
case.

## 9. Lifecycle and shutdown

Startup verifies the ASR model before the speech path starts. A missing model or
runtime is an actionable error. Shutdown refuses new work, cancels model loads,
closes outputs and reaps the ASR server through its Job Object.

## 10. Verification

```bash
.venv/Scripts/python.exe -m pytest -q
.venv/Scripts/python.exe -m vsl --audit bench_out/audit
.venv/Scripts/python.exe -m vsl --audit-deep bench_out/audit_deep
.venv/Scripts/python.exe -m vsl --capture bench_out/captures
```

The pytest suite covers QML loading, navigation, Bible, translations, Alerts,
Slides, themes, output modes, NDI, retrieval, presentation, ASR and shutdown.
The audit and capture runs exercise real windows.

Display-dependent fidelity checks can fail on a smaller-than-reference display;
that is recorded as an environment limit, not a product failure.

## 11. Remaining gaps

- No human live-microphone or Nigerian sermon acceptance session.
- Semantic retrieval requires the optional pack.
- Native-rate anti-alias capture is available but not the default.
- Screen hot-plug and OS mode changes are not automated.
- A live NDI receiver is not attached in every run.
- The application does not bundle restricted Bible translations.
