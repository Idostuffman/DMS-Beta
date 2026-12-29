"""The baked light of the Sandbox and the Hideout: a changed copy of the game's map, which the game takes instead of its own."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import struct
import sys
import threading
import time
import zlib
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path
from typing import Any, BinaryIO, Callable, Iterator

import numpy as np

V = 2
BEFORE_LAMPS = 1
PLACES = {"sandbox": ("Sandbox", "new_player_basics"), "hideout": ("Hideout", "dl_hideout")}
MARKER = "dms_map.json"
PARTS = ("walls", "heroes", "sky")
MOST = 4.0
LAMPS = 400
LIGHTS = {"walls": ("directional_irradiance_sh2_dc", "fog_irradiance_volume"), "heroes": ("env_light_probe_volume_atlas",)}
GOOD = 5000.0
SPARE = 300_000_000
LATE = "If Steam is updating Deadlock, wait until it is done and try again."
OPEN = "Another program has the changed map open, so nothing was done. Close Deadlock, wait a moment and try again."
Change = bytes | Callable[[bytes], bytes]
Stop = threading.Event | None


def _err(text: str) -> Exception:
    import modkit
    return modkit.ModError(text)


def _check_stop(stop: Stop) -> None:
    if stop is not None and stop.is_set():
        from tools import blender_link
        raise blender_link.Stopped("Stopped.")


def defaults(place: str) -> dict[str, Any]:
    return {"place": place, **{p: {"strength": 1.0, "color": [1.0, 1.0, 1.0]} for p in PARTS}}


def _map(place: Any) -> str:
    if not isinstance(place, str) or place not in PLACES:
        raise _err("The light can only be changed in the Sandbox and in the Hideout, not in the map of real matches.")
    return PLACES[place][1]


def _number(v: Any, name: str, lo: float, hi: float) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:
        raise _err(f"{name} must be a number from {lo:g} to {hi:g}.")
    return float(v)


def _color(v: Any, name: str) -> list[float]:
    if not isinstance(v, (list, tuple)) or len(v) != 3:
        raise _err(f"{name} must be three numbers from 0 to 1: red, green and blue.")
    return [_number(x, name, 0, 1) for x in v]


def check(settings: Any) -> dict[str, Any]:
    """The settings, complete and in range. `sun` keeps only what is given, and is left out when it changes nothing."""
    if not isinstance(settings, dict) or (odd := set(settings) - {"place", *PARTS, "sun", "lamps", "things", "things_of"}):
        raise _err("These light settings can't be read." + (f" They have unknown parts: {', '.join(sorted(map(str, odd)))}." if isinstance(settings, dict) else ""))
    _map(settings.get("place"))
    out = defaults(settings["place"])
    for part, name in ((p, p) for p in (*PARTS, "sun")):
        e = settings.get(part)
        if e is None:
            continue
        if not isinstance(e, dict) or set(e) - {"strength", "color", *(("turn", "height") if part == "sun" else ())}:
            raise _err(f"The light settings for the {name} can't be read.")
        e = {k: v for k, v in e.items() if v is not None}
        got: dict[str, Any] = {}
        if "strength" in e:
            got["strength"] = _number(e["strength"], f"The strength of the {name}", 0, MOST)
        if "color" in e:
            got["color"] = _color(e["color"], f"The colour of the {name}")
        if "turn" in e:
            got["turn"] = _number(e["turn"], "The direction of the sun", -360, 360)
        if "height" in e:
            got["height"] = _number(e["height"], "The height of the sun", 0, 90)
        if part != "sun":
            out[part].update(got)
        elif got and got != {"strength": 1.0}:
            out["sun"] = got
    if lamps := _lamps(settings.get("lamps")):
        out["lamps"] = lamps
    from tools import map_things
    if moved := map_things.check(settings["place"], settings.get("things")):
        if not isinstance(of := settings.get("things_of"), str) or not re.fullmatch(r"[0-9a-f]{8}", of):
            raise _err("It isn't known which version of the map the moved things belong to. Load the map in Blender again and move them anew.")
        out.update(things=moved, things_of=of)
    return out


def _lamps(d: Any) -> dict[str, dict[str, Any]]:
    """The changed lamps, checked and in order. Those that stay as they are fall out. Whether the map has them is seen when it is made."""
    if d is None:
        return {}
    if not isinstance(d, dict) or len(d) > LAMPS:
        raise _err("The settings of the lamps can't be read." if not isinstance(d, dict) else f"These are too many lamps: at most {LAMPS} can be changed.")
    out = {}
    for uid, e in d.items():
        if not isinstance(uid, str) or not re.fullmatch(r"[0-9]{1,10}(:[0-9]{1,10}){0,7}", uid):
            raise _err("One of the lamps has a number that can't be read. Load the map in Blender again.")
        if not isinstance(e, dict) or set(e) - {"strength", "color", "light"} or e.get("light") is not None and e.get("color") is not None:
            raise _err(f"The settings of the lamp {uid} can't be read.")
        got = {"strength": _number(1.0 if e.get("strength") is None else e["strength"], f"The strength of the lamp {uid}", 0, MOST)}
        if e.get("light") is not None:
            got["light"] = _color(e["light"], f"The colour of the lamp {uid}")
        else:
            got["color"] = _color([1.0] * 3 if e.get("color") is None else e["color"], f"The colour of the lamp {uid}")
        if "light" in got or _gains(got) != [1.0] * 3:
            out[uid] = got
    return dict(sorted(out.items()))


def lamp_light(own: list[float], e: dict[str, Any]) -> list[float]:
    """The light a lamp should have, where `own` is what it has in the game: both linear, red, green and blue. Its brightest colour gets at most MOST times as bright as the brightest one it had."""
    from tools import stage
    most = max(own)
    if e.get("light") is not None:
        return [float(e.get("strength", 1.0)) * most * float(x) for x in stage.linear(e["light"])]
    want = [c * g for c, g in zip(own, _gains(e))]
    over = max(want) / (MOST * most) if most > 0 else 0.0
    return [x / over for x in want] if over > 1 else want


def _gains(e: dict[str, Any]) -> list[float]:
    """One factor for each colour of the light."""
    from tools import stage
    c = [float(x) for x in e.get("color", (1, 1, 1))]
    lin = [1.0] * 3 if max(c) == min(c) else [float(x) for x in stage.linear(c)]
    grey = 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2] if max(c) != min(c) else 1.0
    if grey < 1e-6:
        lin, grey = [1.0] * 3, 1.0
    return [float(e.get("strength", 1)) * x / grey for x in lin]


def preview_gains(settings: dict[str, Any]) -> dict[str, list[float]]:
    """{"walls": [r, g, b], "heroes": the same, "sky": the same}: what the light there is multiplied by, for a picture in linear light."""
    s = check(settings)
    return {p: _gains(s[p]) for p in PARTS}


def unchanged(settings: dict[str, Any]) -> bool:
    """These settings are the game's own light."""
    s = check(settings)
    return not {"sun", "lamps", "things"} & set(s) and all(_gains(s[p]) == [1.0] * 3 for p in PARTS)


