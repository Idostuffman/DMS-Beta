"""Pages of the mod window: Pictures and Mod files."""

from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any

import numpy as np
from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QHBoxLayout, QInputDialog, QLabel, QListWidget, QListWidgetItem

import drawing
import icon_template
import modkit
import vrf_icons
from app import full_text, mod_core as core, take_changes
from app.mod_page_base import search_box
from app.mod_pages import Page
from app.mod_widgets import PAINT_TIP, PATH, button, ColorPanel, label, PathList, row, thumb
from modkit import ModError


def picture_name(path: str) -> str:
    if kind := icon_template.kind_of(path):
        return icon_template.KINDS[kind].name
    return core.nice(re.sub(r"(_color)?(_(psd|png|tga|svg|jpg|vmat_g_tcolor))?(_[0-9a-f]{6,8})?$", "", Path(path).name.split(".")[0]) if "_color_" in Path(path).name else re.sub(r"_(psd|png|tga|svg|jpg)$", "", Path(path).name.split(".")[0]))


SEARCH_ALL = "Search every picture in the game"
GROUPS = {
    "Icons on the screen": r"panorama/images/(hud/(core|icons|modifiers|objectives|ping|top_bar|kill_feed|zipline|hero_specific|world_space)|icons|pings|npcs)/",
    "Health bar": r"panorama/images/hud/healthbar/",
    "Crosshair": r"panorama/images/hud/crosshair/",
    "Minimap": r"panorama/images/minimap/",
    "Abilities": r"panorama/images/hud/abilities/",
    "Items and shop": r"panorama/images/(items|upgrades|shop)/",
    "Main menu": r"panorama/images/(main_menu|buttons|profile|global|textures)/",
    "Ranks": r"panorama/images/(ranked|hero_badges)/",
    "Before and after a match": r"panorama/images/(match_intro|post_game)/",
    "Posters and signs": r"materials/(overlays|signage|store_sign|models)/.*(poster|sign|billboard|label|graffiti|neon|landmark|mural|advert).*_color_",
    "Hideout": r"(models/hideout/|materials/.*hideout)(?!.*(vertex|_vmat_g_t(?!color))).*_color_",
}


