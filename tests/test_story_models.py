"""Own bodies, accessories and skins, as the long stories used them: colours and pictures on the user's own body, hats that sit on it, corrected files in
every version, skins on top of merged mods. Parts: page, body, build, hero"""
from base import *
import copy, io, json, struct
import numpy as np
from PIL import Image
import accessories as acc, model_swap, part_edit
import things
from app import mod_window_base as mwb
from tools import asset_catalog as ac
PART=sys.argv[1] if len(sys.argv)>1 else "page"

def rigged(path, legs=1.0, head=1.0, grey=False, extra=False, unit=1.0):
    """A plain figure of boxes with a skeleton; Y up, looks along +Z. `legs`: how long, `head`: how large; `grey`: its material has no picture"""
    hip=.95*legs; at={"Hips":(0,hip,0),"Spine":(0,hip+.15,0),"Neck":(0,hip+.55,0),"Head":(0,hip+.62,0)}; up={"Spine":"Hips","Neck":"Spine","Head":"Neck"}
    for s,k in (("L",1),("R",-1)):
        at|={f"Shoulder.{s}":(.05*k,hip+.48,0),f"UpperArm.{s}":(.2*k,hip+.48,0),f"LowerArm.{s}":(.47*k,hip+.48,0),f"Hand.{s}":(.72*k,hip+.48,0),f"UpperLeg.{s}":(.1*k,hip-.05,0),f"LowerLeg.{s}":(.1*k,.5*legs,0),f"Foot.{s}":(.1*k,.08,0)}
        up|={f"Shoulder.{s}":"Spine",f"UpperArm.{s}":f"Shoulder.{s}",f"LowerArm.{s}":f"UpperArm.{s}",f"Hand.{s}":f"LowerArm.{s}",f"UpperLeg.{s}":"Hips",f"LowerLeg.{s}":f"UpperLeg.{s}",f"Foot.{s}":f"LowerLeg.{s}"}
    names=list(at); H=.13*head
    shapes=[("suit","Spine",(0,hip+.27,0),(.18,.28,.12)),("skin","Head",(0,hip+.66+H,0),(H,H,H))]
    if extra: shapes.append(("skin","Spine",(0,hip+.3,-.2),(.1,.1,.03)))
    for s,k in (("L",1),("R",-1)):
        shapes+=[("suit",f"UpperArm.{s}",(.33*k,hip+.48,0),(.135,.05,.05)),("suit",f"LowerArm.{s}",(.6*k,hip+.48,0),(.12,.045,.045)),("skin",f"Hand.{s}",(.79*k,hip+.48,0),(.07,.04,.05)),
                 ("suit",f"UpperLeg.{s}",(.1*k,.7*legs,0),(.07,.2*legs,.08)),("suit",f"LowerLeg.{s}",(.1*k,.29*legs,0),(.06,.21*legs,.07)),("suit",f"Foot.{s}",(.1*k,.05,.05),(.05,.05,.12))]
    def png(a): f=io.BytesIO(); Image.fromarray(a.astype(np.uint8)).save(f,"PNG"); return f.getvalue()
    data=bytearray(); views=[]; accs=[]
    def put(a,kind,comp,box=False):
        data.extend(b"\0"*(-len(data)%4)); views.append({"buffer":0,"byteOffset":len(data),"byteLength":a.nbytes}); data.extend(a.tobytes())
        accs.append({"bufferView":len(views)-1,"componentType":comp,"count":len(a) if kind!="SCALAR" else a.size,"type":kind,**({"min":a.min(0).tolist(),"max":a.max(0).tolist()} if box else {})}); return len(accs)-1
    prims=[]
    for m,look in enumerate(("suit","skin")):
        v,n,uv,t,j=[],[],[],[],[]; mine=[s for s in shapes if s[0]==look]
        for i,(_l,bone,mid,half) in enumerate(mine):
            for a in range(3):
                for s in (-1,1):
                    g=np.stack(np.meshgrid(np.linspace(-1,1,6),np.linspace(-1,1,6),indexing="ij"),-1).reshape(-1,2); c=np.zeros((36,3)); c[:,a]=s; c[:,(a+1)%3]=g[:,0]; c[:,(a+2)%3]=g[:,1]; k=sum(map(len,v)); f=2*a+(s>0)
                    v.append(c*half+mid); q=np.zeros((36,3)); q[:,a]=s; n.append(q); uv.append(((g+1)/2*.9+.05+[f%3,f//3])/[3,2]/[len(mine),1]+[i/len(mine),0]); j.append(np.full(36,names.index(bone)))
                    for x in range(5):
                        for y in range(5): p=k+6*x+y; t+=[(p,p+6,p+7),(p,p+7,p+1)] if s>0 else [(p,p+7,p+6),(p,p+1,p+7)]
        v=np.concatenate(v).astype(np.float32)*unit; J=np.zeros((len(v),4),np.uint16); J[:,0]=np.concatenate(j); W=np.zeros((len(v),4),np.float32); W[:,0]=1
        prims.append({"name":look,"primitives":[{"attributes":{"POSITION":put(v,"VEC3",5126,True),"NORMAL":put(np.concatenate(n).astype(np.float32),"VEC3",5126),"TEXCOORD_0":put(np.concatenate(uv).astype(np.float32),"VEC2",5126),"JOINTS_0":put(J,"VEC4",5123),"WEIGHTS_0":put(W,"VEC4",5126)},"indices":put(np.array(t,np.uint16).reshape(-1),"SCALAR",5123),"material":m}]})
    inv=np.tile(np.eye(4,dtype=np.float32),(len(names),1,1)); inv[:,3,:3]=-np.array([at[x] for x in names])*unit; ib=put(inv.reshape(-1,16),"MAT4",5126)
    blob=png(np.tile(np.array([60,140,60],np.uint8),(256,256,1))); data.extend(b"\0"*(-len(data)%4)); views.append({"buffer":0,"byteOffset":len(data),"byteLength":len(blob)}); data.extend(blob); data.extend(b"\0"*(-len(data)%4))
    nodes=[{"name":x,"translation":[float(c)*unit for c in np.subtract(at[x],at[up[x]] if x in up else (0,0,0))],"children":[names.index(y) for y in names if up.get(y)==x]} for x in names]
    for x in nodes: x["children"] or x.pop("children")
    nodes+=[{"name":p["name"],"mesh":i,"skin":0} for i,p in enumerate(prims)]
    suit={"baseColorFactor":[.05,.3,.05,1]} if grey else {"baseColorTexture":{"index":0}}
    js={"asset":{"version":"2.0"},"scene":0,"scenes":[{"nodes":[0,len(names),len(names)+1]}],"nodes":nodes,"meshes":prims,"skins":[{"joints":list(range(len(names))),"inverseBindMatrices":ib}],
        "materials":[{"name":"suit","pbrMetallicRoughness":{**suit,"metallicFactor":0,"roughnessFactor":.8}},{"name":"skin","pbrMetallicRoughness":{"baseColorFactor":[.8,.5,.35,1],"metallicFactor":0,"roughnessFactor":.8}}],
        "textures":[{"source":0}],"images":[{"bufferView":len(views)-1,"mimeType":"image/png"}],"bufferViews":views,"accessors":accs,"buffers":[{"byteLength":len(data)}]}
    b=json.dumps(js).encode(); b+=b" "*(-len(b)%4)
    Path(path).parent.mkdir(parents=True,exist_ok=True); Path(path).write_bytes(struct.pack("<4sII",b"glTF",2,28+len(b)+len(data))+struct.pack("<I4s",len(b),b"JSON")+b+struct.pack("<I4s",len(data),b"BIN\0")+bytes(data)); return str(path)

w=make((1400,900)); idle(w); pv,st,mo,sk=w.preview,w.studio,w.pages["models"],w.pages["skins"]; panel=mo.panel; vp=pv.vp
def go(h): w.heroes.select(w.game.hero(h)["id"]); pump(until=lambda:pv.look and pv.look.hero["name"]==h); idle(w)
go("Haze"); model=pv.look.hero["model"]; ed=lambda:modkit.find_edit(st.project,"model",model) or {}
logo=T/"logo.png"; Image.new("RGBA",(200,200),(230,20,20,255)).save(logo)
def spot(key,want):
    """Where on the screen the middle of a piece of the own body is that faces the camera"""
    best=None
    for x in range(20,vp.width()-20,12):
        for y in range(20,vp.height()-20,12):
            h=vp.look_at(x,y)
            if h and h["key"].startswith(key) and want(h): d=np.linalg.norm(h["normal"]-[1,0,0]); best=(d,h) if best is None or d<best[0]-.01 else best
    return best and best[1]
def color_at(h):
    """What the texture of the preview shows at a hit"""
    p=vp.shown.primitives[h["prim"]]; tri=p.indices.reshape(-1,3); f=h["face"] if p.faces is None else int(np.nonzero(p.faces==h["face"])[0][0]); uv=p.uvs[tri[f]].mean(0)%1; W,H,raw=p.texture_rgba
    im=np.frombuffer(raw,np.uint8).reshape(H,W,4) if isinstance(raw,(bytes,bytearray)) else np.asarray(raw).reshape(H,W,4); return im[int(uv[1]*H)%H,int(uv[0]*W)%W,:3].astype(int)

if PART=="body":
    a=rigged(T/"v1"/"figur.glb"); w.show_page("models"); mo.import_model(a); idle(w); ok("a rigged body",mo.lbl_fit.text().startswith("Its skeleton was recognised") and not errors,errors); shot(w,"body_new")
    ok("no tick for cloth that does nothing",mo.chk_cloth.isHidden() and "hero's length" in mo.lbl_fit.text())
    pv._turn(0); pump(.2); h=spot("own:suit",lambda h:h["normal"][0]>.9 and h["point"][2]>45); ok("the own body can be picked",bool(h),h and h["key"])
    vp.hit.emit(h,False); idle(w); ok("its piece is open",panel._own() and panel.sel and not panel.box.isHidden(),panel.part)
    ok("only what works on it is offered",all(x.isHidden() for x in (panel.b_keep,)) and not any(x.isHidden() for x in (panel.b_swap,panel.b_add,panel.b_hide,panel.sec_place,panel.b_picture)) and not panel.sec_color.isHidden())
    was=color_at(h); panel._change(color={"hue":120}); idle(w); h=vp.look_at(*vp.project_point(h["world"])[:2]); now=color_at(h); ok("recoloured in the preview",now[2]>now[1]+40 and was[1]>was[2]+40,(was,now)); shot(w,"body_blue")
    panel.wait_with(str(logo)); vp.hit.emit(h,False); idle(w); ok("the picture that waited is on",len((ed()["parts"][0]).get("prints") or [])==1 and not panel.waiting,ed().get("parts"))
    red=lambda: (lambda c:c[0]>150 and c[1]<90)(color_at(vp.look_at(*vp.project_point(h["world"])[:2]))); ok("and shows there",red()); shot(w,"body_logo")
    q=ed()["parts"][0]["prints"][0]["at"]; mo._set(scale=1.3,offset=[0,0,2]); idle(w); ok("size and position leave it where it is",ed()["parts"][0]["prints"][0]["at"]==q)
    pr=next(p for p,o in zip(pv.edited.primitives,pv.owners) if o.startswith("part:")); ok("and it is on screen",pr.texture_rgba is not None)
    # a corrected version
    b=rigged(T/"v2"/"figur.glb",legs=1.25,extra=True); k=pv.look.pieces_of(ed()); mo.import_model(b); idle(w); e=ed(); ok("a corrected file keeps them",e["file"] and len(e["parts"])==1 and len(e["parts"][0]["prints"])==1 and pv.edited.plan.dresses,w._said)
    def wide(e): v=np.concatenate([d["v"] for d in model_swap.fit(pv.look.source(e["file"]),pv.look.asset,{**e,"scale":1},e["replace"])[1] if d["mesh"]=="suit"]); v=v[(v[:,2]>45)&(v[:,2]<56)]; return float(np.ptp(v[:,0]))
    x=wide(ed()); st.undo(); idle(w); y=wide(ed()); ok("longer legs don't make it thinner",abs(x/y-1)<.03,(x,y)); st.redo(); idle(w); ok("the message says it","hero's length" in mo.lbl_fit.text())
    c=rigged(T/"v3"/"figur.glb",legs=1.25,extra=True,unit=100); mo.import_model(c); idle(w); ok("also when it comes in centimetres",abs(wide(ed())/x-1)<.05,(wide(ed()),x)); mo._set(scale=None,offset=None); idle(w)
    # a piece that has no room on its texture
    mo.import_model(rigged(T/"v4"/"figur.glb",grey=True)); idle(w); pv._turn(0); h=spot("own:suit",lambda h:h["normal"][0]>.9 and 45<h["point"][2]<60); vp.hit.emit(h,False); idle(w)
    panel._reset() if panel.kept else None; idle(w); panel.add_picture(str(logo),h); idle(w); ok("a picture on a material without one",red() if (h:=h) else False,errors); shot(w,"body_plain")
    # accessories sit on the own head
    big=rigged(T/"v5"/"figur.glb",head=2.0); mo.import_model(big); idle(w); t=things.thing("Kappe","hat"); g=things.thing("Brille","eyes"); how=lambda t:(lambda:{"file":modkit.keep_import(t.file,t.name),"spot":t.spot,"from":[float(x) for x in t.at]} if hasattr(t,"at") else None)
    w.open_accessories(); w.accessories.wear(t.key); idle(w); w.accessories.wear(g.key); idle(w); shot(w,"body_worn")
    head=np.concatenate([d["v"] for d in model_swap.fit(pv.look.source(ed()["file"]),pv.look.asset,ed(),ed()["replace"])[1] if d["mesh"]=="skin"]); top,tall=head[:,2].max(),np.ptp(head[head[:,2]>70][:,2]) if (head[:,2]>70).any() else 1
    on={p["name"]:np.concatenate([q.v_rest for q in pv.edited.primitives if q.key==f"model:{p['id']}"]) for p in ed()["parts"] if p.get("model")}; print("   head top",top,{k:(v.min(0),v.max(0)) for k,v in on.items()})
    ok("the hat sits on top of the own head",-2<on["Kappe"][:,2].min()-top<8,(on["Kappe"][:,2].min(),top))
    m=next(p["model"] for p in ed()["parts"] if p.get("name")=="Kappe"); src=pv.look.source(m["file"],True).primitives; fig=acc.dressed_body(pv.look.asset,model_swap.fit(pv.look.source(ed()["file"]),pv.look.asset,ed(),ed()["replace"])[1],[*ed()["replace"],*(ed().get("hide") or [])]); at=lambda how,b:np.concatenate([d["v"] for d in acc.place(src,pv.look.asset,how,part_edit.turned,b)]); older={**{k:v for k,v in m.items() if k!="body"},"move":[1.0,0,0]}
    ok("one that was moved by hand in an older project stays there",np.allclose(at(older,fig),at(older,None)) and not np.allclose(at({**older,"body":True},fig),at(older,None)))
    ok("no picture onto an accessory",panel._worn()); errors.clear(); panel._guard(panel.add_picture,str(logo)); ok("and it says why",errors and "own parts" in str(errors[-1]),errors)
    h=spot("own:suit",lambda h:h["normal"][0]>.9); errors.clear(); panel.wait_with(str(T/"Kappe.glb")); vp.hit.emit(h,False); idle(w); ok("a model for a piece of the own body: asks what to do with it",not errors and asked and "swap" in [x[0] for x in asked[-1][2]] and not panel.waiting,(errors,asked[-1:])); errors.clear()
    gun=spot("haze_gun",lambda h:True); n=dict(panel.sel); vp.hit.emit(gun,True); idle(w); ok("own and game's parts are not mixed",panel.sel.keys()==n.keys() and "without Ctrl" in w._said,w._said)
    mo._remove(); idle(w); ok("gone with the model",not any(part_edit.is_own(p) for p in ed().get("parts") or []) and len(ed()["parts"])==2)
def built(e):
    """The hero as the built mod shows it"""
    from app.universal_glb import load_glb_asset
    out=modkit.build_edit(w.game,modkit.with_skin({**st.project,"edits":st.edits},e),lambda s:None); pk=T/"built.vpk"; pk.unlink(missing_ok=True); modkit.build_mod.build_vpk_v2(out,pk); d=T/"built"; shutil.rmtree(d,ignore_errors=True); d.mkdir()
    log=w.game._cli("-i",str(pk),"-f",model,"-o",str(d/"m.glb"),"-d","--gltf_export_format","glb","--gltf_export_materials","--game",str(w.game.dir)); f=next(iter(d.rglob("*.glb")),None); assert f,log[-600:]
    return load_glb_asset("built",f,use_cache=False),out
def near(a,point,normal):
    """(distance, colour) of the triangle that is closest to a point and looks the same way"""
    best=(9e9,None)
    for q in a.primitives:
        t=q.indices.reshape(-1,3); c=q.v_rest[t].mean(1); n=q.n_rest[t].mean(1); d=np.linalg.norm(c-point,axis=1)+4*(1-n@normal); i=int(d.argmin())
        if d[i]<best[0]:
            if not q.texture_rgba: best=(d[i],np.array(q.base_color[:3])**(1/2.2)*255); continue
            uv=q.uvs[t[i]].mean(0)%1; W,H,raw=q.texture_rgba; im=np.frombuffer(raw,np.uint8).reshape(H,W,4) if isinstance(raw,(bytes,bytearray)) else np.asarray(raw).reshape(H,W,4); best=(d[i],im[int(uv[1]*H)%H,int(uv[0]*W)%W,:3].astype(int))
    return best
if PART=="build":
    w.show_page("models"); t=things.thing("Kappe","hat")
    for name,grey in (("figur",False),("plain",True)):
        if grey: st.edits.clear(); st.touch("",""); idle(w)
        mo.import_model(rigged(T/name/"figur.glb",head=1.5,grey=grey)); idle(w); pv._turn(0); h=spot("own:suit",lambda h:h["normal"][0]>.9 and 48<h["point"][2]<56); vp.hit.emit(h,False); idle(w); panel._change(color={"hue":120}); idle(w); panel.add_picture(str(logo),h); idle(w)
        w.open_accessories(); w.accessories.wear(t.key); idle(w); mo._set(scale=1.1); idle(w); shot(w,"build_"+name)
        a,out=built(ed()); print("   files",len(out)); same=[]; prims=[q for q,o in zip(pv.edited.primitives,pv.owners) if o.startswith("part:")]
        for q in prims:
            tri=q.indices.reshape(-1,3); W,H,raw=q.texture_rgba; im=np.frombuffer(raw,np.uint8).reshape(H,W,4) if isinstance(raw,(bytes,bytearray)) else np.asarray(raw).reshape(H,W,4)
            for i in range(0,len(tri),7):
                p=q.v_rest[tri[i]].mean(0); m=q.n_rest[tri[i]].mean(0); uv=q.uvs[tri[i]].mean(0)%1; mine=im[int(uv[1]*H)%H,int(uv[0]*W)%W,:3].astype(int); d,c=near(a,p,m); same.append((d,int(np.abs(mine-c).max()),bool(mine[0]>150 and mine[1]<90)))
        same=np.array(same); ok(f"{name}: the built mod is where the preview is",len(same)>20 and same[:,0].max()<.2,same[:,0].max()); ok(f"{name}: with the same colours",(same[:,1]<45).mean()>.97 and same[:,2].sum()>=1,((same[:,1]<45).mean(),same[:,2].sum()))
        hat_=np.concatenate([q.v_rest for q in pv.edited.primitives if q.key.startswith("model:")]); top=max(q.v_rest[:,2].max() for q in a.primitives); ok(f"{name}: the hat is there as well",abs(top-hat_[:,2].max())<.2,(top,hat_[:,2].max()))
if PART=="hero":  # the hero himself, exported and imported again, keeps the game's skin
    from app.mod_page_base import embed_glb
    f=T/"haze edited.glb"; embed_glb(Path(ac.extract_asset_glb(model,deadlock_dir=w.game.dir,log_cb=lambda s:None)),f); w.show_page("models"); mo.import_model(str(f)); idle(w); pv._turn(0); body=next(p for p in pv.look.materials if p.endswith("hazev2.vmat_c")); print("   ",pv.owners)
    h=spot("own:",lambda h:pv.look.skin_of(pv.edited.pieces.regions[h["key"]])==body and h["normal"][0]>.7); ok("its pieces can be picked",bool(h)); vp.hit.emit(h,False); idle(w); was=color_at(h); panel._change(color={"hue":150}); idle(w); shot(w,"hero_part")
    ok("a piece with the game's skin has a new colour",any(o.startswith("part:") for o in pv.owners) and not errors,errors); a,out=built(ed()); q=next(q for q,o in zip(pv.edited.primitives,pv.owners) if o.startswith("part:")); tri=q.indices.reshape(-1,3); W,H,raw=q.texture_rgba; im=np.asarray(raw).reshape(H,W,4) if not isinstance(raw,bytes) else np.frombuffer(raw,np.uint8).reshape(H,W,4); diff=[]
    for i in range(0,len(tri),max(1,len(tri)//60)):
        uv=q.uvs[tri[i]].mean(0)%1; d,c=near(a,q.v_rest[tri[i]].mean(0),q.n_rest[tri[i]].mean(0)); diff.append(np.abs(im[int(uv[1]*H)%H,int(uv[0]*W)%W,:3].astype(int)-c).max())
    ok("and the built mod has it too",np.median(diff)<25,np.percentile(diff,[50,90]))
if PART=="page":
    # a corrected accessory reaches every hero and version, and one undo takes it back
    old=things.thing("Kappe","hat"); w.open_accessories(); w.accessories.wear(old.key); idle(w); go("Abrams"); w.accessories.wear(old.key); idle(w); st.add_version("Night"); idle(w)
    files=lambda v:sorted(p["model"]["file"] for e in (st.edits if v==st.project["version_id"] else next(x for x in st.versions if x["id"]==v)["edits"]) for p in e.get("parts") or [])
    ids=[v["id"] for v in st.versions]; first=[files(v) for v in ids]; from hat import hat; hat(str(T/"Kappe.glb")); answers[:]=["again"]; w.accessories.add_file(str(T/"Kappe.glb"),wear=True); idle(w); now=[files(v) for v in ids]
    ok("the new hat is in every version",len(first[0])==2 and first[0]==first[1] and now[0]==now[1] and not set(now[0])&set(first[0]),(first,now)); ok("and it says so","every version" in w._said,w._said)
    st.undo(); idle(w); ok("one undo takes it off both heroes",files(ids[1])==first[1],files(ids[1])); st.open_version(ids[0]); idle(w); st.undo(); idle(w); ok("also in the other version",files(ids[0])==first[0],files(ids[0]))
    # skins of parts that are not there any more
    st.start(modkit.new_project("x"),None); idle(w); go("Haze"); w.show_page("skins"); body=next(p for p in sk.list.paths() if p.endswith("hazev2.vmat_c")); gun=next(p for p in sk.list.paths() if p.endswith("haze_v2_gun.vmat_c")); text=lambda p:sk.list.item_of(p).text()
    ok("nothing to say at first","replaced" not in text(body) and sk.lbl_note.isHidden()); mo.import_model(rigged(T/"r"/"figur.glb")); idle(w); sk.select(body); idle(w); shot(w,"page_replaced")
    ok("the replaced skin says so","(replaced by your model)" in text(body) and "Body and clothes page" in sk.lbl_note.text() and not sk.lbl_note.isHidden(),text(body)); sk.select(gun); idle(w); ok("the gun does not","replaced" not in text(gun) and sk.lbl_note.isHidden(),text(gun))
    # a dropped picture
    sk.select(body); idle(w); asked.clear(); answers[:]=[""]; w.take_file(str(logo)); o=[x[0] for x in asked[-1][2]]; ok("a skin that can't be seen is not offered","skins" not in o and "part" in o,asked[-1][2])
    answers[:]=["part"]; w.take_file(str(logo)); pump(.1); ok("it waits for a click",w.page=="models" and panel.waiting==str(logo),w._said); pv._turn(0); h=spot("own:suit",lambda h:h["normal"][0]>.9); vp.hit.emit(h,False); idle(w); ok("and is on the own body",ed()["parts"][0].get("prints") and not panel.waiting)
    w.accessories.wear(next(t for t in acc.mine() if t.name=="Kappe").key); idle(w); asked.clear(); answers[:]=[""]; errors.clear(); w.take_file(str(logo)); idle(w); ok("with a hat open it asks where",asked and "part" in [x[0] for x in asked[-1][2]] and not errors,errors)
    # Blender files
    def blend(f,name):  # the blocks of a Blender 5 file, without what is in them
        f.write_bytes(b"BLENDER17-01v0502"+b"".join(c.ljust(4,b"\0")+struct.pack("<iQqq",0,1,len(d),1)+d for c,d in [(b"GLOB",b"x"*40),(b"ME",b"AC\0\0"*9)]+[(b"AR",b"y"*8)]*(name!="mesh")+[(b"AC",b"z"*16)]*(name=="moves")+[(b"ENDB",b"")])); return f
    for name,want in (("mesh",(False,True)),("rig",(False,True)),("moves",(True,True))): f=blend(T/f"{name}.blend",name); ok(f"what is in {name}.blend",mwb.motion_and_mesh(Path(f))==want and mwb.has_joints(Path(f))==(name!="mesh"),mwb.motion_and_mesh(Path(f)))
    asked.clear(); answers[:]=[""]; w.take_file(str(T/"rig.blend")); o=[x[0] for x in asked[-1][2]]; ok("a figure: whole body first, no animation",o[0]=="models" and "animations" not in o,o)
    (T/"figur.blend").write_bytes(b"\x28\xb5\x2f\xfd"+bytes(99)); w.show_page("skins"); asked.clear(); answers[:]=[""]; w.take_file(str(T/"figur.blend")); o=asked[-1][2]; ok("the name of the own body counts",o[0][0]=="models" and "if there is one" in dict(o)["animations"],o)
    # a skin on top of a merged mod
    st.start(modkit.new_project("y"),None); idle(w); go("Haze"); w.show_page("skins"); sk.select(body); idle(w); g=w.game; tex=modkit.colour_texture(g,body); cc=modkit.Compiler(g,lambda s:None); cc.reset(); im=Image.new("RGBA",(512,512),(200,30,30,255)); out=modkit.compile_picture(cc,tex[:-2],im,g.texture_info(tex)); cc.clear(); pk=T/"Red by Kim.vpk"; modkit.build_mod.build_vpk_v2(out,pk)
    st.put({"type":"vpk","file":modkit.keep_import(pk),"label":"Red by Kim"}); idle(w); mean=lambda:(lambda x:np.frombuffer(x,np.uint8) if isinstance(x,(bytes,bytearray)) else np.asarray(x))(next(p for p,o in zip(pv.edited.primitives,pv.owners) if o==body).texture_rgba[2]).reshape(-1,4)[:,:3].mean(0)
    ok("the merged skin is in the preview",np.abs(mean()-[200,30,30]).max()<12,mean()); ok("the page says whose picture it is","Red by Kim" in sk.lbl_note.text() and not sk.lbl_note.isHidden(),sk.lbl_note.text()); shot(w,"page_merged")
    st.put({"type":"material","path":body,"color":{"hue":120}}); idle(w); seen=mean(); ok("colours start from it",seen[1]>seen[0]+60,seen); e=modkit.find_edit(st.project,"material",body); out=modkit.build_edit(g,modkit.with_skin(st.project,e),lambda s:None); pk2=T/"o.vpk"; modkit.build_mod.build_vpk_v2(out,pk2); got=np.asarray(Image.open(modkit.colour_picture(modkit.with_mods(g,body,[str(pk),str(pk2)]),body)).convert("RGB")).reshape(-1,3).mean(0); ok("the built mod too",np.abs(got-seen).max()<14,(got,seen))
    st.edits.reverse(); st.touch("",""); idle(w); ok("the place in the list makes no difference, as in the build","Red by Kim" in sk.lbl_note.text() and np.abs(mean()-seen).max()<3,sk.lbl_note.text()); shot(w,"page_later")
    st.edits.clear(); st.touch("",""); idle(w); ok("without the mod it is the game's again",sk.lbl_note.isHidden() and np.abs(mean()-[200,30,30]).max()>40,mean())
    # two Deadlock folders never share a model
    ac.ASSETS_CACHE_DIR=T/"assets"; ran=[]; real=ac.subprocess.run
    def fake(cmd,**k): ran.append(cmd); return real(cmd,**k)
    ac.subprocess.run=fake; a=T/"game a"; b=T/"game b"
    for d,x in ((a,b"1"),(b,b"22")): d.mkdir(); (d/"pak01_dir.vpk").write_bytes(x)
    for d in (a,b): x=ac.ASSETS_CACHE_DIR/f"{ac._make_slug(model)}_{ac._which_game(d/'pak01_dir.vpk')}"; x.mkdir(parents=True); (x/"model.glb").write_bytes(d.name.encode())
    pick=lambda d:ac._extract_glb(model,deadlock_dir=d,log_cb=lambda s:None).read_bytes(); ok("each game folder has its own copy",pick(a)==b"game a" and pick(b)==b"game b" and not ran); was=ac._which_game(a/"pak01_dir.vpk"); (a/"pak01_dir.vpk").write_bytes(b"333"); os.utime(a/"pak01_dir.vpk",(1e9,1e9)); ok("another state of the game is another one, also an older one",ac._which_game(a/"pak01_dir.vpk")!=was)
errors[:]=[e for e in errors if "own parts" not in str(e)]
if PART=="moves":
    w.show_page("models"); mo.import_model(rigged(T/"m"/"figur.glb",head=1.5)); idle(w); mo._set(scale=1.1); idle(w); pv._turn(0)
    h=spot("own:suit",lambda h:h["normal"][0]>.9 and 48<h["point"][2]<56); vp.hit.emit(h,False); idle(w); own=lambda:[q for q in pv.edited.primitives if q.key.startswith("own:")]; tris=lambda:sum(len(q.indices)//3 for q in own()); pts=lambda:np.concatenate([q.v_rest[q.indices] for q in own()])
    n0=tris(); p0=pts(); ok("hide, place and replace are offered",not panel.b_hide.isHidden() and not panel.sec_place.isHidden() and not panel.b_swap.isHidden())
    moved=lambda:sum(1 for x in np.unique(np.round(pts(),2),axis=0) if tuple(x) not in was); was=set(map(tuple,np.unique(np.round(p0,2),axis=0))); sel=part_edit.model_parts.unpack(panel.part["sel"]); k0=sum(int(m.sum()) for m in sel.values())
    d,a=0,0
    panel._change(move=[0.0,0.0,20.0],size=[1.5,1.5,1.5]); idle(w); p1=pts(); ok("the piece moved, nothing is lost",tris()==n0 and moved()>50,(moved(),k0)); shot(w,"own_moved")
    def far(e,v):
        """How far the built mod is from these points of the preview, at most"""
        a,out=built(e); mine=np.concatenate([q.v_rest[q.indices] for q in a.primitives]); return float(max(np.linalg.norm(mine-x,axis=1).min() for x in v)),mine
    went=np.array([x for x in map(tuple,np.unique(np.round(pts(),2),axis=0)) if x not in was]); stayed=np.array(sorted(was&set(map(tuple,np.unique(np.round(pts(),2),axis=0)))))[::7]
    d,mine=far(ed(),went); ok("the moved piece is built as shown, also with the whole body resized",d<.15,round(d,3)); on=[float(np.linalg.norm(mine-x,axis=1).min()) for x in stayed]
    panel._change(color={"hue":120}); idle(w); d,_m=far(ed(),went); ok("also with a colour",d<.15 and tris()==n0,round(d,3))
    e=copy.deepcopy(ed()); e.pop("parts"); d,mine=far(e,went[:1]); plain=[float(np.linalg.norm(mine-x,axis=1).min()) for x in stayed]; ok("the rest of the body is as without the change",np.abs(np.array(on)-plain).max()<.01,(max(on),max(plain)))
    panel._change(hide=True); idle(w); n1=tris(); ok("hidden",n1==n0-k0,(n0,n1,k0)); shot(w,"own_hidden"); a,out=built(ed()); mine=np.concatenate([q.v_rest[q.indices] for q in a.primitives]); left=set(map(tuple,np.round(pts(),1))); lost_=np.array([x for x in map(tuple,np.round(p1,1)) if x not in left][::9]); d=[np.linalg.norm(mine-x,axis=1).min() for x in lost_]; ok("hidden in the built mod",np.median(d)>.5,(len(d),float(np.median(d))))
    st.undo(); idle(w); ok("undo brings it back",tris()==n0,tris())
    panel._reset(); idle(w); vp.hit.emit(h,False); idle(w); panel.add_model(HAT,False); idle(w); hats=lambda:np.concatenate([q.v_rest[q.indices] for q in pv.edited.primitives if q.key.startswith("model:")]); v=hats(); c0=(p0[:,2].min()+p0[:,2].max())/2
    ok("a model takes the place of the piece",tris()==n0-k0 and not errors,(tris(),errors)); shot(w,"own_swapped"); a,out=built(ed()); mine=np.concatenate([q.v_rest[q.indices] for q in a.primitives]); d=max(float(np.linalg.norm(mine-x,axis=1).min()) for x in np.unique(np.round(v,2),axis=0)[::9]); ok("and is built as shown",d<.15,round(d,3))
    old=np.array([x for x in was if not (np.abs(pts()-x).sum(1)<.05).any()]); gap=float(np.linalg.norm((v.min(0)+v.max(0))/2-(old.min(0)+old.max(0))/2)); ok("at its spot on the resized body",gap<1.5,round(gap,2))
    mo._set(scale=1.3); idle(w); v2=hats(); ok("and grows with it",abs(np.ptp(v2,axis=0).max()/np.ptp(v,axis=0).max()-1.3/1.1)<.02,float(np.ptp(v2,axis=0).max()/np.ptp(v,axis=0).max())); mo._set(scale=1.1); idle(w)
    e=ed(); e=copy.deepcopy(e); e["parts"]=[{"id":"all","name":"All","sel":part_edit.model_parts.pack({k:np.ones(len(pv.edited.pieces.regions[k].tri),bool) for k in pv.edited.pieces.own}),"hide":True}]
    try: built(e); ok("everything hidden: builds",True)
    except modkit.ModError as x: ok("everything hidden: says why","Every piece" in str(x),str(x)[:120])
if PART=="drag":
    from PySide6.QtTest import QTest
    from PySide6.QtCore import Qt, QPoint
    def pull(x,y,dx,dy):
        vp.setFocus(); QTest.mouseMove(vp,QPoint(x,y)); QTest.mousePress(vp,Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier,QPoint(x,y)); pump(.05)
        for i in range(1,11): QTest.mouseMove(vp,QPoint(x+dx*i//10,y+dy*i//10)); pump(.03)
        QTest.mouseRelease(vp,Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier,QPoint(x+dx,y+dy)); idle(w)
    own=lambda:[q for q in pv.edited.primitives if q.key.startswith("own:")]; total=lambda:sum(q.v_rest[q.indices].astype(float).sum(0) for q in own())
    w.show_page("models")
    for name,file,how in (("rigged",rigged(T/"m"/"figur.glb",head=1.5),{"scale":1.3}),("loose",HAT,{"scale":1.4,"turn":90})):
        core.ask,old_ask=(lambda *_a,**_k:"fresh"),core.ask; mo.import_model(file); idle(w); core.ask=old_ask; mo._set(**how); idle(w); pv._turn(0); pump(.2); kind=pv.edited.pieces.kind; ok(f"{name}: is taken as that",kind==name,kind)
        key=next(q.key for q in own() if len(q.indices)); h=None
        for x in range(vp.width()//2-200,vp.width()//2+200,9):
            for y in range(60,vp.height()-60,9):
                q=vp.look_at(x,y)
                if q and q["key"].startswith("own:") and (h is None or abs(x-vp.width()/2)+abs(y-vp.height()/2)<h[0]): h=(abs(x-vp.width()/2)+abs(y-vp.height()/2),x,y,q)
        _d,x,y,q=h; vp.hit.emit(q,False); idle(w); k=sum(int(m.sum()) for m in panel.sel.values()); panel.tool.setCurrent("move",emit=True); q=vp.look_at(x,y); t=np.asarray(pv.turned({a:b for a,b in q.items() if a!="space"})); a0=total(); pull(x,y,40,-50); d=(total()-a0)/(3*k)
        at=vp.project_point(np.asarray(q["world"])+t@d); ok(f"{name}: the piece stays under the mouse",at is not None and abs(at[0]-x-40)<4 and abs(at[1]-y+50)<4 and not errors,(at and (round(at[0]-x,1),round(at[1]-y,1)),panel.part.get("move"),errors)); shot(w,f"own_drag_{name}")
        e=ed(); z,_o=built(e); mine=np.concatenate([p.v_rest[p.indices] for p in z.primitives]); v=np.concatenate([p.v_rest[p.indices] for p in own()]); far=max(float(np.linalg.norm(mine-c,axis=1).min()) for c in np.unique(np.round(v,2),axis=0)[::9]); ok(f"{name}: and is built as shown",far<.15,round(far,3))
        for tool in ("turn","size"):
            was=copy.deepcopy(panel.part); panel.tool.setCurrent(tool,emit=True); q=next((c for i in range(-60,61,6) for j in range(-60,61,6) if (c:=vp.look_at(x+40+i,y-50+j)) and panel._mine(c) and (px:=(x+40+i,y-50+j))),None); pull(*px,30,10); ok(f"{name}: {tool} by dragging",panel.part.get(tool)!=was.get(tool) and not errors,(panel.part.get(tool),errors))
        panel.tool.setCurrent("",emit=True); panel._reset(); idle(w)
ok("no errors",not errors,errors); print(f"{n_ok[0]} passed, {n_ok[1]} failed"); sys.stdout.flush(); os._exit(0)
