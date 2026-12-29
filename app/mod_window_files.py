"""The main window's part about what comes in: dropped files, and movements to and from the Animation Editor."""

from __future__ import annotations

import copy
import re
import struct
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

import icon_template
import model_swap
import project_zip
import repair
from app import mod_core as core
from app.mod_window_base import MODEL_EXT, PICTURE_EXT, has_joints, motion_and_mesh
from modkit import ModError
from tools import setup_check, taunt_studio_pipeline as pipe


class FilesPart:
    def take_smds(self, files: list[str]) -> None:
        moves = [f for f in files if motion_and_mesh(Path(f)) == (True, False)]
        if len(moves) < 2:
            self.take_file((moves or files)[0])
            self.say("One model at a time: only the first file was used.")
            return
        self.show_page("animations")
        self.pages["animations"].import_many(moves)
        if len(moves) < len(files):
            self.say("Only the animations were used. Drop the models one by one.")

    def take_file(self, file: str) -> None:
        """Send a dropped file to the page it belongs to."""
        p, ext = Path(file), Path(file).suffix.lower()
        self.need_game(True)
        if not p.is_file():
            raise ModError(f"{p.name} is not a file. Drop a single file, not a folder.")
        if ext == ".json" or ext == ".zip" and project_zip.is_one(p):
            self.load(p)
            return
        if ext in (".vpk", ".zip") or p.name.endswith("_c"):
            page, call = "files", "add"
        elif ext in core.FONT_EXT:
            self.open_hud()
            self.hud.use_font(file)
            return
        elif ext in core.CSS_EXT:
            self.open_hud()
            self.hud.use_css(file)
            return
        elif ext in core.AUDIO_EXT:
            page, call = "sounds", "import_sound"
        elif ext in PICTURE_EXT:
            skins, pics = self.pages["skins"], self.pages["pictures"]
            panel = self.pages["models"].panel
            if self.page == "models" and panel.part and (panel.sel or not panel.look):
                panel.add_picture(file)
                return
            if pics.path and icon_template.is_one(file):
                self.show_page("pictures")
                pics.use_picture(file)
                return
            options = [("skins", f"On the skin: {skins.names[skins.path]}")] if skins.mat and skins.gone(skins.path) not in ("replaced", "hidden") else []
            if panel.look:
                options.insert(0 if self.page == "models" else len(options), ("part", "On one part of the hero, where I click"))
            options += [("pictures", f"As the menu picture: {core.nice(Path(pics.path).name.split('.')[0]) if not pics.path else self._picture_label(pics.path)}")] if pics.path else []
            if self.page == "pictures":
                options.reverse()
            page, call = core.ask(self, "Use this picture", f"Where should {p.name} go?", options) if options else "skins", "use_picture"
            if page == "part":
                self.show_page("models")
                panel.wait_with(file)
                return
        elif ext == ".blend" and self.blender.take(p):
            self.say(f"Looking what is new in {p.name}")
            return
        elif ext in MODEL_EXT + (".bvh", ".dmx"):
            blender = self.game.blender if self.game else ""
            if ext in (".fbx", ".blend") and not setup_check.is_it(setup_check.BY_KEY["blender"], blender):
                self.need(["blender"], lambda: self.take_file(file))
                return
            try:
                moves, solid = motion_and_mesh(p, blender)
            except (ValueError, struct.error):
                raise ModError(f"{p.name} is damaged or not really a {ext} file.") from None
            page = "animations" if moves and not solid else "models"
            models = self.pages["models"]
            body = models._edit().get("file") if models.look else ""
            same = bool(body) and core.own_name(body) == re.sub(r"[^A-Za-z0-9_-]+", "_", p.stem)[:40]
            again = same and self.page == "models"
            if solid and not again:
                options = [("wear", "Something to wear, such as a hat, glasses or a backpack"), ("part", "In place of one part of the hero, or on top of it"), ("models", "The hero's whole body")]
                if same or has_joints(p, blender):
                    options.reverse()
                if moves:
                    options.insert(0 if self.page == "animations" else len(options), ("animations", "Only the animation in it" + (", if there is one" if ext == ".blend" and model_swap.blend_holds(p, blender) is None else "")))
                page = core.ask(self, "What is it for?", f"What should {p.name} be?", options)
                if page == "wear":
                    self.open_accessories()
                    self.accessories.add_file(file, wear=True)
                    return
                if page == "part":
                    self.show_page("models")
                    self.pages["models"].panel.wait_with(file)
                    return
            call = {"models": "import_model", "animations": "import_motion"}.get(page, "")
        else:
            raise ModError(f"This editor can't use {p.name}.\nIt takes pictures (PNG, JPG), models (GLB, FBX, OBJ), animations (FBX, BVH), sounds (WAV, MP3, OGG, FLAC), fonts (TTF, OTF), stylesheets (CSS) and mods (VPK).")
        if page:
            self.show_page(page)
            getattr(self.pages[page], call)(file)

    @staticmethod
    def _picture_label(path: str) -> str:
        from app.mod_pages_more import picture_name
        return picture_name(path)

    def wear(self, name: str, take: Any) -> None:
        """Put an accessory on the hero that is open. `take`: copies it into the project, away from the window's thread."""
        self.show_page("models")
        self.pages["models"].panel.wear(name, take)

    def repair(self, then_install: bool = True) -> None:
        """After an update of the game: what broke in this mod, what can be mended, and the mod made anew."""
        if not self.game:
            raise ModError("Deadlock was not found yet. Set its folder in Settings.")
        if self.game.changed():
            self._load_game()
            raise ModError("Deadlock was updated while this window was open.\nIts files are being read again. Try again in a moment.")
        project, game = copy.deepcopy(self.studio.project), self.game

        def ok(broken: list[repair.Broken]) -> None:
            if project["id"] != self.studio.project["id"]:
                return
            if broken:
                lines = [f"{b.name}: {b.why} {b.then}" for b in broken[:12]]
                if len(broken) > 12:
                    lines.append(f"And {len(broken) - 12} more.")
                if core.ask(self, "What the update broke", "These changes no longer fit the game:\n\n" + "\n".join(lines) + "\n\nEverything else still works. You can take this back with Undo.",
                            [("go", "Repair and install" if then_install else "Repair")]) != "go":
                    return
                with self.studio.one_step():
                    repair.mend(self.studio.project, broken)
                for kind, path in sorted({(e["type"], e.get("path", "")) for e in self.studio.edits if e["id"] in {b.edit for b in broken}}):
                    self.studio.touch(kind, path)
            elif not then_install:
                core.tell(self, "Nothing is broken", "Every change in this mod still fits the game.")
            if then_install:
                self.build("install")

        self.jobs.run("repair", lambda: repair.check(game, project), ok, busy="Checking your changes against the game")

    def edit_taunt(self, taunt_id: str) -> None:
        """Open a finished taunt in the Animation Editor."""
        self._make_editor()
        self.editor.manifest = pipe.load_manifest()
        t = next((t for t in self.editor.manifest.get("taunts") or [] if t.get("id") == taunt_id), None)
        if t is None:
            raise ModError("This taunt is not on the wheel any more.")
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            done = self.editor.open_taunt(t)
        finally:
            QApplication.restoreOverrideCursor()
        if done:
            self.open_editor()

    def edit_clip(self, hero: dict[str, Any], clip: str, version: dict[str, Any] | None) -> None:
        """Open one of a hero's animations in the Animation Editor."""
        from app import clip_edit
        game, tag, ed = self.game, self.project_tag(), self.editor
        if ed and ed.isVisible() and ed.unsaved():
            mine = bool(version and version.get("id"))
            if ed.holds_clip(clip) and self._is_open(ed.clip_project):
                src = ed.scene.get_active_hero().base.get("src") or {}
                if mine or not self.studio.has("animation", clip) and (version or {}).get("clip") == src.get("clip"):
                    self.open_editor()
                    return
            if not ed.let_go():
                return
            if mine:
                version = self.studio.edit("animation", clip)

        def ok(out: Any) -> None:
            if not self._is_open(tag):
                return
            self._make_editor()
            if self.editor.open_clip(*out, tag):
                self.open_editor()

        self.jobs.run("edit clip", lambda: clip_edit.open_clip(game, hero, clip, version), ok, busy="Opening the animation")

    def take_clip(self, model: str, taunt: dict[str, Any], scene: dict[str, Any], project: dict[str, str] | None = None) -> str:
        """An animation comes back from the Animation Editor and is saved. Returns its name, or "" when the user stops it."""
        if not self.game:
            raise ModError("Deadlock was not found yet. Set its folder in Settings.")
        hero, clip = self.game.hero(model), taunt["base"]["path"]
        if project and project.get("id") and project["id"] != self.studio.project.get("id"):
            here = self.studio.project["name"]
            if core.ask(self.editor or self, "Another mod is open", f"This animation belongs to the mod \"{project.get('name')}\", but \"{here}\" is open now."
                        + (f"\n\n\"{here}\" has its own change to {core.clip_name(clip)}, which would be replaced." if self.studio.has("animation", clip) else ""),
                        [("go", f"Put it into \"{here}\"")]) != "go":
                return ""
        elif project and not self._is_open(project) and (v := next((v for v in self.studio.versions if v["id"] == project["version"]), None)):
            here = next(x["name"] for x in self.studio.versions if x["id"] == self.studio.project["version_id"])
            a = core.ask(self.editor or self, "Another version is open", f"This animation belongs to the version \"{v['name']}\", but \"{here}\" is open now."
                         + (f"\n\n\"{here}\" has its own change to {core.clip_name(clip)}, which would be replaced there." if self.studio.has("animation", clip) else ""),
                         [("back", f"Open \"{v['name']}\" and put it there"), ("go", f"Put it into \"{here}\"")])
            if not a:
                return ""
            if a == "back":
                self.studio.open_version(v["id"])
        old = self.studio.edit("animation", clip)
        page = self.pages["animations"]
        hide = old.get("hide_weapon") if old.get("scene") else taunt["base"].get("hide")
        page.put({"type": "animation", "path": clip, "taunt": taunt, "scene": scene, **({"hide_weapon": True} if hide else {})},
                 core.clip_name(clip), hero=hero)
        self.studio.save()
        if self.hero and hero["id"] == self.hero["id"] and self.page == "animations":
            page.select(clip)
            page.play_mine()
        self.say(f"{hero['name']}: {core.clip_name(clip)} now plays your version.")
        return core.clip_name(clip)

    def show_animations(self) -> None:
        self.show_page("animations")
        self.showNormal() if self.isMinimized() else self.show()
        self.raise_()
        self.activateWindow()
