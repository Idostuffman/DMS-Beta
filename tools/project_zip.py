"""A project to pass on or to move to another computer: one zip with the project, every file it is made from, and its taunts."""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import shutil
import time
import uuid
import zipfile
from pathlib import Path
from typing import Any, Callable, Iterator

import modkit
from tools import taunt_studio_pipeline as pipe
from modkit import ModError

INSIDE = "deadlock_mod_project.json"
FILE_KEYS = ("file", "clip", "css_file", "picture", "import_anim_path", "audio_import_path")
LARGEST = 8_000_000_000


def _prefix() -> str:
    return modkit.IMPORTS.relative_to(modkit.ROOT).as_posix() + "/"


def _walk(x: Any, change: Callable[[str, str], str], key: str = "") -> Any:
    """The same data with every text run through `change(key, text)`."""
    if isinstance(x, dict):
        return {k: _walk(v, change, str(k)) for k, v in x.items()}
    if isinstance(x, list):
        return [_walk(v, change, key) for v in x]
    return change(key, x) if isinstance(x, str) and x else x


def is_one(file: Path) -> bool:
    try:
        with zipfile.ZipFile(file) as z:
            return INSIDE in z.namelist()
    except (OSError, zipfile.BadZipFile):
        return False


def write(project: dict[str, Any], out: Path) -> list[str]:
    """Pack it. Returns the names of files that are gone and could not go along."""
    files: dict[str, Path] = {}
    gone: list[str] = []
    here = _prefix()

    def pack(key: str, text: str) -> str:
        if not text.startswith(here):
            if key not in FILE_KEYS or not modkit.import_path(text).is_file():
                return text
            text = modkit.keep_import(modkit.import_path(text))
        src = modkit.import_path(text)
        if not src.is_file():
            gone.append(src.name)
            return "imports/" + text[len(here):]
        for f in (src, *modkit.side_files(src)):
            files["imports/" + f.resolve().relative_to(modkit.IMPORTS.resolve()).as_posix()] = f
        return "imports/" + text[len(here):]

    data = copy.deepcopy(project)
    data.pop("twin", None)
    taunts = []
    if project.get("include_taunts") or any(v.get("taunts") for v in project.get("versions") or []):
        taunts = [{k: v for k, v in t.items() if not k.startswith("_")} for t in pipe.load_manifest().get("taunts") or []]
    body = {"format": 1, "project": _walk(data, pack), "taunts": _walk(taunts, pack)}
    tmp = out.with_name(out.name + ".tmp")
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr(INSIDE, json.dumps(body, indent=1))
            z.writestr("README.txt", "This is a mod to go on working on, not one to play with.\r\nOpen it in the Deadlock Mod Builder: press Open and pick this zip, or drop it onto the window.\r\n")
            for name, f in sorted(files.items()):
                z.write(f, name)
        modkit.move_into_place(tmp, out)
    except OSError as exc:
        raise ModError(f"{out.name} could not be written. Is the disk full, or is the file open in another program?\n({exc})") from None
    finally:
        tmp.unlink(missing_ok=True)
    return list(dict.fromkeys(gone))


def _repairs(f: Path, data: bytes) -> bool:
    """`f` is not what the checksum in its name says, and `data` is. (An import with files beside it lies in a folder and is not looked at.)"""
    m = re.search(r"_([0-9a-f]{8})$", f.stem)
    fits = lambda b: hashlib.sha1(b).hexdigest()[:8] == m[1]  # noqa: E731
    return bool(m and f.parent == (modkit.IMPORTS / "mods").resolve() and fits(data) and not fits(f.read_bytes()))


