"""Shared by the mod window and its pages: background jobs, the open project, plain names, and small dialogs."""

from __future__ import annotations

import copy
import itertools
import json
import re
import threading
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterator

import numpy as np
from PIL import Image
from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QDialog, QFileDialog, QInputDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout

import game_text
import hud
import modkit
import world
from modkit import ModError
from tools import places

APP_NAME = "Deadlock Modding Studio"
LAST_PROJECT = places.STATE / "last_project.txt"
PICTURES = "Pictures (*.png *.jpg *.jpeg *.tga *.bmp *.psd *.webp *.gif *.svg)"
FONTS = "Fonts (*.ttf *.otf)"
FONT_EXT = (".ttf", ".otf")
CSS_FILES = "Panorama stylesheets (*.css)"
CSS_EXT = (".css",)
MODELS = "3D models (*.glb *.gltf *.fbx *.obj *.blend *.stl *.ply *.smd *.dmx)"
MOTIONS = "Animations (*.fbx *.glb *.gltf *.bvh *.smd *.dmx *.blend)"
PICTURE_EXT, MODEL_EXT = (tuple(x[1:] for x in t[t.index("(") + 1:-1].split()) for t in (PICTURES, MODELS))
AUDIO_EXT = (".wav", ".mp3", ".ogg", ".oga", ".opus", ".flac", ".m4a", ".aac", ".wma", ".aif", ".aiff", ".mp4", ".webm", ".mkv", ".mov")
SOUNDS = f"Sounds ({' '.join('*' + e for e in AUDIO_EXT)})"


class SafeGame(modkit.Game):
    """The engine's Game, but two threads can ask for the same file without tripping over each other."""

    def __init__(self) -> None:
        self._locks: dict[str, Any] = {}
        self._guard = threading.Lock()
        self._kinds: dict[str, bool] | None = None
        super().__init__()

    def _lock(self, key: str) -> Any:
        with self._guard:
            return self._locks.setdefault(key, threading.RLock())

    def loose(self, rel: str) -> Path:
        with self._lock("loose " + rel):
            return super().loose(rel)

    def decompile(self, rel: str) -> Path:
        with self._lock("src " + rel):
            return super().decompile(rel)

    def texture_png(self, rel: str) -> Path:
        with self._lock("png " + rel):
            return super().texture_png(rel)

    def skeleton(self, vnmskel: str) -> list[dict[str, Any]]:
        with self._lock("skel " + vnmskel):
            return super().skeleton(vnmskel)

    def heroes(self) -> list[dict[str, Any]]:
        with self._lock("heroes"):
            return super().heroes()

    def forms(self) -> list[dict[str, Any]]:
        with self._lock("forms"):
            return super().forms()

    def objects(self) -> list[dict[str, Any]]:
        with self._lock("objects"):
            return super().objects()

    def users(self) -> dict[str, dict[str, set[str]]]:
        with self._lock("users"):
            return super().users()

    def sounds(self) -> Any:
        with self._lock("sounds"):
            return super().sounds()

    def clips(self, hero: dict[str, Any]) -> list[str]:
        with self._lock("clips " + hero["id"]):
            return super().clips(hero)

    def additive(self, rel: str) -> bool:
        """Whether the game adds this clip on top of another one. Quicker than modkit.clip_info, which decompiles it."""
        with self._lock("kinds"):
            if self._kinds is None:
                f = self.cache / "dms_clip_kinds.json"
                try:
                    self._kinds = json.loads(f.read_text())
                except (OSError, ValueError):
                    self._kinds = {}
        if rel not in self._kinds:
            found = re.search(r"m_bIsAdditive\s*=\s*(true|false)", self._cli("-i", str(self.loose(rel)), "-b", "DATA"))
            self._kinds[rel] = bool(found and found[1] == "true")
        return self._kinds[rel]

    def save_kinds(self) -> None:
        if self._kinds:
            with self._lock("kinds"):
                (self.cache / "dms_clip_kinds.json").write_text(json.dumps(dict(self._kinds)))


