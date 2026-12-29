"""The map of the Sandbox and the Hideout for Blender, and single lamps in the baked light. Without a word: made-up rooms. "sandbox" or "hideout": the installed map, a minute or three.
The game's own map is only read; the changed one goes into a made-up game folder and is deleted again."""
from base import *
import json, math, struct, subprocess, threading, types
import numpy as np
from tools import map_ents as me, map_lamps as ml, map_light as L, map_scene as ms
def stopped(f,*a,**k):
    """What it says when it doesn't work, "" when it does."""
    try: f(*a,**k); return ""
    except modkit.ModError as e: return str(e) or "?"
def end(): print(f"{n_ok[0]} passed, {n_ok[1]} failed"); sys.stdout.flush(); os._exit(0)
S_=lambda place="sandbox",**k:{"place":place,**k}
def trial(f,*a):
    try: return f(*a)
    except Exception as e: return e
place=sys.argv[1] if len(sys.argv)>1 else ""

if not place:
    # settings
    g=lambda s:L.check(s).get("lamps")
    ok("lamps that stay as they are fall out","lamps" not in L.check(S_(lamps={"1":{"strength":1},"2":{"color":[.5,.5,.5]},"3":{},"4":{"strength":None}})) and L.unchanged(S_(lamps={"1":{}})) and L.unchanged(S_(lamps={})) and L.unchanged(S_(lamps=None)))
    ok("others stay, in order",g(S_(lamps={"7:8":{"strength":2},"12":{"color":[1,0,0]}}))=={"12":{"strength":1.0,"color":[1.0,0.0,0.0]},"7:8":{"strength":2.0,"color":[1.0,1.0,1.0]}} and not L.unchanged(S_(lamps={"1":{"strength":0}}))); s=L.check(S_(lamps={"7:8":{"strength":2}})); ok("checked twice is the same",L.check(json.loads(json.dumps(s)))==s)
    ok("a lamp's own new colour",g(S_(lamps={"1":{"light":[0,0,1]},"2":{"strength":2,"light":[1,1,1]},"3":{"strength":0,"light":[1,0,0]}}))=={"1":{"strength":1.0,"light":[0.0,0.0,1.0]},"2":{"strength":2.0,"light":[1.0,1.0,1.0]},"3":{"strength":0.0,"light":[1.0,0.0,0.0]}}); u=L.lamp_light
    ok("as bright in the new colour as in the old one",np.allclose(u([.2,.5,0],{"strength":1,"light":[0,0,1]}),[0,0,.5]) and np.allclose(u([.2,.5,0],{"strength":2}),[.4,1,0]) and u([.2,.5,0],{"strength":1,"light":[0,0,0]})==[0,0,0]); w=np.array(u([1,.2,.01],{"strength":1,"color":[0,0,1]})); ok("settings of an older studio: the tint is laid over the old colour, and never more than 4 times as bright",w[2]>.1 and w[:2].max()<1e-9 and abs(max(u([1,.2,.9],{"strength":4,"color":[0,0,1]}))-4)<1e-9 and np.allclose(u([.5,.5,.5],{"strength":.5,"color":[1,0,0]}),[.25/.2126,0,0]))
    t=ml.turned; ok("a lamp split in two gives what was asked for",all(np.allclose(a*np.array(c)+b*sum(c),z,atol=6e-4) and a>=0 and (b>=0).all() for c,z in (([1,.5,0],[0,0,1]),([1,.5,.1],[2,1,.2]),([1,.5,.1],[1,1,1]),([.3,1,.2],[0,0,0]),([0,0,1],[1,0,0])) for a,b in [t(c,z)])); ok("only brighter: nothing in another colour",t([1,.5,.1],[2,1,.2])[0]==2 and not t([1,.5,.1],[2,1,.2])[1].any() and t([0,0,0],[0,0,0])[0]==1)
    bad=[[],3,{1:{}},{"":{}},{"a":{}},{"1:":{}},{"1\n":{}},{"../1":{}},{"1"*11:{}},{"1":3},{"1":{"turn":1}},*({"1":{"strength":x}} for x in (-1,4.1,math.nan,True,"1")),{"1":{"color":[1,2,3]}},{"1":{"color":"red"}},{"1":{"light":[1,2,3]}},{"1":{"light":[1,1,1],"color":[1,1,1]}},{str(i):{"strength":2} for i in range(L.LAMPS+1)}]
    said=[stopped(L.check,S_(lamps=x)) for x in bad]; ok("nonsense is refused, in words",all(said) and not any("..." in x for x in said),[b for b,x in zip(bad,said) if not x]); ok("never the match map",all("real matches" in stopped(f,None,p,*a) for p in ("match","dl_midtown","../dl_midtown",None,["sandbox"]) for f,a in ((ms.make,(T/"x",)),(ms.shares,()),(ms.ready,()))) and not (T/"x").exists() and "midtown" not in str(ms.PLACES))
    from app import map_light_window as mw_; ok("the window sees that lamps differ",mw_.same_light(S_(),S_(lamps={"1":{}})) and not mw_.same_light(S_(),S_(lamps={"1":{"strength":2}})) and mw_.shown(s)["lamps"]==s["lamps"])
    # factors for single blocks
    r=np.random.default_rng(3); b=r.integers(0,2**64,(4000,2),dtype=np.uint64).tobytes(); one=np.ones((4000,3),np.float32); ok("factor 1 for every block: the same bytes",L.scale_blocks(b,one)==b)
    f=one.copy(); f[100:200]=(2,.5,1); x=L.scale_blocks(b,f); whole=L.scale_blocks(b,[2,.5,1]); near=lambda p,q:float(np.median(np.abs(np.log2((L._light(np.frombuffer(p,"<u8").reshape(-1,2)).astype(float)+1e-4)/(L._light(np.frombuffer(q,"<u8").reshape(-1,2)).astype(float)+1e-4)))))
    ok("only the blocks meant are touched, as the whole would be",x[:1600]==b[:1600] and x[3200:]==b[3200:] and x[1600:3200]!=b[1600:3200] and near(x[1600:3200],whole[1600:3200])<.01,near(x[1600:3200],whole[1600:3200])); ok("nothing is black",not L._light(np.frombuffer(L.scale_blocks(b,one*0),"<u8").reshape(-1,2)).any())
    a=one*0; ok("nothing on top: the same bytes",L.scale_blocks(b,one,None,a)==b); a[100:200]=(0,0,.5); x=L.scale_blocks(b,one*[0,0,1],None,a); lo,ln=(L._light(np.frombuffer(q,"<u8").reshape(-1,2)).astype(float).reshape(-1,16,3).mean(1) for q in (b,x)); want=lo*[0,0,1]; want[100:200,2]+=lo[100:200].sum(1)*.5; m=(want[:,2]>1e-3)&(want[:,2]<2e4); ok("light in a colour that was hardly there: a part of all three together",not ln[:,:2].any() and np.median(np.abs(np.log2(ln[m,2]/want[m,2])))<.05 and np.median(np.abs(np.log2(ln[100:200][m[100:200],2]/want[100:200][m[100:200],2])))<.12)
    ok("what doesn't fit is refused",all(isinstance(trial(L.scale_blocks,b,one,None,z),ValueError) for z in (a[:3],a-1,a*np.nan)))
    ok("too few factors are refused",stopped(L.scale_texture,struct.pack("<IHHII",80,12,1,8,1)+b"DATA"+struct.pack("<II",8,40)+struct.pack("<HH4fHHHBBI",1,0,0,0,0,0,8,8,1,19,1,0)+bytes(12)+b[:64],np.ones((3,3),np.float32)))
    # parts of the light
    sh=ml.Shares(["1","2"],np.array([0,2,4]),np.array([0,1,1,2],np.uint32),np.array([[255,0,51],[102]*3,[153]*3,[51]*3],np.uint8),np.array([102,102,153,51],np.uint8)); sh.save(T/"s.npz"); k=ml.Shares.load(T/"s.npz")
    ok("kept and read",k.ids==sh.ids and all((getattr(k,a)==getattr(sh,a)).all() for a in ("start","blocks","parts","alls")) and k.count("1")==2)
    c=[1,.5,.5]; f=lambda **q:k.gains({u[1:]:(c,z) for u,z in q.items()},4); ok("new light = light * (1 + part * (factor - 1))",np.allclose(f(_1=[0,0,0])[0],[[0,1,.8],[.6]*3,[1]*3,[1]*3]) and np.allclose(f(_1=[2,1,1],_2=[2,1,1])[0][1],2) and (f(_9=[0]*3)[0]==1).all() and f(_1=[2,1,1],_2=[0]*3)[1] is None); ok("both off: black, not below",f(_1=[0]*3,_2=[0]*3)[0].min()==0)
    x,y=f(_1=[0,0,1]); ok("another colour: its own light goes, and the new one comes as its part of all the light",np.allclose(x,f(_1=[0]*3)[0]) and np.allclose(y,[[0,0,.2],[0,0,.2],[0]*3,[0]*3]),y)
    a,c=ml.Shares(["1","2"],np.array([0,2,4]),np.array([0,3,1,4],np.uint32),np.arange(12,dtype=np.uint8).reshape(4,3),np.arange(4,dtype=np.uint8)).split([np.array([10,11,12]),np.array([20,21])]); ok("split into two pictures",a.blocks.tolist()==[10,11] and c.blocks.tolist()==[20,21] and a.start.tolist()==[0,1,2] and c.parts.tolist()==[[3,4,5],[9,10,11]] and c.alls.tolist()==[1,3])
    # a mod whose file is held open, as an unpacker beside the studio may do: said in words, and nothing is half done
    import mod_library; A=T/"held/addons"; A.mkdir(parents=True); mod=A/"pak02_dir.vpk"; mod.write_bytes(b"x")
    with mod.open("rb"): said=stopped(mod_library._rename,types.SimpleNamespace(dir=T/"held"),[(mod,"pak05_dir.vpk")])
    ok("a mod that is held open can't be changed, and that is said","open in another program" in said and [x.name for x in A.iterdir()]==["pak02_dir.vpk"],said)
    # the light behind a window
    glass=lambda **k:{"extras":{"vmat":{"ShaderName":"environment_parallax_layered.vfx","FloatParams":{"g_flEmissiveLevel2":.5,"g_flEmissiveLevel3":2},"VectorParams":{"g_vEmissiveTint3":[1,.5,0,0],"TextureSelfIllumMask2":[1,1,1,0]},"TextureParams":{"g_tColor2":"a.vtex","g_tColor3":"b.vtex","g_tMask2":"m.vtex"},**k}}}; from PIL import Image
    Image.new("RGBA",(8,8),(255,255,255,0)).save(T/"a.png"); Image.new("RGBA",(8,8),(255,255,255,128)).save(T/"b.png"); im=Image.new("RGB",(8,8),"white"); im.paste("black",(0,0,4,8)); im.save(T/"m.png"); files={f"{q}.vtex":T/f"{q}.png" for q in "abm"}; w=ms._lit_from_inside(glass()); b,most=ms._inside(w,files); p=np.asarray(Image.open(__import__("io").BytesIO(b)).convert("RGB")).astype(int)
    ok("both pictures behind the glass, with their light and where they shine",abs(most-2*128/255)<.01 and np.abs(p[256,64]-[255,188,0]).max()<6 and np.abs(p[256,448]-188).max()<6,(most,p[256,64],p[256,448])); ok("a dark window has none",ms._lit_from_inside(glass(FloatParams={})) is None and ms._lit_from_inside({}) is None and ms._lit_from_inside(glass(ShaderName="pbr.vfx")) is None and ms._inside(w,{}) is None)
    # a made-up room: a floor of 400 inches, a lamp 100 above it, and a plate in between over one half
    n=80; y,x=np.meshgrid(np.linspace(-200,200,n),np.linspace(-200,200,n)); at=np.stack([x.ravel(),y.ravel(),0*x.ravel()],1).astype(np.float32); up=np.tile(np.float32([0,0,1]),(len(at),1))
    quad=lambda a,b,z:np.array([[[a[0],a[1],z],[b[0],a[1],z],[b[0],b[1],z]],[[a[0],a[1],z],[b[0],b[1],z],[a[0],b[1],z]]],np.float32)
    lamp={"id":"5","kind":"omni","at":[0.0,0.0,100.0],"color":[1.0,.5,.25],"strength":100.0,"range":1000.0,"forward":[0,0,-1],"left":[0,1,0],"up":[1,0,0],"baked":True,"live":False,"skirt":.1,"outer":180.0,"inner":180.0}
    things=ml.Things(np.concatenate([quad((-300,-300),(300,300),0),quad((5,-100),(100,100),50)])); want=ml.KEPT*100*100/((at**2).sum(1)+1e4)**1.5
    far=at[:,0]<-3; shade=(at[:,0]>16)&(np.abs(at[:,1])<190)&(at[:,0]<190); true=want*np.where(shade,.0,1); light=(true[:,None]*np.float32(lamp["color"])+.05).astype(np.float32); who,got=ml._one(lamp,things,at,up,light); full=np.zeros((len(at),3)); full[who]=got
    ok("the light of a lamp on a floor",np.allclose(full[far],want[far,None]*lamp["color"],rtol=.01)); ok("nothing behind the plate",not full[shade].any(),float(full[shade].max()))
    z,said=ml.shares([lamp],things,at,up,light); off=light*z.gains({"5":(lamp["color"],[0]*3)},len(at))[0]; ok("switched off: what is left is the rest",np.allclose(off[far],np.maximum(.05,light[far]*ml.STAYS),atol=.004*light.max()) and (off[shade]==light[shade]).all() and off.min()>=light.min()*ml.STAYS*.95,said)
    x,y=z.gains({"5":(lamp["color"],[0,0,1.0])},len(at)); blue=light*x+light.sum(1,keepdims=True)*y-off; much=(light-off)[:,0]; ok("turned blue: as strong in blue as it was in red, and only where it shines",np.allclose(blue[far][:,2],much[far],atol=.06*much.max()) and not blue[far][:,:2].any() and (blue[shade]==0).all(),np.abs(blue[far][:,2]-much[far]).max()/much.max())
    ok("the floor's other side gets nothing",not len(ml._one(lamp,things,at,-up,light)[0])); ok("one that is not baked has no part",ml.shares([{**lamp,"baked":False}],things,at,up,light)[0].count("5")==0)
    cone={**lamp,"outer":45.0,"inner":20.0}; v=ml.shape(cone,at-np.float32(lamp["at"]),np.full(len(at),100.0)*np.sqrt(((at-np.float32(lamp["at"]))**2).sum(1))/100); d=np.hypot(at[:,0],at[:,1]); ok("an opening",(v[d>101]==0).all() and (v[d<36]>.99).all() and 0<v[(d>60)&(d<70)].mean()<1)
    def stop(): raise RuntimeError("stop")
    try: ml.shares([lamp],things,at,up,light,stop); e=""
    except RuntimeError as x: e=str(x)
    ok("it can be stopped",e=="stop")
    # where the blocks lie: a wall over the upper left quarter of the picture
    v=np.array([[[0,0,0],[80,0,0],[80,0,80]],[[0,0,0],[80,0,80],[0,0,80]]],np.float32); q=1/64; uv=np.array([[[0,0],[q,0],[q,q]],[[0,0],[q,q],[0,q]]],np.float32); nor=np.tile(np.float32([0,-1,0]),(2,3,1)); p,f,there=ml.where([(v,nor,uv)]); i=4*ml.SIDE+20
    ok("a block's place and direction, and a rim of two blocks",there[i] and np.allclose(p[i],[(20.5)*80/32,0,4.5*80/32],atol=.7) and np.allclose(f[i],[0,-1,0]) and 32*32<=there.sum()<=36*36,(p[i],there.sum()))
    end()

