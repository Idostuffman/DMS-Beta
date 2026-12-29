"""What every part of the mod engine needs: the folders, the errors shown to the user, and saving that can't leave half a file."""

from __future__ import annotations

import errno
import hashlib
import os
import pickle
import re
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Callable

from tools import places


ROOT = places.HOME
CACHE = places.CACHE / "modkit"
IMPORTS = ROOT / "imports"
PROJECTS = ROOT / "projects"
ADDON = os.environ.get("DMS_ADDON") or f"deadlock_modding_studio_{os.getpid()}"
MARKER = "dms/mod_info.json"
TRIAL = "dms_test_helper.txt"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
Log = Callable[[str], None]
LOOK = "Please check: "
STEP = "Change {} of {}"


class ModError(RuntimeError):
    """A problem the user can act on; the text is shown as it is."""


def disk_full(exc: BaseException) -> ModError | None:
    """Said in plain words, when that is what went wrong."""
    if isinstance(exc, OSError) and (exc.errno in (errno.ENOSPC, errno.EDQUOT) or getattr(exc, "winerror", 0) in (39, 112)):
        return ModError("The disk is full, so a file could not be written.\nMake some room and do it again. Nothing in your mod was lost.")
    return None


class Locked(ModError):
    """The file is fine, but another program has it open just now."""


def move_into_place(tmp: Path, path: Path) -> None:
    """Rename a finished file or folder. A virus scanner or another window may still be reading what was just written."""
    for wait in (0.05, 0.2, 0.5, 1.0, 0):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if not wait or path.is_dir() and (path / ".done").exists():
                raise
            time.sleep(wait)


def save_bytes(path: Path, data: bytes, sure: bool = False) -> None:
    """Write a file so that it is either complete or not there. `sure`: also when the power goes off right after."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        with tmp.open("wb") as f:
            f.write(data)
            if sure:
                f.flush()
                os.fsync(f.fileno())
        move_into_place(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def load_cached(path: Path, make: Callable[[], Any]) -> Any:
    """A cached value; a missing or damaged cache file is made again."""
    try:
        return pickle.loads(path.read_bytes())
    except Exception:  # noqa: BLE001
        value = make()
        try:
            save_bytes(path, pickle.dumps(value, protocol=4))
        except OSError:
            pass
        return value


def unpacked(rel: str) -> str:
    """The folder name for one unpacked game file. Short below AppData, where a long user name can bring paths over Windows' 260 letters."""
    return hashlib.sha1(rel.encode()).hexdigest()[:12] if places.OWN else slug(rel)


def slug(text: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "_", Path(text).stem.lower()).strip("_") or "x"
    return f"{base[:40]}_{hashlib.sha1(text.encode()).hexdigest()[:8]}"


def in_words(names: list[str], most: int = 6) -> str:
    return ", ".join(names[:most]) + (f" and {len(names) - most} others" if len(names) > most else "")
