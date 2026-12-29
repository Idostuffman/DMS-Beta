"""Read and write Valve's binary DMX, and swap the geometry inside a model's mesh file."""

from __future__ import annotations

import struct
import uuid
from pathlib import Path
from typing import Any

import numpy as np

EL, INT, FLOAT, BOOL, STR = 1, 2, 3, 4, 5
_FMT = {INT: "i", FLOAT: "f", BOOL: "?", 7: "i", 8: "4B", 9: "2f", 10: "3f", 11: "4f", 12: "3f", 13: "4f", 14: "16f", 15: "Q", 16: "B"}
_HEAD = b"<!-- dmx encoding binary 9 format model 22 -->\n\0"


class Element:
    def __init__(self, kind: str, name: str = "", guid: bytes = b"", **attrs: tuple[int, Any]) -> None:
        self.kind, self.name, self.guid, self.attrs = kind, name, guid or uuid.uuid4().bytes, dict(attrs)

    def __getitem__(self, key: str) -> Any:
        return self.attrs[key][1]


def read(path: Path) -> list[Element]:
    d = path.read_bytes()
    if b"encoding binary 9" not in d[:60]:
        raise ValueError(f"{path.name} is not a binary DMX")
    o = d.index(b"\0") + 1

    def i32() -> int:
        nonlocal o
        o += 4
        return struct.unpack_from("<i", d, o - 4)[0]

    def text() -> str:
        nonlocal o
        e = d.index(b"\0", o)
        s, o = d[o:e].decode("utf-8", "surrogateescape"), e + 1
        return s

    if i32() != 0:
        raise ValueError("unexpected DMX prefix data")
    strings = [text() for _ in range(i32())]
    els = []
    for _ in range(i32()):
        kind, name = strings[i32()], strings[i32()]
        els.append(Element(kind, name, d[o:o + 16]))
        o += 16

    def value(t: int, in_array: bool) -> Any:
        nonlocal o
        if t == EL:
            i = i32()
            if i == -2:
                raise ValueError("external DMX element")
            return els[i] if i >= 0 else None
        if t == STR:
            return text() if in_array else strings[i32()]
        if t == 6:
            n = i32()
            o += n
            return d[o - n:o]
        f = "<" + _FMT[t]
        r = struct.unpack_from(f, d, o)
        o += struct.calcsize(f)
        return r if len(r) > 1 else r[0]

    for e in els:
        for _ in range(i32()):
            key, t = strings[i32()], d[o]
            o += 1
            if t < 32:
                e.attrs[key] = (t, value(t, False))
            elif t - 32 in _FMT:
                n, f = i32(), _FMT[t - 32]
                a = np.frombuffer(d, np.dtype({"i": "<i4", "f": "<f4", "?": "?", "B": "u1", "Q": "<u8"}[f[-1]]), n * int(f[:-1] or 1), o)
                o += a.nbytes
                e.attrs[key] = (t, a.reshape(n, int(f[:-1])) if len(f) > 1 else a)
            else:
                e.attrs[key] = (t, [value(t - 32, True) for _ in range(i32())])
    return els


def write(root: Element, path: Path) -> None:
    order, seen, todo = [], {}, [root]
    while todo:
        e = todo.pop(0)
        if id(e) in seen:
            continue
        seen[id(e)] = len(order)
        order.append(e)
        for t, v in e.attrs.values():
            todo += [v] if t == EL and v is not None else [x for x in v if x is not None] if t == EL + 32 else []
    strings: dict[str, int] = {}
    sid = lambda s: struct.pack("<i", strings.setdefault(s, len(strings)))  # noqa: E731
    head = b"".join(sid(e.kind) + sid(e.name) + e.guid for e in order)
    body = []
    for e in order:
        body.append(struct.pack("<i", len(e.attrs)))
        for key, (t, v) in e.attrs.items():
            body.append(sid(key) + bytes([t]))
            if t == EL:
                body.append(struct.pack("<i", seen[id(v)] if v is not None else -1))
            elif t == STR:
                body.append(sid(v))
            elif t == 6:
                body.append(struct.pack("<i", len(v)) + v)
            elif t < 32:
                body.append(struct.pack("<" + _FMT[t], *(v if isinstance(v, tuple) else (v,))))
            else:
                body.append(struct.pack("<i", len(v)))
                if t == EL + 32:
                    body += [struct.pack("<i", seen[id(x)] if x is not None else -1) for x in v]
                elif t == STR + 32:
                    body += [x.encode("utf-8", "surrogateescape") + b"\0" for x in v]
                else:
                    body.append(np.ascontiguousarray(v).tobytes())
    table = b"".join(s.encode("utf-8", "surrogateescape") + b"\0" for s in strings)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_HEAD + struct.pack("<ii", 0, len(strings)) + table + struct.pack("<i", len(order)) + head + b"".join(body))


