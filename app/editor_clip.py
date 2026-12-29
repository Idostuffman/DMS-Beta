"""The Animation Editor's part about the clip as a whole: playing it, its length, speed and sound."""

from __future__ import annotations

from typing import Any

from app import channels as chn, mod_core as core, plant, retime
from app.dialogs.length_dialog import LengthDialog
from app.panels.timeline_panel import TOOLS
from app.scene_graph import LIGHTING_PRESETS
from app.widgets import lap


class ClipPart:
    def _on_scene_env_changed(self, updates: dict[str, Any]) -> None:
        if self._edit is None:
            self._push_undo("Scene Look", True)
        else:
            self._changed()
        for k, v in updates.items():
            setattr(self.scene.environment, k, v)
        preset = LIGHTING_PRESETS.get(updates.get("lighting_preset", ""))
        if preset:
            for uid, part in (("light_key", "key"), ("light_rim", "rim")):
                o = self.scene.get_object(uid)
                if o:
                    o.light_color, o.light_intensity = list(preset[part]), 1.0
        self.refresh()

    def _on_scene_meta_changed(self, updates: dict[str, Any]) -> None:
        for k, v in updates.items():
            if getattr(self.scene, k) != v:
                self._set_scene_value(k, v)

    def _set_scene_value(self, key: str, value: Any) -> None:
        if key == "duration" and round(value * self.scene.fps) < self.current_frame and not self._settle_pending():
            self.refresh()
            return
        self._push_undo("Scene Setting", True)
        setattr(self.scene, key, value)
        self.refresh()
        self._replay_sound()

    def _toggle_play(self) -> None:
        if self.playing:
            self.play_timer.stop()
            self.sound.stop()
            self.playing = False
            self.current_frame = int(round(self.play_frame))
        else:
            self.pending.clear()
            if self.current_frame >= self.scene.total_frames():
                self.current_frame = 0
            self.play_frame = float(self.current_frame)
            self.playing = True
            self._rounds = 0
            self.sound.play(self.scene, self._play_seconds())
            self.play_clock.start()
            self.play_timer.start()
        self.refresh()

    def _play_seconds(self) -> float:
        return (self._rounds * self.scene.total_frames() + self.play_frame) / max(1, self.scene.fps)

    def _stop_to_start(self) -> None:
        if self.playing:
            self._toggle_play()
        self._set_frame(0)

    def _on_play_tick(self) -> None:
        """Advance by real time, so playback speed is right however long a frame takes to draw."""
        total = float(self.scene.total_frames())
        self.play_frame += lap(self.play_clock) * self.scene.fps * self.scene.playback_speed
        if self.play_frame >= total:
            if self.scene.looping:
                self._rounds += int(self.play_frame // total)
                self.play_frame %= total
            else:
                self.play_frame = total
                self._toggle_play()
                return
        self.sound.keep_step(self._play_seconds())
        self.refresh()

    def _set_frame(self, f: int) -> None:
        f = max(0, min(self.scene.total_frames(), int(f)))
        if self.playing:
            self.play_frame = float(f)
            self._replay_sound()
        elif f != self.current_frame:
            self.pending.clear()
        self.current_frame = f
        self.refresh()

    def _jump_key(self, direction: int) -> None:
        shown = self._timeline_controls()
        o = self.scene.get_object(self.selected_uid)
        frames = sorted({int(k["frame"]) for c in shown for k in chn.get_keys(o.tracks, c)}) if o and shown else self.scene.all_keyframe_frames()
        hits = [k for k in frames if (k < self.current_frame if direction < 0 else k > self.current_frame)]
        if hits:
            self._set_frame(hits[-1] if direction < 0 else hits[0])

    def _set_autokey(self, enabled: bool) -> None:
        self.autokey = enabled
        self.refresh()

    def _on_speed_changed(self, speed: float) -> None:
        if self.scene.playback_speed != float(speed):
            self.scene.playback_speed = float(speed)
            self.rev += 1
            self._replay_sound()

    def _on_fps_changed(self, fps: int) -> None:
        """Keys stay on their frames; the clip gets faster or slower."""
        total = self.scene.total_frames()
        self._push_undo("Frame Rate", True)
        self.scene.fps = int(fps)
        self.scene.duration = total / float(fps)
        self.refresh()
        self._replay_sound()

    def _replay_sound(self) -> None:
        """Something about the sound or the clip changed while it plays."""
        if not self.scene.looping:
            self._rounds = 0
        if self.playing:
            self.sound.play(self.scene, self._play_seconds())

    def _set_kind(self, kind: str) -> None:
        sel = self.timeline.selected_keys
        if not sel:
            return
        self._begin_edit("Motion After Keys")
        if chn.set_kind(self.scene, sel, kind):
            self._changed()
        self._end_edit()

    def _plant_feet(self, on: bool) -> None:
        hero = self.scene.get_active_hero()
        if hero:
            self._push_undo("Plant Feet", True)
            hero.planted = list(plant.FEET) if on else []
            self.refresh()

    def _clip_tool(self, key: str) -> None:
        """Trim, stretch and pause the clip, or give it a sound."""
        if key.startswith("sound"):
            self._sound_tool(key)
            return
        if self.playing:
            self._toggle_play()
        if not self._settle_pending():
            return
        hero = self.scene.get_active_hero()
        if hero and hero.active_clip_name:
            self.statusBar().showMessage("This is a built-in clip preview. Use Bake Clip in Properties to edit it.", 4000)
            return
        f, total = self.current_frame, self.scene.total_frames()
        go = {"start": 0, "end": f}.get(key, f)
        if key in ("start", "end"):
            left = total - f if key == "start" else f
            if left < retime.SHORTEST:
                self.statusBar().showMessage("Move the playhead first. A clip needs at least 2 frames.", 5000)
                return
            if left == total:
                self.statusBar().showMessage(f"The clip already {'starts' if key == 'start' else 'ends'} here. Move the playhead first.", 5000)
                return
            n = 0
        else:
            if key == "cut" and total - f < 1:
                self.statusBar().showMessage("There is nothing after the playhead to cut out.", 5000)
                return
            if key == "cut" and max(f, total - f) < retime.SHORTEST:
                return
            n = LengthDialog.ask(self, key, f, total, self.scene.fps)
            if not n or (key == "length" and n == total):
                return
            go = round(f * n / total) if key == "length" else 0 if key == "cut" and f == 0 else f
        name, models = dict((k, t) for t, k in TOOLS)[key], self.loaded_assets
        self._push_undo(name)
        {"start": lambda: retime.start_here(self.scene, f, models), "end": lambda: retime.end_here(self.scene, f, models), "length": lambda: retime.stretch(self.scene, n, models),
         "pause": lambda: retime.pause(self.scene, f, n, models), "cut": lambda: retime.cut_out(self.scene, f, n, models)}[key]()
        for v in (self.timeline.dope, self.timeline.graph):
            v.sel = set()
        self.timeline.graph.sel_comp = set()
        self.current_frame = go
        self.refresh()
        self.statusBar().showMessage(f"The clip is {self.scene.total_frames()} frames long now." + (" It loops, so check that its end still leads into its start." if
                                     self.scene.looping and key != "length" else ""), 7000)

    def _set_sound(self, label: str, **changes: Any) -> None:
        if not self.scene.audio:
            return
        self._put_sound(label, {**self.scene.audio, **changes})

    def _put_sound(self, label: str, audio: dict[str, Any] | None) -> None:
        self._push_undo(label, True)
        self.scene.audio = audio
        self.refresh()
        self._replay_sound()

    def _move_sound(self, start: int) -> None:
        if self.scene.audio and start != self.scene.audio.get("start"):
            self.scene.audio = {**self.scene.audio, "start": start}
            self._changed()
            self.refresh(False)

    def _sound_tool(self, key: str) -> None:
        if key == "sound_here":
            self._set_sound("Move Sound", start=self.current_frame)
        elif key == "sound_start":
            self._set_sound("Move Sound", start=0)
        elif key == "sound_off":
            if self.scene.audio:
                self._put_sound("Remove Sound", None)
        elif file := core.pick_file(self, "Music or a voice line for this clip", core.SOUNDS):
            self.use_sound(file)
