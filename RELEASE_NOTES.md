# MLB 15 Recomp 0.9.2

## RecompLauncher integration: Online / Diamond Dynasty enabled automatically

Launching MLB 15 through RecompLauncher now starts with local Online / **Diamond Dynasty** enabled by default (`--online`). `MLB15Recomp.exe` automatically starts the local loopback server using the bundled embeddable Python 3.13 runtime (extracting disc assets on first launch if needed), stores Diamond Dynasty profiles inside RecompLauncher's persistent data directory (`{data}/server/profiles`, now included in RecompLauncher saves/backups), and shuts the server down automatically when the game exits. If an external server is already running (for example via `MLB15Launcher.exe` or `Play_MLB15_Online.bat`), it is reused seamlessly.

## Updated Native Edge Geometry option (`GPU + AVX2`, `CPU Only`, or `Off`)

Updated the advanced **Native Edge Geometry** setting in `recomplauncher.json` to reflect the current Direct3D 12 GPU compute + AVX2 CPU architecture. Players can now choose between **GPU + AVX2 (Default)**, **CPU Only (AVX2)** (`--edge-hle=cpu`, disabling only `D3D12_GPU_EDGE`), or **Off (SPU VM)** (`--edge-hle=off`) for troubleshooting.

## Direct launch with no console window

`MLB15Recomp.exe` now links against the Windows GUI subsystem (`/SUBSYSTEM:WINDOWS`), eliminating the background terminal window when launching directly or via RecompLauncher while preserving `stdout`/`stderr` log redirection. Also fixed a harmless socket reset message in `server.log` during watchdog registration.

## Windows download

