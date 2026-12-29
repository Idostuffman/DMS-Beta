"""Where files go: beside the program when started from its source folder, all of it in the user's own folder otherwise."""
import json, os, subprocess, sys, tempfile, shutil
from pathlib import Path
R = Path(__file__).resolve().parents[1]
CODE = """import sys, json; sys.path[:0] = [r'%s', r'%s']
import modkit, hud
from PySide6.QtWidgets import QApplication
a = QApplication([])
from app import blender_window, mod_core, recovery, scene_graph, setup_window
from tools import places, asset_catalog, build_mod, extract_abrams_skel, extract_game_model, rig_engine, generate_placeholder_taunts as g, taunt_studio_pipeline as p
print(json.dumps({k: str(v) for k, v in dict(projects=modkit.PROJECTS, imports=modkit.IMPORTS, cache=modkit.CACHE, assets=asset_catalog.ASSETS_CACHE_DIR, content=build_mod.CONTENT_DIR, dist=build_mod.DIST_DIR,
  glb=extract_game_model.CACHE_DIR, skel=rig_engine.SKEL_JSON, blender=blender_window.FOLDER, skel3=g.SKEL_JSON, clips=g.CLIPS_DIR, manifest=p.MANIFEST_PATH, last=mod_core.LAST_PROJECT, setup=setup_window._flag(),
  recovery=recovery.FOLDER, laugh=scene_graph._LAUGH_CACHE_PATH).items()}))
""" % (R, R / "tools")


def ask(home=""):
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    env.pop("DMS_HOME", None)
    if home:
        env["DMS_HOME"] = str(home)
    r = subprocess.run([sys.executable, "-c", CODE], capture_output=True, text=True, encoding="utf-8", env=env)
    return {k: Path(v) for k, v in json.loads(r.stdout.splitlines()[-1]).items()} if r.returncode == 0 else {"error": r.stderr[-900:]}


def ok(name, good, more=""):
    print("PASS" if good else "FAIL", name, "" if good else more)


a = ask()
want = {"projects": "projects", "imports": "imports", "cache": "tools/cache/modkit", "assets": "tools/cache/assets", "content": "content", "dist": "dist", "glb": "tools/cache", "skel": "tools/abrams_skeleton.json",
        "manifest": "taunts_manifest.json", "last": "tools/cache/modkit/last_project.txt", "setup": "tools/cache/modkit/setup.json", "recovery": "projects/recovery"}
ok("from the source folder all is where it was", all(a.get(k) == R / v for k, v in want.items()), a)
home = (Path(tempfile.mkdtemp(prefix="dms_places_")) / "home").resolve()
b = ask(home)
out = {k: v for k, v in b.items() if home not in Path(v).parents}
ok("with a folder of its own nothing goes beside the program", not out and len(b) == 16, out or len(b))
import getpass
me = {getpass.getuser().lower()} - {"user", "admin", "test"}
hits = [str(f.relative_to(R)) for d in ("app", "tools") for f in (R / d).rglob("*.py") if "cache" not in f.parts and any(m in f.read_text(encoding="utf-8").lower() for m in me)]
ok("no personal path in the code", not hits, hits)
shutil.rmtree(home.parent, ignore_errors=True)
