"""The part panel's pictures: laying them on the surface, and painting."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QListWidgetItem

import modkit
import part_edit
import surface_print
from app import mod_core as core
from app.mod_widgets import thumb
from app.part_base import NOT_ON_A_MODEL, PLAIN, PRINT, PRINT_MORE, _fit
from modkit import ModError


class PrintsPart:
    def _pick_picture(self) -> None:
        if f := core.pick_file(self, "Put a picture or GIF on this part", core.PICTURES):
            self.add_picture(f)

    def add_picture(self, file: str, at: dict[str, Any] | None = None) -> None:
        """Lay a picture onto the open part, at a point of it or in the middle of the side that is seen."""
        if not self.part:
            raise ModError("Click the part of the hero the picture should go on, then try again.")
        if self._worn() or at and at["key"].startswith("model:"):
            raise ModError(NOT_ON_A_MODEL)
        if not self.sel:
            raise ModError("This part is not on the hero now, so a picture on it could not be seen. Click another part, then try again.")
        if self.part.get("hide") or (self.part.get("model") and not self.part["model"].get("add")):
            raise ModError("This part is not there any more, so a picture on it could not be seen. Show it again first.")
        look, pid = self.look, self.part["id"]
        point = self._rest_point(at) if at and self._mine(at) else self._middle()

        def work() -> tuple[str, float]:
            kept = modkit.keep_import(file)
            im = look.import_picture(kept, 1024)
            return kept, im.width / im.height

        def ok(out: tuple[str, float]) -> None:
            if look is not self.look or not self.part or self.part["id"] != pid:
                self.win.say("The picture was not used, as another part was picked in the meantime.")
                return
            q = {"file": out[0], **self._fitted(point, out[1])}
            self._change(prints=[*(self.part.get("prints") or []), q])
            self.prints.setCurrentRow(self.prints.count() - 1)
            self.win.say("The picture is on. Drag it on the model to move it.")

        self.win.jobs.run(("print", pid, file), work, ok, busy="Fitting the picture")

    def _fitted(self, point: tuple[np.ndarray, np.ndarray], aspect: float, share: float = 0.5) -> dict[str, Any]:
        c, n, _a = self._skin()
        at, normal = self._spot(*point)
        return surface_print.fit(c, n, at, normal, aspect, share)

    def _lay(self, i: int, point: np.ndarray, normal: np.ndarray) -> None:
        """Slide a picture to another point; it follows the shape there."""
        q = self.part["prints"][i]
        at, n = self._spot(point, normal)
        c, nor, _a = self._skin()
        w = float(q.get("width") or 6)
        right, up, n = surface_print.frame(n)
        kx, ky = surface_print.bends(c, nor, at, right, up, n, max(1.5, 0.75 * max(w, w * self._aspect(q["file"]))))
        q.pop("move", None)
        q.pop("rot", None)
        q.update(at=[round(float(x), 3) for x in at], normal=[round(float(x), 4) for x in n], bend=[round(kx, 5), round(ky, 5)])
        self._live()
        self._show_print()

    def _now(self) -> dict[str, Any] | None:
        i, prints = self.prints.currentRow(), (self.part or {}).get("prints") or []
        return prints[i] if 0 <= i < len(prints) else None

    def _print_placed(self, which: tuple[str, int]) -> None:
        q = self._now()
        if not q:
            return
        key, i = which
        field = "rot" if key == "turn" else key
        v = self.pplace[which].value()
        now = [float(x) for x in q.get(field) or [PLAIN[key]] * 3]
        if i == 3:
            now = [round(x * v / max(float(np.prod(now)) ** (1 / 3), 1e-6), 4) for x in now]
        else:
            now[i] = v
        q[field] = now
        self._live()
        for (k, j), s in self.pplace.items():
            if k == "size" == key and j != i:
                s.setValue(float(np.prod(now)) ** (1 / 3) if j == 3 else now[j])

    def _print_live(self, **new: Any) -> None:
        if q := self._now():
            q.update(new)
            self._live()

    def _print_set(self, **new: Any) -> None:
        if q := self._now():
            q.update({k: v if v else None for k, v in new.items()})
            self._commit()

    def _print_on(self, i: int, on: bool) -> None:
        prints = (self.part or {}).get("prints") or []
        if 0 <= i < len(prints):
            prints[i]["on"] = None if on else False
            self._commit()

    def _print_remove(self) -> None:
        i = self.prints.currentRow()
        if self._now():
            self._change(prints=[q for j, q in enumerate(self.part["prints"]) if j != i])

    def _fill_part(self) -> None:
        if q := self._now():
            q.update(self._fitted(self._middle(), 1 / self._aspect(q["file"]), 1.0), tall=None, move=None, rot=None, size=None)
            c, _n, _a = self._skin()
            right, up, _o = surface_print.frame(q["normal"], float(q.get("turn") or 0))
            wide, high = np.ptp(c @ right), np.ptp(c @ up)
            q["width"] = round(float(min(80.0, 1.1 * max(wide, high / self._aspect(q["file"])))), 2)
            q["depth"] = round(float(min(20.0, 0.5 * max(np.ptp(c, axis=0)))), 1)
            self._commit()

    def _refit(self) -> None:
        if q := self._now():
            q.update(self._fitted((np.asarray(q["at"], float), np.asarray(q["normal"], float)), 1 / self._aspect(q["file"])), tall=None, turn=None, wrap=None, depth=None, move=None, rot=None, size=None)
            self._commit()

    def _fill_prints(self) -> None:
        prints, i = self.part.get("prints") or [], self.prints.currentRow()
        self.sec_prints.setVisible(bool(prints))
        if not prints:
            self.ptool.setCurrent("")
            self._hint()
        self.prints.blockSignals(True)
        self.prints.clear()
        for q in prints:
            it = QListWidgetItem(core.own_name(q["file"]), self.prints)
            it.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Checked if q.get("on", True) is not False else Qt.CheckState.Unchecked)
            try:
                im = self.look.import_picture(q["file"], 1024)
            except (RuntimeError, OSError):
                it.setText(it.text() + "  (the file is gone)")
                continue
            it.setIcon(QIcon(thumb(core.to_qimage(np.asarray(core.shrink(im, 60).convert("RGBA"))), 30, 30)))
        self.prints.setCurrentRow(min(max(i, 0), len(prints) - 1))
        self.prints.blockSignals(False)
        _fit(self.prints, 140)
        self._show_print()

    def _show_print(self) -> None:
        q = self._now()
        if not q:
            return
        for (key, idx), s in self.pplace.items():
            if not s._dragging:
                field = "rot" if key == "turn" else key
                v = q.get(field) or [PLAIN[key]] * 3
                s.setValue(float(np.prod(v)) ** (1 / 3) if idx == 3 else v[idx])
        for key, *_x, default, _u in (*PRINT, *PRINT_MORE):
            if not self.psliders[key]._dragging:
                self.psliders[key].setValue(default if q.get(key) is None else q[key])
        self.chk_both.setChecked(bool(q.get("both")))
        self.chk_pattern.setChecked(q.get("mode") == "pattern")
        self.chk_flip.setChecked(bool(q.get("flip")))
        self.chk_both.setEnabled(q.get("mode") != "pattern")

    def _material(self) -> str:
        stems = {k.split("|")[1] for k in self.sel}
        if len(stems) != 1:
            raise ModError("What you picked is made of several materials, each with a texture of its own. Pick one part of it first.")
        path = self.look.skin_of(self.pieces.regions[next(iter(self.sel))])
        if not path and not self._own():
            raise ModError("The texture of this part was not found in the game's files.")
        return path

    def _pick_texture(self) -> None:
        self._material()
        if f := core.pick_file(self, "Use my own texture", core.PICTURES):
            self._change(picture=modkit.keep_import(f))

    def _paint(self) -> None:
        path, look, pid, hero = self._material(), self.look, self.part["id"], self.win.hero
        mine, skin = self.part.get("picture") or "", self.win.studio.edit("material", path)
        region, mods = self.pieces.regions[next(iter(self.sel))], self.win.preview.mods(path).get("mods") or []

        def write(f: str | Path) -> str:
            if mine:
                modkit.open_picture(modkit.source_path(mine)).save(f)
            elif not path:
                im = Image.fromarray(part_edit.own_picture(region.prim)).convert("RGB")
                (im if min(im.size) >= 64 else im.resize((1024, 1024))).save(f)
            else:
                m = look.material(path, mods)
                swap = (skin.get("textures") or {}).get(m.key, "")
                src = modkit.source_path(swap) if swap else m.picture_path(m.key)
                if not src:
                    raise ModError("This part has no texture to paint on. Use \"Put a picture on it\" or change its colour.")
                modkit.open_picture(src, "RGB").save(f)
            return str(f)

        def use(kept: str) -> None:
            e = self.win.studio.edit("model", hero["model"])
            part = next((p for p in e.get("parts") or [] if p["id"] == pid), None)
            if part:
                part["picture"] = kept
                part.pop("on", None)
                self.page._save(e, hero)
            elif self.part and self.part["id"] == pid:
                self._change(picture=kept)
            else:
                raise ModError("The part you painted on is not in the list any more. Pick it again and press \"Paint on it\".")

        self.win.paint.open(("part", hero["model"], pid), f"{self.part['name']}", mine, write, use)