Download **MLB15Recomp-0.9.2-win64.zip** from the release assets. It includes `MLB15Recomp.exe`, `MLB15Launcher.exe`, the local Diamond Dynasty server with bundled Python 3.13 runtime, the end-user `README.md`, `bat\` scripts, and `recomplauncher.json`.

Runtime: `ps3recomp @ 3b03fa0`.

---

# MLB 15 Recomp 0.9.1

## Much smoother first-time launch & faster Diamond Dynasty menus (up to 92% less shader stutter)

Opening menus or entering Diamond Dynasty for the first time — even on a fresh install with no shader cache — now pauses far less while Direct3D 12 prepares shaders. Vertex shaders and offscreen graphics pipelines now compile asynchronously on background threads across multiple CPU cores, while fragment shaders warm up in parallel ahead of time. In cold-start testing with an empty cache, synchronous shader wait time dropped from **2.37 seconds to 0.19 seconds (−91.8%)** and peak frame hitches dropped by more than half (**544 ms → 251 ms**), while keeping rendered team logos and uniforms accurate.

## Diamond Dynasty Legend cards now display their proper Legend frame and team colors

Fixed an issue where Diamond Dynasty Legend cards (such as Ernie Banks and other franchise Legends) appeared as blank white cards in Collections, Inventory, and Lineups. The local Diamond Dynasty server now emits the official Legend flag and franchise team color metadata expected by the game so Legend card frames, styling, and team colors render correctly.

## Windows download

Download **MLB15Recomp-0.9.1-win64.zip** from the release assets. It includes `MLB15Recomp.exe`, `MLB15Launcher.exe`, the local Diamond Dynasty server with bundled Python 3.13 runtime, the end-user `README.md`, `bat\` scripts, and `recomplauncher.json`.

Runtime: `ps3recomp @ 3b03fa0`.

---

# MLB 15 Recomp 0.9.0

## Play Diamond Dynasty locally — no Sony servers needed

Diamond Dynasty is now playable solo on your PC using a built-in local server (`127.0.0.1`). Your Stubs, squads, card inventory, packs, Play vs CPU matchups against all 30 MLB teams (with difficulty-weighted postgame card picks), and Extra Innings CPU games are saved persistently on disk. On first launch, the game automatically extracts 1,297 real 2015 MLB players, item metadata, and service definitions directly from your own game disc.

## Just click Play — zero setup or extra software required

`MLB15Launcher.exe` now enables Online / Diamond Dynasty **automatically by default** with no toggles or manual steps. The Windows release bundles the official embeddable **Python 3.13** runtime (`server\python\`), so players do not need to install Python or any extra packages. The local server runs silently in the background and shuts down automatically when you close the game.

## Create your Dynasty Player, equip gear, and unlock all 66 stadiums

You can now create and customize your Dynasty Player (appearances, pitch repertoire, animations, and training) and equip 68 real equipment items and 27 sponsorships with working attribute bonuses. Custom team uniforms and logos (with automatic defaults) are saved across sessions, and all 66 real MLB, Classic, and Minor League stadiums can be unlocked via the Stadium Shop or Marketplace.

## Collect all 30 official MLB 15 Legends & trade on the Marketplace

Team Collections now reward each franchise's official MLB 15 Legend — including Brooks Robinson, Ted Williams, Yogi Berra, Mike Schmidt, Nolan Ryan, Al Kaline, and more — along with a **+5% postgame Stubs bonus** for each completed collection. The Marketplace supports rarity and Legend filtering, instant Buy/Sell, and automatic offline order fills so custom Buy and Sell orders complete naturally in solo play.

## Track real 2015 stats, daily login rewards, and pitcher energy

Individual 2015 player stats accumulate from real boxscores, paired with complete game summaries (linescore, winning/losing pitchers, Player of the Game) and game history. The update also adds the 9-day daily login stamp cycle (1 free card per day plus a Standard Pack on day 9), reward notifications, 16 achievements with Stubs rewards, and pitcher rotation stamina that recovers between games.

## Dedicated How-to-Run guide included in the release

The Windows release archive now ships with a dedicated end-user `README.md` covering system requirements, step-by-step launcher setup, controller and keyboard mappings, save locations, and troubleshooting.

## Windows download

Download **MLB15Recomp-0.9.0-win64.zip** from the release assets. It includes `MLB15Recomp.exe`, `MLB15Launcher.exe`, the local Diamond Dynasty server with bundled Python 3.13 runtime, the end-user `README.md`, `bat\` scripts, and `recomplauncher.json`.

Runtime: `ps3recomp @ 2e5c9167`.

---

# MLB 15 Recomp 0.8.1

- Added the MLB 15 icon to the Windows launcher and game executable. The icon is embedded in both files at build time and appears in File Explorer.

Download **MLB15Recomp-0.8.1-win64.zip** from the release assets.

Runtime: `ps3recomp @ 2e5c9167`.

---

# MLB 15 Recomp 0.8.0

## Play matches above 60 FPS (with menus kept at 60 FPS)

You can now unlock the frame rate during gameplay using the new **Unlock FPS** toggle in `MLB15Launcher.exe` (or by passing `--unlock-fps`), while menus, fades, and loading screens remain capped at 60 FPS for stability. Simulation timing now runs on an 8192 Hz delta-time grid so gameplay speed stays consistent above 60 FPS. If you prefer VSync off while keeping the 60 FPS cap, use `--vsync=off --flip-pacing=adaptive` (or turn off VSync in the launcher without enabling **Unlock FPS**).

## Smoother gameplay with far fewer shader stutters

Graphics pipelines and shaders now compile asynchronously on background threads, and the shader and pipeline caches save to disk in the background instead of pausing the game. This greatly reduces sudden hitches when loading new stadiums, players, or camera angles.

## Faster 3D geometry and more responsive controllers

Supported 3D geometry jobs (Edge HLE) can now run on the GPU via Direct3D 12 compute shaders alongside faster AVX2 CPU paths, with ordered triangle output so blended details like stadium palm trees render cleanly. SDL3 controller polling and rumble now run on a dedicated background thread so gamepad checks do not stall frames.

## Fixed mid-game freezes and corrupted graphics

Fixed a synchronization race between SPU/Edge geometry command updates and the graphics command queue (RSX FIFO), along with a command-patch size bug that could truncate an RSX method header. Together, these prevented cases where the renderer could read half-written command slots and either freeze the game or corrupt 3D geometry.

## Windows download

Download **MLB15Recomp-0.8.0-win64.zip** from the release assets. It includes the Windows x64 game executable, the standalone launcher, `Play_MLB15.bat`, and the launcher manifest.

Runtime: `ps3recomp @ 2e5c9167`.

---

# MLB 15 Recomp 0.7.3

## Much faster loading times from PS3 ISO images

Optimized the built-in PS3 ISO reader (`iso_vfs.c`) to read contiguous 128 KB blocks instead of individual 2 KB sectors with OS read-ahead disabled, and upgraded the decrypted cache from 2 MB direct-mapped to a 16 MB LRU block cache. This eliminates severe slowdowns on DRAM-less SATA SSDs and hard drives when booting, opening menus, or loading into stadiums and matches (measured sequential ISO read throughput improved from 1.9 MB/s to 336 MB/s on a WD Green SATA SSD, cutting main-thread boot `cellFsRead` time from 13.5 s to 0.38 s).

## Shared stadium lighting fix

Updates the pinned shared runtime to `ps3recomp @ 787b905e`, bringing in the D3D12 small MAIN-RAM render target readback fix for natural stadium lighting.

## Windows download

Download **MLB15Recomp-0.7.3-win64.zip** from the release assets. It includes the Windows x64 game executable and the standalone launcher.

Verified with byte-for-byte ISO decryption, multi-extent 4 GiB boundary, and EOF tests plus a 30-second live MLB 15 boot trace. Shared runtime `ps3recomp @ 787b905e`.

---

# MLB 15 Recomp 0.7.2

## Team logos update when you switch teams

The team selection screen now shows the correct logo as you cycle through teams. The fix prevents parts of the previous team's logo from carrying over to the next one.

## Correct team logos in 3D lineup presentations

Team logos update correctly on the 3D lineup graphics shown during a game. We checked team switching and the lineup presentation in a Blue Jays vs. Giants exhibition using Broadcast mode.

## Windows download

Download **MLB15Recomp-0.7.2-win64.zip** from the release assets. It includes the Windows x64 game executable and the standalone launcher.

All 42 shared runtime tests and the startup checks for both games passed. Shared runtime `ps3recomp @ f7a36fdc`.

---

# MLB 15 Recomp 0.7.1

## Sharper camera transitions and broadcast graphics

Camera transitions now keep the scene in focus by default. During player introductions, stat cards such as Madison Bumgarner's are easier to read because the text no longer has the doubled outlines caused by the blur. Set `MLB15_DEPTH_OF_FIELD=1` before launching to restore the original cinematic effect.

## Cleaner rendering around projected shadows

The updated shared runtime prevents invalid shadow coordinates from distorting scene colors.

## Windows download

Get `MLB15Recomp-0.7.1-win64.zip` from the release assets. It includes the Windows x64 game executable and the standalone launcher.

Verified the original and corrected 720p broadcast presentation in a Royals vs. Giants exhibition at AT&T Park.

Runtime `ps3recomp @ 5ef96ff3`.

---

# MLB 15 Recomp 0.7.0

- Added SDL3 gamepad support on Windows. DualSense and DualShock 4 can connect over USB or Bluetooth through their native HIDAPI drivers.
- Added DualShock 3 support through the Sony SIXAXIS driver or [DsHidMini in SXS mode](https://docs.nefarius.at/projects/DsHidMini/v3/HID-Device-Modes-Explained/). For Bluetooth with DsHidMini, use [BthPS3](https://github.com/nefarius/BthPS3).
- Xbox controllers remain supported, and the existing keyboard controls are available when player 1 has no controller. A controller that reconnects can reclaim its previous player slot if it is still free.
- SDL3 is statically linked into the Windows executable.

Validation covered controller mapping, sticks, rumble, reconnection and keyboard fallback with virtual devices. Physical DualSense, DualShock 4 and DualShock 3 testing is pending.

The shared runtime passed all 42 CTest cases, the standalone RSX tests and the Windows PPU scaffold check. MLB 15 and MLB 16 both passed 35-second startup and rendering checks.

Runtime `ps3recomp @ 2c34f37`.

---

# MLB 15 Recomp 0.6.1

- Fixed saves in Franchise and Road to the Show. The runtime replaces the slot after the new save finishes writing, so repeated saves keep a single progress file.
- If 0.6.0 left duplicate files in a slot, choose **Continue** to recover the latest recorded progress. Save again from **Options → Data Utility → Save** to replace the old copies once the new save succeeds.
- Verified both modes by recovering existing slots, making progress, saving, and returning through **Continue**. Franchise kept its calendar advance and Road to the Show kept the training upgrade.

Runtime `ps3recomp @ 7a1aca1`.

---

# MLB 15 Recomp 0.6.0

Windows update with RecompLauncher support and fixes for stadium video boards and Broadcast presentation.

### Launcher and performance

- Run MLB 15 from RecompLauncher and configure resolution, window mode, VSync and texture filtering there. The release archive includes the launcher manifest, and the game uses RecompLauncher's data directory when launched through it.
- Added support for decrypted PS3 ISOs. ISO users still need a decrypted `EBOOT.ELF`.
- Compiled D3D12 shaders are cached on disk and reused on later launches.

### Stadium and Broadcast fixes

- Restored the stadium video boards during the opening presentation and live play. At Chase Field, the main board shows batter stats and the side boards show both lineups.
- Fixed the main board's ball and strike counts freezing while the HUD continued to update.
- Fixed a black-screen freeze during the Broadcast transition after the defensive lineup. Broadcast now returns to the field and advances to the next batter.
- The shared D3D12 renderer supports a port-configured readback range and tracks SPU writes to refresh video board textures. The same fix updated the Chase Field count during Broadcast play in both MLB 15 and MLB 16 in testing.

The Windows verification run passed all 42 ps3recomp CTest cases, the standalone RSX checks, and startup smoke tests in both games. In-match validation covered the Chase Field boards and the return to play after a Broadcast transition.

Runtime `ps3recomp @ 411e95f`.

---

# MLB 15 Recomp 0.5.0

Quality-of-life and visuals update for *MLB 15: The Show* (`BCUS00236`): introduces a dedicated Windows **Launcher** (`MLB15Launcher.exe`) so you can set up and start the game with a click, alongside **native HD/4K internal resolution scaling**, **borderless fullscreen**, and **crisp Windows DPI support**.

### New Desktop Launcher — Set Up Files, Graphics & Play Without Editing Scripts

- **What was inconvenient before:** Starting the game previously meant editing `.bat` files or environment variables by hand, with no easy way to check whether your ISO, extracted folder, or decrypted `EBOOT.ELF` was set up correctly before launching.
- **One-stop setup & validation (`MLB15Launcher.exe`):** The new standalone Windows launcher checks your game `.iso` (with an optional `.dkey` file for encrypted Redump ISOs) or extracted `PS3_GAME` folder, automatically looks for your decrypted `EBOOT.ELF`, displays a clear **Ready / Not ready** status checklist, and starts the game with a single click (drag-and-drop is also supported).
- **Built-in `EBOOT.BIN` extractor for ISO users:** When using an `.iso`, **Settings → Extract EBOOT.BIN from ISO** pulls `PS3_GAME\USRDIR\EBOOT.BIN` directly out of the disc image into `%APPDATA%\MLB15Launcher\prepared` so you can decrypt it using your own tool (such as RPCS3's *Utilities > Decrypt PS3 Binaries*)—the resulting `EBOOT.elf` is detected automatically when you return to the launcher.
- **Easy troubleshooting:** Preferences are saved in `%APPDATA%\MLB15Launcher\launcher.ini`, and the game's console output is captured to `last_run.log` with a **View log** button whenever an error occurs.

### Play in Sharper HD & 4K — Native Internal Resolution Scaling

- **What was fixed at 720p before:** The PS3 original renders at 1280×720, which looked soft when stretched onto modern 1080p, 1440p, or 4K displays.
- **True higher-resolution 3D graphics:** The Direct3D 12 renderer now scales internal render targets, depth buffers, offscreen surfaces, reflections/cubemaps, and mipmap chains to **720p** (`1280×720`), **900p** (`1600×900`), **1080p** (`1920×1080`), **1440p** (`2560×1440`), or **4K** (`3840×2160`). Choose your resolution in the Launcher's **Settings** tab (or via `PS3RECOMP_RENDER_WIDTH` / `PS3RECOMP_RES_SCALE`).
- **Shadows, effects & UI stay properly aligned:** Screen-space shader coordinates (`WPOS`), viewports, scissor clipping rects, and shadow map samplers automatically adapt to the active scale factor so stadium lighting, shadows, and HUD elements line up cleanly at every resolution.

### Crisp Display & Borderless Fullscreen — Exact Monitor Pixels Without Windows Blur

- **Borderless Fullscreen & Centered Window Modes:** Toggle **Fullscreen** in the Launcher (or set `PS3_FULLSCREEN=1`) for borderless fullscreen on your current monitor, or run in a centered window sized to your chosen preset (`PS3_WINDOW_WIDTH` / `PS3_WINDOW_HEIGHT`).
- **No Windows scaling blur (DPI Awareness):** Enabled Per-Monitor V2 DPI awareness on Windows so 1080p, 1440p, and 4K resolutions map 1:1 to physical display pixels even when Windows display scaling (125%, 150%, etc.) is enabled.
- **Quick graphics toggles:** Enable or disable **VSync** (`D3D12_VSYNC=0` when off) and adjust **Anisotropic filtering** (`Off`, `2x`, `4x`, `8x`, `16x` via `PS3RECOMP_ANISO`) right in the Launcher.

### Optional Command-Line Helpers for Disc & Binary Preparation

- Added standalone Python tools for advanced users preparing their own backups: `tools/ps3_iso_extract.py` (list or extract files from an encrypted PS3 ISO using a disc key) and `tools/self2elf.py` (convert a retail `EBOOT.BIN` SELF to an ELF using a `ps3keys` directory).

### For Developers

- Added `launcher/` (`MLB15Launcher.exe`), an isolated Win32 + GDI+ front-end that reuses `iso_vfs.c` read-only for `EBOOT.BIN` extraction without linking against the runtime.
- Updated `main.cpp` with Per-Monitor V2 DPI awareness and `apply_window_resolution_win32()` (`PS3_FULLSCREEN`, `PS3_WINDOW_WIDTH`, `PS3_WINDOW_HEIGHT`).
- Updated `ps3recomp` submodule (`libs/video/rsx_d3d12_backend.c`) with internal resolution scaling (`PS3RECOMP_RES_SCALE` / `PS3RECOMP_RENDER_WIDTH`), scaled `OffRT`/`OffDS`/`OffMip`/`subvp` dimensions, guest `WPOS` (`fp_alpha.w`) compensation, and unnormalized shadow sampler fixes.
- Updated `.gitignore` to ignore `build_launcher/`.

---
# MLB 15 Recomp 0.4.0

Big performance update for *MLB 15: The Show* (`BCUS00236`): player and stadium animation work that the PS3 handled on its helper processors is now done by fast, hand-written PC code, so the game uses less CPU and runs smoother.

### Smoother Gameplay — Player & Stadium Animation Now Runs Natively on Your PC

- **What was slow before:** The PS3 uses small helper processors (SPUs) to prepare 3D characters every frame: bending player skeletons (skinning), blending animations, and hiding objects that are off-screen. Our port had to imitate those processors instruction by instruction, which cost a lot of CPU time in busy scenes.
- **What changed (Edge HLE):** The most common of these jobs (the game's "Edge" geometry jobs) are now recognized and executed directly with optimized PC code that uses modern AVX2/FMA CPU instructions. The result is the same picture with much less CPU work.
- **Safe by design:** If a job is something the fast path does not support, the game automatically falls back to the original exact method, so nothing is skipped or broken.
- **Can be turned off:** It is on by default. Set `EDGE_HLE=0` to go back to the old behaviour if you ever see a visual problem (please report it!).

### Faster Math on the Helper Processors — More Accurate and Quicker

- **Better "fast math" shortcuts:** The quick approximations used for reciprocal and square-root style calculations were corrected and sped up, and common instruction patterns are now translated into shorter, faster PC code.
- **Cleaner build of the recompiled SPU code:** The SPU code generator (lifter) learned several new patterns, producing leaner code with fewer redundant steps.

### Easier Troubleshooting — New Diagnostic Tools & Launchers

- **New launchers:** `Play_MLB15_EdgeHLE.bat` (fast path on, with live statistics), `Play_MLB15_EdgeHLE_Off.bat` (fast path off, for comparison), `Play_MLB15_EdgeProbe.bat` and `Play_MLB15_Profile.bat` (record detailed data for developers).
- **Built-in measurement:** Optional telemetry (`EDGE_HLE_STATS=1`, `PERF=1`) shows how many jobs ran on the fast path and how much time they save. Nothing is measured during normal play.
- **Developer tools:** Added a small standalone tester (`tools/edge_repro`) and a dump inspector to verify the fast path produces the same results as the original.

### For Developers

- New sources `src/spu/edge_hle*.cpp/.h` (built with `-mavx2 -mfma` / `/arch:AVX2`).
- `ps3recomp` submodule updated (Edge probe, lifter idioms, fast-FP estimate fixes).
- `.gitignore` fixed so `src/spu/` is tracked (only the generated top-level `spu/` is ignored).

---
# MLB 15 Recomp 0.3.0

Performance, GPU rendering pipeline, and frame-pacing update for *MLB 15: The Show* (`BCUS00236`) — moving vertex decoding onto the GPU, caching unchanged 3D geometry in VRAM, accelerating Cell SPU math with native x86-64 hardware instructions, and locking the main loop to an exact 60 Hz clock.

### Faster 3D Rendering — Moving Vertex Decoding From the CPU to the GPU

- **Why the CPU Used to Bottleneck Dense Stadium & Player Scenes:** On PS3, 3D meshes store vertex attributes in big-endian formats that previously had to be unpacked and converted on the CPU every frame before Direct3D 12 could draw them. In busy stadium and player scenes, that per-vertex CPU work consumed a large share of frame time.
- **GPU-Side Vertex Fetching (`rsx_vp_decompile_gpufetch`):** The vertex shader decompiler and Direct3D 12 backend now stream raw big-endian vertex buffers to the GPU (`gf_raw` at `t20` with per-draw descriptors in `b2`) and decode only the vertex attributes each shader actually reads (`input_mask`) directly inside the vertex shader.
- **SIMD Fallback & Cleaner Upload Buffers:** Draws that fall back to CPU decoding now use SSE4.1 SIMD fast paths for 4-component normalized `s16` and `float32` attributes, skip unused attributes, and stage indices in a scratch buffer (`s_ib_scratch`) so writes never interleave across separate Write-Combined GPU upload heaps.

### Instant Reuse of Unchanged 3D Meshes — Cross-Frame Static Geometry Cache in VRAM

- **Keeping Static Stadium & Prop Meshes in GPU Memory:** Indexed 3D draws whose vertex attributes and memory fingerprints stay identical across consecutive frames are now promoted once into dedicated `DEFAULT`-heap VRAM (`static_vb_gpu` / `static_ib_gpu`, up to 32,768 cached entries) and reused on later frames with zero CPU vertex or index unpacking.

### Fewer Graphics API Calls & Lower Driver Overhead — Draw Coalescing & Descriptor Caching

- **Merging Split Draw Batches (`rsx_commands`):** Consecutive `DRAW_ARRAYS` and `DRAW_INDEX_ARRAY` batches inside a `SET_BEGIN_END` block are now merged into single draw calls (up to 1,048,576 vertices per batch; disable with `RSX_NO_COALESCE`), cutting redundant RSX-to-D3D12 submission overhead.
- **Caching Texture Descriptor Windows & Constant Checks:** Added a 512-entry SRV descriptor window cache (`s_srv_win_cache`) to skip redundant texture table updates, restricted cubemap checks to active sampled texture units, and updated projection-matrix fallback checks to inspect cached system RAM rather than GPU upload memory.

### Much Faster Multi-Core SPU Emulation — Native Hardware Floating-Point & SIMD Math

- **Why SPU Math Used to Cost Extra CPU Cycles:** PS3's Cell SPUs use round-toward-zero and flush-to-zero single-precision floating-point math, which previously had to be emulated on x86-64 by widening 4-lane vectors to 64-bit doubles and manually truncating bits on every add, multiply, and fused multiply-add.
- **Native x86-64 Hardware Rounding Mode (`MXCSR`):** In `SPU_FAST_FP` builds, SPU execution now switches the CPU's `MXCSR` register to Round-Toward-Zero + Flush-To-Zero + Denormals-Are-Zero on entry and restores it on exit (and around double-precision ops), letting SPU arithmetic and float/int conversions (`cflts`, `cfltu`, `csflt`, `cuflt`) run directly on native SSE/AVX/FMA instructions.
- **Tighter SPU Vector & Local Store Hot Paths:** Streamlined `spu_shufb` byte shuffling to avoid redundant swaps, switched `spu__xe_lut` to `_mm_i32gather_epi32`, enabled `-mf16c` detection for `rsx_d3d12_backend.c` when supported, and stripped runtime Local Store diagnostic branches from `SPU_FAST_FP` release builds.

### Smoother, Tear-Free Frame Pacing — Exact 60 Hz Timing & Built-In Perf Counters

- **Precision 60 Hz Frame Clock (`QueryPerformanceCounter`):** Replaced the coarse `16 ms` (`GetTickCount64`) tick step—which drifted slightly fast—with an exact `QueryPerformanceCounter` 60 Hz schedule and `1 ms` idle waits (`cellGcm_fifo_kick_wait(1)`), alongside drift-corrected flip pacing in `gcm_flip_adaptive_poll`.
- **Optional Performance Telemetry (`PERF=1`):** Added opt-in (`PERF=1`) counters across `cellSpurs`, `spu_coherency`, `cellGcmSys`, and the D3D12 backend to track SPU busy time, lockline contention, GPU-fetch/static-cache hits, and frame drain timings without overhead during normal gameplay.

---

## MLB 15 Recomp 0.2.9

Mid-game freeze and graphics-queue synchronization fix for *MLB 15: The Show* (`BCUS00236`) — preventing matches from permanently locking up while queuing or waiting on frame flips (`DisplayFlip`), frame fences, and RSX command-buffer jumps (`jump-park`).

### No More Random Mid-Game Freezes — Fixing Missed Frame-Flip Completions

- **Why the Game Could Suddenly Lock Up Mid-Match:** During gameplay, the game checks whether its next frame flip has finished before patching the graphics queue for the next frame. Previously, when the game reset flip status and submitted or retried a flip on the same display buffer index (such as initial buffer `0`, or during a retry after the previous flip request was already picked up), `cellGcmSetFlipImmediate` could treat the request as a duplicate and ignore it—leaving the game waiting forever for a flip completion callback (`FlipHandler`) that never arrived.
- **Only Skip True In-Flight Duplicate Flips:** `cellGcmSetFlipImmediate` now skips a flip only when a direct or FIFO flip is actually still pending completion, so same-buffer flips and timeout retries always arm properly and complete on schedule.

### Keeping Frame Fences & GPU Notifications in Lockstep — Preventing Missed Sync Signals

- **Why Out-of-Order Notifications Stalled the Next Frame:** After each frame is queued, the graphics processor updates a reference counter (`ctrl->ref`) and triggers a user notification (`USER_COMMAND`) so the game knows that frame is ready. Under fast polling or after a `jump-park` FIFO recovery, notifications could either fire before their matching reference number reached memory, get overwritten in memory by a newer frame before the waiting thread woke up, or drop consecutive commands.
- **Strict FIFO Ordering & Guaranteed Visibility Window:** Queued `USER_COMMAND` notifications now wait in strict order (`s_ucmd_q`) until their preceding `SET_REFERENCE` value lands in `ctrl->ref` (both during normal FIFO execution and during `jump-park` resync recovery), never overwrite consecutive commands, and keep each notified reference value visible long enough (`3 ms` after a user notification, `1 ms` otherwise) under shared locking with immediate event wakeup (`s_gcm_intr_ev`) so the game never misses a frame sync signal.
- **Automated Regression Coverage:** Added `test_gcm_flip_ref_sync` covering same-buffer flips, retry re-arming, multi-command `SET_REFERENCE`/`USER_COMMAND` ordering, reference poll visibility windows, and `jump-park` FIFO resync ordering.

---

## MLB 15 Recomp 0.2.8

Second-match and post-exit rendering fix for *MLB 15: The Show* (`BCUS00236`) — fixing graphical corruption that appeared after exiting a match and starting another one, including chrome/rainbow player models and garbled or flashing blocks during 3D broadcast transitions.

### Clean Second-Match Players & Broadcast Presentations — No More Chrome Models or Transition Blocks

- **Why the Second Match Used to Glitch After Exiting the First:** Playing a full match allocates hundreds of offscreen surfaces (player lighting cubemaps, stadium reflections, crowd mipmap atlases, and depth targets). Previously, exiting Match 1 left those surfaces sitting in the offscreen and shader caches. When Match 2 started, the pools filled up and began evicting live Match 2 targets instead of the oldest unused ones from Match 1—making player shaders sample stale video memory (chrome/rainbow colors) and producing corrupted blocks in 3D presentation scenes.
- **Larger Graphics Pools & Least-Recently-Used (LRU) Cleanup:** Doubled the offscreen surface, texture, and shader cache capacities (`MAX_OFF_RTS`, `MAX_OFF_CUBES`, `MAX_OFF_MIPS`, `MAX_OFF_DS`, `VP_TEX_SLOTS`, `VP_VS_CACHE`, `VP_FP_CACHE`) and replaced slot eviction with true LRU tracking so active second-match assets stay intact while old unused Match 1 entries are retired first.

### Safer Memory Recycling & Transition Handling — Preventing Flicker and Stale Screen Overlays

- **Automatic Cleanup on Memory Unmaps & 2D Blits:** Connected `cellGcmSys` IO memory unmaps and RSX 2D blits (`NV3089`/`NV308A`/`NV309E`) to the Direct3D 12 backend so recycled buffers are invalidated cleanly across match transitions without disrupting active tiled render targets mid-frame (preventing screen flicker).
- **Full-Span Texture & Screen-Copy Validation:** Updated texture checksums and the `s_screen_copy` / `s_subvp` transition fallbacks to inspect the entire guest memory span—covering all 6 cubemap faces and complete mipmap pyramids—so transition artwork and player textures aren't mistakenly replaced by previous-frame captures.
- **Safe Deferred Cleanup of Shaders & Upload Buffers:** Retired Direct3D 12 pipeline states (`VP_FP_CACHE`), per-draw vertex programs (`VP_VS_CACHE`), and overflow upload buffers are now kept in-place by index and released only after GPU work finishes.

---

## MLB 15 Recomp 0.2.7

Match-exit loading screen fix for *MLB 15: The Show* (`BCUS00236`) — eliminating the bright yellow frame with a flat olive-green baseball field that flashed right after choosing **Exit** from a match before returning to the main menu.

### Clean Match Exit Transitions — No More Bright Yellow Field Flash

- **Why a Bright Yellow Baseball-Field Frame Used to Flash on Exit:** When exiting a match back to the main menu, the game frees its 3D stadium buffers and switches to a simple 2-draw loading screen (a fullscreen background image plus the spinning baseball icon). Because the loading screen's background texture reused the same memory offset where the match's 3D depth buffer used to live, the renderer mistook that leftover depth buffer for a color texture and ran its depth-to-color debug/conversion shader—painting cleared depth as solid `#FFFF00` yellow and the top-down stadium geometry as olive green.
- **d3d12 (depth-to-color conversion guard):** Restricted `ds_convert` depth-to-color reinterpretation strictly to `A8R8G8B8` (`0x85`) textures backed by a depth surface written in the current frame (`present_epoch`), preventing leftover match depth buffers from overwriting loading-screen artwork or compressed DXT textures.

