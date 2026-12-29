"""The map of real matches for Blender, in parts and thing by thing. Without a word: made-up things. "sandbox" (3 minutes) or "match" (5 minutes): the installed map, only read.
LOADER is the shortest way to show a package of tools/map_parts.py in Blender: which picture, light and paint goes where. The add-on can be built after it."""
from base import *
import json, re, subprocess, threading, types
import numpy as np
from tools import blender_link, map_ents as me, map_lamps as ml, map_light as L, map_parts as mp, map_scene as ms
def stopped(f,*a,**k):
    """What it says when it doesn't work, "" when it does."""
    try: f(*a,**k); return ""
    except modkit.ModError as e: return str(e) or "?"
def end(): print(f"{n_ok[0]} passed, {n_ok[1]} failed"); sys.stdout.flush(); os._exit(0)
C=lambda **k:{"place":"match","areas":["york"],**k}
place=sys.argv[1] if len(sys.argv)>1 else ""

LOADER=r'''"""Shows a package of tools/map_parts.py in Blender: how its parts belong together. Runs in the background."""
import bpy, json, os, sys, time
import numpy as np
from mathutils import Matrix, Vector
INCH = 0.0254
SIDES = (("nx", 3, "Y", 0), ("px", 2, "Y", 1), ("py", 0, "X", 1), ("ny", 1, "X", 0), ("pz", 4, "Z", 1), ("nz", 5, "Z", 0))
def group():
    """The light around a thing, by where its surface looks: the object has six colours, dms_px to dms_nz, in Blender's axes."""
    g = bpy.data.node_groups.new("Light around", "ShaderNodeTree"); g.interface.new_socket("Light", in_out="OUTPUT", socket_type="NodeSocketVector"); N, L = g.nodes.new, g.links.new; geo, out, last = N("ShaderNodeNewGeometry"), N("NodeGroupOutput"), None
    for sign, names in ((1, ("dms_px", "dms_py", "dms_pz")), (-1, ("dms_nx", "dms_ny", "dms_nz"))):
        a = N("ShaderNodeVectorMath"); a.operation = "MULTIPLY"; a.inputs[1].default_value = (sign,) * 3; L(geo.outputs["Normal"], a.inputs[0]); b = N("ShaderNodeVectorMath"); b.operation = "MAXIMUM"; L(a.outputs[0], b.inputs[0]); b.inputs[1].default_value = (0, 0, 0)
        c = N("ShaderNodeVectorMath"); c.operation = "MULTIPLY"; L(b.outputs[0], c.inputs[0]); L(b.outputs[0], c.inputs[1]); s = N("ShaderNodeSeparateXYZ"); L(c.outputs[0], s.inputs[0])
        for i, name in enumerate(names):
            at = N("ShaderNodeAttribute"); at.attribute_type = "OBJECT"; at.attribute_name = name; m = N("ShaderNodeVectorMath"); m.operation = "SCALE"; L(at.outputs["Vector"], m.inputs[0]); L(s.outputs[i], m.inputs["Scale"])
            if last is None: last = m.outputs[0]
            else: p = N("ShaderNodeVectorMath"); L(last, p.inputs[0]); L(m.outputs[0], p.inputs[1]); last = p.outputs[0]
    L(last, out.inputs[0]); return g
def material(m, folder, light, around):
    x = bpy.data.materials.new(m["name"]); x.use_nodes = True; t = x.node_tree; t.nodes.clear(); N, L = t.nodes.new, t.links.new
    def vec(how, a, b, c=None):
        n = N("ShaderNodeVectorMath"); n.operation = how
        for i, v in enumerate((a, b, c)):
            if v is not None:
                if isinstance(v, bpy.types.NodeSocket): L(v, n.inputs[i])
                else: n.inputs[i].default_value = v
        return n.outputs[0]
    def mix(by, a, b):
        n = N("ShaderNodeMix"); n.data_type = "RGBA"; q = [s for s in n.inputs if s.enabled]
        for s, v in zip(q, (by, a, b)):
            if isinstance(v, bpy.types.NodeSocket): L(v, s)
            else: s.default_value = (*v, 1) if hasattr(v, "__len__") else v
        return next(s for s in n.outputs if s.enabled)
    def pic(f, data=False, uv="UVMap"):
        n = N("ShaderNodeTexImage"); n.image = bpy.data.images.load(os.path.join(folder, f), check_existing=True)
        if data: n.image.colorspace_settings.name = "Non-Color"
        else: n.image.alpha_mode = "CHANNEL_PACKED"
        u = N("ShaderNodeUVMap"); u.uv_map = uv; L(u.outputs[0], n.inputs[0]); return n
    paint = N("ShaderNodeAttribute"); paint.attribute_name = "Color"; info = N("ShaderNodeObjectInfo"); tint = vec("MULTIPLY", paint.outputs["Color"], info.outputs["Color"]); alpha = m.get("opacity", 1.0); color = m["color"]
    if m.get("picture"):
        p = pic(m["picture"]); color = p.outputs[0]
        if m.get("mask"): tint = mix(p.outputs[1], (1, 1, 1), tint)
        if m["how"] in ("cut", "clear", "add"): alpha = p.outputs[1]
    color = vec("MULTIPLY", color, tint)
    if m.get("picture2") or m.get("color2"):
        c = m.get("color2")
        if m.get("picture2"): c = pic(m["picture2"]).outputs[0]
        color = mix(paint.outputs["Alpha"], color, vec("MULTIPLY", c, paint.outputs["Color"]))
    if m["lit"]:
        a = N("ShaderNodeAttribute"); a.attribute_name = "Light"; n = N("ShaderNodeTexImage"); n.image = light; n.extension = "EXTEND"; L(a.outputs["Vector"], n.inputs[0]); shine = n.outputs[0]
    else: n = N("ShaderNodeGroup"); n.node_tree = around; shine = n.outputs[0]
    out = color if m.get("plain") else vec("MULTIPLY", color, shine)
    if m.get("glow") and max(m["glow"]) > .001:
        own = m.get("own", 0); g = vec("MULTIPLY", vec("MULTIPLY_ADD", color, (own,) * 3, (1 - own,) * 3), m["glow"])
        if m.get("glow_picture"): g = vec("MULTIPLY", g, pic(m["glow_picture"], m["glow_mask"], m.get("glow_uv", "UVMap")).outputs[0])
        out = vec("ADD", out, g)
    if m["how"] == "add": out = vec("SCALE", out, None); L(alpha, out.node.inputs["Scale"]) if isinstance(alpha, bpy.types.NodeSocket) else setattr(out.node.inputs["Scale"], "default_value", alpha)
    e, end = N("ShaderNodeEmission"), N("ShaderNodeOutputMaterial"); L(out, e.inputs[0]); s = e.outputs[0]
    if m["how"] == "add": n = N("ShaderNodeAddShader"); L(s, n.inputs[0]); L(N("ShaderNodeBsdfTransparent").outputs[0], n.inputs[1]); s = n.outputs[0]
    elif m["how"] in ("cut", "clear"):
        n = N("ShaderNodeMixShader"); L(N("ShaderNodeBsdfTransparent").outputs[0], n.inputs[1]); L(s, n.inputs[2]); s = n.outputs[0]
        if isinstance(alpha, bpy.types.NodeSocket) and m["how"] == "cut": q = N("ShaderNodeMath"); q.operation = "GREATER_THAN"; q.inputs[1].default_value = .5; L(alpha, q.inputs[0]); L(q.outputs[0], n.inputs[0])
        elif isinstance(alpha, bpy.types.NodeSocket): L(alpha, n.inputs[0])
        else: n.inputs[0].default_value = alpha
        x.surface_render_method = "BLENDED" if m["how"] == "clear" else "DITHERED"
    L(s, end.inputs[0]); x.use_backface_culling = False; return x
def load(folder, coll, keep=None):
    """{"objects": number, "seconds": {...}}"""
    t = time.time(); d = json.load(open(os.path.join(folder, "parts.json"), encoding="utf-8")); f = d["files"]; z = dict(np.load(os.path.join(folder, f["things"]))); at = lambda x: os.path.join(folder, x); took = {}
    if keep is not None:  # only some of the things
        k = np.flatnonzero(keep(z)); many = np.diff(z["slot"])[k]; first = z["slot"][k]; start = np.concatenate([[0], np.cumsum(many)]); z["slots"] = z["slots"][np.repeat(first - start[:-1], many) + np.arange(start[-1])]
        z.update({n: z[n][k] for n in ("id", "more", "kind", "areas", "mesh", "matrix", "lo", "hi", "tint", "around", "rows")}); z["slot"] = start
    meshes = {}; need = np.unique(z["mesh"])
    for i, lib in enumerate(f["libs"]):
        names = [f"m{m}" for m in need[z["lib_of"][need] == i]]
        if not names: continue
        with bpy.data.libraries.load(at(lib), link=True) as (_src, dst): dst.meshes = list(names)
        meshes.update(zip((int(n[1:]) for n in names), dst.meshes))
    took["link"] = time.time() - t; t = time.time(); light = bpy.data.images.load(at(f["light"])); g = group(); used = set(z["slots"].tolist()); mats = [material(m, folder, light, g) if i in used else None for i, m in enumerate(d["materials"])]; took["materials"] = time.time() - t; t = time.time()
    colls = []
    for k in d["kinds"]: c = bpy.data.collections.new(k); coll.children.link(c); colls.append(c)
    for i, uid in enumerate(z["id"]):
        o = bpy.data.objects.new(str(uid), meshes[int(z["mesh"][i])]); o.matrix_world = Matrix(z["matrix"][i].tolist()); c = z["tint"][i, :3]; o.color = (*np.where(c <= .04045, c / 12.92, ((c + .055) / 1.055) ** 2.4), 1)
        s = z["slots"][z["slot"][i]:z["slot"][i + 1]]; o["dms_id"] = str(uid); o["dms_areas"] = int(z["areas"][i])
        for j, m in enumerate(s): o.material_slots[j].link = "OBJECT"; o.material_slots[j].material = mats[m]
        if not all(d["materials"][m]["lit"] for m in s):
            for name, k, _a, _b in SIDES: o["dms_" + name] = [float(v) for v in z["around"][i, k]]
        colls[z["kind"][i]].objects.link(o)
    took["objects"] = time.time() - t; return d, z, took
'''
SHOW=LOADER+r'''
job=json.loads(sys.argv[-1]); bpy.ops.wm.read_factory_settings(use_empty=True); sc=bpy.context.scene; d,z,_took=load(job["folder"],sc.collection); o=[x for x in sc.objects if x.type=="MESH"]
sc.view_layers[0].update(); box=[]; at={n:i for i,n in enumerate(z["id"].tolist())}
for x in o[::max(1,len(o)//400)]:
    p=np.empty(len(x.data.vertices)*3,np.float32); x.data.vertices.foreach_get("co",p); m=np.array(x.matrix_world); p=(p.reshape(-1,3)@m[:3,:3].T+m[:3,3])/INCH; i=at[x["dms_id"]]; w=np.stack([-p[:,1],p[:,0],p[:,2]],1); box.append(float(max((z["lo"][i]-w.min(0)).max(),(w.max(0)-z["hi"][i]).max())))
bits=sum(1<<d["areas"].index(k) for k in job.get("stay",())); left=sorted(x["dms_id"] for x in o if x["dms_areas"]&bits)
print("GOT"+json.dumps({"objects":len(o),"missing":sum(m.is_missing for m in bpy.data.meshes),"triangles":sum(len(m.polygons) for m in bpy.data.meshes),"box":max(box),"left":left,"empty":sum(s.material is None for x in o for s in x.material_slots),"slots":all(len(x.material_slots)==z["slot"][at[x["dms_id"]]+1]-z["slot"][at[x["dms_id"]]] for x in o),
 "inside":[sum("UVInside" in x.data.uv_layers for x in o),all("UVInside" in x.data.uv_layers for i,x in enumerate(o) if any(d["materials"][m].get("glow_uv") for m in z["slots"][z["slot"][at[x["dms_id"]]]:z["slot"][at[x["dms_id"]]+1]]))],
 "light":all("Light" in x.data.attributes for x in o if any(s.material and any(n.type=="TEX_IMAGE" and n.image and n.image.name.startswith("light") for n in s.material.node_tree.nodes) for s in x.material_slots)),"pictures":[len([i for i in bpy.data.images if i.source=="FILE"]),sum(not i.has_data and not i.pixels for i in bpy.data.images if i.source=="FILE")]}))
'''
def show(g,folder,**k):
    """What Blender finds in the package."""
    (T/"show.py").write_text(SHOW,encoding="utf-8"); (T/"bu/config").mkdir(parents=True,exist_ok=True)
    r=subprocess.run([g.blender,"-b","--factory-startup","--python-exit-code","1","--python",str(T/"show.py"),"--",json.dumps({"folder":str(folder),**k})],capture_output=True,text=True,encoding="utf-8",errors="replace",env={**os.environ,"BLENDER_USER_RESOURCES":str(T/"bu")},timeout=300)
    got=[json.loads(x[3:]) for x in r.stdout.splitlines() if x.startswith("GOT")]
    if not got: print(r.stdout[-1500:],r.stderr[-1500:])
    return got[0] if got else {}

