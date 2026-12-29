"""TF2 Class Taunts & Voicelines Browser Dialog."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QImage, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

import other_games
import source1
from app import full_text
from app.icons import get_icon
from app.theme import C
from tools import taunt_studio_pipeline as pipe


class TF2BrowserDialog(QDialog):
    def __init__(self, manifest: dict[str, Any], sound_only: bool = False, parent=None) -> None:
        super().__init__(parent)
        self.manifest = manifest
        self.sound_only = sound_only
        self.result_taunt: dict[str, Any] | None = None
        self.result_sound_spec: str | None = None
        self.setWindowTitle("TF2 Sound Picker" if sound_only else "Import Taunt from Team Fortress 2")
        self.resize(740, 520)

        root = QVBoxLayout(self)
        tf2_dir = manifest.get("paths", {}).get("tf2_dir", "")

        if not sound_only:
            top = QHBoxLayout()
            top.addWidget(QLabel("TF2 Class:"))
            self.cmb_class = QComboBox()
            for c in pipe.list_tf2_classes(tf2_dir):
                self.cmb_class.addItem(c["label"], c["mdl"])
            self.cmb_class.currentIndexChanged.connect(self._load_anims)
            top.addWidget(self.cmb_class, 1)

            self.ed_anim_filter = QLineEdit()
            self.ed_anim_filter.setPlaceholderText("Filter animations (e.g. taunt, russian, laugh)")
            self.ed_anim_filter.textChanged.connect(self._filter_anims)
            top.addWidget(self.ed_anim_filter, 1)
            root.addLayout(top)

            self.list_anims = QListWidget()
            self.list_anims.setIconSize(QSize(24, 24))
            full_text.wrap(self.list_anims)
            self.list_anims.currentRowChanged.connect(self._on_anim_selected)
            root.addWidget(self.list_anims, 2)

        snd_row = QHBoxLayout()
        snd_row.addWidget(QLabel("Optional TF2 Sound:" if not sound_only else "Search TF2 Sounds:"))
        self.ed_snd_q = QLineEdit("laugh" if not sound_only else "")
        self.ed_snd_q.setPlaceholderText("Search e.g. heavy_laugh, cossack, taunt")
        b_search = QPushButton("Search Sounds")
        b_search.clicked.connect(self._load_sounds)
        snd_row.addWidget(self.ed_snd_q, 1)
        snd_row.addWidget(b_search)
        root.addLayout(snd_row)

        self.list_sounds = QListWidget()
        full_text.wrap(self.list_sounds)
        root.addWidget(self.list_sounds, 1)

        if not sound_only:
            cfg = QHBoxLayout()
            self.ed_title = QLineEdit()
            self.ed_title.setPlaceholderText("Taunt Title")
            self.chk_loop = QCheckBox("Looping")
            self.chk_hide = QCheckBox("Hide Gun & Book")
            self.chk_hide.setChecked(True)
            cfg.addWidget(QLabel("Title:"))
            cfg.addWidget(self.ed_title, 1)
            cfg.addWidget(self.chk_loop)
            cfg.addWidget(self.chk_hide)
            root.addLayout(cfg)

        btns = QHBoxLayout()
        btns.addStretch(1)
        b_cancel = QPushButton("Cancel")
        b_cancel.clicked.connect(self.reject)
        b_ok = QPushButton("Select Sound" if sound_only else "Add TF2 Taunt")
        b_ok.setObjectName("AccentBtn")
        b_ok.clicked.connect(self._accept)
        btns.addWidget(b_cancel)
        btns.addWidget(b_ok)
        root.addLayout(btns)

        self._all_anims: list[dict[str, Any]] = []
        self._tf2_icons: dict[str, QIcon] = {}
        if not sound_only and self.cmb_class.count() > 0:
            self._load_anims()
        self._load_sounds()

    def _load_anims(self) -> None:
        tf2_dir = self.manifest.get("paths", {}).get("tf2_dir", "")
        mdl = self.cmb_class.currentData()
        if not mdl:
            return
        self._all_anims = pipe.list_tf2_anims(tf2_dir, mdl)
        self._filter_anims()

    def _taunt_icon(self, who: str, anim_name: str) -> QIcon | None:
        tf2_dir = self.manifest.get("paths", {}).get("tf2_dir", "")
        got = other_games.tf2_taunt_icons(tf2_dir)
        if not got or not who:
            return None
        files, matcher = got
        vtf = matcher(who, anim_name)
        if not vtf:
            return None
        if vtf not in self._tf2_icons:
            try:
                raw = files.read(vtf)
                if not raw:
                    return None
                im = source1.picture(raw).convert("RGBA")
                im.thumbnail((48, 48))
                qim = QImage(im.tobytes(), im.width, im.height, im.width * 4, QImage.Format.Format_RGBA8888).copy()
                self._tf2_icons[vtf] = QIcon(QPixmap.fromImage(qim))
            except Exception:  # noqa: BLE001
                return None
        return self._tf2_icons.get(vtf)

    def _filter_anims(self) -> None:
        q = self.ed_anim_filter.text().strip().lower()
        mdl = str(self.cmb_class.currentData() or "")
        who = Path(mdl).stem.removesuffix("_workshop_animations").removesuffix("_animations").lower()
        if who == "demo":
            who = "demoman"
        self.list_anims.clear()
        for a in self._all_anims:
            if q and q not in a["name"].lower():
                continue
            it = QListWidgetItem(f"{a['name']}   ({a['frames']}f @ {a['fps']}fps, {a['duration']}s)")
            icon = (self._taunt_icon(who, a["name"]) if a["is_taunt"] else None) or get_icon("star" if a["is_taunt"] else "play", C["accent"] if a["is_taunt"] else C["dim"])
            it.setIcon(icon)
            it.setToolTip("Taunt" if a["is_taunt"] else "Animation")
            it.setData(Qt.ItemDataRole.UserRole, a)
            self.list_anims.addItem(it)
        if self.list_anims.count() > 0:
            self.list_anims.setCurrentRow(0)

    def _on_anim_selected(self, row: int) -> None:
        if row < 0:
            return
        it = self.list_anims.item(row)
        a = it.data(Qt.ItemDataRole.UserRole)
        clean = a["name"].lstrip("@").replace("taunt_", "").replace("_", " ").title()
        self.ed_title.setText(clean)
        self.chk_loop.setChecked(any(k in a["name"].lower() for k in ("russian", "kazotsky", "conga", "mannrobics", "loop")))

    def _load_sounds(self) -> None:
        tf2_dir = self.manifest.get("paths", {}).get("tf2_dir", "")
        q = self.ed_snd_q.text().strip()
        self.list_sounds.clear()
        if not self.sound_only:
            none_it = QListWidgetItem("(No Sound)")
            none_it.setData(Qt.ItemDataRole.UserRole, "")
            self.list_sounds.addItem(none_it)
        for s in pipe.list_tf2_sounds(tf2_dir, q):
            it = QListWidgetItem(s["label"])
            it.setData(Qt.ItemDataRole.UserRole, s["id"])
            self.list_sounds.addItem(it)
        if self.list_sounds.count() > 0:
            self.list_sounds.setCurrentRow(0)

    def _accept(self) -> None:
        snd_it = self.list_sounds.currentItem()
        snd_spec = snd_it.data(Qt.ItemDataRole.UserRole) if snd_it else ""
        if self.sound_only:
            if not snd_spec:
                QMessageBox.information(self, "Select Sound", "Please choose a TF2 sound from the list.")
                return
            self.result_sound_spec = snd_spec
            self.accept()
            return

        anim_it = self.list_anims.currentItem()
        if not anim_it:
            QMessageBox.information(self, "Select Animation", "Please choose a TF2 animation.")
            return
        anim = anim_it.data(Qt.ItemDataRole.UserRole)
        title = self.ed_title.text().strip() or anim["name"].lstrip("@")
        tid = re.sub(r"[^a-z0-9_]+", "_", title.lower()).strip("_") or "tf2_taunt"
        looping = self.chk_loop.isChecked()
        self.result_taunt = {
            "id": tid,
            "title": title,
            "subtitle": "Looping" if looping else "One-Shot",
            "badge": "TF2",
            "looping": looping,
            "duration": max(0.5, float(anim["duration"])),
            "fps": int(round(float(anim["fps"]))),
            "hide_props": self.chk_hide.isChecked(),
            "camera_distance": 75.0,
            "source_type": "tf2_mdl",
            "tf2_mdl": self.cmb_class.currentData(),
            "tf2_anim": anim["name"],
            "add_laugh_jaw": "laugh" in anim["name"].lower(),
            "audio_mode": ("loop" if looping else "once") if snd_spec else "none",
            "audio_tf2_sources": [snd_spec] if snd_spec else [],
            "audio_volume": 0.9,
        }
        self.accept()
