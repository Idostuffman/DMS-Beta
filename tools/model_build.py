"""Compiles a fitted model with its materials, in place of parts of the hero or beside them."""

from __future__ import annotations

import os
import re
import shutil
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np
from PIL import Image

import dmx_mesh
from app.universal_glb import LoadedAsset
from model_base import HARD_VERTS, _err, base_part, is_cloth, material_slug, part_of, too_large
from model_fit import _own_name, fit, hero_asset, in_points
from model_read import load_source

if TYPE_CHECKING:
    from modkit import Compiler, Game


def to_joints(hero: LoadedAsset, d: dict[str, Any], joints: list[str], sway: bool) -> None:
    """Weights by hero bone -> weights by the mesh file's joint list. Weight on cloth bones becomes `cloth_enable`,"""
    at = {n: i for i, n in enumerate(joints)}
    bones = hero.skeleton.bones
    to = np.zeros(len(bones), int)
    cloth = np.array([is_cloth(b.name) for b in bones])
    for i in range(len(bones)):
        k = i
        while k >= 0 and bones[k].name not in at:
            k = bones[k].parent
        to[i] = at[bones[k].name] if k >= 0 else at.get("pelvis", 0)
    on = (d["w"] * cloth[d["j"]]).sum(1)
    w = np.where(cloth[d["j"]], 0.0, d["w"])
    if d["w"].shape[1] > 8:
        raise _err("The imported model uses more than 8 bones per vertex. In Blender: Weights > Limit Total.")
    s = w.sum(1, keepdims=True)
    lone = s[:, 0] < 1e-4
    d["j"] = to[d["j"]]
    d["w"] = np.where(s > 1e-4, w / np.maximum(s, 1e-9), 0.0)
    d["w"][lone, 0] = 1.0
    d["j"][lone, 0] = at.get("pelvis", 0)
    d["cloth"] = d["sways"] if "sways" in d else np.clip(on, 0, 1) if sway else None


def _block(text: str, cls: str) -> tuple[int, int]:
    """Start and end of the top-level `{ _class = "cls" ... }` node."""
    m = re.search(rf'\n\t\t\t\{{\s*_class = "{cls}"', text)
    if not m:
        return -1, -1
    i, depth, quoted = m.start() + 1, 0, False
    for k in range(i, len(text)):
        c = text[k]
        if c == '"':
            quoted = not quoted
        elif not quoted and c == "{":
            depth += 1
        elif not quoted and c == "}":
            depth -= 1
            if depth == 0:
                return i, k + 1
    raise _err("The original model's description could not be read.")


def mesh_files(vmdl: str) -> list[tuple[str, str, str]]:
    """(name, source file, whole node text) of every RenderMeshFile."""
    a, b = _block(vmdl, "RenderMeshList")
    out = []
    for m in re.finditer(r'\n\t\t\t\t\t\{\n.*?\n\t\t\t\t\t\},?', vmdl[a:b], re.S):
        name, file = re.search(r'\bname = "([^"]*)"', m[0]), re.search(r'filename = "([^"]*)"', m[0])
        if name and file:
            out.append((name[1], file[1], m[0].strip().rstrip(",")))
    return out


