"""The camera of a taunt, how soon a change is on disk, and what is in a compressed Blender file"""
from base import *
import json, subprocess
from where import need
from app import mod_window_base as mwb, taunts as TA
w=make((1280,800)); idle(w); st,ta=w.studio,w.pages["taunts"]
# camera
w.show_page("taunts"); ok("off with nothing picked",not ta.camera.isEnabled())
ta.list.setCurrentRow(1); tid=ta._chosen(); ok("shows the taunt's own",ta.camera.isEnabled() and ta.camera.value()==75,ta.camera.value())
st.project["include_taunts"]=True; before=modkit.state_of(st.project)
ta.camera.setValue(160); ta.camera.edit_finished.emit(); get=lambda i:next(t for t in p2.load_manifest()["taunts"] if t["id"]==i)
other=next(t["id"] for t in p2.load_manifest()["taunts"] if t["id"]!=tid)
ok("stored for this one only",get(tid)["camera_distance"]==160 and get(other).get("camera_distance",75)==75); ok("the mod counts as changed",modkit.state_of(st.project)!=before)
ta.list.setCurrentRow(0); ok("the other keeps its own",ta.camera.value()==75); ta.list.setCurrentRow(1); ok("and back",ta.camera.value()==160)
ta._edit(); E=w.editor; E._changed(); E._save_taunt(); ok("stays when the motion is edited",get(tid)["camera_distance"]==160)
ok("into the game's file","m_flSpringTarget = 160.0" in p2._cam_block(get(tid)["camera_distance"])); w.show_page("taunts"); pump(.2); shot(w,"open_camera")
# saving
p=T/"projects"/"soon.json"; st.start(modkit.new_project("Soon"),p); st.save()
def on_disk(): return len(json.loads(p.read_text(encoding="utf-8"))["edits"])
t0=time.time(); st.put({"type":"material","path":"a.vmat","color":{"hue":30.0}}); pump(until=lambda:on_disk()==1,limit=5); took=time.time()-t0; ok("on disk at once",took<.5,f"{took:.2f} s")
t0=time.time(); seen=None
for i in range(40):
    st.put({"type":"material","path":f"b{i}.vmat","color":{"hue":30.0}}); pump(.05)
    if seen is None and on_disk()>1: seen=time.time()-t0
ok("also while changes keep coming",seen is not None and seen<1,seen); pump(.4); ok("all of them",on_disk()==41 and not st.dirty,on_disk())
# compressed .blend
bl=w.game.blender; need("Blender",bl and Path(bl).exists())
code="""import bpy,sys
o=bpy.context.scene.objects
for x in list(o): bpy.data.objects.remove(x)
def save(n): bpy.ops.wm.save_as_mainfile(filepath=sys.argv[-1]+'/'+n+'.blend',compress=True)
bpy.ops.mesh.primitive_cube_add(); save('solid')
bpy.data.objects.remove(bpy.context.object); [bpy.data.meshes.remove(m) for m in list(bpy.data.meshes)]
bpy.ops.object.armature_add(); a=bpy.context.object; a.keyframe_insert('location',frame=1); a.location.x=2; a.keyframe_insert('location',frame=20); save('moves')
"""
subprocess.run([bl,"-b","--factory-startup","--python-expr",code,"--",str(T)],capture_output=True,timeout=60)
import model_swap
for n,want,j in (("solid",(False,True),False),("moves",(True,False),True)):
    f=T/f"{n}.blend"; t0=time.time(); got=mwb.motion_and_mesh(f,bl); ok(f"compressed {n}",f.read_bytes()[:4]==b"\x28\xb5\x2f\xfd" and got==want and mwb.has_joints(f,bl)==j,(got,f"{time.time()-t0:.2f} s"))
ok("without Blender it can't be told",model_swap.blend_holds(T/"solid.blend") is None)
bad=T/"bad.blend"; bad.write_bytes((T/"solid.blend").read_bytes()[:200]); ok("a cut-off one is no crash",model_swap.blend_holds(bad,bl) is None)
if w.editor: w.editor.scene_saved=True
ok("no errors",not errors,errors); print(f"{n_ok[0]} passed, {n_ok[1]} failed"); sys.stdout.flush(); os._exit(0)
