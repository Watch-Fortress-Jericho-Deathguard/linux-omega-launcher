"""Tests that need neither the game nor the loader: Steam discovery, the bundle reader, the process check, the page shim."""
import json
import marshal
import os
import struct
import subprocess
import sys
import time
import zlib
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from omega_linux import extract, patches, runner, steam, voice  # noqa: E402

EXE = "Warhammer 40000 Space Marine 2 - Retail.exe"


def make_steam(home: Path, flatpak=False, second_library=False) -> Path:
    root = home / (".var/app/com.valvesoftware.Steam/.local/share/Steam" if flatpak else ".local/share/Steam")
    (root / "steamapps").mkdir(parents=True)
    lib = root
    paths = [root]
    if second_library:
        lib = home / "Games" / "SteamLibrary"
        (lib / "steamapps").mkdir(parents=True)
        paths.append(lib)
    vdf = '"libraryfolders"\n{\n' + "".join(
        f' "{i}"\n {{\n  "path"\t\t"{p}"\n  "apps" {{ }}\n }}\n' for i, p in enumerate(paths)) + "}\n"
    (root / "steamapps" / "libraryfolders.vdf").write_text(vdf)
    (lib / "steamapps" / "appmanifest_2183900.acf").write_text(
        '"AppState"\n{\n\t"appid"\t\t"2183900"\n\t"installdir"\t\t"Space Marine 2"\n}\n')
    game = lib / "steamapps" / "common" / "Space Marine 2"
    (game / "client_pc" / "root" / "bin" / "pc").mkdir(parents=True)
    (game / "client_pc" / "root" / "bin" / "pc" / EXE).write_bytes(b"MZ")
    return root


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("OMEGA_STEAM_ROOT", raising=False)
    return tmp_path


def test_native_steam_game_and_prefix(home):
    root = make_steam(home)
    game = steam.find_game()
    assert game and game.steam_kind == "native"
    assert game.game_root == root / "steamapps/common/Space Marine 2"
    assert game.game_exe.is_file()
    assert game.saber_dir == root / "steamapps/compatdata/2183900/pfx/drive_c/users/steamuser/AppData/Local/Saber"


def test_game_on_second_library(home):
    make_steam(home, second_library=True)
    game = steam.find_game()
    assert game.library == (home / "Games/SteamLibrary").resolve()
    assert game.compatdata == game.library / "steamapps/compatdata/2183900"


def test_flatpak_steam(home):
    make_steam(home, flatpak=True)
    game = steam.find_game()
    assert game and game.steam_kind == "flatpak"


def test_no_steam(home):
    assert steam.find_steam_roots() == []
    assert steam.find_game() is None


def test_proton_version_from_prefix(home):
    make_steam(home)
    game = steam.find_game()
    game.compatdata.mkdir(parents=True)
    (game.compatdata / "version").write_text("GE-Proton10-25\n")
    assert game.proton_version == "GE-Proton10-25"


def test_vdf_escapes():
    assert steam._vdf_unescape(r"D:\\Games\\Steam") == r"D:\Games\Steam"


def test_save_link(home, tmp_path):
    make_steam(home)
    game = steam.find_game()
    local = tmp_path / "LocalAppData"
    local.mkdir()
    assert "Start Space Marine 2 once" in runner.link_saves(local, game)
    game.saber_dir.mkdir(parents=True)
    assert runner.link_saves(local, game).startswith("Saves:")
    assert (local / "Saber").resolve() == game.saber_dir.resolve()
    assert runner.link_saves(local, game).startswith("Saves:")        # again: unchanged


def test_real_saber_folder_is_left_alone(home, tmp_path):
    make_steam(home)
    game = steam.find_game()
    game.saber_dir.mkdir(parents=True)
    local = tmp_path / "LocalAppData"
    (local / "Saber").mkdir(parents=True)
    assert "left alone" in runner.link_saves(local, game)
    assert not (local / "Saber").is_symlink()


def test_game_process_under_proton():
    name = r"Z:\home\me\Space Marine 2\client_pc\root\bin\pc\%s" % EXE
    proc = subprocess.Popen(["bash", "-c", f'exec -a "{name}" sleep 30'])
    try:
        for _ in range(50):
            if proc.pid in patches.game_pids():
                break
            time.sleep(0.05)
        assert proc.pid in patches.game_pids()
        assert patches.game_running(EXE.lower())
    finally:
        proc.kill()
        proc.wait()
    assert proc.pid not in patches.game_pids()


