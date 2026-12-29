"""One interface over every keyable track: object transforms, pelvis, bones, expressions, visibility, attachment."""

from __future__ import annotations

import copy
from typing import Any, Callable, Iterable, Iterator

import numpy as np

from app.scene_graph import SceneDocument, set_track_vec
from tools import anim_core as ac

KeyRef = tuple[str, str, int]

_FIELDS = {"obj_pos": "v", "obj_rot": "r", "obj_scale": "s", "pelvis_pos": "v", "visible": "b", "attach": None}
_LABELS = {"obj_pos": "Position", "obj_rot": "Rotation", "obj_scale": "Scale", "pelvis_pos": "Pelvis Position",
           "visible": "Visible", "attach": "Attachment"}
_WORDS = {"arm_upper": "Upper Arm", "arm_lower": "Forearm", "leg_upper": "Thigh", "leg_lower": "Shin", "ankle": "Foot", "ball": "Toes",
          "clavicle": "Shoulder", "neck_0": "Neck", "spine_0": "Spine Lower", "spine_1": "Spine Mid", "spine_2": "Spine Upper", "spine_3": "Chest"}


def bone_label(name: str) -> str:
    base, side = (name[:-2], name[-1]) if name.endswith(("_L", "_R")) else (name, "")
    text = _WORDS.get(base)
    if text is None:
        parts = base.replace("finger_", "").split("_")
        parts = [str(int(p) + 1) if p.isdigit() else p.capitalize() for p in parts]
        text = " ".join(parts)
    return f"{text} {side}".strip()


def label(ch: str) -> str:
    if ch.startswith("bone:"):
        return bone_label(ch[5:])
    if ch.startswith("expr:"):
        return ch[5:].replace("_", " ").title()
    return _LABELS.get(ch, ch)


def field(ch: str) -> str | None:
    return "r" if ch.startswith("bone:") else "w" if ch.startswith("expr:") else _FIELDS[ch]


def is_rotation(ch: str) -> bool:
    return ch.startswith("bone:") or ch == "obj_rot"


def is_curve(ch: str) -> bool:
    return ch not in ("visible", "attach")


def get_keys(tracks: dict[str, Any], ch: str) -> list[dict[str, Any]]:
    if ch.startswith("bone:"):
        return (tracks.get("bones") or {}).get(ch[5:]) or []
    if ch.startswith("expr:"):
        return (tracks.get("expressions") or {}).get(ch[5:]) or []
    return tracks.get(ch) or []


def set_keys(tracks: dict[str, Any], ch: str, keys: list[dict[str, Any]]) -> None:
    keys = sorted(keys, key=lambda k: int(k["frame"]))
    for prefix, store in (("bone:", "bones"), ("expr:", "expressions")):
        if ch.startswith(prefix):
            group = tracks.setdefault(store, {})
            if keys:
                group[ch[5:]] = keys
            else:
                group.pop(ch[5:], None)
            return
    tracks[ch] = keys


def channels(tracks: dict[str, Any]) -> Iterator[tuple[str, list[dict[str, Any]]]]:
    for ch in _FIELDS:
        if tracks.get(ch):
            yield ch, tracks[ch]
    for store, prefix in (("bones", "bone:"), ("expressions", "expr:")):
        for name, keys in (tracks.get(store) or {}).items():
            if keys:
                yield prefix + name, keys


def set_value(tracks: dict[str, Any], ch: str, frame: int, value: Any) -> None:
    keys = list(get_keys(tracks, ch))
    v = [round(float(c), 3) for c in value] if isinstance(value, (list, tuple, np.ndarray)) else value
    more = {}
    if is_curve(ch) and not any(int(k["frame"]) == frame for k in keys) and any(int(k["frame"]) > frame for k in keys):
        before = max((k for k in keys if int(k["frame"]) < frame), key=lambda k: int(k["frame"]), default=None)
        if before and before.get("i"):
            more = {"i": "smooth" if before["i"] == "ease" else before["i"]}
    set_track_vec(keys, frame, {field(ch): v, **more})
    set_keys(tracks, ch, keys)


