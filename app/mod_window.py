"""Deadlock Modding Studio's main window: pick a hero, change it, build one mod and install it."""

from __future__ import annotations

import copy
import sys
from pathlib import Path
from typing import Any

from PySide6.QtCore import QRect, QSize, QTimer, Qt
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QHBoxLayout, QLabel, QLineEdit, QListWidget, QMainWindow, QMenu, QProgressBar, QSplitter, QStackedWidget, QToolButton, QVBoxLayout, QWidget,
)

import copy_look
import dmm
import modkit
import repair
import sandbox
from app import blender_window, format_window, full_text, games_window, mod_core as core, mode, recovery, setup_window
from app.accessory_window import AccessoryWindow
from app.copy_window import CopyLook
from app.dialogs.settings_dialog import SettingsDialog
from app.game_test import GameTest
from app.hud_window import HudWindow
from app.text_window import TextWindow
from app.icons import app_icon, get_icon
from app.map_light_window import MapLightWindow, outdated
from app.mod_effects import EffectsPage
from app.mod_library import LibraryWindow
from app.mod_pages import ModelsPage, SkinsPage
from app.mod_page_animations import AnimationsPage
from app.mod_page_taunts import TauntsPage
from app.mod_pages_more import FilesPage, PicturesPage
from app.mod_preview import Look, Preview
from app.mod_sounds import SoundsPage
from app.mod_widgets import PATH, button, label, open_size, PathList, row, scroll, thumb
from app.mod_window_base import FAILED
from app.mod_window_build import BuildPart
from app.mod_window_files import FilesPart
from app.mod_window_project import ProjectPart
from app.paint_link import PaintLink
from app.photo_window import PhotoWindow
from app.publish_window import PublishWindow
from app.setup_window import SetupWindow
from app.start_window import Guide, StartWindow
from app.theme import C
from app.tour import Tour, of_page, seen as tour_seen
from app.widgets import SegmentedToggle
from app.world_window import WorldWindow
from modkit import ModError
from tools import map_light, setup_check, taunt_studio_pipeline as pipe

PAGES = (("skins", "Skins", "palette", SkinsPage), ("models", "Body and\nclothes", "cube", ModelsPage), ("animations", "Animations", "run", AnimationsPage),
         ("effects", "Effects", "sparkle", EffectsPage), ("sounds", "Sounds", "speaker", SoundsPage), ("pictures", "Icons and\nportraits", "picture", PicturesPage), ("taunts", "Taunts", "smile", TauntsPage),
         ("files", "Add\nanother\nmod", "folder", FilesPage))
HEROES = "Heroes"


class StatusLine(QLabel):
    """The text at the bottom: as many lines as it needs, so that nothing is cut off."""

    def __init__(self) -> None:
        super().__init__()
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setWordWrap(True)
        self.setMinimumWidth(1)

    def sizeHint(self) -> QSize:  # noqa: N802
        room = self.fontMetrics().boundingRect(QRect(0, 0, max(self.width() - 4, 200), 9999), int(Qt.TextFlag.TextWordWrap), self.text() or "X")
        return QSize(200, room.height() + 4)

    def setText(self, text: str) -> None:  # noqa: N802
        super().setText(text)
        self._fit()

    def resizeEvent(self, e: Any) -> None:  # noqa: N802
        super().resizeEvent(e)
        self._fit()

    def _fit(self) -> None:
        if (high := self.sizeHint().height()) != self.minimumHeight():
            self.setFixedHeight(high)


