# LVX 2.0.0 — Release Publication Report

## 1. Published release

| Item | Value |
|---|---|
| Release | **LVX 2.0.0 — Windows x64** |
| Tag | `v2.0.0` |
| URL | https://github.com/basster20/verse-listener-releases/releases/tag/v2.0.0 |
| State | Published (not draft, not prerelease) |
| Marked latest | yes |
| Published at | 2026-12-07T21:36:43Z |
| Public repository | `basster20/verse-listener-releases` (public) |
| Source repository | `basster20/verse-listener` (private) |

## 2. Revisions

| Object | Value |
|---|---|
| Private release code commit | `20647691633aadb3c24ab62926d92933e5307404` |
| Private `main` after reports | `e02a4b1365f9ea8fbe689701ee3f4a55d4bcf69f` |
| Private annotated tag `v2.0.0` | tag object `b45684df3b898ac3894e795fb58305cdd1696fce`, dereferences to `2064769` |
| Public `main` at publication | `d1f1c37d1667f1a5f7968f8b32a9347121fe7622` |
| Public `main` after history index | `a2a993288141e6dcdccaac15de182b6651d8744a` |
| Public `main` after screenshots | `4cdc6a3` |
| Public `v2.0.0` tag | `d1f1c37` (release marker on the public documentation repository) |

The public tag marks the release documentation commit. It is not a source
history and does not expose the private repository.

## 3. Assets

| Asset | Bytes | Local SHA-256 | GitHub digest | State |
|---|---:|---|---|---|
| `LVX-Setup-2.0.0-x64.exe` | 1,077,415,749 | `cfbb03baea40985d31ccd99e4161148f218855f0d59512e5dbc7208db873f8d9` | `sha256:cfbb03b…f8d9` (match) | uploaded |
| `LVX-Portable-2.0.0-x64.zip` | 1,215,395,946 | `99adbc7010480db153fdb3cc1590eb25a7df73a5f05f0bc55e782ee081061080` | `sha256:99adbc70…1080` (match) | uploaded |

Asset sizes reported by GitHub equal the locally built files exactly. GitHub's
server-calculated SHA-256 digests equal the locally calculated hashes.

## 4. Public download verification

Each browser download URL was requested without GitHub authentication:

| URL | Final HTTP | Content-Length |
|---|---|---:|
| `.../releases/download/v2.0.0/LVX-Setup-2.0.0-x64.exe` | 200 | 1,077,415,749 |
| `.../releases/download/v2.0.0/LVX-Portable-2.0.0-x64.zip` | 200 | 1,215,395,946 |

The response sizes match the assets. The URLs are public and do not require a
GitHub session.

## 5. Release presentation

- Title: **LVX 2.0.0 — Windows x64**.
- Body: the LVX 2.0.0 release notes, including the rename, features, fixes,
  packaging, ten editions, known limitations and upgrade path.
- No VSL branding in the release title. VSL appears only in the historical
  explanation and upgrade instructions.
- No source code, private diagnostics, credentials or private repository URL is
  present.

## 6. Public repository

Verified contents of `verse-listener-releases` at `main`:

```text
CHECKSUMS.sha256
INSTALL.md
LICENCE.md
NOTICES.md
README.md
RELEASE_NOTES.md
```

There is no `src`, build output, model, diagnostic report or private material.
The repository description is LVX-branded. The source repository remains
private.

## 7. Historical releases

The three previous releases were retitled and given a historical note. Their
tags, dates, binaries and checksums were not changed.

| Tag | Title | Tag ref | Assets |
|---|---|---|---|
| `v1.0.0` | LVX 1.0.0 — Windows x64 (historical VSL release) | `22266e1` | unchanged, digest verified |
| `v1.0.1` | LVX 1.0.1 — Windows x64 (historical VSL release) | `af90251` | unchanged, digest verified |
| `v1.0.2` | LVX 1.0.2 — Windows x64 (historical VSL release) | `a26557a` | unchanged, digest verified |

Historical asset digests observed:

| Asset | SHA-256 |
|---|---|
| VSL-Setup-1.0.2-x64.exe | `6bfc2cc6aba600471d43f0fa468c4f1e60a21ad4411a6804ca98d5d3adbe4b6d` |
| VSL-Portable-1.0.2-x64.zip | `e13525af338af7d4e9210486e72a06ff99d7feadc3206348892f248d0d66c6ed` |
| VSL-Setup-1.0.1-x64.exe | `5606e699212737db8f42a4ca24165b203ea53bf3e35d450e7267b3ed04cd7120` |
| VSL-Portable-1.0.1-x64.zip | `9f852f99f4f3f50a6935caa0302bdd2f5b903ef3371beaaff98c5ca8de4aba03` |
| VSL-Setup-1.0.0-x64.exe | `5c7cf8c0eb60fcc3e7446881fab836858e2c4aef39d196aa5d6cc3e8ab835599` |
| VSL-Portable-1.0.0-x64.zip | `6be94e2520df689c194cfce2744957716a2f010f1715eb9b5c5b018bfb61a58d` |

The public `CHECKSUMS.sha256` records the 2.0.0 artifacts, component checksums
and the historical 1.0.0/1.0.1/1.0.2 artifact hashes.

## 8. Verification checklist

| Check | Result |
|---|---|
| Release exists and is public | yes |
| Title and tag correct | yes |
| Both assets uploaded | yes |
| Asset byte sizes match local | yes |
| GitHub digests match local SHA-256 | yes |
| Download URLs return 200 without auth | yes |
| README and CHECKSUMS reachable on `main` | yes (HTTP 200) |
| Release marked latest | yes |
| Historical releases retitled | yes |
| Historical tags unchanged | yes |
| Historical assets unchanged | yes |
| Private source repository remains private | yes |
| No source in public repository | yes |
| Public README uses LVX branding | yes |

## 9. Limits of this verification

- Download URLs were verified with HTTP HEAD and GitHub's asset digest, not by
  downloading both 1+ GB files a second time.
- The release was published from the local build; no CI build was used.
- The binaries are not code-signed.
- Hardware and second-machine coverage is recorded in
  `LVX_2_0_0_CLEAN_INSTALL_VALIDATION.md`; it is not implied by publication.

## 10. Conclusion

**LVX 2.0.0 is published and publicly downloadable.** The release page, assets,
sizes, checksums, public documentation, historical release presentation and
repository visibility were verified against the remote GitHub state.
