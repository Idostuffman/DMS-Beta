"""A hero as a model for Source Filmmaker, made with Valve's compiler and read back with the studio's own reader; an animation back from SFM as DMX, in every form; into a stand-in for SFM's folder and out again."""
from base import *
import numpy as np, re, subprocess, struct; sys.stdout.reconfigure(encoding="utf-8",errors="replace")
from app import format_window as fw
from app.mod_preview import Look
from tools import sfm_link as sl, source1, dmx_anim, extract_tf2_taunts as ex, other_formats as of, blender_link as bl, anim_core as ac, taunt_studio_pipeline as pipe
part=sys.argv[1]; name=" ".join(sys.argv[2:]) or "Haze"
tool=sl.compiler(pipe.load_manifest()["paths"])
if not tool: print("SKIP neither SFM nor Team Fortress 2 on this PC",flush=True); os._exit(0)
def clip(h,n): return next(c for c in g.clips(h) if c.endswith(f"/{n}.vnmclip_c"))
from PIL import Image
tex=lambda p: Image.frombytes("RGBA",p.texture_rgba[:2],bytes(p.texture_rgba[2])) if p.texture_rgba else None
def moves(mdl):
    """{animation: (bones, places, turns)} in the model, as the game has them"""
    d=mdl.read_bytes(); B=ex.parse_mdl_bones(d); par=np.array([b["parent"] for b in B]); out={}
    for x in ex.full_animations(d):
        _f,_n,fr=ex.decode_mdl_anim(d,B,x["name"]); out[x["name"].lstrip("@")]=([b["name"] for b in B],par,np.array([[b[0] for b in f] for f in fr],float),np.array([[b[1] for b in f] for f in fr],float))
    return out
def dmx(names,par,P,Q,fps=30,shift=0.0):
    """What SFM writes for an animation, as text."""
    import uuid; ids=[str(uuid.uuid4()) for _ in names]; tr=[str(uuid.uuid4()) for _ in names]; f=lambda a:" ".join(f"{x:.6f}" for x in a)
    def joint(i):
        kids=",\n".join(joint(k) for k in range(len(names)) if par[k]==i); return f'"DmeJoint"\n{{\n"id" "elementid" "{ids[i]}"\n"name" "string" "{names[i]}"\n"transform" "DmeTransform"\n{{\n"id" "elementid" "{tr[i]}"\n"name" "string" "{names[i]}"\n"position" "vector3" "{f(P[0,i])}"\n"orientation" "quaternion" "{f(Q[0,i])}"\n}}\n"shape" "element" ""\n"visible" "bool" "1"\n"children" "element_array"\n[\n{kids}\n]\n}}'
    def chan(i,what,kind,v):
        t=",\n".join(f'"{shift+k/fps:.4f}"' for k in range(len(v))); w=",\n".join(f'"{f(x)}"' for x in v); K={"vector3":"Vector3","quaternion":"Quaternion"}[kind]
        return f'"DmeChannel"\n{{\n"id" "elementid" "{uuid.uuid4()}"\n"name" "string" "{names[i]}_{what[0]}"\n"toElement" "element" "{tr[i]}"\n"toAttribute" "string" "{what}"\n"log" "Dme{K}Log"\n{{\n"id" "elementid" "{uuid.uuid4()}"\n"name" "string" "log"\n"layers" "element_array"\n[\n"Dme{K}LogLayer"\n{{\n"id" "elementid" "{uuid.uuid4()}"\n"name" "string" "layer"\n"times" "time_array"\n[\n{t}\n]\n"values" "{kind}_array"\n[\n{w}\n]\n}}\n]\n}}\n}}'
    ch=",\n".join(chan(i,"position","vector3",P[:,i])+",\n"+chan(i,"orientation","quaternion",Q[:,i]) for i in range(len(names))); top=",\n".join(joint(i) for i in range(len(names)) if par[i]<0)
    return f'<!-- dmx encoding keyvalues2 1 format model 18 -->\n"DmElement"\n{{\n"id" "elementid" "{uuid.uuid4()}"\n"name" "string" "scene"\n"skeleton" "DmeModel"\n{{\n"id" "elementid" "{uuid.uuid4()}"\n"name" "string" "hero"\n"children" "element_array"\n[\n{top}\n]\n}}\n"animationList" "DmeAnimationList"\n{{\n"id" "elementid" "{uuid.uuid4()}"\n"name" "string" "list"\n"animations" "element_array"\n[\n"DmeChannelsClip"\n{{\n"id" "elementid" "{uuid.uuid4()}"\n"name" "string" "clip"\n"timeFrame" "DmeTimeFrame"\n{{\n"id" "elementid" "{uuid.uuid4()}"\n"name" "string" "t"\n"start" "time" "0"\n"duration" "time" "{(len(P)-1)/fps}"\n"offset" "time" "{shift}"\n"scale" "float" "1"\n}}\n"channels" "element_array"\n[\n{ch}\n]\n}}\n]\n}}\n}}\n'