### Safer Video Memory Reuse — Preventing Stale Match Buffers From Corrupting Menus & Loading Screens

- **rsx / d3d12 (`LOCAL` vs `MAIN` surface tracking & memory invalidation):** Added RSX context-DMA tracking (`NV4097_SET_CONTEXT_DMA_COLOR_*` and `NV4097_SET_CONTEXT_DMA_ZETA`) so render targets and depth buffers are matched by both memory space (`LOCAL` VRAM vs `MAIN` host memory) and offset instead of raw offset alone.
- **Stale Render Target Cleanup Without Hurting Stadium Caches:** Old `OffDS` and `OffRT` surfaces are now invalidated automatically when overwritten by color writes, compressed DXT textures, or CPU/DMA memory uploads (via sparse guest-memory checksum checks), while long-lived stadium cubemaps and crowd mipmap atlases stay cached across frames.
- **Screen-Copy Fallback Guard:** Restricted the `1280x720` `s_screen_copy` reflection fallback to `A8R8G8B8` surfaces that are either display buffers or empty in guest memory, ensuring real fullscreen loading screens are never replaced by the previous frame.

---

## MLB 15 Recomp 0.2.6

Transition & camera clipping fix for *MLB 15: The Show* (`BCUS00236`) — eliminating the blurry orange dirt screen flash that appeared at the start of matches and after broadcast presentations such as the *MLB 15: The Show* logo, starting lineup, and defensive lineup screens.

