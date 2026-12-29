"""Photo studio: pictures and short films of the hero as it is in the mod."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image
from PySide6.QtCore import QElapsedTimer, QRect, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import QCheckBox, QColorDialog, QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QProgressBar, QVBoxLayout, QWidget

import modkit
import part_edit
from app import full_text
from app import mod_core as core
from app.mod_preview import Look, stays_stiff
from app.mod_widgets import PATH, Percent, button, label, open_size, row, scroll
from app.photo_view import LIGHT, Film, PhotoView
from app.theme import C
from app.widgets import lap
from app.universal_glb import LoadedAsset

SIZES = (("Wide, 1920 × 1080", 1920, 1080), ("Square, 1080 × 1080", 1080, 1080), ("Tall, 1080 × 1920", 1080, 1920), ("Very big, 3840 × 2160", 3840, 2160))
COLORS, NONE, OWN = "Two colours", "Nothing (see-through)", "My own picture"


def head(text: str) -> QLabel:
    lbl = label(text)
    lbl.setStyleSheet("font-weight: 600; margin-top: 8px;")
    return lbl


class Frame(QWidget):
    """Keeps the view in the shape of the photo."""

    def __init__(self, view: PhotoView) -> None:
        super().__init__()
        self.view, self.shape_ = view, 16 / 9
        view.setParent(self)
        self.setMinimumSize(420, 300)
        self.setStyleSheet(f"background: {C['list']};")

    def fit(self, shape: float | None = None) -> None:
        self.shape_ = shape or self.shape_
        w = min(self.width(), round(self.height() * self.shape_))
        h = round(w / self.shape_)
        self.view.setGeometry(QRect((self.width() - w) // 2, (self.height() - h) // 2, max(1, w), max(1, h)))

    def resizeEvent(self, _event) -> None:  # noqa: N802
        self.fit()


class PhotoWindow(QDialog):
    def __init__(self, win: Any, over: Any = None) -> None:
        super().__init__(over or win)
        pv = win.preview
        self.win, self.game, self.look = win, win.game, pv.look
        self.setWindowTitle(f"Photo studio: {self.look.hero['name']}")
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint)
        self.setMinimumSize(940, 520)
        open_size(self, 1320, 820)
        self.whole = Look.copy_of(pv.edited)
        self.asset = self.whole
        self.cloths = c.copy() if (c := pv.cloths()) else None
        self.motion, self.clip = pv.motion or pv.idle, pv.clip or pv.idle_clip
        self.time, self.film = pv._frame() / self.motion.fps if self.motion else 0.0, None
        self.view = PhotoView()
        self.frame_ = Frame(self.view)
        self.clock, self.timer = QElapsedTimer(), QTimer(self, interval=33)
        self.timer.timeout.connect(self._tick)
        self.rest = QTimer(self, singleShot=True, interval=0)
        self.rest.timeout.connect(lambda: None if self.timer.isActive() or self.film else self._pose())

        root = QHBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(12)
        left = QVBoxLayout()
        left.addWidget(self.frame_, 1)
        self.b_play = button("Play", self._toggle)
        self.s_time = Percent("Moment", 0, 1, 0, " s")
        self.s_time.value_changed.connect(self._moment)
        left.addLayout(row(self.b_play, self.s_time, stretch=1))
        left.addWidget(label("Drag: turn  ·  Right drag: move  ·  Mouse wheel: closer or further", dim=True))
        root.addLayout(left, 1)

        side = QWidget()
        col = QVBoxLayout(side)
        col.setContentsMargins(0, 0, 8, 0)
        col.setSpacing(5)
        col.addWidget(head("Pose"))
        self.ed = QLineEdit(placeholderText="Search an animation", clearButtonEnabled=True)
        self.ed.textChanged.connect(self._filter)
        col.addWidget(self.ed)
        self.clips = QListWidget()
        full_text.wrap(self.clips)
        self.clips.setFixedHeight(150)
        self.clips.itemClicked.connect(lambda it: self._choose(it.data(PATH)))
        col.addWidget(self.clips)
        self.lbl_pose = label("")
        self.lbl_pose.hide()
        col.addWidget(self.lbl_pose)
        self.chk_gun = QCheckBox("Without the weapon")
        self.chk_gun.toggled.connect(self._weapon)
        self.chk_gun.setVisible(any(p.is_default_prop and p.shown for p in self.whole.primitives))
        col.addWidget(self.chk_gun)
        self.s_lens = Percent("Lens", 12, 70, self.view.fov_deg, "°", 0)
        self.s_lens.setToolTip("A small number is like a portrait lens, a big one like a wide one")
        self.s_lens.value_changed.connect(self._lens)
        col.addWidget(self.s_lens)

        col.addWidget(head("Background"))
        self.cmb_back = full_text.FitCombo()
        self.cmb_back.addItem(COLORS)
        self.cmb_back.addItem(NONE)
        self.cmb_back.addItem(OWN)
        heroes = {h["id"].removeprefix("hero_"): h["name"] for h in self.game.playable()}
        files = [f for f in self.game.files if f.startswith("panorama/images/heroes/backgrounds/") and f.count("/") == 4 and f.endswith("_bg_psd.vtex_c")]
        rows = sorted((heroes.get(k) or core.nice(k), f) for f in files for k in [Path(f).name.removesuffix("_bg_psd.vtex_c")])
        for name, f in rows:
            self.cmb_back.addItem(f"From the game: {name}", f)
        self.cmb_back.activated.connect(lambda _i: self._background())
        col.addWidget(self.cmb_back)
        self.b_top, self.b_bottom = (button(t, lambda k=k: self._color(k)) for t, k in (("Top", "top"), ("Bottom", "bottom")))
        col.addLayout(row(self.b_top, self.b_bottom))
        self.s_blur = Percent("Blur", 0, 1, 0)
        self.s_blur.value_changed.connect(lambda v: (setattr(self.view, "blur", v), self.view.update()))
        col.addWidget(self.s_blur)

        col.addWidget(head("Light"))
        self.lights = {}
        for k, text, lo, hi, unit, d in (("turn", "From the side", -180, 180, "°", 0), ("height", "From above", 5, 85, "°", 0), ("strength", "Main light", 0, 1.5, "%", 2), ("fill", "All around", 0, 1, "%", 2),
                                         ("back", "From behind", 0, 1.5, "%", 2), ("shadow", "Shadow on the floor", 0, 1, "%", 2)):
            s = self.lights[k] = Percent(text, lo, hi, LIGHT[k], unit, d)
            s.value_changed.connect(lambda v, k=k: (self.view.light.__setitem__(k, v), self.view.update()))
            col.addWidget(s)
        self.b_light, self.b_back = (button(t, lambda k=k: self._color(k)) for t, k in (("Main light", "color"), ("From behind", "back_color")))
        col.addLayout(row(self.b_light, self.b_back))

        col.addWidget(head("Photo"))
        self.cmb_size = full_text.FitCombo()
        for text, w, h in SIZES:
            self.cmb_size.addItem(text, (w, h))
        self.cmb_size.currentIndexChanged.connect(lambda _i: self.frame_.fit(self._size()[0] / self._size()[1]))
        col.addWidget(self.cmb_size)
        col.addLayout(row(button("Save photo", self.save, primary=True), button("Use for sharing", self.keep, "Goes with your mod when you share it on a mod site. The first one is the cover."), stretch=0))

        col.addWidget(head("Film"))
        self.s_long = Percent("Length", 1, 15, 4, " s", 1)
        col.addWidget(self.s_long)
        self.b_long = button("As long as the animation", self._whole_length)
        self.chk_turn = QCheckBox("Turn around once")
        col.addLayout(row(self.b_long, self.chk_turn))
        self.b_mp4, self.b_gif = button("Save film (MP4)", lambda: self.save_film("mp4")), button("Save as GIF", lambda: self.save_film("gif"), "Smaller and without a player, for pages that show no films")
        col.addLayout(row(self.b_mp4, self.b_gif))
        self.bar = QProgressBar()
        self.b_stop = button("Stop", lambda: self.film.cancel())
        col.addLayout(row(self.bar, self.b_stop, stretch=0))
        self.bar.hide()
        self.b_stop.hide()
        self.lbl = label("")
        col.addWidget(self.lbl)
        col.addStretch(1)
        area = scroll(side)
        area.setFixedWidth(350)
        root.addWidget(area)
        self.controls = area

        self.view.show_asset(self.asset)
        self.view.frame_all(self.asset)
        self.view.yaw_deg = 28.0
        self._show_colors()
        self._background()
        self._got_motion(self.clip, self.motion, self.time)
        if self.whole.sways and (not self.cloths or self.cloths.stamp != pv.edited.stamp):
            shown = pv.edited
            win.jobs.run("photo cloth", lambda: self.look.cloths(shown), self._got_cloths, self._no_cloths, busy="Working out how it swings")
        elif self.cloths:
            self._say_stiff()
        win.jobs.run("photo clips", lambda: self.game.clips(self.look.hero), self._got_clips, busy="Listing the animations")

    def _size(self) -> tuple[int, int]:
        return self.cmb_size.currentData()


    def _got_clips(self, clips: list[str]) -> None:
        known = self.game._kinds or {}
        for c in sorted(clips, key=lambda c: core.clip_name(c).lower()):
            if not known.get(c):
                it = QListWidgetItem(core.clip_name(c), self.clips)
                it.setData(PATH, c)
                if c == self.clip:
                    self.clips.setCurrentItem(it)
        self._filter()

    def _filter(self) -> None:
        words = self.ed.text().lower().split()
        for i in range(self.clips.count()):
            it = self.clips.item(i)
            it.setHidden(not all(w in it.text().lower() for w in words))

    def _choose(self, clip: str) -> None:
        look = self.look
        e = modkit.find_edit(self.win.studio.project, "animation", clip)
        e = e if e and e.get("on", True) else None

        def work() -> Any:
            return None if self.game.additive(clip) else look.motion(clip, e)

        def ok(m: Any) -> None:
            if m is None:
                self.lbl_pose.setText("The game only adds this one to other animations. It is no pose of its own, so pick another one.")
            else:
                self._got_motion(clip, m)
            self.lbl_pose.setVisible(m is None)

        self.win.jobs.run("photo motion", work, ok, busy="Preparing the animation")

    def _got_motion(self, clip: str, m: Any, at: float = 0.0) -> None:
        self.clip, self.motion = clip, m
        self.b_play.setEnabled(m is not None)
        self.s_time.setEnabled(m is not None)
        if m:
            self.s_time._max = max(.01, (m.round - 1) / m.fps)
            self.time = at
            self.s_time.setValue(at)
        self._again()
        if m:
            low = min((float(np.percentile(v[:, 2], .2)) for (v, _n), p in zip(self.view._instance_buffers["hero"], self.asset.primitives) if len(v) and not p.is_default_prop), default=0.0)
            self.view.floor = low if abs(low) < 12 else 0.0

    def _got_cloths(self, c: Any) -> None:
        self.cloths = c.copy()
        self.cloths.tune({k: s["loose"] for k, p in self.win.preview._parts.items() if (s := part_edit.swing_of(p))})
        self._pose()
        self._say_stiff()

    def _no_cloths(self, _exc: BaseException) -> None:
        self.lbl.setText(" ".join(dict.fromkeys(stays_stiff(s["name"]) for _i, s in self.whole.sways)))

    def _say_stiff(self) -> None:
        if self.cloths and self.cloths.said:
            self.lbl.setText(" ".join(self.cloths.said.values()))

    def _pose(self, t: float | None = None, dt: float = 0.0) -> None:
        """`dt`: seconds since the last picture of something that moves, 0 for a pose that stands still."""
        if self.motion:
            t = self.time if t is None else t
            bufs: list[Any] = [None] * len(self.asset.primitives)
            world = self.motion.pose(self.asset, t * self.motion.fps % self.motion.round)
            self.asset.skin_into(world, bufs)
            if self.cloths:
                stiff = len(self.cloths.said)
                self.cloths.move(self.asset, world, bufs, dt)
                if len(self.cloths.said) != stiff:
                    self._say_stiff()
                if self.cloths.left > 0:
                    self.rest.start()
            self.view._instance_buffers["hero"] = bufs
        self.view.update()

    def _again(self) -> None:
        """Another pose, and not one that follows from the last."""
        if self.cloths:
            self.cloths.fresh = True
        self._pose()

    def _hung(self) -> None:
        """The cloth hangs still before a picture is taken."""
        while self.cloths and self.cloths.left > 0:
            self._pose()

    def _run_up(self, t: float) -> None:
        """A film begins with cloth that is swinging already."""
        if self.cloths:
            self.cloths.fresh = True
            for k in range(30, 0, -1):
                self._pose(t - k / 30, 1 / 30)

    def _moment(self, v: float) -> None:
        self._stop()
        self.time = v
        self._again()

    def _toggle(self) -> None:
        if self.timer.isActive():
            self._stop()
        else:
            self.b_play.setText("Pause")
            self.clock.start()
            self.timer.start()

    def _stop(self) -> None:
        self.timer.stop()
        self.b_play.setText("Play")

    def _tick(self) -> None:
        dt = lap(self.clock)
        self.time = (self.time + dt) % (self.motion.round / self.motion.fps)
        self.s_time.setValue(self.time)
        self._pose(dt=dt)

    def _weapon(self, off: bool) -> None:
        self.asset = LoadedAsset(self.whole.vpk_path, self.whole.skeleton, [p for p in self.whole.primitives if not (off and p.is_default_prop)])
        at = {id(p): i for i, p in enumerate(self.asset.primitives)}
        self.asset.sways = [(at.get(id(self.whole.primitives[i]), -1), s) for i, s in self.whole.sways]
        self.view.show_asset(self.asset)
        self._pose()

    def _lens(self, deg: float) -> None:
        """The hero stays as big as it is."""
        self.view.distance *= math.tan(math.radians(self.view.fov_deg) / 2) / math.tan(math.radians(deg) / 2)
        self.view.farthest = max(self.view.farthest, 2.5 * self.view.distance)
        self.view.fov_deg = deg
        self.view.update()


    def _background(self) -> None:
        kind, file = self.cmb_back.currentText(), self.cmb_back.currentData()
        for b in (self.b_top, self.b_bottom):
            b.setVisible(kind == COLORS or bool(file))
        self.s_blur.setVisible(kind == OWN or bool(file))
        if kind == OWN:
            f = core.pick_file(self, "Pick a background", core.PICTURES)
            if f:
                self.view.picture = modkit.open_picture(Path(f))
            elif self.view.picture is None:
                self.cmb_back.setCurrentIndex(0)
                self._background()
        elif file:
            self.win.jobs.run("photo back", lambda: modkit.open_picture(self.game.texture_png(file)), self._got_picture, busy="Loading the picture")
        else:
            self.view.picture = None
        self.view.update()

    def _got_picture(self, im: Image.Image) -> None:
        if self.cmb_back.currentData():
            self.view.picture = im
            self.view.update()

    def _color(self, key: str) -> None:
        on_view = key in ("top", "bottom")
        c = QColorDialog.getColor(QColor(getattr(self.view, key) if on_view else self.view.light[key]), self, "Pick a colour")
        if c.isValid():
            setattr(self.view, key, c.name()) if on_view else self.view.light.__setitem__(key, c.name())
            self._show_colors()
            self.view.update()

    def _show_colors(self) -> None:
        for b, c in ((self.b_top, self.view.top), (self.b_bottom, self.view.bottom), (self.b_light, self.view.light["color"]), (self.b_back, self.view.light["back_color"])):
            px = QPixmap(14, 14)
            px.fill(QColor(c))
            b.setIcon(QIcon(px))


    def _name(self) -> str:
        return core.file_name(f"{self.win.studio.project['name']} {self.look.hero['name']}")

    def _photo(self) -> Image.Image:
        self._hung()
        return self.view.photo(*self._size(), clear=self.cmb_back.currentText() == NONE)

    def save(self) -> None:
        f = core.save_file(self, "Save photo", str(Path.home() / "Pictures" / f"{self._name()}.png"), "Picture (*.png *.jpg)")
        if not f:
            return
        im = self._photo()
        try:
            im.convert("RGB").save(f, quality=94) if Path(f).suffix.lower() in (".jpg", ".jpeg") else im.save(f)
        except (OSError, ValueError) as exc:
            raise modkit.ModError(f"The photo could not be saved.\n{exc}") from None
        self.lbl.setText(f"Saved: {f}")

    def keep(self) -> None:
        folder = modkit.IMPORTS / "photos"
        folder.mkdir(parents=True, exist_ok=True)
        tmp = folder / "photo.png"
        self._photo().save(tmp)
        kept = modkit.keep_import(tmp, self._name())
        tmp.unlink()
        pics = self.win.studio.project.setdefault("publish", {}).setdefault("pictures", [])
        if kept not in pics:
            pics.append(kept)
        self.win.studio.touch()
        self.lbl.setText(f"{len(pics)} {'pictures go' if len(pics) > 1 else 'picture goes'} with your mod now. Press Share in the main window when you are ready.")


    def _whole_length(self) -> None:
        if self.motion:
            one = self.motion.round / self.motion.fps
            self.s_long.setValue(min(15.0, one * max(1, math.ceil(1 / one))))

    def save_film(self, kind: str) -> None:
        f = core.save_file(self, "Save film", str(Path.home() / "Videos" / f"{self._name()}.{kind}"), f"Film (*.{kind})")
        if not f:
            return
        w, h = self._size()
        k = min(1.0, (1920 if kind == "mp4" else 640) / max(w, h))
        size = tuple(round(x * k / 2) * 2 for x in (w, h))
        fps = 60 if kind == "mp4" else 20
        count = max(2, round(self.s_long.value() * fps))
        self._stop()
        yaw, start = self.view.yaw_deg, self.time
        if self.cmb_back.currentText() == NONE:
            self.lbl.setText("Films always have a background, so this one gets the two colours.")

        def frame(i: int) -> Image.Image:
            if self.chk_turn.isChecked():
                self.view.yaw_deg = yaw + 360 * i / count
            if not i:
                self._run_up(start)
            self._pose(start + i / fps, 1 / fps)
            return self.view.photo(*size)

        def done(why: str) -> None:
            self.view.yaw_deg = yaw
            self._again()
            self.bar.hide()
            self.b_stop.hide()
            for x in (self.b_mp4, self.b_gif, self.controls.widget(), self.frame_):
                x.setEnabled(True)
            self.film = None
            self.lbl.setText(f"Saved: {f}" if not why else "Stopped. Nothing was saved." if why == "cancelled" else f"The film could not be saved. {why}")

        self.film = Film(self, Path(f).with_suffix(f".{kind}"), size, fps, count, frame)
        self.bar.setRange(0, count)
        self.film.step.connect(self.bar.setValue)
        self.film.done.connect(done)
        for x in (self.b_mp4, self.b_gif, self.frame_):
            x.setEnabled(False)
        self.bar.show()
        self.b_stop.show()
        self.controls.ensureWidgetVisible(self.b_stop)
        self.film.start()

    def done(self, r: int) -> None:
        if self.film:
            self.film.cancel()
        self.rest.stop()
        self.win.jobs.cancel("photo cloth")
        self._stop()
        self.view.free()
        super().done(r)
