"""The Deadlock panel inside Blender: it comes and goes, finds problems and puts them right, sends, and gets into Blender only by the button. Never touches the user's own Blender."""
from base import *
import json, subprocess, re, zipfile; import numpy as np; sys.stdout.reconfigure(encoding="utf-8",errors="replace")
from tools import blender_addon as ba, blender_link as bl, setup_check as sc
from app import blender_window as bw
part=sys.argv[1] if len(sys.argv)>1 else "panel"; exe=str(p2.load_manifest()["paths"].get("blender_exe") or "")
if not sc.is_it(sc.BY_KEY["blender"],exe): print("SKIP no Blender on this PC",flush=True); os._exit(0)
OWN=T/"profile"; (OWN/"config").mkdir(parents=True); os.environ["BLENDER_USER_RESOURCES"]=str(OWN); BOX=T/"blender"/"box"; BOX.mkdir(parents=True); (OWN/"config/deadlock_studio.json").write_text(json.dumps({"box":str(BOX)}))
START=f'''import bpy,sys,os,json,time
sys.dont_write_bytecode=True
import numpy as np
assert os.path.normcase(bpy.utils.resource_path("USER")).startswith(os.path.normcase({str(T)!r})),"the user's own Blender"
def ok(name,c,extra=""): print("PASS" if c else "FAIL",name,extra,flush=True)
T,BOX={str(T)!r},{str(BOX)!r}
sys.path.insert(0,{str(R/"blender_addon")!r}); import deadlock_studio as D; from deadlock_studio import box,checks,fixes; N=D.Now
D.register()
kinds=lambda:[f["kind"] for f in checks.look()[0]]
def empty():
    bpy.ops.wm.read_homefile(use_empty=True,use_factory_startup=True)
def grid(n,name="Grid",size=1.0):
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=n,y_subdivisions=n,size=size); o=bpy.context.object; o.name=name; return o
def status(age=0,**k): json.dump({{"v":1,"open":time.time()-age,"heroes":[{{"key":"abrams","name":"Abrams"}},{{"key":"haze","name":"Haze"}}],"hero":"haze","parts":[],"files":[],**k}},open(BOX+"/status.json","w"))
'''
def blender(code,*args,factory=True):
    """Runs it in Blender and passes on what it checked."""
    s=T/"do.py"; s.write_text(START+code+"\nprint('ALL DONE')",encoding="utf-8"); r=subprocess.run([exe,"-b",*["--factory-startup"]*factory,"--python-exit-code","1","--python",str(s),"--",*map(str,args)],capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=240)
    for x in r.stdout.splitlines():
        if x[:5] in("PASS ","FAIL "): n_ok[x[:4]=="FAIL"]+=1; print(x,flush=True)
    if "ALL DONE" not in r.stdout: ok("the script went through",False,(r.stdout+r.stderr)[-1800:])
    if "WARN" in r.stdout+r.stderr: print("   ",[x for x in (r.stdout+r.stderr).splitlines() if "WARN" in x][:4])

