# N1 — Voice and Audio Integration Report

This report covers the brief "Multichannel audio isolation, Psalms/Sam
recognition and Yoruba voice-command repair". The three workstreams meet at one
seam: one selected microphone channel feeds Nemotron, and Nemotron's final
transcript feeds the reference and translation parsers. This report describes
that seam. Each workstream also has its own reports:

* Part A, multichannel audio:
  - `N1_MULTICHANNEL_AUDIO_ROOT_CAUSE.md`
  - `N1_MULTICHANNEL_AUDIO_ARCHITECTURE.md`
  - `N1_MULTICHANNEL_CHANNEL_ISOLATION_TESTS.md`
  - `N1_MULTICHANNEL_VSL_INTEGRATION_REPORT.md`
  - `N1_MULTICHANNEL_HARDWARE_VALIDATION.md`
  - `N1_MULTICHANNEL_PERFORMANCE_REPORT.md`
* Part B: `N1_PSALMS_SAM_RESOLUTION_REPORT.md`.
* Part C: `N1_YORUBA_VOICE_COMMAND_REPORT.md`.
* Regression: `N1_MULTICHANNEL_REGRESSION_REPORT.md`.

## 1. End-to-end path

```
mixer engine ─► PortAudio input (one stream, N channels)
            ─► vsl_audio_channels: analyzer (per-channel meters, copy detection)
                                   router (selected column only, no downmix)
                                   converter (16 kHz PCM16 mono)
            ─► ChannelCapture.blocks()  (generation-safe, 100 ms blocks)
            ─► NemotronListener (Nemotron 0.6B Q8_0, RNNT right context 1)
            ─► AsrService final / stable-hypothesis events   (text never rewritten)
                 ├─► translation_commands.parse_command   (Part C)
                 │      └─ remainder ─► navigation_commands / parse_natural_reference
                 ├─► reference_context.ReferenceAccumulator (progressive, Part B)
                 └─► navigation_commands / reference.parse_reference (Part B)
            ─► AppController: _on_voice_action / _on_translation_command /
               _on_navigation_command ─► PresentationService, Scripture Follow
```

* Part A changed only the boxes above Nemotron.
* Parts B and C changed only the parsers below it.
* No file on one side of Nemotron was edited for the other workstream.

## 2. How the parts interact

* **Channel switch during speech.** An utterance in progress when the
  operator switches channels can end with the new channel's first words. The
  recognizer is not reset at a switch; see §5 of the multichannel integration
  report. The parsers only see final text, so they cannot act on a partial
  that straddles a switch. A final that does straddle is parsed like any other
  final.
* **Transcript integrity.**
  - Part A delivers the selected channel's samples unchanged in amplitude
    (RMS within 3 %).
  - Parts B and C read the transcript and never write it. The tests assert
    that the raw words ("Sam 23", "Switch to Yoga") remain in
    `AsrService.transcript`.
* **Manual operator authority.**
  - The channel selector, the Bible dropdown and manual navigation are
    unchanged.
  - Voice commands still go through `setVoiceCommandsEnabled`.
  - The existing manual-override tests pass.
* **Diagnostics.** Combined commands still report through
  `_record_parse_decisions` (mode, method, alias and remainder length) and the
  `input_channel_switched` event.

## 3. Files changed for this brief

| Part | File | Change |
|---|---|---|
| A | `src/vsl_audio_channels/devices.py`, `models.py`, `channel_analyzer.py` | Host-API-exact resolve, `duplicate_of`, copy detection |
| A | `src/vsl/asr/channel_capture.py`, `capture.py`, `service.py` | Generation-safe capture, live switching, meters, rescan |
| A | `qml/panels/SettingsOverlay.qml` (Audio page) | Live channel selector, meters, copy warning, path note |
| B | `src/vsl/retrieval/book_names.py` | `_LEAD_IN_WORDS` for the bare-Sam fallback |
| B | `src/vsl/asr/reference_context.py` | `_spoken_book`: the anchor uses the Samuel classifier |
| C | `src/vsl/retrieval/translations.py` | Yoga/Yuga variants, `COMMAND_ONLY_VARIANTS` |
| C | `src/vsl/asr/translation_commands.py` | Strict everyday-word guard, intent grammar, "for", keep-current, spoken suffix |
| tests | `tests/test_n1190_multichannel_isolation.py` (25), `tests/test_n1191_psalms_sam_and_yoruba_commands.py` (144) | New |
| scripts | `scripts/n1_multichannel_probe.py`, `scripts/n1_multichannel_soak.py` | New, read-only / synthetic |

## 4. Constraints kept (Part G)

* **Stack.** Python, PySide6 and QML only. No C++, Rust, Tauri, pybind11 or
  ctypes.
* **One pipeline.** One audio engine and one ASR pipeline. Nemotron 0.6B
  Q8_0 and RNNT right context 1 are unchanged.
* **Channels.** No mixing or downmix before selection. No hardcoded channel.
* **Transcripts.** No global transcript rewriting.
* **No blanket substitution.**
  - Sam becomes 1 or 2 Samuel only with its own ordinal.
  - Yoga and Yuga become Yoruba only under translation intent or with an
    explicit edition word.
* **Translations.** No translation added. No corpus text modified. All eight
  translations preserved.
* **Retrieval and Follow.** Semantic and lexical retrieval and Scripture
  Follow are unchanged. Their suites pass.
* **Scope.** No Qwen embeddings. No UI change outside the Audio page. No
  output or NDI change. Application version unchanged.
* **Release.** Nothing committed, pushed, published or rebuilt.

## 5. What was not validated

* **Real hardware.** No sustained run on a real multichannel mixer interface,
  per the operator's instruction. The 3-minute synthetic soak and the unit
  tests stand in for it. On this laptop, the direct WDM-KS entry returned
  digital silence.
* **Real speech.** No live Nemotron recognition of "Sam", "First Sam",
  "Yuba", "Yoga" or "Yuga". The ASR spellings come from the brief.
* **Combined real-world flow.** No test switched a channel live while the
  operator spoke a translation command into the new microphone.