_LAYOUT = {
    0b00: (10, (5, 5, 5), "g2[4] b2[4] b3[4] r0[9:0] g0[9:0] b0[9:0] r1[4:0] g3[4] g2[3:0] g1[4:0] b3[0] g3[3:0] b1[4:0] b3[1] b2[3:0] r2[4:0] b3[2] r3[4:0] b3[3]"),
    0b01: (7, (6, 6, 6), "g2[5] g3[4] g3[5] r0[6:0] b3[0] b3[1] b2[4] g0[6:0] b2[5] b3[2] g2[4] b0[6:0] b3[3] b3[5] b3[4] r1[5:0] g2[3:0] g1[5:0] g3[3:0] b1[5:0] b2[3:0] r2[5:0] r3[5:0]"),
    0b00010: (11, (5, 4, 4), "r0[9:0] g0[9:0] b0[9:0] r1[4:0] r0[10] g2[3:0] g1[3:0] g0[10] b3[0] g3[3:0] b1[3:0] b0[10] b3[1] b2[3:0] r2[4:0] b3[2] r3[4:0] b3[3]"),
    0b00110: (11, (4, 5, 4), "r0[9:0] g0[9:0] b0[9:0] r1[3:0] r0[10] g3[4] g2[3:0] g1[4:0] g0[10] g3[3:0] b1[3:0] b0[10] b3[1] b2[3:0] r2[3:0] b3[0] b3[2] r3[3:0] g2[4] b3[3]"),
    0b01010: (11, (4, 4, 5), "r0[9:0] g0[9:0] b0[9:0] r1[3:0] r0[10] b2[4] g2[3:0] g1[3:0] g0[10] b3[0] g3[3:0] b1[4:0] b0[10] b2[3:0] r2[3:0] b3[1] b3[2] r3[3:0] b3[4] b3[3]"),
    0b01110: (9, (5, 5, 5), "r0[8:0] b2[4] g0[8:0] g2[4] b0[8:0] b3[4] r1[4:0] g3[4] g2[3:0] g1[4:0] b3[0] g3[3:0] b1[4:0] b3[1] b2[3:0] r2[4:0] b3[2] r3[4:0] b3[3]"),
    0b10010: (8, (6, 5, 5), "r0[7:0] g3[4] b2[4] g0[7:0] b3[2] g2[4] b0[7:0] b3[3] b3[4] r1[5:0] g2[3:0] g1[4:0] b3[0] g3[3:0] b1[4:0] b3[1] b2[3:0] r2[5:0] r3[5:0]"),
    0b10110: (8, (5, 6, 5), "r0[7:0] b3[0] b2[4] g0[7:0] g2[5] g2[4] b0[7:0] g3[5] b3[4] r1[4:0] g3[4] g2[3:0] g1[5:0] g3[3:0] b1[4:0] b3[1] b2[3:0] r2[4:0] b3[2] r3[4:0] b3[3]"),
    0b11010: (8, (5, 5, 6), "r0[7:0] b3[1] b2[4] g0[7:0] b2[5] g2[4] b0[7:0] b3[5] b3[4] r1[4:0] g3[4] g2[3:0] g1[4:0] b3[0] g3[3:0] b1[5:0] b2[3:0] r2[4:0] b3[2] r3[4:0] b3[3]"),
    0b11110: (6, (0, 0, 0), "r0[5:0] g3[4] b3[0] b3[1] b2[4] g0[5:0] g2[5] b2[5] b3[2] g2[4] b0[5:0] g3[5] b3[3] b3[5] b3[4] r1[5:0] g2[3:0] g1[5:0] g3[3:0] b1[5:0] b2[3:0] r2[5:0] r3[5:0]"),
    0b00011: (10, (0, 0, 0), "r0[9:0] g0[9:0] b0[9:0] r1[9:0] g1[9:0] b1[9:0]"),
    0b00111: (11, (9, 9, 9), "r0[9:0] g0[9:0] b0[9:0] r1[8:0] r0[10] g1[8:0] g0[10] b1[8:0] b0[10]"),
    0b01011: (12, (8, 8, 8), "r0[9:0] g0[9:0] b0[9:0] r1[7:0] r0[10:11] g1[7:0] g0[10:11] b1[7:0] b0[10:11]"),
    0b01111: (16, (4, 4, 4), "r0[9:0] g0[9:0] b0[9:0] r1[3:0] r0[10:15] g1[3:0] g0[10:15] b1[3:0] b0[10:15]"),
}


ONE = (0b00011, 0b00111, 0b01011, 0b01111)


