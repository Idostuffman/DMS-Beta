"""One builder per edit type (`BUILDERS`), and `build`, which makes a whole mod."""

from __future__ import annotations

import hashlib
import importlib
import json
import os
import pickle
import re
import shutil
import struct
import wave
from pathlib import Path
from typing import Any, Callable
import numpy as np
from PIL import Image
import anim_tex
import build_mod
import compile_words
from tools import cache_care, setup_check
from tools import extract_tf2_taunts
import icon_template
import sound_catalog
from tools import taunt_studio_pipeline as pipe
from typing import TYPE_CHECKING
from kit_anims import _mod_source, add_travel, clip_info, clip_motion, fit_events, new_motion
from kit_base import CACHE, LOOK, MARKER, ModError, ROOT, STEP, disk_full, in_words, save_bytes
from kit_compile import Compiler, _CODE, compile_picture
from kit_game import Game, parse_skeleton
from kit_materials import color_slots, colour_texture, material_source, texture_slots, true_flat_values, with_mods, write_vmat
from kit_pictures import game_sized, open_picture, recolor, resize
from kit_projects import describe, file_name, merged, side_files, source_path
from kit_sounds import _compile_script, check_sound, event_row, keep_footsteps, own_files, script_text, sound_options, sound_seconds, write_wav
from kit_vpk import read_vpk

if TYPE_CHECKING:
    from kit_base import Log


def _build_material(game: Game, e: dict[str, Any], cc: Compiler) -> dict[str, bytes]:
    rel, game = e["path"][:-2], with_mods(game, e["path"], e.get("mods") or [])
    src, vals = material_source(game, e["path"])
    swaps, main = e.get("textures") or {}, color_slots(vals) or ["TextureColor1"]
    tex = colour_texture(game, e["path"])
    main_swap = swaps.get(main[0])
    is_anim = bool(main_swap and anim_tex.is_animated(source_path(main_swap)))
    if tex and not is_anim and not e.get("settings") and set(swaps) <= {main[0]}:
        old = open_picture(game.texture_png(tex))
        im = old
        if swaps:
            im = game_sized(open_picture(source_path(swaps[main[0]])))
            if im.getextrema()[3][0] == 255:
                im.putalpha(old.getchannel("A").resize(im.size))
        im = Image.fromarray(recolor(np.asarray(im), e.get("color") or {}))
        info = game.texture_info(tex)
        return compile_picture(cc, tex[:-2], im if min(im.size) >= 4 else resize(im, (4, 4)), info)
    true_flat_values(game, e["path"], vals)
    if game.material_textures(e["path"]).get("g_tJitterMask", "materials/default/")[:18] != "materials/default/":
        cc.log(f"Note: {Path(rel).stem} wobbles in the game; with these changes the whole surface wobbles instead of parts of it.")
    if not color_slots(vals) and vals.get("TextureColor1", "").startswith("[") and e.get("color"):
        flat = (np.array([float(x) for x in vals["TextureColor1"].strip("[] ").split()[:3]]) * 255 + 0.5).clip(0, 255).astype(np.uint8)
        vals["TextureColor1"] = "[" + " ".join(f"{x / 255:.6f}" for x in recolor(flat.reshape(1, 1, 3), e["color"]).ravel()) + " 0.0]"
    stage_material(cc, src, vals, rel, e)
    return cc.run([rel])


