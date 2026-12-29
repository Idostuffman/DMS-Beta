"""The Effects page: other colours for a hero's abilities, gun and bullets."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QAbstractItemView, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget

import effect_motion
import effects
import modkit
from app import full_text
from app.mod_pages import Page
from app.mod_widgets import PATH, ColorPanel, Percent, label, scroll
from app.theme import C

ALL = "*"


class Swatches(QWidget):
    """The colours of an effect, above what they become."""

    ROW, GAP = 26, 4

    def __init__(self) -> None:
        super().__init__()
        self.colors: list[tuple[int, int, int]] = []
        self.change: dict[str, Any] = {}
        self.setFixedHeight(2 * self.ROW + self.GAP)

    def show_colors(self, colors: list[tuple[int, int, int]], change: dict[str, Any]) -> None:
        self.colors, self.change = colors, change
        self.setAccessibleName(", ".join(QColor(*effects.changed(c, change)).name() for c in colors))
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QColor(C["text"]))
        left = max(p.fontMetrics().horizontalAdvance(t) for t in ("Game", "Yours")) + 10
        for r, text in enumerate(("Game", "Yours")):
            y = r * (self.ROW + self.GAP)
            p.setPen(QColor(C["text"]))
            p.drawText(QRectF(0, y, left, self.ROW), Qt.AlignmentFlag.AlignVCenter, text)
            p.setPen(Qt.PenStyle.NoPen)
            w = (self.width() - left) / max(1, len(self.colors))
            for i, c in enumerate(self.colors):
                p.setBrush(QColor(*(effects.changed(c, self.change) if r else c)))
                p.drawRoundedRect(QRectF(left + i * w + 1, y, w - 2, self.ROW), 3, 3)
        p.end()


class EffectsPage(Page):
    TITLE = "Effects"
    TEXT = "Change the colours, size, speed and amount of the effects of abilities, the gun and its bullets. Pick an ability, or open it to change single effects. Hold Ctrl or Shift to pick several."

    def build(self) -> None:
        self.cat: dict[str, Any] | None = None
        self.paths: list[str] = []
        self.colors_of: dict[str, list[tuple[int, int, int]]] = {}
        self.able: dict[str, list[int]] = {}
        self.want = ""
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tree.setMinimumHeight(150)
        full_text.wrap(self.tree)
        self.tree.itemSelectionChanged.connect(self._picked)
        self.lay.addWidget(self.tree, 1)
        inner = QWidget()
        col = QVBoxLayout(inner)
        col.setContentsMargins(0, 0, 6, 0)
        col.setSpacing(6)
        self.lbl = label()
        self.lbl.setStyleSheet("font-weight: 600;")
        col.addWidget(self.lbl)
        self.swatches = Swatches()
        col.addWidget(self.swatches)
        self.colors = ColorPanel()
        self.colors.live.connect(self._live)
        self.colors.done.connect(self._done)
        col.addWidget(self.colors)
        self.moves: dict[str, Percent] = {}
        col.addWidget(label("Size, speed and amount"))
        for k, text, tip in (("size", "Size", "How big it is drawn and how far it spreads"), ("speed", "Speed", "Faster effects are over sooner"), ("amount", "Amount", "How many sparks, smoke puffs and pieces there are")):
            s = self.moves[k] = Percent(text, *effect_motion.LIMITS, 1.0)
            s.setToolTip(f"{tip}. Double-click to reset.")
            s.edit_finished.connect(lambda k=k: self._moved(k))
            col.addWidget(s)
        self.lbl_can = label("", dim=True)
        col.addWidget(self.lbl_can)
        self.note = label("The effects themselves only play in the game; here you see their colours. Press \"Try it\" to watch them there. Many effects glow, so dark colours look fainter there. "
                          "White parts take on a colour with \"Pick a colour\", not with \"Shift all colours\". General effects such as hit marks stay as they are. An effect marked \"also\" belongs to others too: it only changes when you pick it itself, and then for all of them.", dim=True)
        col.addWidget(self.note)
        col.addStretch(1)
        self.body = inner
        self.lay.addWidget(scroll(inner), 1)
        self._show()

    def set_hero(self, hero: dict[str, Any]) -> None:
        self.cat, self.paths, self.colors_of, self.able = None, [], {}, {}
        self.tree.clear()
        self._show()
        if self.win.page == "effects":
            self.on_show()

    def on_show(self) -> None:
        hero, game = self.win.hero, self.win.game
        if self.cat is not None or not hero or not game:
            return
        if hero.get("object"):
            self.lbl.setText(f"{hero['name']} has no effects that can be changed here. Pick a hero to colour abilities and guns.")
            return
        self.lbl.setText("Looking up the effects.")

        def ok(cat: dict[str, Any]) -> None:
            if hero is self.win.hero:
                self.cat = cat
                self._fill()

        self.win.jobs.run("effects", lambda: effects.catalog(game, hero.get("of", hero["id"])), ok, busy="Looking up the effects")

    def _fill(self) -> None:
        hero = self.win.game.main_form(self.win.hero)
        self.tree.blockSignals(True)
        self.tree.clear()
        if self.cat["groups"]:
            top = QTreeWidgetItem(self.tree, ["All effects"])
            top.setData(0, PATH, f"{hero['id']}/{ALL}")
        for g in self.cat["groups"]:
            it = QTreeWidgetItem(self.tree, [g["name"]])
            it.setData(0, PATH, f"{hero['id']}/{g['key']}")
            seen: dict[str, int] = {}
            for f in g["files"]:
                name = effects.file_name(f, hero)
                seen[name] = seen.get(name, 0) + 1
                also = self.cat["shared"].get(f, [])
                k = QTreeWidgetItem(it, [(name if seen[name] == 1 else f"{name} {seen[name]}") + (f" (also: {', '.join(also)})" if also else "")])
                k.setData(0, PATH, f"{hero['id']}/{g['key']}/{f}")
                k.setToolTip(0, f)
        self.tree.blockSignals(False)
        self._marks()
        self.select(self.want or (f"{hero['id']}/{self.cat['groups'][0]['key']}" if self.cat["groups"] else ""))
        self.want = ""
        self._show()

    def _items(self) -> list[QTreeWidgetItem]:
        tops = [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]
        return [x for t in tops for x in (t, *(t.child(i) for i in range(t.childCount())))]

    def _marks(self) -> None:
        for it in self._items():
            mine = self.win.studio.has("effect", it.data(0, PATH))
            f = it.font(0)
            f.setBold(mine)
            it.setFont(0, f)
            it.setForeground(0, QColor(C["accent"] if mine else C["text"]))

    def select(self, path: str) -> None:
        if self.cat is None:
            self.want = path
            return
        for it in self._items():
            if it.data(0, PATH) == path:
                self.tree.setCurrentItem(it)
                self.tree.scrollToItem(it)

    def on_change(self, kind: str, path: str) -> None:
        if kind in ("", "effect"):
            self._marks()
            self._show()


    def _picked(self) -> None:
        now = self.tree.currentItem()
        paths = [it.data(0, PATH) for it in self.tree.selectedItems()]
        if now and now.data(0, PATH) in paths:
            paths.sort(key=lambda p: p != now.data(0, PATH))
        self.paths = paths
        self._show()

    def _files(self, path: str) -> list[str]:
        _hero, key, *file = path.split("/", 2)
        return file or [f for g in self.cat["groups"] if key in (ALL, g["key"]) for f in g["files"] if f not in self.cat["shared"]]

    def _own(self, path: str) -> dict[str, Any] | None:
        """The colours stored for exactly this entry."""
        e = modkit.find_edit(self.win.studio.project, "effect", path)
        return e.get("color") if e and e.get("on", True) else None

    def _motion(self, path: str, own: bool = True) -> dict[str, Any]:
        """Size, speed and amount that count here. `own`: False leaves out what is stored for exactly this entry."""
        hero, key, *file = path.split("/", 2)
        for p in ((path,) if file and file[0] in self.cat["shared"] else (path, f"{hero}/{key}", f"{hero}/{ALL}"))[0 if own else 1:]:
            e = modkit.find_edit(self.win.studio.project, "effect", p) if p != path or own else None
            if e and e.get("on", True) and e.get("motion"):
                return e["motion"]
        return {}

    def _moved(self, key: str) -> None:
        if not self.paths or not self.cat:
            return
        studio, hero, v, out = self.win.studio, self.win.game.main_form(self.win.hero), self.moves[key].value(), []
        for p in self.paths:
            e = studio.edit("effect", p)
            m = {**{k: x for k, x in self._motion(p).items() if k != "own"}, key: v}
            above = self._motion(p, own=False)
            same = all(abs(m.get(k, 1.0) - above.get(k, 1.0)) < 1e-3 for k in effect_motion.DEFAULTS)
            e["motion"] = {} if same else {**m, "own": True}
            out.append(self.labelled(e, self._name(p), hero=hero))
        studio.put_all(out)
        studio.touch("effect", self.paths[0] if len(self.paths) == 1 else "")
        studio.save()

    def _color(self, path: str) -> dict[str, Any]:
        """The colours that count: its own, else those of its ability, else those for everything."""
        hero, key, *file = path.split("/", 2)
        for p in (path,) if file and file[0] in self.cat["shared"] else (path, f"{hero}/{key}", f"{hero}/{ALL}"):
            if (c := self._own(p)) is not None:
                return c
        return {}

    def _name(self, path: str) -> str:
        return next((it.text(0) if not it.parent() else f"{it.parent().text(0)}, {it.text(0)}" for it in self._items() if it.data(0, PATH) == path), path)

    def _show(self) -> None:
        on = bool(self.paths and self.cat)
        self.colors.setEnabled(on)
        for s in self.moves.values():
            s.setEnabled(on)
        self.lbl_can.setVisible(on)
        self.swatches.setVisible(on)
        if not on:
            if self.cat is not None and not self.cat["groups"]:
                self.lbl.setText("No effects were found for this hero.")
            elif self.cat is not None:
                self.lbl.setText("Pick an ability or an effect above.")
            self.colors.set(None)
            for s in self.moves.values():
                s.setValue(1.0)
            return
        path = self.paths[0]
        self.lbl.setText(self._name(path) if len(self.paths) == 1 else f"{len(self.paths)} picked. What you change here changes on all of them.")
        self.colors.set(self._color(path))
        self._swatches(self.colors.value())
        move = self._motion(path)
        for k, s in self.moves.items():
            s.setValue(move.get(k, 1.0))
        self._say_can()
        if path not in self.colors_of:
            game, files, cat = self.win.game, self._files(path), self.cat

            def work() -> tuple[list[tuple[int, int, int]], list[int]]:
                found = list(effects.texts(game, files).values())
                able = [effect_motion.can(t) for t in found]
                return effects.palette(found), [len(found), *(sum(k in a for a in able) for k in effect_motion.DEFAULTS)]

            def ok(out: tuple[list[tuple[int, int, int]], list[int]]) -> None:
                if cat is self.cat:
                    self.colors_of[path], self.able[path] = out
                    self._say_can()
                    if self.paths and self.paths[0] == path:
                        self._swatches(self.colors.value())

            self.win.jobs.run("effect colours", work, ok, light=True)

    def _say_can(self) -> None:
        got = self.able.get(self.paths[0]) if self.paths else None
        if not got:
            self.lbl_can.setText("")
            return
        n, *k = got
        for s, x in zip(self.moves.values(), k):
            s.setEnabled(x > 0)
        if n == 1:
            no = [t.lower() for t, x in zip(("Size", "Speed", "Amount"), k) if not x]
            self.lbl_can.setText(f"The {' and '.join(no)} of this one can't be changed, as the game decides it while playing." if no else "")
        else:
            self.lbl_can.setText(f"Of these {n} effects, size changes {k[0]}, speed {k[1]} and amount {k[2]}. The rest show an ability's real range or time, or are single beams and flashes, and stay right.")

    def _swatches(self, color: dict[str, Any]) -> None:
        self.swatches.show_colors(self.colors_of.get(self.paths[0], []) if self.paths else [], color)


    def _live(self, color: dict[str, Any]) -> None:
        self._swatches(color)

    def _done(self, color: dict[str, Any]) -> None:
        if not self.paths or not self.cat:
            return
        studio, hero = self.win.studio, self.win.game.main_form(self.win.hero)
        plain = all(color[k] == v for k, v in modkit.COLOR_DEFAULTS.items() if k != "tint")
        out = []
        for p in self.paths:
            e = studio.edit("effect", p)
            e.pop("color", None)
            above = {**modkit.COLOR_DEFAULTS, **self._above(p)}
            if not (self.colors.resetting or plain and all(above[k] == v for k, v in modkit.COLOR_DEFAULTS.items() if k != "tint")):
                e["color"] = {**color, "own": True}
            out.append(self.labelled(e, self._name(p), hero=hero))
        studio.put_all(out)
        studio.touch("effect", self.paths[0] if len(self.paths) == 1 else "")
        studio.save()

    def _above(self, path: str) -> dict[str, Any]:
        hero, key, *file = path.split("/", 2)
        if file:
            return {} if file[0] in self.cat["shared"] else self._color(f"{hero}/{key}")
        return {} if key == ALL else self._own(f"{hero}/{ALL}") or {}
