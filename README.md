# linux-omega-launcher

WFJ Omega Mod Launcher for Linux.

Run the **Omega Loader** (the Kill Team Omega mod loader for *Warhammer 40,000: Space Marine 2*) on Linux, with the game
running through Steam and Proton.

**Omega Loader by Hunt Master Jack. Linux port by Void Warden Bob**, with the loader author's permission.

This repository holds only the Linux layer. It contains none of the loader's code and none of the game's files. You point it
at your own copy of `Omega_Loader.exe`; it unpacks the loader's compiled code and web interface from that file (without running
it), then runs that code on Linux's own Python with a small compatibility layer in place of the Windows calls.

## What works

| Loader feature | On Linux |
| --- | --- |
| Finds Steam, Space Marine 2 and its Proton prefix (native or Flatpak Steam, any library folder) | yes |
| Omega / Vanilla switch, mods page, drag-and-drop `.pak` install, Omega download and updates | yes |
| Save backups (save vault), finding your save inside the Proton prefix, Steam Cloud wait | yes |
| Launch through Steam (`steam -applaunch 2183900 ...`; a `steam://` link in the Flatpak), "in game" detection, backup on exit | yes |
| Link Discord (opens your browser), Omega Operations, squads, archive | yes |
| Notifications, clipboard, "Open mods folder" | yes (notify-send, wl-copy / xclip, xdg-open) |
| **Proximity Chat** (Omega Voice): calls, squad codes, microphone, Steam Audio | yes, under the game's Proton (RPM and source installs; not in the Flatpak yet) |
| Proximity Chat positions in game, joining the barge's chat by itself | not tested yet (positions); not yet (barge, it follows live paint) |
| **Squad Link** F8 / F9 (a Windows PowerShell script) | not yet: switched off |
| **Live paint** on the Battle Barge | not yet: the game launches without it |

Squad Link and live paint drive the game's window with Windows key presses and Windows' screen reader, so they have to run on
the game's side of Proton (see *Roadmap*).

Easy Anti-Cheat stays on: the game is launched by Steam exactly as on Windows, and nothing here touches the game's memory.

## Install

Before any of these: Space Marine 2 must run under Proton and must have been started once, so it has a prefix and a save
(Steam → Space Marine 2 → Properties → Compatibility, if Steam doesn't choose Proton by itself). You also need your own copy
of the Omega Loader for Windows (`Omega_Loader.exe`, or `Omega Loader.exe` as some downloads name it).

| Your system | Use |
| --- | --- |
| Any distribution, including SteamOS and immutable ones (Bazzite, Silverblue, Kinoite) | the **Flatpak** |
| Fedora | the **RPM**, or the Flatpak |
| Ubuntu / Debian, Arch, openSUSE and others, if you'd rather not use Flatpak | **from source** |

### Flatpak (any distribution)

1. Install the bundle (`OmegaLoader.flatpak`). Flatpak fetches the Freedesktop runtime it needs from Flathub:

   ```bash
   flatpak install --user ~/Downloads/OmegaLoader.flatpak
   ```

2. Open **Omega Loader** from your applications menu. The first time, it asks for your `Omega_Loader.exe` and unpacks it.
   When a new Omega Loader comes out, run `flatpak run io.github.Watch_Fortress_Jericho_Deathguard.OmegaLoader install
   ~/Downloads/Omega_Loader.exe`.

How the Flatpak differs from the other installs:

- **Launch** opens a `steam://` link, because a sandboxed app can't run Steam itself. Steam then shows *Launch Game with custom
  arguments* with `--startup --set /Config/GameStorage/BufferWritePeriodSecs 0.2`: those are the loader's own options (they
  make the game write its save quickly, so backups are current). Click **Continue**.
- "In game" comes from Steam's own log (`logs/content_log.txt`), because the sandbox can't see the game's process.
- It can reach `~/.local/share/Steam`, `~/.steam`, the Flatpak Steam's folder, `/run/media` and `/mnt`. A Steam library
  anywhere else needs one more permission:

  ```bash
  flatpak override --user --filesystem=/path/to/SteamLibrary io.github.Watch_Fortress_Jericho_Deathguard.OmegaLoader
  ```

- Its files are in `~/.var/app/io.github.Watch_Fortress_Jericho_Deathguard.OmegaLoader/data/omega-linux` (see *Where things
  go*), separate from a non-Flatpak install.
