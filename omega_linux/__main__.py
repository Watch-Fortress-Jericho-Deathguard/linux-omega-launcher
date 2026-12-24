"""omega-linux: run the Kill Team Omega mod loader (Omega Loader) on Linux.

  omega-linux install PATH/TO/Omega_Loader.exe   unpack your copy of the loader (run again for each new loader version)
  omega-linux                                    open the loader (same as `omega-linux run`)
  omega-linux doctor                             what was found: Steam, Space Marine 2, its Proton prefix and saves, Discord
  omega-linux desktop                            add "Omega Loader" to your applications menu
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path

from . import steam as steamfind
from .runner import bundle_dir, bundle_info, home


def cmd_install(args) -> int:
    from .extract import BundleError, extract
    exe = Path(args.exe).expanduser()
    if not exe.is_file():
        print(f"No such file: {exe}", file=sys.stderr)
        return 1
    staging = home() / "bundles" / ".unpacking"
    if staging.exists():
        shutil.rmtree(staging)
    try:
        info = extract(exe, staging)
    except BundleError as e:
        print(f"Couldn't unpack {exe.name}: {e}", file=sys.stderr)
        shutil.rmtree(staging, ignore_errors=True)
        return 1
    version = info.get("loader_version") or "unknown"
    final = home() / "bundles" / version
    if final.exists():
        shutil.rmtree(final)
    staging.rename(final)
    current = home() / "bundles" / "current"
    if current.is_symlink() or current.exists():
        current.unlink()
    current.symlink_to(version)
    print(f"Omega Loader {version} unpacked to {final} (built with Python {info.get('python')}).")
    have = f"{sys.version_info.major}.{sys.version_info.minor}"
    if info.get("python") and info["python"] != have:
        print(f"Note: it needs Python {info['python']}; the omega-linux script sets that up on the next start.")
    return 0


def _discord_installs() -> list[str]:
    found = []
    for name in ("discord", "Discord", "discord-canary", "discord-ptb", "vesktop", "webcord"):
        p = shutil.which(name)
        if p:
            found.append(f"{name} ({p})")
    for folder in ("/usr/share/discord", "/usr/lib64/discord", "/opt/discord", "/opt/Discord",
                   str(Path.home() / ".local/share/Discord")):
        if Path(folder).is_dir():
            found.append(folder)
    for app in ("com.discordapp.Discord", "com.discordapp.DiscordCanary", "dev.vencord.Vesktop"):
        for base in (Path.home() / ".local/share/flatpak/app", Path("/var/lib/flatpak/app")):
            if (base / app).is_dir():
                found.append(f"Flatpak {app}")
    return sorted(set(found))


def cmd_doctor(args) -> int:
    ok = True

    def line(good, text):
        nonlocal ok
        ok = ok and good is not False
        mark = {True: "ok  ", False: "FIX ", None: "note"}[good]
        print(f"  [{mark}] {text}")

    print("omega-linux doctor\n")
    info = bundle_info()
    line(bool(info), f"Loader: {info.get('loader_version')} (Python {info.get('python')}) in {bundle_dir()}" if info
         else "Loader: not unpacked yet. Run: omega-linux install /path/to/Omega_Loader.exe")
    have = f"{sys.version_info.major}.{sys.version_info.minor}"
    if info.get("python"):
        line(info["python"] == have, f"Python {have} (the loader needs {info['python']})")

    roots = steamfind.find_steam_roots()
    line(bool(roots), "Steam: " + (", ".join(f"{r} ({k})" for r, k in roots) if roots else
                                    "not found in ~/.steam, ~/.local/share/Steam or the Flatpak. Set OMEGA_STEAM_ROOT."))
    cmd = steamfind.steam_command(roots[0][1] if roots else None)
    line(bool(cmd), "Steam command: " + (" ".join(cmd) if cmd else "neither `steam` nor the Flatpak found; Launch uses steam://"))
    game = steamfind.find_game()
    if not game:
        line(False, "Space Marine 2: not found in any Steam library (app 2183900). Install it in Steam first.")
    else:
        line(True, f"Space Marine 2: {game.game_root}")
        line(game.game_exe.is_file(), f"Game exe: {game.game_exe.name}")
        line(game.prefix.is_dir() or None, f"Proton prefix: {game.prefix}" if game.prefix.is_dir() else
             "Proton prefix: none yet. Start the game once from Steam (with Proton), then come back.")
        if game.proton_version:
            line(True, f"Proton: {game.proton_version}")
        line(game.saber_dir.is_dir() or None, f"Saves: {game.saber_dir}" if game.saber_dir.is_dir() else
             "Saves: none yet in the prefix. Play to the Battle Barge once so the game makes its save.")
        line(game.mods_dir.is_dir() or None, f"Mods folder: {game.mods_dir}" if game.mods_dir.is_dir() else
             "Mods folder: not there yet; the loader makes it.")

    try:
        import gi  # noqa: F401
        gi.require_version("WebKit2", "4.1")
        from gi.repository import WebKit2  # noqa: F401
        line(True, "Window: GTK + WebKitGTK 4.1")
    except Exception:
        try:
            import qtpy  # noqa: F401
            line(True, "Window: Qt (pywebview[qt])")
        except Exception:
            line(False, "Window: neither WebKitGTK (PyGObject) nor Qt is usable. Run the omega-linux script again to set it up.")

    session = "Wayland" if os.environ.get("WAYLAND_DISPLAY") else "X11" if os.environ.get("DISPLAY") else "no desktop session"
    clip = [t for t in (("wl-copy",) if session == "Wayland" else ()) + ("xclip", "xsel") if shutil.which(t)]
    line(bool(clip) or None, f"Clipboard ({session}): {', '.join(clip) if clip else 'install wl-clipboard (or xclip)'}")
    line(bool(shutil.which("notify-send")) or None, "Notifications: " + ("notify-send" if shutil.which("notify-send")
                                                                       else "install libnotify for pop-ups"))
    line(bool(shutil.which("xdg-open")), "Browser for Link Discord: " + ("xdg-open" if shutil.which("xdg-open")
                                                                         else "xdg-open missing (xdg-utils)"))
    d = _discord_installs()
    line(None, "Discord app: " + (", ".join(d) if d else "not found (not needed: Link Discord signs in through the browser)"))
    line(None, "Not on Linux yet: Omega Voice, Squad Link (F8/F9) and live paint. The loader shows them as off.")
    print("\nAll set." if ok else "\nFix the items marked FIX, then run omega-linux doctor again.")
    return 0 if ok else 1


def cmd_desktop(args) -> int:
    bundle = bundle_dir()
    if not bundle:
        print("Run omega-linux install first.", file=sys.stderr)
        return 1
    script = Path(os.environ.get("OMEGA_LINUX_SCRIPT") or shutil.which("omega-linux") or sys.argv[0]).resolve()
    icon_src = bundle / "ui" / "assets" / "omega-icon.png"
    icon = home() / "omega-icon.png"
    if icon_src.is_file():
        shutil.copyfile(icon_src, icon)
    apps = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "applications"
    apps.mkdir(parents=True, exist_ok=True)
    entry = apps / "omega-loader.desktop"
    entry.write_text(
        "[Desktop Entry]\nType=Application\nName=Omega Loader\nComment=Kill Team Omega mod loader for Space Marine 2\n"
        f"Exec=\"{script}\" run\nIcon={icon}\nTerminal=false\nCategories=Game;\nStartupWMClass=Omega Loader\n")
    print(f"Added {entry}. Look for Omega Loader in your applications.")
    return 0


def cmd_run(args) -> int:
    from .runner import run
    gui_file = home() / "gui"
    if "OMEGA_GUI" not in os.environ and gui_file.is_file():
        os.environ["OMEGA_GUI"] = gui_file.read_text().strip() or "gtk"
    run()
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="omega-linux", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd")
    i = sub.add_parser("install", help="unpack your copy of Omega_Loader.exe")
    i.add_argument("exe")
    i.set_defaults(fn=cmd_install)
    sub.add_parser("run", help="open the loader").set_defaults(fn=cmd_run)
    sub.add_parser("doctor", help="check Steam, the game, its prefix and saves").set_defaults(fn=cmd_doctor)
    sub.add_parser("desktop", help="add Omega Loader to the applications menu").set_defaults(fn=cmd_desktop)
    sub.add_parser("info", help="the unpacked loader's details, as JSON").set_defaults(
        fn=lambda a: print(json.dumps(bundle_info(), indent=2)) or 0)
    args = p.parse_args(argv)
    return (getattr(args, "fn", None) or cmd_run)(args)


if __name__ == "__main__":
    sys.exit(main())
