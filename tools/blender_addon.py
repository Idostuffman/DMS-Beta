"""Puts the Deadlock panel (`blender_addon/deadlock_studio`) into the user's own Blender, and takes it out again. Only ever when the user pressed the button for it."""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from tools import setup_check

NAME = "deadlock_studio"
SOURCE = Path(__file__).resolve().parents[1] / "blender_addon" / NAME
MANIFEST = "blender_manifest.toml"
REFUSED = "Blender did not accept the panel."

_SHARED = r"""
import bpy, sys, os, json, shutil
job = json.load(open(sys.argv[sys.argv.index("--") + 1], encoding="utf-8"))
NAME, out = job["name"], {"ok": False}
P = bpy.context.preferences
if not os.path.isdir(bpy.utils.user_resource("CONFIG")): raise SystemExit("NEVER")  # its first start asks whether to take over the settings of an older version
note = os.path.join(bpy.utils.user_resource("CONFIG", create=True), NAME + ".json")

def repo():
    # (place in the list, its module) of the folder for add-ons from a file; None: there is none, or it is off
    if not hasattr(P, "extensions"): return None
    return next(((i, r.module) for i, r in enumerate(P.extensions.repos) if r.module == "user_default" and r.enabled), None)

def ext(r): return f"bl_ext.{r[1]}.{NAME}"

def drop_classic():
    # Blender's own button for this needs a window
    if NAME in P.addons: bpy.ops.preferences.addon_disable(module=NAME)
    for top in {bpy.utils.user_resource("SCRIPTS", path="addons")}:
        d = os.path.join(top, NAME) if top else ""
        if d and os.path.isfile(os.path.join(d, "blender_manifest.toml")) and not os.path.islink(d):
            shutil.rmtree(d); return True
    return False

def drop_extension(r):
    if r and os.path.isdir(os.path.join(P.extensions.repos[r[0]].directory, NAME)):
        bpy.ops.extensions.package_uninstall(repo_index=r[0], pkg_id=NAME); return True
    return False

def done(**more):
    bpy.ops.wm.save_userpref()
    json.dump({"ok": True, "note": note, **more}, open(job["out"], "w", encoding="utf-8"))
"""

_INSTALL = _SHARED + r"""
r = repo() if job["extension"] else None
json.dump({"box": job["box"]}, open(note, "w", encoding="utf-8"))
if r:
    drop_classic()
    bpy.ops.extensions.package_install_files(filepath=job["extension"], repo=r[1], enable_on_install=True, overwrite=True)
    mod = ext(r)
else:
    drop_extension(repo())
    bpy.ops.preferences.addon_install(filepath=job["classic"], overwrite=True)
    mod = NAME
    bpy.ops.preferences.addon_enable(module=mod)
if mod not in P.addons or mod not in sys.modules: raise RuntimeError("the panel was not switched on")
done(folder=os.path.dirname(os.path.abspath(sys.modules[mod].__file__)))
"""

_REMOVE = _SHARED + r"""
drop_extension(repo())
drop_classic()
if os.path.isfile(note): os.remove(note)
done()
"""


def _err(text: str) -> Exception:
    import modkit
    return modkit.ModError(text)


def version(folder: Path = SOURCE) -> str:
    """Of the panel in this folder, "" when there is none."""
    try:
        m = re.search(r'^version\s*=\s*"([^"]+)"', (folder / MANIFEST).read_text(encoding="utf-8"), re.M)
    except (OSError, UnicodeDecodeError):
        return ""
    return m[1] if m else ""


def pack(to: Path, extension: bool, box: Path | None = None) -> Path:
    """The panel as a zip that Blender takes. `extension`: for 4.2 and newer, else as before. `box`: for one that is added by hand, as nothing else tells it where the studio is."""
    to.parent.mkdir(parents=True, exist_ok=True)
    tmp = to.with_name(to.name + ".part")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(SOURCE.iterdir()):
            if f.suffix in (".py", ".toml"):
                z.write(f, f.name if extension else f"{NAME}/{f.name}")
        icons_dir = SOURCE / "icons"
        if icons_dir.is_dir():
            for f in sorted(icons_dir.glob("*.png")):
                z.write(f, f"icons/{f.name}" if extension else f"{NAME}/icons/{f.name}")
        if box:
            z.writestr("place.json" if extension else f"{NAME}/place.json", json.dumps({"box": str(box)}))
    os.replace(tmp, to)
    return to