try: g=core.SafeGame(); src=g.dir/"maps"/f"{L.PLACES[place][1]}.vpk"
except Exception: src=None
if src is None or not src.is_file(): print("SKIP the map is not on this computer",flush=True); os._exit(0)
before=(src.stat().st_size,src.stat().st_mtime_ns)
G=T/"game"; (G/"addons").mkdir(parents=True); (G/"gameinfo.gi").write_text("SearchPaths\n{\n\tGame citadel/addons\n}\n"); modkit.deadlock_running=lambda:False; keep=L._source; L._source=lambda game,p:g.dir/"maps"/f"{L._map(p)}.vpk"
calls=[]; game=types.SimpleNamespace(dir=G,pak=g.pak,cache=T/"cache",_cli=lambda *a:(calls.append((a,(Path(a[a.index("--game")+1])/"gameinfo.gi").read_text(encoding="utf-8") if "--game" in a else "")),g._cli(*a))[1],version=g.version,files=g.files,read=g.read); game.cache.mkdir(); own=g.cache; g.cache=game.cache
ok("not made yet",not ms.ready(game,place)); ev=threading.Event()
def say(x): ev.set() if "Sorting" in x else None
from tools import blender_link
try: ms.make(game,place,T/"out",say,ev); e=None
except blender_link.Stopped as x: e=x
ok("stopped in the middle, nothing is left",e is not None and not (T/"out").exists() and not list((game.cache/"map_scene").iterdir()),[q.name for q in (game.cache/"map_scene").iterdir()])
log=[]; t=time.time(); out=ms.make(game,place,T/"out",log.append); t=time.time()-t; print(f"   made in {t:.0f} s"); ok("everything is there",sorted(q.name for q in out.iterdir())==sorted(ms.FILES) and ms.ready(game,place) and len(list((game.cache/"map_scene").iterdir()))==1 and not any("..." in x for x in log),log[:3])
big=[(a,i) for a,i in calls if "--recursive" in a or "--gltf_export_materials" in a]; ok("unpacked beside the game, with nothing but the game's own files: mods stay out and are not held open",len(big)==3 and all(Path(a[a.index("-i")+1]).drive and g.dir not in Path(a[a.index("-i")+1]).parents and i.count("Game ")==2 and "addons" not in i and g.dir.as_posix() in i for a,i in big),[a for a,_i in big])
t=time.time(); at=(out/"scene.glb").stat().st_mtime_ns; ms.make(game,place,T/"out",log.append); ok("a second time only looks",time.time()-t<2 and (out/"scene.glb").stat().st_mtime_ns==at,time.time()-t)
size={q.name:q.stat().st_size for q in out.iterdir()}; ok("small enough to work with",size["scene.glb"]<260e6 and size["light.exr"]<70e6 and size["view.npz"]<15e6,size)
info,lamps=json.loads((out/"map.json").read_text()),json.loads((out/"lamps.json").read_text()); ok("it says what was left out",info["left_out"].get("things that move",0)>0 and info["place"]==place and info["triangles"]>2e6,info); print("  ",info["fits"]); f=info["fits"]; ok("the lamps fit the light",.8<f["is"]<1.4 and f["over"]<.03,f)
ids=[x["id"] for x in lamps["lamps"]]; ok("every lamp once, and the sun",len(ids)==len(set(ids))>100 and lamps["sun"] is not None and {x["kind"] for x in lamps["lamps"]}=={"omni","barn"} and all(x["blocks"]==0 for x in lamps["lamps"] if not x["baked"]))
with (out/"scene.glb").open("rb") as h: h.read(12); n,_k=struct.unpack("<II",h.read(8)); d=json.loads(h.read(n)); h.read(8); base=h.tell()
prim=[m["primitives"][0]["attributes"] for m in d["meshes"]]; ok("two sets of coordinates or the light around",all("TEXCOORD_0" in a and (f"TEXCOORD_{1+x['baked']}" in a)==("inside" in x) and ("TEXCOORD_1" in a or "_LIGHT" in a) and ("_LIGHT" in a)!=bool(x["baked"]) for a,x in ((a,m["extras"]) for a,m in zip(prim,d["materials"]))),len(prim))
rooms=[m for m in d["materials"] if "inside" in m["extras"]]; print("   lit windows:",[(m["name"],round(m["extras"]["glow"],2)) for m in rooms][:12]); ok("the windows that are lit in the game are lit",len(rooms)>5 and all(0<m["extras"]["glow"]<4 and m["emissiveTexture"]["texCoord"]==m["extras"]["inside"] and m["extras"]["own"]==0 for m in rooms))
ok("a folder says how large its files are",info["sizes"]=={q:(next((game.cache/"map_scene").glob(f"{place}_*"))/q).stat().st_size for q in (*ms.FILES,*ms.OWN) if q!="map.json"},info["sizes"])
lo,hi=(np.array([d["accessors"][a["POSITION"]][k] for a in prim]) for k in ("min","max")); inside=[all(lo.min(0)<=(p:=np.array(x["at"])[[1,2,0]]*.0254)) and all(p<=hi.max(0)) for x in lamps["lamps"]]; ok("the lamps are inside of the map",np.mean(inside)>.95,np.mean(inside))
view=dict(np.load(out/"view.npz")); at=[(d["accessors"][m["primitives"][0]["attributes"]["POSITION"]]["count"],n["extras"]["first"]) for n in d["nodes"] if "mesh" in n and "_LIGHT" in (m:=d["meshes"][n["mesh"]])["primitives"][0]["attributes"]]
ok("the parts of the lamps for the view",set(view["ids"])<=set(ids) and len(view["start"])==len(view["start2"])==len(view["ids"])+1 and view["start"][-1]==len(view["blocks"])==len(view["parts"])==len(view["alls"]) and view["start2"][-1]==len(view["points"])==len(view["parts2"])==len(view["alls2"]) and view["blocks"].max()<info["side"]**2 and view["points"].max()<len(view["light"]) and view["live"].any())
ok("each thing knows where its points begin",sum(n for n,_f in at)==len(view["light"]) and sorted(f for _n,f in at)==[0,*np.cumsum([n for n,_f in sorted(at,key=lambda x:x[1])])[:-1].tolist()] and np.isfinite(view["light"]).all(),at[:4])
ok("where the players begin, and what glows",len(info["start"]["at"])==3 and any("glow" in m["extras"] and m["extras"]["glow"]>0 for m in d["materials"]))
# through Blender, in the background
exe=p2.load_manifest()["paths"].get("blender_exe","")
if exe and Path(exe).is_file():
    (T/"bl.py").write_text(f"import bpy,json\nbpy.ops.wm.read_homefile(use_empty=True,use_factory_startup=True)\nbpy.ops.import_scene.gltf(filepath={str(out/'scene.glb')!r})\nim=bpy.data.images.load({str(out/'light.exr')!r})\no=[x for x in bpy.data.objects if x.type=='MESH']\nprint('GOT'+json.dumps([len(o),sorted({{(m.active_material['baked'],len(m.data.uv_layers),'_LIGHT' in m.data.attributes) for m in o}}),list(im.size),im.is_float]))\n",encoding="utf-8")
    (T/"bu/config").mkdir(parents=True); r=subprocess.run([exe,"-b","--factory-startup","--python-exit-code","1","--python",str(T/"bl.py")],capture_output=True,text=True,encoding="utf-8",errors="replace",env={**os.environ,"BLENDER_USER_RESOURCES":str(T/"bu")},timeout=200); got=[json.loads(x[3:]) for x in r.stdout.splitlines() if x.startswith("GOT")]
    ok("Blender reads it",got==[[len(prim),sorted({(x["baked"],1+x["baked"]+("inside" in x),not x["baked"]) for x in (m["extras"] for m in d["materials"])}),[ms.LIGHT]*2,True]] or got and got[0][1]==[list(x) for x in sorted({(x["baked"],1+x["baked"]+("inside" in x),not x["baked"]) for x in (m["extras"] for m in d["materials"])})] and got[0][0]==len(prim) and got[0][2:]==[[ms.LIGHT]*2,True],got or r.stderr[-300:])
