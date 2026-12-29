"""Game text and localization editor: hero names, lore, loading screens, main menu, item text, and all game strings."""

from __future__ import annotations

import html
import json
import re
from pathlib import Path
from typing import Any

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import QCheckBox, QDialog, QHBoxLayout, QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit, QTextBrowser, QVBoxLayout, QWidget

import game_text
import modkit
from app import full_text, mod_core as core
from app.mod_widgets import button, label, open_size, row
from app.theme import C
from modkit import ModError

MAX_ROWS = 1200


def _same_keys(window: QDialog, win: Any) -> None:
    for keys, fn in (("Ctrl+Z", win.undo), ("Ctrl+Y", win.redo), ("Ctrl+Shift+Z", win.redo), ("Ctrl+S", win.save)):
        QShortcut(QKeySequence(keys), window).activated.connect(fn)


def render_preview_html(text: str) -> str:
    """Format Deadlock localization tags (`<span class="highlight">`, `{g:citadel_binding:...}`, etc.) as clean HTML."""
    s = html.escape(text or "")
    s = re.sub(r"&lt;span\s+class=(?:&quot;|&#x27;)highlight(?:&quot;|&#x27;)&gt;(.*?)&lt;/span&gt;",
               rf"<b style='color:{C['accent']};'>\1</b>", s, flags=re.S | re.I)
    s = re.sub(r"&lt;span\s+class=(?:&quot;|&#x27;)diminish(?:&quot;|&#x27;)&gt;(.*?)&lt;/span&gt;",
               rf"<span style='color:{C['dim']};'>\1</span>", s, flags=re.S | re.I)
    s = re.sub(r"&lt;br\s*/?&gt;", "<br/>", s, flags=re.I)
    s = re.sub(r"\{g:citadel_binding:(?:&#x27;|&quot;)([^}&]+)(?:&#x27;|&quot;)\}",
               r"<span style='background:#434648; color:#fff; padding:1px 5px; border-radius:3px;'>[\1]</span>", s)
    s = re.sub(r"\{g:citadel_inline_attribute:(?:&#x27;|&quot;)([^}&]+)(?:&#x27;|&quot;)\}",
               rf"<b style='color:{C['accent']};'>[\1]</b>", s)
    s = re.sub(r"\{([sdfi]:[^}]+)\}", rf"<span style='color:{C['dim']};'>[\1]</span>", s)
    s = s.replace("\n", "<br/>")
    return f"<div style='color:{C['text']}; line-height:1.35;'>{s}</div>"