class Jobs(QObject):
    """Slow work off the window's thread. A newer job with the same key replaces the older one, whose result is dropped."""

    _finished = Signal(object)
    busy_changed = Signal(str)
    KEEPS = ("import", "wear", "part model", "own accessory", "copy look", "try", "print")

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._pool = ThreadPoolExecutor(3, "dms")
        self._light = ThreadPoolExecutor(2, "dms_light")
        self._idle = ThreadPoolExecutor(1, "dms_idle")
        self._ids = itertools.count(1)
        self._current: dict[Any, int] = {}
        self._busy: dict[Any, str] = {}
        self._waiting: dict[Any, Any] = {}
        self._finished.connect(self._deliver)
        self.on_error: Callable[[BaseException], None] = lambda _e: None
        self._closed = False
        self._marks: dict[int, Any] = {}
        self.owner: Callable[[], Any] = lambda: None
        self.hand_over: Callable[[Any, Any, Callable[[], None], bool], None] = lambda _mark, _key, go, _failed: go()

    def _slot(self, key: Any) -> Any:
        """The same file picked in another version, or in another mod, is a job of its own."""
        words = key if isinstance(key, tuple) else (key,)
        if key in self._current or words[0] not in self.KEEPS or (mark := self.owner()) is None:
            return key
        return (*words, "in", mark["id"], mark["version"])

    def run(self, key: Any, fn: Callable[[], Any], ok: Callable[[Any], None], fail: Callable[[BaseException], None] | None = None,
            busy: str = "", light: bool = False, idle: bool = False) -> None:
        if self._closed:
            return
        name, key = key, self._slot(key)
        self._waiting.pop(key, None)
        token = self._current[key] = next(self._ids)
        if (name[0] if isinstance(name, tuple) else name) in self.KEEPS and (mark := self.owner()) is not None:
            self._marks[token] = (mark, name)
        self._busy.pop(key, None)
        if busy:
            self._busy[key] = busy
        self.busy_changed.emit(self.busy_text())

        def work() -> None:
            if self._current.get(key) != token:
                return
            try:
                out: tuple[Any, ...] = (key, token, ok, fn(), None)
            except Exception as exc:
                out = (key, token, fail or self.on_error, None, exc)
            try:
                self._finished.emit(out)
            except RuntimeError:
                pass

        (self._idle if idle else self._light if light else self._pool).submit(work)

    def run_live(self, key: Any, fn: Callable[[], Any], ok: Callable[[Any], None], fail: Callable[[BaseException], None] | None = None) -> None:
        """For slider drags: the running job finishes and is shown, then the newest value follows. `run` alone would drop every"""
        if key in self._current and key in self._waiting:
            self._waiting[key] = (fn, ok, fail)
            return

        def then(call: Callable[[Any], None]) -> Callable[[Any], None]:
            def go(result: Any) -> None:
                waiting = self._waiting.pop(key, None)
                call(result)
                if waiting and key not in self._current:
                    self.run_live(key, *waiting)
            return go

        self.run(key, fn, then(ok), then(fail or self.on_error))
        self._waiting[key] = None

    def _deliver(self, out: tuple[Any, ...]) -> None:
        key, token, call, result, exc = out
        mark, name = self._marks.pop(token, (None, key))
        if self._current.get(key) != token:
            return
        del self._current[key]
        self._busy.pop(key, None)
        self.busy_changed.emit(self.busy_text())
        go = lambda: call(exc if exc is not None else result)  # noqa: E731
        self.hand_over(mark, name, go, exc is not None) if mark is not None else go()

    def has(self, key: Any) -> bool:
        """Still on its way."""
        return self._slot(key) in self._current

    def storing(self) -> bool:
        """Something is still being read that will be stored in the project."""
        return any((k[0] if isinstance(k, tuple) else k) in self.KEEPS for k in self._current)

    def under_way(self, kind: str) -> list[Any]:
        return [k for k in self._current if isinstance(k, tuple) and k[0] == kind]

    def cancel(self, key: Any) -> None:
        key = self._slot(key)
        self._current.pop(key, None)
        self._waiting.pop(key, None)
        if self._busy.pop(key, None):
            self.busy_changed.emit(self.busy_text())

    def busy_text(self) -> str:
        return next(reversed(self._busy.values()), "")

    def idle(self) -> bool:
        return not self._current

    def close(self) -> None:
        self._closed = True
        self._current.clear()
        self._busy.clear()
        for p in (self._pool, self._light, self._idle):
            p.shutdown(wait=False, cancel_futures=True)


