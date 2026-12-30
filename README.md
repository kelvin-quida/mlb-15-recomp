# MLB 15 Recomp

<p align="center">
  <strong>Native Windows x64 static recompilation port of <em>MLB 15: The Show</em> (PlayStation 3, <code>BCUS00236</code>).</strong>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Release-v0.9.2-blue" alt="Release: v0.9.2" />
  <img src="https://img.shields.io/badge/Platform-Windows%20x64-0078D6" alt="Platform: Windows x64" />
  <img src="https://img.shields.io/badge/Method-Static%20Recompilation-informational" alt="Method: Static Recompilation" />
  <img src="https://img.shields.io/badge/Runtime-ps3recomp%20%40%203b03fa0-informational" alt="Runtime: ps3recomp @ 3b03fa0" />
  <img src="https://img.shields.io/badge/Graphics-Direct3D%2012-blueviolet" alt="Graphics: Direct3D 12" />
  <img src="https://img.shields.io/badge/Language-C%2B%2B20%20%2F%20C17-blue" alt="Language: C++20 / C17" />
  <img src="https://img.shields.io/badge/Status-Playable%20%2F%20Active%20Polish-orange" alt="Status: Playable / Active Polish" />
  <img src="https://img.shields.io/badge/License-BSD--3--Clause-green" alt="License: BSD-3-Clause" />
</p>

<p align="center">
  <a href="https://recomplauncher.com"><picture><source media="(prefers-color-scheme: dark)" srcset="https://recomplauncher.com/assets/press/launcher/badge-light.svg"><img alt="Get it on RecompLauncher" src="https://recomplauncher.com/assets/press/launcher/badge-dark.svg" height="48"></picture></a>
</p>

<p align="center">
  <a href="#overview">Overview</a> •
  <a href="#project-status">Status</a> •
  <a href="#game-mode-compatibility">Modes</a> •
  <a href="#system-requirements">Requirements</a> •
  <a href="#installation--quick-start">Quick Start</a> •
  <a href="#graphics--performance">Performance</a> •
  <a href="#online-multiplayer-local-server">Diamond Dynasty</a> •
  <a href="#building-from-source">Build</a>
</p>

---

## Overview

**MLB 15 Recomp** is a community-driven **static recompilation** port of *MLB 15: The Show* for PlayStation 3 (`BCUS00236`, USA disc v01.00) targeting native **Windows x64**.

