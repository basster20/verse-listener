# LVX 2.0.0 — Clean Install Validation

## 1. Environment

| Item | Value |
|---|---|
| Host | Windows 11 x64 |
| Installer | `LVX-Setup-2.0.0-x64.exe` |
| Installer SHA-256 | `cfbb03baea40985d31ccd99e4161148f218855f0d59512e5dbc7208db873f8d9` |
| Portable SHA-256 | `99adbc7010480db153fdb3cc1590eb25a7df73a5f05f0bc55e782ee081061080` |
| Install test directory | `%TEMP%\LVX Install Test` |
| Portable test directory | `%TEMP%\LVX Portable Test\LVX-Portable-2.0.0-x64` |
| Validation | Packaged runtime with a restricted `PATH` |

The test used the release artifacts, not the PyInstaller tree and not the
development virtual environment. A separate Windows account or second physical
computer was not available; see section 8.

## 2. Installer

Command shape:

```text
LVX-Setup-2.0.0-x64.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /DIR="%TEMP%\LVX Install Test"
```

The `/DIR` value was quoted. An unquoted path containing spaces splits at the
first space and installs to the wrong directory; the harness uses quotes.

Observed:

| Check | Result |
|---|---|
| Installer exit code | 0 |
| Installed executable present | yes |
| Installed version metadata | 2.0.0 |
| Product name metadata | LVX |
| Install directory with spaces | accepted |
| Development environment required | no |

## 3. Installed application

The installed `LVX.exe` was started with a restricted `PATH` and without
development environment variables.

| Check | Result |
|---|---|
| Process starts | yes |
| Qt/QML loads from installed files | yes |
| Bundled Nemotron model discovered | yes |
| Speech readiness reached | yes |
| Bible corpus discovered | yes |
| Semantic resources discovered | yes |
| Normal window close | exit code 0 |
| Owned LVX/Nemotron processes after close | 0 |

A separate retrieval probe loaded 31,102 verses and 31,078 semantic rows and
exited 0. `--screens` also exited 0.

## 4. First-run settings

The installed build copied settings once from a pre-existing
`%LOCALAPPDATA%\VSL\VSL` folder to `%LOCALAPPDATA%\LVX\LVX`. The old folder was
not deleted. Speech-model and log folders under `%LOCALAPPDATA%\VSL` remained
available for compatibility.

## 5. Portable distribution

The ZIP was extracted to a path containing spaces:

```text
%TEMP%\LVX Portable Test\LVX-Portable-2.0.0-x64
```

| Check | Result |
|---|---|
| Extraction | complete, 3,348 files |
| `LVX.exe --screens` | exit 0 |
| Retrieval probe | 31,102 verses, 31,078 semantic rows, exit 0 |
| Normal launch | reached bundled Nemotron readiness in 16.2 s |
| Window close | exit 0 |
| Owned processes after close | 0 |
| Reliance on source tree | none |
| Reliance on installed VSL/LVX | none |

## 6. Uninstall

The uninstaller was run while the installed application was open.

| Check | Result |
|---|---|
| Uninstaller exit code | 0 |
| Running LVX instance handled | closed by the scoped uninstall logic |
| Orphaned LVX/Nemotron processes | 0 |
| Installed files remaining | 0 |
| Unrelated files deleted | none observed |
| User settings preserved | yes |

The uninstaller identifies processes by the executable path of the installation;
it does not terminate portable copies or unrelated applications by image name.

## 7. NDI from the packaged build

A real loopback NDI sender/receiver exchange was run from the packaged build:

| Check | Result |
|---|---|
| Sender starts | yes |
| Source discovered by receiver | yes |
| Frame format | BGRA |
| Resolution | 1280×720 |
| Frame rate | 30000/1001 |
| Stride | correct |
| Frames received | yes |

The synthetic verify harness later exits 139 when it grabs canvas pixels for its
own comparison. The same exit reproduces from the source tree, so it is not
caused by packaging. The real wire exchange above completed before that point.

## 8. Not tested

- A clean Windows account or a second physical computer.
- An external NDI receiver on another machine.
- Physical HDMI output to a second display.
- A hardware microphone or multichannel interface.
- Windows 10.
- Installer shortcut creation was not separately asserted.

These remain limitations. They are not claimed as passes.

## 9. Conclusion

The installer installs, launches, initialises the bundled runtime, presents
Scripture, closes cleanly and uninstalls without leaving processes or files. The
portable distribution runs from a path with spaces without installation. This is
sufficient packaged-runtime validation for release, with the hardware and
second-machine gaps recorded above.