def changed_colors(color: dict[str, Any] | None) -> dict[str, Any]:
    """Only the values that differ from the defaults; a tint colour without strength does nothing."""
    d = modkit.COLOR_DEFAULTS
    out = {k: v for k, v in (color or {}).items() if k in d and v != d[k]}
    if not out.get("tint_amount"):
        out.pop("tint", None)
    elif "tint" not in out:
        out["tint"] = d["tint"]
    return out


def tidy(e: dict[str, Any]) -> dict[str, Any] | None:
    """The edit without default values, or None when nothing is left of it."""
    keep_color = e["type"] == "effect" and (e.get("color") or {}).get("own")
    e = {**e, "color": changed_colors(e.get("color")) or ({"own": True} if keep_color else {})}
    if e.get("motion"):
        m = {k: round(float(v), 3) for k, v in e["motion"].items() if k != "own" and abs(v - 1) > 1e-3}
        e["motion"] = m or ({"own": True} if e["motion"].get("own") else {})
    e = {k: v for k, v in e.items() if v not in (None, False, {}, [], "") or k in ("cloth", "on", "volume")}
    keep = {"material": ("color", "textures", "settings"), "image": ("file", "color"), "model": ("file", "hide", "parts"),
            "animation": ("file", "taunt", "clip"), "sound": ("file", "mute"), "soundevent": ("sounds", "mute"), "file": ("file",), "vpk": ("file",), "effect": ("color", "motion"),
            "hud": ("screen", "health", "file", "cross", "colors", "fonts", "font_files", "css", "css_file"), "world": ("light", "sky", "textures"), "text": ("changes",)}[e["type"]]
    return e if any(e.get(k) for k in keep) else None