class TextWindow(QDialog):
    """Edit any localized text in Deadlock (hero lore, loading screens, main menu, items, and all strings)."""

    def __init__(self, win: Any) -> None:
        super().__init__(win)
        self.win = win
        self.game = win.game
        self.setWindowTitle("Game Text & Loading Screens")
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
        self.setMinimumSize(940, 560)
        open_size(self, 1140, 720)
        self._rows: list[dict[str, str]] = []
        self._cur: dict[str, str] | None = None
        self._target_file = ""

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(8)

        top = QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(label("Category:", wrap=False))
        self.cmb_cat = full_text.FitCombo()
        for k, name in game_text.CATEGORIES:
            self.cmb_cat.addItem(name, k)
        self.cmb_cat.activated.connect(lambda _i: self._reload_catalog())
        top.addWidget(self.cmb_cat)

        top.addWidget(label("Language:", wrap=False))
        self.cmb_lang = full_text.FitCombo()
        self.cmb_lang.activated.connect(lambda _i: self._reload_catalog())
        top.addWidget(self.cmb_lang)

        self.ed_search = QLineEdit(placeholderText="Search text or token name...")
        self.ed_search.textChanged.connect(self._fill_list)
        top.addWidget(self.ed_search, 1)

        self.chk_changed = QCheckBox("Changed only")
        self.chk_changed.toggled.connect(lambda _on: self._fill_list())
        top.addWidget(self.chk_changed)

        self.chk_vo = QCheckBox("Voice subtitles")
        self.chk_vo.setVisible(False)
        self.chk_vo.toggled.connect(lambda _on: self._reload_catalog())
        top.addWidget(self.chk_vo)
        root.addLayout(top)

        body = QHBoxLayout()
        body.setSpacing(12)

        left = QWidget()
        left.setFixedWidth(400)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(6)
        self.lbl_count = label("", dim=True)
        ll.addWidget(self.lbl_count)
        self.list = QListWidget()
        full_text.wrap(self.list)
        self.list.currentItemChanged.connect(self._picked)
        ll.addWidget(self.list, 1)
        body.addWidget(left)

        right = QVBoxLayout()
        right.setSpacing(6)
        self.lbl_token = label("Pick a text line on the left", wrap=True)
        self.lbl_token.setStyleSheet("font-weight: 600;")
        right.addWidget(self.lbl_token)
        self.lbl_file = label("", dim=True)
        right.addWidget(self.lbl_file)
        right.addWidget(label("Original text in the game:", dim=True))
        self.ed_orig = QPlainTextEdit(readOnly=True)
        self.ed_orig.setMinimumHeight(110)
        right.addWidget(self.ed_orig, 1)
        right.addWidget(label("Your text:", dim=True))
        self.ed_new = QPlainTextEdit()
        self.ed_new.setMinimumHeight(110)
        self.ed_new.textChanged.connect(self._update_preview)
        right.addWidget(self.ed_new, 1)
        right.addWidget(label("In-game preview:", dim=True))
        self.preview_box = QTextBrowser()
        self.preview_box.setMaximumHeight(92)
        self.preview_box.setStyleSheet(f"background: {C['list']}; border: 1px solid {C['edge']}; padding: 4px;")
        right.addWidget(self.preview_box)

        self.b_apply = button("Apply", self._apply, "Save this text change into your mod", primary=True)
        self.b_reset_one = button("Reset this text", self._reset_one, "Restore this line back to the game's original text")
        self.b_reset_all = button("Reset all text", self._reset_all, "Remove every text change in this mod")
        right.addLayout(row(self.b_apply, self.b_reset_one, self.b_reset_all))

        self.b_export = button("Export JSON...", self._export_json, "Save all your text changes to a .json file")
        self.b_import = button("Import JSON...", self._import_json, "Load text changes from a .json file")
        self.lbl_status = label("", dim=True)
        right.addLayout(row(self.b_export, self.b_import, stretch=0))
        right.addWidget(self.lbl_status)
        body.addLayout(right, 1)
        root.addLayout(body, 1)

        _same_keys(self, win)
        win.studio.changed.connect(self._studio_changed)
        self._load()

    def _load(self) -> None:
        self.game = self.win.game
        if not self.game:
            return
        cur_lang = self.cmb_lang.currentData() or "english"
        self.cmb_lang.blockSignals(True)
        self.cmb_lang.clear()
        for lang in game_text.languages(self.game):
            self.cmb_lang.addItem(lang.replace("_", " ").title(), lang)
        self.cmb_lang.setCurrentIndex(max(0, self.cmb_lang.findData(cur_lang)))
        self.cmb_lang.blockSignals(False)
        self._reload_catalog()

    def focus_file(self, rel_file: str) -> None:
        """Open on the category matching `rel_file` when jumping from Changes in this mod."""
        self._target_file = rel_file
        if "citadel_mods" in rel_file or "citadel_gc_mod_names" in rel_file:
            cat = "items"
        elif "citadel_heroes" in rel_file:
            cat = "hero"
        elif "citadel_main" in rel_file:
            cat = "menu"
        else:
            cat = "all"
        idx = self.cmb_cat.findData(cat)
        if idx >= 0 and idx != self.cmb_cat.currentIndex():
            self.cmb_cat.setCurrentIndex(idx)
        self._reload_catalog()

    def set_hero(self) -> None:
        if self.isVisible() and self.cmb_cat.currentData() == "hero":
            self._reload_catalog()

    def _all_changes(self) -> dict[tuple[str, str], str]:
        out: dict[tuple[str, str], str] = {}
        for e in self.win.studio.edits:
            if e["type"] == "text":
                for tok, val in (e.get("changes") or {}).items():
                    out[(e["path"], tok)] = str(val)
        return out

    def _reload_catalog(self) -> None:
        if not self.win.game:
            return
        game = self.win.game
        cat = self.cmb_cat.currentData() or "hero"
        lang = self.cmb_lang.currentData() or "english"
        hero = self.win.hero
        include_vo = self.chk_vo.isChecked()
        self.chk_vo.setVisible(cat == "all")

        def work() -> list[dict[str, str]]:
            return game_text.catalog(game, lang=lang, hero=hero, category=cat, include_vo=include_vo)

        def ok(rows: list[dict[str, str]]) -> None:
            self._rows = rows
            self._fill_list()

        self.win.jobs.run("text catalog", work, ok, busy="Reading game text")

    def _fill_list(self) -> None:
        q = self.ed_search.text().strip().lower().split()
        changed_only = self.chk_changed.isChecked()
        changes = self._all_changes()
        cur_key = (self._cur["file"], self._cur["token"]) if self._cur else None

        matched: list[dict[str, str]] = []
        for r in self._rows:
            is_chg = (r["file"], r["token"]) in changes
            if changed_only and not is_chg:
                continue
            if self._target_file and changed_only and r["file"] != self._target_file:
                continue
            if q:
                hay = f"{r['token']} {r['original']} {changes.get((r['file'], r['token']), '')}".lower()
                if not all(w in hay for w in q):
                    continue
            matched.append(r)

        shown = matched[:MAX_ROWS]
        self.list.blockSignals(True)
        self.list.clear()
        sel_row = -1
        for i, r in enumerate(shown):
            k = (r["file"], r["token"])
            is_chg = k in changes
            text = ("✓ " if is_chg else "") + r["label"]
            it = QListWidgetItem(text, self.list)
            it.setData(Qt.ItemDataRole.UserRole, r)
            if is_chg:
                it.setForeground(QColor(C["accent"]))
            if cur_key == k or (sel_row < 0 and self._target_file and r["file"] == self._target_file and is_chg):
                sel_row = i
        self.list.blockSignals(False)
        self._target_file = ""

        extra = f" (showing first {MAX_ROWS} — search to narrow down)" if len(matched) > MAX_ROWS else ""
        self.lbl_count.setText(f"{len(matched)} text line{'s' if len(matched) != 1 else ''}{extra}")
        self.b_reset_all.setEnabled(bool(changes))
        self.b_export.setEnabled(bool(changes))
        if shown:
            self.list.setCurrentRow(max(0, sel_row))
        else:
            self._picked(None)

    def _update_preview(self) -> None:
        self.preview_box.setHtml(render_preview_html(self.ed_new.toPlainText()))

    def _picked(self, it: QListWidgetItem | None) -> None:
        r = it.data(Qt.ItemDataRole.UserRole) if it else None
        self._cur = r
        on = r is not None
        for w in (self.ed_new, self.b_apply):
            w.setEnabled(on)
        if not on:
            self.lbl_token.setText("Pick a text line on the left")
            self.lbl_file.setText("")
            self.ed_orig.clear()
            self.ed_new.clear()
            self.b_reset_one.setEnabled(False)
            return
        changes = self._all_changes()
        val = changes.get((r["file"], r["token"]), r["original"])
        self.lbl_token.setText(r["token"])
        self.lbl_file.setText(r["file"])
        self.ed_orig.setPlainText(r["original"])
        self.ed_new.setPlainText(val)
        self.b_reset_one.setEnabled((r["file"], r["token"]) in changes)

    def _apply(self) -> None:
        if not self._cur:
            return
        rel, tok, orig = self._cur["file"], self._cur["token"], self._cur["original"]
        new_val = self.ed_new.toPlainText()
        e = self.win.studio.edit("text", rel)
        changes = dict(e.get("changes") or {})
        if new_val == orig:
            changes.pop(tok, None)
        else:
            changes[tok] = new_val
        e["changes"] = changes
        e["label"] = Path(rel).stem
        self.win.studio.put(e)
        self.lbl_status.setText("Saved change." if new_val != orig else "Restored to original text.")

    def _reset_one(self) -> None:
        if not self._cur:
            return
        rel, tok = self._cur["file"], self._cur["token"]
        e = self.win.studio.edit("text", rel)
        changes = dict(e.get("changes") or {})
        if tok in changes:
            changes.pop(tok)
            e["changes"] = changes
            e["label"] = Path(rel).stem
            self.win.studio.put(e)
            self.lbl_status.setText(f"Reset {tok}.")

    def _reset_all(self) -> None:
        todo = [e for e in list(self.win.studio.edits) if e["type"] == "text"]
        if not todo:
            return
        with self.win.studio.one_step():
            for e in todo:
                self.win.studio.remove(e)
        self.lbl_status.setText("All text changes removed.")

    def _export_json(self) -> None:
        by_file = {e["path"]: dict(e.get("changes") or {}) for e in self.win.studio.edits if e["type"] == "text" and e.get("changes")}
        if not by_file:
            return
        if f := core.save_file(self, "Export text changes", "deadlock_text_mod.json", "JSON (*.json)"):
            Path(f).write_text(json.dumps(by_file, indent=2, ensure_ascii=False), encoding="utf-8")
            self.lbl_status.setText(f"Saved {Path(f).name}.")

    def _import_json(self) -> None:
        f = core.pick_file(self, "Import text changes", "JSON (*.json)")
        if not f:
            return
        try:
            data = json.loads(Path(f).read_text(encoding="utf-8-sig"))
            if not isinstance(data, dict):
                raise ValueError
        except (OSError, ValueError):
            raise ModError(f"{Path(f).name} is not a valid text changes JSON file.") from None
        count = 0
        with self.win.studio.one_step():
            for rel, chg in data.items():
                if not isinstance(rel, str) or not isinstance(chg, dict):
                    continue
                e = self.win.studio.edit("text", rel)
                merged = {**dict(e.get("changes") or {}), **{str(k): str(v) for k, v in chg.items()}}
                e["changes"] = merged
                e["label"] = Path(rel).stem
                self.win.studio.put(e)
                count += len(chg)
        self.lbl_status.setText(f"Imported {count} text line{'s' if count != 1 else ''}.")

    def _studio_changed(self, kind: str, _path: str) -> None:
        if kind in ("", "text") and self.isVisible():
            self._fill_list()

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(1140, 720)