def _runs(code: int) -> list[tuple[int, int, int, int]]:
    """(which number: end point * 3 + colour, its lowest bit, how many bits, where in the block)"""
    out, at = [], 2 if code < 2 else 5
    for c, end, a, b in re.findall(r"([rgb])(\d)\[(\d+)(?::(\d+))?\]", _LAYOUT[code][2]):
        n, hi, lo = int(end) * 3 + "rgb".index(c), int(a), int(b or a)
        bits = [(lo, hi - lo + 1)] if hi >= lo else [(k, 1) for k in range(lo, hi - 1, -1)]
        for low, many in bits:
            out.append((n, low, many, at))
            at += many
    assert at == (65 if code in ONE else 77)
    return out


_RUNS = {code: _runs(code) for code in _LAYOUT}


@lru_cache(None)
def _whole(bits: int) -> np.ndarray:
    """What the decoder makes of a stored end point: 0 to 65535."""
    q = np.arange(1 << bits, dtype=np.int64)
    if bits >= 15:
        return q.astype(np.int32)
    u = ((q << 16) + 0x8000) >> bits
    u[0], u[-1] = 0, 0xFFFF
    return u.astype(np.int32)


@lru_cache(None)
def _stored(bits: int) -> np.ndarray:
    """The other way: the nearest one that can be stored."""
    u = _whole(bits)
    return np.searchsorted((u[1:] + u[:-1]) / 2, np.arange(65536), "right").astype(np.int32)


def _shifted(gain: float) -> np.ndarray:
    """For each end point, 0 to 65535, the one with `gain` times the light."""
    u = np.arange(65536)
    return u.astype(np.int32) if gain == 1 else _shift(u, gain)


def _shift(u: np.ndarray, gain: Any) -> np.ndarray:
    """End points with `gain` times the light, one factor or one for each."""
    return _ends(_linear(u) * gain)


def _linear(u: np.ndarray) -> np.ndarray:
    """The light of end points. They count like half floats: 1024 steps for each doubling, even ones in between."""
    h = u * 31 / 64
    k = np.floor(h / 1024)
    return np.where(k == 0, h * 2.0 ** -24, (1024 + h - 1024 * k) * 2.0 ** (k - 25))


def _ends(v: np.ndarray) -> np.ndarray:
    """The other way."""
    e = np.floor(np.log2(np.maximum(v, 2.0 ** -14)))
    h = np.where(v < 2.0 ** -14, v * 2.0 ** 24, (e + 14 + v / 2.0 ** e) * 1024)
    return np.clip(np.rint(h * 64 / 31), 0, 65535).astype(np.int32)


def _read(code: int, lo: np.ndarray, hi: np.ndarray) -> np.ndarray:
    """[end point * 3 + colour, block]: the end points as they count, differences added up."""
    bits, delta, _ = _LAYOUT[code]
    out = np.zeros((6 if code in ONE else 12, len(lo)), np.int32)
    for n, low, many, at in _RUNS[code]:
        x = hi >> np.uint64(at - 64) if at >= 64 else lo >> np.uint64(at) if at + many <= 64 else lo >> np.uint64(at) | hi << np.uint64(64 - at)
        out[n] |= (x & np.uint64((1 << many) - 1)).astype(np.int32) << low
    if delta[0]:
        for n in range(3, len(out)):
            half = 1 << delta[n % 3] - 1
            out[n] = out[n % 3] + ((out[n] ^ half) - half) & (1 << bits) - 1
    return out