class Studio(QObject):
    """The project that is open. Every change goes through `put`, which also saves it."""

    changed = Signal(str, str)
    title_changed = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.project = modkit.new_project()
        self.path: Path | None = None
        self.dirty = False
        self._past: list[dict[str, Any]] = []
        self._future: list[dict[str, Any]] = []
        self._now = self._snapshot({})
        self._holding = False
        self._gone: set[str] = set()
        self._shelf: dict[str, tuple[list[Any], list[Any]]] = {}
        self.on_error: Callable[[BaseException], None] = lambda _e: None
        self.failed = False
        self._timer = QTimer(self, singleShot=True)
        self._timer.timeout.connect(self.autosave)

    @property
    def edits(self) -> list[dict[str, Any]]:
        return self.project["edits"]

    def edit(self, kind: str, path: str) -> dict[str, Any]:
        """A copy of the edit on this file, or an empty one."""
        return copy.deepcopy(modkit.find_edit(self.project, kind, path) or {"type": kind, "path": path})

    def has(self, kind: str, path: str) -> bool:
        return modkit.find_edit(self.project, kind, path) is not None

    def put(self, edit: dict[str, Any]) -> dict[str, Any] | None:
        """Store an edit and switch it on. One that is back at its defaults leaves the project."""
        kind, path = edit["type"], edit.get("path", "")
        clean = tidy(edit)
        if clean:
            clean["on"] = True
            clean = modkit.put_edit(self.project, clean)
        else:
            old = modkit.find_edit(self.project, kind, path)
            if not old:
                return None
            self.edits.remove(old)
        self.touch(kind, path)
        return clean

    def put_all(self, edits: list[dict[str, Any]]) -> None:
        """Several edits as one change; `touch` has to follow."""
        self.blockSignals(True)
        try:
            with self.one_step():
                for e in edits:
                    self.put(e)
        finally:
            self.blockSignals(False)


    @property
    def versions(self) -> list[dict[str, Any]]:
        return self.project.get("versions") or []

    def _shelve(self) -> None:
        """The open version's changes go to its place in the list."""
        v = next(v for v in self.versions if v["id"] == self.project["version_id"])
        v["edits"], v["taunts"] = copy.deepcopy(self.edits), bool(self.project.get("include_taunts"))
        self._shelf[v["id"]] = (self._past, self._future)

    def _unshelve(self, vid: str) -> None:
        v = next(v for v in self.versions if v["id"] == vid)
        self.project["version_id"] = vid
        self.edits[:] = v["edits"]
        v["edits"] = []
        self.project["include_taunts"] = bool(v.get("taunts"))
        self._past, self._future = self._shelf.pop(vid, ([], []))
        self._now = self._snapshot({})
        self.touch("", "")

    def add_version(self, name: str) -> None:
        """A copy of what is there now, to be changed on its own."""
        self._record()
        if not self.versions:
            first = uuid.uuid4().hex[:8]
            self.project["versions"], self.project["version_id"] = [{"id": first, "name": "First version", "edits": []}], first
        self._shelve()
        new = {"id": uuid.uuid4().hex[:8], "name": self._free_name(name), "edits": copy.deepcopy(self.edits), "taunts": bool(self.project.get("include_taunts"))}
        self.versions.append(new)
        self._unshelve(new["id"])

    def _free_name(self, name: str, but: str = "") -> str:
        taken = {file_name(v["name"]).lower() for v in self.versions if v["id"] != but}
        base, n = name.strip() or "Version", 1
        while file_name(name := f"{base}{f' {n}' if n > 1 else ''}").lower() in taken:
            n += 1
        return name

    def open_version(self, vid: str) -> None:
        if vid != self.project.get("version_id") and any(v["id"] == vid for v in self.versions):
            self._record()
            self._shelve()
            self._unshelve(vid)

    def rename_version(self, name: str) -> None:
        v = next(v for v in self.versions if v["id"] == self.project["version_id"])
        v["name"] = self._free_name(name, v["id"])
        self.touch()

    def remove_version(self) -> None:
        """Without the open one; the last that is left is an ordinary mod again."""
        gone = self.project["version_id"]
        rest = [v for v in self.versions if v["id"] != gone]
        self._gone.add(gone)
        i = [v["id"] for v in self.versions].index(gone)
        self.project["versions"] = rest
        self._shelf.pop(gone, None)
        self._unshelve(rest[max(0, i - 1)]["id"])
        if len(rest) == 1:
            del self.project["versions"], self.project["version_id"]
            self.touch("", "")

    def version_now(self, vid: str) -> str | None:
        """Where the changes made in this version are now: its id, "" when the mod has no versions any more, None when it was deleted."""
        if vid in self._gone:
            return None
        if not self.versions:
            return ""
        return vid if any(v["id"] == vid for v in self.versions) else self.versions[0]["id"]

    def change_everywhere(self, change: Callable[[dict[str, Any]], dict[str, Any] | None]) -> int:
        """`change` gets a copy of every edit in every version and returns the new one, or None to leave it. How many were changed."""
        n = 0
        with self.one_step():
            for i, e in enumerate(self.edits):
                if new := change(copy.deepcopy(e)):
                    self.edits[i], n = {**new, "id": e["id"]}, n + 1
        for v in self.versions:
            if v["id"] == self.project["version_id"]:
                continue
            before, hit = {"edits": copy.deepcopy(v["edits"]), "taunts": bool(v.get("taunts"))}, False
            for i, e in enumerate(v["edits"]):
                if new := change(copy.deepcopy(e)):
                    v["edits"][i], n, hit = {**new, "id": e["id"]}, n + 1, True
            if hit:
                self._shelf[v["id"]] = ([*self._shelf.get(v["id"], ([], []))[0][-99:], before], [])
        return n

    def to_all_versions(self, edits: list[dict[str, Any]]) -> None:
        """The same change in every version."""
        for v in self.versions:
            if v["id"] != self.project["version_id"]:
                before = {"edits": copy.deepcopy(v["edits"]), "taunts": bool(v.get("taunts"))}
                for e in edits:
                    if not e.get("path"):
                        v["edits"][:] = [x for x in v["edits"] if (x["type"], x.get("path"), x.get("file")) != (e["type"], e.get("path"), e.get("file"))]
                    modkit.put_edit(v, {k: x for k, x in copy.deepcopy(e).items() if k != "id"})
                if v["edits"] != before["edits"]:
                    self._shelf[v["id"]] = ([*self._shelf.get(v["id"], ([], []))[0][-99:], before], [])
        self.touch()


    @contextmanager
    def one_step(self) -> Iterator[None]:
        """Everything changed inside is undone together."""
        before, self._holding = self._holding, True
        try:
            yield
        finally:
            self._holding = before
            self._record()

    def _snapshot(self, last: dict[str, Any]) -> dict[str, Any]:
        """The edits as they are; those that did not change since `last` are shared with it, as a taunt can be large."""
        old = {e["id"]: e for e in last.get("edits", []) if e.get("id")}
        return {"edits": [old[e["id"]] if e.get("id") in old and old[e["id"]] == e else copy.deepcopy(e) for e in self.edits],
                "taunts": bool(self.project.get("include_taunts"))}

    def _record(self) -> None:
        if self._holding:
            return
        now = self._snapshot(self._now)
        if now != self._now:
            self._past = [*self._past[-99:], self._now]
            self._future.clear()
            self._now = now

    def can_undo(self) -> bool:
        return bool(self._past)

    def can_redo(self) -> bool:
        return bool(self._future)

    def undo(self) -> list[dict[str, Any]] | None:
        """One change back. The edits it touched, or None when there is nothing to undo."""
        return self._go(self._past, self._future)

    def redo(self) -> list[dict[str, Any]] | None:
        return self._go(self._future, self._past)

    def _go(self, source: list[dict[str, Any]], other: list[dict[str, Any]]) -> list[dict[str, Any]] | None:
        self._record()
        if not source:
            return None
        was, now = self._now, source.pop()
        other.append(was)
        self._now = now
        self.edits[:] = copy.deepcopy(now["edits"])
        self.project["include_taunts"] = now["taunts"]
        a, b = ({e["id"]: e for e in s["edits"]} for s in (was, now))
        hit = [b.get(k) or a[k] for k in {**a, **b} if a.get(k) != b.get(k)]
        kinds = {("sound", "") if e["type"] in ("sound", "soundevent") else (e["type"], e.get("path", "")) for e in hit}
        if was["taunts"] != now["taunts"] or not kinds:
            kinds.add(("taunts", ""))
        for kind, path in sorted(kinds):
            self.touch(kind, path)
        return hit

    def set_on(self, edit: dict[str, Any], on: bool) -> None:
        edit["on"] = on
        self.touch(edit["type"], edit.get("path", ""))

    def remove(self, edit: dict[str, Any]) -> None:
        self.edits.remove(edit)
        self.touch(edit["type"], edit.get("path", ""))

    def touch(self, kind: str = "-", path: str = "") -> None:
        self._record()
        self.dirty = True
        if self.failed or not self._timer.isActive():
            self._timer.start(SAVE_AFTER)
        self.changed.emit(kind, path)
        self.title_changed.emit()

    def rename(self, name: str) -> str:
        """The name in the list of mods, which has a number when another mod is called the same."""
        name = name.strip()
        if not name or name == self.project["name"]:
            return self.project["name"]
        self.project["name"] = name
        if self.path:
            base, n, there = file_name(name), 1, self.path.exists()
            while (new := self.path.with_name(f"{base}{f' {n}' if n > 1 else ''}.json")).exists() and not (there and new.samefile(self.path)):
                n += 1
            if there and new.name != self.path.name:
                self.path.rename(new)
                modkit.move_copies(self.path, new)
                remember(new)
            self.path = new
            base = name if n == 1 else new.stem
        self.touch()
        return base if self.path else name

    def save(self, path: Path | None = None) -> None:
        self.path = path or self.path
        self._timer.stop()
        try:
            modkit.save_project(self.project, self.path)
        except OSError:
            self.failed = True
            if self.dirty:
                self._timer.start(RETRY)
            self.title_changed.emit()
            raise
        self.dirty = self.failed = False
        remember(self.path)
        self.title_changed.emit()

    def texts(self) -> list[str]:
        """Everything that is open, with what undo can bring back, to look up which files are in use."""
        return [json.dumps(x, default=str) for x in (self.project, self._past, self._future, list(self._shelf.values()))]

    def autosave(self) -> None:
        if self.path and self.dirty:
            first = not self.failed
            try:
                self.save()
            except OSError as exc:
                if first:
                    self.on_error(ModError(f"The project could not be saved to {self.path}.\nIs the disk full, or the folder locked? Your changes are still open here, and saving is tried again every few seconds.\n({exc})"))

    def start(self, project: dict[str, Any], path: Path | None) -> None:
        self._timer.stop()
        project["name"] = str(project["name"])
        for e in [*project["edits"], *(e for v in project.get("versions") or [] for e in v["edits"])]:
            e.setdefault("id", uuid.uuid4().hex[:8])
        self.project, self.path, self.dirty, self.failed = project, path, False, False
        self._past, self._future, self._shelf, self._now = [], [], {}, self._snapshot({})
        self._gone.clear()
        if path:
            remember(path)
        self.changed.emit("", "")
        self.title_changed.emit()


