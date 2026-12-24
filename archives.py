"""Reading compressed files: .zip (including Deflate64, which Windows uses for big files), .7z and .rar.

Zips are read in place with Python's zipfile (Deflate64 added through the inflate64 package). Everything
else - .7z, .rar, and zips using a method Python can't read (zstd, ...) - is unpacked once into a
temporary folder with Windows' own tar.exe (libarchive), then treated like a dropped folder.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile

ARCHIVE_EXTS = (".zip", ".7z", ".rar")
IS_WINDOWS = sys.platform == "win32"
APP_TEMP = "MSFS Addon Manager unpacked"


class ArchiveError(OSError):
    """An archive that can't be read: the message says why, in plain words."""


# --------------------------------------------------------------------------
# Deflate64 for zipfile
# --------------------------------------------------------------------------

def _enable_deflate64() -> bool:
    try:
        import inflate64  # noqa: PLC0415
    except ImportError:
        return False
    if getattr(zipfile, "_deflate64_ok", False):
        return True
    old_get, old_check = zipfile._get_decompressor, zipfile._check_compression

    class _Deflate64:
        """What zipfile expects from a decompressor: decompress(data) and eof."""

        def __init__(self):
            self._inf = inflate64.Inflater()

        def decompress(self, data):
            return self._inf.inflate(data)

        @property
        def eof(self):
            return self._inf.eof

    def get_decompressor(compress_type):
        if compress_type == 9:
            return _Deflate64()
        return old_get(compress_type)

    def check_compression(compression):
        if compression == 9:
            return
        return old_check(compression)
    zipfile._get_decompressor = get_decompressor
    zipfile._check_compression = check_compression
    zipfile.compressor_names[9] = "deflate64"
    zipfile._deflate64_ok = True
    return True


DEFLATE64 = _enable_deflate64()
_READABLE = {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED, zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA} | ({9} if DEFLATE64 else set())


def is_archive(path: str) -> bool:
    return os.path.isfile(path) and path.lower().endswith(ARCHIVE_EXTS)


def zip_readable(path: str) -> bool:
    """A .zip Python can read in place. Raises ArchiveError for a password-protected or damaged one."""
    try:
        with zipfile.ZipFile(path) as z:
            infos = z.infolist()
    except zipfile.BadZipFile:
        raise ArchiveError(f"{os.path.basename(path)} is damaged or isn't really a zip file") from None
    if any(i.flag_bits & 0x1 for i in infos):
        raise ArchiveError(f"{os.path.basename(path)} is password-protected - unpack it yourself first")
    return all(i.compress_type in _READABLE for i in infos)


def needs_unpacking(path: str) -> bool:
    """True for .7z / .rar, and for zips Python can't read in place."""
    low = path.lower()
    if low.endswith(".zip"):
        return not zip_readable(path)
    return low.endswith((".7z", ".rar"))


# --------------------------------------------------------------------------
# Unpacking (tar.exe = libarchive)
# --------------------------------------------------------------------------

def _tar() -> str | None:
    if IS_WINDOWS:
        # Windows' own bsdtar; a "tar" found on PATH could be Git's GNU tar, which can't read 7z / rar
        exe = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "tar.exe")
        return exe if os.path.isfile(exe) else None
    return shutil.which("bsdtar")


def temp_root() -> str:
    d = os.path.join(tempfile.gettempdir(), APP_TEMP)
    os.makedirs(d, exist_ok=True)
    return d


_unpacked: dict[str, str] = {}      # archive identity -> its unpacked folder (this session)


def _identity(path: str) -> str:
    st = os.stat(path)
    return f"{os.path.normcase(os.path.abspath(path))}|{st.st_size}|{st.st_mtime_ns}"


def unpack(path: str) -> str:
    """Unpack an archive into a temporary folder (once per session) and return the folder. Its contents
    sit in a sub-folder named like the archive, so names and labels read the same as a dropped folder."""
    ident = _identity(path)
    hit = _unpacked.get(ident)
    if hit and os.path.isdir(hit):
        return hit
    tar = _tar()
    name = os.path.basename(path)
    if not tar:
        raise ArchiveError(f"{name} can't be opened here - Windows' archive tool (tar.exe) is missing. "
                           "Unpack it with 7-Zip or WinRAR first.")
    stem = os.path.splitext(name)[0].strip() or "archive"
    base = os.path.join(temp_root(), hashlib.sha1(ident.encode()).hexdigest()[:12])
    if os.path.isdir(base):
        shutil.rmtree(base, ignore_errors=True)
    out = os.path.join(base, stem)
    os.makedirs(out)
    flags = 0x08000000 if IS_WINDOWS else 0          # no console window
    try:
        r = subprocess.run([tar, "-x", "-f", os.path.abspath(path), "-C", out], capture_output=True, text=True,
                           errors="replace", creationflags=flags, check=False)
    except OSError as e:
        shutil.rmtree(base, ignore_errors=True)
        raise ArchiveError(f"{name} couldn't be unpacked: {e}") from None
    if r.returncode != 0:
        shutil.rmtree(base, ignore_errors=True)
        lines = [ln.strip() for ln in (r.stderr or "").splitlines()
                 if ln.strip() and "error exit delayed" not in ln.lower()]
        low = " ".join(lines).lower()
        if "passphrase" in low or "encrypt" in low or "password" in low:
            raise ArchiveError(f"{name} is password-protected - unpack it yourself first")
        if "solid" in low:
            raise ArchiveError(f"{name} is an older \"solid\" RAR file that Windows can't unpack - unpack it with "
                               "7-Zip or WinRAR first")
        if "symlink" in low or "absolute path" in low or ".." in low:
            raise ArchiveError(f"{name} tries to put files outside its own folder, so it wasn't opened")
        first = (lines[0].split(":", 1)[-1].strip() if lines else "") or "unknown error"
        raise ArchiveError(f"{name} couldn't be unpacked ({first}). Unpack it with 7-Zip or WinRAR first")
    _unpacked[ident] = out
    return out


def is_unpacked(path: str) -> bool:
    """Whether a path lies inside one of this app's temporary unpack folders."""
    root = os.path.normcase(os.path.abspath(temp_root()))
    p = os.path.normcase(os.path.abspath(path))
    return p == root or p.startswith(root + os.sep)


def cleanup(older_than: float | None = None) -> None:
    """Remove unpacked folders (all, or those older than `older_than` seconds - for leftovers at start)."""
    import time  # noqa: PLC0415
    root = temp_root()
    try:
        entries = list(os.scandir(root))
    except OSError:
        return
    for e in entries:
        try:
            if older_than is None or time.time() - e.stat().st_mtime > older_than:
                shutil.rmtree(e.path, ignore_errors=True)
        except OSError:
            pass
    if older_than is None:
        _unpacked.clear()
    else:
        for k, v in list(_unpacked.items()):
            if not os.path.isdir(v):
                _unpacked.pop(k, None)
