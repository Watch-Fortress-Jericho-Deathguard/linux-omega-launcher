"""Unpack the Omega Loader's Windows .exe (a PyInstaller bundle) into a folder the Linux runner can use.

Only the loader's own parts are taken: the `jericho` package (as the author's compiled .pyc files), its web interface (`ui/`),
the helpers that ride along (`jericho/SquadLink.ps1`, `jericho/live_paint_helper.zip`, `voice/`) and any bundled `mods/`.
The Windows copies of Python's library, pywebview and pythonnet are left behind: Linux supplies its own.

Nothing in the bundle is run. The .exe is read as data.
"""
from __future__ import annotations

import json
import marshal
import os
import struct
import zlib
from pathlib import Path

COOKIE_MAGIC = b"MEI\x0c\x0b\x0a\x0b\x0e"
COOKIE = struct.Struct("!8sIIii64s")       # magic, package length, TOC offset, TOC length, python version, python dll name
TOC_ENTRY = struct.Struct("!IIIIBc")        # entry size, offset, compressed size, size, compressed?, type code

# What the Linux runner keeps from the CArchive (top level), by path prefix.
KEEP_DATA = ("ui/", "jericho/", "voice/", "mods/")
# Packages kept from the PYZ (the compiled modules).
KEEP_MODULES = ("jericho",)


class BundleError(Exception):
    pass


def _read_cookie(data: bytes) -> tuple[int, int, int, int]:
    at = data.rfind(COOKIE_MAGIC)
    if at < 0:
        raise BundleError("This file is not a PyInstaller bundle (no archive cookie). Is it the Omega Loader .exe?")
    magic, pkg_len, toc_off, toc_len, pyver = COOKIE.unpack_from(data, at)[:5]
    start = at + COOKIE.size - pkg_len
    if start < 0:
        raise BundleError("The archive cookie points outside the file. The .exe may be cut short.")
    return start, toc_off, toc_len, pyver


def _toc(data: bytes, start: int, toc_off: int, toc_len: int):
    pos, end = start + toc_off, start + toc_off + toc_len
    while pos < end:
        size, off, csize, usize, cflag, kind = TOC_ENTRY.unpack_from(data, pos)
        name = data[pos + TOC_ENTRY.size: pos + size].rstrip(b"\0").decode("utf-8")
        pos += size
        yield name, start + off, csize, usize, cflag, kind.decode()


def _entry_bytes(data: bytes, off: int, csize: int, cflag: int) -> bytes:
    raw = data[off: off + csize]
    return zlib.decompress(raw) if cflag == 1 else raw


def _safe_target(root: Path, name: str) -> Path:
    name = name.replace("\\", "/")
    target = (root / name).resolve()
    if not str(target).startswith(str(root.resolve()) + os.sep):
        raise BundleError(f"Refusing an entry that points outside the folder: {name!r}")
    return target


def _pyz_modules(pyz: bytes):
    """(dotted name, is package, marshalled code bytes) for every module in the PYZ archive."""
    if pyz[:4] != b"PYZ\0":
        raise BundleError("The module archive (PYZ) has an unknown format.")
    pyc_magic = pyz[4:8]
    (toc_pos,) = struct.unpack("!i", pyz[8:12])
    toc = marshal.loads(pyz[toc_pos:])
    items = toc.items() if isinstance(toc, dict) else toc
    for name, (typecode, pos, length) in items:
        if isinstance(name, bytes):
            name = name.decode()
        blob = pyz[pos: pos + length]
        try:
            code = zlib.decompress(blob)
        except zlib.error:
            continue                      # an entry this tool can't read (e.g. an encrypted PYZ from an old PyInstaller)
        # typecode 0 module, 1 package, 2 data, 3 namespace package
        yield name, typecode in (1, 3), code, pyc_magic


def extract(exe: str | os.PathLike, out_dir: str | os.PathLike) -> dict:
    """Unpack the loader. Returns a summary (loader version, python version, files written)."""
    exe, out = Path(exe), Path(out_dir)
    data = exe.read_bytes()
    start, toc_off, toc_len, pyver = _read_cookie(data)
    out.mkdir(parents=True, exist_ok=True)
    written: list[str] = []
    pyz_bytes = None
    for name, off, csize, usize, cflag, kind in _toc(data, start, toc_off, toc_len):
        norm = name.replace("\\", "/")
        if kind == "z" and norm.endswith(".pyz"):
            pyz_bytes = _entry_bytes(data, off, csize, cflag)
        elif kind == "s" and norm == "run_loader":
            # The entry script, stored as a bare code object. Kept for reference; the runner calls jericho.host.run itself.
            continue
        elif kind not in ("x", "b") or not norm.startswith(KEEP_DATA):
            continue
        else:
            target = _safe_target(out, norm)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(_entry_bytes(data, off, csize, cflag))
            written.append(norm)
    if pyz_bytes is None:
        raise BundleError("The bundle has no module archive (PYZ).")
    pyc_magic = None
    for name, is_pkg, code, magic in _pyz_modules(pyz_bytes):
        if not name.split(".")[0] in KEEP_MODULES:
            continue
        pyc_magic = magic
        rel = Path(*name.split("."))
        rel = rel / "__init__.pyc" if is_pkg else rel.with_suffix(".pyc")
        target = _safe_target(out, str(rel))
        target.parent.mkdir(parents=True, exist_ok=True)
        # A sourceless .pyc: magic, flags (0), then 8 bytes Python ignores for flags 0, then the code.
        target.write_bytes(magic + b"\0" * 12 + code)
        written.append(str(rel))
    if not (out / "jericho" / "host.pyc").exists():
        raise BundleError("The bundle has no jericho.host module. Is this the Omega Loader?")
    version = _loader_version(out / "jericho" / "omega_config.pyc")
    summary = {
        "source": exe.name,
        "loader_version": version,
        "python": f"{pyver // 100}.{pyver % 100}" if pyver >= 100 else str(pyver),
        "pyc_magic": pyc_magic.hex() if pyc_magic else None,
        "files": len(written),
    }
    (out / "BUNDLE_INFO.json").write_text(json.dumps(summary, indent=2))
    return summary


def _loader_version(pyc: Path) -> str | None:
    """VERSION from jericho/omega_config.pyc, read from its constants (the module is not run)."""
    try:
        code = marshal.loads(pyc.read_bytes()[16:])
    except Exception:
        return None
    consts = [c for c in code.co_consts if isinstance(c, str)]
    for c in consts:
        parts = c.split(".")
        if len(parts) == 3 and all(p.isdigit() for p in parts):
            return c
    return None
