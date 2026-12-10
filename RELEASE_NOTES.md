# MLB 15 Recomp 0.1.0

First playable experimental Windows x64 release of *MLB 15: The Show* (`BCUS00236`), built with static recompilation (`ps3recomp` + Direct3D 12).

### Features

- **runtime:** Launch directly from your game ISO using the built-in virtual filesystem, XInput/keyboard controls, and a first-run Windows file picker that remembers your `.iso` / `.dkey` and `EBOOT.ELF` paths in `mlb15_config.ini`
- **spu:** Enable full in-game SPU audio and Edge Geometry mesh processing workloads for full 3D matches

### Fixes

- **audio:** Fix crackling, stuttering, and audio dropouts during 3D matches with accurate WASAPI mixer pacing
- **d3d12:** Support offscreen cubemap render targets and expand the render target pool, fixing overexposed/neon lighting in the dugout and stadium scenes
- **d3d12:** Prevent GPU device-removed crashes (`0x887A0005`) and 1-pixel RGB speckle noise by flushing full command batches cleanly and deferring resource releases
- **gcm:** Fix flip synchronization and extend GPU park grace time so shader compilation stalls no longer freeze or desync the command buffer
- **spurs:** Fix SPU job admission timing so dynamic mesh buffers are no longer overwritten mid-frame, eliminating exploded triangles in 3D matches

### Performance

- **d3d12:** Cache shader resource views and speed up offscreen render target lookups to cut frame prepass overhead
- **vertex-fetch:** Speed up vertex decoding with precomputed lookup tables for half-float and normalized vertex attributes

### Notes

- **requirements:** Windows 10/11 (64-bit), a Direct3D 12 GPU, and at least 5 GB of free space on drive `C:` for the game's startup storage check
- **getting-started:** Run `Play_MLB15.bat` (or `MLB15Recomp.exe`) and select your `MLB 15: The Show` ISO and decrypted `EBOOT.ELF` (`BCUS00236`) on first launch — or place `EBOOT.ELF` in `input/` beforehand
