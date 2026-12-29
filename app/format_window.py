"""Take a hero to Maya, Cascadeur, Unity or an old Source tool, and the question that comes up when its file could stand in two ways."""

from __future__ import annotations

import re
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QImage, QPixmap
from PySide6.QtWidgets import QButtonGroup, QCheckBox, QDialog, QHBoxLayout, QProgressBar, QRadioButton, QToolButton, QVBoxLayout, QWidget

import modkit
from app import mod_core as core
from app.blender_window import HeroWindow, in_time, open_window, pictures_of, stem, there
from app.channels import bone_label
from app.mod_page_base import embed_glb
from app.mod_preview import Look, Preview
from app.mod_widgets import button, label, open_size, row
from app.theme import C
from modkit import ModError
from tools import asset_catalog, blender_link, dynamo_universe, other_formats, setup_check, sfm_link
from tools import taunt_studio_pipeline as pipe

KINDS = (("fbx", "FBX", "For Maya, 3ds Max, Cascadeur, Unreal and Unity. The studio makes it with Blender."),
         ("glb", "GLB", "For most newer programs, and to show the hero on a website."),
         ("smd", "SMD", "For older Source tools. You get a folder with one file for each part and each animation."),
         ("sfm", "SFM", "For Source Filmmaker. The hero goes right into it, with a folder of its own. Your other models are not touched."))
SAVED: dict[str, str] = {"kind": "fbx"}


def bone_words(name: str) -> str:
    """"hand_L" -> "left hand"."""
    text = bone_label(name)
    side = {" L": "left ", " R": "right "}.get(text[-2:], "")
    return side + (text[:-2] if side else text).lower()


def expected(asset: Any, clips: int, size: int, kind: str) -> tuple[float, float]:
    """(seconds, MB), as measured with Haze and Abrams."""
    bones = sum(not b.name.startswith("$") for b in asset.skeleton.bones)
    if kind == "fbx":
        return 5 + clips * (0.3 + bones * 0.0025), size / 1e6 + clips * bones * 0.008
    if kind == "glb":
        return 1 + clips * (0.05 + bones * 0.0006), size / 1e6 + clips * bones * 0.0008
    if kind == "sfm":
        return 16 + clips * (0.15 + bones * 0.001), 25 + clips * 0.15
    return 2 + clips * (0.1 + bones * 0.0008), size / 1e6 + 20 + clips * bones * 0.004