def stage_material(cc: Compiler, src: Path, vals: dict[str, str], rel: str, e: dict[str, Any]) -> None:
    vals = {**vals, **{k: str(v) for k, v in (e.get("settings") or {}).items()}}
    slots, colour = texture_slots(vals), color_slots(vals)
    swaps = e.get("textures") or {}
    for key, png in slots.items():
        dst = cc.content / png
        dst.parent.mkdir(parents=True, exist_ok=True)
        custom = swaps.get(key)
        if custom or (key in colour and e.get("color")):
            src_file = source_path(custom) if custom else src / png
            if key in colour and custom and anim_tex.is_animated(src_file):
                frames, fps = anim_tex.load_frames(src_file, max_frames=32, max_side=1024)
                if e.get("color"):
                    frames = [Image.fromarray(recolor(np.asarray(fr), e["color"])) for fr in frames]
                atlas, cols, rows, eff_fps = anim_tex.pack_flipbook(frames, fps, max_atlas=2048)
                vals[key] = f"{Path(rel).parent.as_posix()}/{Path(rel).stem}_{key.lower()}.png"
                dst = cc.content / vals[key]
                dst.parent.mkdir(parents=True, exist_ok=True)
                atlas.save(dst)
                anim_tex.apply_vmat_flipbook(vals, cols, rows, eff_fps)
                continue
            im = open_picture(src_file)
            if key in colour:
                im = Image.fromarray(recolor(np.asarray(im), e.get("color") or {}))
            vals[key] = f"{Path(rel).parent.as_posix()}/{Path(rel).stem}_{key.lower()}.png"
            dst = cc.content / vals[key]
            dst.parent.mkdir(parents=True, exist_ok=True)
            game_sized(im).save(dst)
        elif (src / png).exists():
            shutil.copy2(src / png, dst)
    for key, custom in swaps.items():
        if key not in slots:
            vals[key] = f"{Path(rel).parent.as_posix()}/{Path(rel).stem}_{key.lower()}.png"
            (cc.content / vals[key]).parent.mkdir(parents=True, exist_ok=True)
            game_sized(open_picture(source_path(custom))).save(cc.content / vals[key])
    write_vmat(cc.content / rel, vals)


def fit_picture(im: Image.Image, w: int, h: int) -> Image.Image:
    """Fill w x h without stretching, cropping what sticks out."""
    k = max(w / im.width, h / im.height)
    size = (max(w, round(im.width * k)), max(h, round(im.height * k)))
    if im.size != size:
        sharp = resize(im, size)
        if im.mode == "RGBA":
            seen = im.convert("RGBa").resize(size, Image.Resampling.LANCZOS).convert("RGBA")
            sharp.paste(seen, (0, 0), seen.getchannel("A").point(lambda v: 255 if v else 0))
        im = sharp
    x, y = (im.width - w) // 2, (im.height - h) // 2
    return im.crop((x, y, x + w, y + h))


def own_picture(file: str | Path, rel: str, w: int, h: int) -> Image.Image:
    """The user's picture in the size the game wants; of a template only what was painted in the field for the game file `rel`."""
    return fit_picture(icon_template.cut(open_picture(source_path(file)), icon_template.kind_of(rel)), w, h)


def _build_image(game: Game, e: dict[str, Any], cc: Compiler) -> dict[str, bytes]:
    import drawing
    if drawing.is_drawing(e["path"]):
        return drawing.build(game, e, cc)
    rel = e["path"][:-2]
    info = game.texture_info(e["path"])
    im = own_picture(e["file"], e["path"], info["w"], info["h"]) if e.get("file") else open_picture(game.texture_png(e["path"]))
    im = Image.fromarray(recolor(np.asarray(im), e.get("color") or {}))
    return compile_picture(cc, rel, im, info)


def _build_sound(game: Game, e: dict[str, Any], cc: Compiler) -> dict[str, bytes]:
    if e.get("mute"):
        rel = e["path"][: -len(".vsnd_c")] + ".wav"
        dst = cc.content / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(dst), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(44100)
            w.writeframes(bytes(8820))
        if e["path"] in game.files and game.sound_loops(e["path"]):
            write_wav(dst, dst, True)
        return cc.run([rel])
    src = source_path(e["file"])
    ext = src.suffix.lower()
    check_sound(src)
    rel = e["path"][: -len(".vsnd_c")] + ext
    dst = cc.content / rel
    dst.parent.mkdir(parents=True, exist_ok=True)
    if e.get("loop") and ext != ".wav":
        raise ModError(f"{src.name}: a looping sound has to be a WAV file, because MP3 leaves a gap.")
    if ext == ".wav":
        write_wav(src, dst, bool(e.get("loop")), **sound_options(e))
    elif sound_options(e) != sound_options({}):
        raise ModError(f"{src.name}: volume, start and end only work with a WAV file. Add the sound again on the Sounds page.")
    else:
        shutil.copy2(src, dst)
    return cc.run([rel])


def touched(game: Game, e: dict[str, Any], edits: list[dict[str, Any]]) -> set[str]:
    """The game files an edit changes, as far as that is known before building."""
    if e["type"] == "vpk":
        return set(read_vpk(source_path(e["file"])))
    if e["type"] == "soundevent":
        row = event_row(game, e)
        return set(row.files) if own_files(game, e, edits) else {row.script}
    if e["type"] in ("hud", "world"):
        return importlib.import_module(e["type"]).touched(game, e)
    out = {e["path"]}
    if e["type"] == "material" and (tex := colour_texture(game, e["path"])):
        out.add(tex)
    return out


