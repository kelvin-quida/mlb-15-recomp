# MLB 15 Recomp — Technical Architecture

This document provides an engineering-level overview of **MLB 15 Recomp**, a Windows x64 static recompilation port of *MLB 15: The Show* (PlayStation 3, `BCUS00236` v01.00) built on the [`ps3recomp`](https://github.com/kelvin-quida/ps3recomp) toolchain and runtime.

> **Methodology Distinction**
>
> MLB 15 Recomp uses **static recompilation**, not dynamic recompilation (JIT), traditional emulation, decompilation, or a native source port. PowerPC64 (Cell PPU) and Cell SPU machine code from the original PS3 binaries are translated **ahead of time** into C/C++ and compiled directly into a native Windows x64 executable (`MLB15Recomp.exe`). PS3 firmware/OS services (`lv2` syscalls and `cell*`/`sceNp*` modules) are implemented via High-Level Emulation (HLE), and RSX graphics commands are translated to Direct3D 12 at runtime.

---

## 1. Static Recompilation Pipeline (`ps3recomp`)

The project pins the [`kelvin-quida/ps3recomp`](https://github.com/kelvin-quida/ps3recomp) fork (submodule path `ps3recomp/`, branch `codex/mlb-recomp`, pinned at commit `3b03fa0` for release `0.9.2`).

### PPU Lifting (`EBOOT.ELF` → C/C++)

From `analysis/elf_summary.json` and `analysis/EBOOT.loader.json`, the target executable (`BCUS00236` v01.00 `EBOOT.ELF`) has the following layout:

| Property | Value |
| --- | --- |
| Format | ELF64, big-endian, PowerPC (`machine 0x0015`, `osabi 0x66`) |
| Entry OPD | `0x01002230` (code entry `0x0001C7A8`, TOC `0x010348A8`) |
| OPD table | Base `0x01001DC0`, size `0x2AAE8` (`21,853` entries) |
| Loadable segments | `2` `PT_LOAD` segments (`0x00010000` RX, `0x01000000` RW) |
| Lifted functions | `15,528` functions |
| Generated output | `258` C/C++ translation units + `ppu_recomp.h` in `recompiled/` (`259` files total) |

`ps3recomp/tools/ppu_loader.py` analyzes the executable and emits metadata under `analysis/` (`EBOOT.functions.json`, `EBOOT.imports.json`, `EBOOT.image.json`, `EBOOT.loader.json`). `ps3recomp/tools/ppu_lifter.py` (invoked with `--resv-open-count`) translates each discovered function into C/C++ under `recompiled/`.

Generated PPU translation units are compiled with:
- Warnings suppressed (`/w` or `-w`) and `/bigobj` on MSVC due to section counts exceeding 65,536.
- `-ffp-contract=off` on non-MSVC toolchains so PowerPC fused multiply-add semantics remain explicit.
- `-fwrapv` and `-fno-strict-aliasing` on Clang/GNU toolchains to match PowerPC signed wrap-around semantics.
- Optional `-DMLB15_FAST_PPU=ON` on MSVC/clang-cl (`/O2 /arch:AVX2` + `PPU_FAST_FP`), which may alter NaN handling.

### SPU Lifting (`spu/` → C)

The build registers **15 lifted SPU modules** located under `spu/`:

| Group | Modules |
| --- | --- |
| Embedded SPU programs (`6`) | `spu_0000_at_00FA5780`, `spu_0001_at_00FB3D00`, `spu_0002_at_00FBFB00`, `spu_0003_at_00FD9C00`, `spu_0004_at_010C6400`, `spu_0005_at_00FF8100` |
| Policy module (`1`) | `pm_wwsjob_75BFE68AE96D7577` |
| WWS job modules (`7`, `spu/jobmods_manifest.json`) | `jobmod_7ac07dde89a3_e0080`, `jobmod_255e2961d599_e0080`, `jobmod_c566497c7d03_e11A88`, `jobmod_31097a84cc5d_e9850`, `jobmod_8985f4aa5d54_eF5B8`, `jobmod_ee92bf0e6c5a_e0AD8`, `jobmod_c29ddb7247ed_e45D8` |
| Startup overlay (`1`, `tools/lift_start_job.py`) | `jobmod_start` (validated against SHA-256 `7b347f7c06cb2215c3e972e0248fc0794a8f993ccd64d97815f82b943c910c73`, loaded at `0x00FF8100`, entry `0x4030`) |

All SPU translation units are compiled with:
- `-O2 -mavx2 -mfma` on x86-64 toolchains.
- `SPU_USE_DISPATCH_MT`: routes indirect branches through `ps3recomp/runtime/spu/spu_dispatch_mt.c` using Clang's `musttail` attribute so indirect guest loops do not exhaust the host thread stack.
- `SPU_FAST_FP`: switches the x86-64 `MXCSR` register on SPU entry to Round-Toward-Zero + Flush-To-Zero + Denormals-Are-Zero (restored on exit and around double-precision operations), letting SPU float arithmetic and conversions run natively on SSE/AVX/FMA instead of widening to 64-bit doubles.

The fixed-buffer WWS policy is registered as image `1` (`PS3RECOMP_WWS_FIXED_POLICY_IMAGE=1` in `CMakeLists.txt`).

---

## 2. Memory Model & Guest VM

Defined in `main.cpp` and `guest_arena.h`:

- **Address space size**: `VM_SIZE = 0x100010000` (full 4 GB 32-bit guest space + 64 KB guard region), covering main RAM, RSX IO/VRAM mappings, thread stacks (`0xD0000000`), and raw SPU windows (`0xE0000000+`).
- **Windows allocation**: `VirtualAlloc(NULL, VM_SIZE, MEM_RESERVE, PAGE_READWRITE)` reserves the full space with zero upfront commit. A Vectored Exception Handler (`vm_commit_veh`) intercepts access violations inside `[vm_base, vm_base + VM_SIZE)` and commits 64 KB pages on demand.
- **POSIX allocation (upstream scaffold)**: `guest_arena_map()` in `guest_arena.h` over-maps and trims an anonymous `mmap` region so `vm_base` is **4 GB aligned**. Because the low 32 bits of `vm_base` are zero, HLE helpers can recover a guest effective address (`GUEST_EA`) by truncating a host pointer to 32 bits.
- **Main thread stack**: `STACK_TOP = 0x0FF00000`, `STACK_SIZE = 0x00100000` (1 MB), exposed to the guest via `g_ppu_main_stack_addr` / `g_ppu_main_stack_size`.
- **Bounds checking**: Because the full 32-bit space is reserved/backed, `ppu_vm_size` is set to `0` to enable the fast single-compare path.

---

## 3. Loader, HLE Runtime & Syscalls

### Boot Sequence (`main.cpp`)

The executable links against the `ps3recomp` PPU scaffold (`ppu_loader.cpp`, `ppu_hle.cpp`, `ppu_fs.cpp`, `ppu_sysprx.cpp`) and initializes subsystems in this order:

1. Parse CLI arguments (`--game`, `--eboot`, `--data`, display/rendering/Edge/online flags) and set default runtime environment variables (e.g., `GCM_FLIPCB_ONTICK=1`, `GCM_HANDLER_THREAD=1`, `GCM_PARK_GRACE_MS=15000`, `PS3RECOMP_SPU_LOCKED_LLAR=1`, `PS3RECOMP_SPU_LIVE_HOLDERS=1`, `SPU_MFC_LOOKUP_CACHE=1`, `PS3RECOMP_PPU_RESV_OPEN_COUNT=1`).
2. Resolve game source (ISO or extracted `PS3_GAME` folder) and decrypted `EBOOT.ELF`.
3. Configure bounded MAIN-RAM render target readback/sync ranges on the D3D12 backend (`0x00015100`–`0x002C0100` for stadium video boards; `0x034AB800`–`0x03B85E00` for Diamond Dynasty custom uniform baking).
4. Start the host `frame_clock` thread and initialize the RSX backend (5 s startup wait event).
5. Mount PS3 ISO via `ps3_iso_init()` if `PS3_ISO_PATH` is set.
6. Run optional `port_extension()->prepare` callback.
7. Allocate the 4 GB guest VM and load `EBOOT.ELF` with `ppu_load_elf()`.
8. Apply validated v01.00 runtime patches (`disable_mlb15_depth_of_field`, `unlock_mlb15_frame_limiter`).
9. Stage lightweight Game Data metadata + `SPECIALWAD*.SDAT` and initialize `cellGame` from `PARAM.SFO`.
10. Register lifted functions (`ppu_recomp_register`), optional PRX modules (`ps3_load_prx_modules`), optional local online server & HLE overrides (`mlb15_online_ensure_local_server`, `mlb15_online_register_hle` — **must** precede `ppu_hle_init()` because the NID table is first-match), canonical HLE NID handlers (`ppu_hle_init`), CRT helpers (`ppu_sysprx_register`), filesystem (`ppu_fs_register`), game-specific stubs (`mlb_register_stubs`), and `lv2_init_syscalls`.
11. Initialize SDL3 gamepad host (`cellPadHostInit`), install `g_ps3_guest_caller`, run optional `port_extension()->start`, start sampler if configured, and dispatch entry OPD `0x01002230` via `ppu_run()`.

### HLE NID Coverage & Game-Specific Stubs (`stubs.cpp`)

From `analysis/missing_nids.txt`:
- Base `ps3recomp` HLE coverage for `EBOOT.ELF` imports: **314 / 426 (73.7%)**.
- `stubs.cpp` registers the remaining `112` game-specific bridges and safe no-op/unsupported stubs:
  - Functional aliases/bridges: `cellKbRead` → `cellKbGetData`, BSD `sys_net` aliases (`listen`, `accept`, `connect`, `send`) → `sysNet.c`, `_cellGcmFunc15`, `sys_prx_register_library`, `cellOskDialogSetKeyLayoutOption`, `cellRtc_*`, `cellAdec_*`, `cellHttpUtil_*`, `sys_net_abort_socket`.
  - Optional hardware stubs returning disconnected/not-open errors: `libgem` (PS Move, 8 NIDs), `cellCameraGetBufferInfoEx` (1 NID), `cellMic` (6 NIDs), `cellVoice` (6 NIDs).
  - Unsupported PSN/utility stubs returning `CELL_ENOSYS` (`0x80010003`) when offline: `cellSearchUtility` (10), `cellRec` (5), `cellVideoExportUtility` (3), `sceNp` (12), `sceNpCommerce2` (9), `cellHttp` (36).

### Build Extensions (`port_extension.h/.cpp`, `cmake/PortExtensions.cmake`)

External diagnostics or experiments can attach via `-DPORT_EXTENSIONS=path/to/ext.cmake`. Up to 8 registrants per lifecycle hook (`prepare`, `start`, `frame_poll`, `stop`) can register without modifying `main.cpp`. When unused, each call site is a single null-pointer branch.

### Validated Runtime Binary Patches (`main.cpp`)

Both patches verify exact original instruction words/constants before modifying guest memory and only run on `BCUS00236` v01.00 (entry `0x01002230`):

- **Depth-of-Field Bypass (`disable_mlb15_depth_of_field`)**: Patches 4 fragment shader exports (`0x01071170`, `0x01071530`, `0x010718F0`, `0x01071DC0`) to output the sharp color already sampled from texture unit 0. Disable with `MLB15_DEPTH_OF_FIELD=1`.
- **Gameplay Frame Limiter Unlock (`unlock_mlb15_frame_limiter`)**: Active when `PS3RECOMP_GCM_FLIP_PACING` is `unlimited`/`unlocked`/`off`/`none` (set by `--unlock-fps`). Patches `func_00055E88` constant tables at `0x00055E38` and `0x00055E70` to skip its microsecond sleep loop and quantize `dt` on an `8192 Hz` grid (`1/8192 s`), preventing simulation speedup above 60 FPS. Installs `mlb15_menu_60fps_hook` as `g_ps3_timebase_pre_hook` to keep menu, front-end, fade, and modal caller loops (`0x00081878`, `0x0005555C`, `0x002AFF84`, `0x0066AA34`) paced at 60 Hz using a high-resolution waitable timer.

---

## 4. Virtual Filesystem & ISO Streaming (`iso_vfs.c`)

`iso_vfs.c` provides an in-place Windows reader for both decrypted and Redump/3k3y encrypted PS3 ISOs:

- **Decryption**: Uses Windows CNG (`bcrypt.lib`) AES-128-CBC per 2,048-byte sector with big-endian LBA-derived IVs, honoring the ISO's unencrypted region table (`MAX_UNENC_REG = 16`). Decrypted ISOs (no region table) require no `.dkey`.
- **Block reading & caching**: Reads contiguous 128 KB blocks (`BLOCK_SECTORS = 64`) into a **16 MB LRU cache** (`BLOCK_CACHE_SLOTS = 128`), replacing earlier 2 KB sector reads and a 2 MB direct-mapped cache.
  - Measured on a WD Green SATA SSD (`v0.7.3`): sequential ISO read throughput improved from **1.9 MB/s → 336 MB/s**, reducing main-thread boot `cellFsRead` time from **13.5 s → 0.38 s**.
- **Pre-launch Game Data staging (`prepare_mlb15_gamedata_and_sfo`)**: Copies only metadata and startup files (`PARAM.SFO`, `ICON0.PNG`, `ICON1.PAM`, `PIC1.PNG`, `SND0.AT3`, `SPECIALWAD.SDAT`, `SPECIALWADHDR.SDAT` — ~14 MB total) into `vfs/dev_hdd0/game/BCUS00236_R`. Large WAD archives (`MLBPS3_GD.WAD`, `MLBPS3_EXT.WAD`) stream directly from `/dev_bdvd`, avoiding a ~10 GB duplicate install and startup stall. Truncated partial WAD/HDR files from interrupted installs are automatically detected by size mismatch and deleted.

---

## 5. Hybrid Edge Geometry HLE

Files: `src/spu/edge_hle.h`, `src/spu/edge_hle_runtime.cpp`, `src/spu/edge_hle.cpp`, `ps3recomp/libs/video/rsx_d3d12_edge_gpu.h`.

On PS3, MLB 15 offloads vertex decompression, skeletal skinning, blendshapes, and culling to the Edge Geometry SPU job (`jobmod_8985f4aa5d54_eF5B8`, module 204). Rather than always interpreting/executing those SPU instructions, `edge_hle_runtime_try_vm()` scans the job's big-endian Edge VM bytecode into a **47-bit opcode mask** (up to `EDGE_HLE_PHASE3_OPCODE_MASK`) and routes supported jobs across three tiers:

1. **D3D12 GPU Compute Offload (Default)**: Zero-readback mega-dispatch via `CS_EdgeDecompress` (decompression, Linear Blend Skinning, Dual Quaternion Skinning, blendshapes) and `CS_EdgeCull` (ordered triangle culling so alpha-blended geometry such as stadium palm trees renders cleanly), feeding graphics draws directly via `ExecuteIndirect`.
2. **Native AVX2/FMA CPU Engine (`--edge-hle=cpu` / `D3D12_GPU_EDGE=0`)**: Runs supported Edge jobs in C++ compiled with `/O2 /arch:AVX2` (or `-O2 -mavx2 -mfma`), using a zero-heap-allocation `thread_local EdgeWorkspace`.
3. **Statically Recompiled SPU VM Fallback (`--edge-hle=off` / `EDGE_HLE=0` or unsupported opcode mask)**: Automatically falls back without dropping geometry if an opcode mask is unsupported or fails prior to mutating guest RAM.

**Coherency & RSX patching**:
- Shared 128-byte reservation lines synchronize via `spu_lockline_lock()` and `PS3RECOMP_SPU_LOCKED_LLAR=1` to eliminate torn `GETLLAR`/`PUTLLC` reads across concurrent SPU workers.
- `write_rsx_patch_coherent()` writes patch bodies before publishing the first 32-bit header word with `__ATOMIC_RELEASE`, preventing the RSX FIFO walker from observing half-written command slots.
- Per-SPU ring allocation honors `ring_label_ea` wrap guards with spin/yield/50 µs backoff; shared atomic allocation updates queue headers under the coherence lock.

---

## 6. RSX → Direct3D 12 Renderer, Shaders & Caches

Files: `ps3recomp/libs/video/rsx_d3d12_backend.c`, `rsx_d3d12_device.h`, `rsx_vp_decompiler.c`, `rsx_fp_decompiler.c`, `rsx_d3d12_shader_cache.h`, `rsx_d3d12_pso_cache.h`.

### Device Selection & Feature Level

`rsx_d3d12_create_device()` requests `D3D_FEATURE_LEVEL_11_0` in preference order:
1. Hardware adapters via `IDXGIFactory6::EnumAdapterByGpuPreference(..., DXGI_GPU_PREFERENCE_HIGH_PERFORMANCE)` (skipping software/WARP adapters, including vendor `0x1414` / device `0x008C`).
2. Default adapter (`D3D12CreateDevice(NULL, ...)`).
3. Microsoft WARP software rasterizer fallback (unless `RSX_D3D12_WARP=0`; force with `RSX_D3D12_WARP=1`).

### Frame Clock & FIFO Synchronization

`frame_clock()` in `main.cpp` drives synthesized PS3 VBlank and flip callbacks on a `QueryPerformanceCounter` 60 Hz schedule using `timeBeginPeriod(1)` and FIFO kick events (`cellGcm_fifo_kick_wait(1)`).
- Drains pending RSX command buffers both on tick boundaries and in the outer loop so pass fences do not stall into single-digit frame rates.
- Enforces strict `SET_REFERENCE` / `USER_COMMAND` ordering (`s_ucmd_q`), prevents duplicate-flip drops on reused buffer indices, and replays skipped sync commands during `jump-park` recovery.
- Exposes two title-specific MAIN-RAM render target ranges:
  - Readback range `0x00015100`–`0x002C0100` (stadium video boards / WWS compression scratch).
  - Sync range `0x034AB800`–`0x03B85E00` (Diamond Dynasty custom uniform/logo baking).

### Shader Translation (NV40 → HLSL → DXBC)

- **Vertex programs (`rsx_vp_decompiler.c`)**: Decompiles NV40 VLIW vertex programs (co-issued vector + scalar ALU ops) into HLSL `vs_5_0`. Includes GPU-side big-endian raw vertex fetch (`rsx_vp_decompile_gpufetch`, binding `gf_raw` at `t20` and per-draw descriptors at `b2`) so only attributes referenced by `input_mask` are decoded on the GPU.
- **Fragment programs (`rsx_fp_decompiler.c`)**: Decompiles NV40 fragment programs into HLSL `ps_5_0` (up to `256 KiB` source buffer), preserving IEEE-754 inline constants, injecting fixed-function alpha tests before final return, handling `SET_SHADER_CONTROL` fp16/fp32 export selection, and applying NaN-safe math guards for `LG2`, `POW`, and `NRM`.

### Asynchronous Compilation & Persistent Disk Caches

- **DXBC shader cache (`rsx_d3d12_shader_cache.h`)**: Stores compiled `D3DCompile` bytecode in a single packed file at `%LOCALAPPDATA%\ps3recomp-d3d12-dxbc-v1\dxbc_pack_v1.bin` (default, max `256 MB`, magic `RSXDXBC1`). Uses dual 64-bit hashes in an open-addressed table for zero-I/O cache hits, lazy migration from legacy `.dxbc` files, and atomic background flushing (`tmp` + `MoveFileExW`).
- **Graphics PSO cache (`rsx_d3d12_pso_cache.h`)**: Stores serialized `ID3D12PipelineLibrary` pipelines at `%LOCALAPPDATA%\ps3recomp-d3d12-pso-v1\pso_lib_v1.bin` (default, max `256 MB`). Hashes VS/PS bytecode, input layout, blend state, render targets, depth/stencil, and rasterizer state into 128-bit FNV keys with atomic background flushing.
- **Async compilation (`v0.8.0`–`v0.9.1`)**: Compiles graphics PSOs, vertex shaders (`d3d12_async_vs_enqueue`), and VRAM offscreen render target PSOs on background threads across CPU cores while warming fragment shaders in parallel.

### Additional Rendering & GPU Optimizations

- **Static VRAM geometry cache**: Promotes unchanged indexed 3D meshes into `DEFAULT`-heap VRAM (`static_vb_gpu` / `static_ib_gpu`, up to `32,768` entries) for zero-CPU-unpacking reuse.
- **Draw batch coalescing (`rsx_commands`)**: Merges adjacent `DRAW_ARRAYS` / `DRAW_INDEX_ARRAY` calls inside `SET_BEGIN_END` blocks (up to `1,048,576` vertices per batch; respects scissor clip bounds).
- **SRV descriptor window cache**: `512`-entry cache skipping redundant descriptor table updates.
- **Internal resolution scaling**: Scales render targets, depth buffers, offscreen surfaces, cubemaps, and mipmap chains to `720p`, `900p`, `1080p`, `1440p`, or `4K`, compensating `WPOS`, viewports, scissor rects, and shadow samplers.
- **Surface tracking & accuracy**: Context-DMA (`LOCAL` vs `MAIN`) surface keying, LRU eviction for offscreen pools, hardware scissor clipping, `RasterizerState.DepthClipEnable` driven by `NV4097_SET_ZMIN_MAX_CONTROL`, polygon offset bias, 16 cubemap units, full 2D mipmap uploads, and 8x default anisotropic filtering.

---

## 7. Audio, Input & Local Online Stack

### Audio (`ps3recomp/libs/audio/cellAudio.c`)

- Windows default backend: event-driven **WASAPI** stereo mixer (2 channels, 48 kHz native PS3 rate).
- `main.cpp` defaults `PS3_AUDIO_BUF_MS=150` (runtime fallback is 60 ms) to prevent crackling and dropouts during dense 3D scenes.

### Input (`ps3recomp/libs/input/cellPad.c`)

- Windows build enables `PS3RECOMP_PAD_USE_SDL3` (`CMakeLists.txt`), statically linking **SDL3** (`3.4.22`, zlib license).
- Controller polling and dual-motor rumble run on a dedicated background thread (`v0.8.0`).
- Supports Xbox gamepads, DualSense and DualShock 4 over USB/Bluetooth (native HIDAPI), and DualShock 3 via Sony SIXAXIS or DsHidMini SXS mode (with BthPS3 for Bluetooth).
- Reconnecting controllers reclaim their previous slot if still free.
- When player 1 has no controller attached, a Win32 `GetAsyncKeyState` keyboard fallback drives port 0 (released on window focus loss; disable with `PAD_NO_KEYBOARD=1`).

### Local Online Server (`src/online/mlb15_online.cpp`, `server/`)

- When enabled (`--online` or `MLB15_LOCAL_SERVER=1`), `mlb15_online.cpp` overrides `cellNetCtl`, `sceNp`, `cellSsl`, `cellHttpUtil`, and `cellHttp` NIDs before `ppu_hle_init()`, correcting ABI differences (such as the 28-byte big-endian `CellHttpUri` layout) and redirecting HTTP/HTTPS calls to plain HTTP/1.1 on `127.0.0.1:10215` while preserving the original `Host` header.
- The backend in `server/` uses only the Python 3 standard library:
  - `server.py`: HTTP/1.1 loopback REST server (`/health`, `/content/<file>`, optional `/_watch_pid`).
  - `fls.py`: `989fls` TCP session server (`127.0.0.1:10216`) implementing 2-byte big-endian length framing and pure-Python FIPS-197 **AES-256-ECB** encryption.
  - `xml_proto.py`, `rosters.py`, `dd.py`, `routes.py`: XML envelope/multipart parsing, `services.xml` route registry (319+ routes), roster loading (`1,297` players + `30` Legends), and persistent Diamond Dynasty state (`server/profiles/<name>.json`).
  - `extract_disc_assets.py`: Extracts `PLAYERS_PS3.BIN`, `ROSTERS_PS3.BIN`, `STATS_PS3.BIN`, `SERVICES.XML`, and `ITEM_DATA.XML` from the user's own `MLBPS3_GD.WAD` (using BKDRHash-131 lookup) into `server/content/` (gitignored).

For complete online protocol details, see [ONLINE_SERVER.md](ONLINE_SERVER.md).