def joint_names(path: Path) -> list[str]:
    model = next(e for e in read(path) if e.kind == "DmeModel")
    return [j.name for j in model["jointList"] if j.kind == "DmeJoint"]


def replace_geometry(src: Path, dst: Path, prims: list[dict[str, Any]]) -> None:
    """Each prim: v, n, uv (top-left origin), idx (n,3), j/w (joint-list numbers), cloth (0..1 per vertex), smd_mat."""
    root = read(src)[0]
    model = root["skeleton"]
    is_mesh = lambda e: e.kind == "DmeDag"  # noqa: E731
    dags = [_dag(f"custom_{k}", p) for k, p in enumerate(prims)]
    for key in ("children", "jointList"):
        model.attrs[key] = (33, [e for e in model[key] if not is_mesh(e)] + dags)
    write(root, dst)


def _dag(name: str, p: dict[str, Any]) -> Element:
    """See `replace_geometry` for what `p` holds."""
    f32, i32 = (lambda a: np.ascontiguousarray(a, "<f4")), (lambda a: np.ascontiguousarray(a, "<i4"))
    num = np.arange(len(p["v"]))
    fmt = ["position$0", "texcoord$0", "normal$0", "blendindices$0", "blendweights$0"]
    data = Element("DmeVertexData", "bind", jointCount=(INT, p["j"].shape[1]), flipVCoordinates=(BOOL, False))
    for key, t, a in (("position$0", 42, p["v"]), ("texcoord$0", 41, p["uv"]), ("normal$0", 42, p["n"])):
        data.attrs[key], data.attrs[key + "Indices"] = (t, f32(a)), (34, i32(num))
    data.attrs["blendindices$0"], data.attrs["blendweights$0"] = (34, i32(p["j"].reshape(-1))), (35, f32(p["w"].reshape(-1)))
    if p.get("cloth") is not None and p["cloth"].any():
        fmt.append("cloth_enable$0")
        data.attrs["cloth_enable$0"], data.attrs["cloth_enable$0Indices"] = (35, f32(p["cloth"])), (34, i32(num))
    for key, a in (p.get("maps") or {}).items():
        fmt.append(f"{key}$0")
        data.attrs[f"{key}$0"], data.attrs[f"{key}$0Indices"] = (35, f32(a)), (34, i32(num))
    data.attrs = {"vertexFormat": (37, fmt), **data.attrs}
    mesh = Element("DmeMesh", name, visible=(BOOL, True), bindState=(EL, None), currentState=(EL, data), baseStates=(33, [data]), deltaStates=(33, []),
                   faceSets=(33, [_faces(p["idx"], p["smd_mat"])]), deltaStateWeights=(41, np.zeros((0, 2), "<f4")), deltaStateWeightsLagged=(41, np.zeros((0, 2), "<f4")))
    tr = Element("DmeTransform", "", position=(10, (0.0, 0.0, 0.0)), orientation=(13, (0.0, 0.0, 0.0, 1.0)))
    return Element("DmeDag", name, transform=(EL, tr), shape=(EL, mesh), visible=(BOOL, True), children=(33, []))


def _faces(tri: np.ndarray, material: str) -> Element:
    faces = np.concatenate([np.asarray(tri, np.int64), np.full((len(tri), 1), -1)], axis=1)
    if np.shape(tri)[1] == 4:
        faces = faces[~((faces == -1) & (np.roll(faces, 1, axis=1) == -1))]
    return Element("DmeFaceSet", "faces", faces=(34, np.ascontiguousarray(faces.reshape(-1), "<i4")),
                   material=(EL, Element("DmeMaterial", "material", mtlName=(STR, material))))