def build_sound_events(game: Game, edits: list[dict[str, Any]], files: dict[str, bytes], log: Log) -> dict[str, tuple[bytes, str]]:
    """Files for all `soundevent` edits. Edits of one script are compiled together, on top of what the mod already does to it."""
    out: dict[str, tuple[bytes, str]] = {}
    scripts: dict[str, list[dict[str, Any]]] = {}
    merged = {r: script_text(game, r, files[r]) for r in {event_row(game, x).script for x in edits if x["type"] == "soundevent"} if r in files}

    def as_in_game(row: sound_catalog.Row) -> bool:
        """Whether the rest of the mod leaves the event's files alone."""
        text = merged.get(row.script)
        at = sound_catalog.events(text).get(row.event) if text else None
        return not text or bool(at) and {f + "_c" for f in sound_catalog.slots(text[slice(*at)]).get(row.slot, [])} == set(row.files)

    for e in (x for x in edits if x["type"] == "soundevent"):
        row, cat = event_row(game, e), game.sounds()
        if row.locked:
            log(f"Note: {describe(e)} is left out. {sound_catalog.FOOTSTEP_TEXT}")
        elif own_files(game, e, edits) and as_in_game(row):
            for i, f in enumerate(row.files):
                one = {"mute": True} if e.get("mute") else e["sounds"][i % len(e["sounds"])]
                for rel, data in build_edit(game, {**one, "type": "sound", "path": f, "label": e.get("label", "")}, log).items():
                    out[rel] = data, describe(e)
        else:
            scripts.setdefault(row.script, []).append(e)
    for rel, group in scripts.items():
        old = text = merged.get(rel) or script_text(game, rel)
        for e in group:
            row = event_row(game, e)
            names, seconds = [], 0.0
            for s in [] if e.get("mute") else e["sounds"]:
                key = hashlib.sha1(source_path(s["file"]).read_bytes() + json.dumps([sound_options(s), bool(s.get("loop"))]).encode()).hexdigest()[:12]
                path = f"sounds/dms/{key}.vsnd_c"
                if path not in out:
                    for r, data in build_edit(game, {**s, "type": "sound", "path": path, "label": e.get("label", "")}, log).items():
                        out[r] = data, describe(e)
                names.append(path[:-2])
                seconds = max(seconds, sound_seconds(s))
            if e.get("keep"):
                names = [f[:-2] for f in row.files] + names
            try:
                text = sound_catalog.set_slot(text, row.event, row.slot, names or ["sounds/common/null.vsnd"], seconds if seconds > row.seconds else 0)
            except KeyError:
                raise ModError(f"{describe(e)}\nAnother part of this mod replaces {rel} with a version that has no {row.event}.") from None
        if not sound_catalog.same_steps(old, text, game.sounds().locked_events):
            raise ModError(sound_catalog.FOOTSTEP_TEXT)
        out[rel] = _compile_script(game, rel, text, log), describe(group[-1])
    return out


def _build_animation(game: Game, e: dict[str, Any], cc: Compiler) -> dict[str, bytes]:
    if e.get("clip"):
        return {e["path"]: source_path(e["clip"]).read_bytes()}
    rel = e["path"][:-2]
    info = clip_info(game, e["path"])
    if not info["skeleton"]:
        raise ModError(f"{rel} has no skeleton, so it can't be replaced.")
    if info["additive"]:
        raise ModError(f"{Path(rel).name} is an additive clip: the game adds it on top of another animation, so a full animation can't replace it. Pick another clip.")
    doc = (game.decompile(e["path"]) / rel).read_text(encoding="utf-8")
    skel_rel = info["skeleton"]
    bones = game.skeleton(skel_rel + "_c")
    fps, frames = new_motion(game, e)
    frames = add_travel(game, e["path"], bones, frames, _mod_source(e))
    doc, dropped = fit_events(doc, clip_motion(game, e["path"])[2].shape[0], len(frames))
    if dropped:
        cc.log(f"Note: {dropped} sound cue(s) built into {Path(rel).stem} (steps, whooshes) are left out; the compiler can't write them.")
    name = Path(rel).stem
    dmx = f"{Path(rel).parent.as_posix()}/{name}_dms.dmx"
    (cc.content / dmx).parent.mkdir(parents=True, exist_ok=True)
    extract_tf2_taunts.write_direct_dmx(bones, frames, cc.content / dmx, name, fps=fps)
    doc = re.sub(r'm_sourceFilename = "[^"]*"', f'm_sourceFilename = "{dmx}"', doc)
    (cc.content / rel).write_text(doc, encoding="utf-8")

    src = game.decompile(skel_rel + "_c")
    for p in src.rglob("*"):
        if p.is_file() and p.name != ".done":
            dst = cc.content / p.relative_to(src)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, dst)
    cc.run([skel_rel, rel])
    check = [b["name"] for b in parse_skeleton(game, cc.out / (skel_rel + "_c"))]
    if check != [b["name"] for b in bones]:
        raise ModError(f"{Path(skel_rel).name} could not be rebuilt exactly, so animations for this model can't be replaced safely.")
    return {e["path"]: (cc.out / e["path"]).read_bytes()}