class KeyDrag:
    """Moves keys relative to where the drag began, so keys passed over on the way are not destroyed."""

    def __init__(self, scene: SceneDocument, sel: Iterable[KeyRef]) -> None:
        self.scene = scene
        self.sel = set(sel)
        self.orig = {}
        for uid, ch, _f in self.sel:
            o = scene.get_object(uid)
            if o and (uid, ch) not in self.orig:
                self.orig[(uid, ch)] = copy.deepcopy(get_keys(o.tracks, ch))
        self.first = min((f for *_x, f in self.sel), default=0)

    def apply(self, df: int = 0, dv: dict[KeyRef, dict[int, float]] | None = None, scale: float | None = None, pivot: int = 0) -> set[KeyRef]:
        """df frames in time, dv = {key: {component: amount}} in value, or `scale` time around `pivot`."""
        df = max(df, -self.first)
        out: set[KeyRef] = set()
        for (uid, ch), keys in self.orig.items():
            moved: dict[int, dict[str, Any]] = {}
            kept: dict[int, dict[str, Any]] = {}
            for k in keys:
                f = int(k["frame"])
                if (uid, ch, f) not in self.sel:
                    kept[f] = k
                    continue
                nk = copy.deepcopy(k)
                nf = max(0, int(round(pivot + (f - pivot) * scale)) if scale is not None else f + df)
                nk["frame"] = nf
                add = (dv or {}).get((uid, ch, f))
                if add and is_curve(ch):
                    fld = field(ch)
                    if isinstance(nk[fld], list):
                        for c, amount in add.items():
                            if c < len(nk[fld]):
                                nk[fld][c] = round(float(nk[fld][c]) + amount, 3)
                    else:
                        nk[fld] = round(float(nk[fld]) + add.get(0, 0.0), 4)
                moved[nf] = nk
                out.add((uid, ch, nf))
            obj = self.scene.get_object(uid)
            if obj:
                set_keys(obj.tracks, ch, list({**kept, **moved}.values()))
        return out


def delete_keys(scene: SceneDocument, sel: Iterable[KeyRef]) -> None:
    by_ch: dict[tuple[str, str], set[int]] = {}
    for uid, ch, f in sel:
        by_ch.setdefault((uid, ch), set()).add(f)
    for (uid, ch), frames in by_ch.items():
        o = scene.get_object(uid)
        if o:
            set_keys(o.tracks, ch, [k for k in get_keys(o.tracks, ch) if int(k["frame"]) not in frames])


def set_kind(scene: SceneDocument, sel: Iterable[KeyRef], kind: str) -> bool:
    """How the motion goes on after the chosen keys; "" follows the clip's own setting. True when something changed."""
    changed = False
    for uid, ch in {(u, c) for u, c, _f in sel if is_curve(c)}:
        o = scene.get_object(uid)
        for k in get_keys(o.tracks, ch) if o else []:
            if (uid, ch, int(k["frame"])) in sel and k.get("i", "") != kind:
                changed = True
                if kind:
                    k["i"] = kind
                else:
                    del k["i"]
    return changed


def kind_of(k: dict[str, Any], default: str) -> str:
    return k.get("i") or default


def copy_keys(scene: SceneDocument, sel: Iterable[KeyRef]) -> list[tuple[str, str, dict[str, Any]]]:
    sel = set(sel)
    if not sel:
        return []
    start = min(f for *_x, f in sel)
    out = []
    for uid, ch in {(u, c) for u, c, _f in sel}:
        o = scene.get_object(uid)
        for k in get_keys(o.tracks, ch) if o else []:
            if (uid, ch, int(k["frame"])) in sel:
                nk = copy.deepcopy(k)
                nk["frame"] = int(k["frame"]) - start
                out.append((uid, ch, nk))
    return out