def test_steam_wrapper(tmp_path, monkeypatch):
    monkeypatch.setenv("OMEGA_LINUX_HOME", str(tmp_path))
    path = patches.steam_wrapper(["flatpak", "run", "com.valvesoftware.Steam"])
    text = Path(path).read_text()
    assert text.startswith("#!/bin/sh") and 'flatpak run com.valvesoftware.Steam "$@"' in text
    assert os.access(path, os.X_OK)


# --- the bundle reader, on a small bundle built here in the PyInstaller layout --------------------------------------------

def build_bundle(path: Path, data_files: dict, modules: dict, bad_name=None):
    magic = (3000).to_bytes(2, "little") + b"\r\n"          # any pyc magic: the reader copies it, doesn't check it
    # PYZ: header, toc position, entries, marshalled toc
    body, toc = b"", {}
    for name, (src, is_pkg) in modules.items():
        blob = zlib.compress(marshal.dumps(compile(src, name, "exec")))
        toc[name] = (1 if is_pkg else 0, 12 + len(body), len(blob))
        body += blob
    pyz = b"PYZ\0" + magic + struct.pack("!i", 12 + len(body)) + body + marshal.dumps(toc)
    entries = [(n, d, "x") for n, d in data_files.items()] + [("PYZ.pyz", pyz, "z")]
    if bad_name:
        entries.append((bad_name, b"x", "x"))
    pkg, toc_bytes = b"", b""
    for name, data, kind in entries:
        comp = zlib.compress(data)
        nm = name.encode() + b"\0"
        nm += b"\0" * ((-(extract.TOC_ENTRY.size + len(nm))) % 16)
        toc_bytes += extract.TOC_ENTRY.pack(extract.TOC_ENTRY.size + len(nm), len(pkg), len(comp), len(data), 1,
                                            kind.encode()) + nm
        pkg += comp
    toc_off = len(pkg)
    pkg += toc_bytes
    total = len(pkg) + extract.COOKIE.size
    pkg += extract.COOKIE.pack(extract.COOKIE_MAGIC, total, toc_off, len(toc_bytes), 314, b"python314.dll")
    path.write_bytes(b"MZ-not-really-an-exe" + pkg)


def test_extract_bundle(tmp_path):
    exe = tmp_path / "Omega_Loader.exe"
    build_bundle(exe, {"ui/index.html": b"<html>", "jericho/SquadLink.ps1": b"#ps", "PIL/skip.pyd": b"no"},
                 {"jericho": ("", True), "jericho.host": ("def run(): pass", False),
                  "jericho.omega_config": ("VERSION = '1.2.3'", False), "json": ("x = 1", False)})
    out = tmp_path / "out"
    info = extract.extract(exe, out)
    assert info["loader_version"] == "1.2.3" and info["python"] == "3.14"
    assert (out / "ui/index.html").read_bytes() == b"<html>"
    assert (out / "jericho/__init__.pyc").is_file() and (out / "jericho/host.pyc").is_file()
    assert not (out / "json.pyc").exists() and not (out / "PIL").exists()
    code = marshal.loads((out / "jericho/host.pyc").read_bytes()[16:])
    assert "run" in code.co_names


def test_extract_refuses_paths_outside(tmp_path):
    exe = tmp_path / "Omega_Loader.exe"
    build_bundle(exe, {}, {"jericho": ("", True), "jericho.host": ("", False)}, bad_name="ui/../../evil.txt")
    with pytest.raises(extract.BundleError):
        extract.extract(exe, tmp_path / "out")
    assert not (tmp_path / "evil.txt").exists()


def test_extract_rejects_other_files(tmp_path):
    exe = tmp_path / "other.exe"
    exe.write_bytes(b"MZ" + os.urandom(2000))
    with pytest.raises(extract.BundleError):
        extract.extract(exe, tmp_path / "out")


def test_page_shim(tmp_path):
    (tmp_path / "ui").mkdir()
    (tmp_path / "ui" / "bridge.js").write_text("if (!(window.chrome && window.chrome.webview)) {}")
    ui = runner.linux_ui(tmp_path)
    text = (ui / "bridge.js").read_text()
    assert text.startswith(runner.BRIDGE_SHIM) and text.endswith("{}")
    assert (tmp_path / "ui" / "bridge.js").read_text().startswith("if")          # the original stays as it was


