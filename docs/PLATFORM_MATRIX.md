# Platform matrix

What was actually executed, and where. "Tested" means a command was run on this
machine and its output is in the repository; nothing below is a guess about
another OS.

## This machine

| item | value |
|---|---|
| OS | Windows 11 (`Windows-11-10.0.26200-SP0`) |
| CPU | Intel64 Family 6 Model 158 (GenuineIntel) |
| Python | 3.13.7 |
| PySide6 / Qt | 6.12.0 / 6.12.0 |
| Renderer | Qt RHI, Direct3D11 |
| Screens | 1 × `\\.\DISPLAY1`, 1536×864 logical at DPR 1.25 (1920×1080 physical) |
| Fonts visible to Qt | 351 families, plus the bundled Figtree variable font |

## Feature coverage by platform

| capability | Windows 11 | Linux | macOS |
|---|---|---|---|
| Operator window, Theme Designer UI | Tested | Not tested | Not tested |
| Two independent output windows | Tested (same screen) | Not tested | Not tested |
| Screen enumeration / assignment | Tested (1 screen) | Not tested | Not tested |
| Full screen / resize per output | Tested (windowed + full screen) | Not tested | Not tested |
| Shared state, clear/black/restore | Tested | Not tested | Not tested |
| Themes: save/import/export | Tested | Not tested | Not tested |
| Font resolution + fallback | Tested | Not tested | Not tested |
| Process memory sampling | Tested (`K32GetProcessMemoryInfo` + `tracemalloc`) | Code path present, untested | Code path present (`ru_maxrss`), untested |
| Latency instrumentation | Tested | Not tested | Not tested |
| Offscreen render tests | Tested (software backend) | Not tested | Not tested |
| Multi-monitor independence | **Not tested** — only one screen attached | Not tested | Not tested |
| Physical scanout latency | **Not measured** anywhere | — | — |

## Notes and limitations

- Only one display was available, so "both outputs on separate screens"
  [INFERRED] from the per-window screen/full-screen code, not [OBSERVED].
  Both outputs were verified on the same screen, including independent clear,
  blackout, restore and identical pixels at four sizes.
- Linux/macOS: the platform-specific code is limited to `services/memory.py`
  (`/proc/self/status`, `ru_maxrss`) and the Qt backend. No Linux or macOS run
  was performed, so nothing about those platforms is claimed beyond "the code
  paths exist and are isolated".
- Windows display scaling is 125%, so logical window sizes are multiplied by
  1.25 in every screenshot (`manifest.json` records `device_pixel_ratio`).
- The offscreen test configuration reports **zero** system font families on
  Windows; the tests therefore use the bundled Figtree and assert on geometry
  and pixels, not on family names. The real platform reports 351 families.