def _build_model(game: Game, e: dict[str, Any], cc: Compiler) -> dict[str, bytes]:
    import model_swap
    return model_swap.build(game, e, cc)


def _build_file(_game: Game, e: dict[str, Any], _cc: Any) -> dict[str, bytes]:
    return {e["path"]: source_path(e["file"]).read_bytes()}


def _build_vpk(_game: Game, e: dict[str, Any], _cc: Any) -> dict[str, bytes]:
    moves = e.get("moves") or {}
    return {moves.get(k, k): v for k, v in read_vpk(source_path(e["file"])).items() if k != MARKER}


BUILDERS = {"material": _build_material, "image": _build_image, "model": _build_model, "animation": _build_animation, "sound": _build_sound,
            "file": _build_file, "vpk": _build_vpk}


def _build_effect(game: Game, e: dict[str, Any], cc: Compiler) -> dict[str, bytes]:
    import effects
    return effects.build(game, e, cc)


BUILDERS["effect"] = _build_effect


def _build_hud(game: Game, e: dict[str, Any], cc: Compiler) -> dict[str, bytes]:
    import hud
    return hud.build(game, e, cc)


def _build_world(game: Game, e: dict[str, Any], cc: Compiler) -> dict[str, bytes]:
    import world
    return world.build(game, e, cc)


def _build_text(game: Game, e: dict[str, Any], _cc: Any) -> dict[str, bytes]:
    import game_text
    return game_text.build(game, e)


BUILDERS.update(hud=_build_hud, world=_build_world, text=_build_text)


def _key(game: Game, e: dict[str, Any]) -> str:
    h = hashlib.sha1((_CODE + game.stamp + json.dumps({k: v for k, v in e.items() if k not in ("id", "on", "label", "scene", "from")}, sort_keys=True)).encode())
    for f in _sources(e):
        if f and (p := Path(f) if Path(f).is_absolute() else ROOT / f).exists():
            for part in [p, *side_files(p)]:
                h.update(part.read_bytes())
    return h.hexdigest()[:20]


def _sources(e: dict[str, Any]) -> list[str]:
    """Imported files an edit is made from."""
    t = e.get("taunt") or {}
    import part_edit
    return [
        e.get("file"),
        e.get("clip"),
        e.get("css_file"),
        *(e.get("font_files") or {}).values(),
        (e.get("bar") or {}).get("file"),
        *part_edit.files(e),
        *(e.get("textures") or {}).values(),
        *(s.get("file") for s in e.get("sounds") or []),
        t.get("import_anim_path"),
        *(_sources(src) if (src := (t.get("base") or {}).get("src")) else []),
    ]


def lacking(game: Game, project: dict[str, Any]) -> list[tuple[dict[str, Any], str]]:
    """(change, program) for those that need Blender or Team Fortress 2 when it is not there. What was built before needs neither."""
    paths = pipe.load_manifest().get("paths") or {}
    blender = bool(game.blender) and Path(game.blender).exists()
    tf2 = (Path(paths.get("tf2_dir") or "?") / "tf2_misc_dir.vpk").exists()
    out = []
    for e in project["edits"]:
        if not e.get("on", True) or e["type"] not in ("model", "animation"):
            continue
        need = "Blender" if not blender and any(f and Path(f).suffix.lower() in (".blend", ".fbx", ".obj", ".stl", ".ply") for f in _sources(e)) else \
            "Team Fortress 2" if not tf2 and (e.get("taunt") or {}).get("source_type") == "tf2_mdl" and not e.get("scene") else ""
        if need and not (game.cache / "built" / f"{_key(game, with_skin(project, e))}.pkl").exists():
            out.append((e, need))
    return out