### Clean Match & Broadcast Transitions — No More Blurry Orange Screen Flash

- **Why an Orange Blurred Screen Used to Flash Between Cuts:** During brief camera cuts at the start of a game or right after broadcast overlays (*MLB 15: The Show* logo, starting lineup, and defensive lineup), the game parks the 3D camera below/behind the near clip plane looking directly into the infield dirt (`op017`). On PS3 hardware, geometry closer than the camera's near clip plane is clipped away cleanly, leaving those transition frames black.
- **d3d12 (near/far depth clipping):** Enabled `RasterizerState.DepthClipEnable` across the Direct3D 12 3D rendering pipelines (`vp_get_fp_pso`, `init_d3d12`, and `compile_vp`). Previously, `DepthClipEnable` defaulted to disabled (`FALSE`), causing behind-the-camera ground geometry to be clamped onto `z = 0.0` and stretched blurry across the entire screen instead of being clipped.

### Accurate PS3 Depth Clamp Control — Preserving Shadows & Scene Geometry

- **rsx / d3d12 (`NV4097_SET_ZMIN_MAX_CONTROL`):** Implemented tracking for RSX register `0x1D78` (`cellGcmSetZMinMaxControl`) so normal 3D scenes clip against the near and far planes by default (`0x00000001`), while passes that explicitly request depth clamping (such as shadow-map pancaking) disable near/far clipping per draw via the pipeline cache key (`PS3RECOMP_DEPTH_CLIP=0` remains available as a diagnostic override).

