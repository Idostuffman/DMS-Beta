"""What three reviewers proved wrong after the long stories: files read for another version, saving after a full disk, shared projects, merged mods."""
from base import *
import copy, hashlib, json, struct, zipfile
import numpy as np
from PIL import Image
import project_zip as Z
PART=(sys.argv[1:] or ["engine"])[0]
def wait(x):
    while not x[0]: time.sleep(.01)
def pic(name,c): f=T/name; Image.new("RGB",(64,64),c).save(f); return f
def finish(): ok("no errors",not errors,errors); print(f"{n_ok[0]} passed, {n_ok[1]} failed"); sys.stdout.flush(); os._exit(0)
if PART=="engine":
    # a shared project never writes over what is there
    root=modkit.IMPORTS/"mods"; root.mkdir(parents=True); paint=modkit.IMPORTS/"painting"/"coat.png"; paint.parent.mkdir(); paint.write_bytes(b"MY PAINTING"); mine=root/"own_12345678.png"; mine.write_bytes(b"MY FILE")
    good=b"whole file"; name=f"x_{hashlib.sha1(good).hexdigest()[:8]}.png"; (root/name).write_bytes(b"who"); body=lambda **k:json.dumps({"format":1,"project":{"name":"x","edits":[]},"taunts":[],**k})
    def packed(n,rows,b=None):
        with zipfile.ZipFile(T/n,"w") as q:
            q.writestr(Z.INSIDE,b or body())
            for a,d in rows: q.writestr(a,d)
        return T/n
    def refused(f):
        try: Z.read(f); return False
        except modkit.ModError: return True
    ok("a path out of the folder is refused",refused(packed("a.zip",[("imports/mods/../painting/coat.png",b"theirs")])) and paint.read_bytes()==b"MY PAINTING")
    ok("a broken project leaves nothing behind",refused(packed("b.zip",[("imports/mods/new_1.png",b"n")],body(project=3))) and not (root/"new_1.png").exists())
    Z.read(packed("c.zip",[("imports/mods/own_12345678.png",b"theirs, longer"),(f"imports/mods/{name}",good),("imports/mods/sub/deep/n.bin",b"n")])); ok("own files stay",mine.read_bytes()==b"MY FILE"); ok("a damaged one is repaired",(root/name).read_bytes()==good); ok("new ones come in",(root/"sub/deep/n.bin").read_bytes()==b"n")
    # weapons that hang on a hand, in an SMD of the hero's own skeleton
    from tools import anim_core as ac
    g=modkit.Game(); pipe=modkit.pipe
    def smd(f,b,lp,lq):
        rig=ac.rig_for(b); e=np.radians(ac.q_to_euler(lq)); L=["version 1","nodes",*(f'{i} "{x["name"]}" {rig.parent[i]}' for i,x in enumerate(b)),"end","skeleton"]
        for t in range(len(lp)): L+=[f"time {t}",*(f"{i} "+" ".join(f"{v:.6f}" for v in (*lp[t,i],*e[t,i])) for i in range(len(b)))]
        f.write_text("\n".join([*L,"end",""]))
    for hero in ("Abrams","Seven","Yamato","Vindicta","Bebop"):
        c=next(x for x in g.clips(g.hero(hero)) if x.endswith("/weapon_stand_idle.vnmclip_c")); _f,b,lp,lq=modkit.clip_motion(g,c); b=modkit.canonical(b); rig=ac.rig_for(b); off=ac.props_off_root(rig)
        ks=[k for i in ac.props_of(rig) if i not in off for k in range(rig.n) if ac.under(rig,k,i)]; smd(T/f"{hero}.smd",b,lp,lq); _f,fr=modkit.new_motion(g,{"type":"animation","path":c,"file":str(T/f"{hero}.smd")}); p2_,q2=ac.frames_to_arrays(b,fr)
        turn=max(float(ac.qangle(q2[0,k],lq[0,k])) for k in ks); away=max(float(np.linalg.norm(p2_[0,k]-lp[0,k])) for k in ks); ok(f"{hero}: the weapon lies in the hand as in the file",turn<1 and away<.05,(round(turn,2),round(away,3)))
        rest=(np.repeat(rig.pos[None],len(lp),0),np.repeat(rig.rot[None],len(lp),0)); q3=lq.copy(); p3=lp.copy()
        for k in ks: p3[:,k],q3[:,k]=rest[0][:,k],rest[1][:,k]
        smd(T/"r.smd",b,p3,q3); _f,fr=modkit.new_motion(g,{"type":"animation","path":c,"file":str(T/"r.smd")}); _p,q4=ac.frames_to_arrays(b,fr); ok(f"{hero}: one the file never moved is held as in the game",max(float(ac.qangle(q4[0,k],lq[0,k])) for k in ks)<1)
    # a skeleton without feet
    f=T/"x.fbx"; f.write_bytes(b"x"); M={"pelvis":"mixamorig:Hips","spine_1":"mixamorig:Spine","head":"mixamorig:Head","neck_0":"mixamorig:Neck"}
    for s,l in (("L","Left"),("R","Right")): M.update({f"{a}_{s}":f"mixamorig:{l}{n}" for a,n in (("arm_upper","Arm"),("arm_lower","ForeArm"),("hand","Hand"),("leg_upper","UpLeg"),("leg_lower","Leg"))})
    h=g.hero("Haze"); c=next(x for x in g.clips(h) if x.endswith("/weapon_stand_idle.vnmclip_c")); rig=ac.rig_for(modkit.canonical(modkit.clip_motion(g,c)[1])); gun=rig.names[ac.props_of(rig)[0]]
    for extra in ((),(gun,)):
        names=[*M,*extra]; idx=[rig.idx[k] for k in names]; rest=np.concatenate([rig.rest_wp[idx]*1.1,rig.rest_wq[idx]],1); called=[M.get(k,k) for k in names]
        pipe._read_with_blender=lambda *a,**k:{"rest":rest,"frames":np.repeat(rest[None],10,0),"names":called,"keyed":called,"actions":[],"action":""}
        try: n=len(modkit.new_motion(g,{"type":"animation","path":c,"file":str(f)})[1]); why=""
        except Exception as x: n,why=0,repr(x)
        ok(f"a file without feet{' but with the gun' if extra else ''} works",n>=10,why)
    finish()
