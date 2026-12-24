"""Finding Steam, Space Marine 2 and its Proton prefix on Linux.

Covers the usual Fedora installs: the RPM Fusion / Valve `steam` package (~/.local/share/Steam, reached through ~/.steam/steam)
and the Flathub Steam (~/.var/app/com.valvesoftware.Steam/...). Every library folder listed in libraryfolders.vdf is searched,
so a game on a second drive is found too. OMEGA_STEAM_ROOT overrides the search.
"""
from __future__ import annotations

import os
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

APP_ID = "2183900"                       # Warhammer 40,000: Space Marine 2 (the loader's STEAM_APP_ID)
GAME_FOLDER = "Space Marine 2"
GAME_EXE_RELATIVE = ("client_pc", "root", "bin", "pc", "Warhammer 40000 Space Marine 2 - Retail.exe")
FLATPAK_ID = "com.valvesoftware.Steam"


def _home() -> Path:
    return Path(os.environ.get("HOME") or Path.home())


def steam_root_candidates() -> list[tuple[Path, str]]:
    """(folder, kind) in the order they are tried. kind is 'native' or 'flatpak'."""
    home = _home()
    out: list[tuple[Path, str]] = []
    env = os.environ.get("OMEGA_STEAM_ROOT")
    if env:
        out.append((Path(env).expanduser(), "flatpak" if FLATPAK_ID in env else "native"))
    out += [
        (home / ".steam" / "steam", "native"),
        (home / ".steam" / "root", "native"),
        (home / ".local" / "share" / "Steam", "native"),
        (home / ".var" / "app" / FLATPAK_ID / ".local" / "share" / "Steam", "flatpak"),
        (home / ".var" / "app" / FLATPAK_ID / "data" / "Steam", "flatpak"),
    ]
    return out


def find_steam_roots() -> list[tuple[Path, str]]:
    seen: set[Path] = set()
    roots = []
    for folder, kind in steam_root_candidates():
        try:
            real = folder.resolve()
        except OSError:
            continue
        if real in seen or not (real / "steamapps").is_dir():
            continue
        seen.add(real)
        roots.append((real, kind))
    return roots


_VDF_PAIR = re.compile(r'"((?:[^"\\]|\\.)*)"\s+"((?:[^"\\]|\\.)*)"')


def _vdf_unescape(text: str) -> str:
    return text.replace("\\\\", "\\").replace('\\"', '"')


def library_folders(steam_root: Path) -> list[Path]:
    """Every Steam library: the root itself and each "path" in steamapps/libraryfolders.vdf."""
    libs = [steam_root]
    vdf = steam_root / "steamapps" / "libraryfolders.vdf"
    try:
        text = vdf.read_text(encoding="utf-8", errors="replace")
    except OSError:
        text = ""
    for key, value in _VDF_PAIR.findall(text):
        if key.lower() == "path":
            libs.append(Path(_vdf_unescape(value)))
    seen, out = set(), []
    for lib in libs:
        try:
            real = lib.resolve()
        except OSError:
            continue
        if real not in seen and (real / "steamapps").is_dir():
            seen.add(real)
            out.append(real)
    return out


def read_acf(path: Path) -> dict[str, str]:
    """The flat key/value pairs of an appmanifest (enough for installdir, name, buildid)."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {}
    return {k.lower(): _vdf_unescape(v) for k, v in _VDF_PAIR.findall(text)}


@dataclass
class GameInstall:
    steam_root: Path
    steam_kind: str                       # 'native' or 'flatpak'
    library: Path
    game_root: Path
    manifest: dict = field(default_factory=dict)

    @property
    def game_exe(self) -> Path:
        return self.game_root.joinpath(*GAME_EXE_RELATIVE)

    @property
    def mods_dir(self) -> Path:
        return self.game_root / "client_pc" / "root" / "mods"

    @property
    def compatdata(self) -> Path:
        return self.library / "steamapps" / "compatdata" / APP_ID

    @property
    def prefix(self) -> Path:
        return self.compatdata / "pfx"

    @property
    def prefix_local_appdata(self) -> Path:
        return self.prefix / "drive_c" / "users" / "steamuser" / "AppData" / "Local"

    @property
    def saber_dir(self) -> Path:
        """Where the game keeps its saves inside the prefix (LOCALAPPDATA\\Saber on Windows)."""
        return self.prefix_local_appdata / "Saber"

    @property
    def proton_version(self) -> str | None:
        """The Proton build that last ran the game, from the prefix's own records."""
        for name in ("version", "config_info"):
            try:
                first = (self.compatdata / name).read_text(errors="replace").splitlines()[0].strip()
            except (OSError, IndexError):
                continue
            if first:
                return first
        return None


def _compat_mapping(steam_root: Path, app_id: str) -> str | None:
    """The compatibility tool Steam is set to use for app_id (Properties → Compatibility), else Steam's default ("0")."""
    try:
        text = (steam_root / "config" / "config.vdf").read_text(errors="replace")
    except OSError:
        return None
    start = text.find('"CompatToolMapping"')
    if start < 0:
        return None
    block = text[start:]
    found = {}
    for app, name in re.findall(r'"(\d+)"\s*\{\s*"name"\s*"([^"]*)"', block):
        found.setdefault(app, name)
    return found.get(app_id) or found.get("0") or None


