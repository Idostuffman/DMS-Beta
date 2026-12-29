"""Makes a model with too many points lighter, the same way every time (see thinner.py)."""

from __future__ import annotations

import hashlib
import os
import threading
import zipfile
import zlib
from collections import OrderedDict
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np

from app.universal_glb import AssetPrimitive
from tools import cache_care, thinner
from model_base import HARD_VERTS, LIGHT, MAX_VERTS, _err, points, too_large
from model_read import _compact


def heavy(prims: list[AssetPrimitive], e: dict[str, Any]) -> bool:
    """`light` has something to do, which can take a minute or two the first time."""
    return points(prims) > MAX_VERTS and not e.get("all_points")


_LIGHT: "OrderedDict[tuple[int, ...], tuple[list[AssetPrimitive], list[AssetPrimitive], tuple[int, int]]]" = OrderedDict()
_LIGHT_LOCK = threading.Lock()
_LIGHT_WORK: dict[str, threading.Lock] = {}
CLOSING = threading.Event()


class _Either:
    def __init__(self, *events: threading.Event | None) -> None:
        self.events = [x for x in events if x is not None]

    def is_set(self) -> bool:
        return any(x.is_set() for x in self.events)


def told(prims: list[AssetPrimitive]) -> tuple[int, int] | None:
    """(points before, points now) of an import that `light` has made lighter just now."""
    with _LIGHT_LOCK:
        got = _LIGHT.get(tuple(map(id, prims)))
    return got[2] if got else None


def light(prims: list[AssetPrimitive], e: dict[str, Any], stop: threading.Event | None = None) -> tuple[list[AssetPrimitive], tuple[int, int] | None]:
    """(the primitives of an import with no more points than run well in the game, points before and now when it was too heavy). `e`: the edit, or the"""
    total = points(prims)
    if not heavy(prims, e):
        if total > HARD_VERTS:
            raise too_large(total)
        return prims, None
    key = tuple(map(id, prims))
    with _LIGHT_LOCK:
        if got := _LIGHT.get(key):
            _LIGHT.move_to_end(key)
            return list(got[1]), got[2]
    h = hashlib.sha1(f"{LIGHT}|{thinner.VERSION}".encode())
    for p in prims:
        for a in (p.v_rest, p.n_rest, p.uvs, p.indices):
            h.update(b"-" if a is None else f"{a.dtype}{a.shape}".encode())
            h.update(b"" if a is None else np.ascontiguousarray(a))
    name = h.hexdigest()[:24]
    with _LIGHT_LOCK:
        work = _LIGHT_WORK.setdefault(name, threading.Lock())
    with work:
        with _LIGHT_LOCK:
            got = _LIGHT.get(key)
        if not got:
            kept = _light_file(name, prims) or _make_light(name, prims, _Either(stop, CLOSING))
            out = _lighter(prims, *kept)
            got = (list(prims), out, (total, points(out)))
            with _LIGHT_LOCK:
                _LIGHT[key] = got
                while len(_LIGHT) > 8:
                    _LIGHT.popitem(last=False)
    if got[2][1] > HARD_VERTS:
        raise _err(f"This model is made of many small pieces, so it could only be brought down from {total:,} to {got[2][1]:,} points. The game takes {HARD_VERTS:,} at most. "
                   "Hide a piece of the model, or make it simpler in Blender.")
    return list(got[1]), got[2]


def _light_path(name: str) -> Path:
    import modkit
    return modkit.CACHE / "models" / f"{name}.npz"


def _light_file(name: str, prims: list[AssetPrimitive]) -> tuple[np.ndarray, np.ndarray, np.ndarray] | None:
    """What `_make_light` found out about this shape before."""
    f = _light_path(name)
    try:
        with np.load(f, allow_pickle=False) as z:
            tri, which, n = z["tri"], z["which"], z["n"]
    except (OSError, ValueError, KeyError, EOFError, zipfile.BadZipFile, zlib.error):
        return None
    if tri.shape != (len(which), 3) or not len(which) or n.shape != (len(used := np.unique(tri)), 3) or used[-1] >= points(prims) or which.max() >= sum(len(p.indices) // 3 for p in prims):
        return None
    cache_care.touch(f)
    return tri, which, n


def _make_light(name: str, prims: list[AssetPrimitive], stop: _Either) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(the triangles that are left, counted through all primitives, which ones of all they are, the normals of the points in them)"""
    off = np.cumsum([0] + [len(p.v_rest) for p in prims])
    try:
        v, n = np.concatenate([p.v_rest for p in prims]).astype(float), np.concatenate([p.n_rest for p in prims]).astype(float)
        v *= 100 / max(float(np.ptp(v, axis=0).max()), 1e-9)
        uv = np.concatenate([p.uvs if p.uvs is not None else np.zeros((len(p.v_rest), 2)) for p in prims])
        own = np.repeat(np.arange(len(prims)), np.diff(off))
        whole = np.concatenate([p.indices.reshape(-1, 3).astype(np.int64) + o for p, o in zip(prims, off)])
        to, n = thinner.weld(v, n, uv, own)
        tri = to[whole]
        left, which = thinner.thin(v, tri, thinner.spots(v, n, own, tri), LIGHT, stop=stop)
    except MemoryError:
        raise _err(f"This model has {int(off[-1]):,} points, and this computer has too little free memory to make it lighter. Close other programs and try again, or make it simpler in Blender.") from None
    if stop.is_set():
        raise _err("Another model was picked in the meantime.")
    gone = np.setdiff1d(np.arange(len(prims)), own[left[:, 0]])
    if len(gone):
        first = np.searchsorted(own[whole[:, 0]], gone)
        order = np.argsort(np.concatenate([which, first]), kind="stable")
        left, which = np.concatenate([left, whole[first]])[order], np.concatenate([which, first])[order]
    left, n = left.astype(np.uint32), n[np.unique(left)].astype(np.float32)
    f = _light_path(name)
    tmp = f.with_name(f"{f.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        with tmp.open("wb") as out:
            np.savez(out, tri=left, which=which.astype(np.uint32), n=n)
        os.replace(tmp, f)
    except OSError:
        tmp.unlink(missing_ok=True)
    return left, which, n


def _lighter(prims: list[AssetPrimitive], tri: np.ndarray, which: np.ndarray, n: np.ndarray) -> list[AssetPrimitive]:
    used, out = np.unique(tri), []
    start = np.cumsum([0] + [len(p.indices) // 3 for p in prims])
    at = np.cumsum([0] + [len(p.v_rest) for p in prims])
    for i, p in enumerate(prims):
        mine = (which >= start[i]) & (which < start[i + 1])
        q = replace(p, indices=(tri[mine] - at[i]).reshape(-1).astype(np.uint32), n_rest=p.n_rest.copy())
        there = used[(used >= at[i]) & (used < at[i + 1])]
        q.n_rest[there - at[i]] = n[np.searchsorted(used, there)]
        q = _compact(q)
        q.__dict__.update({k: x for k, x in p.__dict__.items() if k not in q.__dict__}, lighter=(which[mine].astype(np.int64) - start[i], p))
        out.append(q)
    return out