w=make((1400,900)); idle(w); st,g,pv=w.studio,w.game,w.preview
def go(h): w.heroes.select(g.hero(h)["id"]); pump(until=lambda:pv.look and pv.look.hero["name"]==h); idle(w)
inside=lambda:{v["name"]:(st.edits if v["id"]==st.project["version_id"] else v["edits"]) for v in st.versions}
def two(name):
    st.start(modkit.new_project(name),None); st.put({"type":"effect","path":f"{w.hero['id']}/x","hero":w.hero["id"],"color":{"hue":10}}); st.add_version("Blue"); a,b=[v["id"] for v in st.versions]; st.open_version(a); idle(w); return a,b
go("Haze"); model=pv.look.hero["model"]
if PART=="versions":
    # an animation read for a version that is not open any more
    w.show_page("animations"); idle(w); pg=w.pages["animations"]; clip=next(c for c in g.clips(w.hero) if c.endswith("/weapon_stand_idle.vnmclip_c")); first,blue=two("Walks"); pump(until=lambda:pg.clips); idle(w); pg.select(clip); idle(w); pump(until=lambda:pg.path==clip and pg.b_replace.isEnabled(),limit=20)
    from app import mod_page_animations as MP
    g1,g2=[False],[False]; opts,look=modkit.import_options,pg.look; base=look.motion(clip,None); real=look.motion,MP.pipe.animations_in,modkit.new_motion,pv.keep_motion
    modkit.import_options=lambda *a:(wait(g1),{"loop":False,"on_spot":None})[1]; MP.pipe.animations_in=lambda *a:([],""); look.motion=lambda c,e:(wait(g2),base)[1]; modkit.new_motion=lambda *a,**k:None; pv.keep_motion=lambda *a:None; pg.play_mine=lambda:None
    (T/"walk.bvh").write_text("x"); pg.import_motion(str(T/"walk.bvh")); pump(.3); st.open_version(blue); w._said=""; g1[0]=True; pump(.6); ok("nothing is claimed after the first step","went into" not in w._said,w._said)
    g2[0]=True; idle(w); kinds={k:[e["type"] for e in v] for k,v in inside().items()}; ok("the animation is in the version it was picked in","animation" in kinds["First version"] and "animation" not in kinds["Blue"],kinds); ok("and it says so",'"First version"' in w._said,w._said); ok("the open version stays open",st.project["version_id"]==blue)
    g2[0]=False; w._start_new("A"); pump(.2); pg._try({"file":"imports/mods/x.bvh"},clip,"walk.bvh"); pump(.2); st.save(); w._start_new("B"); g2[0]=True; idle(w); ok("never into another mod",not st.edits,st.edits)
    look.motion,MP.pipe.animations_in,modkit.new_motion,pv.keep_motion=real; modkit.import_options=opts
    # the same part in two versions at once
    w.show_page("skins"); idle(w); sk=w.pages["skins"]; first,blue=two("Coats"); idle(w); gate=[False]; keep=modkit.keep_import; modkit.keep_import=lambda p,name="":(wait(gate),keep(p,name))[1]
    sk.use_picture(str(pic("red.png",(200,0,0)))); pump(.1); st.open_version(blue); pump(until=lambda:sk.mat is not None,limit=10); sk.use_picture(str(pic("blue.png",(0,0,250)))); pump(.1); gate[0]=True; idle(w); modkit.keep_import=keep
    got={k:[Path(x).name[:4] for e in v for x in (e.get("textures") or {}).values()] for k,v in inside().items()}; ok("each version has its picture",got=={"First version":["red_"],"Blue":["blue"]},got)
    # a newer version of a merged mod that only another version has
    m=[f for f in g.files if f.endswith(".vmat_c")][:2]; note=lambda x:json.dumps({"made_with":"x","name":"Friend mod","project":"friend1","v":x}).encode()
    def mk(n,data): modkit.build_mod.build_vpk_v2(data,T/n); return str(T/n)
    a=mk("friend_v1.vpk",{m[0]:g.read(m[0]),modkit.MARKER:note(1)}); b=mk("friend_v2.vpk",{m[0]:g.read(m[1]),modkit.MARKER:note(2)}); first,blue=two("Friends"); w.show_page("files"); p=w.pages["files"]; p.add(a); idle(w); st.open_version(blue); idle(w); answers[:]=["new"]; p.add(b); idle(w)
    got={k:[Path(e["file"]).name[:9] for e in v if e["type"]=="vpk"] for k,v in inside().items()}; ok("the newer one is in both",got=={"First version":["friend_v2"],"Blue":["friend_v2"]},got)
    # a full disk, and Ctrl+S
    w._start_new("Full"); st.put({"type":"effect","path":f"{w.hero['id']}/x","hero":w.hero["id"],"color":{"hue":10}}); st.save(); real_save=modkit.save_project; core.RETRY=300
    def full(*a): raise OSError(28,"full")
    modkit.save_project=full; st.touch("-"); pump(1.2); ok("saving failed and is tried again",st.failed and st._timer.isActive()); w.save(); ok("also after Ctrl+S",st.failed and st._timer.isActive()); modkit.save_project=real_save; pump(until=lambda:not st.dirty,limit=5); ok("saved as soon as there is room",not st.dirty and not st.failed); errors.clear()
    # the last mod's drive is away
    other=T/"elsewhere"; other.mkdir(); (modkit.PROJECTS/"Haze.json").write_text(json.dumps({**modkit.new_project("Haze"),"id":"wrong"})); core.LAST_PROJECT.write_text(str(other/"Haze.json")); told.clear(); w._open_last(); pump(.3); ok("no other mod of that name is opened",st.project["id"]!="wrong" and told,told)
    core.LAST_PROJECT.write_text(str(T/"old place"/modkit.PROJECTS.name/"Haze.json")); w._open_last(); ok("but a moved studio finds its own",st.project["id"]=="wrong")
    # shared parts
    from app import take_changes
    hat=lambda z:{"id":"h1","name":"Hat","model":{"file":"a.glb","move":[0,0,z]}}; mine={"type":"model","path":"m","id":"1","on":True,"parts":[hat(0)]}; th={**copy.deepcopy(mine),"parts":[hat(9)]}
    w._start_new("Join"); st.edits.append(copy.deepcopy(mine)); d=take_changes.TakeChanges(w,{"name":"T","edits":[th]},"T"); pk=d.rows[0][2]; ok("a changed shared part is not counted as taken",not d.chosen() and pk.currentData()=="mine"); pk.setCurrentIndex(pk.findData("both theirs")); ok("theirs can be taken",d.chosen()[0][0]["parts"]==[hat(9)]); d.reject()
    th["parts"].append({**hat(1),"id":"h2"}); d=take_changes.TakeChanges(w,{"name":"T","edits":[th]},"T"); ok("a new part comes along, mine stays",d.chosen()[0][0]["parts"]==[hat(0),{**hat(1),"id":"h2"}] and "You both have Hat" in d.rows[0][2].accessibleName(),d.chosen()); d.reject(); st.edits.clear()
    # closing while a hat is read
    from PySide6.QtGui import QCloseEvent
    st.save(); gate=[False]; asked.clear(); answers[:]=["stay"]; w.jobs.run(("part model","x","hat.fbx"),lambda:wait(gate),lambda _r:None,busy="Reading hat.fbx"); ev=QCloseEvent(); w.closeEvent(ev); ok("it asks before closing",not ev.isAccepted() and asked[-1][0]=="Still importing"); gate[0]=True; idle(w)
    # one version is empty without Blender
    w._start_new("V"); st.put({"type":"material","path":next(iter(g.materials(model))),"hero":w.hero["id"],"color":{"hue":10}}); st.add_version("Walk only"); st.edits.clear(); f=T/"w.blend"; f.write_bytes(b"BLENDER-"+os.urandom(64)); st.put({"type":"animation","path":clip,"hero":w.hero["id"],"file":modkit.keep_import(f)}); had=g.blender; g.__dict__["blender"]=""; built=[]; logs=[]; real_build=modkit.build
    def fake(p,o,log,game): built.append(p["name"]); f=T/f"{len(built)}.vpk"; f.write_bytes(b"v"); return f
    modkit.build=fake; w._pack=lambda out,to,p,game,*_a:to; import publish; from app import publish_window; publish.write=lambda *a:None; w._dialog=lambda job,*a,**k:job(lambda *x:logs.append(str(x[0]))); answers[:]=["without"]; w._build_all("share",T/"pkg"); ok("the empty version is left out and named",len(built)==1 and any("Walk only" in x and "left out" in x for x in logs),(built,logs))
    st.edits.clear(); st.versions[0]["edits"][:]=[]; st.put({"type":"animation","path":clip,"hero":w.hero["id"],"file":modkit.keep_import(f)}); answers[:]=["without"]
    try: w._build_all("share",T/"pkg2"); ok("nothing left: a reason",False)
    except modkit.ModError as e: ok("nothing left: a reason","Nothing is left" in str(e),str(e))
    modkit.build=real_build; g.__dict__["blender"]=had; finish()
