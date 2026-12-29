"""Heroes as actors in a scene of the user's own: they stand where they should, don't mix, leave everything else alone, and go away without a trace. Needs the game and Blender; never touches the user's own Blender."""
from base import *
import subprocess; import numpy as np; sys.stdout.reconfigure(encoding="utf-8",errors="replace")
from tools import blender_link as bl, setup_check as sc
from app import blender_window as bw
part=sys.argv[1] if len(sys.argv)>1 else "scene"; exe=str(p2.load_manifest()["paths"].get("blender_exe") or "")
if not sc.is_it(sc.BY_KEY["blender"],exe): print("SKIP no Blender on this PC",flush=True); os._exit(0)
OWN=T/"profile"; (OWN/"config").mkdir(parents=True); os.environ["BLENDER_USER_RESOURCES"]=str(OWN); FILES=S/"heroes"; FILES.mkdir(exist_ok=True)
def hero_file(name,clips=()):
    """As the panel gets it; made once and kept, as long as nothing changed in how it is made."""
    f=FILES/f"{name}{'_moves' if clips else ''}.blend"
    if f.exists() and f.stat().st_mtime>(R/"tools/blender_link.py").stat().st_mtime: return f
    from app.mod_preview import Look,Preview
    global g; g=globals().get("g") or core.SafeGame(); L=Look(g,g.hero(name)); i=Preview._find_idle(L); glb=T/f"{name}.glb"
    src=bw.asset_catalog.extract_asset_glb(L.hero["model"],deadlock_dir=g.dir,log_cb=lambda s:None); bw.embed_glb(src,glb); bw.other_formats.recolor(glb,L.asset)
    if (x:=src.with_suffix(".hidden.json")).exists(): shutil.copy2(x,glb.with_suffix(".hidden.json"))
    todo=[next(c for c in g.clips(L.hero) if c.endswith(f"/{n}.vnmclip_c")) for n in clips]
    bl.make(exe,L.hero,L.asset,glb,[(c,bw.stem(c),lambda c=c:L.motion(c,None)) for c in todo],f,idle=i and i[1]); return f
