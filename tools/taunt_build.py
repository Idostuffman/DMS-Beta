"""Makes the files of all taunts, for every hero they are for: graphs, clips, sounds, game data and the wheel."""

from __future__ import annotations

import hashlib
import json
import os
import pickle
import re
import shutil
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, NamedTuple

import build_vdata_and_audio as vdata
import generate_placeholder_taunts as gph
import modkit
from kit_base import ModError, save_bytes
from kit_compile import _CODE, Compiler, compiled_name
from tools import extract_tf2_taunts, rig_engine, taunt_clips, taunt_game, taunt_graph, taunt_heroes
from tools import taunt_studio_pipeline as pipe

if TYPE_CHECKING:
    from kit_base import Log
    from kit_game import Game

AT_ONCE = 40
SOUND_SCRIPT = "soundevents/hero/_shared.vsndevts_c"
SOUNDS = "sounds/taunts/abrams"
LAYOUT = "panorama/layout/citadel_ui_radial_commswheel.xml"
DATA = ("modifiers", "abilities", "heroes", "ping_wheel_messages")
MP3 = '"default"\n{\n\t"compression"\t"mp3"\n\t"quality"\t"85"\n}\n'
DEBUG = "DMS_TAUNT_DEBUG"
_NOT_MOTION = {"id", "title", "subtitle", "badge", "camera_distance", "per_hero", "heroes", "scene", "wheel_audio"}


class Piece(NamedTuple):
    """Something to compile. `write` puts its sources into the compiler's folder and returns what else has to be compiled with it."""
    key: str
    target: str
    made: str
    name: str
    write: Callable[[Compiler], list[str]]


def _hash(*parts: Any) -> str:
    h = hashlib.sha1(_CODE.encode())
    for p in parts:
        h.update(p if isinstance(p, bytes) else json.dumps(p, sort_keys=True).encode())
        h.update(b"|")
    return h.hexdigest()[:20]


def _kept(game: Game, key: str) -> Any:
    f = game.cache / "built" / f"taunt_{key}.pkl"
    try:
        out = pickle.loads(f.read_bytes())
        os.utime(f)
        return out
    except Exception:  # noqa: BLE001
        return None


def _keep(game: Game, key: str, what: Any) -> None:
    try:
        save_bytes(game.cache / "built" / f"taunt_{key}.pkl", pickle.dumps(what, protocol=4))
    except OSError:
        pass


def clip_path(hero: dict[str, Any], tid: str) -> str:
    return f"models/heroes_wip/abrams/clips/taunt_{tid}.vnmclip" if hero["id"] == taunt_heroes.ABRAMS else f"models/dms_taunts/{hero['id']}/taunt_{tid}.vnmclip"


def put_skeleton(game: Game, cc: Compiler, skel: str) -> str:
    """The compiler needs the source of the hero's skeleton. It is never packed."""
    src = game.decompile(skel + "_c")
    names = {}
    for p in src.rglob("*"):
        if p.is_file() and p.name != ".done":
            rel = p.relative_to(src)
            if p.suffix == ".fbx" and p.read_bytes()[:14] == b"<!-- dmx encod":
                names[rel.as_posix()] = rel.with_suffix(".dmx").as_posix()
                rel = rel.with_suffix(".dmx")
            (dst := cc.content / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, dst)
    if names:
        f = cc.content / skel
        text = f.read_text(encoding="utf-8")
        for old, new in names.items():
            text = text.replace(old, new)
        f.write_text(text, encoding="utf-8")
    return skel