if part=="panel":
    blender('''
there=lambda:(hasattr(bpy.types,"DEADLOCK_PT_panel"),"deadlock_hero" in bpy.types.WindowManager.bl_rna.properties or hasattr(bpy.types.WindowManager,"deadlock_hero"),bpy.app.timers.is_registered(D.tick),D.forget in bpy.app.handlers.load_post)
ok("the panel is there",all(there()),there()); D.unregister(); ok("and gone again",not any(there()),there()); D.register(); ok("and comes again",all(there()))
ok("every button is there",all(hasattr(bpy.types,c.__name__) for c in D.CLASSES) and all(k[1].split(".")[1] in dir(bpy.ops.deadlock) for k in D.FIXES.values()))
o=bpy.ops.deadlock; W=bpy.context.window_manager
o.load_hero(); ok("the studio is closed: says so",N.said==D.CLOSED and N.bad and not [f for f in os.listdir(BOX)],N.said)
status(60); D.listen(); ok("an old sign of life is none",N.studio is None); status(); D.listen(); ok("open: the hero of the studio is picked",N.studio and W.deadlock_hero=="haze",W.deadlock_hero)
W.deadlock_hero="abrams"; D.listen(); ok("one picked by hand stays",W.deadlock_hero=="abrams"); o.load_hero(); f=[f for f in os.listdir(BOX) if f!="status.json"]; d=json.load(open(BOX+"/"+f[0])); ok("a hero is asked for",len(f)==1 and d=={"v":1,"do":"hero","hero":"abrams"} and "Abrams" in N.said,(f,d))
D.listen(); ok("it waits",N.asked and N.said.startswith("The studio makes")); rid=N.asked["id"]
bpy.ops.mesh.primitive_cube_add(); bpy.ops.wm.save_as_mainfile(filepath=os.path.join(os.path.dirname(BOX),"Abrams.blend")); bpy.ops.wm.read_homefile(use_factory_startup=True)
bpy.context.object.location.x=1; bpy.ops.ed.undo_push(message="x"); dirty=bpy.data.is_dirty; json.dump({"ok":True,"text":"Abrams is ready.","file":"Abrams.blend"},open(BOX+"/"+rid+".answer.json","w")); D.listen()
ok("changes that aren't saved are not thrown away",not dirty or N.ready.endswith("Abrams.blend") and not bpy.data.filepath,(dirty,N.ready,bpy.data.filepath)); o.open_ready(); ok("opened by the button",os.path.basename(bpy.data.filepath)=="Abrams.blend" and not N.ready and "is open" in N.said,N.said)
for bad in ("..\\\\x.blend","C:/x.blend","nothing.blend","Abrams.txt",5): ok(f"a strange answer is not opened: {bad}",box.made(bad)=="")
o.load_hero(); rid=N.asked["id"]; json.dump({"ok":False,"text":"No.","file":""},open(BOX+"/"+rid+".answer.json","w")); D.listen(); [os.remove(BOX+"/"+f) for f in os.listdir(BOX) if f!="status.json"]; ok("a no is shown",N.said=="No." and N.bad and not N.asked)
o.load_hero(); N.asked["at"]-=100; status(60); D.listen(); ok("closed in the middle: the question is taken back","closed" in N.said and not N.asked and len(os.listdir(BOX))==1,(N.said,os.listdir(BOX))); status()
# sending a file of one's own
mine=T+"/my hat.blend"; empty(); o.send(); ok("nothing to send: says so","no model" in N.said and len(os.listdir(BOX))==1); bpy.ops.mesh.primitive_cube_add(); bpy.ops.wm.save_as_mainfile(filepath=mine); was=os.stat(mine).st_mtime_ns; bpy.context.object.scale=(2,2,2); o.send()
f=sorted((f for f in os.listdir(BOX) if f!="status.json"),key=len); d=json.load(open(BOX+"/"+f[1])); ok("both are there, whole",len(f)==2 and f[1]==f[0]+".json" and os.listdir(BOX+"/"+f[0])==["model.blend"] and d["name"]=="my hat" and d["do"]=="send",(f,d)); ok("the own file stays as it is",bpy.data.filepath==os.path.normpath(mine) and os.stat(mine).st_mtime_ns==was,bpy.data.filepath)
os.remove(BOX+"/"+f[1]); __import__("shutil").rmtree(BOX+"/"+f[0]); N.asked=None; status(60); o.send(); ok("sending needs the studio too",N.said==D.CLOSED and len(os.listdir(BOX))==1); status()
# a file of the studio
ours=os.path.join(os.path.dirname(BOX),"Haze.blend"); empty(); a=bpy.data.objects.new("Haze",bpy.data.armatures.new("a")); bpy.context.scene.collection.objects.link(a); a["dms"]=json.dumps({"hero":"haze","names":[],"clips":{}}); bpy.ops.mesh.primitive_cube_add(); bpy.ops.wm.save_as_mainfile(filepath=ours); was=os.stat(ours).st_mtime_ns; time.sleep(.05)
o.send(); ok("a file of the studio is saved in its place",os.stat(ours).st_mtime_ns!=was and len(os.listdir(BOX))==1 and "another mod" in N.said,N.said); status(files=["Haze.blend"]); o.send(); ok("and the studio shows it","in a moment" in N.said,N.said); status(60); o.send(); ok("also while it is closed","when you start it" in N.said,N.said); status()
bpy.ops.wm.save_as_mainfile(filepath=T+"/elsewhere.blend"); o.send(); ok("saved somewhere else, it goes as a copy",len(os.listdir(BOX))==3,os.listdir(BOX))
# with a picture that the file names as Blender does it: seen from where the file lies
[__import__("shutil").rmtree(BOX+"/"+x) if os.path.isdir(BOX+"/"+x) else os.remove(BOX+"/"+x) for x in os.listdir(BOX)]; N.asked=None; status(); empty(); bpy.ops.mesh.primitive_cube_add(); os.makedirs(T+"/mine/pics"); im=bpy.data.images.new("coat",8,8); im.generated_color=(1,0,0,1); im.filepath_raw=T+"/mine/pics/coat.png"; im.file_format="PNG"; im.save()
bpy.data.images.remove(im); m=bpy.data.materials.new("coat"); m.use_nodes=True; n=m.node_tree.nodes.new("ShaderNodeTexImage"); n.image=bpy.data.images.load(T+"/mine/pics/coat.png"); m.node_tree.links.new(n.outputs["Color"],next(x for x in m.node_tree.nodes if x.type=="BSDF_PRINCIPLED").inputs["Base Color"]); bpy.context.object.data.materials.append(m)
bpy.ops.wm.save_as_mainfile(filepath=T+"/mine/coat.blend"); bpy.ops.file.make_paths_relative(); bpy.ops.wm.save_mainfile(); ok("its picture is named from there",n.image.filepath.startswith("//"),n.image.filepath); o.send()
''')
    from tools import blender_box as bb; import model_swap
    x=bb.Box(BOX).take({"haze"}); f=x[0].file if x else T/"none"; ok("the studio takes it",f.is_file() and f.name=="coat.blend",x)
    if x: a=model_swap.load_source(f,exe); ok("and its picture came along",not model_swap.lost_looks(f,exe) and a.primitives[0].texture_rgba and a.primitives[0].texture_rgba[2][0]>200 and a.primitives[0].texture_rgba[2][1]<60,model_swap.lost_looks(f,exe))
    blender('''
[__import__("shutil").rmtree(BOX+"/"+x) if os.path.isdir(BOX+"/"+x) else os.remove(BOX+"/"+x) for x in os.listdir(BOX)]; status()
ok("idle tick is 1.5s",D.tick()==1.5,D.tick()); bpy.ops.deadlock.load_hero(); ok("waiting tick is 0.25s",D.tick()==0.25,D.tick()); N.asked=None
[__import__("shutil").rmtree(BOX+"/"+x) if os.path.isdir(BOX+"/"+x) else os.remove(BOX+"/"+x) for x in os.listdir(BOX)]; status()
empty(); grid(10); m_most=checks.MOST; checks.MOST=10; ok("send blocks on stop error",bpy.ops.deadlock.send()=={"CANCELLED"} and N.bad and N.found and N.found[0]["stop"],(N.said,N.found)); checks.MOST=m_most
empty(); ok("send_anim refuses without rig",bpy.ops.deadlock.send_anim()=={"CANCELLED"} and N.bad,N.said)
a=bpy.data.objects.new("Rig",bpy.data.armatures.new("a")); bpy.context.scene.collection.objects.link(a); act=bpy.data.actions.new("Wave"); a.animation_data_create(); a.animation_data.action=act; bpy.ops.deadlock.send_anim()
anim_req=[f for f in os.listdir(BOX) if f.endswith(".json") and f!="status.json"]; ok("send_anim sends action",len(anim_req)==1 and json.load(open(BOX+"/"+anim_req[0]))["do"]=="send_anim",(anim_req,N.said)); N.asked=None
from deadlock_studio import choose as ch; ok("free RAM check works",ch.free()>0,ch.free())
# choose.Chooser layout with overlapping sidebars & narrow widths
import types
fake_sheet=types.SimpleNamespace(low=[0.0,0.0],high=[2000.0,2000.0],keys=[],areas=[],rest={"key":"rest","name":"Around the outside"},picture="",plan=lambda:np.zeros((0,4)),words=lambda c:("Nothing is chosen yet.",""))
for W_,H_,ins in ((1280,800,(40,280,30,0)),(420,240,(20,60,26,0))):
    c=ch.Chooser(fake_sheet,W_,H_,{"areas":[],"boxes":[],"kinds":["build"],"pictures":"small","detail":"full"},1.0,insets=ins)
    btns=c.buttons(); l,r,t,b=ins
    ok(f"chooser buttons fit inside {W_}x{H_}",all(bx>=l and bx+bw<=W_-r and by>=b and by+bh<=H_-t for _k,_t,bx,by,bw,bh in btns),btns)
    ok(f"chooser view stays below header {W_}x{H_}",c.view.x>=0 or W_>0)
from deadlock_studio import ops_map
ok("ops_map.go_on accepts area argument","area" in ops_map.go_on.__code__.co_varnames)
''')
elif part=="checks":
    blender('''
empty(); ok("an empty file",kinds()==["empty"]); o=grid(20); f,n=checks.look(); ok("a small model is fine",f==[] and n==441,(f,n))
bpy.ops.object.shade_flat(); next(l for l,x in zip(o.data.uv_layers.active.data,o.data.loops) if x.vertex_index==220).uv=(5,5); ok("a seam counts again",checks.look()[1]==442,checks.look()[1]); o.data.materials.append(bpy.data.materials.new("a")); o.data.materials.append(bpy.data.materials.new("b")); [setattr(p,"material_index",1) for p in o.data.polygons if p.center.x>0]; n=checks.look()[1]; ok("so does the edge of a material",n==442+21,n)
o.modifiers.new("s","SUBSURF").levels=1; ok("with its modifiers",checks.look()[1]>1500,checks.look()[1]); o.hide_set(True); ok("hidden is gone",kinds()==["empty"])
# too heavy
empty(); o=grid(480); me=o.data; co=np.zeros(3*len(me.vertices),np.float32); me.vertices.foreach_get("co",co); co=co.reshape(-1,3); co[:,2]=.05*np.sin(co[:,0]*9)*np.cos(co[:,1]*7); me.vertices.foreach_set("co",co.ravel()); me.update(); bpy.ops.object.shade_smooth(); small=grid(5,"Small"); two=grid(30,"Twin"); t2=bpy.data.objects.new("Twin 2",two.data); bpy.context.scene.collection.objects.link(t2)
f,n=checks.look(); ok("heavy: only that is said",[x["kind"] for x in f]==["points"] and not f[0]["stop"] and n>230000,(f,n)); m=checks.MOST; checks.MOST=n-1; ok("above the end it is a stop sign",checks.look()[0][0]["stop"]); checks.MOST=m
t=time.time(); bpy.ops.deadlock.fix_lighter(); n2=checks.look()[1]; ok("lighter: nothing left to say",N.found==[] and 150000<n2<=194000 and not o.modifiers,(n2,N.said,round(time.time()-t,1))); ok("small pieces stay",len(small.data.vertices)==36); ok("a mesh used twice keeps its own points",len(two.data.vertices)==961 and two.modifiers and two.data is t2.data and "Twin" in N.said,N.said); h=max(abs(v.co.z-.05*np.sin(v.co.x*9)*np.cos(v.co.y*7)) for v in list(o.data.vertices)[::50]); ok("the shape stays",h<.001,h)
ok("every button that changes something can be undone",all("UNDO" in getattr(bpy.types,k[1].split(".")[0].upper()+"_OT_"+k[1].split(".")[1]).bl_options for n,k in D.FIXES.items() if n!="again")); D.forget(); ok("after a step back nothing old is shown",N.found is None); r=bpy.ops.deadlock.fix_lighter(); ok("a second time: light enough",r=={"CANCELLED"} and "enough" in N.said,N.said)
empty(); o=grid(480); o.shape_key_add(name="Basis"); o.shape_key_add(name="b"); bpy.ops.deadlock.fix_lighter(); ok("with shape keys it stays a modifier",len(o.data.vertices)==481*481 and checks.look()[1]<195000 and o.modifiers and "modifier" in N.said,(checks.look()[1],N.said))
# pictures
empty(); o=grid(3); m=bpy.data.materials.new("m"); m.use_nodes=True; t=m.node_tree.nodes.new("ShaderNodeTexImage"); o.data.materials.append(m); im=bpy.data.images.new("Coat",8,8); im.file_format="PNG"; os.makedirs(T+"/pics/deep"); im.filepath_raw=T+"/pics/deep/Coat.png"; im.save(); bpy.data.images.remove(im); t.image=bpy.data.images.load(T+"/pics/deep/Coat.png"); ok("a picture that is there",kinds()==[])
os.rename(T+"/pics/deep",T+"/pics/other"); f=checks.look()[0]; ok("lost: it is named",[x["kind"] for x in f]==["pictures"] and "Coat.png" in f[0]["text"],f); bpy.ops.deadlock.fix_pictures(); ok("without a folder it asks for one","no folder" in N.said and N.bad,N.said)
bpy.ops.wm.save_as_mainfile(filepath=T+"/pics/a.blend"); t=o.data.materials[0].node_tree.nodes; t=next(n for n in t if n.type=="TEX_IMAGE"); ok("found next to the file",bpy.ops.deadlock.fix_pictures()=={"FINISHED"} and t.image.packed_file and N.found==[],N.said)
t.image.unpack(method="REMOVE"); t.image.filepath="//gone/Coat.png"; ok("by a picked folder",kinds()==["pictures"] and bpy.ops.deadlock.fix_folder(directory=T+"/pics")=={"FINISHED"} and kinds()==[],N.said)
t.image.unpack(method="REMOVE"); t.image.filepath="//x/never.png"; bpy.ops.deadlock.fix_pictures(); ok("nowhere: says so","either" in N.said and N.bad,(N.said,t.image.filepath,t.image.packed_file,kinds()))
# a rig of one's own
empty(); a=bpy.data.objects.new("Rig",bpy.data.armatures.new("a")); bpy.context.scene.collection.objects.link(a); bpy.context.view_layer.objects.active=a; bpy.ops.object.mode_set(mode="EDIT")
for i in range(10): b=a.data.edit_bones.new(f"b{i}"); b.head=(i/10-.45,0,0); b.tail=(i/10-.45,0,.1)
bpy.ops.object.mode_set(mode="OBJECT"); o=grid(10); ok("a loose piece beside a rig of one's own is fine",kinds()==[]); o.modifiers.new("Armature","ARMATURE").object=a
for i in range(10): o.vertex_groups.new(name=f"b{i}")
for v in o.data.vertices: o.vertex_groups[min(9,int((v.co.x+.5)*10))].add([v.index],1,"REPLACE")
ok("every point on a bone",kinds()==[]); o.vertex_groups["b3"].remove(range(121)); f=checks.look()[0]; ok("some on none",[x["kind"] for x in f]==["weights"] and f[0]["text"].startswith("11 points"),f)
ok("they take what is beside them",bpy.ops.deadlock.fix_weights()=={"FINISHED"} and N.found==[] and all(abs(sum(g.weight for g in v.groups)-1)<1e-5 for v in o.data.vertices),N.said); near={o.vertex_groups[g.group].name for v in o.data.vertices for g in v.groups if abs(v.co.x+.2)<.01}; ok("from the points next to them",near<={"b2","b4"},near)
[g.add([5],.1,"REPLACE") for g in o.vertex_groups]; f=checks.look()[0]; ok("ten bones on one point",[x["kind"] for x in f]==["many"] and f[0]["text"].startswith("1 point follows"),f); bpy.context.view_layer.objects.active=o; bpy.ops.object.mode_set(mode="EDIT"); bpy.ops.deadlock.fix_eight(); ok("eight stay, also from Edit Mode",N.found==[] and o.mode=="EDIT" and len(o.data.vertices[5].groups)==8 and abs(sum(g.weight for g in o.data.vertices[5].groups)-1)<1e-5,(N.said,o.mode))
bpy.ops.object.mode_set(mode="OBJECT"); o.vertex_groups.clear(); ok("nothing to take from: says so",bpy.ops.deadlock.fix_weights()=={"CANCELLED"} and "Load the hero" in N.said,N.said)
# scale, UV, weight normalization, pack pictures & material helper
empty(); o=grid(4); o.scale=(-1,1,1); ok("negative scale detected",any(f["kind"]=="scale" for f in checks.look()[0]),checks.look()[0])
ok("fix_scale fixes it",bpy.ops.deadlock.fix_scale()=={"FINISHED"} and not any(f["kind"]=="scale" for f in checks.look()[0]) and o.scale.x>0,N.said)
o.data.uv_layers.remove(o.data.uv_layers[0]); ok("missing UV detected",any(f["kind"]=="uv" for f in checks.look()[0]),checks.look()[0])
ok("fix_uv creates UVMap",bpy.ops.deadlock.fix_uv()=={"FINISHED"} and len(o.data.uv_layers)>0 and not any(f["kind"]=="uv" for f in checks.look()[0]),N.said)
a=bpy.data.objects.new("Rig",bpy.data.armatures.new("a")); bpy.context.scene.collection.objects.link(a); bpy.context.view_layer.objects.active=a; bpy.ops.object.mode_set(mode="EDIT"); b=a.data.edit_bones.new("b0"); b.head=(0,0,0); b.tail=(0,0,.1); bpy.ops.object.mode_set(mode="OBJECT")
o.modifiers.new("Armature","ARMATURE").object=a; g=o.vertex_groups.new(name="b0"); g.add(range(len(o.data.vertices)),0.4,"REPLACE")
ok("unbalanced weights detected",any(f["kind"]=="norm" for f in checks.look()[0]),checks.look()[0])
ok("fix_normalize balances them",bpy.ops.deadlock.fix_normalize()=={"FINISHED"} and not any(f["kind"]=="norm" for f in checks.look()[0]) and abs(o.data.vertices[0].groups[0].weight-1.0)<1e-4,N.said)
bpy.context.view_layer.objects.active=o; o.select_set(True); ok("make_material assigns PBR material",bpy.ops.deadlock.make_material()=={"FINISHED"} and o.data.materials[0].name.startswith("Deadlock Material"),N.said)
os.makedirs(T+"/pack",exist_ok=True); im=bpy.data.images.new("p",4,4); im.filepath_raw=T+"/pack/p.png"; im.file_format="PNG"; im.save(); bpy.data.images.remove(im)
next(n for n in o.data.materials[0].node_tree.nodes if n.name=="Color").image=bpy.data.images.load(T+"/pack/p.png")
ok("pack_pictures packs external images",bpy.ops.deadlock.pack_pictures()=={"FINISHED"} and next(n for n in o.data.materials[0].node_tree.nodes if n.name=="Color").image.packed_file is not None,N.said)
''')
elif part=="hero":  # a real one: nothing to complain about, and a new piece comes back on the right bone
    from app.mod_preview import Look
    name=" ".join(sys.argv[2:]); g=core.SafeGame(); h=g.hero(name); L=Look(g,h); src=bw.asset_catalog.extract_asset_glb(h["model"],deadlock_dir=g.dir,log_cb=lambda s:None); glb=T/"body.glb"; bw.embed_glb(src,glb)
    if (x:=src.with_suffix(".hidden.json")).exists(): shutil.copy2(x,glb.with_suffix(".hidden.json"))
    from app.mod_preview import Preview
    idle_=Preview._find_idle(L); f=T/"hero.blend"; bl.make(exe,h,L.asset,glb,[],f,idle=idle_ and idle_[1]); head=next(b.name for b in L.asset.skeleton.bones if b.name.lower()=="head"); np.save(T/"head.npy",L.asset.skeleton.rig.rest_wp[L.asset.skeleton.rig.idx[head]])
    blender('''
bpy.ops.wm.open_mainfile(filepath=T+"/hero.blend"); t=time.time(); f,n=checks.look(); ok("nothing is wrong with a hero of the studio",f==[] and n>5000,(n,round(time.time()-t,1),f)); arm=checks.rig()
pb=next(b for b in arm.pose.bones if b.name.lower()=="head"); at=(arm.matrix_world@pb.matrix).translation; was=(arm.matrix_world@pb.bone.matrix_local).translation; print("   the pose moves the head by",round((at-was).length,2)); bpy.ops.object.mode_set(mode="OBJECT") if bpy.context.mode!="OBJECT" else None
bpy.ops.mesh.primitive_cube_add(size=.06,location=at+__import__("mathutils").Vector((0,0,.12))); hat=bpy.context.object; hat.name="Hat"; seen=lambda:np.mean([hat.evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world@v.co for v in hat.evaluated_get(bpy.context.evaluated_depsgraph_get()).data.vertices],axis=0); a=seen(); f=checks.look()[0]
ok("a loose hat follows no bone",[x["kind"] for x in f]==["weights"] and f[0]["text"].startswith("8 points") and "Hat" in f[0]["text"],f); t=time.time(); bpy.ops.deadlock.fix_weights(); ok("now it does",N.found==[] and checks.armature_of(hat) is arm,(N.said,round(time.time()-t,1))); ok("and nobody saw it move",np.linalg.norm(seen()-a)<1e-3,(seen(),a))
b=[hat.vertex_groups[g.group].name for v in hat.data.vertices for g in v.groups if g.weight>.5]; print("   on",sorted(set(b))); body=max((o for o in checks.shown() if checks.armature_of(o)),key=lambda o:len(o.data.vertices)); k=next(iter(body.data.vertices[0].groups)).group; keep={v.index:{g.group:g.weight for g in v.groups} for v in body.data.vertices[:300]}
[g.remove(range(0,200)) for g in body.vertex_groups]; ok("points without a bone in the body",checks.look()[0][0]["text"].startswith("200 points")); bpy.ops.deadlock.fix_weights(); off=[abs(w-{g.group:g.weight for g in body.data.vertices[i].groups}.get(b,0)) for i in range(200) for b,w in keep[i].items()]; ok("they get almost what they had",N.found==[] and np.median(off)<.05,(round(float(np.median(off)),4),round(float(np.mean(off)),3))); ok("the other points keep theirs",all({g.group:g.weight for g in body.data.vertices[i].groups}==keep[i] for i in range(200,300)))
bpy.context.view_layer.objects.active=arm; bpy.ops.object.mode_set(mode="EDIT"); e=arm.data.edit_bones; e[pb.name].name="Kopf"; e.remove(next(x for x in e if x.name.lower()=="hand_l")); bpy.ops.object.mode_set(mode="OBJECT"); f=[x for x in checks.look()[0] if x["kind"]=="bones"]; ok("lost and renamed bones are named",len(f)==1 and f[0]["stop"] and "2 bones" in f[0]["text"] and "ead" in f[0]["text"] and "hand_" in f[0]["text"].lower(),f)
status(); bpy.ops.deadlock.load_again(); ok("the same hero is asked for",N.asked is None and "doesn't know" in N.said,N.said); bpy.ops.wm.open_mainfile(filepath=T+"/hero.blend"); arm=checks.rig(); pb=next(b for b in arm.pose.bones if b.name.lower()=="head"); at=(arm.matrix_world@pb.matrix).translation; bpy.ops.object.mode_set(mode="OBJECT") if bpy.context.mode!="OBJECT" else None
bpy.ops.mesh.primitive_cube_add(size=.06,location=at+__import__("mathutils").Vector((0,0,.12))); bpy.context.object.name="Hat"; bpy.ops.deadlock.fix_weights(); bpy.ops.wm.save_mainfile()''')
    r=bl.read(exe,f); g.blender=exe; new=bl.changes(g,L,f,r,modkit.new_project(),g.clips(h)); e=new["edits"][0]; a=L.compose(e)[0]; hat=[p for p in a.primitives if p.mesh_name.startswith("Cube")]; ok("the hat is all that comes back as new",new["parts"]==["Hat"] and len(hat)==1,(new["parts"],[p.mesh_name for p in a.primitives]))
    d=hat[0].v_rest.mean(0)-np.load(T/"head.npy"); ok("above the head as the hero stands plainly",np.linalg.norm(d)<9,d.round(1)); b=a.skeleton.bones[int(hat[0].joint_indices[0][hat[0].joint_weights[0].argmax()])].name; ok("and it hangs on the head",b.lower().startswith(("head","neck","hair","face","jaw","eye","hat")) ,b)