class PicturesPage(Page):
    TITLE = "Icons and portraits"
    TEXT = "Portraits, icons, menus, posters and signs. Pick one, then paint on it or replace it."

    def build(self) -> None:
        self.path = ""
        self.pics: dict[str, Any] = {}
        self._items_map: dict[str, dict[str, Any]] = {}
        self.cmb = full_text.FitCombo()
        self.cmb.addItem("Of the hero")
        self.cmb.addItems(list(GROUPS))
        self.cmb.activated.connect(lambda _i: self.show_group(self.cmb.currentText()))
        self.lbl_count = label(dim=True, wrap=False)
        self.lay.addLayout(row(self.cmb, self.lbl_count, stretch=0))
        self.search = search_box(SEARCH_ALL, self._search)
        self.lay.addWidget(self.search)
        self.list = PathList(QSize(38, 38))
        self.list.chosen.connect(self._open)
        self.list.verticalScrollBar().valueChanged.connect(lambda _v: self._thumbs())
        self.list.setMinimumHeight(120)
        self.lay.addWidget(self.list, 1)
        self.old, self.new = QLabel(), QLabel()
        for lbl in (self.old, self.new):
            lbl.setPixmap(thumb(None, 148, 112))
        self.lay.addLayout(row(label(), self.old, self.new, label()))
        self.lbl = label(dim=True)
        self.lbl.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.lay.addWidget(self.lbl)
        self.b_replace = button("Replace", self._replace, "Use your own picture", primary=True)
        self.b_paint = button("Paint on it", self._paint, PAINT_TIP)
        self.b_paint.setMinimumHeight(34)
        both = QHBoxLayout()
        both.setSpacing(6)
        both.addWidget(self.b_paint, 1)
        both.addWidget(self.b_replace, 1)
        self.lay.addLayout(both)
        self.b_export = button("Export", self._export, "Save the game's picture so you can paint on it")
        self.b_undo = button("Reset", lambda: self.win.studio.put({"type": "image", "path": self.path}), "Go back to the game's picture")
        self.b_template = button("Get a template", self._template, "A sheet to paint your own on, with the exact size, rulers, guide lines and all there is to know")
        self.lay.addLayout(row(self.b_template, self.b_export, self.b_undo))
        self.b_export_pack = button("Export pack...", self._export_pack, "Save every icon in this category to a folder (.svg / .png)")
        self.b_import_pack = button("Import pack...", self._import_pack, "Replace matching icons in this category from a folder")
        self.lay.addLayout(row(self.b_export_pack, self.b_import_pack))
        self.colors = ColorPanel()
        self.colors.live.connect(lambda c: self._show({**self._edit(), "color": c}, 256))
        self.colors.done.connect(lambda c: self._store({**self._edit(), "color": c}))
        self.lay.addWidget(self.colors)
        self._refresh()

    def set_hero(self, hero: dict[str, Any]) -> None:
        if self.cmb.currentIndex() == 0:
            self.search.setText("")
            self._search()

    def _search(self) -> None:
        if not self.win.game or not self.win.hero:
            return
        game, words, own, group = self.win.game, self.search.text().strip(), self.win.hero["images"], self.cmb.currentText() if self.cmb.currentIndex() > 0 else ""

        def label_for(f: str) -> str:
            if it := self._items_map.get(f):
                return it["label"]
            return picture_name(f) if not words else f"{picture_name(f)}   ({f.split('/', 2)[-1].rsplit('/', 1)[0]})"

        def ok(rows: list[str]) -> None:
            self.list.fill([(f, label_for(f)) for f in rows])
            self.lbl_count.setText(f"{len(rows)}{' or more' * (len(rows) >= 600 and not group)} pictures")
            self._marks()
            self._thumbs()
            if self.path:
                self.list.select(self.path)
            elif self.list.count() and not words:
                card = next((f for f in rows if picture_name(f) == "Hero card"), rows[0])
                self.list.select(card)
                if self.path != card:
                    self._open(card)

        if group in ("Items and shop", "Abilities"):
            def find_catalog() -> list[str]:
                cat = vrf_icons.item_catalog(game) if group == "Items and shop" else vrf_icons.ability_catalog(game)
                self._items_map = {x["path"]: x for x in cat}
                fits, parts = re.compile(GROUPS[group]), words.lower().split()
                all_files = sorted(f for f in game.files if f.endswith((".vtex_c", drawing.EXT)) and fits.match(f))
                ordered = [x["path"] for x in cat if x["path"] in all_files] + [f for f in all_files if f not in self._items_map]
                if not parts:
                    return ordered
                return [f for f in ordered if all(p in f or p in (self._items_map.get(f, {}).get("label", "").lower()) for p in parts)]

            self.win.jobs.run("pictures", find_catalog, ok, busy="Reading catalog")
        elif group:
            fits, parts = re.compile(GROUPS[group]), words.lower().split()
            self.win.jobs.run("pictures", lambda: sorted(f for f in game.files if f.endswith((".vtex_c", drawing.EXT)) and fits.match(f) and all(p in f for p in parts)), ok, busy="Searching")
        elif words:
            self.win.jobs.run("pictures", lambda: game.search(words, (".vtex_c", drawing.EXT)), ok, busy="Searching")
        else:
            self.win.jobs.cancel("pictures")
            self.path = self.path if self.path in own else ""
            ok(own)

    def show_group(self, name: str) -> None:
        """The pictures of one place in the game, or the hero's."""
        self.cmb.setCurrentIndex(max(0, self.cmb.findText(name)))
        self.path = ""
        self.search.setPlaceholderText("Search in these pictures" if self.cmb.currentIndex() > 0 else SEARCH_ALL)
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self._search()
        self._refresh()

    def on_show(self) -> None:
        self._thumbs()

    def _thumbs(self) -> None:
        if not self.isVisible():
            return
        for f in self.list.visible_paths()[:24]:
            it = self.list.item_of(f)
            if it and it.icon().isNull():
                it.setIcon(QIcon(thumb(None, 38, 38)))
                self._thumb(f)

    def _thumb(self, f: str) -> None:
        e = self.win.studio.edit("image", f)

        def ok(im: Any) -> None:
            if it := self.list.item_of(f):
                it.setIcon(QIcon(thumb(im, 38, 38)))

        self.win.jobs.run(("pic thumb", f), lambda: self._picture(f, e, 96), ok, lambda _e: None, light=True)

    def _picture(self, f: str, e: dict[str, Any], size: int) -> Any:
        """As modkit._build_image makes it, only smaller. Runs on a worker."""
        game = self.win.game
        key = (f, e.get("file"), size)
        if key not in self.pics:
            if e.get("file"):
                info = drawing.info(game, f)
                if drawing.is_drawing(f):
                    im = drawing.raster(drawing.own(game, f, e["file"]), max(info["w"], info["h"]))
                else:
                    im = modkit.own_picture(e["file"], f, info["w"] or 256, info["h"] or 256)
            else:
                im = modkit.open_picture(drawing.png(game, f))
            if len(self.pics) > 200:
                self.pics.clear()
            self.pics[key] = np.asarray(core.shrink(im, size))
        color = core.changed_colors(e.get("color"))
        return core.to_qimage(drawing.recolored_pixels(self.pics[key], color) if drawing.is_drawing(f) else modkit.recolor(self.pics[key], color))

    def _marks(self) -> None:
        for i in range(self.list.count()):
            self.list.mark(self.list.item(i), self.win.studio.has("image", self.list.item(i).data(PATH)))

    def select(self, path: str) -> None:
        self.path = path
        if not self.list.select(path):
            self.cmb.setCurrentIndex(0)
            self.search.setText(Path(path).name.split(".")[0])
            self._open(path)

    def on_change(self, kind: str, path: str) -> None:
        if kind in ("", "image"):
            self._marks()
            if path:
                self._thumb(path)
            else:
                for i in range(self.list.count()):
                    self.list.item(i).setIcon(QIcon())
                self._thumbs()
            if path in ("", self.path):
                self._refresh()

    def _edit(self) -> dict[str, Any]:
        return self.win.studio.edit("image", self.path)

    def _store(self, e: dict[str, Any]) -> None:
        if self.path:
            self.put(e, picture_name(self.path), of_hero=self.path in self.win.hero["images"])

    def _open(self, path: str) -> None:
        self.path = path
        self._refresh()

    def _refresh(self) -> None:
        on = bool(self.path)
        e = self._edit() if on else {}
        for w in (self.b_paint, self.b_replace, self.b_export, self.b_template, self.colors):
            w.setEnabled(on)
        self.b_undo.setEnabled(bool(e.get("file") or e.get("color")))
        self.colors.set(e.get("color"))
        if not on:
            self.lbl.setText("")
            return
        path, game = self.path, self.win.game

        def ok(out: tuple[Any, dict[str, Any]]) -> None:
            if path == self.path:
                self.old.setPixmap(thumb(out[0], 148, 112))
                self.lbl.setText(f"Left: the game's. Right: yours.  {out[1]['w']} × {out[1]['h']} pixels"
                                 + ("\nDeadlock shows ability icons in one colour, so only the shape counts. Leave everything else see-through." if "/hud/abilities/" in path else ""))

        self.win.jobs.run("picture old", lambda: (self._picture(path, {}, 400), drawing.info(game, path)), ok, busy="Opening the picture")
        self._show(e, 400)

    def _show(self, e: dict[str, Any], size: int) -> None:
        path = self.path
        run = self.win.jobs.run_live if size < 400 else self.win.jobs.run
        run("picture new", lambda: self._picture(path, e, size), lambda im: path == self.path and self.new.setPixmap(thumb(im, 148, 112)))

    def _replace(self) -> None:
        if f := core.pick_file(self, f"Picture for {picture_name(self.path)}", core.PICTURES):
            self.use_picture(f)

    def use_picture(self, file: str) -> None:
        if not self.path:
            raise ModError("First pick the picture that should be replaced, then drop or choose your file again.")
        path, hero = self.path, self.win.hero

        def work() -> tuple[str, list[str]]:
            im = modkit.open_picture(file)
            if text := icon_template.trouble(im, self._tag(path, im, hero)):
                raise ModError(text)
            to = self._fields(im, path, hero)
            if not to:
                raise ModError("Nothing is painted on this template yet.\nPaint inside its fields, save it, and pick it again.")
            kept = modkit.keep_import(file)
            if to == [path] and drawing.is_drawing(path):
                drawing.own(self.win.game, path, kept)
            return kept, to

        self.win.jobs.run(("import", path), work, lambda out: self._use_fields(*out, path, hero), busy="Reading the picture")

    def _tag(self, path: str, im: Any, hero: dict[str, Any]) -> icon_template.Tag:
        """The template for this one picture; of the hero's own it says which one. Runs on a worker."""
        info = drawing.info(self.win.game, path)
        return icon_template.tag_for(icon_template.kind_of(path) if path in hero["images"] else 0, info["w"] or im.width, info["h"] or im.height)

    @staticmethod
    def _fields(im: Any, path: str, hero: dict[str, Any]) -> list[str]:
        """The pictures this file is for: `path`, or for a template what its fields say. Runs on a worker."""
        tag, kinds = icon_template.painted(im)
        if not tag:
            return [path]
        own = {icon_template.kind_of(p): p for p in reversed(hero["images"])}
        return [own.get(k, path) if k else path for k in kinds if k in own or tag.kind != icon_template.HERO]

    def _use_fields(self, kept: str, to: list[str], path: str, hero: dict[str, Any], gone: list[str] | None = None) -> None:
        """`gone`: pictures that were on an earlier save of this page, but not any more."""
        if to == [path] and not gone:
            self._use(kept, path, hero)
            return
        studio = self.win.studio
        gone = gone or []
        new = [p for p in to if (e := studio.edit("image", p)).get("file") != kept or not e.get("on", True)]
        if new or gone:
            studio.put_all([self.labelled({**studio.edit("image", p), "file": kept}, picture_name(p), hero=hero) for p in new]
                           + [self.labelled({k: v for k, v in studio.edit("image", p).items() if k != "file"}, picture_name(p), hero=hero) for p in gone])
            studio.touch("image", "")
        names = [picture_name(p) for p in to]
        self.win.say(" ".join(x for x in (names and f"From the template: {', '.join(names)}.", gone and f"Back to the game's: {', '.join(map(picture_name, gone))}.") if x))
        if to and path not in to and self.path == path and self.win.hero is hero:
            self.select(to[0])

    def _use(self, kept: str, path: str, hero: dict[str, Any]) -> None:
        e = self.win.studio.edit("image", path)
        if e.get("file") != kept or not e.get("on", True):
            self.put({**e, "file": kept}, picture_name(path), of_hero=path in hero["images"], hero=hero)
            self.win.say(f"{picture_name(path)} is your picture now.")

    def _saved_fields(self, kept: str, path: str, hero: dict[str, Any], last: str) -> tuple[list[str], list[str]]:
        """The pictures on a template that was saved in the paint program, and those of them that look as in the save before. Runs on a worker."""
        im = modkit.open_picture(modkit.source_path(kept))
        if not icon_template.read(im):
            raise ModError(icon_template.trouble(im, self._tag(path, im, hero)) or icon_template.CROPPED)
        to = self._fields(im, path, hero)
        if last:
            try:
                before = modkit.open_picture(modkit.source_path(last))
            except ModError:
                return to, []
            same = lambda k: np.array_equal(np.asarray(icon_template.cut(before, k)), np.asarray(icon_template.cut(im, k)))  # noqa: E731
            return to, [p for p in to if same(icon_template.kind_of(p))]
        return to, []

    @staticmethod
    def _page_name(file: str | None) -> str:
        """An imported painting without the mark that tells its saves apart."""
        return Path(file or "").stem[:-9]

    def _pages(self, kept: str, start: str) -> set[str]:
        """This page, and the one it was begun from (`start`), for example after an undo."""
        return {self._page_name(kept), self._page_name(start)} - {""}

    def _use_saved(self, kept: str, found: tuple[list[str], list[str]], path: str, hero: dict[str, Any], whole: bool, start: str) -> bool:
        """False while nothing is painted on it: the pictures would only vanish."""
        (to, same), pages = found, self._pages(kept, start)

        newer = [p for p in same if (f := self._edit_of(p).get("file")) and self._page_name(f) not in pages]
        to = [p for p in to if p not in newer]
        gone = [p for p in hero["images"] if p not in (*to, *newer) and self._page_name(self._edit_of(p).get("file")) in pages] if whole else []
        if not to and not gone:
            self.win.say("The template is still empty. Paint inside its fields and save again.")
            return False
        self._use_fields(kept, to, path, hero, gone)
        if newer:
            self.win.say(f"From the template: {', '.join(map(picture_name, to))}. Left alone, because you changed it elsewhere: {', '.join(map(picture_name, newer))}.")
        return True

    def _paint(self) -> None:
        path, game, hero, mine = self.path, self.win.game, self.win.hero, self._edit().get("file", "")

        def write(f: Path) -> None:
            if mine:

                icon_template.cut(modkit.open_picture(modkit.source_path(mine)), icon_template.kind_of(path)).save(f)
            else:
                shutil.copy2(drawing.png(game, path), f)

        self.win.paint.open(("image", path), Path(path).name.split(".")[0], mine, write, lambda kept: self._use(kept, path, hero))

    def _template(self) -> None:
        path, game, name = self.path, self.win.game, picture_name(self.path)
        hero = game.main_form(self.win.hero)
        own = {icon_template.kind_of(p): p for p in reversed(hero["images"])} if path in hero["images"] else {}

        def draw(whole: bool) -> Any:
            def old(kind: int) -> Any:
                p = own.get(kind) if whole else path
                return modkit.open_picture(drawing.png(game, p)) if p else None

            if whole:
                return icon_template.sheet(icon_template.ALL, hero["name"], old)
            return icon_template.sheet(self._tag(path, old(0), hero), hero["name"] if own else "", old, name)

        whole = [("paint all", f"All of {hero['name']}'s pictures on one page: paint on it now"), ("save all", "All of them on one page: save it as a file")] if own else []
        how = core.ask(self, "Template", "A page with a field for each picture, its exact size, guide lines and a legend. Paint in the fields and save: the studio cuts them out and "
                       "leaves the lines and words away.", [*whole, ("paint", f"Only \"{name}\", larger: paint on it now"), ("save", f"Only \"{name}\", larger: save it as a file")])
        title = f"{hero['name']} pictures" if how.endswith("all") else f"{hero['name']} {name}" if own else name
        if how.startswith("paint"):
            whole_page = how == "paint all"

            def write(f: Path) -> None:
                try:
                    im = modkit.open_picture(modkit.source_path(used)) if used else None
                except ModError:
                    im = None
                tag = im and icon_template.read(im)
                if tag and tag.kind == (icon_template.HERO if whole_page else self._tag(path, im, hero).kind):
                    im.save(f)
                else:
                    draw(whole_page).save(f)

            last = {}

            def use(kept: str, found: tuple[list[str], list[str]]) -> bool:
                done = self._use_saved(kept, found, path, hero, whole_page, used)
                if done:
                    last["file"] = kept
                return done

            files = [f for p in own.values() if (f := self._edit_of(p).get("file", "")) and "_page_" in f] if how == "paint all" else [self._edit().get("file", "")]
            used = max(files, key=files.count, default="")
            stem = f"{hero['name']}_page" if how == "paint all" else Path(path).name.split(".")[0][:23] + "_template"
            self.win.paint.open(("template", hero["id"] if how == "paint all" else path), stem, used, write, use,
                                lambda kept: self._saved_fields(kept, path, hero, last.get("file", used) if whole_page else ""))
        elif how.startswith("save"):
            if f := core.save_file(self, "Save the template", core.file_name(f"{title} template") + ".png", "PNG picture (*.png)"):
                self.win.jobs.run("template", lambda: draw(how == "save all").save(f, "PNG"), lambda _r: self.win.say(f"Saved {f}. Paint on it, then press Replace."),
                                  busy="Drawing the template")

    def _edit_of(self, path: str) -> dict[str, Any]:
        return self.win.studio.edit("image", path)

    def _export(self) -> None:
        path, game = self.path, self.win.game
        is_svg = drawing.is_drawing(path)
        default_name = f"{Path(path).name.split('.')[0]}.{'svg' if is_svg else 'png'}"
        flt = "SVG drawing (*.svg);;PNG picture (*.png)" if is_svg else "PNG picture (*.png)"
        if f := core.save_file(self, "Save the picture", default_name, flt):
            self.win.jobs.run("export", lambda: vrf_icons.export_icon(game, path, Path(f)),
                              lambda _r: self.win.say(f"Saved {f}. Edit it, then press Replace."), busy="Saving the picture")

    def _export_pack(self) -> None:
        if not self.win.game or not self.list.count():
            return
        folder = core.pick_folder(self, "Export icons to folder")
        if not folder:
            return
        entries = [(self.list.item(i).data(PATH), self.list.item(i).text()) for i in range(self.list.count())]
        game = self.win.game
        self.win.jobs.run("export pack", lambda: vrf_icons.export_pack(game, entries, Path(folder)),
                          lambda out: self.win.say(f"Exported {out[1]} icons to {folder}."), busy="Exporting icon pack")

    def _import_pack(self) -> None:
        if not self.win.game or not self.list.count():
            return
        folder = core.pick_folder(self, "Import icons from folder")
        if not folder:
            return
        known: dict[str, tuple[str, str]] = {}
        for i in range(self.list.count()):
            rel = self.list.item(i).data(PATH)
            lbl = self.list.item(i).text()
            known[Path(rel).name.split(".")[0].lower()] = (rel, lbl)

        def ok(matched: list[tuple[str, str, str]]) -> None:
            if not matched:
                raise ModError("No matching icon files were found in that folder.")
            with self.win.studio.one_step():
                for rel, kept, lbl in matched:
                    e = self.win.studio.edit("image", rel)
                    e["file"] = kept
                    e["label"] = lbl
                    self.win.studio.put(e)
            self.win.say(f"Imported {len(matched)} icon{'s' if len(matched) != 1 else ''}.")

        self.win.jobs.run("import pack", lambda: vrf_icons.import_pack(Path(folder), known), ok, busy="Importing icon pack")


