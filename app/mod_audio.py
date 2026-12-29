"""Reading, measuring and drawing the player's own sounds."""

from __future__ import annotations

import tempfile
import wave
from functools import lru_cache
from pathlib import Path

import numpy as np
from PySide6.QtCore import QEventLoop, QPointF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QWidget

import modkit
from app.theme import C
from modkit import ModError


def decode(path: Path) -> tuple[np.ndarray, int]:
    """Any sound file as 16-bit samples (frames, channels) and its rate. Runs its own event loop, so it works in worker threads."""
    try:
        with wave.open(str(path), "rb") as w:
            size, ch, rate = w.getsampwidth(), w.getnchannels(), w.getframerate()
            if size in (2, 3):
                raw = np.frombuffer(w.readframes(w.getnframes()), np.uint8)
                raw = raw[: len(raw) // (size * ch) * size * ch].reshape(-1, size)
                return np.ascontiguousarray(raw[:, -2:]).view("<i2").reshape(-1, ch), rate
    except (wave.Error, EOFError, ValueError):
        pass
    from PySide6.QtMultimedia import QAudioDecoder, QAudioFormat
    loop, dec, parts, failed = QEventLoop(), QAudioDecoder(), [], []
    fmt = QAudioFormat()
    fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
    fmt.setSampleRate(44100)
    fmt.setChannelCount(2)
    dec.setAudioFormat(fmt)
    idle = QTimer(singleShot=True, interval=15000)
    idle.timeout.connect(loop.quit)

    def take() -> None:
        while dec.bufferAvailable():
            parts.append(bytes(dec.read().constData()))
        idle.start()

    def error(*_a: object) -> None:
        failed.append(dec.errorString())
        loop.quit()

    dec.bufferReady.connect(take)
    dec.finished.connect(loop.quit)
    dec.error.connect(error)
    dec.setSource(QUrl.fromLocalFile(str(path)))
    QTimer.singleShot(0, dec.start)
    idle.start()
    loop.exec()
    timed_out = not idle.isActive()
    idle.stop()
    take()
    idle.stop()
    dec.stop()
    data = b"".join(parts)
    if failed or timed_out or len(data) < 4:
        raise ModError(f"{path.name} could not be read as a sound. It may be damaged, or a kind this editor doesn't know. Save it as WAV or MP3 and try again.")
    return np.frombuffer(data[: len(data) // 4 * 4], np.int16).reshape(-1, 2), 44100


def _stereo(a: np.ndarray) -> np.ndarray:
    """Surround sound mixed down; the game takes mono and stereo."""
    if a.shape[1] <= 2:
        return a
    f = a.astype(np.float32)
    rest = f[:, 2:].mean(1, keepdims=True) * 0.7
    return np.clip((f[:, :2] + rest) / 1.7, -32768, 32767).astype(np.int16)


def as_wav(src: Path, folder: Path) -> Path:
    """`src`, or a copy as a plain WAV when it is something else."""
    try:
        with wave.open(str(src), "rb") as w:
            if w.getsampwidth() in (2, 3) and w.getnchannels() <= 2:
                return src
    except (wave.Error, EOFError):
        pass
    a, rate = decode(src)
    a = _stereo(a)
    out = folder / f"{src.stem}.wav"
    with wave.open(str(out), "wb") as w:
        w.setnchannels(a.shape[1])
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(a.tobytes())
    return out


def import_audio(file: str) -> str:
    """Copy a sound into the project as a WAV, whatever it was before, so it can be cut, made louder and looped."""
    src = Path(file)
    if not src.is_file():
        raise ModError(f"{src} does not exist.")
    if src.suffix.lower() == ".wav":
        try:
            modkit.check_sound(src)
            return modkit.keep_import(src)
        except ModError:
            pass
    a, rate = decode(src)
    a = _stereo(a)
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "sound.wav"
        with wave.open(str(out), "wb") as w:
            w.setnchannels(a.shape[1])
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(a.tobytes())
        try:
            modkit.check_sound(out)
        except ModError:
            raise ModError(f"{src.name} has no sound in it.") from None
        return modkit.keep_import(out, src.stem)


@lru_cache(64)
def measure(path: Path) -> tuple[np.ndarray, float, float, float]:
    """(400 peaks 0..1, seconds, loudness, highest peak)"""
    a, rate = decode(path)
    if not len(a):
        return np.zeros(400), 0.0, 0.0, 0.0
    v = np.abs(a.astype(np.float32)).max(1) / 32768
    edges = np.linspace(0, len(v), 401).astype(int)
    peaks = np.array([v[x:max(y, x + 1)].max() if x < len(v) else 0 for x, y in zip(edges[:-1], edges[1:])])

    n = max(1, rate // 20)
    blocks = np.array([np.sqrt((v[i:i + n] ** 2).mean()) for i in range(0, len(v), n)])
    loud = blocks[blocks > blocks.max() * 0.25] if blocks.max() > 0 else blocks
    return peaks, len(v) / rate, float(loud.mean()), float(v.max())


@lru_cache(8)
def envelope(path: Path, per_second: int = 50) -> tuple[np.ndarray, float]:
    """(peaks 0..1 at even steps, seconds), fine enough to zoom into."""
    a, rate = decode(path)
    n = max(1, rate // per_second)
    v = np.abs(a.astype(np.float32)).max(1) / 32768
    v = np.concatenate([v, np.zeros(-len(v) % n, np.float32)])
    return v.reshape(-1, n).max(1), len(a) / rate


def matching_volume(mine: Path, original: Path) -> float:
    """The volume at which `mine` sounds as loud as `original`, without distorting it."""
    _p, _s, want, _t = measure(original)
    _p, _s, have, top = measure(mine)
    if want <= 0 or have <= 0:
        return 1.0
    return round(float(np.clip(min(want / have, max(1.0, 0.98 / top)), 0.05, 3)), 2)


class Wave(QWidget):
    """A sound as a picture. Drag its two edges to keep only a part."""

    trimmed = Signal(float, float)

    def __init__(self) -> None:
        super().__init__()
        self.setFixedHeight(58)
        self.setMouseTracking(True)
        self.setToolTip("Drag the yellow edges to keep only a part of the sound. Double-click to keep all of it.")
        self.show_sound(None)

    def show_sound(self, peaks: np.ndarray | None, seconds: float = 0, start: float = 0, end: float = 0, volume: float = 1) -> None:
        self.peaks, self.seconds, self.volume, self.grab = peaks, seconds, volume, ""
        self.start, self.end = min(start, seconds), min(end or seconds, seconds)
        self.update()

    def set_volume(self, volume: float) -> None:
        self.volume = volume
        self.update()

    def _x(self, t: float) -> float:
        return 4 + (self.width() - 8) * (t / self.seconds if self.seconds else 0)

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(C["list"]))
        if self.peaks is None or not self.seconds:
            return
        mid, x0, x1 = self.height() / 2, self._x(self.start), self._x(self.end)
        for i, v in enumerate(self.peaks):
            x = 4 + (self.width() - 8) * i / len(self.peaks)
            h = max(0.5, min(1.0, v * self.volume) * (mid - 3))
            p.setPen(QColor(C["accent"] if x0 <= x <= x1 else C["faint"]))
            p.drawLine(QPointF(x, mid - h), QPointF(x, mid + h))
        p.fillRect(int(x0) - 2, 0, 3, self.height(), QColor(C["text"]))
        p.fillRect(int(x1) - 1, 0, 3, self.height(), QColor(C["text"]))
        p.setPen(QColor(C["dim"]))
        p.drawText(self.rect().adjusted(6, 2, -6, -2), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop, f"{self.end - self.start:.2f} s")

    def _near(self, x: float) -> str:
        a, b = abs(x - self._x(self.start)), abs(x - self._x(self.end))
        return "" if not self.seconds or min(a, b) > 12 else "start" if a < b else "end"

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self.grab = self._near(event.position().x())

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        x = event.position().x()
        if not self.grab:
            self.setCursor(Qt.CursorShape.SizeHorCursor if self._near(x) else Qt.CursorShape.ArrowCursor)
            return
        t, gap = (x - 4) / max(1, self.width() - 8) * self.seconds, min(0.03, self.seconds)
        if self.grab == "start":
            self.start = min(max(0.0, t), self.end - gap)
        else:
            self.end = max(min(self.seconds, t), self.start + gap)
        self.update()

    def mouseReleaseEvent(self, _event) -> None:  # noqa: N802
        if self.grab:
            self.grab = ""
            self._tell()

    def mouseDoubleClickEvent(self, _event) -> None:  # noqa: N802
        if self.seconds:
            self.grab, self.start, self.end = "", 0.0, self.seconds
            self._tell()

    def _tell(self) -> None:
        self.update()
        self.trimmed.emit(round(max(0.0, self.start), 3), 0.0 if self.end >= self.seconds - 1e-3 else round(self.end, 3))
