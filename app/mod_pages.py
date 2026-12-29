"""Pages of the mod window: Skins, Models and what all pages share."""

from __future__ import annotations

import re
import shutil
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image
from PySide6.QtCore import QItemSelectionModel, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QIcon
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QHBoxLayout, QHeaderView, QLabel, QListWidget, QListWidgetItem, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

import model_swap
import modkit
import part_edit
from app import full_text, mode
from app import mod_core as core
from app.mod_preview import DRAG_SIZE, Look, mesh_part
from app.part_base import LIGHTER, LIGHTER_TIP, lighter_line, lighter_words, may_keep
from app.part_panel import PartPanel
from app.mod_widgets import PAINT_TIP, PATH, ColorPanel, PathList, Percent, SlotRow, button, label, row, scroll, thumb
from app.theme import C
from app.widgets import CollapsibleSection
from modkit import ModError


class Page(QWidget):
    """One tab. `win` is the mod window: game, studio (the project), jobs, preview and hero."""

    TITLE = TEXT = ""

    def __init__(self, win: Any) -> None:
        super().__init__(objectName="PanelBody")
        self.win = win
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(12, 10, 12, 10)
        self.lay.setSpacing(8)
        head = QLabel(self.TITLE)
        head.setStyleSheet("font-size: 13pt; font-weight: 600;")
        self.b_help = button("?", self._help, "How this page works, step by step")
        self.b_help.setFixedSize(26, 26)
        self.b_help.setStyleSheet("padding: 0;")
        self.lay.addLayout(row(head, self.b_help, stretch=0))
        self.lay.addWidget(label(self.TEXT, dim=True))
        self.build()

    def _help(self) -> None:
        from app import help_window
        help_window.open_help(self.win)

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        """In a low window the lists get smaller first; only then does the page scroll."""
        return self.lay.minimumHeightForWidth(width)

    def build(self) -> None: ...

    def set_hero(self, hero: dict[str, Any]) -> None: ...

    def hero_ready(self, look: Look) -> None: ...

    def on_change(self, kind: str, path: str) -> None: ...

    def on_show(self) -> None: ...

    def on_hide(self) -> None: ...

    def on_mode(self) -> None: ...

    def select(self, path: str) -> None: ...

    @property
    def look(self) -> Look | None:
        return self.win.preview.look

    def put(self, e: dict[str, Any], name: str, of_hero: bool = True, hero: dict[str, Any] | None = None) -> None:
        self.win.studio.put(self.labelled(e, name, of_hero, hero))

    def labelled(self, e: dict[str, Any], name: str, of_hero: bool = True, hero: dict[str, Any] | None = None) -> dict[str, Any]:
        """`hero` is the one the change was made for; another one may be open by the time an import is done."""
        hero = hero or self.win.hero
        if e.get("type") == "image" and of_hero:
            hero = self.win.game.main_form(hero)
        e["label"] = f"{hero['name']}: {name}".removesuffix(": ") if of_hero else name
        if of_hero:
            e["hero"] = hero["id"]
        return e


SLOT_ORDER = ["Color", "Normal", "Roughness", "Metalness", "SelfIllumMask", "AmbientOcclusion", "Translucency"]
MORE_NAMES = {"NprTramsissiveColor": "Light shining through", "NprOutlineMask": "Outline", "AltTextureReveal": "Alternate colour mask", "JitterMask": "Flicker mask"}


def slot_base(key: str) -> str:
    return re.sub(r"^(Texture|g_t)|\d$", "", key)


def slot_name(key: str) -> str:
    return MORE_NAMES.get(slot_base(key)) or modkit.slot_label(key)


