"""Animations in Valve's DMX format, as Source Filmmaker exports them: as text (keyvalues2) or binary, versions 1 to 5 and 9."""

from __future__ import annotations

import re
import struct
from pathlib import Path
from typing import Any

import numpy as np

from tools.anim_core import qmul, qnorm
from tools.dmx_mesh import Element

FPS = 30.0
_KINDS = ["element", "int", "float", "bool", "string", "binary", "time", "color", "vector2", "vector3", "vector4", "qangle", "quaternion", "matrix"]
_FMT = {"int": "i", "float": "f", "bool": "?", "time": "i", "color": "4B", "vector2": "2f", "vector3": "3f", "vector4": "4f", "qangle": "3f", "quaternion": "4f", "matrix": "16f", "uint64": "Q", "uint8": "B"}


def read(file: Path) -> list[Element]:
    """Every element of the file; the first one is the root. Times are seconds."""
    d = file.read_bytes()
    m = re.match(rb"<!-- dmx encoding (\w+) (\d+) format (\w+) (\d+) -->\s*", d[:200])
    if not m:
        raise ValueError("it is not a DMX file")
    how, version = m[1].decode(), int(m[2])
    if how == "binary":
        return _binary(d, version)
    if how in ("keyvalues2", "keyvalues2_flat"):
        return _text(d[m.end():].decode("utf-8", "replace"))
    raise ValueError(f"its form \"{how}\" is not known")


def _binary(d: bytes, version: int) -> list[Element]:
    o = d.index(b"\n") + 1
    o += d[o:o + 1] == b"\0"

    def num(f: str) -> Any:
        nonlocal o
        v = struct.unpack_from("<" + f, d, o)
        o += struct.calcsize("<" + f)
        return v if len(v) > 1 else v[0]

    def text() -> str:
        nonlocal o
        e = d.index(b"\0", o)
        s, o = d[o:e].decode("utf-8", "replace"), e + 1
        return s
    if version >= 9:
        for _ in range(num("i")):
            raise ValueError("it has a part in front that is not known")
    words = [text() for _ in range(num("i" if version >= 4 else "h"))] if version >= 2 else []
    pick = (lambda: words[num("i" if version >= 5 else "h")]) if version >= 2 else text
    out = []
    for _ in range(num("i")):
        kind = pick()
        name = pick() if version >= 4 else text()
        out.append(Element(kind, name, d[o:o + 16]))
        o += 16

    def value(k: str, alone: bool) -> Any:
        nonlocal o
        if k == "element":
            i = num("i")
            if i == -2:
                text()
            return out[i] if i >= 0 else None
        if k == "string":
            return pick() if alone and version >= 4 else text()
        if k == "binary":
            n = num("i")
            o += n
            return d[o - n:o]
        if k == "id":
            o += 16
            return None
        v = num(_FMT[k])
        return v / 10000 if k == "time" else v
    for e in out:
        for _ in range(num("i")):
            key, t = pick(), num("B")
            if version >= 9:
                many, k = t >= 32, {15: "uint64", 16: "uint8"}.get(t % 32) or _KINDS[t % 32 - 1]
            else:
                many, k = t > 14, _KINDS[(t - 1) % 14]
            if k == "time" and version < 3:
                k = "id"
            if many and k in _FMT:
                n, f = num("i"), _FMT[k]
                a = np.frombuffer(d, {"i": "<i4", "f": "<f4", "?": "?", "B": "u1", "Q": "<u8"}[f[-1]], n * int(f[:-1] or 1), o)
                o += a.nbytes
                a = a.reshape(n, int(f[:-1])) if len(f) > 1 else a
                e.attrs[key] = (t, a / 10000 if k == "time" else a)
            else:
                e.attrs[key] = (t, [value(k, False) for _ in range(num("i"))] if many else value(k, True))
    return out


def _text(s: str) -> list[Element]:
    words = [(m[1] is not None, re.sub(r"\\(.)", lambda x: {"n": "\n", "t": "\t"}.get(x[1], x[1]), m[1]) if m[1] is not None else m[2])
             for m in re.finditer(r'"((?:[^"\\]|\\.)*)"|([{}\[\],])', s)]
    out: list[Element] = []
    ids: dict[str, Element] = {}
    later: list[tuple[Any, Any, str]] = []
    at = 0

    def take() -> tuple[bool, str]:
        nonlocal at
        at += 1
        return words[at - 1]

    def plain(kind: str, v: str) -> Any:
        if kind in ("int", "uint64", "uint8"):
            return int(v or 0)
        if kind in ("float", "time"):
            return float(v or 0)
        if kind == "bool":
            return v.strip() in ("1", "true")
        if kind in _FMT:
            return tuple(float(x) for x in v.split())
        return v

    def body(kind: str) -> Element:
        e = Element(kind)
        out.append(e)
        if take()[1] != "{":
            raise ValueError("a bracket is missing")
        while True:
            q, key = take()
            if not q:
                if key == "}":
                    return e
                raise ValueError("a bracket is in the wrong place")
            _q, kind_ = take()
            if kind_ == "elementid":
                ids[take()[1].lower()] = e
            elif kind_ == "element":
                later.append((e, key, take()[1].lower()))
                e.attrs[key] = (1, None)
            elif kind_.endswith("_array"):
                rows: list[Any] = []
                base = kind_[:-6]
                if take()[1] != "[":
                    raise ValueError("a bracket is missing")
                while True:
                    q, w = take()
                    if not q:
                        if w == "]":
                            break
                        continue
                    if base != "element":
                        rows.append(plain(base, w))
                    elif w == "element":
                        rows.append(None)
                        later.append((rows, len(rows) - 1, take()[1].lower()))
                    else:
                        rows.append(body(w))
                e.attrs[key] = (0, rows)
            elif words[at] == (False, "{"):
                e.attrs[key] = (1, body(kind_))
            else:
                v = plain(kind_, take()[1])
                if key == "name" and kind_ == "string":
                    e.name = v
                else:
                    e.attrs[key] = (0, v)
    while at < len(words):
        body(take()[1])
    for where, key, i in later:
        if isinstance(where, list):
            where[key] = ids.get(i)
        else:
            where.attrs[key] = (1, ids.get(i))
    return out


