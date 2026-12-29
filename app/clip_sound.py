"""The sound of the open scene: heard while it plays, exactly as the build makes it, and shown as a strip under the timeline."""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

from PySide6.QtCore import QElapsedTimer, QObject, QPointF, QRectF, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget

import modkit
from app import full_text
from app.mod_audio import envelope
from app.mod_core import own_name
from app.scene_graph import SceneDocument
from app.theme import C
from modkit import ModError

FAR = 0.12


class Player(QObject):
    """Plays the scene's sound in step with the picture."""

    trouble = Signal(str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._tmp: Any = None
        self._player: Any = None
        self._out: Any = None
        self._key: Any = None
        self._count = 0
        self._seconds = 0.0
        self._loops = False
        self._lead = 0.0
        self._jumped = False
        self._late: list[tuple[int, float]] = []
        self._ask: float | None = None
        self._since = QElapsedTimer()

    def _open(self, scene: SceneDocument) -> None:
        from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
        a = scene.audio
        key = (a["file"], a.get("start") or 0, scene.fps, scene.total_frames(), scene.looping, bool(a.get("whole")))
        if self._player is None:
            self._player, self._out = QMediaPlayer(self), QAudioOutput(self)
            self._player.setAudioOutput(self._out)
            self._player.mediaStatusChanged.connect(self._status)
            self._player.errorOccurred.connect(lambda _e, text: self.trouble.emit(f"The sound could not be played: {text}"))
        self._out.setVolume(min(1.0, float(a.get("volume", 0.9))))
        if key == self._key:
            return
        self._key = None
        if a.get("whole"):
            file = modkit.source_path(a["file"])
            self._seconds = modkit.wav_seconds(file)
        else:
            file = self._cut(scene)
        self._loops = scene.looping
        self._player.setSource(QUrl.fromLocalFile(str(file)))
        self._player.setLoops(QMediaPlayer.Loops.Infinite if scene.looping else 1)
        self._key = key

    def _cut(self, scene: SceneDocument) -> Path:
        a = scene.audio
        self._tmp = self._tmp or tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self._count += 1
        file = Path(self._tmp.name) / f"{self._count}.wav"
        self._seconds = modkit.write_clip_sound(modkit.source_path(a["file"]), file, float(a.get("start") or 0) / scene.fps, scene.total_frames() / scene.fps, scene.looping)
        return file

    def play(self, scene: SceneDocument, seconds: float) -> None:
        """`seconds`: how long the clip has been running, all rounds of a loop counted."""
        self.stop()
        if not scene.audio:
            return
        try:
            self._open(scene)
        except (ModError, OSError, EOFError, ValueError) as exc:
            self.trouble.emit(str(exc))
            return
        self._player.setPlaybackRate(float(scene.playback_speed))
        self._ask = seconds
        self._since.start()
        self._status()

    def _status(self, *_a: Any) -> None:
        from PySide6.QtMultimedia import QMediaPlayer
        s = QMediaPlayer.MediaStatus
        if self._ask is None or self._player.mediaStatus() not in (s.LoadedMedia, s.BufferedMedia, s.EndOfMedia):
            return
        at = self._ask + self._since.elapsed() / 1000 * self._player.playbackRate()
        self._ask = None
        if not self._loops and at >= self._seconds:
            return
        self._player.setPosition(int(at % self._seconds * 1000))
        self._player.play()
        self._jumped = False
        self._late = []
        self._since.restart()

    def keep_step(self, seconds: float) -> None:
        """Called now and then while the clip runs."""
        if self._player is None or self._ask is not None or not self.playing() or self._seconds <= 0:
            return
        want = seconds % self._seconds if self._loops else seconds
        late = want - self._player.position() / 1000
        if self._loops:
            late = (late + self._seconds / 2) % self._seconds - self._seconds / 2
        now = self._since.elapsed()
        if now < 400:
            return

        self._late = [(t, x) for t, x in self._late if now - t < 600] + [(now, late)]
        if len(self._late) < 3 or now - self._late[0][0] < 250:
            return
        late = sorted(x for _t, x in self._late)[len(self._late) // 2]
        if abs(late) > FAR and (self._loops or want < self._seconds):
            if self._jumped:
                self._lead = min(0.6, max(0.0, self._lead + late))
            elif not self._lead:
                self._lead = min(0.3, max(0.0, late / 2))
            self._late = []
            to = want + self._lead
            self._player.setPosition(int((to % self._seconds if self._loops else min(to, self._seconds)) * 1000))
            self._jumped = True
            self._since.restart()

    def playing(self) -> bool:
        from PySide6.QtMultimedia import QMediaPlayer
        return self._player is not None and self._player.playbackState() == QMediaPlayer.PlaybackState.PlayingState

    def stop(self) -> None:
        self._ask = None
        if self._player is not None:
            self._player.stop()

    def close(self) -> None:
        self.stop()
        if self._player is not None:
            self._player.setSource(QUrl())
        self._key = None
        if self._tmp:
            self._tmp.cleanup()
            self._tmp = None


class Lane(QWidget):
    """Drag the wave to choose where the sound begins; right-click for the rest."""

    edit_started = Signal(str)
    moved = Signal(int)
    edit_finished = Signal()
    menu_requested = Signal(object)

    def __init__(self, view: Any, gutter: int) -> None:
        super().__init__()
        self.view, self.gutter = view, gutter
        self.scene: SceneDocument | None = None
        self._grab: tuple[float, int] | None = None
        self._moving = False
        self._file = ""
        self._wave: tuple[Any, float] = ([], 0.0)
        self.setFixedHeight(38)
        self.setCursor(Qt.CursorShape.SizeHorCursor)
        self.setToolTip("The sound of this clip. Drag it to choose when it begins, right-click to change it.")
        self.hide()

    def set_scene(self, scene: SceneDocument) -> None:
        self.scene = scene
        file = scene.audio["file"] if scene.audio else ""
        if file != self._file or (file and not len(self._wave[0]) and Path(modkit.ROOT, file).is_file()):
            self._file, self._wave = file, ([], 0.0)
            if file:
                try:
                    self._wave = envelope(modkit.source_path(file))
                except (ModError, OSError):
                    pass
        self.setVisible(bool(scene.audio))
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        if not self.scene or not self.scene.audio:
            return
        p, a, v, h, g = QPainter(self), self.scene.audio, self.view(), self.height(), self.gutter
        p.fillRect(self.rect(), QColor(C["list"]))
        x0, x1 = max(g, v.fx(0)), v.fx(self.scene.total_frames())
        p.fillRect(QRectF(x0, 0, max(0.0, x1 - x0), h), QColor(C["track"]))
        peaks, seconds = self._wave
        fps, start = self.scene.fps, float(a.get("start") or 0)
        left, right = v.fx(start), v.fx(start + seconds * fps)
        if len(peaks) and right > left:
            p.fillRect(QRectF(max(g, left), 2, max(0.0, min(self.width(), right) - max(g, left)), h - 4), QColor(240, 180, 60, 26))
            mid = h / 2
            for x in range(int(max(g, left)), int(min(self.width(), right)) + 1):
                i, j = (int((q - left) / (right - left) * len(peaks)) for q in (x, x + 1))
                part = peaks[max(0, i): max(i + 1, j)]
                top = max(0.5, float(part.max()) * (mid - 4)) if len(part) else 0.5
                p.setPen(QColor(C["accent"] if x0 <= x <= x1 else C["faint"]))
                p.drawLine(QPointF(x, mid - top), QPointF(x, mid + top))
        p.fillRect(QRectF(0, 0, g, h), QColor(C["panel"]))
        name = own_name(a["file"]) if len(peaks) else "The sound file is missing"
        p.setPen(QColor(C["text"]))
        p.setFont(full_text.squeezed(QFont("Segoe UI", 8.5), name, g - 14))
        p.drawText(QRectF(8, 2, g - 12, h / 2), Qt.AlignmentFlag.AlignVCenter, name)
        p.setPen(QColor(C["dim"]))
        p.setFont(QFont("Segoe UI", 8))
        p.drawText(QRectF(8, h / 2, g - 12, h / 2 - 2), Qt.AlignmentFlag.AlignVCenter, f"{seconds:.1f} s, volume {round(float(a.get('volume', 0.9)) * 100)}%")
        p.setPen(QColor(C["edge"]))
        p.drawLine(0, 0, self.width(), 0)
        p.drawLine(g, 0, g, h)
        x = v.fx(v.frame)
        if x >= g - 1:
            p.setPen(QPen(QColor(C["playhead"]), 1.4))
            p.drawLine(QPointF(x, 0), QPointF(x, h))

    def mousePressEvent(self, e) -> None:  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton and self.scene and self.scene.audio:
            self._grab, self._moving = (e.position().x(), int(self.scene.audio.get("start") or 0)), False

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        if not self._grab:
            return
        d = e.position().x() - self._grab[0]
        if not self._moving and abs(d) > 3:
            self._moving = True
            self.edit_started.emit("Move Sound")
        if self._moving:
            self.moved.emit(self._grab[1] + round(d / self.view().ppf))

    def mouseReleaseEvent(self, _e) -> None:  # noqa: N802
        self._grab = None
        if self._moving:
            self._moving = False
            self.edit_finished.emit()

    def contextMenuEvent(self, e) -> None:  # noqa: N802
        self.menu_requested.emit(e.globalPos())
