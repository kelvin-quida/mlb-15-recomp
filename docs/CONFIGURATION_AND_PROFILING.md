# Configuration, Profiling & Benchmarks

This document lists all verified command-line flags, environment variables, configuration files, profiling workflows, and benchmark datasets for **MLB 15 Recomp**.

---

## 1. Command-Line Flags (`MLB15Recomp.exe`)

Parsed in `main.cpp`:

| Flag | Values / Example | Effect |
| --- | --- | --- |
| `--game <path>` | `.iso` or extracted folder | Sets `PS3_ISO_PATH` (with automatic `.dkey` sidecar lookup) or `PS3_VFS_ROOT`. Exits with code `3` if missing. |
| `--eboot <path>` | Path to decrypted `EBOOT.ELF` | Overrides auto-detection of `EBOOT.ELF`. Exits with code `2` if missing in headless/launcher mode. |
| `--data <path>` | Directory path | Sets `PS3_GAMEDATA_ROOT`, `PS3_HDD0_ROOT`, and `PS3_HDD1_ROOT` under `<path>`. |
| `--fullscreen` | *(flag)* | Sets `PS3_FULLSCREEN=1` (borderless fullscreen on current monitor). |
| `--windowed` | *(flag)* | Sets `PS3_FULLSCREEN=0`. |
| `--resolution <res>` | `720p`, `900p`, `1080p`, `1440p`, `4k`, `2160p`, or `WxH` (`320–7680` × `240–4320`) | Sets `PS3RECOMP_RENDER_WIDTH`, `PS3_WINDOW_WIDTH`, and `PS3_WINDOW_HEIGHT`. |
| `--vsync <mode>` | `on` / `1`, `off` / `0` | Sets `D3D12_VSYNC`. |
| `--unlock-fps` | *(flag)* | Sets `D3D12_VSYNC=0` and `PS3RECOMP_GCM_FLIP_PACING=unlimited`. Patches v01.00 gameplay frame limiter to an `8192 Hz` `dt` grid while keeping menus at 60 Hz. |
| `--flip-pacing <mode>` | `adaptive`, `unlimited`, `unlocked`, `off`, `none` | Sets `PS3RECOMP_GCM_FLIP_PACING`. |
| `--aniso <n>` | `0`–`16` | Sets `PS3RECOMP_ANISO` (minimum anisotropic filtering; default is `8`). |
| `--edge-hle <mode>` | `on`/`gpu`/`1`, `cpu`/`avx2`, `off`/`0` | `on`/`gpu` enables GPU+AVX2 Edge HLE; `cpu`/`avx2` sets `EDGE_HLE=1` and `D3D12_GPU_EDGE=0`; `off` sets `EDGE_HLE=0` (SPU VM fallback). |
| `--online` | *(flag)* | Sets `MLB15_LOCAL_SERVER=1` and `PS3_NET_ONLINE=1` (enables local loopback Diamond Dynasty HLE bridge and auto-starts local server if needed). |
| `--server-port <port>` | TCP port (default `10215`) | Sets `MLB15_SERVER_PORT`. |
| `--server-host <host>` | Hostname/IP (default `127.0.0.1`) | Sets `MLB15_SERVER_HOST`. |
| `--online-id <id>` | String (max 16 chars) | Sets `PS3_NP_ONLINE_ID`. |
| `--online-trace` | *(flag)* | Sets `MLB15_ONLINE_TRACE=1` (verbose HTTP/NP logging). |

A positional argument without a leading `-` is also accepted as the path to the decrypted `EBOOT.ELF`.

---

## 2. Environment Variables

### Paths, VFS & Launcher Integration

