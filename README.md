# MLB 15 Recomp

<p align="center">
  <strong>An experimental native Windows x64 static recompilation project for MLB 15: The Show (PlayStation 3).</strong>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Platform-Windows%20x64-blue" alt="Platform: Windows x64" />
  <img src="https://img.shields.io/badge/Language-C%2B%2B-blue" alt="Language: C++" />
  <img src="https://img.shields.io/badge/Runtime-ps3recomp-informational" alt="Runtime: ps3recomp" />
  <img src="https://img.shields.io/badge/Graphics-Direct3D%2012-informational" alt="Graphics: Direct3D 12" />
  <img src="https://img.shields.io/badge/Status-Experimental-orange" alt="Status: Experimental" />
  <img src="https://img.shields.io/badge/License-BSD--3--Clause-green" alt="License: BSD-3-Clause" />
</p>

<p align="center">
  <a href="https://recomplauncher.com"><picture><source media="(prefers-color-scheme: dark)" srcset="https://recomplauncher.com/assets/press/launcher/badge-light.svg"><img alt="Get it on RecompLauncher" src="https://recomplauncher.com/assets/press/launcher/badge-dark.svg" height="48"></picture></a>
</p>

---

## About

**MLB 15 Recomp** is an experimental, community-driven project aimed at bringing the PlayStation 3 release of *MLB 15: The Show* (`BCUS00236`) to Windows x64 via **static recompilation**.