def read(file: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Unpack the files a shared project needs. Returns (project, its taunts); neither is stored yet."""
    here = _prefix()
    try:
        with zipfile.ZipFile(file) as z:
            body = json.loads(z.read(INSIDE))
            rows = [i for i in z.infolist() if i.filename.startswith("imports/") and not i.is_dir()]
            if sum(i.file_size for i in rows) > LARGEST:
                raise ModError(f"{file.name} is too large for a project.")
            d = body.get("project") if isinstance(body, dict) else None
            if not isinstance(d, dict) or not isinstance(d.get("edits"), list):
                raise ModError(f"{file.name} is not a project made with this studio.")
            root = (modkit.IMPORTS / "mods").resolve()
            to = {i.filename: (root / i.filename.removeprefix("imports/mods/")).resolve() for i in rows}
            if any(not n.startswith("imports/mods/") or ".." in n.split("/") or t == root or not t.is_relative_to(root) for n, t in to.items()):
                raise ModError(f"{file.name} is not a project made with this studio.")
            for i in rows:
                data = z.read(i)
                if not to[i.filename].exists() or _repairs(to[i.filename], data):
                    modkit.save_bytes(to[i.filename], data)
    except (zipfile.BadZipFile, KeyError, ValueError, RuntimeError, NotImplementedError) as exc:
        if isinstance(exc, ModError):
            raise
        raise ModError(f"{file.name} is damaged or not a project made with this studio.") from None
    except OSError as exc:
        raise ModError(f"The project could not be unpacked. Is the disk full?\n({exc})") from None
    back = lambda _k, t: here + t.removeprefix("imports/") if t.startswith("imports/") else t  # noqa: E731
    return modkit.clean_project(_walk(d, back), file), [t for t in _walk(body.get("taunts") or [], back) if isinstance(t, dict) and t.get("id")]


def new_taunts(taunts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Those the user does not have yet; one with a taken id gets another."""
    mine = {t.get("id"): t for t in pipe.load_manifest().get("taunts") or []}
    out = []
    for t in taunts:
        if t["id"] in mine:
            if {k: v for k, v in mine[t["id"]].items() if not k.startswith("_")} == t:
                continue
            t = {**t, "id": f"{t['id']}_{uuid.uuid4().hex[:4]}"}
        out.append(t)
    return out


def add_taunts(taunts: list[dict[str, Any]]) -> None:
    m = pipe.load_manifest()
    m["taunts"] = [*(m.get("taunts") or []), *taunts]
    pipe.save_manifest(m)


def missing(project: dict[str, Any]) -> list[str]:
    """Imported files the project needs and that are not there."""
    return list(dict.fromkeys(f for v in modkit.versions(project) for e in v["edits"] for f in modkit._sources(e) if f and not modkit.import_path(f).exists()))


def _under(folder: Path, most: int = 300_000) -> Iterator[Path]:
    for base, _dirs, names in os.walk(folder):
        for n in names:
            most -= 1
            if most < 0:
                return
            yield Path(base) / n


def find(wanted: list[str], folder: Path) -> int:
    """Bring missing files back from this folder. Their names are unique. How many were found."""
    todo: dict[str, list[Path]] = {}
    for w in wanted:
        to = modkit.import_path(w)
        todo.setdefault(to.name.lower(), []).append(to)
    n = 0
    try:
        for f in _under(folder):
            for to in list(todo.get(f.name.lower(), [])):
                own = to.parent != modkit.IMPORTS / "mods"
                if own and f.parent.name != to.parent.name:
                    continue
                if own:
                    shutil.copytree(f.parent, to.parent, dirs_exist_ok=True)
                else:
                    to.parent.mkdir(parents=True, exist_ok=True)
                    for p in modkit.mod_parts(f) if f.suffix.lower() == ".vpk" else [f]:
                        shutil.copy2(p, to.with_name(p.name))
                todo[f.name.lower()].remove(to)
                n += 1
    except OSError as exc:
        raise ModError(f"Not all files could be copied. Is the disk full?\n({exc})") from None
    return n


def unused(open_now: list[str], older_than: float = 3600.0) -> list[tuple[Path, int]]:
    """(file or folder, size) of imports that no project, no earlier state of one, no taunt and nothing in `open_now` names. The largest first."""
    folder = modkit.IMPORTS / "mods"
    if not folder.is_dir():
        return []
    texts = list(open_now)
    list_file = pipe.MANIFEST_PATH
    for f in [*modkit.PROJECTS.rglob("*.json"), *modkit.PROJECTS.glob("*.damaged"), list_file, list_file.with_name(list_file.name + ".bak")]:
        if f.is_file():
            texts.append(f.read_text(encoding="utf-8", errors="replace"))
    names = {n.lower() for t in texts for n in re.findall(r"mods(?:/|\\+)([^\"/\\]+)", t)}
    out = []
    for p in folder.iterdir():
        if p.name.lower() in names or time.time() - p.stat().st_mtime < older_than:
            continue
        out.append((p, sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) if p.is_dir() else p.stat().st_size))
    return sorted(out, key=lambda x: -x[1])


def _what(e: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in e.items() if k not in ("id", "on", "label", "hero")}


def _same_place(e: dict[str, Any]) -> tuple[str, str]:
    return e["type"], e.get("path") or ("" if e["type"] in ("hud", "world") else e.get("file", ""))


def differences(mine: dict[str, Any], theirs: dict[str, Any]) -> list[tuple[dict[str, Any], dict[str, Any] | None]]:
    """(their change, mine in the same place or None) for everything that is not the same in both."""
    have = {_same_place(e): e for e in mine["edits"]}
    return [(e, m) for e in theirs["edits"] if e.get("on", True) and ((m := have.get(_same_place(e))) is None or _what(m) != _what(e))]


def can_join(mine: dict[str, Any], theirs: dict[str, Any]) -> bool:
    """Both dressed the same hero, and neither brought another whole body."""
    return mine["type"] == "model" and bool(theirs.get("parts")) and theirs.get("file") in (None, "", mine.get("file"))


def shared_parts(mine: dict[str, Any], theirs: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(their parts that I do not have, their parts that I have too but that are different)"""
    have = {p.get("id"): p for p in mine.get("parts") or []}
    return [p for p in theirs["parts"] if p.get("id") not in have], [p for p in theirs["parts"] if p.get("id") in have and have[p["id"]] != p]


def joined(mine: dict[str, Any], theirs: dict[str, Any], theirs_first: bool = False) -> dict[str, Any]:
    """My hero with their parts added. `theirs_first`: a part that both have becomes as it is with them."""
    ids = {p.get("id") for p in mine.get("parts") or []}
    new = {p.get("id"): p for p in theirs["parts"]} if theirs_first else {}
    return {**mine, "parts": [*(new.get(p.get("id"), p) for p in mine.get("parts") or []), *(p for p in theirs["parts"] if p.get("id") not in ids)],
            **({"hide": hide} if (hide := list(dict.fromkeys([*(mine.get("hide") or []), *(theirs.get("hide") or [])]))) else {})}
