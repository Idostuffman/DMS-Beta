"""Recovery copies of animations that were not saved yet, for a crash or a power cut."""

from __future__ import annotations

import json
import os
import time
import uuid
from pathlib import Path
from typing import Any

from tools import taunt_studio_pipeline as pipe

FOLDER = pipe.PROJECT_ROOT / "projects" / "recovery"


class Lock:
    """Held until it is released or the program ends, however it ends: the system itself lets go of it then."""

    def __init__(self, file: Path) -> None:
        self.file = file
        self._f: Any = None

    def take(self) -> bool:
        """False when another window holds it."""
        self.file.parent.mkdir(parents=True, exist_ok=True)
        f = self.file.open("a+b")
        try:
            f.seek(0)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            f.close()
            return False
        self._f = f
        return True

    def release(self) -> None:
        if self._f:
            self._f.close()
            self._f = None
            try:
                self.file.unlink(missing_ok=True)
            except OSError:
                pass


class Copy:
    """The recovery file of one editor window."""

    def __init__(self) -> None:
        self.file = FOLDER / f"scene_{os.getpid()}_{uuid.uuid4().hex[:6]}.json"
        self._held: Lock | None = None

    def write(self, scene: dict[str, Any], path: Path | None, project: dict[str, str] | None = None) -> None:
        FOLDER.mkdir(parents=True, exist_ok=True)
        if self._held is None:
            lock = Lock(self.file.with_suffix(".lock"))
            if not lock.take():
                raise OSError(f"{FOLDER} can't be written")
            self._held = lock
        pipe.write_safely(self.file, json.dumps({"scene": scene, "path": str(path or ""), "project": project or {}, "time": time.time()}))

    def clear(self) -> None:
        try:
            self.file.unlink(missing_ok=True)
        except OSError:
            return
        if self._held is not None:
            self._held.release()
            self._held = None


def lost() -> list[tuple[Path, dict[str, Any]]]:
    """Copies left behind by editors that did not close normally, the newest first."""
    out = []
    for f in FOLDER.glob("scene_*.json"):
        lock = Lock(f.with_suffix(".lock"))
        try:
            if not lock.take():
                continue
        except OSError:
            continue
        lock.release()
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            if data["scene"]["objects"] is not None:
                out.append((f, data))
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return sorted(out, key=lambda x: -float(x[1].get("time") or 0))
