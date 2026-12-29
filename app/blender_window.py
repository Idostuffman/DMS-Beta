"""Take a hero to Blender, and bring back what was changed there: the window that makes the file, and the link that notices every save."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import threading
from contextlib import contextmanager, nullcontext
from pathlib import Path
from typing import Any, Callable, Iterator

from PIL import Image
from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QApplication, QButtonGroup, QCheckBox, QDialog, QFrame, QListWidget, QListWidgetItem, QProgressBar, QRadioButton, QVBoxLayout, QWidget

import modkit
from app import full_text, map_light_window, setup_window
from app import mod_core as core
from app.mod_page_base import embed_glb
from app.mod_preview import Look
from app.mod_widgets import PATH, button, label, open_size, row
from app.setup_window import PanelRow
from app.start_window import StartWindow
from app.theme import C
from modkit import ModError
from tools import asset_catalog, blender_addon, blender_box, blender_link, blender_part, dynamo_universe, map_light, map_parts, map_things, other_formats, setup_check, stage


FOLDER = modkit.IMPORTS / "blender"
SHOW_KEYS = 12
TRIES = 8


def stem(clip: str) -> str:
    return Path(clip).name.split(".")[0]


def there(win: Any) -> bool:
    return setup_check.is_it(setup_check.BY_KEY["blender"], win.game.blender if win.game else "")


def launch(blender: str, file: Path) -> None:
    try:
        subprocess.Popen([blender, str(file)], creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "DETACHED_PROCESS", 0), close_fds=True)
    except OSError as exc:
        raise ModError(f"Blender did not start.\nThe file is here: {file}\n({exc})") from None


def in_time(seconds: float) -> str:
    if seconds < 55:
        return f"{max(5, round(seconds / 5) * 5)} seconds"
    m = max(1, round(seconds / 60))
    return f"{m} minute{'s' * (m > 1)}"


def expected(asset: Any, clips: int, glb: int) -> tuple[float, float]:
    """(seconds, MB) that a file with so many animations takes, as measured with Haze and Abrams."""
    bones = sum(not b.name.startswith("$") for b in asset.skeleton.bones)
    return 5 + clips * (0.12 + bones * 0.0008), glb / 1e6 + clips * bones * 0.0006


def pictures_of(look: Look, project: dict[str, Any], folder: Path) -> dict[str, Path]:
    """{material: file} for what this mod coloured or painted on the hero."""
    out = {}
    for name, path in look.by_stem.items():
        e = modkit.find_edit(project, "material", path)
        if e and e.get("on", True) and (e.get("color") or e.get("textures")) and (got := look.texture(path, e)):
            w, h, rgba = got
            f = folder / f"{re.sub(r'[^A-Za-z0-9_-]+', '_', name)}.png"
            Image.frombytes("RGBA", (w, h), bytes(rgba)).save(f)
            out[name] = f
    return out


def make_file(game: Any, look: Look, project: dict[str, Any] | None, clips: list[Any] = (), idle: Any = None, few: bool = False, handles: bool = True,
              step: Callable[[str], None] | None = None, stop: threading.Event | None = None, to: Path | None = None) -> Path:
    """The hero as a Blender file under a name that is still free, or as `to`; with `project` in the colours and pictures of that mod."""
    hero = look.hero
    body = modkit.find_edit(project, "model", hero["model"]) if project else None
    has_body = bool(body and body.get("on", True) and (body.get("file") or body.get("parts") or body.get("hide")))
    with nullcontext(to) if to else new_file(hero["name"]) as out, tempfile.TemporaryDirectory(prefix="dms_out_") as tmp:
        t = Path(tmp)
        if has_body:
            composed, owners, _kind = look.compose(body)
            plan = getattr(composed, "plan", None)
            dresses = {f"part:{d.id}:{d.region.key}": d for d in (plan.dresses if plan else ())}
            for p, owner in zip(composed.primitives, owners):
                if d := dresses.get(owner):
                    skin_path = look.skin_of(d.region)
                    se = modkit.find_edit(project, "material", skin_path) if skin_path else None
                    p.texture_rgba = look.part_texture(d, d.part, se if se and se.get("on", True) else {}, 2048) or p.texture_rgba
                elif owner:
                    se = modkit.find_edit(project, "material", owner)
                    if se and se.get("on", True):
                        p.texture_rgba = look.texture(owner, se) or p.texture_rgba
            other_formats.export_asset_glb(composed, t / "body.glb")
            blender_link.make(game.blender, hero, composed, t / "body.glb", list(clips), out, {}, idle, few, handles, step, stop)
        else:
            src = asset_catalog.extract_asset_glb(hero["model"], deadlock_dir=game.dir, log_cb=lambda _s: None)
            embed_glb(src, t / "body.glb")
            other_formats.recolor(t / "body.glb", look.asset)
            if (h := src.with_suffix(".hidden.json")).exists():
                shutil.copy2(h, t / "body.hidden.json")
            pics = pictures_of(look, project, t) if project else {}
            pics = dynamo_universe.default_pictures(look.asset, pics)
            other_formats.tint(pics, look.asset)
            blender_link.make(game.blender, hero, look.asset, t / "body.glb", list(clips), out, pics, idle, few, handles, step, stop)
    return out


class _Told(QObject):
    step = Signal(str)


class HeroWindow(QDialog):
    """What the windows that take a hero to another program have in common: which animations, how far it is, and stopping."""

    def __init__(self, win: Any, look: Look, clips: list[str]) -> None:
        """`clips`: all of the hero's animations."""
        super().__init__(win)
        self.win, self.look = win, look
        self.stop = threading.Event()
        self.working = False
        self._ticked: set[str] = set()
        self.project = json.loads(json.dumps(win.studio.project))
        game = win.game
        self.clips = [c for c in clips if not game.additive(c)] if game._kinds else list(clips)
        self.told = _Told()
        self.told.step.connect(self._step)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setMinimumWidth(560)

    def animations(self, lay: QVBoxLayout, picked: list[str]) -> QVBoxLayout:
        """The choice of the animations; `picked` are ticked to begin with. Returns where more about them can go."""
        self.anims = QWidget()
        a = QVBoxLayout(self.anims)
        a.setContentsMargins(0, 6, 0, 0)
        a.setSpacing(5)
        self.which = QButtonGroup(self)
        self.r_none, self.r_some, self.r_all = QRadioButton("No animations"), QRadioButton("The ones I tick here:"), QRadioButton(f"All {len(self.clips)} animations")
        for r in (self.r_none, self.r_all, self.r_some):
            self.which.addButton(r)
            a.addWidget(r)
        self.search = core_search(self._filter)
        a.addWidget(self.search)
        self.list = QListWidget()
        full_text.wrap(self.list)
        self.list.itemChanged.connect(self._tick)
        a.addWidget(self.list, 1)
        self._ticked = {c for c in picked if c in self.clips}
        (self.r_some if self._ticked else self.r_none).setChecked(True)
        self.which.buttonClicked.connect(lambda _b: self._count())
        self.anims.setVisible(bool(self.clips))
        lay.addWidget(self.anims, 1)
        return a

    def _count(self) -> None:
        raise NotImplementedError

    def size_of(self) -> int:
        """Bytes of the hero alone, with the pictures."""
        glb = asset_catalog.extract_asset_glb(self.look.hero["model"], deadlock_dir=self.win.game.dir, log_cb=lambda _s: None)
        return glb.stat().st_size + sum((glb.parent / u).stat().st_size for u in _pictures(glb))

    def _tell(self, text: str) -> None:
        """From the thread that does the work."""
        try:
            self.told.step.emit(text)
        except RuntimeError:
            pass

    def failed(self, exc: BaseException) -> None:
        if isinstance(exc, blender_link.Stopped):
            self.win.say("Stopped. No file was made.")
        else:
            self.win.error(exc)
        try:
            self._work_on(False)
        except RuntimeError:
            pass


    def _filter(self) -> None:
        words = self.search.text().lower().split()
        self.list.blockSignals(True)
        self.list.clear()
        for c in sorted(self.clips, key=lambda c: (c not in self._ticked, core.clip_name(c).lower())):
            name = core.clip_name(c)
            if all(w in f"{name.lower()} {stem(c)}" for w in words):
                it = QListWidgetItem(name + ("   (changed in your mod)" if modkit.find_edit(self.project, "animation", c) else ""))
                it.setData(PATH, c)
                it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                it.setCheckState(Qt.CheckState.Checked if c in self._ticked else Qt.CheckState.Unchecked)
                self.list.addItem(it)
        self.list.blockSignals(False)

    def _tick(self, it: QListWidgetItem) -> None:
        (self._ticked.add if it.checkState() == Qt.CheckState.Checked else self._ticked.discard)(it.data(PATH))
        self.r_some.setChecked(True)
        self._count()

    def chosen(self) -> list[str]:
        return [] if self.r_none.isChecked() or not self.clips else list(self.clips) if self.r_all.isChecked() else [c for c in self.clips if c in self._ticked]

    def _version(self, clip: str, mine: bool) -> dict[str, Any] | None:
        e = modkit.find_edit(self.project, "animation", clip) if mine else None
        return e if e and e.get("on", True) else None

    def _close(self) -> None:
        try:
            self.working = False
            self.accept()
        except RuntimeError:
            pass

    def _work_on(self, on: bool) -> None:
        self.working = on
        self.page.setEnabled(not on)
        self.b_go.setVisible(not on)
        self.b_no.setText("Stop" if on else "Cancel")
        self.bar.setVisible(on)
        self.bar.setRange(0, 0)
        if not on:
            self._count()

    def _step(self, text: str) -> None:
        words = text.split(" ", 2)
        if words[0] == "reading":
            self.bar.setRange(0, 2 * int(words[2]) + 2)
            self.bar.setValue(int(words[1]))
            self.lbl.setText(f"Reading animation {words[1]} of {words[2]}")
        elif words[0].isdigit():
            self.bar.setRange(0, 2 * int(words[1]) + 2)
            self.bar.setValue(int(words[1]) + int(words[0]))
            self.lbl.setText(f"Putting animation {words[0]} of {words[1]} into the file")
        else:
            self.lbl.setText({"model": "Blender builds the body", "body": "Making the body and its pictures", "compiling": "Valve's compiler puts it together", "saving": "Saving the file"}.get(text, text))

    def reject(self) -> None:
        self.stop.set()
        if not self.working:
            super().reject()