RETRY = 10_000
SAVE_AFTER = 150


def remember(path: Path) -> None:
    try:
        LAST_PROJECT.parent.mkdir(parents=True, exist_ok=True)
        LAST_PROJECT.write_text(str(path), encoding="utf-8")
    except OSError:
        pass


def file_name(name: str) -> str:
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "", name).strip(" .") or "My Mod"


def nice(text: str) -> str:
    text = re.sub(r"[_\s]+", " ", text).strip()
    return text[:1].upper() + text[1:]


def _own_words(hero: dict[str, Any]) -> list[str]:
    words = {hero["id"].removeprefix("hero_"), hero["name"].lower().replace(" ", "_"), Path(hero["model"]).name.split(".")[0],
             *hero["folder"].split("/")[2:]}
    return sorted((re.sub(r"_v\d+$|_wip$|_prisoner$", "", w) for w in words), key=len, reverse=True)


def short_name(raw: str, hero: dict[str, Any]) -> str:
    """abrams_upper_body -> Upper body; the hero's own name says nothing here."""
    s = raw.lower()
    for w in _own_words(hero):
        if s.startswith(w) and not re.match(r"(ed|er|ing|s)(_|$)", s[len(w):]):
            s = s[len(w):]
            break
    s = re.sub(r"^_?v?\d+(?=_|$)|(?<=[a-z])v\d+$|_model$|^_?model$", "", s).strip("_")
    return nice(s) or "Body"


