"""The Taunts page of the mod window."""

from __future__ import annotations

import random
import tempfile
from pathlib import Path
from typing import Any

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QCheckBox, QListWidget, QPushButton

import modkit
from app import full_text, mod_core as core
from app.clip_sound import Player
from app.dialogs.taunt_heroes_dialog import TauntHeroesDialog
from app.dialogs.taunt_wheel_dialog import TauntWheelDialog
from app.icons import get_icon
from app.mod_audio import as_wav
from app.mod_page_base import KINDS
from app.mod_pages import Page
from app.mod_preview import Look
from app.mod_widgets import PATH, button, label, Percent, row
from app.scene_graph import create_default_scene, SceneDocument
from app.theme import C
from modkit import ModError
from tools import taunt_heroes, taunt_studio_pipeline as pipe


class TauntsPage(Page):
    TITLE = "Taunts"
    TEXT = "Extra moves that you start yourself during a game. Click one to watch it."

    def build(self) -> None:
        self.waiting = ""
        self.watched = ""
        self.scene: SceneDocument | None = None
        self.tmp: Any = None
        self.player = Player(self)
        self.player.trouble.connect(self.win.say)
        self.win.preview.shown.connect(self._shown)
        self.win.preview.came_round.connect(self._came_round)
        self.step = QTimer(self, interval=200)
        self.step.timeout.connect(self._keep_step)
        self.b_editor = button("Open the Animation Editor", self.win.open_editor, "Make a taunt by hand, or bring one in from Team Fortress 2", primary=True)
        self.lay.addWidget(self.b_editor)
        self.chk = QCheckBox("Include my taunts in this mod (needed to use them)")
        self.chk.clicked.connect(self._toggle)
        self.lay.addWidget(self.chk)
        self.list = QListWidget()
        full_text.wrap(self.list)
        self.list.setMinimumHeight(110)
        self.list.itemClicked.connect(lambda _i: self._watch())
        self.list.itemActivated.connect(lambda _i: self._edit())
        self.list.itemSelectionChanged.connect(self._buttons)
        self.lay.addWidget(self.list, 1)
        self.b_watch = button("Watch", self._watch, "Play this taunt on a hero who has it, with its sound")
        self.b_edit = button("Edit", self._edit, "Open this taunt in the Animation Editor (or double-click it)")
        self.b_remove = button("Remove", self._remove, "Take this taunt off the wheel")
        self.lay.addLayout(row(self.b_watch, self.b_edit, self.b_remove))
        self.b_heroes = button("Choose heroes", self._choose_heroes, "Which heroes can play this taunt")
        self.b_key = button("Use for the Cosmetic key", self._equip)
        self.lay.addLayout(row(self.b_heroes, self.b_key))
        self.camera = Percent("Camera moves back", 0, 250, pipe.CAMERA_BACK, " inches", 0)
        self.camera.setToolTip("How far the game's camera moves away from the hero during this taunt. It is seen in the game, not in this preview. Double-click to reset.")
        self.camera.edit_finished.connect(self._set_camera)
        self.lay.addWidget(self.camera)
        self.lay.addLayout(row(button("Taunt wheel settings", self._wheel, "Order, sounds, the wheel slot and the Cosmetic key")))
        self.how = label("<b>How to use them</b><br>Taunts need no item. Hold Ping (middle mouse), move to Taunts and pick one. The very first time, open the wheel twice: the first opening adds the entry. The Cosmetic key plays the one marked with a star. Every hero can have another one there.<br><br>"
                    "<b>Which heroes</b><br>A new taunt is for the hero it was made on. \"Choose heroes\" gives it to more of them. The wheel shows all taunts; one that is not for your hero only gives a short message.<br><br>"
                    "<b>Where they work</b><br>In the Hideout, in Sandbox, in bot matches and in lobbies hosted on your PC. They don't work on Valve's online servers.<br><br>"
                    "<b>What others see</b><br>Skins, models, sounds and pictures show on your own screen everywhere. Other players don't see them.")
        self.b_how = button("How do taunts work?", lambda: self.how.setVisible(self.how.isHidden()), "How to use them, for whom, and where they work")
        self.lay.addLayout(row(self.b_how))
        self.lay.addWidget(self.how)
        self.how.hide()
        self.lay.addStretch(1)

    def on_show(self) -> None:
        self.refresh()

    def on_change(self, kind: str, path: str) -> None:
        self.chk.setChecked(bool(self.win.studio.project.get("include_taunts")))

    def refresh(self) -> None:
        m = pipe.load_manifest()
        heroes, me = self.win.game.heroes() if self.win.game else [], self._me()
        self.chk.setChecked(bool(self.win.studio.project.get("include_taunts")))
        old = self._chosen()
        self.list.clear()
        for t in m.get("taunts") or []:
            sound = "with sound" if t.get("audio_tf2_sources") or t.get("audio_import_path") else "silent"
            self.list.addItem(f"{t.get('title', t.get('id'))}   ({KINDS.get(t.get('source_type'), 'taunt')}, {sound}{', loops' * bool(t.get('looping'))})" + (f"\n{taunt_heroes.text(t, heroes)}" if heroes else ""))
            self.list.item(self.list.count() - 1).setData(PATH, t.get("id"))
            if t.get("id") == old:
                self.list.setCurrentRow(self.list.count() - 1)
            if me and t.get("id") == taunt_heroes.equipped(m, me["id"]):
                self.list.item(self.list.count() - 1).setIcon(get_icon("star", C["accent"]))
        if not self.list.count():
            self.list.addItem("No taunts yet. Make one in the Animation Editor.")
        self._buttons()

    def _me(self) -> dict[str, Any] | None:
        """The hero on screen, or whose other form that is."""
        hero, game = self.win.hero, self.win.game
        hero = game.main_form(hero) if hero and game else None
        return hero if hero and any(h["id"] == hero["id"] for h in game.heroes()) else None

    def _taunt(self, m: dict[str, Any]) -> dict[str, Any] | None:
        return next((t for t in m.get("taunts") or [] if t.get("id") == self._chosen()), None)

    def _changed(self, m: dict[str, Any]) -> None:
        pipe.save_manifest(m)
        if self.win.editor:
            self.win.editor.manifest = m
        self.refresh()
        self.win._show_test()
        self.win._state_soon.start()

    def _choose_heroes(self) -> None:
        m = pipe.load_manifest()
        if (t := self._taunt(m)) is None:
            return
        if not self.win.game:
            raise ModError("Deadlock was not found yet. Set its folder in Settings.")
        d = TauntHeroesDialog(t, self.win.game.heroes(), self.win.pics, self)
        if d.exec() and d.result_heroes != taunt_heroes.wanted(t):
            t["heroes"] = d.result_heroes
            self._changed(m)
            self.win.say(f"{t.get('title', t['id'])}: {taunt_heroes.text(t, self.win.game.heroes())}.")

    def _equip(self) -> None:
        m, me = pipe.load_manifest(), self._me()
        if (t := self._taunt(m)) is None or not me:
            return
        taunt_heroes.equip(m, me["id"], t["id"])
        self._changed(m)
        self.win.say(f"{me['name']} plays {t.get('title', t['id'])} with the Cosmetic key now.")

    def _chosen(self) -> str:
        it = self.list.currentItem()
        return (it.data(PATH) if it else "") or ""

    def _buttons(self) -> None:
        for b in (self.b_watch, self.b_edit, self.b_remove, self.b_heroes):
            b.setEnabled(bool(self._chosen()))
        t, me = self._taunt(pipe.load_manifest()), self._me()
        self.b_key.setEnabled(bool(t and me and taunt_heroes.is_for(t, me["id"])))
        self.b_key.setToolTip(f"{me['name'] if me else 'The hero on screen'} plays this taunt with the game's Cosmetic key" + (". First choose this hero for the taunt" if t and me and not self.b_key.isEnabled() else ""))
        self.camera.setEnabled(t is not None)
        self.camera.setValue(float((t or {}).get("camera_distance", pipe.CAMERA_BACK)))

    def _set_camera(self) -> None:
        m = pipe.load_manifest()
        t = self._taunt(m)
        if t is None or float(t.get("camera_distance", pipe.CAMERA_BACK)) == self.camera.value():
            return
        t["camera_distance"] = self.camera.value()
        pipe.save_manifest(m)
        if self.win.editor:
            self.win.editor.manifest = m
        self.win._state_soon.start()

    def hero_ready(self, look: Look) -> None:
        if self.isVisible():
            self.refresh()
        if self.waiting and self._plays(self.waiting, look):
            self._show(self.waiting)
        self.waiting = ""

    @staticmethod
    def _plays(tid: str, look: Look) -> bool:
        t = next((t for t in pipe.load_manifest().get("taunts") or [] if t.get("id") == tid), None)
        return bool(t and not look.hero.get("of") and any(h["id"] == look.hero["id"] for h in taunt_heroes.heroes_of(t, look.game.heroes())))

    def on_hide(self) -> None:
        self.waiting = ""
        if self.watched:
            self.win.preview.still()

    def _watch(self) -> None:
        tid = self._chosen()
        if not tid:
            return
        if not self.win.game:
            raise ModError("Deadlock was not found yet. Set its folder in Settings.")
        if self.look and self._plays(tid, self.look):
            self._show(tid)
            return
        t, me = self._taunt(pipe.load_manifest()) or {}, self._me()
        have = taunt_heroes.heroes_of(t, self.win.game.heroes())
        if not have:
            raise ModError("No hero has this taunt yet. Press \"Choose heroes\" and tick at least one.")
        mine = next((h for h in have if me and h["id"] == me["id"]), None)
        to, self.waiting = mine or have[0], tid
        if self.win.hero and self.win.hero["id"] == to["id"]:
            return
        self.win.say(f"{to['name']} is loaded now." if mine or not self.win.hero else f"{t.get('title', tid)} is not for {self.win.hero['name']}, so {to['name']} is loaded now.")
        self.win.ed_hero.clear()
        self.win.pick_hero(to["id"])

    def _show(self, tid: str) -> None:
        look, m = self.look, pipe.load_manifest()
        t = next((t for t in m.get("taunts") or [] if t.get("id") == tid), None)
        if t is None:
            self.refresh()
            return
        clip = self.win.preview.idle_clip or next(c for c in look.game.clips(look.hero) if not look.game.additive(c))
        title = t.get("title") or tid
        self.watched, self.scene = "", None
        self.player.stop()
        self.win.preview.still()
        self.watched, self.showing = title, t
        self.win.preview.play(clip, version={"wheel": t}, title=title)

        def work() -> dict[str, Any] | None:
            if t.get("audio_import_path"):
                src = modkit.source_path(t["audio_import_path"])
            elif t.get("audio_tf2_sources"):
                src = pipe.extract_tf2_sound_to_temp(m, random.choice(t["audio_tf2_sources"]))
            else:
                src = None
            if not src:
                return None
            self.tmp = self.tmp or tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
            return {"file": str(as_wav(src, Path(self.tmp.name))), "volume": float(t.get("audio_volume", 0.9))}

        def ok(audio: dict[str, Any] | None) -> None:
            if audio and self.watched and self.showing is t:
                self.scene = SceneDocument(looping=pipe._sound_loops(t))
                self.scene.audio, self.scene.taunt = audio if "audio_start" in t else {**audio, "whole": True}, t
                self._sound()

        self.win.jobs.run("taunt sound", work, ok, lambda e: self.win.say(f"Its sound could not be played: {e}"))

    def _sound(self) -> None:
        """Starts the sound once both it and the motion are ready."""
        p, s = self.win.preview, self.scene
        if not s or p.title != self.watched or not p.motion or not p.playing or self.player.playing():
            return
        s.fps, s.duration = round(p.motion.fps), (p.motion.count - 1) / p.motion.fps
        s.audio["start"] = float(s.taunt.get("audio_start") or 0) * s.fps
        self.player.play(s, self._seconds())
        self.step.start()

    def _seconds(self) -> float:
        p = self.win.preview
        return p._time if self.scene.looping else p._time % (p.motion.round / p.motion.fps)

    def _keep_step(self) -> None:
        p = self.win.preview
        if self.scene and p.playing and p.motion and p.title == self.watched:
            self.player.keep_step(self._seconds())
        else:
            self.step.stop()

    def _shown(self) -> None:
        p = self.win.preview
        if not self.watched:
            return
        if p.playing and p.title == self.watched:
            self._sound()
        else:
            self.player.stop()
            if p.title != self.watched and not self.win.jobs.has("motion"):
                self.watched, self.scene = "", None

    def _came_round(self, _n: int) -> None:
        p = self.win.preview
        if self.scene and p.title == self.watched:
            if not self.scene.looping:
                self.player.stop()
                self._sound()

    def close_sounds(self) -> None:
        self.player.close()
        if self.tmp:
            self.tmp.cleanup()
            self.tmp = None

    def _edit(self) -> None:
        if tid := self._chosen():
            self.waiting = ""
            if self.watched:
                self.win.preview.still()
            self.win.edit_taunt(tid)

    def _remove(self) -> None:
        tid, m = self._chosen(), pipe.load_manifest()
        t = next((t for t in m.get("taunts") or [] if t.get("id") == tid), None)
        if t is None:
            return
        if len(m["taunts"]) <= 1:
            raise ModError("At least one taunt has to stay. To leave the taunts out of your mod, untick the box above.")
        if core.ask(self, "Remove a taunt", f"Take \"{t.get('title', tid)}\" off the wheel? This can't be undone.", [("go", "Remove it")]) != "go":
            return
        m["taunts"].remove(t)
        pipe.save_manifest(m)
        if self.win.editor:
            self.win.editor.manifest = m
        if self.watched:
            self.win.preview.still()
        self.refresh()

    def _toggle(self, on: bool) -> None:
        self.win.studio.project["include_taunts"] = on
        self.win.studio.touch("taunts")

    def _wheel(self) -> None:
        ed, player = self.win.editor, None
        scene = ed.scene if ed else create_default_scene()
        hero = scene.get_active_hero() if ed else None
        if ed:
            ed._ensure_assets()
            try:
                player = ed.player()
            except RuntimeError:
                pass
        d = TauntWheelDialog(pipe.load_manifest(), scene, hero, ed.loaded_assets.get(hero.asset_vpk_path) if hero else None, self, ed.taunt_id if ed else "", self._me(), player)
        d.setWindowTitle("Taunt wheel settings")
        for b in d.findChildren(QPushButton):
            if b.text() in ("Build taunts only", "Install to Deadlock", "Export Share ZIP") or (b.text() == "+ Add Current Scene" and not ed):
                b.hide()
        d.exec()
        if ed:
            ed.manifest = d.manifest
            if ed.taunt_id and ed.taunt_id in d.new_sound and ed.scene.audio:
                ed._put_sound("Sound From the Taunt Wheel", None)
        self.refresh()
        self.win._show_test()
