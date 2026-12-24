"""The Linux side of the Windows calls the loader makes. Applied after the loader's modules are imported, before its window opens.

Each patch replaces one function with what it means on Linux. The loader's own logic (mods, saves, Omega downloads and patches,
the Omega / Vanilla switch, the Discord link, missions) runs unchanged.

  Windows                                   Linux
  registry: Steam's folder                  the Steam folder found by steam.py (native or Flatpak)
  Steam libraries / game folder search      libraryfolders.vdf of the Linux Steam, appmanifest_2183900.acf
  steam.exe -applaunch                      `steam -applaunch` (or the Flatpak), else steam:// through xdg-open
  tasklist (is the game running?)           a look through /proc for the game's .exe under Proton
  game window / foreground checks           the process check; the window is never treated as covered
  clipboard (user32)                        wl-copy, xclip or xsel
  tray balloon (.NET NotifyIcon)            notify-send
  os.startfile                              xdg-open
  one loader at a time (named mutex)        a lock file
  WebView2 window                           pywebview on GTK (WebKitGTK), or Qt with OMEGA_GUI=qt
  OmegaVoice.exe and its named pipe         OmegaVoice.exe under the game's Proton, through win/omega-voice-pipe.exe (voice.py)

Not on Linux yet (they need the game's Windows side, see README): Squad Link and live paint. They are switched off with a clear
message instead of failing.
"""
from __future__ import annotations

import fcntl
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import steam as steamfind

GAME_EXE_NAME = steamfind.GAME_EXE_RELATIVE[-1]

_game = None            # steamfind.GameInstall or None
_lock_handle = None


def log(text: str) -> None:
    print(f"[omega-linux] {text}", file=sys.stderr, flush=True)


# --- desktop helpers -------------------------------------------------------------------------------------------------------

def _run_quiet(cmd: list[str], data: bytes | None = None) -> bool:
    try:
        subprocess.run(cmd, input=data, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5, check=True,
                       start_new_session=True)
        return True
    except (OSError, subprocess.SubprocessError):
        return False


def set_clipboard(text) -> bool:
    data = str(text or "").encode("utf-8")
    tries = []
    if os.environ.get("WAYLAND_DISPLAY"):
        tries.append(["wl-copy"])
    tries += [["xclip", "-selection", "clipboard"], ["xsel", "--clipboard", "--input"]]
    for cmd in tries:
        if shutil.which(cmd[0]) and _run_quiet(cmd, data):
            return True
    log("No clipboard tool found: install wl-clipboard (Wayland) or xclip (X11).")
    return False


def open_path(path, operation=None) -> None:
    opener = shutil.which("xdg-open") or shutil.which("gio")
    if not opener:
        raise OSError("xdg-open is missing")
    cmd = [opener, "open", str(path)] if opener.endswith("gio") else [opener, str(path)]
    subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def notify(title: str, text: str) -> None:
    if shutil.which("notify-send"):
        _run_quiet(["notify-send", "--app-name=Omega Loader", str(title), str(text)])


# --- the game's process under Proton ---------------------------------------------------------------------------------------

def game_pids(exe_name: str | None = None) -> list[int]:
    """Processes whose command line names the game's .exe (Proton runs it through wine, so the name is in the arguments)."""
    needle = (exe_name or GAME_EXE_NAME).casefold()
    me = os.getpid()
    found = []
    for entry in os.scandir("/proc"):
        if not entry.name.isdigit() or int(entry.name) == me:
            continue
        try:
            with open(f"/proc/{entry.name}/cmdline", "rb") as fh:
                cmd = fh.read().replace(b"\0", b" ").decode("utf-8", "replace").casefold()
        except OSError:
            continue
        # A Windows path (Z:\...\name.exe) or a Linux one: the file name is what counts.
        if needle in cmd.replace("\\", "/"):
            found.append(int(entry.name))
    return found


