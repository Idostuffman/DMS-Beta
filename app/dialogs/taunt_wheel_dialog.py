"""Deadlock Radial Taunt Wheel & VPK Mod Export Dialog."""

from __future__ import annotations

import copy
from typing import Any

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

import dmm
import modkit
from app import full_text, taunts as wheel
from app.dialogs.build_dialog import BuildDialog
from app.dialogs.taunt_heroes_dialog import TauntHeroesDialog
from app.dialogs.tf2_browser_dialog import TF2BrowserDialog
from app.icons import get_icon
from app.panels.outliner_panel import RadialWheelPreview
from app.scene_graph import SceneDocument, SceneObject
from app.theme import C
from app.universal_glb import LoadedAsset
from tools import taunt_game, taunt_heroes
from tools import taunt_studio_pipeline as pipe

_SOURCES = {"tf2_mdl": "TF2", "studio_3d": "Studio", "pose_creator": "Preset", "import_file": "Import"}


class TauntWheelDialog(QDialog):
    def __init__(
        self,
        manifest: dict[str, Any],
        scene: SceneDocument,
        active_obj: SceneObject | None,
        active_asset: LoadedAsset | None,
        parent=None,
        open_id: str = "",
        hero: dict[str, Any] | None = None,
        scene_hero: dict[str, Any] | None = None,
    ) -> None:
        """`hero`: who is on screen; the Cosmetic key is set for them, and a taunt that is added is theirs. `scene_hero`: who is in the scene."""
        super().__init__(parent)
        self.studio_window = getattr(parent, "studio_window", None)
        self.hero = hero or {"id": taunt_heroes.ABRAMS, "name": "Abrams"}
        self.scene_hero = scene_hero
        studio = self.studio_window or getattr(parent, "win", None)
        self.pics = getattr(studio, "pics", {})
        self.game = getattr(studio, "game", None)
        self.open_id = open_id
        self.new_sound: set[str] = set()
        self.manifest = manifest
        self.scene = scene
        self.active_obj = active_obj
        self.active_asset = active_asset
        self.added = ""
        self.setWindowTitle("Taunts")
        self.resize(900, 520)

        root = QHBoxLayout(self)

        left = QVBoxLayout()
        head = QLabel(f"Taunts in this mod. {self.hero['name']} plays the one with a star on the Cosmetic key.")
        head.setWordWrap(True)
        left.addWidget(head)
        self.list_taunts = QListWidget()
        full_text.wrap(self.list_taunts)
        self.list_taunts.currentRowChanged.connect(self._on_sel)
        left.addWidget(self.list_taunts, 1)

        btn_row = QHBoxLayout()
        b_add_scene = QPushButton("+ Add Current Scene")
        b_add_scene.setObjectName("AccentBtn")
        b_add_scene.clicked.connect(self._add_from_scene)
        b_add_tf2 = QPushButton("+ Add TF2 Taunt")
        b_add_tf2.clicked.connect(self._add_tf2)
        b_del = QPushButton("Remove")
        b_del.clicked.connect(self._remove)
        btn_row.addWidget(b_add_scene)
        btn_row.addWidget(b_add_tf2)
        b_snd = QPushButton("Sound")
        b_snd.setToolTip("Give the selected taunt a Team Fortress 2 sound")
        b_snd.clicked.connect(self._set_sound)
        b_up = QPushButton("Up")
        b_up.clicked.connect(lambda: self._move(-1))
        b_down = QPushButton("Down")
        b_down.clicked.connect(lambda: self._move(1))
        b_equip = QPushButton(" Use for the Cosmetic key")
        b_equip.setIcon(get_icon("star", C["accent"]))
        b_equip.setToolTip(f"{self.hero['name']} plays this taunt with the game's own Cosmetic key (Settings > Keybinds > Cosmetic)")
        b_equip.clicked.connect(self._equip)
        b_who = QPushButton("Choose heroes")
        b_who.setToolTip("Which heroes can play the selected taunt")
        b_who.clicked.connect(self._choose_heroes)
        for b in (b_snd, b_up, b_down, b_del):
            btn_row.addWidget(b)
        left.addLayout(btn_row)
        who_row = QHBoxLayout()
        who_row.addWidget(b_who)
        who_row.addWidget(b_equip)
        left.addLayout(who_row)
        slot_row = QHBoxLayout()
        slot_row.addWidget(QLabel("\"Taunts\" on the ping wheel:"))
        self.cmb_slot = QComboBox()
        self.cmb_slot.addItems(["Automatic: an empty slot, or slot 8", "I'll add \"Taunts\" in the game's settings", *[f"Slot {i}" + {1: " (top)", taunt_game.RESERVED_SLOT: " (bottom: reserved by the game)"}.get(i, "") for i in range(1, 9)]])
        self.cmb_slot.model().item(taunt_game.RESERVED_SLOT + 1).setEnabled(False)
        self.cmb_slot.setToolTip("The mod puts \"Taunts\" in this slot of your ping wheel, replacing the phrase that is there now.\nYou can change it any time in the game under Settings > Chat Wheel.")
        self.cmb_slot.setCurrentIndex(taunt_game.wheel_slot(manifest) + 1)
        self.cmb_slot.currentIndexChanged.connect(self._set_slot)
        slot_row.addWidget(self.cmb_slot, 1)
        left.addLayout(slot_row)
        self.lbl_how = QLabel()
        self.lbl_how.setObjectName("Dim")
        self.lbl_how.setWordWrap(True)
        left.addWidget(self.lbl_how)
        root.addLayout(left, 3)

        right = QVBoxLayout()
        self.wheel = RadialWheelPreview()
        right.addWidget(self.wheel)
        right.addStretch(1)

        b_build = QPushButton("Build taunts only")
        b_build.clicked.connect(lambda: self._run("build"))
        b_inst = QPushButton("Install to Deadlock")
        b_inst.setObjectName("GreenBtn")
        b_inst.clicked.connect(lambda: self._run("install"))
        b_zip = QPushButton("Export Share ZIP")
        b_zip.clicked.connect(lambda: self._run("export_zip"))
        b_close = QPushButton("Close")
        b_close.clicked.connect(self.accept)
        for b in (b_build, b_inst, b_zip, b_close):
            right.addWidget(b)
        if self.studio_window:
            b_build.hide()
            b_zip.hide()
            b_inst.setText(dmm.button().replace("&", "&&"))
            b_inst.setToolTip("Builds the mod that is open in the studio, with these taunts in it")
        root.addLayout(right, 2)

        self._refresh(0)

    def _heroes(self) -> list[dict[str, Any]]:
        """Everybody who can be played; nobody while Deadlock is not found."""
        try:
            self.game = self.game or modkit.Game(self.manifest)
            return self.game.heroes()
        except RuntimeError:
            return []

    def _refresh(self, sel: int = 0) -> None:
        taunts, heroes = self.manifest.get("taunts") or [], self._heroes()
        self.lbl_how.setText(taunt_game.how_to_play(self.manifest, heroes))
        self.list_taunts.clear()
        for t in taunts:
            it = QListWidgetItem(f"{t.get('title', t.get('id'))}   ({_SOURCES.get(t.get('source_type'), 'Studio')}{', sound' if t.get('audio_tf2_sources') or t.get('audio_import_path') else ', silent'})" + (f"\n{taunt_heroes.text(t, heroes)}" if heroes else ""))
            if t.get("id") == taunt_heroes.equipped(self.manifest, self.hero["id"]):
                it.setIcon(get_icon("star", C["accent"]))
            self.list_taunts.addItem(it)
        if 0 <= sel < len(taunts):
            self.list_taunts.setCurrentRow(sel)
        self.wheel.set_taunts(taunts, max(0, sel), taunt_game.wheel_slot(self.manifest))

    def _on_sel(self, row: int) -> None:
        self.wheel.set_taunts(self.manifest.get("taunts") or [], max(0, row), taunt_game.wheel_slot(self.manifest))

    def _equip(self) -> None:
        taunts = self.manifest.get("taunts") or []
        row = self.list_taunts.currentRow()
        if 0 <= row < len(taunts):
            t, name = taunts[row], self.hero["name"]
            if not taunt_heroes.is_for(t, self.hero["id"]):
                QMessageBox.information(self, "Not for This Hero", taunt_heroes.why_not(t, self.hero["id"])
                                        or f"\"{t.get('title') or t['id']}\" is not for {name}. Press \"Choose heroes\" first and tick {name}.")
                return
            taunt_heroes.equip(self.manifest, self.hero["id"], t["id"])
            self.manifest = pipe.save_manifest(self.manifest)
            self._refresh(row)

    def _choose_heroes(self) -> None:
        taunts, row, heroes = self.manifest.get("taunts") or [], self.list_taunts.currentRow(), self._heroes()
        if not 0 <= row < len(taunts):
            return
        if not heroes:
            QMessageBox.information(self, "Deadlock Not Found", "Deadlock was not found yet. Set its folder in Settings.")
            return
        d = TauntHeroesDialog(taunts[row], heroes, self.pics, self)
        if d.exec():
            taunts[row]["heroes"] = d.result_heroes
            self.manifest = pipe.save_manifest(self.manifest)
            self._refresh(row)

    def _set_slot(self, index: int) -> None:
        self.manifest["wheel_slot"] = index - 1
        self.manifest = pipe.save_manifest(self.manifest)
        self._on_sel(self.list_taunts.currentRow())

    def _add_from_scene(self) -> None:
        if not self.active_obj or self.active_obj.obj_type != "character":
            QMessageBox.information(self, "Select Character", "Select a character in the scene first.")
            return
        if not self.scene_hero:
            QMessageBox.information(self, "Not a Hero", "Taunts are for heroes you can play. Choose one of them in the Asset Browser first.")
            return
        title, ok = QInputDialog.getText(self, "Taunt Title", "Name for this taunt in the wheel:", text=self.scene.name)
        if not ok or not title.strip():
            return
        title, taunts = title.strip(), self.manifest.setdefault("taunts", [])
        same = [t for t in taunts if t.get("title") == title]
        old = next((t for t in same if t.get("id") == self.open_id), same[0] if same else None)
        if old and taunt_heroes.made_on(old) == self.scene_hero["id"]:
            if QMessageBox.question(self, "Update Taunt", f"\"{title}\" is already on the wheel. Replace its animation with this scene?") != QMessageBox.StandardButton.Yes:
                return
        if (to := wheel.whose(self, self.manifest, old["id"] if old else "", self.scene_hero, self._heroes)) is None:
            return
        entry = wheel.store(self.manifest, self.scene, self.active_asset, title, to[0], self.scene_hero["id"], to[1])
        self.manifest = pipe.save_manifest(self.manifest)
        self.added = entry["id"]
        self.scene.name = title
        self._refresh(taunts.index(entry))

    def _set_sound(self) -> None:
        taunts = self.manifest.get("taunts") or []
        row = self.list_taunts.currentRow()
        if not 0 <= row < len(taunts):
            return
        dlg = TF2BrowserDialog(self.manifest, sound_only=True, parent=self)
        if dlg.exec() and dlg.result_sound_spec:
            self.new_sound.add(taunts[row]["id"])
            for k in ("audio_import_path", "audio_start", "wheel_audio"):
                taunts[row].pop(k, None)
            if taunts[row].get("scene"):
                taunts[row]["scene"]["audio"] = None
            taunts[row]["audio_tf2_sources"] = [dlg.result_sound_spec]
            taunts[row]["audio_mode"] = "loop" if taunts[row].get("looping") else "once"
            self.manifest = pipe.save_manifest(self.manifest)
            self._refresh(row)

    def _move(self, step: int) -> None:
        taunts = self.manifest.get("taunts") or []
        row = self.list_taunts.currentRow()
        if 0 <= row < len(taunts) and 0 <= row + step < len(taunts):
            taunts[row], taunts[row + step] = taunts[row + step], taunts[row]
            self.manifest = pipe.save_manifest(self.manifest)
            self._refresh(row + step)

    def _add_tf2(self) -> None:
        dlg = TF2BrowserDialog(self.manifest, sound_only=False, parent=self)
        if dlg.exec() and dlg.result_taunt:
            t, hero = dlg.result_taunt, self.hero["id"]
            if why := taunt_heroes.why_not({**t, "hero": hero}, hero):
                QMessageBox.information(self, "For Another Hero", f"{why}\nIt is for Abrams now. \"Choose heroes\" changes that.")
                hero = taunt_heroes.ABRAMS
            self.manifest.setdefault("taunts", []).append({**t, "hero": hero, "heroes": [hero]})
            self.manifest = pipe.save_manifest(self.manifest)
            self._refresh(len(self.manifest["taunts"]) - 1)

    def _remove(self) -> None:
        taunts = self.manifest.get("taunts") or []
        if len(taunts) <= 1:
            QMessageBox.information(self, "Keep At Least One", "At least one taunt is required.")
            return
        row = self.list_taunts.currentRow()
        if 0 <= row < len(taunts):
            taunts.pop(row)
            self.manifest = pipe.save_manifest(self.manifest)
            self._refresh(max(0, row - 1))

    def _run(self, action: str) -> None:
        self.manifest = pipe.save_manifest(self.manifest)
        if self.studio_window:
            self.accept()
            QTimer.singleShot(0, self.studio_window.install_with_taunts)
            return
        dlg = BuildDialog(action, copy.deepcopy(self.manifest), self)
        dlg.exec()