if not place:
    # the choice
    c=mp.check(C()); ok("a choice is filled up",c=={"place":"match","areas":["york"],"boxes":[],"kinds":[k for k in mp.KINDS if k!="skyline"],"pictures":"small","detail":"full"} and mp.check(json.loads(json.dumps(c)))==c,c)
    c=mp.check(C(areas=["greenwich","york","york"],boxes=[[900,50,-100,1000]])); ok("in order, once each, corners turned right",c["areas"]==["york","greenwich"] and c["boxes"]==[[-100.0,50.0,900.0,1000.0]]); ok("the whole map",mp.check({"areas":"all"})["areas"]=="all" and mp.check({"place":"sandbox","areas":"all"})["place"]=="sandbox")
    n=float("nan"); bad=[None,[],3,{},{1:2},C(areas=[]),C(areas=["../york"]),C(areas="york"),C(areas=[["york"]]),C(areas=3),C(place="dl_midtown"),C(place="../x"),C(place=["match"]),C(folder="C:/"),C(kinds=[]),C(kinds=["york"]),C(kinds="build"),C(pictures="huge"),C(pictures=["full"]),C(detail=None),{"place":"sandbox","areas":["york"]},
        *(C(boxes=b) for b in (3,[[0,0,1000]],[[0,0,1000,n]],[[0,0,1000,float("inf")]],[[0,0,1000,"9"]],[[0,0,True,1000]],[[0,0,10,1000]],[[0,0,1e9,1000]],[[0,0,1000,1000]]*(mp.BOXES+1)))]
    said=[stopped(mp.check,x) for x in bad]; ok("nonsense is refused, in words",all(said) and not any("..." in x for x in said),[b for b,x in zip(bad,said) if not x])
    # never into the game
    ok("the match map has no way into the game",all("real matches" in stopped(f,None,p,*a) for p in ("match","dl_midtown") for f,a in ((ms.make,(T/"x",)),(ms.shares,()))) and "midtown" not in str(L.PLACES)+str(ms.PLACES) and bool(stopped(L.check,{"place":"match"})) and bool(stopped(L.check,{"place":"dl_midtown"})))
    text=Path(mp.__file__).read_text(encoding="utf-8"); ok("and nothing here can write one",not any(w in text for w in ("write_vpk","make_vpk","install(","addons","gameinfo","change_lamps","scale_texture","change(")),[w for w in ("write_vpk","make_vpk","install(","addons","gameinfo","change_lamps","scale_texture","change(") if w in text])
    # picking, with four things: small in area 0, large over areas 0 and 1 and two cells, small in area 1, lamp in area 1
    z={"kind":np.array([0,0,1,3],np.uint8),"areas":np.array([1,3,2,2],np.uint32),"lo":np.float32([[10,10,0],[0,0,0],[600,10,0],[700,10,0]]),"hi":np.float32([[60,60,50],[600,90,50],[650,60,50],[710,20,20]]),"pairs":np.array([[1,0,0],[1,1,0],[1,2,0]],np.int32),"mesh":np.array([0,1,2,2]),"mesh_tri":np.array([100,10000,5000]),"mesh_area":np.float32([1,10,1000]),"slot":np.array([0,1,3,4,5]),"slots":np.array([7,8,9,7,6])}
    keys=["york","broadway"]; p=lambda **k:mp.pick(z,keys,{**mp.check(C(areas=[],boxes=[[5000,5000,6000,6000]])),**k}).tolist()
    ok("areas",p(areas=["york"])==[1,1,0,0] and p(areas=["broadway"])==[0,1,1,1] and p(areas="all")==[1]*4); ok("boxes: small ones by their middle, large ones by where they really are",p(boxes=[[0,0,256,256]])==[1,1,0,0] and p(boxes=[[560,0,900,300]])==[0,1,1,1] and p(boxes=[[690,0,960,300]])==[0,1,0,1] and p()==[0]*4,p(boxes=[[690,0,960,300]])); ok("kinds",p(areas="all",kinds=["lamp"])==[0,0,0,1])
    ok("light detail leaves small and simple shapes alone",mp._lighter(z)[0]==1 and .2<=mp._lighter(z)[1]<.8 and mp._lighter(z)[2]==1,mp._lighter(z)); a,b=mp._slots_of(z,np.array([1,3])); ok("materials of some of them",a.tolist()==[0,2,3] and b.tolist()==[8,9,6])
    h=[mp.heavy(4000,3000,t,300,s) for t,s in ((1e6,128),(5e6,128),(5e6,512))]; ok("more triangles and larger pictures weigh more",h[0]["mb"]<h[1]["mb"]<h[2]["mb"] and h[0]["solid_mb"]<h[1]["solid_mb"]<h[1]["mb"] and mp.free_memory()>500)
    w=lambda need,free:mp._warn({"things":1,"mb":need,"free_mb":free}); ok("it warns when the memory is short",not w(3000,16000) and not w(3000,0) and "probably not fit" in w(17000,8000) and "slow" in w(7000,8000) and not any("..." in w(*x) for x in ((17000,8000),(7000,8000))))
    real=mp.shutil.disk_usage; mp.shutil.disk_usage=lambda p:types.SimpleNamespace(free=2_500_000_000); e=stopped(mp._room,T,3e9,"This part of the map"); mp.shutil.disk_usage=real; ok("a full disk is said before",all(x in e for x in ("3.0 GB","2.5 GB","light detail")) and not stopped(mp._room,T,0,"x"),e)
    # files that several write at once
    f=T/"note.json"; seen=[]
    def many(i):
        for k in range(40):
            mp._write(f,json.dumps([i]*2000))
            try: seen.append(len(json.loads(f.read_text())))
            except PermissionError: pass
    th=[threading.Thread(target=many,args=(i,)) for i in range(4)]; [t.start() for t in th]; [t.join() for t in th]; ok("whole at every moment",set(seen)=={2000} and not list(T.glob("*.part")),set(seen))
    # shadows for a large map: the same as looking at everything
    r=np.random.default_rng(5); m=r.uniform(-3000,3000,(6000,1,3)); v=(m*[1,1,.1]+r.uniform(-60,60,(6000,3,3))).astype(np.float32); v[:5]*=5; v=np.rint(v*2)/2; a,b=ml.Things(v),mp._Near(v); same=[np.allclose(a.around(at,far,32),b.around(at,far,32),atol=1e-3) for at,far in ((np.array([0.,0,100]),400.),(np.array([2900.,-2900,50]),900.),(np.array([-500.,1200,-80]),2500.))]; ok("only the cells around a lamp, the same shadows",all(same),same)
    y,x=np.mgrid[-200:200:40j,-200:200:40j]; at=np.stack([x.ravel(),y.ravel(),0*x.ravel()],1).astype(np.float32); up=np.tile(np.float32([0,0,1]),(len(at),1)); old=np.full((len(at),3),.05,np.float32)*np.float32([1,.8,.6])
    lamp=lambda i,p,c,**k:{"id":i,"kind":"omni","at":p,"color":c,"strength":9.0,"range":900.0,"forward":[0,0,-1],"left":[0,1,0],"up":[1,0,0],"baked":True,"live":False,"skirt":.1,"outer":180.0,"inner":180.0,**k}
    L3=[lamp("1",[0.,0.,100.],[1.,.5,.2]),lamp("2",[90.,0.,60.],[.2,.5,1.]),lamp("3",[0.,0.,50.],[1.,1.,1.],baked=False),lamp("4",[-90.,50.,70.],[1.,1.,1.],strength=2.0)]; th=mp._Near(np.float32([[[20,-90,30],[60,-90,30],[60,90,30]]])); a,fa=ml.shares(L3,th,at,up,old,first=len(at)); b,fb=mp._parts_of(L3,th,at,up,old,lambda:None,lambda n:None,len(at),ml.LEAST)
    same=a.ids==b.ids and (a.start==b.start).all() and (a.blocks==b.blocks).all() and np.abs(a.parts.astype(int)-b.parts).max()<=1 and np.abs(a.alls.astype(int)-b.alls).max()<=1; ok("the parts of the lamps as map_lamps has them",same and fa==fb and len(a.blocks)>500,(len(a.blocks),len(b.blocks),fa,fb))
    c,_f=mp._parts_of(L3,th,at,up,old,lambda:None,lambda n:None,len(at),.2); ok("small parts are left out",0<len(c.blocks)<len(b.blocks) and c.parts.max(1).min()>=51)
    o=mp._outline([[(0,0),(10,0),(10,10),(0,10)],[(10,0),(20,0),(20,10),(10,10)]]); ok("two outlines side by side become one",len(o)==1 and {tuple(np.round(p)) for p in o[0]}>={(0,0),(20,0),(20,10),(0,10)},o)
    way=[[0,0,9],[100,0,9],[200,0,9],[200,100,9]]; ok("where a lane begins",mp._start_of(way,[[(90,-10),(300,-10),(300,300),(90,300)]])=={"at":[100,0,9],"turn":0.0} and mp._start_of(way,[]) is None)
    # windows: the first picture behind the glass hides the second one where it is whole
    pics={"a":[255,255,255,255],"b":[255,0,0,255],"cover":[128]*3+[255],"glass":[0,0,0,255]}; from PIL import Image
    keep=mp._texture; mp._texture=lambda g,rel,most:Image.new("RGBA",(8,8),tuple(pics[rel[:-2]])); w=lambda **k:mp._behind(None,{"glass":"glass","covers":"cover","rooms":[{"file":"a","light":[1,1,1],"part":1.0},{"file":"b","light":[2,2,2],"part":None}],**k},8,T)
    f,c=w(); x=np.asarray(Image.open(T/f),float)/255; mp._texture=keep; ok("light behind a window",abs(c[0]-(.502+2*.498))<.01 and c[0]==c[1]==c[2] and abs(mp.stage.linear(x[4,4])[1]*c[0]-.502)<.03,(c,x[4,4]))
    m={"shader":"environment_parallax_layered.vfx","t":{"g_tColor":"x","g_tColor2":"a","g_tMask":"glass"},"v":{"TextureSelfIllumMask2":[0.0]*4},"f":{"g_flEmissiveLevel2":1.0,"g_bLayer2UseSecondaryUV":1.0}}; ok("a dark window stays dark",mp._surface(m)["glow"] is None and mp._surface({**m,"v":{}})["glow"]["second"])
    end()