class _Mesh:
    """The vertices of one DmeMesh. Each index entry points to a place of its own in every vertex list."""

    def __init__(self, mesh: Element) -> None:
        self.mesh, self.data = mesh, mesh["currentState"]
        self.count = len(self.data["position$0Indices"])

    def lists(self) -> list[str]:
        return [k for k in self.data.attrs if k + "Indices" in self.data.attrs]

    def copy(self, corners: np.ndarray, change: dict[str, np.ndarray]) -> np.ndarray:
        """New vertices like the given ones, with some of their values replaced; returns their numbers."""
        a, n = self.data.attrs, len(corners)
        places = len(a["position$0"][1])
        source = np.asarray(a["position$0Indices"][1])[corners]
        for key in ("blendindices$0", "blendweights$0"):
            if key in a:
                t, v = a[key]
                per = len(v) // places
                a[key] = (t, np.concatenate([v, np.asarray(v).reshape(places, per)[source].reshape(-1)]).astype(v.dtype))
        for key in self.lists():
            (t, v), (ti, i) = a[key], a[key + "Indices"]
            fresh = np.asarray(change[key], v.dtype) if key in change else np.asarray(v)[np.asarray(i)[corners]]
            a[key], a[key + "Indices"] = (t, np.concatenate([v, fresh])), (ti, np.concatenate([i, np.arange(n) + len(v)]).astype(i.dtype))
        self.count += n
        return np.arange(self.count - n, self.count)


def edit_geometry(src: Path, dst: Path, edits: list[dict[str, Any]], extra: list[dict[str, Any]]) -> bool:
    """Change a mesh file triangle by triangle. `edits`, one for each group of triangles that is left out, moved or gets another material:"""
    root = read(src)[0]
    model = root["skeleton"]
    seen: dict[str, int] = {}
    left = 0
    for dag in [e for e in model["children"] if e.kind == "DmeDag"]:
        mesh = _Mesh(dag["shape"])
        sets: list[Element] = []
        for fs in dag["shape"]["faceSets"]:
            path = fs["material"]["mtlName"]
            stem = path.rsplit("/", 1)[-1].lower().removesuffix(".vmat")
            k = seen[stem] = seen.get(stem, -1) + 1
            mine = [e for e in edits if e["key"] == f"{stem}|{k}"]
            quads = np.asarray(fs["faces"])
            if not mine:
                sets.append(fs)
                continue
            if len(quads) % 4 or (quads[3::4] != -1).any():
                raise ValueError(f"{path} has faces that are no triangles")
            tri = quads.reshape(-1, 4)[:, :3].astype(np.int64)
            rest = np.ones(len(tri), bool)
            for e in mine:
                if e["n"] != len(tri):
                    raise ValueError("the model has other triangles than the preview")
                f = np.asarray(e["faces"]) & rest
                rest &= ~f
                if e["gone"] or not f.any():
                    continue
                part = tri[f]
                change: dict[str, np.ndarray] = {}
                if e.get("uv") is not None:
                    corners, uv = part.reshape(-1), np.asarray(e["uv"])[f[np.asarray(e["faces"])]].reshape(-1, 2)
                    ids, first, back = np.unique(np.column_stack([corners, np.round(uv * 65536)]), axis=0, return_index=True, return_inverse=True)
                    corners, change["texcoord$0"], back = corners[first], uv[first], back.ravel()
                    if mesh.data["flipVCoordinates"]:
                        change["texcoord$0"] = change["texcoord$0"] * [1, -1] + [0, 1]
                elif e.get("move") is not None:
                    corners, back = np.unique(part, return_inverse=True)
                    back = back.ravel()
                if e.get("move") is not None:
                    m, off = e["move"]
                    at = lambda key: np.asarray(mesh.data[key])[np.asarray(mesh.data[key + "Indices"])[corners]].astype(float)  # noqa: E731,B023
                    change["position$0"] = at("position$0") @ m.T + off
                    unit = lambda v: v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)  # noqa: E731
                    change["normal$0"] = unit(at("normal$0") @ np.linalg.inv(m))
                    if "tangent$0" in mesh.data.attrs:
                        t = at("tangent$0")
                        t[:, :3] = unit(t[:, :3] @ m.T)
                        change["tangent$0"] = t
                if change:
                    part = mesh.copy(corners, change)[back].reshape(-1, 3)
                sets.append(_faces(part, e.get("material") or path))
            if rest.any():
                sets.append(_faces(tri[rest], path))
        dag["shape"].attrs["faceSets"] = (33, sets)
        if sets:
            left += len(sets)
        else:
            for key in ("children", "jointList"):
                model.attrs[key] = (33, [e for e in model[key] if e is not dag])
    unknown = [e["key"] for e in edits if int(e["key"].split("|")[1]) > seen.get(e["key"].split("|")[0], -1)]
    if unknown:
        raise ValueError(f"the model has no {unknown[0]}")
    dags = [_dag(f"added_{k}", p) for k, p in enumerate(extra)]
    for key in ("children", "jointList"):
        model.attrs[key] = (33, [*model[key], *dags])
    write(root, dst)
    return bool(left or dags)
