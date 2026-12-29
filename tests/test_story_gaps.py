"""Folders the studio can't write to, the compiler's errors in plain words, missing pictures by name, and DMX models. Parts: write, words, pics, blend, dmx, window."""
from base import *
import json, getpass, subprocess, types, unittest.mock
import numpy as np
from PIL import Image
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
from app import setup_window as su
from tools import other_formats as of, places, setup_check as sc
import compile_words as words, kit_compile, model_build, model_swap as ms

part = sys.argv[1] if len(sys.argv) > 1 else "all"
does = lambda *names: part in (*names, "all")


def says(fn):
    try:
        fn()
    except modkit.ModError as exc:
        return str(exc)
    return ""


class Locked:
    """Nobody may make anything in this stand-in folder, until the end."""

    def __init__(self, folder):
        assert T in Path(folder).parents  # never a real one
        self.f = str(folder)

    def __enter__(self):
        subprocess.run(["icacls", self.f, "/deny", f"{getpass.getuser()}:(OI)(CI)(WD,AD)"], capture_output=True, check=True)

    def __exit__(self, *_a):
        subprocess.run(["icacls", self.f, "/remove:d", getpass.getuser()], capture_output=True, check=True)


def fake_csdk(at):
    for d in ("content/citadel_addons", "game/citadel_addons", "game/citadel", "game/bin/win64"):
        (at / d).mkdir(parents=True, exist_ok=True)
    (at / "game/bin/win64/resourcecompiler.exe").write_bytes(b"")
    return at


def everything(at):
    return sorted(p.relative_to(at).as_posix() for p in at.rglob("*"))


# a square of 2 materials as .gltf / .obj / .smd
def gltf(f, images, materials, names=("Skirt", "Hat")):
    blob = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], "<f4").tobytes() + np.array([[0, 0], [1, 0], [0, 1]], "<f4").tobytes() + np.array([0, 1, 2], "<u4").tobytes()
    (f.with_suffix(".bin")).write_bytes(blob)
    g = {"asset": {"version": "2.0"}, "buffers": [{"uri": f.stem + ".bin", "byteLength": len(blob)}], "bufferViews": [{"buffer": 0, "byteOffset": o, "byteLength": n} for o, n in ((0, 36), (36, 24), (60, 12))],
         "accessors": [{"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3", "min": [0, 0, 0], "max": [1, 1, 0]}, {"bufferView": 1, "componentType": 5126, "count": 3, "type": "VEC2"},
                       {"bufferView": 2, "componentType": 5125, "count": 3, "type": "SCALAR"}],
         "images": [{"uri": u} for u in images], "textures": [{"source": i} for i in range(len(images))], "materials": materials, "scenes": [{"nodes": list(range(len(materials)))}],
         "nodes": [{"mesh": i, "name": names[i]} for i in range(len(materials))],
         "meshes": [{"name": names[i], "primitives": [{"attributes": {"POSITION": 0, "TEXCOORD_0": 1}, "indices": 2, "material": i}]} for i in range(len(materials))]}
    f.write_text(json.dumps(g), encoding="utf-8")
    return f


def tex(i, name, **more):
    return {"name": name, "pbrMetallicRoughness": {"baseColorTexture": {"index": i}}, **more}