try: g=core.SafeGame(); src=mp._source(g,place)
except Exception as e: print("SKIP the map is not on this computer",e,flush=True); os._exit(0)
if not (g.blender and Path(g.blender).is_file()): print("SKIP Blender is not on this computer",flush=True); os._exit(0)
before=(src.stat().st_size,src.stat().st_mtime_ns); g.cache=T/"cache"; g.cache.mkdir(); K=g.cache/"map_parts"; log=[]
def until(word,f,*a):
    """Stops f as soon as it says this. True when it stopped."""
    ev=threading.Event(); hit=[]
    def say(x):
        if word in x: ev.set(); hit.append(time.time())
    try: f(*a,say,ev); return False
    except blender_link.Stopped: print(f"   stopped after {time.time()-hit[0]:.1f} s at: {word}"); return time.time()-hit[0]<8
rest=lambda:[str(f.relative_to(K)) for f in K.rglob("*") if f.name.startswith(("new_","work_")) or f.name.endswith(".part")] if K.exists() else []
def lib(): return {f.name:f.stat().st_mtime_ns for f in K.glob("*/lib/*.blend")}
def package(out):
    d=json.loads((out/"parts.json").read_text(encoding="utf-8")); z=dict(np.load(out/d["files"]["things"])); return d,z
def whole(out):
    """Everything the package names is there."""
    d,z=package(out); f=[*d["files"]["libs"],d["files"]["light"],d["files"]["lamps"],*(m[k] for m in d["materials"] for k in ("picture","picture2","glow_picture") if m.get(k))]; n=len(z["id"])
    return all((out/x).is_file() for x in f) and (out/d["files"]["stage"]).is_dir() and len(set(z["id"]))==n==d["counts"]["things"] and z["slots"].max()<len(d["materials"]) and (z["lib_of"][z["mesh"]]>=0).all() and np.isfinite(z["around"]).all() and np.isfinite(z["matrix"]).all() and z["kind"].max()<len(d["kinds"])