START=f"""import bpy,sys,os,json,time
sys.dont_write_bytecode=True
import numpy as np
from mathutils import Matrix,Vector
assert os.path.normcase(bpy.utils.resource_path("USER")).startswith(os.path.normcase({str(T)!r})),"the user's own Blender"
def ok(name,c,extra=""): print("PASS" if c else "FAIL",name,extra,flush=True)
T,F={str(T)!r},{str(FILES)!r}
sys.path.insert(0,{str(R/"blender_addon")!r}); from deadlock_studio import cast,checks; from deadlock_studio.fixes import Cannot
"""+r"""
C=bpy.context
KINDS=[p.identifier for p in bpy.data.bl_rna.properties if p.type=="COLLECTION" and p.identifier not in ("all_ids","window_managers","screens","workspaces","brushes")]
SKIP={"rna_type","users","is_evaluated","original","session_uid","view_layers","is_library_indirect","tag","all_objects","children_recursive","objects_recursive","id_data","original","select","is_active","loop_triangles","loop_triangle_polygons","corner_normals","vertex_normals","polygon_normals","is_runtime_data","runtime","pixels","particle_edit"}
BYNAME=(bpy.types.Bone,bpy.types.PoseBone,bpy.types.EditBone,bpy.types.Node,bpy.types.NodeSocket)
def ids(): return {k:[x.name for x in getattr(bpy.data,k)] for k in KINDS}
def told(x,seen,deep=0):
    # all that can be read of a thing, in words; other things of the file by name
    out={}
    for p in x.bl_rna.properties:
        if p.identifier in SKIP: continue
        try: v=getattr(x,p.identifier)
        except Exception: continue
        if p.type=="POINTER":
            if v is None: out[p.identifier]=None
            elif isinstance(v,bpy.types.ID) and not getattr(v,"is_embedded_data",False): out[p.identifier]=(v.bl_rna.identifier,v.name)
            elif deep and isinstance(v,BYNAME): out[p.identifier]=getattr(v,"name","")
            elif v.as_pointer() not in seen and deep<7: out[p.identifier]=told(v,seen|{v.as_pointer()},deep+1)
        elif p.type=="COLLECTION":
            if len(v)>300 or isinstance(x,bpy.types.Bone): out[p.identifier]=len(v); continue
            out[p.identifier]=[(i.bl_rna.identifier,i.name) if isinstance(i,bpy.types.ID) else told(i,seen|{i.as_pointer()},deep+1) if deep<7 and i is not None else 0 for i in v]
        else: out[p.identifier]=repr(v[:]) if getattr(p,"is_array",False) else repr(v)
    if isinstance(x,bpy.types.ID): out["own"]=repr(sorted((k,str(v)) for k,v in x.items()))
    return out
def everything(mine=None): return {(k,x.name):(x.users,told(x,{x.as_pointer()})) for k in KINDS for x in getattr(bpy.data,k) if mine is None or (k,x.name) in mine}
def differ(a,b,at=""):
    if type(a)!=type(b) : return [(at,a,b)]
    if isinstance(a,dict): return [d for k in set(a)|set(b) for d in differ(a.get(k),b.get(k),f"{at}.{k}")]
    if isinstance(a,(list,tuple)): return [(at+" count",len(a),len(b))] if len(a)!=len(b) else [d for i,(x,y) in enumerate(zip(a,b)) for d in differ(x,y,f"{at}[{i}]")]
    return [] if a==b else [(at,a,b)]
def drivers(c): r=cast.rig_in(c); return r.animation_data.drivers
def low(c):
    dg=C.evaluated_depsgraph_get(); z=[]
    for o in c.all_objects:
        if o.type=="MESH" and not o.hide_viewport:
            e=o.evaluated_get(dg); me=e.to_mesh(); co=np.zeros(3*len(me.vertices),np.float32); me.vertices.foreach_get("co",co); M=np.array(o.matrix_world); z.append(co.reshape(-1,3)@M[:3,:3].T+M[:3,3]); e.to_mesh_clear()
    return np.concatenate(z).min(0),np.concatenate(z).max(0)
def strangers(c):
    # what the hero uses that is not its own
    uid=c[cast.MARK]; own=[x for k in KINDS for x in getattr(bpy.data,k) if x.get(cast.MARK)==uid]; users=bpy.data.user_map(); keys=set(own)|{c}
    keys.add(C.scene); return [(x.name,[u.name for u in us if u in keys]) for x,us in users.items() if cast.MARK in x and x not in keys and any(u in keys-{C.scene} for u in us)]+[(x.name,[u.name for u in us if u in own]) for x,us in users.items() if cast.MARK not in x and any(u in own for u in us)]+[(x.name,[u.name for u in users.get(x,()) if u not in keys]) for x in own if any(u not in keys for u in users.get(x,()))]
def clash():
    # a scene of the user's own where a lot is called just like in the heroes' files
    bpy.ops.wm.read_factory_settings(use_empty=False); sc=C.scene; sc.render.fps=24; sc.frame_end=100; sc.frame_set(7)
    cube=bpy.data.objects["Cube"]; cube.name="Haze"; cube.data.name="haze.body"; cube.location=(3,1,1)
    m=cube.data.materials[0]; m.name="hazev2"; m.use_nodes=True; nt=m.node_tree; g=bpy.data.node_groups.new("glTF Material Output","ShaderNodeTree"); n=nt.nodes.new("ShaderNodeGroup"); n.node_tree=g; g.nodes.new("ShaderNodeMath")
    im=bpy.data.images.new("haze_v2_color_psd_c9873321.vtex",4,4); im.pack(); t=nt.nodes.new("ShaderNodeTexImage"); t.image=im; nt.links.new(t.outputs[0],next(x for x in nt.nodes if x.type=="BSDF_PRINCIPLED").inputs["Base Color"])
    a=bpy.data.objects.new("Billy",bpy.data.armatures.new("Abrams")); sc.collection.objects.link(a); C.view_layer.objects.active=a; bpy.ops.object.mode_set(mode="EDIT"); b=a.data.edit_bones.new("hand_L"); b.tail=(0,0,1); bpy.ops.object.mode_set(mode="POSE"); p=a.pose.bones[0]
    p.keyframe_insert("location",frame=1); p.location.x=1; p.keyframe_insert("location",frame=50); a.animation_data.action.name="Haze: weapon_stand_idle"; bpy.ops.object.mode_set(mode="OBJECT")
    k=bpy.data.actions.new("Pose"); k.use_fake_user=True; e=bpy.data.objects.new("punkgoat.weapon",None); sc.collection.objects.link(e); e.empty_display_size=2; d=e.driver_add("location",0).driver; v=d.variables.new(); v.targets[0].id=cube; v.targets[0].data_path="location.x"; d.expression="var"
    c=bpy.data.collections.new("Haze"); sc.collection.children.link(c); c.objects.link(e); x=bpy.data.texts.new("READ ME"); x.write("mine"); s=e.constraints.new("COPY_LOCATION"); s.target=a; s.influence=.5; sc["mine"]=5; sc.frame_set(7)
    cube.shape_key_add(name="Basis"); cube.data.shape_keys.name="punkgoat.punkgoat_model"; C.view_layer.update(); return cube
def saved(name,back=True): bpy.ops.wm.save_as_mainfile(filepath=T+"/"+name); back and bpy.ops.wm.open_mainfile(filepath=T+"/"+name)
"""
def blender(code):
    s=T/"do.py"; s.write_text(START+code+"\nprint('ALL DONE')",encoding="utf-8"); r=subprocess.run([exe,"-b","--factory-startup","--python-exit-code","1","--python",str(s)],capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=400)
    for x in r.stdout.splitlines():
        if x[:5] in("PASS ","FAIL ") or x[:3]=="   ": n_ok[x[:4]=="FAIL"]+=x[:3]!="   "; print(x[:900],flush=True)
    if "ALL DONE" not in r.stdout: ok("the script went through",False,(r.stdout+r.stderr)[-2500:])

