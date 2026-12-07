# LVX 2.0.0 — Release Readiness

| | |
|---|---|
| Product | LVX (formerly VSL / Verse Listener) |
| Release | 2.0.0 |
| Tag | `v2.0.0` |
| Source revision | `20647691633aadb3c24ab62926d92933e5307404` (private `basster20/verse-listener`, `main`) |
| Previous release | VSL 1.0.2, `cbc94db7f335f1ef843673a18b2a01a05352f00d` |
| Audit date | 7 December 2026 |
| Platform audited | Windows 11 x64 |

## 1. Scope

This audit covers the application state delivered by the development work after
VSL 1.0.2, the LVX rename, the production Windows build, the packaged runtime,
the installer, the portable distribution and the public release material. It
does not re-audit the Bible text or the speech model; those inputs are unchanged
from the verified 1.0.x line.

## 2. What was inspected

- The private repository at 1.0.2 and the complete working tree.
- 532 local source files against 429 files in the 1.0.2 release tree:
  283 identical, 142 modified and 107 added.
- Application entry point, `Application` object, workspace controllers,
  presentation state, settings persistence, shutdown path and QML load.
- ASR capture, channel selection, VAD, adapter, coordinator, command parsing,
  translation commands and speech acceleration.
- Reference recognition, book aliases, spoken variants, split/list references,
  semantic dispatch, lexical retrieval, alignment, mapping and corpus loading.
- Scripture Follow state, utterance handling and range completion.
- Outputs: NDI sender, LVX Direct Output, HDMI window, renderer and canvas.
- Packaging: PyInstaller spec, public allowlist, Inno Setup script, version
  metadata, portable builder and bundle manifest.
- Tests, release documentation, notices and licence status.
- GitHub repository configuration, existing tags, release assets and public
  download pages.

## 3. Development changes preserved

The work after 1.0.2 was treated as intentional and carried forward. The
substantive changes are:

- Semantic Auto uses real cosine similarity, a configurable threshold and a
  three-point lead over the next different verse; the displayed percentage is
  the real match, and the candidate list is bounded to five.
- Live sermon transcripts no longer fall back to BM25 lexical results.
- Deterministic Psalms / Sam / Samuel handling, spoken numbers, split
  references and spoken reference lists.
- Expanded voice navigation and translation commands for all ten editions,
  including Yoruba/Igbo/Hausa variants.
- Per-channel isolation, live channel switching, per-channel meters and
  copied/mixed channel detection.
- Scripture Follow anchoring, conservative advancement thresholds, range
  tracking, pause/resume and manual override.
- Slides workspace fixes (correct text target, live update, empty-slide
  skipping, LIVE badge, deck deletion confirmation, presenter keys).
- Theme Designer art/pattern backgrounds and shared type scale.
- Retrieval/index caching, bounded caches and removal of per-utterance
  coordinator retention.
- The VSL → LVX rename, icon, settings migration, installer identity and
  historical-name compatibility.

No change from the other development work was reverted.

## 4. Architecture preservation

The release remains Python 3.13, PySide6 and Qt Quick/QML, with the existing
Nemotron English 0.6B Q8_0 model, Nemotron runtime, Bible corpora, semantic pack
and NDI integration. No framework was introduced or replaced. Qwen embeddings
were not reintroduced. Ranking, thresholds, model settings and vector mappings
were not changed for packaging.

The internal Python package and console command remain `vsl`, and the settings
compatibility folder remains `%LOCALAPPDATA%\VSL`; these are compatibility
identifiers, not user-facing branding.

## 5. Test evidence

Command, from `native-prototype`:

```text
.venv/Scripts/python.exe -m pytest -q
```

Result:

| Measure | Value |
|---|---:|
| Tests collected | 2,255 |
| Passed | 2,245 |
| Skipped | 10 |
| Failed | 0 |
| Errors | 0 |
| Exit code | 0 |

The 2,255 count was confirmed by a collection run. The full run's progress output
contains 2,245 pass markers and 10 skip markers, with no `F` or `E` markers. The
skips are platform/offscreen guards and optional-resource guards; no failure was
converted into a skip.

The suite covers reference detection, book aliases, spoken numbers, semantic and
lexical retrieval, translation commands, Follow, audio channel isolation,
presentation, NDI, QML load, workspace layout and settings. Hardware behaviour
that cannot be synthesized is listed in section 8.

## 6. Packaging and runtime evidence

- Public-allowlisted commercial bundle: 1,789,379,005 bytes, 3,348 files,
  1,706.5 MiB.
- Bundle manifest: version 2.0.0, `missingRequired=[]`, semantic pack present.
- `LVX.exe --screens` from the packaged bundle: exit 0.
- Packaged `--bench-retrieval 1`: 31,102 verses and 31,078 semantic rows loaded,
  exit 0, with a restricted `PATH`.
- Installer: 1,077,415,749 bytes; Windows version metadata LVX / 2.0.0 /
  2.0.0.0.
- Portable ZIP: 1,215,395,946 bytes, extracted and run from a path containing
  spaces.
- Packaged normal launch reached bundled Nemotron readiness in 16.2 s; window
  close exited 0 and left no owned process.
- Clean install and uninstall were exercised; see
  `LVX_2_0_0_CLEAN_INSTALL_VALIDATION.md`.
- Real NDI loopback from the packaged build delivered BGRA 1280×720 frames at
  30000/1001 with the correct stride.

## 7. Release-blocking issues

None open.

Two non-blocking, documented limitations remain:

1. **NDI benchmark harness crash.** The synthetic NDI verify harness exits 139
   when it grabs canvas pixels for its own comparison, after the real
   sender/receiver exchange has succeeded. The same exit reproduces from the
   source tree and is therefore not a packaging regression. Real wire output was
   verified independently.
2. **Pre-existing benchmark-only paths.** Benchmarks and probes are not part of
   the supported user workflow and are not used by the application at runtime.

The build is not code-signed. This is a distribution limitation, not a
functional defect.

## 8. Hardware and environment not tested

- A second physical Windows computer or a clean Windows account.
- An external NDI receiver on another machine.
- Physical HDMI output to a second display.
- A hardware microphone or multichannel interface; channel logic was tested with
  synthetic and captured signals.
- Windows 10; only Windows 11 x64 was validated.
- Installer shortcut creation was not separately asserted after installation.

These are recorded as limitations, not passes.

## 9. Readiness determination

**Ready for public release as LVX 2.0.0**, within the limitations above. The
source, packaged runtime, installer, portable distribution, checksums and public
documentation are consistent at version 2.0.0, and no release-blocking defect was
found.
