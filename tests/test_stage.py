"""The light of the maps for Blender: what the studio reads from the game, and the stage in the open scene, which has to go again without a trace. Never touches the user's own Blender."""
from base import *
import json, subprocess; import numpy as np; sys.stdout.reconfigure(encoding="utf-8",errors="replace")
from tools import setup_check as sc, stage as st, world
part=sys.argv[1] if len(sys.argv)>1 else "read"; g=core.SafeGame(); g.cache=S/"cache"; g.cache.mkdir(exist_ok=True); OUT=T/"stages"  # not the real cache; it stays for the next run

if part=="read":  # needs the installed game
    a=np.random.default_rng(1).random((40,30,3)).astype(np.float32)*5; ok("a picture is read as it was written",np.abs(world.read_exr(st.write_exr(a))-a).max()<.003)
    for p in st.PLACES:
        t=time.time(); f=st.make(g,p,OUT/p); d=json.loads((f/"stage.json").read_text(encoding="utf-8")); sky=world.read_exr((f/"sky.exr").read_bytes()); print("  ",p,round(time.time()-t,1),"s",d["sun"]["turn"],d["sun"]["height"],d["sky"])
        ok(f"{p}: the sun, as wide as one step is long",abs(np.linalg.norm(d["sun"]["from"])-1)<1e-6 and 0<d["sun"]["height"]<90 and d["sun"]["strength"]>=0 and len(d["sun"]["color"])==3); ok("a sky all around",sky.shape[1]==2*sky.shape[0]<=2*st.WIDE and sky.shape[1]<=st.WIDE and sky.max()>.05 and np.isfinite(sky).all(),(sky.shape,sky.max()))
        ok("fog and curve",d["fog"]["end"]>d["fog"]["start"]>=0 and len(d["fog"]["color"])==3 and d["exposure"][0]<=d["exposure"][1] and st.curve(0,d["tone"])==0 and st.curve(99,d["tone"])==1 and .1<st.curve(.3,d["tone"])<.6,d["fog"]); ok("hideout has room lamps",(len(d.get("lamps") or [])>0) if p=="hideout" else not d.get("lamps"),len(d.get("lamps") or [])); t=time.time(); st.make(g,p,OUT/p); ok("the second time at once",time.time()-t<.5 and not list(f.glob("*.part")))
    d=json.loads((OUT/"match/stage.json").read_text()); px=255*(1.055*st.curve(1.0,d["tone"],.5)**(1/2.4)-.055); ok("white comes out as in a picture from the game",abs(px-239.9)<2,px)
    low=st._fog([{"classname":"env_gradient_fog","fogstart":"0","fogend":"5000","fogstartheight":"0","fogendheight":"1000","fogverticalexponent":"2","fogcolor":"[ 255, 0, 0 ]"}],500); ok("fog at the bottom is thinner higher up",abs(low["most"]-.25)<1e-9 and low["color"][0]==1 and low["color"][1]==0,low); ok("none is none",st._fog([],0)=={} and st._fog([{"classname":"env_cubemap_fog","StartDisabled":"true","cubemapfogenddistance":"9"}],0)=={})
    def no(name,want,f):
        try: f(); ok(name,False)
        except modkit.ModError as x: ok(name,want in str(x) and "..." not in str(x),str(x))
    no("a map nobody knows","doesn't know",lambda:st.make(g,"moon",OUT/"moon"))
    class Bare: pak=T/"game"/"pak01_dir.vpk"; cache=T/"c"; files={}
    (T/"c").mkdir(); (T/"game").mkdir(); no("no map in the game","no map",lambda:st.make(Bare(),"match",T/"x")); ok("and nothing is left behind",not (T/"x").exists() and not list((T/"c").iterdir()))
    (T/"game/maps").mkdir(); (T/"game/maps/dl_midtown.vpk").write_bytes(b"x"); Bare._cli=lambda *a:""; no("a map that can't be read","updating",lambda:st.make(Bare(),"match",T/"x")); ok("nothing half made",not list((T/"c"/"stage").iterdir()))
    print(f"{n_ok[0]} passed, {n_ok[1]} failed"); sys.stdout.flush(); os._exit(0)