class SkinsPage(Page):
    TITLE = "Skins"
    TEXT = "Recolour the outfit or paint your own. Click a part here or on the model. Hold Ctrl or Shift to pick several."

    def build(self) -> None:
        self.path = ""
        self.shown_color: dict[str, Any] = {}
        self._sent: dict[Any, dict[str, dict[str, Any]]] = {}
        self.mat: core.Material | None = None
        self.list = PathList(QSize(34, 34))
        self.list.setMinimumHeight(118)
        self.list.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self.list.chosen.connect(self._open)
        self.list.itemSelectionChanged.connect(self._selected)
        self.lay.addWidget(self.list, 2)
        self.b_paint = button("Paint on it", lambda: self._paint(self.mat.key), PAINT_TIP)
        self.b_main = button("Use my own picture", self._replace_main, "Replace the picture or animated GIF that gives this part its colours")
        both = QHBoxLayout()
        both.setSpacing(6)
        both.addWidget(self.b_paint, 1)
        both.addWidget(self.b_main, 1)
        self.lay.addLayout(both)
        self.lbl_note = label()
        self.lbl_note.setStyleSheet(f"color: {C['accent']};")
        self.lbl_note.hide()
        self.lay.addWidget(self.lbl_note)
        inner = QWidget()
        col = QVBoxLayout(inner)
        col.setContentsMargins(0, 0, 6, 0)
        col.setSpacing(6)
        self.colors = ColorPanel()
        self.colors.live.connect(self._live)
        self.colors.done.connect(self._done)
        self.several = QWidget()
        s = QVBoxLayout(self.several)
        s.setContentsMargins(0, 0, 0, 0)
        s.setSpacing(4)
        self.lbl_several = label()
        s.addWidget(self.lbl_several)
        s.addLayout(row(button("Same colours for all selected", self._same_colors, "Give every selected part exactly the colour settings below")))
        self.several.hide()
        col.addWidget(self.several)
        col.addWidget(self.colors)
        head = label("Pictures of this part")
        head.setStyleSheet("font-weight: 600;")
        col.addWidget(head)
        col.addWidget(label("Press Paint to change one in your paint program; every save shows up here. The preview shows the colour picture; bumps, shine and glow show in the game.", dim=True))
        self.slots = QVBoxLayout()
        col.addLayout(self.slots)
        self.more = mode.advanced(CollapsibleSection("More pictures", False))
        col.addWidget(self.more)
        self.adv = mode.advanced(CollapsibleSection("Raw material values", False), lambda: bool(getattr(self, "mat", None) and self._edit().get("settings")))
        self.adv.body_layout.addWidget(label("For the curious. Clear a value to get the game's one back.", dim=True))
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["Setting", "Value"])
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setMinimumHeight(220)
        self.table.itemChanged.connect(self._value_edited)
        self.adv.body_layout.addWidget(self.table)
        col.addWidget(self.adv)
        col.addStretch(1)
        self.body = inner
        self.lay.addWidget(scroll(inner), 5)
        self._enable(False)
        self._merged = ""
        self.win.preview.fitted.connect(lambda _k: self._marks())

    def _enable(self, on: bool) -> None:
        self.body.setEnabled(on)
        self.b_main.setEnabled(on)
        self.b_paint.setEnabled(on)

    def set_hero(self, hero: dict[str, Any]) -> None:
        self.path, self.mat = "", None
        self._mods, self._merged = {}, ""
        self._enable(False)
        self.names = core.material_names(self.win.game.materials(hero["model"]), hero)
        self.list.fill([(p, n) for p, n in self.names.items()], keep=False)
        self._marks()

    def hero_ready(self, look: Look) -> None:
        on, off = look.used, [m for m in look.materials if m not in look.used]
        self.list.fill([(p, self.names[p]) for p in on + off])
        self._marks()
        for p in on + off:
            self._thumb(p)
        if not self.path and self.list.count():
            self.list.setCurrentRow(0)
        elif self.path:
            self._open(self.path)

    def _marks(self) -> None:
        for i in range(self.list.count()):
            it = self.list.item(i)
            self.list.mark(it, self.win.studio.has("material", it.data(PATH)))
            if it.icon().isNull():
                it.setIcon(QIcon(thumb(None, 34, 34)))
            if self.look:
                text = {"replaced": "  (replaced by your model)", "hidden": "  (hidden in your mod)", "at times": "  (only shown at times)"}
                it.setText(self.names[it.data(PATH)] + text.get(self.gone(it.data(PATH)), ""))
        self._show_note()

    def gone(self, path: str) -> str:
        """Why this part can't be seen: "replaced" by the user's own model, "hidden", "at times" in the game itself, or "" when it is there."""
        look, pv = self.look, self.win.preview
        if path not in look.used:
            return "at times"
        if not pv.edited or path in pv.on_screen():
            return ""
        e = modkit.find_edit(self.win.studio.project, "model", look.hero["model"]) or {}
        off = [*(e.get("replace") or []), *(h for h in e.get("hide") or [] if h not in (e.get("_hide_before") or []))] if e.get("file") else []
        return "replaced" if any(look.by_stem.get(p.material_name.lower()) == path and mesh_part(p.mesh_name) in off for p in look.visible.primitives) else "hidden"

    def _show_note(self) -> None:
        """What the user has to know about the open part before colouring it."""
        why = self.gone(self.path) if self.look and self.path else ""
        text = {"replaced": "Your own model takes the place of this part, so a change here can't be seen. To colour your model, open the Body and clothes page and click a piece of it.",
                "hidden": "This part is hidden in your mod, so a change here can't be seen. You can show it again on the Body and clothes page."}.get(why, "")
        if not text and self._merged:
            text = f"{self._merged} paints this part too. Your changes start from its picture."
        self.lbl_note.setText(text)
        self.lbl_note.setVisible(bool(text))

    def _thumb(self, path: str) -> None:
        look, e = self.look, {**self.win.studio.edit("material", path), **self.win.preview.mods(path)}

        def work() -> Any:
            t = look.texture(path, e, 96)
            if t is None:
                return None
            return core.to_qimage(np.asarray(core.shrink(Image.frombuffer("RGBA", (t[0], t[1]), t[2]).convert("RGB"), 96)))

        def show(im: Any) -> None:
            if look is self.look and (it := self.list.item_of(path)):
                it.setIcon(QIcon(thumb(im, 34, 34)))

        self.win.jobs.run(("skin thumb", path), work, show, lambda _e: None, light=True)

    def on_change(self, kind: str, path: str) -> None:
        if kind in ("", "material", "vpk"):
            self._marks()
            if self.look:
                for p in [path] if path else self.list.paths():
                    if p in self.look.materials:
                        self._thumb(p)
            if self.look and self.path and self.win.preview.mods(self.path) != self._mods:
                self._open(self.path, show=False)
            elif self.mat and path in ("", self.path):
                self._fill()

    def select(self, path: str) -> None:
        self.list.select(path)


    def _open(self, path: str, show: bool = True) -> None:
        self.path = path
        look, mods = self.look, self.win.preview.mods(path)
        self._mods, self._merged = mods, ""
        if not look:
            return
        if self.mat is None or self.mat.path != path:
            self.mat = None
            self._enable(False)

        def ok(out: tuple[core.Material, str]) -> None:
            if look is self.look and path == self.path and mods == self._mods:
                self.mat, self._merged = out
                self._enable(True)
                self._fill()
                self._show_note()

        mine = self._edit().get("textures") or {}
        called = {e["file"]: e.get("label") or core.own_name(e["file"]) for e in self.win.studio.edits if e["type"] == "vpk"}

        def read() -> tuple[core.Material, str]:
            merged = mods.get("mods") or []
            m = look.material(path, merged)
            if m.key and path in look.used:
                try:
                    m.picture(m.key, mine.get(m.key, ""), DRAG_SIZE)
                except RuntimeError:
                    pass
            return m, " and ".join(dict.fromkeys(called[x["file"]] for x in merged if modkit.with_mods(look.game, path, [x]) is not look.game))

        self.win.jobs.run("material", read, ok, busy="Reading the skin")
        if show:
            self.win.preview.highlight(path, *self.picked())
        self._show_several()
        self._show_note()

    def picked(self) -> list[str]:
        """The part that is open, then the others that are selected with it."""
        rest = [it.data(PATH) for it in self.list.selectedItems() if it.data(PATH) != self.path]
        return [self.path, *rest] if self.path else []

    def _selected(self) -> None:
        chosen, now = self.list.selectedItems(), self.list.currentItem()
        if not chosen:
            if now:
                now.setSelected(True)
            return
        if now not in chosen:
            self.list.selectionModel().setCurrentIndex(self.list.indexFromItem(chosen[0]), QItemSelectionModel.SelectionFlag.NoUpdate)
            return
        if self.look and self.path == now.data(PATH):
            self.win.preview.highlight(*self.picked())
        self._show_several()

    def _show_several(self) -> None:
        n = len(self.picked())
        self.several.setVisible(n > 1)
        self.lbl_several.setText(f"{n} parts are selected. A colour you change here changes on all of them.")

    def _edit(self) -> dict[str, Any]:
        return self.win.studio.edit("material", self.path)

    def _store(self, e: dict[str, Any]) -> None:
        self.put(e, self.names[self.path])

    def on_mode(self) -> None:
        if self.mat:
            self._fill()

    def _live(self, color: dict[str, Any]) -> None:
        if self.mat:
            self.win.preview.compare_edited()
            for p in self.picked():
                if p == self.path or not self._off(p):
                    self.win.preview.live_material(p, self._colored(p, color))

    def _off(self, path: str) -> bool:
        return not self.win.studio.edit("material", path).get("on", True)

    def _colored(self, path: str, color: dict[str, Any]) -> dict[str, Any]:
        """The edit of a part with the new colours. The other selected parts take over only what was changed just now."""
        e = self.win.studio.edit("material", path)
        if path != self.path and not self.colors.resetting:
            new = {k for k, v in color.items() if v != self.shown_color.get(k)}
            if new & {"tint", "tint_amount"}:
                new |= {"tint", "tint_amount"}
            color = {**modkit.COLOR_DEFAULTS, **(e.get("color") or {}), **{k: color[k] for k in new}}
        return {**e, "color": color}

    def _done(self, color: dict[str, Any]) -> None:
        if self.mat:
            self._store_colors({p: self._colored(p, color)["color"] for p in self.picked()})

    def _same_colors(self) -> None:
        if self.mat:
            self._store_colors(dict.fromkeys(self.picked(), self.colors.value()))

    def _store_colors(self, colors: dict[str, dict[str, Any]]) -> None:
        jobs = self.win.jobs
        for k in jobs.under_way("colours"):
            if set(k[1:]) & set(colors):
                jobs.cancel(k)
                colors = {**self._sent.get(k, {}), **colors}
        full = lambda c: {**modkit.COLOR_DEFAULTS, **(c or {})}  # noqa: E731
        same = [p for p, c in colors.items() if full(c) == full(self.win.studio.edit("material", p).get("color"))]
        off = [p for p in colors if p not in same and p != self.path and self._off(p)]
        for p in same:
            self.win.preview.show_material(p)
        if off:
            self.win.say(f"{', '.join(self.names[p] for p in off)}: switched off in your mod, so it was left as it is. Switch it on to colour it too.")
        colors = {p: c for p, c in colors.items() if p not in same and p not in off}
        if not colors:
            return
        if list(colors) == [self.path]:
            self._store({**self._edit(), "color": colors[self.path]})
            return
        look, hero, names, project = self.look, self.win.hero, self.names, self.win.studio.project

        def ok(with_picture: list[str]) -> None:
            if project is not self.win.studio.project:
                return
            studio = self.win.studio
            studio.put_all([self.labelled({**studio.edit("material", p), "color": colors[p]}, names[p], hero=hero) for p in with_picture])
            studio.touch("material")

        self._sent = {("colours", *colors): colors, **{k: v for k, v in self._sent.items() if k in jobs.under_way("colours")}}
        jobs.run(("colours", *colors), lambda: [p for p in colors if look.material(p).key], ok, busy="Colouring the parts")

    def _fill(self) -> None:
        m, e = self.mat, self._edit()
        self.colors.set(e.get("color"))
        self.shown_color = self.colors.value()
        self.colors.setEnabled(bool(m.key))
        self.b_main.setEnabled(bool(m.key))
        self.b_paint.setEnabled(bool(m.key))
        self._show_several()
        for lay in (self.slots, self.more.body_layout):
            while lay.count():
                if w := lay.takeAt(0).widget():
                    w.hide()
                    w.deleteLater()
        flat = [k for k, v in m.vals.items() if k.startswith(("Texture", "g_t")) and v.startswith("[") and not k.endswith(("Offset", "Scale", "Center"))]
        keys = [*modkit.texture_slots(m.vals), *flat]
        rank = lambda k: (k != m.key, SLOT_ORDER.index(b) if (b := slot_base(k)) in SLOT_ORDER else 99, k)  # noqa: E731
        custom = e.get("textures") or {}
        for k in sorted(keys, key=rank):
            mine = custom.get(k, "")
            state = core.own_name(mine) if mine else "one flat colour" if k in flat else ""
            w = SlotRow(slot_name(k), state, bool(mine), lambda k=k: self._replace(k), lambda k=k: self._export(k), lambda k=k: self._undo(k),
                        lambda k=k: self._paint(k))
            w.key = k
            main = bool(mine) or k == m.key or (slot_base(k) in SLOT_ORDER and k not in flat and "/default/" not in m.vals[k])
            (self.slots if main else self.more.body_layout).addWidget(w)
            if main and not mine and k != m.key and slot_base(k) in ("Normal", "Roughness", "Metalness", "SelfIllumMask", "AmbientOcclusion") and mode.simple():
                w.hide()
            self._slot_thumb(w, k, mine)
        self._fill_table(e)

    def _slot_thumb(self, w: SlotRow, key: str, mine: str) -> None:
        m = self.mat

        def work() -> Any:
            pic = m.picture(key, mine, 96)
            return None if pic is None else core.to_qimage(np.ascontiguousarray(pic[..., :3]))

        def show(im: Any) -> None:
            if m is self.mat:
                try:
                    w.pic.setPixmap(thumb(im, 48, 48))
                except RuntimeError:
                    pass

        self.win.jobs.run(("slot thumb", key), work, show, lambda _e: None, light=True)

    def _replace_main(self) -> None:
        self._replace(self.mat.key)

    def _replace(self, key: str) -> None:
        if f := core.pick_file(self, f"Picture for {slot_name(key)}", core.PICTURES):
            self.use_picture(f, key)

    def use_picture(self, file: str, key: str = "") -> None:
        if not self.mat:
            raise ModError("Pick a part of the hero on the Skins page first.")
        key, path, name, hero = key or self.mat.key, self.path, self.names[self.path], self.win.hero

        mat, colour = self.mat, key == self.mat.key

        def work() -> tuple[str, bool]:
            return modkit.keep_import(file), see_through(mat, file) if colour else bool(modkit.open_picture(file).close())

        def ok(out: tuple[str, bool]) -> None:
            kept, holes = out
            if holes:
                what = core.ask(self, "A see-through picture", f"{Path(file).name} has a see-through background, like a logo or a sticker. What should happen with it?",
                                [("lay", "Lay it on one part of the clothes, where I click"), ("all", f"Use it on all of: {name}. The see-through places keep the game's picture")])
                if what == "lay":
                    self.win.show_page("models")
                    self.win.pages["models"].panel.wait_with(file)
                elif what:
                    self.win.jobs.run(("import", path, key), lambda: filled(mat, file), lambda f: self._use(f, key, path, name, hero), busy="Reading the picture")
                return
            self._use(kept, key, path, name, hero)
            self.win.say(f"{hero['name']}: {name} has your picture now.")

        self.win.jobs.run(("import", path, key), work, ok, busy="Reading the picture")

    def _use(self, kept: str, key: str, path: str, name: str, hero: dict[str, Any]) -> None:
        e = self.win.studio.edit("material", path)
        if (e.get("textures") or {}).get(key) == kept and e.get("on", True):
            return
        e["textures"] = {**(e.get("textures") or {}), key: kept}
        if self.win.hero is hero:
            self.win.preview.compare_edited()
        self.put(e, name, hero=hero)

    def _paint(self, key: str) -> None:
        m, path, name, hero = self.mat, self.path, self.names[self.path], self.win.hero
        mine = (self._edit().get("textures") or {}).get(key, "")
        self.win.paint.open(("material", path, key), self._file_stem(key), mine, lambda f: self._write(m, key, f, mine),
                            lambda kept: self._use(kept, key, path, name, hero))

    def _file_stem(self, key: str) -> str:
        return f"{Path(self.path).stem.split('.')[0]}_{slot_name(key).split(' (')[0].lower().replace(' ', '_')}"

    @staticmethod
    def _write(m: core.Material, key: str, f: str | Path, mine: str = "") -> str:
        """Save a picture of the material as PNG: the user's own one, or the game's."""
        src = m.picture_path(key)
        if mine:
            modkit.open_picture(modkit.source_path(mine)).save(f)
        elif src and key == m.key:
            im = modkit.open_picture(src, "RGB")
            (im if min(im.size) >= 64 else im.resize((1024, 1024))).save(f)
        elif src:
            shutil.copy2(src, f)
        else:
            Image.fromarray(m.picture(key)).resize((1024, 1024)).save(f)
        return str(f)

    def _undo(self, key: str) -> None:
        e = self._edit()
        (e.get("textures") or {}).pop(key, None)
        self._store(e)

    def _export(self, key: str) -> None:
        m = self.mat
        f = core.save_file(self, "Save the picture", f"{self._file_stem(key)}.png", "PNG picture (*.png)")
        if f:
            self.win.jobs.run("export", lambda: self._write(m, key, f), lambda p: self.win.say(f"Saved {p}. Paint on it, then press Replace."), busy="Saving the picture")


    def _fill_table(self, e: dict[str, Any]) -> None:
        m, mine = self.mat, e.get("settings") or {}
        self.adv.mode_again()
        keys = [k for k, v in m.vals.items() if k not in modkit.texture_slots(m.vals) and k not in (m.key, "shader")]
        self.table.blockSignals(True)
        self.table.setRowCount(len(keys))
        for i, k in enumerate(keys):
            name, val = QTableWidgetItem(k), QTableWidgetItem(str(mine.get(k, m.vals[k])))
            name.setFlags(Qt.ItemFlag.ItemIsEnabled)
            name.setToolTip(k)
            val.setToolTip(f"The game's value: {m.vals[k]}")
            if k in mine:
                val.setForeground(QColor(C["accent"]))
            self.table.setItem(i, 0, name)
            self.table.setItem(i, 1, val)
        self.table.blockSignals(False)

    def _value_edited(self, it: QTableWidgetItem) -> None:
        if it.column() != 1 or not self.mat:
            return
        key, text, e = self.table.item(it.row(), 0).text(), it.text().strip().replace('"', ""), self._edit()
        s = dict(e.get("settings") or {})
        if text and not same_kind(text, self.mat.vals[key]):
            self._fill_table(e)
            raise ModError(f"{key} needs {'numbers in the form' if self.mat.vals[key].startswith('[') else 'a number like'} {self.mat.vals[key]}. Your value was not used.")
        s.pop(key, None)
        if text and text != self.mat.vals[key]:
            s[key] = text
        e["settings"] = s
        self._store(e)


