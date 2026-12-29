"""Clean Deadlock Asset Browser: Characters (Switch Hero), Weapons, Hats, Accessories, Props, & Animations."""

from __future__ import annotations

import threading

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app import full_text
from app.icons import get_icon
from app.theme import C
from tools import asset_catalog, pose_library


class AssetBrowserPanel(QWidget):
    switch_hero_clicked = Signal(str, str)
    spawn_asset_clicked = Signal(str, str, str)
    apply_template_clicked = Signal(str)
    apply_pose_clicked = Signal(str)
    import_tf2_clicked = Signal()
    import_file_clicked = Signal()
    _read = Signal(object, list, str)

    CATEGORIES = [
        ("Characters", "hero"),
        ("Weapons", "weapon"),
        ("Hats & Cosmetics", "hat"),
        ("Accessories", "attach"),
        ("Props", "prop"),
        ("Animations", "run"),
    ]

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(6)

        self._all_entries: list[asset_catalog.AssetEntry] = []
        self._active_cat: str = "Characters"
        self._error = ""
        self._folder: str | None = None
        self._todo = False
        self._read.connect(self._on_read)

        cat_grid = QGridLayout()
        cat_grid.setSpacing(4)
        self._cat_btns: dict[str, QPushButton] = {}
        for idx, (cat, ic) in enumerate(self.CATEGORIES):
            b = QPushButton(cat.replace("Hats & Cosmetics", "Hats"))
            b.setIcon(get_icon(ic, C["text"]))
            b.setCheckable(True)
            b.setChecked(cat == self._active_cat)
            b.setToolTip(cat)
            b.clicked.connect(lambda _=False, c=cat: self._select_cat(c))
            cat_grid.addWidget(b, idx // 3, idx % 3)
            self._cat_btns[cat] = b
        root.addLayout(cat_grid)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Search Deadlock assets")
        self.search_edit.textChanged.connect(self._filter_list)
        root.addWidget(self.search_edit)

        self.lbl_count = QLabel("")
        self.lbl_count.setObjectName("Dim")
        root.addWidget(self.lbl_count)

        self.asset_list = QListWidget()
        full_text.wrap(self.asset_list)
        self.asset_list.setIconSize(QSize(16, 16))
        self.asset_list.itemDoubleClicked.connect(lambda _it: self._on_primary_action())
        root.addWidget(self.asset_list, 1)


        self.btn_primary = QPushButton("Switch Active Hero")
        self.btn_primary.setObjectName("PrimaryBtn")
        self.btn_primary.clicked.connect(self._on_primary_action)
        root.addWidget(self.btn_primary)

        self.equip_row = QWidget()
        el = QHBoxLayout(self.equip_row)
        el.setContentsMargins(0, 0, 0, 0)
        el.setSpacing(4)
        b_eq = QPushButton("Equip / Wear")
        b_eq.clicked.connect(self._on_equip_smart)
        b_hl = QPushButton("Hand L")
        b_hl.clicked.connect(lambda: self._emit_spawn("hand_L"))
        b_hd = QPushButton("Head")
        b_hd.clicked.connect(lambda: self._emit_spawn("head"))
        el.addWidget(b_eq, 1); el.addWidget(b_hl); el.addWidget(b_hd)
        root.addWidget(self.equip_row)

        self.anim_row = QWidget()
        al = QHBoxLayout(self.anim_row)
        al.setContentsMargins(0, 0, 0, 0)
        al.setSpacing(4)
        b_tf2 = QPushButton("TF2 Taunts")
        b_tf2.clicked.connect(self.import_tf2_clicked)
        b_file = QPushButton("Import File")
        b_file.clicked.connect(self.import_file_clicked)
        al.addWidget(b_tf2); al.addWidget(b_file)
        root.addWidget(self.anim_row)

        self._update_action_bar()

    def load_catalog(self, deadlock_dir: str | None = None) -> None:
        self._folder, self._todo = deadlock_dir, True
        if self.isVisible():
            self._read_catalog()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self._todo:
            self._read_catalog()

    def _read_catalog(self) -> None:
        folder, self._todo = self._folder, False
        self._all_entries, self._error = [], "Reading the list of models"
        self._filter_list()

        def work() -> None:
            entries, wrong = [], ""
            try:
                entries = asset_catalog.scan_deadlock_assets(folder)
            except Exception as exc:
                wrong = str(exc)
            try:
                self._read.emit(folder, entries, wrong)
            except RuntimeError:
                pass

        threading.Thread(target=work, daemon=True).start()

    def _on_read(self, folder: str | None, entries: list[asset_catalog.AssetEntry], wrong: str) -> None:
        if folder == self._folder:
            self._all_entries, self._error = entries, wrong
            self._filter_list()

    def _select_cat(self, cat: str) -> None:
        self._active_cat = cat
        for c, b in self._cat_btns.items():
            b.setChecked(c == cat)
        self._update_action_bar()
        self._filter_list()

    def _update_action_bar(self) -> None:
        if self._active_cat == "Characters":
            self.btn_primary.setText("Switch Active Hero")
            self.equip_row.setVisible(False)
            self.anim_row.setVisible(False)
        elif self._active_cat == "Animations":
            self.btn_primary.setText("Apply to Hero")
            self.equip_row.setVisible(False)
            self.anim_row.setVisible(True)
        else:
            self.btn_primary.setText("Add to Scene (Free Object)")
            self.equip_row.setVisible(True)
            self.anim_row.setVisible(False)

    def _filter_list(self) -> None:
        q = self.search_edit.text().strip().lower()
        self.asset_list.clear()

        if self._active_cat == "Animations":
            for tname in pose_library.TEMPLATES:
                if q and q not in tname.lower():
                    continue
                it = QListWidgetItem(f"{tname}  (Animation)")
                it.setIcon(get_icon("play", C["accent"]))
                it.setData(Qt.ItemDataRole.UserRole, ("template", tname))
                self.asset_list.addItem(it)
            for pname in pose_library.STAMPS:
                if q and q not in pname.lower():
                    continue
                it = QListWidgetItem(f"{pname}  (Pose)")
                it.setIcon(get_icon("pose", C["dim"]))
                it.setData(Qt.ItemDataRole.UserRole, ("pose", pname))
                self.asset_list.addItem(it)
            self.lbl_count.setText(f"{self.asset_list.count()} animations & poses")
            return

        icon_name = dict(self.CATEGORIES).get(self._active_cat, "prop")
        shown = 0
        for entry in self._all_entries:
            if entry.category != self._active_cat:
                continue
            if q and q not in entry.name.lower() and q not in entry.hero_group.lower():
                continue
            col = "#56c278" if entry.is_cached() else C["dim"]
            sub = "" if self._active_cat == "Characters" else f"  •  {entry.hero_group}"
            it = QListWidgetItem(f"{entry.name}{sub}")
            it.setIcon(get_icon(icon_name, col))
            it.setToolTip(entry.vpk_path)
            it.setData(Qt.ItemDataRole.UserRole, entry)
            self.asset_list.addItem(it)
            shown += 1
            if shown >= 250:
                break
        self.lbl_count.setText(self._error or f"{shown} {self._active_cat.lower()}")
        self.lbl_count.setWordWrap(True)

    def _on_primary_action(self) -> None:
        it = self.asset_list.currentItem()
        if not it:
            return
        data = it.data(Qt.ItemDataRole.UserRole)
        if isinstance(data, tuple):
            if data[0] == "template":
                self.apply_template_clicked.emit(data[1])
            else:
                self.apply_pose_clicked.emit(data[1])
            return
        entry: asset_catalog.AssetEntry = data
        if entry.category == "Characters":
            self.switch_hero_clicked.emit(entry.vpk_path, entry.name)
        else:
            self.spawn_asset_clicked.emit(entry.vpk_path, entry.category, "")

    def _on_equip_smart(self) -> None:
        it = self.asset_list.currentItem()
        if not it or isinstance(it.data(Qt.ItemDataRole.UserRole), tuple):
            return
        entry: asset_catalog.AssetEntry = it.data(Qt.ItemDataRole.UserRole)
        bone = "head" if entry.category == "Hats & Cosmetics" else "hand_R"
        self.spawn_asset_clicked.emit(entry.vpk_path, entry.category, bone)

    def _emit_spawn(self, bone: str) -> None:
        it = self.asset_list.currentItem()
        if not it or isinstance(it.data(Qt.ItemDataRole.UserRole), tuple):
            return
        entry: asset_catalog.AssetEntry = it.data(Qt.ItemDataRole.UserRole)
        self.spawn_asset_clicked.emit(entry.vpk_path, entry.category, bone)
