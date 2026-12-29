"""What the CSDK's compiler and the unpacker said: the whole of it in a file, and what went wrong in plain words (cause, place, next step)."""

from __future__ import annotations

import hashlib
import re
import time
from pathlib import Path
from typing import Any

from tools import places
from kit_base import ADDON

FOLDER = places.CACHE / "logs"
MOST = 8_000_000
PICTURES = (".png", ".tga", ".jpg", ".jpeg", ".psd", ".exr", ".hdr", ".tif", ".bmp")
KINDS = {".vmat": "the material", ".vmdl": "the model", ".vtex": "the picture", ".vnmclip": "the animation", ".vnmskel": "the skeleton", ".vnmgraph": "the animation list", ".vsndevts": "the list of sounds",
         ".wav": "the sound", ".mp3": "the sound", ".vcss": "the look of the screen", ".xml": "the layout of the screen", ".vpost": "the light", ".vpcf": "the effect", ".vsvg": "the icon", ".vdata": "the data file"}
SLOTS = ((r"_(texture)?normal\d?$", "picture of the bumps"), (r"_(texture)?(rough|roughness)\d?$", "picture of the shine"), (r"_(texture)?metal(ness)?\d?$", "picture of the metal"),
         (r"_(ao|textureambientocclusion\d?)$", "picture of the shadows"), (r"_(alpha|texturetranslucency\d?)$", "picture of the see-through spots"), (r"_(glow|textureselfillummask\d?)$", "picture of the glow"),
         (r"_((g_t|texture)?colou?r\d?)$", "colour picture"))
AGAIN = "Build once more. If it happens again, "
MORE = "Press \"Show the full log\" to see all that the compiler said. Pass it on when you ask somebody for help."


def log_file() -> Path:
    """One for each window, as two may build at once."""
    return FOLDER / f"{ADDON}.txt"


def start() -> None:
    """A new build: its log begins empty, and old ones of other windows go."""
    try:
        log_file().unlink(missing_ok=True)
        for f in FOLDER.glob("*.txt"):
            if time.time() - f.stat().st_mtime > 3 * 86400:
                f.unlink()
    except OSError:
        pass


def keep(title: str, text: str) -> None:
    """Adds what a program said."""
    try:
        FOLDER.mkdir(parents=True, exist_ok=True)
        f = log_file()
        with f.open("w" if f.exists() and f.stat().st_size > MOST else "a", encoding="utf-8", errors="replace") as out:
            out.write(f"===== {time.strftime('%Y-%m-%d %H:%M:%S')}  {title}\n{text.strip() or '(it said nothing)'}\n\n")
    except OSError:
        pass


def since(when: float) -> str:
    """The log, when something was written into it after `when`; else ""."""
    try:
        f = log_file()
        return f.read_text(encoding="utf-8", errors="replace") if f.stat().st_mtime >= when - 2 else ""
    except OSError:
        return ""


def names(e: dict[str, Any], blender: str = "") -> dict[str, str]:
    """{how a built material's file begins: what the user calls it} for one change."""
    out: dict[str, str] = {}
    if e.get("type") != "model":
        return out
    import model_swap
    import modkit

    def of(file: str, front: str, where: str) -> None:
        found: dict[str, tuple[str, list[str]]] = {}
        for p in model_swap.load_source(modkit.source_path(file), blender).primitives:
            meshes = found.setdefault(model_swap.material_slug(p.material_name or "material"), (p.material_name or "material", []))[1]
            if p.mesh_name not in meshes:
                meshes.append(p.mesh_name)
        for slug, (name, meshes) in found.items():
            out[front + slug] = f"\"{name}\" on the part {' and '.join(meshes[:3])}{where}"
    files = [(e["file"], "", "")] if e.get("file") else []
    for part in e.get("parts") or []:
        called = part.get("name") or "a part"
        out[re.sub(r"[^a-z0-9]+", "", str(part.get("id", "")).lower()) or "?"] = f"your changed part \"{called}\""
        if file := (part.get("model") or {}).get("file"):
            files.append((file, hashlib.sha1(file.encode()).hexdigest()[:6] + "_", f" (the model on \"{called}\")"))
    for file, front, where in files:
        try:
            of(file, front, where)
        except (RuntimeError, OSError):
            continue
    return out


def _called(stem: str, known: dict[str, str]) -> str:
    stem = stem.lower()
    hit = max((k for k in known if stem == k or stem.startswith(k + "_")), key=len, default="")
    return known.get(hit, "")


def _picture(path: str, known: dict[str, str]) -> str:
    """"The colour picture of "Skirt" on the part Skirt"."""
    stem = Path(path.replace("\\", "/")).stem
    kind, bare = next(((what, re.sub(pat, "", stem, flags=re.I)) for pat, what in SLOTS if re.search(pat, stem, re.I)), ("picture", stem))
    if of := _called(bare, known) or _called(stem, known):
        return f"The {kind} of {of}"
    return f"The {kind} of the material \"{bare}\"" if bare != stem else f"The picture {Path(path).name}"


def _shape(path: str) -> str:
    stem = Path(path.replace("\\", "/")).stem
    return "The shape of your model" if stem.endswith("_custom") else "The shape of the changed parts" if stem.endswith("_parts") else f"The shape \"{stem}\""


def _file(target: str, known: dict[str, str]) -> str:
    p = Path(target.replace("\\", "/"))
    return _called(p.stem, known) or f"{KINDS.get(p.suffix.lower(), 'the file')} \"{p.stem}\""


