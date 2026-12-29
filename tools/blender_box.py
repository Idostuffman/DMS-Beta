"""The folder through which the Deadlock panel inside Blender and the studio talk. No network, only small files that are whole or not there."""

from __future__ import annotations

import json
import os
import re
import shutil
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from modkit import ModError
from tools import map_light, map_parts
from tools.stage import PLACES

V = 1
EVERY = 5.0
LARGEST = 64 * 1024
OLD = 86400.0
HEADS = (b"BLENDER", b"\x28\xb5\x2f\xfd", b"\x1f\x8b")
KINDS = ("hero", "part", "send", "send_anim", "stage", "areas", "map", "light", "light_out", "stop")
_ASKS, _OURS = re.compile(r"[0-9a-f]{32}\.json"), re.compile(r"[0-9a-f]{32}(\.answer)?(\.json|\.blend)?(\.part)?")
_RESERVED = re.compile(r"(con|prn|aux|nul|com\d|lpt\d)", re.I)


@dataclass(frozen=True)
class Request:
    id: str
    do: str
    hero: str = ""
    part: str = ""
    file: Path | None = None
    place: str = ""
    add: bool = False
    settings: dict[str, Any] | None = None
    try_: bool = False
    choice: dict[str, Any] | None = None
    lamps: bool = False


class _Refused(ValueError):
    """Why something is not done, in words for the user."""


def _put(path: Path, data: dict[str, Any]) -> None:
    tmp = path.with_name(path.name + ".part")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    os.replace(tmp, path)


def clean_name(name: Any) -> str:
    """A file name without anything that could lead somewhere else."""
    s = re.sub(r"[^\w&' -]+", "_", str(name or ""))[:60].strip(" _") or "Model"
    return f"{s} model" if _RESERVED.fullmatch(s) else s