class BlenderWindow(HeroWindow):
    def __init__(self, win: Any, look: Look, picked: list[str] = (), clips: list[str] = ()) -> None:
        super().__init__(win, look, clips)
        self.setWindowTitle(f"{look.hero['name']} in Blender")
        open_size(self, 640, 780 if self.clips else 400)
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(8)
        head = label(f"Open {look.hero['name']} in Blender")
        head.setStyleSheet("font-size: 15pt; font-weight: 600;")
        root.addWidget(head)
        root.addWidget(label("The body, guns and pictures are all in the file. Change what you like there and save with Ctrl+S. The studio sees it by itself and puts it into your mod.", dim=True))
        self.page = QWidget()
        lay = QVBoxLayout(self.page)
        lay.setContentsMargins(0, 4, 0, 0)
        lay.setSpacing(6)
        root.addWidget(self.page, 1)
        self.old = win.blender.files_of(look.hero["id"])
        self.b_old = button(f"Go on with {self.old[0].name}" if self.old else "", self._go_on, "Open the file you made before, with everything you changed in it")
        self.b_old.setVisible(bool(self.old))
        lay.addWidget(self.b_old)
        self.chk_mine = QCheckBox("With the model, colours, pictures and animations I already changed in this mod")
        self.chk_mine.setChecked(True)
        self.chk_mine.clicked.connect(lambda _on: self._count())
        lay.addWidget(self.chk_mine)
        self.lbl_body = label("", dim=True)
        self.lbl_body.hide()
        lay.addWidget(self.lbl_body)
        a = self.animations(lay, picked)
        self.keys = QButtonGroup(self)
        self.r_every = QRadioButton("A key on every frame, exactly like the game")
        self.r_fewer = QRadioButton("Fewer keys, easier to change")
        for r in (self.r_every, self.r_fewer):
            self.keys.addButton(r)
            a.addWidget(r)
        self.r_every.setChecked(True)
        self.lbl_keys = label("", dim=True)
        a.addWidget(self.lbl_keys)
        self.chk_handles = QCheckBox("Handles to move hands and feet by, and the arm or leg follows")
        self.chk_handles.setChecked(True)
        a.addWidget(self.chk_handles)
        self.chk_open = QCheckBox("Open it in Blender when it is ready")
        self.chk_open.setChecked(True)
        lay.addWidget(self.chk_open)
        self.panel = PanelRow(win, quiet=True)
        lay.addWidget(self.panel)
        self.panel.show_for(win.game.blender)
        lay.addStretch(0 if self.clips else 1)
        self.lbl = label("")
        root.addWidget(self.lbl)
        self.bar = QProgressBar(textVisible=False)
        self.bar.hide()
        root.addWidget(self.bar)
        self.b_go = button("Make the Blender file", self.make, primary=True)
        self.b_no = button("Cancel", self.reject)
        root.addLayout(row(label(""), self.b_no, self.b_go, stretch=0))
        self.keys.buttonClicked.connect(lambda _b: self._count())
        self._filter()
        self._count()

    def _count(self) -> None:
        clips = self.chosen()
        for w in (self.r_every, self.r_fewer, self.lbl_keys):
            w.setEnabled(bool(clips))
        sec, mb = expected(self.look.asset, len(clips), self.size_of())
        n = f"{len(clips)} animation{'s' * (len(clips) != 1)}" if clips else "No animations"
        self.lbl.setText(f"{n}. Takes about {in_time(sec)} and {max(1, round(mb))} MB." + (" You can stop it at any time." if sec > 30 else ""))
        self.b_go.setEnabled(bool(clips) or not self.r_some.isChecked() or not self.clips)
        if not clips or self.r_every.isChecked():
            self.lbl_keys.setText("")
        elif len(clips) > SHOW_KEYS:
            self.lbl_keys.setText(f"No bone is more than {blender_link.CLOSE[-1]:g} inch from where the game has it. Quick movements keep a key on every frame.")
        else:
            self.lbl_keys.setText("Counting the keys")
            look, mine, idle = self.look, self.chk_mine.isChecked(), self.win.preview.idle_clip

            def work() -> tuple[int, int, float]:
                was = now = 0
                held = blender_link.in_hands(look.asset.skeleton.rig, look.motion(idle or clips[0], None))
                off = 0.0
                for c in clips:
                    m = look.motion(c, self._version(c, mine))
                    pos, rot = blender_link.at_rate(m.pos, m.rot, m.fps)
                    k, o = blender_link.fewer(look.asset.skeleton.rig, pos, rot, held)
                    was, now, off = was + len(pos), now + len(k), max(off, o)
                return was, now, off
            self.win.jobs.run("blender keys", work, lambda r: self._keys_told(clips, r), lambda _e: self._keys_told(clips, None), light=True)

    def _keys_told(self, clips: list[str], r: tuple[int, int, float] | None) -> None:
        try:
            if clips == self.chosen() and self.r_fewer.isChecked():
                self.lbl_keys.setText("" if not r else f"{r[1]} keys instead of {r[0]}. No bone is more than {max(0.01, r[2]):.2f} inches from where the game has it." if r[1] < r[0] else
                                      "This movement is too quick for fewer keys, so it keeps one on every frame.")
        except RuntimeError:
            pass


    def _go_on(self) -> None:
        self.win.blender.watch(self.old[0], self.look.hero)
        launch(self.win.game.blender, self.old[0])
        self.win.say(f"{self.old[0].name} opens in Blender. Save it there with Ctrl+S, and it shows up here.")
        self.accept()

    def make(self) -> None:
        if not there(self.win):
            self.win.need(["blender"], self.make)
            return
        game, look, hero = self.win.game, self.look, self.look.hero
        clips, mine, few, handles = self.chosen(), self.chk_mine.isChecked(), self.r_fewer.isChecked(), self.chk_handles.isChecked()
        self.stop.clear()
        self._work_on(True)
        idle, step, stop = self.win.preview.idle_clip if self.win.preview.look is look else "", self._tell, self.stop

        def work() -> Path:
            return make_file(game, look, self.project if mine else None, [(c, stem(c), lambda c=c: look.motion(c, self._version(c, mine))) for c in clips],
                             look.motion(idle, None) if idle else None, few, handles, step, stop)

        def ok(file: Path) -> None:
            self.win.blender.watch(file, hero)
            opened = self._open_too()
            if opened:
                launch(game.blender, file)
            self.win.say(f"{file.name} is ready" + (" and opens in Blender. Save it there with Ctrl+S, and it shows up here." if opened else f": {file}"))
            self._close()

        self.win.jobs.run(("blender file", hero["id"]), work, ok, self.failed, busy=f"Making {hero['name']} for Blender")

    def _open_too(self) -> bool:
        try:
            return self.chk_open.isChecked()
        except RuntimeError:
            return False


