"""Omega Voice on Linux: OmegaVoice.exe under the game's Proton, reached through omega-voice-pipe.exe.

On Windows the loader's VoiceBridge._connect starts OmegaVoice.exe --embedded --parent-pid <pid> and opens the named pipe
\\\\.\\pipe\\OmegaVoiceControl-<pid>, then writes one JSON line per request and reads one JSON line back. Here connect()
does the same job: it listens on 127.0.0.1, starts win/omega-voice-pipe.exe with the game's own Proton in the game's own
prefix (so Omega Voice sees Space Marine 2's process and its LOCALAPPDATA\\Saber, as on Windows), and hands VoiceBridge a
socket that behaves like that pipe. The go-between starts Omega Voice, opens the pipe and passes the lines across.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import signal
import socket
import subprocess
from pathlib import Path

from . import steam as steamfind

PIPE_EXE = Path(__file__).with_name("win") / "omega-voice-pipe.exe"
# The first start in a prefix can take a while (Proton checks the prefix); after that it's a few seconds.
CONNECT_SECONDS = 90


def unavailable_reason(game: steamfind.GameInstall | None) -> str | None:
    """Why Omega Voice can't run here, in words for the loader's voice panel, or None if it can."""
    if steamfind.in_flatpak():
        return "Omega Voice isn't in the Flatpak yet (it runs under Proton, outside the sandbox). Use the RPM or source install."
    if game is None:
        return "Omega Voice needs Space Marine 2 installed in Steam."
    if not game.prefix.is_dir():
        return "Omega Voice needs the game's Proton prefix: start Space Marine 2 once from Steam, then reopen the loader."
    if steamfind.find_proton(game) is None:
        return ("Omega Voice couldn't find the Proton that Space Marine 2 uses. Set OMEGA_PROTON to that Proton's folder.")
    if not PIPE_EXE.is_file():
        return f"Omega Voice's Linux helper is missing ({PIPE_EXE})."
    return None


def windows_path(path: Path) -> str:
    """Wine shows the Linux file system as drive Z:."""
    return "Z:" + str(Path(path).resolve()).replace("/", "\\")


def _debug_file() -> Path | None:
    """OMEGA_VOICE_DEBUG=1: every message between the loader and Omega Voice goes to voice-debug.log (sign-in values hidden)."""
    if not os.environ.get("OMEGA_VOICE_DEBUG"):
        return None
    from .runner import home
    return home() / "voice-debug.log"


_SECRET = re.compile(rb'("(?:[a-z_]*token|[a-z_]*key|secret|password|session|ticket|auth[a-z_]*)"\s*:\s*)"[^"]*"', re.I)


def plain_letters(name: str) -> str:
    """Small-capital look-alike letters (ᴠᴏɪᴅ, often in Discord names) as ordinary capitals. With them in the name, the voice
    server refuses Omega Voice's sign-in ("bad_frame") and it stays at "Connecting to the voice server". Other characters
    (accents, symbols such as ●) are fine and stay."""
    import unicodedata
    out = []
    for ch in name:
        uname = unicodedata.name(ch, "")
        m = re.fullmatch(r"LATIN LETTER SMALL CAPITAL ([A-Z])", uname)
        out.append(m.group(1) if m else ch)
    return "".join(out)


def _plain_name_in(data: bytes) -> bytes:
    """The loader's set_name request, with plain_letters applied; every other request goes through as it is."""
    if b'"set_name"' not in data:
        return data
    try:
        message = json.loads(data.decode("utf-8"))
    except ValueError:
        return data
    if message.get("cmd") != "set_name" or not isinstance(message.get("name"), str):
        return data
    message["name"] = plain_letters(message["name"])
    return json.dumps(message).encode("utf-8") + b"\n"


class SocketPipe:
    """The two calls VoiceBridge makes on its pipe: write(bytes) and read(n)."""

    def __init__(self, sock: socket.socket):
        self.sock = sock
        self.debug = _debug_file()

    def _note(self, arrow: str, data: bytes) -> None:
        if self.debug:
            import time
            with open(self.debug, "ab") as f:
                f.write(time.strftime("%H:%M:%S ").encode() + arrow.encode() + b" " + _SECRET.sub(rb'\1"<hidden>"', data[:4000]).rstrip(b"\n") + b"\n")

    def write(self, data: bytes) -> int:
        sent = _plain_name_in(data)
        self._note(">>", sent)
        self.sock.sendall(sent)
        return len(data)

    def read(self, n: int = 65536) -> bytes:
        data = self.sock.recv(n)
        self._note("<<", data)
        return data

    def flush(self) -> None:
        pass

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass


class ProtonProcess:
    """Stands in for the Popen of OmegaVoice.exe: poll / wait / kill reach the whole Proton process group."""

    def __init__(self, popen: subprocess.Popen, pipe: SocketPipe | None = None):
        self.popen = popen
        self.pipe = pipe

    @property
    def pid(self) -> int:
        return self.popen.pid

    def poll(self):
        return self.popen.poll()

    def wait(self, timeout=None):
        return self.popen.wait(timeout=timeout)

    def kill(self) -> None:
        if self.pipe:
            self.pipe.close()          # the go-between closes Omega Voice when the loader hangs up
        try:
            os.killpg(self.popen.pid, signal.SIGTERM)
        except OSError:
            pass

    terminate = kill


