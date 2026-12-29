"""The Animations page of the mod window."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

from PySide6.QtCore import QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QDialogButtonBox, QListWidget, QListWidgetItem, QMenu, QPushButton, QVBoxLayout

import modkit
from app import format_window, full_text, mod_core as core, motion_file, taunts
from app.mod_page_base import GAME, KINDS, MINE, search_box
from app.mod_pages import Page
from app.mod_widgets import PATH, button, label, PathList, row
from app.scene_graph import export_character_to_taunt_entry, SceneDocument
from app.theme import C
from modkit import ModError
from tools import other_formats, taunt_studio_pipeline as pipe


class AnimationsPage(Page):
    TITLE = "Animations"
    TEXT = "Click an animation to watch it. Then edit it by hand, or replace it with another one."

    def build(self) -> None:
        self.path = ""
        self.waiting: tuple[str, dict[str, Any]] | None = None
        self.clips: list[str] = []
        self.owners: dict[str, list[str]] = {}
        self.mods: list[dict[str, Any]] = []
        self._versions: list[tuple[str, str]] = []
        self.news: dict[str, tuple[Any, str]] = {}
        self.search = search_box("Search, such as idle or run", self._filter)
        self.cmb_group = QComboBox()
        self.cmb_group.setToolTip("Show only one kind of animation")
        self.cmb_group.addItems(["All animations", "Changed ones", *core.CLIP_ORDER])
        self.cmb_group.currentIndexChanged.connect(lambda _i: self._filter())
        self.lay.addLayout(row(self.search, self.cmb_group, stretch=0))
        self.chk_all = QCheckBox("Show all, also side steps, leans and small parts")
        self.chk_all.clicked.connect(lambda _on: self._filter())
        self.lay.addWidget(self.chk_all)
        self.list = PathList()
        self.list.chosen.connect(self._open)
        self.lay.addWidget(self.list, 1)
        self.lbl = label()
        self.lay.addWidget(self.lbl)
        self.cmb_version = full_text.FitCombo()
        self.cmb_version.setToolTip("Which version of this animation to watch, and to start from when you edit it")
        self.cmb_version.activated.connect(lambda _i: self._version_picked())
        self.lay.addLayout(row(label("Version:", wrap=False), self.cmb_version, stretch=1))
        self.lbl_note = label(dim=True)
        self.lay.addWidget(self.lbl_note)
        self.b_edit = button("Edit this animation", self._edit, "Open the version you are watching in the Animation Editor, with keys you can change", primary=True)
        self.b_edit.setMinimumHeight(34)
        self.b_replace = QPushButton("Replace with")
        self.b_replace.setMinimumHeight(34)
        menu = QMenu(self)
        menu.addAction("An animation file (FBX, GLB, BVH, SMD, BLEND)", self._from_file)
        menu.addAction("A movement from another game", self._from_tf2)
        menu.addAction("One of my taunts or scenes", self._from_taunts)
        menu.addSeparator()
        menu.addAction("Take the hero to another program, to animate there", self._elsewhere)
        self.b_replace.setMenu(menu)
        self.lay.addLayout(row(self.b_edit, self.b_replace, stretch=0))
        self.b_blender = button("Edit it in Blender", self._in_blender, "Opens the hero with this animation in Blender. Every time you save there, it shows up here.")
        self.lay.addWidget(self.b_blender)
        self.b_take = button("Put this version into my mod", self._take, "Your mod then plays the animation exactly as the other mod has it")
        self.lay.addWidget(self.b_take)
        self.b_action = button("Take another animation from the same file", self._other_action, "This file holds several animations")
        self.lay.addWidget(self.b_action)
        self.chk_loop = QCheckBox("Loop smoothly")
        self.chk_loop.setToolTip("Blend the end into the start. For movements that repeat, such as standing or running.")
        self.chk_hide = QCheckBox("Hide the weapon")
        self.chk_loop.clicked.connect(self._options)
        self.chk_hide.clicked.connect(self._options)
        self.b_undo = button("Reset", self._undo, "Go back to the game's own animation")
        self.chk_time = QCheckBox("As long as the game's")
        self.chk_time.setToolTip("Plays yours faster or slower, so that it ends when the game expects it. For movements such as reloading or shooting.")
        self.chk_time.clicked.connect(self._options)
        self.lay.addWidget(self.chk_time)
        self.lay.addLayout(row(self.chk_loop, self.chk_hide, label(), self.b_undo, stretch=2))
        self.win.preview.compare.changed.connect(self._compared)
        self._refresh()

    def set_hero(self, hero: dict[str, Any]) -> None:
        self.path = ""
        game = self.win.game
        self.clips = []
        self.list.clear()
        self._refresh()

        def ok(clips: list[str]) -> None:
            self.clips = clips
            self._filter()
            if self.path:
                self.list.select(self.path)
            if self.isVisible():
                self._scan()

        self.win.jobs.run("clips", lambda: game.clips(hero), ok, busy="Listing the animations")

    def _modded(self, clip: str) -> list[dict[str, Any]]:
        return [m for m in self.mods if clip in m["clips"]]

    def _filter(self) -> None:
        words = self.search.text().lower().replace(",", " ").split()
        kinds = (self.win.game._kinds if self.win.game else None) or {}
        only = self.cmb_group.currentText() if self.cmb_group.currentIndex() else ""
        mine, theirs, fixed, groups, left = [], [], [], {}, 0
        for c in sorted(self.clips, key=lambda c: core.clip_name(c).lower()):
            name, group = core.clip_name(c), core.clip_group(c)
            if not all(w in f"{name.lower()} {group.lower()} {c.rsplit('/', 1)[1]}" for w in words):
                continue
            changed = self.win.studio.has("animation", c)
            mods = self._modded(c)
            if only == "Changed ones" and not (changed or mods) or only in core.CLIP_ORDER and only != group:
                continue
            if not (words or changed or mods or c == self.path or self.chk_all.isChecked()) and core.clip_rare(c):
                left += 1
                continue
            if changed:
                mine.append((c, name))
            elif kinds.get(c):
                fixed.append((c, name))
            elif mods:
                theirs.append((c, f"{name}   ({', '.join(m['name'] for m in mods if m['active']) or 'in a mod that is turned off'})"))
            else:
                groups.setdefault(group, []).append((c, name))
        rows: list[tuple[str, str]] = []
        for title, part in (("Changed in your mod", mine), ("Changed by other mods you have", theirs), *((g, groups.get(g, [])) for g in core.CLIP_ORDER),
                            ("Small additions on top of others: can't be shown or changed", fixed)):
            rows += [("", f"{title}  ({len(part)})"), *part] if part else []
        self.list.fill(rows)
        self.chk_all.setText(f"Show all ({left} more: side steps, leans and small parts)" if left else "Show all, also side steps, leans and small parts")
        self._marks()

    def _marks(self) -> None:
        kinds = self.win.game._kinds or {} if self.win.game else {}
        for i in range(self.list.count()):
            it = self.list.item(i)
            if not (c := it.data(PATH)):
                continue
            self.list.mark(it, self.win.studio.has("animation", c))
            if kinds.get(c):
                it.setForeground(QColor(C["faint"]))
                it.setToolTip(modkit.ADDITIVE)

    def on_show(self) -> None:
        self._scan()
        self._find_mods()
        if not self.owners and self.win.game:
            game = self.win.game

            def work() -> dict[str, list[str]]:
                return {f: sorted(names) for f, names in game.users()["heroes"].items() if f.endswith(".vnmclip_c")}

            def ok(o: dict[str, list[str]]) -> None:
                self.owners = o
                self._refresh()

            self.win.jobs.run("clip owners", work, ok, lambda _e: None, idle=True)

    def _find_mods(self) -> None:
        """Animations in the user's other mods, and in mod files that were added to this one."""
        game = self.win.game
        if not game:
            return
        added = [(core.edit_label(e).split(": ", 1)[-1], e["file"]) for e in self.win.studio.edits if e["type"] == "vpk" and e.get("on", True)]

        def work() -> list[dict[str, Any]]:
            out = []
            for name, file in added:
                try:
                    clips = [f for f in modkit.vpk_files(modkit.source_path(file)) if f.endswith(".vnmclip_c") and f in game.files]
                except ModError:
                    continue
                if clips:
                    out.append({"name": f"{name}, added to your mod", "file": str(modkit.source_path(file)), "active": True, "added": True, "clips": clips})
            return out + modkit.mod_animations(game)

        def ok(mods: list[dict[str, Any]]) -> None:
            if mods != self.mods:
                self.mods = mods
                self._filter()
                self._refresh()

        self.win.jobs.run("clip mods", work, ok, lambda _e: None, idle=True)

    def _scan(self) -> None:
        """Find out in the background which clips are additive, the visible ones first."""
        if not self.win.game or not self.isVisible():
            return
        game, known = self.win.game, self.win.game._kinds or {}
        todo = [c for c in dict.fromkeys(self.list.visible_paths() + self.clips) if c and c not in known][:6]
        if not todo:
            if self.clips and known:
                if getattr(self, "_scanned", None) != self.clips:
                    self._scanned = self.clips
                    self._filter()
                self.win.jobs.run("save kinds", game.save_kinds, lambda _r: None, lambda _e: None, idle=True)
            return

        def ok(_r: Any) -> None:
            self._marks()
            self._scan()

        self.win.jobs.run("scan", lambda: [game.additive(c) for c in todo], ok, lambda _e: None, idle=True)

    def select(self, path: str) -> None:
        self.path = path
        if self.clips and not self.list.select(path):
            self.search.setText("")
            self.cmb_group.setCurrentIndex(0)
            self._filter()
            self.list.select(path)


    def _best(self) -> str:
        """What the user would see in the game: their own version, else that of an installed mod."""
        if self.win.studio.has("animation", self.path):
            return MINE
        return next((m["file"] for m in self._modded(self.path) if m["active"]), GAME)

    def _fill_versions(self, want: str = "") -> None:
        old = want or self.version()
        has = self.win.studio.has("animation", self.path) if self.path else False
        self._versions = [(MINE, "Yours")] if has else []
        for m in self._modded(self.path):
            self._versions.append((m["file"], m["name"] if m.get("added") else f"{m['name']}  ({'installed' if m['active'] else 'turned off'})"))
        if self.path:
            self._versions.append((GAME, "Deadlock's own"))
        self.cmb_version.blockSignals(True)
        self.cmb_version.clear()
        self.cmb_version.addItems([n for _k, n in self._versions])
        keys = [k for k, _n in self._versions]
        self.cmb_version.setCurrentIndex(keys.index(old) if old in keys else keys.index(self._best()) if keys else -1)
        self.cmb_version.blockSignals(False)

    def version(self) -> str:
        i = self.cmb_version.currentIndex()
        return self._versions[i][0] if 0 <= i < len(self._versions) else ""

    def _with_version(self, fn: Any, keep: bool = False) -> None:
        """Call fn with the chosen version as an animation edit (None: the game's own). `keep`: copy a mod's file into the project."""
        clip, key, game = self.path, self.version(), self.win.game
        if key in (MINE, GAME, ""):
            fn(self.win.studio.edit("animation", clip) if key == MINE else None)
            return
        name = next((m["name"] for m in self.mods if m["file"] == key), "another mod")

        def work() -> str:
            f = modkit.mod_clip(game, key, clip)
            return modkit.keep_import(f) if keep else str(f)

        def ok(file: str) -> None:
            if clip == self.path and key == self.version():
                fn({"type": "animation", "path": clip, "clip": file, "from": name})

        self.win.jobs.run("mod clip", work, ok, busy="Reading the other mod")

    def _version_picked(self) -> None:
        self._refresh()
        self._watch()

    def _watch(self) -> None:
        clip, preview = self.path, self.win.preview
        self._with_version(lambda v: preview.play(clip, version=v))

    def play_mine(self) -> None:
        self._fill_versions(MINE)
        self._refresh()
        self._watch()

    def _compared(self, side: str) -> None:
        """The Original / Edited switch of the preview."""
        if self.path and self.isVisible():
            self._fill_versions(GAME if side == "original" else self._best())
            self._refresh()
            QTimer.singleShot(0, self._watch)

    def _open(self, path: str) -> None:
        if not path:
            return
        self.path = path
        self._fill_versions(self._best())
        self._refresh()
        game = self.win.game

        def ok(additive: bool) -> None:
            if path != self.path:
                return
            self._refresh()
            if self.waiting and not additive:
                (_name, taunt), self.waiting = self.waiting, None
                self._use_taunt(taunt)
            elif additive:
                self.win.preview.still()
            else:
                self._watch()

        self.win.jobs.run("kind", lambda: game.additive(path), ok)

    def _edit(self) -> None:
        hero, clip = self.win.hero, self.path
        self._with_version(lambda v: self.win.edit_clip(hero, clip, v), keep=True)

    def _take(self) -> None:
        clip = self.path
        self._with_version(lambda v: v and self._try({k: v[k] for k in ("clip", "from")}, clip), keep=True)

    def on_change(self, kind: str, path: str) -> None:
        if kind in ("", "vpk") and self.isVisible():
            self._find_mods()
        if kind in ("", "animation"):
            self._filter()
            self._fill_versions()
            self._refresh()

    def on_hide(self) -> None:
        self.win.preview.still()

    def _refresh(self) -> None:
        if [k for k, _n in self._versions] != self._keys():
            self._fill_versions()
        e = self.win.studio.edit("animation", self.path) if self.path else {}
        additive = bool(self.path and self.win.game and (self.win.game._kinds or {}).get(self.path))
        has, key = self.win.studio.has("animation", self.path) if self.path else False, self.version()
        free = bool(self.path) and not additive
        self.b_replace.setEnabled(free)
        self.b_edit.setEnabled(free)
        self.b_blender.setEnabled(free)
        self.b_take.setVisible(free and key not in (MINE, GAME, ""))
        self.cmb_version.setEnabled(free and len(self._versions) > 1)
        self.chk_loop.setEnabled(has and not e.get("clip"))
        self.chk_hide.setEnabled(has and not e.get("clip"))
        self.b_undo.setEnabled(has)
        self.b_action.setVisible(has and bool(e.get("action")))
        self.chk_loop.setChecked(bool(e.get("loop") or (e.get("taunt") or {}).get("looping")))
        self.chk_hide.setChecked(bool(e.get("hide_weapon")))
        self.chk_time.setVisible(has and (str(e.get("file") or "").endswith(".dmsm") or bool(e.get("exact"))))
        self.chk_time.setChecked(bool(e.get("fit_time")))
        of = f"\"{motion_file.shown(e['action'])}\" from " if e.get("action") else ""
        self.lbl.setText("" if not self.path else f"<b>{core.clip_name(self.path)}</b>" + (f": your mod plays <span style='color:{C['accent']}'>{of}{core.edit_detail(e)}</span>" if has else ""))
        others = [n for n in self.owners.get(self.path, []) if self.win.hero and n != self.win.hero["name"]]
        notes = [modkit.ADDITIVE] if additive else [f"{modkit.in_words(others)} use{'s' * (len(others) == 1)} this same animation, so it changes there too."] if others else []
        if has and self.news.get(self.path, ("", ""))[1] and self.news[self.path][0] == (e.get("file"), e.get("action")):
            notes.append(self.news[self.path][1])
        if has and self.win.game:
            slot = modkit.install_target(self.win.game).name
            first = [m["name"] for m in self._modded(self.path) if m["active"] and not m.get("added") and Path(m["file"]).name < slot]
            if first:
                notes.append(f"{first[0]} changes this animation too, and Deadlock uses that one first. Turn that mod off to see yours in the game.")
        self.lbl_note.setText(" ".join(notes))
        self.lbl_note.setVisible(bool(notes))

    def _keys(self) -> list[str]:
        if not self.path:
            return []
        return [MINE] * self.win.studio.has("animation", self.path) + [m["file"] for m in self._modded(self.path)] + [GAME]

    def _try(self, e: dict[str, Any], clip: str = "", new_file: str = "", sure: bool = False) -> None:
        """Prepare it first; only an animation that works is kept. The user may go on to something else meanwhile."""
        clip, look, preview = clip or self.path, self.look, self.win.preview
        if not clip or not look:
            raise ModError("Wait until the hero is loaded and pick the animation that should be replaced, then try again.")
        e = core.tidy({"type": "animation", "path": clip, **e})
        preview.compare_edited()

        def work() -> tuple[Any, dict[str, Any]]:
            nonlocal e
            found: dict[str, Any] = {}
            if new_file and e.get("file") and not sure:
                e, got = format_window.recognised(look, e)
                if got.doubt:
                    return None, {"doubt": got.doubt, "pics": format_window.poses(look, clip, e, got.doubt)}
            m = look.motion(clip, e)
            if new_file:
                modkit.new_motion(look.game, e, found)
            return m, found

        def done(out: tuple[Any, dict[str, Any]]) -> None:
            m, found = out
            if m is None:
                if way := format_window.which(self, new_file, core.clip_name(clip), found["pics"]):
                    exact = {**e["exact"], "turn": found["doubt"]} if way == "turn" else e["exact"]
                    self._try({**e, "exact": exact}, clip, new_file, True)
                else:
                    self._refresh()
                return
            told = found["seen"].said(format_window.bone_words) if found.get("seen") else []
            if self.win.studio.edit("animation", clip).get("scene") and not e.get("scene"):
                told.append("Your hand-made version was replaced. Undo brings it back.")
            if found.get("way", 0) > pipe.WALK:
                told.append("It moved forward, and now it stays on the spot, because the game moves the hero itself.")
            if not found.get("own", True):
                told.append("The file was made on another skeleton, so its movement was fitted to this body.")
            here = look is self.look
            if here:
                preview.keep_motion(clip, e, m)
            self.put(e, core.clip_name(clip), hero=look.hero)
            if new_file or told:
                self.news[clip] = ((e.get("file"), e.get("action")), " ".join(told))
            what = f"\"{motion_file.shown(e['action'])}\" from {new_file}" if new_file and e.get("action") else "your animation"
            self.win.say(" ".join([f"{core.clip_name(clip)} now plays {what}.", *told]))
            if here and clip == self.path and self.isVisible():
                self.play_mine()

        def fail(exc: BaseException) -> None:
            self._refresh()
            self.win.error(exc)

        self.win.jobs.run(("try", clip), work, done, fail, busy="Preparing the animation")

    def _options(self) -> None:
        e = self.win.studio.edit("animation", self.path)
        loop = self.chk_loop.isChecked()
        if e.get("taunt"):
            e["taunt"]["looping"] = loop
        else:
            e["loop"] = loop
        e["hide_weapon"], e["fit_time"] = self.chk_hide.isChecked(), self.chk_time.isChecked()
        self._try(e)

    def _undo(self) -> None:
        self.win.studio.put({"type": "animation", "path": self.path})

    def _from_file(self) -> None:
        if f := core.pick_file(self, "Pick an animation", core.MOTIONS):
            self.import_motion(f)

    def import_motion(self, file: str) -> None:
        clip, look = self.path, self.look
        if clip and not self.b_replace.isEnabled():
            clip = ""
        if not look or not self.clips:
            raise ModError("Wait until the hero is loaded, then drop or choose your file again.")
        if Path(file).suffix.lower() not in (".fbx", ".glb", ".gltf", ".bvh", ".smd", ".dmx", ".blend"):
            raise ModError(f"{Path(file).name} is not an animation this editor can read. Use FBX, GLB, GLTF, BVH, SMD or BLEND.")

        def work() -> tuple[str, dict[str, Any], list[tuple[str, float]], str]:
            kept = modkit.keep_import(file)
            return kept, modkit.import_options(look.game, clip) if clip else {}, *pipe.animations_in(modkit.source_path(kept), look.game.blender)

        def ok(out: tuple[str, dict[str, Any], list[tuple[str, float]], str]) -> None:
            kept, options, inside, first = out
            if look is not self.look:
                raise ModError(f"The hero was changed before {Path(file).name} was copied. Go back and choose the file again.")
            names, action = [n for n, _s in inside], ""
            by_name = self._by_name()
            home = {by_name[k]: n for n in names if (k := motion_file.shown(n).lower()) in by_name}
            if not names and (c := by_name.get(Path(file).stem.lower())):
                home = {c: ""}
            if not clip:
                if not home:
                    raise ModError("First pick the animation that should be replaced, then drop or choose your file again.")
                self._all_from(Path(file).name, {c: (kept, n) for c, n in home.items()})
                return
            if len(home) > 1:
                pick = core.ask(self, "Several animations in this file", f"{len(home)} of the {len(names)} animations in {Path(file).name} are called like {look.hero['name']}'s own. What do you want?",
                                [("all", f"Put all {len(home)} in their places"), ("one", f"Only one, for {core.clip_name(clip)}")])
                if pick != "one":
                    if pick:
                        self._all_from(Path(file).name, {c: (kept, n) for c, n in home.items()})
                    return
            elif len(names) < 2 and home and clip not in home:
                c = next(iter(home))
                pick = core.ask(self, "Which animation is it for?", f"The animation in {Path(file).name} is called like {look.hero['name']}'s \"{core.clip_name(c)}\". Which one should it replace?",
                                [("home", core.clip_name(c)), ("here", f"{core.clip_name(clip)}, which is open now")])
                if pick != "here":
                    if pick:
                        self._all_from(Path(file).name, {c: (kept, home[c])})
                    return
            if len(names) > 1:
                old = self.win.studio.edit("animation", clip)
                old = old if old.get("file") else ((old.get("taunt") or {}).get("base") or {}).get("src") or {}
                again = core.own_name(old.get("file") or "") == core.own_name(kept)
                if again and old.get("action") in names:
                    action = old["action"]
                elif not (action := motion_file.choose(self, Path(file).name, inside, motion_file.fitting(names, clip) or first, core.clip_name(clip))):
                    return
            self._try({"file": kept, **options, "action": action}, clip, Path(file).name)

        self.win.jobs.run(("import", clip), work, ok, busy="Reading the file")

    def _by_name(self) -> dict[str, str]:
        return {Path(c).name.split(".")[0].lower(): c for c in self.clips if not (self.win.game._kinds or {}).get(c)}

    def import_many(self, files: list[str]) -> None:
        """One file for each animation, called like the hero's own."""
        look, by_name = self.look, self._by_name()
        if not look or not self.clips:
            raise ModError("Wait until the hero is loaded, then drop your files again.")
        home = {by_name[k]: f for f in files if (k := Path(f).stem.lower()) in by_name}
        lost = [Path(f).name for f in files if f not in home.values()]
        if not home:
            raise ModError(f"None of these files is called like one of {look.hero['name']}'s animations.\nPick an animation in the list, then drop its file alone.")

        def ok(kept: dict[str, tuple[str, str]]) -> None:
            if look is self.look:
                self._all_from(f"{len(kept)} files", kept, lost)
        self.win.jobs.run(("import", "many"), lambda: {c: (modkit.keep_import(f), "") for c, f in home.items()}, ok, busy="Reading the files")

    def _all_from(self, name: str, home: dict[str, tuple[str, str]], lost: list[str] = (), way: str = "") -> None:
        """`home`: {animation of the hero: (the file, the animation in it) that takes its place}. Those that can't be read are left out, and said."""
        look = self.look
        have = {c: self.win.studio.edit("animation", c) for c in home if self.win.studio.has("animation", c)}

        def work() -> dict[str, Any]:
            out: dict[str, Any] = {"edits": [], "bad": [], "same": 0, "motions": {}, "told": [], "ask": None}
            many: dict[str, list[str]] = {}
            for f, action in home.values():
                many.setdefault(f, []).append(action)
            for f, actions in many.items():
                if actions[0] and len(actions) > 1:
                    try:
                        pipe._read_with_blender(modkit.source_path(f), look.game.blender, 30, actions[0], tuple(actions[1:]))
                    except RuntimeError:
                        pass
            for clip, (f, action) in home.items():
                e = core.tidy({"type": "animation", "path": clip, "file": f, **modkit.import_options(look.game, clip), "action": action})
                try:
                    e, got = format_window.recognised(look, e)
                    if got.doubt and not way:
                        out["ask"] = clip, format_window.poses(look, clip, e, got.doubt)
                        return out
                    if got.doubt and way == "turn":
                        e["exact"]["turn"] = got.doubt
                    m = look.motion(clip, e)
                    if got.own and any(other_formats.same(look.asset, m, look.motion(clip, old)) for old in (None, have.get(clip))):
                        out["same"] += 1
                        continue
                    out["motions"][clip] = m
                    out["edits"].append(e)
                    out["told"] += [x for x in got.said(format_window.bone_words) if x not in out["told"]]
                except (ModError, RuntimeError):
                    out["bad"].append(core.clip_name(clip))
            return out

        def ok(got: dict[str, Any]) -> None:
            if got["ask"]:
                clip, pics = got["ask"]
                if pick := format_window.which(self, name, core.clip_name(clip), pics):
                    self._all_from(name, home, lost, pick)
                return
            edits, bad, same = got["edits"], got["bad"], got["same"]
            more = [f"Left out, as they could not be read: {modkit.in_words(bad)}."] if bad else []
            if lost:
                more.append(f"Not called like one of {look.hero['name']}'s animations: {modkit.in_words(list(lost)[:5])}.")
            if not edits:
                if same:
                    self.win.say(" ".join([f"Nothing in {name} is different from what {look.hero['name']} does already.", *more]))
                    return
                raise ModError(f"None of the animations in {name} could be used.")
            studio = self.win.studio
            studio.put_all([self.labelled({**e, **({"id": old} if (old := studio.edit("animation", e["path"]).get("id")) else {})}, core.clip_name(e["path"]), hero=look.hero) for e in edits])
            studio.touch("", "")
            if same:
                more.insert(0, f"{same} other{'s are' if same > 1 else ' is'} the same as before.")
            what = f"{len(edits)} animations from {name} are" if len(edits) > 1 else f"{core.clip_name(edits[0]['path'])} from {name} is"
            self.win.say(" ".join([f"{what} in your mod.", *more, *got["told"][:3]]))
            if look is not self.look or not self.isVisible():
                return
            if self.path not in got["motions"]:
                self.list.select(edits[0]["path"])
            else:
                self.play_mine()

        self.win.jobs.run(("import", "all from", name), work, ok, busy=f"Reading {len(home)} animation{'s' * (len(home) != 1)}")

    def _other_action(self) -> None:
        """The file holds several animations: take another one."""
        clip, look, e = self.path, self.look, self.win.studio.edit("animation", self.path)
        if not look or not e.get("action"):
            return
        file = modkit.source_path(e["file"])
        name = core.own_name(e["file"]) + file.suffix

        def ok(out: tuple[list[tuple[str, float]], str]) -> None:
            if look is not self.look or not (action := motion_file.choose(self, name, out[0], e["action"], core.clip_name(clip))) or action == e["action"]:
                return
            self._try({**e, "action": action}, clip, name)

        self.win.jobs.run(("import", clip), lambda: pipe.animations_in(file, look.game.blender), ok, busy="Reading the file")

    def _in_blender(self) -> None:
        from app import blender_window
        if not self.path:
            raise ModError("Click an animation in the list first.")
        blender_window.open_hero(self.win, [self.path])

    def _elsewhere(self) -> None:
        from app import format_window
        format_window.open_hero(self.win, [self.path] if self.path else [])

    def _use_taunt(self, t: dict[str, Any]) -> None:
        self._try({"taunt": copy.deepcopy(taunts.without_scene(t)), "hide_weapon": bool(t.get("hide_props"))})

    def _from_tf2(self) -> None:
        self.win.open_games("animations")

    def wait_with(self, name: str, taunt: dict[str, Any]) -> None:
        """This movement goes onto the animation that is clicked next."""
        self.waiting = (name, taunt)
        self.win.say(f"Now click the animation in the list that \"{name}\" should replace.")

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self.waiting = None

    def _from_taunts(self) -> None:
        d = QDialog(self)
        d.setWindowTitle("My taunts and scenes")
        d.resize(420, 330)
        lay = QVBoxLayout(d)
        lay.addWidget(label("Which animation should this hero play?"))
        lst = QListWidget()
        full_text.wrap(lst)
        lay.addWidget(lst, 1)
        for t in pipe.load_manifest().get("taunts") or []:
            it = QListWidgetItem(f"{t.get('title', t.get('id'))}   ({KINDS.get(t.get('source_type'), 'taunt')})", lst)
            it.setData(PATH, t)
        ed = self.win.editor
        if ed and (o := ed.scene.get_active_hero()):
            ed._ensure_assets()
            it = QListWidgetItem("The scene that is open in the Animation Editor", lst)
            it.setData(PATH, export_character_to_taunt_entry(ed.scene, o, ed.loaded_assets.get(o.asset_vpk_path), ed.scene.name))
        lst.setCurrentRow(0)
        lst.itemDoubleClicked.connect(lambda _i: d.accept())
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        box.accepted.connect(d.accept)
        box.rejected.connect(d.reject)
        b_file = QPushButton("Open a scene file")
        b_file.clicked.connect(lambda: d.done(2))
        lay.addLayout(row(b_file, box))
        res = d.exec()
        if res == 2:
            f = core.pick_file(self, "Open a scene", "Animation Editor scenes (*.dts *.json)")
            if f:
                self._use_taunt(self.scene_taunt(f))
        elif res and lst.currentItem():
            self._use_taunt(lst.currentItem().data(PATH))

    def scene_taunt(self, file: str) -> dict[str, Any]:
        try:
            scene = SceneDocument.load_from_file(Path(file))
            o = scene.get_active_hero()
            return export_character_to_taunt_entry(scene, o, self.look.asset if self.look else None, scene.name)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            raise ModError(f"{Path(file).name} is not a scene of the Animation Editor.") from None
