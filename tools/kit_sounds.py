"""Sound files and sound event scripts."""

from __future__ import annotations

import hashlib
import json
import os
import pickle
import re
import shutil
import struct
import tempfile
import wave
from pathlib import Path
from typing import Any
import numpy as np
import audio_fx
import sound_catalog
from typing import TYPE_CHECKING
from kit_base import ModError, save_bytes
from kit_compile import Compiler, _CODE
from kit_projects import describe, source_path

if TYPE_CHECKING:
    from kit_base import Log
    from kit_game import Game


def cut_and_scale(raw: bytes, width: int, channels: int, rate: int, volume: float = 1, start: float = 0, end: float = 0, loop: bool = False,
                  pitch: float = 0.0, radio: bool = False, normalize: bool = False, fade_in: float = 0.0, fade_out: float = 0.0) -> bytes:
    """The part from `start` to `end` (seconds, 0 = until the end), made louder or quieter + optional audio FX. New edges get a 5 ms fade so they don't"""
    size = width * channels
    count = len(raw) // size
    a = min(count, max(0, round(start * rate)))
    b = min(count, round(end * rate)) if end > 0 else count
    if b <= a:
        raise ModError("The part you kept of this sound is empty. Move its start or end.")
    has_dsp = abs(pitch) > 1e-3 or radio or normalize or fade_in > 1e-3 or fade_out > 1e-3
    if (a, b) == (0, count) and volume == 1 and not has_dsp:
        return raw[:count * size]
    if width == 3:
        x = np.frombuffer(raw[:count * size], np.uint8).reshape(-1, 3)
        v = (x[:, 0].astype(np.int32) << 8 | x[:, 1].astype(np.int32) << 16 | x[:, 2].astype(np.int32) << 24) >> 8
    else:
        v = np.frombuffer(raw[:count * size], np.int16)
    full = v.astype(np.float64).reshape(-1, channels) * volume
    v = full[a:b].copy()
    n = min(len(v) // 2, rate // 200)
    up = np.linspace(0, 1, n)[:, None]
    if n and not loop:
        if a > 0:
            v[:n] *= up
        if b < count:
            v[-n:] *= up[::-1]
    elif n and count - b >= n:
        v[:n] = v[:n] * up + full[b:b + n] * (1 - up)
    elif n and a >= n:
        v[-n:] = v[-n:] * (1 - up) + full[a - n:a] * up
    top = 1 << (8 * width - 1)
    if has_dsp:
        v = audio_fx.process(v, rate, pitch=pitch, radio=radio, normalize=normalize, fade_in=fade_in, fade_out=fade_out, peak_scale=float(top - 1))
    i = np.clip(np.rint(v), -top, top - 1).astype(np.int32).reshape(-1)
    return np.stack([i & 255, i >> 8 & 255, i >> 16 & 255], 1).astype(np.uint8).tobytes() if width == 3 else i.astype(np.int16).tobytes()


def write_wav(src: Path, dst: Path, loop: bool, volume: float = 1, start: float = 0, end: float = 0,
              pitch: float = 0.0, radio: bool = False, normalize: bool = False, fade_in: float = 0.0, fade_out: float = 0.0) -> None:
    """Copy only the sound itself, so old loop marks don't come along; `loop` marks the whole sound as a loop."""
    with wave.open(str(src), "rb") as w:
        fmt, frames = w.getparams(), w.readframes(w.getnframes())
    frames = cut_and_scale(frames, fmt.sampwidth, fmt.nchannels, fmt.framerate, volume, start, end, loop,
                           pitch=pitch, radio=radio, normalize=normalize, fade_in=fade_in, fade_out=fade_out)
    with wave.open(str(dst), "wb") as w:
        w.setparams(fmt)
        w.writeframes(frames)
    if loop:
        data = dst.read_bytes()
        count = len(frames) // (fmt.nchannels * fmt.sampwidth)
        smpl = struct.pack("<9I", 0, 0, 10 ** 9 // fmt.framerate, 60, 0, 0, 0, 1, 0) + struct.pack("<6I", 0, 0, 0, count - 1, 0, 0)
        body = data[12:] + (b"\0" if len(data) & 1 else b"") + b"smpl" + struct.pack("<I", len(smpl)) + smpl
        dst.write_bytes(b"RIFF" + struct.pack("<I", 4 + len(body)) + b"WAVE" + body)


def write_clip_sound(src: Path, dst: Path, start: float, length: float, loop: bool) -> float:
    """A sound as it has to play from the first frame of a clip `length` seconds long: `start` seconds of silence before it, or its first"""
    with wave.open(str(src), "rb") as w:
        fmt, frames = w.getparams(), w.readframes(w.getnframes())
    size, rate = fmt.sampwidth * fmt.nchannels, fmt.framerate
    skip = max(0.0, -start)
    if round(skip * rate) >= len(frames) // size:
        raise ModError("The sound ends before the animation starts. Move it to the right in the timeline.")
    frames = cut_and_scale(frames, fmt.sampwidth, fmt.nchannels, rate, start=skip)
    frames = bytes(size * max(0, round(start * rate))) + frames
    if loop:
        round_, count = max(1, round(length * rate)), len(frames) // size
        rounds = max(1, int(np.ceil(count / round_ - min(0.1, 0.5 / length))))
        if rounds * round_ < count:
            frames = cut_and_scale(frames, fmt.sampwidth, fmt.nchannels, rate, end=rounds * round_ / rate)
        frames += bytes(size * rounds * round_ - len(frames))
    with wave.open(str(dst), "wb") as w:
        w.setparams(fmt)
        w.writeframes(frames)
    if loop:
        write_wav(dst, dst, True)
    return len(frames) / size / rate


def wav_seconds(path: Path) -> float:
    with wave.open(str(path), "rb") as w:
        return w.getnframes() / w.getframerate()


def sound_options(e: dict[str, Any]) -> dict[str, Any]:
    return {
        "volume": float(e.get("volume", 1)),
        "start": float(e.get("start") or 0),
        "end": float(e.get("end") or 0),
        **audio_fx.fx_options(e),
    }


def export_sound_pack(game: Game, rows: list[sound_catalog.Row], folder: Path) -> tuple[Path, int]:
    """Batch-export original sounds for `rows` into `folder` with `sound_pack.json` manifest."""
    folder.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, dict[str, str]] = {}
    used: set[str] = set()
    count = 0
    for r in rows:
        if r.locked or not r.files:
            continue
        src = game.sound_file(r.files[0])
        stem = re.sub(r"[^A-Za-z0-9_-]+", "_", (r.event or Path(r.files[0]).stem).split(".")[-1]).strip("_")[:48] or "sound"
        ext = src.suffix.lower()
        fname = stem + ext
        n = 2
        while fname.lower() in used:
            fname = f"{stem}_{n}{ext}"
            n += 1
        used.add(fname.lower())
        shutil.copy2(src, folder / fname)
        manifest[fname] = {"key": r.key, "name": r.name}
        count += 1
    (folder / "sound_pack.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return folder / "sound_pack.json", count


def import_sound_pack(folder: Path, known: dict[str, str]) -> list[tuple[str, Path]]:
    """Match audio files in `folder` via `sound_pack.json` or stem against `known` (`{stem_lower: row_key}`)."""
    manifest_file = folder / "sound_pack.json"
    manifest: dict[str, dict[str, str]] = {}
    if manifest_file.is_file():
        try:
            manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            manifest = {}
    exts = {".wav", ".mp3", ".ogg", ".oga", ".opus", ".flac", ".m4a", ".aac"}
    out: list[tuple[str, Path]] = []
    for f in sorted(folder.iterdir()):
        if not f.is_file() or f.suffix.lower() not in exts:
            continue
        key = manifest[f.name].get("key", "") if f.name in manifest else known.get(f.stem.lower(), "")
        if key:
            out.append((key, f))
    return out


def sound_seconds(e: dict[str, Any]) -> float:
    """How long the player's own sound plays; 0 when that isn't known (MP3)."""
    src = source_path(e["file"])
    if src.suffix.lower() != ".wav":
        return 0
    with wave.open(str(src), "rb") as w:
        full = w.getnframes() / w.getframerate()
    o = sound_options(e)
    return max(0.0, min(full, o["end"] or full) - o["start"])


def event_row(game: Game, e: dict[str, Any]) -> sound_catalog.Row:
    row = game.sounds().index.get(e["path"])
    if not row:
        raise ModError(f"{describe(e)}\nThis Deadlock version has no sound called {e['path'].split('#')[1]}. It may have been renamed in an update.")
    return row


def own_files(game: Game, e: dict[str, Any], edits: list[dict[str, Any]]) -> bool:
    """Whether an event's change can be made by replacing its sound files. That survives game updates and other mods better than"""
    row, cat = event_row(game, e), game.sounds()
    single = {x["path"] for x in edits if x["type"] == "sound"}
    if row.seconds and any(not s.get("loop") and sound_seconds(s) > row.seconds + 0.05 for s in e.get("sounds") or []):
        return False
    return (not e.get("keep") and bool(row.files) and not row.inherited and (bool(e.get("mute")) or len(e["sounds"]) <= len(row.files))
            and all(len({r.key for r in cat.of_file[f]}) == 1 and not cat.is_step(f) and f not in single for f in row.files))


def script_text(game: Game, rel: str, data: bytes | None = None) -> str:
    """Source of a .vsndevts_c, the game's own or one from another part of the mod."""
    if data is None:
        return next(game.decompile(rel).rglob("*.vsndevts")).read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory(dir=game.cache) as tmp:
        src = Path(tmp) / Path(rel).name
        src.write_bytes(data)
        game._cli("-i", str(src), "-o", tmp + "/out/", "-d", "-q")
        made = next(Path(tmp, "out").rglob("*.vsndevts"), None)
        if not made:
            raise ModError(f"{rel} is damaged.")
        return made.read_text(encoding="utf-8")


def _compile_script(game: Game, rel: str, text: str, log: Log) -> bytes:
    log(f"Sounds: putting them into {Path(rel).name.split('.')[0]}")
    hit = game.cache / "built" / f"events_{hashlib.sha1((_CODE + rel + text).encode()).hexdigest()[:20]}.pkl"
    if hit.exists():
        try:
            data = pickle.loads(hit.read_bytes())
            os.utime(hit)
            return data
        except Exception:  # noqa: BLE001
            hit.unlink(missing_ok=True)
    cc = Compiler(game, log)
    cc.reset()
    try:
        dst = cc.content / rel[:-2]
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(text, encoding="utf-8", newline="\n")
        data = cc.run([rel[:-2]])[rel]
    finally:
        cc.clear()
    try:
        save_bytes(hit, pickle.dumps(data, protocol=4))
    except OSError:
        pass
    return data


def keep_footsteps(game: Game, files: dict[str, bytes], owner: dict[str, str], log: Log) -> None:
    """Footsteps stay the game's own, whatever an edit or a merged mod brings along. Everything else in there is kept."""
    cat = game.sounds()
    gone: dict[str, int] = {}
    for rel in list(files):
        if rel in game.files and game.read(rel) == files[rel]:
            continue
        bad = rel.startswith(("sounds/", "soundstacks/")) and cat.is_step(rel)
        if rel.endswith(".vsndevts_c"):
            old = script_text(game, rel) if rel in game.files else ""
            new = script_text(game, rel, files[rel])
            if sound_catalog.same_steps(old, new, cat.guarded):
                continue
            who = owner.get(rel, "This mod")
            try:
                files[rel] = _compile_script(game, rel, sound_catalog.restore(old, new, cat.guarded), log)
                log(f"Note: the footsteps in {Path(rel).name.split('.')[0]} that \"{who}\" changes are set back. {sound_catalog.FOOTSTEP_TEXT}")
            except (ModError, ValueError):
                bad = True
        if bad:
            del files[rel]
            who = owner.pop(rel, "This mod")
            gone[who] = gone.get(who, 0) + 1
    for who, n in gone.items():
        log(f"Note: {n} footstep file{'s' * (n > 1)} of \"{who}\" {'are' if n > 1 else 'is'} left out. {sound_catalog.FOOTSTEP_TEXT}")


def check_sound(src: Path) -> None:
    head = src.read_bytes()[:12]
    if src.suffix.lower() == ".wav":
        try:
            with wave.open(str(src), "rb") as w:
                if w.getsampwidth() not in (2, 3) or w.getnchannels() > 2:
                    raise wave.Error("not 16/24-bit mono or stereo")
                if not w.getnframes():
                    raise wave.Error("it is empty")
                if w.getnframes() * w.getnchannels() * w.getsampwidth() > src.stat().st_size:
                    raise wave.Error("its length is not stored correctly")
        except (wave.Error, EOFError) as exc:
            raise ModError(f"{src.name} can't be used ({str(exc) or 'it is empty or damaged'}). Save it as a 16-bit PCM WAV, or as MP3.") from None
    elif src.suffix.lower() == ".mp3":
        if not (head[:3] == b"ID3" or (head[0] == 0xFF and head[1] & 0xE0 == 0xE0)):
            raise ModError(f"{src.name} is not really an MP3 file. Convert it to MP3 or WAV first.")
    else:
        raise ModError(f"{src.suffix or 'This file'} sounds are not supported. Convert {src.name} to WAV or MP3 (Audacity: File > Export Audio).")