def material_names(paths: list[str], hero: dict[str, Any]) -> dict[str, str]:
    out, seen = {}, {}
    for p in paths:
        stem = Path(p).name.split(".")[0]
        name = short_name(stem, hero)
        if name in seen:
            name = f"{name} ({stem})"
        seen[name] = out[p] = name
    return out


_WAYS = {"n": "forward", "s": "backward", "e": "right", "w": "left", "ne": "forward right", "nw": "forward left", "se": "backward right",
         "sw": "backward left", "center": "on the spot"}


def clip_name(path: str) -> str:
    s = Path(path).name.split(".")[0]
    if s.startswith("out_of_combat_"):
        return clip_name(s.removeprefix("out_of_combat_")) + ", no fight"
    if s in ("stand_idle", "crouch_idle"):
        return {"s": "Standing", "c": "Crouching"}[s[0]]
    m = re.fullmatch(r"(.*(?:run|walk|sprint).*?)_(ne|nw|se|sw|n|s|e|w|center)", s)
    return f"{nice(m[1])}, {_WAYS[m[2]]}" if m else nice(s)


CLIP_GROUPS = (
    ("Hideout and menus", r"^ui_|hideout|shop|respawn|hero_select"),
    ("Abilities and items", r"^(ability|cast|item|throw|syphon|aim_item)|channel"),
    ("Melee and parry", r"melee|parry"),
    ("Shooting, aiming, reloading", r"shoot|reload|^aim|swipe"),
    ("Hits, stuns, landing", r"knockdown|flinch|sleep|lift|landing|impact|stun"),
    ("Jumping, dashing, climbing", r"jump|dash|slide|mantle|rope|zipline|in_air|wall_|fall"),
    ("Running", r"run|walk|sprint|turn|lean"),
    ("Standing and crouching", r"idle|stand|crouch"),
)
CLIP_ORDER = ("Standing and crouching", "Running", "Jumping, dashing, climbing", "Shooting, aiming, reloading", "Melee and parry", "Abilities and items",
              "Hits, stuns, landing", "Hideout and menus", "Other")