def _motion_key(game: Game, manifest: dict[str, Any], t: dict[str, Any], hero: dict[str, Any]) -> str:
    plain = {k: v for k, v in t.items() if k not in _NOT_MOTION and not k.startswith(("_", "audio_"))}
    if t.get("source_type") in ("tf2_mdl", "import_file"):
        plain.pop("duration", None)
    base = (t.get("base") or {}).get("src")
    files = [t.get("import_anim_path"), *(modkit._sources(base) if base else [])]
    data = [p.read_bytes() for f in files if f and (p := pipe.PROJECT_ROOT / f).is_file()]
    tf2 = Path(manifest["paths"].get("tf2_dir", "")) / "tf2_misc_dir.vpk"
    return _hash(game.stamp, t["id"], hero["id"], plain, [tf2.stat().st_size, tf2.stat().st_mtime_ns] if t.get("source_type") == "tf2_mdl" else 0, *data)


def _clip(game: Game, manifest: dict[str, Any], t: dict[str, Any], hero: dict[str, Any], lengths: dict[str, float]) -> Piece:
    key, rel = _motion_key(game, manifest, t, hero), clip_path(hero, t["id"])
    dmx = rel.replace(".vnmclip", ".dmx")

    def write(cc: Compiler) -> list[str]:
        (cc.content / dmx).parent.mkdir(parents=True, exist_ok=True)
        skel = taunt_clips.skeleton_of(game, hero)
        if file := pipe.as_it_is(t):
            if not file.exists():
                raise ModError(f"The file of this taunt is missing: {file}")
            shutil.copy2(file, cc.content / dmx)
            lengths[key] = taunt_heroes.seconds(t)
        else:
            fps, bones, frames = taunt_clips.frames_for(game, manifest, t, hero)
            extract_tf2_taunts.write_direct_dmx(bones, frames, cc.content / dmx, f"taunt_{t['id']}", fps=fps, model=Path(skel).stem)
            lengths[key] = round((len(frames) - 1) / fps, 4)
        gph.write_vnmclip(cc.content / rel, dmx, skel)
        return [put_skeleton(game, cc, skel)]

    return Piece(key, rel, rel + "_c", rel + "_c", write)


def _graph(game: Game, hero: dict[str, Any], c: taunt_graph.Control, taunts: list[dict[str, Any]]) -> Piece:
    kept, src = taunt_graph.KEPT.format(hero["id"]), taunt_graph.source(hero["id"], c.path)
    text = taunt_graph.doc(kept, c, [taunt_graph.State(taunt_game.state_name(t["id"]), clip_path(hero, t["id"]), bool(t.get("looping")), bool(t.get("hide_props", True)))
                                     for t in taunts])

    def write(cc: Compiler) -> list[str]:
        save_bytes(cc.out / (kept + "_c"), c.data)
        (cc.content / src).parent.mkdir(parents=True, exist_ok=True)
        (cc.content / src).write_text(text, encoding="utf-8")
        return [put_skeleton(game, cc, c.skeleton)]

    return Piece(_hash(game.stamp, text, c.data), src, taunt_graph.made_as(hero["id"], c.path), c.path + "_c", write)


def _compile(game: Game, log: Log, pieces: list[tuple[str, Piece]], done: Callable[[Piece], Any]) -> dict[str, tuple[bytes, Any]]:
    """{name in the mod: (compiled file, what `done` says about it)}. `pieces`: (what the user reads meanwhile, piece)."""
    out, todo = {}, []
    for words, p in pieces:
        if (hit := _kept(game, p.key)) is not None:
            out[p.name] = hit
        else:
            todo.append((words, p))
    for a in range(0, len(todo), AT_ONCE):
        part, targets = todo[a:a + AT_ONCE], []
        cc = Compiler(game, log)
        cc.reset()
        try:
            said = ""
            for words, p in part:
                if words != said:
                    log(said := words)
                for t in [*p.write(cc), p.target]:
                    if t not in targets:
                        targets.append(t)
            log("Taunts: compiling")
            cc.run(targets)
            for _w, p in part:
                f = cc.out / p.made
                if not f.exists():
                    raise ModError(f"The game's compiler did not make {Path(p.made).name}.")
                out[p.name] = f.read_bytes(), done(p)
                _keep(game, p.key, out[p.name])
        finally:
            cc.clear()
    return out