else: print("   no Blender on this computer")
# into a made-up game
none=lambda:not (G/"addons/maps").exists(); ok("a lamp that isn't there",stopped(L.put_in,game,S_(place,lamps={"4294967295:1":{"strength":0}}),log.append).startswith(f"The {L.PLACES[place][0]} has no lamp") and none())
shares=ms.shares(game,place,log.append); most=max(lamps["lamps"],key=lambda x:x["blocks"]); live=next(x for x in lamps["lamps"] if x["live"] and x["strength"]); s=S_(place,lamps={most["id"]:{"strength":0},live["id"]:{"strength":.5}})
poor=max((x for x in lamps["lamps"] if x["blocks"] and x["id"]!=most["id"]),key=lambda x:x["blocks"]*(max(x["color"])/max(min(x["color"]),.02))); pick=[0,0,0]; pick[int(np.argmin(poor["color"]))]=1; two=L._changes(place,L.check(S_(place,lamps={poor["id"]:{"light":pick},live["id"]:{"light":[0,0,1]}})),{f"maps/{L.PLACES[place][1]}/{x}":0 for x in (ms.WALLS,ms.HEROES,L.ENTITIES)},log.append,None,shares,{x["id"]:x["color"] for x in lamps["lamps"]})
t=time.time(); dst=L.put_in(game,s,log.append); print(f"   changed in {time.time()-t:.0f} s"); L.verify(dst); st=L.state(game)[place]; ok("put in, every checksum right",st["state"]=="ours" and st["settings"]==L.check(s))
def read(f,rel):
    with f.open("rb") as h: head,i=L._index(h); e=i[f"maps/{L.PLACES[place][1]}/{rel}"]; h.seek(28+head[2]+e.at); return e.first+h.read(e.size)
