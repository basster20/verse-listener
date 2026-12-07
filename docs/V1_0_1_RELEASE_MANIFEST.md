# VSL V1.0.1 — Windows release manifest

| | |
|---|---|
| Product | VSL — Scripture presentation for Windows x64 |
| Version | **1.0.1** |
| Build date | 2026-12-04 |
| Build environment | Windows 11 10.0.26300, Intel64 Family 6 Model 158, 8 logical cores, 15.8 GB RAM, Python 3.13.7, PySide6 6.12.0, PyInstaller 6.16.0, Inno Setup 6.5.4 |
| Build command | `.venv/Scripts/python.exe scripts/build_release.py --public` → `ISCC.exe packaging/VSL.iss` → `make_portable.py --version 1.0.1` |
| Public repository | https://github.com/basster20/verse-listener-releases |
| Private source | https://github.com/basster20/verse-listener (still private; not pushed in this milestone) |

## Deliverables

| Artifact | File | Bytes | SHA-256 |
|---|---|---:|---|
| Installer | `VSL-Setup-1.0.1-x64.exe` | 1,077,206,078 | `5606e699212737db8f42a4ca24165b203ea53bf3e35d450e7267b3ed04cd7120` |
| Portable ZIP | `VSL-Portable-1.0.1-x64.zip` | 1,215,195,887 | `9f852f99f4f3f50a6935caa0302bdd2f5b903ef3371beaaff98c5ca8de4aba03` |
| Checksums | `CHECKSUMS.sha256` | see file | lists both artifacts plus component hashes |

Both artifacts come from the same `dist/VSL` bundle: 1,706.2 MiB, 3,130.4 MiB of
payload accounted across 13 components, `bundle-manifest.json` version `1.0.1`,
semantic pack present. The installer compiled in 705 s (lzma2/ultra64); the
portable archive has 3,344 entries and carries `PORTABLE-README.txt` beside the
bundle.

## Bible editions included (all eight)

Source of truth for packaging: `packaging/public_allowlist.json` (10 corpus
files approved, none excluded). Verified inside the built bundle, the installed
payload and the portable archive with the application's own corpus loader
(`scripts/verify_release_corpora.py`) — every edition 66 books / 1,189
chapters, exact row counts, byte-identical to the accepted private corpora.

| Edition | id | Corpus | Verses | Rights basis |
|---|---|---|---:|---|
| King James Version | `kjv` | `kjv.json` | 31,102 | Public domain (US); Crown rights in the UK |
| American Standard Version | `asv` | `asv.json` | 31,086 | Public domain (1901) |
| Biblica® Open Yoruba Contemporary Bible™ | `yoruba` | `yoruba.json` | 31,087 | CC BY-SA 4.0, © 2009, 2017 Biblica, Inc. |
| Biblica® Baịbụlụ Nsọ nʼIgbo Ndị Ugbu a … | `igbo` | `igbo.json` | 31,103 | CC BY-SA 4.0, © 1980, 1988, 2019, 2020 Biblica, Inc. |
| Biblica® Buɗaɗɗen Littafi Mai Tsarki … | `hausa` | `hausa.json` | 31,087 | CC BY-SA 4.0, © 2009, 2020 Biblica, Inc. |
| English Standard Version | `esv` | `esv.json` | 31,086 | © 2001 Crossway — publisher authorization |
| New American Standard Bible | `nasb` | `nasb.json` | 31,090 | © 1960, 1971, 1977, 1995, 2020 The Lockman Foundation — publisher authorization |
| New International Version | `niv` | `niv.json` | 31,087 | © 1973, 1978, 1984, 2011 Biblica, Inc. — publisher authorization |
| New King James Version | `nkjv` | `nkjv.json` | 31,102 | © 1982 Thomas Nelson — publisher authorization |
| New Living Translation | `nlt` | `nlt.json` | 31,064 | © 1996, 2004, 2015 Tyndale House Foundation — publisher authorization |