def _sounds(game: Game, manifest: dict[str, Any], log: Log) -> tuple[dict[str, bytes], dict[str, list[str]]]:
    """(files, {taunt id: its .vsnd files})"""
    files, of = {}, {}
    pieces = []
    with tempfile.TemporaryDirectory(dir=game.cache) as tmp:
        for t in manifest["taunts"]:
            made = pipe.taunt_sounds(manifest, t, Path(tmp) / t["id"])
            of[t["id"]] = [f"{SOUNDS}/{f.stem}.vsnd" for f in made]
            for f in made:
                rel = f"{SOUNDS}/{f.name}"

                def write(cc: Compiler, f: Path = f, rel: str = rel) -> list[str]:
                    (cc.content / rel).parent.mkdir(parents=True, exist_ok=True)
                    (cc.content / "sounds/encoding.txt").write_text(MP3, encoding="utf-8")
                    shutil.copy2(f, cc.content / rel)
                    return []

                pieces.append((f"Taunts: the sound of {t.get('title') or t['id']}", Piece(_hash(rel, f.read_bytes()), rel, compiled_name(rel), compiled_name(rel), write)))
        for name, (data, _more) in _compile(game, log, pieces, lambda _p: None).items():
            files[name] = data
    return files, of


def _event(t: dict[str, Any]) -> str:
    return f"Abrams.Taunt.{t['id'].capitalize()}"


def _events(manifest: dict[str, Any], sounds: dict[str, list[str]]) -> str:
    out = []
    for t in manifest["taunts"]:
        if not sounds.get(t["id"]):
            continue
        files = "\n".join(f'\t\t\t"{s}",' for s in sounds[t["id"]])
        vol = f"\t\tvolume = {float(t.get('audio_volume', 0.9)):.2f}\n"

        group = "Music" if pipe._sound_loops(t) else "VO"
        out.append(f'\t{_event(t)} =\n\t{{\n\t\ttype = "citadel_default_3d"\n{vol}\t\tmixgroup = "{group}"\n\t\tuse_distance_falloff = true\n'
                   f"\t\tdistance_max = 1200.0\n\t\tvsnd_files =\n\t\t[\n{files}\n\t\t]\n\t}}")
    return "\n" + "\n".join(out) + "\n" if out else ""


_TAUNT_FILE = re.compile(re.escape(taunt_graph.KEPT.split("{")[0]) + r".+|models/dms_taunts/.+|models/heroes_wip/abrams/clips/taunt_\w+\.vnmclip_c|" + re.escape(SOUNDS) + "/.+")
_TAUNT_EVENT = re.compile(r'(?ms)^\t"?Abrams\.Taunt\.[^\s"=]+"? = ?\r?\n\t\{.*?^\t\}\r?\n?')
OLD_SOUND_SCRIPT = "soundevents/hero/abrams.vsndevts_c"


_KEY = "dms_taunt_key_"
_ENTRY = {
    "modifiers": re.compile(r"(?ms)^\tmodifier_\w+ = ?\r?\n\t\{(?:(?!^\t\}).)*?\"" + taunt_game.state_name("") + r"\w+\".*?^\t\}\r?\n?"),
    "abilities": re.compile(r"(?ms)^\t" + _KEY + r"\w+ = ?\r?\n\t\{.*?^\t\}\r?\n?"),
    "heroes": re.compile(r"(?m)^[ \t]*ESlot_Cosmetic_1 = \"" + _KEY + r"\w+\"[ \t]*\r?\n?"),
    "ping_wheel_messages": re.compile(r"(?ms)^\t\"DMS Taunt[^\"\n]*\" = ?\r?\n\t\{.*?^\t\}\r?\n?")}


