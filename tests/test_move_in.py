"""Bringing the mods of an older studio folder into an installed one: only copies, nothing lost, nothing overwritten."""
import json, os, shutil, sys, tempfile
from pathlib import Path
R = Path(__file__).resolve().parents[1]
T = Path(tempfile.mkdtemp(prefix="dms_move_"))
os.environ["DMS_HOME"] = str(T / "home")
sys.path[:0] = [str(R), str(R / "tools")]
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
import modkit
from app.recovery import Lock
from tools import move_in, places
from tools import taunt_studio_pipeline as pipe


def ok(name, good, more=""):
    print("PASS" if good else "FAIL", name, "" if good else more)


def put(p, text):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def listing(p):
    return {f.relative_to(p).as_posix(): f.read_bytes() for f in p.rglob("*") if f.is_file()}


old, home = T / "old one", places.HOME
ok("the folders are apart", home == (T / "home").resolve() and modkit.PROJECTS == home / "projects" and pipe.MANIFEST_PATH.parent == home and places.SKELETON.is_file(), home)
put(old / "DeadlockTauntStudio.pyw", "x")
put(old / "projects/A.json", json.dumps({"name": "A", "edits": [{"textures": {"color": "imports/mods/pic.png"}}]}))
put(old / "projects/B.json", json.dumps({"name": "B", "edits": []}))
put(old / "projects/broken.json", "{not json")
put(old / "imports/mods/pic.png", "old picture")
put(old / "imports/mods/same.png", "same")
paths = {k: "" for k in pipe.default_manifest()["paths"]}
put(old / "taunts_manifest.json", json.dumps({"version": 1, "vpk_slot": 61, "paths": paths, "taunts": [{"id": "wave", "title": "Wave"}]}))
put(old / "tools/cache/modkit/last_project.txt", str(old / "projects/B.json"))
put(old / "tools/cache/modkit/setup.json", "{}")
put(old / "tools/cache/modkit/blender_panel.json", "{}")
before = listing(old)

ok("a studio is known", move_in.is_studio(old) and not move_in.is_studio(T) and not move_in.is_studio(places.PROGRAM))
lock = Lock(old / "tools/cache/studio.lock")
lock.take()
try:
    move_in.bring(old); ok("an open studio is refused", False)
except modkit.ModError as exc:
    ok("an open studio is refused", "still open" in str(exc), exc)
lock.release()

put(home / "projects/A.json", json.dumps({"name": "mine"}))
put(home / "imports/mods/pic.png", "my picture")
put(home / "imports/mods/same.png", "same")
real = move_in._sum
move_in._sum = lambda f: real(f) + ("x" if ".moving_" in str(f) else "")
was = listing(home)
try:
    move_in.bring(old); ok("a bad copy stops it", False)
except modkit.ModError as exc:
    ok("a bad copy stops it and changes nothing", "without a mistake" in str(exc) and listing(home) == was, exc)
move_in._sum = real
got = move_in.bring(old)
ok("counts", got["mods"] == 3 and got["taunts"] == 1, got)
ok("the old folder is untouched", listing(old) == before)
ok("mine stay", json.loads((home / "projects/A.json").read_text())["name"] == "mine" and (home / "imports/mods/pic.png").read_text() == "my picture")
a = json.loads((home / "projects/A (older).json").read_text())
ok("theirs beside it, with their own picture", a["name"] == "A" and modkit.import_path(a["edits"][0]["textures"]["color"]).read_text() == "old picture", a)
ok("a damaged one comes along as it is", (home / "projects/broken.json").read_text() == "{not json")
ok("the taunt and the slot", pipe.load_manifest()["taunts"][0]["id"] == "wave" and pipe.load_manifest()["vpk_slot"] == 61)
ok("last mod and settings", Path((places.STATE / "last_project.txt").read_text()) == home / "projects/B.json" and (places.STATE / "setup.json").is_file() and (places.STATE / "blender_panel.json").is_file())
ok("asked only once, nothing left over", move_in.done_file().is_file() and not list(home.glob(".moving_*")))
again = move_in.bring(old)
ok("a second time brings no copies of what is here", not any(again.values()), (again, sorted(p.name for p in (home / "projects").iterdir())))

