# MLB 15 Recomp 0.1.0

First experimental playable Windows x64 release of *MLB 15: The Show* (`BCUS00236`) via static recompilation (`ps3recomp` + Direct3D 12).

### Features

- **runtime:** Add virtual ISO filesystem (`iso_vfs`), XInput/keyboard input mapping, and `Play_MLB15.bat` launcher for Windows x64
- **spu:** Register full-ELF SPU audio workloads (`images 2..6`) and Edge Geometry job modules (`jobmod_204` / `jobmod_205`)

### Fixes

- **audio:** Pace WASAPI mixer output using QPC and `GetCurrentPadding` with `PS3_AUDIO_BUF_MS=150`, eliminating crackling, stuttering, and buffer underruns during 3D matches
- **d3d12:** Add offscreen cubemap render target support (`OffCube`) and expand the offscreen RT pool (`MAX_OFF_RTS=512`), fixing overexposed/neon dugout and stadium lighting
- **d3d12:** Add preventive command-list flush (`d3d12_flush_if_full`), deferred GPU resource release (`d3d12_defer_release`), and immediate draw path (`d3d12_draw_immediate`), resolving `DXGI_ERROR_DEVICE_REMOVED (0x887A0005)` crashes and 1-pixel RGB speckle noise
- **gcm:** Enable `GCM_PREPARE_FLIP_ONLY=1`, deduplicate `cellGcmSetFlipImmediate` timeout retries, and raise `GCM_PARK_GRACE_MS=15000` to prevent premature `jump-park` FIFO resyncs
- **spurs:** Enable `SPURS_IDLE_PROBE=0` and `PS3RECOMP_SPURS_STORE_WAKE=1` for `Wws_Job` (`MeshJobs0` / `MeshJobs1`), preventing SPU jobs from overwriting shared Edge Geometry vertex buffers while RSX is still rendering the previous frame

### Performance

- **d3d12:** Add an SRV descriptor cache (`s_srv_cache`) to skip redundant `CreateShaderResourceView` calls during the frame prepass
- **d3d12:** Add an O(1) bloom-filtered lookup for offscreen render targets (`off_rt_find`)
- **vertex-fetch:** Precompute lookup tables for big-endian `S1`, `SF`, and `UB` vertex formats and hoist `cellGcmResolveLocated` out of the per-vertex loop

### Notes

- **requirements:** Windows 10/11 (x64), Direct3D 12-capable GPU, and at least 5 GB of free space on drive `C:` (required by the game's boot-time storage check)
- **game-files:** Place your own decrypted `EBOOT.ELF` (`BCUS00236`) in `input/` and set `PS3_ISO_PATH` / `PS3_ISO_DKEY` in `Play_MLB15.bat` before launching