def build_edit(game: Game, e: dict[str, Any], log: Log = print) -> dict[str, bytes]:
    if e["type"] in ("file", "vpk", "text"):
        return {game_path(k): v for k, v in BUILDERS[e["type"]](game, e, None).items()}
    hit = game.cache / "built" / f"{_key(game, e)}.pkl"
    if hit.exists():
        try:
            files = pickle.loads(hit.read_bytes())
            log(f"{describe(e)}: unchanged")
            os.utime(hit)
            return files
        except Exception:  # noqa: BLE001
            hit.unlink(missing_ok=True)
    log(f"{describe(e)}: compiling")
    cc = Compiler(game, log)
    cc.names = lambda: compile_words.names(e, game.blender)
    cc.reset()
    try:
        files = BUILDERS[e["type"]](game, e, cc)
    except ModError as exc:
        raise ModError(f"{describe(e)}\n{exc}") from None
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError, RuntimeError, struct.error) as exc:
        if full := disk_full(exc):
            raise ModError(f"{describe(e)}\n{full}") from None
        if isinstance(exc, PermissionError):
            raise ModError(f"{describe(e)}\n{setup_check.trouble('csdk', str(game.csdk), again=True) or 'Another program holds a file the studio needs, or Windows keeps the studio out of a folder. Close other programs and build once more. If you have an antivirus program, allow the studio in it.'}\n({exc})") from None
        raise ModError(f"{describe(e)}\nThis change could not be built ({type(exc).__name__}: {exc}).") from exc
    finally:
        cc.clear()
    try:
        save_bytes(hit, pickle.dumps(files, protocol=4))
    except OSError:
        pass
    return files


def game_path(rel: str) -> str:
    p = rel.replace("\\", "/").strip().lower()
    if p.startswith("/") or ":" in p or ".." in p.split("/") or not p or p.endswith("/"):
        raise ModError(f"\"{rel}\" is not a path inside the game's files. It should look like models/heroes/name.vmdl_c.")
    return p


_LISTS = re.compile(r"(sounds|users|objects|heroes|forms)[_\da-f]*\.pkl")


def tidy_cache(game: Game, limit: int | None = None, in_use: float = cache_care.IN_USE, stop: Callable[[], bool] = lambda: False) -> tuple[int, int]:
    """Keep the working files within the size set in Settings. Returns (bytes left, bytes cleared)."""
    for f in game.cache.glob("*.pkl"):
        if _LISTS.fullmatch(f.name) and f.name not in (sound_catalog.list_name(game), "users4.pkl", "objects3.pkl", "heroes2.pkl", "forms2.pkl"):
            f.unlink(missing_ok=True)
    return cache_care.trim(CACHE.parent, game.cache, cache_care.limit_gb(pipe.load_manifest()) * cache_care.GB if limit is None else limit, in_use, stop)


_SUMS: dict[tuple[str, int, int], str] = {}


def _sum(path: Path) -> str:
    """Checksum of a file; read again only when it was changed."""
    st = path.stat()
    key = (str(path), st.st_size, st.st_mtime_ns)
    if key not in _SUMS:
        with path.open("rb") as f:
            _SUMS[key] = hashlib.file_digest(f, "sha1").hexdigest()
    return _SUMS[key]


def state_of(project: dict[str, Any]) -> str:
    """Stands for everything that ends up in the game. Two equal states make the same mod; names and switched off changes don't count."""
    edits = [e for e in project["edits"] if e.get("on", True)]
    plain = [{k: v for k, v in e.items() if k not in ("id", "on", "label", "scene", "from", "gone")} for e in edits]
    sources = [f for e in edits for f in _sources(e)]
    if project.get("include_taunts"):
        m = pipe.load_manifest()
        taunts = [{k: v for k, v in t.items() if k != "scene" and not k.startswith("_")} for t in m.get("taunts", [])]
        plain.append({"taunts": taunts, "rest": {k: v for k, v in m.items() if k not in ("taunts", "paths", "vpk_slot", "cache_gb", "version")}})
        sources += [t.get(k) for t in taunts for k in ("import_anim_path", "audio_import_path")]
    h = hashlib.sha1(json.dumps(plain, sort_keys=True).encode())
    for f in sources:
        if f and (p := Path(f) if Path(f).is_absolute() else ROOT / f).is_file():
            for part in [p, *side_files(p)]:
                h.update(_sum(part).encode())
    return h.hexdigest()[:20]


