# MLB 15 The Show — Static Recompilation (PS3 → Windows x64)

```
 __  __ _     ____    _  ____
|  \/  | |   | __ )  / |/ ___|
| |\/| | |   |  _ \  | |\___ \
| |  | | |___| |_) | | | ___) |
|_|  |_|_____|____/  |_||____/    R E C O M P
```

A native Windows port of **MLB 15: The Show** (PS3, `BCUS00236`) built by
**statically recompiling** the game's PowerPC (PPU) and Cell SPU code into C/C++,
then linking it against a high-level-emulation runtime from
[ps3recomp](https://github.com/sp00nznet/ps3recomp). No interpreter, no JIT:
the game's machine code becomes ordinary compiled code.

> **Status: work in progress.** The recompiled game boots through the runtime;
> HLE coverage (NIDs, filesystem, RSX/graphics, SPU workloads) is still being filled in.

## How it works

```
EBOOT.BIN ──decrypt──▶ EBOOT.ELF
                          │
              ppu_loader / ppu_lifter
                          ▼
         recompiled/*.cpp   (PPU → C++)      spu/*/spu_recomp.c (SPU → C)
                          │                           │
                          └──────────┬────────────────┘
                                     ▼
              main.cpp + stubs.cpp + port_extension.cpp
                                     ▼
                   ps3recomp runtime (HLE: syscalls, cell*, RSX → D3D12)
                                     ▼
                              MLB15Recomp.exe
```

## Repository layout

| Path | What it is |
|------|------------|
| `main.cpp` | Boots the runtime and jumps into the recompiled entry point |
| `stubs.cpp` | HLE bridges for functions the runtime doesn't cover yet |
| `port_extension.cpp/.h` | MLB 15–specific runtime extensions |
| `iso_vfs.c/.h` | Virtual filesystem that reads straight from the game ISO |
| `guest_arena.h` | Guest memory arena mapped on a 4 GB boundary |
| `analysis/` | Loader output (functions, imports, missing NIDs) and helper scripts |
| `cmake/` | Build helpers (`PortExtensions.cmake`) |
| `tests/` | HLE NID and port-extension tests |
| `gamedata/` | Emulated HDD/trophy data |
| `config.toml` | Reference project settings |
| `Play_MLB15.bat` | Launcher |

Not tracked (generated or copyrighted): `recompiled/`, `spu/`, `spu_images/`,
`build/`, `vfs/`, `input/`, and the `ps3recomp/` runtime checkout.

## Building

You need to supply your own legally obtained copy of the game.

1. Clone the runtime into `ps3recomp/`:
   ```bash
   git clone https://github.com/sp00nznet/ps3recomp.git
   ```
2. Decrypt `EBOOT.BIN` to `input/EBOOT.ELF`.
3. Load and lift:
   ```bash
   python ps3recomp/tools/ppu_loader.py input/EBOOT.ELF -o analysis/
   python ps3recomp/tools/ppu_lifter.py input/EBOOT.ELF \
       --functions analysis/EBOOT.functions.json \
       --hle-stubs analysis/EBOOT.imports.json \
       --output recompiled/
   ```
4. Configure and build (MSVC + Ninja, Windows x64):
   ```bash
   cmake -B build -G Ninja -DPS3RECOMP_DIR=ps3recomp
   cmake --build build
   ```

## Running

```bat
set PS3_ISO_PATH=C:\path\to\MLB 15 - The Show (USA).iso
set PS3_ISO_DKEY=<your disc key>
Play_MLB15.bat
```

## Controls

| PS3 | Keyboard | Xbox |
|-----|----------|------|
| D-Pad / Left stick | Arrow keys | D-Pad / Left stick |
| Cross | Z | A |
| Circle | X | B |
| Square | A | X |
| Triangle | S | Y |
| L1 / R1 | Q / W | LB / RB |
| L2 / R2 | 1 / 2 | LT / RT |
| Start / Select | Enter / Tab | Start / Back |

## Legal

This repository contains **no game code, assets or keys** from Sony San Diego /
Sony. It is a toolkit for recompiling a copy of the game you own. Not
affiliated with or endorsed by Sony Interactive Entertainment or MLB.

## Credits

- [ps3recomp](https://github.com/sp00nznet/ps3recomp) — lifter, runtime and HLE libraries
