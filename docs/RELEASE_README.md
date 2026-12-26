# MLB 15 Recomp — How to Run

Native Windows x64 port of **MLB 15: The Show (PS3 — `BCUS00236`)**, powered by static recompilation and Direct3D 12.

> **Important:** This release does **not** include any game files, disc images, keys, rosters, audio, or copyrighted Sony / MLB assets. You must provide your own legally obtained copy of *MLB 15: The Show (USA — `BCUS00236`)*.

---

## Requirements

- **OS:** 64-bit Windows 10 or Windows 11
- **GPU:** Direct3D 12-capable graphics card
- **Your Game Files (`BCUS00236`):**
  - A PS3 **`.iso`** image *(decrypted ISOs need no key; encrypted Redump ISOs require a matching `<name>.dkey` file next to the `.iso`)* **or** an extracted decrypted **`PS3_GAME`** folder
  - A **decrypted `EBOOT.ELF`** (from `PS3_GAME\USRDIR\EBOOT.BIN`)

No Python installation or extra dependencies are required — this release includes the official embeddable Python runtime under `server\python\` to power Diamond Dynasty out of the box.

---

## How to Run

1. **Extract** this entire release archive into a folder of your choice (avoid protected folders like `Program Files`).
2. **Open `MLB15Launcher.exe`.**
3. **Select your game:**
   - Click **Game ISO…** to pick your `.iso` file *(recommended; read in place with no extraction)*, **or**
   - Click **Game Folder…** to pick the folder that contains `PS3_GAME`.
4. **Provide your decrypted `EBOOT.ELF`:**
   - The launcher automatically detects `EBOOT.ELF` if it is placed next to your `.iso`, inside `PS3_GAME\USRDIR\`, or in `%APPDATA%\MLB15Launcher\prepared\`.
   - If you only have an encrypted `.iso`, open **Settings → Extract EBOOT.BIN from ISO**. This writes the encrypted `EBOOT.BIN` to `%APPDATA%\MLB15Launcher\prepared\`. Decrypt it with your own tool (for example, RPCS3: *Utilities → Decrypt PS3 Binaries*), and the resulting `EBOOT.elf` will be picked up automatically when you return to the launcher.
5. **Adjust graphics *(optional)*:**
   - Open **Settings** to configure **Resolution** (`720p`–`4K`), **Fullscreen**, **VSync**, **Unlock FPS** *(uncaps gameplay above 60 FPS while keeping menus at 60 Hz)*, and **Anisotropic Filtering** (`Off`–`16x`).
6. **Click `PLAY`.**

---

## Diamond Dynasty & Local Online Server (Automatic)

Online / **Diamond Dynasty** mode is **enabled automatically by default** when launching through `MLB15Launcher.exe` — no toggle, Python installation, or manual setup is required:

- Uses the bundled Python runtime inside `server\python\` automatically (zero extra dependencies).
- On first launch, if `server\content\live_roster.zip` or `item_data.xml` are missing, the launcher automatically extracts them from your selected `.iso` or `PS3_GAME` folder (one-time step).
- The local loopback server starts silently in the background on `127.0.0.1:10215` (989FLS session server on `10216`).
- Your Diamond Dynasty progress is saved locally in `server\profiles\player.json`.
- The server **shuts down automatically** when you close the game (even if you close the launcher earlier).
- If `server\python\` is removed or missing and no system Python 3 is installed, the game still launches cleanly in **offline mode** (Exhibition, Franchise, Road to the Show, Season, etc.).

For command-line launch options, see `bat\Play_MLB15_Online.bat` and `docs\ONLINE_SERVER.md`.

---

## Controls

### Gamepads (Native SDL3)
- **Xbox controllers:** Plug & play
- **DualSense / DualShock 4:** USB or Bluetooth (native HIDAPI)
- **DualShock 3:** Sony SIXAXIS driver or [DsHidMini in SXS mode](https://docs.nefarius.at/projects/DsHidMini/v3/HID-Device-Modes-Explained/) (plus [BthPS3](https://github.com/nefarius/BthPS3) for Bluetooth)

### Keyboard Fallback (Player 1)

| Key | PS3 Button |
| --- | --- |
| Arrow keys | D-Pad / Left Stick |
| `Z` | Cross (Confirm) |
| `X` | Circle (Back) |
| `A` | Square |
| `S` | Triangle |
| `Q` / `W` | L1 / R1 |
| `1` / `2` | L2 / R2 |
| `Enter` | Start |
| `Tab` | Select |

---

## Saves, Logs & File Locations

| Path | Purpose |
| --- | --- |
| `vfs\dev_hdd0\` | In-game saves (Franchise, Road to the Show, Season, settings) |
| `gamedata\` | Emulated HDD / trophy data |
| `server\profiles\player.json` | Local Diamond Dynasty profile, squad, inventory, Stubs & stats |
| `server\content\` | Extracted local disc assets (`live_roster.zip`, `item_data.xml`, `services.xml`) |
| `%APPDATA%\MLB15Launcher\launcher.ini` | Launcher settings |
| `%APPDATA%\MLB15Launcher\last_run.log` | Last game console output |
| `%APPDATA%\MLB15Launcher\server.log` | Last local Online / DD server log |
| `%APPDATA%\MLB15Launcher\prepared\` | Extracted `EBOOT.BIN` / decrypted `EBOOT.elf` |

---

## Troubleshooting

- **"Encrypted ISO requires a .dkey file next to it."**
  Place the matching 32-character hex disc key file (`<same-name-as-iso>.dkey`) in the exact same folder as your `.iso`.
- **"That file is an encrypted SELF. A decrypted EBOOT.ELF is required."**
  `EBOOT.BIN` from the disc cannot be loaded directly. Decrypt it first to obtain `EBOOT.ELF`.
- **Diamond Dynasty says "Offline only" in the launcher status card.**
  Make sure the `server\python\` folder was extracted intact from the release ZIP (and not blocked by antivirus). Re-extracting `server\` or installing Python 3.10+ resolves it.
- **Game crashed or failed to start?**
  Click **View log** on the launcher screen or inspect `%APPDATA%\MLB15Launcher\last_run.log` (and `server.log` for Diamond Dynasty issues).
- **Restore original depth-of-field blur:**
  Cinematic depth of field is disabled by default for sharper camera transitions. Set `MLB15_DEPTH_OF_FIELD=1` in your environment before launching to re-enable it.

---

## Legal Disclaimer & Licenses

This is an independent, non-commercial reverse-engineering and preservation project. *MLB 15: The Show* is a trademark of Sony Interactive Entertainment. MLB and Major League Baseball trademarks belong to MLB Advanced Media. This project is not affiliated with, endorsed by, or sponsored by Sony or MLB.

See `LICENSE` (BSD 3-Clause) and `THIRD_PARTY_NOTICES.md` for license details.