def with_skin(project: dict[str, Any], e: dict[str, Any]) -> dict[str, Any]:
    """A model edit whose parts have a look of their own starts from the skin the hero has in this mod, and a skin from what merged mods"""
    if e["type"] != "material" and (e["type"] != "model" or not e.get("parts")):
        return e
    ms = [{**m, "sum": _sum(source_path(m["file"]))} for m in merged(project)]
    mods = {"mods": ms} if ms else {}
    if e["type"] == "material":
        return {**e, **mods}
    keep = ("color", "textures", "settings")
    skins = [m for m in project["edits"] if m["type"] == "material" and m.get("on", True)]
    return {**e, "under": {m["path"]: {**{k: m[k] for k in keep if m.get(k)}, **mods} for m in skins}, **mods}


def build_files(game: Game, project: dict[str, Any], log: Log = print) -> dict[str, bytes]:
    """All files of the mod. Later edits win over earlier ones."""
    files: dict[str, bytes] = {}
    owner: dict[str, str] = {}
    state = state_of(project)
    manifest = pipe.load_manifest()
    brought: dict[int, dict[str, bytes]] = {}
    used: set[str] = set()
    under: dict[str, bytes] = {}
    if project.get("include_taunts") and manifest.get("taunts"):
        from kit_install import mod_note
        from tools import taunt_build
        log("Taunts: building")
        pipe._apply_path_overrides(manifest)
        for e in (e for kind in ("vpk", "file") for e in project["edits"] if e.get("on", True) and e["type"] == kind):
            fresh = e["type"] == "vpk" and (mod_note(source_path(e["file"])) or {}).get("game") == game.version()
            brought[id(e)] = taunt_build.without_taunts(game, game.heroes(), describe(e), build_edit(game, e, log), fresh, log)
            under.update(brought[id(e)])
        files.update(read_vpk(pipe.build_mod_from_manifest(manifest, log_cb=log, game=game, under=under, used=used)))
        owner.update(dict.fromkeys(files, "Taunts"))
    edits = sorted((e for e in project["edits"] if e.get("on", True)), key=lambda e: e["type"] != "vpk")
    pictures = {e["path"]: e for e in edits if e["type"] == "image"}
    import effects
    import hud
    hues = {m["path"]: m for m in effects.merged([e for e in edits if e["type"] == "effect"])}
    last = {e["path"].split("/")[0]: i for i, e in enumerate(edits) if e["type"] == "effect"}
    edits = [hues[e["path"].split("/")[0]] if e["type"] == "effect" else e for i, e in enumerate(edits) if e["type"] != "effect" or last[e["path"].split("/")[0]] == i]
    at, total = 0, len(edits)
    for e in edits:
        if e["type"] == "soundevent":
            continue
        at += 1
        log(STEP.format(at, total))
        e = with_skin(project, e)
        if e["type"] == "hud" and (bar := pictures.get(hud.GAME_FILL)):
            e = {**e, "bar": {k: bar[k] for k in ("path", "file", "color") if bar.get(k)}}
        others = game.also_used_by(e.get("path", "")) if e["type"] in ("material", "animation") else []
        if len(others) > 1:
            log(f"Note: {describe(e)} is shared, so it changes for {in_words(others)}.")
        if e["type"] == "effect":
            for note in effects.notes(game, e):
                log(note)
        if e["type"] == "hud":
            sheets = {}
            for n in hud.SHEETS:
                if (data := files.get(hud.rel(n))) and owner.get(hud.rel(n)) != describe(e):
                    f = CACHE / "under" / f"{hashlib.sha1(data).hexdigest()[:16]}.vcss_c"
                    save_bytes(f, data)
                    sheets[n] = str(f)
            e = {**e, "under": sheets} if sheets else e
        got = brought.pop(id(e), None)
        for rel, data in (build_edit(game, e, log) if got is None else got).items():
            if rel in used and e["type"] in ("vpk", "file"):
                if under[rel] != data:
                    log(f"Note: another merged mod replaces {rel}, which {describe(e)} also changes.")
                continue
            if e["type"] == "hud" and e.get("under") and rel.endswith(".vcss_c"):
                files[rel], owner[rel] = data, describe(e)
                continue
            if rel in owner and files[rel] != data:
                log(f"Note: {describe(e)} replaces {rel}, which {owner[rel]} also changes.")
            files[rel], owner[rel] = data, describe(e)
        if e["type"] == "material" and e["path"] in files:
            for t in set(pictures) & set(game.material_textures(e["path"]).values()):
                log(f"Note: {describe(pictures[t])} no longer shows on {Path(e['path']).stem.split('.')[0]}, because that material has its own copy now. Replace the picture on the Skins page instead.")
    if any(r.startswith(("sounds/", "soundevents/", "soundstacks/")) for r in files):
        keep_footsteps(game, files, owner, log)
    if any(e["type"] == "soundevent" for e in edits):
        heard: set[str] = set()

        def count(line: str) -> None:
            if line.endswith((": compiling", ": unchanged")) and line not in heard:
                heard.add(line)
                log(STEP.format(min(total, at + len(heard)), total))
            elif line.startswith("Sounds: "):
                log(STEP.format(total, total))
            log(line)

        for rel, (data, name) in build_sound_events(game, edits, files, count).items():
            if rel in owner and owner[rel] != name and not rel.endswith(".vsndevts_c"):
                log(f"Note: {name} replaces {rel}, which {owner[rel]} also changes.")
            files[rel], owner[rel] = data, name
    if not files:
        raise ModError("This mod is still empty. Change a skin, model, animation or sound first, or turn on the taunts.")
    _check_models(game, files, owner, log)
    files[MARKER] = json.dumps({"made_with": "Deadlock Modding Studio", "name": project["name"], "author": project.get("author", ""),
                                "version": (project.get("publish") or {}).get("version", ""), "project": project.get("id", ""), "version_of": project.get("version_of", ""), "game": game.version(), "state": state, "code": _CODE,
                                **({"taunts": True} if "Taunts" in owner.values() else {})}).encode()
    return files