Using the **[ps3recomp](https://github.com/sp00nznet/ps3recomp)** toolchain (fork [kelvin-quida/ps3recomp](https://github.com/kelvin-quida/ps3recomp)), the project translates original Cell PPU (PowerPC64) instructions from `EBOOT.ELF` into native C/C++ and Cell SPU programs into C **ahead of time**. At runtime, the compiled executable links against:

- An **HLE OS & library runtime** implementing PlayStation 3 `lv2` syscalls and `cell*` / `sceNp*` modules.
- A **hybrid Edge Geometry HLE engine** combining Direct3D 12 GPU compute offload (`CS_EdgeDecompress` + `CS_EdgeCull`) and native AVX2/FMA CPU paths, with automatic fallback to statically recompiled SPU code.
- An **RSX → Direct3D 12 renderer** with NV40-to-HLSL shader decompilation, asynchronous pipeline compilation, and persistent disk caches.
- An **in-place PS3 ISO virtual filesystem** (`iso_vfs.c`) supporting both decrypted and Redump/3k3y encrypted ISOs.
- A **local loopback server** (`server/`) restoring solo **Diamond Dynasty** without Sony servers.

> **Not an emulator or native source port:** No JIT/dynamic recompilation runs at runtime, and no original source code was available. This project is static recompilation paired with HLE system libraries and graphics translation. For technical internals, see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

> [!IMPORTANT]
> This repository contains **zero** copyrighted game binaries, disc images, decryption keys, rosters, audio, textures, or Sony / MLB assets. You must provide your own legally obtained copy of *MLB 15: The Show (USA — `BCUS00236`)*.

---

## Project Status

**Latest Release: [`v0.9.2`](RELEASE_NOTES.md)** — **Stage 6 / 6: Feature-Complete & Native Polish (In Progress)**\
Pinned runtime: `ps3recomp @ 3b03fa0` (branch `codex/mlb-recomp`).

Offline modes and solo Diamond Dynasty are playable end-to-end on Windows x64. Active development focuses on shader/rendering edge-case polish, controller hardware testing, and local **Online Franchise** support (in progress, not yet included in `v0.9.2`).

| Stage | Status | Summary |
| --- | --- | --- |
| **1. Lifting & Native Compilation** | **Done** | `15,528` PPU functions (`258` C/C++ files in `recompiled/`) and `15` SPU modules (`spu/`, including `jobmod_start`) statically lifted, compiled, and linked without missing critical symbols. |
| **2. Boot & OS Layer (Kernel HLE)** | **Done** | `4 GB` demand-paged guest VM (`main.cpp` / `guest_arena.h`), big-endian memory access, fast ISO/folder VFS (`iso_vfs.c`), `cellSpurs` sync/scheduling, and `314/426` (`73.7%`) base HLE NID coverage + `stubs.cpp`. |
| **3. Intro & Menus** | **Done** | RSX → Direct3D 12 swapchain & UI pipeline (hardware scissor clipping), SDL3 gamepad + keyboard input, savedata/trophy init (`gamedata/`), and stable menu navigation. |
| **4. In-Game** | **Done** | Full 3D stadium/player rendering, video boards, daytime sun shadows, Broadcast transitions, WASAPI audio, and FIFO/SPU sync freeze fixes (`0.2.5`–`0.2.9`, `0.6.0`, `0.8.0`). |
| **5. Playable** | **Done** | Offline modes and solo **Diamond Dynasty** (local server, `v0.9.0`–`v0.9.2`) run with persistent saves, mapped controls, stable audio, and 60 Hz or unlocked gameplay pacing. |
| **6. Feature-Complete & Native Polish** | **In Progress** | Includes GPU+AVX2 Edge HLE, GPU vertex fetch, static VRAM cache, `720p`–`4K` internal scaling, borderless fullscreen, DPI awareness, async shader/PSO caches, `MLB15Launcher.exe`, and RecompLauncher integration; ongoing rendering/mode polish. |

---

## Features

### Implemented (Released through `v0.9.2`)

- **Higher Internal Resolutions & Filtering:** Native internal 3D rendering at `720p` (`1280×720`), `900p`, `1080p`, `1440p`, and `4K` (`3840×2160`) with `WPOS`, viewport, scissor, and shadow compensation, full 2D mipmap uploads, and configurable anisotropic filtering (`Off`–`16x`, default `8x`).
- **Borderless Fullscreen & DPI Awareness:** Per-Monitor V2 DPI awareness prevents blurry Windows display scaling at high resolutions.
- **Unlocked Gameplay FPS (`--unlock-fps`):** Optional framerate unlock on `BCUS00236` v01.00 using an `8192 Hz` simulation `dt` grid while keeping menus, fades, and loading screens capped at `60 Hz`.
- **Sharper Broadcast Transitions:** Disables the 4 v01.00 cinematic depth-of-field blur exports by default to keep text and camera cuts sharp (restore original blur with `MLB15_DEPTH_OF_FIELD=1`).
- **Async Shaders & Persistent Disk Caches:** Background compilation for graphics PSOs, vertex shaders, and VRAM offscreen render targets, plus packed DXBC and `ID3D12PipelineLibrary` disk caches.
- **Hybrid Edge Geometry HLE:** Offloads PS3 Edge SPU skinning (LBS/DQS), blendshapes, and ordered triangle culling to D3D12 compute shaders and AVX2/FMA CPU paths.
- **Fast In-Place ISO Streaming:** Reads Redump/3k3y encrypted (`.dkey`) or decrypted `.iso` images directly via a `128 KB` block reader + `16 MB` LRU cache, skipping the ~10 GB background WAD install.
- **Modern Controller Input:** Statically linked **SDL3** gamepad support on a dedicated polling thread (Xbox, DualSense, DualShock 4, DualShock 3 via SIXAXIS/DsHidMini) with dual-motor rumble and Player 1 keyboard fallback.
- **Built-in Local Diamond Dynasty Server:** Zero-setup solo Diamond Dynasty (`127.0.0.1`) with bundled embeddable **Python 3.13.3** in Windows releases, automatic first-launch disc asset extraction, 1,297 real 2015 players, 30 Legends, Collections, Marketplace, 66 stadiums, Dynasty Player, daily login rewards, and automatic shutdown on exit.
- **Standalone Launcher & RecompLauncher Support:** Ships with `MLB15Launcher.exe` (file validation, `EBOOT.BIN` extractor, settings, logs, automatic local server) and `recomplauncher.json` (with `--online` enabled by default as of `v0.9.2`).

### Experimental / In-Progress

- **Online Franchise (Local Server)** *(in development, not yet released in `v0.9.2`)*: Planned SQLite-backed local franchise mode focusing first on a solo MVP (league creation, roster import, CPU teams, sliders, scheduling, Play vs CPU, stats, and standings).
- **Unlocked FPS (`--unlock-fps`):** Functional in testing on `BCUS00236` v01.00; remains opt-in because timing edge cases across all game modes have not been exhaustively audited.
- **`-DMLB15_FAST_PPU=ON` CMake Option:** Enables `PPU_FAST_FP` and AVX2 on lifted PPU code for developers; opt-in because it can alter NaN handling.

---

## Game Mode Compatibility

Statuses reflect verified evidence in `RELEASE_NOTES.md`, `docs/ONLINE_SERVER.md`, and source code. Modes without explicit verification records are marked **Untested**.

| Game Mode | Status | Notes |
| --- | --- | --- |
| **Exhibition (Play Now)** | **Playable** | Verified across day/night games, Broadcast mode, stadium video boards, team logos, and second-match transitions. |
| **Franchise (Offline)** | **Playable** | Save/load and calendar advance verified after the `v0.6.1` save-slot replacement fix. |
| **Road to the Show (RTTS)** | **Playable** | Save/load and training upgrades verified after the `v0.6.1` fix. |
| **Season (Offline)** | **Playable** | Covered by offline playable modes and save/load path. |
| **Diamond Dynasty (Solo / Local Server)** | **Playable** | Play vs CPU (30 MLB teams), Extra Innings (6 CPU teams), packs, 30 Legends, Collections, offline Marketplace fills, 66 stadiums, Dynasty Player, equipment/sponsorships, uniforms/logos, daily login stamps, 16 achievements, and 2015 boxscore/player stats. |
| **Online Franchise (Local Server)** | **Experimental** | *In development (not yet in `v0.9.2` release).* Solo MVP in progress. |
| **Postseason / Home Run Derby / Practice** | **Untested** | Not individually documented in release validation logs. |
| **Online PvP / Head-to-Head / PSN Leaderboards** | **Unsupported** | Official Sony servers are offline; the local server is loopback solo-only. |
| **PSN Store / Real-Money Stubs** | **Unsupported** | `sceNpCommerce2` is stubbed (`CELL_ENOSYS`); Stubs are earned locally in solo DD. |
| **PS Move / PS Eye / Voice Chat / Video Export** | **Unsupported** | `libgem`, `cellCamera`, `cellMic`, `cellVoice`, `cellRec`, `cellSearchUtility`, and `cellVideoExportUtility` are stubbed. |

---

## System Requirements

| Component | Minimum (Examples) | Recommended / Reference |
| --- | --- | --- |
| **OS** | Windows 10 or Windows 11 (64-bit) | Windows 10 or Windows 11 (64-bit) |
| **CPU** | x86-64 with **AVX2 + FMA** (e.g., Intel Core i5-4570 / AMD Ryzen 3 1200 or newer) | 6+ core AVX2 CPU (e.g., **AMD Ryzen 5 5600G** *(tested)* / Intel Core i5-10400 or newer) |
| **GPU** | **Direct3D 12** Feature Level `11_0` (e.g., NVIDIA GeForce GTX 960 / AMD Radeon RX 470 or newer) | Direct3D 12 GPU (e.g., **AMD Radeon RX 6650 XT** *(tested)* / NVIDIA GeForce RTX 3060 or newer) |
| **RAM** | 8 GB *(estimated; not formally benchmarked)* | 16 GB *(recommended)* |
| **Storage** | ≥ **5 GB free on `C:`** + space for your own game ISO/folder (SSD recommended) | SSD with ≥ **5 GB free on `C:`** + space for game ISO/folder |
| **Graphics API** | Direct3D 12 | Direct3D 12 |
| **Python** | None required for releases (`server/python/` bundles Python 3.13.3 embeddable) | None required |

> **Note:** **AMD Ryzen 5 5600G** + **AMD Radeon RX 6650 XT** is the verified benchmark test system. The minimum hardware models above are illustrative examples meeting the AVX2+FMA and Direct3D 12 (`FL 11_0`) requirements; lower-end hardware has not been formally benchmarked.

---

## Installation & Quick Start

### Option 1: Prebuilt Windows Release (Recommended for Players)

1. Download **`MLB15Recomp-0.9.2-win64.zip`** from the repository's Releases page.
2. Extract the entire archive into a writable folder (avoid protected locations like `Program Files`).
3. Run **`MLB15Launcher.exe`**.
4. Select your copy of *MLB 15: The Show (`BCUS00236`)*:
   - **Game ISO…** *(recommended — streamed in place with no extraction)*, or
   - **Game Folder…** *(folder containing `PS3_GAME`)*.
5. Provide your **decrypted `EBOOT.ELF`** (auto-detected if next to your ISO, inside `PS3_GAME\USRDIR\`, or in `%APPDATA%\MLB15Launcher\prepared\`).
   - If you only have an encrypted ISO, open **Settings → Extract EBOOT.BIN from ISO**, decrypt the extracted file in `%APPDATA%\MLB15Launcher\prepared\` using your own tool (e.g., RPCS3: *Utilities → Decrypt PS3 Binaries*), and return to the launcher.
6. *(Optional)* Open **Settings** to pick Resolution (`720p`–`4K`), Fullscreen, VSync, **Unlock FPS**, and Anisotropic Filtering.
7. Click **`PLAY`**. The local Diamond Dynasty server starts silently in the background and exits automatically when you close the game.

### Option 2: RecompLauncher

The release archive includes `recomplauncher.json`. As of `v0.9.2`, launching through RecompLauncher automatically enables `--online`, starts the bundled Python 3.13 local server, stores persistent saves and Diamond Dynasty profiles inside RecompLauncher's `{data}` directory, and cleans up the server on exit.

### Option 3: Command Line / Batch Scripts

```powershell
# Launch offline (uses saved mlb15_config.ini or opens Win32 file pickers on first run)
.\bat\Play_MLB15.bat

# Launch with local Diamond Dynasty server (starts server/server.py automatically)
.\bat\Play_MLB15_Online.bat

# Direct CLI launch example
.\MLB15Recomp.exe --game "C:\Games\MLB 15 - The Show (USA).iso" --eboot "C:\Games\EBOOT.elf" --resolution=1080p --fullscreen --online
```

For end-user release instructions shipped inside the ZIP, see [docs/RELEASE_README.md](docs/RELEASE_README.md).

---

## Graphics & Performance

- **Supported resolutions:** `720p` (`1280×720`, PS3 native), `900p`, `1080p`, `1440p`, and `4K` (`3840×2160`).
- **Frame-rate modes:** **60 FPS Cap** (default) or **Unlocked FPS** (`--unlock-fps`, keeping menus at `60 FPS`).

| Game Mode | FPS Mode | Resolution | Average FPS |
| --- | --- | --- | ---: |
| **Exhibition (Play Now)** | Unlocked FPS (`--unlock-fps`) | `720p` (`1280×720`) | **`94.97 FPS`** |
| **Exhibition (Play Now)** | Unlocked FPS (`--unlock-fps`) | `1080p` (`1920×1080`) | **`96.17 FPS`** |
| **Exhibition (Play Now)** | Unlocked FPS (`--unlock-fps`) | `1440p` (`2560×1440`) | **`84.30 FPS`** |
| **Exhibition (Play Now)** | Unlocked FPS (`--unlock-fps`) | `4K` (`3840×2160`) | **`94.88 FPS`** |

*Royals vs. Giants at AT&T Park (CPU vs. CPU, Day, Broadcast, 30 s per resolution) on AMD Ryzen 5 5600G + AMD Radeon RX 6650 XT, Direct3D 12, VSync off, Edge HLE (GPU + AVX2), 8x AF. Because live plays and broadcast camera cuts vary across runs (and the 4K window included a broadcast lineup overlay), averages reflect mixed match scenes.*

For detailed frametimes, shader/ISO benchmarks, CLI flags, environment variables, and profiling tools, see **[docs/CONFIGURATION_AND_PROFILING.md](docs/CONFIGURATION_AND_PROFILING.md)**.

---

## Controls

### Gamepads (Statically Linked SDL3)

Polling and dual-motor rumble run on a dedicated background thread. Reconnecting a controller reclaims its previous player slot if free.

- **Xbox controllers:** Plug & play
- **DualSense / DualShock 4:** USB or Bluetooth (native SDL3 HIDAPI)
- **DualShock 3:** Sony SIXAXIS driver or [DsHidMini](https://github.com/nefarius/DsHidMini) in [SXS mode](https://docs.nefarius.at/projects/DsHidMini/v3/HID-Device-Modes-Explained/). For Bluetooth with DsHidMini, also use [BthPS3](https://github.com/nefarius/BthPS3).

> *Validation note:* Mapping, analog sticks, rumble, reconnection, and keyboard fallback were validated with virtual devices. Physical DualSense, DualShock 4, and DualShock 3 testing is still pending.

### Keyboard Fallback (Player 1)

Active automatically on port 0 when no controller is connected (released on focus loss; disable with `PAD_NO_KEYBOARD=1`).

| Key | PS3 Input | Key | PS3 Input |
| --- | --- | --- | --- |
| Arrow keys | D-Pad / Left Stick | `Q` / `W` | L1 / R1 |
| `Z` | Cross (Confirm) | `1` / `2` | L2 / R2 |
| `X` | Circle (Back) | `Enter` | Start |
| `A` | Square | `Tab` | Select |
| `S` | Triangle | | |

---

## Online Multiplayer (Local Server)

Official PlayStation Network servers for *MLB 15: The Show* are shut down. **MLB 15 Recomp** ships with a zero-dependency Python 3 **local loopback server** (`server/`) so **Diamond Dynasty** can be played solo on your PC.

- **Architecture:** When `--online` (or `MLB15_LOCAL_SERVER=1`) is set, `src/online/mlb15_online.cpp` redirects PS3 `cellHttp` / `cellNetCtl` / `sceNp` / `cellSsl` calls to `http://127.0.0.1:10215` (HTTP/1.1 XML REST, 319+ routes from `services.xml`) alongside a TCP **`989fls`** session server on `127.0.0.1:10216` using pure-Python FIPS-197 AES-256-ECB framing.
- **Automatic disc asset extraction:** On first launch, `server/extract_disc_assets.py` reads `live_roster.zip` (**1,297 real 2015 MLB players**), `item_data.xml` (**66 stadiums, 68 equipment items, 27 sponsorships**), and `services.xml` directly from your own game disc into `server/content/` (gitignored).
- **Diamond Dynasty features:** Stubs & Tickets, Pack Shop, My Squad & Lineup/Rotation, Dynasty Player creation/training/gear bonuses, custom uniforms & logos (with defaults & ETag/304), all **30 official MLB 15 Legends** & **Collections** (`+5%` postgame Stubs bonus per completed collection), Marketplace with instant trades & simulated offline order fills, 66 unlockable stadiums, Play vs CPU (all 30 MLB teams, difficulty-weighted postgame picks), Extra Innings (6 CPU teams, Elo/Standings), 9-day daily login stamp cycle, 16 achievements, pitcher energy recovery, and real 2015 boxscore/player stats.
- **Limitations:** Solo/local loopback only — **no** online PvP/Head-to-Head matchmaking, no community vaults, and no PSN Store. Local **Online Franchise** support is currently in development and not yet included in `v0.9.2`.

See [docs/ONLINE_SERVER.md](docs/ONLINE_SERVER.md) for protocol comparisons, server flags, and CLI usage.

---

## Building from Source

### Prerequisites

- **OS:** Windows 10 or Windows 11 (64-bit)
- **Compiler / Toolchain:** Visual Studio 2022 (*Desktop development with C++*) **with Clang/LLVM (`clang-cl`)** — *recommended/required for SPU `musttail` indirect-branch dispatch so guest loops do not overflow the host stack*
- **Build Tools:** CMake `3.20+`, Ninja, Git, Python `3.10+`
- **Game Inputs:** Your decrypted `BCUS00236` `EBOOT.ELF` and `PARAM.SFO` placed in `input/`

### Build Steps

1. **Clone and initialize the `ps3recomp` submodule:**
   ```powershell
   git clone https://github.com/kelvin-quida/mlb-15-recomp.git
   cd mlb-15-recomp
   git submodule update --init --recursive
   ```

2. **Place your decrypted `EBOOT.ELF` and `PARAM.SFO` in `input/`.**

3. **Analyze and statically lift the PPU executable:**
   ```powershell
   python ps3recomp/tools/ppu_loader.py input/EBOOT.ELF -o analysis/
   python ps3recomp/tools/ppu_lifter.py input/EBOOT.ELF `
       --functions analysis/EBOOT.functions.json `
       --hle-stubs analysis/EBOOT.imports.json `
       --resv-open-count `
       --output recompiled/
   ```

4. **Lift the SPU modules (optional but required for full performance/audio/geometry):**
   If you have generated SPU jobs in `spu/` (with `spu/jobmods_manifest.json`), generate the `BCUS00236` startup overlay:
   ```powershell
   python tools/lift_start_job.py input/EBOOT.ELF
   ```
   Alternatively, CMake can scan embedded SPU ELFs automatically via `-DPORT_SPU_INPUTS="path/to/EBOOT.ELF"`.

5. **Configure and build `MLB15Recomp.exe` (CMake + Ninja):**
   ```powershell
   cmake -B build -G Ninja -DPS3RECOMP_DIR=ps3recomp
   cmake --build build
   ```
   > On Windows, CMake automatically downloads and statically links **SDL3** (`3.4.22`) during the first configure. Use `-DMLB15_PROFILE_SYMBOLS=ON` (with `clang-cl`) to generate PDB + linker map files, or `-DMLB15_FAST_PPU=ON` for opt-in AVX2/fast-FP PPU compilation.

6. **Build the standalone launcher (`MLB15Launcher.exe`):**
   ```powershell
   cmake -S launcher -B build_launcher -G Ninja -DCMAKE_CXX_COMPILER=clang-cl -DCMAKE_BUILD_TYPE=Release
   cmake --build build_launcher
   ```

7. **Run local server tests:**
   ```powershell
   python -B -m unittest discover -s server -p "test_*.py" -v
   ```

8. **Package a Windows release archive (optional):**
   ```powershell
   .\tools\package_release.ps1 -Version 0.9.2
   ```
   `package_release.ps1` enforces a clean pinned `ps3recomp` submodule, bundles embeddable Python `3.13.3` into `server\python\`, copies `docs\RELEASE_README.md` as the archive's `README.md`, and emits `BUILD_INFO.txt` + SHA-256 hash.

### Repository Layout

```text
├── analysis/             # Loader output, missing NIDs, coverage & boot helpers
├── bat/                  # Convenience, Edge HLE, profiling, and online .bat launchers
├── cmake/                # Optional extension loader (PortExtensions.cmake)
├── docs/                 # ARCHITECTURE.md, CONFIGURATION_AND_PROFILING.md, ONLINE_SERVER.md, RELEASE_README.md
├── gamedata/             # Trophy metadata (NPWR07306.json)
├── launcher/             # Standalone Win32 + GDI+ launcher (MLB15Launcher.exe)
├── server/               # Zero-dependency Python 3 local Diamond Dynasty / 989FLS server
├── src/
│   ├── online/           # Opt-in cellHttp / sceNp / cellNetCtl HLE bridge
│   └── spu/              # Native AVX2/FMA Edge Geometry HLE engine & runtime hook
├── tests/                # Port extension test
├── tools/                # Profiling, release packaging, ISO/SELF helpers, Edge repro tool
├── CMakeLists.txt        # Main native build definition
├── guest_arena.h         # 4 GB-aligned POSIX guest arena helper
├── iso_vfs.c / .h        # In-place PS3 ISO reader (AES-128-CBC + 16 MB LRU cache)
├── main.cpp              # Entry point, VM setup, frame clock, runtime patches, CLI
├── port_extension.cpp/.h # Optional lifecycle extension hooks
├── recomplauncher.json   # RecompLauncher manifest
├── RELEASE_NOTES.md      # Full release history (v0.1.0 – v0.9.2)
└── stubs.cpp             # Game-specific HLE bridges & optional-hardware stubs
```

*Not tracked in Git (generated, local, or copyrighted):* `recompiled/`, `spu/`, `spu_images/`, `build/`, `build_launcher/`, `dist/`, `vfs/`, `input/`, `server/content/`, `server/profiles/`.

---

## Known Issues

- **Single supported binary:** Only `BCUS00236` (USA) disc `v01.00` is supported. Game updates and other regional releases will not work without a separate lift.
- **Encrypted ISOs need `.dkey`:** Redump/3k3y encrypted ISOs cannot mount without a matching 32-character hex `<name>.dkey` sidecar (or `PS3_ISO_DKEY`).
- **Physical PlayStation controller testing pending:** SDL3 support for DualSense, DualShock 4, and DualShock 3 was validated with virtual devices; hardware-specific quirks may remain.
- **First-run shader compilation hitches:** Even with async VS/PSO/offscreen RT compilation (`v0.9.1`), cold starts with an empty cache still experience brief hitches (measured peak `251 ms` in DD menus) until pipelines are cached.
- **No PSN multiplayer or optional PS3 peripherals:** Online PvP, vaults, PSN Store, PS Move, PS Eye, microphone, voice chat, and video export are unsupported/stubbed.
- **`-DMLB15_FAST_PPU=ON` caveat:** Enabling fast FP on lifted PPU code can change NaN behavior.

---

## Troubleshooting

| Symptom / Error | Cause & Solution |
| --- | --- |
| *"Encrypted ISO requires a .dkey file next to it."* | Place `<same-name-as-iso>.dkey` (32-hex disc key) in the exact same folder as the `.iso`, or set `PS3_ISO_DKEY`. |
| *"That file is an encrypted SELF..."* / **Exit code `2`** | `EBOOT.BIN` cannot be loaded directly. Decrypt it first (e.g., RPCS3: *Utilities → Decrypt PS3 Binaries*) and select the resulting `EBOOT.ELF`. |
| **Exit code `3`** / Game not found | Re-select your `.iso` or extracted `PS3_GAME` folder in the launcher, or verify `--game` / `PS3_ISO_PATH`. |
| Visual glitches or crashes during 3D play | Isolate by launching with `--edge-hle=cpu` (disables GPU Edge compute), then `--edge-hle=off` (SPU VM fallback), or set `PS3RECOMP_ASYNC_PSO=0`. |
| Diamond Dynasty shows *"Offline only"* | Ensure `server\python\` was extracted intact (and not quarantined by antivirus), or install Python `3.10+`. |
| Want the original PS3 camera blur | Set `MLB15_DEPTH_OF_FIELD=1` before launching. |
| Where are crash / error logs? | Click **View log** in `MLB15Launcher.exe`, or inspect `%APPDATA%\MLB15Launcher\last_run.log` and `server.log`. |

---

## Roadmap

Grounded in current repository state (`RELEASE_NOTES.md`, `docs/ONLINE_SERVER.md`, and working tree):

- Continue Stage 6 shader and rendering edge-case polish in the D3D12 RSX backend.
- Complete physical hardware testing for DualSense, DualShock 4, and DualShock 3 controllers.
- Finish and release the local **Online Franchise** Solo MVP, then expand beyond core MVP features.
- Expand automated verification and formal hardware/mode compatibility testing (including untested modes such as Postseason, Home Run Derby, and Practice).

---

## Contributing

Contributions — missing-NID implementations, rendering fixes, compatibility testing reports, and documentation improvements — are welcome via Issues and Pull Requests.

When opening a **bug report**, please include:
1. Release version (or `BUILD_INFO.txt` commit hash and `ps3recomp` hash).
2. CPU, GPU, driver version, OS build, and launch settings (resolution, VSync, Unlock FPS, Edge HLE mode).
3. Relevant logs (`%APPDATA%\MLB15Launcher\last_run.log` and `server.log` for Diamond Dynasty issues).
4. For performance issues, a profiling capture generated by `tools/profile.ps1 -Deep`.

> **Do not** submit copyrighted game files, `EBOOT.ELF`, `EBOOT.BIN`, disc keys (`.dkey`), extracted `server/content/` files, or generated `recompiled/` / `spu/` directories in issues or PRs.

---

## Credits & Acknowledgments

- **[ps3recomp](https://github.com/sp00nznet/ps3recomp)** by **sp00nznet** — static recompilation toolchain, lifter, and HLE runtime (extended via [kelvin-quida/ps3recomp](https://github.com/kelvin-quida/ps3recomp)).
- **[SDL3](https://github.com/libsdl-org/SDL)** — cross-platform gamepad input and HIDAPI support (statically linked, zlib license).
- **[Python](https://www.python.org/)** — Windows embeddable `3.13.3` runtime bundled in releases for the zero-setup local Diamond Dynasty server.
- **[RecompLauncher](https://recomplauncher.com)** — community launcher manifest and distribution integration.
- **[DsHidMini](https://github.com/nefarius/DsHidMini)** & **[BthPS3](https://github.com/nefarius/BthPS3)** — DualShock 3 USB/Bluetooth driver support on Windows.
- **ChronoRixun (`show20-pc`)** — architectural inspiration for the local server structure (noted in `server/server.py`).
- **RPCS3**, **Mesa nouveau**, and **envytools** — public hardware/ISA documentation referenced by `ps3recomp`'s RSX NV40 shader decompilers.

---

## License & Disclaimer

Original contributions in this repository are licensed under the **BSD 3-Clause License** — see [LICENSE](LICENSE).

Third-party components retain their respective licenses (including `ps3recomp` under MIT, SDL3 under zlib, and Python under PSF License v2) — see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

**Legal Disclaimer:** This is an independent, non-commercial reverse-engineering and preservation project. *MLB 15: The Show* is a trademark of Sony Interactive Entertainment. MLB and Major League Baseball trademarks belong to MLB Advanced Media. This project is not affiliated with, endorsed by, or sponsored by Sony or MLB. No copyrighted game binaries, disc images, keys, music, textures, or assets are distributed in this repository. Users must supply their own legally obtained copy of the game.
