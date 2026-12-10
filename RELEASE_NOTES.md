# MLB 15 Recomp 0.1.1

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
