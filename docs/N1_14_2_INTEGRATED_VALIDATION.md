# N-1.14.2 — Integrated validation

**Milestone:** N-1.14.2, Parts D and E
**Scope:** native prototype (`native-prototype/`), Windows x64, Python 3.13.7,
PySide6 6.12.0
**Date:** 2026-12-04

## 1. What was validated

Three changes were implemented together and then tested as one application:

* **A** — five recovered English translations (ESV, NASB, NIV, NKJV, NLT)
  converted into the existing corpus format and registered in the existing
  catalogue;
* **B** — Install-from-file no longer aborts the process (QML `FileDialog` +
  off-thread validation) and no longer lists a bogus `<id>.meta` entry;
* **C** — the loading screen reports explicit startup phases with measured
  readiness marks, driven by the real Nemotron runtime.

## 2. Focused tests

`tests/test_n1142_recovery_and_startup.py` — 31 tests, all passing:

```
.venv/Scripts/python.exe -m pytest tests/test_n1142_recovery_and_startup.py -q
...............................                                          [100%]
```

| Area | Test |
|---|---|
| Corpus discovery | `test_every_recovered_translation_is_discovered` |
| Identity/statistics (×5) | `test_recovered_corpus_matches_the_canonical_identity[esv/nasb/niv/nkjv/nlt]` |
| Unicode (×5) | `test_recovered_corpus_keeps_unicode_and_diacritics[…]` |
| Absent verses | `test_absent_verses_are_reported_and_never_fabricated` |
| Existing translations | `test_existing_translations_are_untouched` |
| Catalogue metadata | `test_catalogue_records_source_and_edition_for_every_recovered_translation` |
| Switching | `test_workspace_switches_to_a_recovered_translation_and_keeps_the_reference` |
| Import pipeline | `test_stage_file_validates_without_touching_the_registry` |
| Rejections (×4) | `test_malformed_files_are_rejected_with_a_message[…]` |
| Duplicates | `test_duplicate_verse_references_are_rejected`, `test_duplicate_import_replaces_without_failing` |
| Paths | `test_unicode_path_with_spaces_installs` |
| Crash guard | `test_the_application_never_constructs_a_widget_dialog` |
| Cancel / failure | `test_empty_selection_is_a_no_op`, `test_failed_import_keeps_the_application_usable` |
| Live list refresh | `test_successful_import_refreshes_the_list_without_a_restart` |
| Startup states | `test_startup_reports_real_states_and_measured_marks`, `test_startup_shows_streaming_phase_while_it_initializes` |
| No timer | `test_startup_has_no_fixed_delay` |
| Failure/retry | `test_startup_failure_is_truthful_and_retryable` |

## 3. Full suite

```
.venv/Scripts/python.exe -m pytest -q          # logs/n1_14_2_full_suite_2.log
1746 tests collected — 1733 passed, 9 skipped, 4 failed
```

(The run's final count line was not emitted by this terminal; the counts above
come from the collected total and the per-test progress markers, which show 4 `F`
and 9 `s`.)

### The 4 failures are pre-existing and unrelated

| Failing test | Evidence it is not caused by this milestone |
|---|---|
| `test_retrieval_book_aliases.py::test_spoken_variants_resolve_with_their_own_provenance[abakuk]` | The alias `"abakuk"` already exists in `assets/bible/book_aliases.json` (dated 2026-12-02), so the catalogue table wins over `spoken_variants.ADAPTATIONS` and the provenance is `catalog:table`. No file touched by this milestone participates in alias provenance. |
| `test_retrieval_book_aliases.py::test_engine_reports_an_adaptation_as_an_adaptation` | Same root cause as above. |
| `test_retrieval_semantic_resources.py::test_manifest_matches_the_versioned_fixture` | The installed semantic map is 3,078,838 bytes (2026-12-04 14:50, before this milestone) while the fixture records 13,016,978; the environment carries a different semantic pack build. |
| `test_retrieval_semantic_resources.py::test_pack_version_is_recorded` | The same pack build reports no `pack_id` in its manifest. |

The semantic failures concern the licensed semantic pack's manifest, not code
changed here; this milestone explicitly does not touch semantic retrieval. They
should be resolved by restoring the fixture-matched semantic pack.

### Tests adjusted because the product changed

| Test | Change |
|---|---|
| `test_n1110_product_expansion.py::test_two_public_domain_translations_are_available` | NIV is now `status: "installed"` (corpus present) **and** still `rights_status: "awaiting-authorization"` |
| `test_n1111_multilingual_navigation.py::test_required_translations_and_languages_are_accounted_for` | same |
| `test_n1111_multilingual_navigation.py::test_unavailable_translation_is_explained_without_switching` | used NIV as the "not installed" example; now uses catalogue-only `web` (still not installed) |

## 4. Bible translation integration

* All five recovered editions appear in `bibleTranslationOptions` and
  `bibleTranslationCatalog` (10 installed corpora: KJV, ASV, ESV, NASB, NIV,
  NKJV, NLT, OYCB, BIUO, BSRK).
* Book/chapter/verse navigation: 66 books, 1,189 chapters per edition; `Psalms`
  has 150 chapters; chapter 1 starts at verse 1 everywhere.
* Translation switching keeps the selected reference: KJV → NKJV keeps
  `John 3:16`, the text changes, and switching back to Yoruba keeps it too.