class FormatWindow(HeroWindow):
    def __init__(self, win: Any, look: Look, picked: list[str] = (), clips: list[str] = ()) -> None:
        super().__init__(win, look, clips)
        name = look.hero["name"]
        self.setWindowTitle(f"{name} for another program")
        open_size(self, 640, 760 if self.clips else 460)
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(8)
        head = label(f"Take {name} to another program")
        head.setStyleSheet("font-size: 15pt; font-weight: 600;")
        root.addWidget(head)
        root.addWidget(label("Change what you like there and save it. Then drop the file onto the studio. It doesn't matter if your program made it larger or turned it over.", dim=True))
        self.page = QWidget()
        lay = QVBoxLayout(self.page)
        lay.setContentsMargins(0, 4, 0, 0)
        lay.setSpacing(5)
        root.addWidget(self.page, 1)
        self.kinds = QButtonGroup(self)
        self.r_kind: dict[str, QRadioButton] = {}
        for key, short, what in KINDS:
            r = self.r_kind[key] = QRadioButton(short)
            self.kinds.addButton(r)
            r.setMinimumWidth(62)
            line = QHBoxLayout()
            line.setSpacing(6)
            line.addWidget(r, 0, Qt.AlignmentFlag.AlignTop)
            line.addWidget(label(what, dim=True), 1)
            lay.addLayout(line)
        self.r_kind[SAVED["kind"]].setChecked(True)
        self.kinds.buttonClicked.connect(lambda _b: self._count())
        lay.addSpacing(6)
        self.chk_mine = QCheckBox("With the colours, pictures and animations I already changed in this mod")
        self.chk_mine.setChecked(True)
        lay.addWidget(self.chk_mine)
        body = modkit.find_edit(self.project, "model", look.hero["model"]) or {}
        self.lbl_body = label("Your own model and the parts you moved or added stay in the studio. The file has the game's own body.", dim=True)
        self.lbl_body.setVisible(bool(body.get("file") or body.get("parts")))
        lay.addWidget(self.lbl_body)
        self.animations(lay, picked)
        lay.addStretch(0 if self.clips else 1)
        self.lbl_sfm = label("", dim=True)
        root.addWidget(self.lbl_sfm)
        self.b_out = button("Take my heroes out of SFM", self.take_out, "Removes only what the studio put there")
        root.addLayout(row(self.b_out, label(""), stretch=1))
        self.lbl = label("")
        root.addWidget(self.lbl)
        self.bar = QProgressBar(textVisible=False)
        self.bar.hide()
        root.addWidget(self.bar)
        self.b_go = button("Save", self.make, primary=True)
        self.b_no = button("Cancel", self.reject)
        root.addLayout(row(label(""), self.b_no, self.b_go, stretch=0))
        self._filter()
        self._count()

    def kind(self) -> str:
        return next(k for k, r in self.r_kind.items() if r.isChecked())

    def _count(self) -> None:
        clips = self.chosen()
        sec, mb = expected(self.look.asset, len(clips), self.size_of(), self.kind())
        n = f"{len(clips)} animation{'s' * (len(clips) != 1)}" if clips else "No animations"
        self.lbl.setText(f"{n}. Takes about {in_time(sec)} and {max(1, round(mb))} MB." + (" You can stop it at any time." if sec > 30 else ""))
        sfm = self.sfm() if self.kind() == "sfm" else None
        self.b_out.setVisible(bool(sfm and sfm_link.note(sfm)))
        self.lbl_sfm.setVisible(self.kind() == "sfm")
        self.lbl_sfm.setText("You find it in SFM under \"deadlock_studio\". To bring an animation back, export it there as DMX and drop the file onto the studio. It will be as long as your shot, so shorten the shot first." if sfm else
                             "Source Filmmaker is not on this PC, so you get a folder to put into SFM's folder \"game\".")
        self.b_go.setText("Put into SFM" if sfm else "Save")
        self.b_go.setEnabled(bool(clips) or not self.r_some.isChecked() or not self.clips)

    @staticmethod
    def sfm() -> Path | None:
        """Where Source Filmmaker is, if it is there. Also when it was installed after the setup."""
        p = setup_check.find("sfm", str(pipe.load_manifest()["paths"].get("sfm_dir") or ""))
        return Path(p) if p else None

    def take_out(self) -> None:
        sfm = self.sfm()
        try:
            gone = sfm_link.remove(sfm) if sfm else []
        except OSError as exc:
            raise ModError(f"Source Filmmaker still uses its files. Close it, then try again. ({exc})") from None
        self._count()
        if gone:
            self.win.say(f"{modkit.in_words(gone)} {'is' if len(gone) == 1 else 'are'} no longer in Source Filmmaker.")

    def _where(self) -> Path | None:
        name, kind = re.sub(r'[<>:"/\\|?*]+', "_", self.look.hero["name"]), self.kind()
        if kind == "sfm" and (sfm := self.sfm()):
            return sfm / "game" / sfm_link.FOLDER
        if kind in ("smd", "sfm"):
            to = core.pick_folder(self, f"Where should the folder with {self.look.hero['name']} go?")
            if not to:
                return None
            n = 1
            if kind == "sfm":
                return Path(to) / sfm_link.FOLDER
            while (f := Path(to) / (f"{name} SMD" if n == 1 else f"{name} SMD {n}")).exists():
                n += 1
            return f
        what = {"fbx": "FBX (*.fbx)", "glb": "glTF Binary (*.glb)"}[kind]
        f = core.save_file(self, "Save the hero", f"{name}.{kind}", what)
        return Path(f if f.lower().endswith(f".{kind}") else f"{f}.{kind}") if f else None

    def make(self) -> None:
        kind = self.kind()
        if kind == "fbx" and not there(self.win):
            self.win.need(["blender"], self.make)
            return
        tool = sfm_link.compiler({"sfm_dir": self.sfm() or "", "tf2_dir": setup_check.find("tf2", str(pipe.load_manifest()["paths"].get("tf2_dir") or ""))}) if kind == "sfm" else None
        if kind == "sfm" and not tool:
            self.win.need(["sfm"], self.make)
            return
        out = self._where()
        if not out:
            return
        SAVED["kind"] = kind
        game, look, hero = self.win.game, self.look, self.look.hero
        clips, mine = self.chosen(), self.chk_mine.isChecked()
        self.stop.clear()
        self._work_on(True)
        stop, told, sfm = self.stop, self._tell, self.sfm()
        todo = [(stem(c), lambda c=c: look.motion(c, self._version(c, mine))) for c in clips]

        def work() -> Path:
            idle = (Preview._find_idle(look) or ("", None))[1] if todo else None
            with tempfile.TemporaryDirectory(prefix="dms_out_") as tmp:
                t = Path(tmp)
                pics = pictures_of(look, self.project, t) if mine else {}
                pics = dynamo_universe.default_pictures(look.asset, pics)
                if kind == "sfm":
                    return self._into_sfm(tool[0], out, sfm, todo, pics, idle)
                if kind == "smd":
                    made = t / out.name
                    other_formats.smd(made, look.asset, todo, pics, idle, told, stop, lambda m: look.texture(look.by_stem[m], {}) if m in look.by_stem else None)
                    other_formats.put_folder(made, out)
                    return out
                embed_glb(asset_catalog.extract_asset_glb(hero["model"], deadlock_dir=game.dir, log_cb=lambda _s: None), t / "body.glb")
                other_formats.glb(t / "body.glb", t / "hero.glb", look.asset, todo, pics, idle, told if kind == "glb" else lambda s: told(s) if s.startswith("reading") else None, stop)
                if kind == "glb":
                    other_formats.put(t / "hero.glb", out)
                else:
                    other_formats.fbx(game.blender, t / "hero.glb", out, hero["name"], [n for n, _m in todo], told, stop)
            return out

        def ok(f: Path) -> None:
            if kind == "sfm":
                self.win.say(f"{hero['name']} is in Source Filmmaker. Start SFM anew, and look for \"{sfm_link.slug(hero['name'])}\" when you add a model." if sfm else
                             f"{hero['name']} is saved: {f}. Put this folder into SFM's folder \"game\", and add it in usermod/gameinfo.txt.")
                self._close()
                return
            self.win.say(f"{hero['name']} is saved: {f}. When you have changed it, drop {'the changed files' if kind == 'smd' else 'your file'} onto the studio.")
            self._close()
        self.win.jobs.run(("hero file", hero["id"]), work, ok, self.failed, busy=f"Saving {hero['name']} for another program")


    def _into_sfm(self, tool: Path, out: Path, sfm: Path | None, todo: list[Any], pics: dict[str, Path], idle: Any) -> Path:
        look, hero = self.look, self.look.hero

        def own(p: Any) -> Image.Image | None:
            if f := pics.get(p.material_name):
                return Image.open(f)
            path = look.by_stem.get(p.material_name.lower())
            t = (look.texture(path, {}) if path else None) or p.texture_rgba
            return Image.frombytes("RGBA", (t[0], t[1]), bytes(t[2])) if t else None

        def bumps(p: Any) -> Image.Image | None:
            path = look.by_stem.get(p.material_name.lower())
            mat = look.material(path) if path else None
            a = mat.picture("TextureNormal1", size=1024) if mat else None
            if a is None or a.shape[0] < 16:
                return None
            a = np.array(a)
            a[..., 3] = 70
            return Image.fromarray(a)
        if sfm:
            sfm_link.mount(sfm)
        try:
            got = sfm_link.make(tool, hero["name"], look.asset, todo, out, own, idle, bumps, self._tell, self.stop)
            if sfm:
                sfm_link.remember(sfm, hero["name"], got["files"])
        except OSError as exc:
            raise ModError(f"The files could not be written. If Source Filmmaker is open, close it and try again. ({exc})") from None
        finally:
            if sfm and not sfm_link.note(sfm):
                sfm_link.remove(sfm)
        return out