def game_running(exe_name: str | None = None) -> bool:
    if steamfind.in_flatpak():
        # The sandbox's /proc holds only its own processes: ask Steam's log instead.
        return bool(steamfind.steam_says_running(_game.steam_root if _game else None))
    return bool(game_pids(exe_name))


# --- the patches -----------------------------------------------------------------------------------------------------------

def steam_wrapper(cmd: list[str]) -> str:
    """A script that runs cmd with its arguments (for `flatpak run com.valvesoftware.Steam`)."""
    import shlex
    from .runner import home
    path = home() / "bin" / "steam"
    body = "#!/bin/sh\nexec %s \"$@\"\n" % " ".join(shlex.quote(c) for c in cmd)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.is_file() or path.read_text() != body:
        path.write_text(body)
        path.chmod(0o755)
    return str(path)


def steam_url_wrapper() -> str:
    """Inside the Flatpak the host's `steam` can't be run, so Launch opens a steam:// link through the desktop portal. This
    script takes the loader's `-applaunch <id> <args...>` and turns them into that link, so the loader's own launch logic
    (which keeps the first three parts for a Vanilla launch) runs unchanged."""
    from .runner import home
    path = home() / "bin" / "steam-url"
    body = (f"#!{sys.executable}\n"
            "import subprocess, sys\n"
            "sys.path.insert(0, %r)\n"
            "from omega_linux.steam import steam_url\n"
            "a = sys.argv[1:]\n"
            "if a[:1] == ['-applaunch']:\n"
            "    a = a[1:]\n"
            "url = steam_url(a[0], a[1:])\n"
            "sys.exit(subprocess.call(['xdg-open', url]))\n") % str(Path(__file__).resolve().parent.parent)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.is_file() or path.read_text() != body:
        path.write_text(body)
        path.chmod(0o755)
    return str(path)


def _steam_root():
    return str(_game.steam_root) if _game else None


