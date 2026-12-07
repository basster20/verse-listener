# LVX 2.0.0 — Branding Migration

## 1. Principle

The product is **LVX**. “VSL” and “Verse Listener” remain only where they are
historically accurate or technically required for compatibility. No global
text replacement was performed.

## 2. Classification

### 2.1 Renamed to LVX

| Area | Change |
|---|---|
| Window title / taskbar | LVX |
| Startup overlay and application mark | LVX |
| Application icon and packaged icon assets | new LVX icon set |
| Installer title, wizard, shortcuts, uninstall entry | LVX |
| `LVX.exe` and output filenames | LVX |
| Windows file/product metadata | LVX / 2.0.0 / 2.0.0.0 |
| About page | About LVX |
| Feedback and error strings | LVX |
| NDI default source | `<HOSTNAME> (LVX)` |
| Direct output label | LVX Direct Output |
| Default theme display name | LVX Original — Enhanced (saved id unchanged) |
| Settings page identity | LVX |
| Shipped notices and licence status | LVX |
| Public README, install guide, release notes | LVX |
| GitHub repository descriptions | LVX |
| Historical GitHub release titles | LVX … (historical VSL release) |

### 2.2 Historical references retained

These are deliberate and accurate:

- “LVX (formerly VSL)” in the licence and release notes.
- Upgrade instructions that name the old `VSL.exe`, VSL shortcuts and
  `%LOCALAPPDATA%\VSL` folder.
- The historical release note on each 1.0.x release explaining that it was
  originally published as VSL.
- Original historical asset filenames (`VSL-Setup-1.0.2-x64.exe`, etc.) and their
  checksums.

### 2.3 Internal compatibility references retained

These are not user-facing and must not be renamed casually:

| Identifier | Reason |
|---|---|
| Python package and console command `vsl` | import paths, entry points, tests |
| `packaging/VSL.iss` and `packaging/vsl.spec` filenames | build scripts reference them |
| Inno Setup `AppId` | in-place upgrade of existing installations |
| `%LOCALAPPDATA%\VSL` | existing settings, speech-model and log locations |
| saved built-in theme id | existing theme selections must resolve |
| `VSL_*` environment variables | build and compatibility hooks; `LVX_*` accepted where added |

## 3. Settings and NDI migration

- On first LVX launch, settings are copied once from
  `%LOCALAPPDATA%\VSL\VSL` to `%LOCALAPPDATA%\LVX\LVX`. The old folder is left
  intact.
- An NDI source name that is exactly the old default `VSL` is migrated to
  `LVX`. A name typed by the operator, such as `beamer`, is preserved. This was
  verified: with clean data the default is `LVX`; the observed `beamer` value
  came from existing operator settings and is correct behaviour.
- The installer keeps the same application identity so a VSL installation is
  upgraded in place, then removes the old executable and shortcuts.

## 4. Search and review

The source and public documents were searched for `VSL`, `Verse Listener` and
old icon references. Every surviving occurrence was classified into 2.1, 2.2 or
2.3. User-facing strings in QML, Python, installer metadata and public
documentation contain no accidental old brand.

Automated checks that guard the rename include the QML load tests, version
tests, installer metadata inspection and the packaged-runtime probes.

## 5. Historical releases

The three previous GitHub releases were retitled without changing their tags,
dates, binaries or checksums:

| Tag | New title |
|---|---|
| `v1.0.0` | LVX 1.0.0 — Windows x64 (historical VSL release) |
| `v1.0.1` | LVX 1.0.1 — Windows x64 (historical VSL release) |
| `v1.0.2` | LVX 1.0.2 — Windows x64 (historical VSL release) |

Each body now opens with a historical note stating that the release was
published as VSL, that the product is now LVX, and that the version, tag, date,
binaries, checksums and download filenames are unchanged. Version numbers and
chronology were not altered, and no historical asset was replaced.

## 6. Public repository

The public repository description, README, install guide, download links,
release notes and licence now present LVX. The private source repository remains
private. No source code or internal report was published.

## 7. Remaining intentional VSL strings

The only remaining VSL strings are the historical and compatibility references
listed in 2.2 and 2.3. They are documented here so a future search does not
mistake them for missed rebranding.
