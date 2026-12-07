# N-1.15.3 — Exact 10-minute sustained-use workload

**Harness:** `bench_out/n1153_sustained.py`  
**Run command (both baseline and after fix):**

```bash
cd native-prototype
PYTHONIOENCODING=utf-8 QT_QPA_PLATFORM=windows .venv/Scripts/python.exe \
  bench_out/n1153_sustained.py --out bench_out/n1153_<tag> --tag <tag> \
  --seconds 600 --sample 5
```

The run uses the real `AppController`, operator `qml/Main.qml`, production
Windows Qt Quick/RHI, the normal `AsrStartup` path, the real Nemotron
`nemo-speech.exe` child (right context 1), the real retrieval engine and the
existing NDI/output services.  Transcripts are injected through
`AsrService._handle_raw`, the same slot reached by the production
`AsrService.rawEvent` signal.  No reference parser, policy, coordinator,
navigation, workspace, presentation, translation or retrieval code is
bypassed.

## Timing

- Startup: QML shown, normal model readiness (baseline 5,122 ms), then a
  one-time KJV/semantic/first-paint warm-up. The warm-up is measured
  separately and is not part of the sustained-use slope.
- Activity clock starts after warm-up. Workload end is at 600.2 s of the
  activity clock; idle samples follow at +10 s and +30 s, then shutdown.
- 150 utterances, 300 partial events, 150 final events (450 transcript
  events), one utterance every 4 s beginning at 2 s.
- Each utterance: partial 1 at t, partial 2 at t+0.9 s, final at t+2.0 s.
  Partial 1 is the first 55% of words; partial 2 is the first 82% (with
  `...` appended by the test harness only to make the unfinished hypothesis
  explicit). The final is the exact full line below.
- Sequence numbers are deterministic: `utterance_index * 10 + 0/1/2`; the
  same session id is used for the whole run.
- The 48-line cycle is repeated three times and then the first six lines
  again, reaching 150 finals.

## Exact transcript cycle

| # | Final transcript | First partial | Second partial |
|---:|---|---|---|
| 1 | Open John chapter three verse sixteen. | Open John chapter ... | Open John chapter three |
| 2 | For God so loved the world. | For God so ... | For God so loved |
| 3 | Go to Romans chapter eight verse twenty-eight. | Go to Romans ... | Go to Romans chapter eight |
| 4 | Open Psalm twenty-three. | Open ... | Open Psalm |
| 5 | Take me to First Corinthians thirteen verse four. | Take me to First ... | Take me to First Corinthians thirteen |
| 6 | Now open Matthew chapter five verse nine. | Now open Matthew ... | Now open Matthew chapter five |
| 7 | Go back to John three sixteen. | Go back to ... | Go back to John |
| 8 | Open Genesis chapter one verse one. | Open Genesis chapter ... | Open Genesis chapter one |
| 9 | Turn with me to Isaiah chapter forty-one verse ten. | Turn with me to ... | Turn with me to Isaiah chapter forty-one |
| 10 | Philippians chapter four verse thirteen. | Philippians chapter ... | Philippians chapter four verse |
| 11 | Jeremiah chapter twenty-nine verse eleven. | Jeremiah chapter ... | Jeremiah chapter twenty-nine verse |
| 12 | Proverbs chapter three verse five. | Proverbs chapter ... | Proverbs chapter three verse |
| 13 | Matthew chapter eleven verse twenty-eight. | Matthew chapter ... | Matthew chapter eleven verse |
| 14 | Hebrews chapter eleven verse one. | Hebrews chapter ... | Hebrews chapter eleven verse |
| 15 | Open Psalm twenty-three verse one. | Open Psalm ... | Open Psalm twenty-three verse |
| 16 | Open John chapter three verse sixteen. | Open John chapter ... | Open John chapter three |
| 17 | Go to Romans chapter eight verse twenty-eight. | Go to Romans ... | Go to Romans chapter eight |
| 18 | Open Revelation chapter twenty-one verse four. | Open Revelation chapter ... | Open Revelation chapter twenty-one |
| 19 | Open Acts chapter eight verse thirty-seven. | Open Acts chapter ... | Open Acts chapter eight |
| 20 | Open First John chapter four verse eight. | Open First John ... | Open First John chapter four |
| 21 | Open Second Timothy chapter one verse seven. | Open Second Timothy ... | Open Second Timothy chapter one |
| 22 | Open Song of Solomon chapter two verse one. | Open Song of Solomon ... | Open Song of Solomon chapter two |
| 23 | Open Malachi chapter two verse five. | Open Malachi chapter ... | Open Malachi chapter two |
| 24 | Open Matthew chapter five verse nine. | Open Matthew chapter ... | Open Matthew chapter five |
| 25 | Let us pray. | Let ... | Let us |
| 26 | Amen. | Amen. | Amen. |
| 27 | The Lord is my shepherd. | The Lord ... | The Lord is my |
| 28 | Open John chapter three. | Open John ... | Open John chapter |
| 29 | Verse sixteen. | Verse sixteen. | Verse sixteen. |
| 30 | Open Romans eight. | Open ... | Open Romans |
| 31 | Verse twenty-eight. | Verse twenty-eight. | Verse twenty-eight. |
| 32 | Take me to Psalm one hundred nineteen verse one hundred five. | Take me to Psalm one hundred ... | Take me to Psalm one hundred nineteen verse one |
| 33 | Open Titus chapter two verse thirteen. | Open Titus chapter ... | Open Titus chapter two |
| 34 | Open James chapter one verse two. | Open James chapter ... | Open James chapter one |
| 35 | Open First Peter chapter five verse seven. | Open First Peter ... | Open First Peter chapter five |
| 36 | Open John chapter ninety-nine verse one. | Open John chapter ... | Open John chapter ninety-nine |
| 37 | Open Hezekiah chapter one verse one. | Open Hezekiah chapter ... | Open Hezekiah chapter one |
| 38 | Open chapter three verse sixteen. | Open chapter ... | Open chapter three verse |
| 39 | Ninety-nine. | Ninety-nine. | Ninety-nine. |
| 40 | Open John chapter three vast sixteen. | Open John chapter ... | Open John chapter three |
| 41 | Go to Romans chapter eight verse twenty-eight. | Go to Romans ... | Go to Romans chapter eight |
| 42 | Open Psalm twenty-three. | Open ... | Open Psalm |
| 43 | Open Matthew chapter five verse nine. | Open Matthew chapter ... | Open Matthew chapter five |
| 44 | For God so loved the world. | For God so ... | For God so loved |
| 45 | Open Revelation chapter twenty-one verse four. | Open Revelation chapter ... | Open Revelation chapter twenty-one |
| 46 | Take me to First Corinthians thirteen verse four. | Take me to First ... | Take me to First Corinthians thirteen |
| 47 | Open Genesis chapter one verse one. | Open Genesis chapter ... | Open Genesis chapter one |
| 48 | Open Psalm twenty-three verse one. | Open Psalm ... | Open Psalm twenty-three verse |