(The ten corpus files are the eight editions above plus `book_aliases.json` and
the `SHA256SUMS` file; the five recovered English editions are ESV, NASB, NIV,
NKJV and NLT.)

### Licence references and attribution

- **Publisher authorization:** `docs/V1_0_1_PUBLICATION_AUTHORIZATION.md` records
  the publisher's written instruction that the licensing position for the five
  copyrighted English editions is settled and that all eight editions ship in
  V1.0.1, with the copyright lines retained. No named third-party licence
  identifier is asserted; the authorization is the recorded basis.
- **Copyright lines and attribution:** present in each corpus's metadata
  (`licence`, `copyright`, `attribution`), in `THIRD_PARTY_NOTICES.md` /
  `NOTICES.md`, and in `assets/bible/rights/english-editions.md`, all of which
  ship in both artifacts.
- **Biblica editions:** CC BY-SA 4.0, upstream copyright pages retained in
  `assets/bible/rights/{yor,ibo,hausa}-copyright.html`; conversion removes USFM
  markup only.
- **KJV:** public domain in the US; the UK Crown-rights restriction is stated in
  the notices and release notes.
- **Rights register:** `docs/BIBLE_TRANSLATION_RIGHTS_REGISTER.md` keeps the
  third-party terms analysis and records the V1.0.1 publication basis in its
  section 0.

Verse text is unmodified from the accepted N-1.14.2 corpora (staging verifies
byte equality and regenerates `assets/bible/SHA256SUMS` for the packaged set).

## Third-party licences and notices

| Component | Notice / licence | In both artifacts |
|---|---|---|
| NeMo-Speech.cpp 0.3.0 runtime | Apache-2.0 | yes (`resources/licenses/`) |
| NVIDIA Nemotron Speech Streaming 0.6B (Q8_0) | NVIDIA model terms | yes |
| EmbeddingGemma 300M ONNX q4 + tokenizer | Gemma Terms of Use + Prohibited Use Policy | yes (`resources/licenses/gemma/`) |
| NDI SDK (ndi-python) | NDI licence + trademark notice | yes |
| Qt 6.12 / PySide6 6.12 | LGPLv3 notices and relinking offer | yes |
| Inter, Figtree | SIL OFL 1.1 | yes (`resources/licenses/fonts/`) |
| Biblica corpora | CC BY-SA 4.0 attribution + copyright pages | yes (`assets/bible/rights/`) |
| Five English editions | Copyright lines + publication authorization | yes (`assets/bible/rights/english-editions.md`) |
| VSL application | Proprietary, `LICENSE_STATUS.md`; no open-source licence applied | yes |

## Installer verification

| Step | Result |
|---|---|
| Silent per-user install (`/VERYSILENT /SUPPRESSMSGBOXES /CURRENTUSER /NORESTART`) | exit 0; log ends “Installation process succeeded”; `%LOCALAPPDATA%\Programs\VSL` = 1.7 GB |
| Version metadata | `VSL.exe` FileVersion `1.0.1`, ProductVersion `1.0.1` |
| Corpora | all ten corpus files present; loader reports 66 books / 1,189 chapters and the exact counts above; no problems |
| Reference lookup | `--bench-retrieval` exit 0: `John 3:16` 0.59 ms, `the lord is my shepherd` 1.50 ms |
| Quotation lookup | shingle index 7,264,288 windows built in 3.64 s, query 13.6 ms |
| Semantic retrieval | 31,078 rows, init 2.20 s, warm query 33.9 ms, matrix 91.05 MB |
| Model / runtime discovery | bundled runtime under `_internal/runtime/nemo-speech/0.3.0/bin`; model under `_internal/models/...` |
| NDI | `--ndi-verify`: 47/48 checks pass; the one failure is the pre-existing “1280x720 returns after switching back” timing check that also fails in the published v1.0.0 build (frames do return; measured 1.42 s on a direct receiver) |
| Uninstall while running | installed VSL and its `nemo-speech.exe` were running, plus a portable VSL from another directory: uninstaller exit 0, installed app and runtime gone, install directory removed, portable process (PID 8540) still running |
| Leftovers | no locked program files, no orphaned processes; only a bench output directory created by the test remained and was removed |