class ModWindow(ProjectPart, FilesPart, BuildPart, QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setAcceptDrops(True)
        self.setMinimumSize(1024, 530)
        open_size(self, 1500, 900)
        self.game: core.SafeGame | None = None
        self.hero: dict[str, Any] | None = None
        self.pics: dict[str, QIcon] = {}
        self.editor: Any = None
        self.library: LibraryWindow | None = None
        self.accessories: AccessoryWindow | None = None
        self.shops, self.games = games_window.Shops(self), None
        self.hud: HudWindow | None = None
        self.world: WorldWindow | None = None
        self.text_win: TextWindow | None = None
        self.map_light: MapLightWindow | None = None
        self.jobs = core.Jobs(self)
        self.jobs.on_error = self.error
        self.jobs.busy_changed.connect(self._show_busy)
        self.studio = core.Studio(self)
        self.jobs.owner, self.jobs.hand_over = self.project_tag, self._hand_over
        self.tour: Tour | None = None
        self._taunt_list: tuple[Any, list[dict[str, Any]]] = (None, [])
        self._taunts_row = self._asked_recovery = self._looked = self._start_after = False
        self._moved = ""
        self._open = True
        self._in_game: list[dict[str, Any]] | None = None
        self._loads = True
        self._state = ""
        self._state_soon = QTimer(self, singleShot=True, interval=300)
        self._state_soon.timeout.connect(self._find_state)
        self.studio.on_error = self.error
        self.tester = GameTest(self)
        self.tester.said.connect(self._test_says)
        self.tester.done.connect(self._test_done)
        self._install_hook()
        self.blender = blender_window.BlenderLink(self)
        self._build_ui()
        self.studio.changed.connect(self._on_change)
        self.paint = PaintLink(self)
        self.studio.title_changed.connect(self._show_title)
        for keys, fn in (("Ctrl+S", self.save), ("Ctrl+O", self.open_project), ("Ctrl+N", self.new_project), ("Ctrl+B", lambda: self.build("install")), ("Ctrl+T", self.test_in_game),
                         ("Ctrl+Z", self.undo), ("Ctrl+Y", self.redo), ("Ctrl+Shift+Z", self.redo)):
            QShortcut(QKeySequence(keys), self).activated.connect(fn)
        self._open_last()
        QTimer.singleShot(0, self.connect_game)

    def _install_hook(self) -> None:
        """An error inside a button's code ends up here instead of in a console nobody sees."""
        def hook(kind: Any, exc: BaseException, _tb: Any) -> None:
            if issubclass(kind, KeyboardInterrupt):
                sys.__excepthook__(kind, exc, _tb)
            else:
                self.error(exc)
        sys.excepthook = hook


    def _build_ui(self) -> None:
        root = QWidget()
        lay = QVBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        top = QWidget(objectName="TransportBar")
        t = QHBoxLayout(top)
        t.setContentsMargins(6, 6, 6, 6)
        t.setSpacing(3)
        b_start = button(" Start", self.open_start, "What do you want to make?")
        b_start.setIcon(app_icon())
        t.addWidget(b_start)
        self.ed_name = QLineEdit(maxLength=60, placeholderText="Name of your mod")
        self.ed_name.setToolTip("The name of your mod. Click to change it.")
        self.ed_name.setMinimumWidth(110)
        self.ed_name.setMaximumWidth(230)
        self.ed_name.editingFinished.connect(self._rename)
        t.addWidget(self.ed_name, 100)
        b_new = button("New", self.new_project, "Start another mod (Ctrl+N)")
        t.addWidget(b_new)
        b_open = button("Open", self.open_project, "Open a mod you made earlier (Ctrl+O)")
        t.addWidget(b_open)
        self.lbl_saved = label(dim=True, wrap=False)
        self.lbl_saved.setToolTip("Everything is saved by itself")
        t.addWidget(self.lbl_saved)
        t.addStretch(1)
        b_library = button(" Mod Library", self.open_library, "All mods in Deadlock: turn them on and off, and choose which one wins")
        b_library.setIcon(get_icon("folder", C["text"]))
        t.addWidget(b_library)
        self.sw_mode = SegmentedToggle([("simple", "Simple", None), ("advanced", "Advanced", None)])
        self.sw_mode.setToolTip("Simple shows what most mods need, with short explanations. Advanced shows everything. Your mods stay the same.")
        self.sw_mode.setCurrent("simple" if mode.simple() else "advanced")
        self.sw_mode.changed.connect(lambda k: mode.choose(k == "simple"))
        mode.changed.connect(self._mode_changed)
        t.addWidget(self.sw_mode)
        b_settings = button(" Settings", self.open_settings, "Where Deadlock and the tools are")
        b_settings.setIcon(get_icon("settings", C["text"]))
        t.addWidget(b_settings)
        h = max(w.sizeHint().height() for w in (b_start, self.ed_name, b_new, b_open, b_library, b_settings))
        for w in (b_start, self.ed_name, b_new, b_open, b_library, b_settings, self.sw_mode, *self.sw_mode._buttons.values()):
            w.setFixedHeight(h)
        lay.addWidget(top)

        heroes = QWidget(objectName="PanelBody")
        h = QVBoxLayout(heroes)
        h.setContentsMargins(6, 6, 6, 6)
        self.cmb_kind = full_text.FitCombo()
        self.cmb_kind.addItems([HEROES, *modkit.OBJECT_GROUPS])
        self.cmb_kind.setToolTip("What to change: heroes, or troopers, items and other objects")
        self.cmb_kind.currentTextChanged.connect(lambda _t: self._fill_heroes())
        h.addWidget(self.cmb_kind)
        self.lbl_kind = label("Scenery is often built into the map itself. Such pieces keep their look in the game.", dim=True)
        self.lbl_kind.hide()
        h.addWidget(self.lbl_kind)
        self.ed_hero = QLineEdit(placeholderText="Search", clearButtonEnabled=True)
        self.ed_hero.textChanged.connect(self._filter_heroes)
        h.addWidget(self.ed_hero)
        self.heroes = PathList(QSize(38, 46))
        self.heroes.chosen.connect(self._hero_chosen)
        h.addWidget(self.heroes, 1)
        h.addWidget(button("Bring in from\nother games", lambda: self.open_games(), "Things to wear, weapons, characters, animations, sounds and pictures of other games on this PC"))
        h.addWidget(mode.advanced(button("Open in Blender", lambda: blender_window.open_hero(self), "Change the body, the guns or the animations there. Every save comes back by itself.")))
        h.addWidget(mode.advanced(button("For another program", lambda: format_window.open_hero(self), "The hero as an FBX, GLB or SMD file, for Maya, Cascadeur, Unity and others. Drop it here again when you have changed it.")))
        heroes.setMinimumWidth(150)

        self.preview = Preview(self.studio, self.jobs, self)
        self.preview.b_photo.clicked.connect(lambda _=False: self.open_photos())
        self.preview.material_picked.connect(self._part_clicked)

        split = QSplitter(Qt.Orientation.Horizontal)
        split.addWidget(heroes)
        split.addWidget(self.preview)
        split.setStretchFactor(1, 1)
        split.setSizes([190, 900])
        split.setChildrenCollapsible(False)
        left = self.left = QSplitter(Qt.Orientation.Vertical)
        upper = QWidget()
        up = QVBoxLayout(upper)
        up.setContentsMargins(0, 0, 0, 0)
        up.setSpacing(4)
        up.addWidget(self.blender.bar)
        up.addWidget(self.blender.card)
        up.addWidget(split, 1)
        left.addWidget(upper)
        left.addWidget(self._changes_ui())
        left.setStretchFactor(0, 1)
        left.setSizes([640, 195])
        left.setChildrenCollapsible(False)

        rail = QWidget(objectName="RailBar")
        rail.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        rail.setFixedWidth(78)
        r = QVBoxLayout(rail)
        r.setContentsMargins(0, 0, 0, 6)
        r.setSpacing(2)
        self.stack = QStackedWidget()
        self.areas: dict[str, Any] = {}
        self.pages: dict[str, Any] = {}
        self.tabs: dict[str, QToolButton] = {}
        group = QButtonGroup(self)
        for key, name, icon, cls in PAGES:
            b = QToolButton(text=name, checkable=True, objectName="RailBtn")
            b.setIcon(get_icon(icon, C["text"], C["accent"]))
            b.setIconSize(QSize(22, 22))
            b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            b.setFixedSize(78, 54 + 12 * name.count("\n"))
            b.clicked.connect(lambda _=False, k=key: self.show_page(k))
            group.addButton(b)
            r.addWidget(b)
            page = cls(self)
            self.areas[key] = scroll(page)
            self.stack.addWidget(self.areas[key])
            self.pages[key], self.tabs[key] = page, b
        for name, icon, fn, tip in (("HUD", "sliders", self.open_hud, "Health bar, crosshair, minimap, colours and fonts of the game's screen"),
                                    ("Text", "text", self.open_text, "Edit hero names, lore, loading screens, main menu, item text, and any text in the game"),
                                    ("Map", "light", lambda: self._map_menu().exec(self.b_map.mapToGlobal(self.b_map.rect().topLeft())), "Light and sky of the maps, posters and signs")):
            b = QToolButton(text=name, objectName="RailBtn", toolTip=tip)
            b.setIcon(get_icon(icon, C["text"], C["accent"]))
            b.setIconSize(QSize(22, 22))
            b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            b.setFixedSize(78, 54)
            b.clicked.connect(lambda _=False, fn=fn: fn())
            r.addWidget(b)
            self.b_map = b
        r.addStretch(1)
        right = QWidget()
        rl = QHBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(0)
        area = self.rail = scroll(rail)
        area.setFixedWidth(78)
        area.verticalScrollBar().setStyleSheet("QScrollBar:vertical { width: 6px; }")
        rl.addWidget(area)
        side_w = QWidget(objectName="PanelBody")
        side_w.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        side = QVBoxLayout(side_w)
        side.setContentsMargins(0, 0, 0, 0)
        side.setSpacing(0)
        self.guide = Guide(self)
        side.addWidget(self.guide)
        side.addWidget(self.stack, 1)
        rl.addWidget(side_w, 1)
        right.setMinimumWidth(441)
        main = QSplitter(Qt.Orientation.Horizontal)
        main.addWidget(left)
        main.addWidget(right)
        main.setStretchFactor(0, 1)
        main.setSizes([1030, 470])
        main.setChildrenCollapsible(False)
        lay.addWidget(main, 1)
        self.setCentralWidget(root)

        self.lbl_status = StatusLine()
        self.bar = QProgressBar(textVisible=False)
        self.bar.setRange(0, 0)
        self.bar.setFixedSize(110, 8)
        self.bar.setStyleSheet(f"QProgressBar {{ background: {C['list']}; border: none; }} QProgressBar::chunk {{ background: {C['accent']}; }}")
        self.bar.hide()
        self.statusBar().addWidget(self.lbl_status, 1)
        self.statusBar().addPermanentWidget(self.bar)
        self.page = "skins"
        self.show_page("skins")

    def _changes_ui(self) -> QWidget:
        w = QWidget(objectName="PanelBody")
        w.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        lay = QHBoxLayout(w)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(10)
        col = QVBoxLayout()
        col.setSpacing(4)
        self.lbl_changes = label("Changes in this mod")
        self.lbl_changes.setStyleSheet("font-weight: 600;")
        self.b_remove = button("Remove", self._remove_change, "Take the selected change out of the mod")
        self.b_undo = button(" Undo", self.undo, "Take back your last change (Ctrl+Z)")
        self.b_undo.setIcon(get_icon("undo", C["text"]))
        self.b_redo = button(" Redo", self.redo, "Do it again (Ctrl+Y)")
        self.b_redo.setIcon(get_icon("redo", C["text"]))
        self.lbl_old = label("")
        self.lbl_old.setStyleSheet(f"color: {C['accent']}; font-weight: 600;")
        self.b_repair = button("Repair", self.repair, "Checks every change against the new Deadlock and shows what broke")
        self.old_row = QWidget()
        self.old_row.setLayout(row(self.lbl_old, self.b_repair, stretch=0))
        self.old_row.layout().setContentsMargins(0, 0, 0, 0)
        self.old_row.hide()
        col.addWidget(self.old_row)
        col.addLayout(row(self.lbl_changes, self.b_undo, self.b_redo, self.b_remove, stretch=0))
        self.cmb_version = full_text.FitCombo()
        self.cmb_version.setMinimumWidth(150)
        self.cmb_version.activated.connect(lambda _i: self.studio.open_version(self.cmb_version.currentData()))
        self.lbl_version = label("Version:", wrap=False)
        self.b_version = button("Versions", lambda: self._version_menu().exec(self.b_version.mapToGlobal(self.b_version.rect().bottomLeft())),
                                "The same mod several times, such as a red one and a blue one. Each becomes a mod file of its own.")
        mode.advanced(self.b_version, lambda: bool(self.studio.versions))
        self.b_look = button("Copy look to another hero", self.copy_look, "Colours, accessories and pictures of this hero")
        col.addLayout(row(self.lbl_version, self.cmb_version, self.b_version, self.b_look))
        self.lbl_in_game = label("")
        self.lbl_in_game.hide()
        col.addWidget(self.lbl_in_game)
        self.lbl_empty = label("Your changes will appear here.", dim=True)
        col.addWidget(self.lbl_empty)
        self.changes = QListWidget()
        full_text.wrap(self.changes)
        self.changes.setToolTip("Untick a change to leave it out for now. Double-click to go to it.")
        self.changes.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self.changes.itemChanged.connect(self._change_ticked)
        self.changes.itemDoubleClicked.connect(lambda it: self.jump(it.data(PATH)))
        QShortcut(QKeySequence("Delete"), self.changes, context=Qt.ShortcutContext.WidgetShortcut).activated.connect(self._remove_change)
        col.addWidget(self.changes, 1)
        lay.addLayout(col, 1)
        col = QVBoxLayout()
        col.setSpacing(5)
        b = button(dmm.button().replace("&", "&&"), lambda: self.build("install"), ("Make the mod and check it, ready to add in Deadlock Mod Manager" if dmm.installed() else "Make the mod and put it into Deadlock") + " (Ctrl+B)", primary=True)
        b.setMinimumWidth(210)
        self.b_install = b
        col.addWidget(b)
        self.b_test = button("Try it in the game", self._test_clicked)
        self.b_test.setIcon(get_icon("play", C["text"]))
        self.b_test.setMinimumHeight(34)
        col.addWidget(self.b_test)
        self.lbl_why = label("", dim=True)
        col.addWidget(self.lbl_why)
        self.b_more = button("More", lambda: self._more_menu().exec(self.b_more.mapToGlobal(self.b_more.rect().bottomLeft())), "Share the mod, only make the file, or take it out of Deadlock")
        col.addWidget(self.b_more)
        col.addStretch(1)
        lay.addLayout(col)
        w.setMinimumHeight(150)
        return w

    def _more_menu(self) -> QMenu:
        m = QMenu(self)
        m.setToolTipsVisible(True)
        for text, fn, tip in (("Share", self.share, "A zip for a friend, or everything a mod site wants"),
                              ("Build only", lambda: self.build("build"), "Make the mod file without putting it into Deadlock"),
                              ("Uninstall", self.uninstall, "Take this mod out of Deadlock. Your project stays.")):
            m.addAction(text, fn).setToolTip(tip)
        return m

    def _mode_changed(self) -> None:
        self.sw_mode.setCurrent("simple" if mode.simple() else "advanced")
        for p in self.pages.values():
            p.on_mode()


    def say(self, text: str) -> None:
        self._said = text
        if not self.jobs.busy_text():
            self.lbl_status.setText(text)

    def error(self, exc: BaseException) -> None:
        self.say(FAILED)
        core.show_error(self, exc)

    def _show_busy(self, text: str) -> None:
        self.bar.setVisible(bool(text))
        self.lbl_status.setText(text or getattr(self, "_said", "Ready"))

    def _show_title(self) -> None:
        name = self.studio.project["name"]
        if not self.ed_name.hasFocus() or not self.ed_name.isModified():
            self.ed_name.setText(name)
        self.setWindowTitle(f"{name} - {core.APP_NAME}")
        failed = self.studio.failed
        self.lbl_saved.setText("Not saved" if failed else "Saving" if self.studio.dirty else "Saved" if self.studio.path and self.studio.path.exists() else "Not saved yet")
        self.lbl_saved.setStyleSheet(f"color: {C['accent']}; font-weight: 600;" if failed else f"color: {C['dim']};")


    def missing(self) -> str:
        ok = pipe.check_paths_health(pipe.load_manifest())
        out = []
        if not ok["deadlock_ok"]:
            out.append("Deadlock was not found. This editor reads the heroes from it.")
        if not ok["csdk_ok"]:
            out.append("The Deadlock CSDK (Reduced_CSDK_13) was not found. You can look around without it, but not build a mod.")
        return "\n\n".join([*out, *self.locked()])

    def locked(self) -> list[str]:
        """Folders the studio has to write into and can't, each with the reason and a way out. Tried anew: this is only asked when somebody looks."""
        paths = pipe.load_manifest().get("paths") or {}
        return [x for x in (setup_check.own_trouble([modkit.PROJECTS, modkit.IMPORTS], again=True), *(setup_check.trouble(k, str(paths.get(setup_check.BY_KEY[k].path) or ""), again=True) for k in ("csdk", "deadlock"))) if x]

    def need_game(self, hero: bool = False) -> None:
        """Says why something can't be done yet."""
        if not self.game and not self.jobs.has("game"):
            raise ModError("Deadlock was not found. Press Settings at the top right and choose its folder.")
        if not self.game:
            raise ModError("Deadlock's files are still being read. Try again in a moment.")
        if hero and not self.hero:
            raise ModError("Wait until the hero is loaded, then try again.")

    def connect_game(self) -> None:
        """At the start: the setup the first time, and later only when something needed is gone and can't be found again."""
        gone, fine = setup_window.gone(), setup_window.without()
        if "deadlock" not in gone:
            self._load_game()
        if fine is None:
            self.open_setup()
            return
        if not gone:
            self._set_up()
            return
        paths = dict(pipe.load_manifest().get("paths") or {})

        def ok(found: dict[str, str]) -> None:
            moved = setup_window.store(found)
            if moved:
                self.places_changed()
                self._moved = "  ".join(f"{setup_check.BY_KEY[k].name} has moved. I found it {(at := setup_check.place(now))[0].lower() + at[1:]}." for k, (_was, now) in moved.items())
                self.say(self._moved)
            if any(not p and (k == "deadlock" or k not in fine) for k, p in found.items()):
                self.open_setup()
            else:
                self._set_up()
        self.jobs.run("setup", lambda: {k: setup_check.find(k, str(paths.get(setup_check.BY_KEY[k].path) or "")) for k in gone}, ok, busy="Looking for the programs the studio needs")

    def open_setup(self) -> None:
        SetupWindow(self, then=self._set_up).open()

    def _set_up(self) -> None:
        """The setup is through, or was not needed."""
        first, self._looked = not self._looked, True
        if not self.game and not self.jobs.has("game"):
            self.preview.vp.say(message="Deadlock was not found. Press Settings at the top right, then \"Check My Setup\".")
            self.say("Deadlock was not found.")
        if first and (bad := self.locked()):
            core.tell(self, "The studio can't write everywhere", "\n\n".join(bad) + "\n\nYou can look around and try things. When it is done, \"Check My Setup\" in Settings looks again.")
        if first:
            games_window.ask_once(self, lambda: self._start_after and self.open_start())

    def need(self, keys: list[str], then: Any) -> None:
        """Opens the setup with only these programs, and goes on with `then` once they are here."""
        SetupWindow(self, tuple(keys), then).open()

    def places_changed(self) -> None:
        """A program is somewhere else now."""
        if self.editor:
            self.editor.manifest = pipe.load_manifest()
        if "deadlock" in setup_window.gone():
            return
        paths = pipe.load_manifest()["paths"]
        if self.game and Path(self.game.dir) != Path(paths["deadlock_citadel_dir"]) or not self.game and not self.jobs.has("game"):
            self._load_game()
        self._use_places()

    def _use_places(self) -> None:
        if self.game:
            paths = pipe.load_manifest()["paths"]
            self.game.csdk, self.game.blender = Path(paths["csdk_root_dir"]), paths.get("blender_exe", "")

    def _load_game(self) -> None:
        def ok(out: tuple[core.SafeGame, list[dict[str, Any]]]) -> None:
            self.game, heroes = out
            self._use_places()
            for w in (self.hud, self.world, self.map_light, self.text_win):
                if w and w.isVisible():
                    w._load()
            self.pics.clear()
            for h in heroes:
                self._hero_picture(h)
            want = self.hero["id"] if self.hero else next((e["hero"] for e in reversed(self.studio.edits) if e.get("hero")), "")
            self.hero = None
            self._fill_heroes()
            self.say(self._moved or f"Pick a hero on the left, change it on the right, then press {dmm.button()}.")
            self._check_map_light(self._moved)
            self._moved = ""
            self._check_installed()
            QTimer.singleShot(20000, self._tidy)
            if not self._asked_recovery:
                self._asked_recovery = True
                QTimer.singleShot(0, self._offer_recovery)
            if not self.pick_hero(want) and heroes:
                self.cmb_kind.setCurrentText(HEROES)
                self.heroes.setCurrentRow(0)

        def load() -> tuple[core.SafeGame, list[dict[str, Any]]]:
            g = core.SafeGame()
            g.objects()
            return g, g.playable()

        def fail(exc: BaseException) -> None:
            self.preview.vp.say(message="Deadlock could not be read. Check the folders in Settings.")
            self.error(exc)

        self.jobs.run("game", load, ok, fail, busy="Reading Deadlock")

    def _check_map_light(self, before: str) -> None:
        """Says when a map with the user's light no longer fits the game. Only the maps' lists are read, so it is quick."""
        game = self.game

        def look() -> str:
            sandbox.lone_out(game, 900)
            return outdated(map_light.state(game))

        self.jobs.run("map light old", look, lambda text: text and self.say("  ".join(x for x in (before, text) if x)), lambda _e: None)

    def _tidy(self) -> None:
        """Clear old working files, when nothing else is going on."""
        game = self.game
        self.jobs.run("remember game", lambda: repair.remember(game), lambda _r: None, lambda _e: None, idle=True)
        self.jobs.run("tidy", lambda: modkit.tidy_cache(game, stop=lambda: not self._open), lambda _r: None, lambda _e: None, idle=True)

    def _offer_recovery(self) -> None:
        """An animation that was open when the studio last crashed."""
        if (self.editor and self.editor.isVisible()) or not recovery.lost():
            return
        if core.ask(self, "Unsaved animation found", "The Animation Editor did not close normally last time. A copy of the animation you were working on was kept.",
                    [("open", "Open the Animation Editor")]):
            self.open_editor()

    def _hero_picture(self, h: dict[str, Any]) -> None:
        pic = next((p for w in ("_card_psd", "_vertical_psd", "_sm_psd", "") for p in h["images"] if w in p), "")
        game = self.game
        if pic:
            self.jobs.run(("hero pic", h["id"]), lambda: core.to_qimage(core.np.asarray(core.shrink(modkit.open_picture(game.texture_png(pic)), 128))),
                          lambda im: self._got_picture(h["id"], im), lambda _e: None, idle=True)

    def _got_picture(self, hero_id: str, im: Any) -> None:
        self.pics[hero_id] = QIcon(thumb(im, 38, 46))
        if it := self.heroes.item_of(hero_id):
            it.setIcon(self.pics[hero_id])
        self.heroes.set_group_icon(hero_id, self.pics[hero_id])

    def _fill_heroes(self) -> None:
        """The list on the left: heroes, or one kind of other things."""
        kind = self.cmb_kind.currentText()
        self.lbl_kind.setVisible(kind == "Map and scenery")
        if not self.game:
            return
        if kind == HEROES:
            self.heroes.setIconSize(QSize(38, 46))
            shown = self.game.playable()
            self.heroes.fill([(h["id"], h["name"]) for h in shown], keep=False)
            for i in range(self.heroes.count()):
                it = self.heroes.item(i)
                it.setIcon(self.pics.get(it.data(PATH)) or QIcon(thumb(None, 38, 46)))
        else:
            self.heroes.setIconSize(QSize(22, 26))
            groups = [
                (gk, title, self.pics.get(gk) if gk.startswith("hero_") else None, rows)
                for gk, title, rows in self.game.categorized_objects(kind)
            ]
            self.heroes.fill_groups(groups, keep=False, collapsed=(kind != "Troopers and creatures"))
        if self.hero and (it := self.heroes.item_of(self.hero["id"])):
            if gk := it.data(Qt.ItemDataRole.UserRole + 11):
                self.heroes.set_group_expanded(gk, True)
            self.heroes.blockSignals(True)
            self.heroes.setCurrentItem(it)
            self.heroes.blockSignals(False)
        self._hero_marks()
        self._filter_heroes()

    def pick_hero(self, hero_id: str) -> bool:
        """Open a hero or an object, wherever it is listed."""
        try:
            h = self.game.hero(hero_id)
        except ModError:
            return False
        self.ed_hero.clear()
        self.cmb_kind.setCurrentText(h.get("group") or HEROES)
        return self.heroes.select(h["id"])

    def _filter_heroes(self) -> None:
        self.heroes.filter_text(self.ed_hero.text())

    def _hero_marks(self) -> None:
        mine = {e.get("hero") for e in self.studio.edits}
        edited_groups: set[str] = set()
        for i in range(self.heroes.count()):
            it = self.heroes.item(i)
            p = it.data(PATH)
            if p and p in mine:
                if gk := it.data(Qt.ItemDataRole.UserRole + 11):
                    edited_groups.add(gk)
                self.heroes.mark(it, True)
            elif p:
                self.heroes.mark(it, False)
        for i in range(self.heroes.count()):
            it = self.heroes.item(i)
            if gk := it.data(Qt.ItemDataRole.UserRole + 10):
                self.heroes.mark(it, gk in edited_groups)

    def _hero_chosen(self, hero_id: str) -> None:
        hero = self.game.hero(hero_id)
        if self.hero is hero:
            return
        self.hero = hero

        def ready(look: Look) -> None:
            for p in self.pages.values():
                p.hero_ready(look)

        self.preview.set_hero(self.game, hero, ready)
        for p in self.pages.values():
            p.set_hero(hero)
        if self.text_win:
            self.text_win.set_hero()
        self._show_test()

    def _part_clicked(self, path: str) -> None:
        if self.page in ("animations", "taunts", "models"):
            return
        self.show_page("skins")
        self.pages["skins"].select(path)

    def show_page(self, key: str) -> None:
        old = self.pages[self.page]
        self.page = key
        self.tabs[key].setChecked(True)
        self.stack.setCurrentWidget(self.areas[key])
        self.preview.vp.pick_hint = {"skins": "Click a part to pick its skin", "effects": "You will see the effects in the game"}.get(key, "")
        if old is not self.pages[key]:
            old.on_hide()
        self.pages[key].on_show()


    def share(self) -> None:
        a = core.ask(self, "Share this mod", "Who is it for?", [("dmm", "Deadlock Mod Manager: a checked zip that it can add"), ("site", "A mod site: with cover, pictures and description"), ("friend", "A friend: one zip with instructions"),
                                                                        ("project", "To go on working on it: the project with all its files, for another computer or somebody who helps")])
        if a == "project":
            self.share_project()
            return
        if a == "dmm":
            self.build("hand")
        elif a == "friend":
            self.build("share")
        elif a:
            if not self.game:
                raise ModError("Deadlock was not found yet. Set its folder in Settings.")
            PublishWindow(self).open()

    def open_photos(self, over: Any = None) -> PhotoWindow:
        self.need_game(True)
        if not self.preview.edited or self.jobs.has("hero") or self.jobs.has("geo"):
            raise ModError("Wait until the hero is loaded.")
        w = PhotoWindow(self, over)
        w.open()
        return w

    def open_start(self) -> None:
        if not self._looked:
            self._start_after = True
            return
        d = StartWindow(self)
        if not tour_seen():
            d.finished.connect(lambda _r: QTimer.singleShot(400, self.show_tour))
        d.open()

    def show_steps(self, key: str) -> None:
        """The steps of a page, on its real buttons."""
        self.show_page(key)
        if self.tour:
            self.tour.end()
        QApplication.processEvents()
        if points := of_page(self, key):
            self.tour = Tour(self, points)

    def show_tour(self, asked: bool = False) -> None:
        """Only over the window itself: a goal may have opened another one, and then it waits for the next start. `asked`: the user wants it now."""
        if asked:
            if self.tour:
                self.tour.end()
            self.raise_()
            self.activateWindow()
            self.tour = Tour(self)
            return
        if self.tour is None and self.isVisible() and QApplication.activeModalWidget() is None and not any(w and w.isVisible() for w in (self.accessories, self.hud, self.world, self.map_light, self.text_win, self.games, self.editor)):
            self.tour = Tour(self)


    def copy_look(self) -> None:
        self.need_game(True)
        game, hero, project = self.game, self.hero, self.studio.project
        got = copy_look.found(project, hero, game.materials(hero["model"]))
        if not (got["colors"] or got["accessories"] or got["prints"]):
            raise ModError(f"{hero['name']} has nothing yet that another hero could take over.\nChange a colour, put on an accessory or put a picture on a part first."
                           + ("\n\nTextures and whole models can't be copied, as they only fit the hero they were made for." if got["own"] else ""))
        d = CopyLook(self, hero, [h for h in game.playable() if h["id"] != hero["id"]], got)
        if not d.exec():
            return
        others, what = d.chosen()

        def work() -> list[dict[str, Any]]:
            return [e for o in others for e in copy_look.copied(game, project, hero, o, what, core.material_names(game.materials(o["model"]), o))]

        def ok(edits: list[dict[str, Any]]) -> None:
            if project is not self.studio.project:
                return
            if not edits:
                self.say("There was nothing that fits them.")
                return
            off = [(e, old) for e in edits if (old := modkit.find_edit(project, e["type"], e["path"])) and not old.get("on", True)]
            if off:
                a = core.ask(self, "Some changes are switched off", "These are not used at the moment:\n\n" + "\n".join(modkit.describe(old) for _e, old in off)
                             + "\n\nThe copied look goes to the same places. Should they be switched on with it, or give way to it?",
                             [("on", "Switch them on too"), ("new", "Replace them")])
                if not a:
                    return
                if a == "new":
                    for e, old in off:
                        had = {p.get("id") for p in old.get("parts") or []}
                        keep = ("type", "path", "hero", "label", "color") if e["type"] == "material" else ("type", "path", "hero", "label")
                        edits[edits.index(e)] = {**{k: e[k] for k in keep if k in e}, **({"parts": [p for p in e["parts"] if p.get("id") not in had]} if e["type"] == "model" else {})}
            self.studio.put_all(edits)
            self.studio.touch("", "")
            self.say(f"The look is on {', '.join(o['name'] for o in others)} too. Open them to see it. Undo takes it back.")

        self.jobs.run("copy look", work, ok, busy="Copying the look")


    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if any(u.isLocalFile() for u in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:  # noqa: N802
        files = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        event.acceptProposedAction()
        if len(files) > 1 and self.game and self.hero and all(Path(f).suffix.lower() in core.AUDIO_EXT for f in files):
            self.show_page("sounds")
            QTimer.singleShot(0, lambda: self.pages["sounds"].import_sounds(files))
            return
        if len(files) > 1 and self.game and self.hero and all(Path(f).suffix.lower() in (".smd", ".dmx") for f in files):
            QTimer.singleShot(0, lambda: self.take_smds(files))
            return
        QTimer.singleShot(0, lambda: self.take_file(files[0]))
        if len(files) > 1:
            self.say("One file at a time: only the first one was used.")


    def open_library(self) -> None:
        if not self.game:
            raise ModError("Deadlock was not found yet. Set its folder in Settings.")
        if self.library is None:
            self.library = LibraryWindow(self)
        self.library.show()
        self.library.raise_()
        self.library.activateWindow()
        self.library.refresh()

    def open_accessories(self) -> None:
        self.need_game(True)
        if self.accessories is None:
            self.accessories = AccessoryWindow(self)
            self.preview.vp.worn.connect(lambda key: self.accessories.wear(key))
        self.accessories.show()
        self.accessories.raise_()
        self.accessories.activateWindow()
        self.accessories.refresh()

    def _open_dialog(self, name: str, make: Any) -> None:
        if not self.game:
            raise ModError("Deadlock was not found yet. Set its folder in Settings.")
        if getattr(self, name) is None:
            setattr(self, name, make(self))
        elif getattr(self, name).game is not self.game:
            getattr(self, name)._load()
        w = getattr(self, name)
        w.show()
        w.raise_()
        w.activateWindow()

    def open_hud(self) -> None:
        self._open_dialog("hud", HudWindow)

    def open_world(self) -> None:
        self._open_dialog("world", WorldWindow)

    def open_text(self, rel_file: str = "") -> None:
        self._open_dialog("text_win", TextWindow)
        if rel_file and self.text_win:
            self.text_win.focus_file(rel_file)
        elif self.text_win:
            self.text_win.set_hero()

    def open_map_light(self) -> None:
        self._open_dialog("map_light", MapLightWindow)

    def _map_menu(self) -> QMenu:
        m = QMenu(self)
        m.addAction("Colours, sky and posters: for your mod", self.open_world)
        m.addAction("Light of the map: for the Sandbox and the Hideout on this PC", self.open_map_light)
        return m

    def open_games(self, kind: str = "") -> None:
        self.need_game(True)
        if self.games is None:
            self.games = games_window.GamesWindow(self)
        self.games.show()
        self.games.raise_()
        self.games.activateWindow()
        self.games.refresh(kind)

    def open_editor(self) -> None:
        self._make_editor()
        self.editor.show()
        self.editor.raise_()
        self.editor.activateWindow()

    def _make_editor(self) -> None:
        if self.editor is None:
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                from app.main_window import MainWindow
                self.editor = MainWindow()
                self.editor.studio_window = self
                self.editor.setWindowTitle("Animation Editor - " + core.APP_NAME)
            finally:
                QApplication.restoreOverrideCursor()

    def open_settings(self) -> None:
        m = pipe.load_manifest()
        before = copy.deepcopy(m)
        if not SettingsDialog(m, self, self.game).exec():
            return
        if self.game and m.get("cache_gb") != before.get("cache_gb"):
            self._tidy()
        if self.editor:
            self.editor.manifest = pipe.load_manifest()
        if m.get("vpk_slot", 50) != before.get("vpk_slot", 50):
            self.say(f"Your mod moves to slot {m['vpk_slot']} with the next build.")
        places = [{k: v for k, v in x["paths"].items() if k != "paint_exe"} for x in (m, before)]
        if places[0] != places[1] or not self.game:
            if text := self.missing():
                core.tell(self, "Something is still missing", text + "\n\n\"Check My Setup\" in Settings helps you find it.")
            if pipe.check_paths_health(m)["deadlock_ok"]:
                self._load_game()


    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == event.Type.ActivationChange and self.isActiveWindow():
            if self.page == "taunts":
                self.pages["taunts"].refresh()
            if self.game:
                self._check_installed()
                self._state_soon.start()

    def closeEvent(self, event) -> None:  # noqa: N802
        if self.jobs.storing() and core.ask(self, "Still importing", "A file is still being imported. If you close now, that import is lost. Everything else is saved.",
                                [("stay", "Keep working"), ("close", "Close anyway")]) != "close":
            event.ignore()
            return
        if (self.editor and self.editor.isVisible() and not self.editor.close()) or not self.finish_saving():
            event.ignore()
            return
        self.pages["sounds"].close_sounds()
        self.pages["taunts"].close_sounds()
        self.preview.close_all()
        self.tester.stop()
        if self.map_light:
            self.map_light._stop()
        self._open = False
        self.jobs.close()
        sys.excepthook = sys.__excepthook__
        event.accept()
