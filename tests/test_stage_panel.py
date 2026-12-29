"""The blank stage through the Deadlock panel: the panel asks, the studio answers, the open scene gets the light of a map and heroes, and is as before when all is taken out again. Never touches the user's own Blender."""
from base import *
import json, subprocess, threading; import numpy as np; sys.stdout.reconfigure(encoding="utf-8",errors="replace")
from tools import blender_addon as ba, blender_box as bb, setup_check as sc, stage as st
from app import blender_window as bw
part=sys.argv[1] if len(sys.argv)>1 else "panel"; exe=str(p2.load_manifest()["paths"].get("blender_exe") or "")
if not sc.is_it(sc.BY_KEY["blender"],exe): print("SKIP no Blender on this PC",flush=True); os._exit(0)
bw.FOLDER=T/"blender"; OWN=T/"profile"; (OWN/"config").mkdir(parents=True); os.environ["BLENDER_USER_RESOURCES"]=str(OWN); BOX=T/"blender"/"box"; BOX.mkdir(parents=True); (OWN/"config/deadlock_studio.json").write_text(json.dumps({"box":str(BOX)}))
START=f'''import bpy,sys,os,json,time,math
sys.dont_write_bytecode=True
import numpy as np
from types import SimpleNamespace as NS
assert os.path.normcase(bpy.utils.resource_path("USER")).startswith(os.path.normcase({str(T)!r})),"the user's own Blender"
def ok(name,c,extra=""): print("PASS" if c else "FAIL",name,extra if not c else "",flush=True)
T,BOX={str(T)!r},{str(BOX)!r}
sys.path.insert(0,{str(R/"blender_addon")!r}); import deadlock_studio as D; from deadlock_studio import box,cast,checks,stage; N=D.Now
D.register(); o=bpy.ops.deadlock; W=lambda:bpy.context.window_manager; S=lambda:bpy.context.scene
'''+r'''
def values(x,deep=2):
    # all settings of a thing, to compare it before and after
    out={}
    for p in x.bl_rna.properties:
        k=p.identifier
        if k in("rna_type","deadlock_stage","users","particle_edit","session_uid","original","is_evaluated","bl_rna","depsgraph","objects","all_objects","animation_data","filepath"): continue
        try: v=getattr(x,k)
        except Exception: continue
        if p.type=="POINTER": out[k]=None if v is None else v.name if isinstance(v,bpy.types.ID) else values(v,deep-1) if deep else 0
        elif p.type=="COLLECTION": out[k]=[values(i,deep-1) if deep and not isinstance(i,bpy.types.ID) else getattr(i,"name","") for i in v]
        else: out[k]=[round(float(z),6) for z in np.array(v).ravel()] if getattr(p,"is_array",False) and p.type!="BOOLEAN" else list(v) if getattr(p,"is_array",False) else round(v,6) if isinstance(v,float) else repr(v)
    return out
LOTS=("objects","lights","worlds","images","node_groups","collections","materials","meshes","armatures","actions","cameras","texts")
def whole():
    s=S(); out={"scene":values(s,3),"keys":sorted(s.keys()),"views":[(k,values(sh,0)) for k,sh in stage._views()]}
    for lot in LOTS: out[lot]=sorted(x.name for x in getattr(bpy.data,lot) if x.name!="Dots Stroke")  # Blender brings that one itself
    out["mine"]={x.name:values(x,1) for lot in("objects","materials","lights","worlds","cameras","node_groups") for x in getattr(bpy.data,lot) if x.name!="Dots Stroke"}
    return json.loads(json.dumps(out))
def other(a,b,at=""):
    if isinstance(a,dict) and isinstance(b,dict): return [x for k in {**a,**b} for x in other(a.get(k,"-"),b.get(k,"-"),at+"/"+k)]
    if isinstance(a,list) and isinstance(b,list) and len(a)==len(b): return [x for i,(p,q) in enumerate(zip(a,b)) for x in other(p,q,at+"/"+str(i))]
    return [] if a==b else [(at,str(a)[:90],str(b)[:90])]
def scene_of_mine():
    # a floor, a wall, a lamp, a world, a compositor and curves of the user's own
    bpy.ops.wm.read_homefile(use_factory_startup=True); s=S(); s.render.fps=30; s.view_settings.exposure=.3; s.render.engine="CYCLES"
    m=bpy.data.materials.new("plaster"); m.use_nodes=True; bpy.ops.mesh.primitive_plane_add(size=12); f=bpy.context.object; f.name="Floor"; f.data.materials.append(m); bpy.ops.mesh.primitive_cube_add(size=1,location=(0,3,1.5)); w=bpy.context.object; w.name="Wall"; w.scale=(12,.2,3); w.data.materials.append(m)
    bpy.data.meshes.remove(bpy.data.objects["Cube"].data); bpy.data.materials.remove(bpy.data.materials["Material"]); bpy.context.view_layer.update(); return s
seen=lambda c:[r for r in [cast.rig_in(c)] if r]
'''
def script(code,*args): s=T/"do.py"; s.write_text(START+code+"\nprint('ALL DONE')",encoding="utf-8"); return [exe,"-b","--factory-startup","--python-exit-code","1","--python",str(s),"--",*map(str,args)]
def tell(out):
    for x in out.splitlines():
        if x[:5] in("PASS ","FAIL ") or x[:3]=="   ": n_ok[x[:4]=="FAIL"]+=x[:3]!="   "; print(x[:900],flush=True)
    if "ALL DONE" not in out: ok("the script went through",False,out[-2500:])