def test_steam_says_running_follows_the_last_state_line(tmp_path):
    logs = tmp_path / "logs"
    logs.mkdir()
    assert steam.steam_says_running(tmp_path) is None            # no log yet
    log = logs / "content_log.txt"
    log.write_text(
        "[2026-12-24 12:46:26] AppID 2183900 state changed : Fully Installed,\n"
        "[2026-12-24 12:58:57] AppID 2183900 state changed : Fully Installed,App Running,\n"
        "[2026-12-24 12:59:00] AppID 440 state changed : Fully Installed,\n")
    assert steam.steam_says_running(tmp_path) is True
    with log.open("a") as fh:
        fh.write("[2026-12-24 13:04:41] AppID 2183900 state changed : Fully Installed,\n")
    assert steam.steam_says_running(tmp_path) is False
    assert steam.steam_says_running(tmp_path, "999") is False      # a game Steam never mentioned


def test_steam_url_carries_launch_options():
    assert steam.steam_url("2183900", []) == "steam://rungameid/2183900"
    url = steam.steam_url("2183900", ["--startup", "--set", "/Config/GameStorage/BufferWritePeriodSecs", "0.2"])
    assert url == "steam://run/2183900//--startup%20--set%20%2FConfig%2FGameStorage%2FBufferWritePeriodSecs%200.2/"


def test_home_follows_xdg_data_home(monkeypatch, tmp_path):
    monkeypatch.delenv("OMEGA_LINUX_HOME", raising=False)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    assert runner.home() == tmp_path / "data" / "omega-linux"
    monkeypatch.setenv("OMEGA_LINUX_HOME", str(tmp_path / "x"))
    assert runner.home() == tmp_path / "x"


# --- Omega Voice -----------------------------------------------------------------------------------------------------------

def write_config_vdf(root: Path, mapping: dict) -> None:
    (root / "config").mkdir(parents=True, exist_ok=True)
    body = "".join(f'\t\t\t\t\t"{app}"\n\t\t\t\t\t{{\n\t\t\t\t\t\t"name"\t\t"{name}"\n\t\t\t\t\t\t"config"\t\t""\n'
                   f'\t\t\t\t\t\t"priority"\t\t"250"\n\t\t\t\t\t}}\n' for app, name in mapping.items())
    (root / "config" / "config.vdf").write_text(
        '"InstallConfigStore"\n{\n\t"Software"\n\t{\n\t\t"Valve"\n\t\t{\n\t\t\t"Steam"\n\t\t\t{\n'
        f'\t\t\t\t"CompatToolMapping"\n\t\t\t\t{{\n{body}\t\t\t\t}}\n\t\t\t}}\n\t\t}}\n\t}}\n}}\n')


def make_tool(root: Path, folder: str, name: str) -> Path:
    d = root / "compatibilitytools.d" / folder
    d.mkdir(parents=True)
    (d / "compatibilitytool.vdf").write_text(
        f'"compatibilitytools"\n{{\n  "compat_tools"\n  {{\n    "{name}" // Internal name of this tool\n    {{\n'
        '      "install_path" "."\n      "display_name" "x"\n    }\n  }\n}\n')
    (d / "proton").write_text("#!/bin/sh\n")
    return d


def test_proton_follows_the_games_compatibility_setting(home, monkeypatch):
    monkeypatch.delenv("OMEGA_PROTON", raising=False)
    root = make_steam(home)
    ge = make_tool(root, "GE-Proton11-15", "GE-Proton11-15-x86_64")
    make_tool(root, "GE-Proton11-16", "GE-Proton11-16-x86_64")
    for name in ("Proton 9.0 (Beta)", "Proton - Experimental"):
        (root / "steamapps/common" / name).mkdir(parents=True)
        (root / "steamapps/common" / name / "proton").write_text("#!/bin/sh\n")
    write_config_vdf(root, {"2183900": "GE-Proton11-15-x86_64", "0": "proton_experimental"})
    game = steam.find_game()
    assert steam.find_proton(game) == (ge / "proton").resolve()
    write_config_vdf(root, {"0": "proton_experimental"})                 # no setting for the game: Steam's default
    assert steam.find_proton(game).parent.name == "Proton - Experimental"
    write_config_vdf(root, {"2183900": "proton_9"})
    assert steam.find_proton(game).parent.name == "Proton 9.0 (Beta)"