class FilesPage(Page):
    TITLE = "Add another mod"
    TEXT = "Add a finished mod (.vpk), a single game file somebody else made (_c), or a custom font/CSS file (.ttf, .otf, .css)."

    def build(self) -> None:
        self.b_add = button("Add a mod, font or CSS file", self._pick, "A .vpk, _c file, .ttf/.otf font, or .css stylesheet", primary=True)
        self.lay.addWidget(self.b_add)
        self.list = QListWidget()
        full_text.wrap(self.list)
        self.list.itemChanged.connect(self._ticked)
        self.lay.addWidget(self.list, 1)
        self.b_remove = button("Remove", self._remove)
        self.lay.addLayout(row(self.b_remove))
        self.lay.addWidget(button("Take changes from another project", lambda: take_changes.run(self.win), "For two people who work on one mod: pick the other project and choose what to take"))
        self.lay.addWidget(label("Your own changes always go on top of an added mod. When two added ones change the same file, the lower one wins. Added files are not shown in the 3D preview. "
                                 "Ask the maker before you share a mod that contains their work.", dim=True))

    def _edits(self) -> list[dict[str, Any]]:
        return [e for e in self.win.studio.edits if e["type"] in ("vpk", "file")]

    def on_change(self, kind: str, path: str) -> None:
        self.list.blockSignals(True)
        self.list.clear()
        for e in self._edits():
            it = QListWidgetItem(core.edit_label(e) + (f"\n{e['path']}" if e["type"] == "file" else ""), self.list)
            it.setData(PATH, e["id"])
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Checked if e.get("on", True) else Qt.CheckState.Unchecked)
        self.list.blockSignals(False)
        self.b_remove.setEnabled(bool(self.list.count()))

    def _ticked(self, it: QListWidgetItem) -> None:
        e = next((e for e in self._edits() if e["id"] == it.data(PATH)), None)
        on = it.checkState() == Qt.CheckState.Checked
        if e:
            QTimer.singleShot(0, lambda: self.win.studio.set_on(e, on))

    def _remove(self) -> None:
        it = self.list.currentItem()
        if it and (e := next((e for e in self._edits() if e["id"] == it.data(PATH)), None)):
            self.win.studio.remove(e)

    def _pick(self) -> None:
        if f := core.pick_file(self, "Add a mod, font or CSS file", "Mods, fonts and CSS (*.vpk *.zip *_c *.ttf *.otf *.css)"):
            self.add(f)

    def add(self, file: str) -> None:
        src, game = Path(file), self.win.game
        ext = src.suffix.lower()
        if ext in core.FONT_EXT:
            self.win.open_hud()
            self.win.hud.use_font(file)
            return
        if ext in core.CSS_EXT:
            self.win.open_hud()
            self.win.hud.use_css(file)
            return
        if ext == ".zip":
            def found(inside: list[str]) -> None:
                if not inside:
                    raise ModError(f"There is no mod in {src.name}: it holds no .vpk file.")
                one = inside[0] if len(inside) == 1 else core.ask(self, "Which one?", f"{src.name} holds several mod files.", [(n, n) for n in inside[:12]])
                if one:
                    self.win.jobs.run(("import", file), lambda: modkit.out_of_zip(src, one), lambda f: self.add(str(f)), busy="Unpacking the mod")

            self.win.jobs.run(("import", file), lambda: modkit.mods_in_zip(src), found, busy="Reading the zip")
            return
        if src.suffix.lower() == ".vpk":
            merged = [e for v in modkit.versions(self.win.studio.project) for e in v["edits"] if e["type"] == "vpk"]

            def work() -> tuple[str, int, str, dict[str, Any] | None]:
                if not src.exists():
                    raise ModError(f"{src} does not exist.")
                inside = modkit.read_vpk(src)
                n = len(inside)
                if not n:
                    raise ModError(f"{src.name} is empty: there are no files in it.")
                kept, name = modkit.keep_import(src), modkit.mod_name(src, inside)
                pid = str((modkit.mod_note(src) or {}).get("project") or "")

                def older(e: dict[str, Any]) -> bool:
                    """The same mod as it was before its author changed it."""
                    was = modkit.mod_note(modkit.import_path(e["file"])) if pid else None
                    return bool(pid and was and str(was.get("project") or "") == pid) or e.get("label") == name
                return kept, n, name, next((e for e in merged if e["file"] != kept and older(e)), None)

            def ok(out: tuple[str, int, str, dict[str, Any] | None]) -> None:
                if any(e["type"] == "vpk" and e["file"] == out[0] for e in self.win.studio.edits):
                    self.win.say(f"{out[2]} is in this mod already, exactly like this.")
                    return
                if old := out[3]:
                    was = old.get("label") or core.own_name(old["file"])
                    a = core.ask(self, "A new version?", f"This mod has \"{was}\" in it already. Is {src.name} a newer version of it?",
                                 [("new", "Yes, put it in place of the older one"), ("both", "No, add it as another mod")])
                    if not a:
                        return
                    if a == "new":
                        self.win.studio.change_everywhere(lambda e: {**{k: v for k, v in e.items() if k not in ("moves", "gone")}, "file": out[0], "label": out[2]} if e["type"] == "vpk" and e["file"] == old["file"] else None)
                        self.win.studio.touch("vpk")
                        if not any(e.get("file") == out[0] for e in self.win.studio.edits):
                            self.put({"type": "vpk", "file": out[0]}, out[2], of_hero=False)
                            self.win.say(f"The new version of {out[2]} is in here now, and in place of the older one in the other versions of this mod.")
                            return
                        self.win.say(f"The new version of {out[2]} is in, in the same place. Your own changes stay on top of it.")
                        return
                self.put({"type": "vpk", "file": out[0]}, out[2], of_hero=False)
                self.win.say(f"Added {src.name} with {out[1]} file{'s' * (out[1] != 1)}.")

            self.win.jobs.run(("import", file), work, ok, busy="Reading the mod")
            return
        if not src.name.endswith("_c"):
            raise ModError(f"{src.name} is not a finished game file. Those end in _c, for example abrams_coat.vmat_c.\nPictures, models and sounds go on their own pages.")

        def find() -> list[str]:
            parts = src.as_posix().split("/")
            tail = next((t for i in range(1, len(parts)) if (t := "/".join(parts[i:])) in game.files), "")
            return [tail] if "/" in tail else sorted(f for f in game.files if f.endswith("/" + src.name))

        def ok2(where: list[str]) -> None:
            if len(where) != 1:
                text = "Several game files have this name. Which one does it replace?" if where else "The game has no file with this name. Where in the game does it belong?"
                path, yes = QInputDialog.getItem(self, "Where does this file go?", text, where or [f"models/{src.name}"], 0, not where)
                if not yes or not path.strip():
                    return
                where = [path.strip().replace("\\", "/").lstrip("/")]
            if not where[0].endswith("_c"):
                raise ModError("The place in the game has to end with the file's name, for example models/heroes/example.vmdl_c.")
            self.win.jobs.run(("import", file), lambda: modkit.keep_import(src), lambda kept: self.put({"type": "file", "path": where[0], "file": kept}, src.name.split(".")[0], of_hero=False),
                              busy="Copying the file")

        self.win.jobs.run(("find", file), find, ok2, busy="Looking for its place in the game")