def _fit(code: int, want: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """What to store in this kind of block for the end points wanted, and how far off that is."""
    bits, delta, _ = _LAYOUT[code]
    q = _stored(bits).take(want)
    real, full = q, (1 << bits) - 1
    if delta[0]:
        real = q.copy()
        for n in range(3, len(q)):
            half = 1 << delta[n % 3] - 1
            d = q[n] - q[n % 3]
            round_ = (d + (full + 1 >> 1) & full) - (full + 1 >> 1)
            d = np.where((round_ >= -half) & (round_ < half), round_, np.clip(d, -half, half - 1))
            real[n] = q[n % 3] + d & full
            q[n] = d & 2 * half - 1
    off = (_whole(bits).take(real) - want).astype(np.float32)
    return q, (off * off).sum(0)


def _write(code: int, q: np.ndarray, lo: np.ndarray, hi: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The blocks with other end points; the pattern and the pixels' places between them stay."""
    head = 65 if code in ONE else 77
    a, b = np.full(len(lo), code, np.uint64), hi >> np.uint64(head - 64) << np.uint64(head - 64)
    for n, low, many, at in _RUNS[code]:
        x = (q[n] >> low & (1 << many) - 1).astype(np.uint64)
        if at < 64:
            a |= x << np.uint64(at)
        if at + many > 64:
            b |= x << np.uint64(at - 64) if at >= 64 else x >> np.uint64(64 - at)
    return a, b


def _mixed(ends: np.ndarray, gains: np.ndarray, adds: np.ndarray) -> np.ndarray:
    """End points [end point * 3 + colour, block] with their light multiplied, and with new light on top that is as strong in each end point as all three colours there together."""
    light = _linear(ends)
    out = np.empty(light.shape)
    for n in range(0, len(ends), 3):
        out[n:n + 3] = light[n:n + 3] * gains.T + light[n:n + 3].sum(0) * adds.T
    return _ends(out)


def _scale(blocks: np.ndarray, tables: list[np.ndarray] | None, gains: np.ndarray | None = None, adds: np.ndarray | None = None) -> np.ndarray:
    """With one table for each colour, or with `gains`: one factor for each block and colour, and `adds`, see `scale_blocks`."""
    lo, hi = blocks[:, 0], blocks[:, 1]
    out = blocks.copy()
    kind = np.where(lo & np.uint64(3) < 2, lo & np.uint64(3), lo & np.uint64(31)).astype(np.uint8)
    for code in _LAYOUT:
        at = np.flatnonzero(kind == code)
        if not len(at):
            continue
        a, b = lo[at], hi[at]
        ends = _whole(_LAYOUT[code][0]).take(_read(code, a, b))
        want = _mixed(ends, gains[at], adds[at]) if adds is not None else np.stack([tables[n % 3].take(ends[n]) if gains is None else _shift(ends[n], gains[at, n % 3]) for n in range(len(ends))])

        family = [code, *(c for c in _LAYOUT if c != code and (c in ONE) == (code in ONE))]
        q, best = _fit(code, want)
        which = np.full(len(at), code, np.uint8)
        if len(bad := np.flatnonzero(best > GOOD)):
            for c in family[1:]:
                q2, off = _fit(c, want[:, bad])
                if len(b2 := np.flatnonzero(off < best[bad])):
                    s = bad[b2]
                    q[:, s], best[s], which[s] = q2[:, b2], off[b2], c
        for c in family:
            if len(s := np.flatnonzero(which == c)):
                out[at[s], 0], out[at[s], 1] = _write(c, q[:, s], a[s], b[s])
    return out


def scale_blocks(data: Any, gains: Any, stop: Stop = None, adds: np.ndarray | None = None) -> bytes:
    """BC6H blocks (light without a sign) with red, green and blue multiplied: three factors for all, or an array with three for each block. Nothing is unpacked, so the pictures stay as sharp as they were."""
    each = isinstance(gains, np.ndarray)
    if adds is not None and not (each and adds.shape == gains.shape and np.isfinite(adds).all() and np.min(adds, initial=0) >= 0):
        raise ValueError("the light on top doesn't fit")
    if len(data) % 16:
        raise ValueError("not whole blocks")
    if each and gains.shape != (len(data) // 16, 3) or not each and len(gains) != 3 or not (np.isfinite(gains).all() and np.min(gains, initial=0) >= 0):
        raise ValueError("three factors from 0 up are needed")
    if not each and all(g == 1 for g in gains):
        return bytes(data)
    a = np.frombuffer(data, "<u8").reshape(-1, 2)
    out, tables, step = a.copy() if each else np.empty_like(a), None if each else [_shifted(g) for g in gains], 1 << 19

    def part(i: int) -> None:
        if stop is not None and stop.is_set():
            return
        if not each:
            out[i:i + step] = _scale(a[i:i + step], tables)
            return
        new = np.zeros(len(gains[i:i + step]), bool) if adds is None else (adds[i:i + step] > 0).any(1)
        for at, more in (((gains[i:i + step] != 1).any(1) & ~new, False), (new, True)):
            if len(at := i + np.flatnonzero(at)):
                out[at] = _scale(a[at], None, gains[at], adds[at] if more else None)

    with ThreadPoolExecutor(min(3, os.cpu_count() or 1)) as pool:
        for _ in pool.map(part, range(0, len(a), step)):
            pass
    _check_stop(stop)
    return out.tobytes()


_SECOND = np.array([0xCCCC, 0x8888, 0xEEEE, 0xECC8, 0xC880, 0xFEEC, 0xFEC8, 0xEC80, 0xC800, 0xFFEC, 0xFE80, 0xE800, 0xFFE8, 0xFF00, 0xFFF0, 0xF000,
                    0xF710, 0x008E, 0x7100, 0x08CE, 0x008C, 0x7310, 0x3100, 0x8CCE, 0x088C, 0x3110, 0x6666, 0x366C, 0x17E8, 0x0FF0, 0x718E, 0x399C])
_SHORT = np.array([15] * 17 + [2, 8, 2, 2, 8, 8, 15, 2, 8, 2, 2, 8, 8, 2, 2])
_BETWEEN = {3: np.array([0, 9, 18, 27, 37, 46, 55, 64], np.int32), 4: np.array([0, 4, 9, 13, 17, 21, 26, 30, 34, 38, 43, 47, 51, 55, 60, 64], np.int32)}


def _light(blocks: np.ndarray) -> np.ndarray:
    """[block, 4, 4, colour] as half floats: the light in the blocks."""
    out = np.zeros((len(blocks), 16, 3), np.uint16)
    first = blocks[:, 0]
    kind = np.where(first & np.uint64(3) < 2, first & np.uint64(3), first & np.uint64(31)).astype(np.uint8)
    for code in _LAYOUT:
        s = np.flatnonzero(kind == code)
        if not len(s):
            continue
        one, hi = code in ONE, blocks[s, 1]
        ends = _whole(_LAYOUT[code][0]).take(_read(code, blocks[s, 0], hi))
        part, left, got = (hi >> np.uint64(13) & np.uint64(31)).astype(np.int64), hi >> np.uint64(1 if one else 18), np.empty((16, len(s), 3), np.uint16)
        for p in range(16):
            bits = np.full(len(s), 4 if p else 3, np.uint64) if one else np.where((p == 0) | (_SHORT[part] == p), 2, 3).astype(np.uint64)
            w = _BETWEEN[4 if one else 3].take((left & (np.uint64(1) << bits) - np.uint64(1)).astype(np.int64))
            left = left >> bits
            second = None if one else (_SECOND[part] >> p & 1).astype(bool)
            for c in range(3):
                a, b = (ends[c], ends[3 + c]) if one else (np.where(second, ends[6 + c], ends[c]), np.where(second, ends[9 + c], ends[3 + c]))
                got[p, :, c] = (a * (64 - w) + b * w + 32 >> 6) * 31 >> 6
        out[s] = got.transpose(1, 0, 2)
    return out.view(np.float16).reshape(-1, 4, 4, 3)


def light_of(data: bytes, points: int = 1, stop: Stop = None) -> np.ndarray:
    """[layer, y, x, colour]: the light in a compiled picture, with 1, 2 or 4 points along each side of a block."""
    head, w, h, deep = _texture(data)
    a = np.frombuffer(data, "<u8", offset=head).reshape(-1, 2)
    bw, bh, n, step = (w + 3) // 4, (h + 3) // 4, 4 // points, 1 << 17
    out = np.empty((len(a), points, points, 3), np.float16 if points > 1 else np.float32)

    def part(i: int) -> None:
        if stop is None or not stop.is_set():
            out[i:i + step] = _light(a[i:i + step]).astype(np.float32).reshape(-1, points, n, points, n, 3).mean((2, 4))

    with ThreadPoolExecutor(min(3, os.cpu_count() or 1)) as pool:
        for _ in pool.map(part, range(0, len(a), step)):
            pass
    _check_stop(stop)
    return out.reshape(deep, bh, bw, points, points, 3).transpose(0, 1, 3, 2, 4, 5).reshape(deep, bh * points, bw * points, 3)


def _texture(data: bytes) -> tuple[int, int, int, int]:
    """(where the pixels start, width, height, layers) of a light picture."""
    try:
        head, _hv, _v, off, count = struct.unpack_from("<IHHII", data)
        d = next(q + 4 + struct.unpack_from("<I", data, q + 4)[0] for i in range(count) if data[(q := 8 + off + i * 12):q + 4] == b"DATA")
        w, h, deep, kind, mips = struct.unpack_from("<HHHBB", data, d + 20)
    except (struct.error, StopIteration):
        raise _err(f"A light picture of the map could not be read. {LATE}") from None
    if kind != 19 or mips != 1 or len(data) - head != ((w + 3) // 4) * ((h + 3) // 4) * deep * 16:
        raise _err("This Deadlock version keeps the light of its maps in another way, so the studio can't change it yet. Look for a newer version of the studio.")
    return head, w, h, deep


def scale_texture(data: bytes, gains: Any, stop: Stop = None, adds: np.ndarray | None = None) -> bytes:
    """A compiled texture of the game with its light multiplied, by three factors or by three for each block, and with light on top (see `scale_blocks`). Everything but the pixels stays."""
    head, *_size = _texture(data)
    if not isinstance(gains, np.ndarray):
        return data if all(g == 1 for g in gains) else data[:head] + scale_blocks(memoryview(data)[head:], gains, stop)
    if len(gains) * 16 != len(data) - head:
        raise _err(f"The lamps don't fit the light pictures of this map. {LATE}")
    return data[:head] + scale_blocks(memoryview(data)[head:], gains, stop, adds)


MB = 1 << 20
_HEAD = "<7I"


class _Entry:
    __slots__ = ("crc", "first", "at", "size")

    def __init__(self, crc: int, first: bytes, at: int, size: int) -> None:
        self.crc, self.first, self.at, self.size = crc, first, at, size


def _split(path: str) -> tuple[str, str, str]:
    folder, _, name = path.rpartition("/")
    stem, dot, ext = name.rpartition(".")
    return (ext, folder or " ", stem) if dot else (" ", folder or " ", name)


def _index(f: BinaryIO) -> tuple[tuple[int, ...], dict[str, _Entry]]:
    """The head and the list of files. ValueError when it isn't a map like the game's: version 2, all in one file."""
    size = os.fstat(f.fileno()).st_size
    f.seek(0)
    head = f.read(28)
    if len(head) < 28:
        raise ValueError("it is empty or cut off")
    h = struct.unpack(_HEAD, head)
    if h[:2] != (0x55AA1234, 2):
        raise ValueError("it is not a VPK of version 2")
    if 28 + sum(h[2:]) > size or not h[6] and 28 + sum(h[2:]) != size:
        raise ValueError("it is cut off or has something at its end")
    t, at, out = f.read(h[2]), 0, {}

    def word() -> str:
        nonlocal at
        end = t.index(0, at)
        s, at = t[at:end].decode("utf-8"), end + 1
        return s

    try:
        while ext := word():
            while folder := word():
                while stem := word():
                    crc, pre, part, off, n, end = struct.unpack_from("<IHHIIH", t, at)
                    first = t[at + 18:at + 18 + pre]
                    at += 18 + pre
                    path = ("" if folder == " " else folder + "/") + stem + ("" if ext == " " else "." + ext)
                    if part != 0x7FFF or end != 0xFFFF or len(first) != pre or off + n > h[3] or path in out:
                        raise ValueError(f"its entry for {path} is wrong")
                    out[path] = _Entry(crc, first, off, n)
    except struct.error:
        raise ValueError("its list is cut off") from None
    if at != len(t):
        raise ValueError("its list has a wrong length")
    return h, out


def _pieces(f: BinaryIO, at: int, size: int, stop: Stop = None) -> Iterator[bytes]:
    f.seek(at)
    while size:
        _check_stop(stop)
        b = f.read(min(size, MB))
        if not b:
            raise ValueError("it is cut off")
        size -= len(b)
        yield b


def write_map(src: Path, dst: Path, change: dict[str, Change], stop: Stop = None) -> None:
    """`src` with some files replaced or added, of any length. `change`: the new bytes, or what makes them out of the old ones, so that only one"""
    with src.open("rb") as f, dst.open("wb") as g:
        h, old = _index(f)
        base, tree, places_ = 28 + h[2], bytearray(), {}
        groups: dict[str, dict[str, list[str]]] = {}
        for path in [*old, *(p for p in change if p not in old)]:
            ext, folder, stem = _split(path)
            groups.setdefault(ext, {}).setdefault(folder, []).append(stem)
            if path not in old and callable(change[path]):
                raise KeyError(path)
        for ext, folders in groups.items():
            tree += ext.encode() + b"\0"
            for folder, stems in folders.items():
                tree += folder.encode() + b"\0"
                for stem in stems:
                    path = ("" if folder == " " else folder + "/") + stem + ("" if ext == " " else "." + ext)
                    first = b"" if path in change else old[path].first
                    tree += stem.encode() + b"\0"
                    places_[path] = len(tree)
                    tree += struct.pack("<IHHIIH", 0, len(first), 0x7FFF, 0, 0, 0xFFFF) + first
                tree += b"\0"
            tree += b"\0"
        tree += b"\0"
        g.write(bytes(28) + tree)
        sums, chunk, inside, total = [], hashlib.md5(), 0, 0

        def put(b: bytes) -> None:
            nonlocal chunk, inside, total
            g.write(b)
            view = memoryview(b)
            while len(view):
                part = view[:MB - inside]
                chunk.update(part)
                inside, total, view = inside + len(part), total + len(part), view[len(part):]
                if inside == MB:
                    sums.append(chunk.digest())
                    chunk, inside = hashlib.md5(), 0

        for path in [*sorted(old, key=lambda p: old[p].at), *(p for p in change if p not in old)]:
            start, crc, new = total, 0, change.get(path)
            if path in old and not isinstance(new, bytes):
                e, kept = old[path], []
                was = zlib.crc32(e.first)
                for b in _pieces(f, base + e.at, e.size, stop):
                    was = zlib.crc32(b, was)
                    if new is None:
                        put(b)
                    else:
                        kept.append(b)
                if was != e.crc:
                    raise ValueError(f"{path} in it is damaged")
                crc = was
                if new is not None:
                    data = e.first + b"".join(kept)
                    del kept
                    new = new(data)
                    del data
            if new is not None:
                _check_stop(stop)
                crc = zlib.crc32(new)
                put(new)
            struct.pack_into("<I", tree, places_[path], crc)
            struct.pack_into("<II", tree, places_[path] + 8, start if total > start else 0, total - start)
        if inside:
            sums.append(chunk.digest())
        table = b"".join(struct.pack("<HHII", 0x7FFF, 0, i * MB, min(MB, total - i * MB)) + s for i, s in enumerate(sums))
        g.write(table + hashlib.md5(tree).digest() + hashlib.md5(table).digest())
        g.seek(0)
        g.write(struct.pack(_HEAD, *h[:2], len(tree), total, len(table), 48, 0) + tree)
        g.flush()
    with dst.open("r+b") as g:
        whole = hashlib.md5()
        for b in _pieces(g, 0, dst.stat().st_size, stop):
            whole.update(b)
        g.write(whole.digest())
        g.flush()
        os.fsync(g.fileno())


def verify(path: Path, stop: Stop = None) -> dict[str, tuple[int, int]]:
    """Reads a map without a signature from start to end and compares every checksum: {file: (crc, size)}. ValueError says what is wrong."""
    with path.open("rb") as f:
        h, files = _index(f)
        size, base = 28 + sum(h[2:]), 28 + h[2]
        if h[5] != 48 or h[6] or h[4] % 28:
            raise ValueError("its head is wrong")
        f.seek(28)
        tree = f.read(h[2])
        f.seek(base + h[3])
        table, own = f.read(h[4]), f.read(48)
        if own[:16] != hashlib.md5(tree).digest() or own[16:32] != hashlib.md5(table).digest():
            raise ValueError("the checksum of its list is wrong")
        end = 0
        for i in range(0, len(table), 28):
            part, kind, at, n = struct.unpack_from("<HHII", table, i)
            if (part, kind, at) != (0x7FFF, 0, end) or not n or at + n > h[3]:
                raise ValueError("its table of checksums is wrong")
            m = hashlib.md5()
            for b in _pieces(f, base + at, n, stop):
                m.update(b)
            if m.digest() != table[i + 12:i + 28]:
                raise ValueError(f"the checksum of its data at {at} is wrong")
            end = at + n
        if end != h[3]:
            raise ValueError("its table of checksums has gaps")
        for name, e in files.items():
            crc = zlib.crc32(e.first)
            for b in _pieces(f, base + e.at, e.size, stop):
                crc = zlib.crc32(b, crc)
            if crc != e.crc:
                raise ValueError(f"the checksum of {name} is wrong")
        whole = hashlib.md5()
        for b in _pieces(f, 0, size - 16, stop):
            whole.update(b)
        if whole.digest() != own[32:]:
            raise ValueError("its own checksum is wrong")
    return {name: (e.crc, e.size + len(e.first)) for name, e in files.items()}


def identity(path: Path) -> dict[str, int]:
    """Which version of a map this is. The crc is that of its list and checksums, which stand for all that is inside, so this is quick."""
    st = path.stat()
    with path.open("rb") as f:
        h, _files = _index(f)
        f.seek(0)
        crc = zlib.crc32(f.read(28 + h[2]))
        f.seek(28 + h[2] + h[3])
        crc = zlib.crc32(f.read(), crc)
    return {"size": st.st_size, "mtime": st.st_mtime_ns, "crc": crc}


def _source(game: Any, place: str) -> Path:
    return Path(game.dir) / "maps" / f"{_map(place)}.vpk"


def _target(game: Any, place: str) -> Path:
    return Path(game.dir) / "addons" / "maps" / f"{_map(place)}.vpk"


class _Busy(OSError):
    """The map is there but can't be read just now."""


def _note(path: Path) -> tuple[dict[str, Any] | None, bool]:
    """_look, with some patience: a virus scanner or another studio may just have the file. _Busy when it stays so."""
    for wait in (0.05, 0.2, 0.5, 0):
        try:
            return _look(path)
        except OSError as exc:
            if not wait:
                raise _Busy(*exc.args) from None
            time.sleep(wait)
    raise AssertionError


def _look(path: Path) -> tuple[dict[str, Any] | None, bool]:
    """What one of the studio's maps says about itself, {} when that is damaged, and whether it has its full length. None for every other file."""
    try:
        with path.open("rb") as f:
            h = struct.unpack(_HEAD, f.read(28))
            t, mark = f.read(h[2]) if h[0] == 0x55AA1234 else b"", b"json\0 \0" + MARKER[:-5].encode() + b"\0"
            if (at := t.find(mark)) < 0:
                return None, False
            crc, _pre, _part, off, n, _end = struct.unpack_from("<IHHIIH", t, at + len(mark))
            f.seek(28 + h[2] + off)
            d = f.read(min(n, MB))
            whole = 28 + sum(h[2:]) == os.fstat(f.fileno()).st_size
            try:
                d = json.loads(d) if zlib.crc32(d) == crc else {}
            except (ValueError, RecursionError):
                d = {}
            return (d if isinstance(d, dict) else {}), whole
    except (ValueError, struct.error):
        return None, False


def state(game: Any) -> dict[str, dict[str, Any]]:
    """{place: {"state", "settings", "file"}}. "none": the game's own map is used. "ours": made here for this version of the game. "old": made"""
    out = {}
    for place in PLACES:
        f, how, settings = _target(game, place), "none", None
        if os.path.lexists(f):
            try:
                note, whole = _note(f)
            except _Busy:
                note, whole, busy = None, False, os.path.lexists(f)
                how = "busy" if busy else "none"
            else:
                how = "other"
            if note is not None:
                how = "old"
                try:
                    settings = check(note.get("settings"))
                    now, was = identity(_source(game, place)), note.get("map") or {}
                    if whole and (note.get("v") == V or note.get("v") == BEFORE_LAMPS and "lamps" not in settings) and settings["place"] == place and (was.get("size"), was.get("crc")) == (now["size"], now["crc"]):
                        how = "ours"
                except (RuntimeError, OSError, ValueError, AttributeError):
                    pass
        out[place] = {"state": how, "settings": settings, "file": str(f)}
    return out


def read_file(game: Any, place: str, rel: str) -> bytes:
    """One file of the game's own map: `rel` is its path below maps/<map>/."""
    path = f"maps/{_map(place)}/{rel}"
    try:
        with _source(game, place).open("rb") as f:
            h, files = _index(f)
            e = files[path]
            return e.first + b"".join(_pieces(f, 28 + h[2] + e.at, e.size))
    except (OSError, ValueError, KeyError):
        raise _err(f"The map of the {PLACES[place][0]} could not be read. {LATE}") from None


ENTITIES = "entities/default_ents.vents_c"


def sun(game: Any, place: str) -> dict[str, Any]:
    """The game's own sun there: {"strength": 1, "color", "turn", "height"}, as in the settings."""
    from tools import map_ents
    return map_ents.read_sun(read_file(game, place, ENTITIES))


def _running() -> None:
    import modkit
    if modkit.deadlock_running():
        raise _err("Deadlock is running and keeps its maps open. Close it, then try again.")


def _alive(pid: int) -> bool:
    """A program with this number is running."""
    if sys.platform != "win32":
        return True
    import ctypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype, k.CloseHandle.argtypes = ctypes.c_void_p, (ctypes.c_void_p,)
    h = k.OpenProcess(0x100000, False, pid)
    if not h:
        return ctypes.get_last_error() == 5
    ended = k.WaitForSingleObject(ctypes.c_void_p(h), 0) == 0
    k.CloseHandle(h)
    return not ended


def _sweep(folder: Path) -> None:
    """Takes away what a power cut left behind, but not what another studio is making just now."""
    for f in folder.glob("*.dms_part"):
        try:
            who = re.search(r"\.([0-9]{1,9})\.[0-9]+\.dms_part$", f.name)
            if time.time() - f.stat().st_mtime > 3600 or not (who and _alive(int(who[1]))):
                f.unlink()
        except OSError:
            pass


def _tidy(folder: Path) -> None:
    """The same, and the folder goes too when nothing else is in it."""
    _sweep(folder)
    if folder.is_symlink() or folder.is_junction():
        return
    try:
        folder.rmdir()
    except OSError:
        pass


def _changes(place: str, s: dict[str, Any], files: Any, log: Callable[[str], None], stop: Stop, shares: dict[str, Any] | None = None, own_: dict[str, list[float]] | None = None,
             move: Callable[[bytes | None], dict[str, bytes]] | None = None) -> dict[str, Change]:
    """What has to become different in the map. When single lamps are changed: `own_` has the colour of each lamp in the game, `shares` for "walls" and "heroes" what each has baked there."""
    m, out = _map(place), {}
    lamps = {k: lamp_light(own_[k], e) for k, e in s.get("lamps", {}).items()}
    pairs = {k: (own_[k], w) for k, w in lamps.items()}

    def light(gains: list[float], text: str) -> Callable[[bytes], bytes]:
        return lambda data: (log(text), scale_texture(data, gains, stop))[1]

    def each(own: Any, gains: list[float], text: str) -> Callable[[bytes], bytes]:
        def new(data: bytes) -> bytes:
            log(text)
            times, adds = own.gains(pairs, (len(data) - _texture(data)[0]) // 16)
            times *= np.asarray(gains, np.float32)
            return scale_texture(data, times, stop, adds if adds is None else adds * np.asarray(gains, np.float32))
        return new

    for part, words in (("walls", "Changing the light on walls and floor"), ("heroes", "Changing the light on heroes")):
        own = (shares or {}).get(part)
        own = own if own is not None and any(own.count(k) for k in lamps if k in own.ids) else None
        if (gains := _gains(s[part])) == [1.0] * 3 and own is None:
            continue
        for i, name in enumerate(LIGHTS[part]):
            path = f"maps/{m}/lightmaps/{name}.vtex_c"
            if path in files and own is not None and not i:
                out[path] = each(own, gains, words)
            elif path in files and gains == [1.0] * 3:
                continue
            elif path in files:
                out[path] = light(gains, words if not i else "Changing the light in the fog")
            elif not i:
                raise _err(f"The map of the {PLACES[place][0]} has no light picture the studio knows. {LATE}")
    sky = _gains(s["sky"])
    if s.get("sun") or sky != [1.0] * 3 or lamps or move:
        from tools import map_ents
        path = f"maps/{m}/{ENTITIES}"
        if path not in files:
            raise _err(f"The sun and the sky of the {PLACES[place][0]} were not found. {LATE}")

        def ents(data: bytes) -> bytes:
            log("Changing the sun" if s.get("sun") else "Changing the sky" if sky != [1.0] * 3 else "Changing the lamps" if lamps else "Moving the things")
            data = map_ents.change_lamps(map_ents.change_sky(map_ents.change_sun(data, s.get("sun") or {}), sky), lamps)
            return move(data)[path] if move else data
        out[path] = ents
        if move:
            out.update((k, v) for k, v in move(None).items() if k != path)
    return out


def put_in(game: Any, settings: dict[str, Any], log: Callable[[str], None] = print, stop: Stop = None) -> Path | None:
    """Makes the map with this light and puts it into the game. None when the settings are the game's own light: then ours is taken out."""
    import modkit
    s = check(settings)
    place = s["place"]
    name, src, dst = PLACES[place][0], _source(game, place), _target(game, place)
    if unchanged(s):
        take_out(game, place, log)
        return None
    _running()
    if not modkit.addons_enabled(game):
        raise _err("Deadlock does not load mods yet, so it would not use this light. Start Deadlock Mod Manager once; it switches mods on. Then try again.")
    theirs = f"There is already a map for the {name} from another mod, so nothing was changed.\nTake this file out yourself if you don't want it any more: {dst}"
    if (how := state(game)[place]["state"]) == "other":
        raise _err(theirs)
    if how == "busy":
        raise _err(OPEN)
    if not src.is_file():
        raise _err(f"The map of the {name} was not found in the game. {LATE}")
    part = dst.with_name(f"{dst.name}.{os.getpid()}.{threading.get_ident()}.dms_part")
    shares, known = None, {}
    if lamps := s.get("lamps"):
        from tools import map_ents, map_scene
        known = {e["id"]: e for e in map_ents.read_lamps(read_file(game, place, ENTITIES))}
        if odd := [k for k in lamps if k not in known]:
            raise _err(f"The {name} has no lamp with the number {odd[0]}. Deadlock was probably updated: load the map in Blender again and set your lamps anew.")
        if any(known[k]["baked"] for k in lamps):
            shares = map_scene.shares(game, place, log, stop)
    move = None
    if s.get("things"):
        from tools import map_things
        log("Looking for the moved things")
        map_things.change(game, place, s["things"], of=s["things_of"])
        s["things"] = map_things.check(place, s["things"], game)
        if not s["things"]:
            del s["things"], s["things_of"]
            if unchanged(s):
                take_out(game, place, log)
                return None
        else:
            move = lambda ents: map_things.change(game, place, s["things"], ents, s["things_of"])  # noqa: E731
    try:
        now = identity(src)
        dst.parent.mkdir(parents=True, exist_ok=True)
        _sweep(dst.parent)
        need = now["size"] + SPARE
        if (free := shutil.disk_usage(dst.parent).free) < need:
            raise _err(f"There is not enough room on the disk with Deadlock: {need / 1e9:.1f} GB are needed and {free / 1e9:.1f} GB are free. Make some room and try again.")
        with src.open("rb") as f:
            files = {k: (e.crc, e.size + len(e.first)) for k, e in _index(f)[1].items()}
        change = _changes(place, s, files, log, stop, shares, {k: known[k]["color"] for k in s.get("lamps", {})}, move)
        change[MARKER] = json.dumps({"studio": "Deadlock Modding Studio", "v": V, "place": place, "settings": s, "map": now}, indent=1).encode()
        log(f"Copying the map of the {name}")
        write_map(src, part, change, stop)
        log("Checking the copy")
        got = verify(part, stop)
        if set(got) != {*files, MARKER} or any(got[k] != files[k] for k in files if k not in change):
            raise ValueError("the copy is not the same as the game's map")
        if identity(src) != now:
            raise ValueError("the game's map has just changed")
        _check_stop(stop)
        _running()
        if (how := state(game)[place]["state"]) in ("other", "busy"):
            raise _err(theirs if how == "other" else OPEN)
        modkit.move_into_place(part, dst)
    except ValueError as exc:
        raise _err(f"The map of the {name} could not be copied without mistakes, so nothing was changed. {LATE}\n({exc})") from None
    except OSError as exc:
        raise modkit.disk_full(exc) or _err(f"The map could not be put into the game. Is Deadlock or another program using it?\n({exc})") from None
    finally:
        try:
            part.unlink(missing_ok=True)
        except OSError:
            pass
        _tidy(dst.parent)
    log(f"The {name} has your light now.")
    return dst


def take_out(game: Any, place: str = "", log: Callable[[str], None] = print) -> list[str]:
    """Back to the game's own light, in one place or in both. Maps from somebody else stay. The places where something was taken out."""
    if place:
        _map(place)
    now = {p: s["state"] for p, s in state(game).items() if place in ("", p)}
    if "busy" in now.values():
        raise _err(OPEN)
    found = [p for p, how in now.items() if how in ("ours", "old")]
    if found:
        _running()
    for p in found:
        try:
            _target(game, p).unlink(missing_ok=True)
        except OSError as exc:
            raise _err(f"The map of the {PLACES[p][0]} could not be taken out. Is another program using it?\n({exc})") from None
        log(f"The {PLACES[p][0]} has the game's own light again.")
    _tidy(Path(game.dir) / "addons" / "maps")
    return found
