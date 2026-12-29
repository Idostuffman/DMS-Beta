"""The Animation Editor's part about scenes and taunts as files: opening, saving, the automatic copy, and the way into the mod."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import QDateTime, Qt
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

import dmm
import modkit
from app import channels as chn, recovery, taunts
from app.dialogs.settings_dialog import SettingsDialog
from app.dialogs.taunt_wheel_dialog import TauntWheelDialog
from app.editor_base import ABRAMS_VPK
from app.mod_audio import import_audio
from app.scene_graph import create_empty_scene, export_character_to_taunt_entry, SceneDocument
from app.universal_glb import load_glb_asset, LoadedAsset
from modkit import ModError
from tools import asset_catalog, taunt_heroes, taunt_studio_pipeline as pipe


class FilesPart:
    def use_sound(self, file: str) -> None:
        if self.playing:
            self._toggle_play()
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        self.setEnabled(False)
        try:
            kept = import_audio(file)
        except (ModError, OSError) as exc:
            QMessageBox.warning(self, "Sound", str(exc))
            return
        finally:
            self.setEnabled(True)
            QApplication.restoreOverrideCursor()
        self._put_sound("Sound", {"start": 0, "volume": 0.9, **(self.scene.audio or {}), "file": kept})
        self.statusBar().showMessage("Heard only here, to help you with the timing. What the game plays with this animation is on the Sounds page." if self._is_clip() else
                                     "Drag the sound under the timeline to choose when it begins. It becomes part of the taunt.", 10000)

    def open_taunt(self, taunt: dict[str, Any]) -> bool:
        """Show a finished taunt as keys. False when the user keeps the scene that is open."""
        if self.taunt_id == taunt["id"] and self.unsaved() and not self._is_clip():
            return True
        if not self.let_go():
            return False
        self._start_scene(taunts.as_scene(self.manifest, taunt, self._hero_model), None)
        self.taunt_id = taunt["id"]
        self.refresh()
        self.viewport.set_view_preset("frame")
        self.statusBar().showMessage("Every key can be changed. \"Save to My Taunts\" puts the result back on the wheel.", 8000)
        return True

    def _game(self) -> modkit.Game:
        return (self.studio_window and self.studio_window.game) or modkit.Game(self.manifest)

    def _hero_model(self, hero_id: str) -> tuple[dict[str, Any], LoadedAsset]:
        hero = self._game().hero(hero_id)
        path = hero["model"]
        if path not in self.loaded_assets:
            self.loaded_assets[path] = load_glb_asset(path, asset_catalog.extract_asset_glb(path, self.deadlock_dir or None))
        return hero, self.loaded_assets[path]

    def player(self) -> dict[str, Any]:
        """The hero in the scene, as the game knows them."""
        o = self.scene.get_active_hero()
        if o and o.asset_vpk_path == ABRAMS_VPK:
            return {"id": taunt_heroes.ABRAMS, "name": "Abrams", "model": ABRAMS_VPK}
        hero = next((h for h in self._game().heroes() if o and h["model"] == o.asset_vpk_path), None)
        if hero is None:
            raise ModError("Taunts are for heroes you can play. Choose one of them in the Asset Browser first.")
        return hero

    def _save_taunt(self) -> bool:
        if not self._settle_pending():
            return False
        self._ensure_assets()
        hero = self.scene.get_active_hero()
        try:
            manifest, player = pipe.load_manifest(), self.player()
            if (to := taunts.whose(self, manifest, self.taunt_id, player, lambda: self._game().heroes())) is None:
                return False
            entry = taunts.store(manifest, self.scene, self.loaded_assets.get(hero.asset_vpk_path), self.scene.name, to[0], player["id"], to[1])
            self.manifest = pipe.save_manifest(manifest)
        except (RuntimeError, OSError) as exc:
            QMessageBox.warning(self, "Not Saved", f"The taunt could not be saved.\n\n{exc}")
            return False
        self.taunt_id = entry["id"]
        if self.scene_file_path is None:
            self._saved_rev = self.rev
            self._drop_recovery()
        self.refresh()
        if self.studio_window:
            self.studio_window.pages["taunts"].refresh()
        self.statusBar().showMessage(f"\"{entry['title']}\" on the taunt wheel now plays this. {self._in_mod()}{dmm.next_step()}{self._left_out()}", 9000)
        return True

    def _in_mod(self) -> str:
        """The taunts belong to the open mod from now on; the build leaves them out otherwise."""
        w = self.studio_window
        if not w or w.studio.project.get("include_taunts"):
            return ""
        w.studio.project["include_taunts"] = True
        w.studio.touch("taunts")
        return f"Your taunts are part of the mod \"{w.studio.project['name']}\" now. "

    def _frame_view(self) -> None:
        if self.timeline.underMouse():
            self.timeline.fit()
        else:
            self.viewport.set_view_preset("frame")

    def _keep_recovery(self) -> None:
        state = self._state()
        if not self.unsaved() or state == self._recovery_rev or self.playing or QApplication.mouseButtons() != Qt.MouseButton.NoButton:
            return
        try:
            self._recovery.write(self._with_pending().to_dict(), self.scene_file_path, {**self.clip_project, **({"taunt": self.taunt_id} if self.taunt_id else {})})
            self._recovery_rev = state
        except OSError as exc:
            self.statusBar().showMessage(f"No recovery copy could be kept, so save often (Ctrl+S). {exc}", 10000)

    def _drop_recovery(self) -> None:
        self._recovery.clear()
        self._recovery_rev = self._state()

    def _state(self) -> Any:
        return self.rev, repr(sorted(self.pending.items()))

    def unsaved(self) -> bool:
        return self.rev != self._saved_rev or bool(self.pending)

    def _with_pending(self) -> SceneDocument:
        """The scene with the pose that is not keyed yet (Auto Key off) keyed at the playhead."""
        if not self.pending:
            return self.scene
        scene = SceneDocument.from_dict(self.scene.to_dict())
        for (uid, ch), val in self.pending.items():
            if o := scene.get_object(uid):
                chn.set_value(o.tracks, ch, self.current_frame, val)
        return scene

    def _settle_pending(self) -> bool:
        """Before saving: ask what to do with a pose that has no key yet. False when the user wants to go back."""
        if not self.pending:
            return True
        box = QMessageBox(QMessageBox.Icon.Question, "Pose Without a Key", "Auto Key is off and the pose you see has no key yet, so it would be lost.", parent=self)
        b_key = box.addButton("Key It", QMessageBox.ButtonRole.AcceptRole)
        b_drop = box.addButton("Go On Without It", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(b_key)
        box.exec()
        if box.clickedButton() is b_key:
            self._key_pending()
        elif box.clickedButton() is b_drop:
            self.pending.clear()
        else:
            return False
        return True

    def _key_pending(self) -> None:
        scene = self._with_pending()
        self.undo_stack.push("Key Pose", self.scene.to_dict())
        self.scene = scene
        self.pending.clear()
        self.rev += 1
        self.refresh()

    def _offer_recovery(self) -> None:
        found = recovery.lost()
        if not found or self.unsaved():
            return
        file, data = found[0]
        when = QDateTime.fromSecsSinceEpoch(int(data.get("time") or 0)).toString("d MMM, HH:mm")
        name = Path(data["path"]).name if data.get("path") else str(data["scene"].get("name") or "a new scene")
        box = QMessageBox(QMessageBox.Icon.Question, "Unsaved Animation Found", f"The editor did not close normally. It kept a copy of \"{name}\" from {when}.", parent=self)
        b_open = box.addButton("Open It", QMessageBox.ButtonRole.AcceptRole)
        b_drop = box.addButton("Delete It", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton("Ask Me Later", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(b_open)
        box.exec()
        if box.clickedButton() is b_open:
            self._recover(file, data)
        elif box.clickedButton() is b_drop:
            file.unlink(missing_ok=True)

    def _recover(self, file: Path, data: dict[str, Any]) -> None:
        try:
            scene = SceneDocument.from_dict(data["scene"])
        except (ValueError, KeyError, TypeError) as exc:
            QMessageBox.warning(self, "Unsaved Animation", f"The copy could not be read.\n\n{exc}")
            return
        self._start_scene(scene, Path(data["path"]) if data.get("path") else None)
        self.clip_project = dict(data.get("project") or {})
        self.taunt_id = str(self.clip_project.pop("taunt", ""))
        self.rev += 1
        self.refresh()
        self._keep_recovery()
        if self._recovery_rev == self._state():
            file.unlink(missing_ok=True)

    def _confirm_discard(self) -> bool:
        if not self.unsaved():
            return True
        b = QMessageBox.StandardButton
        ans = QMessageBox.question(self, "Unsaved Changes", f"Save changes to \"{self.scene.name}\"?", b.Save | b.Discard | b.Cancel, b.Save)
        if ans == b.Save:
            if self.pending:
                self._key_pending()
            return self._save_scene()
        return ans == b.Discard

    def let_go(self) -> bool:
        """Before something else takes the place of the open scene: save or drop it. False when the user keeps it."""
        if not self.unsaved():
            return True
        self.showNormal() if self.isMinimized() else self.show()
        self.raise_()
        if not self._confirm_discard():
            return False
        self.pending.clear()
        self._saved_rev = self.rev
        self._drop_recovery()
        return True

    def holds_clip(self, clip: str) -> bool:
        return self._is_clip() and self.scene.get_active_hero().base["path"] == clip

    def _is_clip(self) -> bool:
        """An animation of a hero is open, to go back into the mod."""
        hero = self.scene.get_active_hero()
        return bool(hero and hero.base and self.studio_window and not self.taunt_id)

    def open_clip(self, scene: SceneDocument, asset: Any, project: dict[str, str]) -> bool:
        """Show an animation that clip_edit opened. False when the user keeps the scene that is open."""
        if not self.let_go():
            return False
        self.loaded_assets[scene.get_active_hero().asset_vpk_path] = asset
        self._start_scene(scene, None)
        self.clip_project = project
        self.viewport.set_view_preset("frame")
        self.statusBar().showMessage("Every key can be changed. \"Use in My Mod\" puts the result into your mod.", 8000)
        return True

    def _send_clip(self) -> bool:
        if not self._settle_pending():
            return False
        hero = self.scene.get_active_hero()
        try:
            entry = export_character_to_taunt_entry(self.scene, hero, self.loaded_assets.get(hero.asset_vpk_path), self.scene.name)
            name = self.studio_window.take_clip(hero.asset_vpk_path, entry, self.scene.to_dict(), self.clip_project)
            if not name:
                return False
            self.clip_project = self.studio_window.project_tag()
        except (ModError, OSError) as exc:
            QMessageBox.warning(self, "Not Saved", f"The animation could not be put into your mod.\n\n{exc}")
            return False
        if self.scene_file_path is None:
            self._saved_rev = self.rev
            self._drop_recovery()
        self.refresh()
        self.statusBar().showMessage(f"{hero.name}: {name} in your mod now plays this. {dmm.next_step()}{self._left_out()}", 9000)
        return True

    def _test_in_game(self) -> None:
        clip = self._is_clip()
        if not clip and not (self.taunt_id and self.studio_window):
            return
        model = self.scene.get_active_hero().asset_vpk_path
        if self._send_clip() if clip else self._save_taunt():
            hero = self.studio_window.game.hero(model)["id"]
            if not clip:
                t = next(t for t in self.manifest["taunts"] if t["id"] == self.taunt_id)
                have = [h["id"] for h in taunt_heroes.heroes_of(t, self.studio_window.game.heroes())]
                hero = hero if hero in have or not have else have[0]
            self.studio_window.test_from_editor(hero, taunts=not clip)

    def _show_animations(self) -> None:
        if self.studio_window:
            self.studio_window.show_animations()
        else:
            QMessageBox.information(self, "Hero Animations", "Open the Animation Editor from the modding studio to change a hero's animations.")

    def _new_scene(self) -> None:
        if self._confirm_discard():
            self._start_scene(create_empty_scene(), None)

    def _open_scene(self) -> None:
        if not self._confirm_discard():
            return
        path, _ = QFileDialog.getOpenFileName(self, "Open Taunt Scene", str(pipe.PROJECT_ROOT), "Deadlock Taunt Scene (*.dts);;JSON (*.json)")
        if not path:
            return
        try:
            scene = SceneDocument.load_from_file(Path(path))
        except (OSError, ValueError, KeyError, TypeError) as exc:
            QMessageBox.warning(self, "Open Scene", f"This file could not be read as a taunt scene.\n\n{exc}")
            return
        self._start_scene(scene, Path(path))

    def _save_scene(self, path: Path | None = None) -> bool:
        path = path or self.scene_file_path
        if path is None and self._is_clip():
            return self._send_clip()
        if path is None and self.taunt_id:
            return self._save_taunt()
        if path is None:
            return self._save_scene_as()
        if not self._settle_pending():
            return False
        try:
            self.scene.save_to_file(path)
        except OSError as exc:
            b = QMessageBox.StandardButton
            ans = QMessageBox.warning(self, "Not Saved", f"The scene could not be saved to\n{path}\n\n{exc}\n\nIt is still open. Save it somewhere else?", b.Save | b.Cancel, b.Save)
            return ans == b.Save and self._save_scene_as()
        self.scene_file_path = path
        self._saved_rev = self.rev
        self._drop_recovery()
        self.refresh()
        self.statusBar().showMessage(f"Saved {self.scene_file_path}", 3000)
        return True

    def _save_scene_as(self) -> bool:
        path, _ = QFileDialog.getSaveFileName(self, "Save Taunt Scene", str(pipe.PROJECT_ROOT / "my_taunt.dts"), "Deadlock Taunt Scene (*.dts)")
        if not path:
            return False
        return self._save_scene(Path(path))

    def _open_settings(self) -> None:
        dlg = SettingsDialog(self.manifest, self)
        if dlg.exec():
            self.asset_browser.load_catalog(self.deadlock_dir)

    def _open_taunt_wheel(self) -> None:
        self._ensure_assets()
        hero = self.scene.get_active_hero()
        asset = self.loaded_assets.get(hero.asset_vpk_path) if hero else None
        try:
            player = self.player()
        except RuntimeError:
            player = None
        dlg = TauntWheelDialog(self.manifest, self.scene, hero, asset, self, self.taunt_id, player, player)
        dlg.exec()
        self.manifest = dlg.manifest
        if not self._is_clip():
            self.taunt_id = dlg.added or self.taunt_id
            if dlg.added:
                if self.scene_file_path is None:
                    self._saved_rev = self.rev
                    self._drop_recovery()
                self.statusBar().showMessage(f"\"{self.scene.name}\" is on the taunt wheel. {self._in_mod()}{dmm.next_step()}{self._left_out()}", 9000)
        if self.taunt_id and self.taunt_id in dlg.new_sound and self.scene.audio:
            self._put_sound("Sound From the Taunt Wheel", None)
        self.refresh()