| Variable | Default | Description |
| --- | --- | --- |
| `PS3_ISO_PATH` | *(unset)* | Path to a PS3 `.iso` image mounted in place by `iso_vfs.c`. |
| `PS3_ISO_DKEY` | *(auto sidecar)* | 32-character hex disc key required for encrypted Redump/3k3y ISOs if `<name>.dkey` is not next to the ISO. |
| `PS3_VFS_ROOT` | `vfs` | Host directory containing `PS3_GAME/` (extracted dump mode). |
| `PS3_HDD0_ROOT` | `vfs\dev_hdd0` | Emulated PS3 HDD0 root (Game Data staging under `game/BCUS00236_R`). |
| `PS3_HDD1_ROOT` | `vfs\dev_hdd1` | Emulated PS3 HDD1 cache root. |
| `PS3_GAMEDATA_ROOT` | `.` (`./gamedata`) | Relocates `savedata` and `trophies` directories (e.g., RecompLauncher `{data}/gamedata`). |
| `RECOMPLAUNCHER` | *(unset)* | Non-zero value switches `main.cpp` to headless launcher mode (no Win32 file-picker dialogs; structured exit codes `2`/`3`). |
| `RECOMPLAUNCHER_DATA` | *(unset)* | Persistent data directory provided by RecompLauncher. |
| `RECOMPLAUNCHER_MODE` | *(unset)* | If `bigpicture` and no explicit mode is set, defaults to borderless fullscreen. |

### Display & Graphics

