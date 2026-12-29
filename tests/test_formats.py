"""A hero out to other programs as FBX, GLB and SMD, and back: every bone, wrong size and direction, renamed bones, models, the window."""
from base import *
import json, subprocess, re; import numpy as np; sys.stdout.reconfigure(encoding="utf-8",errors="replace")
from app import blender_window as bw, format_window as fw
from app.mod_preview import Look
from tools import other_formats as of, blender_link as bl, anim_core as ac, taunt_studio_pipeline as pipe
import model_swap as ms
part=sys.argv[1]; name=sys.argv[2] if len(sys.argv)>2 else "Haze"
def clip(h,n): return next(c for c in g.clips(h) if c.endswith(f"/{n}.vnmclip_c"))
def out(name,names,kinds=("glb","fbx","smd")):
    """The hero as the window would save it."""
    h=g.hero(name); L=Look(g,h); C=[clip(h,n) for n in names]; todo=[(n,lambda c=c:L.motion(c,None)) for n,c in zip(names,C)]; still=L.motion(clip(h,"weapon_stand_idle"),None)
    bw.embed_glb(bw.asset_catalog.extract_asset_glb(h["model"],deadlock_dir=g.dir,log_cb=lambda s:None),T/"in.glb"); of.glb(T/"in.glb",T/"o.glb",L.asset,todo,None,still)
    if "fbx" in kinds: of.fbx(g.blender,T/"o.glb",T/"o.fbx",name,names)
    if "smd" in kinds: of.smd(T/"smd",L.asset,todo,None,still)
    return h,L,C
def off(L,e):
    """(inches, degrees) the change is away from the game's animation, at the bone where it is most."""
    _f,_n,lp,lq=of.motion(g,e); fps,cb,op,oq=modkit.clip_motion(g,e["path"]); op,oq=bl.at_rate(op,oq,fps); R=ac.rig_for(cb); a,b=R.fk(lp,lq),R.fk(op,oq)
    return (np.linalg.norm(a[0]-b[0],axis=2),ac.qangle(a[1],b[1]),R.names) if len(lp)==len(op) else (np.array([[999.]]),np.array([[999.]]),["length"])
def edit(L,c,f,action=""): return fw.recognised(L,{"type":"animation","path":c,"file":str(f),"action":action})
def through(src,to,code,**how):
    """What another program would do to the file; `how` goes to the FBX export."""
    s=T/f"{to.stem}.py"; s.write_text(f'''import bpy,math
from mathutils import Matrix
bpy.ops.wm.read_factory_settings(use_empty=True); bpy.context.scene.render.fps=30
bpy.ops.import_scene.fbx(filepath={str(src)!r}); arm=next(o for o in bpy.data.objects if o.type=="ARMATURE")
for a in bpy.data.actions:  # the studio's file moves nothing but bones
    for l in a.layers:
        for st in l.strips:
            for b in st.channelbags:
                for c in [c for c in b.fcurves if not c.data_path.startswith("pose")]: b.fcurves.remove(c)
{code}
bpy.ops.export_scene.fbx(filepath={str(to)!r},add_leaf_bones=False,bake_anim_use_nla_strips=False,bake_anim_simplify_factor=0,**{how!r}); print("DONE")''',encoding="utf-8")
    r=subprocess.run([g.blender,"-b","--factory-startup","--python-exit-code","1","--python",str(s)],capture_output=True,text=True,errors="replace"); assert "DONE" in r.stdout,(r.stdout+r.stderr)[-1500:]; return to
if part=="window":
    half=name; w=make(); pump(until=lambda:w.game and w.hero and w.preview.look,limit=90); idle(w); g=w.game
else: g=core.SafeGame()
if not setup_window.check.is_it(setup_window.check.BY_KEY["blender"],g.blender): print("SKIP no Blender on this PC",flush=True); os._exit(0)