if part=="scene":
    for n in ("Haze","Abrams","Billy"): hero_file(n)
    blender(r"""
clash(); was=everything(); names=ids(); C.scene.cursor.location=(2,-3,.5); C.scene.cursor.rotation_euler=(.4,0,1); was=everything()
t=time.time(); haze=cast.add(C,F+"/Haze.blend"); print("   Haze in",round(time.time()-t,2),"s"); rig=cast.rig_in(haze)
ok("a collection with a name of its own",haze.name=="Haze 2" and rig.name=="Haze 2" and rig.data.name=="Haze 2" and haze.name in C.scene.collection.children,(haze.name,rig.name,rig.data.name))
ok("the skeleton is picked, and nothing else",C.view_layer.objects.active is rig and [o.name for o in C.selected_objects]==[rig.name])
a,b=low(haze); print("   from",a.round(3),"to",b.round(3)); ok("it stands on the cursor",abs(a[2]-.5)<.03 and abs((a[0]+b[0])/2-2)<.5 and abs((a[1]+b[1])/2+3)<.5 and 1.5<b[2]-a[2]<2.6)
abrams=cast.add(C,F+"/Abrams.blend",(6,0,0)); billy=cast.add(C,F+"/Billy.blend",(8,0,0)); two=cast.add(C,F+"/Haze.blend",(10,0,0)); ALL=[haze,abrams,billy,two]
ok("four heroes, each with its own name",[c.name for c in ALL]==["Haze 2","Abrams 2","Billy 2","Haze 3"] and cast.heroes()==ALL,[c.name for c in cast.heroes()])
ok("they share nothing with each other or with the user",not any(strangers(c) for c in ALL),[strangers(c)[:4] for c in ALL])
ok("no light, camera, world, scene or text came along",all(ids()[k]==names[k] for k in ("scenes","worlds","cameras","lights","texts","libraries","speakers","lightprobes")),{k:v for k,v in ids().items() if v!=names[k] and k in("scenes","worlds","cameras","lights","texts","libraries")})
now=everything(was); d=[x for x in differ(was,now) if not (x[0].startswith(".('scenes'") and x[0].endswith(("children count",".objects count")))]; mine=[o.name for o in C.scene.objects if cast.MARK not in o]; ok("nothing of the user's changed",not d and len(was)==len(now) and sorted(mine)==sorted(names["objects"]),(d[:6],mine))
ok("only the list of collections in the scene is longer",len(C.scene.collection.children)==6 and C.scene.render.fps==24 and C.scene.frame_current==7 and C.scene.frame_end==100)
own=[x for x in bpy.data.images if cast.MARK in x]; ok("all pictures are in the file",len(own)>20 and all(x.packed_file and x.size[0] for x in own),len(own))
ok("drivers and bones point at their own hero",all(len(drivers(c))==8 and all(v.targets[0].id is cast.rig_in(c) for x in drivers(c) for v in x.driver.variables) and all(k.target is cast.rig_in(c) for b in cast.rig_in(c).pose.bones for k in b.constraints if k.type in("IK","COPY_ROTATION")) and all(t.target is cast.rig_in(c) for b in cast.rig_in(c).pose.bones for k in b.constraints if k.type=="ARMATURE" for t in k.targets) for c in ALL))
def influence(c): e=cast.rig_in(c).evaluated_get(C.evaluated_depsgraph_get()); return e.pose.bones["hand_L"].constraints["Turns with the handle"].influence
cast.rig_in(two).pose.bones["Handle hand_L"]["Use this handle"]=0.0; cast.rig_in(two).update_tag(); C.view_layer.update(); ok("a handle switched off is off in one hero only",[round(influence(c),2) for c in ALL]==[1,1,1,0],[influence(c) for c in ALL])
r=cast.rig_in(two); a0=low(two)[0]; h0=low(haze)[0]; r.location.x+=5; C.view_layer.update(); ok("the skeleton carries the whole hero, and only this one",np.allclose(low(two)[0]-a0,(5,0,0),atol=1e-3) and np.allclose(low(haze)[0],h0)); r.location.x-=5
ok("the pose is that of the file",all(cast.rig_in(c).animation_data.action and cast.rig_in(c).animation_data.action.name==c.name+": Pose" and cast.rig_in(c).animation_data.action_slot for c in ALL),[a.name for a in bpy.data.actions]); ok("shape keys came along",billy.objects and any(o.type=="MESH" and o.data.shape_keys for o in billy.objects))
ok("no hero counts as the model to send",checks.rig() is None and all(cast.is_actor(o) for c in ALL for o in c.all_objects))
sent=[o.name for o in checks.shown() if not cast.is_actor(o)]; 
with cast.away(): out=[o.name for o in checks.shown()]
ok("while a copy is saved for the studio only the user's things can be seen",out==sent==["Haze"]==[o.name for o in checks.shown()] and sum(o.type=="MESH" and o.visible_get() for o in C.view_layer.objects)>8,out)
# saved and opened again
saved("stage.blend"); ALL=cast.heroes(); ok("saved and opened again: all four are there",[c.name for c in ALL]==["Haze 2","Abrams 2","Billy 2","Haze 3"],[c.name for c in ALL]); own=[x for x in bpy.data.images if cast.MARK in x]; ok("with their pictures",len(own)>20 and all(x.packed_file for x in own) and not checks.lost_pictures()); C.view_layer.update(); ok("handles as they were",[round(influence(c),2) for c in ALL]==[1,1,1,0])
now=everything(was); d=[x for x in differ({k:v[1] for k,v in was.items() if "Stroke" not in k[1]},{k:v[1] for k,v in now.items() if "Stroke" not in k[1]}) if x[0].startswith((".('objects'",".('materials'",".('meshes'",".('actions'",".('armatures'",".('images'",".('worlds'",".('lights'"))]; ok("and the user's things too",not [x for x in d if "is_dirty" not in x[0] and "filepath" not in x[0]],d[:5])
print("   the file has",os.path.getsize(T+"/stage.blend")>>20,"MB")
# away again; with things the user added
haze,abrams,billy,two=ALL; hat=bpy.data.objects.new("My hat",bpy.data.meshes.new("My hat")); haze.objects.link(hat); hat.parent=cast.rig_in(haze); hat.location=(0,0,2); hat.data.materials.append(next(x for x in bpy.data.materials if x.get(cast.MARK)==haze[cast.MARK])); C.view_layer.update(); at=hat.matrix_world.copy(); kept=hat.data.materials[0].name; pics={n.image.name for n in hat.data.materials[0].node_tree.nodes if n.type=="TEX_IMAGE"}
def others(c): return {(k,x.name) for k in KINDS for x in getattr(bpy.data,k) if x.get(cast.MARK)!=c[cast.MARK]}
uid=haze[cast.MARK]; rest=others(haze); before=everything(rest); C.view_layer.objects.active=cast.rig_in(haze); bpy.ops.object.mode_set(mode="POSE"); cast.remove(haze); C.view_layer.update()
ok("a hat of the user's stays where it was",hat.name in C.scene.collection.objects and np.allclose(np.array(hat.matrix_world),np.array(at),atol=1e-5) and hat.parent is None); ok("with the material it was given, and its pictures",hat.data.materials[0].name==kept and pics<={i.name for i in bpy.data.images} and cast.MARK not in hat.data.materials[0])
now={(k,x.name) for k in KINDS for x in getattr(bpy.data,k)}; extra={x for x in now-rest}; ok("everything else of this hero is gone",not [x for k in KINDS for x in getattr(bpy.data,k) if x.get(cast.MARK)==uid] and {k for k,_n in extra}<={"materials","images","node_groups"} and len(extra)<=2+len(pics),extra); ok("and nothing of anybody else",not rest-now,rest-now)
bpy.data.objects.remove(hat); d=[x for x in differ({k:v for k,v in before.items() if v[1].get("name")!="'My hat'"},everything(rest)) if "'My hat'" not in x[0]]; d=[x for x in d if not x[0].startswith((".('scenes'",".('collections'"))]; ok("the other heroes are untouched",not d,d[:5])
for c in (abrams,billy,two): cast.remove(c)
left=ids(); d={k:(v,left[k]) for k,v in names.items() if v!=left[k]}; print("   left:",{k:v for k,v in d.items() if k not in("images","materials","node_groups","meshes")}); ok("all heroes away: the file has what it had",not {k for k in d if k not in ("materials","images","node_groups","meshes")} and not [x for k in KINDS for x in getattr(bpy.data,k) if cast.MARK in x],d)
""")
elif part=="moves":
    hero_file("Haze",("weapon_stand_idle","weapon_run_n")); hero_file("Abrams")
    blender(r"""
bpy.ops.wm.read_factory_settings(use_empty=True); base=ids(); sc=C.scene; sc.render.fps=60; sc.unit_settings.scale_length=.01; sc.cursor.location=(100,0,0)
c=cast.add(C,F+"/Haze_moves.blend"); r=cast.rig_in(c); a,b=low(c); ok("in a scene in centimetres it is as tall in centimetres",150<b[2]-a[2]<260 and abs(a[2])<3 and abs((a[0]+b[0])/2-100)<50,(a.round(1),b.round(1)))
acts=[x for x in bpy.data.actions]; ok("both animations came, with the hero's name",sorted(x.name for x in acts)==["Haze: weapon_run_n","Haze: weapon_stand_idle"] and all(x.use_fake_user for x in acts) and r.animation_data.action.name=="Haze: weapon_stand_idle",[x.name for x in acts])
act=r.animation_data.action; end=act.frame_range[1]; dur=end/60; hand=lambda f:(sc.frame_set(int(f),subframe=f%1),np.array(r.evaluated_get(C.evaluated_depsgraph_get()).pose.bones["hand_L"].matrix.translation))[1]
ok("it moves",np.ptp([hand(f) for f in range(0,int(end),7)],axis=0).max()>.001); ok("and goes round for as long as the scene lasts",np.allclose(hand(end*3+20),hand(20),atol=2e-3) and np.allclose(hand(20),hand(end+20),atol=2e-3),(hand(20),hand(end*3+20)))
at60=[hand(f*2) for f in (3,11,25)]; ok("the scene keeps its own speed",sc.render.fps==60)
bpy.ops.wm.read_factory_settings(use_empty=True); sc=C.scene; sc.render.fps=30; c=cast.add(C,F+"/Haze_moves.blend"); r=cast.rig_in(c); e2=r.animation_data.action.frame_range[1]; at30=[hand(f) for f in (3,11,25)]; ok("as fast as in the game at 30 and at 60 pictures a second",np.allclose(at60,at30,atol=1e-4) and abs(e2*2-end)<.01,(e2,end))
# the file itself says the same
g30=np.array(at30); bpy.ops.wm.open_mainfile(filepath=F+"/Haze_moves.blend"); r=checks.rig(); sc=C.scene; ok("and as in the hero's own file",np.allclose([hand(f) for f in (3,11,25)],g30,atol=1e-4))
sc.unit_settings.system="NONE"; ok("a scene without units counts in metres",cast._unit(sc)==1)
# one step back
bpy.ops.wm.read_factory_settings(use_empty=False); base=ids()
class Add(bpy.types.Operator):
    bl_idname="test.add"; bl_label="Add"; bl_options={"REGISTER","UNDO"}
    def execute(self,context): cast.add(context,F+"/Abrams.blend"); return {"FINISHED"}
class Away(bpy.types.Operator):
    bl_idname="test.away"; bl_label="Away"; bl_options={"REGISTER","UNDO"}
    def execute(self,context): cast.remove(cast.heroes()[0]); return {"FINISHED"}
bpy.utils.register_class(Add); bpy.utils.register_class(Away); bpy.ops.ed.undo_push(message="start"); was=everything()
bpy.ops.test.add("EXEC_DEFAULT",True); ok("added by a button",len(cast.heroes())==1); bpy.ops.ed.undo(); d=[x for x in differ(was,everything()) if "select" not in x[0]]; ok("Ctrl+Z takes it away whole",ids()==base and not d,d[:4]); bpy.ops.ed.redo(); ok("and again",len(cast.heroes())==1 and cast.rig_in(cast.heroes()[0]) and all(x.packed_file for x in bpy.data.images if cast.MARK in x)); n=ids()
bpy.ops.test.away("EXEC_DEFAULT",True); ok("taken away by a button",ids()==base,{k:v for k,v in ids().items() if v!=base[k]}); bpy.ops.ed.undo(); ok("Ctrl+Z brings it back",ids()==n and len(cast.heroes())==1); a,b=low(cast.heroes()[0]); ok("as tall as before",1.8<b[2]-a[2]<3.5,(a,b))
# a copy that the user made
c=cast.heroes()[0]; [o.select_set(o.name in c.all_objects) for o in C.view_layer.objects]; bpy.ops.object.duplicate(); mine=bpy.data.collections.new("Mine"); C.scene.collection.children.link(mine); copy=[o for o in C.selected_objects]; [(mine.objects.link(o),c.objects.unlink(o)) for o in copy]; names=[o.name for o in copy]; cast.remove(c); C.view_layer.update()
ok("a copy the user made stays whole",all(n in bpy.data.objects for n in names) and len(names)==5 and all(s.material and [1 for x in s.material.node_tree.nodes if x.type=="TEX_IMAGE" and x.image] for o in mine.objects for s in o.material_slots) and any(o.type=="ARMATURE" and o.animation_data.action for o in mine.objects),names)
# what can go wrong
def no(what,f,*a):
    n=ids()
    try: f(*a); ok(what,False)
    except Cannot as e: ok(what,ids()==n and len(str(e))>15 and "..." not in str(e),str(e))
no("a file that is gone",cast.add,C,F+"/nobody.blend"); open(T+"/bad.blend","w").write("no"); no("something that is no Blender file",cast.add,C,T+"/bad.blend"); x=bpy.data.collections.new("Plain"); no("a collection of the user's is never taken away",cast.remove,x)
bpy.ops.wm.read_factory_settings(use_empty=False); saved("plain.blend",False); bpy.ops.wm.read_factory_settings(use_empty=False); no("a file without a hero leaves nothing behind",cast.add,C,T+"/plain.blend")
# a file the user worked on: another light, a loose lamp, a bone with a shape, a picture beside it
bpy.ops.wm.open_mainfile(filepath=F+"/Abrams.blend"); r=checks.rig(); bpy.ops.object.mode_set(mode="OBJECT") if C.mode!="OBJECT" else None; r.location=(1,2,0); bpy.ops.object.light_add(); l=C.object; k=r.pose.bones["hand_L"].constraints.new("DAMPED_TRACK"); k.target=l; k.influence=0; bpy.ops.object.camera_add(); bpy.ops.mesh.primitive_cube_add(size=.2,location=(1,2,2.5)); hat=C.object; hat.name="Hat"
s=bpy.data.objects.new("Shape",bpy.data.meshes.new("Shape")); s.data.from_pydata([(0,0,0),(0,1,0)],[(0,1)],[]); r.pose.bones["head"].custom_shape=s; im=bpy.data.images.new("Paint",8,8); im.filepath_raw=T+"/paint.png"; im.file_format="PNG"; im.save(); bpy.data.images.remove(im); m=bpy.data.materials.new("Paint"); m.use_nodes=True; m.node_tree.nodes.new("ShaderNodeTexImage").image=bpy.data.images.load(T+"/paint.png"); hat.data.materials.append(m); saved("worked.blend",False)
bpy.ops.wm.read_factory_settings(use_empty=True); base=ids(); c=cast.add(C,T+"/worked.blend",(5,5,0)); r=cast.rig_in(c); hat=bpy.data.objects["Hat"]; C.view_layer.update(); ok("moved, with a hat: the feet are where they should be, and the hat above them",(r.matrix_world.translation-Vector((5,5,0))).length<1e-4 and (hat.matrix_world.translation-Vector((5,5,2.5))).length<1e-4 and hat.parent is r,(r.matrix_world.translation,hat.matrix_world.translation))
ok("its light and camera stay out",not bpy.data.lights and not bpy.data.cameras and not bpy.data.worlds); ok("the shape of a bone works and doesn't stand around",r.pose.bones["head"].custom_shape is bpy.data.objects["Shape"] and "Shape" not in C.scene.objects); os.remove(T+"/paint.png"); saved("w2.blend"); ok("a picture that lay beside the file is in this one",bpy.data.images["paint.png"].packed_file); cast.remove(cast.heroes()[0]); d={k:v for k,v in ids().items() if v!=base[k]}; ok("and all of it goes away again",not d,d)
# from Edit Mode
bpy.ops.wm.read_factory_settings(use_empty=False); o=bpy.data.objects["Cube"]; C.view_layer.objects.active=o; bpy.ops.object.mode_set(mode="EDIT"); c=cast.add(C,F+"/Abrams.blend"); ok("added while something is being edited",C.mode=="OBJECT" and C.object is cast.rig_in(c) and o.mode=="OBJECT",C.mode)
""")
print(f"{n_ok[0]} passed, {n_ok[1]} failed"); sys.stdout.flush(); os._exit(0)
