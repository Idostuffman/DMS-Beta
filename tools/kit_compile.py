"""Running the CSDK's compiler in a folder of its own. `_CODE` stands for the build code, so that a changed studio builds everything again."""

from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Callable
from typing import TYPE_CHECKING

from PIL import Image

from tools import places, setup_check
import compile_words
from kit_base import ADDON, ModError, NO_WINDOW, disk_full

if TYPE_CHECKING:
    from kit_base import Log
    from kit_game import Game


class Compiler:
    """One private CSDK add-on folder, emptied for each edit so its output is exactly that edit's."""

    def __init__(self, game: Game, log: Log) -> None:
        self.game, self.log = game, log
        self.names: Callable[[], dict[str, str]] = dict
        self.exe = game.csdk / "game/bin/win64/resourcecompiler.exe"
        if not self.exe.exists():
            raise ModError(f"The Deadlock CSDK was not found in {game.csdk}.\nIt compiles textures, models and animations. Set its folder in Settings.")
        if bad := setup_check.trouble("csdk", str(game.csdk), again=True):
            raise ModError(f"The mod can't be built with the CSDK where it is now.\n{bad}")
        self.content = game.csdk / "content/citadel_addons" / ADDON
        self.out = game.csdk / "game/citadel_addons" / ADDON

    def reset(self) -> None:
        for d in (self.content, self.out):
            shutil.rmtree(d, ignore_errors=True)
            try:
                d.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                raise self.locked(exc) from None

    def locked(self, exc: OSError) -> ModError:
        """An error of Windows about the CSDK's folder, with cause, place and a way out."""
        why = setup_check.trouble("csdk", str(self.game.csdk), again=True) or f"Something holds the folder {self.content.parent}. Close other programs that use the CSDK, then build once more.\n({exc.strerror or exc})"
        return disk_full(exc) or ModError(f"The mod can't be built with the CSDK where it is now.\n{why}")

    def clear(self) -> None:
        """Remove this window's folders, and ones a crashed build left more than a day ago."""
        for d in (self.content, self.out):
            shutil.rmtree(d, ignore_errors=True)
            try:
                for old in d.parent.glob("deadlock_modding_studio*"):
                    if time.time() - old.stat().st_mtime > 86400:
                        shutil.rmtree(old, ignore_errors=True)
            except OSError:
                pass

    def run(self, targets: list[str]) -> dict[str, bytes]:
        cmd = [str(self.exe), "-game", str(self.game.csdk / "game/citadel"), "-f"]
        if len(targets) > 60:
            names = self.content / "targets.txt"
            names.write_text("\n".join(str(self.content / t) for t in targets), encoding="utf-8")
            cmd += ["-filelist", str(names)]
        else:
            for t in targets:
                cmd += ["-i", str(self.content / t)]
        for once_more in (True, False):
            try:
                r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=NO_WINDOW, cwd=self.out)
            except OSError as exc:
                raise ModError(f"Windows did not start the CSDK's compiler: {self.exe}\nIf you have an antivirus program, allow the CSDK's folder in it. Or unpack the CSDK once more.\n({exc.strerror or exc})") from None
            compile_words.keep(f"Compiling {', '.join(targets)}", f"{r.stdout}\n{r.stderr}")
            missing = [t for t in targets if not (self.out / compiled_name(t)).exists()]
            lines = [ln.strip() for ln in r.stdout.splitlines() if re.search(r"error|fail|expect|unable|invalid", ln, re.I)]
            if not (missing and once_more and not lines):
                break
        if missing:
            try:
                known = self.names()
            except Exception:  # noqa: BLE001
                known = {}
            raise ModError(compile_words.explain(r.stdout, missing, self.content, known, r.returncode))
        made = {p.relative_to(self.out).as_posix(): p.read_bytes() for p in self.out.rglob("*_c") if p.is_file()}
        wanted = {compiled_name(t) for t in targets}
        return {k: v for k, v in made.items() if k in wanted or k not in self.game.files}


def compiled_name(rel: str) -> str:
    p = Path(rel)
    if p.suffix in (".wav", ".mp3"):
        return p.with_suffix(".vsnd_c").as_posix()
    if p.suffix == ".xml":
        return p.with_suffix(".vxml_c").as_posix()
    return rel + "_c"


def vtex_kv(png: str, fmt: str, mips: bool, srgb: bool = True) -> str:
    space = "srgb" if srgb else "linear"
    return f'''<!-- dmx encoding keyvalues2_noids 1 format vtex 1 -->
"CDmeVtex"
{{
	"m_inputTextureArray" "element_array"
	[
		"CDmeInputTexture"
		{{
			"m_name" "string" "0"
			"m_fileName" "string" "{png}"
			"m_colorSpace" "string" "{space}"
			"m_typeString" "string" "2D"
		}}
	]
	"m_outputTypeString" "string" "2D"
	"m_outputFormat" "string" "{fmt}"
	"m_textureOutputChannelArray" "element_array"
	[
		"CDmeTextureOutputChannel"
		{{
			"m_inputTextureArray" "string_array" [ "0" ]
			"m_srcChannels" "string" "rgba"
			"m_dstChannels" "string" "rgba"
			"m_mipAlgorithm" "CDmeImageProcessor"
			{{
				"m_algorithm" "string" "{'Box' if mips else 'None'}"
				"m_stringArg" "string" ""
				"m_vFloat4Arg" "vector4" "0 0 0 0"
			}}
			"m_outputColorSpace" "string" "{space}"
		}}
	]
	"m_vClamp" "vector3" "0 0 0"
	"m_bNoLod" "bool" "{0 if mips else 1}"
}}
'''


def compile_picture(cc: Compiler, rel: str, im: Image.Image, info: dict[str, Any]) -> dict[str, bytes]:
    """Compile a picture to exactly the given game texture."""
    png = rel[:-5] + ".png"
    (cc.content / png).parent.mkdir(parents=True, exist_ok=True)
    im.save(cc.content / png)
    fmt = info["format"] if info["format"] in ("BGRA8888", "RGBA8888", "DXT1", "DXT5") else "BC7"
    (cc.content / rel).write_text(vtex_kv(png, fmt, info["mips"] > 1), encoding="utf-8")
    return cc.run([rel])


_CODE = hashlib.sha1(b"".join(p.read_bytes() for p in sorted(Path(__file__).parent.glob("*.py")) if p.name in
                              ("modkit.py", "kit_base.py", "kit_vpk.py", "kit_projects.py", "kit_game.py", "kit_pictures.py", "kit_materials.py", "kit_compile.py", "kit_sounds.py", "kit_anims.py", "kit_build.py", "sound_catalog.py", "model_swap.py", "model_base.py", "model_read.py", "model_light.py", "model_fit.py", "model_build.py", "model_parts.py", "part_edit.py", "thinner.py", "cloth.py", "cloth_build.py", "cloth_sim.py", "accessories.py", "surface_print.py", "effects.py", "effect_motion.py", "dmx_mesh.py", "anim_core.py", "rig_engine.py", "extract_abrams_skel.py", "extract_tf2_taunts.py", "taunt_studio_pipeline.py", "import_tf2_taunt.py", "generate_placeholder_taunts.py", "generate_abrams_animgraph.py", "build_vdata_and_audio.py", "taunt_game.py", "taunt_graph.py", "taunt_heroes.py", "taunt_clips.py", "taunt_build.py", "asset_catalog.py", "icon_template.py", "hud.py", "world.py", "drawing.py")
                              ) + (places.PROGRAM / "app/universal_glb.py").read_bytes()).hexdigest()[:8]