def same_kind(new: str, old: str) -> bool:
    """A number stays a number, and [a b c d] keeps its count; anything else is free text."""
    num = r"-?\d+(\.\d+)?"
    if re.fullmatch(num, old):
        return bool(re.fullmatch(num, new))
    if re.fullmatch(rf"\[\s*{num}(\s+{num})*\s*\]", old):
        return bool(re.fullmatch(rf"\[\s*{num}(\s+{num})*\s*\]", new)) and len(new.strip("[] ").split()) == len(old.strip("[] ").split())
    return True


def see_through(mat: core.Material, file: str) -> bool:
    """A sticker: partly solid and partly empty, while the game's own picture is not cut out the same way."""
    im = modkit.open_picture(file).convert("RGBA")
    a = np.asarray(im.getchannel("A").resize((128, 128)))
    if (a < 8).mean() < 0.02 or (a > 247).mean() < 0.02:
        return False
    old = mat.picture(mat.key, size=128)
    return old is None or float(np.abs(np.asarray(Image.fromarray(old).getchannel("A").resize((128, 128)), int) - a).mean()) > 12


def filled(mat: core.Material, file: str) -> str:
    """The picture with the game's own behind its empty places."""
    im = modkit.open_picture(file).convert("RGBA")
    src = mat.picture_path(mat.key)
    if src:
        old = modkit.open_picture(src, "RGB").convert("RGBA")
        size = (max(im.width, old.width), max(im.height, old.height))
        im = Image.alpha_composite(old.resize(size), im.resize(size))
    im = im.convert("RGB")
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / f"{Path(file).stem}.png"
        im.save(f)
        return modkit.keep_import(f)


