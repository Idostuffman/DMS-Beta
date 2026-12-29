"""Projects: making, saving, opening and naming them, their versions, their edits and the files imported into them."""

from __future__ import annotations

import hashlib
import json
import re
import time
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import unquote
from tools import taunt_studio_pipeline as pipe
from typing import TYPE_CHECKING
from kit_base import CACHE, IMPORTS, MARKER, ModError, PROJECTS, ROOT, disk_full, save_bytes
from kit_vpk import mod_parts

if TYPE_CHECKING:
    from kit_game import Game


def merged(project: dict[str, Any]) -> list[dict[str, Any]]:
    """The merged mods that are on. They lie under all of the user's own changes, wherever they stand in the list."""
    return [{k: e[k] for k in ("file", "moves") if e.get(k)} for e in project["edits"] if e["type"] == "vpk" and e.get("on", True)]


ADDITIVE = "The game adds this animation on top of another one (aiming, flinching, breathing), so it can't be shown, edited or replaced on its own. Pick another one."
EDIT_NAMES = {"material": "Skin", "image": "Picture", "model": "Model", "animation": "Animation", "sound": "Sound", "soundevent": "Sound", "file": "File", "vpk": "Mod file", "effect": "Effects", "hud": "Menus and HUD", "world": "Map and Hideout", "text": "Game text"}


def new_project(name: str = "My Mod") -> dict[str, Any]:
    return {"version": 1, "id": uuid.uuid4().hex[:12], "name": name, "author": "", "include_taunts": False, "edits": []}