ok("not made yet",not mp.ready(g,place)); ok("stopped while it looks at the things, nothing is left",until("Looking",mp.areas,g,place,None) and not rest() and not mp.ready(g,place) and not [f for f in K.rglob("*") if f.is_file()],rest())
t=time.time(); a=mp.areas(g,place,T/"look",log.append); print(f"   list in {time.time()-t:.0f} s"); w=dict(np.load(T/"look/weigh.npz")); ok("the list, and all for the view from above",mp.ready(g,place) and (T/"look/areas.json").is_file() and len(a["kinds"])==len(mp.KINDS) and not any("..." in x for x in log) and len(w["kind"])>500)
S1={"place":place,"areas":"all" if place=="sandbox" else ["york"],"kinds":list(mp.KINDS)}
t=time.time(); x=mp.weigh(g,S1); ok("weighed at once",time.time()-t<1 and x["things"]>500 and x["first"]["disk_mb"]>0 and x["mb"]>x["solid_mb"]>0,x)
def same(folder,many=60):
    """The panel in Blender has to say the same of a choice as the studio: random choices, asked of both."""
    import random; from tools import blender_link; r=random.Random(7); keys=[q["key"] for q in a["areas"]]; lots=[]; lo,hi=a["low"],a["high"]
    for _ in range(many):
        box=lambda:(lambda x,y:[round(x),round(y),round(x+r.uniform(300,5000)),round(y+r.uniform(300,5000))])(r.uniform(lo[0],hi[0]),r.uniform(lo[1],hi[1])); lots.append(mp.check({"place":place,"areas":"all" if r.random()<.1 else r.sample(keys,r.randint(0,len(keys))) if place=="match" else [],"boxes":[box() for _ in range(r.randint(place!="match",3))],"kinds":r.sample(list(mp.KINDS),r.randint(1,len(mp.KINDS))),"pictures":r.choice(["full","small","none"]),"detail":r.choice(["full","light"])}))
    (T/"lots.json").write_text(json.dumps(lots)); (T/"same.py").write_text(f"import sys,json; sys.dont_write_bytecode=True; sys.path.insert(0,{os.path.abspath('blender_addon')!r}); from deadlock_studio import choose; s=choose.Sheet({str(folder)!r}); print('SAME '+json.dumps([s.weigh(c) for c in json.load(open({str(T/'lots.json')!r}))]))",encoding="utf-8")
    out=subprocess.run([g.blender,"-b","--factory-startup","--python",str(T/"same.py")],capture_output=True,text=True,timeout=100).stdout; got=next((json.loads(l[5:]) for l in out.splitlines() if l.startswith("SAME ")),[]); return [(c,x,{k:y[k] for k in x}) for c,x in zip(lots,got) for y in [mp.weigh(g,c)] if x["things"]!=y["things"] or x["seconds"]!=y["seconds"] or abs(x["mb"]-y["mb"])>2] if len(got)==many else out