arr=lambda t:(np.frombuffer(t[2],np.uint8) if isinstance(t[2],(bytes,bytearray)) else np.asarray(t[2])).reshape(-1,4)[:,:3].mean(0)
shown=lambda path:arr(next(p for p,o in zip(pv.edited.primitives,pv.owners) if o==path).texture_rgba)
if PART=="mods":
    body=next(p for p in pv.look.materials if p.endswith("hazev2.vmat_c")); w.show_page("skins"); sk=w.pages["skins"]; tex=modkit.colour_texture(g,body); cc=modkit.Compiler(g,lambda s:None); cc.reset(); out=modkit.compile_picture(cc,tex[:-2],Image.new("RGBA",(512,512),(200,30,30,255)),g.texture_info(tex)); cc.clear()
    def built():
        pk=T/"o.vpk"; modkit.build_mod.build_vpk_v2({k:v for k,v in modkit.build_files(g,st.project,lambda s:None).items() if k!=modkit.MARKER},pk); return np.asarray(Image.open(modkit.colour_picture(modkit.with_mods(g,body,[str(pk)]),body)).convert("RGB")).reshape(-1,3).mean(0)
    same=lambda:(lambda a,b:(np.abs(a-b).max()<14,(a.round(),b.round())))(shown(body),built()); old="models/heroes_staging/haze_old/"+tex.rsplit("/",1)[1]
    for name,files,moves in (("a mod that is merged later",out,{}),("a mod whose files moved in an update",{old:out[tex]},{old:tex})):
        pk=T/f"{len(moves)}.vpk"; modkit.build_mod.build_vpk_v2(files,pk); st.start(modkit.new_project("x"),None); idle(w); go("Haze"); st.put({"type":"material","path":body,"color":{"hue":120}}); idle(w); st.put({"type":"vpk","file":modkit.keep_import(pk),"label":"Red",**({"moves":moves} if moves else {})}); idle(w); sk.select(body); idle(w)
        s=same(); ok(f"{name}: preview and mod are the same",*s); ok(f"{name}: own colours lie on its picture",s[1][0][1]>s[1][0][0]+60,s[1]); ok(f"{name}: the page names it","Red paints" in sk.lbl_note.text(),sk.lbl_note.text())
        st.edits[:]=[e for e in st.edits if e["type"]=="vpk"]; st.touch("",""); idle(w); s=same(); ok(f"{name}: alone it shows as it is",s[0] and np.abs(s[1][0]-[200,30,30]).max()<14,s[1])
    finish()