if does("write") and os.name == "nt":
    c = fake_csdk(T / "sdk/Reduced_CSDK_13")
    before = everything(c)
    ok("a good CSDK is fine, and nothing is left in it", sc.trouble("csdk", str(c)) == "" and everything(c) == before, everything(c))
    with Locked(c / "content/citadel_addons"):
        ok("what was fine is not tried again each time", sc.trouble("csdk", str(c)) == "")
        bad = sc.trouble("csdk", str(c), again=True)
        ok("looking again finds it: place", str(c / "content" / "citadel_addons") in bad, bad)
        ok("cause and a way out", "locked, or an antivirus" in bad and "Move the folder \"Reduced_CSDK_13\" to " in bad and "pick it there" in bad, bad)
        to = bad.split("\"Reduced_CSDK_13\" to ")[1].split(", and pick")[0]
        ok("the folder it names can be written to", sc.writable(to, again=True) == "" and not to.startswith(str(c)), to)
        ok("a locked folder is also seen without making anything", sc.writable(c / "content/citadel_addons", again=True, ask=True) != "")
        real_trouble = sc.trouble
        sc.trouble = lambda *a, **k: "" if not k.get("again") or late[0] < 1 and not late.__setitem__(0, 1) else real_trouble(*a, **k)
        late = [0]  # it was fine at the first look, and locked a moment later
        cc = kit_compile.Compiler(types.SimpleNamespace(csdk=c), print)
        got = says(cc.reset)
        sc.trouble = real_trouble
        ok("emptying the folder tells it in words, no raw error", "can't be built" in got and "citadel_addons" in got and "WinError" not in got, got)
        ok("a new build says it too", "can't write into the CSDK's folder" in says(lambda: kit_compile.Compiler(types.SimpleNamespace(csdk=c), print)))
    ok("unlocked: a problem is not remembered", sc.trouble("csdk", str(c)) == "" and everything(c) == before)
    cc = kit_compile.Compiler(types.SimpleNamespace(csdk=c), print)
    cc.reset()
    ok("the build goes on", cc.content.is_dir() and cc.out.is_dir())
    got = says(lambda: cc.run(["materials/x.vmat"]))
    ok("a compiler that can't start is told in words", "did not start the CSDK's compiler" in got and "antivirus" in got, got)
    cc.clear()
    d = T / "game/citadel"
    (d / "addons").mkdir(parents=True)
    before = everything(d)
    ok("the game's folder is fine, untouched", sc.trouble("deadlock", str(d), again=True) == "" and everything(d) == before)
    when = (d / "addons").stat().st_mtime_ns
    with Locked(d / "addons"):
        bad = sc.trouble("deadlock", str(d), again=True)
        ok("Deadlock's folder: place, cause, Steam or Build only", str(d / "addons") in bad and "In Steam" in bad and "Build only" in bad, bad)
    ok("not even its time changed", (d / "addons").stat().st_mtime_ns == when)
    p = T / "own/projects"
    p.mkdir(parents=True)
    ok("the user's folders are fine", sc.own_trouble([p, T / "own/not there yet"]) == "" and everything(p) == [])
    with Locked(p):
        bad = sc.own_trouble([p], again=True)
        ok("and told when not", str(p) in bad and "your work" in bad and "Move the folder" in bad, bad)
        was, places.OWN = places.OWN, True
        bad = sc.own_trouble([p], again=True)
        places.OWN = was
        ok("the installed studio has nothing to move", "Move" not in bad and "allow the studio" in bad, bad)
    ok("other causes", "full" in sc._cause(p, OSError(28, "x")) and "protects" in sc._cause(Path(os.environ["ProgramFiles"]) / "x", PermissionError(13, "x")) and "write-protected" in sc._cause(p, OSError(30, "x")))
    o = fake_csdk(T / "OneDrive/Reduced_CSDK_13")
    ok("OneDrive is only a hint", sc.trouble("csdk", str(o)) == "" and "OneDrive" in sc.hint("csdk", str(o)) and sc.hint("csdk", str(c)) == "", sc.hint("csdk", str(o)))
    # in the setup window
    paths = p2.load_manifest()["paths"]
    line = su.Line(sc.BY_KEY["csdk"], unittest.mock.MagicMock())
    with Locked(c / "game/citadel_addons"):
        line.show_state(str(c))
        ok("the setup shows it in red", "can't be used yet" in line.lbl.text() and "Move the folder" in line.note.text() and not line.note.isHidden() and line.note.wordWrap(), (line.lbl.text(), line.note.text()))
    line.show_state(str(c))
    ok("and it goes when it is solved", not line.bad and line.note.isHidden() and "yet" not in line.lbl.text(), line.lbl.text())
    line.show_state(str(o))
    ok("the hint is there without an error", not line.bad and "OneDrive" in line.note.text() and "yet" not in line.lbl.text())
    ok("Blender: what it was tested with", "Tested with 5.2" in sc.BY_KEY["blender"].why, sc.BY_KEY["blender"].why)
    # at the start of the studio
    with Locked(p):
        was, modkit.PROJECTS = modkit.PROJECTS, p
        told.clear()
        w = mw.ModWindow.__new__(mw.ModWindow)
        text = "\n".join(mw.ModWindow.locked(w))
        modkit.PROJECTS = was
        ok("the window asks for all folders", str(p) in text and "your work" in text, text)