def _capital(text: str) -> str:
    return text[:1].upper() + text[1:]


def explain(said: str, missing: list[str], content: Path, known: dict[str, str] | None = None, code: int = 0) -> str:
    """Why the compiler did not make `missing` (paths below `content`): each cause with its place and what to do. What isn't known is said to be so."""
    known = known or {}
    out: list[str] = []

    def add(what: str, then: str) -> None:
        if (text := f"{_capital(what)}\n{then}") not in out:
            out.append(text)

    at, blamed = "", set()
    for line in (x.strip() for x in said.splitlines()):
        if m := re.match(r"(?:\+)?- (?:citadel_addons[\\/][^\\/]+[\\/])?(.+\.\w+)$", line):
            if not line.startswith("+"):
                at = m[1].replace("\\", "/")
            continue
        hit = True
        if m := re.match(r"(?:Unable to read file|ERROR! LoadFrom\w+\()\s*(.+?)\s*(?:\) failed!)?$", line):
            path = m[1]
            if not path.lower().endswith(PICTURES):
                hit = False
            elif Path(path).is_file():
                add(f"{_picture(path, known)} is damaged.", AGAIN + "choose that picture again, or save it once more as PNG in a paint program.")
            else:
                add(f"{_picture(path, known)} is missing.", AGAIN + "choose that picture again. An antivirus program can also take files away while the studio builds.")
        elif m := re.search(r"LoadDMXModel\( (.+?) \): (.+)", line):
            gone = "not exist" in m[2]
            add(f"{_shape(m[1])} {'is missing' if gone else 'is damaged'}.", AGAIN + ("look whether an antivirus program takes files away while the studio builds." if gone else "import the model again, and look whether the disk is nearly full."))
        elif m := re.search(r"Error opening shader \"([^\"]+)\"", line):
            add(f"The CSDK doesn't know the kind of surface \"{Path(m[1]).stem}\", which {_file(at, known)} uses.", "If you changed this in the settings of the material, take it back. Else the CSDK may be older than your Deadlock or not whole: get the newest one and unpack it again.")
        elif m := re.match(r"Error Loading vmat: (Line \d+)?", line):
            add(f"The description of {_file(at, known)} is damaged" + (f" ({m[1].lower()})." if m[1] else "."), "Undo the last change to its settings, or remove this change and make it again.")
        elif m := re.search(r"Failed to allocate an instance of class '(\w+)'", line):
            add(f"This CSDK doesn't know \"{m[1]}\", which {_file(at, known)} uses.", "Most likely the CSDK is older than your Deadlock. Get the newest one, then press \"Check My Setup\" in Settings.")
        elif m := re.search(r"RESOURCE COMPILE ERROR: Load error: Failed to load document kv3 data: (Line \d+)?", line):
            add(f"The description of {_file(at, known)} can't be read" + (f" ({m[1].lower()})." if m[1] else "."), AGAIN + "get the newest CSDK, as yours may be older than your Deadlock.")
        else:
            hit = False
        if hit:
            blamed.add(at)
    gone = [t for t in missing if t not in blamed and not (content / t).is_file()]
    for t in gone[:3]:
        add(f"The studio's own file for {_file(t, known)} was gone before the compiler could read it.", AGAIN + "look whether an antivirus or cleaning program takes files away, and allow the studio's folders in it.")
    left = [t for t in missing if t not in blamed and t not in gone]
    if left and not (out and len(left) == 1 and left[0].endswith(".vmdl")):
        what = " and ".join(_file(t, known) for t in left[:3]) + (f" and {len(left) - 3} more" if len(left) > 3 else "")
        if not said.strip() or code not in (0, 1):
            add(f"The game's compiler stopped while it made {what}, and gave no reason (code {code & 0xFFFFFFFF:X}).", "Close other large programs and build once more. If it happens again, unpack the CSDK again.")
        else:
            why = next((x.strip().replace(str(content), "").strip() for x in said.splitlines() if re.search(r"error|fail|unable|invalid|expected", x, re.I) and not re.search(r"\[FAIL\]|compiled, \d+ failed|Look for|These errors|Compile ERRORS", x)), "")
            add(f"The game's compiler could not make {what}. The studio doesn't know this problem.", (f"The compiler says: {why}\n" if why else "") + MORE)
    return "\n\n".join(out[:4]) + (f"\n\nAnd {len(out) - 4} more problems like these." if len(out) > 4 else "")


def not_unpacked(name: str, said: str) -> str:
    """The unpacker could not read a file of the game or of a mod."""
    keep(f"Unpacking {name}", said)
    low = said.lower()
    if "no space" in low or "not enough space" in low:
        why = "The disk is full.\nMake some room and do it again."
    elif "access to the path" in low or "being used by another process" in low:
        why = "Another program holds the file, or Windows keeps the studio out of a folder.\nClose Deadlock and mod managers and do it again. If you have an antivirus program, allow the studio in it."
    elif re.search(r"not (a )?supported|unsupported|unknown (resource|version|type)|unexpected", low):
        why = ("Most likely Deadlock was updated and this file is not whole yet, or has a new form.\nStart Deadlock once, let Steam finish its update, then try again. "
               "If it happens again, look for a newer version of the studio.")
    else:
        why = "Start Deadlock once, let Steam finish its update, then try again. If it happens again, let Steam check the game: right-click it, Properties, Installed Files, Verify."
    return f"{name} could not be unpacked. {why}\nAll that the unpacker said is in this file: {log_file()}"