with src.open("rb") as h: a={k:(e.crc,e.size) for k,e in L._index(h)[1].items()}
with dst.open("rb") as h: b={k:(e.crc,e.size) for k,e in L._index(h)[1].items()}
b.pop(L.MARKER); ok("only the light pictures and the lamps differ",set(a)==set(b) and {k.rsplit("/",1)[-1] for k in a if a[k]!=b[k]}<={"directional_irradiance_sh2_dc.vtex_c","env_light_probe_volume_atlas.vtex_c","default_ents.vents_c"} and len([k for k in a if a[k]!=b[k]])>=2,[k for k in a if a[k]!=b[k]])
x,y=read(src,ms.WALLS),read(dst,ms.WALLS); head=L._texture(x)[0]; p,q=(np.frombuffer(z,"<u8",offset=head).reshape(-1,2) for z in (x,y)); w=shares["walls"]; i=w.ids.index(most["id"]); mine=w.blocks[w.start[i]:w.start[i+1]]; part=w.parts[w.start[i]:w.start[i+1]]/255; same=np.ones(len(p),bool); same[mine]=False
ok("blocks the lamp doesn't reach keep their bytes",(p[same]==q[same]).all() and x[:head]==y[:head]); lp,lq=L._light(p[mine]).astype(float).mean((1,2)),L._light(q[mine]).astype(float).mean((1,2)); m=(lp>1e-3).all(1); off=np.abs(np.log2(np.maximum(lq[m],1e-5)/np.maximum(lp[m]*(1-part[m]),1e-5))); ok("the others lose the lamp's part",np.median(off)<.05 and np.quantile(off,.95)<.4 and (lq<=lp*1.1+1e-3).all(),(np.median(off),np.quantile(off,.95)))
u,v=me.read_lamps(read(src,L.ENTITIES)),me.read_lamps(read(dst,L.ENTITIES)); ok("the live lamp has half its strength, the others are as before",all(k["id"]==z["id"] and ({**k,"strength":0}=={**z,"strength":0} and abs(z["strength"]/k["strength"]-.5)<1e-3 if k["id"]==live["id"] else k==z) for k,z in zip(u,v)))
r=two[f"maps/{L.PLACES[place][1]}/{ms.WALLS}"](x); r=np.frombuffer(r,"<u8",offset=head).reshape(-1,2); i=w.ids.index(poor["id"]); at=w.blocks[w.start[i]:w.start[i+1]]; q_=w.alls[w.start[i]:w.start[i+1]]/255; k=int(np.argmax(pick)); a_,b_=(L._light(z[at]).astype(float).mean((1,2)) for z in (p,r)); there=a_*(1-w.parts[w.start[i]:w.start[i+1]]/255); there[:,k]+=a_.sum(1)*q_*max(poor["color"])/sum(poor["color"]); m=(there[:,k]>1e-3)&(q_>.05); off=np.abs(np.log2(b_[m,k]/there[m,k])); ok("a baked lamp in a colour it hardly has: its light is there in the new one",m.sum()>20 and np.median(off)<.05 and np.quantile(off,.95)<.4 and np.median(b_[m,k]/a_[m,k])>1.05,(poor["id"],poor["color"],int(m.sum()),float(np.median(off)),float(np.quantile(off,.95)),float(np.median(b_[m,k]/a_[m,k]))))
c=next(z for z in me.read_lamps(two[f"maps/{L.PLACES[place][1]}/{L.ENTITIES}"](read(src,L.ENTITIES))) if z["id"]==live["id"]); ok("and a live one, as bright as it was",c["color"][:2]==[0,0] and abs(c["color"][2]*c["strength"]/(max(live["color"])*live["strength"])-1)<.01,(c["color"],c["strength"],live["color"],live["strength"]))
gain=np.array([2,.6,.2]); want=np.array(live["color"])*live["strength"]*gain; c=next(z for z in me.read_lamps(me.change_lamps(read(src,L.ENTITIES),{live["id"]:(np.array(live["color"])*gain).tolist()})) if z["id"]==live["id"]); ok("and a colour",np.allclose(np.array(c["color"])*c["strength"],want,atol=.02*want.max()),(np.array(c["color"])*c["strength"],want))
raw=read(src,L.ENTITIES); ok("no change: the same bytes",me.change_lamps(raw,{})==raw and me.change_lamps(raw,{live["id"]:live["color"],most["id"]:[0,0,0]})==raw and "no lamp" in stopped(me.change_lamps,raw,{"1:1":[0]*3}))
ok("the game's light takes it out",L.put_in(game,S_(place,lamps={most["id"]:{"strength":1}}),log.append) is None and none())
# damaged: what is kept is made again, whichever file it is
home=next((game.cache/"map_scene").glob(f"{place}_*")); made=[]; real=ms._write
def quick(game_,place_,out_,log_,stop_): made.append(1); [shutil.copyfile(T/"good"/f,out_/f) for f in (*ms.FILES,*ms.OWN)]
(T/"good").mkdir(); [os.link(home/f,T/"good"/f) for f in (*ms.FILES,*ms.OWN)]; ms._write=quick; bad=[]
for f in (*ms.FILES,*ms.OWN):
    for how in ("cut off","gone"):
        z=(T/"good"/f).read_bytes(); (home/f).unlink(); (home/f).write_bytes(z[:len(z)//2]) if how=="cut off" else None; was=ms.ready(game,place); n=len(made); ms.make(game,place,T/"out",log.append); same=all((T/"out"/q).stat().st_size==(T/"good"/q).stat().st_size for q in ms.FILES)
        if was or len(made)!=n+1 or not same or not ms.ready(game,place): bad.append((f,how,was,len(made)-n,same))
ok("damaged or lost files are made again, each of them",not bad,bad); (T/"out"/"view.npz").unlink(); (T/"out"/"view.npz").write_bytes(b"x"); n=len(made); ms.make(game,place,T/"out",log.append); ok("Blender's own copy is put right too",(T/"out"/"view.npz").stat().st_size==info["sizes"]["view.npz"] and len(made)==n); ms._write=real; shutil.rmtree(T/"good")
f=home/"shares.npz"; b=f.read_bytes(); f.write_bytes(b"x"*len(b)); ok("parts that can't be read although their size is right","once more" in stopped(ms.shares,game,place,log.append) and not ms.ready(game,place))
ok("the game's map is as before",(src.stat().st_size,src.stat().st_mtime_ns)==before); shutil.rmtree(game.cache,ignore_errors=True); shutil.rmtree(T/"out",ignore_errors=True); end()