WEAPON = re.compile(r"(^|[^a-z])(gun|pistol|rifle|shotgun|weapon|sword|knife|book)")


def fit_height(lst: QListWidget, most: int) -> None:
    lst.setFixedHeight(min(most, max(24, lst.sizeHintForRow(0)) * max(1, lst.count()) + 6))


FITS = {"native": "This model already uses the hero's own skeleton, so it moves exactly like the original.",
        "rigged": "Its skeleton was recognised, and the model was re-posed joint by joint onto the hero. Arms and legs always get the hero's length, so that every "
                  "animation fits. A cape or hair moves along with the body. To let it swing, click it in the 3D view and tick \"This part swings\".",
        "loose": "It has no skeleton this editor knows. It was scaled to the hero's size, and every point follows the nearest part of the original body. "
                 "If the arms or legs bend badly, give the model a skeleton first (the free website Mixamo does it for you) and import that file.",
        "unknown": "It has a skeleton, but with bone names this editor doesn't know, so it is not used: every point follows the nearest part of the original body. "
                   "Rename the bones in Blender and import it again: Hips, Spine, Neck, Head, and for each side Shoulder.L, UpperArm.L, LowerArm.L, Hand.L, "
                   "UpperLeg.L, LowerLeg.L, Foot.L (and the same with .R)."}