exe=str(p2.load_manifest()["paths"].get("blender_exe") or "")
if not sc.is_it(sc.BY_KEY["blender"],exe): print("SKIP no Blender on this PC",flush=True); os._exit(0)
OWN=T/"profile"; (OWN/"config").mkdir(parents=True); os.environ["BLENDER_USER_RESOURCES"]=str(OWN)
for p in st.PLACES: st.make(g,p,OUT/p)
START=f'''import bpy,sys,os,json,math,types
sys.dont_write_bytecode=True
import numpy as np
from mathutils import Vector
assert os.path.normcase(bpy.utils.resource_path("USER")).startswith(os.path.normcase({str(T)!r})),"the user's own Blender"
def ok(name,c,extra=""): print("PASS" if c else "FAIL",name,extra if not c else "",flush=True)
T,OUT={str(T)!r},{str(OUT)!r}
pk=types.ModuleType("dms_t"); pk.__path__=[{str(R/"blender_addon"/"deadlock_studio")!r}]; sys.modules["dms_t"]=pk  # without the panel
from dms_t import stage; from dms_t.fixes import Cannot; stage.register(); S=lambda:bpy.context.scene
def values(x,deep=2,seen=()):
    """All settings of a thing, to compare it before and after."""
    out={{}}
    for p in x.bl_rna.properties:
        k=p.identifier
        if k in("rna_type","deadlock_stage","users","particle_edit","session_uid","original","is_evaluated","bl_rna","depsgraph","objects","all_objects","animation_data"): continue
        try: v=getattr(x,k)
        except Exception: continue
        if p.type=="POINTER": out[k]=None if v is None else v.name if isinstance(v,bpy.types.ID) else values(v,deep-1) if deep else 0
        elif p.type=="COLLECTION": out[k]=[values(i,deep-1) if deep and not isinstance(i,bpy.types.ID) else getattr(i,"name","") for i in v]
        else: out[k]=[round(float(z),6) for z in np.array(v).ravel()] if getattr(p,"is_array",False) and p.type!="BOOLEAN" else list(v) if getattr(p,"is_array",False) else round(v,6) if isinstance(v,float) else repr(v)
    return out
def whole(views=True):
    s=S(); out={{"scene":values(s,3),"keys":sorted(k for k in s.keys()),"in":sorted(o.name for o in s.objects),"under":[c.name for c in s.collection.children_recursive]}}
    for lot in("objects","lights","worlds","images","node_groups","collections","materials","meshes"): out[lot]=sorted(x.name for x in getattr(bpy.data,lot) if x.name!="Dots Stroke")  # Blender brings that one itself
    out["world"]=s.world and s.world.name; out["who"]=[o.name for o in bpy.context.selected_objects],getattr(bpy.context.view_layer.objects.active,"name","")
    if views: out["views"]=[(k,values(sh,0)) for k,sh in stage._views()]
    return json.loads(json.dumps(out))
def other(a,b,at=""):
    """Where two of them differ."""
    if isinstance(a,dict) and isinstance(b,dict): return [x for k in {{**a,**b}} for x in other(a.get(k,"-"),b.get(k,"-"),at+"/"+k)]
    if isinstance(a,list) and isinstance(b,list) and len(a)==len(b): return [x for i,(p,q) in enumerate(zip(a,b)) for x in other(p,q,at+"/"+str(i))]
    return [] if a==b else [(at,str(a)[:90],str(b)[:90])]
sun=lambda:next(o for o in S().objects if stage.is_ours(o))
def shot(eng="BLENDER_EEVEE",w=96,h=64,**k):
    s=S(); s.render.engine=eng; s.eevee.taa_render_samples=16; s.cycles.samples=16; s.cycles.use_denoising=False; s.render.resolution_x,s.render.resolution_y,s.render.resolution_percentage=w,h,100; s.render.dither_intensity=0; i=s.render.image_settings; i.file_format="PNG"; i.color_mode="RGBA"; i.color_depth="16"; s.render.filepath=T+"/shot.png"; bpy.ops.render.render(write_still=True)
    im=bpy.data.images.load(T+"/shot.png",check_existing=False); im.colorspace_settings.name="Non-Color"; p=np.array(im.pixels[:]).reshape(h,w,4); bpy.data.images.remove(im); return p
enc=lambda v:np.where(np.array(v)<=.0031308,12.92*np.array(v),1.055*np.maximum(v,1e-9)**(1/2.4)-.055)
def bare():
    bpy.ops.wm.read_homefile(use_empty=True,use_factory_startup=True); c=bpy.data.objects.new("cam",bpy.data.cameras.new("cam")); S().collection.objects.link(c); S().camera=c; return c
def lamp(color,at=(0,0,0),size=1,strength=1):
    bpy.ops.mesh.primitive_plane_add(size=size,location=at); o=bpy.context.object; m=bpy.data.materials.new("m"); m.use_nodes=True; m.node_tree.nodes.clear(); e=m.node_tree.nodes.new("ShaderNodeEmission"); e.inputs[0].default_value=(*color,1); e.inputs[1].default_value=strength; m.node_tree.links.new(e.outputs[0],m.node_tree.nodes.new("ShaderNodeOutputMaterial").inputs[0]); o.data.materials.append(m); return o
'''
def blender(code):
    s=T/"do.py"; s.write_text(START+code+"\nprint('ALL DONE')",encoding="utf-8"); r=subprocess.run([exe,"-b","--factory-startup","--python-exit-code","1","--python",str(s)],capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=240)
    for x in r.stdout.splitlines():
        if x[:5] in("PASS ","FAIL "): n_ok[x[:4]=="FAIL"]+=1; print(x,flush=True)
        elif x[:3]=="   ": print(x,flush=True)
    if "ALL DONE" not in r.stdout: ok("the script went through",False,(r.stdout+r.stderr)[-1800:])

