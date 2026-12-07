# LVX 2.0.0 — Feature Inventory

This inventory describes the application as built at source revision
`20647691633aadb3c24ab62926d92933e5307404`. It is derived from the source,
tests, QML and packaging configuration, not from older VSL documentation.

## 1. Identity and platform

| Item | Value |
|---|---|
| Product name | LVX |
| Version | 2.0.0 |
| Executable | `LVX.exe` |
| Installer | `LVX-Setup-2.0.0-x64.exe` |
| Portable | `LVX-Portable-2.0.0-x64.zip` |
| Runtime | Python 3.13.7, PySide6, Qt Quick/QML |
| Platform | Windows x64; Windows 11 validated |
| Network | Not required for recognition, retrieval or presentation |
| Internal package | `vsl` (compatibility name, not user-facing) |

## 2. Speech recognition

- Local NVIDIA Nemotron English 0.6B streaming model, Q8_0 GGUF, bundled.
- Nemotron runtime bundled under `_internal/runtime/nemo-speech`.
- Live microphone capture through `sounddevice`/PortAudio.
- Voice activity detection and stable-partial handling.
- CPU speech acceleration by default; optional NVIDIA GPU selection with CPU
  fallback.
- Input volume, noise cancellation and a one-second input test.
- Readiness and failure states surfaced in the UI; model loads from the bundle,
  not from a development environment.

## 3. Bible reference recognition

- Explicit references in spoken and written forms: `John 3:16`,
  `John chapter 3 verse 16`, `Romans chapter 8`, `Genesis 24 start from verse
  33`.
- Whole-utterance bare verse numbers (`7`).
- Progressive/partial reference hypotheses.
- Spoken numbers, including `Psalm two two` and tested digit runs.
- Book aliases and common ASR variants.
- Deterministic Psalms / Sam / Samuel rules:
  - bare `Sam` / `Samuel` → Psalms (documented fallback);
  - `First/Second Samuel` → 1/2 Samuel;
  - `third Samuel`, `my Samuel` and prose rejected.
- Split references and spoken reference lists.
- Out-of-range chapters and verses are rejected, not clamped.
- Invalid references leave the current display unchanged.
- Auto/Manual arbitration shared by explicit and semantic paths; manual
  navigation takes precedence.

## 4. Retrieval

### Semantic

- ONNX embedding model with tokenizer and vector map bundled in `semantic/`.
- 31,078 semantic verse rows.
- Auto mode compares real cosine similarity to the Auto-send threshold
  (default 70%) and requires a three-point lead over the next different verse.
- Manual mode lists up to five candidates.
- Displayed confidence is the real match value.
- Weak paraphrases below the floor produce no automatic result.
- Live sermon transcripts do not fall back to lexical search.

### Lexical

- BM25-style lexical retrieval for typed searches.
- Reference-aware dispatch: explicit references bypass free-text ranking.
- Corpus loading for all ten editions.
- Alignment and mapping between editions for the same canonical verse.

## 5. Scripture Follow

- Anchored to a declared chapter; does not silently follow across chapters.
- Advances from the text actually read using local, small-jump, large-jump and
  out-of-range confidence thresholds.
- Stable partials may advance; a final transcript is authoritative and cannot
  advance the same utterance twice.
- Range tracking with **Range complete**.
- Pause, resume, stop and continue.
- Manual override and reacquisition.
- Translation changes preserve the followed position.
- A new chapter declaration starts a new Follow session.
- Per-utterance coordinator metadata is released when the utterance finishes.

## 6. Bible editions

Ten bundled editions, all selectable manually and by voice:

| Edition | Abbreviation | Language |
|---|---|---|
| King James Version | KJV | English |
| American Standard Version | ASV | English |
| New King James Version | NKJV | English |
| New International Version | NIV | English |
| New Living Translation | NLT | English |
| English Standard Version | ESV | English |
| New American Standard Bible | NASB | English |
| Biblica Open Yoruba Contemporary Bible | OYCB | Yoruba |
| Biblica Baịbụlụ Nsọ nʼIgbo Ndị Ugbu a | BIUO | Igbo |
| Biblica Buɗaɗɗen Littafi Mai Tsarki | BSRK | Hausa |

Switching keeps the current book/chapter/verse. An absent verse is reported; no
other edition is substituted. Settings → Language can validate and install a
user-supplied JSON corpus and can remove imported editions. Bundled editions
cannot be removed.

## 7. Voice commands

### Navigation

