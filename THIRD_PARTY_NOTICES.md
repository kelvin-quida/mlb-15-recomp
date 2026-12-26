# Third-Party Notices

## ps3recomp
- Source: https://github.com/sp00nznet/ps3recomp
- License: MIT (see its LICENSE file)
- Used as the recompilation toolchain and HLE runtime, built against from `ps3recomp/`.
- Used through the fork https://github.com/kelvin-quida/ps3recomp (branch mlb15-recomp), which keeps the upstream MIT license.

## SDL3

- Source and license: https://github.com/libsdl-org/SDL/blob/release-3.4.22/LICENSE.txt
- Copyright (C) 1997-2026 Sam Lantinga.
- Linked statically under the zlib license for Windows gamepad input.

## Python (Windows Embeddable Runtime)

- Source and license: https://docs.python.org/3/license.html (Python Software Foundation License Version 2)
- Copyright (c) 2001-2026 Python Software Foundation.
- Bundled in release archives under `server/python/` by `tools/package_release.ps1` to run the local Diamond Dynasty loopback server with zero extra installation required by end users.