KEPT = ("scale", "turn", "offset", "cloth", "fit", "thick", "own_materials", "all_points", "replace", "hide", "_hide_before")


def same_file(file: str) -> str:
    """The name two versions of one model share, whatever keep_import made of it; "" when nothing of the name is left to tell by."""
    full = core.own_name(file).lower()
    name, letters = re.sub(r"[^a-z0-9_-]+", "_", full)[:40], [c for c in full if c.isalpha()]
    lost = sum(not c.isascii() for c in letters) * 2 >= max(1, len(letters))
    return "" if lost and letters or not re.search(r"[a-z0-9]", name) else name


class ModelsPage(Page):
    TITLE = "Body and clothes"
    TEXT = "Change single parts, or put in a whole new model."

    def build(self) -> None:
        inner = QWidget()
        page = QVBoxLayout(inner)
        page.setContentsMargins(0, 0, 6, 0)
        page.setSpacing(6)
        self.panel = PartPanel(self)
        page.addWidget(self.panel)
        self.whole = CollapsibleSection("A whole new model", False)
        page.addWidget(self.whole)
        col = self.whole.body_layout
        col.addWidget(button("Import a model", self._pick, "GLB, FBX, OBJ, GLTF, BLEND, STL or PLY. You can also drop the file on this window."))
        self.sec_meshes = CollapsibleSection("Sections of the original", False)
        self.sec_meshes.body_layout.addWidget(label("The game's own division. Untick a section to hide it in the game.", dim=True))
        self.parts = QListWidget()
        full_text.wrap(self.parts)
        self.parts.itemChanged.connect(lambda it: self._later(self._part_ticked, it.data(PATH), it.checkState() == Qt.CheckState.Checked))
        self.parts.itemClicked.connect(lambda it: self.win.preview.highlight_part(it.data(PATH)))
        self.sec_meshes.body_layout.addWidget(self.parts)
        page.addWidget(mode.advanced(self.sec_meshes, lambda: bool(self._hides())))
        self.box = QWidget()
        b = QVBoxLayout(self.box)
        b.setContentsMargins(0, 8, 0, 0)
        b.setSpacing(6)
        self.lbl_file = label()
        self.lbl_file.setStyleSheet("font-weight: 600;")
        b.addWidget(self.lbl_file)
        self.lbl_fit = label(dim=True)
        b.addWidget(self.lbl_fit)
        self.lbl_light = label(dim=True)
        b.addWidget(self.lbl_light)
        b.addWidget(label("To colour your model, put a picture on it or let a piece of it swing, click that piece in the 3D view."))
        self.cmb_part = QComboBox()
        self.cmb_part.activated.connect(lambda _i: self._set(replace=[self.cmb_part.currentData()]))
        b.addLayout(row(label("It replaces:", wrap=False), self.cmb_part, stretch=1))
        self.sliders: dict[str, Percent] = {}
        for key, text, lo, hi, default, unit in (("scale", "Size", 0.2, 3, 1.0, "%"), ("turn", "Turn", -180, 180, 0.0, "°"), ("x", "Forward / back", -40, 40, 0.0, " in"),
                                                 ("y", "Left / right", -40, 40, 0.0, " in"), ("z", "Up / down", -40, 40, 0.0, " in")):
            s = Percent(text, lo, hi, default, unit, {"%": 2, "°": 0}.get(unit, 1))
            s.value_changed.connect(lambda _v: self.win.preview.live_model(self._tuned(), True))
            s.edit_finished.connect(lambda: self._save(self._tuned()))
            self.sliders[key] = s
            b.addWidget(s)
        self.chk_loose = QCheckBox("Ignore the model's own skeleton")
        self.chk_loose.setToolTip("Try this when arms or legs come out twisted")
        self.chk_loose.clicked.connect(lambda on: self._set(fit="loose" if on else None))
        self.chk_cloth = QCheckBox("Loose cloth: let coats and hair swing")
        self.chk_cloth.setToolTip("The model takes over the original's swinging cloth. Turn it off if parts of it flap about. "
                                  "To let one piece swing by itself, click it in the 3D view and tick \"This part swings\".")
        self.chk_cloth.clicked.connect(lambda on: self._set(cloth=on))
        self.chk_own = QCheckBox("Always use my own pictures")
        self.chk_own.setToolTip("Your model has its own pictures anyway. Only a material with the same name as one of the hero's gets the hero's skin, unless this is ticked")
        self.chk_own.clicked.connect(lambda on: self._set(own_materials=on))
        self._points = 0
        self.chk_light = QCheckBox(LIGHTER)
        self.chk_light.setToolTip(LIGHTER_TIP)
        self.chk_light.clicked.connect(self._make_lighter)
        for w in (self.chk_loose, self.chk_cloth, self.chk_own, self.chk_light):
            b.addWidget(w)
        self.lbl_light.hide()
        self.chk_light.hide()
        b.addWidget(label("Pieces of your model (untick what you don't want)", dim=True))
        self.meshes = QListWidget()
        full_text.wrap(self.meshes)
        self.meshes.itemChanged.connect(lambda _it: self._later(self._mesh_ticked))
        b.addWidget(self.meshes)
        b.addLayout(row(button("Remove this model", self._remove)))
        col.addWidget(self.box)
        col.addSpacing(6)
        col.addWidget(label("To change the hero itself, open it in Blender. Every time you save there, it shows up here.", dim=True))
        col.addLayout(row(button("Open in Blender", self._to_blender, "The body, guns and pictures in one Blender file"),
                          button("For another program", self._export, "The hero as an FBX, GLB or SMD file, for Maya, Cascadeur, Unity and others")))
        page.addStretch(1)
        self.lay.addWidget(scroll(inner), 1)
        self.box.hide()
        self.win.preview.fitted.connect(self._show_fit)
        self.win.preview.fit_failed.connect(self._fit_failed)

    def _names(self) -> dict[str, str]:
        out: dict[str, str] = {}
        for p in self.look.parts:
            n = core.short_name(p, self.win.hero)
            out[p] = f"{n} ({p})" if n in out.values() else n
        return out

    @staticmethod
    def body_part(look: Look) -> str:
        """The part with the most vertices that is not a weapon."""
        size: dict[str, int] = {}
        for p in look.visible.primitives:
            size[mesh_part(p.mesh_name)] = size.get(mesh_part(p.mesh_name), 0) + len(p.v_rest) * (0 if p.is_default_prop else 1)
        return max(size, key=size.get)

    def set_hero(self, hero: dict[str, Any]) -> None:
        self.parts.clear()
        self.box.hide()
        self.panel.set_hero()

    def on_show(self) -> None:
        self.win.preview.vp.part_mode = True
        self.panel._show()

    def on_hide(self) -> None:
        self.panel._finish()
        vp = self.win.preview.vp
        vp.part_mode, vp.marks, vp.outline = False, [], {}
        vp.unsetCursor()
        vp.update()

    def hero_ready(self, look: Look) -> None:
        self._fill()
        self.panel.ready()

    def on_change(self, kind: str, path: str) -> None:
        if self.look and (not kind or (kind == "model" and path == self.look.hero["model"])):
            self._fill()
            self.panel.refresh()

    def _edit(self) -> dict[str, Any]:
        return self.win.studio.edit("model", self.look.hero["model"])

    def _hides(self) -> list[str]:
        return (self._edit().get("hide") or []) if self.look else []

    def _save(self, e: dict[str, Any], hero: dict[str, Any] | None = None) -> None:
        if not e.get("file"):
            e = {k: v for k, v in e.items() if k in ("id", "type", "path", "hide", "parts")}
        self.win.preview.compare_edited()
        self.put(e, "", hero=hero)

    def _set(self, **changes: Any) -> None:
        e = {**self._tuned(), **changes}
        if {"skip", "all_points"} & changes.keys() and self._takes_long(e, changes):
            return
        if {"fit", "replace"} & changes.keys() and any(part_edit.is_own(p) and p.get("prints") for p in e.get("parts") or []):
            try:
                e["parts"] = part_edit.carry(e["parts"], self.look.pieces_of(self._edit()), self.look.pieces_of(e), True)[0]
            except (RuntimeError, OSError):
                pass
        self._save(e)

    def _takes_long(self, e: dict[str, Any], changes: dict[str, Any]) -> bool:
        """Other pieces of a heavy model, or all its points: it is made lighter anew, with what was picked on it, before anybody sees it. That needs a job of its own."""
        look, old = self.look, self._edit()
        try:
            source = look.source(e["file"])
        except (RuntimeError, OSError):
            return False
        own = any(part_edit.is_own(p) for p in old.get("parts") or [])
        now, was = (model_swap.heavy(model_swap.shown(source, x), x) for x in (e, old))
        if not (now or was and own):
            return False
        key = ("import", old["path"], "points")
        stop = self.panel.lighter.begin(key)

        def work() -> list[dict[str, Any]]:
            self.panel.lighter.run(source, e, stop)
            pieces = look.pieces_of(e)
            return part_edit.relight(old["parts"], look.pieces_of(old), pieces) if own else old.get("parts") or []

        def ok(parts: list[dict[str, Any]]) -> None:
            now = self.win.studio.edit("model", old["path"])
            if any(now.get(k) != old.get(k) for k in ("file", "skip", "all_points", "fit", "replace", "parts")):
                if look is self.look and now.get("file") == old["file"]:
                    self._set(**changes)
                return
            self._save({k: v for k, v in {**now, **changes, "parts": parts}.items() if v is not None}, look.hero)

        def fail(exc: BaseException) -> None:
            if look is self.look:
                self._fill()
            self.win.jobs.on_error(exc)

        self.win.jobs.run(key, work, ok, fail, busy="Fitting the model")
        return True

    def _make_lighter(self, on: bool) -> None:
        if not on and self._points > model_swap.HARD_VERTS:
            self.chk_light.setChecked(True)
            may_keep(self._points)
        self._set(all_points=None if on else True)

    def _tuned(self) -> dict[str, Any]:
        e, v = self._edit(), {k: s.value() for k, s in self.sliders.items()}
        off = [v["x"], v["y"], v["z"]]
        e.update(scale=v["scale"] if v["scale"] != 1 else None, turn=v["turn"] or None, offset=off if any(off) else None)
        return {k: x for k, x in e.items() if x is not None}

    def _fill(self) -> None:
        e, names = self._edit(), self._names()
        self.sec_meshes.mode_again()
        self.parts.blockSignals(True)
        self.parts.clear()
        gone = e.get("replace") or [] if e.get("file") else []
        for p, n in names.items():
            it = QListWidgetItem(f"{n}  (replaced by your model)" if p in gone else f"{n}  (only shown at times)" if p in self.look.variants else n, self.parts)
            it.setData(PATH, p)
            it.setFlags(Qt.ItemFlag.ItemIsEnabled if p in gone else Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Unchecked if p in gone or p in (e.get("hide") or []) else Qt.CheckState.Checked)
        self.parts.blockSignals(False)
        fit_height(self.parts, 210)
        self.box.setVisible(bool(e.get("file")))
        if e.get("file"):
            self.whole.setExpanded(True)
        if not e.get("file"):
            return
        self.lbl_file.setText(f"Your model: {core.own_name(e['file'])}")
        self.cmb_part.clear()
        for p, n in names.items():
            self.cmb_part.addItem(n, p)
        self.cmb_part.setCurrentIndex(max(0, self.cmb_part.findData((gone or [""])[0])))
        off = e.get("offset") or [0, 0, 0]
        for k, v in (("scale", e.get("scale") or 1.0), ("turn", e.get("turn") or 0.0), ("x", off[0]), ("y", off[1]), ("z", off[2])):
            self.sliders[k].setValue(v)
        self.chk_loose.setChecked(e.get("fit") == "loose")
        self.chk_own.setChecked(bool(e.get("own_materials")))
        self.chk_light.setChecked(not e.get("all_points"))
        self._load_meshes(e)

    def _load_meshes(self, e: dict[str, Any]) -> None:
        look, f = self.look, e["file"]

        def show(a: Any) -> None:
            if look is not self.look:
                return
            count: dict[str, int] = {}
            for p in a.primitives:
                count[p.mesh_name] = count.get(p.mesh_name, 0) + len(p.v_rest)
            self.meshes.blockSignals(True)
            self.meshes.clear()
            for n, c in count.items():
                it = QListWidgetItem(f"{n}   ({c:,} points)", self.meshes)
                it.setData(PATH, n)
                it.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
                it.setCheckState(Qt.CheckState.Unchecked if n in (e.get("skip") or []) else Qt.CheckState.Checked)
            self.meshes.blockSignals(False)
            fit_height(self.meshes, 180)
            self._points = model_swap.points(model_swap.shown(a, e))
            self.chk_light.setVisible(self._points > model_swap.MAX_VERTS or bool(e.get("all_points")))
            self._show_points()

        self.win.jobs.run("meshes", lambda: look.source(f), show, lambda _e: self.meshes.clear())

    def _show_points(self) -> None:
        e = self._edit() if self.look else {}
        text = lighter_line(getattr(getattr(self.win.preview.edited, "pieces", None), "told", None), self._points, e) if e.get("file") else ""
        self.lbl_light.setText(text)
        self.lbl_light.setVisible(bool(text))

    def _show_fit(self, kind: str) -> None:
        self._show_points()
        self.lbl_fit.setStyleSheet("")
        if kind == "loose" and self.look and not self.chk_loose.isChecked() and len(self.look.source(self._edit()["file"]).skeleton.bones) > 8:
            kind = "unknown"
        self.lbl_fit.setText(FITS.get(kind, ""))
        kind = "loose" if kind == "unknown" else kind
        self.sliders["turn"].setVisible(kind == "loose")
        self.chk_loose.setVisible(kind != "loose" or self.chk_loose.isChecked())
        if self.look:
            self.chk_cloth.setChecked(bool(self._edit().get("cloth", kind == "native")))
            self.chk_cloth.setVisible(kind != "rigged")

    def _fit_failed(self, exc: Exception) -> None:
        self.box.show()
        self.lbl_light.hide()
        self.lbl_fit.setStyleSheet(f"color: {C['accent']};")
        self.lbl_fit.setText(str(exc) if isinstance(exc, RuntimeError) else "This model could not be fitted onto the hero. Try another file.")

    def _later(self, fn: Any, *args: Any) -> None:
        """A tick refills its own list, which Qt does not allow until the mouse click is dealt with."""
        look = self.look
        QTimer.singleShot(0, lambda: look and look is self.look and fn(*args))

    def _part_ticked(self, p: str, on: bool) -> None:
        e = self._edit()
        hide = [x for x in e.get("hide") or [] if x != p] + ([] if on else [p])
        gone = {*hide, *((e.get("replace") or []) if e.get("file") else [])}
        if gone >= set(self.look.parts) and not e.get("file"):
            self._fill()
            raise ModError("At least one part has to stay visible.")
        self._save({**e, "hide": hide})

    def _mesh_ticked(self) -> None:
        items = [self.meshes.item(i) for i in range(self.meshes.count())]
        skip = [i.data(PATH) for i in items if i.checkState() == Qt.CheckState.Unchecked]
        if len(skip) == len(items):
            self._fill()
            raise ModError("Keep at least one piece of your model, or press \"Remove this model\".")
        self._set(skip=skip or None)

    def _remove(self) -> None:
        e = self._edit()
        rest = [p for p in e.get("parts") or [] if not part_edit.is_own(p)]
        self.win.studio.put({**{k: v for k, v in e.items() if k in ("id", "type", "path", "label", "hero")}, "parts": rest, "hide": e.get("_hide_before") or []})

    def _pick(self) -> None:
        if f := core.pick_file(self, "Import a model", core.MODELS):
            self.import_model(f)

    def import_model(self, file: str) -> None:
        look = self.look
        if not look:
            raise ModError("Pick a hero first, and wait until it is loaded.")
        path, before = look.hero["model"], self._edit()
        keep = bool(before.get("file"))
        if keep and (not same_file(file) or same_file(before["file"]) != same_file(file)):
            answer = core.ask(self, "Import a model", f"{look.hero['name']} already has a model of yours: {core.own_name(before['file'])}. What is {Path(file).name}?",
                              [("keep", "A new version of it: keep size, position and settings"), ("fresh", "A different model: start fresh")])
            if not answer:
                return
            keep = answer == "keep"
        hidden = list((before.get("_hide_before") if before.get("file") else before.get("hide")) or [])
        key = ("import", path)
        stop = self.panel.lighter.begin(key)

        def work() -> tuple[dict[str, Any], str, str]:
            from app.format_window import bone_words
            from tools import other_formats
            f = Path(file)
            kept = modkit.keep_import(model_swap.to_glb(f, look.game.blender), f.stem) if f.suffix.lower() in (".fbx", ".blend", ".smd", ".dmx") else modkit.keep_import(file)
            old, known, was, pieces = set(before.get("skip") or []), set(), None, None
            if keep:
                try:
                    was = look.source(before["file"])
                    known = {p.mesh_name for p in was.primitives}
                    if any(part_edit.is_own(p) for p in before.get("parts") or []):
                        pieces = look.pieces_of(before)
                except (RuntimeError, OSError):
                    known = old
            src = look.source(kept)
            body = self.body_part(look)
            parts = [body]
            names = list(dict.fromkeys(p.mesh_name for p in src.primitives))
            others = [p for p in look.parts if p != body]
            if model_swap.classify(src, look.asset)[0] == "native":
                skip, hide = [n for n in names if mesh_part(n) in others], [p for p in hidden if p != body]
                if len(skip) == len(names):
                    parts, skip = list(dict.fromkeys(map(mesh_part, names))), []
                    hide = [p for p in hidden if p not in parts]
            else:
                props = {mesh_part(p.mesh_name) for p in look.asset.primitives if p.is_default_prop}
                skip = [n for n in names if WEAPON.search(n.lower()) or all(p.is_default_prop for p in src.primitives if p.mesh_name == n)]
                hide = [p for p in others if p not in props or p in hidden]
            e = {"type": "model", "path": path, "file": kept, "replace": parts, "skip": [] if len(skip) == len(names) else skip,
                 "hide": hide, "_hide_before": hidden, "parts": before.get("parts")}
            if before.get("id"):
                e["id"] = before["id"]
            if keep:
                e = {k: v for k, v in e.items() if k not in KEPT} | {k: before[k] for k in KEPT if k in before}
                skip = [n for n in names if n in old or (n not in known and n in skip)]
                e["skip"] = [] if len(skip) == len(names) else skip
                if was and (thick := model_swap.same_thickness(before, was, src, look.asset)):
                    e["thick"] = thick
            told = self.panel.lighter.run(src, e, stop)
            lost_parts: list[str] = []
            if any(part_edit.is_own(p) for p in e["parts"] or []):
                if keep and pieces:
                    e["parts"], lost_parts = part_edit.carry(e["parts"], pieces, look.pieces_of(e))
                else:
                    lost_parts = [p.get("name") or "A part" for p in e["parts"] if part_edit.is_own(p)] if keep else []
                    e["parts"] = [p for p in e["parts"] if not part_edit.is_own(p)]
            off = [n for n in e["skip"] if WEAPON.search(n.lower())] if not keep and hide else []
            note = f" Turned off, because the hero keeps the own weapon: {', '.join(off)}. Tick it under the pieces of your model to show it." if off else ""
            if lost_parts:
                note += f" There is no place on it any more for your change of: {', '.join(lost_parts)}."
            lost = model_swap.lost_looks(f, look.game.blender)
            fixed = other_formats.Recognised()
            fixed.size, fixed.up, fixed.renamed = model_swap.put_right(src, look.asset)
            note += "".join(" " + x for x in fixed.said(bone_words))
            return e, look.compose(e)[2], lighter_words(told, not keep) + note + (" " + lost if lost else "")

        def ok(out: tuple[dict[str, Any], str, str]) -> None:
            self._save(out[0], look.hero)
            self.win.say(f"{Path(file).name} is on {look.hero['name']}." + (
                " Size, position and settings are the same as before, and arms and legs have the hero's length." if keep and out[0].get("thick") else
                " Size, position and settings are the same as before." if keep else " Fine-tune it on the right." if look is self.look else "") + out[2])

        self.win.jobs.run(key, work, ok, busy=f"Reading {Path(file).name}")

    def _to_blender(self) -> None:
        from app import blender_window
        blender_window.open_hero(self.win)

    def _export(self) -> None:
        from app import format_window
        format_window.open_hero(self.win)
