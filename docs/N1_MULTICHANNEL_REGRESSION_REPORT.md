# N1 — Multichannel, Psalms/Sam and Yoruba: Regression Report

Environment:

* Windows 11, Python 3.13.7 (project `.venv`), pytest.
* Every test in this report is synthetic or uses the real corpus. No
  real-hardware or live-speech result is claimed.

## 1. Full suite (final code)

`python -m pytest tests -q -p no:cacheprovider -rfE`, on the final state of
every file changed for this brief:

| Collected | Passed | Skipped | Failed | Errors |
|---|---|---|---|---|
| 2,097 | 2,087 | 10 | 0 | 0 |

Exit code 0. The counts come from pytest's progress characters; this pytest
configuration prints no summary line.

The 10 skips are existing tests that need something this machine lacks:

* the Nemotron English model or the NeMo-Speech binary (`test_n110_asr`);
* the semantic pack, onnxruntime or tokenizers (`test_retrieval_semantic_resources`,
  `test_retrieval_book_aliases`, `test_retrieval_n194_corrections`,
  `test_retrieval_alignment`);
* the offscreen Qt platform's taskbar style (`test_outputs`);
* the installed-edition count (`test_retrieval_mapping`).

None was added or changed for this brief.

The earlier full run, made after Part A and before Parts B and C, collected
1,953 tests: 1,943 passed, 10 skipped and 0 failed. 2,097 − 1,953 = 144,
exactly the new Part B/C tests.

## 2. Focused runs

| Run | Result |
|---|---|
| `tests/test_n1190_multichannel_isolation.py` + the QML/channel files (5 files) | 95 passed |
| `tests/test_n1191_psalms_sam_and_yoruba_commands.py` | 144 passed |
| The 32 reference / translation / navigation / Follow / retrieval / ASR files (list below) | 1,487 collected: 1,478 passed, 9 skipped, 0 failed |
| The new file + voice-translation + Follow-natural + multilingual navigation, after the last parser change | 371 passed |

The 32 related files are:

* **Reference and natural calling:**
  - `test_n1104_reference_accuracy`
  - `test_n1122_natural_bible_calling`
  - `test_n1126_progressive_reference`
  - `test_n1126_manual_navigation_audit`
* **Translation and Follow:**
  - `test_voice_translation_commands`
  - `test_n1124_follow_natural_language`
  - `test_n1112_chapter_follow`
  - `test_n1111_multilingual_navigation`
* **ASR:** `test_n110_asr`
* **`test_n1110*`** (11 files)
* **`test_retrieval_*`** (12 files), including:
  - lexical;
  - semantic;
  - semantic resources;
  - alignment;
  - dispatch;
  - book aliases.

The 9 skips in that run are a subset of the full suite's 10 skips listed in
§1.

## 3. Behaviours protected by existing tests that still pass

* **Semantic and lexical retrieval:** `test_retrieval_semantic*`,
  `test_retrieval_lexical`, `test_retrieval_dispatch`.
* **Scripture Follow:**
  - `test_n1112_chapter_follow`, including
    `test_translation_switch_preserves_the_canonical_follow_cursor`;
  - `test_n1124_follow_natural_language`, including
    `test_translation_switch_preserves_follow_cursor_and_range`.
* **Manual operator authority:**
  - `test_n1126_manual_navigation_audit`;
  - `test_standalone_translation_preserves_reference_and_manual_control`.
* **Samuel classifier rejections:** "third samuel" and "my samuel" stay
  rejected, and "The first thing Samuel did was …" is not a reference
  (`test_n1122_natural_bible_calling`).
* **Translation commands:**
  - bare "Yuba" → Yoruba;
  - commentary naming an edition does not switch;
  - single-parse speed < 2 ms (`test_voice_translation_commands`).
* **Audio channel module:** `test_n1130_audio_channel_integration` and
  `test_n1160_audio_channel_hardening`.

## 4. Code review of every change

Each change was reviewed against the brief's constraints (Part G).

| Change | Review result |
|---|---|
| `devices.py`, `models.py`, `channel_analyzer.py` (Part A) | Reviewed in the Part A reports. The copy-detection mutation check fails the test as intended. |
| `channel_capture.py`, `capture.py`, `service.py`, `SettingsOverlay.qml` (Part A) | Reviewed in the Part A reports. A missing partial-block discard is caught at -24.7 dB. |
| `book_names._LEAD_IN_WORDS` (B) | Only reachable when the last word is sam/samuel. Earlier rejections are kept and tested. **Accepted exposure:** "We read Samuel 3 times" → Psalms 3, the same exposure every book name has. |
| `reference_context._spoken_book` (B) | Alias table first, classifier second. It only creates pending anchors, never a presentation. A stray "Samuel." final is a Psalms anchor that expires like any book anchor. |
| `translations.VARIANTS` + `COMMAND_ONLY_VARIANTS` (C) | No catalogue, name, abbreviation or corpus change. `resolve_spoken` is unchanged apart from the data. |
| `translation_commands` strict guard (C) | It applies to standalone utterances, loose leads and numbered non-reference suffix bodies. Bare "Yuba" keeps its pinned behaviour. |
| `translation_commands` grammar, "for", keep-current, spoken suffix (C) | **Found in review and fixed:** the first draft (a) ran the fuzzy matcher on every "and" split (3.1 ms per sermon sentence) and (b) ran it on every "… in …" sentence. Both are now gated by cheap checks (0.13–0.15 ms). The greedy suffix body changes one existing behaviour for the better: "Read in Genesis 1 in KJV" now selects KJV instead of nothing. |

## 5. Validation gaps

* **No real multichannel mixer interface.** Sustained real-hardware runs were
  skipped on the operator's instruction. On this laptop, the direct WDM-KS
  path read digital silence.
* **No live Nemotron speech for Sam/Samuel or Yuba/Yoga/Yuga.** The ASR
  spellings are taken from the brief.
* **No end-to-end run** combining a live channel switch with a spoken
  command.
* **Synthetic soak only.** It ran for 3 minutes at real-time cadence; no
  multi-hour run.

## 6. Not done

Nothing was committed, pushed, published or rebuilt, and the application
version is unchanged.