def paste_keys(scene: SceneDocument, clip: list[tuple[str, str, dict[str, Any]]], frame: int) -> set[KeyRef]:
    out: set[KeyRef] = set()
    for uid, ch, k in clip:
        o = scene.get_object(uid)
        if not o:
            continue
        nk = copy.deepcopy(k)
        nk["frame"] = int(k["frame"]) + frame
        set_keys(o.tracks, ch, [x for x in get_keys(o.tracks, ch) if int(x["frame"]) != nk["frame"]] + [nk])
        out.add((uid, ch, nk["frame"]))
    return out


def sample(tracks: dict[str, Any], ch: str, x: np.ndarray, mode: str, loop: float | None) -> np.ndarray | None:
    """Channel values at frames x -> (F, C); rotations come back as unwrapped Euler degrees."""
    keys = get_keys(tracks, ch)
    if not keys or not is_curve(ch):
        return None
    t = np.array([float(k["frame"]) for k in keys])
    v = np.array([np.atleast_1d(k[field(ch)]) for k in keys], dtype=np.float64)
    mode = ac.key_modes(keys, mode)
    if not is_rotation(ch):
        return ac.sample_curve(t, v, x, mode, loop)
    e = ac.q_to_euler(ac.sample_rot(t, ac.euler_to_q(v), x, mode, loop))
    return np.degrees(np.unwrap(np.radians(e), axis=0))


class TimeSelection:
    """SFM-style time selection: full strength between hold_in and hold_out, easing to nothing at the outer edges."""

    def __init__(self, a: float = 0, b: float = 8, c: float = 16, d: float = 24) -> None:
        self.a, self.b, self.c, self.d = a, b, c, d

    def weights(self, x: np.ndarray) -> np.ndarray:
        up = np.clip((x - self.a) / max(1e-6, self.b - self.a), 0, 1) if self.b > self.a else (x >= self.b).astype(float)
        dn = np.clip((self.d - x) / max(1e-6, self.d - self.c), 0, 1) if self.d > self.c else (x <= self.c).astype(float)
        w = np.minimum(up, dn)
        return w * w * (3 - 2 * w)

    def shift(self, df: float) -> None:
        self.a += df; self.b += df; self.c += df; self.d += df

    def frames(self) -> list[int]:
        return [int(round(v)) for v in (self.a, self.b, self.c, self.d)]


Points = dict[int, tuple[np.ndarray, str, bool]]


def refit(new: Points, ch: str, x: np.ndarray, want: np.ndarray, default: str, loop: float | None, free: np.ndarray | None = None) -> None:
    """A curve whose neighbour keys changed bends differently: add keys until it is `want` again at the whole frames `x`, except where `free`."""
    rot = is_rotation(ch)
    tol = 0.25 if rot else 0.005 if ch == "obj_scale" else 0.01 if ch.startswith("expr:") else 0.05
    sample = ac.sample_rot if rot else ac.sample_curve
    if not len(x):
        return
    first, last = int(x[0]), int(x[-1])
    for _ in range(30):
        at = sorted(new)
        if len(at) < 2:
            return
        kn = [new[n][1] for n in at]
        now = sample(np.array(at, float), np.stack([new[n][0] for n in at]), x, kn if len(set(kn)) > 1 else kn[0], loop)
        err = ac.qangle(now, want) if rot else np.abs(now - want).max(axis=1)
        if free is not None:
            err[free] = 0.0
        more = False
        for a, b, kind in zip(at[:-1], at[1:], kn[:-1]):
            if b - a < 2 or kind == "step" or (kind == "linear" and not rot):
                continue
            lo, hi = max(a + 1, first), min(b, last + 1)
            if hi <= lo:
                continue
            part = err[lo - first: hi - first]
            if part.max() > tol:
                more = True
                kind = "linear" if kind == "linear" else "smooth"
                new[a] = (new[a][0], kind, new[a][2])
                f = lo + int(part.argmax())
                new[f] = (want[f - first], kind, new[a][2])
        if not more:
            return