def _seconds(v: Any) -> Any:
    """Older tools write times as whole numbers, ten thousand for a second."""
    a = np.asarray(0.0 if v is None else v)
    return a / 10000 if a.dtype.kind in "iu" else a.astype(float)


def animation(file: Path) -> tuple[list[str], np.ndarray, np.ndarray, np.ndarray]:
    """(bones, their parents, places (frames, bones, 3), turns (frames, bones, 4)), each on its parent, at 30 frames a second."""
    els = read(file)
    get = lambda e, k: e.attrs[k][1] if e is not None and k in e.attrs else None  # noqa: E731
    names: list[str] = []
    parent: list[int] = []
    spot: list[Any] = []
    slot: dict[int, int] = {}

    def down(e: Any, pa: int) -> None:
        if e is None or id(e) in slot:
            return
        me = pa
        t = get(e, "transform")
        if t is not None and e.kind in ("DmeJoint", "DmeDag") and get(e, "shape") is None:
            me = len(names)
            slot[id(e)] = slot[id(t)] = me
            names.append(e.name)
            parent.append(pa)
            spot.append(t)
        for c in get(e, "children") or []:
            down(c, me)
    inside = {id(c) for e in els for c in get(e, "children") or []}
    for m in [e for e in els if e.kind == "DmeModel"] or [e for e in els if e.kind in ("DmeJoint", "DmeDag") and id(e) not in inside]:
        down(m, -1)
    clips = [e for e in els if e.kind == "DmeChannelsClip"]
    channels = [(c, x) for c in clips for x in get(c, "channels") or [] if x is not None]
    if not names or not channels:
        raise ValueError("no animation of a skeleton is in it")
    tracks = []
    for c, x in channels:
        i, what = slot.get(id(get(x, "toElement"))), get(x, "toAttribute")
        log = get(x, "log")
        layer = next(iter(get(log, "layers") or []), None)
        if i is None or what not in ("position", "orientation") or layer is None:
            continue
        times, values = _seconds(get(layer, "times")), np.asarray(get(layer, "values"), float)
        if len(times) and len(values) == len(times):
            tracks.append((c, i, what, times, values.reshape(len(times), -1)))
    if not tracks:
        raise ValueError("no animation of a skeleton is in it")
    lo, hi = min(t[3][0] for t in tracks), max(t[3][-1] for t in tracks)
    frame = get(tracks[0][0], "timeFrame")
    if frame is not None and (long := float(_seconds(get(frame, "duration") or get(frame, "durationTime")))) > 0:
        first = float(_seconds(get(frame, "offset") or get(frame, "offsetTime")))
        if first + long * float(get(frame, "scale") or 1) > lo and first < hi:
            lo, hi = max(lo, first), min(hi, first + long * float(get(frame, "scale") or 1))
    for _c, x in channels:
        layer = next(iter(get(get(x, "log"), "layers") or []), None)
        if x.name != "ShotBoundsChannel" or layer is None:
            continue
        times, seen = _seconds(get(layer, "times")), np.asarray(get(layer, "values"), bool).ravel()
        if len(seen) == len(times) and seen.any():
            a, b = int(seen.argmax()), len(seen) - 1 - int(seen[::-1].argmax())
            first, last = float(times[a]) if a else lo, float(times[b + 1]) if b + 1 < len(times) else hi
            if min(hi, last) > max(lo, first):
                lo, hi = max(lo, first), min(hi, last)
        break
    if hi - lo > 600:
        raise ValueError("it is longer than ten minutes")
    at = lo + np.arange(int(round((hi - lo) * FPS)) + 1) / FPS
    P, Q = np.zeros((len(at), len(names), 3)), np.zeros((len(at), len(names), 4))
    for i, t in enumerate(spot):
        P[:, i], Q[:, i] = get(t, "position") or (0, 0, 0), get(t, "orientation") or (0, 0, 0, 1)
    for _c, i, what, times, v in tracks:
        if what == "orientation":
            sign = np.where((v[1:] * v[:-1]).sum(1) < 0, -1.0, 1.0)
            v = v.copy()
            v[1:] *= np.cumprod(sign)[:, None]
        to = P if what == "position" else Q
        for k in range(v.shape[1]):
            to[:, i, k] = np.interp(at, times, v[:, k])
    if not (np.isfinite(P).all() and np.isfinite(Q).all()):
        raise ValueError("it has broken bone positions")
    Q = qnorm(Q)
    if any(str(get(e, "upAxis") or "").upper() == "Y" for e in els if e.kind == "DmeModel"):
        top = [i for i, pa in enumerate(parent) if pa < 0]
        P[:, top] = P[:, top][..., [2, 0, 1]]
        Q[:, top] = qmul(np.full(4, 0.5), Q[:, top])
    return names, np.array(parent), P, Q
