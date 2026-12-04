# NeMo-Speech.cpp 0.3.0 — component notices

This directory contains the NeMo-Speech.cpp inference server that VSL ships as
a separate executable (`nemo-speech.exe`) plus its shared libraries.

| Component | Files | Licence |
|---|---|---|
| NeMo-Speech.cpp 0.3.0 (NVIDIA Corporation and contributors) | `nemo-speech.exe`, `nemo_speech_*.dll` | Apache License 2.0 — see `LICENSE` in this directory |
| ggml (ggml-org) | `ggml.dll`, `ggml-base.dll`, `ggml-cpu.dll` | MIT |
| llama.cpp (ggml-org) | `llama.dll`, `llama-common.dll` | MIT |
| Microsoft Visual C++ runtime redistributables | `msvcp140*.dll`, `vcruntime140*.dll`, `concrt140.dll`, `vcomp140.dll` | Microsoft Visual Studio redistributable terms |

The binaries are redistributed unmodified. Upstream sources:

- <https://github.com/NVIDIA/NeMo-Speech.cpp> (tag `v0.3.0`, revision `69154fdf9de0e77f7c62d4472245fff7c79fd8f5`)
- <https://github.com/ggml-org/ggml>
- <https://github.com/ggml-org/llama.cpp>

NeMo-Speech.cpp and these components are **not** covered by the NVIDIA Open
Model License. That licence applies only to the Nemotron model weights, whose
agreement and notice are installed at `resources/licenses/nvidia/`.

The Visual C++ runtime DLLs may alternatively be satisfied by the Microsoft
Visual C++ Redistributable already present on the target machine; VSL ships
them so the application does not require a separate redistributable install.