if part=="out":
    names={"Haze":["reload_idle","weapon_run_n"],"Abrams":["reload_idle_start","weapon_run_n"]}[name]; H,L,C=out(name,names)
    for kind in ("glb","fbx","smd"):
        f=T/f"o.{kind}"; inside=[] if kind=="smd" else [n for n,_s in pipe.animations_in(f,g.blender)[0]]; ok(f"{kind}: all animations are in it, with their names",kind=="smd" or sorted(fw.core and __import__("app.motion_file",fromlist=["x"]).shown(n) for n in inside)==sorted(names),inside)
        for n,c in zip(names,C):
            file=T/"smd"/"animations"/f"{n}.smd" if kind=="smd" else f; e,got=edit(L,c,file,next((a for a in inside if n in a),"")); d,q,b=off(L,e); ok(f"{kind} {n}: every bone is back",got.own and d.max()<.05 and q.max()<.5,(round(float(d.max()),4),round(float(q.max()),3)))
            ok(f"{kind} {n}: nothing to put right, nothing to ask",not got.said(fw.bone_words) and not got.doubt,(got.said(fw.bone_words),got.doubt)); ok(f"{kind} {n}: counts as the game's",of.same(L.asset,L.motion(c,e),L.motion(c,None)))
elif part=="back":
    n="reload_idle"; H,L,C=out("Haze",[n],("fbx","smd")); c=C[0]; R=L.asset.skeleton.rig
    f=through(T/"o.fbx",T/"large.fbx","for o in [x for x in bpy.data.objects if x.parent is None]: o.matrix_world=Matrix.Rotation(math.radians(90),4,'X')@Matrix.Scale(100,4)@o.matrix_world"); e,got=edit(L,c,f); d,q,_b=off(L,e); s=got.said(fw.bone_words)
    ok("in centimetres and on its side: put right",got.own and d.max()<.1 and q.max()<1,(round(float(d.max()),3),round(float(q.max()),2))); ok("and says so in one line",s==["The file was in centimetres and lying on its side. That is put right."],s); ok("without a question",not got.doubt)
    f=through(T/"o.fbx",T/"names.fbx",'''
for o in list(bpy.data.objects):
    if o.type=="MESH": bpy.data.objects.remove(o)
arm.data.bones["hand_L"].name="Hand of mine"; arm.data.bones["spine_1"].name="rib"
bpy.context.view_layer.objects.active=arm; bpy.ops.object.mode_set(mode="EDIT")
for n in [b.name for b in arm.data.edit_bones if b.name=="head" or any(p.name=="head" for p in b.parent_recursive)]: arm.data.edit_bones.remove(arm.data.edit_bones[n])
for b in arm.data.edit_bones: b.name="haze:"+b.name
bpy.ops.object.mode_set(mode="OBJECT")'''); e,got=edit(L,c,f); d,q,b=off(L,e) if got.own else (np.array([[999.]]),)*2+([],); s=got.said(fw.bone_words); print("  ",s)
    ok("renamed bones are found by their place",got.renamed=={"hand_L":"Hand of mine","spine_1":"rib"},got.renamed); ok("a missing one is named in plain words",any(x.startswith("Missing in the file: head") for x in s) and "head" in got.missing,s); ok("the rest is used, and the head moves as in the game",d.max()<.1,[(b[k],round(float(d[:,k].max()),2)) for k in np.argsort(-d.max(0))[:5]])
    f=through(T/"o.fbx",T/"turned.fbx",'''
a=next(iter(bpy.data.actions)); bpy.context.view_layer.objects.active=arm; T=Matrix.Rotation(math.radians(-90),4,"X"); W=arm.matrix_world.copy(); tops=[b for b in arm.pose.bones if b.parent is None]; sc=bpy.context.scene; k0,k1=map(int,a.frame_range); keep={}
for k in range(k0,k1+1):
    sc.frame_set(k); keep[k]=[b.matrix.copy() for b in tops]
for k in range(k0,k1+1):
    sc.frame_set(k)
    for b,m in zip(tops,keep[k]):
        b.rotation_mode="QUATERNION"; b.matrix=W.inverted()@T@W@m
        for p in ("location","rotation_quaternion"): b.keyframe_insert(p,frame=k)'''); e,got=edit(L,c,f); ok("only the movement is turned: not sure, so it asks",got.own and got.doubt is not None,(got.own,got.doubt))
    if got.doubt:
        d,q,_b=off(L,{**e,"exact":{**e["exact"],"turn":got.doubt}}); d0,_q,_b=off(L,e); ok("turned it is right, untouched it lies",d.max()<.2 and d0.max()>20,(round(float(d.max()),3),round(float(d0.max())))); t=time.time(); pics=fw.poses(L,c,e,got.doubt); ok("two pictures to choose from",len(pics)==2 and pics[0]!=pics[1],round(time.time()-t,1))
        d=fw.Which(None,"turned.fbx","Reload Idle",pics); d.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); d.show(); shot(d,"which"); d.both["turn"].click(); ok("a click answers",d.answer=="turn")
    f=T/"moved.smd"; text=(T/"smd"/"animations"/f"{n}.smd").read_text(); i=R.names.index("arm_upper_R"); f.write_text(re.sub(rf"(?m)^{i} (\S+ \S+ \S+) (\S+)",lambda m:f"{i} {m[1]} {float(m[2])+.5:.6f}",text)); e,got=edit(L,c,f); d,q,b=off(L,e); at=lambda x:float(d[:,b.index(x)].max())
    gun=next(R.names[k] for k in ac.props_of(R) if ac.holding_hand(R,k,*R.fk(L.motion(clip(H,"weapon_stand_idle"),None).pos,L.motion(clip(H,"weapon_stand_idle"),None).rot))==R.idx["hand_R"]); ok("a changed arm: the hand and its gun go along, the rest stays",at("hand_R")>2 and at(gun)>2 and max(at("hand_L"),at("head"),at("ankle_L"))<.05,{x:round(at(x),2) for x in ("hand_R",gun,"hand_L","head")})
    m=L.motion(c,{**e,"fit_time":True}); ok("it can be as long as the game's",m.count==L.motion(c,None).count,m.count); f.write_text(text[:4000]); 
    try: edit(L,c,f); ok("a cut-off file says so",False)
    except modkit.ModError as x: ok("a cut-off file says so","moved.smd" in str(x),str(x))