if part=="back":  # it comes and goes, and the scene is what it was
    blender('''
was=whole(); said=stage.apply(S(),OUT+"/match"); ok("it is there",stage.on(S()) and stage.place(S())=="match" and stage.name(S())=="Match map" and S().world.name=="Deadlock Sky"); ok("the user's own light is named",len(said)==1 and "Your own light is still on" in said[0],said); ok("one collection, everything marked",[c.name for c in S().collection.children]==["Collection","Deadlock Stage"] and sun().type=="LIGHT" and all(stage.is_ours(x) for x in(S().world,S().compositing_node_group,sun().data)))
ok("who is picked stays",whole()["who"]==was["who"]); ok("the views show it",all(sh.type=="MATERIAL" and sh.use_scene_world and sh.use_scene_lights for _k,sh in stage._views()))
n_hide=1+len(json.load(open(OUT+"/hideout/stage.json"))["lamps"])
stage.apply(S(),OUT+"/match"); stage.change(S(),"hideout"); ok("another map, by its name",stage.place(S())=="hideout"); count=lambda:[sum(stage.is_ours(x) for x in lot) for lot in(bpy.data.objects,bpy.data.lights,bpy.data.worlds,bpy.data.images,bpy.data.node_groups,bpy.data.collections)]; ok("never two",count()==[n_hide,n_hide,1,1,1,1],count())
ok("taken away",stage.remove(S()) and not stage.on(S())); d=other(was,whole()); ok("nothing is different from before",not d,d[:6]); ok("twice does no harm",not stage.remove(S()) and not other(was,whole()))
# settings of one's own
s=S(); v=s.view_settings; v.view_transform="AgX"; v.look="AgX - Punchy"; v.exposure=.7; v.gamma=1.2; v.use_curve_mapping=True; c=v.curve_mapping; c.curves[3].points.new(.3,.6); c.curves[0].points[1].location=(1,.8); c.black_level=(.1,.1,.1); c.tone="FILMLIKE"; c.update(); s.render.engine="BLENDER_WORKBENCH"; s.view_layers[0].use_pass_mist=True; s.render.use_compositing=False; sh=next(stage._views())[1]; sh.type="WIREFRAME"
t=bpy.data.node_groups.new("Mine","CompositorNodeTree"); t.interface.new_socket("Image",in_out="OUTPUT",socket_type="NodeSocketColor"); r=t.nodes.new("CompositorNodeRLayers"); n=t.nodes.new("CompositorNodeInvert"); t.links.new(r.outputs[0],n.inputs["Color"]); t.links.new(n.outputs[0],t.nodes.new("NodeGroupOutput").inputs[0]); s.compositing_node_group=t; s.world.use_fake_user=False
was=whole(); stage.apply(s,OUT+"/sandbox"); ok("an engine without light is changed",s.render.engine=="BLENDER_EEVEE"); ok("the user's world and compositor are held",bpy.data.worlds["World"].users==1 and t.users==1,(bpy.data.worlds["World"].users,t.users)); f=T+"/stage.blend"; bpy.ops.wm.save_as_mainfile(filepath=f); bpy.ops.wm.open_mainfile(filepath=f)
ok("saved and opened again it is still there",stage.on(S()) and stage.place(S())=="sandbox" and "World" in bpy.data.worlds and S().world.node_tree and all(i.packed_file for i in bpy.data.images if stage.is_ours(i))); stage.remove(S()); d=[x for x in other(was,whole()) if "/filepath" not in x[0]]; ok("and everything comes back, also after that",not d,d[:6])
# undo
bpy.ops.wm.read_homefile(use_factory_startup=True); bpy.ops.ed.undo_push(message="a"); was=whole(False); stage.apply(S(),OUT+"/match"); bpy.ops.ed.undo_push(message="b"); now=whole(False); ok("a step back takes it away",bpy.ops.ed.undo()=={"FINISHED"} and not other(was,whole(False)),other(was,whole(False))[:4]); bpy.ops.ed.redo(); ok("a step forward brings it back",stage.on(S()) and not other(now,whole(False)),other(now,whole(False))[:4])
bpy.ops.deadlock.stage_remove(); bpy.ops.ed.undo_push(message="c"); d=other(was,whole(False)); ok("the button takes it away",not d,d[:4]); bpy.ops.ed.undo(); ok("and that can be undone too",stage.on(S()) and sun().data.energy>3); stage.remove(S())
# what the user did to it meanwhile
stage.apply(S(),OUT+"/match"); mine=bpy.data.objects["Cube"]; bpy.data.collections["Deadlock Stage"].objects.link(mine); S().collection.children[0].objects.unlink(mine); w=bpy.data.worlds.new("Newer"); S().world=w; stage.remove(S()); ok("a thing of the user's in our collection stays","Cube" in S().objects); ok("a world the user picked meanwhile stays",S().world==w)
stage.apply(S(),OUT+"/match"); bpy.data.objects.remove(sun()); bpy.data.worlds.remove(S().world); stage.live(S()); ok("with pieces thrown away by hand it still goes",stage.remove(S()) and S().world==w and not count()[0] and not any(count()),count())
two=bpy.data.scenes.new("Two"); a=S(); stage.apply(a,OUT+"/match"); stage.apply(two,OUT+"/hideout"); stage.remove(a); ok("each scene has its own",stage.place(two)=="hideout" and not stage.on(a) and sum(stage.is_ours(o) for o in two.objects)==n_hide); stage.remove(two); ok("a scene without a world has none again",two.world is None and not any(count()),count())
# a linked copy of the scene has the same sun
bpy.ops.wm.read_homefile(use_factory_startup=True); a=S(); stage.apply(a,OUT+"/match"); bpy.ops.scene.new(type="LINK_COPY"); c=S(); stage.remove(c); ok("a linked copy: gone from one, there in the other",not any(stage.is_ours(o) for o in c.objects) and sum(stage.is_ours(o) for o in a.objects)==1 and stage.on(a)); stage.remove(a); ok("then from both, and only the user's things are left",not any(count()) and "Cube" in a.objects and "Cube" in c.objects,count())
stage.apply(a,OUT+"/match"); bpy.context.window.scene=a; bpy.ops.scene.new(type="FULL_COPY"); c=S(); stage.remove(a); ok("a full copy keeps its own",sum(stage.is_ours(o) for o in c.objects)==1 and not any(stage.is_ours(o) for o in a.objects)); stage.remove(c); ok("and lets it go",not any(count()),count()); bpy.data.scenes.remove(c)
# the 3D views with two stages: only the last one that goes sets them back
T3=lambda:[sh.type for _k,sh in stage._views()]; was=T3(); b=bpy.data.scenes.new("B"); stage.apply(a,OUT+"/match"); stage.apply(b,OUT+"/hideout"); stage.change(b,"sandbox"); stage.remove(a); ok("one stage is left, and the views still show it",set(T3())=={"MATERIAL"}); stage.remove(b); ok("the last one sets the views back",T3()==was,(was,T3())); bpy.data.scenes.remove(b)
# the layer: passes of one's own, and another name meanwhile
l=S().view_layers[0]; [setattr(l.aovs.add(),"name",n) for n in("one","two")]; l.active_aov_index=0; was=whole(); stage.apply(S(),OUT+"/match"); stage.remove(S()); d=other(was,whole()); ok("own passes: the picked one stays picked",not d,d[:5]); stage.apply(S(),OUT+"/match"); l.name="Renamed"; stage.remove(S()); ok("a layer with a new name is put back too",[x.name for x in l.aovs]==["one","two"] and not l.use_pass_mist and l.active_aov_index==0,([x.name for x in l.aovs],l.use_pass_mist))
# another unit scale while it is on
stage.apply(S(),OUT+"/match"); m=S().world.mist_settings; f=m.start; p=S().deadlock_stage; p.sun_strength=.5; stage.keep_up(S()); ok("nothing to do",m.start==f); S().unit_settings.scale_length=.01; stage.keep_up(S()); ok("the fog follows the unit scale, the sliders stay",abs(m.start/f-100)<.01 and p.sun_strength==.5,(f,m.start)); stage.remove(S())
w=bpy.data.worlds.new("Newer"); S().world=w
d=json.load(open(OUT+"/match/stage.json"))
for i,(k,v) in enumerate((("sky",5),("sun",{}),("sun",1),("tone",{}),("bloom",None),("exposure",[0]))):
    f=T+"/broken%d"%i; os.makedirs(f); open(f+"/sky.exr","wb").close(); json.dump({**d,k:v},open(f+"/stage.json","w"))
    try: stage.apply(S(),f); ok("a broken file",False)
    except Cannot as e: ok("a broken file is refused in plain words: "+k,"Load it again" in str(e) and not stage.on(S()))
for bad in("nowhere","match_x"):
    try: stage.apply(S(),OUT+"/"+bad); ok("a folder that isn't one",False)
    except Cannot as e: ok("a folder that isn't one is refused, and nothing is changed","Load it again" in str(e) and not stage.on(S()) and S().world==w,str(e))
stage._sky,keep=(lambda *a:1/0),stage._sky; was=whole()
try: stage.apply(S(),OUT+"/match")
except ZeroDivisionError: pass
stage._sky=keep; d=other(was,whole()); ok("an error in the middle leaves nothing behind",not d,d[:5])
stage.unregister(); ok("the settings go with the panel",not hasattr(S(),"deadlock_stage")); stage.register()
''')
elif part=="light":  # sun, sky, fog and curve against the exact numbers
    blender('''
c=bare(); stage.apply(S(),OUT+"/match"); d=json.load(open(OUT+"/match/stage.json")); p=S().deadlock_stage; tone=lambda v:enc([stage.curve(x,d["tone"],d["exposure"][1]) for x in v])
to=Vector(d["sun"]["from"]); to=Vector((to.y,-to.x,to.z)); got=sun().matrix_world.to_3x3()@Vector((0,0,1)); ok("the sun shines from where it does in the game, seen from the heroes",(got-to).length<1e-4,(got,to))
glow=next(n for n in S().compositing_node_group.nodes if n.type=="GLARE"); glow.mute=True; W=256; o=lamp((1,.3,.1)); t=o.data.materials[0].node_tree; e=next(n for n in t.nodes if n.type=="EMISSION"); x=t.nodes.new("ShaderNodeSeparateXYZ"); t.links.new(t.nodes.new("ShaderNodeTexCoord").outputs["Generated"],x.inputs[0]); t.links.new(x.outputs[0],e.inputs[1]); e.inputs[1].default_value=1
c.data.type="ORTHO"; c.data.ortho_scale=1; c.location=(0,0,2)
for eng in("BLENDER_EEVEE","CYCLES"):
    px=shot(eng,W,16)[8,:,:3]; want=np.stack([tone(((np.arange(W)+.5)/W)*k) for k in(1,.3,.1)],1); off=np.abs(px-want)[2:-2].max()*255; ok("the game's curve, "+eng,off<.6,off); print("   off by at most",round(off,2),"of 255",eng)
# a white, dull floor: the sun alone, then the sky alone
bpy.data.objects.remove(o); bpy.ops.mesh.primitive_plane_add(size=50); o=bpy.context.object; m=bpy.data.materials.new("w"); m.use_nodes=True; m.node_tree.nodes.clear(); b=m.node_tree.nodes.new("ShaderNodeBsdfDiffuse"); b.inputs[0].default_value=(.5,.5,.5,1); m.node_tree.links.new(b.outputs[0],m.node_tree.nodes.new("ShaderNodeOutputMaterial").inputs[0]); o.data.materials.append(m)
p.sky_strength=0; got=shot("CYCLES")[32,48,:3]; want=tone([.5*k*d["sun"]["strength"]*math.sin(math.radians(d["sun"]["height"])) for k in d["sun"]["color"]]); ok("the sun is as strong as in the game",np.abs(got-want).max()<.01,(got,want)); a=got; p.sun_strength=.5; ok("half of it by the slider",(shot("CYCLES")[32,48,:3]<a-.05).all()); p.sun_strength=0; p.sky_strength=1; got=shot("CYCLES")[32,48,:3]; ok("the sky lights too",(got>.1).all(),got); p.sky_strength=2; ok("twice as much",(shot("CYCLES")[32,48,:3]>got*1.2).all())
p.sun_turn=1; p.sun_height=.2; p.fog_strength=3; bpy.ops.deadlock.stage_own(); ok("the map's own values again",abs(sun().data.energy-math.pi*d["sun"]["strength"])<1e-4 and (sun().matrix_world.to_3x3()@Vector((0,0,1))-to).length<1e-4 and p.fog_strength==1 and p.sky_strength==1); bpy.data.objects.remove(o)
# which way the sky lies
c.data.type="PERSP"; c.data.angle=math.radians(4); c.location=(0,0,0); im=next(i for i in bpy.data.images if stage.is_ours(i)); w,h=im.size; q=np.array(im.pixels[:],np.float32).reshape(h,w,4)
for yaw,up in((0,20),(90,40),(-90,40),(180,3),(45,60)):
    y,u=math.radians(yaw),math.radians(up); c.rotation_euler=Vector((math.cos(u)*math.sin(y),-math.cos(u)*math.cos(y),math.sin(u))).to_track_quat("-Z","Y").to_euler(); want=tone(q[int((.5+up/180)*h),int(-yaw/360%1*w)%w,:3]); got=shot(w=32,h=32)[16,16,:3]; ok("the sky at %d, %d"%(yaw,up),np.abs(got-want).max()<.01,(got,want))
# fog in scenes of other sizes, and the edges of things
def fog(dist,unit,eng="BLENDER_EEVEE"):
    f=d["fog"]; a=min(1,max(0,(dist*unit/.0254-f["start"])/(f["end"]-f["start"])))**f["falloff"]*f["most"]; o=lamp((0,0,0),(0,dist,0),dist*.3); o.rotation_euler=(math.pi/2,0,0); c.rotation_euler=(math.pi/2,0,0); c.data.clip_end=9e5; got=shot(eng)[32,48,:3]; bpy.data.objects.remove(o); return np.abs(got-tone([z*a for z in f["color"]])).max(),got
for dist in(10,100,400,900): e=fog(dist,1); ok("fog at %d m"%dist,e[0]<.01,e)
e=fog(400,1,"CYCLES"); ok("and in Cycles",e[0]<.01,e); u=S().unit_settings; u.system="METRIC"; u.scale_length=.01; stage.live(S()); e=fog(40000,.01); ok("in a scene in centimetres",e[0]<.01,e); u.system="NONE"; stage.live(S()); e=fog(400,1); ok("in one without a unit",e[0]<.01,e)
p.fog_strength=0; o=lamp((0,0,0),(0,400,0),60); o.rotation_euler=(math.pi/2,.4,0); a=shot(); p.fog_strength=1e-3; b=shot(); ok("a thing far away has no bright or dark edge",np.abs(a-b).max()<.01,np.abs(a-b).max()); p.fog_strength=0; o.location=(0,30,0); o.scale=(.02,.02,.02); a=shot(); p.fog_strength=1; b=shot(); ok("nor one that is near",np.abs(a-b).max()<.02,np.abs(a-b).max())
S().render.film_transparent=True; b=shot(); ok("without a background it stays clear",b[2,2,3]==0 and b[32,48,3]>.99,(b[2,2],b[32,48])); S().render.film_transparent=False
# with a compositor of one's own
stage.remove(S()); s=S(); t=bpy.data.node_groups.new("Mine","CompositorNodeTree"); t.interface.new_socket("Image",in_out="OUTPUT",socket_type="NodeSocketColor"); t.interface.new_socket("Image",in_out="INPUT",socket_type="NodeSocketColor"); n=t.nodes.new("CompositorNodeInvert"); t.links.new(t.nodes.new("NodeGroupInput").outputs[0],n.inputs["Color"]); t.links.new(n.outputs[0],t.nodes.new("NodeGroupOutput").inputs[0]); o.scale=(1,1,1)
stage.apply(s,OUT+"/match"); a=shot()[32,48,:3]; s.compositing_node_group=t; said=stage.apply(s,OUT+"/match"); b=shot()[32,48,:3]; ok("the user's own compositor goes on working",a.max()<.05 and b.min()>.9 and s.compositing_node_group!=t,(a,b,said)); stage.remove(s); ok("and is back",s.compositing_node_group==t)
ok("nothing to say about it",not said,said); s.render.use_compositing=False; said=stage.apply(s,OUT+"/match"); b=shot()[32,48,:3]; ok("one that is switched off stays off",b.max()<.05 and not said,(b,said)); stage.remove(s); ok("and is there again, off",s.compositing_node_group==t and not s.render.use_compositing); s.render.use_compositing=True
t.nodes.clear(); t.links.new(t.nodes.new("CompositorNodeRLayers").outputs[0],t.nodes.new("NodeGroupOutput").inputs[0]); said=stage.apply(s,OUT+"/match"); ok("one that takes the picture itself: the user hears that the fog is missing",len(said)==1 and "without the fog" in said[0],said); stage.remove(s)
''')
print(f"{n_ok[0]} passed, {n_ok[1]} failed"); sys.stdout.flush(); os._exit(0)
