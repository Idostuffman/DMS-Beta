"""The photo studio's view: the hero with its own light, background and shadow, drawn at any size, and films of it."""

from __future__ import annotations

import math
import shutil
import time
from pathlib import Path
from typing import Any, Callable

import numpy as np
from OpenGL import GL
from PIL import Image, ImageFilter
from PySide6.QtCore import QCoreApplication, QEventLoop, QObject, QSize, QUrl, Signal
from PySide6.QtGui import QImage
from PySide6.QtOpenGL import QOpenGLFramebufferObject, QOpenGLFramebufferObjectFormat

from app.mod_preview import PreviewViewport
from app.viewport_3d import _look_at, _perspective

LIGHT = {"turn": 45.0, "height": 40.0, "strength": 0.95, "fill": 0.6, "back": 0.5, "color": "#ffffff", "back_color": "#ffffff", "shadow": 0.5}
STEPS = 14


def rgb(c: str) -> tuple[float, float, float]:
    return tuple(int(c[i:i + 2], 16) / 255 for i in (1, 3, 5))


def direction(turn: float, height: float) -> np.ndarray:
    a, b = math.radians(turn), math.radians(height)
    return np.array([math.cos(b) * math.cos(a), math.cos(b) * math.sin(a), math.sin(b)])


class PhotoView(PreviewViewport):
    def __init__(self, parent: Any = None) -> None:
        super().__init__(parent)
        self.overlay.hide()
        self.setAcceptDrops(False)
        self.message = ""
        self.show_overlays = False
        self.light: dict[str, Any] = dict(LIGHT)
        self.top, self.bottom = "#56617a", "#262b36"
        self.picture: Image.Image | None = None
        self.blur = 0.0
        self.floor = 0.0
        self._picture_tex, self._picture_key, self._picture_size = 0, None, (1, 1)
        self._size: tuple[int, int] | None = None
        self._plain: tuple[float, float, float] | None = None


    def _shape(self) -> float:
        w, h = self._size or (max(1, self.width()), max(1, self.height()))
        return w / h

    def _compute_camera_matrices(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        eye = self._eye_pos()
        far = self.farthest / 550
        return eye, _look_at(eye, self.target, np.array([0.0, 0.0, 1.0])), _perspective(self.fov_deg, self._shape(), far, far * 2500)

    def _draw_background_gradient(self) -> None:
        for state in (GL.GL_DEPTH_TEST, GL.GL_LIGHTING, GL.GL_CULL_FACE, GL.GL_BLEND, GL.GL_TEXTURE_2D):
            GL.glDisable(state)
        GL.glMatrixMode(GL.GL_PROJECTION); GL.glLoadIdentity()
        GL.glMatrixMode(GL.GL_MODELVIEW); GL.glLoadIdentity()
        top, bottom = (self._plain, self._plain) if self._plain else (rgb(self.top), rgb(self.bottom))
        self._sheet(top, bottom)
        if self.picture is not None and not self._plain:
            self._load_picture()
            shape = self._picture_size[0] / self._picture_size[1]
            u, v = min(1.0, self._shape() / shape) / 2, min(1.0, shape / self._shape()) / 2
            GL.glEnable(GL.GL_TEXTURE_2D)
            GL.glBindTexture(GL.GL_TEXTURE_2D, self._picture_tex)
            GL.glEnable(GL.GL_BLEND)
            GL.glBlendFunc(GL.GL_ONE, GL.GL_ONE_MINUS_SRC_ALPHA)
            self._sheet((1.0, 1.0, 1.0), (1.0, 1.0, 1.0), u, v)
            GL.glDisable(GL.GL_BLEND)
            GL.glDisable(GL.GL_TEXTURE_2D)
        GL.glEnable(GL.GL_DEPTH_TEST)

    @staticmethod
    def _sheet(top: Any, bottom: Any, u: float = 0.0, v: float = 0.0) -> None:
        GL.glBegin(GL.GL_QUADS)
        for x, y, c in ((-1, -1, bottom), (1, -1, bottom), (1, 1, top), (-1, 1, top)):
            GL.glColor3f(*c)
            GL.glTexCoord2f(.5 + x * u, .5 - y * v)
            GL.glVertex2f(x, y)
        GL.glEnd()

    def _load_picture(self) -> None:
        key = (id(self.picture), round(self.blur, 2))
        if self._picture_key == key:
            return
        im = self.picture.convert("RGBA").convert("RGBa")
        im.thumbnail((3840, 3840), Image.Resampling.LANCZOS)
        if self.blur:
            im = im.filter(ImageFilter.GaussianBlur(self.blur * max(im.size) / 60))
        if not self._picture_tex:
            self._picture_tex = int(GL.glGenTextures(1))
        GL.glBindTexture(GL.GL_TEXTURE_2D, self._picture_tex)
        for k, x in ((GL.GL_TEXTURE_MIN_FILTER, GL.GL_LINEAR), (GL.GL_TEXTURE_MAG_FILTER, GL.GL_LINEAR), (GL.GL_TEXTURE_WRAP_S, GL.GL_CLAMP_TO_EDGE), (GL.GL_TEXTURE_WRAP_T, GL.GL_CLAMP_TO_EDGE)):
            GL.glTexParameteri(GL.GL_TEXTURE_2D, k, x)
        GL.glTexImage2D(GL.GL_TEXTURE_2D, 0, GL.GL_RGBA, *im.size, 0, GL.GL_RGBA, GL.GL_UNSIGNED_BYTE, im.tobytes())
        self._picture_key, self._picture_size = key, im.size

    def _setup_lighting(self) -> None:
        s = self.light
        GL.glLightModelfv(GL.GL_LIGHT_MODEL_AMBIENT, [s["fill"]] * 3 + [1.0])
        for i, (to, color, much) in enumerate(((direction(s["turn"], s["height"]), s["color"], s["strength"]), (direction(s["turn"] + 180, 30), s["back_color"], s["back"]))):
            n = getattr(GL, f"GL_LIGHT{i}")
            GL.glEnable(n)
            GL.glLightfv(n, GL.GL_POSITION, [*map(float, to), 0.0])
            GL.glLightfv(n, GL.GL_DIFFUSE, [c * much for c in rgb(color)] + [1.0])
        for i in (2, 3):
            GL.glDisable(getattr(GL, f"GL_LIGHT{i}"))

    def _draw_floor_and_grid(self) -> None:
        """The hero's shadow on the floor: the model pressed flat, away from the light."""
        if not self.shown or not self.light["shadow"]:
            return
        bufs = self._instance_buffers["hero"]
        todo = [(p, bufs[i][0]) for i, p in enumerate(self.shown.primitives) if p.blend in ("opaque", "mask") and bufs[i] is not None]
        for state in (GL.GL_LIGHTING, GL.GL_TEXTURE_2D, GL.GL_CULL_FACE, GL.GL_DEPTH_TEST):
            GL.glDisable(state)
        GL.glEnable(GL.GL_BLEND)
        GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
        GL.glEnable(GL.GL_STENCIL_TEST)
        GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
        GL.glColor4f(0.0, 0.0, 0.0, 1 - (1 - 0.8 * self.light["shadow"]) ** (1 / STEPS))
        GL.glStencilOp(GL.GL_KEEP, GL.GL_KEEP, GL.GL_REPLACE)
        for k in range(STEPS):
            a, r = k * 2.4, 7.0 * math.sqrt((k + .5) / STEPS)
            d = direction(self.light["turn"] + r * math.cos(a), max(18.0, self.light["height"] + r * math.sin(a)))
            m = np.eye(4, dtype=np.float32)
            m[0, 2], m[1, 2], m[2, 2] = -d[0] / d[2], -d[1] / d[2], 0.0
            m[0, 3], m[1, 3], m[2, 3] = self.floor * d[0] / d[2], self.floor * d[1] / d[2], self.floor
            GL.glStencilFunc(GL.GL_NOTEQUAL, k + 1, 0xFF)
            GL.glPushMatrix()
            GL.glMultMatrixf(m.T)
            for p, v in todo:
                GL.glVertexPointer(3, GL.GL_FLOAT, 0, v)
                GL.glDrawElements(GL.GL_TRIANGLES, len(p.indices), GL.GL_UNSIGNED_INT, p.indices)
            GL.glPopMatrix()
        GL.glDisableClientState(GL.GL_VERTEX_ARRAY)
        GL.glDisable(GL.GL_STENCIL_TEST)
        GL.glDisable(GL.GL_BLEND)
        GL.glEnable(GL.GL_DEPTH_TEST)

    def paintGL(self) -> None:  # noqa: N802
        GL.glClearStencil(0)
        GL.glClear(GL.GL_STENCIL_BUFFER_BIT)
        super().paintGL()


    def photo(self, w: int, h: int, clear: bool = False) -> Image.Image:
        """What is on screen, w x h pixels big. `clear`: nothing behind the hero."""
        self.makeCurrent()
        most = int(GL.glGetIntegerv(GL.GL_MAX_RENDERBUFFER_SIZE))
        big = 2 if max(w, h) * 2 <= min(most, 7680) else 1

        def shot() -> np.ndarray:
            f = QOpenGLFramebufferObjectFormat()
            f.setAttachment(QOpenGLFramebufferObject.Attachment.CombinedDepthStencil)
            f.setSamples(4)
            f.setInternalTextureFormat(GL.GL_RGB8)
            fbo = QOpenGLFramebufferObject(QSize(w * big, h * big), f)
            if not fbo.isValid() or not fbo.bind():
                raise MemoryError("The graphics card has no room for a picture of this size.")
            try:
                GL.glViewport(0, 0, w * big, h * big)
                self.paintGL()
            finally:
                fbo.release()
            im = fbo.toImage().convertToFormat(QImage.Format.Format_RGB888)
            a = np.frombuffer(im.constBits(), np.uint8).reshape(im.height(), im.bytesPerLine())[:, :im.width() * 3].reshape(im.height(), im.width(), 3)
            return np.asarray(Image.fromarray(a).reduce(big)) if big > 1 else a.copy()

        self._size = (w, h)
        try:
            if not clear:
                return Image.fromarray(shot())
            self._plain = (0.0, 0.0, 0.0)
            black = shot().astype(np.float32)
            self._plain = (1.0, 1.0, 1.0)
            alpha = np.clip(255 - (shot() - black).mean(axis=2), 0, 255)
            color = black * 255 / np.maximum(alpha, 1)[..., None]
            return Image.fromarray(np.dstack([np.clip(color, 0, 255), alpha]).round().astype(np.uint8), "RGBA")
        finally:
            self._size = self._plain = None
            self.doneCurrent()
            self.update()

    def free(self) -> None:
        if self.shown:
            self.makeCurrent()
            ids = [p.gl_tex_id for p in self.shown.primitives if p.gl_tex_id] + ([self._picture_tex] if self._picture_tex else [])
            if ids:
                GL.glDeleteTextures(ids)
            self.doneCurrent()


class Film(QObject):
    """Writes pictures one after another into an MP4 or GIF file. `frame(i)` makes them."""

    step = Signal(int)
    done = Signal(str)

    def __init__(self, parent: QObject, out: Path, size: tuple[int, int], fps: int, count: int, frame: Callable[[int], Image.Image]) -> None:
        super().__init__(parent)
        self.out, self.size, self.fps, self.count, self.frame = out, size, fps, count, frame
        self.part = out.with_name(f"{out.stem}.part{out.suffix}")
        self.at, self.over = 0, False
        self._gif: list[Image.Image] = []

    def start(self) -> None:
        if self.out.suffix.lower() == ".gif":
            from PySide6.QtCore import QTimer
            self._timer = QTimer(self, interval=0)
            self._timer.timeout.connect(self._gif_step)
            self._timer.start()
            return
        from PySide6 import QtMultimedia as qm
        self._qm = qm
        f = qm.QMediaFormat(qm.QMediaFormat.FileFormat.MPEG4)
        f.setVideoCodec(qm.QMediaFormat.VideoCodec.H264)
        f.setAudioCodec(qm.QMediaFormat.AudioCodec.Unspecified)
        self._session, self._rec, self._in = qm.QMediaCaptureSession(self), qm.QMediaRecorder(self), qm.QVideoFrameInput(self)
        self._session.setRecorder(self._rec)
        self._session.setVideoFrameInput(self._in)
        r = self._rec
        r.setMediaFormat(f)
        r.setVideoResolution(QSize(*self.size))
        r.setVideoFrameRate(self.fps)
        r.setEncodingMode(qm.QMediaRecorder.EncodingMode.AverageBitRateEncoding)
        r.setVideoBitRate(int(self.size[0] * self.size[1] * self.fps * 0.16))
        r.setAutoStop(True)
        r.setOutputLocation(QUrl.fromLocalFile(str(self.part)))
        r.errorOccurred.connect(lambda _e, text: self._end(text or "The film could not be written."))
        r.recorderStateChanged.connect(self._state)
        self._in.readyToSendVideoFrame.connect(self._push)
        self._waiting: Any = None
        r.record()

    def _push(self) -> None:
        if self.over or self.at > self.count:
            return
        if self.at == self.count:
            self.at += 1
            self._in.sendVideoFrame(self._qm.QVideoFrame())
            return
        if self._waiting is None:
            try:
                im = self.frame(self.at).convert("RGBA")
            except Exception as exc:
                self._end(str(exc))
                return
            q = QImage(im.tobytes(), im.width, im.height, im.width * 4, QImage.Format.Format_RGBA8888).copy()
            f = self._qm.QVideoFrame(q)
            f.setStreamFrameRate(self.fps)
            f.setStartTime(round(self.at * 1e6 / self.fps))
            f.setEndTime(round((self.at + 1) * 1e6 / self.fps))
            self._waiting = f
        if self._in.sendVideoFrame(self._waiting):
            self._waiting = None
            self.at += 1
            self.step.emit(self.at)

    def _state(self, s: Any) -> None:
        if s == self._qm.QMediaRecorder.RecorderState.StoppedState and not self.over:
            self._end("" if self.at > self.count else "The film stopped too early.")

    def _gif_step(self) -> None:
        try:
            if self.at < self.count:
                self._gif.append(self.frame(self.at).convert("RGB"))
                self.at += 1
                self.step.emit(self.at)
                return
            self._timer.stop()
            few = self._gif[::max(1, len(self._gif) // 6)][:6]
            sheet = Image.new("RGB", (few[0].width, few[0].height * len(few)))
            for i, im in enumerate(few):
                sheet.paste(im, (0, i * im.height))
            pal = sheet.quantize(256, method=Image.Quantize.MEDIANCUT)
            ims = [im.quantize(palette=pal, dither=Image.Dither.FLOYDSTEINBERG) for im in self._gif]
            ims[0].save(self.part, format="GIF", save_all=True, append_images=ims[1:], duration=round(1000 / self.fps), loop=0, optimize=False)
            self._end("")
        except Exception as exc:
            self._timer.stop()
            self._end(str(exc))

    def cancel(self) -> None:
        self._end("cancelled")

    def _end(self, why: str) -> None:
        if self.over:
            return
        self.over = True
        if self.out.suffix.lower() == ".gif":
            self._timer.stop()
        else:
            self._rec.stop()
        self._gif = []
        for _ in range(60):
            try:
                if why:
                    self.part.unlink(missing_ok=True)
                else:
                    shutil.move(self.part, self.out)
                break
            except OSError as exc:
                last = str(exc)
                QCoreApplication.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents, 50)
                time.sleep(0.03)
        else:
            why = why or last
        self.done.emit(why)