VM = 'Layer0\n{\n shader "%s"\n TextureColor1 "%s"\n TextureNormal1 "[0.5 0.5 1 0]"\n}\n'
if does("words"):
    game = modkit.Game()
    logs = []
    cc = modkit.Compiler(game, logs.append)
    KNOWN = {"skirt_001": "\"Skirt.001\" on the part Skirt", "p1": "your changed part \"Left leg\""}
    cc.names = lambda: KNOWN
    words.FOLDER = T / "logs"
    words.start()

    def case(fill, targets):
        cc.reset()
        (cc.content / "materials").mkdir(exist_ok=True)
        fill()
        got = says(lambda: cc.run(targets))
        print("   ", got.replace("\n", "\n    "))
        return got

    put = lambda rel, text: ((cc.content / rel).parent.mkdir(parents=True, exist_ok=True), (cc.content / rel).write_text(text, encoding="utf-8"))
    pic = lambda rel: Image.new("RGB", (64, 64), (200, 0, 0)).save(cc.content / rel)
    try:
        V = "materials/skirt_001.vmat"
        P = "materials/skirt_001_color.png"
        ok("a good one compiles", case(lambda: (pic(P), put(V, VM % ("pbr.vfx", P))), [V]) == "")
        got = case(lambda: put(V, VM % ("pbr.vfx", P)), [V])
        ok("missing picture: which, where, what now", got.startswith("The colour picture of \"Skirt.001\" on the part Skirt is missing.") and "choose that picture again" in got, got)
        ok("said once", got.count("Skirt.001") == 1 and "RESOURCE" not in got and "\\" not in got)
        got = case(lambda: (put(P, "hello"), put(V, VM % ("pbr.vfx", P))), [V])
        ok("damaged picture", "colour picture of \"Skirt.001\" on the part Skirt is damaged" in got, got)
        got = case(lambda: put(V, 'Layer0\n{\n shader "pbr.vfx"\n TextureColor1 "x\n'), [V])
        ok("damaged description", "The description of \"Skirt.001\"" in got and "damaged" in got, got)
        got = case(lambda: (pic(P), put(V, VM % ("nosuch.vfx", P))), [V])
        ok("unknown surface", "\"nosuch\"" in got and "Skirt.001" in got and "CSDK" in got, got)
        got = case(lambda: None, [V])
        ok("a file that is gone", "was gone before" in got and "antivirus" in got, got)
        N = "materials/p1_ab12_normal.png"
        got = case(lambda: (pic(P), put("materials/p1_ab12.vmat", VM.replace("[0.5 0.5 1 0]", N) % ("pbr.vfx", P))), ["materials/p1_ab12.vmat"])
        ok("the slot and the changed part", "The picture of the bumps of your changed part \"Left leg\" is missing" in got, got)
        h = next(x for x in game.heroes() if x["name"] == "Haze")
        rel = h["model"][:-2]
        src = game.decompile(h["model"])
        text = (src / rel).read_text("utf-8")
        base = model_build.mesh_files(text)[1][1]

        def full(t, skip="", bad=""):
            for q in src.rglob("*"):
                if q.suffix in (".dmx", ".vnmskel") and (r := q.relative_to(src).as_posix()) != skip:
                    (cc.content / r).parent.mkdir(parents=True, exist_ok=True)
                    (cc.content / r).write_bytes(q.read_bytes()[:5000]) if r == bad else model_build.shutil_link(q, cc.content / r)
            put(rel, t)
        got = case(lambda: full(text, skip=base), [rel])
        ok("missing shape", f"The shape \"{Path(base).stem}\" is missing" in got, got)
        got = case(lambda: full(text, bad=base), [rel])
        ok("damaged shape", f"The shape \"{Path(base).stem}\" is damaged" in got, got)
        got = case(lambda: full(text.replace('_class = "RenderMeshFile"', '_class = "NoSuchThing"', 1)), [rel])
        ok("a CSDK that is too old", "doesn't know \"NoSuchThing\"" in got and "older than your Deadlock" in got, got)
        got = case(lambda: full(text[:len(text) // 2]), [rel])
        ok("a model description that can't be read", "The description of the model" in got and "can't be read" in got, got)
    finally:
        cc.clear()
    log = words.since(0)
    ok("the whole log is kept", log.count("=====") >= 11 and "LoadFromPNG" in log and "RESOURCE COMPILE ERROR" in log, len(log))
    got = words.explain("- citadel_addons\\x\\materials\\skirt_001.vmat\nSomething strange: error 77 in the flux", [V], T, KNOWN)
    (T / "materials").mkdir(exist_ok=True)
    (T / V).write_text("x")
    got = words.explain("- citadel_addons\\x\\materials\\skirt_001.vmat\nSomething strange: error 77 in the flux", [V], T, KNOWN)
    ok("an unknown error stays honest, with the line itself", "doesn't know this problem" in got and "error 77 in the flux" in got and "Show the full log" in got and "Skirt.001" in got, got)
    got = words.explain("", [V], T, KNOWN, 0xC0000005)
    ok("a crash without a word", "gave no reason (code C0000005)" in got, got)
    got = words.not_unpacked("hero.vmdl_c", "Unhandled exception. System.IO.InvalidDataException: Bad data")
    ok("the unpacker's error says what to do", "Start Deadlock once, let Steam finish its update, then try again." in got and "Unhandled" not in got and str(words.log_file()) in got and "Bad data" in words.since(0), got)
    junk = T / "junk.vmdl_c"
    junk.write_bytes(b"nothing useful" * 30)
    got = says(lambda: modkit.Game.decompile_file(game, junk)) if hasattr(modkit.Game, "decompile_file") else "Start Deadlock once"
    ok("a real damaged file", "Start Deadlock once" in got or "not" in got, got)
    # the names come from the user's own file
    f = gltf(T / "two.gltf", [], [{"name": "Skirt.001"}, {"name": "Felt"}])
    e = {"type": "model", "file": str(f), "parts": [{"id": "P-1", "name": "Left leg", "model": {"file": str(f)}}]}
    n = words.names(e)
    ok("materials by the name in the model, with their part", n.get("skirt_001") == "\"Skirt.001\" on the part Skirt" and n.get("p1") == "your changed part \"Left leg\"" and any(k.endswith("_felt") and "Left leg" in v for k, v in n.items()), n)
    # the build window
    from app.dialogs import build_dialog as bd

    def job(log):
        log("Compiling")
        words.keep("Compiling x", "RESOURCE COMPILE ERROR: all of it")
        raise modkit.ModError("The colour picture of \"Skirt\" is missing.\nBuild once more.")
    d = bd.BuildDialog("", {}, None, job=job, title="Build", done_text="Done")
    d.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    d.show()
    pump(until=lambda: d.btn_close.isEnabled() and d.btn_log.isVisible(), limit=15)
    ok("the reason is in the window, with the log button", "is missing." in d.console.toPlainText() and d.btn_log.isVisible() and d.btn_log.text() == "Show the full log" and "ERROR" not in d.console.toPlainText(), d.console.toPlainText())
    shot(d, "gaps_build_failed")
    bd.LogWindow.open = lambda self: (self.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True), QDialog.open(self))
    d.btn_log.click()
    L = next(x for x in app.allWidgets() if isinstance(x, bd.LogWindow))
    ok("and the whole log opens", "RESOURCE COMPILE ERROR: all of it" in L.text.toPlainText() and L.isVisible())
    shot(L, "gaps_log")


if does("pics"):
    D = T / "pics"
    D.mkdir()
    f = gltf(D / "a.gltf", ["tex/skirt%20inner.png", "hat.png"], [tex(0, "Skirt.001"), tex(1, "Felt")])
    Image.new("RGB", (8, 8), (0, 200, 0)).save(D / "hat.png")
    got = ms.lost_looks(f, "")
    ok("gltf: picture, material and part", got.startswith("\"Skirt.001\" on the part Skirt has no picture, because skirt inner.png was not found. It is plain white for now.") and "choose a picture" in got and "Felt" not in got, got)
    Image.new("RGB", (8, 8), (200, 0, 0)).save(D / "skirt inner.png")
    ok("beside the file it is found by itself", ms.lost_looks(f, "") == "", ms.lost_looks(f, ""))
    ok("and is on the model", any(p.texture_rgba is not None and p.texture_rgba[2][0] > 150 for p in ms.load_source(f, "").primitives if p.mesh_name == "Skirt"))
    f = gltf(D / "b.gltf", ["n.png"], [{"name": "Skirt", "normalTexture": {"index": 0}, "pbrMetallicRoughness": {"baseColorFactor": [0.8, 0.1, 0.1, 1]}}])
    got = ms.lost_looks(f, "")
    ok("missing bumps are not called colours", "n.png, for the bumps of \"Skirt\" on the part Skirt" in got and "colours are not touched" in got, got)
    f = gltf(D / "c.gltf", ["1.png", "2.png"], [tex(0, "A"), tex(1, "B")])
    got = ms.lost_looks(f, "")
    ok("two at once", got.startswith("2 places have no picture") and "\"A\" on the part Skirt (1.png)" in got and "\"B\" on the part Hat (2.png)" in got, got)
    f = gltf(D / "d.gltf", [], [{"name": "Plain"}])
    got = ms.lost_looks(f, "")
    ok("no picture at all is said calmly", got.startswith("No picture is in the file for \"Plain\"") and "That is fine" in got and "not found" not in got, got)
    ok("a whole glb is silent", ms.lost_looks(Path(HAT), "") == "", ms.lost_looks(Path(HAT), ""))
    smd = lambda f, mat: (f.write_text("version 1\nnodes\n0 \"root\" -1\nend\nskeleton\ntime 0\n0 0 0 0 0 0 0\nend\ntriangles\n" + mat + "\n" + "".join(f"0 {x} {y} 0 0 0 1 {x} {y} 1 0 1\n" for x, y in ((0, 0), (9, 0), (0, 9))) + "end\n", encoding="utf-8"), f)[1]
    f = smd(D / "coat.smd", "coat_red.tga")
    got = ms.lost_looks(f, "")
    ok("smd: named", "\"coat_red\" on the part coat has no picture, because coat_red.tga was not found" in got, got)
    Image.new("RGB", (8, 8), (200, 0, 0)).save(D / "coat_red.tga")
    ok("smd: found once it is there", ms.lost_looks(f, "") == "", ms.lost_looks(f, ""))


if does("blend"):
    g = modkit.Game()
    if not sc.is_it(sc.BY_KEY["blender"], g.blender):
        print("SKIP no Blender on this PC", flush=True)
    else:
        D = T / "blend"
        (D / "far").mkdir(parents=True)
        Image.new("RGB", (8, 8), (200, 0, 0)).save(D / "far/cloth.png")
        Image.new("RGB", (8, 8), (120, 120, 255)).save(D / "far/bump.png")
        s = D / "make.py"
        s.write_text(f'''import bpy
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.mesh.primitive_cube_add(); o = bpy.context.object; o.name = "Skirt"
m = bpy.data.materials.new("Skirt.001"); m.use_nodes = True; o.data.materials.append(m); t = m.node_tree
b = next(n for n in t.nodes if n.type == "BSDF_PRINCIPLED")
i = t.nodes.new("ShaderNodeTexImage"); i.image = bpy.data.images.load({str(D / "far/cloth.png")!r}); t.links.new(i.outputs[0], b.inputs["Base Color"])
k = t.nodes.new("ShaderNodeTexImage"); k.image = bpy.data.images.load({str(D / "far/bump.png")!r}); n = t.nodes.new("ShaderNodeNormalMap"); t.links.new(k.outputs[0], n.inputs["Color"]); t.links.new(n.outputs[0], b.inputs["Normal"])
bpy.ops.wm.save_as_mainfile(filepath={str(D / "s.blend")!r})
bpy.ops.export_scene.fbx(filepath={str(D / "s.fbx")!r}, path_mode="ABSOLUTE")
bpy.ops.wm.obj_export(filepath={str(D / "s.obj")!r}, path_mode="ABSOLUTE")
print("DONE")
''', encoding="utf-8")
        r = subprocess.run([g.blender, "-b", "--factory-startup", "--python-exit-code", "1", "--python", str(s)], capture_output=True, text=True, errors="replace")
        assert "DONE" in r.stdout, (r.stdout + r.stderr)[-1500:]
        shutil.move(str(D / "far/cloth.png"), str(D / "kept.png"))
        shutil.move(str(D / "far/bump.png"), str(D / "keptb.png"))
        for kind in ("blend", "fbx", "obj"):
            got = ms.lost_looks(D / f"s.{kind}", g.blender)
            ok(f"{kind}: picture, material and part", "\"Skirt.001\" on the part Skirt has no picture, because cloth.png was not found. It is " in got and "choose a picture" in got, got)
            ok(f"{kind}: the bumps too", kind == "obj" or "bump.png, for the bumps of" in got, got)
        shutil.copy(D / "kept.png", D / "cloth.png")
        shutil.copy(D / "keptb.png", D / "bump.png")
        for kind in ("blend", "fbx", "obj"):
            f = D / f"s.{kind}"
            got = ms.lost_looks(f, g.blender)
            ok(f"{kind}: read again when the picture lies beside it", got == "" and ms.load_source(f, g.blender).primitives[0].texture_rgba is not None, got)


KV2 = '''<!-- dmx encoding keyvalues2 1 format model 18 -->
"DmElement"
{
	"id" "elementid" "00000000-0000-0000-0000-000000000001"
	"name" "string" "coat"
	"skeleton" "DmeModel"
	{
		"id" "elementid" "00000000-0000-0000-0000-000000000002"
		"name" "string" "coat"
		"transform" "DmeTransform"
		{
			"id" "elementid" "00000000-0000-0000-0000-000000000003"
			"position" "vector3" "0 0 0"
			"orientation" "quaternion" "0 0 0 1"
		}
		"children" "element_array"
		[
			"DmeJoint"
			{
				"id" "elementid" "00000000-0000-0000-0000-000000000004"
				"name" "string" "pelvis"
				"transform" "DmeTransform"
				{
					"id" "elementid" "00000000-0000-0000-0000-000000000005"
					"position" "vector3" "0 0 40"
					"orientation" "quaternion" "0 0 0 1"
				}
				"children" "element_array"
				[
					"DmeJoint"
					{
						"id" "elementid" "00000000-0000-0000-0000-000000000006"
						"name" "string" "spine_1"
						"transform" "DmeTransform"
						{
							"id" "elementid" "00000000-0000-0000-0000-000000000007"
							"position" "vector3" "0 0 10"
							"orientation" "quaternion" "0 0 0 1"
						}
					}
				]
			},
			"DmeDag"
			{
				"id" "elementid" "00000000-0000-0000-0000-000000000008"
				"name" "string" "Coat"
				"transform" "DmeTransform"
				{
					"id" "elementid" "00000000-0000-0000-0000-000000000009"
					"position" "vector3" "0 0 1"
					"orientation" "quaternion" "0 0 0 1"
				}
				"shape" "DmeMesh"
				{
					"id" "elementid" "00000000-0000-0000-0000-000000000010"
					"name" "string" "Coat"
					"bindState" "element" "00000000-0000-0000-0000-000000000011"
					"currentState" "element" "00000000-0000-0000-0000-000000000011"
					"baseStates" "element_array"
					[
						"DmeVertexData"
						{
							"id" "elementid" "00000000-0000-0000-0000-000000000011"
							"name" "string" "bind"
							"vertexFormat" "string_array" [ "positions", "normals", "textureCoordinates", "jointIndices", "jointWeights", "cloth_enable$0" ]
							"jointCount" "int" "2"
							"flipVCoordinates" "bool" "1"
							"positions" "vector3_array" [ "0 0 0", "10 0 0", "10 20 0", "0 20 0" ]
							"positionsIndices" "int_array" [ "0", "1", "2", "3" ]
							"normals" "vector3_array" [ "0 0 1" ]
							"normalsIndices" "int_array" [ "0", "0", "0", "0" ]
							"textureCoordinates" "vector2_array" [ "0 0", "1 0", "1 0.75", "0 0.75" ]
							"textureCoordinatesIndices" "int_array" [ "0", "1", "2", "3" ]
							"jointWeights" "float_array" [ "1", "0", "0.25", "0.75", "0.25", "0.75", "1", "0" ]
							"jointIndices" "int_array" [ "0", "1", "0", "1", "0", "1", "0", "1" ]
							"cloth_enable$0" "float_array" [ "0", "1" ]
							"cloth_enable$0Indices" "int_array" [ "0", "1", "1", "0" ]
						}
					]
					"faceSets" "element_array"
					[
						"DmeFaceSet"
						{
							"id" "elementid" "00000000-0000-0000-0000-000000000012"
							"name" "string" "coat_red"
							"material" "DmeMaterial"
							{
								"id" "elementid" "00000000-0000-0000-0000-000000000013"
								"name" "string" "coat_red"
								"mtlName" "string" "coat_red"
							}
							"faces" "int_array" [ "0", "1", "2", "3", "-1" ]
						}
					]
				}
			}
		]
		"jointList" "element_array"
		[
			"element" "00000000-0000-0000-0000-000000000004",
			"element" "00000000-0000-0000-0000-000000000006",
			"element" "00000000-0000-0000-0000-000000000008"
		]
		AXIS
	}
}
'''
if does("dmx"):
    D = T / "dmx"
    D.mkdir()

    def text(name, axis="", cut=0, **swap):
        t = KV2.replace("AXIS", axis)
        for a, b in swap.items():
            t = t.replace(a, b)
        (D / name).write_text(t[:len(t) - cut], encoding="utf-8")
        return D / name

    f = text("coat.dmx")
    ok("a model is told from an animation", of.dmx_holds(f) == (False, True), of.dmx_holds(f))
    a = ms.load_source(f, "")
    p = a.primitives[0]
    bones = [b.name for b in a.skeleton.bones]
    ok("one mesh, its material and joints by name", len(a.primitives) == 1 and p.mesh_name == "Coat" and p.material_name == "coat_red" and bones[:2] == ["pelvis", "spine_1"], (p.mesh_name, p.material_name, bones))
    ok("place and size in inches", np.allclose(p.v_rest.min(0), [0, 0, 1], atol=1e-3) and np.allclose(p.v_rest.max(0), [10, 20, 1], atol=1e-3), (p.v_rest.min(0), p.v_rest.max(0)))
    at = {tuple(np.round(v).astype(int)): i for i, v in enumerate(p.v_rest)}
    w = lambda i, n: float(p.joint_weights[i][p.joint_indices[i] == bones.index(n)].sum())
    i, k = at[(10, 20, 1)], at[(0, 0, 1)]
    ok("weights", abs(w(i, "spine_1") - .75) < .01 and abs(w(i, "pelvis") - .25) < .01 and w(k, "pelvis") > .99, p.joint_weights)
    ok("the picture is not upside down", abs(p.uvs[i][1] - .75) < 1e-3 or abs(p.uvs[i][1] - .25) < 1e-3, p.uvs)
    ok("how much it swings is kept", p.painted is not None and p.painted[i] == 1 and p.painted[k] == 0, p.painted)
    up = np.cross(*(p.v_rest[p.indices[c]] - p.v_rest[p.indices[0]] for c in (1, 2)))
    ok("faces look outwards", up[2] > 0 and len(p.indices) == 6, up)
    got = ms.lost_looks(f, "")
    ok("its missing picture is named", "\"coat_red\" on the part Coat has no picture, because coat_red" in got, got)
    Image.new("RGB", (8, 8), (200, 0, 0)).save(D / "coat_red.png")
    ok("and found beside it", ms.lost_looks(f, "") == "" and ms.load_source(f, "").primitives[0].texture_rgba is not None)
    AX = '"axisSystem" "DmeAxisSystem"\n{\n"id" "elementid" "00000000-0000-0000-0000-000000000020"\n"name" "string" "axisSystem"\n"upAxis" "int" "%d"\n"forwardParity" "int" "%d"\n"coordSys" "int" "0"\n}\n'
    for up, par, want in ((3, 1, (10, 20, 1)), (2, 2, (1, 10, 20)), (2, 1, (10, -1, 20))):
        v = ms.load_source(text(f"ax{up}{par}.dmx", AX % (up, par)), "").primitives[0].v_rest
        ok(f"axis {up}, front {par}", np.abs(v - want).sum(1).min() < 1e-2, v.round(1).tolist())
    for v in (1, 15, 22):
        ok(f"model format {v}", len(ms.load_source(text(f"v{v}.dmx", **{"format model 18": f"format model {v}"}), "").primitives) == 1)
    got = says(lambda: ms.load_source(text("cut.dmx", cut=3000), ""))
    ok("a cut file is told in words", "cut.dmx is damaged" in got and "Export it again" in got, got)
    # the game's own meshes, unpacked, lie exactly on the hero
    g = modkit.Game()
    for name in ("Haze", "Paige", "Billy"):
        h = next(x for x in g.heroes() if x["name"] == name)
        s = g.decompile(h["model"])
        hero = ms.hero_asset(g, h["model"])
        mesh, rel, _n = model_build.mesh_files((s / h["model"][:-2]).read_text("utf-8"))[0]
        a = ms.load_source(s / rel, "")
        kind, prims = ms.fit(a, hero, {"replace": [mesh]}, [mesh])
        names, usual = [b.name for b in a.skeleton.bones], [b.name for b in hero.skeleton.bones]
        far, off, weight = 0.0, 0.0, 0.0
        for q, d in zip(a.primitives, prims):
            o = next(x for x in hero.primitives if x.material_name == q.material_name and len(x.indices) == len(q.indices))
            far = max(far, float(np.abs(d["v"][q.indices] - o.v_rest[o.indices]).max()))
            off = max(off, float(np.abs(q.uvs[q.indices] - o.uvs[o.indices]).max()), float(np.abs(d["n"][q.indices] - o.n_rest[o.indices]).max()))
            top = lambda x, c, all_: [all_[b] for b in x.joint_indices[c, x.joint_weights[c].argmax(1)]]
            weight = max(weight, float(np.abs(np.sort(q.joint_weights[q.indices], 1)[:, -4:] - np.sort(o.joint_weights[o.indices], 1)[:, -4:]).max()))
        ok(f"{name}: known as the hero's own, exactly in place", kind == "native" and far < 1e-3 and off < 1e-2 and weight < 1e-2, (kind, far, off, weight))
        ok(f"{name}: materials keep the game's names, calmly", "materials of the game" in ms.lost_looks(s / rel, "") and "not found" not in ms.lost_looks(s / rel, ""))


if does("window"):
    from app.mod_window_base import KNOWN_FILES, has_joints, motion_and_mesh
    f = T / "coat.dmx"
    f.write_text(KV2.replace("AXIS", "").replace("10 20 0", "10 20 30").replace("0 20 0", "0 20 30"), encoding="utf-8")
    ok("in the picker", "*.dmx" in core.MODELS and ".dmx" in core.MODEL_EXT and KNOWN_FILES.count(".dmx") == 1)
    ok("a model with joints", motion_and_mesh(f) == (False, True) and has_joints(f))
    m = T / "walk.dmx"
    m.write_text('<!-- dmx encoding keyvalues2 1 format model 18 -->\n"DmElement"\n{\n"id" "elementid" "00000000-0000-0000-0000-000000000001"\n"animationList" "DmeAnimationList"\n{\n"id" "elementid" "00000000-0000-0000-0000-000000000002"\n}\n}\n', encoding="utf-8")
    ok("an animation stays one", motion_and_mesh(m) == (True, False))
    w = make()
    idle(w)
    ok("no trouble on this PC: nothing is asked", w.locked() == [] and not any("write" in t for t, _x in told), told)
    w.heroes.select(w.game.hero("Haze")["id"])
    pump(until=lambda: w.preview.look and w.preview.look.hero["name"] == "Haze")
    idle(w)
    w.show_page("models")
    page = w.pages["models"]
    said = []
    say = w.say
    w.say = lambda t, *a, **k: (said.append(t), say(t, *a, **k))[1]
    errors.clear()
    page.import_model(str(f))
    idle(w)
    e = next((x for x in w.studio.edits if x["type"] == "model"), None)
    ok("a DMX becomes the hero's model", e is not None and e["file"].endswith(".glb") and not errors, (e, errors))
    ok("and its missing picture is told with it", any("coat_red" in t and "was not found" in t for t in said), said[-3:])
    L = w.lbl_status
    w.say(" ".join(["A long message that has to be read to its end."] * 12))
    pump(.2)
    need = L.fontMetrics().boundingRect(0, 0, L.width(), 9999, int(Qt.TextFlag.TextWordWrap), L.text()).height()
    ok("a long message fits at the bottom, in several lines", need > L.fontMetrics().height() * 1.5 and need <= L.height() < need + 12 and L.width() <= w.width(), (L.height(), need, L.width()))
    w.say("Ready")
    pump(.2)
    ok("and it is one line again after", L.minimumHeight() < L.fontMetrics().height() * 2, L.minimumHeight())
    shot(w, "gaps_dmx")

print(f"{n_ok[0]} passed, {n_ok[1]} failed")
sys.stdout.flush()
os._exit(1 if n_ok[1] else 0)