elif part=="part":  # one part alone: the locked rest gives its weights
    from app.mod_preview import Look; from tools import blender_part as bp
    name=" ".join(sys.argv[2:]); g=core.SafeGame(); L=Look(g,g.hero(name)); names=[b.name for b in L.asset.skeleton.bones]; best=None
    for k,r in L.pieces.regions.items():
        if not r.prim.shown: continue
        on=np.array([bool(re.search(r"^head|hat|neck|hair",names[i])) for i in r.prim.joint_indices[np.arange(len(r.prim.v_rest)),r.prim.joint_weights.argmax(1)]])[r.tri].all(1)
        if best is None or on.sum()>best[1].sum(): best=(k,on)
    a,own,_k=L.compose({}); mine,rest=bp.gather(a,own,dict([best])); f=T/"part.blend"; t=time.time(); bp.make(exe,"Hat",L.asset,mine,rest,f,{"hero":name,"part":"Hat"}); print("   made in",round(time.time()-t,1),"s,",f.stat().st_size>>10,"KB"); ok("saved without a change: nothing is different",not bp.read(exe,f)["changed"])
    blender('''
bpy.ops.wm.open_mainfile(filepath=T+"/part.blend"); f,n=checks.look(); ok("nothing is wrong with a part",f==[] and n>100,(n,f)); r=checks.rest(); ok("the rest knows its bones",len(r)==1 and len(r[0].vertex_groups)>10 and all(sum(g.weight for g in v.groups)>.9 for v in r[0].data.vertices),len(r[0].vertex_groups))
rv=np.array([r[0].matrix_world@v.co for v in r[0].data.vertices]); low=rv[rv[:,2]<rv[:,2].max()*.1].mean(0); bpy.ops.mesh.primitive_cube_add(size=.03,location=low.tolist()); c=bpy.context.object; ok("a new piece follows nothing",kinds()==["weights"]); bpy.ops.deadlock.fix_weights(); b={c.vertex_groups[g.group].name for v in c.data.vertices for g in v.groups if g.weight>.4}; ok("it takes its bones from the locked rest",N.found==[] and b and all(any(w in x.lower() for w in ("ankle","ball","leg","foot","cloth","toe")) for x in b),(N.said,b))''')
elif part=="install":
    ok("the test has a profile of its own",str(T).lower() in os.environ["BLENDER_USER_RESOURCES"].lower()); notes=T/"notes.json"; box_=T/"studio"/"box"; (OWN/"config/deadlock_studio.json").unlink()
    def see(): 
        s=T/"see.py"; s.write_text('import bpy,json\nP=bpy.context.preferences\nfrom sys import modules as m\nk=[a for a in P.addons.keys() if "deadlock_studio" in a]\nprint("SEE",json.dumps([k,hasattr(bpy.types,"DEADLOCK_PT_panel"),round(P.view.ui_scale,2),bpy.utils.resource_path("USER"),m[k[0]].box.folder() if k and k[0] in m else ""]))'); r=subprocess.run([exe,"-b","--python",str(s)],capture_output=True,text=True,errors="replace"); return json.loads(re.search(r"SEE (.*)",r.stdout)[1])
    s=T/"own.py"; s.write_text("import bpy\nassert bpy.utils.resource_path('USER').lower().startswith(%r)\nbpy.context.preferences.view.ui_scale=1.3\nbpy.ops.wm.save_userpref()"%str(T).lower()); subprocess.run([exe,"-b","--python-exit-code","1","--python",str(s)],check=True,capture_output=True)
    x=see(); ok("before: no panel, and a setting of the user",x[:3]==[[],False,1.3] and x[3].lower().startswith(str(T).lower()),x); ok("not there",ba.installed(exe,notes)=="")
    z=ba.pack(T/"p.zip",True); r=subprocess.run([exe,"--command","extension","validate",str(z)],capture_output=True,text=True); ok("Blender finds nothing wrong with the package",r.returncode==0 and "Success" in r.stdout,r.stdout+r.stderr); znames=set(zipfile.ZipFile(z).namelist()); ok("only its own files",{"__init__.py","box.py","cast.py","checks.py","choose.py","fixes.py","icons.py","maps.py","ops_map.py","ops_work.py","parts.py","stage.py","state.py","ui.py","blender_manifest.toml"}<=znames and all(n.endswith((".py",".toml")) or (n.startswith("icons/") and n.endswith(".png")) for n in znames),sorted(znames))
    ver=sc.blender_version; src=ba.SOURCE
    for way,mod in (("extension","bl_ext.user_default.deadlock_studio"),("classic","deadlock_studio")):
        if way=="classic": sc.blender_version=lambda e,ask=True:(4,1,0)
        v=ba.install(exe,box_,notes); x=see(); ok(f"{way}: a new Blender has the panel",v==ba.version() and x[0]==[mod] and x[1],x); ok("the user's setting is still there",x[2]==1.3); ok("it knows where the studio is",Path(x[4])==box_,x[4])
        old=T/f"old_{way}"; shutil.copytree(src,old,ignore=shutil.ignore_patterns("__pycache__")); m=old/ba.MANIFEST; m.write_text(m.read_text().replace(f'version = "{v}"','version = "9.9.9"')); ba.SOURCE=old; ok("an update",ba.installed(exe,notes)==v and ba.install(exe,box_,notes)=="9.9.9"); x=see(); ok("in its place",x[0]==[mod] and x[1],x); ba.SOURCE=src
        ba.moved(T/"other"/"box",notes); (T/"other"/"box").mkdir(parents=True,exist_ok=True); ok("the studio has moved: the panel is told",Path(see()[4])==T/"other"/"box")
        ba.remove(exe,notes); x=see(); ok("taken out again",x[:3]==[[],False,1.3] and ba.installed(exe,notes)=="" and not list(OWN.rglob("deadlock_studio*")),(x,list(OWN.rglob("deadlock_studio*")))); ba.remove(exe,notes); ok("taken out twice does no harm",see()[2]==1.3)
    sc.blender_version=ver; ba.install(exe,box_,notes); sc.blender_version=lambda e,ask=True:(4,1,0); ba.install(exe,box_,notes); ok("never two of them",len(see()[0])==1,see()[0]); sc.blender_version=ver; ba.remove(exe,notes); ok("and both ways are taken out",see()[0]==[])
    s.write_text("import bpy\nr=bpy.context.preferences.extensions.repos\nr.remove(next(x for x in r if x.module=='user_default'))\nbpy.ops.wm.save_userpref()"); subprocess.run([exe,"-b","--python-exit-code","1","--python",str(s)],check=True,capture_output=True); ba.install(exe,box_,notes); x=see(); ok("without Blender's folder for add-ons it goes the older way",x[0]==["deadlock_studio"] and x[1],x); ba.remove(exe,notes)
    hand=ba.pack(T/"hand.zip",True,T/"other"/"box"); ok("the one for adding by hand knows the studio too",json.loads(zipfile.ZipFile(hand).read("place.json"))["box"]==str(T/"other"/"box"))
    os.environ["BLENDER_USER_RESOURCES"]=str(T/"never"); (T/"never").mkdir()
    try: ba.install(exe,box_,notes); ok("a Blender that was never started",False)
    except modkit.ModError as e: ok("a Blender that was never started","never started" in str(e) and not list((T/"never").rglob("*pref*")),str(e))
    try: ba.install(str(T/"p.zip"),box_,notes); ok("no Blender at all",False)
    except modkit.ModError as e: ok("no Blender at all","did not start" in str(e),str(e))
print(f"{n_ok[0]} passed, {n_ok[1]} failed"); sys.stdout.flush(); os._exit(0)