def hero_of(win: Any, key: str) -> dict[str, Any] | None:
    """A hero, or one of the other things that can be changed."""
    if win.hero and win.hero["id"] == key:
        return win.hero
    return next((h for h in win.game.playable() if h["id"] == key), None) or next((h for h in win.game.objects() if h["id"] == key), None)


def core_search(fn: Callable[[], Any]) -> Any:
    from app.mod_page_base import search_box
    return search_box("Search, such as idle or run", fn)


def _pictures(glb: Path) -> list[str]:
    raw = glb.read_bytes()
    g = json.loads(raw[20:20 + int.from_bytes(raw[12:16], "little")])
    return [im["uri"] for im in g.get("images", []) if im.get("uri") and not im["uri"].startswith("data:") and (glb.parent / im["uri"]).is_file()]


_promised: set[str] = set()
_promise = threading.Lock()


@contextmanager
def new_file(name: str) -> Iterator[Path]:
    """A name that no file has yet, and that nobody else gets while this one is being made: what somebody made in Blender is never written over."""
    FOLDER.mkdir(parents=True, exist_ok=True)
    base = re.sub(r"[^A-Za-z0-9_&' -]+", "_", name).strip() or "Hero"
    n = 1
    with _promise:
        while (f := FOLDER / (f"{base}.blend" if n == 1 else f"{base} {n}.blend")).exists() or f.name.lower() in _promised:
            n += 1
        _promised.add(f.name.lower())
    try:
        yield f
    finally:
        with _promise:
            _promised.discard(f.name.lower())


