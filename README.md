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

## Project Goals

- [x] Load the decrypted `EBOOT.ELF` and extract functions, imports and segments
- [x] Lift PPU code to C++ and SPU workloads to C
- [x] Build and link the recompiled game against the ps3recomp runtime
- [x] Read game files straight from the ISO through a virtual filesystem (`iso_vfs`)
- [x] Keyboard and XInput controller mapping
- [ ] Close the remaining missing HLE NIDs (`analysis/missing_nids.txt`)
- [ ] Stable RSX â†’ Direct3D 12 rendering
- [ ] Validate full gameplay, audio and SPU workloads
- [ ] Online / DLC behavior (stubbed)

---

## Technology Stack

- **Recompiler & Runtime:** [sp00nznet/ps3recomp](https://github.com/sp00nznet/ps3recomp) (fork [kelvin-quida/ps3recomp](https://github.com/kelvin-quida/ps3recomp), branch `mlb15-recomp`, as a git submodule in `ps3recomp/`)
- **Language:** C++ / C (MSVC on Windows x64)
- **Build System:** CMake + Ninja
- **Graphics:** RSX â†’ Direct3D 12
- **Input:** XInput + keyboard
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
       --output recompiled/
   ```

4. **Configure and build with CMake + Ninja:**
   ```powershell
   cmake -B build -G Ninja -DPS3RECOMP_DIR=ps3recomp
   cmake --build build
   ```

5. **Run:**
   ```powershell
   $env:PS3_ISO_PATH = "C:\path\to\MLB 15 - The Show (USA).iso"
   $env:PS3_ISO_DKEY = "<your disc key>"
   .\Play_MLB15.bat
   ```

---

## Controls

| PS3 | Keyboard | Xbox |
| --- | --- | --- |
| D-Pad / Left stick | Arrow keys | D-Pad / Left stick |
| Cross | Z | A |
| Circle | X | B |
| Square | A | X |
| Triangle | S | Y |
| L1 / R1 | Q / W | LB / RB |
| L2 / R2 | 1 / 2 | LT / RT |
| Start / Select | Enter / Tab | Start / Back |

---

## Compatibility Status

| Feature | Status | Notes |
| --- | --- | --- |
| PPU recompilation & link | **Working** | Generated into `recompiled/` |
| SPU recompilation | **In progress** | Workloads generated into `spu/` |
| ISO virtual filesystem | **Working** | `iso_vfs.c` |
| Direct3D 12 rendering | **In progress** | RSX backend in the runtime |
| Input | **Working** | Keyboard + XInput |
| Gameplay & A/V sync | **Not tested** | â€” |
| Online / DLC | **Not tested** | â€” |

---

## Project Structure

```text
â”œâ”€â”€ analysis/             # Loader output, missing NIDs, helper scripts
â”œâ”€â”€ cmake/                # Build helpers (PortExtensions.cmake)
â”œâ”€â”€ gamedata/             # Emulated HDD / trophy data
â”œâ”€â”€ tests/                # HLE NID and port-extension tests
â”œâ”€â”€ CMakeLists.txt        # Native build definition
â”œâ”€â”€ config.toml           # Project settings (reference)
â”œâ”€â”€ guest_arena.h         # Guest memory arena (4 GB aligned)
â”œâ”€â”€ iso_vfs.c / .h        # ISO-backed virtual filesystem
â”œâ”€â”€ main.cpp              # Entry point
â”œâ”€â”€ Play_MLB15.bat        # Launcher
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