---

## MLB 15 Recomp 0.2.5

In-match stability fix for *MLB 15: The Show* (`BCUS00236`) — resolving mid-game freezes during live 3D matches and stadium rendering caused by multi-SPU job contention and dropped graphics-queue sync commands.

### No More Mid-Match 3D Freezes — Keeping Multi-Core SPU Geometry Jobs in Sync

- **Why Matches Used to Freeze Mid-Game:** During live 3D gameplay, multiple SPU worker threads simultaneously read and update shared `Wws_Job` queue headers in memory. Previously, SPU atomic line reads (`GETLLAR`) could read a 128-byte queue header without holding the coherence lock while another SPU was committing an update (`PUTLLC`), producing a torn read that caused the SPU job manager to exit early without finishing the pending 3D geometry command buffer (`jump-park` timeout).
- **Atomic 128-Byte SPU Queue Reads (`PS3RECOMP_SPU_LOCKED_LLAR=1`):** SPU `GETLLAR` operations now synchronize through the coherence lock by default, ensuring every SPU reads a complete, consistent queue header under heavy multi-core load.

### Fair SPU Sharing — Preventing Starved Jobs From Stalling Matches

- **Priority-Based SPU Preemption & Scheduling:** When all virtual SPUs are occupied polling a workload (such as stadium or character mesh jobs), SPUs now yield to higher-priority or waiting workloads with pending work instead of holding the core indefinitely, and the SPURS scheduler prioritizes real demand by priority tier.

