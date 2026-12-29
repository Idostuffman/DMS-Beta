"""PCs that are not like this one: no CSDK yet, and a user name with letters like ü."""
import os, sys, shutil, tempfile
from pathlib import Path
R = Path(__file__).resolve().parents[1]
T = Path(tempfile.mkdtemp(prefix="dms_other_"))
home = T / "Müller Łukasz Иван"
home.mkdir()
os.environ["DMS_HOME"] = str(home / "home")
os.environ["TEMP"] = os.environ["TMP"] = tempfile.tempdir = str(home)
sys.path[:0] = [str(R), str(R / "tools")]
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
import build_vdata_and_audio
import extract_abrams_skel
import modkit
from tools import places, setup_check
from tools import taunt_studio_pipeline as pipe


def ok(name, good, more=""):
    print("PASS" if good else "FAIL", name, "" if good else more)


m = pipe.load_manifest()
csdk = m["paths"]["csdk_root_dir"]
m["paths"]["csdk_root_dir"] = str(T / "no csdk")
pipe.save_manifest(m)
g = modkit.Game()
heroes = g.heroes()
ok("heroes without the CSDK", len(heroes) > 35, len(heroes))
h = next(x for x in heroes if x["id"] == "hero_atlas")
skel = next(f for f in g.files if f.endswith("heroes_wip/abrams/abrams.vnmskel_c"))
bones = modkit.parse_skeleton(g, g.loose(skel))
ok("a skeleton without the CSDK", len(bones) > 60 and bones[0]["name"], len(bones))
out = g.decompile(next(f for f in g.files if f.startswith(h["folder"]) and f.endswith(".vmat_c")))
ok("a material is unpacked, into a short folder", any(out.rglob("*.vmat")) and len(out.name) == 12, out)
try:
    modkit.Compiler(g, print); ok("a build says that the CSDK is missing", False)
except modkit.ModError as exc:
    ok("a build says that the CSDK is missing", "CSDK was not found" in str(exc))
m["paths"]["csdk_root_dir"] = csdk
pipe.save_manifest(m)
if csdk:
    pipe._apply_path_overrides(m)
    ok("the CSDK reads files of a user with such a name", build_vdata_and_audio.dump_data_block("scripts/heroes.vdata_c").strip().startswith("{"))
    extract_abrams_skel.main()
    ok("also for taunts", (places.HOME / "content/models/heroes_wip/abrams/abrams.vnmskel").is_file())
ok("a CSDK in such a folder is refused with words", "C:\\Modding" in setup_check.trouble("csdk", str(home)) and not setup_check.trouble("csdk", r"C:\Modding\Reduced_CSDK_13") and not setup_check.trouble("blender", str(home)))
shutil.rmtree(T, ignore_errors=True)
