"""One part of a hero, changed in Blender: the button's work, the card for people who are new to Blender, and taking a save over."""

from __future__ import annotations

import copy
import json
import tempfile
from pathlib import Path
from typing import Any, Callable

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QGridLayout, QVBoxLayout

import modkit
import part_edit
from app import blender_window
from app.mod_preview import Look
from app.mod_widgets import button, label, row
from app.theme import C
from modkit import ModError
from tools import blender_part

HELP = [("Turn the view", "Hold the mouse wheel down and move the mouse. Roll it to get closer."),
        ("Move the part", "Press G, move the mouse, then click."),
        ("Make it bigger or smaller", "Press S, move the mouse, then click."),
        ("Save", "Press Ctrl+S. A moment later you see it here on the hero.")]


class Card(QFrame):
    """The four things somebody needs who has never used Blender. In the studio, as Blender has no room for it."""

    def __init__(self) -> None:
        super().__init__(objectName="BlenderCard")
        self.setStyleSheet(f"QFrame#BlenderCard {{ background: {C['panel2']}; border: 1px solid {C['accent']}; border-radius: 5px; }}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(6)
        self.lbl = label("")
        lay.addWidget(self.lbl)
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(3)
        for i, (what, how) in enumerate(HELP):
            grid.addWidget(label(f"<b>{what}</b>"), i, 0, Qt.AlignmentFlag.AlignTop)
            grid.addWidget(label(how), i, 1)
        grid.setColumnStretch(0, 2)
        grid.setColumnStretch(1, 5)
        lay.addLayout(grid)
        lay.addLayout(row(button("Got it", self.hide), label("Went wrong? Ctrl+Z takes the last step back, there and here.", dim=True), stretch=1))
        self.hide()

    def tell(self, name: str) -> None:
        self.lbl.setText(f"<b>{name}</b> opens in Blender. The rest of the hero is there too, grey and locked, so you can't break anything.")
        self.show()


def edit(panel: Any) -> None:
    """The open part into Blender. Without Blender the setup comes first, and then it goes on here."""
    win, look, part = panel.win, panel.look, panel.part
    if not look or not part:
        raise ModError("Click the part of the hero that you want to change first.")
    panel._finish()
    part, sel = copy.deepcopy(panel.part), {k: m.copy() for k, m in panel.sel.items()}
    if not blender_window.there(win):
        win.need(["blender"], lambda: _go(win, look.hero["id"], part, sel))
        return
    _go(win, look.hero["id"], part, sel)


def _go(win: Any, hero: str, part: dict[str, Any], sel: dict[str, np.ndarray], then: Callable[[Path], None] | None = None, fail: Callable[[BaseException], None] | None = None) -> None:
    """`then` gets the finished file, when Blender is not to be started with it; `fail` hears what went wrong."""
    look, game = win.preview.look, win.game
    if not look or look.hero["id"] != hero:
        raise ModError("Another hero is open now. Open the one you want to change and press the button again.")
    link, name = win.blender, part.get("name") or "Part"
    has = (part.get("model") or {}).get("file")
    if has:
        old = next((f for f in link.files_of(hero) if (n := link.notes[f.name]).get("part", {}).get("id") == part["id"] and n.get("made") == has), None)
        if old and not any((part["model"].get(k) for k in ("move", "turn", "size"))):
            if then:
                then(old)
                return
            blender_window.launch(game.blender, old)
            link.card.tell(name)
            win.say(f"{old.name} opens again, as you left it.")
            return
    shown, owners = win.preview.edited, list(win.preview.owners)
    if shown is None:
        raise ModError("Wait until the hero is loaded, then try again.")
    pieces = getattr(shown, "pieces", None) or look.pieces
    along = pieces.valid(part.get("with") or {}) if not has else {}
    keep = {k: sel.get(k, False) | along.get(k, False) for k in {*sel, *along}}

    def work() -> Path:
        mine, rest = blender_part.gather(shown, owners, keep, f"model:{part['id']}" if has else "")
        with blender_window.new_file(f"{look.hero['name']} {name}") as out:
            blender_part.make(game.blender, name, look.asset, mine, rest, out, {"hero": look.hero["name"], "part": name})
        return out

    def ok(out: Path) -> None:
        link.watch(out, look.hero)
        link.notes[out.name].update(part={k: part[k] for k in ("id", "name", "sel", "with") if part.get(k)}, always=True)
        link._keep()
        if then:
            then(out)
            return
        blender_window.launch(game.blender, out)
        link.card.tell(name)
        win.say(f"{name} opens in Blender. Save it there with Ctrl+S, and it shows up here.")
    win.jobs.run(("blender part", part["id"]), work, ok, fail, busy=f"Making {name} ready for Blender")


def for_panel(win: Any, hero: str, pid: str, then: Callable[[Path], None], fail: Callable[[BaseException], None]) -> None:
    """The same for the Deadlock panel, which asks for a part by its id."""
    panel = win.pages["models"].panel
    if not panel.look or panel.look.hero["id"] != hero:
        raise ModError("Another hero is open in the studio now. Pick the part again.")
    panel.open(pid)
    if not panel.part or panel.part["id"] != pid:
        raise ModError("This part is not in your mod any more.")
    if panel.part.get("hide"):
        raise ModError("This part is hidden. Show it again in the studio first.")
    _go(win, hero, copy.deepcopy(panel.part), {k: m.copy() for k, m in panel.sel.items()}, then, fail)


def changes(game: Any, look: Look, file: Path, got: dict[str, Any], part: dict[str, Any]) -> dict[str, Any]:
    """What a save has in it, in the form the Blender link knows."""
    new: dict[str, Any] = {"edits": [], "clips": {}, "longer": {}, "lost": [], "parts": [part.get("name") or "Part"], "part": part}
    if not got["changed"]:
        return new
    with tempfile.TemporaryDirectory(prefix="dms_part_") as tmp:
        f = Path(tmp) / "part.glb"
        blender_part.keep(got, file, look.asset, f)
        kept = modkit.keep_import(f, part.get("name") or "Part")
    part_edit.place_model(look.source(kept, True), look.asset, look.pieces, {"model": {"file": kept, "exact": True}}, {})
    return {**new, "edits": [{"type": "model", "path": look.hero["model"]}], "file": kept}


def use(win: Any, hero: dict[str, Any], new: dict[str, Any]) -> None:
    """Puts it where the part was. What was set on that part in the studio meanwhile is in its place already or stays."""
    panel, part = win.pages["models"].panel, new["part"]
    now = next((p for p in win.studio.edit("model", hero["model"]).get("parts") or [] if p["id"] == part["id"]), None)
    p = json.loads(json.dumps(now or part))
    how = {k: v for k, v in (p.get("model") or {}).items() if k in ("add", "spot", "body", "stiff", "all_points")}
    p.pop("hide", None)
    p["model"] = {**how, "file": new["file"], "exact": True, "game": True}
    panel._beside(hero, p)
    if win.preview.look and win.preview.look.hero["id"] == hero["id"]:
        win.preview.compare_edited()
        if panel.part and panel.part["id"] == p["id"]:
            panel.refresh()


__all__ = ["Card", "HELP", "changes", "edit", "for_panel", "use"]