if part=="panel":  # the panel alone, with answers made up here
    g=core.SafeGame(); g.cache=S/"cache"; g.cache.mkdir(exist_ok=True); [st.make(g,p,BOX/"stage"/p) for p in ("match","hideout")]
    r=subprocess.run(script(r'''
def status(age=0,**k): json.dump({"v":1,"open":time.time()-age,"heroes":[{"key":"abrams","name":"Abrams"},{"key":"haze","name":"Haze"}],"hero":"haze","parts":[],"files":[],"panel":D.VERSION,"places":[{"key":"match","name":"Match map"},{"key":"hideout","name":"Hideout"}],**k},open(BOX+"/status.json","w"))
asks=lambda:[json.load(open(BOX+"/"+f)) for f in os.listdir(BOX) if f.endswith(".json") and f!="status.json"]
def reply(good=True,text="Done.",file=""): rid=N.asked["id"]; [os.remove(BOX+"/"+f) for f in os.listdir(BOX) if f.endswith(".json") and f!="status.json"]; json.dump({"ok":good,"text":text,"file":file},open(BOX+"/"+rid+".answer.json","w")); D.listen()
status(places=[]); D.listen(); o.stage(); ok("an older studio: says so",N.said==D.OLDER and not N.asked and not asks(),N.said); o.add_hero(); ok("also for a hero",N.said==D.OLDER and not asks())
status(60); o.stage(); ok("the studio is closed: says so",N.said==D.CLOSED); status(); D.listen()
o.stage(); ok("the light is asked for",asks()==[{"v":1,"do":"stage","place":"match"}] and "Match map" in N.said,(asks(),N.said)); reply(False,"No."); ok("a no is shown",N.said=="No." and N.bad and not N.asked and not stage.on(S()))
o.stage(); reply(); ok("and it is there",stage.place(S())=="match" and N.scenes["Scene"]["name"]=="Match map" and "light of the Match map" in N.said and "light is still on" in N.said,(N.said,N.scenes)); W().deadlock_place="hideout"; D.listen(); ok("another one that was picked stays picked",W().deadlock_place=="hideout"); o.stage(); reply(); n_hide=1+len(json.load(open(BOX+"/stage/hideout/stage.json"))["lamps"]); ok("and changes the light",stage.place(S())=="hideout" and sum(stage.is_ours(x) for x in S().objects)==n_hide)
o.stage_remove(); ok("gone, and it says so",not stage.on(S()) and "old settings" in N.said and not N.scenes,(N.said,N.scenes))
# the studio took it and went away
def taken(ago): r=N.asked["id"]; os.makedirs(BOX+"/done",exist_ok=True); os.replace(BOX+"/"+r+".json",BOX+"/done/"+r+".json"); os.utime(BOX+"/done/"+r+".json",(time.time()-ago,)*2)
o.stage(); taken(5); status(since=time.time()-60); D.listen(); ok("the studio works on it: the panel waits",N.asked and not N.bad); status(since=time.time()-1); D.listen(); ok("the studio was started again meanwhile: the panel does not wait for ever",not N.asked and N.bad and "closed before" in N.said,N.said)
o.stage(); status(since=time.time()); D.listen(); ok("a new studio that has not seen it yet still takes it",bool(N.asked)); N.asked["at"]-=D.LONGEST+1; D.listen(); ok("no answer for very long: it gives up, and the question is gone",not N.asked and "no answer" in N.said and not asks(),(N.said,asks())); status(); D.listen()
keep=stage._sky; stage._sky=lambda *a:1/0; o.stage(); reply(); stage._sky=keep; ok("an error nobody thought of: plain words, nothing changed","Something went wrong" in N.said and "Location" not in N.said and N.bad and not N.asked and not stage.on(S()),N.said)
# the 3D views go along with undo
bpy.ops.ed.undo_push(message="0"); V=lambda:[sh.type for _k,sh in stage._views()]; was=V(); o.stage(); reply(); on=V(); bpy.ops.ed.undo(); ok("Ctrl+Z also sets the 3D views back",on!=was and V()==was and not stage.on(S()),(was,V())); bpy.ops.ed.redo(); ok("a step forward shows the stage again",V()==on and stage.on(S())); o.stage_remove("EXEC_DEFAULT",True); ok("the button sets them back",V()==was); bpy.ops.ed.undo(); ok("and that too can be undone",V()==on and stage.on(S())); o.stage_remove("EXEC_DEFAULT",True); ok("the first setting is never lost",V()==was)
o.stage(); reply(); bpy.ops.wm.read_homefile(use_factory_startup=True); ok("a new file has its own views",V()==was and stage.Views.shown is False,(V(),stage.Views.shown)); status(); D.listen()
o.stage(); bpy.ops.wm.read_homefile(use_factory_startup=True); reply(); ok("another file was opened meanwhile: nothing is done to it",not stage.on(S()) and "Another file" in N.said and N.bad and not N.asked,N.said)
two=bpy.data.scenes.new("Two"); o.stage(); bpy.context.window.scene=two; reply(); ok("nor to another scene",not stage.on(two) and "Another scene" in N.said,N.said); bpy.context.window.scene=bpy.data.scenes["Scene"]; o.stage(); S().name="Renamed"; reply(); ok("a new name is no other scene",stage.on(S()),N.said); o.stage_remove()
o.stage(); D.working,keep=(lambda w:True),D.working; reply(); D.listen(); ok("it waits while something is being moved",N.asked and not stage.on(S())); D.working=keep; D.listen(); ok("and comes after that",stage.on(S()) and not N.asked); o.stage_remove()
status(places=[{"key":"../match","name":"Far"}]); D.listen(); W().deadlock_place="../match"; o.stage(); d=asks(); ok("the name of a map is all that is asked",d[0]["place"]=="../match"); json.dump({"ok":True,"text":""},open(BOX+"/"+N.asked["id"]+".answer.json","w")); [os.remove(BOX+"/"+f) for f in os.listdir(BOX) if len(f)==37]; D.listen(); ok("a strange place is not looked at",not stage.on(S()) and N.bad,N.said); status(); D.listen()
o.add_hero(); ok("a hero for this scene",asks()==[{"v":1,"do":"hero","hero":"haze","add":True}],asks()); reply(file="..\\x.blend"); ok("a strange file isn't either","not there" in N.said and N.bad,N.said)
# in Edit Mode, one step back takes all of it away
bpy.context.view_layer.objects.active=bpy.data.objects["Cube"]; bpy.ops.ed.undo_push(message="before"); bpy.ops.object.mode_set("EXEC_DEFAULT",True,mode="EDIT"); bpy.ops.mesh.select_all("EXEC_DEFAULT",True,action="SELECT"); bpy.ops.transform.translate("EXEC_DEFAULT",True,value=(1,0,0)); o.stage(); reply(); ok("from Edit Mode",stage.on(S()) and bpy.context.mode=="OBJECT"); bpy.ops.ed.undo(); ok("Ctrl+Z takes it away",not stage.on(S()) and not N.scenes,N.scenes); bpy.ops.ed.redo(); ok("and back",stage.on(S()) and N.scenes)
# drawn with a layout that notes what it gets; whatever would work something out fails
import blf; ICONS=set(bpy.types.UILayout.bl_rna.functions["label"].parameters["icon"].enum_items.keys()); FACES=[]
class L:
    def __init__(self,less=0): self.less=less
    def box(self): return L(self.less+12)
    def column(self,align=False): return L(self.less)
    row=column
    def put(self,text,icon,button): FACES.append((text,icon,self.less+(16 if button else 0)+(20 if icon!="NONE" else 0)))
    def label(self,text="",icon="NONE"): self.put(text,icon,False)
    def prop(self,data,name,text=None): assert name in data.bl_rna.properties; self.put((text if text is not None else (data.bl_rna.properties[name].name+" 000.00")) if name.startswith(("sun","sky","fog","lamps","lamp_")) else "","NONE",True)
    def operator(self,op,text=None,icon="NONE"): t=getattr(bpy.types,"DEADLOCK_OT_"+op.split(".")[1]); self.put(t.bl_label if text is None else text,icon,True); return NS()
def draw(width):
    FACES.clear(); c=NS(preferences=bpy.context.preferences,region=NS(width=width),window_manager=W(),scene=S()); keep=[(m,k,getattr(m,k)) for m,k in((stage,"_state"),(cast,"heroes"),(checks,"look"),(checks,"shown"),(box,"status"))]; [setattr(m,k,None) for m,k,_v in keep]
    try: D.DEADLOCK_PT_panel.draw(NS(layout=L()),c)
    finally: [setattr(*x) for x in keep]
    u=c.preferences.system.ui_scale; blf.size(0,c.preferences.ui_styles[0].widget.points*u); return [(t,round(blf.dimensions(0,t)[0]),width-(36+less)*u) for t,i,less in FACES if blf.dimensions(0,t)[0]>width-(36+less)*u or i not in ICONS or "..." in t or "\u2026" in t]
def says(): return [t for t,_i,_l in FACES]
N.scenes={}; stage.remove(S()); D.see(); N.asked=None; status(); D.listen(); N.said=""; bad=draw(600); ok("wide: the button has its whole text",not bad and "Turn this scene into a stage" in says() and "Add this hero" in says() and "Take the stage away" not in says(),(bad,says()))
N.scenes={S().name:{"place":"match","name":"Match map","heroes":["Haze","Haze 2","A hero whose name somebody made very long"],"lamps":True}}; S().deadlock_stage.sun_turn=1; W().deadlock_place="hideout"
for w in(600,320,280,240,200,170): bad=draw(w); ok("%d wide: everything fits"%w,not bad,bad)
ok("a stage: sliders, the map's values, away, and another map",draw(600)==[] and {"Take the stage away","The map's own values","Use the light of this map","Sun direction 000.00","Fog strength 000.00","Haze 2"}<=set(says()),says()); status(60); D.Now.studio=None; draw(600); ok("the studio is closed: the sliders and the way back stay","Take the stage away" in says() and "Turn this scene into a stage" not in says() and "Haze 2" in says(),says())
status(places=[]); D.Now.studio=box.status(); N.scenes={}; draw(600); ok("an older studio: no button for it","Add this hero" not in says() and D.OLDER in says(),says())
'''),capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=240); tell(r.stdout+r.stderr*("ALL DONE" not in r.stdout))
elif part=="back":  # a hero's own file, and one with a part, that also hold a hero for the stage: nothing of that one comes back
    from app.mod_preview import Look, Preview; from tools import blender_link as bl, blender_part as bp
    g=core.SafeGame(); g.blender=exe; L=Look(g,g.hero("Haze")); i=Preview._find_idle(L); clip=[(i[0],bw.stem(i[0]),lambda:i[1])]; f=bw.make_file(g,L,None,clip,i[1]); act=bw.make_file(g,L,None,clip,i[1],to=T/"actor.blend"); ok("made under the name that was asked for",act==T/"actor.blend" and act.is_file() and f==bw.FOLDER/"Haze.blend")
    names=[b.name for b in L.asset.skeleton.bones]; best=max(((k,r) for k,r in L.pieces.regions.items() if r.prim.shown),key=lambda x:len(x[1].tri)); a,own,_k=L.compose({}); on=np.zeros(len(best[1].tri),bool); on[:400]=True; mine,rest=bp.gather(a,own,{best[0]:on}); q=T/"part.blend"; bp.make(exe,"Sleeve",L.asset,mine,rest,q,{"hero":"Haze","part":"Sleeve"})
    r=subprocess.run(script(r'''
for f in sys.argv[sys.argv.index("--")+1:]:
    bpy.ops.wm.open_mainfile(filepath=f); n=checks.look(); bpy.context.preferences.filepaths.save_version=0; c=cast.add(bpy.context,T+"/actor.blend",(2,0,0)); ok("the check says the same as before: "+os.path.basename(f),checks.look()==n,(n,checks.look())); bpy.ops.wm.save_mainfile()
''',f,q),capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=200); tell(r.stdout+r.stderr*("ALL DONE" not in r.stdout))
    x=bl.read(exe,f); ok("the hero's file: nothing has changed",not x["changed"] and not x["moves"],(x["changed"],list(x["moves"]))); ok("the part's file: nothing has changed",not bp.read(exe,q)["changed"])
