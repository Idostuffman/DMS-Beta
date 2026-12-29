"""What the studio needs from this PC: finds it, says what a wrong folder is, and knows where to get it."""

from __future__ import annotations

import os
import re
import shutil
import string
import subprocess
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from tools import places, steam

ROOT = Path(__file__).resolve().parents[1]
LIMIT = 8.0
SKIP = {"windows", "program files", "program files (x86)", "programdata", "$recycle.bin", "system volume information", "recovery", "perflogs", "steamapps", "appdata", "node_modules", "msocache"}
PACKED = (".zip", ".7z", ".rar")


@dataclass(frozen=True)
class Program:
    key: str
    path: str
    name: str
    icon: str
    why: str
    marks: tuple[str, ...]
    needed: str = ""
    url: str = ""
    steps: tuple[str, ...] = ()
    file: bool = False


PROGRAMS = (
    Program("deadlock", "deadlock_citadel_dir", "Deadlock", "hero", "The heroes, sounds and pictures come from it", ("pak01_dir.vpk",),
            "Without Deadlock there is nothing to show or change.", "steam://install/1422450", ("Press the button. Steam opens and asks where to install it", "Wait until Steam is done, then come back here")),
    Program("csdk", "csdk_root_dir", "Deadlock CSDK", "gear", "Turns your changes into a mod the game can read", ("game/bin/win64/resourcecompiler.exe", "game/citadel"),
            "You can look around and try everything without the CSDK. You only need it to put a mod into the game.", "https://deadlockmodding.pages.dev/modding-tools/csdk-13",
            ("Press the button. The page of the Deadlock modding community opens", "Download \"Reduced CSDK 13\" there", "Unpack the file, for example into C:\\Modding. Then come back here")),
    Program("blender", "blender_exe", "Blender", "cube", "For most 3D files, such as FBX, OBJ and .blend. A plain GLB works without it. Tested with 5.2", ("blender.exe",), "", "https://www.blender.org/download/",
            ("Press the button. Blender's page opens. It is free", "Download and install it", "Come back here"), True),
    Program("sfm", "sfm_dir", "Source Filmmaker", "camera", "Only for its models and to make films with your heroes", ("game/sfm.exe",), "", "steam://install/1840", ("Press the button. Steam opens and asks where to install it. It is free", "Wait until Steam is done, then come back here")),
    Program("tf2", "tf2_dir", "Team Fortress 2", "hat", "Only for its hats and taunts", ("tf2_misc_dir.vpk",), "", "steam://install/440", ("Press the button. Steam opens and asks where to install it. It is free", "Wait until Steam is done, then come back here")),
)
BY_KEY = {p.key: p for p in PROGRAMS}


def is_it(prog: Program, path: str | Path) -> bool:
    if not str(path).strip():
        return False
    p = Path(path)
    try:
        return p.is_file() and p.suffix.lower() in (".exe", "") if prog.file else all((p / m).exists() for m in prog.marks)
    except OSError:
        return False


def _folders(p: Path) -> list[Path]:
    try:
        with os.scandir(p) as it:
            return [Path(e.path) for e in it if e.is_dir(follow_symlinks=False) and e.name.lower() not in SKIP and not e.name.startswith((".", "$"))]
    except OSError:
        return []


def _below(prog: Program, top: Path, depth: int, until: float) -> Path | None:
    """The right folder in `top` or up to `depth` levels under it, the nearest first."""
    level = [top]
    for _ in range(depth + 1):
        for p in level:
            q = p / prog.marks[0] if prog.file else p
            if is_it(prog, q):
                return q
        if time.monotonic() > until:
            return None
        level = [q for p in level for q in _folders(p) if time.monotonic() < until]
    return None


def drives() -> list[Path]:
    """The built-in and USB drives; network drives and discs can take long to answer."""
    if os.name != "nt":
        return []
    import ctypes
    return [Path(f"{c}:/") for c in string.ascii_uppercase if ctypes.windll.kernel32.GetDriveTypeW(f"{c}:\\") in (2, 3)]