def test_small_capitals_become_plain_letters():
    assert voice.plain_letters("ᴠᴏɪᴅ ᴡᴀʀᴅᴇɴ ʙᴏʙ ●●●") == "VOID WARDEN BOB ●●●"
    assert voice.plain_letters("Vöid Wärden") == "Vöid Wärden"
    sent = voice._plain_name_in('{"name": "ʙᴏʙ", "cmd": "set_name", "id": 1}\n'.encode())
    assert json.loads(sent) == {"name": "BOB", "cmd": "set_name", "id": 1}
    other = b'{"cmd": "state", "id": 2}\n'
    assert voice._plain_name_in(other) == other


def test_microphone_skips_monitors():
    inputs = ["Microphone (Monitor of G432 Gaming Headset Analog Stereo)", "Microphone (PulseAudio Input)",
              "Microphone (Acer A610 Mono)", "Microphone (G432 Gaming Headset Mono)"]
    assert voice.pick_microphone(inputs, "G432 Gaming Headset Mono") == "Microphone (G432 Gaming Headset Mono)"
    assert voice.pick_microphone(inputs, None) == "Microphone (Acer A610 Mono)"
    assert voice.pick_speakers(["Speakers (PulseAudio Output)", "Speakers (G432 Gaming Headset Analog Stereo)"],
                               "G432 Gaming Headset Analog Stereo") == "Speakers (G432 Gaming Headset Analog Stereo)"


FAKE_PROTON = r'''#!{python}
# Stands in for `proton run omega-voice-pipe.exe <port> <token> <exe>`: connects back like the go-between and answers
# like Omega Voice (one JSON line per request).
import json, socket, sys
port, token = int(sys.argv[3]), sys.argv[4]
s = socket.create_connection(("127.0.0.1", port))
s.sendall(token.encode() + b"\nOK\n")
state = {{"input": "Microphone (Monitor of G432 Gaming Headset Analog Stereo)", "output": "",
          "inputs": ["Microphone (Monitor of G432 Gaming Headset Analog Stereo)", "Microphone (G432 Gaming Headset Mono)"],
          "outputs": ["Speakers (PulseAudio Output)"]}}
f = s.makefile("rb")
for line in f:
    msg = json.loads(line)
    reply = {{"id": msg.get("id"), "ok": True, "error": ""}}
    if msg["cmd"] == "state":
        reply.update(state)
    elif msg["cmd"] == "set_devices":
        state["input"], state["output"] = msg["input"], msg["output"]
    elif msg["cmd"] == "echo":
        reply["name"] = msg.get("name")
    s.sendall(json.dumps(reply).encode() + b"\n")
    if msg["cmd"] == "shutdown":
        break
'''


def test_voice_connects_through_the_go_between(home, monkeypatch, tmp_path):
    make_steam(home)
    game = steam.find_game()
    game.prefix.mkdir(parents=True)
    fake = tmp_path / "proton"
    fake.write_text(FAKE_PROTON.format(python=sys.executable))
    fake.chmod(0o755)
    monkeypatch.setenv("OMEGA_PROTON", str(fake))
    monkeypatch.setattr(voice, "default_description", lambda kind="source": None)
    monkeypatch.setattr(steam, "in_flatpak", lambda: False)
    assert voice.unavailable_reason(game) is None
    notes = []
    process, pipe = voice.connect(tmp_path / "OmegaVoice.exe", game, log=notes.append)
    try:
        assert any("microphone set to Microphone (G432 Gaming Headset Mono)" in n for n in notes)
        state = voice._request(pipe, {"cmd": "state", "id": 1})
        assert state["input"] == "Microphone (G432 Gaming Headset Mono)"
        assert state["output"] == "Speakers (PulseAudio Output)"
        assert voice._request(pipe, {"cmd": "shutdown", "id": 2})["ok"]
        assert process.wait(timeout=10) == 0
    finally:
        process.kill()


def test_voice_says_why_it_cannot_run(home, monkeypatch):
    monkeypatch.setattr(steam, "in_flatpak", lambda: False)
    assert "installed in Steam" in voice.unavailable_reason(None)
    make_steam(home)
    assert "start Space Marine 2 once" in voice.unavailable_reason(steam.find_game())
    monkeypatch.setattr(steam, "in_flatpak", lambda: True)
    assert "Flatpak" in voice.unavailable_reason(steam.find_game())


def test_windows_path():
    assert voice.windows_path(Path("/home/me/a b/OmegaVoice.exe")) == r"Z:\home\me\a b\OmegaVoice.exe"