## Portable verification

| Step | Result |
|---|---|
| Extraction | `<user>\Desktop\VSL Portable Test 1.0.1b\VSL-Portable-1.0.1-x64` (spaces in path) |
| Launch | `VSL.exe`, no Python/venv/PYTHONPATH/source checkout |
| Corpora | ten files, same loader results as the installed build |
| Retrieval | `--bench-retrieval 3` exit 0: reference 0.49/0.95 ms, shingle 5.12 ms, semantic 31,078 rows (init 2.56 s, warm 35 ms) |
| NDI | `--ndi-verify` with a fresh data dir: 47/48 checks, only the same 720-return timing check; sender discoverable as `DESKTOP-5E6KMPH (VSL)`; 51 frames submitted, 0 dropped; 1080p 1920×1080 verified; crossfade 3 submitted / 0 dropped; present-to-submit median 33.1 ms (max 51.2 ms) |
| Development paths | no `Desktop\VerseListener` string in `VSL.exe`; none in packaged modules |
| Installed copy | portable run used its own `--data-dir`; the installed payload was untouched until it was uninstalled |

## Uninstaller safety

`packaging/VSL.iss` resolves ownership by executable path, not image name:
`{app}\VSL.exe` and `{app}\_internal\runtime\nemo-speech\*\nemo-speech.exe`. It
asks those processes to close, waits, force-terminates only what is still
running from those paths, and aborts with a non-zero exit code if it cannot.
Verified above: a portable VSL running from another directory survived the
uninstall of the installed build while both apps were open.

## Publication

| | |
|---|---|
| GitHub release | https://github.com/basster20/verse-listener-releases/releases/tag/v1.0.1 |
| Installer asset | https://github.com/basster20/verse-listener-releases/releases/download/v1.0.1/VSL-Setup-1.0.1-x64.exe |
| Portable asset | https://github.com/basster20/verse-listener-releases/releases/download/v1.0.1/VSL-Portable-1.0.1-x64.zip |
| Checksum asset | https://github.com/basster20/verse-listener-releases/releases/download/v1.0.1/CHECKSUMS.sha256 |
| Download page | `README.md` and `INSTALL.md` in the public repo link to the asset URLs above |
| V1.0.0 | untouched, still downloadable at https://github.com/basster20/verse-listener-releases/releases/tag/v1.0.0 |

## Independent post-publication verification

| Check | Result |
|---|---|
| Release page without a session | HTTP 200; both 1.0.1 assets listed |
| Anonymous download | installer and portable both answer `curl -L` 200 from the release CDN |
| Published sizes | installer 1,077,206,078 B; portable 1,215,195,887 B — equal to the local builds |
| Published SHA-256 | GitHub digests: installer `sha256:5606e699…cd7120`, portable `sha256:9f852f99…4aba03`, checksums file `sha256:b6c312d8…ff0135` — all equal the local files |
| Byte-range cross-check | 256 KiB from the head, middle and tail of each public asset matches the local file byte for byte (six of six) |
| `CHECKSUMS.sha256` | downloaded in full; lists the two hashes above; its own digest matches GitHub's |
| Eight editions in the published build | published ZIP digest equals the local archive, whose listing contains all ten corpus files (eight editions + aliases) and `assets/bible/rights/english-editions.md` |
| Notices present | `assets/bible/rights/english-editions.md` and `THIRD_PARTY_NOTICES` ship inside both artifacts |
| Private repository | `basster20/verse-listener` is PRIVATE; no push made |
| Public repository contents | documentation pages plus `CHECKSUMS.sha256` only — no source, no corpus, no build output |

Limitation: whole-file downloads of the 1 GiB+ assets are throttled to roughly
12 KiB/s from the release CDN on this connection, so equality is established by
GitHub's digest of the stored bytes plus the byte-range checks; the small
`CHECKSUMS.sha256` asset was downloaded fully and verified.