- Open a book: “Open John”, “Go to First Corinthians”, “Turn to Second Timothy”.
- Chapter: “Go to chapter 7”.
- Verse: “Verse seven”, “Give me verse 7”, bare “7”.
- Full reference: “John 3:16”, “John chapter 3 verse 16”, “Romans chapter 8”.
- Next/previous verse and next/previous chapter.
- “Go back” / “Previous” returns to the previous navigation position.

### Translation

- Edition names and abbreviations on their own.
- Natural forms: “Switch to Yoruba”, “Change the Bible to NIV”, “Use the ESV”,
  “Make it NLT”, “I want the Igbo Bible”, “Show this verse in Hausa”.
- Combined: “Use NIV for Romans 8:28”, “Switch to Yoruba and open John 3:16”,
  “Change to Yoruba and continue from the current verse”.
- Biblica names OYCB/BIUO/BSRK.
- ASR variants such as “Yoroba”, “Yuba”, “Yoga Bible”, “Yuga” inside a
  selection command; a bare “yoga” in ordinary speech does not switch.

### Follow

- Start/begin following, including reading declarations with a range.
- Pause, resume, stop and “continue reading”.

### Custom

- Up to 50 exact phrases bound to Next/Previous verse, Next/Previous slide or
  Switch translation.
- Whole-utterance matching, optional “please”.
- Built-in commands take precedence.

Commands run on a final transcript or a stable standalone hypothesis and never
rewrite the transcript.

## 8. Audio capture and routing

- One Windows input device per session.
- Production input channel selection on multichannel interfaces.
- Per-channel meters during channel testing and listening.
- Activity, silence, clipping and selected-state reporting.
- Live channel switching in 100 ms blocks; no mixing of old and new channel.
- Stale packets dropped; converter and noise gate reset on switch.
- Copied/mixed channel detection at correlation ≥ 0.999, shown as
  “Same as Ch N” with a remedy.
- Device or channel changes refused while capture/testing owns the stream.
- Input volume and noise cancellation before transcription.
- No modification of Windows sound settings.

## 9. Presentation and outputs

- Operator preview and Main Output at 16:9.
- Presentation state: one authoritative reference/slide on air.
- **LIVE**, **BLACK** and **CLEAR** controls.
- Output modes: Disabled, NDI, LVX Direct Output, HDMI.
- One canvas resolution shared by output modes.
- NDI sender with default source name `HOSTNAME (LVX)`; operator-typed names
  preserved; old default `VSL` migrated to `LVX`.
- LVX Direct Output and HDMI windows.
- Output HUD and dot grid options.
- Measured latency display.
- Alerts overlay with scrolling ticker, independent of the Scripture state.
- Theme Designer: solid/gradient/image/pattern backgrounds, typography,
  reference styling, live propagation, import/export.
- Slides workspace: decks, slides, preview, live update, LIVE badge,
  next/previous, empty-slide skipping, presenter keys, confirmed deletion.
- Queue, recent detections and history.

## 10. Settings and persistence

Six settings pages:

1. **Appearance** — operator theme, workspace mode, density.
2. **Scripture** — semantic Auto/Manual, threshold, explicit Auto/Manual,
   translation, dot grid, HUD, latency, display list, renderer.
3. **Audio** — microphone, production channel, volume, level, tests, speech
   acceleration, Windows enhancement advice, noise cancellation, custom
   commands.
4. **Language** — primary translation, validated corpus installation,
   catalogue and notices.
5. **Help** — shortcuts, About LVX, version, renderer, modules.
6. **Send feedback** — bug/feature/general report, optional diagnostics,
   **Open GitHub issue**.

Settings persist under `%LOCALAPPDATA%\LVX\LVX`. On first LVX launch, settings
are copied once from `%LOCALAPPDATA%\VSL\VSL`; the old folder is retained.
Speech-model and log folders under `%LOCALAPPDATA%\VSL` remain compatible.

## 11. Diagnostics and lifecycle

- Startup overlay with model readiness and failure detail.
- Feedback report composition with optional diagnostics.
- Bounded caches and retrieval source caching.
- Shutdown waits for owned speech, output and NDI workers.
- Normal close leaves no LVX or Nemotron process.
- `--screens`, `--bench-retrieval` and diagnostic probes are available for
  verification but are not part of the operator workflow.

## 12. Deliberately not present

- No cloud transcription or cloud retrieval.
- No general-purpose sermon transcription/export workflow.
- No simultaneous multi-microphone transcription; one isolated production
  channel is transcribed.
- No automatic Scripture Follow across chapter boundaries.
- No automatic substitution when a verse is missing from an edition.
- No bundled Qwen embeddings and no web application architecture.