def fake(root):
    """The folders and files of SFM that matter here."""
    u=root/"game"/"usermod"; u.mkdir(parents=True); (root/"game"/"sfm.exe").write_bytes(b""); (u/"gameinfo.txt").write_bytes(b'"GameInfo"\r\n{\r\n\tgame "SFM"\r\n\tFileSystem\r\n\t{\r\n\t\tSteamAppId 1840\r\n\t\tSearchPaths // the list\r\n\t\t{\r\n\t\t\tGame\t\t\t\t|gameinfo_path|.\r\n\t\t\tGame\t\t\t\ttf\r\n\t\t}\r\n\t}\r\n}\r\n'); (root/"game"/"tf"/"models").mkdir(parents=True); (root/"game"/"tf"/"models"/"mine.mdl").write_bytes(b"mine"); return root
every=lambda r:{p.relative_to(r).as_posix():p.read_bytes() for p in r.rglob("*") if p.is_file()}
if part=="window":
    w=make(); pump(until=lambda:w.game and w.hero and w.preview.look,limit=90); idle(w); g=w.game
else: g=core.SafeGame()

if part=="model":
    h=g.hero(name); L=Look(g,h); A=L.asset; C=[clip(h,n) for n in ("weapon_stand_idle","weapon_run_n")]; t=time.time(); got=sl.make(tool[0],h["name"],A,[(Path(c).stem,lambda c=c:L.motion(c,None)) for c in C],T,tex,L.motion(C[0],None)); print("   made in",round(time.time()-t,1),"s, thinned",round(got["thinned"],2),"merged",got["merged"]); f=T/"models"/"deadlock_studio"/f"{sl.slug(name)}.mdl"
    m=source1.model(source1.Content([T]),f.relative_to(T).as_posix()); v,o=np.concatenate([x.v for x in m.meshes])/sl.SCALE,np.concatenate([p.v_rest[np.unique(p.indices)] for p in A.primitives if p.shown]); ok("it is the right size, upright, facing forward",np.abs(np.array([v.min(0)-o.min(0),v.max(0)-o.max(0)])).max()<.6,np.abs(np.array([v.min(0)-o.min(0),v.max(0)-o.max(0)])).max()); ok("every point is one of the hero's",max(float(np.sqrt(((o-q)**2).sum(1).min())) for q in v[::max(1,len(v)//300)])<.01)
    ok("no more bones than the format has",len(m.bones)<=128,len(m.bones)); ok("Valve's names for the body",{"bip_pelvis","bip_head","bip_hand_L","bip_upperArm_R","bip_foot_L"}<=set(m.bones)); mats=T/"materials"/m.folders[0]; need={x.material for x in m.meshes}; ok("every material and its picture is there",all((mats/f"{x}.vmt").exists() and (mats/f"{x}.vtf").exists() for x in need),need)
    p=max((p for p in A.primitives if p.shown and p.texture_rgba),key=lambda p:p.texture_rgba[0]); a=np.asarray(source1.picture((mats/f"{sl.slug(p.material_name)}.vtf").read_bytes()).convert("RGB")).astype(float); b=np.asarray(tex(p).convert("RGB").resize((a.shape[1],a.shape[0]))).astype(float); ok("the picture looks the same",np.abs(a-b).mean()<4,(a.shape,round(float(np.abs(a-b).mean()),2)))
    R=A.skeleton.rig
    for n,(B,par,P,Q) in moves(f).items():
        wp,_q=of._world(par,P,Q); M=L.motion(next(c for c in C if Path(c).stem==n),None); op,_q=R.fk(M.pos,M.rot); low=[x.lower() for x in R.names]; pairs=[(i,low.index(k)) for i,x in enumerate(B) if (k:=sl.OURS.get(x.lower(),x).lower()) in low and re.match("bip|weapon|finger",x)]; d=np.linalg.norm(wp[:,[i for i,_ in pairs]]/sl.SCALE-op[:,[k for _,k in pairs]],axis=2); ok(f"{n}: moves as in the studio",len(wp)==len(op) and d.max()<.12,(len(wp),len(op),len(pairs),round(float(d.max()),3)))
elif part=="colors":  # what the game paints without a picture, and its tints
    h=g.hero(name); L=Look(g,h); A=L.asset; sl.make(tool[0],h["name"],A,[],T,tex,None); m=source1.model(source1.Content([T]),f"models/deadlock_studio/{sl.slug(name)}.mdl"); mats=T/"materials"/m.folders[0]
    def at(im,uv): h_,w_=im.shape[:2]; return im[np.floor(uv[:,1]%1*h_).astype(int)%h_,np.floor(uv[:,0]%1*w_).astype(int)%w_].astype(float)
    bad,seen=[],0
    for k in dict.fromkeys(p.material_name for p in A.primitives if p.shown and (p.vcolors is not None or min(p.base_color[:3])<.95)):
        P=[p for p in A.primitives if p.shown and p.material_name==k]; X=[x for x in m.meshes if re.fullmatch(re.escape(sl.slug(k))+r"(_painted\d?|_color\d)?",x.material)]
        want=[]; spot=[]
        for p in P:
            t=p.indices.reshape(-1,3); im=np.asarray(tex(p).convert("RGB")) if p.texture_rgba else np.full((4,4,3),255,np.uint8); uv=p.uvs[t].mean(1); c=p.vcolors[t][...,:3].mean(1)/255 if p.vcolors is not None else np.array(p.base_color[:3]); want.append(at(im,uv)*c); spot.append(p.v_rest[t].mean(1))
        want,spot=np.concatenate(want),np.concatenate(spot); have=[]; there=[]
        for x in X:
            t=np.asarray(x.tri).reshape(-1,3); im=np.asarray(source1.picture((mats/f"{x.material}.vtf").read_bytes()).convert("RGB")); have.append(at(im,np.asarray(x.uv)[t].mean(1))); there.append(np.asarray(x.v)[t].mean(1)/sl.SCALE)
        if not have: bad.append((k,"missing")); continue
        have,there=np.concatenate(have),np.concatenate(there); pick=np.arange(0,len(there),max(1,len(there)//400)); off=[]
        for i in pick:
            near=np.nonzero(((spot-there[i])**2).sum(1)<1e-3)[0]
            if len(near): off.append(np.abs(want[near]-have[i]).mean(1).min())
        seen+=len(off); print("  ",k,len(off),"spots, off by",round(float(np.mean(off)),1),"mostly under",round(float(np.percentile(off,95)),1))
        if len(off)<min(20,len(pick)//3) or np.mean(off)>9 or np.percentile(off,95)>30: bad.append((k,len(off)))
    ok("painted and tinted parts have the game's colours",seen and not bad,(seen,bad))
elif part=="theirs":  # what SFM itself wrote, when it is there
    from tools import setup_check
    D=setup_check.find("sfm"); files=[x for x in Path(D,"game").rglob("*.dmx") if x.stat().st_size<30e6] if D else []; bad=[]
    if not files: print("SKIP SFM is not on this PC")
    for x in files:
        try: dmx_anim.read(x)
        except Exception as e: bad.append((x.name,repr(e)[:80]))
    ok("every file that comes with SFM can be read",not bad,(len(files),bad[:3]))
elif part=="still":
    h=g.hero(name); L=Look(g,h); got=sl.make(tool[0],h["name"],L.asset,[],T,tex,None); f=T/"models"/"deadlock_studio"/f"{sl.slug(name)}.mdl"; d=f.read_bytes(); m=source1.model(source1.Content([T]),f.relative_to(T).as_posix()); B=ex.parse_mdl_bones(d); _f,n,fr=ex.decode_mdl_anim(d,B,"@rest"); wp,_q=of._world(np.array([b["parent"] for b in B]),np.array([[b[0] for b in x] for x in fr],float),np.array([[b[1] for b in x] for x in fr],float)); R=L.asset.skeleton.rig; at=lambda a,b:float(np.linalg.norm(wp[0,[x["name"] for x in B].index(a)]/sl.SCALE-R.rest_wp[R.names.index(b)])); ok("without any animation it still stands",n==1 and len(m.meshes)>3 and at("bip_head","head")<.1 and at("bip_hand_L","hand_L")<.1,(n,at("bip_head","head")))
elif part=="back":
    n="weapon_run_n"; h=g.hero(name); L=Look(g,h); c=clip(h,n); sl.make(tool[0],h["name"],L.asset,[(n,lambda:L.motion(c,None))],T,tex,L.motion(clip(h,"weapon_stand_idle"),None)); B,par,P,Q=moves(T/"models"/"deadlock_studio"/f"{sl.slug(name)}.mdl")[n]
    def off(f):
        e,got=fw.recognised(L,{"type":"animation","path":c,"file":str(f)}); _f,_n,lp,lq=of.motion(g,e); fps,cb,op,oq=modkit.clip_motion(g,c); op,oq=bl.at_rate(op,oq,fps); R=ac.rig_for(cb); a,b=R.fk(lp,lq),R.fk(op,oq); k=min(len(lp),len(op)); return got,np.linalg.norm(a[0][:k]-b[0][:k],axis=2),R.names,len(lp),len(op)
    f=T/"run.dmx"; f.write_text(dmx(B,par,P,Q),encoding="utf-8"); got,d,names,x,y=off(f); ok("an animation from SFM: every bone is where it was",got.own and d.max()<.15 and abs(x-y)<=1,(round(float(d.max()),3),x,y,names[int(d.max(0).argmax())])); ok("nothing to ask, and nothing is missing",got.doubt is None and not got.missing,(got.doubt,got.missing)); print("  ",got.said(fw.bone_words))
    conv=tool[0].with_name("dmxconvert.exe")
    if conv.exists():
        old=re.sub(r'"(start|duration|offset)" "time" "([\d.]+)"',lambda m:f'"{m[1]}Time" "int" "{round(float(m[2])*10000)}"',f.read_text()); old=re.sub(r'"times" "time_array"\n\[(.*?)\]',lambda m:'"times" "int_array"\n['+re.sub(r'"([\d.]+)"',lambda x:f'"{round(float(x[1])*10000)}"',m[1])+']',old,flags=re.S); f=T/"old.dmx"; f.write_text(old,encoding="utf-8")
        for enc in ("binary","keyvalues2_flat"):
            o=T/f"{enc}.dmx"; subprocess.run([str(conv),"-i",str(f),"-o",str(o),"-oe",enc,"-of","model"],capture_output=True,cwd=T); head=o.read_bytes()[:60]; _g,d2,*_=off(o); ok(f"the same as {head[:45].decode('latin1').strip()}",d2.max()<.15,round(float(d2.max()),3))
    f.write_text(dmx(B,par,P,Q,shift=3.5),encoding="utf-8"); _g,d2,*_=off(f); ok("cut out of a longer shot",d2.max()<.15,round(float(d2.max()),3)); P2=P.copy(); P2[:,par<0]+=[900,-400,320]; f.write_text(dmx(B,par,P2,Q),encoding="utf-8"); _g,d2,*_=off(f); ok("a hero that stood far away on the set comes back",d2.max()<.2,round(float(d2.max()),2)) 
    Q2=Q.copy(); i=B.index("bip_upperArm_L"); Q2[:,i]=ac.qmul(Q[:,i],ac.qaxis([0,0,1.],35)); f.write_text(dmx(B,par,P,Q2),encoding="utf-8"); _g,d2,names,*_=off(f); at=lambda x:float(d2[:,names.index(x)].max()); ok("what was changed there is changed here",at("hand_L")>5 and at("hand_R")<.15 and at("head")<.15,(at("hand_L"),at("hand_R")))
    # as SFM really exports a shot: Y up, five seconds before and after it, and marks where it really is
    root=par<0; Py,Qy=P.copy(),Q.copy(); Py[:,root]=Py[:,root][...,[1,2,0]]; Qy[:,root]=ac.qmul(np.array([-.5,-.5,-.5,.5]),Qy[:,root]); pad=lambda a:np.concatenate([np.repeat(a[:1],150,0),a,np.repeat(a[-1:],150,0)])
    t=dmx(B,par,pad(Py),pad(Qy)); t=t.replace('"name" "string" "hero"\n','"name" "string" "hero"\n"upAxis" "string" "Y"\n'); seen=f'"DmeChannel"\n{{\n"id" "elementid" "11111111-1111-1111-1111-111111111111"\n"name" "string" "ShotBoundsChannel"\n"toAttribute" "string" ""\n"log" "DmeBoolLog"\n{{\n"id" "elementid" "11111111-1111-1111-1111-111111111112"\n"name" "string" "log"\n"layers" "element_array"\n[\n"DmeBoolLogLayer"\n{{\n"id" "elementid" "11111111-1111-1111-1111-111111111113"\n"name" "string" "layer"\n"times" "time_array"\n[\n"4.9999",\n"5",\n"{5+(len(P)-1)/30:.4f}"\n]\n"values" "bool_array"\n[\n"0",\n"1",\n"0"\n]\n}}\n]\n}}\n}},\n'; t=t.replace('"channels" "element_array"\n[\n','"channels" "element_array"\n[\n'+seen); g2=T/"shot.dmx"; g2.write_text(t,encoding="utf-8")
    got,d2,_n,x,y=off(g2); ok("a whole shot from SFM, with Y up",got.own and got.doubt is None and d2.max()<.15 and abs(x-y)<=1,(got.doubt,round(float(d2.max()),3),x,y))
    f.write_text(dmx(B,par,np.tile(P,(4,1,1)),np.tile(Q,(4,1,1))),encoding="utf-8"); e,_g=fw.recognised(L,{"type":"animation","path":c,"file":str(f)}); _f,_n,lp,lq=of.motion(g,e); fps,cb,op,oq=modkit.clip_motion(g,c); op,oq=bl.at_rate(op,oq,fps); R=ac.rig_for(cb); j={n.lower():i for i,n in enumerate(R.names)}
    x,y=R.fk(lp,lq)[0],R.fk(op,oq)[0]; far=lambda w,s:np.linalg.norm(w[:,j[f"leg_{s}_iktarget"]]-w[:,j[f"ankle_{s}"]],axis=1); ok("four rounds of it: the foot targets stay at the feet",len(lp)==4*len(P) and all(far(x,s).max()<far(y,s).max()+.2 for s in "lr"),[(round(float(far(x,s).max()),2),round(float(far(y,s).max()),2)) for s in "lr"])
    f.write_text(f.read_text()[:9000]); 
    for bad in (f,):
        try: off(bad); ok("a broken file says so",False)
        except modkit.ModError as x: ok("a broken file says so","could not be read" in str(x),str(x))
elif part=="folder":
    S=fake(T/"SFM"); was=every(S); sl.mount(S); once=(S/"game/usermod/gameinfo.txt").read_bytes(); sl.mount(S); ok("the folder is in SFM's list, once",once==(S/"game/usermod/gameinfo.txt").read_bytes() and once.count(b"deadlock_studio")==1 and b"\n\t\t\tGame\t\t\t\tdeadlock_studio\r\n\t\t}" in once,once.decode()); root=S/"game"/"deadlock_studio"
    for a in ("models/deadlock_studio/a.mdl","materials/models/deadlock_studio/a/x.vtf"): (root/a).parent.mkdir(parents=True,exist_ok=True); (root/a).write_bytes(b"1")
    sl.remember(S,"A",["models/deadlock_studio/a.mdl","materials/models/deadlock_studio/a/x.vtf"]); ok("taken out: everything is as before",sl.remove(S)==["A"] and every(S)==was,set(every(S))^set(was)); sl.mount(S); (root/"models").mkdir(parents=True); (root/"models/theirs.mdl").write_bytes(b"2"); (root/"models/a.mdl").write_bytes(b"1"); sl.remember(S,"A",["models/a.mdl","../usermod/gameinfo.txt"]); sl.remove(S); now=every(S); ok("somebody's own file stays, and so does the list",now["game/deadlock_studio/models/theirs.mdl"]==b"2" and "game/usermod/gameinfo.txt" in now and "game/deadlock_studio/models/a.mdl" not in now,list(now))
    (S/"game/usermod/gameinfo.txt").write_bytes(b"nothing"); 
    try: sl.mount(S); ok("a list it can't read is left alone",False)
    except modkit.ModError: ok("a list it can't read is left alone",(S/"game/usermod/gameinfo.txt").read_bytes()==b"nothing")
else:
    fw.FormatWindow.open=lambda self:(self.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True),QDialog.open(self)); win=lambda:next((x for x in app.topLevelWidgets() if isinstance(x,fw.FormatWindow) and x.isVisible()),None); H=w.hero; w.show_page("animations"); an=w.pages["animations"]; pump(until=lambda:an.clips); idle(w); c=an._by_name()["weapon_run_n"]
    fw.FormatWindow.sfm=staticmethod(lambda:None)  # whatever this PC has
    fw.open_hero(w,[c]); pump(until=win); s=win(); s.r_kind["sfm"].click(); ok("without SFM it says that a folder comes out",s.sfm() is None and "not on this PC" in s.lbl_sfm.text() and s.b_go.text()=="Save",s.lbl_sfm.text()); shot(s,"none"); S=fake(T/"SFM"); was=every(S); fw.FormatWindow.sfm=staticmethod(lambda:S); s._count(); ok("with SFM it goes right in",s.b_go.text()=="Put into SFM" and s.b_out.isHidden()); shot(s,"sfm"); t=time.time(); s.make(); ok("it is made",pump(until=lambda:win() is None,limit=80),round(time.time()-t,1)); idle(w); f=S/"game/deadlock_studio/models/deadlock_studio"/f"{sl.slug(H['name'])}.mdl"; ok("and says where to find it",f.exists() and sl.slug(H["name"]) in w._said,w._said)
    ok("bumps come along",any(p.name.endswith("_normal.vtf") for p in S.rglob("*.vtf")),[p.name for p in S.rglob("*.vtf")]); B,par,P,Q=moves(f)["weapon_run_n"]; i=B.index("bip_upperArm_L"); Q[:,i]=ac.qmul(Q[:,i],ac.qaxis([0,0,1.],35)); d=T/"weapon_run_n.dmx"; d.write_text(dmx(B,par,P,Q),encoding="utf-8"); w.take_file(str(d)); idle(w); ok("an animation dropped from SFM is in the mod",w.studio.has("animation",c) and w.studio.edit("animation",c).get("exact"),w._said); e=w.studio.edit("animation",c); files=modkit.build_edit(g,{**e,"on":True},lambda x:None); ok("and it can be built",any(x.endswith("vnmclip_c") for x in files),list(files))
    fw.open_hero(w,[c]); pump(until=win); s=win(); ok("SFM is still chosen, and it can be taken out",s.kind()=="sfm" and not s.b_out.isHidden()); s.b_out.click(); ok("then SFM is as before",every(S)==was and "no longer" in w._said,set(every(S))^set(was)); s.make(); pump(until=lambda:"Compil" in s.lbl.text() or "ompiler" in s.lbl.text(),limit=60); print("  ",s.lbl.text()); s.b_no.click(); pump(until=lambda:not s.working,limit=20); ok("stopped: nothing stays in SFM",every(S)==was,set(every(S))^set(was)); s.reject(); ok("no errors",not errors,errors)
print(f"{n_ok[0]} passed, {n_ok[1]} failed"); sys.stdout.flush(); os._exit(0)
