"""The live sun, the sky and the lamps in a map's compiled entity file, `maps/<map>/entities/default_ents.vents_c`."""

from __future__ import annotations

import math
import struct
from typing import Any

import numpy as np

KV3 = struct.pack("<I", 0x4B563305) + bytes.fromhex("7c161274e9069846aff2e63eb59037e7")
HEAD = ("pack", "frame", "a1", "a4", "a8", "types", "counts", "size", "packed", "blobs", "blob_size", "a2", "blob_table",
        "a_size", "a_packed", "b_size", "b_packed", "b1", "b2", "b4", "b8", "members", "objects", "lists", "items")
END = bytes.fromhex("00ddeeff")
VALUES = {2: (1, "?"), 3: (8, "q"), 4: (8, "Q"), 5: (8, "d"), 11: (4, "i"), 12: (4, "I"), 19: (4, "f"), 20: (2, "h"), 21: (2, "H"), 22: (1, "b"), 23: (1, "B")}
FIXED = {1: None, 7: b"", 13: True, 14: False, 15: 0, 16: 1, 17: 0.0, 18: 1.0, 26: 0, 27: 1}
DOUBLE = 5
DARK = -20.0
KEYS = ("strength", "color", "turn", "height")


def _err(text: str) -> Exception:
    import modkit
    return modkit.ModError(text)


def _strange(why: str) -> Exception:
    return _err(f"The sun and the sky of this map can't be changed: {why}.\nDeadlock was probably updated. Leave them as they are until there is a new version of Deadlock Modding Studio.")


