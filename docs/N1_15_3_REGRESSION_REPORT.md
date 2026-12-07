# N-1.15.3 — Regression Report

## 1. Full automated suite

Command:

```bash
cd native-prototype
set -o pipefail
.venv/Scripts/python.exe -m pytest -q tests > bench_out/n1153_pytest_final.log 2>&1
echo pytest_exit=$? >> bench_out/n1153_pytest_final.log
```

Result (log: `bench_out/n1153_pytest_final.log`):

| Collected | Passed | Skipped | Failed | Exit |
|---:|---:|---:|---:|---:|
| 1,887 | 1,877 | 10 | 0 | 0 |

The collection total was independently confirmed by
`pytest --collect-only -q tests` (57 test files, sum 1,887). There were no
`FAILED` or `ERROR` lines. The suite includes the existing N-1.15.1 efficiency
tests and all prior application, ASR, reference, navigation, translation,
semantic, NDI, QML, workspace and lifecycle tests.

## 2. Targeted retention regression

Added to `tests/test_n110_asr.py`:

```text
test_coordinator_does_not_retain_metadata_for_finished_utterances
```

The test drives 250 distinct finalized utterances through the real
`StreamingRetrievalCoordinator` and requires:

```python
assert coordinator._requests == {}
assert len(coordinator._seen_revision) <= 1
assert len(coordinator._presented) <= 1
```

Before the source change it failed with `assert 250 <= 1` (log:
`bench_out/n1153_coordinator_before.log`). After the change it passes and
asserts that both `_seen_revision` and `_presented` are released, along with
all coordinator tests:

```text
pytest tests/test_n110_asr.py -k 'does_not_retain_metadata or coordinator'
9 passed
```

Log: `bench_out/n1153_coordinator_after.log`.

## 3. Sustained-use functional evidence

Both 10-minute runs exercised the production `AsrService._handle_raw` boundary
and completed with `workload.errors == []`.

| Check | Before | After |
|---|---:|---:|
| Final transcripts | 150 | 150 |
| Partial transcripts | 300 | 300 |
| Presentation revisions | 109 | 109 |
| Explicit references attempted / accepted | 14 / 12 | 14 / 12 |
| Translation switches successful | 11 / 11 | 11 / 11 |
| Lexical searches | 4 | 4 |
| Explicit semantic searches | 3 | 3 |
| NDI starts / stops | 2 / 2 | 2 / 2 |
| Output windows opened | yes | yes |
| Harness errors | `[]` | `[]` |

The two failed explicit references are the intentional missing-edition probes
`Acts 8:37` in NIV and Yoruba. In both cases the presentation reference was
unchanged (`Romans 8:1` before/after and `Psalms 23:1` before/after), so the
application did **not** silently substitute KJV text.

Translation switches covered all eight editions in the required order:
`nkjv → niv → nlt → esv → nasb → yoruba → igbo → kjv → nkjv → niv → kjv`.
Yoruba produced 18 non-ASCII characters at `Proverbs 3:5`; Igbo produced 10 at
`Psalms 23:1`. Those are evidence that the non-English edition text reached the
presentation path, not a claim that every diacritic in every verse was compared.

The transcript path exercised direct references, partial revisions, ordinary
sermon text, progressive references, corrections, invalid book names, invalid
chapters and number-only utterances. The adapter and navigation precedence
tests in the full suite cover the same policy boundaries.

## 4. What was not validated

- **Live microphone/audio capture:** the production Nemotron child was started
  normally and right context 1 was confirmed in its command line, but the
  deterministic test injected transcript events rather than microphone audio.
- **NDI receiver / HDMI sink:** the real NDI sender started, sent and stopped
  without errors, but no external receiver or display was available to verify
  decoded frames.
- **Browser manual presentation in the workload:** the harness action called
  `presentBibleVerse()` without previewing a row, so it returned `ok=False` in
  both runs. Existing browser manual-selection tests pass; the workload action
  was left unchanged to preserve identical before/after work.
- **Packaged installer:** the source launch was profiled; the packaged
  `VSL.exe` build was not rebuilt or run, per the no-installer constraint.
- **Sessions longer than 10 minutes:** not run. The observed 10-minute curve is
  bounded, but a longer soak would be required to make a multi-hour claim.

## 5. Functional impact of the fix

The change only removes coordinator dictionary keys after an utterance is
finished. Existing tests for request reuse, stale-revision rejection, one
presentation per utterance, stale request rejection, new-utterance
supersession and session replacement all pass. No transcript event, reference,
translation, presentation, search or NDI feature was removed or weakened.