The six-cycle prefix for the 150th final is lines 1–6 above; the full 48-line
cycle is used for finals 1–144. Event `segment_id` is `utterance_index + 1`
and the run session is `n1153-baseline` / `n1153-after`.

## Exact action sequence

Actions are interleaved with the transcript finals at the times below.
`outputs_open` opens both production output windows; the hidden broadcast
canvas remains available for NDI throughout.

| t (s) | Action |
|---:|---|
| 8.0 | reference John 3:16 |
| 15.0 | outputs_open |
| 20.0 | next |
| 32.0 | previous |
| 44.0 | translation nkjv |
| 56.0 | reference Romans 8:28 |
| 68.0 | search do not be anxious about anything |
| 80.0 | long Psalm 23:1-6 |
| 92.0 | next_chapter |
| 104.0 | previous_chapter |
| 116.0 | translation niv |
| 120.0 | missing Acts 8:37 |
| 128.0 | reference Acts 8:36 |
| 140.0 | browser ('Isaiah', 41) |
| 152.0 | follow_start |
| 164.0 | follow_pause |
| 176.0 | follow_resume |
| 188.0 | follow_stop |
| 200.0 | go_back |
| 212.0 | search God demonstrates his own love toward us |
| 224.0 | translation nlt |
| 236.0 | reference Matthew 5:9 |
| 248.0 | next |
| 260.0 | translation esv |
| 272.0 | semantic The Lord is my shepherd |
| 284.0 | translation nasb |
| 296.0 | ndi_stop |
| 308.0 | ndi_start |
| 320.0 | translation yoruba |
| 332.0 | reference Psalm 23:1 |
| 344.0 | missing Acts 8:37 |
| 356.0 | translation igbo |
| 368.0 | reference Psalm 23:1 |
| 380.0 | search do not be anxious about anything |
| 392.0 | translation kjv |
| 404.0 | reference John 3:16 |
| 416.0 | next |
| 428.0 | translation nkjv |
| 440.0 | semantic God demonstrates his own love toward us |
| 452.0 | translation niv |
| 464.0 | reference Romans 8:28 |
| 476.0 | next_chapter |
| 488.0 | previous |
| 500.0 | outputs_close |
| 512.0 | translation kjv |
| 524.0 | reference Psalm 23:1 |
| 536.0 | search do not be anxious about anything |
| 548.0 | semantic The Lord is my shepherd |
| 560.0 | reference John 3:16 |
| 572.0 | next |
| 584.0 | long Psalm 23:1-6 |

## Translation sequence

`nkjv → niv → nlt → esv → nasb → yoruba → igbo → kjv → nkjv → niv → kjv`

The first translation switch is at 44 s. Each switch goes through
`AppController.setBibleTranslation`; it does not preload all editions. The
verse display path is requested before any lexical/shingle index is built,
preserving the verse-first behaviour.

## Presentation and output sequence

- Spoken and explicit references exercise `John 3:16`, `Romans 8:28`,
  `Psalm 23:1-6`, `Acts 8:36/37`, `Matthew 5:9`, `Isaiah 41`, `Psalm 23:1`,
  `Proverbs 3:5` and `Genesis 1:1` (full list in the action table).
- Next/previous verse, next/previous chapter and go-back are exercised.
- NDI starts at 6.7 s, stops at ~296 s, starts again at ~308 s and stops at
  workload end. Both output windows open at 15 s and close at 500 s.
- Four lexical searches and three explicit semantic searches are run.
- Verse presentation revisions: 109 in both runs (the presenter never
  advances for an ineligible row).

## Determinism and limitations

- No microphone, no external NDI receiver and no HDMI sink were available;
  the real NDI runtime starts/sends/stops, but receiver delivery and audio
  capture are unvalidated.
- The browser action in this harness calls `presentBibleVerse()` without
  first previewing a row, so it records `ok=False` in both runs. Manual
  presentation is covered by the automated browser tests; this action is
  retained unchanged so both memory runs have identical work.
- The operator view is a real visible Windows Qt Quick window; the hidden
  broadcast renderer is the production renderer, not an offscreen
  replacement.