def load_project(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        assert isinstance(data["edits"], list)
    except (OSError, ValueError, KeyError, AssertionError, TypeError):
        raise ModError(f"{path.name} is not a mod project.") from None
    return clean_project(data, path)


def clean_project(data: dict[str, Any], path: Path) -> dict[str, Any]:
    """Without damaged entries, and with everything a project has to have."""
    data["edits"] = [e for e in data["edits"] if usable(e)]
    if data.get("versions") is not None:
        rows = [v for v in data["versions"] if isinstance(v, dict) and v.get("id") and isinstance(v.get("edits"), list)] if isinstance(data["versions"], list) else []
        data["versions"] = [{**v, "name": str(v.get("name") or "Version"), "edits": [e for e in v["edits"] if usable(e)]} for v in rows]
        if data.get("version_id") not in [v["id"] for v in rows]:
            data.pop("versions")
            data.pop("version_id", None)
    old = hashlib.sha1(str(path.resolve()).lower().encode()).hexdigest()[:12]
    return {**new_project(), "id": old, **data}


def versions(project: dict[str, Any]) -> list[dict[str, Any]]:
    """Every version of a mod (such as the red and the blue one) as a project of its own. The open one's changes are the project's `edits`."""
    rows = project.get("versions") or []
    rest = {k: v for k, v in project.items() if k not in ("versions", "version_id")}
    if len(rows) < 2:
        return [rest]
    return [{**rest, "name": f"{project['name']} - {v['name']}", "version": 1, "version_of": v["id"], **({} if v["id"] == project["version_id"] else {"edits": v["edits"], "include_taunts": bool(v.get("taunts"))})} for v in rows]


def open_version(project: dict[str, Any]) -> dict[str, Any]:
    """The version that is open, with its name in the mod's."""
    rows = project.get("versions") or []
    return versions(project)[[v["id"] for v in rows].index(project["version_id"])] if len(rows) > 1 else versions(project)[0]


def usable(e: Any) -> bool:
    """False for damaged or unknown entries in a hand-edited project."""
    if not isinstance(e, dict) or e.get("type") not in EDIT_NAMES or not isinstance(e.get("path" if e["type"] != "vpk" else "file"), str):
        return False
    if e["type"] == "soundevent":
        snd = e.get("sounds") or []
        return e["path"].count("#") == 2 and (bool(e.get("mute")) or isinstance(snd, list) and bool(snd) and all(isinstance(s, dict) and usable({**s, "type": "sound", "path": ""}) for s in snd))
    if e["type"] == "effect" and "/" not in e["path"]:
        return False
    if e["type"] == "sound" and not all(isinstance(e.get(k, 0), (int, float)) for k in ("volume", "start", "end")):
        return False
    if e["type"] == "text":
        return isinstance(e.get("changes"), dict)
    if e["type"] in ("sound", "file") and not isinstance(e.get("file"), str) and not (e["type"] == "sound" and e.get("mute")) or e["type"] == "animation" and not (e.get("file") or e.get("taunt") or e.get("clip")):
        return False
    if e["type"] == "effect" and not (isinstance(e.get("motion") or {}, dict) and all(isinstance(v, (int, float)) for v in (e.get("motion") or {}).values())):
        return False
    c = e.get("color") or {}
    return isinstance(c, dict) and bool(re.fullmatch(r"#[0-9a-fA-F]{6}", str(c.get("tint", "#ffffff"))))


def save_project(project: dict[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        _keep_copy(path)
    except OSError:
        pass
    save_bytes(path, json.dumps(project, indent=2).encode("utf-8"), sure=True)


COPIES, COPY_EVERY = 5, 3600.0


def _copy_files(path: Path) -> list[Path]:
    """The earlier states kept of a project file, the newest first."""
    away = "" if path.parent.resolve() == PROJECTS.resolve() else "_" + hashlib.sha1(str(path.parent.resolve()).lower().encode()).hexdigest()[:6]
    found = re.compile(re.escape(path.stem + away) + r"\.(\d{10})\.json")
    folder = PROJECTS / "backup"
    return sorted((f for f in folder.glob("*.json") if found.fullmatch(f.name)), key=lambda f: f.name, reverse=True) if folder.is_dir() else []


def _copy_name(path: Path, when: int) -> Path:
    away = "" if path.parent.resolve() == PROJECTS.resolve() else "_" + hashlib.sha1(str(path.parent.resolve()).lower().encode()).hexdigest()[:6]
    return PROJECTS / "backup" / f"{path.stem}{away}.{when}.json"


def _keep_copy(path: Path, always: bool = False) -> None:
    """Before a project file is written over: what it held, at most once an hour."""
    if not path.exists():
        return
    old, now = _copy_files(path), int(time.time())
    if old and not always and now - int(old[0].name.split(".")[-2]) < COPY_EVERY:
        return
    data = path.read_bytes()
    try:
        d = json.loads(data.decode("utf-8-sig"))
        if not (d["edits"] or d.get("versions") or d.get("include_taunts")):
            return
    except (ValueError, KeyError, TypeError):
        return
    save_bytes(_copy_name(path, now), data)
    for f in old[COPIES - 1:]:
        f.unlink(missing_ok=True)


def project_copies(path: Path) -> list[tuple[float, Path]]:
    """(when it was kept, file) of the earlier states of a project that can still be read, the newest first."""
    out = []
    for f in _copy_files(path):
        try:
            load_project(f)
            out.append((float(f.name.split(".")[-2]), f))
        except ModError:
            continue
    return out


def move_copies(old: Path, new: Path) -> None:
    """The project was renamed, and its earlier states go along."""
    for f in _copy_files(old):
        try:
            f.replace(_copy_name(new, int(f.name.split(".")[-2])))
        except OSError:
            pass


_IDS: dict[str, tuple[int, int, str]] = {}


def project_files() -> dict[str, list[Path]]:
    """id -> project files in the studio's folder, the newest first. More than one: copies of the same mod."""
    out: dict[str, list[Path]] = {}
    for p in sorted(PROJECTS.glob("*.json"), key=lambda p: -p.stat().st_mtime):
        try:
            st = p.stat()
            if (known := _IDS.get(str(p))) is None or known[:2] != (st.st_mtime_ns, st.st_size):
                known = _IDS[str(p)] = (st.st_mtime_ns, st.st_size, str(load_project(p)["id"]))
            out.setdefault(known[2], []).append(p)
        except (ModError, OSError, KeyError):
            continue
    return out


def find_edit(project: dict[str, Any], kind: str, path: str) -> dict[str, Any] | None:
    return next((e for e in project["edits"] if e["type"] == kind and e.get("path") == path), None)


def find_edit_id(project: dict[str, Any], key: str) -> dict[str, Any] | None:
    return next((e for e in project["edits"] if e.get("id") == key), None)


def put_edit(project: dict[str, Any], edit: dict[str, Any]) -> dict[str, Any]:
    """Add an edit, or replace the one that already changes the same file."""
    edit.setdefault("id", uuid.uuid4().hex[:8])
    edit.setdefault("on", True)
    old = find_edit(project, edit["type"], edit.get("path", "")) if edit.get("path") else None
    if old:
        edit["id"] = old["id"]
        project["edits"][project["edits"].index(old)] = edit
    else:
        project["edits"].append(edit)
    return edit


def mod_name(src: Path, inside: dict[str, bytes]) -> str:
    """What a finished mod is called. The files themselves are mostly named pak50_dir."""
    try:
        d = json.loads(inside[MARKER])
        if name := str(d.get("name") or "").strip():
            return name + (f" (by {who})" if (who := str(d.get("author") or "").strip()) else "")
    except (KeyError, ValueError, AttributeError):
        pass
    return f"{src.parent.name}, {src.stem}" if re.fullmatch(r"pak\d+_dir", src.stem, re.I) and src.parent.name else src.stem


def mods_in_zip(src: Path) -> list[str]:
    """Without the further pieces of a mod that comes in several."""
    import zipfile
    try:
        with zipfile.ZipFile(src) as z:
            names = [i.filename for i in z.infolist() if i.filename.lower().endswith(".vpk") and not i.is_dir()]
        whole = {n.lower() for n in names}
        return [n for n in names if re.sub(r"_\d{3}\.vpk$", "_dir.vpk", n.lower()) == n.lower() or re.sub(r"_\d{3}\.vpk$", "_dir.vpk", n.lower()) not in whole]
    except (OSError, zipfile.BadZipFile):
        raise ModError(f"{src.name} could not be opened. Download it again, or unpack it and add the .vpk that is in it.") from None


def out_of_zip(src: Path, name: str) -> Path:
    """One mod file of a zip, in the working files."""
    import zipfile
    try:
        with zipfile.ZipFile(src) as z:
            if z.getinfo(name).file_size > 4_000_000_000:
                raise ModError(f"{Path(name).name} is too large for a mod file.")
            data = z.read(name)
            stem = re.sub(r"_dir\.vpk$", "", name, flags=re.I)
            more = {i.filename[-8:].lower(): z.read(i) for i in z.infolist() if stem != name and re.fullmatch(re.escape(stem) + r"_\d{3}\.vpk", i.filename, re.I) and i.file_size < 4_000_000_000}
    except (OSError, KeyError, RuntimeError, NotImplementedError, zipfile.BadZipFile):
        raise ModError(f"{Path(name).name} could not be taken out of {src.name}. Unpack the zip and add the .vpk that is in it.") from None
    out = CACHE / "unzipped" / hashlib.sha1(data).hexdigest()[:16] / (Path(name).name if Path(name).stem.lower()[:3] != "pak" else f"{file_name(src.stem)}{'_dir' if more else ''}.vpk")
    for end, piece in more.items():
        save_bytes(out.with_name(re.sub(r"_dir\.vpk$", "", out.name, flags=re.I) + end), piece)
    save_bytes(out, data)
    return out


def side_files(src: Path) -> list[Path]:
    """Files a .gltf or .obj needs next to it (geometry, material and texture files)."""
    ext, names = src.suffix.lower(), []
    if ext == ".vpk":
        return [p.resolve() for p in mod_parts(src)[1:]]
    if ext == ".gltf":
        try:
            doc = json.loads(src.read_text(encoding="utf-8-sig"))
        except ValueError:
            return []
        names = [unquote(x["uri"]) for k in ("buffers", "images") for x in doc.get(k, []) if not x.get("uri", "data:").startswith("data:")]
    elif ext == ".obj":
        with src.open(encoding="utf-8", errors="replace") as f:
            libs = [ln.split(None, 1)[1].strip() for ln in f if ln.startswith("mtllib ")]
        for lib in libs:
            names.append(lib)
            if (src.parent / lib).is_file():
                for ln in (src.parent / lib).read_text(encoding="utf-8", errors="replace").splitlines():
                    if ln.strip().lower().startswith(("map_", "bump", "norm", "disp", "refl")):
                        words = ln.split()[1:]
                        rest = [ln.strip().split(None, k + 1)[-1] for k in range(len(words))]
                        names.append(next((r for r in rest if (src.parent / r.replace("\\", "/")).is_file()), rest[-1] if rest else ""))
    root = src.parent.resolve()
    found = [(root / n.replace("\\", "/")).resolve() for n in names if n]
    found = [f if f.is_file() else root / f.name for f in found]
    return [f for f in dict.fromkeys(found) if f.is_file() and f.is_relative_to(root)]


def blender_exe() -> str:
    return str((pipe.load_manifest().get("paths") or {}).get("blender_exe") or "")


def keep_import(path: str | Path, name: str = "") -> str:
    """Copy a picked file into the project, so the mod still builds after the original is moved."""
    src = Path(path)
    if not src.is_file():
        raise ModError(f"{src} does not exist.")
    sides = side_files(src)
    h = hashlib.sha1(b"".join(f.read_bytes() for f in [src, *sides])).hexdigest()[:8]
    name = f"{re.sub(r'[^A-Za-z0-9_-]+', '_', name or src.stem)[:40]}_{h}"
    dst = IMPORTS / "mods" / (f"{name}/{src.name}" if sides else name + src.suffix.lower())
    if not dst.exists():
        try:
            for f in sides:
                save_bytes(dst.parent / f.relative_to(src.parent.resolve()), f.read_bytes())
            save_bytes(dst, src.read_bytes())
        except OSError as exc:
            why = "The disk is full. Make some room and do it again." if disk_full(exc) else f"Look whether the folder {dst.parent} is locked, and whether the file is open in another program. Then do it again.\n({exc})"
            raise ModError(f"{src.name} could not be copied into your mod.\n{why}") from None
    return dst.relative_to(ROOT).as_posix()


def import_path(rel: str) -> Path:
    """Where an imported file should be, whether it is there or not."""
    p = Path(rel)
    return p if p.is_absolute() else ROOT / p


def source_path(rel: str) -> Path:
    p = import_path(rel)
    if not p.exists():
        raise ModError(f"The imported file {p.name} is missing. Import it again.")
    return p


def describe(e: dict[str, Any], game: Game | None = None) -> str:
    if e["type"] in ("hud", "world"):
        return EDIT_NAMES[e["type"]]
    name = e.get("label") or Path(e.get("path") or e.get("file", "")).name.split(".")[0]
    return f"{EDIT_NAMES[e['type']]}: {name}"


def file_name(name: str) -> str:
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "", name).strip(" .") or "mod"