def edit_vmdl(text: str, replace: list[str], hide: list[str], mesh: str | None, own: dict[str, str] | None = None, per_point: int = 4) -> str:
    """`own`: mesh parts that come from a changed source file. Like an import, it is shown at every distance."""
    files, own = mesh_files(text), own or {}
    gone = {*replace, *hide}
    known = {base_part(n) for n, _f, _t in files}
    if gone - known:
        raise _err(f"This model has no part called {', '.join(sorted(gone - known))}. Its parts are: {', '.join(sorted(known))}.")
    nodes = [t.replace(f'"{f}"', f'"{own[n]}"') if n in own else t for n, f, t in files if base_part(n) not in gone and (n in own or base_part(n) not in own)]
    first = replace[0] if replace else ""
    if mesh:
        more = ' children = [ { _class = "RenderMeshMarkup" blend_weights_per_vertex = "8" }, ]' if per_point > 4 else ""
        nodes.append(f'{{ _class = "RenderMeshFile" name = "{first}" filename = "{mesh}" import_scale = 1.0{more} }}')
    if not nodes:
        raise _err("That would leave the model with nothing to show. Keep at least one part, or import a model.")
    a, b = _block(text, "RenderMeshList")
    text = text[:a] + '{ _class = "RenderMeshList" children = [ ' + ",\n".join(nodes) + " ] }" + text[b:]

    def name_ok(n: str) -> str | None:
        base = base_part(n)
        return first if mesh and base == first else None if base in gone else base if base in own else n

    a, b = _block(text, "BodyGroupList")
    if a >= 0:
        def group(m: re.Match) -> str:
            names = list(dict.fromkeys(x for n in re.findall(r'"([^"]*)"', m[1]) if (x := name_ok(n))))
            return "meshes = [ " + " ".join(f'"{n}",' for n in names) + " ]"
        text = text[:a] + re.sub(r"meshes =\s*\[([^\]]*)\]", group, text[a:b]) + text[b:]
    a, b = _block(text, "LODGroupList")
    if a >= 0:
        def refs(m: re.Match) -> str:
            names = list(dict.fromkeys(x for n in re.findall(r'mesh_name = "([^"]*)"', m[1]) if (x := name_ok(n))))
            return "mesh_references = [ " + " ".join(f'{{ mesh_name = "{n}" }},' for n in names) + " ]"
        text = text[:a] + re.sub(r"mesh_references =\s*\[([^\]]*)\]", refs, text[a:b]) + text[b:]
    return text


SPECIAL = ("F_ALPHA_TEST", "F_TRANSLUCENT", "F_ADDITIVE_BLEND", "F_JITTER_VERTICES", "F_GLASS", "F_UNLIT")


def games_own(game: "Game", d: dict[str, Any]) -> str:
    """The game's own material for a piece of another hero, such as smoke, glass or hair, which a new material can't imitate; "" when there"""
    import modkit
    name, cut = d.get("vmat") or ("", 0.5)
    if not name or name + "_c" not in game.files or not d["texture"] or min(d["color"][:3]) < 0.99:
        return ""
    vals = modkit.material_source(game, name + "_c")[1]
    pic = modkit.colour_picture(game, name + "_c") if any(vals.get(k) == "1" for k in SPECIAL) else None
    if not pic:
        return ""
    w, h, raw = d["texture"]
    now = np.frombuffer(raw, np.uint8).reshape(h, w, 4).astype(np.float32)
    was = np.asarray(modkit.open_picture(pic).convert("RGBA").resize((w, h), Image.Resampling.BILINEAR), np.float32)
    gap = np.abs(now[..., :3] - was[..., :3]).mean()
    holes = np.abs(now[..., 3] - np.clip(was[..., 3] * (0.5 / max(0.01, cut)), 0, 255)).mean() if d["alpha"] == "MASK" else 0.0
    return name if gap < 3 and holes < 6 else ""


def _look_from(game: "Game", hero: LoadedAsset, model: str, replace: list[str]) -> str:
    """The solid material that covers most of the replaced parts: new materials copy its shading."""
    own = {Path(m).stem.split(".")[0]: m for m in game.materials(model)}
    area: dict[str, int] = {}
    for p in hero.primitives:
        m = own.get(material_slug(p.material_name))
        if m:
            area[m] = area.get(m, 0) + len(p.indices) * (100 if part_of(p.mesh_name, replace) else 1)
    import modkit
    ranked = sorted(area, key=area.get, reverse=True) or list(own.values())
    if not ranked:
        raise _err("This model has no material to copy the look from, so it can't take a custom model yet.")
    for m in ranked:
        vals = modkit.material_source(game, m)[1]
        if not any(vals.get(k) == "1" for k in ("F_ALPHA_TEST", "F_TRANSLUCENT", "F_GLASS", "F_UNLIT", "F_ADDITIVE_BLEND")) and not re.search(r"smoke|invis|eye|teeth|_fx", m):
            return m
    return ranked[0]