Instead of traditional dynamic emulation, the project uses the **[ps3recomp](https://github.com/sp00nznet/ps3recomp)** toolchain to translate PowerPC (Cell PPU) instructions from the original `EBOOT.ELF` into native C++, and Cell SPU programs into C, paired with an HLE runtime (syscalls, `cell*` libraries) and an RSX â†’ Direct3D 12 graphics backend.

> [!NOTE]
> This repository contains **only** configuration, build scripts, and native compatibility code. No original game executables, disc assets, audio, or copyrighted Sony San Diego / Sony files are included.

---

## Stats

> **Current Stage (`0.7.0`): Stage 6 / 6 — Feature-Complete & Native Polish (In Progress)**\
> Stages 1–5 are complete; active work focuses on native PC polish and remaining shader/rendering edge cases. Local Online / **Diamond Dynasty** server support is included and started automatically by `MLB15Launcher.exe` (see [docs/ONLINE_SERVER.md](docs/ONLINE_SERVER.md)).

| Stage | Status | Project State |
| --- | --- | --- |
| **1. Lifting & Native Compilation** | **Done** | `15,528` PPU functions (`258` C/C++ files in `recompiled/`) and `14` SPU modules (`spu/`) lifted, compiled, and linked against `ps3recomp` without missing critical symbols. |
| **2. Boot & OS Layer (Kernel HLE)** | **Done** | `4 GB` guest arena (`guest_arena.h`), big-endian handling, ISO/folder VFS (`iso_vfs.c`), `cellSpurs` threading/sync, and `314/426` (`73.7%`) runtime HLE imports + `stubs.cpp`. |
| **3. Intro & Menus** | **Done** | RSX → Direct3D 12 swapchain & 2D/UI pipeline (with scissor clipping), XInput + keyboard input, savedata/trophy init (`gamedata/`), and stable menu navigation. |
| **4. In-Game** | **Done** | Full 3D stadium/player rendering, SPU audio & Edge geometry workloads, WASAPI audio, and mid-game/transition stability fixes (`0.2.5`–`0.2.9`). |
| **5. Playable** | **Done** | Offline modes run with 60 Hz QPC frame pacing, reliable rendering, stable audio, mapped controls, and persistent Save/Load. |
| **6. Feature-Complete & Native Polish** | **In Progress** | Includes native AVX2 Edge HLE, GPU vertex fetch, static VRAM cache, `720p`–`4K` internal scaling, borderless fullscreen, DPI awareness, and `MLB15Launcher.exe`; ongoing shader/edge-case polish. |

---

## Technology Stack

- **Recompiler & Runtime:** [sp00nznet/ps3recomp](https://github.com/sp00nznet/ps3recomp) (fork [kelvin-quida/ps3recomp](https://github.com/kelvin-quida/ps3recomp), branch `mlb15-recomp`, as a git submodule in `ps3recomp/`)
- **Language:** C++ / C (MSVC on Windows x64)
- **Build System:** CMake + Ninja
- **Graphics:** RSX â†’ Direct3D 12
- **Input on Windows:** SDL3 gamepads (Xbox, DualShock 4 and DualSense), with a keyboard fallback on player 1.
- **DualShock 3 on Windows:** Use [DsHidMini](https://github.com/nefarius/DsHidMini) in [SXS mode](https://docs.nefarius.at/projects/DsHidMini/v3/HID-Device-Modes-Explained/) or the Sony SIXAXIS driver. For Bluetooth with DsHidMini, also use [BthPS3](https://github.com/nefarius/BthPS3).
- **Analysis tooling:** Python scripts in `analysis/`

---

## Requirements

- **OS:** 64-bit Windows 10 or 11 with a Direct3D 12-capable GPU
- **Toolchain:** Git, Visual Studio 2022 (Desktop development with C++), CMake, Ninja, Python 3.10+
- **Game Files:** Your own legally obtained copy of *MLB 15: The Show (USA)*:
  - `Title ID`: `BCUS00236`
  - A decrypted `EBOOT.ELF` (from `EBOOT.BIN`) in `input/`
  - The game ISO and its disc key (for the virtual filesystem)

---

## Building

1. **Initialize the submodule (ps3recomp fork with the MLB 15 runtime changes):**
   ```powershell
   git submodule update --init --recursive
   ```

2. **Put your decrypted game files in `input/`** (`EBOOT.ELF`, `PARAM.SFO`).

3. **Load and lift the executable:**
   ```powershell
   python ps3recomp/tools/ppu_loader.py input/EBOOT.ELF -o analysis/
   python ps3recomp/tools/ppu_lifter.py input/EBOOT.ELF `
       --functions analysis/EBOOT.functions.json `
       --hle-stubs analysis/EBOOT.imports.json `
       --resv-open-count `
       --output recompiled/
   ```

   If you have the generated SPU jobs in `spu/`, generate the additional startup overlay before building. The script checks the BCUS00236 module hash and expects `spu/jobmods_manifest.json`.

   ```powershell
   python tools/lift_start_job.py input/EBOOT.ELF
   ```

4. **Configure and build with CMake + Ninja:**
   ```powershell
   cmake -B build -G Ninja -DPS3RECOMP_DIR=ps3recomp
   cmake --build build
   ```

   On Windows, CMake downloads SDL3 on the first configure and links it into the game executable.

5. **Run:**
   ```powershell
   $env:PS3_ISO_PATH = "C:\path\to\MLB 15 - The Show (USA).iso"
   $env:PS3_ISO_DKEY = "<your disc key>"
   .\bat\Play_MLB15.bat
   ```

Cinematic depth of field is disabled by default in the base disc build (BCUS00236) to keep camera transitions sharp. Set `MLB15_DEPTH_OF_FIELD=1` before launching to restore the original blur.

### Performance and profiling

The default target is 60 FPS. Enable **Unlock FPS** in the launcher or pass `--unlock-fps` for uncapped gameplay with VSync disabled. On BCUS00236 v01.00 the runtime checks the frame timer constants before changing the simulation time step and keeps menu timing at 60 Hz. To disable VSync while retaining the cap, use `--vsync=off --flip-pacing=adaptive`.

The D3D12 backend uses asynchronous pipeline compilation and GPU processing for supported Edge jobs. To isolate rendering issues, set `PS3RECOMP_ASYNC_PSO=0` or `D3D12_GPU_EDGE=0` individually before launch. Use `EDGE_HLE_STATS=1` to log job counts.

With clang-cl, configure with `-DMLB15_PROFILE_SYMBOLS=ON` for PDB and MAP files. The optional `-DMLB15_FAST_PPU=ON` enables fast floating point and AVX2 for translated PPU code and requires a full rebuild. It can change NaN handling.

```powershell
.\tools\profile.ps1 -Game "C:\path\to\dump" -Eboot input\EBOOT.ELF -Deep -UnlockFps
```

Close the game after the capture window to generate reports under `build/profiling/`. For a frame-by-frame breakdown, run `python tools/critical_path.py <capture-directory>`.

---

## Project Structure

```text
â”œâ”€â”€ analysis/             # Loader output, missing NIDs, helper scripts
â”œâ”€â”€ cmake/                # Build helpers (PortExtensions.cmake)
â”œâ”€â”€ docs/                 # Technical documentation (ONLINE_SERVER.md)
â”œâ”€â”€ gamedata/             # Emulated HDD / trophy data
â”œâ”€â”€ launcher/             # Standalone Win32 GUI launcher (MLB15Launcher.exe)
â”œâ”€â”€ server/               # Local loopback Online / Diamond Dynasty server (Python 3 stdlib)
â”œâ”€â”€ tests/                # HLE NID and port-extension tests
â”œâ”€â”€ CMakeLists.txt        # Native build definition
â”œâ”€â”€ config.toml           # Project settings (reference)
â”œâ”€â”€ guest_arena.h         # Guest memory arena (4 GB aligned)
â”œâ”€â”€ iso_vfs.c / .h        # ISO-backed virtual filesystem
â”œâ”€â”€ main.cpp              # Entry point
â”œâ”€â”€ bat/                  # Launch scripts (Play_MLB15*.bat)
â”œâ”€â”€ port_extension.cpp/.h # MLB 15-specific runtime extensions
â””â”€â”€ stubs.cpp             # HLE bridges for unimplemented functions
```

Not tracked (generated or copyrighted): `recompiled/`, `spu/`, `spu_images/`, `build/`, `vfs/`, `input/`.

---

## Contributing

Contributions, missing-NID implementations, bug reports and compatibility fixes are welcome. Open an issue or pull request.

---

## Legal Disclaimer

This is an independent, non-commercial reverse-engineering and preservation project.
*MLB 15: The Show* is a trademark of Sony Interactive Entertainment. MLB and Major League Baseball trademarks belong to MLB Advanced Media.
This project is not affiliated with, endorsed by, or sponsored by Sony or MLB.
No copyrighted game binaries, music, textures, or assets are distributed in this repository. Users must supply their own legally obtained game files.

## Credits

- [ps3recomp](https://github.com/sp00nznet/ps3recomp) â€” lifter, runtime and HLE libraries

## License & Third-Party Notices

Original contributions in this repository are licensed under the **BSD 3-Clause License** - see [LICENSE](LICENSE).
**ps3recomp** (MIT) retains its original notice. See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).