def _check_models(game: Game, files: dict[str, bytes], owner: dict[str, str], log: Log) -> None:
    """Stops when a hero would stand still in the game; says what else may look wrong."""
    import model_check
    if not any(f.endswith(".vmdl_c") for f in files):
        return
    log("Checking the models")
    for rel, found in model_check.check(game, files).items():
        for f in found:
            if f.state == "fix":
                raise ModError(f"{owner.get(rel, 'Your mod')}\n{f.text}\nBuild once more. If it happens again, untick it in the list \"Changes in this mod\", or import the model again. "
                               "If it comes from a merged mod, that mod is most likely older than your Deadlock: look for a newer version of it.")
            if f.state == "note":
                log(f"{LOOK}{f.text} {f.fix}".rstrip())


def build(project: dict[str, Any], out: Path | None = None, log: Log = print, game: Game | None = None, extra: Callable[[Game, Log], dict[str, bytes]] | None = None) -> Path:
    """`extra` adds files that only this copy gets, such as the helper of a test in the Sandbox."""
    game = game or Game()
    compile_words.start()
    files = build_files(game, project, log)
    if extra:
        files.update(extra(game, log))
    out = out or build_mod.DIST_DIR / f"{file_name(project['name'])}.vpk"
    out.parent.mkdir(parents=True, exist_ok=True)
    if sum(map(len, files.values())) > 4_000_000_000:
        raise ModError("This mod is larger than 4 GB, which is more than one mod file can hold. Use smaller textures or remove a merged mod.")
    tmp = out.with_name(out.name + ".tmp")
    try:
        build_mod.build_vpk_v2(files, tmp)
        build_mod.verify_vpk(tmp, list(files))
        os.replace(tmp, out)
    except OSError as exc:
        raise ModError(f"{out.name} could not be written. Is it open in another program, or is the disk full?\n({exc})") from None
    finally:
        tmp.unlink(missing_ok=True)
    log(f"Built {out} ({len(files)} files, {out.stat().st_size / 1e6:.1f} MB)")
    return out