bad=same(T/"look"); ok("the panel weighs random choices as the studio does",bad==[],bad[:2])
real=mp.shutil.disk_usage; mp.shutil.disk_usage=lambda p:types.SimpleNamespace(free=1_000_000); e=stopped(mp.make,g,S1,T/"full",log.append); mp.shutil.disk_usage=real; ok("a full disk: nothing is begun","not enough room" in e and not lib() and not (T/"full/parts.json").exists(),e)
for word in ("Making the shapes","colour pictures","baked light"): ok(f"stopped at {word}",until(word,mp.make,g,S1,T/"out") and not rest() and not (T/"out/parts.json").exists(),rest())
t=time.time(); out=mp.make(g,S1,T/"out",log.append); print(f"   made in {time.time()-t:.0f} s",mp.size(g)); d,z=package(out); ok("everything is there",whole(out) and not rest() and not any("..." in x for x in log),d["counts"])
own=lib(); t=time.time(); mp.make(g,S1,T/"out",log.append); ok("a second time only links",time.time()-t<4 and lib()==own,time.time()-t); y=mp.weigh(g,S1); ok("then nothing is left to make",y["first"]=={"triangles":0,"disk_mb":0,"seconds":0},y["first"]); real_mb=sum(f.stat().st_size for f in K.glob("*/lib/*.blend"))/1e6; ok("the room it said is near the truth",.6<x["first"]["disk_mb"]/real_mb<1.6,(x["first"]["disk_mb"],real_mb))
files=[f for f in (out/d["map"]/"lib").iterdir()]; ok("linked, not copied",all(f.stat().st_nlink>1 for f in files),[f.stat().st_nlink for f in files]); ok("ids as the game counts them",all(re.fullmatch(r"[se]\d+|a\d+\.\d+",i) for i in z["id"]))
s=show(g,out); ok("Blender: every thing is an object with its shape, materials and light",s and s["objects"]==len(z["id"]) and not s["missing"] and not s["empty"] and s["slots"] and s["light"] and s["inside"][0]>0 and s["inside"][1] and s["pictures"][1]==0,{k:v for k,v in s.items() if k!="left"}); ok("in its place, to half an inch",s and s["box"]<.5,s.get("box")); ok("triangles as they were weighed",s and .98<s["triangles"]/x["triangles"]<=1,(s.get("triangles"),x["triangles"]))
if place=="sandbox":
    lamps=json.loads((out/d["files"]["lamps"]).read_text())["lamps"]
    with mp._File(src) as f: ref=me.read_lamps(f.read("maps/new_player_basics/entities/default_ents.vents_c"))
    ok("the lamps as map_ents reads them",len(lamps)==len(ref) and all(p["id"]==q["id"] and p["kind"]==q["kind"] and p["baked"]==q["baked"] and p["live"]==q["live"] and np.allclose([*p["at"],*p["color"],p["strength"],p["range"]],[*q["at"],*q["color"],q["strength"],q["range"]],rtol=1e-3,atol=1e-3) for p,q in zip(lamps,ref)))
    b={"place":place,"areas":[],"boxes":[[0,-2000,1500,500]],"pictures":"none","detail":"light"}; w1=mp.weigh(g,b); mp.make(g,b,T/"box",log.append); d2,z2=package(T/"box"); on=mp.pick(w,[q["key"] for q in a["areas"]],mp.check(b)); ok("a box in light detail without pictures",whole(T/"box") and 0<len(z2["id"])<len(z["id"]) and set(z2["id"])<=set(z["id"]) and on.sum()==len(z2["id"]) and not any(m.get("picture") for m in d2["materials"]),d2["counts"])
    s=show(g,T/"box"); ok("fewer triangles, near what was said",s and .7<s["triangles"]/w1["triangles"]<1.3 and s["triangles"]<.8*sum(w["mesh_tri"][np.unique(z2["mesh"])]),(s.get("triangles"),w1["triangles"]))
    ok("the lamps can be stopped",until("which lamp",mp.lamps,g,place) and not rest()); t=time.time(); mp.lamps(g,place,log.append); print(f"   lamps in {time.time()-t:.0f} s"); mp.make(g,S1,T/"out",log.append); d3,_z=package(T/"out"); v=np.load(T/"out"/d3["files"]["view"]); f=json.loads(next(K.glob("*/shares.json")).read_text())["fits"]
    ok("which lamp lights what",d3["files"]["light"].endswith("light_live.exr") and len(v["start"])==len(v["start2"])==len(v["ids"])+1 and v["points"].max()<6*len(w["kind"]) and .8<f["is"]<1.4 and f["over"]<.03,f)
