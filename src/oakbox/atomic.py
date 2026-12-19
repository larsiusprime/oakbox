"""Writing a file so a reader never sees half of it, and two writers never trip over each other."""

from __future__ import annotations

import contextlib
import os
import shutil
import stat
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path

_lock = threading.Lock()


def save_text(path: Path, text: str) -> None:
    """Write UTF-8 text to a temporary file beside the target, then put it in place in one step. Each write has its
    own temporary file (two saves at once used to share one, and the second found it gone); on Windows, replacing
    a file another process has open fails for a moment, so it's tried again briefly."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    tmp = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        with _lock:
            for attempt in range(10):
                try:
                    os.replace(tmp, path)
                    return
                except PermissionError:
                    if attempt == 9:
                        raise
                    time.sleep(0.05)
    finally:
        tmp.unlink(missing_ok=True)


def replace_with(path: Path, write: Callable[[Path], None]) -> None:
    """Have write make the file at a temporary path beside the target, then put it in place in one step (as
    save_text, for files written by a library: Parquet)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    os.close(fd)
    tmp = Path(name)
    try:
        write(tmp)
        with _lock:
            for attempt in range(10):
                try:
                    os.replace(tmp, path)
                    return
                except PermissionError:
                    if attempt == 9:
                        raise
                    time.sleep(0.05)
    finally:
        tmp.unlink(missing_ok=True)


def remove_tree(path: Path, *, must: bool = True) -> None:
    """Remove a folder and everything in it. OneDrive marks the folders in a synced folder read-only (and Windows'
    Documents is often in OneDrive), which rmtree can't remove: each is made writable and tried again. A folder
    that still can't go (a file in it open in another program) raises, unless `must` is False: then it's left for
    the next try."""

    def writable(func: Callable[[str], object], p: str, _: object) -> None:
        for q in (os.path.dirname(p), p):  # Windows refuses a read-only folder itself; Linux, what's in one
            with contextlib.suppress(OSError):
                os.chmod(q, os.stat(q).st_mode | stat.S_IWRITE)
        func(p)

    try:
        shutil.rmtree(path, onerror=writable)
    except FileNotFoundError:
        pass
    except OSError as e:
        if must:
            raise OSError(f"Couldn't clear {path}: a file in it may be open in another program. {e}") from e


def read_bytes(path: Path) -> bytes:
    """Read a file save_text writes. On Windows the file can't be opened for the moment it's being replaced (another
    request saving it: "Permission denied"), so it's tried again briefly, as save_text does."""
    for attempt in range(20):
        try:
            return path.read_bytes()
        except PermissionError:
            if attempt == 19:
                raise
            time.sleep(0.025)
    raise AssertionError("unreachable")


def read_utf8(path: Path) -> str:
    """A text file save_text writes (UTF-8), read as read_bytes does."""
    return read_bytes(path).decode("utf-8")