class Offer(QFrame):
    """The line above the hero: something was saved in Blender."""

    def __init__(self, link: "BlenderLink") -> None:
        super().__init__(objectName="BlenderOffer")
        self.setStyleSheet(f"QFrame#BlenderOffer {{ background: {C['panel2']}; border: 1px solid {C['accent']}; border-radius: 5px; }}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(6)
        self.lbl = label("")
        lay.addWidget(self.lbl)
        self.b_use = button("Use it", lambda: link.answer("use"), primary=True)
        self.b_all = button("Use every save from now on", lambda: link.answer("always"), "Then you see it here each time you press Ctrl+S in Blender")
        self.b_no = button("Not now", lambda: link.answer("no"))
        lay.addLayout(row(self.b_use, self.b_all, self.b_no, label(""), stretch=3))
        self.hide()


class BlenderLink:
    """All Blender files the studio made, and what was saved in them since."""

    def __init__(self, win: Any) -> None:
        self.win = win
        self.notes: dict[str, dict[str, Any]] = _notes()
        self.waiting: dict[str, list[int]] = {}
        self.tries: dict[str, int] = {}
        self.offer: tuple[str, dict[str, Any], dict[str, Any], list[int]] | None = None
        self.bar = Offer(self)
        from app import part_in_blender
        self.parts = part_in_blender
        self.card = part_in_blender.Card()
        self.desk = PanelDesk(win, self)
        self.timer = QTimer(win, interval=450)
        self.timer.timeout.connect(self._look)
        self.timer.timeout.connect(self.desk.look)
        self.timer.start()

    def project(self) -> str:
        tag = self.win.project_tag()
        return tag["id"] or tag["name"]

    def files_of(self, hero: str) -> list[Path]:
        """The newest first."""
        found = [(FOLDER / n) for n, x in self.notes.items() if x["hero"] == hero and x["project"] == self.project() and (FOLDER / n).is_file()]
        return sorted(found, key=lambda f: -f.stat().st_mtime)

    def watch(self, file: Path, hero: dict[str, Any]) -> None:
        old = self.notes.get(file.name) or {}
        self.notes[file.name] = {"hero": hero["id"], "project": self.project(), "stamp": old.get("stamp") or _stamp(file), "always": bool(old.get("always"))}
        self._keep()

    def _keep(self) -> None:
        try:
            modkit.save_bytes(FOLDER / "files.json", json.dumps(self.notes, indent=1).encode())
        except OSError:
            pass

    def take(self, file: Path) -> bool:
        """A Blender file of the studio that was picked or dropped by hand. False: it is not one."""
        if file.suffix.lower() != ".blend" or not blender_link.side_file(file).exists():
            return False
        if "part" in blender_link.marks(file)["shape"] and not (self.notes.get(file.name) or {}).get("part"):
            return False
        if file.parent.resolve() != FOLDER.resolve() or file.name not in self.notes:
            hero = self.win.hero
            if not hero:
                return False
            if file.parent.resolve() != FOLDER.resolve():
                with new_file(file.stem) as to:
                    shutil.copy2(file, to)
                    shutil.copy2(blender_link.side_file(file), blender_link.side_file(to))
                file = to
            self.watch(file, hero)
        self.notes[file.name]["project"] = self.project()
        self.notes[file.name]["stamp"] = [0, 0]
        self.waiting.pop(file.name, None)
        self._keep()
        return True

    def _look(self) -> None:
        if self.offer and self.notes[self.offer[0]]["project"] != self.project():
            self.offer = None
            self.bar.hide()
        if not self.win.game:
            return
        for name, note in list(self.notes.items()):
            if note["project"] != self.project() or self.win.jobs.has(("blender read", name)):
                continue
            try:
                now = _stamp(FOLDER / name)
            except OSError:
                continue
            if now == note["stamp"] or self.offer and self.offer[0] == name and self.offer[3] == now:
                continue
            if self.waiting.get(name) != now:
                self.waiting[name] = now
            elif there(self.win):
                self._read(name, note, now)

    def _read(self, name: str, note: dict[str, Any], stamp: list[int]) -> None:
        win, file, game = self.win, FOLDER / name, self.win.game
        hero = hero_of(win, note["hero"])
        if hero is None:
            return
        look, project, mod = win.preview.look, json.loads(json.dumps(win.studio.project)), self.project()

        def work() -> tuple[dict[str, Any], dict[str, Any]]:
            mine = look if look and look.hero["id"] == hero["id"] else Look(game, hero)
            part = note.get("part")
            got = blender_part.read(game.blender, file) if part else blender_link.read(game.blender, file, likely=bool(note.get("shape")))
            if _stamp(file) != stamp:
                raise ModError(f"{name} is still being saved.")
            return got, self.parts.changes(game, mine, file, got, part) if part else blender_link.changes(game, mine, file, got, project, game.clips(hero))

        def ok(out: tuple[dict[str, Any], dict[str, Any]]) -> None:
            self.tries.pop(name, None)
            if mod != self.project():
                return
            got, new = out
            if not new["edits"]:
                self._done(name, got, stamp)
                win.say(f"{name} was saved." + (_lost(new) or " Nothing in it is different from what your mod already has."))
                return
            self.offer = (name, got, new, stamp)
            note["shape"] = bool(got["changed"])
            if note.get("always"):
                self.answer("use")
                return
            self.bar.lbl.setText(f"<b>{name}</b> has changed in Blender: {told(new)}. Use it?" + _lost(new))
            self.bar.show()

        def fail(exc: BaseException) -> None:
            self.tries[name] = self.tries.get(name, 0) + 1
            self.waiting.pop(name, None)
            if self.tries[name] >= TRIES or isinstance(exc, ModError) and "still being saved" not in str(exc):
                self.tries.pop(name, None)
                note["stamp"] = stamp
                self._keep()
                win.error(exc)
        win.jobs.run(("blender read", name), work, ok, fail, busy=f"Reading {name}")

    def _done(self, name: str, got: dict[str, Any] | None, stamp: list[int]) -> None:
        if got:
            blender_link.remember(FOLDER / name, got["marks"])
        self.notes[name]["stamp"] = stamp
        self._keep()

    def answer(self, what: str) -> None:
        if not self.offer:
            return
        name, got, new, stamp = self.offer
        self.offer = None
        self.bar.hide()
        if what == "no":
            self._done(name, None, stamp)
            return
        if what == "always":
            self.notes[name]["always"] = True
        win = self.win
        hero = hero_of(win, self.notes[name]["hero"])
        if new.get("part"):
            self.parts.use(win, hero, new)
            self.notes[name]["made"] = new["file"]
            self._done(name, got, stamp)
            win.say(f"From {name}: {new['parts'][0]} is on {hero['name']} as you made it. Undo takes it back.")
            return
        edits = [win.pages["animations"].labelled(dict(e), core.clip_name(e["path"]) if e["type"] == "animation" else "", hero=hero) for e in new["edits"]]
        for e in edits:
            old = win.studio.edit(e["type"], e["path"])
            e.update({"id": old["id"]} if old.get("id") else {})
        win.studio.put_all(edits)
        win.studio.touch("", "")
        self._done(name, got, stamp)
        clip = next(iter(new["clips"]), "")
        if clip and win.hero and win.hero["id"] == hero["id"] and win.preview.look:
            win.preview.compare_edited()
            win.preview.play(clip)
        more = [f"{core.clip_name(c)} is now {a:.1f} seconds long, the game's is {b:.1f}. On the Animations page, \"As long as the game's\" fits it." for c, (a, b) in new["longer"].items()]
        if new.get("lost_parts"):
            more.append(f"These changes have no place on the new body: {', '.join(new['lost_parts'])}.")
        win.say(" ".join([f"From {name}: {told(new)}. Undo takes it back.", *more[:3]]) + _lost(new))


class PanelDesk:
    """Does what the Deadlock panel inside Blender asks for (tools/blender_box.py)."""

    def __init__(self, win: Any, link: BlenderLink) -> None:
        self.win, self.link = win, link
        self.box = blender_box.Box(FOLDER / "box")
        self.version = blender_addon.version()
        self._heroes: tuple[Any, list[dict[str, str]]] = (None, [])
        self.stop: threading.Event | None = None
        self.doing = ""
        try:
            blender_addon.moved(FOLDER / "box", setup_window.panel_notes())
        except OSError:
            pass
        if app := QApplication.instance():
            app.aboutToQuit.connect(self.close)

    def close(self) -> None:
        self._halt()
        try:
            self.box.close()
        except OSError:
            pass

    def _known(self) -> list[dict[str, str]]:
        """The heroes, and what else is open just now."""
        win = self.win
        if not win.game or not win.hero:
            return []
        if self._heroes[0] is not win.game:
            self._heroes = win.game, [{"key": h["id"], "name": h["name"]} for h in win.game.playable()]
        now = {"key": win.hero["id"], "name": win.hero["name"]}
        return self._heroes[1] + ([] if now in self._heroes[1] else [now])

    def _state(self) -> dict[str, Any]:
        win = self.win
        hero = win.hero if win.game else None
        parts = win.studio.edit("model", hero["model"]).get("parts") or [] if hero else []
        return {"heroes": self._known(), "hero": hero["id"] if hero else "", "parts": [{"id": p["id"], "name": p.get("name") or "Part"} for p in parts if not p.get("hide")],
                "files": [n for n, x in self.link.notes.items() if x["project"] == self.link.project()], "busy": self._blocked(), "panel": self.version,
                "places": [{"key": k, "name": n} for k, (n, _map) in stage.PLACES.items()], "maps": [{"key": k, "name": n[:1].upper() + n[1:]} for k, (n, _map) in map_parts.PLACES.items()], "doing": self.doing}

    def _blocked(self) -> bool:
        """A question is open that has to be answered first."""
        w = QApplication.activeModalWidget()
        return w is not None and not isinstance(w, StartWindow)

    def look(self) -> None:
        if not self.win._open:
            self.close()
            return
        try:
            self.box.tell(**self._state())
            if not self.win.game or not self.win.hero:
                return
            todo = self.box.take({h["key"] for h in self._known()}, ("send", "send_anim") if self._blocked() else ())
        except OSError:
            return
        for r in todo:
            try:
                {"hero": self._hero, "part": self._part, "send": self._send, "send_anim": self._send_anim, "stage": self._stage, "areas": self._map, "map": self._map, "light": self._light, "light_out": self._light, "stop": self._halt}[r.do](r)
            except Exception as exc:  # noqa: BLE001
                self._failed(r, exc)

    def _failed(self, r: blender_box.Request, exc: BaseException) -> None:
        text = " ".join(str(exc).split()) if isinstance(exc, ModError) else "Something went wrong in the studio. Look there for more."
        self.box.answer(r.id, False, text)
        if isinstance(exc, ModError):
            self.win.say(f"Blender: {text}")
        else:
            self.win.error(exc)

    def _need(self) -> None:
        if not there(self.win):
            raise ModError("The studio doesn't know where Blender is. In the studio, press Settings, then \"Check My Setup\".")

    def _hero(self, r: blender_box.Request) -> None:
        self._need()
        win, game, hero = self.win, self.win.game, hero_of(self.win, r.hero)
        if hero is None:
            raise ModError("The studio doesn't know this hero.")
        key = ("blender panel hero", hero["id"], r.add)
        if win.jobs.has(key):
            raise ModError(f"The studio is making {hero['name']} already.")
        shown = win.preview.look if win.preview.look and win.preview.look.hero["id"] == hero["id"] else None
        project, mod = json.loads(json.dumps(win.studio.project)), self.link.project()

        def work() -> Path:
            look = shown or Look(game, hero)
            idle = win.preview._find_idle(look)
            if not r.add:
                return make_file(game, look, project, idle=idle[1] if idle else None)
            out = make_file(game, look, project, [(idle[0], stem(idle[0]), lambda: idle[1])] if idle else [], idle[1] if idle else None, to=self.box.hero_file(r, hero["name"]))
            blender_link.side_file(out).unlink(missing_ok=True)
            return out

        def ok(file: Path) -> None:
            if r.add:
                self.box.answer(r.id, True, f"{hero['name']} is ready.", file.name)
                win.say(f"{hero['name']} goes into the scene that is open in Blender.")
                return
            self.link.watch(file, hero)
            self.link.notes[file.name]["project"] = mod
            self.link._keep()
            self.box.answer(r.id, True, f"{hero['name']} is ready.", file.name)
            win.say(f"{file.name} opens in Blender. Press \"Send to Studio\" there, and it shows up here.")
        win.jobs.run(key, work, ok, lambda exc: self._failed(r, exc), busy=f"Making {hero['name']} for Blender")

    def _stage(self, r: blender_box.Request) -> None:
        win, game, name = self.win, self.win.game, stage.PLACES[r.place][0]
        key = ("blender panel stage", r.place)
        if win.jobs.has(key):
            raise ModError(f"The studio is reading the light of the {name} already. Try again in a moment.")
        win.jobs.run(key, lambda: stage.make(game, r.place, self.box.stage_folder(r.place)), lambda _f: self.box.answer(r.id, True, f"The light of the {name} is ready."), lambda exc: self._failed(r, exc),
                     busy=f"Reading the light of the {name}")

    def _halt(self, _r: blender_box.Request | None = None) -> None:
        if self.stop:
            self.stop.set()

    def _tell(self, text: str) -> None:
        """From any thread. The panel sees it with the next sign of life."""
        self.doing = text

    def _map(self, r: blender_box.Request) -> None:
        """What can be chosen of a map, or what was chosen of it, with the light that is set for it here."""
        win, game, name = self.win, self.win.game, map_parts.PLACES[r.place][0]
        if self.stop:
            raise ModError("The studio is getting a map ready already. Try again in a moment.")
        self.stop = stop = threading.Event()

        def work() -> dict[str, Any]:
            folder, into = self.box.map_folder(r.place), r.place in map_light.PLACES
            map_parts.areas(game, r.place, folder, self._tell, stop)
            if r.do == "areas":
                return {}
            if r.lamps or into:
                map_parts.lamps(game, r.place, self._tell, stop)
            map_parts.make(game, r.choice, folder, self._tell, stop)
            if not into:
                return {}
            self._tell("Looking which things can be moved in the game")
            map_things.for_blender(game, r.place, folder)
            return map_light_window.light_now(game, r.place)

        def over() -> None:
            self.stop, self.doing = None, ""

        def ok(light: dict[str, Any]) -> None:
            over()
            self.box.answer(r.id, True, f"The {name} is ready.", light=light)
            if r.do == "map":
                win.say(f"The {name} opens in Blender, in a scene of its own.")

        def fail(exc: BaseException) -> None:
            over()
            if isinstance(exc, blender_link.Stopped):
                self.box.answer(r.id, False, "Stopped. No map was opened.")
            else:
                self._failed(r, exc)
        win.jobs.run(("blender panel map",), work, ok, fail, busy=f"Getting the {name} ready for Blender")

    def _light(self, r: blender_box.Request) -> None:
        """The window "Light of the map" does it, also when it is closed, so that there is only one who changes the maps."""
        win = self.win
        if win.map_light is None:
            win.map_light = map_light_window.MapLightWindow(win)
        w = win.map_light

        def done(text: str) -> None:
            self.doing = ""
            self.box.answer(r.id, True, text)

        def fail(exc: BaseException) -> None:
            self.doing = ""
            if isinstance(exc, blender_link.Stopped):
                self.box.answer(r.id, False, "Stopped in the studio. Nothing was changed in Deadlock.")
            else:
                self._failed(r, exc)
        if r.do == "light":
            w.from_blender(r.settings, r.try_, self._tell, done, fail)
        else:
            w.out_for_blender(r.place, done, fail)

    def _part(self, r: blender_box.Request) -> None:
        self._need()
        win = self.win

        def then(file: Path) -> None:
            self.box.answer(r.id, True, f"{file.stem} is ready.", file.name)
            win.say(f"{file.name} opens in Blender. Press \"Send to Studio\" there, and it shows up here.")
        self.link.parts.for_panel(win, r.hero, r.part, then, lambda exc: self._failed(r, exc))

    def _send(self, r: blender_box.Request) -> None:
        self._need()
        win = self.win
        if isinstance(w := QApplication.activeModalWidget(), StartWindow):
            w.reject()
        self.box.answer(r.id, True, f"The studio has {r.file.name}. Go on there.")
        win.raise_()
        win.activateWindow()
        QTimer.singleShot(0, win, lambda: win.take_file(str(r.file)))

    def _send_anim(self, r: blender_box.Request) -> None:
        self._need()
        win = self.win
        if isinstance(w := QApplication.activeModalWidget(), StartWindow):
            w.reject()
        self.box.answer(r.id, True, f"The studio has {r.file.name}. Go on there.")
        win.raise_()
        win.activateWindow()

        def go() -> None:
            win.show_page("animations")
            win.pages["animations"].import_motion(str(r.file))

        QTimer.singleShot(0, win, go)


def told(new: dict[str, Any]) -> str:
    if new.get("part"):
        return new["parts"][0]
    clips = [core.clip_name(c) for c in new["clips"]]
    bits = [modkit.in_words(clips) if len(clips) < 5 else f"{len(clips)} animations"] if clips else []
    if any(e["type"] == "model" for e in new["edits"]):
        bits.append("the shape of " + modkit.in_words([core.nice(p) for p in new["parts"]]) if new["parts"] else "the shape")
    return " and ".join(bits)


def _lost(new: dict[str, Any]) -> str:
    if not new["lost"]:
        return ""
    names = modkit.in_words([f"\"{n}\"" for n in new["lost"][:6]])
    return f" {names} {'is' if len(new['lost']) == 1 else 'are'} not called like one of the hero's animations and stay{'s' * (len(new['lost']) == 1)} only in the Blender file."


def _stamp(f: Path) -> list[int]:
    st = f.stat()
    return [st.st_mtime_ns, st.st_size]


def _notes() -> dict[str, dict[str, Any]]:
    try:
        d = json.loads((FOLDER / "files.json").read_text(encoding="utf-8"))
        return {n: x for n, x in d.items() if {"hero", "project", "stamp"} <= set(x)}
    except (OSError, ValueError, AttributeError, TypeError):
        return {}


def open_hero(win: Any, picked: list[str] = ()) -> None:
    """The window for the hero that is shown. Without Blender, the setup comes first."""
    win.need_game(True)
    if not there(win):
        win.need(["blender"], lambda: open_hero(win, picked))
        return
    open_window(win, BlenderWindow, picked)


def open_window(win: Any, kind: type[HeroWindow], picked: list[str] = ()) -> None:
    win.need_game(True)
    look = win.preview.look
    if not look or look.hero["id"] != win.hero["id"]:
        raise ModError("Wait until the hero is loaded, then try again.")
    game, hero = win.game, look.hero

    def ok(clips: list[str]) -> None:
        if win.preview.look is look:
            kind(win, look, list(picked), clips).open()

    def work() -> list[str]:
        out = [c for c in game.clips(hero) if not game.additive(c)]
        game.save_kinds()
        return out
    win.jobs.run("blender clips", work, ok, busy="Listing the animations")


__all__ = ["BlenderLink", "BlenderWindow", "FOLDER", "HeroWindow", "expected", "in_time", "new_file", "open_hero", "open_window", "pictures_of", "stem", "there"]