| Variable | Default | Description |
| --- | --- | --- |
| `PS3_FULLSCREEN` | `0` | `1` enables borderless fullscreen on the active monitor. |
| `PS3_WINDOW_WIDTH` / `PS3_WINDOW_HEIGHT` | `1280` / `720` | Window client size in physical pixels (Per-Monitor V2 DPI aware). |
| `PS3RECOMP_RENDER_WIDTH` | `1280` | Internal 3D render width (scales render targets, depth buffers, cubemaps, and mip chains). |
| `PS3RECOMP_RES_SCALE` | `1` | Alternative internal resolution scale factor. |
| `D3D12_VSYNC` | `1` | `0` disables presentation wait for vertical blank. |
| `PS3RECOMP_GCM_FLIP_PACING` | `adaptive` (`unlimited` when `D3D12_VSYNC=0` unset) | Controls flip pacing; `unlimited` also triggers the v01.00 gameplay frame limiter unlock. |
| `PS3RECOMP_ANISO` | `8` | Minimum anisotropic filtering level (`0`–`16`; `0` respects the guest's request). |
| `PS3RECOMP_TEX_MIPS` | `1` | Set to `0` to revert to level-0-only 2D texture uploads. |
| `MLB15_DEPTH_OF_FIELD` | `0` (disabled) | Set to `1` to restore the original PS3 cinematic depth-of-field blur during camera transitions. |
| `PS3RECOMP_DEPTH_CLIP` | `1` | Set to `0` to override hardware near/far depth clipping (`NV4097_SET_ZMIN_MAX_CONTROL`) for debugging. |
| `RSX_D3D12_WARP` | *(auto)* | `1` forces Microsoft WARP software rasterizer; `0` forbids WARP fallback. |

### Shaders, Caches & Edge/GPU Performance

| Variable | Default | Description |
| --- | --- | --- |
| `PS3RECOMP_ASYNC_PSO` | `1` | Set to `0` to force synchronous pipeline compilation when isolating rendering bugs. |
| `D3D12_GPU_EDGE` | `1` | Set to `0` to disable D3D12 compute shader offload for Edge Geometry jobs (keeps AVX2 CPU Edge HLE active). |
| `EDGE_HLE` | `1` (disabled when dump active) | Set to `0` to disable native Edge Geometry HLE completely and fall back to the recompiled SPU VM. |
| `EDGE_HLE_STATS` | `0` | Set to `1` to log `[edge-hle]` and `[edge-aabb]` job counts and average time every ~2 s. |
| `RSX_SHADER_CACHE_DIR` | `%LOCALAPPDATA%\ps3recomp-d3d12-dxbc-v1` | Overrides directory for `dxbc_pack_v1.bin`. |
| `RSX_NO_SHADER_DISK_CACHE` | *(unset)* | Set to disable persistent DXBC shader caching. |
| `RSX_PSO_CACHE_DIR` | `%LOCALAPPDATA%\ps3recomp-d3d12-pso-v1` | Overrides directory for `pso_lib_v1.bin`. |
| `RSX_NO_PSO_DISK_CACHE` | *(unset)* | Set to disable persistent `ID3D12PipelineLibrary` PSO caching. |
| `RSX_NO_COALESCE` | *(unset)* | Set to disable adjacent draw-batch coalescing inside `SET_BEGIN_END`. |
| `VP_NO_GPU_FETCH` | *(unset)* | Set to disable GPU-side big-endian vertex fetch (falls back to SSE4.1 CPU decoding). |
| `VP_NO_STATIC_CACHE` | *(unset)* | Set to disable the cross-frame static VRAM geometry cache. |

### Audio & Input

| Variable | Default | Description |
| --- | --- | --- |
| `PS3_AUDIO_BUF_MS` | `150` (in `main.cpp`) | WASAPI ring buffer duration in milliseconds. |
| `PS3_MUTE` | *(unset)* | Mute audio output. |
| `PS3_NO_AUDIO` | *(unset)* | Disable host audio backend. |
| `PAD_NO_KEYBOARD` | *(unset)* | Set to `1` to disable Player 1 keyboard fallback. |

### Local Online Server & Bridge

| Variable | Default | Description |
| --- | --- | --- |
| `MLB15_LOCAL_SERVER` | `0` | Set to `1` to enable the local online HLE bridge. |
| `MLB15_SERVER_HOST` | `127.0.0.1` | Target host for redirected `cellHttp` requests. |
| `MLB15_SERVER_PORT` | `10215` | Target port for redirected `cellHttp` requests (`989fls` uses `port + 1`). |
| `PS3_NP_ONLINE_ID` | `PS3Player` | Local PSN online ID (max 16 characters). |
| `MLB15_ONLINE_TRACE` | `0` | Set to `1` for verbose HTTP/NP call logging. |

---

## 3. Configuration Files

| File | Status | Purpose |
| --- | --- | --- |
| `%APPDATA%\MLB15Launcher\launcher.ini` | Active | Persists `MLB15Launcher.exe` selections (ISO/folder, `EBOOT.ELF` override, resolution, fullscreen, VSync, Unlock FPS, AF). |
| `mlb15_config.ini` | Active | Used when launching `MLB15Recomp.exe` directly without the launcher (stores `iso_path`, `dkey`, `dump_dir`, `eboot_path`). |
| `config.toml` | Reference only | Inherited `ps3recomp` template file; **nothing in the runtime or build reads this file**. Pass flags via CLI or environment variables instead. |

---

## 4. `server/server.py` CLI Flags

| Flag | Default | Description |
| --- | --- | --- |
| `--port` | `10215` | HTTP/1.1 loopback listen port on `127.0.0.1`. |
| `--fls-port` | `HTTP + 1` (`10216`) | TCP `989fls` session server port. |
| `--profile` | `player` | Profile JSON name under `server/profiles/<name>.json`. |
| `--online-id` | `PS3Player` | Displayed online ID for login/profile. |
| `--stubs` | `5000` | Starting Stubs balance for newly created profiles. |
| `--tickets` | `100` | Starting Tickets balance for newly created profiles. |
| `--services-xml` | *(auto)* | Path to extracted `frontend/services.xml`. |
| `--roster-source` | *(auto)* | Directory containing `live_roster.zip` / `item_data.xml`. |
| `--log-file` | *(none)* | Write request logs to file. |
| `--verbose` | `false` | Log request parameter names and attachments. |
| `--allow-watch-pid` | `false` | Enable `GET /_watch_pid?pid=<pid>` so the server shuts down automatically when the game exits. |

---

## 5. Profiling & Diagnostic Workflow

### Build Options

- `-DMLB15_PROFILE_SYMBOLS=ON` (MSVC / `clang-cl`): emits `/Z7` debug info, PDB, and `MLB15Recomp.map` linker map for host/runtime profiling.
- `-DMLB15_FAST_PPU=ON` (MSVC / `clang-cl`, full rebuild required): enables `PPU_FAST_FP` and `/O2 /arch:AVX2` on translated PPU code. **Caveat:** may change NaN handling.

### Automated Capture (`tools/profile.ps1`)

```powershell
.\tools\profile.ps1 -Game "C:\path\to\MLB15.iso" -Eboot input\EBOOT.ELF -Deep -UnlockFps
```

Key parameters: `-Data`, `-Exe`, `-StartSecond` (default `120`), `-Seconds` (default `240`), `-EdgeHle on|off`, `-Preview`, `-NoVsync`, `-UnlockFps`, `-Deep`, `-Hidden`.

Outputs are written under `build/profiling/<timestamp>-<pid>/`:
- `timeline.txt`: raw `PS3_FTRACE` event spans
- `host.csv`: per-second CPU, working set, I/O read rate, GPU 3D/Copy %, dedicated/shared VRAM
- `frames.csv` & `summary.txt`: generated by `tools/summarize_profile.py`
- `d3d12_gpu.txt`: extracted `[D3D12-GPU]` windows
- `deep_report.md`: generated by `tools/deep_profile_report.py` when `-Deep` is set
- `ftrace_report.txt`: generated via `ps3recomp/tools/ftrace_report.py`

For frame-by-frame critical path analysis:

```powershell
python tools/critical_path.py <capture-directory>
```

### Diagnostic Batch Scripts (`bat/`)

- `bat/Play_MLB15_Bench.bat` / `tools/bench_interactive.ps1`: zero-overhead FPS benchmark suite reading the native 1 Hz `ps3recomp_d3d12` titlebar (interactive scene hotkeys `F5–F9` with post-capture `preview.png`, plus automated multi-resolution sweep).
- `bat/Play_MLB15_Profile.bat`: launches with `PERF=1`, writing `build/perf_profile.log`.
- `bat/Play_MLB15_EdgeHLE.bat`: launches with `EDGE_HLE=1`, `EDGE_HLE_STATS=1`, `PERF=1`.
- `bat/Play_MLB15_EdgeHLE_Off.bat`: baseline A/B launch with `EDGE_HLE=0` and `PERF=1`.
- `bat/Play_MLB15_EdgeProbe.bat`: captures unique `.edgebin` dumps to `build/edge_dumps/` (inspect with `python tools/inspect_edge_dump.py build\edge_dumps`).
- `bat/Play_MLB15_Online.bat`: starts local server manually and launches `MLB15Recomp.exe --online`.

### Standalone Edge Geometry Repro Tool

`tools/edge_repro/` provides a standalone CMake target to replay and verify captured `.edgebin` dumps outside the full game runtime.

---

## 6. Verified Benchmark Data

### A. Multi-Resolution Zero-Overhead Sweep (`build/bench_fps/sweep_20261230-110852`)

- **Tool:** `bat/Play_MLB15_Bench.bat` (`tools/bench_interactive.ps1`, Automated Multi-Resolution Sweep, reusing `_sweep_data`).
- **Scene:** Kansas City Royals vs. San Francisco Giants at AT&T Park (Exhibition, CPU vs. CPU, Broadcast presentation, Day).
- **Hardware:** AMD Ryzen 5 5600G, AMD Radeon RX 6650 XT.
- **Settings:** Direct3D 12, Windowed, `--unlock-fps`, Edge HLE `GPU + AVX2`, Anisotropic Filtering `8x`, VSync off.
- **Methodology:** 30 samples per resolution captured at 1 Hz from the native `ps3recomp_d3d12` window titlebar (no `PERF`, `PS3_FTRACE`, `EDGE_HLE_STATS`, or WMI polling during measurement). Each run saves `fps.csv`, `summary.txt`, and a post-capture `preview.png`. Live plays and broadcast camera cuts vary across runs (for example, the `1080p` run ended on the Defensive Lineup overlay and the `4K` run included both a brief low-draw broadcast overlay peaking at `164 FPS` and a high-draw stadium view dipping to `33.5 FPS`).

| Resolution | Average FPS | Median FPS | Min / Max FPS | Avg Frame Time (ms) | Samples |
| --- | ---: | ---: | ---: | ---: | ---: |
| `720p` (`1280×720`) | **`94.97`** | `96.00` | `78.00` / `116.00` | `10.60` | `30` |
| `1080p` (`1920×1080`) | **`96.17`** | `95.50` | `62.00` / `144.00` | `10.68` | `30` |
| `1440p` (`2560×1440`) | **`84.30`** | `88.00` | `62.00` / `97.00` | `12.04` | `30` |
| `4K` (`3840×2160`) | **`94.88`** | `102.00` | `33.50` / `164.00` | `13.86` | `30` |

### B. In-Game FPS & Frametimes (`build/bench/resultado.md`)

- **Scene**: Kansas City Royals vs. San Francisco Giants at AT&T Park (Exhibition, CPU vs. CPU, Broadcast presentation, Day, Clear sky).
- **Hardware**: AMD Ryzen 5 5600G, AMD Radeon RX 6650 XT.
- **Settings**: Direct3D 12, `1280 × 720`, VSync off, Edge HLE enabled, Anisotropic Filtering `8x`. Same `BCUS00236` ISO and `EBOOT.ELF` across both runs.
- **Methodology**: 30-second window (seconds `96` to `126` of runtime), measuring intervals between guest flip requests (`PS3_FTRACE` event `9`). Single run per build without deterministic play-by-play replay (plays and camera cuts differ slightly).
- **Builds compared**: `v0.7.3` (`ps3recomp @ 787b905`, original 60 FPS cap) vs. optimized pre-`0.8.0` build (`ps3recomp @ bff37df4`, `--unlock-fps`). Total gain includes removal of the 60 FPS cap.

| Metric | `v0.7.3` (60 FPS cap) | Optimized (`--unlock-fps`) | Delta |
| --- | ---: | ---: | ---: |
| Average FPS | `59.35` | `91.64` | `+54.39%` |
| Mean frame time (ms) | `16.85` | `10.91` | `-35.3%` |
| Median frame time (ms) | `16.78` | `10.41` | `-38.0%` |
| P95 frame time (ms) | `19.66` | `14.04` | `-28.6%` |
| P99 frame time (ms) | `24.43` | `19.05` | `-22.0%` |
| Intervals > `33.33 ms` | `0` | `0` | `0` |
| Measured intervals | `1,779` | `2,748` | — |

Raw per-second counts are archived locally in `build/bench/fps.csv` (gitignored).

### C. Cold-Start Shader Compilation (`RELEASE_NOTES.md`, `v0.9.1`)

- **Methodology**: Cold-start launch with an empty shader/PSO cache entering Diamond Dynasty menus. Exact CPU/GPU hardware model was not recorded in `RELEASE_NOTES.md`.

| Metric | Before (`v0.9.0`) | After (`v0.9.1`) | Change |
| --- | ---: | ---: | ---: |
| Synchronous shader wait time | `2.37 s` | `0.19 s` | `-91.8%` |
| Peak frame hitch | `544 ms` | `251 ms` | `-53.9%` |

### D. ISO Streaming Throughput (`RELEASE_NOTES.md`, `v0.7.3`)

- **Hardware**: WD Green SATA SSD (DRAM-less).
- **Change**: Upgraded `iso_vfs.c` from 2 KB sector reads (OS read-ahead disabled) + 2 MB direct-mapped cache to 128 KB contiguous block reads + 16 MB LRU block cache.

| Metric | Before | After (`v0.7.3`) |
| --- | ---: | ---: |
| Sequential ISO read throughput | `1.9 MB/s` | `336 MB/s` |
| Main-thread boot `cellFsRead` time | `13.5 s` | `0.38 s` |
