# MLB 15 Recomp 0.2.1

Stability, mesh-integrity, and visual-accuracy update for *MLB 15: The Show* (`BCUS00236`), fixing broken triangle streams, crowd mipmapping, depth/shadow textures, auto-exposure luminance feedback, and SPURS multi-workload scheduling.

### Mesh & Geometry Integrity — Fixing Broken Triangle Streams and Cache Collisions

- **d3d12 (triangle batch merging):** Fixed `BEGIN/END` triangle stream merging in `d3d12_draw_indexed` when the per-frame indexed draw cache (`s_ix_dc`) is active. Previously, taking a non-contiguous cache hit or missing mid-stream on 256-index batches (`256 % 3 != 0`) shifted subsequent triangles out of phase, causing holes ("Swiss-cheese" corruption) in meshes. Live runs now bypass stale cache hits, and cached runs re-upload contiguously if a batch falls out of sequence.
- **d3d12 (indexed draw cache):** Expanded the per-frame indexed draw cache (`IX_DC_SIZE`) by 8× (from `4,096` to `32,768` entries) to prevent cache collisions across dense stadium and player geometry.

### Crowd & Shader Visual Fixes — GPU Mipmap Chains, Depth Sampling, and Sentinel Constants

- **d3d12 (GPU-rendered mipmaps):** Added `OffMip` mip-chain assembly (`off_mip_find_chain` / `off_mip_get`, up to 10 levels) to combine contiguous half-size offscreen render targets (such as the `512→256→128→64→32` stadium crowd billboard atlas) into a single mipmapped D3D12 texture when mip filtering is enabled, reducing crowd aliasing and shimmer.
- **d3d12 (depth & shadow formats):** Expanded shadow-compare detection and guest texture upload/binding support from `0x90`–`0x91` to `0x90`–`0x93` (`DEPTH24_D8` and `DEPTH16` / `_FLOAT` formats).
- **d3d12 (viewports & scissors):** Allowed `1×1` offscreen viewports (up to `4096×4096`) and clamped scissor rectangles to render-target bounds so tiny downsample passes render reliably without fallback or out-of-bounds scissors.
- **rsx-fp (fragment constants):** Updated `rsx_fp_sanitize_constant_word` to preserve valid finite sentinel floats up to `FLT_MAX` (`3.4028235e38f`) instead of zeroing values above `3.0e38f`, while still zeroing `NaN` and clamping `±Inf` to `±3.0e38f` so distance checks stay accurate without `Inf * 0 = NaN` white-fill artifacts.

### Zero-Stall Auto-Exposure Readback — Live 1×1 Luminance Feedback

- **d3d12 (1×1 MAIN-RAM readback):** Added frame-pipelined readback buffers (`s_tiny_rb`) for IO-mapped `1×1` `R8G8B8A8_UNORM` offscreen render targets (`cellGcmResolveIO`), writing big-endian `A8R8G8B8` pixel values back to guest memory on the matching frame slot without stalling the GPU so CPU-side auto-exposure queries read live brightness data.

### SPURS Multi-Workload Stability — Preventing False Preemption and Empty Re-Entries

- **spu (workload selection poll):** Fixed `cellSpursKernelSelectWorkload` (`SPURS_PM_SELECT_WORKLOAD_LS`) to return the active `wklCurrentId` read from SPU Local Store (`0x1DC`–`0x1DF`) instead of hardcoded `0`, stopping non-zero workloads (`wid != 0`, such as `wwsjob` `cellSpursModulePollStatus`) from falsely treating every poll as a preemption.
- **spurs (idle SPU admission):** Guarded `cellSpursRequestIdleSpu` (`idle_admit`) with `ready > 0` and re-checked `ready` / `signal` / `flag` state inside `spu_lockline_lock()` under real admission so SPU workers do not repeatedly re-enter finished workloads while the PPU resets them.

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
