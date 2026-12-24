# MLB 15 Recomp Launcher

A small, standalone Win32 launcher for `MLB15Recomp.exe`. It does not link against or modify the runtime.

## Build

```powershell
cmake -S launcher -B build_launcher -G Ninja -DCMAKE_CXX_COMPILER=clang-cl -DCMAKE_BUILD_TYPE=Release
cmake --build build_launcher
```

Copy `MLB15Launcher.exe` next to `MLB15Recomp.exe` (it also finds `build\MLB15Recomp.exe` in a source checkout).

## What the runtime needs (and what the launcher checks)

| Input | Supported | Notes |
| --- | --- | --- |
| `.iso` | Yes | Read in place by `iso_vfs` (`PS3_ISO_PATH`). No extraction. Decrypted ISOs need no key; encrypted Redump ISOs require `<name>.dkey` next to the ISO (or `PS3_ISO_DKEY`). |
| Extracted folder | Yes | Folder containing `PS3_GAME` (or `PS3_GAME` itself). Needs `PARAM.SFO` (BCUS00236) and `USRDIR\SPECIALWAD*.SDAT`. Passed as `PS3_VFS_ROOT`. |
| **Decrypted `EBOOT.ELF`** | **Always required** | The recompiled code is loaded from the ELF, so neither the ISO nor the dump's encrypted `EBOOT.BIN` is enough. Auto-detected from `PS3_GAME\USRDIR`, next to the ISO, or `input\EBOOT.ELF`; otherwise browse for it. |

## Settings passed to the runtime

Only options the runtime actually reads are exposed: VSync (`D3D12_VSYNC=0`), Unlock FPS (`PS3RECOMP_GCM_FLIP_PACING=unlimited`, disables VSync), internal & window resolution (`PS3RECOMP_RENDER_WIDTH`, `PS3_WINDOW_WIDTH`, `PS3_WINDOW_HEIGHT`), borderless fullscreen (`PS3_FULLSCREEN=1`), anisotropic filtering (`PS3RECOMP_ANISO`). Renderer is Direct3D 12 only.

Launcher settings live in `%APPDATA%\MLB15Launcher\launcher.ini`; the last game's console output is in `%APPDATA%\MLB15Launcher\last_run.log`.

## Preparing EBOOT.BIN from an ISO

With an ISO selected, **Settings > Extract EBOOT.BIN from ISO** reads `PS3_GAME\USRDIR\EBOOT.BIN` out of the ISO using the runtime's own `iso_vfs.c` and writes it to `%APPDATA%\MLB15Launcher\prepared`. The file is still encrypted. The launcher does not ship keys or a SELF decrypter: decrypt it with a tool you already have (for example RPCS3: *Utilities > Decrypt PS3 Binaries*). The resulting `EBOOT.elf` in that folder is detected automatically when you return to the launcher.