def apply(jericho_pkg_dir: Path) -> None:
    """Patch the imported loader modules. jericho_pkg_dir is the unpacked bundle (holding jericho/ and ui/)."""
    global _game
    _game = steamfind.find_game()

    from .compat import winreg as fake_winreg
    roots = steamfind.find_steam_roots()
    fake_winreg.steam_path = str(_game.steam_root if _game else (roots[0][0] if roots else "")) or None

    import jericho.legacy_logic as legacy
    import jericho.logic as logic
    import jericho.host as host
    import jericho.voice_bridge as voice_bridge
    import jericho.jericho_live_paint as live_paint
    import webview

    # Steam and the game's folder.
    legacy._steam_install_path = lambda: fake_winreg.steam_path

    def _steam_library_paths():
        out = []
        for root, _kind in steamfind.find_steam_roots():
            out += [str(lib / "steamapps") for lib in steamfind.library_folders(root)]
        return out
    legacy._steam_library_paths = _steam_library_paths

    def auto_detect_game_root():
        game = steamfind.find_game()
        return str(game.game_root) if game else None
    legacy.auto_detect_game_root = auto_detect_game_root

    kind = _game.steam_kind if _game else None

    def steam_launch_cmd(game_exe, steam_dir=None):
        if os.environ.get("JERICHO_NO_STEAM_LAUNCH") == "1":
            return None
        if steamfind.in_flatpak():
            return [steam_url_wrapper(), "-applaunch", logic.STEAM_APP_ID] + list(logic.FAST_WRITE_ARGS)
        cmd = steamfind.steam_command(kind)
        if cmd:
            # The loader keeps the first three parts for a Vanilla launch (steam, -applaunch, the app id), so Steam must be one
            # program: the Flatpak goes through a one-line wrapper.
            exe = steam_wrapper(cmd) if len(cmd) > 1 else (shutil.which(cmd[0]) or cmd[0])
            return [exe, "-applaunch", logic.STEAM_APP_ID] + list(logic.FAST_WRITE_ARGS)
        opener = shutil.which("xdg-open")
        if opener:
            # Steam's URL takes no launch arguments here; the save-write speed-up is skipped, the game is the same.
            return [opener, "steam://rungameid/%s" % logic.STEAM_APP_ID]
        return None
    logic.steam_launch_cmd = steam_launch_cmd

    # The loader starts Steam with subprocess.Popen. On Linux, if Steam wasn't running, that process becomes Steam itself:
    # give it its own session so closing the loader (or its terminal) never takes Steam down with it.
    class _Subprocess:
        def __getattr__(self, name):
            return getattr(subprocess, name)

        @staticmethod
        def Popen(args, *a, **kw):
            kw.setdefault("start_new_session", True)
            kw.pop("creationflags", None)
            if kw.get("cwd") == "":
                kw["cwd"] = None
            return subprocess.Popen(args, *a, **kw)
    logic.subprocess = _Subprocess()

    # Is the game running?
    def _external_game_is_running(self):
        exe = (getattr(self, "cfg", {}) or {}).get("game_exe") or GAME_EXE_NAME
        return game_running(os.path.basename(str(exe).replace("\\", "/")))
    legacy.LegacyLogic._external_game_is_running = _external_game_is_running
    logic.LoaderLogic._external_game_is_running = _external_game_is_running

    # Clipboard, folders, notifications.
    logic.set_clipboard = set_clipboard
    host.set_clipboard = set_clipboard
    os.startfile = open_path

    def _balloon(self, title, text):
        try:
            notify(title, text)
        except Exception:
            pass
    host.Host._balloon = _balloon

    # Window handles: none on Linux. The game's window is looked for as its process; this window is never "covered", so the
    # page always draws (on Windows it pauses while the game covers it).
    host.Host._own_hwnd = lambda self: None
    host.Host._title = staticmethod(lambda handle: "")

    def _game_window(self):
        return 1 if game_running() else None
    host.Host._game_window = _game_window
    host.Host.quiet_now = lambda self: False
    host.Host.covered_now = lambda self: False

    # One loader at a time.
    def _one_loader():
        global _lock_handle
        path = os.path.join(legacy._PERSISTENT_STATE_DIR, "loader.lock")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        fh = open(path, "w")
        deadline = time.monotonic() + float(getattr(host, "INSTANCE_WAIT_S", 10) or 10)
        while True:
            try:
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                _lock_handle = fh
                return fh
            except OSError:
                if time.monotonic() > deadline:
                    msg = "The Omega Loader is already open. Close that one first, or carry on in it."
                    notify(host.WINDOW_TITLE, msg)
                    log(msg)
                    os._exit(0)
                time.sleep(0.5)
    host._one_loader = _one_loader

    # The window: GTK (or Qt) in place of WebView2.
    real_start = webview.start
    gui = os.environ.get("OMEGA_GUI", "gtk")

    def start(*a, **kw):
        if kw.get("gui") in ("edgechromium", "mshtml", "winforms", "cef"):
            kw["gui"] = gui
        return real_start(*a, **kw)
    webview.start = start

    # Omega Voice: OmegaVoice.exe talks to the loader over a Windows named pipe. Here it runs under the game's Proton, and
    # voice.connect hands the loader's VoiceBridge a socket to a small go-between beside it that opens that pipe.
    from . import voice
    off = voice.unavailable_reason(_game)
    if off:
        def voice_start(self):
            self._status = off
            self._running = False
            try:
                self.logic.host.mark_dirty()
            except Exception:
                pass
        voice_bridge.VoiceBridge.start = voice_start
    else:
        def voice_connect(self, exe):
            self._process, self._pipe = voice.connect(exe, _game, log=log)
        voice_bridge.VoiceBridge._connect = voice_connect

    # Live paint drives the game window with Windows key presses and the Windows clipboard from inside this process. Not on
    # Linux yet: Launch goes ahead without it (as it does on Windows when 0_LP_LIVE.pak is switched off).
    live_paint.before_launch = lambda game_root: None
    live_paint.game_launched = lambda game_root: live_paint._note("Live paint isn't on Linux yet; the game started without it.")
    live_paint.relay_player_id = lambda: None