def proton_env(game: steamfind.GameInstall) -> dict:
    env = os.environ.copy()
    env["STEAM_COMPAT_DATA_PATH"] = str(game.compatdata)
    env["STEAM_COMPAT_CLIENT_INSTALL_PATH"] = str(game.steam_root)
    env.setdefault("WINEDEBUG", "-all")
    # Not the loader's own variables: Omega Voice and Wine don't need them, and the GTK/Qt ones can confuse Wine's tools.
    for k in ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV", "LOCALAPPDATA", "APPDATA", "USERPROFILE", "_MEIPASS2"):
        env.pop(k, None)
    return env


def connect(exe: str | Path, game: steamfind.GameInstall | None, log=lambda msg: None) -> tuple[ProtonProcess, SocketPipe]:
    """Start Omega Voice under Proton and return (process, pipe) for VoiceBridge. Raises RuntimeError with words for the
    voice panel when it can't."""
    reason = unavailable_reason(game)
    if reason:
        raise RuntimeError(reason)
    proton = steamfind.find_proton(game)
    token = secrets.token_hex(16)
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    listener.settimeout(CONNECT_SECONDS)
    port = listener.getsockname()[1]
    cmd = [str(proton), "run", str(PIPE_EXE), str(port), token, windows_path(Path(exe))]
    log(f"Omega Voice: starting under {proton.parent.name} in {game.compatdata}")
    popen = subprocess.Popen(cmd, cwd=str(PIPE_EXE.parent), env=proton_env(game), stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    process = ProtonProcess(popen)
    try:
        while True:
            try:
                conn, _ = listener.accept()
            except socket.timeout:
                raise RuntimeError("Omega Voice did not answer (Proton didn't start it in time).")
            conn.settimeout(30)
            f = conn.makefile("rb")
            if f.readline().strip().decode(errors="replace") != token:
                conn.close()           # something else on this computer knocked on the port: ignore it
                continue
            status = f.readline().strip().decode(errors="replace")
            f.close()
            break
    except BaseException:
        process.kill()
        raise
    finally:
        listener.close()
    if status != "OK":
        process.kill()
        conn.close()
        if status.startswith("EXIT"):
            code = status.split()[-1]
            if code == "2":
                raise RuntimeError("Another copy of Omega Voice is already running for this loader.")
            raise RuntimeError(f"Omega Voice stopped straight away (code {code}).")
        if status.startswith("NOSTART"):
            raise RuntimeError(f"Proton couldn't start OmegaVoice.exe (Windows error {status.split()[-1]}).")
        raise RuntimeError("Omega Voice did not answer.")
    conn.settimeout(None)
    pipe = SocketPipe(conn)
    process.pipe = pipe
    log("Omega Voice: connected.")
    try:
        fix_microphone(pipe, log)
    except (OSError, ValueError) as e:
        log(f"Omega Voice: couldn't check the microphone ({e}).")
    return process, pipe


def _request(pipe: SocketPipe, message: dict) -> dict:
    pipe.write(json.dumps(message).encode("utf-8") + b"\n")
    buf = b""
    while not buf.endswith(b"\n"):
        chunk = pipe.read(65536)
        if not chunk:
            raise OSError("Omega Voice closed the connection.")
        buf += chunk
    return json.loads(buf.decode("utf-8"))


def default_description(kind: str = "source") -> str | None:
    """PipeWire/PulseAudio's default microphone ("source") or speakers ("sink"), by the name Wine shows for it."""
    try:
        name = subprocess.run(["pactl", f"get-default-{kind}"], capture_output=True, text=True, timeout=5).stdout.strip()
        listing = subprocess.run(["pactl", "list", f"{kind}s"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    for block in listing.split("\n\n"):
        if re.search(rf"^\s*Name: {re.escape(name)}\s*$", block, re.M):
            m = re.search(r"^\s*Description: (.+)$", block, re.M)
            return m.group(1).strip() if m else None
    return None


def pick_speakers(outputs: list[str], default_desc: str | None) -> str | None:
    if default_desc:
        for o in outputs:
            if f"({default_desc})" in o:
                return o
    return next((o for o in outputs if "PulseAudio Output" in o), outputs[0] if outputs else None)


def pick_microphone(inputs: list[str], default_desc: str | None) -> str | None:
    """Wine lists PipeWire's "Monitor of ..." outputs as microphones too, and Omega Voice can land on one (it then records
    what the headset plays). Choose the system's default mic, else the first real one."""
    real = [i for i in inputs if "Monitor of" not in i and "PulseAudio Input" not in i]
    if default_desc:
        for i in real:
            if f"({default_desc})" in i:
                return i
    return real[0] if real else None


def fix_microphone(pipe: SocketPipe, log=lambda msg: None) -> None:
    """Only when no microphone was chosen, or a monitor was: a mic someone picked themselves stays."""
    state = _request(pipe, {"cmd": "state", "id": "omega-linux-mic"})
    current = state.get("input") or ""
    if current and "Monitor of" not in current:
        return
    mic = pick_microphone(state.get("inputs") or [], default_description("source"))
    speakers = state.get("output") or pick_speakers(state.get("outputs") or [], default_description("sink"))
    if not (mic and speakers):
        return
    reply = _request(pipe, {"cmd": "set_devices", "input": mic, "output": speakers, "id": "omega-linux-mic"})
    if reply.get("ok"):
        log(f"Omega Voice: microphone set to {mic}, speakers to {speakers}.")
    else:
        log(f"Omega Voice: couldn't choose the microphone: {reply.get('error')}")