* Unicode: typographic quotes/apostrophes survive; no `U+FFFD` anywhere.
* Absent verses are reported, not fabricated: ESV omits Matthew 17:21, so an
  exact lookup fails and the catalogue note states the count (17).
* KJV, ASV, Yoruba, Igbo and Hausa are unchanged and still load.

## 5. Importer

| Scenario | Observed |
|---|---|
| Valid file | installed, listed immediately, selectable without restart (`freshimport`) |
| Unsupported (JSON array) | "the file is not a JSON object" |
| Corrupt JSON | "Could not read the JSON corpus: …" |
| Empty file | "Could not read the JSON corpus: …" |
| Unicode + spaces in path | installed |
| Cancelled/empty selection | no-op, no message, no state change |
| Duplicate import | succeeds, same id, one entry |
| Import while running | worker thread; button disabled and shows "Validating…"; UI responsive |
| Missing file | error toast; app stays on KJV and usable |

No import scenario terminated VSL in any run.

## 6. Nemotron startup

Full measurements are in `docs/N1_14_2_NEMOTRON_STARTUP_READINESS.md`. Summary of
two real runs on this machine:

* loading screen visible from `STARTING` through `LOADING_MODEL` and
  `INITIALIZING_STREAMING`;
* READY only after `/ready` + `streaming: true` model + a real
  `session.created`/`session.updated` handshake;
* READY at **6.9 s warm / 11.5 s with the model hash recomputed**;
* overlay fully gone **~0.29 s after READY** (its 280 ms fade);
* exactly one `nemo-speech` process throughout, the same pid after Listen;
* Listen returns in **11–18 ms** into `phase = listening`, no model load;
* `ensure_server()` again on the ready server takes **4–12 ms**.

## 7. Packaging

A PyInstaller build was produced from the unmodified spec
(`dist/n1142-check`, removed after the check):

* `dist/n1142-check/VSL/_internal/assets/bible/` contained all 10 corpora;
* with `sys._MEIPASS` pointed at `_internal` (exactly what PyInstaller sets when
  frozen), the frozen asset-root code discovered
  `['asv','esv','hausa','igbo','kjv','nasb','niv','nkjv','nlt','yoruba']`
  and loaded NIV as 66 books / 1,189 chapters / 31,087 rows;
* all five new corpora were byte-identical (SHA-256) to the source files;
* nothing in the runtime code references the Pewbeam directory.

## 8. Regression areas covered by the suite

Bible manual navigation, progressive spoken reference accumulation, semantic
retrieval and KJV→Yoruba/Igbo mapping, Nemotron streaming transcription
configuration (`RNNT_RIGHT_CONTEXT=1` still asserted by
`test_server_command_uses_english_model_right_context_and_cpu_threads`), audio
device/channel selection, NDI and output modes (`test_ndi.py`, `test_outputs.py`),
shutdown/process cleanup (`test_n1110h_process_lifecycle.py`), theme persistence
(`test_store.py`, `test_theme_model.py`), and QML loading for the real windows
(`test_qml_loads.py`).

## 9. Limitations

* The file chooser itself was not clicked through: tests drive
  `installTranslationFromPath` with real `file:///` URLs, and QML loading of the
  dialog was checked by `test_qml_loads.py`. A native dialog cannot be driven
  headlessly here.
* Startup was measured with the operator window on Qt's offscreen platform, so
  the timings exclude GPU compositing but include the real QML load, wallpaper
  analysis, model load and streaming handshake.
* Nothing was published: no release, no installer and no site were produced from
  this milestone, and the recovered copyrighted editions remain uncleared in the
  catalogue (`rights_status` unchanged).

## 10. Files changed

| File | Change |
|---|---|
| `scripts/import_bible_corpora.py` | **new** — Pewbeam → VSL corpus converter with validation/report |
| `scripts/measure_startup_readiness.py` | **new** — real startup measurement |
| `assets/bible/esv.json`, `nasb.json`, `niv.json`, `nkjv.json`, `nlt.json` | **new** — recovered corpora |
| `assets/bible/SHA256SUMS` | regenerated (10 corpora) |
| `src/vsl/retrieval/corpus.py` | ignore `*.meta.json` sidecars when listing translations |
| `src/vsl/retrieval/translations.py` | catalogue entries for the five editions; `install_file` split into `stage_file` + `register` |
| `src/vsl/application/app.py` | QML-driven, off-thread `installTranslationFromPath`; widget dialog removed |
| `src/vsl/asr/startup.py` | explicit phases, measured timeline, overlay-dismissal mark |
| `qml/panels/SettingsOverlay.qml` | Qt Quick `FileDialog`, busy-aware install button, honest catalogue copy |
| `qml/StartupOverlay.qml` | stage-accurate status text; reports dismissal |
| `tests/test_n1142_recovery_and_startup.py` | **new** — 31 tests |
| `tests/test_n1110_product_expansion.py`, `tests/test_n1111_multilingual_navigation.py` | assertions updated for the new install state |

## 11. Reproduce

```
.venv/Scripts/python.exe scripts/import_bible_corpora.py --report logs/n1_14_2_corpora.json
.venv/Scripts/python.exe -m pytest tests/test_n1142_recovery_and_startup.py -q
.venv/Scripts/python.exe scripts/measure_startup_readiness.py
.venv/Scripts/python.exe -m pytest -q
```