def clip_rare(path: str) -> bool:
    """Side steps, leans and up or down variants of an animation that is in the list anyway."""
    s = Path(path).name.split(".")[0]
    return bool(re.search(r"(run|walk|sprint).*_(ne|nw|se|sw|s|e|w|center)$|_(up|down|left|right|back|mid|start|end|intro|settle)$|lean", s))


def clip_group(path: str) -> str:
    s = Path(path).name.split(".")[0]
    return next((g for g, words in CLIP_GROUPS if re.search(words, s)), "Other")


def edit_label(e: dict[str, Any], game: modkit.Game | None = None) -> str:
    return modkit.describe(e, game)


def own_name(file: str) -> str:
    """The name of an imported file as the user knows it, without the code keep_import adds."""
    return re.sub(r"_[0-9a-f]{8}$", "", Path(file).stem)


def edit_detail(e: dict[str, Any]) -> str:
    """What an edit does, in a few words."""
    if e["type"] in ("material", "image"):
        n = len(e.get("textures") or {}) or int(bool(e.get("file")))
        extra = [k for k in (e.get("settings") or {}) if not k.startswith(("Texture", "g_t"))]
        bits = ["recoloured"] * bool(e.get("color")) + [f"{n} new picture{'s' * (n > 1)}"] * bool(n) + ["advanced values"] * bool(extra)
        return ", ".join(bits)
    if e["type"] == "model":
        bits = [own_name(e["file"])] if e.get("file") else []
        if n := sum(p.get("on", True) for p in e.get("parts") or []):
            bits.append(f"{n} part{'s' * (n > 1)} changed")
        return ", ".join(bits + ([f"{n} section{'s' * (n > 1)} hidden"] if (n := len(e.get("hide") or [])) else []))
    if e["type"] == "effect":
        bits = ["recoloured"] * bool(changed_colors(e.get("color"))) + [f"{k} {v:.0%}" for k, v in (e.get("motion") or {}).items() if k != "own"]
        return ", ".join(bits) or "as in the game"
    if e["type"] in ("hud", "world", "text"):
        return (hud if e["type"] == "hud" else world if e["type"] == "world" else game_text).detail(e)
    if e["type"] in ("file", "vpk"):
        return ""
    if e.get("mute"):
        return "muted"
    if e["type"] == "soundevent":
        n = len(e["sounds"])
        return f"{'+ ' * bool(e.get('keep'))}{own_name(e['sounds'][0]['file']) if n == 1 else f'{n} sounds'}"
    if e.get("clip"):
        return f"the version from {e.get('from') or 'another mod'}"
    if (e.get("taunt") or {}).get("base"):
        return "your edited version"
    if e.get("taunt"):
        return e["taunt"].get("title") or "taunt"
    return own_name(e.get("file", "")) + (", looping" if e.get("loop") else "")


def to_qimage(a: np.ndarray) -> QImage:
    a = np.ascontiguousarray(a[..., :4])
    h, w, n = a.shape
    fmt = QImage.Format.Format_RGBA8888 if n == 4 else QImage.Format.Format_RGB888
    return QImage(a.data, w, h, w * n, fmt).copy()


def shrink(im: Image.Image, size: int) -> Image.Image:
    """At most `size` wide and high. Colour and transparency are scaled apart: Pillow turns see-through pixels black, but many"""
    if im.mode == "RGBA":
        a = shrink(im.getchannel("A"), size)
        im = shrink(im.convert("RGB"), size)
        im.putalpha(a)
        return im
    im = im.copy()
    im.thumbnail((size, size), Image.Resampling.BILINEAR)
    return im


def main_color_key(vals: dict[str, str]) -> tuple[str, bool]:
    """(setting that holds the visible colour, whether it is one flat colour instead of a picture)"""
    flat = next((k for k in vals if re.fullmatch(r"(Texture|g_t)(Base)?(Color|Albedo|Diffuse)[A-D]?\d?", k) and vals[k].startswith("[")), "")
    slots = modkit.color_slots(vals)
    if flat and not any(re.fullmatch(r"(Texture|g_t)(Base)?(Color|Albedo|Diffuse)[A-D]?\d?", k) for k in slots):
        return flat, True
    return (slots[0], False) if slots else ("", False)


