"""Paint on a picture in any paint program: every save shows up in the mod by itself."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QFileDialog

import modkit
from app import mod_core as core
from modkit import ModError
from tools import taunt_studio_pipeline as pipe

FOLDER = modkit.IMPORTS / "painting"
READS = (".png", ".psd", ".jpg", ".jpeg", ".tga", ".bmp", ".webp")
OWN = {".xcf": "GIMP", ".kra": "Krita", ".pdn": "Paint.NET", ".clip": "Clip Studio", ".afphoto": "Affinity", ".af": "Affinity"}
DEFAULT = "Windows default"
TRIES = 8
PROGRAMS = [("Photoshop", "Photoshop.exe", "Adobe/Adobe Photoshop*/Photoshop.exe"), ("GIMP", "gimp.exe", "GIMP*/bin/gimp-[0-9]*.exe"),
            ("Krita", "krita.exe", "Krita*/bin/krita.exe"), ("Paint.NET", "PaintDotNet.exe", "paint.net/PaintDotNet.exe"),
            ("Clip Studio Paint", "CLIPStudioPaint.exe", "CELSYS/CLIP STUDIO*/CLIP STUDIO PAINT/CLIPStudioPaint.exe"),
            ("Affinity", "Photo.exe", "Affinity/*/Photo.exe")]


def installed() -> list[tuple[str, str]]:
    """(name, program) of the paint programs on this PC."""
    import winreg
    out = []
    for name, exe, pattern in PROGRAMS:
        found = ""
        for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            try:
                found = found or winreg.QueryValue(root, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe}").strip('"')
            except OSError:
                pass
        if not os.path.isfile(found):
            hits = [f for k in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA") if (d := os.environ.get(k))
                    for f in Path(d, "Programs" if k == "LOCALAPPDATA" else "").glob(pattern) if "console" not in f.name]
            found = str(max(hits, key=lambda f: f.stat().st_mtime)) if hits else ""
        if found:
            out.append((name, found))
    paint = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WindowsApps", "mspaint.exe")
    if os.path.lexists(paint):
        out.append(("Paint", paint))
    return out


def usable(program: str) -> bool:
    return program == DEFAULT or bool(program) and os.path.lexists(program)


def choose(parent: Any) -> str:
    """Ask for the paint program; "" when cancelled."""
    found = installed()
    pick = core.ask(parent, "Paint program", "Which program do you paint with? You can change this later in Settings.",
                    [(exe, name) for name, exe in found] + [(DEFAULT, "What Windows uses to edit pictures"), ("other", "Choose another program")])
    if pick == "other":
        pick = QFileDialog.getOpenFileName(parent, "Choose your paint program", os.environ.get("ProgramFiles", ""), "Programs (*.exe)")[0]
    if pick:
        m = pipe.load_manifest()
        m.setdefault("paths", {})["paint_exe"] = pick
        pipe.save_manifest(m)
        if parent.editor:
            parent.editor.manifest.setdefault("paths", {})["paint_exe"] = pick
    return pick


def launch(program: str, file: Path) -> None:
    try:
        if program != DEFAULT:
            subprocess.Popen([program, str(file)])
            return
        try:
            os.startfile(file, "edit")
        except OSError:
            os.startfile(file)
    except OSError as exc:
        raise ModError(f"The paint program did not start. Pick another one in Settings.\nThe picture is here: {file}\n({exc})") from None


def _stamp(f: Path) -> tuple[int, int]:
    st = f.stat()
    return st.st_mtime_ns, st.st_size


@dataclass
class Link:
    file: Path
    project: str
    use: Callable[..., Any]
    read: Callable[[str], Any] | None = None
    seen: dict[Path, tuple[int, int]] = field(default_factory=dict)
    waiting: dict[Path, tuple[int, int]] = field(default_factory=dict)
    tries: int = 0
    told: bool = False

    def files(self) -> dict[Path, tuple[int, int]]:
        out = {}
        for f in self.file.parent.iterdir():
            if f.stem.lower() == self.file.stem.lower() and f.suffix.lower() in (*READS, *OWN):
                try:
                    out[f] = _stamp(f)
                except OSError:
                    pass
        return out


class PaintLink:
    """All pictures that are open in a paint program."""

    def __init__(self, win: Any) -> None:
        self.win = win
        self.links: dict[Any, Link] = {}
        self.timer = QTimer(win, interval=500)
        self.timer.timeout.connect(self._look)

    def open(self, target: Any, name: str, current: str, write: Callable[[Path], Any], use: Callable[..., Any],
             read: Callable[[str], Any] | None = None) -> None:
        """`current`: the imported picture that is used now ("" for the game's); `write` saves the picture to start from."""
        program = str((pipe.load_manifest().get("paths") or {}).get("paint_exe") or "")
        if not usable(program):
            program = choose(self.win)
        if not program:
            return
        project = self._project()
        target = (project, target)

        def work() -> tuple[Path, dict[Path, tuple[int, int]], str]:
            FOLDER.mkdir(parents=True, exist_ok=True)
            stem = re.sub(r"[^A-Za-z0-9_-]+", "_", name)[:32].strip("_") or "picture"
            notes = _notes()
            known = notes.get(str(target)) or {}
            file, fresh, other = None, False, ""
            if known.get("file"):
                new = _saved_since(known)
                old = FOLDER / known["file"]
                if known.get("used") == current:
                    file, fresh = (new, True) if new else (old if _readable(old) else None, False)
                elif new:
                    other = new.name
            if file is None:
                taken = {Path(v.get("file", "")).stem for k, v in notes.items() if k != str(target)}
                file = _same(stem, current, taken)
            if file is None:
                n = 1
                while any(FOLDER.glob(f"{stem}_{n}.*")):
                    n += 1
                file = FOLDER / f"{stem}_{n}.png"
                write(file)
            seen = Link(file, project, use, read).files()
            if fresh:
                seen.pop(file, None)
            else:
                _note(target, file, current)
            return file, seen, other

        def ok(out: tuple[Path, dict[Path, tuple[int, int]], str]) -> None:
            if project != self._project():
                return
            file, seen, other = out
            for k in [k for k, x in self.links.items() if k == target or x.file.stem == file.stem]:
                del self.links[k]
            self.links[target] = Link(file, project, use, read, seen)
            self.timer.start()
            launch(program, file)
            self.win.say(f"Paint on {file.name} and save it (Ctrl+S). Every save shows up here by itself." + (
                f"\n{other} is newer, but it goes on from a picture that is no longer used. To take it, press Replace and pick it in {FOLDER}." if other else ""))

        self.win.jobs.run(("paint", target), work, ok, busy="Opening the picture")

    def _project(self) -> str:
        return self.win.project_tag()["id"] or self.win.project_tag()["name"]

    def _look(self) -> None:
        if not self.links:
            self.timer.stop()
        for key, link in list(self.links.items()):
            try:
                now = link.files()
            except OSError:
                continue
            fresh = {f: s for f, s in now.items() if link.seen.get(f) != s}
            steady = [f for f, s in fresh.items() if link.waiting.get(f) == s]
            link.waiting = fresh
            if link.project != self._project():
                if steady and not link.told:
                    link.told = True
                    self.win.say(f"{link.file.name} belongs to another mod. What you saved is used there once you open that mod.")
                continue
            link.told = False
            for f in [f for f in steady if f.suffix.lower() in OWN]:
                if f not in link.seen:
                    self.win.say(f"{f.name} can only be read by {OWN[f.suffix.lower()]}. Export it as {link.file.name} into the same folder to see it here.")
                link.seen[f] = fresh[f]
                steady.remove(f)
            if steady and not self.win.jobs.has(("painted", key)):
                self._take(key, link, sorted(steady, key=lambda f: -fresh[f][0]), fresh)

    def _take(self, key: Any, link: Link, files: list[Path], stamps: dict[Path, tuple[int, int]]) -> None:
        """Use the newest of these saved files that can be read."""
        def work() -> tuple[Path, str, Any]:
            file = next((f for f in files if _readable(f)), files[0])
            modkit.open_picture(file).close()
            kept = modkit.keep_import(file)
            if _stamp(file) != stamps[file]:
                raise ModError(f"{file.name} is still being saved.")
            found = None
            if link.read:
                try:
                    found = link.read(kept)
                except ModError as exc:
                    found = exc
            return file, kept, found

        def ok(out: tuple[Path, str, Any]) -> None:
            file, kept, found = out
            link.seen.update(stamps)
            link.tries = 0
            if link.project == self._project():
                if isinstance(found, ModError):
                    self.win.error(found)
                    used = False
                else:
                    used = link.use(kept, found) if link.read else link.use(kept)
                if file.suffix.lower() in READS:
                    _note(key, file, kept if used is not False else (_notes().get(str(key)) or {}).get("used", ""))
            else:
                for f in stamps:
                    link.seen.pop(f, None)

        def fail(exc: BaseException) -> None:
            link.tries += 1
            if isinstance(exc, modkit.Locked):
                if link.tries == TRIES:
                    self.win.say(f"{files[0].name} is still held by another program, maybe the one you paint with. What you saved shows up here as soon as it lets go.")
                return
            if link.tries >= TRIES:
                link.seen.update(stamps)
                link.tries = 0
                self.win.error(exc)

        self.win.jobs.run(("painted", key), work, ok, fail)


def _hash(f: Path) -> str:
    return hashlib.sha1(f.read_bytes()).hexdigest()[:8]


def _readable(f: Path) -> bool:
    try:
        modkit.open_picture(f).close()
        return True
    except (ModError, OSError, ValueError):
        return False


def _versions(name: str) -> dict[str, str]:
    """Every readable kind of this painting (.png, .psd and so on) and what is in it now."""
    return {f.name: _hash(f) for f in FOLDER.iterdir() if f.stem.lower() == Path(name).stem.lower() and f.suffix.lower() in READS}


def _saved_since(known: dict[str, Any]) -> Path | None:
    """The newest file of a noted painting that has changed since."""
    before = known.get("all") or {known["file"]: known.get("hash")}
    new = [FOLDER / n for n, h in _versions(known["file"]).items() if before.get(n) != h]
    return next((f for f in sorted(new, key=lambda f: -f.stat().st_mtime) if _readable(f)), None)


def _notes() -> dict[str, dict[str, Any]]:
    """Which painting belongs to which picture, also after a restart."""
    try:
        return json.loads((FOLDER / "paintings.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _note(key: Any, file: Path, used: str) -> None:
    """`used`: the picture in the mod that this painting stands for."""
    try:
        modkit.save_bytes(FOLDER / "paintings.json", json.dumps({**_notes(), str(key): {"file": file.name, "used": used, "all": _versions(file.name)}}, indent=1).encode())
    except OSError:
        pass


def _same(stem: str, current: str, taken: set[str]) -> Path | None:
    """The painting the picture in use was saved from, so that its layers are at hand again. `taken`: those that belong to other pictures or mods."""
    m = re.search(r"_([0-9a-f]{8})$", Path(current).stem) if current else None
    if not m:
        return None
    for f in sorted(FOLDER.iterdir(), key=lambda f: -f.stat().st_mtime):
        if f.stem not in taken and f.suffix.lower() in READS and re.fullmatch(rf"{re.escape(stem)}_\d+", f.stem) and hashlib.sha1(f.read_bytes()).hexdigest()[:8] == m[1]:
            return f
    return None
