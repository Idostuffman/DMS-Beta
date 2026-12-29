"""Keeps the studio's working files from filling the disk."""

from __future__ import annotations

import os
import re
import shutil
import time
from pathlib import Path
from typing import Any, Callable, Iterator, NamedTuple

GB = 1 << 30
DEFAULT_GB = 8
SMALLEST_GB, LARGEST_GB = 2, 200
IN_USE = 2 * 3600.0
DAY = 86400.0
USED = ".used"


class Unit(NamedTuple):
    path: Path
    size: int
    used: float


def limit_gb(manifest: dict[str, Any]) -> int:
    try:
        return min(LARGEST_GB, max(SMALLEST_GB, int(manifest.get("cache_gb", DEFAULT_GB))))
    except (TypeError, ValueError):
        return DEFAULT_GB


def touch(path: Path) -> None:
    """Remember that this file, or this folder (through its marker), was needed just now."""
    try:
        if time.time() - path.stat().st_mtime > 60:
            os.utime(path)
    except OSError:
        pass


def touch_folder(folder: Path) -> None:
    mark = folder / USED
    try:
        if mark.exists():
            touch(mark)
        else:
            mark.touch()
    except OSError:
        pass


def _measure(folder: Path) -> tuple[int, float]:
    """Size, and the newest time of anything in it."""
    size, newest, todo = 0, 0.0, [str(folder)]
    while todo:
        try:
            with os.scandir(todo.pop()) as it:
                for e in it:
                    if e.is_dir(follow_symlinks=False):
                        todo.append(e.path)
                    else:
                        st = e.stat(follow_symlinks=False)
                        size += st.st_size
                        newest = max(newest, st.st_mtime)
        except OSError:
            pass
    return size, newest


def _last_used(path: Path) -> float:
    try:
        if not path.is_dir():
            return path.stat().st_mtime
        marks = [m.stat().st_mtime for m in (path / ".done", path / USED) if m.exists()]
        return max(marks) if marks else _measure(path)[1] or path.stat().st_mtime
    except OSError:
        return time.time()


def _files(folder: Path) -> Iterator[Unit]:
    todo = [str(folder)]
    while todo:
        try:
            with os.scandir(todo.pop()) as it:
                for e in it:
                    if e.is_dir(follow_symlinks=False):
                        todo.append(e.path)
                    else:
                        st = e.stat(follow_symlinks=False)
                        yield Unit(Path(e.path), st.st_size, st.st_mtime)
        except OSError:
            pass


def _folders(parent: Path) -> Iterator[Unit]:
    for d in sorted(parent.iterdir()) if parent.is_dir() else ():
        if d.is_dir():
            yield Unit(d, _measure(d)[0], _last_used(d))


_VERSION = re.compile(r"[0-9a-f]+_[0-9a-f]+")
_HALF_DONE = re.compile(r".+\.\d+\.\d+(\.tmp)?|\.gone_.+")


def units(root: Path, now: Path) -> list[Unit]:
    """What can be cleared. `root` is tools/cache, `now` the folder of the installed game version."""
    out: list[Unit] = [*_folders(root / "assets")]
    for d in (root / "modkit").iterdir() if (root / "modkit").is_dir() else ():
        if d.is_dir() and d != now and _VERSION.fullmatch(d.name):
            out.append(Unit(d, _measure(d)[0], d.stat().st_mtime))
    for name in ("src", "src_mods", "mod_clips"):
        out += _folders(now / name)
    for name in ("raw", "png", "built"):
        out += _files(now / name)
    out += _files(root / "modkit" / "models")
    return out


def _remove(path: Path) -> bool:
    """A folder gets another name first, so nobody ever finds half of one."""
    try:
        if not path.is_dir():
            path.unlink()
            return True
        gone = path.with_name(f".gone_{os.getpid()}_{path.name}")
        os.replace(path, gone)
        shutil.rmtree(gone, ignore_errors=True)
        return True
    except OSError:
        return False


def size(root: Path) -> int:
    return _measure(root)[0]


def trim(root: Path, now: Path, limit: int, in_use: float = IN_USE, stop: Callable[[], bool] = lambda: False) -> tuple[int, int]:
    """Clear what was used longest ago until everything together fits `limit` bytes. Returns (bytes left, bytes cleared). `stop` ends it early."""
    t, total, cleared = time.time(), size(root), 0
    for u in sorted(units(root, now), key=lambda u: u.used):
        if stop():
            break
        useless = _HALF_DONE.fullmatch(u.path.name) or u.path.parent.name == "modkit" and t - u.used > 7 * DAY
        if (total - cleared <= limit and not useless) or t - u.used < (DAY if useless else in_use) or t - _last_used(u.path) < in_use:
            continue
        if _remove(u.path):
            cleared += u.size
    return total - cleared, cleared


def in_words(size: int) -> str:
    return f"{size / GB:.1f} GB" if size >= GB / 10 else f"{size / (1 << 20):.0f} MB"