def point_key(ch: str, frame: int, point: tuple[np.ndarray, str, bool], default: str) -> dict[str, Any]:
    val, kind, own = point
    val = ac.q_to_euler(val) if is_rotation(ch) else val
    return {"frame": frame, field(ch): round(float(val[0]), 4) if ch.startswith("expr:") else [round(float(c), 3) for c in val],
            **({"i": kind} if own or kind != default else {})}


def blend_over_selection(
    keys: list[dict[str, Any]], ch: str, sel: TimeSelection, last_frame: int, mode: str, loop: float | None,
    target: Callable[[np.ndarray, np.ndarray], np.ndarray], amount: float, rest: list[float] | float,
) -> list[dict[str, Any]]:
    """Blend a channel towards target(frames, values) inside the time selection; everything outside stays as it was."""
    fld = field(ch)
    rot = is_rotation(ch)
    scalar = ch.startswith("expr:")
    base = keys or [{"frame": 0, fld: rest}]
    t = np.array([float(k["frame"]) for k in base])
    v = np.array([np.atleast_1d(k[fld]) for k in base], dtype=np.float64)
    if rot:
        v = ac.continuous(ac.euler_to_q(v))
    lo, hi = max(0, int(np.floor(sel.a))), min(last_frame, int(np.ceil(sel.d)))
    if hi < lo:
        return keys
    dense = np.arange(lo, hi + 1, dtype=np.float64)
    default, mode = mode, ac.key_modes(base, mode)
    get = (lambda x: ac.sample_rot(t, v, x, mode, loop)) if rot else (lambda x: ac.sample_curve(t, v, x, mode, loop))
    orig = get(dense)
    goal = target(dense, orig)
    w = np.clip(sel.weights(dense) * amount, 0.0, 1.5)
    mixed = ac.qslerp(orig, goal, w) if rot else orig + (goal - orig) * w[:, None]
    marks = {f for f in sel.frames() if lo <= f <= hi} | {lo, hi}
    marks |= {int(k["frame"]) for k in keys if lo <= int(k["frame"]) <= hi}

    ms = sorted(marks)
    for a, b in zip(ms[:-1], ms[1:]):
        if b - a > 10:
            marks |= set(range(a + 5, b - 2, 5))
    out = [k for k in keys if not lo <= int(k["frame"]) <= hi]
    for f in sorted(marks):
        val = mixed[f - lo]
        if rot:
            val = ac.q_to_euler(val)
        before = next((k for k in reversed(base) if int(k["frame"]) <= f), None)
        kind = before and before.get("i")
        if (kind or default) == "ease" and int(before["frame"]) != f:
            kind = "smooth"
        out.append({"frame": f, fld: float(round(val[0], 4)) if scalar else [round(float(c), 3) for c in val], **({"i": kind} if kind else {})})
    out.sort(key=lambda k: int(k["frame"]))
    at = [int(k["frame"]) for k in out]
    if not keys or (at[0] >= lo and at[-1] <= hi):
        return out

    vals = np.array([np.atleast_1d(k[fld]) for k in out], dtype=np.float64)
    vals = ac.euler_to_q(vals) if rot else vals
    new: Points = {f: (q, k.get("i") or default, bool(k.get("i"))) for f, q, k in zip(at, vals, out)}
    x = np.arange(max([at[0], *[f for f in at if f < lo][-2:][:1]]), min([at[-1], *[f for f in at if f > hi][:2][-1:]]) + 1)
    was = dict(new)
    refit(new, ch, x, get(x.astype(float)), default, loop, (x >= lo) & (x <= hi))
    have = {int(k["frame"]): k for k in out}
    return [have[f] if f in have and new[f][1] == was[f][1] else {**have[f], "i": new[f][1]} if f in have else point_key(ch, f, new[f], default) for f in sorted(new)]