# --- everything that is not a project, and names that meet ---
old2 = T / "second"
for name, text in {"DeadlockTauntStudio.pyw": "x", "my_taunt.dts": '{"file": "imports/mods/pic.png"}', "scenes/x.dts": "{}", "projects/B.json": "theirs", "projects/B (older).json": "theirs too", "taunts_manifest.json": "{bad",
                   "imports/mods/pic.png": "third picture", "imports/accessories/list.json": '[{"key": "o", "file": "o.glb"}, {"key": "n", "file": "theirs.glb"}]', "imports/accessories/o.glb": "o",
                   "imports/blender/Abrams.blend": "their blend", "imports/blender/files.json": '{"Abrams.blend": {"hero": "theirs"}}', "imports/mod_library.json": '{"names": {"a": "A", "b": "B"}}'}.items():
    put(old2 / name, text)
put(old2 / "projects/recovery/scene_1.json", json.dumps({"scene": {}, "path": str(old2 / "my_taunt.dts")}))
put(home / "imports/accessories/list.json", '[{"key": "n", "file": "mine.glb"}]')
put(home / "imports/blender/Abrams.blend", "my blend")
put(home / "imports/blender/files.json", '{"Abrams.blend": {"hero": "mine"}}')
put(home / "imports/mod_library.json", '{"names": {"a": "My A"}}')
(home / ".moving_dead").mkdir()
os.chmod(old2 / "my_taunt.dts", 0o444)
was = listing(old2)
got = move_in.bring(old2)
load = lambda n: json.loads((home / n).read_text(encoding="utf-8"))
ok("saved animations come along and can be saved again", got["scenes"] == 1 and got["left"] == 1 and os.access(home / "my_taunt.dts", os.W_OK) and modkit.import_path(load("my_taunt.dts")["file"]).read_text() == "third picture", got)
texts = sorted((home / "projects" / n).read_text() for n in os.listdir(home / "projects") if n.startswith("B "))
ok("two that want the same name are both there", "theirs" in texts and "theirs too" in texts, texts)
ok("the lists are joined and mine wins", load("imports/accessories/list.json") == [{"key": "n", "file": "mine.glb"}, {"key": "o", "file": "o.glb"}] and load("imports/mod_library.json") == {"names": {"a": "My A", "b": "B"}}
   and load("imports/blender/files.json") == {"Abrams.blend": {"hero": "mine"}, "Abrams (older).blend": {"hero": "theirs"}} and (home / "imports/blender/Abrams (older).blend").read_text() == "their blend", load("imports/blender/files.json"))
ok("a rescued animation points to its place here", Path(load("projects/recovery/scene_1.json")["path"]) == home / "my_taunt.dts")
ok("a damaged list of taunts is told and kept", got["damaged"] and (home / "taunts_manifest (older, damaged).json").read_text() == "{bad")
ok("nothing changed there, nothing left over here", listing(old2) == was and not list(home.glob(".moving_*")))
put(old2 / "projects/New.json", "{}")
real, n = modkit.move_into_place, [0]
def once(a, b):
    n[0] += 1
    raise OSError("test")
modkit.move_into_place = once
try:
    move_in.bring(old2)
except modkit.ModError:
    pass
modkit.move_into_place = real
ok("a break in the middle is known", move_in.unfinished() == old2 and n[0] == 1)
move_in.bring(old2)
ok("and is over after the next time", move_in.unfinished() is None and (home / "projects/New.json").is_file())
only = T / "only taunts"
put(only / "DeadlockTauntStudio.pyw", "x"); (only / "projects").mkdir()
ok("an unused studio has nothing", not move_in.has_things(only))
put(only / "taunts_manifest.json", json.dumps({"paths": {}, "taunts": [{"id": "laugh"}, {"id": "wave"}]}))
ok("one with only taunts counts", move_in.has_things(only))
os.chmod(old2 / "my_taunt.dts", 0o666)
shutil.rmtree(T, ignore_errors=True)
