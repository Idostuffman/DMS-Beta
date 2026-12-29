"""The main window's part about the game: building, testing, installing, and what is installed."""

from __future__ import annotations

import copy
import shutil
import zipfile
from pathlib import Path
from typing import Any

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices

import dmm
import hud
import modkit
import publish
import sandbox
from app import mod_core as core
from app.dialogs.build_dialog import BuildDialog
from app.dmm_window import HandOver, tell_folder
from app.mod_window_base import GOOD, README
from app.mod_widgets import accent
from app.theme import C
from modkit import ModError
from tools import setup_check, taunt_studio_pipeline as pipe


class BuildPart:
    def _check_installed(self) -> None:
        """Look what is in Deadlock. Mods hold copies of game files, so they have to be made again after an update."""
        game = self.game

        def ok(out: tuple[list[dict[str, Any]], bool]) -> None:
            infos, self._loads = out
            self._in_game = infos
            self._show_in_game()
            old = sorted((i for i in infos if i["old"]), key=lambda i: not i["mine"])
            self.old_row.setVisible(bool(old))
            if old:
                hit = next((i for i in old if not modkit.is_other(i, self.studio.project)), old[0])
                name, mine = hit["name"], not modkit.is_other(hit, self.studio.project)
                self.b_repair.setVisible(mine)
                if not mine and not hit["mine"]:
                    self.lbl_old.setText(f"\"{name or hit['file']}\"" + (f" by {hit['author']}" if hit.get("author") else "") + " was made for an earlier Deadlock. Look for a newer version from its author, or turn it off in the Mod Library. An old one can crash the game.")
                    return
                self.lbl_old.setText("Deadlock was updated after you installed your mod. " + ("Press Repair to renew it" if mine else f"Open \"{name or hit['file']}\" and press {dmm.button()} to renew it")
                                     + (f", then replace it in {dmm.NAME}, or turn it off there." if dmm.installed() else ", or Uninstall it.") + " An old one can crash the game.")

        self.jobs.run("installed", lambda: (modkit.installed_info(game), modkit.addons_enabled(game)), ok, lambda _e: None)

    def _find_state(self) -> None:
        project = copy.deepcopy(self.studio.project)

        def ok(state: str) -> None:
            self._state = state
            self._show_in_game()

        self.jobs.run("state", lambda: modkit.state_of(project), ok, lambda _e: ok(""))

    def _show_in_game(self) -> None:
        """One line that says whether Deadlock has this mod, and whether it is the one on screen."""
        if self._in_game is None or not self._state and (self.jobs.has("state") or self._state_soon.isActive()):
            return
        mine = next((i for i in self._in_game if not modkit.is_other(i, self.studio.project)), None)
        tip, color = "", C["dim"]
        if mine and mine["old"]:
            text, color = "In Deadlock, but made for an earlier version of the game", C["accent"]
        elif mine and not self._loads:
            text, color, tip = "Installed, but Deadlock does not load mods yet", C["accent"], "Start Deadlock Mod Manager once, it turns that on."
        elif mine and mine["state"] and mine["state"] == self._state and mine.get("code", modkit._CODE) != modkit._CODE:
            text, tip = "In Deadlock, made with an earlier version of the studio", f"Your changes are all in it. {dmm.button()} makes it anew, in case the studio has become better at something."
        elif mine and mine["state"] and mine["state"] == self._state:
            text, color = "In Deadlock and up to date", GOOD
        elif mine and mine["state"] and self._state:
            text, color = "In Deadlock, but without your latest changes", C["accent"]
            tip = f"Press {dmm.button()} and replace the mod in {dmm.NAME}. \"Try it\" shows them right away." if dmm.installed() else f"Press \"{dmm.button()}\", or try it, to put them in."
        elif mine:
            text, tip = "In Deadlock", "A file of this mod could not be read just now, so there is no telling whether your latest changes are in it." if mine["state"] else "It was made with an earlier version of the studio, so there is no telling whether your latest changes are in it. A new build makes sure."
        elif own := [i for i in self._in_game if i["mine"]]:
            name = own[0]["name"]
            text = f'Not in Deadlock. "{name}" is there now' if name else "Not in Deadlock. Your taunt pack is there now"
        else:
            text = "Not in Deadlock yet"
        self.lbl_in_game.setText(text)
        self.lbl_in_game.setToolTip(tip)
        self.lbl_in_game.setStyleSheet(f"color: {color};")
        self.lbl_in_game.show()

    def test_hero(self) -> dict[str, Any] | None:
        if not self.game:
            return None
        return sandbox.hero_for(self.studio.edits, self.game.playable(), self.hero, self._taunts() if self.studio.project.get("include_taunts") else [])

    def _taunts(self) -> list[dict[str, Any]]:
        """All taunts, read again only when their file has changed: with their keys they can be large."""
        f = pipe.MANIFEST_PATH
        stamp = (str(f), f.stat().st_mtime_ns, f.stat().st_size) if f.exists() else None
        if stamp is None or self._taunt_list[0] != stamp:
            self._taunt_list = stamp, pipe.load_manifest().get("taunts") or []
        return self._taunt_list[1]

    def _show_test(self) -> None:
        """The button says who will be played."""
        if self.tester.busy():
            self.b_test.setText(" Stop Waiting")
            self.lbl_why.hide()
            self.b_test.setToolTip("Deadlock keeps starting, but the hero is not chosen for you")
            self.b_test.setEnabled(True)
            return
        hero = self.test_hero()
        self.b_test.setText(f" Try it with {hero['name']}".replace("&", "&&") if hero else " Try it in the game")
        something = any(e.get("on", True) for e in self.studio.edits) or bool(self.studio.project.get("include_taunts"))
        self.b_test.setEnabled(bool(hero) and something)
        self.lbl_why.setText("Change something first." if not something else "Deadlock was not found yet." if not self.game else "Pick a hero first.")
        self.lbl_why.setVisible(not self.b_test.isEnabled())
        accent(self.b_install, something)
        accent(self.pages["skins"].colors.b_tint, not something)
        self.b_test.setToolTip(("Put the mod into Deadlock until you close the game, start it" if dmm.installed() else "Install the mod, start Deadlock") + " and go straight into the Sandbox with this hero (Ctrl+T)" if something
                               else "Change something first. Then this starts Deadlock in the Sandbox with that hero.")

    def _test_clicked(self) -> None:
        if self.tester.busy():
            self.tester.stop()
            self._show_test()
            self.say("Not waiting for Deadlock any more. Your mod is there until you close the game." if dmm.installed() else "Not waiting for Deadlock any more. Your mod is installed.")
        else:
            self.test_in_game()

    def test_in_game(self, hero_id: str = "") -> None:
        """Build, install, start Deadlock in the Sandbox with the hero that was changed."""
        if self.tester.busy():
            return
        if not self.game:
            raise ModError("Deadlock was not found yet. Set its folder in Settings.")
        sandbox.steam_exe(self.game)
        self.build("install", self.game.main_form(self.game.hero(hero_id)) if hero_id else self.test_hero())

    def _start_test(self, hero: dict[str, Any], lone: bool = False, trial: bool = False) -> None:
        self.tester.start(self.game, hero, lone, trial=trial)
        self._show_test()

    def _test_says(self, text: str) -> None:
        self.say(f"{text}. This can take a minute.")

    def _test_done(self, hero: dict[str, Any], failed: str) -> None:
        self._show_test()
        if failed:
            self.error(self.tester.error)
        else:
            self.say(f"{hero['name']} is in the Sandbox. Close Deadlock when you are done, change something and test again." if hero else "The Sandbox is open. Close Deadlock when you are done, change something and test again.")

    def _close_game(self, then: Any) -> None:
        def ok(closed: bool) -> None:
            if not closed:
                raise ModError("Deadlock did not close.\nClose it yourself, then try again.")
            then()
        self.jobs.run("close game", lambda: sandbox.close(self.tester.pid), ok, busy="Closing Deadlock")

    def build(self, action: str, test: dict[str, Any] | None = None) -> None:
        """action: install, build or share. `test`: the hero to start the game with afterwards."""
        if not self.game:
            raise ModError("Deadlock was not found yet. Set its folder in Settings.")
        if self.game.changed():
            self._load_game()
            raise ModError("Deadlock was updated while this window was open.\nIts files are being read again. Try again in a moment.")
        if action == "install" and not test and dmm.installed():
            action = "hand"
        if action != "install" and len(self.studio.versions) > 1:
            a = core.ask(self, "Which version?", "This mod has several versions.", [("all", "All of them, each as a mod of its own"), ("one", f"Only this one: {self.cmb_version.currentText()}")])
            if not a:
                return
            if a == "all":
                self._for_manager(modkit.versions(copy.deepcopy(self.studio.project))) if action == "hand" else self._build_all(action)
                return
        project, game = modkit.open_version(copy.deepcopy(self.studio.project)), self.game
        on = [e for e in project["edits"] if e.get("on", True)]
        if not on and not project.get("include_taunts"):
            raise ModError("This mod is still empty.\nChange a skin, model, animation or sound first, or turn on the taunts.")
        if not pipe.check_paths_health(pipe.load_manifest())["csdk_ok"]:
            self.need(["csdk"], lambda: self.build(action, test))
            return
        if not (left := self._without_lacking([project], lambda: self.build(action, test))):
            return
        project = left[0]
        if self.studio.dirty:
            self.save()
        zip_to = ""
        if action == "share":
            zip_to = core.save_file(self, "Share this mod", str(Path.home() / f"{publish.file_name(project)}.zip"), "Zip file (*.zip)")
            if not zip_to:
                return
        if action == "hand":
            self._for_manager([project])
            return
        if action != "install":
            self._run_build(action, project, zip_to)
            return
        if dmm.installed():
            self._try_once(project, on, test)
            return

        def check() -> tuple[bool, dict[str, list[str]], dict[str, list[str]], bool, list[str], bool, bool]:
            files: set[str] = set().union(*(modkit.touched(game, e, on) for e in on))
            lost = not project.get("include_taunts") and bool(pipe.load_manifest().get("taunts")) and modkit.taunts_installed(game)
            running, others = modkit.deadlock_running(), modkit.other_mods_of_ours(game, project)
            return (running, modkit.conflicts(game, files, project=project), modkit.conflicts(game, files, project) if others else {}, lost, others, modkit.lives_beside(game, project),
                    running and self.tester.is_ours())

        def ok(out: tuple[bool, dict[str, list[str]], dict[str, list[str]], bool, list[str], bool, bool]) -> None:
            running, clashes, clashes_beside, lost, others, beside, from_test = out
            if running:
                a = core.ask(self, "Deadlock is open", "Deadlock keeps its mod files open while it runs. " + ("It is still open from your last test." if from_test else "Close the game first."),
                             [*([("close", "Close Deadlock and go on")] if from_test else []), ("again", "I closed it, go on"), ("build", "Only build the mod")])
                if a == "again":
                    self.build("install", test)
                elif a == "close":
                    self._close_game(lambda: self.build("install", test))
                elif a == "build":
                    self._run_build("build", project, "")
                return
            if others and not beside:
                a = self._beside_others(others, project["name"])
                if not a:
                    return
                beside = a == "keep"
            clashes = clashes_beside if beside else clashes
            if clashes and not self._accept_conflicts(clashes, project if beside else None, project):
                return
            if lost and not beside:
                a = core.ask(self, "Keep your taunts?", "Your taunts are installed in Deadlock now, but this mod doesn't include them. Installing it replaces the old version.",
                             [("keep", "Keep my taunts too"), ("drop", "Install without taunts")])
                if not a:
                    return
                if a == "keep":
                    self.studio.project["include_taunts"] = project["include_taunts"] = True
                    self.studio.touch("taunts")
            self._run_build(action, project, "", test, beside)

        self.jobs.run("check", check, ok, busy="Checking your other mods")

    def _try_once(self, project: dict[str, Any], on: list[dict[str, Any]], test: dict[str, Any]) -> None:
        """A test where Deadlock Mod Manager looks after the mods: the copy is only there until the game is closed."""
        game = self.game

        def check() -> tuple[bool, bool, dict[str, list[str]]]:
            running = modkit.deadlock_running()
            return running, running and self.tester.is_ours(), {} if running else sandbox.rivals(game, set().union(*(modkit.touched(game, e, on) for e in on)))

        def ok(out: tuple[bool, bool, dict[str, list[str]]]) -> None:
            running, from_test, before = out
            if running:
                a = core.ask(self, "Deadlock is open", "Deadlock keeps its mod files open while it runs. " + ("It is still open from your last test." if from_test else "Close the game first."),
                             [*([("close", "Close Deadlock and go on")] if from_test else []), ("again", "I closed it, go on")])
                if a == "again":
                    self.build("install", test)
                elif a == "close":
                    self._close_game(lambda: self.build("install", test))
                return
            if before:
                called = {i["file"]: i["name"] for i in modkit.installed_info(game) if i["name"]}
                names = modkit.in_words([f'"{called[n]}" ({n})' if n in called else n for n in before])
                if not core.ask(self, "Another mod would hide yours", f"{names} changes the same things, and Deadlock reads it first. You would see that mod in the test and not this one.\n\n"
                                f"Turn it off in {dmm.NAME} for the test, for example when it is an older version of this mod.", [("go", "Test anyway")]):
                    return
            self._run_build("install", project, "", test)

        self.jobs.run("check", check, ok, busy="Checking your other mods")

    def _for_manager(self, projects: list[dict[str, Any]]) -> None:
        """One zip with a mod, or all versions of it, for Deadlock Mod Manager, and what to do with it."""
        game, whole = self.game, copy.deepcopy(self.studio.project)
        todo = [p for p in projects if p.get("include_taunts") or any(e.get("on", True) for e in p["edits"])]
        if not todo:
            raise ModError("This mod is still empty.\nChange a skin, model, animation or sound first, or turn on the taunts.")
        if not pipe.check_paths_health(pipe.load_manifest())["csdk_ok"]:
            self.need(["csdk"], lambda: self._for_manager(projects))
            return
        if not (todo := self._without_lacking(todo, lambda: self._for_manager(projects))):
            return
        if self.studio.dirty:
            self.save()
        title = whole["name"] if len(todo) > 1 or len(projects) > 1 else todo[0]["name"]
        archive = modkit.build_mod.DIST_DIR / "For Deadlock Mod Manager" / f"{modkit.file_name(title)}.zip"
        points: list[dmm.Point] = []

        def job(log: Any) -> Any:
            built = []
            for p, name in zip(todo, dmm.vpk_names([p["name"] for p in todo])):
                if len(todo) > 1:
                    log(p["name"])
                built.append((modkit.build(p, None, log, game), name))
            log("Packing the zip")
            dmm.write_zip(archive, built)
            if any(hud.project_fonts(p) for p in todo):
                hud.install_fonts(game, {**whole, "edits": [e for p in todo for e in p["edits"]]}, keep=True, log=lambda s: log(s, True))
            log("Checking it")
            points[:] = dmm.check(archive, game, title, dmm.heroes_of(game, {**whole, "edits": todo[0]["edits"], "versions": []} if len(todo) == 1 else whole))
            return archive

        if self._dialog(job, "Building for Deadlock Mod Manager", f"Done: {archive}", go_on=True):
            self._manager_window = HandOver(self, {**whole, "name": title}, archive, points)
            self._manager_window.open()

    def build_folder(self, files: list[Path]) -> None:
        """Several mods in one folder that mod managers read."""
        game = self.game
        folder = core.pick_folder(self, "Where should the folder with the mods go?")
        if not folder:
            return
        if self.studio.dirty:
            self.save()
        if not pipe.check_paths_health(pipe.load_manifest())["csdk_ok"]:
            self.need(["csdk"], lambda: self.build_folder(files))
            return
        out, n = Path(folder) / "Mods for Deadlock Mod Manager", 2
        while out.exists():
            out, n = Path(folder) / f"Mods for Deadlock Mod Manager {n}", n + 1

        def job(log: Any) -> Any:
            import tempfile
            mods = []
            with tempfile.TemporaryDirectory(prefix="dms_folder_") as d:
                for i, f in enumerate(files):
                    whole = modkit.load_project(f)
                    log(f"{whole['name']} ({i + 1} of {len(files)})")
                    todo = [p for p in modkit.versions(copy.deepcopy(whole)) if p.get("include_taunts") or any(e.get("on", True) for e in p["edits"])]
                    if not todo:
                        log(f"{whole['name']} is left out, as it is still empty.")
                        continue
                    vpks = [(modkit.build(p, Path(d) / str(i) / name, log, game), name) for p, name in zip(todo, dmm.vpk_names([p["name"] for p in todo]))]
                    hero = dmm.heroes_of(game, whole)
                    mods.append({"name": whole["name"], "vpks": vpks, "author": whole.get("author"), "description": ((whole.get("publish") or {}).get("text") or "").strip(), "category": dmm.category(whole),
                                 "hero": hero[0] if len(hero) == 1 else ""})
                if not mods:
                    raise ModError("All of these mods are still empty.")
                log("Writing the folder")
                try:
                    return dmm.write_folder(out, mods)
                except BaseException:
                    shutil.rmtree(out, ignore_errors=True)
                    raise

        if self._dialog(job, "Building your mods", f"Done: {out}", go_on=True):
            tell_folder(self, out)

    def _without_lacking(self, projects: list[dict[str, Any]], again: Any) -> list[dict[str, Any]]:
        """Before compiling for minutes: changes that need a program which is not here. []: the user stops."""
        found = list({modkit.describe(e): (e, n) for p in projects for e, n in modkit.lacking(self.game, p)}.values())
        if not found:
            return projects
        need = " and ".join(dict.fromkeys(n for _e, n in found))
        a = core.ask(self, f"{need} is needed" if " and " not in need else f"{need} are needed", "These changes can't be made without it on this computer:\n\n" + "\n".join(f"{modkit.describe(e)} needs {n}" for e, n in found[:12])
                     + ("\n\nBlender is free. Or export the file as GLB in Blender and import that." if "Blender" in need else ""), [("get", f"Get {need}, then go on"), ("without", "Build without these")])
        if a == "get":
            self.need([p.key for p in setup_check.PROGRAMS if p.name in need], again)
        if a != "without":
            return []
        return [{**p, "edits": [e for e in p["edits"] if e["id"] not in {x["id"] for x, _n in modkit.lacking(self.game, p)}]} for p in projects]

    def conflict_text(self, clashes: dict[str, list[str]], beside: dict[str, Any] | None = None, project: dict[str, Any] | None = None) -> str:
        ours, lines = (modkit.place(self.game, beside) if beside else modkit.target(self.game, project)).name, []
        called = {i["file"]: f'{"Your" if i["mine"] else "The"} mod "{i["name"]}"' for i in modkit.installed_info(self.game) if i["name"]}
        for name, files in clashes.items():
            if any(f.startswith("animgraphs/") for f in files):
                files = [n if " " in n else core.nice(n.split(".")[0]) for n in modkit.shared_names(self.game, files)]
                what = modkit.in_words(files, 8)
            else:
                what = ", ".join(core.nice(Path(f).name.split(".")[0]) for f in files[:3]) + (f" and {len(files) - 3} more" if len(files) > 3 else "")
            lines.append(f"{called.get(name, name)} also changes: {what}. " + ("Deadlock will show that mod's version, not this one. In the Mod Library you can turn it off, or let this one win."
                                                             if name < ours else "This one will be used."))
        return "\n\n".join(lines)

    def _accept_conflicts(self, clashes: dict[str, list[str]], beside: dict[str, Any] | None = None, project: dict[str, Any] | None = None) -> bool:
        return bool(core.ask(self, "Another mod changes the same things", self.conflict_text(clashes, beside, project), [("go", "Install anyway")]))

    def _beside_others(self, others: list[str], name: str) -> str:
        """"keep" the studio's other mods, "go" to replace them, "" to stop."""
        names = " and ".join(f'"{n}"' for n in others)
        it = "it" if len(others) == 1 else "them"
        return core.ask(self, "Another mod is installed", f"{names} {'is' if len(others) == 1 else 'are'} in Deadlock now. Should \"{name}\" be added to {it}, or take {'its' if len(others) == 1 else 'their'} place?",
                        [("keep", "Keep both" if len(others) == 1 else "Keep them all"), ("go", f"Replace {names}")])

    def _run_build(self, action: str, project: dict[str, Any], zip_to: str, test: dict[str, Any] | None = None, beside: bool = False) -> None:
        game, trial = self.game, bool(test) and dmm.installed() is not None

        def job(log: Any) -> Any:
            log("Reading the project")
            out = modkit.build(project, None, log, game, extra=(sandbox.trial_files if trial else sandbox.helper) if test else None)
            if trial:
                return sandbox.trial_in(game, out, lambda s: log(s, True), project=project)
            if action == "install":
                log("Installing")
                return modkit.install(out, lambda s: log(s, True), game, **{"keep" if beside else "project": project})
            if action == "share":
                log("Packing the zip")
                return self._pack(out, Path(zip_to), project, game)
            return out

        done = {"install": "Installed. Start Deadlock to see your mod.", "build": "Done. Your mod file is ready.", "share": f"Done. Send this file to your friends: {zip_to}"}[action]
        loads = action != "install" or modkit.addons_enabled(game)
        if not loads:
            done = "Installed, but Deadlock does not load mods yet. Start Deadlock Mod Manager once, it turns that on."
        hero = test or (self.test_hero() if action == "install" else None)
        if self._dialog(job, {"install": "Building and installing", "build": "Building", "share": "Packing your mod"}[action], done,
                        then=f"Try it with {hero['name']}".replace("&", "&&") if hero and loads and not test else "", go_on=bool(test) and loads) and loads:
            if test:
                self._start_test(test, trial=trial)
            elif self._go_test:
                self.test_in_game(hero["id"])

    def build_package(self, folder: Path) -> bool:
        """The folder for a mod site."""
        return self._build_all("share", folder / publish.folder_name(self.studio.project))

    def _build_all(self, action: str, package: Path | None = None) -> bool:
        """Every version as a mod of its own."""
        game, todo = self.game, [p for p in modkit.versions(copy.deepcopy(self.studio.project)) if p.get("include_taunts") or any(e.get("on", True) for e in p["edits"])]
        if not todo:
            raise ModError("This mod is still empty.\nChange a skin, model, animation or sound first, or turn on the taunts.")
        if not pipe.check_paths_health(pipe.load_manifest())["csdk_ok"]:
            self.need(["csdk"], lambda: self._build_all(action, package))
            return False
        if not (todo := self._without_lacking(todo, lambda: self._build_all(action, package))):
            return False
        empty = [p for p in todo if not p.get("include_taunts") and not any(e.get("on", True) for e in p["edits"])]
        todo = [p for p in todo if p not in empty]
        if not todo:
            raise ModError("Nothing is left to build: everything in this mod needs the program that is missing.")
        folder = str(package or "") or (core.pick_folder(self, "Where should the zip files go?") if action == "share" else str(modkit.build_mod.DIST_DIR))
        if not folder:
            return False
        if self.studio.dirty:
            self.save()

        project = copy.deepcopy(self.studio.project)

        def job(log: Any) -> Any:
            fresh = bool(package) and not package.exists()
            try:
                return each(log)
            except BaseException:
                if fresh:
                    shutil.rmtree(package, ignore_errors=True)
                raise

        def each(log: Any) -> Any:
            out = None
            for p in empty:
                log(f"{p['name']} is left out: nothing in it can be made on this computer.")
            for i, p in enumerate(todo, 1):
                log(f"{p['name']} ({i} of {len(todo)})")
                out = modkit.build(p, None, log, game)
                if action == "share":
                    Path(folder).mkdir(parents=True, exist_ok=True)
                    out = self._pack(out, Path(folder) / f"{publish.file_name(p)}.zip", p, game, bool(package))
            if package:
                publish.write(project, package)
            return out

        return self._dialog(job, "Making the package" if package else "Building all versions", f"Done. {'Everything is' if package else f'{len(todo)} mods are'} in {folder}")

    @staticmethod
    def _pack(vpk: Path, out: Path, project: dict[str, Any], game: modkit.Game, site: bool = False) -> Path:
        """`site`: the mod file gets a name that says what it is, which mod managers keep; for a friend it can be copied as it is."""
        slot = modkit.install_target(game).name
        name = dmm.vpk_name(project["name"]) if site else slot
        by = f" by {project['author']}" if project.get("author") else ""
        head = project["name"] + (f", version {v}" if (v := (project.get("publish") or {}).get("version")) else "")
        text = README.format(name=head, line="=" * len(head), vpk=name, by=by, manager=dmm.ADD, name_it=f" and rename it to {slot}" if site else "", risk=dmm.RISK)
        if project.get("include_taunts"):
            from tools import taunt_game
            text += "\nTaunts\n" + taunt_game.how_to_play(pipe.load_manifest(), game.heroes()) + "\n"
        fonts = hud.project_fonts(project)
        if fonts:
            text += hud.font_readme(project)
        tmp = out.with_name(out.name + ".tmp")
        try:
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
                z.write(vpk, name)
                for _fam, dst, src in fonts:
                    z.write(src, f"fonts/{dst}")
                z.writestr("README.txt", text.replace("\n", "\r\n"))
            modkit.move_into_place(tmp, out)
        except OSError as exc:
            raise ModError(f"{out.name} could not be written. Is the disk full, or is the file open in another program? An older file with this name was left as it was.\n({exc})") from None
        finally:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
        return out

    def _dialog(self, job: Any, title: str, done: str, then: str = "", go_on: bool = False) -> bool:
        d = BuildDialog("", {}, self, job=job, title=title, done_text=done, then=then, go_on=go_on)
        d.exec()
        self._go_test = d.chosen
        self.say(done if d.ok else "Not finished. Nothing was changed in Deadlock.")
        if self.game:
            self._check_installed()
            self._tidy()
        exc = getattr(d.worker, "error", None)
        if exc is not None and not isinstance(exc, RuntimeError):
            core.show_error(self, exc)
        return d.ok

    def install_with_taunts(self) -> None:
        """The Animation Editor's Install button: the whole mod, not only the taunts."""
        self.showNormal() if self.isMinimized() else self.show()
        self.raise_()
        self.activateWindow()
        if not self.studio.project.get("include_taunts"):
            self.studio.project["include_taunts"] = True
            self.studio.touch("taunts")
        self.build("install")

    def test_from_editor(self, hero_id: str, taunts: bool = False) -> None:
        """The Animation Editor's Test button; what is open there is in the mod already."""
        if taunts and not self.studio.project.get("include_taunts"):
            self.studio.project["include_taunts"] = True
            self.studio.touch("taunts")
        self.showNormal() if self.isMinimized() else self.show()
        self.raise_()
        self.activateWindow()
        self.test_in_game(hero_id)

    def uninstall(self) -> None:
        if not self.game:
            raise ModError("Deadlock was not found yet. Set its folder in Settings.")
        game, project = self.game, self.studio.project
        if dmm.installed():
            there = [i["file"] for i in modkit.installed_info(game) if not modkit.is_other(i, project)]
            a = core.ask(self, "Uninstall", (f"\"{project['name']}\" is in Deadlock as {modkit.in_words(there)}. " if there else f"\"{project['name']}\" is not in Deadlock. ")
                         + f"{dmm.NAME} looks after your mods, so take it out there. A mod that the studio itself put in earlier is listed there as an unrecognized file.",
                         [("dmm", f"Open {dmm.NAME}"), ("folder", "Open the mod folder")])
            if a == "dmm":
                modkit.subprocess.Popen([str(dmm.installed())])
            elif a == "folder":
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(game.dir / "addons")))
            return
        if not any(not modkit.is_other(i, project) for i in modkit.installed_info(game)):
            if core.ask(self, "Uninstall", f"\"{project['name']}\" is not in Deadlock, so there is nothing to take out.\nThe Mod Library shows every mod that is there, and can turn each one off or delete it.",
                        [("library", "Open the Mod Library")]):
                self.open_library()
            return
        if core.ask(self, "Uninstall", f"Take \"{project['name']}\" out of Deadlock? It goes to the recycle bin. Your project and all other mods stay.", [("go", "Uninstall")]):
            self._dialog(lambda log: modkit.uninstall(lambda s: log(s, True), game, only=project), "Removing the mod", "Your mod is not in Deadlock any more.")