### Safer Graphics Queue Recovery — Preventing Softlocks After Timeouts

- **Rescuing Frame-Sync User Commands on FIFO Resync:** If the RSX command walker ever hits a stall timeout and resyncs forward to `put`, it now replays skipped `usercmd` (`0xEB00`/`0xEB04`) and flip commands (`0xE920`/`0xE924`) alongside fences and label writes, and resets any stale secondary-buffer `CALL` return offset so the game does not softlock waiting on a lost callback.
- **Built-In SPURS Freeze Diagnostics:** Added automatic `cellSpurs_diag_dump` and expanded `FIFODUMP` output whenever a FIFO resync occurs so any future stall immediately prints the live SPU workload and queue-header state.

---

## MLB 15 Recomp 0.2.4

First-launch boot fix for *MLB 15: The Show* (`BCUS00236`) — fixing the issue where fresh release downloads appeared stuck loading on the first and second launch and only booted into the game on the third attempt.

### Instant Boot on First Launch — No More Hidden 10 GB Install Hanging Startup

- **Why Launch #1 and #2 Used to Hang:** On a fresh folder, *MLB 15* saw no existing Game Data and started copying ~10 GB (`MLBPS3_GD.WAD` and `MLBPS3_EXT.WAD`) in the background with no visible progress bar on screen, making the first launch look frozen. Closing the window left a half-written file behind, so the second launch hit a hidden `"Game Data corrupt"` dialog and stalled until the file was removed—letting only the third launch stream straight from the ISO/dump.
- **Fast Pre-Launch Game Data Setup:** Before the game boots, the launcher now stages only the lightweight metadata and startup files (~14 MB: `PARAM.SFO`, icons/banner/sound, `SPECIALWAD.SDAT`, and `SPECIALWADHDR.SDAT`) into `vfs/dev_hdd0/game/BCUS00236_R`, skipping the multi-minute 10 GB copy while reading the large WAD archives directly from your ISO or dump folder.
- **Saves ~10 GB of Disk Space:** Fresh installations no longer duplicate 10 GB of WAD files inside `vfs/dev_hdd0`.

