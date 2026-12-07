# LVX 2.0.0 — README and Manual Validation

## 1. Deliverable

The public README is the operating manual at
`https://github.com/basster20/verse-listener-releases/blob/main/README.md`.
It is supplemented by `INSTALL.md`, `RELEASE_NOTES.md`, `LICENCE.md`,
`NOTICES.md` and `CHECKSUMS.sha256` in the same repository.

The README is written for an operator who has never used LVX. It is not a
feature list and does not reuse the VSL 1.0.x instructions.

## 2. Required structure

All nineteen required areas are present:

| # | Section | Present |
|---:|---|---|
| 1 | What LVX does | yes |
| 2 | Main features | yes |
| 3 | System requirements | yes |
| 4 | Download and installation | yes |
| 5 | First-time setup | yes |
| 6 | Understanding the main interface | yes |
| 7 | Microphone and audio configuration | yes |
| 8 | Operating LVX during a live sermon | yes |
| 9 | Bible reference voice commands | yes |
| 10 | Translation selection and switching | yes |
| 11 | Scripture Follow | yes |
| 12 | Semantic and lexical lookup | yes |
| 13 | Presentation output and NDI | yes |
| 14 | Manual operation and recovery | yes |
| 15 | Troubleshooting | yes |
| 16 | Frequently asked questions | yes |
| 17 | Privacy and offline operation | yes |
| 18 | Release information | yes |
| 19 | Third-party notices | yes |

## 3. Sources used

- QML under `qml/`, including `Main.qml`, the workspace panels, settings pages,
  output overlay, theme library and slide workspace.
- Python controllers and defaults under `src/vsl/application`, `asr`,
  `retrieval`, `presentation`, `outputs`, `ndi` and `themes`.
- Tests that define supported commands, aliases and thresholds.
- Packaging configuration for install paths, shortcuts, version and notices.
- The packaged bundle manifest and the packaged runtime probes.

No control, label or command was copied from old VSL documentation without
checking it in the current source.

## 4. Interface labels checked

The manual uses the labels the operator actually sees, including:

- **Scriptures**, **Slides**, **LIVE**, **BLACK**, **CLEAR**, **Outputs**,
  **Themes**, **Alerts**, **Help**, **Settings**.
- **Transcript**, **Recent detections**, **Live display**, **Bible browser**,
  **Preview**, **Main Output**, **Queue**.
- Settings pages **Appearance**, **Scripture**, **Audio**, **Language**,
  **Help**, **Send feedback**.
- **Microphone**, **Production input channel**, **Input level**, **Test input**,
  **Test channels**, **Input volume**, **Noise cancellation**, **Voice
  commands**.
- **Primary translation**, **Install translation**, translation catalogue.
- **New deck**, **Add slide**, **Up**, **Down**, **Delete slide**,
  **Previous**, **Next**, **Stop**, **Present**, **Update live**, **LIVE**
  badge.
- **Range complete**, **Same as Ch N**, **Open GitHub issue**, **About LVX**.

## 5. Behavioural claims checked

| Claim | Basis |
|---|---|
| Ten bundled editions | corpus files and manifest |
| Semantic Auto uses real cosine and a threshold | retrieval engine and tests |
| No BM25 fallback for live sermons | dispatch and tests |
| Sam/Samuel fallback rules | alias tests |
| Voice commands and variants | command parser tests |
| One isolated production channel | capture and channel tests |
| Live channel switching without mixing | audio tests |
| Copied-channel detection at 0.999 | audio tests |
| Follow advances conservatively and tracks ranges | Follow tests |
| NDI, Direct Output and HDMI are exclusive | output tests and QML |
| Settings migrate from VSL once | settings tests |
| Offline operation | no network client in the recognition, retrieval or output paths |

## 6. Honesty of limitations

The README states explicitly that:

- Windows 11 x64 is the tested platform; Windows 10 is expected, not validated.
- The build is not code-signed and SmartScreen may warn.
- Hardware verification was on one machine, not a hardware matrix.
- Follow works within a declared chapter and does not follow across chapters.
- Semantic retrieval has a similarity floor and can return no result.
- A bare “Sam”/“Samuel” means Psalms by design.
- A missing verse is reported; no other edition is substituted.
- Semantic suggestions are not confirmed references unless Auto/Manual
  arbitration presents them.

## 7. Screenshots

Three screenshots were captured from the LVX 2.0.0 application and added to the
public README. Each is a real `QQuickWindow.grabWindow()` of a live operator
window, not a mock-up or an old VSL image.

| File | Section | Shows |
|---|---|---|
| `docs/images/lvx-2.0.0-scriptures.png` | 6. Understanding the main interface | Scriptures workspace with John 3:16 live, both panel rows |
| `docs/images/lvx-2.0.0-settings.png` | 6. Understanding the main interface | Settings → Scripture page and the six-page navigation |
| `docs/images/lvx-2.0.0-outputs.png` | 13. Presentation output and NDI | Outputs sheet with NDI sending, resolution and source name |

Capture method: the production `AppController` and `qml/Main.qml` were run
against a temporary data directory, so the operator's real settings were never
read or changed. The window was 1500×940 logical at a device pixel ratio of
1.25, producing 1875×1055 PNGs. John 3:16 was presented through the same
operator path the interface uses (`setReferenceQuery` → `presentManualRow`), the
sample detection list was cleared so no SIMULATED row appears, and the NDI frame
was captured with the sender genuinely reporting `Sending`.

No old VSL screenshot is used, and no control is drawn or reconstructed. The
release binaries were not rebuilt for this documentation change.

## 8. Public/private separation

The public repository contains only the user-facing README, installation guide,
release notes, licence, third-party notices and checksums. It does not contain
source code, internal audit reports, private diagnostics, credentials or a link
to the private source repository. The release notes name the private repository
and its revision for provenance but do not expose its contents.

## 9. Conclusion

The README is structurally complete, derived from the current implementation,
consistent with the packaged release and explicit about what was not verified.
It is suitable as the LVX 2.0.0 public operating manual.
