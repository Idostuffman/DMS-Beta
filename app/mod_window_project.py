"""The main window's part about the mod itself: opening, saving, versions, and the list of changes."""

from __future__ import annotations

import copy
import time
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QInputDialog, QListWidgetItem, QMenu, QMessageBox

import modkit
import project_zip
from app import mod_core as core, take_changes
from app.mod_widgets import PATH
from app.mod_window_base import FAILED, KNOWN_FILES, PAGE_OF
from modkit import ModError


class ProjectPart:
    def _open_last(self) -> None:
        try:
            path = Path(core.LAST_PROJECT.read_text(encoding="utf-8").strip())
        except (OSError, ValueError):
            path = None
        if path and not path.exists() and path.parent.name == modkit.PROJECTS.name and not path.parent.exists() and (moved := modkit.PROJECTS / path.name).exists():
            path = moved
        try:
            if path:
                self.studio.start(modkit.load_project(path), path)
                QTimer.singleShot(0, self.look_for_missing)
                return
        except ModError:
            why = "It is damaged or not a mod project." if path.exists() else "It was moved, renamed or deleted."
            QTimer.singleShot(0, lambda: self._not_opened(path, why + " An empty mod is open now."))
        self._start_new("My Mod")

    def _not_opened(self, path: Path, why: str) -> None:
        """A project file can't be read. The studio keeps copies of earlier states."""
        kept = modkit.project_copies(path)
        if not kept:
            core.tell(self, "Your mod could not be opened", f"{path}\n\n{why} Press Open if you know where yours is.")
            return
        names = {str(f): time.strftime("%d %B, %H:%M", time.localtime(t)) for t, f in kept}
        pick = core.ask(self, "Your mod could not be opened", f"{path}\n\n{why}\n\nThe studio kept copies of it. Everything changed after a copy is not in it.", [(f, f"Open the copy from {n}") for f, n in names.items()])
        if not pick or not self._leave_project():
            return
        project = modkit.load_project(Path(pick))
        if path.exists():
            path.replace(path.with_name(path.name + ".damaged"))
        self.studio.start(project, path)
        self.studio.touch("-")
        self.say(f"Opened {project['name']} as it was on {names[pick]}.")
        self.look_for_missing()

    def look_for_missing(self) -> None:
        """Files the project needs may lie on another computer, or were deleted."""
        project = self.studio.project
        gone = project_zip.missing(project)
        if not gone:
            return
        names = [Path(f).name for f in gone]
        a = core.ask(self, "Files are missing", f"\"{project['name']}\" needs {len(gone)} file{'s that are' if len(gone) > 1 else ' that is'} not on this computer:\n\n" + "\n".join(names[:10])
                     + (f"\nAnd {len(names) - 10} more." if len(names) > 10 else "") + "\n\nIf the mod comes from another computer, share it there with \"Share\", \"To go on working on it\". That takes all files along.",
                     [("find", "Look for them in a folder"), ("go", "Go on without them")])
        if a != "find" or not (folder := core.pick_folder(self, "Which folder has the files? Folders in it are searched too.")):
            return

        def ok(n: int) -> None:
            if project is self.studio.project:
                self.say(f"{n} of {len(gone)} files were found." if n else "None of the files were in that folder.")
                self.studio.changed.emit("", "")

        self.jobs.run("missing files", lambda: project_zip.find(gone, Path(folder)), ok, busy="Looking for the files")

    def _start_new(self, name: str) -> None:
        base, n = core.file_name(name), 1
        while (path := modkit.PROJECTS / f"{base}{f' {n}' if n > 1 else ''}.json").exists():
            n += 1
        self.studio.start(modkit.new_project(path.stem), None)
        self.studio.path = path

    def finish_saving(self) -> bool:
        """False when the project could not be saved and the user wants to stay."""
        if not self.studio.dirty:
            return True
        try:
            self.studio.save()
            return True
        except OSError as exc:
            b = QMessageBox.StandardButton
            return QMessageBox.question(self, "Not saved", f"Your mod could not be saved:\n{exc}\n\nLeave it anyway? Your last changes would be lost.", b.Yes | b.Cancel, b.Cancel) == b.Yes

    def _leave_project(self) -> bool:
        """Before another project is opened: an animation in the editor still belongs to this one."""
        ed = self.editor
        if ed and ed.isVisible() and ed.unsaved() and ed._is_clip() and not ed.let_go():
            return False
        return self.finish_saving()

    def project_tag(self) -> dict[str, str]:
        """Which mod, and which version of it, something belongs to."""
        p = self.studio.project
        return {"id": str(p.get("id") or ""), "name": p["name"], "version": str(p.get("version_id") or "")}

    def _hand_over(self, tag: dict[str, str], key: Any, go: Any, failed: bool) -> None:
        """A file was read. It belongs to the mod and the version it was picked in, even when another one is open by now."""
        words = key if isinstance(key, tuple) else (key,)
        what = next((Path(str(w)).name for w in words[1:] if isinstance(w, str) and Path(w).suffix.lower() in KNOWN_FILES), words[1] if words[0] == "wear" else
                    f"The change to {core.clip_name(words[1])}" if words[0] == "try" else "The file that was still being read")
        now = self.project_tag()
        if tag["id"] != now["id"]:
            if words[0] == "own accessory" and not failed:
                self.say("Your accessory is in your collection, but it was not put on, as another mod was opened in the meantime.")
            elif not failed:
                self.say(f"{what} was not used, as another mod was opened in the meantime. Add it again if you need it.")
            return
        to = self.studio.version_now(tag["version"])
        if to is None:
            self.say(f"{what} was not used, as the version it was for has been deleted.")
        elif failed or to == now["version"]:
            go()
        else:
            self.studio.open_version(to)
            was, there = copy.deepcopy(self.studio.edits), False
            try:
                go()
                there = self.studio.edits != was
            finally:
                if self.studio.version_now(now["version"]) == now["version"]:
                    self.studio.open_version(now["version"])
            name = next((v["name"] for v in self.studio.versions if v["id"] == to), "")
            if there:
                self.say(f"{what} went into the version \"{name}\", where you added it.")

    def _is_open(self, tag: dict[str, str]) -> bool:
        """Copies from before there were versions say nothing about them."""
        now = self.project_tag()
        return tag.get("id") == now["id"] and (not tag.get("version") or not now["version"] or tag["version"] == now["version"])

    def start_new(self, name: str) -> bool:
        """An empty mod in place of the one that is open, which is saved."""
        if not self._leave_project():
            return False
        self._start_new(name)
        self.studio.touch("-")
        return True

    def new_project(self) -> None:
        name, ok = QInputDialog.getText(self, "New mod", "What is it called?", text="My Mod")
        if ok and name.strip() and self.start_new(name):
            self.say("New mod started.")

    def open_project(self) -> None:
        f = core.QFileDialog.getOpenFileName(self, "Open a mod", str(modkit.PROJECTS), "Mod projects (*.json *.zip)")[0]
        if f:
            self.load(Path(f))

    def load(self, path: Path) -> None:
        if path.suffix.lower() == ".zip":
            if not project_zip.is_one(path):
                raise ModError(f"{path.name} is not a project. If it is a finished mod, add it on the Add another mod page.")
            self.jobs.run("open zip", lambda: project_zip.read(path), lambda got: self._open_shared(*got, path), busy="Unpacking the project")
            return
        if not self._leave_project():
            return
        try:
            project = modkit.load_project(path)
        except ModError:
            if not modkit.project_copies(path):
                raise
            self._not_opened(path, "It is damaged or not a mod project.")
            return
        others = [p for p in modkit.project_files().get(project["id"], []) if p.resolve() != path.resolve()]
        changed = False
        if others and not project.get("twin"):
            a = core.ask(self, "Two copies of one mod", f"\"{path.stem}\" and \"{others[0].stem}\" are copies of the same mod. In Deadlock and in the Mod Library they would count as one.",
                         [("own", f"Make \"{path.stem}\" a mod of its own"), ("same", "They are the same mod, leave it like that")])
            if not a:
                return
            changed = True
            if a == "own":
                project["id"] = modkit.new_project()["id"]
            else:
                project["twin"] = True
        self.studio.start(project, path)
        if changed:
            self.studio.touch("-")
        self.say(f"Opened {project['name']}.")
        self.look_for_missing()

    def _open_shared(self, project: dict[str, Any], taunts: list[dict[str, Any]], file: Path) -> None:
        """A project somebody passed on, or from the user's other computer."""
        mine = modkit.project_files().get(project["id"], [])
        path = None
        if mine:
            a = core.ask(self, "You have this mod already", f"\"{mine[0].stem}\" is the same mod. What should happen with the one from {file.name}?",
                         [("own", "Keep both: the new one becomes a mod of its own"), ("take", "Choose which of its changes go into mine"), ("over", "It is the newer one: put it in place of mine")])
            if not a or not self._leave_project():
                return
            if a == "take":
                self.studio.start(modkit.load_project(mine[0]), mine[0])
                take_changes.take_from(self, file)
                return
            if a == "own":
                project["id"] = modkit.new_project()["id"]
            else:
                path = mine[0]
                try:
                    modkit._keep_copy(path, always=True)
                except OSError as exc:
                    raise ModError(f"Your own copy could not be kept, so nothing was changed. Is the disk full?\n({exc})") from None
        elif not self._leave_project():
            return
        if path is None:
            base, n = core.file_name(str(project["name"])), 1
            while (path := modkit.PROJECTS / f"{base}{f' {n}' if n > 1 else ''}.json").exists():
                n += 1
            project["name"] = path.stem if n > 1 else project["name"]
        self.studio.start(project, path)
        self.studio.touch("-")
        text = f"Opened {project['name']}."
        if new := project_zip.new_taunts(taunts):
            if core.ask(self, "Taunts", f"{len(new)} taunt{'s belong' if len(new) > 1 else ' belongs'} to this mod: {modkit.in_words([str(t.get('title') or t['id']) for t in new])}. Should {'they' if len(new) > 1 else 'it'} go on your taunt wheel?",
                        [("go", "Add to my taunts"), ("no", "Leave out")]) == "go":
                project_zip.add_taunts(new)
                self.pages["taunts"].refresh()
        self.say(text)
        self.look_for_missing()

    def share_project(self) -> None:
        project = copy.deepcopy(self.studio.project)
        to = core.save_file(self, "Share the project", str(Path.home() / f"{core.file_name(project['name'])} project.zip"), "Zip file (*.zip)")
        if not to:
            return

        def ok(gone: list[str]) -> None:
            self.say(f"Done: {to}")
            if gone:
                core.tell(self, "Some files are missing", f"The project is in {to}, but these files were gone already and are not in it:\n\n" + "\n".join(gone[:12]))

        self.jobs.run("share project", lambda: project_zip.write(project, Path(to)), ok, busy="Packing the project")

    def save(self) -> None:
        try:
            self.studio.save()
            self.say(f"Saved to {self.studio.path}")
        except OSError as exc:
            self.error(ModError(f"The project could not be saved to {self.studio.path}.\n{exc}"))

    def rename(self, name: str) -> None:
        self.ed_name.setText(name)
        self._rename()

    def _rename(self) -> None:
        self.ed_name.setModified(False)
        try:
            name = self.ed_name.text().strip()
            if name and (listed := self.studio.rename(name)) != name and listed != core.file_name(name):
                self.say(f"Another mod is called {name} already, so this one is {listed} in the list of your mods.")
        except OSError as exc:
            self.error(ModError(f"The project could not be renamed.\n{exc}"))
        self._show_title()

    def _on_change(self, kind: str, path: str) -> None:
        if not kind:
            self._taunts_row = False
            self._state = ""
            self.lbl_in_game.hide()
        if getattr(self, "_said", "") == FAILED:
            self.say("Ready")
        self._fill_changes()
        self._state_soon.start()
        self._hero_marks()
        for p in self.pages.values():
            p.on_change(kind, path)

    def _fill_changes(self) -> None:
        keep = {it.data(PATH) for it in self.changes.selectedItems()}
        edits, taunts = self.studio.edits, bool(self.studio.project.get("include_taunts"))
        self._taunts_row = taunts or self._taunts_row
        self.changes.blockSignals(True)
        self.changes.clear()
        rows = [("taunts", "My taunts", taunts)] if self._taunts_row else []
        rows += [(e["id"], core.edit_label(e) + (f"  ({d})" if (d := core.edit_detail(e)) else ""), e.get("on", True)) for e in edits]
        for key, text, on in rows:
            it = QListWidgetItem(text, self.changes)
            it.setData(PATH, key)
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
            it.setSelected(key in keep)
        self.changes.blockSignals(False)
        self.lbl_changes.setText(f"Changes in this mod ({len(rows)})" if rows else "Changes in this mod")
        if self.changes.isHidden() == bool(rows):
            self.changes.setVisible(bool(rows))
            self.lbl_empty.setVisible(not rows)
            whole = sum(self.left.sizes())
            self.left.setSizes([whole - 195, 195] if rows else [whole, 0])
        self.b_remove.setEnabled(bool(rows))
        self._fill_versions()
        self.guide.update_()
        self.b_undo.setEnabled(self.studio.can_undo())
        self.b_redo.setEnabled(self.studio.can_redo())
        self._show_test()

    def _fill_versions(self) -> None:
        many = self.studio.versions
        for w in (self.lbl_version, self.cmb_version):
            w.setVisible(bool(many))
        self.b_version.mode_again()
        self.cmb_version.clear()
        for v in many:
            self.cmb_version.addItem(v["name"], v["id"])
        if many:
            self.cmb_version.setCurrentIndex(self.cmb_version.findData(self.studio.project["version_id"]))

    def _version_menu(self) -> QMenu:
        m = QMenu(self)
        m.addAction("New version from this one", self._new_version)
        if self.studio.versions:
            m.addAction("Rename this version", self._rename_version)
            m.addAction("Copy the selected changes to all versions", self._to_all_versions)
            m.addSeparator()
            m.addAction("Delete this version", self._remove_version)
        return m

    def _new_version(self) -> None:
        name = core.ask_text(self, "New version", "It starts as a copy of what you have now. What should it be called?", "Red")
        if name:
            self.studio.add_version(name)
            self.say("This is the new version now. What you change here leaves the others as they are.")

    def _rename_version(self) -> None:
        now = self.cmb_version.currentText()
        if name := core.ask_text(self, "Rename", "A name for this version", now):
            self.studio.rename_version(name)

    def _remove_version(self) -> None:
        if core.ask(self, "Delete version", f"Delete \"{self.cmb_version.currentText()}\" with everything changed in it? This can't be undone. The other versions stay.", [("go", "Delete it")]):
            self.studio.remove_version()
            left = self.cmb_version.currentText()
            self.say(f"The version is deleted. \"{left}\" is open now." if self.studio.versions else "The version is deleted. This mod has only one version left.")

    def _to_all_versions(self) -> None:
        edits = [e for it in self.changes.selectedItems() if (e := self._edit_by_id(it.data(PATH)))]
        if not edits:
            self.say("First click the changes that all versions should get.")
            return
        self.studio.to_all_versions(edits)
        self.say(f"{len(edits)} change{'s are' if len(edits) > 1 else ' is'} in every version now.")

    def _edit_by_id(self, key: str) -> dict[str, Any] | None:
        return next((e for e in self.studio.edits if e["id"] == key), None)

    def _change_ticked(self, it: QListWidgetItem) -> None:
        key, on = it.data(PATH), it.checkState() == Qt.CheckState.Checked

        def apply() -> None:
            if key == "taunts":
                self.studio.project["include_taunts"] = on
                self.studio.touch("taunts")
            elif e := self._edit_by_id(key):
                self.studio.set_on(e, on)

        QTimer.singleShot(0, apply)

    def _remove_change(self) -> None:
        keys = [it.data(PATH) for it in self.changes.selectedItems()]
        if not keys:
            self.say("First click the change you want to remove.")
        with self.studio.one_step():
            for key in keys:
                if key == "taunts":
                    self._taunts_row = False
                    self.studio.project["include_taunts"] = False
                    self.studio.touch("taunts")
                elif e := self._edit_by_id(key):
                    self.studio.remove(e)
        self._fill_changes()

    def undo(self) -> None:
        self._tell_step(self.studio.undo(), "Undone", "undo")

    def redo(self) -> None:
        self._tell_step(self.studio.redo(), "Done again", "redo")

    def _tell_step(self, hit: list[dict[str, Any]] | None, word: str, name: str) -> None:
        if hit is None:
            self.say(f"Nothing to {name}.")
            return
        self._fill_changes()
        self.say(f"{word}: {core.edit_label(hit[0]) if len(hit) == 1 else f'{len(hit)} changes' if hit else 'My taunts'}")

    def jump(self, key: str) -> None:
        """Go to where a change was made."""
        if key == "taunts":
            self.show_page("taunts")
            return
        e = self._edit_by_id(key)
        if not e:
            return
        hero = e.get("hero")
        if hero and e["type"] == "animation":
            hero = self.game.clip_owner(e["path"], hero)
            if not hero:
                self.say(f"{core.edit_label(e)} belongs to a helper that is not in the lists. It stays in your mod until you untick or remove it.")
                return
        if hero and (not self.hero or hero != self.hero["id"]):
            self.pick_hero(hero)
        if e["type"] in ("hud", "world", "text"):
            if e["type"] == "hud":
                self.open_hud()
            elif e["type"] == "world":
                self.open_world()
            else:
                self.open_text(e.get("path", ""))
            return
        page = PAGE_OF[e["type"]]
        self.show_page(page)
        self.pages[page].select(e.get("path", ""))