### Automatic Recovery From Partial Installs & Correct ISO Title Detection

- **Automatic Cleanup of Interrupted Installs:** If a previous launch left an incomplete `MLBPS3_GD.WAD` or `MLBPS3_EXT.WAD` (or `.HDR`) inside `vfs/dev_hdd0/game/BCUS00236_R/USRDIR`, the launcher detects the size mismatch against your ISO/dump and cleans up the partial files automatically before startup—preventing the 2nd-launch corruption freeze.
- **Proper ISO `PARAM.SFO` Loading:** When running from an `.iso` image, `cellGame` now reads the staged `PARAM.SFO` (`BCUS00236`) instead of falling back to the placeholder `BLES00000` title ID.

---

## MLB 15 Recomp 0.2.3

Daytime lighting and shadow fix for *MLB 15: The Show* (`BCUS00236`) — fixing the broken, striped, and speckled character graphics on jerseys, skin, caps, and bats during daytime matches so players render cleanly under sunlight just like in night games.

### Clean Players in Daytime Matches — Fixing Striped Jerseys, Faces & Skin

- **On-Field & Dugout Sunlight:** Fixed an issue where daytime matches rendered jagged light and dark stripes and speckles across player uniforms, arms, faces, caps, and bats wherever direct sunlight hit them
- **d3d12 (sun shadow map):** Fixed depth-only shadow passes that reused the same memory address for color and depth with color writes masked off (`cmask = 0`), ensuring daytime sun shadow maps render into a real depth buffer instead of leaving player shaders sampling uninitialized video memory noise
- **d3d12 (depth-only pass cleanup):** Restored the backbuffer render target and depth buffer properly whenever a frame batch ends on a depth-only pass

### Smoother Shadows, Reflections & Lighting Math — Fixing Shadow Acne and Color Glitches

- **d3d12 (shadow bias / polygon offset):** Added hardware polygon offset support (`SET_POLY_OFFSET_*`, scale factor, and half-LSB bias conversion) and Z16 depth clear decoding so shadows apply clean depth bias without self-shadowing artifacts
- **d3d12 (stadium reflections & blending):** Expanded GPU cubemap support from 4 to 16 texture units and added constant blend factor support (`SET_BLEND_COLOR` / `_COLOR2`) for accurate environment reflections and blended surfaces
- **shaders (fragment math safety):** Added NaN-safe guards for logarithm, power, and normalization instructions (`LG2`, `POW`, `NRM`), implemented missing fragment instructions (`DST`, `LIT`, `DP2A`, `RFL`, `STR`, `SFL`), and enabled `SRC2` absolute-value modifiers to prevent invalid math values from causing overexposed or discolored spots

---

## MLB 15 Recomp 0.2.2

UI rendering fix for *MLB 15: The Show* (`BCUS00236`) — fixing broken menu screens where background artwork, item cards, and glow effects spilled outside their frames and overlapped nearby buttons and text.

### Clean Menu Cards & Tabs — Fixing Overlapping Artwork and UI Bleed

- **d3d12 (scissor clipping):** Implemented per-draw hardware scissor clipping (`NV4097_SET_SCISSOR_HORIZONTAL` / `NV4097_SET_SCISSOR_VERTICAL`) so textures, card gradients, and previews stay strictly inside their intended UI panels instead of stretching across the screen
- **Main Menu — Game Modes:** Fixed the oversized outfield-wall artwork from the *Diamond Dynasty* tile that previously spilled over the top menu tabs (`LOCKER`) and clipped the *Diamond Dynasty*, *Mini Modes*, and *Road to the Show* titles
- **Locker — Inventory:** Fixed the misaligned item preview card, bleeding diagonal header banner, and bright yellow/white card glow blocks that previously covered item names, stats, and adjacent equipment tiles
- **d3d12 (draw batching):** Prevented adjacent draw calls from being merged together when their scissor clip bounds differ, ensuring each UI element keeps its own clip box

---

## MLB 15 Recomp 0.2.1

Visual quality and stability update for *MLB 15: The Show* (`BCUS00236`) — fixing broken 3D models with missing triangles, shimmering stadium crowds, shadow/depth and lighting glitches, and multi-core SPU scheduling hiccups.

### Solid Player & Stadium Models — Fixing Missing Triangles and Mesh Holes

- **d3d12:** Fixed a geometry batching bug where multi-part 3D models could lose triangle alignment when reusing cached mesh data, eliminating "Swiss-cheese" holes and missing faces on players and stadium geometry
- **d3d12:** Increased the per-frame geometry cache size by 8× so dense stadium scenes can cache far more objects per frame without collisions

### Cleaner Crowds, Shadows & Lighting — Fixing Shimmer, Depth & White-Pixel Glitches

- **d3d12:** Combined multi-resolution stadium crowd textures generated on the GPU into proper mipmap chains, reducing shimmering and aliasing on distant crowd stands
- **d3d12:** Expanded support for PS3 depth and shadow texture formats so shadow maps and depth-based effects sample properly
- **d3d12:** Fixed tiny downscale passes (down to 1×1 pixels) and clamped rendering bounds cleanly so post-processing effects aren't skipped or clipped
- **shaders:** Fixed shader constant handling so maximum-range distance values stay intact instead of turning into zeros, while still filtering invalid values that could cause saturated white pixel glitches

