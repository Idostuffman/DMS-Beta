"""The part panel's models: putting one in place of a part, wearing accessories, and keeping what belongs to another hero."""

from __future__ import annotations

import copy
import re
from pathlib import Path
from typing import Any

import numpy as np

import accessories
import model_swap
import modkit
import part_edit
from app import mod_core as core
from app.part_base import MODEL_EXT, NOT_ON_A_MODEL, PICTURE_EXT, lighter_words, new_id, tidy
from app.mod_window_base import motion_and_mesh
from modkit import ModError


class ModelsPart:
    def _pick_model(self, add: bool | None) -> None:
        if f := core.pick_file(self, "Choose a model", core.MODELS):
            self.add_model(f, add)

    def add_model(self, file: str, add: bool | None) -> None:
        """`add`: on top of the part instead of in its place; None: only another file for the model that is there."""
        if not self.part:
            raise ModError("Click the part of the hero the model belongs to first.")
        look, pid = self.look, self.part["id"]
        if add and self.part.get("model"):
            pid = ""
        old, idle, sel, was, pieces = dict(self.part.get("model") or {}), self.win.preview.idle, self.sel, copy.deepcopy(self.part), self.pieces
        key = ("part model", pid or new_id(), file)
        stop = self.lighter.begin(key, key[:2])

        def work() -> tuple[dict[str, Any], str, str]:
            f = Path(file)
            kept = modkit.keep_import(model_swap.to_glb(f, look.game.blender), f.stem) if f.suffix.lower() in (".fbx", ".blend", ".smd", ".dmx") else modkit.keep_import(file)
            new, how = look.source(kept, True), {"file": kept, "add": add or None}
            if add is None and old:
                try:
                    how = part_edit.again(old, look.source(old["file"], True), new)
                except (RuntimeError, OSError):
                    how = dict(old)
                how.update(file=kept, skip=None, exact=None, game=None)
            elif not add and (turn := self._aimed(new, look, sel, idle, pieces)):
                how["turn"] = turn
            told = self.lighter.run(new, how, stop)
            part_edit.place_model(new, look.asset, pieces, {"model": how}, {} if how.get("spot") else sel)
            return how, lighter_words(told), model_swap.lost_looks(f, look.game.blender)

        def ok(out: tuple[dict[str, Any], str, str]) -> None:
            how, words, lost = out
            if look is not self.look or not self.part or pid and self.part["id"] != pid:
                self._beside(look.hero, {**self._as_stored(look.hero, was), "hide": None, "model": how} if pid else {"id": new_id(), "name": core.own_name(how["file"]), "sel": was["sel"], "model": how})
                self.win.say(f"{Path(file).name} is on {was.get('name') or 'the part'} of {look.hero['name']}, where you put it." + words + (" " + lost if lost else ""))
                return
            if not pid:
                self.part = {"id": new_id(), "name": core.own_name(how["file"]), "sel": self.part["sel"]}
                self.kept = False
            self._change(hide=None, model=how)
            self.win.say(f"{Path(file).name} is on" + (", where the older one was." if add is None else "." if words else ". Move it with the sliders, or press Move and drag it on the model.") + words + (" " + lost if lost else ""))

        self.win.jobs.run(key, work, ok, lambda exc: None if stop.is_set() else self.win.jobs.on_error(exc), busy=f"Reading {Path(file).name}")

    @staticmethod
    def _aimed(new: Any, look: Any, sel: Any, idle: Any, pieces: Any) -> list[float] | None:
        """A weapon lies askew in the plain pose. Turned like this, its front is the front once the hero holds it."""
        if not idle or not sel or model_swap.classify(new, look.asset)[0] == "native":
            return None
        _v, j, w = part_edit._held(pieces, sel, look.asset)
        total = np.zeros(len(look.asset.skeleton.bones))
        np.add.at(total, j.reshape(-1), w.reshape(-1))
        i = int(total.argmax())
        if total[i] < 0.8 * total.sum() or not re.search(r"weapon|gun|hand", look.asset.skeleton.bones[i].name):
            return None
        m = np.asarray(idle.pose(look.asset, 0)[i], float)[:3, :3]
        u, _d, vt = np.linalg.svd(m)
        return part_edit.angles((u @ vt).T)

    def wear(self, name: str, take: Any) -> None:
        """Put an accessory on this hero. `take` brings its file into the project and says where it sits."""
        look = self.look
        if not look:
            raise ModError("Wait until the hero is loaded, then try again.")
        self._finish()
        key = ("wear", name, new_id())
        stop = self.lighter.begin(key)

        def work() -> tuple[dict[str, Any], str]:
            m = take()
            told = self.lighter.run(look.source(m["file"], True), m, stop)
            part_edit.place_model(look.source(m["file"], True), look.asset, look.pieces, {"model": m}, {})
            return m, lighter_words(told)

        def ok(out: tuple[dict[str, Any], str]) -> None:
            m, words = out
            if look is not self.look:
                self._beside(look.hero, {"id": new_id(), "name": name, "model": {**m, "body": True}})
                self.win.say(f"{name} is on {look.hero['name']}, where you put it.{words}")
                return
            self.part, self.sel, self.at, self.kept, self._attached = {"id": new_id(), "name": name, "model": {**m, "body": True}}, {}, None, False, {}
            self.what.setCurrent("model")
            self._commit()
            self._fill_done(self._stored())
            self._show(True)
            self.win.say(f"{name} is on.{words}" if words else f"{name} is on. Press Move, Turn or Size and drag it on the hero, or use the sliders.")

        self.win.jobs.run(key, work, ok, busy=f"Putting on: {name}")

    def _as_stored(self, hero: dict[str, Any], part: dict[str, Any]) -> dict[str, Any]:
        """This part as it is in the mod now, with what was changed while its file was being read."""
        return next((p for p in self.win.studio.edit("model", hero["model"]).get("parts") or [] if p["id"] == part["id"]), part)

    def _beside(self, hero: dict[str, Any], part: dict[str, Any]) -> None:
        """Store a part that is not the one shown now: its file took a while, and something else was opened."""
        e = self.win.studio.edit("model", hero["model"])
        parts = e.get("parts") or []
        new = tidy(copy.deepcopy(part))
        e["parts"] = [new if p["id"] == new["id"] else p for p in parts] if any(p["id"] == new["id"] for p in parts) else [*parts, new]
        self.page._save(e, hero)

    def _keep(self) -> None:
        look, sel, name = self.look, self.sel, f"{self.part.get('name') or 'Part'} of {self.win.hero['name']}"

        def ok(t: Any) -> None:
            self.win.open_accessories()
            self.win.accessories.show_mine(t.key)
            self.win.say(f"{name} is in your collection. Open another hero and put it on.")

        self.win.jobs.run("keep part", lambda: accessories.of_part(look.asset, look.pieces, sel, name), ok, busy="Keeping it")

    def _model_set(self, **new: Any) -> None:
        if self.part and self.part.get("model"):
            self.part["model"].update(new)
            self._commit()

    def _dropped(self, file: str, at: dict[str, Any] | None) -> None:
        ext = Path(file).suffix.lower()
        if not Path(file).is_file() or ext not in PICTURE_EXT + MODEL_EXT or not self.look or at is None or not at["key"]:
            self.win.take_file(file)
            return
        if ext in (".smd", ".dmx") and motion_and_mesh(Path(file)) == (True, False):
            self.win.take_file(file)
            return
        if at["key"].startswith("model:"):
            if ext in PICTURE_EXT:
                raise ModError(NOT_ON_A_MODEL)
            self.open(at["key"][6:])
        elif not self._mine(at):
            self._hit(at, False)
        if ext in PICTURE_EXT:
            self.add_picture(file, at)
        else:
            self._use(file, at)

    def _use(self, file: str, at: dict[str, Any] | None) -> None:
        """A file for the open part."""
        if Path(file).suffix.lower() in PICTURE_EXT:
            self.add_picture(file, at)
            return
        name = self.part["name"]
        if self._worn():
            options = [("again", f"A new version of: {name} (keeps place and size)"), ("wear", "Another accessory")]
        else:
            options = [("again", f"A new version of the model on: {name} (keeps place and size)")] if self.part.get("model") else []
            options += [("add", f"Add it to: {name}"), ("swap", f"Put it in place of: {name}")]
        what = core.ask(self, "Use this model", f"What should happen with {Path(file).name}?", [*options, ("all", "Use it as the hero's whole body")])
        if what == "all":
            self.page.import_model(file)
        elif what == "wear":
            self.win.open_accessories()
            self.win.accessories.add_file(file, wear=True)
        elif what:
            self.add_model(file, None if what == "again" else what == "add")