def without_taunts(game: Game, heroes: list[dict[str, Any]], name: str, files: dict[str, bytes], fresh: bool, log: Log) -> dict[str, bytes]:
    """What a merged mod is without its own taunts, which go as a whole: half of them and half of the user's would not play. All else it changes"""
    theirs = {f for f in files if _TAUNT_FILE.fullmatch(f)}
    out = {f: d for f, d in files.items() if f not in theirs}
    if theirs:
        log(f"Note: {name} has taunts of its own. The ones on your Taunts page take their place.")
        out.pop(compiled_name(LAYOUT), None)
        for h in heroes:
            path = taunt_graph.place(game, h) + "_c"
            if path not in out:
                continue
            try:
                data = taunt_graph.control(game, h, files).data
            except ModError:
                continue
            if data == files[path]:
                continue
            if data == game.read(path):
                del out[path]
            else:
                out[path] = data
    for rel in (SOUND_SCRIPT, OLD_SOUND_SCRIPT):
        if rel in out and "Abrams.Taunt." in (text := modkit.script_text(game, rel, out[rel])):
            rest = _TAUNT_EVENT.sub("", text)
            if _same(rest, modkit.script_text(game, rel)):
                del out[rel]
            else:
                out[rel] = modkit._compile_script(game, rel, rest, log)
    texts = {}
    for n in DATA:
        rel = f"scripts/{n}.vdata"
        if rel + "_c" not in out or not _has_taunts(text := vdata.dump_data_block(rel + "_c", out[rel + "_c"])):
            continue
        del out[rel + "_c"]
        rest = _ENTRY[n].sub("", text)
        if _same(rest, vdata.dump_data_block(rel + "_c")):
            continue
        if fresh and not _has_taunts(rest):
            texts[rel] = vdata.KV3_HEADER + _plain(rest)
        else:
            log(f"Note: {rel} is the game's own, with your taunts, because {name} was made for another version of Deadlock. If it changes more than taunts there, look for a newer version of it.")
    return {**out, **_texts(game, texts, log, f"Taunts: what else {name} changes")}


def _plain(text: str) -> str:
    """The game's tool writes out what a script includes, so the line about it goes."""
    return re.sub(r"\n\s*_include\s*=\s*\[\s*[^\]]*\]\s*", "\n", text, count=1)


def _same(a: str, b: str) -> bool:
    return "".join(_plain(a).split()) == "".join(_plain(b).split())


def _has_taunts(text: str) -> bool:
    """Game data of a mod with taunts."""
    return "DMS Taunt" in text or _KEY in text or taunt_game.state_name("") in text or "Abrams.Taunt." in text


def _data_files(game: Game, manifest: dict[str, Any], who: dict[str, list[str]], sounds: dict[str, list[str]], lengths: dict[tuple[str, str], float],
                under: dict[str, bytes], used: set[str], log: Log) -> dict[str, str]:
    """{path: source text} of the game data: modifiers, the abilities on the Cosmetic key, who has them, and the wheel's entries."""
    def base(name: str) -> str:
        rel = f"scripts/{name}.vdata_c"
        if rel in under:
            used.add(rel)
        return _plain(vdata.dump_data_block(rel, under.get(rel)))

    def sound(t: dict[str, Any]) -> str:
        if not sounds.get(t["id"]):
            return ""
        if pipe._sound_loops(t):
            return f'm_sAmbientLoopingSound = soundevent:"{_event(t)}"\nm_nAmbientLoopingSoundRecipients = "MODIFIER_SOUND_RECIPIENT_ALWAYS"\n'
        return f'm_sStartSound = soundevent:"{_event(t)}"\n'

    def camera(t: dict[str, Any], hero: str) -> str:
        return pipe._cam_block(taunt_heroes.camera(t, hero, pipe.CAMERA_BACK))

    by_id = {t["id"]: t for t in manifest["taunts"]}
    keys = {}
    for hero in dict.fromkeys(h for ids in who.values() for h in ids):
        his = {**manifest, "taunts": [t for t in manifest["taunts"] if hero in who[t["id"]]]}
        t = by_id[taunt_heroes.equipped(his, hero)]
        keys[hero] = t, max(0.5, lengths.get((hero, t["id"]), taunt_heroes.seconds(t)))
    abilities, bound = taunt_game.abilities_kv(keys, sound, camera)
    heroes, messages, end = base("heroes"), base("ping_wheel_messages"), vdata.append_before_final_brace
    for hero, ability in bound.items():
        try:
            heroes = taunt_game.bind_cosmetic_slot(heroes, hero, ability)
        except RuntimeError as exc:
            log(f"[Left out] The Cosmetic key of one hero: {exc}")
    return {f"scripts/{n}.vdata": vdata.KV3_HEADER + text for n, text in (
        ("modifiers", end(base("modifiers"), taunt_game.modifiers_kv(manifest, who, sound, camera))),
        ("abilities", end(base("abilities"), abilities)),
        ("heroes", heroes),
        ("ping_wheel_messages", end(messages, taunt_game.wheel_messages_kv(manifest, messages))))}