# PART model: one piece of the own body with a colour, and a part changed while its hat is read
import dmx_mesh
from tools import asset_catalog as ac
from app.mod_page_base import embed_glb
mo=w.pages["models"]; pn=mo.panel; ed=lambda:modkit.find_edit(st.project,"model",model) or {}
w.show_page("models"); pump(.2); A,B=pv.look.pieces.all_parts()[:2]; pn._take(A); pn._change(color={"hue":40}); idle(w); gate=[False]; keep=modkit.keep_import; modkit.keep_import=lambda *a,**k:(wait(gate),keep(*a,**k))[1]
pn.add_model(HAT,True); pump(.2); pn._change(color={"hue":200},move=[0,0,2]); pump(.3); pn._finish(); pn._take(B); pump(.2); gate[0]=True; idle(w); modkit.keep_import=keep; q=ed()["parts"][0]; ok("changes made while the hat was read stay",(q.get("color") or {}).get("hue")==200 and q.get("move")==[0,0,2] and q.get("model"),q); pn._finish()
st.start(modkit.new_project("y"),None); idle(w); go("Haze"); f=T/"haze.glb"; embed_glb(Path(ac.extract_asset_glb(model,deadlock_dir=g.dir,log_cb=lambda s:None)),f)
b=f.read_bytes(); n=struct.unpack_from("<I",b,12)[0]; js=json.loads(b[20:20+n]); tail=b[20+n:]; mats=js["materials"]
i,q=max(((i,q) for i,m in enumerate(js["meshes"]) for q in m["primitives"] if mats[q["material"]]["name"].lower().split("/")[-1].split(".")[0]=="hazev2"),key=lambda x:js["accessors"][x[1]["indices"]]["count"])
a=js["accessors"][q["indices"]]; k=a["count"]//6*3; a2={**a,"count":a["count"]-k,"byteOffset":a.get("byteOffset",0)+k*{5123:2,5125:4}[a["componentType"]]}; a["count"]=k
for x in (a,a2): x.pop("min",None); x.pop("max",None)
js["accessors"].append(a2); js["meshes"].append({"name":"jacket","primitives":[{**q,"indices":len(js["accessors"])-1}]}); nd=next(x for x in js["nodes"] if x.get("mesh")==i); js["nodes"].append({**nd,"name":"jacket","mesh":len(js["meshes"])-1}); js["scenes"][0]["nodes"].append(len(js["nodes"])-1)
t=json.dumps(js).encode(); t+=b" "*(-len(t)%4); f2=T/"split.glb"; f2.write_bytes(b[:8]+struct.pack("<I",20+len(t)+len(tail))+struct.pack("<I4s",len(t),b"JSON")+t+tail)
mo.import_model(str(f2)); idle(w); pc=pv.edited.pieces; two_=[k for k in pc.own if pc.regions[k].skin=="hazev2"]; ok("two pieces with one material",len(two_)==2,two_); pn._take({two_[0]:np.ones(len(pc.regions[two_[0]].tri),bool)}); pn._change(color={"hue":120}); idle(w); seen=[]
def cap(src,dst,prims): seen.extend((d["mesh"],d["material"],d["smd_mat"]) for d in prims); raise modkit.ModError("stop")
real=dmx_mesh.replace_geometry; dmx_mesh.replace_geometry=cap
try: modkit.build_edit(g,modkit.with_skin(st.project,ed()),lambda s:None)
except modkit.ModError as e: ok("stopped where it should","stop" in str(e),str(e))
dmx_mesh.replace_geometry=real; rows=[x[2] for x in seen if x[1].lower().split("/")[-1].split(".")[0]=="hazev2"]; ok("only that piece gets the new look in the mod",len(rows)==2 and len(set(rows))==2,seen)
finish()