def _custom_material(game: "Game", cc: "Compiler", template: str, rel: str, d: dict[str, Any]) -> None:
    """A new material in the hero's own style (same shader and lighting), with the import's picture."""
    import modkit
    _src, vals = modkit.material_source(game, template)
    if vals.get("shader", "").startswith("environment"):
        vals = {"shader": "pbr.vfx"}
    for k in [k for k in vals if k[0] == "{" and k != "{SystemAttributes}"]:
        vals.pop(k)
    colour = "TextureColor1" if "TextureColor1" in vals else (modkit.color_slots(vals) or ["TextureColor1"])[0]
    for k in list(modkit.texture_slots(vals)):
        vals.pop(k)
    for k in ("g_vColorTint1", "g_vAlbedoContrastSaturationBrightness1", "g_flOpacityScale1", "F_ALPHA_TEST", "F_TRANSLUCENT", "F_GLASS", "F_UNLIT", "F_ADDITIVE_BLEND",
              "F_ADVANCED_TRANSLUCENCY", "F_JITTER_VERTICES", "F_DETAIL", "F_VERTEX_COLOR", "F_SELF_ILLUM", "F_ENABLE_TEXTURE_TRANSFORMS", "F_MORPH_SUPPORTED"):
        vals.pop(k, None)
    vals["g_flAltTextureAmount1"] = "0.0"
    png = rel[:-5] + "_color.png"
    dst = cc.content / png
    dst.parent.mkdir(parents=True, exist_ok=True)
    tint = np.clip(np.array(d["color"][:3], float), 0, 1) ** (1 / 2.2)
    if d["texture"]:
        w, h, raw = d["texture"]
        im = Image.frombytes("RGBA", (w, h), raw)
        if d["alpha"] == "MASK":
            vals["F_ALPHA_TEST"] = "1"
            vals["TextureTranslucency1"] = rel[:-5] + "_alpha.png"
            modkit.game_sized(im.getchannel("A"), 2048).convert("RGB").save(cc.content / vals["TextureTranslucency1"])
        im = im.convert("RGB")
        if (tint < 0.999).any():
            im = Image.fromarray((np.asarray(im) * tint).astype(np.uint8))
    else:
        im = Image.new("RGB", (64, 64), tuple(int(255 * c + 0.5) for c in tint))
    if d["both_sides"]:
        vals["F_RENDER_BACKFACES"] = "1"
    modkit.game_sized(im, 2048).save(dst)
    vals[colour] = png
    vals["TextureNormal1"], vals["TextureMetalness1"] = "[0.501961 0.501961 1.0 0.0]", "[0.0 0.0 0.0 0.0]"
    vals["TextureRoughness1"], vals["TextureAmbientOcclusion1"] = "[0.8 0.8 0.8 0.0]", "[1.0 1.0 1.0 0.0]"
    look = d.get("surface") or {}
    for key, slot in (("normal", "TextureNormal1"), ("metal", "TextureMetalness1"), ("rough", "TextureRoughness1"), ("ao", "TextureAmbientOcclusion1")):
        if isinstance(x := look.get(key), np.ndarray):
            vals[slot] = f"{rel[:-5]}_{key}.png"
            modkit.game_sized(Image.fromarray(x).convert("RGB"), 2048).save(cc.content / vals[slot])
        elif x is not None:
            vals[slot] = "[{0:.4f} {0:.4f} {0:.4f} 0.0]".format(min(1.0, max(0.0, x)))
    vals["TextureSelfIllumMask1"], vals["TextureTintMask1"] = "[0.0 0.0 0.0 0.0]", "[0.0 0.0 0.0 0.0]"
    if glow := look.get("glow"):
        vals.update({"F_SELF_ILLUM": "1", "g_flSelfIllumAlbedoFactor1": "1.0", "g_vSelfIllumTint1": "[1.0 1.0 1.0 0.0]",
                     "g_flSelfIllumScale1": f"{min(6.0, max(0.5, 2.0 * glow[1])):.2f}", "TextureSelfIllumMask1": rel[:-5] + "_glow.png"})
        modkit.game_sized(Image.fromarray(glow[0].max(axis=2)).convert("RGB"), 2048).save(cc.content / vals["TextureSelfIllumMask1"])
    if fb := d.get("flipbook"):
        import anim_tex
        anim_tex.apply_vmat_flipbook(vals, *fb)
    modkit.write_vmat(cc.content / rel, vals)