def _custom_tools(steam_root: Path) -> dict[str, Path]:
    """Compatibility tools installed by hand (GE-Proton, CachyOS ...): internal name -> folder."""
    tools = {}
    for base in (steam_root / "compatibilitytools.d", Path("/usr/share/steam/compatibilitytools.d")):
        for vdf in sorted(base.glob("*/compatibilitytool.vdf")):
            try:
                text = vdf.read_text(errors="replace")
            except OSError:
                continue
            m = re.search(r'"compat_tools"\s*\{\s*"([^"]+)"', text)
            path = re.search(r'"install_path"\s*"([^"]*)"', text)
            folder = vdf.parent / (path.group(1) if path else ".")
            if m:
                tools.setdefault(m.group(1), folder.resolve())
    return tools


def _official_proton(steam_root: Path, name: str | None) -> Path | None:
    """Valve's Proton builds live in a library's steamapps/common. Steam calls them proton_experimental, proton_hotfix,
    proton_9 ... (or nothing, when the game simply uses Steam's default)."""
    folders = [d for lib in library_folders(steam_root) for d in (lib / "steamapps" / "common").glob("Proton*")
               if (d / "proton").is_file()]
    if name == "proton_experimental":
        want = [d for d in folders if "Experimental" in d.name]
    elif name == "proton_hotfix":
        want = [d for d in folders if "Hotfix" in d.name]
    elif name and re.fullmatch(r"proton_(\d+)", name):
        major = name.split("_")[1]
        want = [d for d in folders if re.match(rf"Proton {major}\b", d.name)]
    else:
        want = [d for d in folders if re.match(r"Proton \d", d.name)]
        want.sort(key=lambda d: [int(x) for x in re.findall(r"\d+", d.name)[:2]])
        want = want[-1:] or [d for d in folders if "Experimental" in d.name]
    return want[0] if want else None


def find_proton(game: "GameInstall") -> Path | None:
    """The `proton` script of the build Steam uses for the game, so a helper run with it shares the game's Wine.
    $OMEGA_PROTON (a Proton folder or its `proton` script) overrides."""
    if os.environ.get("OMEGA_PROTON"):
        p = Path(os.environ["OMEGA_PROTON"]).expanduser()
        p = p / "proton" if p.is_dir() else p
        return p if p.is_file() else None
    name = _compat_mapping(game.steam_root, APP_ID)
    if name and name in (tools := _custom_tools(game.steam_root)):
        p = tools[name] / "proton"
        return p if p.is_file() else None
    folder = _official_proton(game.steam_root, name)
    return folder / "proton" if folder else None


def find_game() -> GameInstall | None:
    for root, kind in find_steam_roots():
        for lib in library_folders(root):
            acf = lib / "steamapps" / f"appmanifest_{APP_ID}.acf"
            if not acf.is_file():
                continue
            manifest = read_acf(acf)
            folder = lib / "steamapps" / "common" / (manifest.get("installdir") or GAME_FOLDER)
            if folder.is_dir():
                return GameInstall(root, kind, lib, folder, manifest)
    return None


def steam_command(kind: str | None = None) -> list[str] | None:
    """How to talk to the running Steam client: the `steam` command, else the Flatpak."""
    if kind != "flatpak":
        exe = shutil.which("steam")
        if exe:
            return [exe]
    if shutil.which("flatpak") and (kind == "flatpak" or _flatpak_installed()):
        return ["flatpak", "run", FLATPAK_ID]
    if kind == "flatpak":
        exe = shutil.which("steam")
        if exe:
            return [exe]
    return None


def in_flatpak() -> bool:
    """True when omega-linux itself runs inside a Flatpak sandbox (it can't see the host's processes or run its programs)."""
    return Path("/.flatpak-info").is_file()


_STATE_LINE = re.compile(r"AppID (\d+) state changed : (.*)")


def steam_says_running(steam_root: Path | None, app_id: str = APP_ID) -> bool | None:
    """Whether Steam's own log says the game is running: the last "AppID <id> state changed" line in logs/content_log.txt
    holds "App Running" from launch until the game exits. None when the log can't be read.

    Used inside the Flatpak, where /proc only shows the sandbox's own processes."""
    if steam_root is None:
        return None
    path = Path(steam_root) / "logs" / "content_log.txt"
    try:
        with open(path, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            fh.seek(max(0, size - 512 * 1024))
            text = fh.read().decode("utf-8", "replace")
    except OSError:
        return None
    state = None
    for line in text.splitlines():
        m = _STATE_LINE.search(line)
        if m and m.group(1) == app_id:
            state = m.group(2)
    if state is None:
        return False
    return "App Running" in state


def steam_url(app_id: str, args: list[str]) -> str:
    """steam://run/<id>//<args>/ : Steam's link for starting a game with launch options."""
    from urllib.parse import quote
    if not args:
        return f"steam://rungameid/{app_id}"
    return f"steam://run/{app_id}//{quote(' '.join(args), safe='')}/"


def _flatpak_installed() -> bool:
    home = _home()
    return any(p.exists() for p in (
        home / ".local" / "share" / "flatpak" / "app" / FLATPAK_ID,
        Path("/var/lib/flatpak/app") / FLATPAK_ID,
    ))