def open_hero(win: Any, picked: list[str] = ()) -> None:
    """The window for the hero that is shown."""
    open_window(win, FormatWindow, picked)


def poses(look: Look, clip: str, e: dict[str, Any], turn: list[float]) -> list[QImage]:
    """The hero in the middle of the animation: as the file has it, and turned."""
    out = []
    for t in (None, turn):
        m = look.motion(clip, {**e, "exact": {**e["exact"], "turn": t}})
        f = m.count // 2
        world = blender_link._mats(*look.asset.skeleton.rig.fk(m.pos[f:f + 1], m.rot[f:f + 1]))[0]
        shape = look.asset.create_instance_buffers()
        look.asset.skin_into(world, shape)
        out.append(_sketch([(p, v, n) for p, (v, n) in zip(look.asset.primitives, shape) if p.shown], 460))
    return out


def _sketch(parts: list[tuple[Any, np.ndarray, np.ndarray]], size: int) -> QImage:
    """A small picture made of dots, drawn in a moment. Front +x, z up, seen from the front left."""
    a, b = np.radians([30, 14])
    front = np.array([np.cos(a) * np.cos(b), np.sin(a) * np.cos(b), np.sin(b)])
    right = np.array([-np.sin(a), np.cos(a), 0])
    axes = np.stack([right, np.cross(front, right), front], 1)
    used = np.concatenate([(v @ axes)[np.unique(p.indices)] for p, v, _n in parts])
    lo, hi = used.min(0), used.max(0)
    k = size * 0.92 / max((hi - lo)[:2].max(), 1e-6)
    rng = np.random.default_rng(1)
    at, depth, color = [], [], []
    for p, v, n in parts:
        q, tri = v @ axes, p.indices.reshape(-1, 3)
        flat = q[tri][:, :, :2]
        area = np.abs(np.cross(np.pad(flat[:, 1] - flat[:, 0], ((0, 0), (0, 1))), np.pad(flat[:, 2] - flat[:, 0], ((0, 0), (0, 1))))[:, 2]) / 2 * k * k
        t = np.repeat(tri, np.ceil(area * 4).astype(int) + 1, 0)
        w = rng.random((len(t), 2))
        w = np.where(w.sum(1, keepdims=True) > 1, 1 - w, w)
        w = np.concatenate([1 - w.sum(1, keepdims=True), w], 1)[:, :, None]
        spot, face = (q[t] * w).sum(1), (n[t] * w).sum(1)
        c = np.tile(np.array(p.base_color[:3]) * 255, (len(t), 1))
        if p.texture_rgba and p.uvs is not None:
            tw, th, raw = p.texture_rgba
            uv = (p.uvs[t] * w).sum(1) % 1
            c = np.frombuffer(bytes(raw), np.uint8).reshape(th, tw, 4)[np.minimum((uv[:, 1] * th).astype(int), th - 1), np.minimum((uv[:, 0] * tw).astype(int), tw - 1)].astype(float)
            on = c[:, 3] > 127 if p.blend == "mask" else np.ones(len(c), bool)
            spot, face, c = spot[on], face[on], c[on, :3]
        light = 0.55 + 0.6 * np.clip(face @ np.array([0.7, 0.35, 0.62]), 0, 1)
        at.append(((spot[:, :2] - (lo + hi)[:2] / 2) * [k, -k] + size / 2).astype(int))
        depth.append(spot[:, 2])
        color.append(np.clip(c * light[:, None] + 22, 0, 255))
    xy, z, c = np.concatenate(at).clip(0, size - 1), np.concatenate(depth), np.concatenate(color)
    order = np.argsort(z)
    im = np.zeros((size, size, 4), np.uint8)
    im[xy[order, 1], xy[order, 0], :3], im[xy[order, 1], xy[order, 0], 3] = c[order], 255
    return QImage(im.tobytes(), size, size, QImage.Format.Format_RGBA8888).copy()


