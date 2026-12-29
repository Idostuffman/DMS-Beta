"""Settings Dialog for Deadlock, Reduced CSDK, TF2, and Blender paths."""

from __future__ import annotations

import threading
from typing import Any

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from app import VERSION
from tools import cache_care, places
from tools import taunt_studio_pipeline as pipe


class _Later(QObject):
    """Brings a result from a thread to the window; dropped when the window is gone."""

    measured = Signal(object)


class SettingsDialog(QDialog):
    def __init__(self, manifest: dict[str, Any], parent=None, game: Any = None) -> None:
        super().__init__(parent)
        self.manifest, self.game = manifest, game
        self.setWindowTitle("Studio Paths & Settings")
        self.resize(860, 320)

        root = QVBoxLayout(self)
        grid = QGridLayout()
        self.edits: dict[str, QLineEdit] = {}
        self.badges: dict[str, QLabel] = {}

        rows = [
            ("deadlock_citadel_dir", "Deadlock (game\\citadel):", True),
            ("csdk_root_dir", "Reduced_CSDK_13 Root:", True),
            ("tf2_dir", "Team Fortress 2 (tf):", True),
            ("blender_exe", "Blender Executable (optional):", False),
            ("paint_exe", "Paint program (asked once):", False),
        ]
        paths = manifest.get("paths") or {}
        for r, (key, label, is_dir) in enumerate(rows):
            ed = QLineEdit(str(paths.get(key, "")))
            ed.textChanged.connect(self._refresh_health)
            b_browse = QPushButton("Browse")
            b_browse.clicked.connect(lambda _=False, k=key, d=is_dir: self._browse(k, d))
            badge = QLabel("")
            badge.setMinimumWidth(68)
            grid.addWidget(QLabel(label), r, 0)
            grid.addWidget(ed, r, 1)
            grid.addWidget(b_browse, r, 2)
            grid.addWidget(badge, r, 3)
            self.edits[key] = ed
            self.badges[key] = badge

        self.sp_slot = QSpinBox()
        self.sp_slot.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self.sp_slot.setRange(1, 99)
        self.sp_slot.setValue(int(manifest.get("vpk_slot", 50)))
        self.sp_slot.setToolTip("Your mod is installed as pakNN_dir.vpk with this number. When two mods change the same file, Deadlock uses the lower number.")
        grid.addWidget(QLabel("Mod slot (pak number):"), len(rows), 0)
        grid.addWidget(self.sp_slot, len(rows), 1)
        self.sp_cache = QSpinBox()
        self.sp_cache.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self.sp_cache.setRange(cache_care.SMALLEST_GB, cache_care.LARGEST_GB)
        self.sp_cache.setSuffix(" GB")
        self.sp_cache.setValue(cache_care.limit_gb(manifest))
        self.sp_cache.setToolTip("Copies of game files that make the studio fast. Above this size, what was used longest ago is cleared. Your mods and imports are not part of this.")
        grid.addWidget(QLabel("Working files, at most:"), len(rows) + 1, 0)
        grid.addWidget(self.sp_cache, len(rows) + 1, 1)
        self.b_clear = QPushButton("Clear Now")
        self.b_clear.setToolTip("Clears everything that was not used in the last minutes. It is made again when you need it, which takes a moment the first time.")
        self.b_clear.clicked.connect(self._clear)
        self.b_clear.setVisible(game is not None)
        grid.addWidget(self.b_clear, len(rows) + 1, 2)
        self.lbl_cache = QLabel("")
        grid.addWidget(self.lbl_cache, len(rows) + 1, 3)
        self.b_unused = QPushButton("Clear Files No Mod Uses")
        self.b_unused.setToolTip("Pictures, models, sounds and mods you once imported that none of your mods needs any more. They go to the recycle bin.")
        self.b_unused.clicked.connect(self._clear_unused)
        self.b_unused.setVisible(game is not None and hasattr(parent, "studio"))
        grid.addWidget(self.b_unused, len(rows) + 2, 1, 1, 2)
        self._later = _Later()
        self._later.measured.connect(self._measured)
        root.addLayout(grid)

        btns = QHBoxLayout()
        b_auto = QPushButton("Auto-Detect Paths")
        b_auto.clicked.connect(self._auto_detect)
        btns.addWidget(b_auto)
        if hasattr(parent, "open_setup"):
            b_setup = QPushButton("Check My Setup")
            b_setup.setToolTip("Shows what was found on this PC, what is missing, and how to get it")
            b_setup.clicked.connect(lambda: (self.reject(), parent.open_setup()))
            btns.addWidget(b_setup)
            b_tour = QPushButton("Show Me Around")
            b_tour.setToolTip("Four short notes on the most important buttons")
            b_tour.clicked.connect(lambda: (self.reject(), parent.show_tour(asked=True)))
            btns.addWidget(b_tour)
        if places.INSTALLED:
            b_old = QPushButton("Bring In Mods from an Older Studio")
            b_old.setToolTip("Copies the mods, taunts and imported files out of an older studio folder. The old folder stays as it is.")
            b_old.clicked.connect(self._older)
            btns.addWidget(b_old)
            b_mine = QPushButton("Show My Files")
            b_mine.setToolTip(f"Your mods and imported files are in {places.HOME}")
            b_mine.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(places.HOME))))
            btns.addWidget(b_mine)
            b_lic = QPushButton("Licences")
            b_lic.setToolTip(f"Version {VERSION}. The programs of other people that are inside, and their licences")
            b_lic.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(places.PROGRAM.parent / "licences"))))
            btns.addWidget(b_lic)
        btns.addStretch(1)
        b_cancel = QPushButton("Cancel")
        b_cancel.clicked.connect(self.reject)
        b_save = QPushButton("Save Settings")
        b_save.setObjectName("AccentBtn")
        b_save.clicked.connect(self._save)
        btns.addWidget(b_cancel)
        btns.addWidget(b_save)
        root.addLayout(btns)

        self._refresh_health()
        if game is not None:
            self._work("Measuring", lambda: cache_care.size(self._folder()))

    def _folder(self) -> Any:
        return self.game.cache.parent.parent

    def _work(self, text: str, job: Any) -> None:
        self.lbl_cache.setText(text)
        self.b_clear.setEnabled(False)
        later = self._later

        def run() -> None:
            try:
                out: Any = job()
            except Exception as exc:  # noqa: BLE001
                out = exc
            try:
                later.measured.emit(out)
            except RuntimeError:
                pass
        threading.Thread(target=run, daemon=True).start()

    def _measured(self, out: Any) -> None:
        self.lbl_cache.setText("Not all could be cleared" if isinstance(out, Exception) else f"{cache_care.in_words(out)} now")
        self.b_clear.setEnabled(True)

    def _clear(self) -> None:
        game, folder = self.game, self._folder()
        self._work("Clearing", lambda: cache_care.trim(folder, game.cache, 0, in_use=600)[0])

    def _clear_unused(self) -> None:
        import modkit
        import project_zip
        from app import mod_core as core
        try:
            found = project_zip.unused(self.parent().studio.texts())
        except OSError as exc:
            raise modkit.ModError(f"One of your projects could not be read, so nothing was cleared.\n({exc})") from None
        if not found:
            core.tell(self, "Nothing to clear", "Every imported file is used by one of your mods.")
            return
        names = "\n".join(f"{core.own_name(p.name)}{p.suffix}, {cache_care.in_words(n)}" for p, n in found[:12]) + (f"\nAnd {len(found) - 12} more." if len(found) > 12 else "")
        if core.ask(self, "Files no mod uses", f"{len(found)} file{'s are' if len(found) > 1 else ' is'} not used by any mod in your projects folder, by your taunts or by your accessories ({cache_care.in_words(sum(n for _p, n in found))}):\n\n{names}\n\n"
                    "If you keep a project in another folder, open it once before you clear, and check that nothing of it is in this list.", [("go", "Move them to the recycle bin")]) == "go":
            modkit.to_bin([p for p, _n in found])
            core.tell(self, "Done", f"{len(found)} file{'s are' if len(found) > 1 else ' is'} in the recycle bin.")

    def _older(self) -> None:
        from app import blender_window, move_window
        link, ed = getattr(self.parent(), "blender", None), getattr(self.parent(), "editor", None)
        if link:
            link.timer.stop()
        try:
            if move_window.pick(self):
                fresh = pipe.load_manifest()
                self.manifest.clear()
                self.manifest.update(fresh)
                if ed:
                    ed.manifest = pipe.load_manifest()
                if link:
                    link.notes = blender_window._notes()
                self.reject()
        finally:
            if link:
                link.timer.start()

    def _browse(self, key: str, is_dir: bool) -> None:
        cur = self.edits[key].text()
        if is_dir:
            res = QFileDialog.getExistingDirectory(self, "Select Folder", cur)
        else:
            res, _ = QFileDialog.getOpenFileName(self, "Select Executable", cur, "Executables (*.exe);;All Files (*)")
        if res:
            self.edits[key].setText(pipe.right_folder(key, res))

    def _auto_detect(self) -> None:
        detected = pipe.auto_detect_paths()
        for k, v in detected.items():
            if k in self.edits:
                self.edits[k].setText(v)
        self._refresh_health()

    def _refresh_health(self) -> None:
        temp_m = {"paths": {k: pipe.right_folder(k, ed.text().strip()) for k, ed in self.edits.items()}}
        health = pipe.check_paths_health(temp_m)
        checks = {"deadlock_citadel_dir": "deadlock_ok", "csdk_root_dir": "csdk_ok", "tf2_dir": "tf2_ok", "blender_exe": "blender_ok", "paint_exe": "paint_ok"}
        for k, lbl in self.badges.items():
            ok = health[checks[k]]
            if not ok and k in ("blender_exe", "paint_exe") and not self.edits[k].text().strip():
                lbl.setText("Not set")
                lbl.setStyleSheet("")
                continue
            lbl.setText("OK" if ok else "Missing")
            lbl.setStyleSheet("color: #4cc27a; font-weight: 700;" if ok else "color: #e06c6c; font-weight: 700;")

    def _save(self) -> None:
        self.manifest.setdefault("paths", {}).update({k: pipe.right_folder(k, ed.text().strip()) for k, ed in self.edits.items()})
        self.manifest["vpk_slot"] = self.sp_slot.value()
        if self.sp_cache.value() != cache_care.limit_gb(self.manifest):
            self.manifest["cache_gb"] = self.sp_cache.value()
        pipe.save_manifest(self.manifest)
        self.accept()