- Check what it found with `flatpak run io.github.Watch_Fortress_Jericho_Deathguard.OmegaLoader doctor`.

Build it yourself (needs `org.flatpak.Builder` and `org.freedesktop.Sdk//26.08` from Flathub):

```bash
cd flatpak && flatpak run org.flatpak.Builder --user --force-clean --repo=repo build io.github.Watch_Fortress_Jericho_Deathguard.OmegaLoader.yml
```

```bash
flatpak build-bundle --runtime-repo=https://dl.flathub.org/repo/flathub.flatpakrepo repo OmegaLoader.flatpak io.github.Watch_Fortress_Jericho_Deathguard.OmegaLoader
```

### RPM (Fedora)

1. Install the package. dnf pulls in `uv`, Fedora's `python3.14` and the desktop helpers, plus (as recommended packages) what
   the GTK window needs:

   ```bash
   sudo dnf install ~/Downloads/omega-linux-0.3.0-1.fc45.noarch.rpm
   ```

2. Open **Omega Loader** from your applications menu. The first start sets up the loader's Python packages for your user
   (a minute or two, with no window until it's done), then asks for your `Omega_Loader.exe`. `omega-linux doctor` and
   `omega-linux install <exe>` work from a terminal.

Build it yourself: `packaging/rpm/build-rpm.sh` (needs `rpm-build`); the package lands in `packaging/rpm/out/noarch/`.

### From source

**Fedora:**

```bash
sudo dnf install uv python3.14 python3.14-devel gcc pkgconf-pkg-config glib2-devel gobject-introspection-devel cairo-devel cairo-gobject-devel webkit2gtk4.1 libnotify wl-clipboard xdg-utils
```

`python3.14` is needed because Fedora's `uv` doesn't download Python versions by itself, and Fedora's own Python is newer than
the 3.14 the loader was built with. `python3.14-devel` lets the GTK window bindings build; without it the loader falls back to a
Qt window.

**Other distributions** (not tested yet; reports welcome). Install the desktop helpers:

| Distribution | Command |
| --- | --- |
| Ubuntu / Debian | `sudo apt install libnotify-bin wl-clipboard xclip xdg-utils` |
| Arch | `sudo pacman -S uv libnotify wl-clipboard xclip xdg-utils` |
| openSUSE | `sudo zypper install libnotify-tools wl-clipboard xclip xdg-utils` |

and `uv`, from your distribution if it has it, or with the installer at <https://docs.astral.sh/uv/>. Outside Fedora, `uv`
downloads Python 3.14 by itself. Without the GTK build packages the loader uses a Qt window, which needs nothing more.

**Then, on any distribution:**

1. Get this repository and unpack your copy of the loader:

   ```bash
   git clone https://github.com/Watch-Fortress-Jericho-Deathguard/linux-omega-launcher.git ~/omega-linux
   ```

   ```bash
   ~/omega-linux/bin/omega-linux install ~/Downloads/Omega_Loader.exe
   ```

   Use `"Omega Loader.exe"` (in quotes) if that's the file's name. The first run sets up Python 3.14 in
   `~/.local/share/omega-linux/venv`. Do this again whenever a new `Omega_Loader.exe` comes out.

2. Check everything was found, then add it to your applications menu:

   ```bash
   ~/omega-linux/bin/omega-linux doctor
   ```

   ```bash
   ~/omega-linux/bin/omega-linux desktop
   ```

3. Open **Omega Loader** from the menu, or run `~/omega-linux/bin/omega-linux`.

## Where things go

Everything is under `~/.local/share/omega-linux` (`$XDG_DATA_HOME/omega-linux`, or `$OMEGA_LINUX_HOME`). In the Flatpak
that is `~/.var/app/io.github.Watch_Fortress_Jericho_Deathguard.OmegaLoader/data/omega-linux`.

- `bundles/<version>/`: the unpacked loader; `bundles/current` is the one in use.
- `LocalAppData/Jacks Kill Team Omega Mod Loader/`: the loader's settings, `loader.log`, the save vault and the Discord link.
  It is outside the Proton prefix on purpose, so deleting the prefix in Steam can't take your save backups with it.
- `LocalAppData/Saber`: a link to the game's own save folder inside its Proton prefix
  (`steamapps/compatdata/2183900/pfx/drive_c/users/steamuser/AppData/Local/Saber`).

## Settings

- `OMEGA_STEAM_ROOT=/path/to/Steam`: use this Steam folder instead of searching.
- `OMEGA_GUI=qt`: use Qt for the window instead of GTK (the installer switches to Qt by itself if GTK's bindings won't build).
- `OMEGA_PROTON=/path/to/Proton`: run Omega Voice with this Proton instead of the one Steam uses for the game.
- `OMEGA_VOICE_DEBUG=1`: write every message between the loader and Omega Voice to `voice-debug.log` (sign-in values hidden).
- `JERICHO_DEBUG=1`: the loader's own switch for web developer tools in its window.

## How it works

`omega_linux/extract.py` reads the PyInstaller archive inside the `.exe` and keeps the `jericho` package (the loader's
compiled `.pyc` files), `ui/` and the helpers. Python's library, pywebview and pythonnet from the Windows bundle are left behind.

`omega_linux/runner.py` sets `%LOCALAPPDATA%` and `%APPDATA%` to the folders above, links the saves, and imports the loader.
`omega_linux/patches.py` then replaces each Windows call with its Linux equivalent (the list is at the top of that file):
the registry's Steam folder, `steam.exe`, `tasklist`, window handles, the clipboard, tray balloons, `os.startfile`, the
single-instance mutex and the WebView2 window. The loader's page checks for WebView2 before it connects, so the runner serves a
copy of the page with one line in front of `bridge.js` that declares that object. The author's files are left as they are.

**Proximity Chat.** The loader runs `OmegaVoice.exe` and talks to it over a Windows named pipe, one JSON line per request. A
native Linux program can't open a pipe inside Wine, so `omega_linux/voice.py` starts a small Windows go-between,
`omega_linux/win/omega-voice-pipe.exe` (source beside it; `build.sh` rebuilds it with Zig's C compiler, so no Windows toolchain
is needed), with the same Proton Steam uses for Space Marine 2, in the game's own prefix. That way Omega Voice sees the game's
process and its `LOCALAPPDATA\Saber`, as on Windows. The go-between starts Omega Voice, opens its pipe and passes the lines
to and from the loader over a local socket. Omega Voice's own files (settings, Steam Audio, radio sounds) end up in the
prefix's `AppData/Local/OmegaVoice`. Two Linux-side adjustments: when no microphone was chosen, or a "Monitor of ..." output
was (Wine lists those as microphones), it picks PipeWire's default mic; and small-capital letters in your name (ᴠᴏɪᴅ) are
sent as ordinary capitals, because with them the voice server refuses the sign-in.

## Troubleshooting

- **Blank window:** the runner already sets `WEBKIT_DISABLE_DMABUF_RENDERER=1`. If it still happens, try `OMEGA_GUI=qt`.
- **"Game not found":** run `omega-linux doctor`. If Steam lives somewhere unusual, set `OMEGA_STEAM_ROOT`.
- **No saves found:** start the game once from Steam and reach the Battle Barge, then reopen the loader.
- **Logs:** `LocalAppData/Jacks Kill Team Omega Mod Loader/loader.log` under the folder in *Where things go*, plus the terminal output.
- **Steam asks about custom arguments (Flatpak):** expected; see the Flatpak section. Click **Continue**.
- **Flatpak: "Game not found":** your Steam library is somewhere the Flatpak can't see; add it with `flatpak override` (Flatpak section).
- **Proximity Chat: nobody hears you, the mic meter stays still:** under *Sound and microphone*, pick your headset's
  microphone, not an entry called "Monitor of ...".
- **Proximity Chat stays at "Connecting to the voice server":** run with `OMEGA_VOICE_DEBUG=1` and look at `voice-debug.log`
  under the folder in *Where things go*. `"error":"bad_frame"` there means the voice server refused the sign-in.
- **Proximity Chat in the Flatpak:** not there yet (it needs Proton, outside the sandbox). Use the RPM or the source install.

## Roadmap

1. Squad Link and live paint on the game's side, the way Proximity Chat already runs: inside the game's Proton prefix (same
   wineserver as the game, so their key presses and clipboard reach it), with a small bridge back to the native loader.
2. Proximity Chat in the Flatpak (running Proton from the sandbox through `flatpak-spawn --host`).
3. With the author's source, replace the `.pyc` loading with a proper Linux build of the loader.

## Development

```bash
uv run --python 3.14 --with pytest pytest -q tests
```
