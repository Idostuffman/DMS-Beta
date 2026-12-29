"""The part editor on the Body and clothes page: click a shirt or a pair of glasses on the hero, then hide, move, recolour, replace it or put pictures on it."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import numpy as np
from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtWidgets import QCheckBox, QComboBox, QHBoxLayout, QLineEdit, QListWidget, QListWidgetItem, QVBoxLayout, QWidget

import accessories
import model_parts
import model_swap
import part_edit
from app import full_text, mod_core as core, part_in_blender
from app.icons import get_icon
from app.mod_widgets import PAINT_TIP, PATH, button, ColorPanel, label, Percent, row
from app.part_base import (
    AXES, FLASH, HOVER, LIGHTER, LIGHTER_TIP, PLAIN, PRINT, PRINT_MORE, SWING, _fit, Lighter, lighter_line, may_keep, merged, new_id, pair, same, same_marks, summary, tidy,
)
from app.part_drag import DragPart
from app.part_models import ModelsPart
from app.part_prints import PrintsPart
from app.theme import C
from app.widgets import CollapsibleSection, SegmentedToggle
from modkit import ModError


class PartPanel(DragPart, PrintsPart, ModelsPart, QWidget):
    def __init__(self, page: Any) -> None:
        super().__init__()
        self.page, self.win = page, page.win
        self.lighter = Lighter(self.win)
        self.part: dict[str, Any] | None = None
        self.sel: model_parts.Selection = {}
        self.at: tuple[str, int] | None = None
        self.level = "part"
        self.kept = False
        self._drag: dict[str, Any] | None = None
        self._surface: tuple[np.ndarray, np.ndarray, np.ndarray] | None = None
        self._shown_names: list[model_parts.Selection] = []
        self._later = QTimer(self, singleShot=True, interval=350)
        self._later.timeout.connect(self._commit)
        self._flash = QTimer(self, singleShot=True, interval=350)
        self._flash.timeout.connect(self._marks)
        self._build()
        self._pieces: Any = None
        page.win.preview.fitted.connect(lambda _k: self._fitted_now())
        page.win.preview.swung.connect(self._show_swing)
        page.win.preview.shown.connect(self._show_swing)
        vp = self.vp = self.win.preview.vp
        vp.grab = self._grab
        vp.hit.connect(self._hit)
        vp.over.connect(self._over)
        vp.tool_began.connect(self._began)
        vp.tool_moved.connect(self._moved)
        vp.tool_ended.connect(self._ended)
        vp.sized.connect(self._sized)
        vp.dropped.connect(lambda f, at: self._guard(self._dropped, f, at))
        self._show()


    def _build(self) -> None:
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(6)
        self.b_wear = button(" Hats, glasses, wings and more", lambda: self.win.open_accessories(), "Accessories that fit any hero, to drag onto it")
        self.b_wear.setIcon(get_icon("hat", C["text"]))
        col.addWidget(self.b_wear)
        self.lbl_start = label("<span style='font-size: 13pt; font-weight: 600;'>Click any part of the hero</span><br>The shirt, the glasses, a belt. Hold Ctrl to pick several. You can also drop a picture right onto it.")
        col.addWidget(self.lbl_start)
        self.box = QWidget()
        b = QVBoxLayout(self.box)
        b.setContentsMargins(0, 0, 0, 0)
        b.setSpacing(6)
        self.ed_name = QLineEdit()
        self.ed_name.setToolTip("The name of this part, only for you")
        self.ed_name.editingFinished.connect(self._renamed)
        b.addWidget(self.ed_name)
        self.lbl_state = label(dim=True)
        b.addWidget(self.lbl_state)
        self.b_small = button("Smaller piece", lambda: self._step(-1), "Pick only a smaller piece of it, such as the collar")
        self.b_big = button("Bigger piece", lambda: self._step(1), "Pick everything it is sewn to, and then the whole section")
        b.addLayout(pair(self.b_small, self.b_big))
        self.b_like = button("Matching ones too", self._alike, "Add the parts that look the same: the other sleeve, all the buttons")
        self.b_hide = button("Hide it", self._hide, "Take this part away in the game")
        self.b_picture = button("Put a picture on it", self._pick_picture, "A logo, a drawing, a pattern or an animated GIF. It is fitted to the shape by itself. You can also drop a file onto the part.", primary=True)
        b.addLayout(pair(self.b_like, self.b_hide))
        b.addWidget(self.b_picture)
        self.b_swap = button("Replace with a model", lambda: self._pick_model(False), "Your own model takes the place of this part")
        self.b_add = button("Add a model to it", lambda: self._pick_model(True), "Such as a hat on the head or a badge on the chest")
        b.addLayout(pair(self.b_swap, self.b_add))
        self.b_blender = button("Edit in Blender", lambda: part_in_blender.edit(self), "Opens only this part, with the rest of the hero grey and locked. Save it there, and it is here.")
        b.addWidget(self.b_blender)
        self.b_keep = button("Keep as an accessory", self._keep, "Into your collection, so that any other hero can wear it")
        b.addWidget(self.b_keep)
        self.chk_with = QCheckBox("Small things on it go along")
        self.chk_with.setToolTip("Buttons, buckles and badges on this part are hidden and moved together with it")
        self.chk_with.clicked.connect(self._along)
        b.addWidget(self.chk_with)
        b.addWidget(self._swing_box())

        self.sec_place = CollapsibleSection("Move, turn and size", True)
        self.tool = SegmentedToggle([("", "Look", "select"), ("move", "Move", "move"), ("turn", "Turn", "rotate"), ("size", "Size", "scale")])
        self.tool.setToolTip("Then drag the part itself in the 3D view")
        self.tool.changed.connect(lambda _k: self._tool_changed("tool"))
        self.sec_place.body_layout.addWidget(self.tool)
        self.what = SegmentedToggle([("model", "Your model", None), ("part", "The part itself", None)])
        self.what.changed.connect(lambda _k: self._show())
        self.sec_place.body_layout.addWidget(self.what)
        self.place: dict[tuple[str, int], Percent] = {}
        self.sec_axes = CollapsibleSection("Width, depth and height one by one", False)
        for key, i, text, lo, hi, default, unit in AXES:
            s = Percent(text, lo, hi, default, unit, {"%": 2, "°": 0}.get(unit, 1))
            s.value_changed.connect(lambda _v, k=(key, i): self._placed(k))
            s.edit_finished.connect(self._commit)
            self.place[key, i] = s
            (self.sec_axes.body_layout if key == "size" and i != 3 else self.sec_place.body_layout).addWidget(s)
        self.sec_place.body_layout.addWidget(self.sec_axes)
        b.addWidget(self.sec_place)

        self.sec_model = CollapsibleSection("Your model here", True)
        self.lbl_model = label()
        self.sec_model.body_layout.addWidget(self.lbl_model)
        self.waiting = ""
        self.cmb_spot = QComboBox()
        for k, text in accessories.SPOTS.items():
            self.cmb_spot.addItem(text, k)
        self.cmb_spot.activated.connect(lambda _i: self._worn_at(self.cmb_spot.currentData()))
        self.sec_model.body_layout.addWidget(self.cmb_spot)
        self.chk_stiff = QCheckBox("Keep it stiff")
        self.chk_stiff.setToolTip("On: it never bends, right for glasses and hats. Off: it bends with the body, right for clothes.")
        self.chk_stiff.clicked.connect(lambda on: self._model_set(stiff=on))
        self.sec_model.body_layout.addWidget(self.chk_stiff)
        self.lbl_light = label(dim=True)
        self.sec_model.body_layout.addWidget(self.lbl_light)
        self.chk_light = QCheckBox(LIGHTER)
        self.chk_light.setToolTip(LIGHTER_TIP)
        self.chk_light.clicked.connect(self._make_lighter)
        self._points, self._light_file = 0, ""
        self.sec_model.body_layout.addWidget(self.chk_light)
        self.b_other = button("Use another file", lambda: self._pick_model(None))
        self.sec_model.body_layout.addLayout(pair(self.b_other, (b_gone := button("Remove the model", self._no_model))))
        self.b_gone = b_gone
        b.addWidget(self.sec_model)

        self.sec_prints = CollapsibleSection("Pictures on it", True)
        p = self.sec_prints.body_layout
        self.prints = QListWidget()
        full_text.wrap(self.prints)
        self.prints.setIconSize(QSize(30, 30))
        self.prints.currentRowChanged.connect(lambda _i: self._show_print())
        self.prints.itemChanged.connect(lambda it: QTimer.singleShot(0, lambda r=self.prints.row(it), on=it.checkState() == Qt.CheckState.Checked: self._print_on(r, on)))
        p.addWidget(self.prints)
        self.lbl_poor = label("The game gives this part almost no room on its texture, so a picture on it can look stretched or show up twice. A colour works well here.")
        self.lbl_poor.setVisible(False)
        p.addWidget(self.lbl_poor)
        self.ptool = SegmentedToggle([("", "Look", "select"), ("move", "Move", "move"), ("turn", "Turn", "rotate"), ("size", "Size", "scale")])
        self.ptool.setToolTip("Then drag on the part in the 3D view to move, turn or resize the picture")
        self.ptool.changed.connect(lambda _k: self._tool_changed("ptool"))
        p.addWidget(self.ptool)
        p.addWidget(label("Drag the picture on the model to move it, or pick Move, Turn or Size above. Ctrl + wheel: size, Shift + wheel: turn.", dim=True))
        self.pplace: dict[tuple[str, int], Percent] = {}
        self.sec_paxes = CollapsibleSection("Width, depth and height one by one", False)
        for key, i, text, lo, hi, default, unit in AXES:
            s = Percent(text, lo, hi, default, unit, {"%": 2, "°": 0}.get(unit, 1))
            s.value_changed.connect(lambda _v, k=(key, i): self._print_placed(k))
            s.edit_finished.connect(self._commit)
            self.pplace[key, i] = s
            (self.sec_paxes.body_layout if key == "size" and i != 3 else p).addWidget(s)
        p.addWidget(self.sec_paxes)
        self.psliders: dict[str, Percent] = {}
        self.sec_print_more = CollapsibleSection("More", False)
        for group, lay in ((PRINT, p), (PRINT_MORE, self.sec_print_more.body_layout)):
            for key, text, lo, hi, default, unit in group:
                s = Percent(text, lo, hi, default, unit, {"%": 2, "°": 0}.get(unit, 1))
                s.value_changed.connect(lambda v, k=key: self._print_live(**{k: v}))
                s.edit_finished.connect(self._commit)
                self.psliders[key] = s
                lay.addWidget(s)
        self.chk_both = QCheckBox("Also on the other side")
        self.chk_both.setToolTip("The same picture on the left and on the right, such as on both sleeves")
        self.chk_both.clicked.connect(lambda on: self._print_set(both=on))
        self.chk_pattern = QCheckBox("Repeat it all over the part")
        self.chk_pattern.clicked.connect(lambda on: self._print_set(mode="pattern" if on else None))
        self.chk_flip = QCheckBox("Mirror the picture")
        self.chk_flip.clicked.connect(lambda on: self._print_set(flip=on))
        for w in (self.chk_both, self.chk_pattern, self.chk_flip):
            p.addWidget(w)
        p.addLayout(pair(button("Fill the part", self._fill_part, "As large as the whole part"), button("Fit it again", self._refit, "Back to the size and place it had at first")))
        p.addLayout(pair(button("Remove picture", self._print_remove), button("Add another", self._pick_picture)))
        p.addWidget(self.sec_print_more)
        b.addWidget(self.sec_prints)

        self.sec_color = CollapsibleSection("Colour and texture", True)
        self.colors = ColorPanel()
        self.colors.live.connect(lambda c: self._live(color=c))
        self.colors.done.connect(lambda c: self._change(color=c))
        self.sec_color.body_layout.addWidget(self.colors)
        self.lbl_texture = label(dim=True)
        self.sec_color.body_layout.addWidget(self.lbl_texture)
        self.b_paint = button("Paint on it", self._paint, PAINT_TIP)
        self.b_texture = button("Use my own texture", self._pick_texture, "A picture laid out like the game's own texture. For a logo or pattern, use \"Put a picture on it\".")
        self.sec_color.body_layout.addLayout(pair(self.b_paint, self.b_texture))
        self.b_no_texture = button("Back to the game's texture", lambda: self._change(picture=None))
        self.sec_color.body_layout.addLayout(row(self.b_no_texture))
        b.addWidget(self.sec_color)

        self.sec_brush = CollapsibleSection("Fine-tune what is picked", False)
        self.sec_brush.body_layout.addWidget(label("Paint over the model to add to the part or take away from it.", dim=True))
        self.brush = SegmentedToggle([("", "Off", None), ("add", "Add", None), ("cut", "Take away", None)])
        self.brush.changed.connect(lambda _k: self._tool_changed("brush"))
        self.sec_brush.body_layout.addWidget(self.brush)
        self.brush_size = Percent("Brush size", 0.3, 8, 1.5, " in", 1)
        self.sec_brush.body_layout.addWidget(self.brush_size)
        b.addWidget(self.sec_brush)
        self.b_reset = button("Undo all changes on this part", self._reset, "The part looks like the game's own again")
        b.addLayout(row(self.b_reset))
        col.addWidget(self.box)

        self.sec_done = CollapsibleSection("Changed parts", True)
        self.done = QListWidget()
        full_text.wrap(self.done)
        self.done.itemClicked.connect(lambda it: self.open(it.data(PATH)))
        self.done.itemChanged.connect(lambda it: QTimer.singleShot(0, lambda i=it.data(PATH), on=it.checkState() == Qt.CheckState.Checked: self._switch(i, on)))
        self.sec_done.body_layout.addWidget(label("Untick one to switch its changes off. Click it to work on it.", dim=True))
        self.sec_done.body_layout.addWidget(self.done)
        col.addWidget(self.sec_done)
        self.sec_all = CollapsibleSection("All parts of this hero", False)
        self.sec_all.body_layout.addWidget(label("For parts that are hard to reach with the mouse.", dim=True))
        self.all = QListWidget()
        full_text.wrap(self.all)
        self.all.setFixedHeight(220)
        self.all.itemClicked.connect(lambda it: self._from_list(it.data(PATH)))
        self.sec_all.body_layout.addWidget(self.all)
        self.sec_all._header.clicked.connect(lambda _on: self._fill_all())
        col.addWidget(self.sec_all)

    def _swing_box(self) -> QWidget:
        self.box_swing, self.more_swing = QWidget(), QWidget()
        b, m = QVBoxLayout(self.box_swing), QVBoxLayout(self.more_swing)
        for lay in (b, m):
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(6)
        self.chk_swing = QCheckBox("This part swings")
        self.chk_swing.clicked.connect(lambda on: self._change(swing=dict(SWING) if on else None))
        b.addWidget(self.chk_swing)
        b.addWidget(label("For skirts, capes, coats and long hair. The studio makes a hidden, simple copy of its outside that swings and pulls your part along. "
                          "Your part stays as it is.", dim=True))
        self.lbl_swing = label()
        self.lbl_swing.setStyleSheet(f"color: {C['accent']};")
        m.addWidget(self.lbl_swing)
        self.s_loose = Percent("How loose", 0, 1, SWING["loose"])
        self.s_loose.value_changed.connect(lambda v: self._swing_live(loose=round(float(v), 3)))
        self.s_loose.edit_finished.connect(self._commit)
        m.addWidget(self.s_loose)
        ends = QHBoxLayout()
        ends.addWidget(label("Firm", dim=True, wrap=False))
        ends.addStretch(1)
        ends.addWidget(label("Loose", dim=True, wrap=False))
        m.addLayout(ends)
        self.cmb_held = full_text.FitCombo()
        self.cmb_held.addItem("Its top edge", "top")
        self.cmb_held.addItem("Where it touches the body", "body")
        self.cmb_held.setToolTip("Top edge: skirts and capes. Where it touches the body: hair and things that hang on by one side.")
        self.cmb_held.activated.connect(lambda _i: self._change(swing={**(self.part.get("swing") or SWING), "held": self.cmb_held.currentData()}))
        m.addLayout(row(label("Held at", wrap=False), self.cmb_held, stretch=1))
        self.b_walk = button("Show it walking", lambda: self.win.preview.walk(), "Plays a walk or a run in the 3D view")
        m.addWidget(self.b_walk)
        m.addWidget(label("Try this before you paint: the model may still be plain.", dim=True))
        b.addWidget(self.more_swing)
        return self.box_swing

    def _swing_live(self, **new: Any) -> None:
        if self.part and self.part.get("swing"):
            self._live(swing={**self.part["swing"], **new})

    def _show_swing(self) -> None:
        """The option for the user's own things: a piece of the own body, or a model that was put on a part."""
        p = self.part
        if not p:
            return
        s = p.get("swing")
        stiff = bool(self.look) and len(self.look.asset.skeleton.bones) < 2
        self.box_swing.setVisible(bool(p.get("model") or self._own()) and not p.get("hide") and (bool(s) or not stiff))
        self.chk_swing.setChecked(bool(s))
        self.more_swing.setVisible(bool(s))
        if s and not self.s_loose._dragging:
            self.s_loose.setValue(s.get("loose", SWING["loose"]))
        if s:
            self.cmb_held.setCurrentIndex(self.cmb_held.findData(s.get("held", SWING["held"])))
        why = self.win.preview.why_stiff(p["id"]) if s else ""
        self.lbl_swing.setText(why)
        self.lbl_swing.setVisible(bool(why))
        self.b_walk.setText("Stop walking" if self.win.preview.walks() else "Show it walking")

    def _guard(self, fn: Any, *args: Any) -> None:
        try:
            fn(*args)
        except ModError as exc:
            self.win.jobs.on_error(exc)


    @property
    def look(self) -> Any:
        return self.win.preview.look

    @property
    def pieces(self) -> model_parts.Parts:
        """What can be picked: the hero's own parts, and those of the user's body when it is on."""
        return getattr(self.win.preview.edited, "pieces", None) or self.look.pieces

    def _fitted_now(self) -> None:
        """Another model is on, or in another position: what is picked is looked up on it."""
        if self.look and self.pieces is not self._pieces:
            self._pieces, self._surface = self.pieces, None
            if self.part and not self._worn():
                self.sel = self.pieces.valid(self.part.get("sel") or {})
                if not self.sel and not self.kept:
                    self.part = None
            if self.at and (self.at[0] not in self.pieces.regions or self.at[1] >= len(self.pieces.regions[self.at[0]].tri)):
                self.at = None
            self.all.clear()
            self._fill_all()
            self._fill_done(self._stored())
            self._show()
        self._check_room()
        self._show_points()

    def _own(self) -> bool:
        """The open part is a piece of the user's own body."""
        return bool(self.part) and part_edit.is_own(self.part)

    def set_hero(self) -> None:
        if self.win.accessories:
            self.win.accessories.title()
        self._later.stop()
        self.part, self.sel, self.at, self.kept, self._drag, self._surface = None, {}, None, False, None, None
        self._pieces, self.waiting = None, ""
        self.all.clear()
        self.done.clear()
        self._show()

    def ready(self) -> None:
        look = self.look
        self.win.jobs.run("pieces", lambda: look.pieces, lambda _p: look is self.look and self._fill_all(), light=True)
        self.refresh()

    def _stored(self) -> list[dict[str, Any]]:
        return self.page._edit().get("parts") or [] if self.look else []

    def refresh(self) -> None:
        """The project has changed: by this panel, by undo or by another project."""
        if not self.look:
            return
        parts = self._stored()
        if self.part:
            now = next((p for p in parts if p["id"] == self.part["id"]), None)
            if now:
                if now.get("sel") != self.part.get("sel"):
                    self.sel, self._surface = self.pieces.valid(now.get("sel") or {}), None
                self.part, self.kept = copy.deepcopy(now), True
                self._seated()
            elif self.kept and self._worn():
                self.part, self.sel, self.kept = None, {}, False
            elif self.kept:
                self.part, self.kept = {k: v for k, v in self.part.items() if k in ("id", "name", "sel", "with")}, False
        self._fill_done(parts)
        self._show()

    def _fill_done(self, parts: list[dict[str, Any]]) -> None:
        self.done.blockSignals(True)
        self.done.clear()
        for p in parts:
            lost = len(self.pieces.valid(p.get("sel") or {})) < len(p.get("sel") or {})
            it = QListWidgetItem(f"{p.get('name') or 'Part'}: {summary(p)}" + (("  (its piece of your model is turned off)" if part_edit.is_own(p) else "  (changed by a game update: pick it again)") if lost else ""), self.done)
            it.setData(PATH, p["id"])
            it.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Checked if p.get("on", True) else Qt.CheckState.Unchecked)
            it.setSelected(bool(self.part) and p["id"] == self.part["id"])
        self.done.blockSignals(False)
        _fit(self.done, 170)
        self.sec_done.setVisible(bool(parts))

    def _fill_all(self) -> None:
        if not self.look or self.sec_all.body.isHidden() or self.all.count() or self.win.jobs.has("pieces"):
            return
        e = self.page._edit()
        gone = e.get("replace") or [] if e.get("file") else []
        self._shown_names = [s for s in self.pieces.all_parts() if part_edit.model_parts_base(next(iter(s))) not in gone]
        seen: dict[str, int] = {}
        for i, s in enumerate(self._shown_names):
            n = self.pieces.name(s)
            seen[n] = seen.get(n, 0) + 1
            it = QListWidgetItem(n + (f" ({seen[n]})" if seen[n] > 1 else ""), self.all)
            it.setData(PATH, i)

    def _from_list(self, i: int) -> None:
        s = self._shown_names[i]
        k = next(iter(s))
        self.at, self.level = (k, int(np.nonzero(s[k])[0][0])), "part"
        self._take(s)


    def _entry_at(self, key: str, face: int) -> dict[str, Any] | None:
        """The changed part a triangle belongs to; of several the smallest, as that one is what is seen."""
        best, size = None, 0
        for p in self._stored():
            if not p.get("on", True):
                continue
            s = self.pieces.valid(p.get("sel") or {})
            n = sum(int(m.sum()) for m in s.values())
            if key in s and s[key][face] and (best is None or n <= size):
                best, size = p, n
        return best

    def _hit(self, at: dict[str, Any] | None, more: bool) -> None:
        if not self.look or self.brush.current():
            return
        if at is None:
            if not more:
                self._take({})
            return
        if at["key"].startswith("model:"):
            self.open(at["key"][6:])
            self._use_waiting(at)
            return
        key, face = at["key"], at["face"]
        if more and self.part:
            if self.sel and key.startswith(part_edit.OWN) != self._own():
                self.win.say("Your own model and the game's parts can't be changed together. Click one of them without Ctrl first.")
                return
            new = self.pieces.pick(key, face)
            inside = key in self.sel and self.sel[key][face]
            self._reshape(merged(self.sel, new, not inside))
        elif not more and (p := self._entry_at(key, face)):
            self.at, self.level = (key, face), "part"
            self.open(p["id"])
        else:
            self.at, self.level = (key, face), "part"
            self._take(self.pieces.pick(key, face))
        if not more:
            self._use_waiting(at)

    def _use_waiting(self, at: dict[str, Any]) -> None:
        if self.waiting and self.part:
            file, self.waiting = self.waiting, ""
            QTimer.singleShot(0, lambda: self._guard(self._use, file, at))

    def wait_with(self, file: str) -> None:
        """This file goes onto the part that is clicked next."""
        self.waiting = file
        self.win.say(f"Now click the part of the hero that {Path(file).name} is for.")

    def _over(self, at: dict[str, Any] | None) -> None:
        self._marks()
        if not self.look or not at or not at["key"]:
            self.vp.setCursor(Qt.CursorShape.ArrowCursor)
            self.vp.update()
            return
        self.vp.setCursor({"": Qt.CursorShape.PointingHandCursor, "brush": Qt.CursorShape.CrossCursor}.get(self._grab(at), Qt.CursorShape.SizeAllCursor))
        if self.brush.current() and not at["key"].startswith("model:"):
            near = {at["key"]: self._near(at)}
        elif at["key"].startswith("model:"):
            near = {at["key"]: True}
        else:
            p = self._entry_at(at["key"], at["face"])
            near = self.pieces.valid(p["sel"]) if p else self.pieces.pick(at["key"], at["face"])
        if self.brush.current() or not same_marks(near, self.vp.outline):
            self.vp.marks.append((near, HOVER))
        self.vp.update()

    def _marks(self, flash: bool = False) -> None:
        self.vp.marks = [(self.vp.outline, FLASH)] if flash else []
        self.vp.update()

    def _take(self, sel: model_parts.Selection) -> None:
        """Pick these triangles. A part that was changed before is opened again."""
        self._finish()
        if not sel:
            self.part, self.sel, self.kept, self._surface = None, {}, False, None
        else:
            old = next((p for p in self._stored() if same(self.pieces.valid(p.get("sel") or {}), sel)), None)
            if old:
                self.open(old["id"])
                return
            self.part = {"id": new_id(), "name": self.pieces.name(sel), "sel": model_parts.pack(sel)}
            self.sel, self.kept, self._surface = sel, False, None
            self._find_attached()
        self._fill_done(self._stored())
        self._show(True)

    def _find_attached(self) -> None:
        look, part, sel = self.look, self.part, self.sel
        self._attached: dict[str, Any] = {}
        if self._own():
            return

        def ok(got: model_parts.Selection) -> None:
            if self.part and self.part["id"] == part["id"] and look is self.look and self.sel is sel and got and "with" not in self.part:
                self._attached = model_parts.pack(got)
                if not self.kept:
                    self.part["with"] = self._attached
                self._show()

        self.win.jobs.run("attached", lambda: look.pieces.attached(sel), ok, lambda _e: None, light=True)

    def open(self, pid: str) -> None:
        """Work on a part that was changed before."""
        p = next((p for p in self._stored() if p["id"] == pid), None)
        if not p:
            return
        self._finish()
        self.part, self.kept = copy.deepcopy(p), True
        self.sel, self._surface = self.pieces.valid(p.get("sel") or {}), None
        self._seated()
        self._attached = p.get("with") or {}
        if not self._attached and self.sel and not self._own():
            look, sel = self.look, self.sel
            self.win.jobs.run("attached", lambda: look.pieces.attached(sel), lambda got: self._found(sel, got), lambda _e: None, light=True)
        if self.at is None and self.sel:
            k = next(iter(self.sel))
            self.at = (k, int(np.nonzero(self.sel[k])[0][0]))
        self._fill_done(self._stored())
        self._show(True)

    def _found(self, sel: model_parts.Selection, got: model_parts.Selection) -> None:
        if self.sel is sel:
            self._attached = model_parts.pack(got)
            self._show()

    def _reshape(self, sel: model_parts.Selection) -> None:
        """Other triangles for the open part; its changes go along."""
        if not self.part:
            return
        if not sel:
            if self.kept:
                raise ModError("This would leave nothing of the part. Use \"Undo all changes on this part\" to get rid of it.")
            self._take({})
            return
        auto = self.part.get("name") == self.pieces.name(self.sel)
        self.sel, self._surface = sel, None
        self.part["sel"] = model_parts.pack(sel)
        if auto:
            self.part["name"] = self.pieces.name(sel)
        had = self.part.pop("with", None)
        if self.kept:
            if had:
                self.part["with"] = model_parts.pack(self.pieces.attached(sel))
            self._commit()
        else:
            self._find_attached()
        self._show(True)

    def _step(self, way: int) -> None:
        """A finer or coarser piece around the clicked point. Changes that were made on the open part stay there; the new piece gets its own."""
        if not self.at or not self.part:
            return
        levels = model_parts.LEVELS
        i = levels.index(self.level)
        now = sum(int(m.sum()) for m in self.sel.values())
        while 0 <= i + way < len(levels):
            i += way
            s = self.pieces.pick(*self.at, levels[i])
            n = sum(int(m.sum()) for m in s.values())
            if n < now if way < 0 else n > now:
                self.level = levels[i]
                self._take(s)
                return
        self.win.say("There is no smaller piece here. \"Fine-tune what is picked\" lets you paint it by hand." if way < 0 else "This is already the biggest piece here. Hold Ctrl and click to add others.")

    def _alike(self) -> None:
        more = {k: m for k, m in self.pieces.alike(self.sel).items() if k.startswith(part_edit.OWN) == self._own()}
        if same(more, self.sel):
            self.win.say("No other part here has the same shape.")
        else:
            self._reshape(more)


    def _tool_changed(self, which: str) -> None:
        if which == "tool" and self.tool.current():
            self.ptool.setCurrent("")
            self.brush.setCurrent("")
        elif which == "ptool" and self.ptool.current():
            self.tool.setCurrent("")
            self.brush.setCurrent("")
        elif which == "brush" and self.brush.current():
            self.tool.setCurrent("")
            self.ptool.setCurrent("")
        self._hint()

    def _hint(self) -> None:
        t = self.tool.current()
        pt = self.ptool.current()
        words = {"move": "Drag the part to move it", "turn": "Drag the part to turn it", "size": "Drag the part to resize it"}
        pwords = {"move": "Drag on the part to move the picture", "turn": "Drag on the part to turn the picture", "size": "Drag on the part to resize the picture"}
        self.vp.hint = ("Paint over the model to change what is picked" if self.brush.current() else
                        f"{words[t]}  ·  Drag beside it: turn the view" if t and self.part else
                        f"{pwords[pt]}  ·  Drag beside it: turn the view" if pt and self.part and self._now() else
                        "Drag the picture to move it  ·  Ctrl + wheel: size  ·  Shift + wheel: turn" if self.part and self.part.get("prints") else
                        "Click a part to change it  ·  Ctrl: pick several  ·  Drag: turn  ·  Right drag: move")
        self.vp.overlay.update()

    def _show(self, flash: bool = False) -> None:
        p = self.part
        self.lbl_start.setVisible(not p)
        self.box.setVisible(bool(p))
        whole = {f"model:{p['id']}": True} if p and p.get("model") else {}
        self.vp.outline = {**self.sel, **whole} if p else {}
        self._marks(flash and bool(p))
        if flash:
            self._flash.start()
        self._hint()
        if not p:
            self.brush.setCurrent("")
            self.ptool.setCurrent("")
            return
        if not self.ed_name.hasFocus():
            self.ed_name.setText(p.get("name") or "")
        self.lbl_state.setText((summary(tidy(copy.deepcopy(p))).capitalize() or "Not changed yet") + ("" if p.get("on", True) else " (switched off)"))
        self.b_hide.setText("Show it again" if p.get("hide") else "Hide it")
        worn = self._worn()
        for w in (self.b_small, self.b_big, self.b_like, self.b_hide, self.b_picture, self.b_swap, self.b_add, self.b_keep, self.sec_color, self.sec_brush, self.chk_stiff, self.b_gone):
            w.setVisible(not worn)
        own = self._own()
        self.b_keep.setVisible(not worn and not own)
        self.b_no_texture.setText("Back to your model's texture" if own else "Back to the game's texture")
        self.b_texture.setToolTip(("A picture laid out like your model's texture. " if own else "A picture laid out like the game's own texture. ") + "For a logo or pattern, use \"Put a picture on it\".")
        self.cmb_spot.setVisible(worn)
        self.sec_model._header.setText("Where it is worn" if worn else "Your model here")
        self.b_reset.setText("Take it off" if worn else "Undo all changes on this part")
        self.b_reset.setToolTip("" if worn else "It looks as in your file again" if own else "The part looks like the game's own again")
        if worn:
            self.cmb_spot.setCurrentIndex(self.cmb_spot.findData(p["model"]["spot"]))
        many = bool(self._things())
        self.chk_with.setVisible(many)
        self.chk_with.setChecked(bool(p.get("with")))
        m = p.get("model")
        self.what.setVisible(bool(m and m.get("add") and not worn))
        box = self._target()
        for (key, i), s in self.place.items():
            if s._dragging:
                continue
            v = box.get(key) or [PLAIN[key]] * 3
            s.setValue(float(np.prod(v)) ** (1 / 3) if i == 3 else v[i])
        self.sec_place.setEnabled(not p.get("hide"))
        self.b_blender.setEnabled(not p.get("hide"))
        self.sec_model.setVisible(bool(m))
        if m:
            self.lbl_model.setText(core.own_name(m["file"]))
            self.chk_stiff.setChecked(bool(m.get("stiff", m.get("add"))))
            self.chk_stiff.setVisible(not worn and not m.get("exact") and not p.get("swing"))
        gone = bool(p.get("hide")) or bool(m and not m.get("add"))
        for w in (self.sec_color, self.b_picture):
            w.setEnabled(not gone)
        if not any(s._dragging for s in self.colors.sliders.values()):
            self.colors.set(p.get("color"))
        self.lbl_texture.setText(f"Your texture: {core.own_name(p['picture'])}{Path(p['picture']).suffix}" if p.get("picture") else "")
        self.lbl_texture.setVisible(bool(p.get("picture")))
        self.b_no_texture.setVisible(bool(p.get("picture")))
        self.b_reset.setVisible(self.kept)
        self._fill_prints()
        self._check_room()
        self._show_points()
        self._show_swing()

    def _show_points(self) -> None:
        """How heavy the model of the open part is, and the switch when it matters."""
        look, m = self.look, (self.part or {}).get("model")
        if not m or m["file"] != self._light_file:
            self.lbl_light.hide()
            self.chk_light.hide()
            self._light_file = m["file"] if m else ""
        if not look or not m:
            return
        m = {k: m.get(k) for k in ("file", "skip", "all_points")}

        def count() -> tuple[int, tuple[int, int] | None]:
            prims = model_swap.shown(look.source(m["file"], True), m)
            return model_swap.points(prims), model_swap.told(prims) if model_swap.heavy(prims, m) else None

        def show(got: tuple[int, tuple[int, int] | None]) -> None:
            now = (self.part or {}).get("model") or {}
            if look is not self.look or any(now.get(k) != v for k, v in m.items()):
                return
            self._points = got[0]
            text = lighter_line(got[1], got[0], m)
            self.lbl_light.setText(text)
            self.lbl_light.setVisible(bool(text))
            self.chk_light.setChecked(not m["all_points"])
            self.chk_light.setVisible(got[0] > model_swap.MAX_VERTS or bool(m["all_points"]))

        self.win.jobs.run("part points", count, show, lambda _e: None, light=True)

    def _make_lighter(self, on: bool) -> None:
        part, look = self.part, self.look
        if not on:
            if self._points > model_swap.HARD_VERTS:
                self.chk_light.setChecked(True)
            may_keep(self._points)
            self._model_set(all_points=True)
            return
        self._finish()
        pid, m, key = part["id"], {**part["model"], "all_points": None}, ("part model", part["id"], "points")
        stop = self.lighter.begin(key)

        def ok(_told: Any) -> None:
            if look is self.look and self.part and self.part["id"] == pid:
                if (self.part.get("model") or {}).get("file") == m["file"]:
                    self._model_set(all_points=None)
                return
            stored = self._as_stored(look.hero, part)
            if (stored.get("model") or {}).get("file") == m["file"]:
                self._beside(look.hero, {**stored, "model": {**stored["model"], "all_points": None}})

        self.win.jobs.run(key, lambda: self.lighter.run(look.source(m["file"], True), m, stop), ok, busy="Fitting the model")

    def _check_room(self) -> None:
        """Shown when the preview is ready, as it works out how the part lies on its texture."""
        plan = getattr(self.win.preview.edited, "plan", None)
        self.lbl_poor.setVisible(bool(self.part and self.part.get("prints") and plan and any(self.part["id"] in d.ids and d.layout.poor for d in plan.dresses)))

    def _things(self) -> dict[str, Any]:
        return (self.part or {}).get("with") or getattr(self, "_attached", {})


    def _whole(self) -> dict[str, Any]:
        """The model edit with the open part as it is now."""
        e, mine = self.page._edit(), tidy(copy.deepcopy(self.part))
        parts = list(e.get("parts") or [])
        i = next((i for i, p in enumerate(parts) if p["id"] == mine["id"]), None)
        if not part_edit.changes(mine):
            parts = [p for p in parts if p["id"] != mine["id"]]
        elif i is None:
            parts.append(mine)
        else:
            parts[i] = mine
        return {**e, "parts": parts}

    def _live(self, **new: Any) -> None:
        """While the mouse is down: only the preview changes."""
        if not self.part:
            return
        self.win.preview.compare_edited()
        self.part.update(new)
        if self.part.get("on") is False:
            del self.part["on"]
        self.win.preview.live_change(self._whole(), tidy(copy.deepcopy(self.part)))

    def _commit(self) -> None:
        """The change is final: into the project, as one step of undo."""
        self._later.stop()
        if not self.part or not self.look:
            return
        self._drag = None
        e = self._whole()
        if (e.get("parts") or []) != self._stored():
            self.kept = any(p["id"] == self.part["id"] for p in e["parts"])
            self.page._save(e)
        else:
            self.win.preview.refresh()

    def _change(self, **new: Any) -> None:
        if self.part:
            m = new.get("model")
            if m and m.get("add") and self.part.get("swing") and not self.part.get("model"):
                self.part, self.kept = {"id": new_id(), "name": core.own_name(m["file"]), "sel": self.part["sel"]}, False
            self.part.update(new)
            self.part.pop("on", None)
            self._commit()

    def _finish(self) -> None:
        if self._later.isActive():
            self._commit()

    def _hide(self) -> None:
        self._change(hide=not self.part.get("hide"))

    def _along(self, on: bool) -> None:
        self.part["with"] = self._things() if on else None
        if self.kept:
            self._commit()

    def _renamed(self) -> None:
        name = self.ed_name.text().strip()
        if self.part and name and name != self.part.get("name"):
            self.part["name"] = name
            if self.kept:
                self._commit()

    def _worn(self) -> bool:
        """The open part is an accessory, which hangs on a spot of the body and not on something that was clicked."""
        return bool(((self.part or {}).get("model") or {}).get("spot"))

    def _seated(self) -> None:
        """An accessory that was never moved sits by the measures of the body that is there, and so it is moved from there."""
        if self._worn() and not any(self.part["model"].get(k) for k in ("move", "size")):
            self.part["model"]["body"] = True

    def _worn_at(self, spot: str) -> None:
        m = self.part["model"]
        if spot != m["spot"]:
            self.part["model"] = {k: v for k, v in m.items() if k not in ("move", "from")} | {"spot": spot, "body": True, "exact": None} | {
                "from": m["from"] if self._alike_spots(spot, m["spot"]) and m.get("from") else accessories.measure(self.look.source(m["file"], True).primitives, spot)}
            self._commit()

    @staticmethod
    def _alike_spots(a: str, b: str) -> bool:
        return a[:-2] == b[:-2] and a[-2:] in ("_l", "_r") and b[-2:] in ("_l", "_r")

    def _no_model(self) -> None:
        self._reset() if self._worn() else self._change(model=None)

    def _reset(self) -> None:
        if self._worn():
            pid = self.part["id"]
            e = self.page._edit()
            self.part, self.sel, self.kept = None, {}, False
            self.page._save({**e, "parts": [p for p in e.get("parts") or [] if p["id"] != pid]})
            self._show()
            return
        self.part = {k: v for k, v in self.part.items() if k in ("id", "name", "sel", "with")}
        self._commit()

    def _switch(self, pid: str, on: bool) -> None:
        e = self.page._edit()
        for p in e.get("parts") or []:
            if p["id"] == pid:
                p.pop("on", None)
                if not on:
                    p["on"] = False
        self.page._save(e)