def flat_rgba(value: str) -> np.ndarray:
    v = [float(x) for x in re.findall(r"-?\d+\.?\d*(?:[eE]-?\d+)?", value)][:3] + [0.0] * 3
    return np.array([[[*(round(255 * min(1.0, max(0.0, c))) for c in v[:3]), 255]]], np.uint8)


class Material:
    """One of the game's materials with its source pictures, read once per hero."""

    def __init__(self, game: modkit.Game, path: str) -> None:
        self.game, self.path = game, path
        self.vals = modkit.material_source(game, path)[1]
        self.main = bool(modkit.colour_picture(game, path))
        self.key, self.flat = main_color_key(self.vals)
        self._pics: dict[tuple[str, int], np.ndarray] = {}
        self._lock = threading.Lock()

    def picture_path(self, slot: str) -> Path | None:
        """Asked for anew each time: the working files may have been cleared since, and are made again then."""
        if slot == self.key and self.main:
            return modkit.colour_picture(self.game, self.path)
        v = modkit.texture_slots(self.vals).get(slot)
        p = self.game.decompile(self.path) / v if v else None
        return p if p and p.exists() else None

    def picture(self, slot: str, custom: str = "", size: int = 0) -> np.ndarray | None:
        """RGBA pixels of a slot, optionally at most `size` wide; `custom` is an imported file that replaces it."""
        k = (str(modkit.source_path(custom)) if custom else slot, size)
        with self._lock:
            if k not in self._pics:
                p = Path(k[0]) if custom else self.picture_path(slot)
                if p is None:
                    v = self.vals.get(slot, "")
                    return np.broadcast_to(flat_rgba(v), (4, 4, 4)).copy() if v.startswith("[") else None
                im = modkit.open_picture(p)
                if custom:
                    im = modkit.game_sized(im)
                if len(self._pics) > 40:
                    self._pics.clear()
                self._pics[k] = np.asarray(shrink(im, size) if size else im)
            return self._pics[k]

    def colored(self, e: dict[str, Any], size: int = 0) -> np.ndarray | None:
        """The visible colour picture as the build will make it."""
        if not self.key:
            return None
        pic = self.picture(self.key, (e.get("textures") or {}).get(self.key, ""), size)
        return None if pic is None else modkit.recolor(pic, e.get("color") or {})


def show_error(parent: Any, exc: BaseException) -> None:
    from app import help_window
    help_window.error_box(parent, APP_NAME, exc)


def tell(parent: Any, title: str, text: str) -> None:
    QMessageBox.information(parent, title, text)


def ask(parent: Any, title: str, text: str, options: list[tuple[str, str]]) -> str:
    """One big button per answer, the first one recommended; "" when cancelled."""
    d = QDialog(parent)
    d.setWindowTitle(title)
    d.setMinimumWidth(430)
    root = QVBoxLayout(d)
    root.setContentsMargins(18, 16, 18, 14)
    root.setSpacing(8)
    lbl = QLabel(text, wordWrap=True)
    root.addWidget(lbl)
    root.addSpacing(6)
    answer = [""]

    def pick(key: str) -> None:
        answer[0] = key
        d.accept()

    for i, (key, label) in enumerate(options):
        b = QPushButton(label)
        b.setMinimumHeight(32)
        if i == 0:
            b.setObjectName("PrimaryBtn")
            b.setDefault(True)
        b.clicked.connect(lambda _=False, k=key: pick(k))
        root.addWidget(b)
    row = QHBoxLayout()
    row.addStretch(1)
    no = QPushButton("Cancel")
    no.clicked.connect(d.reject)
    row.addWidget(no)
    root.addLayout(row)
    d.exec()
    return answer[0]


def pick_file(parent: Any, title: str, kinds: str) -> str:
    return QFileDialog.getOpenFileName(parent, title, "", f"{kinds};;All files (*)")[0]


def pick_folder(parent: Any, title: str) -> str:
    return QFileDialog.getExistingDirectory(parent, title)


def ask_text(parent: Any, title: str, text: str, start: str = "") -> str:
    """A line of text; "" when cancelled."""
    out, yes = QInputDialog.getText(parent, title, text, text=start)
    return out.strip()[:60] if yes else ""


def save_file(parent: Any, title: str, name: str, kinds: str) -> str:
    return QFileDialog.getSaveFileName(parent, title, name, kinds)[0]
