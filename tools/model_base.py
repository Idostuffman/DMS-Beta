"""What all steps of putting a model on a hero use: the limits, the names of parts and materials, the nearest points."""

from __future__ import annotations

import re
from typing import Any

import numpy as np

from app.universal_glb import AssetPrimitive, LoadedAsset


MAX_VERTS = 200_000
LIGHT = 190_000
HARD_VERTS = 524_288


class _Damaged(ValueError):
    """Why a file is no use, in words the user can read."""


def _err(msg: str) -> Exception:
    from modkit import ModError
    return ModError(msg)


def too_large(total: int, body: str = "", whole: bool = True) -> Exception:
    """`body`: what the models that count along were put on. `whole`: some of it keeps every point."""
    way = "take one of the models off" if body else "hide a piece of the model"
    return _err((f"{body} and the models on it have {total:,} points together." if body else f"This model has {total:,} points.") + f" The game takes {HARD_VERTS:,} at most. "
                + (f'Turn on "Make heavy models lighter", or {way}.' if whole else f"{way[0].upper()}{way[1:]}."))


def shown(source: LoadedAsset, e: dict[str, Any]) -> list[AssetPrimitive]:
    """The primitives of an import that are not turned off."""
    return [p for p in source.primitives if p.mesh_name not in (e.get("skip") or [])]


def points(prims: list[AssetPrimitive]) -> int:
    return sum(len(p.v_rest) for p in prims)


def measured(prims: list[Any]) -> tuple[np.ndarray, np.ndarray]:
    """The lowest and the highest corner, with points of the file no piece uses, so that a size stays when a piece is turned off."""
    ends = [getattr(p, "reach", None) or (p.v_rest.min(0), p.v_rest.max(0)) for p in prims]
    return np.min([a for a, _b in ends], 0).astype(float), np.max([b for _a, b in ends], 0).astype(float)


def _thin(v: np.ndarray, *rest: np.ndarray, n: int = 6000) -> tuple[np.ndarray, ...]:
    pick = np.random.default_rng(1).choice(len(v), n, replace=False) if len(v) > n else slice(None)
    return tuple(x[pick] for x in (v, *rest))


def _nearest(v: np.ndarray, hv: np.ndarray, hj: np.ndarray, hw: np.ndarray, n_bones: int) -> tuple[np.ndarray, np.ndarray]:
    """Blend of the weights of the 4 nearest original vertices, by inverse distance."""
    J, W = np.zeros((len(v), 4), int), np.zeros((len(v), 4))
    k, m = min(4, len(hv)), min(4, n_bones)
    sq = (hv ** 2).sum(1)
    for s in range(0, len(v), 2048):
        q = v[s:s + 2048]
        d = (q ** 2).sum(1)[:, None] + sq - 2 * q @ hv.T
        near = np.argpartition(d, k - 1, axis=1)[:, :k]
        dist = np.sqrt(np.maximum(np.take_along_axis(d, near, 1), 1e-4))
        inv = 1 / dist
        inv /= inv.sum(1, keepdims=True)
        acc = np.zeros((len(q), n_bones))
        rows = np.repeat(np.arange(len(q)), k * hj.shape[1])
        np.add.at(acc, (rows, hj[near].reshape(-1)), (hw[near] * inv[..., None]).reshape(-1))
        top = np.argsort(-acc, axis=1)[:, :4]
        J[s:s + 2048, :m], W[s:s + 2048, :m] = top, np.take_along_axis(acc, top, 1)
    return J, W / np.maximum(W.sum(1, keepdims=True), 1e-9)


def is_cloth(name: str) -> bool:
    return name[1:].startswith("cloth_") and name[0] in "$_"


def base_part(name: str) -> str:
    return re.sub(r"_?lod_?\d+$", "", name, flags=re.I)


def part_of(mesh_name: str, parts: list[str]) -> bool:
    """The GLB calls a mesh `<model>.<part>`."""
    return base_part(mesh_name.split(".")[-1]) in parts


def parts(hero: LoadedAsset) -> list[str]:
    seen: dict[str, None] = {}
    for p in hero.primitives:
        seen.setdefault(base_part(p.mesh_name.split(".")[-1]))
    return list(seen)


def material_slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower().removesuffix(".vmat").split("/")[-1]).strip("_") or "material"