def own_folders() -> list[Path]:
    """Downloads, Desktop and Documents, also when they were moved, for example to OneDrive."""
    out = [Path.home() / n for n in ("Downloads", "Desktop", "Documents")]
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
            for name in ("{374DE290-123F-4565-9164-39C4925E467B}", "Desktop", "Personal"):
                try:
                    out.append(Path(os.path.expandvars(winreg.QueryValueEx(k, name)[0])))
                except OSError:
                    continue
    except (ImportError, OSError):
        pass
    return list(dict.fromkeys(out))


def _common() -> list[Path]:
    return [lib / "steamapps" / "common" for lib in steam.libraries()]


LINK_FROM, PANEL_FROM = (4, 0), (4, 2)
_told: dict[tuple[str, int, int], tuple[int, ...] | None] = {}


def _told_key(exe: str | Path) -> tuple[str, int, int]:
    try:
        st = Path(exe).stat()
    except OSError:
        return os.path.normcase(str(exe)), 0, 0
    return os.path.normcase(str(exe)), st.st_size, st.st_mtime_ns


def _ask_blender(exe: str | Path) -> tuple[int, ...] | None:
    """The version it says it has, () when it says none, None when it does not start. Asked once for each program file."""
    key = _told_key(exe)
    if _told.get(key) is None:
        try:
            r = subprocess.run([str(exe), "--background", "--version"], capture_output=True, text=True, errors="replace", timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            m = re.search(r"Blender (\d+)\.(\d+)(?:\.(\d+))?", r.stdout)
            _told[key] = tuple(int(x) for x in m.groups() if x) if m else () if "Blender" in r.stdout else None
        except (OSError, subprocess.SubprocessError):
            _told[key] = None
    return _told[key]


def blender_version(exe: str | Path, ask: bool = True) -> tuple[int, ...]:
    """As Blender itself says it. Before it was asked, and when it does not answer, as its folder is called; (0,) when that has no number either."""
    said = _ask_blender(exe) if ask else _told.get(_told_key(exe))
    return said or tuple(int(x) for x in re.findall(r"\d+", Path(exe).parent.name)[:3]) or (0,)


def blenders() -> list[Path]:
    """Every Blender on this PC, the newest first."""
    tops = [Path(os.environ.get(k) or "C:/Program Files") / "Blender Foundation" for k in ("ProgramFiles", "ProgramFiles(x86)")] + [d / "Program Files" / "Blender Foundation" for d in drives()]
    found = [q / "blender.exe" for t in tops for q in _folders(t)] + [g / "Blender" / "blender.exe" for g in _common()]
    found += [q / "blender.exe" for t in own_folders() for p in _folders(t) if "blender" in p.name.lower() for q in (p, *_folders(p))]
    if on_path := shutil.which("blender"):
        found.append(Path(on_path))
    seen: dict[str, Path] = {}
    for f in found:
        if is_it(BY_KEY["blender"], f):
            seen.setdefault(os.path.normcase(f.resolve()), f)
    return sorted(seen.values(), key=lambda b: blender_version(b, ask=False), reverse=True)


def blender_name(p: str | Path, short: bool = False) -> str:
    """`short`: without the last number."""
    v = ".".join(str(x) for x in blender_version(p, ask=False)[:2 if short else 3])
    return f"Blender {v}" if v != "0" else "Blender from Steam" if "steamapps" in str(p).lower() else "Blender"


def blender_works(exe: str | Path) -> bool:
    return _ask_blender(exe) is not None


def blender_note(exe: str | Path) -> str:
    """What an old Blender can't do, "" when it can do everything."""
    v = blender_version(exe, ask=False)
    return f"{blender_name(exe, True)} can open your files, but \"Open in Blender\" needs 4.0 or newer." if v != (0,) and v < LINK_FROM else ""


def _best_blender() -> str:
    """The newest that starts."""
    found = blenders()
    works = {b for b in found if blender_works(b)}
    return next((str(b) for b in blenders() if b in works), str(found[0]) if found else "")


def _csdk(until: float) -> Path | None:
    prog, got, lock = BY_KEY["csdk"], [], threading.Lock()
    near = list(dict.fromkeys([ROOT.parent, *own_folders()]))

    def look(rank: int, top: Path, depth: int) -> None:
        if hit := _below(prog, top, depth, until):
            with lock:
                got.append((rank, hit))

    jobs = [threading.Thread(target=look, args=(i, t, 3), daemon=True) for i, t in enumerate(near)]
    jobs += [threading.Thread(target=look, args=(len(near) + i, d, 3), daemon=True) for i, d in enumerate(drives())]
    for j in jobs:
        j.start()
    for i, j in enumerate(jobs):
        j.join(max(0.0, until - time.monotonic()))
        if i >= len(near) - 1:
            with lock:
                if got:
                    break
    with lock:
        return min(got)[1] if got else None


def find(key: str, saved: str = "", limit: float = LIMIT) -> str:
    """Where it is, "" when it is nowhere. The saved place counts as long as it is right."""
    prog = BY_KEY[key]
    if is_it(prog, saved):
        return str(saved)
    if saved.strip() and (hit := meant(key, saved, 1)):
        return hit
    if key == "blender":
        return _best_blender()
    if key == "csdk":
        return str(_csdk(time.monotonic() + limit) or "")
    below = {"deadlock": "Deadlock/game/citadel", "sfm": "SourceFilmmaker", "tf2": "Team Fortress 2/tf"}[key]
    return next((str(g / below) for g in _common() if is_it(prog, g / below)), "")


def meant(key: str, picked: str, depth: int = 3) -> str:
    """The right folder when the one above or below it was picked, "" when it is not there."""
    prog, p = BY_KEY[key], Path(picked.strip().strip('"'))
    if is_it(prog, p):
        return str(p)
    if prog.file:
        p = p if p.is_dir() else p.parent
    for q in list(p.parents)[:4]:
        if not prog.file and is_it(prog, q):
            return str(q)
    if key == "deadlock":
        for q in (p, *list(p.parents)[:2]):
            for b in ("game/citadel", "citadel", "Deadlock/game/citadel", "common/Deadlock/game/citadel", "steamapps/common/Deadlock/game/citadel"):
                if is_it(prog, q / b):
                    return str(q / b)
    if len(p.parts) < 1 or not p.is_dir():
        return ""
    return str(_below(prog, p, depth, time.monotonic() + 4) or "")


def packed(folders: list[Path] | None = None) -> str:
    """A CSDK that was downloaded but not unpacked yet."""
    for f in folders if folders is not None else own_folders():
        try:
            for x in f.iterdir():
                if x.suffix.lower() in PACKED and "csdk" in x.name.lower():
                    return str(x)
        except OSError:
            continue
    return ""


def wrong(key: str, picked: str) -> str:
    """Why this folder is not the right one, in words for the user."""
    prog, p = BY_KEY[key], Path(picked)
    other = next((o for o in PROGRAMS if o.key != key and meant(o.key, picked, 1)), None)
    if key == "csdk" and p.is_dir() and (f := packed([p])):
        return f"{Path(f).name} is still packed. Right-click it in Windows, choose \"Extract all\", and pick the new folder."
    if key == "csdk" and not other and (p / "game" / "bin").is_dir():
        return "This looks like a CSDK, but files are missing. Unpack the download once more."
    text = f"This is {other.name}, not {prog.name}. " if other else f"{prog.name} is not in {p.name or p}. "
    return text + {"deadlock": "Pick the folder \"Deadlock\". In Steam: right-click the game, Manage, Browse local files.", "csdk": "Pick the folder you unpacked. It is called \"Reduced_CSDK_13\" and has a folder \"game\" in it.",
                   "blender": "Pick the folder Blender was installed in, or blender.exe itself.", "sfm": "Pick the folder \"SourceFilmmaker\". In Steam: right-click it, Manage, Browse local files.",
                   "tf2": "Pick the folder \"Team Fortress 2\". In Steam: right-click the game, Manage, Browse local files."}[key]


WRITES = ("content/citadel_addons", "game/citadel_addons")
_wrote: dict[str, str] = {}


def _nearest(folder: Path) -> Path:
    """The folder, or the lowest one above it that is there."""
    return next((p for p in (folder, *folder.parents) if p.is_dir()), folder)


def _try_write(folder: Path) -> str:
    """Makes a small folder with a file in it and takes both away again. "" when that went well, else why not."""
    at = folder / f"{os.environ.get('DMS_ADDON') or 'deadlock_modding_studio'}_try_{uuid.uuid4().hex[:8]}"
    why = ""
    try:
        at.mkdir()
        (at / "try.txt").write_bytes(b"try")
    except OSError as exc:
        why = _cause(folder, exc)
    for wait in (0.05, 0.3, 1.0, 0):
        try:
            (at / "try.txt").unlink(missing_ok=True)
            if at.exists():
                at.rmdir()
            break
        except OSError as exc:
            if not wait:
                return why or _cause(folder, exc)
            time.sleep(wait)
    return why


def _may_write(folder: Path) -> str:
    """The same question to Windows alone, without making anything. For the game's folder, where nothing may happen without the user."""
    if os.name != "nt":
        return "" if os.access(folder, os.W_OK) else _cause(folder, PermissionError())
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.restype = wintypes.HANDLE
    k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    h = k.CreateFileW(str(folder), 0x2 | 0x4, 0x7, None, 3, 0x02000000, None)
    if h == wintypes.HANDLE(-1).value:
        return _cause(folder, ctypes.WinError(ctypes.get_last_error()))
    k.CloseHandle(h)
    return ""


def _cause(folder: Path, exc: OSError) -> str:
    code, low = getattr(exc, "winerror", 0) or 0, f"{folder}\\".lower().replace("/", "\\")
    if code in (39, 112) or exc.errno == 28:
        return f"The drive {folder.drive or folder.anchor} is full"
    if code == 19 or exc.errno == 30:
        return "This drive is write-protected"
    if any(low.startswith(f"{(os.environ.get(k) or d).lower()}\\") for k, d in (("ProgramFiles", "c:\\program files"), ("ProgramFiles(x86)", "c:\\program files (x86)"), ("SystemRoot", "c:\\windows"))):
        return "Windows protects this folder from changes"
    if isinstance(exc, PermissionError):
        return "The folder is locked, or an antivirus program keeps the studio out"
    return f"Windows says: {exc.strerror or exc}"


def writable(folder: str | Path, again: bool = False, ask: bool = False) -> str:
    """"" when the studio can write into this folder (or make it), else the cause in a few words. What was fine is remembered until somebody looks `again`,"""
    at = _nearest(Path(folder))
    key = os.path.normcase(str(at)) + "?" * ask
    if again or _wrote.get(key) != "":
        try:
            _wrote[key] = (_may_write if ask else _try_write)(at)
        except OSError as exc:
            _wrote[key] = _cause(at, exc)
    return _wrote[key]


def home_for(away: str | Path) -> str:
    """Where the folder `away` could be moved to: writing was just tried there. "" when there is no such place."""
    away = Path(away)
    drive = [Path(f"{away.drive}/")] if away.drive[1:2] == ":" else []
    for top in dict.fromkeys([Path(os.environ.get("SystemDrive", "C:") + "/"), *drive, *drives(), Path.home()]):
        to = top / "Modding"
        if str(to).isascii() and not in_cloud(to) and to != away.parent and away not in (to, *to.parents) and top.is_dir() and not writable(to, again=True):
            return str(to)
    return ""


def in_cloud(path: str | Path) -> str:
    """"OneDrive" when the folder is kept in it."""
    p = Path(path)
    tops = [Path(v) for k in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial") if (v := os.environ.get(k))]
    return "OneDrive" if any(t == p or t in p.parents for t in tops) or any(re.fullmatch(r"onedrive( - .+)?", x, re.I) for x in p.parts) else ""


def hint(key: str, path: str) -> str:
    """Something good to know about a place that works all the same."""
    if key == "csdk" and path and in_cloud(path) and not trouble(key, path):
        to = home_for(path) or "a folder outside OneDrive"
        return f"This folder is in OneDrive, which can lock files while the studio builds. If a build fails for no clear reason, move \"{Path(path).name}\" to {to}, and pick it there."
    return ""


def _locked(why: str, folder: Path, what: str, then: str, away: Path) -> str:
    """Cause, place, and a way out that was tried."""
    return f"The studio can't write into {what}: {folder}\n{why}. Move the folder \"{away.name}\" to {home_for(away) or 'a place where you can make files yourself'}{then}"


def trouble(key: str, path: str, again: bool = False) -> str:
    """Why something that was found still can't be used. `again`: the user looks once more, so nothing remembered counts."""
    if not path:
        return ""
    p = Path(path)
    if key == "csdk" and not str(path).isascii():
        return f"Valve's tools can't work in a folder with letters like ü or é. Move \"Reduced_CSDK_13\" to {home_for(path) or 'a folder without such letters'}, and pick it there."
    if key == "csdk" and p.is_dir():
        for sub in WRITES:
            if why := writable(p / sub, again):
                return _locked(why, _nearest(p / sub), "the CSDK's folder", ", and pick it there.", p)
    if key == "deadlock" and p.is_dir() and (why := writable(p / "addons", again, ask=True)):
        return (f"The studio can't put mods into Deadlock's folder: {_nearest(p / 'addons')}\n{why}. In Steam, right-click Deadlock, choose Properties, Installed Files, and move it to another drive or library. "
                "Until then, \"Build only\" under \"More\" makes the mod as a file.")
    return ""


def own_trouble(folders: list[Path], again: bool = False) -> str:
    """The same for the folders the studio keeps the user's work in."""
    for f in folders:
        if why := writable(f, again):
            if places.OWN:
                return f"The studio can't save your work in {_nearest(Path(f))}\n{why}. If you have an antivirus program, allow the studio in it. Then start the studio again."
            return _locked(why, _nearest(Path(f)), "the folder your work is saved in", " and start the studio there.", ROOT)
    return ""


def place(path: str) -> str:
    """Where something is, in few words."""
    p = Path(path)
    for f in own_folders():
        if f == p or f in p.parents:
            return f"In {f.name}"
    return f"On drive {p.drive[0]}" if p.drive[:1].isalpha() else "On this PC"


def search(keys: list[str], saved: dict[str, str], found: Callable[[str, Any], None]) -> None:
    """Looks for each on its own thread and calls `found(key, {"path", "more"})` from there; {"path": ""} when it is not here."""
    def look(key: str) -> None:
        try:
            out = {"path": find(key, str(saved.get(BY_KEY[key].path) or "")), "more": []}
            if key == "blender":
                for b in (out["path"], *blenders()):
                    if b:
                        blender_version(b)
                out["more"] = [str(b) for b in blenders()]
            if key == "csdk" and not out["path"]:
                out["packed"] = packed()
        except Exception:  # noqa: BLE001
            out = {"path": "", "more": []}
        found(key, out)
    for k in keys:
        threading.Thread(target=look, args=(k,), daemon=True).start()


__all__ = ["PROGRAMS", "BY_KEY", "LINK_FROM", "PANEL_FROM", "Program", "blender_name", "blender_note", "blender_version", "blender_works", "blenders", "find", "hint", "home_for", "in_cloud", "is_it", "meant", "packed", "own_trouble", "place", "search", "trouble", "writable", "wrong"]