else:  # with the real studio beside it
    opened=[]; bw.launch=lambda b,f:opened.append(f); w=make(); pump(until=lambda:w.game and w.hero and w.preview.look,limit=90); idle(w); ok("everything stays in the test's folder",w.blender.desk.box.folder==BOX,w.blender.desk.box.folder); before=dict(w.blender.notes); H=w.hero["id"]
    if w.game.blender!=exe: w.game.blender=exe
    code=r'''
def wait(limit=100):
    t=time.time()
    while N.asked and time.time()-t<limit: D.listen(); time.sleep(.1)
    return not N.asked
t=time.time()
while not (N.studio or {}).get("places") and time.time()-t<30: D.listen(); time.sleep(.2)
ok("the studio names its maps",[p["name"] for p in N.studio["places"]]==["Match map","Hideout","Sandbox"],N.studio); s=scene_of_mine(); bpy.ops.ed.undo_push(message="start"); was=whole(); D.listen()
W().deadlock_place="match"; t=time.time(); o.stage(); ok("the Match map",wait() and stage.place(s)=="match" and not N.bad,N.said); print("   the light took",round(time.time()-t,1),"s:",N.said)
now=whole(); d=[x for x in other(was["mine"],{k:v for k,v in now["mine"].items() if k in was["mine"]}) if "users" not in x[0]]; ok("the user's own things are as before",not d,d[:5])
p=s.deadlock_stage; sun=next(x for x in s.objects if stage.is_ours(x)); a=sun.data.energy; p.sun_strength=2; ok("the slider makes the sun stronger",abs(sun.data.energy-2*a)<1e-3); far=s.world.mist_settings.depth; p.fog_strength=4; ok("and the fog thicker",abs(s.world.mist_settings.depth*4-far)<far*1e-3); o.stage_own(); ok("the map's own values",p.sun_strength==1 and p.fog_strength==1 and abs(sun.data.energy-a)<1e-4)
W().deadlock_place="hideout"; o.stage(); ok("another map",wait() and stage.place(s)=="hideout",N.said)
lamps=[x for x in s.objects if "dms_stage_lamp" in x]; ok("Hideout has room lamps",len(lamps)>0,len(lamps))
e0=lamps[0].data.energy; p.lamps_strength=2.0; ok("lamps_strength scales room lamps",abs(lamps[0].data.energy-2*e0)<1e-3,(e0,lamps[0].data.energy))
p.lamp_shadows=True; ok("lamp_shadows enables shadows on closest 4 lamps",all(x.data.use_shadow==(x["dms_stage_lamp"]<4) for x in lamps))
W().deadlock_place="match"; o.stage(); wait(); p.sun_strength=1.5
for key in("hero_haze","hero_punkgoat"):
    W().deadlock_hero=key; t=time.time(); o.add_hero(); ok("added: "+key,wait() and not N.bad,N.said); print("  ",N.said,round(time.time()-t,1),"s")
c=cast.heroes(s); ok("two heroes, in the list too",[x.name for x in c]==["Haze","Billy"]==N.scenes[s.name]["heroes"],N.scenes); ok("side by side",abs((cast.rig_in(c[0]).matrix_world.translation-cast.rig_in(c[1]).matrix_world.translation).length-1.6)<1e-3,[tuple(cast.rig_in(x).matrix_world.translation) for x in c])
x=[q for q in c[1].all_objects if "jitter" in q.name]; ok("what the game shows only at times is not seen, like the shards around Billy",len(x)==3 and all(q.hide_render and not q.visible_get() for q in x),[q.name for q in c[1].all_objects]); r=cast.rig_in(c[0]); ac=r.animation_data.action; ok("they move, and go on for as long as the scene lasts",ac.frame_range[1]-ac.frame_range[0]>5 and all(x.modifiers for x in cast._curves(ac) if len(x.keyframe_points)>1),(ac.name,tuple(ac.frame_range)))
bpy.ops.ed.undo(); ok("Ctrl+Z takes one hero out",[x.name for x in cast.heroes()]==["Haze"]==N.scenes[S().name]["heroes"],N.scenes); bpy.ops.ed.redo(); s=S(); ok("and it comes again",len(cast.heroes())==2 and stage.on(s))
o.hero_pick(name="Haze"); ok("a hero is picked in the list",bpy.context.object is cast.rig_in(bpy.data.collections["Haze"]) and len(bpy.context.selected_objects)==1)
f,n=checks.look(); ok("only the user's own model is looked at",{x.name for x in checks.shown()}=={"Floor","Wall"} and not f and n<100,(f,n,[x.name for x in checks.shown()])); ok("the studio's hero is not taken for the user's",checks.rig() is None)
o.send(); ok("sent",wait() and not N.bad,N.said); ok("the heroes are still seen",all(not x.hide_viewport for x in seen(cast.heroes()[0])))
bpy.ops.wm.save_as_mainfile(filepath=T+"/stage scene.blend"); bpy.ops.wm.open_mainfile(filepath=T+"/stage scene.blend"); D.listen(); s=S(); ok("saved and opened again",stage.place(s)=="match" and s.deadlock_stage.sun_strength==1.5 and N.scenes[s.name]["heroes"]==["Haze","Billy"] and all(i.packed_file for i in bpy.data.images if i.source=="FILE"),N.scenes)
o.hero_out(name="Haze"); ok("one is taken out",[x.name for x in cast.heroes()]==["Billy"]==N.scenes[s.name]["heroes"] and "Haze" in N.said,N.said); o.hero_out(name="Haze"); ok("twice does no harm","not there" in N.said,N.said); bpy.context.view_layer.objects.active=cast.rig_in(cast.heroes()[0]); bpy.ops.object.mode_set(mode="POSE"); o.hero_out(name="Billy"); o.stage_remove(); ok("the stage too",not stage.on(s) and not N.scenes and "old settings" in N.said and "heroes stay" not in N.said,(N.said,N.scenes))
D.see(); d=[x for x in other(was,whole()) if "users" not in x[0]]; ok("everything is as it was",not d,d[:8]); left=[x.name for l in LOTS for x in getattr(bpy.data,l) if any(k in x for k in(cast.MARK,stage.MARK))]; ok("nothing of ours is left",not left,left[:5])
# a scene with nothing in it at all
bpy.ops.wm.read_homefile(use_empty=True,use_factory_startup=True); D.listen(); was=whole(); W().deadlock_place="sandbox"; o.stage(); ok("an empty scene",wait() and stage.place(S())=="sandbox" and not N.bad,N.said); o.add_hero(); wait(); ok("with a hero",len(cast.heroes())==1,N.said); o.stage_remove(); ok("the heroes stay when the stage goes, and it says so","heroes stay" in N.said and len(cast.heroes())==1,N.said); o.hero_out(name=cast.heroes()[0].name); d=other(was,whole()); ok("and empty again",not d,d[:8])
'''
    import model_swap; taken=[]; w.take_file=lambda f:taken.append(Path(f)); out=T/"out.txt"; p=subprocess.Popen(script(code),stdout=out.open("w"),stderr=subprocess.STDOUT); pump(until=lambda:p.poll() is not None,limit=260); p.poll() is None and p.kill(); tell(out.read_text(encoding="utf-8",errors="replace"))
    ok("the studio watches none of these files",w.blender.notes==before and not list(bw.FOLDER.glob("*.blend")) and not opened,(list(w.blender.notes),list(bw.FOLDER.iterdir()))); ok("and they are gone when the panel has them",[f.name for f in BOX.rglob("*.blend")]==[f.name for f in taken] and not list(BOX.rglob("*.npz")),list(BOX.rglob("*.blend"))); ok("the hero in the studio is the same",w.hero["id"]==H)
    names={q.mesh_name for q in model_swap.load_source(taken[0],exe).primitives} if taken else set(); ok("what was sent is only the user's own",names and all(n.startswith(("Plane","Cube","Floor","Wall")) for n in names),names)
    ok("no errors",not errors,errors); w.close(); pump(.6)
print(f"{n_ok[0]} passed, {n_ok[1]} failed"); sys.stdout.flush(); os._exit(0)