elif part=="colors":  # what the game paints without a picture, and its tints: in every kind of file, and back in the studio
    name=" ".join(sys.argv[2:]); H,L,C=out(name,[]); a=L.asset; bw.embed_glb(bw.asset_catalog.extract_asset_glb(H["model"],deadlock_dir=g.dir,log_cb=lambda s:None),T/"b.glb"); of.recolor(T/"b.glb",a)
    at=lambda im,uv:im[np.floor(uv[:,1]%1*im.shape[0]).astype(int)%im.shape[0],np.floor(uv[:,0]%1*im.shape[1]).astype(int)%im.shape[1]].astype(float); pic=lambda t:np.frombuffer(bytes(t[2]),np.uint8).reshape(t[1],t[0],4)[...,:3] if t else np.full((4,4,3),255,np.uint8)
    names=list(dict.fromkeys(p.material_name for p in a.primitives if p.shown and p.blend not in("blend","add") and (p.vcolors is not None or min(p.base_color[:3])<.95))); painted={p.material_name for p in a.primitives if p.vcolors is not None}
    for f in [T/"o.glb",T/"o.fbx",T/"b.glb",*sorted((T/"smd").glob("*.smd"))]:
        src=ms.load_source(f,g.blender)
        if f.suffix==".smd" and not any(re.sub(r"(_painted\d?)?(\.\d+)?$","",p.material_name) in names for p in src.primitives): continue
        _k,got=ms.fit(src,a,{"fit":"native","own_materials":True,"skip":[n for n in {p.mesh_name for p in src.primitives} if not any(re.match(re.escape(k)+r"(_painted\d?)?(\.\d+)?$",p.material_name) for p in src.primitives if p.mesh_name==n for k in names)]}); looks=ms._own_looks([dict(d) for d in got],a,"native",{}); bad=[]; n=0
        for k in names:
            P=[p for p in a.primitives if p.shown and p.material_name==k]; T3=[p.indices.reshape(-1,3) for p in P]; want=np.concatenate([at(pic(p.texture_rgba),p.uvs[t].mean(1))*(p.vcolors[t][...,:3].mean(1)/255 if p.vcolors is not None else np.array(p.base_color[:3])) for p,t in zip(P,T3)]); spot=np.concatenate([p.v_rest[t].mean(1) for p,t in zip(P,T3)])
            for which,D in (("file",got),("studio",looks)):
                far=[]
                for d in D:
                    if not re.fullmatch(re.escape(ms.material_slug(k))+r"(_painted\d?)?(_\d{3})?",ms.material_slug(d["material"])): continue
                    if "glow" in (d["surface"] or {}):  # its light is in the picture
                        if "_painted" in d["material"]: bad.append((k,"glows all over, whatever its picture shows"))
                        continue
                    if which=="studio" and k in painted and d["texture"] is not None and min(np.ptp(pic(d["texture"]).reshape(-1,3),axis=0).max(),pic(d["texture"]).min())>254: bad.append((k,"white"))
                    t=d["idx"]; c=at(pic(d["texture"]),np.asarray(d["uv"])[t].mean(1))*(np.array(d["color"][:3])**(1/2.2) if which=="file" else np.array(d["color"][:3])); mid=np.asarray(d["v"])[t].mean(1)
                    for i in range(0,len(t),max(1,len(t)//150)):
                        near=np.nonzero(((spot-mid[i])**2).sum(1)<2e-3)[0]
                        if len(near): far.append(np.abs(want[near]-c[i]).mean(1).min())
                n+=len(far)
                if f.name=="b.glb" and P[0].blend=="mask" and k in painted: continue  # Blender mixes picture and points itself
                if far and (np.mean(far)>9 or np.percentile(far,90)>30): bad.append((k,which,len(far),round(float(np.mean(far)),1)))
        if n or f.suffix!=".smd": ok(f"{f.name}: the game's colours",n>20 and not bad,(n,bad))
elif part=="model":
    H,L,C=out(name,[],("fbx","smd")); a=L.asset; big=max(range(len(a.primitives)),key=lambda i:len(a.primitives[i].v_rest)); bodyname=w0=None
    from app.mod_pages import ModelsPage, mesh_part; body=ModelsPage.body_part(L); v=lambda x,n:np.concatenate([p.v_rest[np.unique(p.indices)] for p in x.primitives if mesh_part(p.mesh_name)==n and p.shown])
    for f in (T/"o.glb",T/"o.fbx",T/"smd"/f"{body}.smd"):
        src=ms.load_source(f,g.blender); kind,_p=ms.classify(src,a); ok(f"{f.name}: known as {name}",kind=="native",kind); k,prims=ms.fit(src,a,{"skip":[n for n in {p.mesh_name for p in src.primitives} if mesh_part(n)!=body]}); got=np.concatenate([p["v"] for p in prims]) if prims else np.zeros((1,3)); want=v(a,body)
        some=want[::max(1,len(want)//1500)]; d=max(np.sqrt(((got-q)**2).sum(1).min()) for q in some); ok(f"{f.name}: every point is where it was",d<.02,round(float(d),4)); ok(f"{f.name}: nothing to say",ms.put_right(src,a)[1:]==("",{}) and abs(ms.put_right(src,a)[0]-1)<.01,ms.put_right(src,a))
        mats={re.sub(r"\.\d{3}$","",p.material_name) for p in src.primitives if mesh_part(p.mesh_name)==body}; ok(f"{f.name}: the materials keep their names",mats=={p.material_name for p in a.primitives if mesh_part(p.mesh_name)==body and p.shown},mats)
    f=through(T/"o.fbx",T/"large.fbx",'''arm.data.bones["hand_L"].name="Mine"
for o in [x for x in bpy.data.objects if x.parent is None]: o.matrix_world=Matrix.Rotation(math.radians(90),4,'X')@Matrix.Scale(100,4)@o.matrix_world'''); src=ms.load_source(f,g.blender); r=ms.put_right(src,a); ok("a large model on its side with a new bone name is put right",80<r[0]<125 and r[1] and r[2]=={"hand_L":"Mine"},r)
    ok("pictures lie next to the SMD",len(list((T/"smd").glob("*.png")))>=3 and max(p.stat().st_size for p in (T/"smd").glob("*.png"))>50000,[p.name for p in (T/"smd").glob("*.png")])
    h2=g.hero("Apollo"); L2=Look(g,h2); bw.embed_glb(bw.asset_catalog.extract_asset_glb(h2["model"],deadlock_dir=g.dir,log_cb=lambda s:None),T/"a.glb"); of.glb(T/"a.glb",T/"b.glb",L2.asset,[]); left={mesh_part(p.mesh_name) for p in ms.load_source(T/"b.glb","").primitives}; ok("faces the game shows only at times are left out",left=={mesh_part(p.mesh_name) for p in L2.asset.primitives if p.shown} and any(not p.shown for p in L2.asset.primitives),left)
elif half=="out":
    H=w.hero; fw.FormatWindow.open=lambda self:(self.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True),QDialog.open(self)); win=lambda:next((x for x in app.topLevelWidgets() if isinstance(x,fw.FormatWindow) and x.isVisible()),None)
    w.show_page("animations"); an=w.pages["animations"]; pump(until=lambda:an.clips); idle(w); by=an._by_name(); c=next(c for n,c in by.items() if n.startswith("reload_")); c2=by["weapon_stand_idle"]; an._open(c); idle(w)
    an._elsewhere(); pump(until=win); s=win(); ok("this animation is ticked",s.chosen()==[c]); ok("four kinds, each with what it is good for",len(s.r_kind)==4 and s.kind()=="fbx"); ok("time and size are said",re.search(r"about \d+ (seconds|minutes?) and \d+ MB",s.lbl.text()),s.lbl.text()); shot(s,"formats")
    saved=T/"mine.fbx"; core.save_file=lambda *a:str(saved.with_suffix("")); core.pick_folder=lambda *a:str(T); s._ticked={c,c2}; s._filter(); s._count(); s.make(); ok("FBX saves",pump(until=lambda:win() is None,limit=60) and saved.exists(),w._said); idle(w)
    for kind,f in (("glb",T/"mine.glb"),("smd",T/f"{H['name']} SMD")):
        core.save_file=lambda *a:str(f); fw.open_hero(w,[c,c2]); pump(until=win); s=win(); ok("the last kind is remembered",s.kind()==fw.SAVED["kind"]); s.r_kind[kind].click(); s.make(); ok(f"{kind} saves",pump(until=lambda:win() is None,limit=60) and f.exists(),w._said); idle(w)
    fw.open_hero(w,[c,c2]); pump(until=win); s=win(); s.r_all.click(); s.r_kind["fbx"].click(); core.save_file=lambda *a:str(T/"never.fbx"); s.make(); pump(until=lambda:"Reading animation 3" in s.lbl.text(),limit=30); s.b_no.click(); pump(until=lambda:not s.working,limit=15); ok("it can be stopped, and leaves nothing",not s.working and not list(T.glob("never*"))); s.reject(); idle(w)
    answers[:]=["all"]; w.take_file(str(saved)) if False else an.import_motion(str(saved)); idle(w); ok("an untouched file changes nothing","is different" in w._said and not w.studio.has("animation",c),w._said)
    ok("no errors",not errors,errors)
elif half=="back":
    H=w.hero; w.show_page("animations"); an=w.pages["animations"]; pump(until=lambda:an.clips); idle(w); by=an._by_name(); c=next(c for n,c in by.items() if n.startswith("reload_")); c2=by["weapon_stand_idle"]; L=w.preview.look; of.smd(T/f"{H['name']} SMD",L.asset,[(bw.stem(x),lambda x=x:L.motion(x,None)) for x in (c,c2)],None,L.motion(c2,None))
    folder=T/f"{H['name']} SMD"/"animations"; L=w.preview.look; i=L.asset.skeleton.rig.names.index("arm_upper_R"); one,two=folder/f"{bw.stem(c)}.smd",folder/f"{bw.stem(c2)}.smd"
    turn=lambda t:re.sub(rf"(?m)^{i} (\S+ \S+ \S+) (\S+)",lambda m:f"{i} {m[1]} {float(m[2])+.5:.6f}",t); one.write_text(turn(one.read_text())); stranger=folder/"nobody.smd"; stranger.write_text(two.read_text()); an.path=""; w.take_smds([str(one),str(two),str(stranger)]); idle(w)
    ok("several SMD files at once: the changed one is in",w.studio.has("animation",c) and not w.studio.has("animation",c2) and "nobody.smd" in w._said and "1 other is the same" in w._said,w._said); ok("the page goes there",an.path==c,an.path); ok("it can be as long as the game's",not an.chk_time.isHidden())
    w.studio.undo(); an._open(c2); idle(w); answers[:]=["home"]; an.import_motion(str(one)); idle(w); ok("called like another animation: asks which",w.studio.has("animation",c) and not w.studio.has("animation",c2) and core.clip_name(c) in asked[-1][1],asked[-1]); e=w.studio.edit("animation",c); ok("used exactly",e.get("exact")=={"model":H["model"]},e)
    m=modkit.new_project(); m["edits"]=[{**e,"on":True}]; files=modkit.build_edit(g,m["edits"][0],lambda s:None); ok("it can be built into the mod",any(k.endswith("vnmclip_c") for k in files),list(files)); w.studio.undo(); an._open(c); idle(w)
    quarter=lambda t:re.sub(r"(?m)^0 (\S+) (\S+) (\S+) (\S+) (\S+) (\S+)$",lambda x:x[0],t); names,par,pos,rot,_s=of._nodes(two); wp,wq=of._world(par,pos,rot); Q=ac.qaxis([1.,0,0],90); M=bl._mats(ac.qrot(Q,wp),ac.qmul(Q,wq)); lying=T/f"{bw.stem(c2)}.smd"; lying.write_text("version 1\nnodes\n"+"".join(f'{k} "{n}" {par[k]}\n' for k,n in enumerate(names))+"end\n"+of._frames(M,par))
    seen=[]; fw.which=lambda p,f,n,pics:(seen.append((f,n,len(pics))),"turn")[1]; an._open(c2); idle(w); an.import_motion(str(lying)); idle(w); e=w.studio.edit("animation",c2); ok("lying in the file only while it moves: asks once, and turns it",len(seen)==1 and e.get("exact",{}).get("turn"),(seen,e.get("exact"))); d=off(L,e)[0].max(); ok("then it stands as in the game",d<.1,round(float(d),3)); w.studio.undo()
    fw.which=lambda *a:""; an.import_motion(str(lying)); idle(w); ok("cancelled: nothing changes",not w.studio.has("animation",c2)); w.studio.undo() if False else None
    gun=next(f for f in (T/f"{H['name']} SMD").glob("*.smd") if "gun" in f.name or "weapon" in f.name); w.show_page("models"); idle(w); mo=w.pages["models"]; mo.import_model(str(gun)); idle(w); e=w.studio.edit("model",H["model"]); ok("a gun alone takes the gun's place, not the body's",e.get("replace")==[gun.stem],e.get("replace")); ok("no errors",not errors,errors)
print(f"{n_ok[0]} passed, {n_ok[1]} failed"); sys.stdout.flush(); os._exit(0)