class Which(QDialog):
    def __init__(self, parent: Any, file: str, clip: str, pics: list[QImage]) -> None:
        super().__init__(parent)
        self.answer = ""
        self.setWindowTitle("Which one is right?")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 14)
        lay.setSpacing(10)
        head = label("Which one is right?")
        head.setStyleSheet("font-size: 15pt; font-weight: 600;")
        lay.addWidget(head)
        lay.addWidget(label(f"In {file} the hero stands another way than in the game's \"{clip}\". That can be meant like that, or your program turned it. Click the right one.", dim=True))
        both = QHBoxLayout()
        self.both: dict[str, QToolButton] = {}
        for key, text, im in (("turn", "Standing as in the game", pics[1]), ("file", "As it is in the file", pics[0])):
            b = self.both[key] = QToolButton()
            b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            b.setIcon(QIcon(QPixmap.fromImage(im)))
            b.setIconSize(QSize(230, 230))
            b.setText(text)
            b.setMinimumSize(256, 280)
            b.setStyleSheet(f"QToolButton {{ background: {C['panel2']}; border: 1px solid transparent; border-radius: 6px; }} QToolButton:hover {{ border-color: {C['accent']}; }}")
            b.clicked.connect(lambda _=False, k=key: self._pick(k))
            both.addWidget(b)
        lay.addLayout(both)
        lay.addLayout(row(label(""), button("Cancel", self.reject), stretch=0))

    def _pick(self, key: str) -> None:
        self.answer = key
        self.accept()


def which(parent: Any, file: str, clip: str, pics: list[QImage]) -> str:
    """"turn", "file", or "" when cancelled."""
    d = Which(parent, file, clip, pics)
    d.exec()
    return d.answer


def recognised(look: Look, e: dict[str, Any]) -> tuple[dict[str, Any], Any]:
    """The edit with "exact" when its file was made on this hero's own bones, and what the file is."""
    e = {k: v for k, v in e.items() if k != "exact"}
    try:
        got = other_formats.look(look.game, look.asset, modkit.source_path(e["file"]), e.get("action") or "", e["path"])
    except ModError:
        raise
    except RuntimeError as exc:
        raise ModError(str(exc)) from None
    return ({**e, "exact": {"model": look.hero["model"]}} if got.own else e), got


__all__ = ["FormatWindow", "bone_words", "expected", "open_hero", "poses", "recognised", "which"]
