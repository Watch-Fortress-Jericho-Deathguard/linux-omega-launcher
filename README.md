# linux-omega-launcher

WFJ Omega Mod Launcher for Linux.

Run the **Omega Loader** (the Kill Team Omega mod loader for *Warhammer 40,000: Space Marine 2*) on Linux, with the game
running through Steam and Proton. Ported with the loader author's permission.

This repository holds only the Linux layer. It contains none of the loader's code and none of the game's files. You point it
at your own copy of `Omega_Loader.exe`; it unpacks the loader's compiled code and web interface from that file (without running
it), then runs that code on Linux's own Python with a small compatibility layer in place of the Windows calls.

## What works

| Loader feature | On Linux |
| --- | --- |
| Finds Steam, Space Marine 2 and its Proton prefix (native or Flatpak Steam, any library folder) | yes |
| Omega / Vanilla switch, mods page, drag-and-drop `.pak` install, Omega download and updates | yes |
| Save backups (save vault), finding your save inside the Proton prefix, Steam Cloud wait | yes |
| Launch through Steam (`steam -applaunch 2183900 ...`), "in game" detection, backup on exit | yes |
| Link Discord (opens your browser), Omega Operations, squads, archive | yes |
| Notifications, clipboard, "Open mods folder" | yes (notify-send, wl-copy / xclip, xdg-open) |
| **Omega Voice** (OmegaVoice.exe) | not yet: shown as "isn't on Linux yet" |
| **Squad Link** F8 / F9 (a Windows PowerShell script) | not yet: switched off |
| **Live paint** on the Battle Barge | not yet: the game launches without it |

Those three drive the game's window with Windows key presses, Windows' screen reader and Windows named pipes, so they have to run
on the game's side of Proton. That is the next step (see *Roadmap*).

Easy Anti-Cheat stays on: the game is launched by Steam exactly as on Windows, and nothing here touches the game's memory.

## Install on Fedora

1. Space Marine 2 must run under Proton and must have been started once, so it has a prefix and a save
   (Steam → Space Marine 2 → Properties → Compatibility, if Steam doesn't choose Proton by itself).
2. Install what the loader's window and helpers need:

   ```bash
   sudo dnf install uv python3.14 python3.14-devel gcc pkgconf-pkg-config glib2-devel gobject-introspection-devel cairo-devel cairo-gobject-devel webkit2gtk4.1 libnotify wl-clipboard xdg-utils
   ```

   `python3.14` is needed because Fedora's `uv` doesn't download Python versions by itself, and Fedora's own Python
   is newer than the 3.14 the loader was built with. `python3.14-devel` lets the GTK window bindings build; without it
   the loader falls back to a Qt window.

3. Get this repository and unpack your copy of the loader:

   ```bash
   git clone https://github.com/Watch-Fortress-Jericho-Deathguard/linux-omega-launcher.git ~/omega-linux
   ```

   ```bash
   ~/omega-linux/bin/omega-linux install ~/Downloads/Omega_Loader.exe
   ```

   Downloads may name the file `Omega Loader.exe` (with a space); use that name in quotes if so.

   The first run sets up Python 3.14 (the version the loader was built with) in `~/.local/share/omega-linux/venv`.
   Do this again whenever a new `Omega_Loader.exe` comes out.

4. Check everything was found, then add it to your applications menu:

   ```bash
   ~/omega-linux/bin/omega-linux doctor
   ```

   ```bash
   ~/omega-linux/bin/omega-linux desktop
   ```

5. Open **Omega Loader** from the menu, or run `~/omega-linux/bin/omega-linux`.

## Where things go

Everything is under `~/.local/share/omega-linux` (or `$OMEGA_LINUX_HOME`):

- `bundles/<version>/`: the unpacked loader; `bundles/current` is the one in use.
- `LocalAppData/Jacks Kill Team Omega Mod Loader/`: the loader's settings, `loader.log`, the save vault and the Discord link.
  It is outside the Proton prefix on purpose, so deleting the prefix in Steam can't take your save backups with it.
- `LocalAppData/Saber`: a link to the game's own save folder inside its Proton prefix
  (`steamapps/compatdata/2183900/pfx/drive_c/users/steamuser/AppData/Local/Saber`).

## Settings

- `OMEGA_STEAM_ROOT=/path/to/Steam`: use this Steam folder instead of searching.
- `OMEGA_GUI=qt`: use Qt for the window instead of GTK (the installer switches to Qt by itself if GTK's bindings won't build).
- `JERICHO_DEBUG=1`: the loader's own switch for web developer tools in its window.

## How it works

`omega_linux/extract.py` reads the PyInstaller archive inside the `.exe` and keeps the `jericho` package (the loader's
compiled `.pyc` files), `ui/` and the helpers. Python's library, pywebview and pythonnet from the Windows bundle are left behind.

`omega_linux/runner.py` sets `%LOCALAPPDATA%` and `%APPDATA%` to the folders above, links the saves, and imports the loader.
`omega_linux/patches.py` then replaces each Windows call with its Linux equivalent (the list is at the top of that file):
the registry's Steam folder, `steam.exe`, `tasklist`, window handles, the clipboard, tray balloons, `os.startfile`, the
single-instance mutex and the WebView2 window. The loader's page checks for WebView2 before it connects, so the runner serves a
copy of the page with one line in front of `bridge.js` that declares that object. The author's files are left as they are.

## Troubleshooting

- **Blank window:** the runner already sets `WEBKIT_DISABLE_DMABUF_RENDERER=1`. If it still happens, try `OMEGA_GUI=qt`.
- **"Game not found":** run `omega-linux doctor`. If Steam lives somewhere unusual, set `OMEGA_STEAM_ROOT`.
- **No saves found:** start the game once from Steam and reach the Battle Barge, then reopen the loader.
- **Logs:** `~/.local/share/omega-linux/LocalAppData/Jacks Kill Team Omega Mod Loader/loader.log`, plus the terminal output.

## Roadmap

1. Omega Voice, Squad Link and live paint on the game's side: run them inside the game's Proton prefix (same wineserver as the
   game, so their key presses and clipboard reach it), with a small bridge back to the native loader.
2. With the author's source, replace the `.pyc` loading with a proper Linux build of the loader.

## Development

```bash
uv run --python 3.14 --with pytest pytest -q tests
```