def _texts(game: Game, texts: dict[str, str], log: Log, words: str = "Taunts: the wheel and the Cosmetic key") -> dict[str, bytes]:
    def piece(rel: str, text: str) -> Piece:
        def write(cc: Compiler) -> list[str]:
            (cc.content / rel).parent.mkdir(parents=True, exist_ok=True)
            (cc.content / rel).write_text(text, encoding="utf-8")
            return []
        return Piece(_hash(game.stamp, rel, text), rel, compiled_name(rel), compiled_name(rel), write)

    return {n: d for n, (d, _m) in _compile(game, log, [(words, piece(r, s)) for r, s in texts.items()], lambda _p: None).items()}


def _other_bones(game: Game, skel: str, under: dict[str, bytes]) -> bool:
    """A merged mod gives the hero another skeleton. Clips name bones by their number, so ours would twist the body."""
    data = under.get(skel + "_c")
    if data is None:
        return False
    f = game.cache / "mod_clips" / hashlib.sha1(data).hexdigest()[:16] / "own.vnmskel_c"
    if not f.exists():
        save_bytes(f, data)
    names = lambda bones: [b["name"].lower() for b in bones]  # noqa: E731
    return names(modkit.parse_skeleton(game, f)) != names(game.skeleton(skel + "_c"))


