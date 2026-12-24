"""Start the author's Omega Loader on Linux: its own compiled code, unchanged, with patches.py for the Windows calls.

Folders (all under ~/.local/share/omega-linux, or $OMEGA_LINUX_HOME):
  bundles/<version>/   the unpacked loader (jericho/*.pyc, ui/, voice/ ...), one per loader version; `current` points at the one in use
  app/                 what the loader calls its own folder (APP_DIR): its config file and disabled_mods. Kept across versions.
  LocalAppData/        %LOCALAPPDATA% for the loader: its settings, save vault and logs ("Jacks Kill Team Omega Mod Loader").
                       LocalAppData/Saber links to the game's save folder inside its Proton prefix, so the loader finds and
                       backs up your Space Marine 2 saves exactly as it does on Windows.
  RoamingAppData/      %APPDATA% for the loader
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from . import steam as steamfind


def home() -> Path:
    """$OMEGA_LINUX_HOME, else $XDG_DATA_HOME/omega-linux (~/.local/share/omega-linux; inside the Flatpak that is
    ~/.var/app/<app id>/data/omega-linux)."""
    if os.environ.get("OMEGA_LINUX_HOME"):
        return Path(os.environ["OMEGA_LINUX_HOME"])
    data = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(data) / "omega-linux"


def bundle_dir() -> Path | None:
    cur = home() / "bundles" / "current"
    return cur.resolve() if cur.exists() else None


def bundle_info(folder: Path | None = None) -> dict:
    folder = folder or bundle_dir()
    try:
        return json.loads((folder / "BUNDLE_INFO.json").read_text())
    except (OSError, ValueError, TypeError):
        return {}


def link_saves(local_appdata: Path, game: steamfind.GameInstall | None) -> str:
    """LocalAppData/Saber -> the prefix's Saber folder. Returns what happened, for the log and `doctor`."""
    link = local_appdata / "Saber"
    if game is None:
        return "Space Marine 2 wasn't found in Steam, so its saves can't be linked."
    target = game.saber_dir
    if not target.is_dir():
        return (f"No saves yet in the game's Proton prefix ({target}). Start Space Marine 2 once from Steam, "
                "then open the loader again.")
    if link.is_symlink():
        if link.resolve() == target.resolve():
            return f"Saves: {target}"
        link.unlink()
    elif link.exists():
        return f"{link} is a real folder, so it was left alone. Move it aside to use the game's saves in {target}."
    link.symlink_to(target, target_is_directory=True)
    return f"Saves: {target}"


def prepare_environment() -> tuple[Path, list[str]]:
    """Set the environment the loader expects. Returns (bundle folder, notes)."""
    bundle = bundle_dir()
    if bundle is None or not (bundle / "jericho" / "host.pyc").is_file():
        raise SystemExit("The Omega Loader isn't installed yet. Run: omega-linux install /path/to/Omega_Loader.exe")
    want = bundle_info(bundle).get("python")
    have = f"{sys.version_info.major}.{sys.version_info.minor}"
    if want and want != have:
        raise SystemExit(f"This loader was built with Python {want}, but this is Python {have}. "
                         f"Run omega-linux install again so it sets up Python {want}.")

    h = home()
    app_dir, local, roaming = h / "app", h / "LocalAppData", h / "RoamingAppData"
    for d in (app_dir, local, roaming):
        d.mkdir(parents=True, exist_ok=True)
    notes = [link_saves(local, steamfind.find_game())]

    os.environ["LOCALAPPDATA"] = str(local)
    os.environ["APPDATA"] = str(roaming)
    os.environ.setdefault("USERPROFILE", str(Path.home()))
    # Squad Link is a Windows PowerShell script (Windows' screen reader and key presses). The loader has its own off switch.
    os.environ["SQUAD_LINK_DISABLED"] = "1"
    # WebKitGTK's DMA-BUF renderer draws a blank window on some NVIDIA setups; the loader's page doesn't need it.
    os.environ.setdefault("WEBKIT_DISABLE_DMABUF_RENDERER", "1")

    # The loader finds its folder from sys.argv[0] (APP_DIR) and its web page from sys._MEIPASS, as in the Windows .exe.
    sys.argv[0] = str(app_dir / "Omega Loader")
    sys._MEIPASS = str(bundle)
    sys.path.insert(0, str(bundle))

    # Windows-only modules the loader imports at the top of its files.
    from .compat import winreg, winsound
    sys.modules.setdefault("winreg", winreg)
    sys.modules.setdefault("winsound", winsound)

    return bundle, notes


BRIDGE_SHIM = (
    "// omega-linux: the page looks for WebView2's object to know it is inside the loader's window. On Linux the window is\n"
    "// pywebview on WebKitGTK (or Qt), which has no such object, so it is declared here. Nothing else on the page changes.\n"
    "window.chrome = window.chrome || {}; window.chrome.webview = window.chrome.webview || { linux: true };\n"
)


def linux_ui(bundle: Path) -> Path:
    """A copy of the loader's ui folder with BRIDGE_SHIM in front of bridge.js. Made again whenever the bundle's copy changes."""
    import shutil
    src, dst = bundle / "ui", bundle / "ui-linux"
    stamp = dst / ".made-from"
    sig = str((src / "bridge.js").stat().st_mtime_ns)
    if stamp.is_file() and stamp.read_text() == sig:
        return dst
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)
    bridge = dst / "bridge.js"
    bridge.write_text(BRIDGE_SHIM + bridge.read_text(encoding="utf-8"), encoding="utf-8")
    stamp.write_text(sig)
    return dst


def run() -> None:
    bundle, notes = prepare_environment()
    from . import patches
    for n in notes:
        patches.log(n)
    import jericho.host as host        # the author's code, compiled
    patches.apply(bundle)
    ui = linux_ui(bundle)
    host.ui_folder = lambda: ui
    patches.log(f"Omega Loader {bundle_info(bundle).get('loader_version', '?')} starting (window: "
                f"{os.environ.get('OMEGA_GUI', 'gtk')}).")
    host.run()