### Natural Auto-Exposure — Live Brightness Feedback Without Stuttering

- **d3d12:** Added stall-free GPU-to-CPU readback for the game's 1×1 brightness measurement target, allowing in-game auto-exposure and lighting adjustments to read live scene brightness without freezing the renderer

### Smoother Multi-Core SPU Scheduling — Fixing False Interruptions & Stalls

- **spu:** Fixed SPU workload status polling so secondary SPU jobs properly know they are still active instead of thinking they were interrupted on every check
- **spurs:** Prevented idle SPU worker threads from re-entering finished workloads while the CPU is resetting them, keeping multi-core stadium and mesh processing stable

---

## MLB 15 Recomp 0.2.0

Major performance update delivering a huge framerate boost in *MLB 15: The Show* (`BCUS00236`) — taking live 3D gameplay from under 1 FPS up to **22–24 FPS** in full-stadium pitching view and **28–51 FPS** in wide stadium and player close-up cameras, while menus and loading screens run at **55–57 FPS**.

### Multi-Core SPU Scaling — Using All 5 SPU Threads

- **spu:** Enabled all recompiled stadium and mesh SPU job modules, eliminating slow fallback interpreter execution during 3D matches
- **spurs:** Fixed multi-SPU job scheduling so heavy stadium, crowd, and character mesh workloads spread across all 5 SPU threads instead of bottlenecking on a single CPU core
- **spurs:** Reduced scheduler lock contention with per-worker wakeups, keeping frame pacing smoother in busy scenes

### Hardware-Accelerated SPU Math — Faster Compute with Accurate Lighting

- **spu:** Enabled AVX2 and FMA hardware vector instructions for all SPU workloads on x86-64 CPUs
- **spu:** Added a fast branchless AVX2 floating-point path that preserves exact PS3 rounding behavior, keeping player skin tones, jerseys, and stadium lighting accurate while more than doubling SPU math throughput

### Smoother Direct3D 12 Rendering — GPU Memory Staging & Less CPU Overhead

- **d3d12:** Stage per-frame vertex and index data directly into dedicated GPU VRAM instead of streaming over PCIe, freeing up the GPU and eliminating PCIe stalls
- **d3d12:** Removed forced per-frame CPU-GPU stalls with double-buffered resource pipelining so the CPU and GPU can work in parallel
- **d3d12:** Added shader, sampler, texture, and constant-buffer caching along with redundant state-change filtering, cutting Direct3D 12 frame recording time by ~6×

### Faster Geometry Processing — Cutting Mesh & Vertex Overhead

- **vertex-fetch:** Accelerated vertex decoding across all primitive types with AVX2 256-byte copies and lookup-table conversions, converting indexed strips, fans, and quads into native indexed draws
- **vertex-fetch:** Added a per-frame geometry cache so static stadium and player meshes aren't re-decoded multiple times across shadow, depth, and main rendering passes

---

## MLB 15 Recomp 0.1.1

Maintenance release fixing the heavy texture shimmering / grain on the stadium field, dirt, and crowd in *MLB 15: The Show* (`BCUS00236`).

### Texture Filtering & Visual Quality — Eliminating Field & Crowd Grain

- **d3d12 (mipmaps):** Upload the guest's full 2D texture mipmap chain (`rsx_texture_mip_chain`) and bind all mip levels in Shader Resource Views (`MipLevels = -1`) instead of uploading only level 0. Previously, distant grass, dirt, and crowd textures sampled full-resolution texels without mip filtering, causing severe shimmering and grain.
- **d3d12 (sampler LOD):** Clamp `MaxLOD` to `0.0` when the guest requests non-mipped filtering (`NEAREST` / `LINEAR`) so non-mipped UI and 2D draws match PS3 behavior.
- **d3d12 (anisotropic filtering):** Enable 8x minimum anisotropic filtering by default on trilinear-filtered textures so turf and stands remain sharp at grazing camera angles.

### Optional Runtime Overrides

- `PS3RECOMP_TEX_MIPS=0` — Revert to single-level (level 0 only) texture uploads.
- `PS3RECOMP_ANISO=<0..16>` — Override the minimum anisotropic filtering level (`0` uses only the guest's requested anisotropy).

---

## MLB 15 Recomp 0.1.0

First playable experimental Windows x64 release of *MLB 15: The Show* (`BCUS00236`), built with static recompilation (`ps3recomp` + Direct3D 12).

### Launch & Input Support

- **runtime:** Launch from either a PS3 ISO (`iso_vfs`) or an extracted `PS3_GAME` dump folder with XInput/keyboard controls and a first-run Windows picker that saves your paths in `mlb15_config.ini`
- **spu:** Enable full in-game SPU audio and Edge Geometry mesh processing workloads for full 3D matches

### Audio, Rendering & Sync Fixes

- **audio:** Fix crackling, stuttering, and audio dropouts during 3D matches with accurate WASAPI mixer pacing
- **d3d12:** Support offscreen cubemap render targets and expand the render target pool, fixing overexposed/neon lighting in the dugout and stadium scenes
- **d3d12:** Prevent GPU device-removed crashes (`0x887A0005`) and 1-pixel RGB speckle noise by flushing full command batches cleanly and deferring resource releases
- **gcm:** Fix flip synchronization and extend GPU park grace time so shader compilation stalls no longer freeze or desync the command buffer
- **spurs:** Fix SPU job admission timing so dynamic mesh buffers are no longer overwritten mid-frame, eliminating exploded triangles in 3D matches

### Performance Improvements

- **d3d12:** Cache shader resource views and speed up offscreen render target lookups to cut frame prepass overhead
- **vertex-fetch:** Speed up vertex decoding with precomputed lookup tables for half-float and normalized vertex attributes

### Requirements & Getting Started

- **requirements:** Windows 10/11 (64-bit), a Direct3D 12 GPU, and at least 5 GB of free space on drive `C:` for the game's startup storage check
- **getting-started:** Run `Play_MLB15.bat` (or `MLB15Recomp.exe`) and choose either your `.iso` image (with `.dkey` / `EBOOT.ELF`) or your extracted `PS3_GAME` dump folder (`BCUS00236`) on first launch