def unpack(b: bytes, size: int) -> tuple[bytes, np.ndarray]:
    """(the data, for each of its bytes how far back it was copied from, or 0 if it was written out)"""
    out, back, i = bytearray(), np.zeros(size, np.int64), 0

    def more(n: int) -> int:
        nonlocal i
        while n >= 15:
            x = b[i]
            i, n = i + 1, n + x
            if x != 255:
                break
        return n

    while True:
        t = b[i]
        i += 1
        n = more(t >> 4)
        out += b[i:i + n]
        i += n
        if i >= len(b):
            break
        d = b[i] | b[i + 1] << 8
        i += 2
        n, at = more(t & 15) + 4, len(out)
        if not 0 < d <= at or at + n > size:
            raise ValueError("a wrong step back")
        back[at:at + n] = d
        out += (out[at - d:] * (n // d + 1))[:n]
    if i != len(b) or len(out) != size:
        raise ValueError("a wrong size")
    return bytes(out), back


def pack(data: bytes, back: np.ndarray) -> bytes:
    """Packs data along steps back as `unpack` gives them. A step that doesn't fit the data is written out instead."""
    a, n = np.frombuffer(data, np.uint8), len(data)
    at = np.arange(n)
    good = (back > 0) & (back <= 0xFFFF) & (back <= at)
    good[good] = a[at[good]] == a[at[good] - back[good]]
    good[max(0, n - 5):] = False
    back = np.where(good, back, 0)
    edge = np.flatnonzero(np.diff(back, prepend=-1, append=-1))
    out, done = bytearray(), 0

    def more(x: int) -> bytes:
        return b"" if x < 15 else b"\xff" * ((x - 15) // 255) + bytes([(x - 15) % 255])

    for s, e in zip(edge[:-1].tolist(), edge[1:].tolist()):
        d, m = int(back[s]), e - s - 4
        if d and m >= 0 and s <= n - 12:
            lit = s - done
            out += bytes([min(lit, 15) << 4 | min(m, 15)]) + more(lit) + data[done:s] + struct.pack("<H", d) + more(m)
            done = e
    lit = n - done
    return bytes(out + bytes([min(lit, 15) << 4]) + more(lit) + data[done:])


class _Row:
    """The values of one unpacked part: a row for each size."""

    def __init__(self, data: bytes, at: int, counts: tuple[int, int, int, int]) -> None:
        self.data, self.at, self.to = data, {}, {}
        for size, n in zip((1, 2, 4, 8), counts):
            at = -(-at // size) * size if n else at
            self.at[size], at = at, at + n * size
            self.to[size] = at
        self.end = at

    def next(self, size: int, form: str) -> tuple[Any, int]:
        at = self.at[size]
        if at + size > self.to[size]:
            raise ValueError("a row is too short")
        self.at[size] = at + size
        return struct.unpack_from("<" + form, self.data, at)[0], at


class _Value:
    """A value and where it is: `kind` its type, `mark` where that type is written, `part` 0 or 1, `at` its place there (for 0.0 and 1.0 the place it would have)."""
    __slots__ = ("kind", "value", "mark", "part", "at", "alone")

    def __init__(self, kind: int, value: Any, mark: int, part: int, at: int, alone: bool) -> None:
        self.kind, self.value, self.mark, self.part, self.at, self.alone = kind, value, mark, part, at, alone

    def plain(self) -> Any:
        v = self.value
        return {k: x.plain() for k, x in v.items()} if isinstance(v, dict) else [x.plain() for x in v] if isinstance(v, list) else v


class _File:
    def __init__(self, data: bytes) -> None:
        size, _hv, _v, off, n = struct.unpack_from("<IHHII", data)
        if size != len(data) or n > 64:
            raise ValueError("another file size")
        blocks = [(data[(q := 8 + off + 12 * i):q + 4], q + 4, *struct.unpack_from("<II", data, q + 4)) for i in range(n)]
        (_t, self.entry, o, length), = [b for b in blocks if b[0] == b"DATA"]
        self.start = self.entry + o
        if self.start + length != size or any(q + o > self.start for _t, q, o, _s in blocks) or data[self.start:self.start + 20] != KV3:
            raise ValueError("another kind of data")
        self.before = data[:self.start]
        self.head = h = dict(zip(HEAD, struct.unpack_from("<25I", data, self.start + 20)))
        body = self.start + 120
        mid, end = body + h["a_packed"], body + h["a_packed"] + h["b_packed"]
        if h["pack"] != 1 or h["blob_size"] or h["blob_table"] or h["size"] != h["a_size"] + h["b_size"] or h["packed"] != end - body or data[end:] != END or h["size"] > 1 << 28:
            raise ValueError("packed in another way")
        self.parts = [unpack(data[body:mid], h["a_size"]), unpack(data[mid:end], h["b_size"])]
        self._read()

    def _read(self) -> None:
        h, (a, b) = self.head, (p[0] for p in self.parts)
        rows = _Row(a, 0, (h["a1"], h["a2"], h["a4"], h["a8"])), _Row(b, 4 * h["objects"], (h["b1"], h["b2"], h["b4"], h["b8"]))
        words = []
        for _ in range(rows[0].next(4, "I")[0]):
            at = rows[0].at[1]
            to = a.index(b"\0", at, rows[0].to[1])
            words.append(a[at:to].decode("utf-8", "replace"))
            rows[0].at[1] = to + 1
        sizes, t, limit = iter(struct.unpack_from(f"<{h['objects']}I", b)), rows[1].end, rows[1].end + h["types"]

        def kind() -> tuple[int, int]:
            nonlocal t
            at, k = t, b[t]
            t += 2 if k & 0x80 else 1
            if t > limit:
                raise ValueError("too few types")
            return k & 0x3F if k & 0x80 else k, at

        def value(k: int, mark: int, part: int, alone: bool = True) -> _Value:
            row = rows[part]
            if k in VALUES:
                return _Value(k, *(lambda v, at: (v, mark, part, at))(*row.next(*VALUES[k])), alone)
            if k in FIXED:
                return _Value(k, FIXED[k], mark, part, row.at[8], alone)
            if k == 6:
                v, at = row.next(4, "i")
                return _Value(k, "" if v == -1 else words[v], mark, part, at, alone)
            if k == 9:
                return _Value(k, {words[row.next(4, "I")[0]]: value(*kind(), part) for _ in range(next(sizes))}, mark, part, 0, alone)
            if k not in (8, 10, 24, 25):
                raise ValueError(f"type {k}")
            n = row.next(1, "B")[0] if k in (24, 25) else row.next(4, "I")[0]
            if n > len(b):
                raise ValueError("a list is too long")
            if k == 8:
                return _Value(k, [value(*kind(), part) for _ in range(n)], mark, part, 0, alone)
            one = kind()
            return _Value(k, [value(*one, 0 if k == 25 else part, False) for _ in range(n)], mark, part, 0, alone)

        self.root = value(*kind(), 1)
        if t != limit or next(sizes, None) is not None or any(r.at != r.to for r in rows) or b[-4:] != END:
            raise ValueError("something is left over")

    def entities(self) -> list[dict[str, _Value]]:
        return [e.value["keyValues3Data"].value["values"].value for e in self.root.value["m_entityKeyValues"].value]

    def put(self, new: list[tuple[_Value, Any]]) -> bytes:
        """The file with other values: whole numbers and doubles only."""
        parts, inserts, h = [bytearray(p[0]) for p in self.parts], [], dict(self.head)
        for v, x in new:
            if v.kind in (DOUBLE, 11, 12):
                struct.pack_into("<" + VALUES[v.kind][1], parts[v.part], v.at, x)
            elif v.kind in (17, 18) and v.alone and v.part == 1:
                parts[1][v.mark] = parts[1][v.mark] & 0xC0 | DOUBLE
                inserts.append((v.at, struct.pack("<d", x)))
            else:
                raise ValueError(f"type {v.kind} can't be written")
        inserts.sort(key=lambda i: i[0])
        old, back = np.arange(len(parts[1])), self.parts[1][1]
        now = old + 8 * np.searchsorted([at for at, _x in inserts], old, side="right")
        for at, x in reversed(inserts):
            parts[1][at:at] = x
        moved = np.zeros(len(parts[1]), np.int64)
        moved[now] = np.where(back > 0, now - now[old - back], 0)
        packed = [pack(bytes(parts[0]), self.parts[0][1]), pack(bytes(parts[1]), moved)]
        h["b8"] += len(inserts)
        h["a_size"], h["b_size"], h["a_packed"], h["b_packed"] = *map(len, parts), *map(len, packed)
        h["size"], h["packed"] = h["a_size"] + h["b_size"], h["a_packed"] + h["b_packed"]
        block = KV3 + struct.pack("<25I", *(h[k] for k in HEAD)) + b"".join(packed) + END
        before = bytearray(self.before)
        struct.pack_into("<I", before, 0, len(before) + len(block))
        struct.pack_into("<I", before, self.entry + 4, len(block))
        return bytes(before) + block


def _open(data: bytes) -> _File:
    try:
        return _File(data)
    except ValueError as exc:
        raise _strange(f"its file is built differently than expected ({exc})") from None
    except (IndexError, KeyError, TypeError, AttributeError, struct.error, RecursionError):
        raise _strange("its file is built differently than expected") from None


def _sun(f: _File) -> dict[str, _Value]:
    try:
        suns = [e for e in f.entities() if "classname" in e and e["classname"].value == "light_environment"]
    except (KeyError, TypeError, AttributeError):
        raise _strange("the list of its things is built differently than expected") from None
    if len(suns) != 1:
        raise _strange("no sun was found in it" if not suns else "it has more than one sun")
    e = suns[0]
    number = lambda v, kinds: isinstance(v, _Value) and v.kind in kinds and math.isfinite(v.value)  # noqa: E731
    three = lambda v, kinds: isinstance(v, _Value) and isinstance(v.value, list) and len(v.value) == 3 and all(number(x, kinds) for x in v.value)  # noqa: E731
    if not number(e.get("brightness"), (DOUBLE, 17, 18)) or not three(e.get("angles"), (DOUBLE, 17, 18)) or not three(e.get("color"), (11, 12)):
        raise _strange("its brightness, colour or direction is written differently than expected")
    if "enabled" in e and e["enabled"].value is not True:
        raise _strange("its sun is switched off")
    return e


def _where(e: dict[str, _Value]) -> tuple[float, float]:
    pitch, yaw, _roll = (math.radians(x.value) for x in e["angles"].value)
    x, y, z = -math.cos(pitch) * math.cos(yaw), -math.cos(pitch) * math.sin(yaw), math.sin(pitch)
    return math.degrees(math.atan2(y, x)), math.degrees(math.asin(max(-1.0, min(1.0, z))))


def _said(e: dict[str, _Value]) -> dict[str, Any]:
    turn, height = _where(e)
    return {"strength": 1.0, "color": [x.value / 255 for x in e["color"].value], "turn": turn, "height": height}


def read_sun(data: bytes) -> dict[str, Any]:
    """The sun of this file, as `change_sun` takes it. The strength is always 1, as it counts from what the file has."""
    return _said(_sun(_open(data)))


def _wanted(sun: dict[str, Any]) -> dict[str, Any]:
    """What was asked for, checked."""
    got = {k: v for k, v in sun.items() if v is not None}
    if other := [k for k in got if k not in KEYS]:
        raise _err(f"The sun has no setting called {', '.join(map(str, other))}.")

    def num(v: Any, low: float, high: float, name: str) -> float:
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not low <= v <= high:
            raise _err(f"The {name} of the sun must be a number from {low:g} to {high:g}.")
        return float(v)

    for k, low, high in (("strength", 0, 4), ("turn", -360, 360), ("height", 0, 90)):
        if k in got:
            got[k] = num(got[k], low, high, {"turn": "direction"}.get(k, k))
    if "color" in got:
        if not isinstance(got["color"], (list, tuple)) or len(got["color"]) != 3:
            raise _err("The colour of the sun must be three numbers from 0 to 1.")
        got["color"] = [num(c, 0, 1, "colour") for c in got["color"]]
    return got


def change_sun(data: bytes, sun: dict[str, Any]) -> bytes:
    """The entity file with another sun; what `sun` doesn't name stays. Always start from the game's own file. Without a change it is the same bytes, else it can be a few bytes longer."""
    want = _wanted(sun)
    f = _open(data)
    e = _sun(f)
    new: list[tuple[_Value, Any]] = []
    half = lambda x: float(np.float32(x))
    if want.get("strength", 1.0) != 1.0:
        new.append((e["brightness"], max(DARK, half(e["brightness"].value + math.log2(want["strength"]))) if want["strength"] else DARK))
    if "color" in want:
        new += [(v, round(c * 255)) for v, c in zip(e["color"].value, want["color"])]
    turn, height = _where(e)
    to = want.get("turn", turn), want.get("height", height)
    if abs((to[0] - turn + 180) % 360 - 180) > 1e-3 or abs(to[1] - height) > 1e-3:
        new += list(zip(e["angles"].value, (half(to[1]), half((to[0] + 180) % 360))))
    new = [(v, x) for v, x in new if v.value != x]
    if not new:
        return data
    return _put(f, new)


def _put(f: _File, new: list[tuple[_Value, Any]]) -> bytes:
    try:
        out = f.put(new)
    except (ValueError, IndexError, struct.error) as exc:
        raise _strange(f"its values can't be written ({exc})") from None
    for v, x in new:
        v.value = x
    if repr(_open(out).root.plain()) != repr(f.root.plain()):
        raise _err("The light could not be changed: the new file is not as it should be. Nothing was written.")
    return out


def change_sky(data: bytes, gains: list[float]) -> bytes:
    """The entity file with the light of its sky multiplied by one factor for each colour. All of its skies: one is seen, another lights the map."""
    if len(gains) != 3 or not all(math.isfinite(x) and x >= 0 for x in gains):
        raise _err("The light of the sky can't be read.")
    if list(gains) == [1.0] * 3:
        return data
    from tools import stage
    f = _open(data)
    most = max(gains)
    new: list[tuple[_Value, Any]] = []
    try:
        skies = [e for e in f.entities() if "classname" in e and e["classname"].value == "env_sky"]
        for e in skies:
            scale, tint = e["brightnessscale"], e["tint_color"].value
            if scale.kind not in (DOUBLE, 17, 18) or len(tint) != 3 or any(v.kind not in (11, 12) for v in tint):
                raise KeyError
            new.append((scale, float(np.float32(scale.value * most))))
            for v, x in zip(tint, gains):
                lin = float(stage.linear(v.value / 255)) * (x / most if most else 1)
                new.append((v, round(255 * (12.92 * lin if lin <= .0031308 else 1.055 * lin ** (1 / 2.4) - .055))))
    except (KeyError, TypeError, AttributeError):
        raise _strange("its sky is written differently than expected") from None
    if not skies:
        raise _strange("no sky was found in it")
    return _put(f, [(v, x) for v, x in new if v.value != x])


LAMPS = ("light_omni2", "light_barn", "light_rect")
CANDELA = 1000 / (4 * math.pi)


def _lamps(f: _File) -> list[tuple[str, dict[str, _Value]]]:
    """(the lamp's own number in the map's source, its values)"""
    out = []
    try:
        for e in f.entities():
            if "classname" in e and e["classname"].value in LAMPS:
                out.append((e["hammerUniqueId"].value, e))
    except (KeyError, TypeError, AttributeError):
        raise _strange("its lamps are written differently than expected") from None
    if len({k for k, _e in out}) != len(out) or not all(isinstance(k, str) and k for k, _e in out):
        raise _strange("its lamps can't be told apart")
    return out


def read_lamps(data: bytes) -> list[dict[str, Any]]:
    """All lamps of the map in the order of the file. Places and lengths are in inches, z up; angles in degrees; colours linear."""
    from tools import stage
    out = []
    num = lambda e, k, std: float(v.value) if (v := e.get(k)) is not None and isinstance(v.value, (int, float)) and math.isfinite(v.value) else std  # noqa: E731
    row = lambda e, k, std: [float(x.value) for x in v.value] if (v := e.get(k)) is not None and isinstance(v.value, list) and len(v.value) == len(std) else list(std)  # noqa: E731
    for uid, e in _lamps(_open(data)):
        try:
            p, y, r = (math.radians(v.value) for v in e["angles"].value)
            how = int(e["directlight"].value) if e["enabled"].value is True else 0
            lamp = {"id": uid, "kind": e["classname"].value.removeprefix("light_").rstrip("2"), "at": [float(v.value) for v in e["origin"].value],
                    "color": stage.linear([v.value / 255 for v in e["color"].value]).tolist(), "strength": CANDELA * 2 ** float(e["brightness"].value) * float(e["brightnessscale"].value), "range": float(e["range"].value)}
        except (KeyError, TypeError, ValueError, AttributeError):
            raise _strange("its lamps are written differently than expected") from None
        cp, sp, cy, sy, cr, sr = math.cos(p), math.sin(p), math.cos(y), math.sin(y), math.cos(r), math.sin(r)
        lamp.update(forward=[cp * cy, cp * sy, -sp], left=[sr * sp * cy - cr * sy, sr * sp * sy + cr * cy, sr * cp], up=[cr * sp * cy + sr * sy, cr * sp * sy - sr * cy, cr * cp],
                    baked=how == 1, live=how in (2, 3), skirt=min(1.0, max(0.0, num(e, "skirt", 0.1))))
        if lamp["kind"] == "barn":
            x, y, z = row(e, "size_params", (1, 1, 0))
            lamp["barn"] = {"size": [x, y], "spread": z, "shear": row(e, "shear", (0, 0)), "soft": [num(e, "soft_x", 0.25), num(e, "soft_y", 0.25)], "near": num(e, "skirt_near", 0.05)}
        else:
            lamp["outer"] = num(e, "outer_angle", 180.0)
            lamp["inner"] = min(lamp["outer"], num(e, "inner_angle", 180.0))
        out.append(lamp)
    return out


def change_lamps(data: bytes, lights: dict[str, list[float]]) -> bytes:
    """The entity file where single lamps give another light: red, green and blue, linear, counted like "color" of `read_lamps`, so the same three numbers change nothing."""
    if not all(len(g) == 3 and all(math.isfinite(x) and x >= 0 for x in g) for g in lights.values()):
        raise _err("The light of a lamp can't be read.")
    from tools import stage
    f = _open(data)
    lamps = dict(_lamps(f))
    if odd := [k for k in lights if k not in lamps]:
        raise _err(f"This map has no lamp with the number {', '.join(odd[:3])}{' and others' if len(odd) > 3 else ''}. Deadlock was probably updated: load the map in Blender again and set your lamps anew.")
    new: list[tuple[_Value, Any]] = []
    for uid, want in lights.items():
        e, most = lamps[uid], max(want)
        try:
            if e["directlight"].value not in ("2", "3"):
                continue
            scale, color = e["brightnessscale"], e["color"].value
            if scale.kind not in (DOUBLE, 17, 18) or len(color) != 3 or any(v.kind not in (11, 12) for v in color):
                raise KeyError
        except (KeyError, TypeError, AttributeError):
            raise _strange("its lamps are written differently than expected") from None
        was = [float(stage.linear(v.value / 255)) for v in color]
        g = most / max(was) if max(was) else 1.0
        if not max(was) or all(abs(w - g * c) <= 1e-4 * most for w, c in zip(want, was)):
            most = 1.0 if abs(g - 1) < 1e-6 else g
        else:
            new += [(v, round(255 * (12.92 * c if c <= .0031308 else 1.055 * c ** (1 / 2.4) - .055))) for v, c in zip(color, [x / most for x in want])]
        new.append((scale, float(np.float32(scale.value * most))))
    new = [(v, x) for v, x in new if v.value != x]
    return _put(f, new) if new else data