def is_open() -> bool:
    """A window of Blender is open. When it closes, it may write its own older settings over new ones."""
    if os.name != "nt":
        return False
    import ctypes
    return bool(ctypes.windll.user32.FindWindowW("GHOST_WindowClass", None))


def _run(blender: str, code: str, job: dict[str, Any], tmp: Path) -> dict[str, Any]:
    script, jobs, out = tmp / "panel.py", tmp / "job.json", tmp / "out.json"
    script.write_text(code, encoding="utf-8")
    jobs.write_text(json.dumps({**job, "name": NAME, "out": str(out)}), encoding="utf-8")
    try:
        r = subprocess.run([blender, "--background", "--python-exit-code", "1", "--python", str(script), "--", str(jobs)], capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=180, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        raise _err(f"{REFUSED}\nIt took too long to answer.") from None
    except OSError as exc:
        raise _err(f"Blender did not start.\nChoose another version in Settings, \"Check My Setup\". ({exc})") from None
    try:
        return json.loads(out.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        if "NEVER" in r.stdout + r.stderr:
            raise _err("This Blender was never started.\nStart it once, close it again, and then add the panel.") from None
        why = [x.strip() for x in (r.stdout + r.stderr).splitlines() if re.match(r"\s*(\w*Error|\w*Exception|Error)\b", x)]
        raise _err(f"{REFUSED}\n{why[-1][:300] if why else 'It did not say why.'}") from None


def _notes(notes: Path) -> dict[str, dict[str, str]]:
    try:
        d = json.loads(notes.read_text(encoding="utf-8"))
        return {k: v for k, v in d.items() if isinstance(v, dict)}
    except (OSError, ValueError, AttributeError):
        return {}


def _keep(notes: Path, d: dict[str, dict[str, str]]) -> None:
    import modkit
    modkit.save_bytes(notes, json.dumps(d, indent=1).encode())


def installed(blender: str, notes: Path) -> str:
    """The version of the panel in this Blender, "" when the studio didn't add it or it is gone. `notes`: where the studio remembers that."""
    n = _notes(notes).get(os.path.normcase(blender)) or {}
    return version(Path(n["folder"])) if n.get("folder") else ""


def install(blender: str, box: Path, notes: Path) -> str:
    """Adds the panel, or puts the new version in place of the old one. Returns the version."""
    box.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="dms_panel_") as tmp:
        t = Path(tmp)
        new = setup_check.blender_version(blender) >= setup_check.PANEL_FROM
        got = _run(blender, _INSTALL, {"box": str(box), "extension": str(pack(t / f"{NAME}.zip", True)) if new else "", "classic": str(pack(t / f"{NAME}_classic.zip", False))}, t)
    d = _notes(notes)
    d[os.path.normcase(blender)] = {"folder": got["folder"], "note": got["note"]}
    _keep(notes, d)
    return installed(blender, notes)


def remove(blender: str, notes: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="dms_panel_") as tmp:
        _run(blender, _REMOVE, {}, Path(tmp))
    d = _notes(notes)
    d.pop(os.path.normcase(blender), None)
    _keep(notes, d)


def moved(box: Path, notes: Path) -> None:
    """The studio is in another folder than when the panel was added: the panel is told. Changes only the small file it reads that from."""
    for n in _notes(notes).values():
        f = Path(n.get("note") or "?")
        try:
            if f.is_file() and json.loads(f.read_text(encoding="utf-8")).get("box") != str(box):
                f.write_text(json.dumps({"box": str(box)}), encoding="utf-8")
        except (OSError, ValueError, AttributeError):
            continue


__all__ = ["NAME", "REFUSED", "install", "installed", "is_open", "moved", "pack", "remove", "version"]