def build(game: "Game", e: dict[str, Any], cc: "Compiler") -> dict[str, bytes]:
    import modkit
    rel = e["path"][:-2]
    hero = hero_asset(game, e["path"])
    src = game.decompile(e["path"])
    text = (src / rel).read_text(encoding="utf-8")
    replace, hide = list(e.get("replace") or []), list(e.get("hide") or [])
    targets, mesh = [rel], None
    folder = f"{Path(rel).parent.as_posix()}/dms_{Path(rel).stem}"
    parts_of: dict[str, str] = {}
    guests: list[dict[str, Any]] = []
    swings: list[Any] = []
    source, kind, prims = None, "", []
    if e.get("file"):
        if not replace:
            raise _err("Choose which part of the original the new model replaces.")
        source = load_source(modkit.source_path(e["file"]), game.blender)
        kind, prims = fit(source, hero, e, replace)
    if e.get("parts"):
        import part_edit
        meshes = {n: f for n, f, _t in mesh_files(text)}
        lost = set(hide) | (set(replace) if e.get("file") else set())
        parts_of, empty, more, guests, prims, swings = part_edit.build(game, cc, hero, e, src, meshes, folder, lost, source, prims)
        hide += sorted(empty)
        targets += more
    if e.get("file"):
        base = next((f for n, f, _t in mesh_files(text) if n == replace[0]), None)
        if base is None or not (src / base).exists():
            raise _err(f"This model has no part called {replace[0]}.")
        joints = dmx_mesh.joint_names(src / base)
        own = {k: m for m in game.materials(e["path"]) if (k := Path(m).stem.split(".")[0]) not in in_points(hero)}
        made: dict[str, str] = {}
        template = ""
        for d in prims:
            name = _own_name(d["material"], own, kind)
            if "smd_mat" not in d and name not in made:
                if name in own and not e.get("own_materials"):
                    made[name] = own[name][:-2]
                elif not e.get("own_materials") and (there := games_own(game, d)):
                    made[name] = there
                else:
                    made[name] = f"{folder}/{name}.vmat"
                    template = template or _look_from(game, hero, e["path"], replace)
                    _custom_material(game, cc, template, made[name], d)
                    targets.append(made[name])
            d.setdefault("smd_mat", made.get(name))
            to_joints(hero, d, joints, bool(e.get("cloth", kind == "native")))
        for d in guests:
            to_joints(hero, d, joints, False)
        prims += guests
        if (total := sum(len(d["v"]) for d in prims)) > HARD_VERTS:
            raise too_large(total, "Your model" if guests else "", bool(e.get("all_points")) or any((p.get("model") or {}).get("all_points") for p in e.get("parts") or []))
        mesh = f"{folder}/{Path(rel).stem}_custom.dmx"
        dmx_mesh.replace_geometry(src / base, cc.content / mesh, prims)
    if swings:
        import cloth_build
        text = cloth_build.add_swings(text, swings, hero, src, cc.content, f"{folder}/{Path(rel).stem}")
    per_point = max((int((d["w"] > 1e-3).sum(1).max(initial=0)) for d in prims), default=4) if mesh else 4
    text = edit_vmdl(text, replace if e.get("file") else [], hide, mesh, parts_of, per_point)
    for p in src.rglob("*"):
        if p.suffix in (".dmx", ".vnmskel"):
            dst = cc.content / p.relative_to(src)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil_link(p, dst)
    (cc.content / rel).parent.mkdir(parents=True, exist_ok=True)
    (cc.content / rel).write_text(text, encoding="utf-8")
    made_files = cc.run(targets)
    return {k: v for k, v in made_files.items() if not k.endswith((".vnmskel_c", ".vnmclip_c", ".vnmgraph_c"))}


def shutil_link(src: Path, dst: Path) -> None:
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)