class Box:
    def __init__(self, folder: Path) -> None:
        self.folder, self.done = folder, folder / "done"
        self._told: tuple[float, dict[str, Any]] = (0.0, {})
        self._cleaned, self.since = 0.0, time.time()

    def tell(self, **state: Any) -> None:
        """A sign of life, with what the panel shows."""
        now = time.time()
        if state == self._told[1] and 0 <= now - self._told[0] < EVERY:
            return
        self.folder.mkdir(parents=True, exist_ok=True)
        _put(self.folder / "status.json", {"v": V, "open": now, "since": self.since, **state})
        self._told = (now, state)
        if now - self._cleaned > 3600:
            self._cleaned = now
            self.clean()

    def close(self) -> None:
        if self._told[0]:
            (self.folder / "status.json").unlink(missing_ok=True)
            self._told = (0.0, {})

    def waiting(self) -> list[Path]:
        try:
            with os.scandir(self.folder) as it:
                return sorted(Path(e.path) for e in it if _ASKS.fullmatch(e.name) and e.is_file(follow_symlinks=False))
        except OSError:
            return []

    def take(self, heroes: set[str], but: tuple[str, ...] = ()) -> list[Request]:
        """What the panel wants, each thing once. What can't be done is answered here. `but`: kinds that have to wait."""
        out = []
        for f in self.waiting():
            rid = f.stem
            try:
                d, why = self._read(f), ""
                if d["do"] in but:
                    continue
            except _Refused as exc:
                d, why = {}, str(exc)
            except OSError:
                continue
            to = self.done / f.name
            self.done.mkdir(exist_ok=True)
            twice = to.exists()
            os.replace(f, to)
            os.utime(to)
            if twice:
                continue
            try:
                if why:
                    raise _Refused(why)
                out.append(self._checked(rid, d, heroes))
            except _Refused as exc:
                self.answer(rid, False, str(exc))
            except OSError:
                os.replace(to, f)
        return out

    @staticmethod
    def _read(f: Path) -> dict[str, Any]:
        if f.stat().st_size > LARGEST:
            raise _Refused("The studio did not understand the panel: the message is too long.")
        try:
            d = json.loads(f.read_bytes())
        except (ValueError, RecursionError):
            d = None
        if not isinstance(d, dict) or d.get("v") != V or d.get("do") not in KINDS:
            raise _Refused("This panel and the studio don't fit together. In the studio, open Settings, then \"Check My Setup\", and update the panel.")
        return d

    def _checked(self, rid: str, d: dict[str, Any], heroes: set[str]) -> Request:
        text = {k: d.get(k) or "" for k in ("hero", "part", "place")}
        if not all(isinstance(v, str) and len(v) <= 300 for v in text.values()) or not isinstance(d.get("add", False), bool):
            raise _Refused("The studio did not understand the panel.")
        if d["do"] == "stop":
            return Request(rid, "stop")
        if d["do"] == "light":
            try:
                s = map_light.check(d.get("settings"))
            except ModError as exc:
                raise _Refused(" ".join(str(exc).split())) from None
            if not isinstance(d.get("try", False), bool) or d.get("try") and s["place"] != "sandbox":
                raise _Refused("Only the Sandbox can be started from here.")
            return Request(rid, "light", place=s["place"], settings=s, try_=d.get("try", False))
        if d["do"] == "light_out":
            if text["place"] not in map_light.PLACES:
                raise _Refused("Only the Sandbox and the Hideout can be changed. The map of real matches stays as it is.")
            return Request(rid, "light_out", place=text["place"])
        if d["do"] == "areas":
            if text["place"] not in map_parts.PLACES:
                raise _Refused("The studio doesn't know this map.")
            return Request(rid, "areas", place=text["place"])
        if d["do"] == "map":
            try:
                c = map_parts.check(d.get("choice"))
            except ModError as exc:
                raise _Refused(" ".join(str(exc).split())) from None
            if not isinstance(d.get("lamps", False), bool):
                raise _Refused("The studio did not understand the panel.")
            return Request(rid, "map", place=c["place"], choice=c, lamps=d.get("lamps", False))
        if d["do"] == "stage":
            if text["place"] not in PLACES:
                raise _Refused("The studio doesn't know this map.")
            return Request(rid, "stage", place=text["place"])
        if d["do"] not in ("send", "send_anim"):
            if text["hero"] not in heroes:
                raise _Refused("The studio doesn't know this hero.")
            if d["do"] == "part" and not text["part"]:
                raise _Refused("The studio doesn't know this part.")
            return Request(rid, d["do"], text["hero"], text["part"], add=d["do"] == "hero" and d.get("add", False))
        f = self.folder / rid / "model.blend"
        if f.parent.is_symlink() or f.parent.is_junction() or f.is_symlink() or not f.is_file():
            raise _Refused("The model did not arrive in the studio. Press \"Send to Studio\" again.")
        with f.open("rb") as raw:
            if not raw.read(7).startswith(HEADS):
                raise _Refused("What arrived in the studio is not a Blender file.")
        to = f.with_name(f"{clean_name(d.get('name'))}.blend")
        os.replace(f, to)
        return Request(rid, d["do"], file=to)

    def hero_file(self, r: Request, name: str) -> Path:
        """Where a hero for the open scene goes: beside the question, so that it is cleared with it."""
        f = self.folder / r.id / f"{clean_name(name)}.blend"
        f.parent.mkdir(parents=True, exist_ok=True)
        return f

    def stage_folder(self, place: str) -> Path:
        return self.folder / "stage" / place

    def map_folder(self, place: str) -> Path:
        return self.folder / "parts" / place

    def answer(self, rid: str, ok: bool, text: str, file: str = "", **more: Any) -> None:
        try:
            _put(self.folder / f"{rid}.answer.json", {"ok": ok, "text": text, "file": file, **more})
        except OSError:
            pass

    def clean(self) -> None:
        """What is older than a day goes. Only what belongs here is touched."""
        for folder in (self.folder, self.done):
            try:
                with os.scandir(folder) as it:
                    old = [Path(e.path) for e in it if _OURS.fullmatch(e.name) and not e.is_symlink() and time.time() - e.stat(follow_symlinks=False).st_mtime > OLD]
            except OSError:
                continue
            for p in old:
                if p.is_dir():
                    shutil.rmtree(p, ignore_errors=True)
                else:
                    p.unlink(missing_ok=True)


__all__ = ["Box", "EVERY", "Request", "V", "clean_name"]