def build(manifest: dict[str, Any], log: Log = print, game: Game | None = None, under: dict[str, bytes] | None = None,
          used: set[str] | None = None) -> tuple[dict[str, bytes], str]:
    """({path in the mod: file}, text of the console commands). See `pipe.build_mod_from_manifest` for `under` and `used`."""
    game, under, used = game or modkit.Game(manifest), under or {}, set() if used is None else used
    heroes = game.heroes()
    name = {h["id"]: h["name"] for h in heroes}
    title = lambda t: str(t.get("title") or t["id"])  # noqa: E731
    who: dict[str, list[str]] = {}
    for t in manifest["taunts"]:
        for h in taunt_heroes.unknown(t, heroes):
            log(f"[Left out] {title(t)} for {h}: this version of Deadlock has no such hero.")
        who[t["id"]] = [h["id"] for h in taunt_heroes.heroes_of(t, heroes)]
        if why := [w for h in heroes if isinstance(taunt_heroes.wanted(t), list) and h["id"] in taunt_heroes.wanted(t) and (w := taunt_heroes.why_not(t, h["id"]))]:
            log(f"[Left out] {title(t)}: {' '.join(dict.fromkeys(why))}")
    controls: dict[str, taunt_graph.Control] = {}
    for h in heroes:
        if not any(h["id"] in ids for ids in who.values()):
            continue
        try:
            c = taunt_graph.control(game, h, under)
            if _other_bones(game, c.skeleton, under):
                raise ModError(f"A merged mod gives {h['name']} another skeleton, which taunts don't fit.")
            if missing := [n for n in ("pelvis",) if n not in {b["name"].lower() for b in game.skeleton(c.skeleton + "_c")}]:
                raise ModError(f"{h['name']} has no {missing[0]} bone, so taunts can't be put on this hero.")
            controls[h["id"]] = c
            if c.path + "_c" in under:
                used.add(c.path + "_c")
        except ModError as exc:
            log(f"[Left out] {h['name']}: {exc}")
            who = {tid: [x for x in ids if x != h["id"]] for tid, ids in who.items()}
    for t in [t for t in manifest["taunts"] if not who[t["id"]]]:
        log(f"[Left out] {title(t)}: it is for no hero of this version of Deadlock.")
    manifest = {**manifest, "taunts": [t for t in manifest["taunts"] if who[t["id"]]]}
    if not manifest["taunts"]:
        raise ModError("None of your taunts is for a hero who can have one. Choose the heroes on the Taunts page.")
    if len(manifest["taunts"]) > taunt_game.MAX_TAUNTS:
        raise ModError(f"The wheel holds up to {taunt_game.MAX_TAUNTS} taunts, and this mod has {len(manifest['taunts'])}. Remove some first.")

    if bones := next((game.skeleton(controls[h].skeleton + "_c") for h in controls if h == taunt_heroes.ABRAMS), None):
        rig_engine.keep_abrams_skeleton(bones)
    seconds: dict[str, float] = {}
    clips, pieces = [], []
    lengths: dict[tuple[str, str], float] = {}
    chosen = [h for h in heroes if h["id"] in controls]
    for i, h in enumerate(chosen, start=1):
        his = [t for t in manifest["taunts"] if h["id"] in who[t["id"]]]
        words = f"Taunts: {h['name']} ({i} of {len(chosen)})"
        own = [(h["id"], t, _clip(game, manifest, t, h, seconds)) for t in his]
        clips += own
        pieces += [(words, p) for p in [*(p for _h, _t, p in own), _graph(game, h, controls[h["id"]], his)]]
    files = {taunt_graph.KEPT.format(h) + "_c": c.data for h, c in controls.items()}
    made = _compile(game, log, pieces, lambda p: seconds.get(p.key))
    files.update({n: d for n, (d, _s) in made.items()})
    for hero, t, p in clips:
        lengths[hero, t["id"]] = made[p.name][1]

    real = [{**t, "duration": lengths[who[t["id"]][0], t["id"]]} if t.get("source_type") in ("tf2_mdl", "import_file") and not pipe.as_it_is(t) else t
            for t in manifest["taunts"]]
    manifest = {**manifest, "taunts": real}
    more, sounds = _sounds(game, manifest, log)
    files.update(more)
    events = _events(manifest, sounds)
    if events:
        used |= {SOUND_SCRIPT} & under.keys()
        files[SOUND_SCRIPT] = modkit._compile_script(game, SOUND_SCRIPT, vdata.append_before_final_brace(modkit.script_text(game, SOUND_SCRIPT, under.get(SOUND_SCRIPT)), events), log)
    debug = bool(manifest.get("taunt_debug") or os.environ.get(DEBUG))
    texts = _data_files(game, manifest, who, sounds, lengths, under, used, log)
    texts[LAYOUT] = taunt_game.wheel_layout_xml(manifest, heroes, who, debug)
    if (wheel := compiled_name(LAYOUT)) in under:
        used.add(wheel)
        log("Note: a merged mod changes the game's chat wheel. The wheel with your taunts takes its place.")
    files.update(_texts(game, texts, log))
    for t in manifest["taunts"]:
        log(f"[Taunt] {title(t)}: {taunt_heroes.and_words([name[h] for h in who[t['id']]])}")
    return files, taunt_game.console_cfg(manifest, heroes, who)
