# MLB 15 Recomp 0.2.0

Major performance release delivering a massive in-match framerate boost in *MLB 15: The Show* (`BCUS00236`) — bringing live 3D pitching gameplay from single-digit / sub-1 FPS up to **22–24 FPS** in full-stadium pitching view and **28–51 FPS** in wide stadium and player close-up cameras (with menus and loading at **55–57 FPS**).

### SPU Job Registration & Multi-SPU Parallelism — Scaling Across 5 SPUs

- **spu (lifted job modules):** Register the lifted Sony WWS/Edge Geometry SPU job modules (`jobmod_8985f4aa5d54_eF5B8`, `jobmod_ee92bf0e6c5a_e0AD8`, `jobmod_c29ddb7247ed_e45D8`), eliminating ~24.4M/s interpreted SPU instructions during 3D stadium gameplay.
- **spurs (idle SPU admission):** Honor `cellSpursRequestIdleSpu` (`SPURS_WKL_IDLE2`) inside `spurs_kernel_thread` so multi-SPU workloads such as `Wws_Job/MeshJobs0` and `MeshJobs1` (`maxC=5`) fan out across all 5 eligible SPU worker threads instead of serializing onto a single CPU core.
- **spurs (per-worker wakeups):** Enable per-worker condition variable wakeups (`PS3RECOMP_SPURS_WORKER_WAKE=1`) by default to avoid thundering-herd lock contention on the SPURS scheduler.

### Hardware-Accelerated SPU Math — Branchless AVX2 Round-Toward-Zero Floats

- **spu (AVX2 + FMA codegen):** Compile lifted SPU translation units with `-O2 -mavx2 -mfma` and `SPU_FAST_FP` on x86-64.
- **spu (exact SPU truncation):** Implement a branchless 4-wide AVX2 `f64x4` fast path for `spu_fa`/`spu_fs`/`spu_fm`/`spu_fma`/`spu_fms`/`spu_fnms` with exact round-toward-zero truncation (`& ~0x1FFFFFFFLL`), denormal flushing to `+0.0`, and extended-exponent clamping. This preserves accurate Edge Geometry 10/11-bit normal packing and player lighting while cutting SPU compute cost by over 2× compared to the generic fallback.

### Direct3D 12 Pipelining & GDDR6 VRAM Staging — Eliminating GPU & PCIe Stalls

- **d3d12 (VRAM vertex/index staging):** Mirror the used per-frame slices of `vp_vb` and `vp_ib` into `D3D12_HEAP_TYPE_DEFAULT` GDDR6 buffers via `CopyBufferRegion`, eliminating PCIe vertex-fetch stalls (GPU load in pitching view drops from 96% PCIe-stalled to ~8–27% headroom).
- **d3d12 (double-buffered pipelining):** Remove the unconditional synchronous `wait_for_gpu()` at the start of every frame, double-buffer per-frame draw SRV regions (`DRAW_SRV_PER_FRAME`) and deferred resource releases (`defer_rel[FRAME_COUNT]`), and synchronize upload buffers per parity via `vp_parity_fence[2]`.
- **d3d12 (shader, texture & state caching):** Add fragment-program metadata caching (`fp_meta_get` with head/mid/tail validation), O(1) PSO and sampler lookup hints (`s_pso_hint`, `s_samp_hint`), `vp_dirty` fast-path VS lookups, sampled-unit filtering (`dr->fp_sampled_mask`), constant-buffer deduplication (`vp_cb` / `vp_fpcb`), `off_ds_find` bloom filtering, 64-word `tex_csum` sampling, and redundant D3D12 state-bind elimination — cutting `render_frame` CPU time from ~20 ms/frame down to ~3 ms/frame.

### Fast Vertex Fetch & Multi-Pass Geometry Cache — Cutting Vertex Upload Overhead

- **vertex-fetch (all primitives + AVX2 copy):** Compile `rsx_d3d12_backend.c` with `-mavx2 -mfma`, add an inline 256-byte AVX2 vertex copy (`vp_copy256`), and route all primitive types (`TRIANGLES`, `QUADS`, `TRIANGLE_STRIP`, `TRIANGLE_FAN`, `POLYGON`, `QUAD_STRIP`) through hoisted attribute descriptors and LUT-based decoding (`vp_prep_fast_attrs` / `vp_fetch_fast`), converting indexed strips, fans, and quads to `DrawIndexedInstanced`.
- **vertex-fetch (per-frame multi-pass draw cache):** Reuse unpacked `(vp_vb, vp_ib)` slices across consecutive submesh draws and across shadow, depth-prepass, and G-buffer passes within the same frame (validated with a guest vertex/index content fingerprint), reducing vertex upload time from ~107 ms/frame to ~12.5–15 ms/frame.

### Optional Runtime Overrides

- `PS3RECOMP_SPURS_WORKER_WAKE=0` — Revert SPURS workers to the shared instance condition variable.
- `VP_NO_VRAM_STAGE=1` / `VP_SYNC=1` — Disable GDDR6 VB/IB staging or re-enable synchronous per-frame GPU waits for diagnostics.
- `VTX_NODC=1` / `VTX_NOREUSE=1` — Disable per-frame multi-pass indexed draw caching or consecutive vertex stream reuse.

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