if place=="match":
    keys=[q["key"] for q in a["areas"]]; ok("twelve areas with an outline and a place for the name, and the rest",len(keys)==13 and all(q["outline"] and q["label"] for q in a["areas"][:-1]) and Path(a["picture"]).is_file()); ok("the three lanes have a start",all(q.get("start") and len(q["start"]["at"])==3 for q in a["areas"] if q["lane"]))
    n=len(own); S2={**S1,"areas":["york","greenwich"]}; one=mp.weigh(g,{**S1,"areas":["greenwich"]}); x2=mp.weigh(g,S2); t=time.time(); mp.make(g,S2,T/"out",log.append); print(f"   a second area in {time.time()-t:.0f} s",mp.size(g)); d2,z2=package(T/"out"); ok("a second area only makes what is new",x2["first"]["triangles"]<=one["triangles"] and {k:v for k,v in lib().items() if k in own}==own and len(lib())>n and whole(T/"out"),(x2["first"],one["triangles"]))
    ok("the first one is in there unchanged",set(z["id"])<=set(z2["id"]) and all((z2["matrix"][np.searchsorted(z2["rows"],z["rows"])]==z["matrix"]).ravel()))
    s=show(g,T/"out",stay=["york"]); ok("Greenwich taken away again: exactly York is left",s and s["objects"]==len(z2["id"])>len(z["id"]) and s["left"]==sorted(z["id"].tolist()),(len(s.get("left",())),len(z["id"])))
    A=mp.weigh(g,{**S1,"areas":"all"}); B=mp.weigh(g,{**S1,"areas":"all","detail":"light"}); ok("the full map is weighed",A["things"]==len(w["kind"]) and A["triangles"]>2e7 and B["triangles"]<.6*A["triangles"] and B["mb"]<A["mb"],(A,B))
got=mp.size(g); ok("it says how much it keeps",got.get(place,0)>5e7,got); ok("deleted again, what Blender has stays",mp.clear(g,place)>5e7 and not mp.ready(g,place) and (T/"out"/d["files"]["libs"][0]).is_file())
ok("the game's map is as it was",before==(src.stat().st_size,src.stat().st_mtime_ns))
shutil.rmtree(T,ignore_errors=True)
end()
