"""Brings the mods of an older studio folder into this one. It only copies: nothing in the old folder is changed, moved or deleted."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable

import modkit
from modkit import ModError
from tools import places, project_zip, setup_check
from tools import taunt_studio_pipeline as pipe

START = "DeadlockTauntStudio.pyw"
STUDIO = setup_check.Program("studio", "", "Deadlock Modding Studio", "", "", (START, "projects"))
LISTS = ("imports/accessories/list.json", "imports/blender/files.json", "imports/painting/paintings.json", "imports/mod_library.json")
PROGRAM_FOLDERS = {"app", "tools", "tests", "content", "dist", "release", "imports", "projects"}
OWN_TAUNTS = {"laugh", "kazotsky"}
SETTINGS = ("setup.json", "games.json", "no_start_page.txt", "blender_panel.json", "map_light.json")


def done_file() -> Path:
    return places.STATE / "moved.json"


def note(**what: Any) -> None:
    done_file().parent.mkdir(parents=True, exist_ok=True)
    done_file().write_text(json.dumps(what), encoding="utf-8")


def unfinished() -> Path | None:
    """The old folder, when bringing it in was broken off in the middle."""
    d = _read(done_file())
    old = Path(d["started"]) if isinstance(d, dict) and d.get("started") else None
    return old if old and is_studio(old) else None


def is_studio(folder: Path) -> bool:
    try:
        return setup_check.is_it(STUDIO, folder) and folder.resolve() not in (places.PROGRAM, places.HOME)
    except OSError:
        return False


def projects_in(folder: Path) -> list[Path]:
    return sorted((folder / "projects").glob("*.json"))


def has_things(folder: Path) -> bool:
    """Whether the user made anything there."""
    if projects_in(folder) or any(folder.glob("*.dts")) or any(f.is_file() for f in (folder / "imports").rglob("*")):
        return True
    m = pipe._read_manifest(folder / "taunts_manifest.json") or pipe._read_manifest(folder / "taunts_manifest.json.bak") or {}
    return any(t.get("id") not in OWN_TAUNTS for t in m.get("taunts") or [])


def _from_shortcut() -> Path | None:
    """The folder an icon on the desktop starts. The file keeps its texts as plain UTF-16."""
    for link in (places.HOME / "old_icon.lnk", *(d / "Deadlock Modding Studio.lnk" for d in setup_check.own_folders())):
        try:
            raw = link.read_bytes()
        except OSError:
            continue
        for shift in (0, 1):
            if m := re.search(r'"([A-Za-z]:\\[^"]+)\\' + re.escape(START) + '"', raw[shift:].decode("utf-16-le", errors="ignore")):
                if is_studio(Path(m[1])):
                    return Path(m[1])
    return None


def find(limit: float = 4.0) -> Path | None:
    """An older studio folder with mods in it."""
    until = time.monotonic() + limit
    if hit := _from_shortcut():
        return hit if has_things(hit) else None
    for top in dict.fromkeys([*setup_check.own_folders(), *setup_check.drives()]):
        hit = setup_check._below(STUDIO, top, 3, until)
        if hit and is_studio(hit) and has_things(hit):
            return hit
        if time.monotonic() > until:
            break
    return None


def is_open(folder: Path) -> bool:
    """Whether that studio is running: it holds its lock then."""
    file = folder / "tools" / "cache" / "studio.lock"
    try:
        f = file.open("r+b")
    except OSError:
        return file.exists()
    with f:
        if os.name == "nt":
            import msvcrt
            try:
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                return True
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
    return False


def _sum(file: Path) -> str:
    h = hashlib.sha1()
    with file.open("rb") as f:
        while part := f.read(1 << 20):
            h.update(part)
    return h.hexdigest()


def _spot(file: Path, content: str, taken: set[str]) -> tuple[Path, bool]:
    """Where something with this content goes, and whether it is there already, perhaps from an earlier time. `taken` are the places given out in this run."""
    n, out = 1, file
    while True:
        if str(out).lower() not in taken:
            if not out.exists():
                taken.add(str(out).lower())
                return out, False
            if _sum(out) == content:
                return out, True
        out, n = file.with_name(f"{file.stem} (older{f' {n}' if n > 1 else ''}){file.suffix}"), n + 1


def _scenes_elsewhere(old: Path) -> int:
    """Animations the user saved into folders of their own in there. They stay, and are only counted."""
    try:
        return sum(1 for d in old.iterdir() if d.is_dir() and d.name.lower() not in PROGRAM_FOLDERS and not d.name.startswith(".") for _f in d.rglob("*.dts"))
    except OSError:
        return 0


def bring(old: Path, log: Callable[[str], None] = lambda _t: None, stop: threading.Event | None = None) -> dict[str, int]:
    """Copy the projects, their files, the taunts and the settings. What is here already stays; an own file of the same name goes beside it as "(older)"."""
    if not is_studio(old):
        raise ModError("There is no older studio in this folder.\nPick the folder that has \"Start Deadlock Modding Studio\" in it.")
    if is_open(old):
        raise ModError("The older studio is still open.\nClose it, and then try again.")
    for left in places.HOME.glob(".moving_*"):
        shutil.rmtree(left, ignore_errors=True)
    files = [f for d in ("imports", "projects") for f in sorted((old / d).rglob("*")) if f.is_file() and f.suffix not in (".tmp", ".lock")]
    files += sorted(old.glob("*.dts"))
    if shutil.disk_usage(places.HOME).free < sum(f.stat().st_size for f in files) + 200_000_000:
        raise ModError("There is not enough space on the drive for your mods.\nMake some space, and then try again.")
    stage = places.HOME / f".moving_{uuid.uuid4().hex[:8]}"
    names: dict[str, str] = {}
    taken: set[str] = set()
    count = {"mods": 0, "files": 0, "taunts": 0, "scenes": 0, "left": _scenes_elsewhere(old), "damaged": 0}
    try:
        todo: list[tuple[Path, Path]] = []
        lists: list[tuple[Path, str]] = []
        for i, f in enumerate(files):
            if stop and stop.is_set():
                raise ModError("Stopped. Nothing was changed, and your mods are still in the old folder.")
            if i % 20 == 0:
                log(f"Copying your mods: {i + 1} of {len(files)} files")
            rel = f.relative_to(old)
            to, mine = stage / rel, places.HOME / rel
            to.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, to)
            os.chmod(to, stat.S_IREAD | stat.S_IWRITE)
            want = _sum(f)
            if _sum(to) != want:
                raise ModError(f"\"{f.name}\" could not be copied without a mistake. Nothing was changed.\nCheck the drive, and then try again.")
            if rel.as_posix() in LISTS:
                lists.append((to, rel.as_posix()))
            elif rel.parts[0] == "imports":
                spot, there = _spot(mine, want, taken)
                if spot != mine:
                    names[rel.as_posix()] = spot.relative_to(places.HOME).as_posix()
                if not there:
                    todo.append((to, spot))
            else:
                if to.suffix in (".json", ".dts"):
                    _rename(to, names, old)
                spot, there = _spot(mine, _sum(to), taken)
                if not there:
                    todo.append((to, spot))
        note(started=str(old))
        for to, mine in todo:
            mine.parent.mkdir(parents=True, exist_ok=True)
            modkit.move_into_place(to, mine)
            count["files"] += 1
            count["mods"] += mine.parent == places.HOME / "projects" and mine.suffix == ".json"
            count["scenes"] += mine.suffix == ".dts"
        for file, rel in lists:
            _merge(file, rel, names)
        count["taunts"], count["damaged"] = _taunts(old, names)
        for name in SETTINGS:
            src = old / "tools" / "cache" / "modkit" / name
            if src.is_file() and not (places.STATE / name).exists():
                shutil.copyfile(src, places.STATE / name)
        _last(old)
        note(**{"from": str(old), "when": int(time.time())})
        return count
    except OSError as exc:
        raise ModError(f"Your mods could not be copied. They are still in the old folder.\n({exc})") from None
    finally:
        shutil.rmtree(stage, ignore_errors=True)


def _rename(file: Path, names: dict[str, str], old: Path) -> None:
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
    except ValueError:
        return
    new = project_zip._walk(data, lambda _k, text: names.get(text, text))
    if file.parent.name == "recovery" and isinstance(new, dict) and new.get("path"):
        try:
            new["path"] = str(places.HOME / Path(new["path"]).resolve().relative_to(old.resolve()))
        except (OSError, ValueError, TypeError):
            pass
    if new != data:
        file.write_text(json.dumps(new, indent=1), encoding="utf-8")


def _read(file: Path) -> Any:
    try:
        return json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _merge(file: Path, rel: str, names: dict[str, str]) -> None:
    """The lists the studio keeps about imported files: theirs is added to mine, and mine wins."""
    folder = rel.rsplit("/", 1)[0] + "/"
    bare = {k[len(folder):]: v[len(folder):] for k, v in names.items() if k.startswith(folder)}

    def named(x: Any) -> Any:
        if isinstance(x, dict):
            return {bare.get(k, k): named(v) for k, v in x.items()}
        return [named(v) for v in x] if isinstance(x, list) else bare.get(x, x) if isinstance(x, str) else x

    here = places.HOME / rel
    theirs, mine = named(_read(file)), _read(here)
    if not isinstance(theirs, (dict, list)):
        return
    if type(mine) is not type(theirs):
        out = theirs
    elif isinstance(theirs, list):
        have = {r.get("key") for r in mine if isinstance(r, dict)}
        out = [*mine, *(r for r in theirs if isinstance(r, dict) and r.get("key") not in have)]
    else:
        out = {**theirs, **{k: {**theirs[k], **v} if rel.endswith("mod_library.json") and isinstance(v, dict) and isinstance(theirs.get(k), dict) else v for k, v in mine.items()}}
    if out != mine:
        here.parent.mkdir(parents=True, exist_ok=True)
        modkit.save_bytes(here, json.dumps(out, indent=1, ensure_ascii=False).encode())


def _taunts(old: Path, names: dict[str, str]) -> tuple[int, bool]:
    """How many came along, and whether the list was there but damaged."""
    file = old / "taunts_manifest.json"
    theirs = pipe._read_manifest(file) or pipe._read_manifest(old / "taunts_manifest.json.bak")
    if not theirs:
        if file.is_file():
            shutil.copyfile(file, places.HOME / "taunts_manifest (older, damaged).json")
        return 0, file.is_file()
    theirs = project_zip._walk(theirs, lambda _k, text: names.get(text, text))
    if not pipe.MANIFEST_PATH.exists():
        pipe.save_manifest(theirs)
        return len(theirs.get("taunts") or []), False
    fresh = project_zip.new_taunts(theirs.get("taunts") or [])
    m = pipe.load_manifest()
    m["taunts"] = [*(m.get("taunts") or []), *fresh]
    paths = m.setdefault("paths", {})
    for k, v in (theirs.get("paths") or {}).items():
        if v and not paths.get(k):
            paths[k] = v
    pipe.save_manifest(m)
    return len(fresh), False


def _last(old: Path) -> None:
    """The mod that was open there opens here too."""
    here = places.STATE / "last_project.txt"
    try:
        was = Path((old / "tools" / "cache" / "modkit" / "last_project.txt").read_text(encoding="utf-8").strip())
        now = places.HOME / was.resolve().relative_to(old.resolve())
    except (OSError, ValueError):
        return
    if now.is_file() and not here.exists():
        here.write_text(str(now), encoding="utf-8")
