"""Heavy models are made lighter: what is counted, how the points go, the same result everywhere, what was picked, the limits, and the window. test_points.py read|thin|light|picked|build|window|versions|big|parts"""
import sys, time, threading
part=sys.argv[1] if len(sys.argv)>1 else "read"
if part in ("window","versions","big","parts"): from base import *
else:
    from where import *; from where import S as T
    n_ok=[0,0]
    def ok(name,c,extra=""): n_ok[0 if c else 1]+=1; print("PASS" if c else "FAIL",name,extra,flush=True)
import numpy as np, heavy, modkit, model_swap as ms, model_parts, part_edit
from tools import thinner
def end(): print(f"{n_ok[0]} passed, {n_ok[1]} failed"); sys.stdout.flush(); os._exit(0)
def corners(prims): return [np.concatenate([p.v_rest,p.n_rest,p.uvs,p.joint_weights],1)[p.indices] for p in prims]
def own_cache():
    """what is left of heavy models goes into the test's folder; the hero is read before this"""
    modkit.CACHE=T/"cache"

if part=="read":
    a,b=heavy.sphere(12),heavy.sphere(8,9.0,(0,0,70),"head","skin")
    alone=ms.load_source(Path(heavy.write(T/"alone.glb",[a,b])),"").primitives; shared=ms.load_source(Path(heavy.write(T/"shared.glb",[a,b],shared=True)),"").primitives
    ok("pieces on one long list count only their own points",[len(p.v_rest) for p in shared]==[len(np.unique(p.indices)) for p in shared]and sorted(len(p.v_rest) for p in shared)==[151,323],[len(p.v_rest) for p in shared])
    ok("the same triangles in the same order",all(np.array_equal(x,y) for x,y in zip(corners(alone),corners(shared))))
    from tools import asset_catalog
    g=modkit.Game(); hz=ms.hero_asset(g,g.hero("Haze")["model"]); two=[heavy.sphere(12,10,(0,0,10),"Body"),heavy.sphere(6,3,(0,0,30),"Antenna")]; tall=lambda f,e:float(max(np.ptp(x["v"][:,2]) for x in ms.fit(ms.load_source(Path(f),""),hz,e)[1]))
    s,o=heavy.write(T/"s2.glb",two,shared=True),heavy.write(T/"o2.glb",two); a,b,c,d=tall(s,{}),tall(s,{"skip":["Antenna"]}),tall(o,{}),tall(o,{"skip":["Antenna"]}); import part_edit,accessories; z=[ms.load_source(Path(s),"") for _ in (0,1)]; full,part_=(ms.shown(x,h) for x,h in zip(z,({}, {"skip":["Antenna"]}))); ok("the same on a part, and worn",np.allclose(part_edit.box(full),part_edit.box(part_)) and np.allclose(accessories._middle(full,"hat"),accessories._middle(part_,"hat"))); ok("a piece off: a model on one long list keeps the size it always had",abs(a-b)<.01 and abs(a-c)<.01 and d>a*1.3,(a,b,c,d))
    g=modkit.Game(); f=asset_catalog.extract_asset_glb(g.hero("Solomon")["model"],deadlock_dir=g.dir,log_cb=lambda s:None); src=ms.load_source(f,""); picker=[p for p in src.primitives if "picker" in p.mesh_name.lower()]; n=ms.points(src.primitives)
    raw=ms._open_gltf(f)[0]; long=sum(raw["accessors"][p["attributes"]["POSITION"]]["count"] for m in raw["meshes"] for p in m["primitives"]); print("   Solomon:",n,"with the hidden copy,",n-ms.points(picker),"without;",long,"in the lists of the file")
    ok("Solomon is not heavy",n<ms.MAX_VERTS and n<long and not ms.heavy(src.primitives,{}),n); kind,out=ms.fit(src,ms.hero_asset(g,g.hero("Solomon")["model"]),{}); ok("he can be imported",kind=="native" and len(out)==len(src.primitives))
    ok("nothing to do: the same list comes back",ms.light(src.primitives,{})[0] is src.primitives and ms.light(src.primitives,{})[1] is None)

if part=="thin":
    def rims(v,tri,own=None):
        """(length of the open edges, the places they join)"""
        at=np.unique(np.round(v,3),axis=0,return_inverse=True)[1].reshape(-1); e=np.concatenate([tri[:,[0,1]],tri[:,[1,2]],tri[:,[2,0]]]); k=np.sort(at[e],1)@[len(v),1]; u,i,c=np.unique(k,return_index=True,return_counts=True); one=e[i[c==1]]
        return float(np.linalg.norm(v[one[:,0]]-v[one[:,1]],axis=1).sum())
    def run(shapes,target,name):
        off=np.cumsum([0]+[len(s["v"]) for s in shapes]); v,n,uv=(np.concatenate([s[k] for s in shapes]) for k in ("v","n","uv")); tri=np.concatenate([s["tri"]+o for s,o in zip(shapes,off)]); own=np.repeat(np.arange(len(shapes)),np.diff(off))
        t=time.time(); to,n=thinner.weld(v,n,uv,own); w=to[tri]; spot=thinner.spots(v,n,own,w); left,which=thinner.thin(v,w,spot,target); again=thinner.thin(v,w,thinner.spots(v,n,own,w),target)
        used=len(np.unique(left)); print("  ",name,len(np.unique(tri)),"->",used,"in",round((time.time()-t)/2,1),"s"); ok(f"{name}: as few as asked for",0.97*target<used<=target,used); ok(f"{name}: twice the same",np.array_equal(left,again[0]) and np.array_equal(which,again[1])); ok(f"{name}: every triangle is still in its piece",(own[left]==own[w[which]]).all() and (np.diff(which)>0).all()); return v,tri,left,own
    ball=heavy.finer(heavy.sphere(64)); v,tri,left,_o=run([ball],16000,"ball"); p=v[left].reshape(-1,3,3); w=np.random.default_rng(1).dirichlet((1,1,1),20000); q=(p[np.random.default_rng(2).integers(0,len(p),20000)]*w[...,None]).sum(1); far=np.abs(np.linalg.norm(q-[0,0,40],axis=1)-20); ok("ball: hardly moved",far.max()<.0015*40 and rims(v,left)==0,far.max())
    back={**ball,"n":-ball["n"],"tri":ball["tri"][:,::-1]}; both={**ball,**{k:np.concatenate([ball[k],back[k]]) for k in ("v","n","uv")},"tri":np.concatenate([ball["tri"],back["tri"]+len(ball["v"])])}; v,tri,left,_o=run([both],30000,"double wall"); ok("double wall: both sides got lighter",.3<(left[:,0]<len(ball["v"])).mean()<.7)
    x,y=np.meshgrid(np.linspace(0,40,121),np.linspace(0,60,121),indexing="ij"); z=3*np.sin(x/6)*np.cos(y/8); i=(np.arange(120)[:,None]*121+np.arange(120)).reshape(-1); t=np.concatenate([np.stack([i,i+121,i+1],1),np.stack([i+1,i+121,i+122],1)]); v=np.stack([x,y,z],-1).reshape(-1,3); n=np.tile([0,0,1.],(len(v),1)); red=np.sin(v[t].mean(1)[:,1]/3)*8+20>v[t].mean(1)[:,0]
    halves=[]
    for name,on in (("red",red),("blue",~red)): u,k=np.unique(t[on],return_inverse=True); halves.append(heavy.shape(name,v[u],n[u],v[u][:,:2]/60,k.reshape(-1,3),name))
    v,tri,left,own=run(halves,7000,"cloth of two materials"); a,b=rims(v,tri),rims(v,left); ok("cloth: its outline stays and no gap opens between the materials",abs(b/a-1)<.03,(a,b)); each=lambda k,t:rims(v,t[own[t[:,0]]==k]); ok("cloth: the border between them is as long as before",all(abs(each(k,left)/each(k,tri)-1)<.03 for k in (0,1)),[(each(k,tri),each(k,left)) for k in (0,1)])
    crumbs=[heavy.sphere(3,.2,(i%20,i//20%20,i//400),"crumbs") for i in range(1500)]; off=np.cumsum([0]+[len(s["v"]) for s in crumbs]); c={**crumbs[0],**{k:np.concatenate([s[k] for s in crumbs]) for k in ("v","n","uv")},"tri":np.concatenate([s["tri"]+o for s,o in zip(crumbs,off)])}
    own=np.zeros(len(c["v"]),int); to,n=thinner.weld(c["v"],c["n"],c["uv"],own); w=to[c["tri"]]; t0=time.time(); left,_w=thinner.thin(c["v"],w,thinner.spots(c["v"],n,own,w),500); ok("many tiny pieces: it stops by itself",time.time()-t0<60 and len(left)>0,(len(np.unique(w)),len(np.unique(left)),round(time.time()-t0,1)))

if part in ("light","picked","build"):
    g=modkit.Game(); hero=g.hero("Haze"); a=ms.hero_asset(g,hero["model"])
    if part!="build": own_cache()
    else: (T/"models").mkdir(exist_ok=True); ms._light_path=lambda name:T/"models"/f"{name}.npz"  # the compiler needs the real one for the rest
    shapes=heavy.of_hero(a,2,lambda p:p.material_name=="hazev2")+heavy.of_hero(a,1,lambda p:p.material_name in ("haze_backpack","hazev2_head")); shapes[0]["name"]="suit"; f=Path(heavy.write(T/"heavy.glb",shapes,a))
    src=ms.load_source(f,""); total=ms.points(src.primitives); print("  ",total,"points")

if part=="light":
    made=[]; real=ms._make_light; ms._make_light=lambda *x:(made.append(1),time.sleep(.2),real(*x))[2]; got=[]
    other=ms.load_source(f,""); t=time.time(); jobs=[threading.Thread(target=lambda s=s:got.append(ms.light(s.primitives,{}))) for s in (src,other,src)]; [j.start() for j in jobs]; [j.join() for j in jobs]; print("   first time",round(time.time()-t,1),"s")
    same=lambda x,y:len(x)==len(y) and all(np.array_equal(p.indices,q.indices) and np.array_equal(p.v_rest,q.v_rest) and np.array_equal(p.n_rest,q.n_rest) for p,q in zip(x,y))
    ok("three at once do the work once",len(made)==1 and len(got)==3 and all(same(x[0],got[0][0]) for x in got),len(made)); out,told=ms.light(src.primitives,{}); ok("lighter",told[0]==total and .97*ms.LIGHT<told[1]<=ms.LIGHT and told[1]==ms.points(out),told)
    t=time.time(); ms.light(src.primitives,{}); t=time.time()-t; ok("at once the second time",t<.2,round(t,3)); ok("told",ms.told(src.primitives)==told and ms.told(out) is None)
    ok("pictures, names and bones stay",all(p.mesh_name==q.mesh_name and p.material_name==q.material_name and p.texture_rgba is q.texture_rgba and p.double_sided==q.double_sided for p,q in zip(src.primitives,out)))
    rows=lambda p,k:np.ascontiguousarray(np.column_stack([p.v_rest,p.uvs,p.joint_indices,p.joint_weights]).astype(np.float32)).view(np.dtype((np.void,4*(5+2*p.joint_weights.shape[1])))).reshape(-1); ok("points are taken away and never changed",all(np.isin(rows(q,0),rows(p,0)).all() for p,q in zip(src.primitives,out)))
    ok("knows which triangles they were",all(q.lighter[1] is p and len(q.lighter[0])==len(q.indices)//3 for p,q in zip(src.primitives,out)))
    file=next((T/"cache"/"models").glob("*.npz")); ms._LIGHT.clear(); t=time.time(); x=ms.light(src.primitives,{}); ok("the next start reads it from the disk",len(made)==1 and same(x[0],out),round(time.time()-t,2))
    good=file.read_bytes()
    for name,bad in (("cut off",good[:len(good)//2]),("changed",good[:len(good)//3]+b"xxxx"+good[len(good)//3+4:]),("empty",b"")):
        file.write_bytes(bad); ms._LIGHT.clear(); k=len(made); x=ms.light(src.primitives,{}); ok(f"a file that is {name} is made anew",len(made)==k+1 and same(x[0],out) and file.read_bytes()==good,len(made)-k); 
    e={"skip":["suit"]}; ok("without the heavy piece there is nothing to do",ms.light(ms.shown(src,e),e)[1] is None); keep=ms.light(src.primitives,{"all_points":True}); ok("the switch keeps every point",keep[0] is src.primitives and keep[1] is None)
    stop=threading.Event(); stop.set(); ms._LIGHT.clear(); file.unlink()
    try: ms.light(src.primitives,{},stop); ok("a stopped one gives nothing",False)
    except modkit.ModError: ok("a stopped one gives nothing and leaves no half file",not list((T/"cache"/"models").glob("*")))
    k,one=ms.fit(src,a,{"fit":"native"}); k,two=ms.fit(other,a,{"fit":"native","offset":[1,2,3]}); ok("fitted alike wherever it is asked for",all(np.array_equal(x["idx"],y["idx"]) and np.allclose(x["v"]+[1,2,3],y["v"]) for x,y in zip(one,two)) and sum(len(x["v"]) for x in one)==told[1])
    from tools import cache_care; (T/"k").mkdir(exist_ok=True); import shutil; shutil.copytree(T/"cache"/"models",T/"k"/"modkit"/"models"); ok("the cache can clear it",[u.path.suffix for u in cache_care.units(T/"k",T/"k"/"now")]==[".npz"])

if part=="picked":
    import json, model_parts
    plain=model_parts.Parts(a); E={"type":"model","path":hero["model"],"replace":[ms.base_part(a.primitives[0].mesh_name.split(".")[-1])],"file":"x"}
    look=lambda **e:part_edit.with_own(plain,ms.load_source(f,"") if e.pop("anew",False) else src,a,{**E,**e}); light,full=look(),look(all_points=True); key=next(k for k in light.own if k.startswith("own:suit")); ok("lighter pieces to pick from",light.own==full.own and light.told[1]<=ms.LIGHT and full.told is None and light.regions[key].lighter,(light.own,light.told))
    r,q=light.regions[key],full.regions[key]; spot=q.center[len(q.tri)//2]
    def ball(r,far=7): return np.linalg.norm(r.center-spot,axis=1)<far
    def there(p,parts): return {k:m for k,m in model_parts.unpack(p["sel"]).items() if k in parts.regions and len(m)==len(parts.regions[k].tri)}
    def like(m,r): b=ball(r); return round(float(r.area[m!=b].sum()/r.area[b].sum()),3)
    P=[{"id":"p","name":"spot","sel":model_parts.pack({key:ball(r)}),"color":{"hue":90}},{"id":"g","name":"the game's","sel":model_parts.pack({next(k for k in plain.regions):np.ones(3,bool)})}]
    up=part_edit.relight(P,light,full); m=there(up[0],full); ok("all points again: the same place is picked",key in m and like(m[key],q)<.05,m and like(m[key],q)); ok("the hero's own parts are left alone",up[1] is P[1] and up[0]["color"]=={"hue":90})
    down=part_edit.relight(up,full,light); m=there(down[0],light); ok("and back: exactly what it was",key in m and np.array_equal(m[key],ball(r)),like(m[key],r))
    other=look(skip=[light.regions[light.own[0]].prim.mesh_name]) ; way=part_edit.relight(P,light,other); m=there(way[0],other); ok("another piece is turned off",key in m and like(m[key],other.regions[key])<.05,like(m[key],other.regions[key])); m=there(part_edit.relight(way,other,light)[0],light); ok("and on again",like(m[key],r)<.05,like(m[key],r))
    gone=look(skip=["suit"]); off=part_edit.relight(P,light,gone); ok("its own piece is turned off: it waits in the list",not there(off[0],gone) and off[0]["name"]=="spot"); m=there(part_edit.relight(off,gone,light)[0],light); ok("and is back with the piece",key in m and like(m[key],r)<.05,m and like(m[key],r))
    again=look(anew=True); ok("the next start has the same pieces",np.array_equal(again.regions[key].tri,r.tri) and part_edit.relight(P,light,again)[0]["sel"]==P[0]["sel"])

if part=="build":
    E={"type":"model","path":hero["model"],"hero":hero["id"],"label":"x","id":"x","file":str(f),"fit":"auto","replace":[ms.base_part(a.primitives[0].mesh_name.split(".")[-1])],"parts":[]}
    import kit_build; ok("the switch makes another mod",len({kit_build._key(g,x) for x in (E,{**E,"all_points":True})})==2 and len({modkit.state_of({"edits":[x]}) for x in (E,{**E,"all_points":True})})==2)
    seen=[]; real=ms.fit; ms.fit=lambda *x,**k:(seen.append(real(*x,**k)),seen[-1])[1]
    g.cache=T/"cache"; g.cache.mkdir(exist_ok=True)
    import kit_compile; real_run=kit_compile.Compiler.run
    t=time.time(); out=modkit.build_edit(g,E,lambda s:None); print("   built in",round(time.time()-t,1),"s",[(k[-40:],len(v)) for k,v in out.items()][:4]); mine=ms.points(ms.light(src.primitives,{})[0]); ok("the build has the lighter one",any(k.endswith(".vmdl_c") for k in out) and seen and sum(len(d["v"]) for d in seen[0][1])==mine,(seen and sum(len(d["v"]) for d in seen[0][1]),mine))
    from app.universal_glb import load_glb_asset; import shutil
    pk=T/"built.vpk"; modkit.build_mod.build_vpk_v2(out,pk); d=T/"built"; d.mkdir(); log=g._cli("-i",str(pk),"-f",hero["model"],"-o",str(d/"m.glb"),"-d","--gltf_export_format","glb","--game",str(g.dir)); got=load_glb_asset("built",next(iter(d.rglob("*.glb"))),use_cache=False); tris=sum(len(p.indices)//3 for p in got.primitives if p.mesh_name.endswith(E["replace"][0])); want=sum(np.size(d_["idx"])//3 for d_ in seen[0][1]); print("   triangles in the mod",tris,"in the preview",want,[(p.mesh_name[-20:],p.material_name[-30:],len(p.indices)//3) for p in got.primitives][:8]); ok("the game's file has the triangles of the preview",tris==want,(tris,want))
    huge=Path(heavy.write(T/"huge.glb",heavy.of_hero(a,3,lambda p:p.material_name=="hazev2"),a)); n=ms.points(ms.load_source(huge,"").primitives); started=[]
    kit_compile.Compiler.run=lambda *x,**k:(started.append(1),real_run(*x,**k))[1]
    try: modkit.build_edit(g,{**E,"file":str(huge),"all_points":True},lambda s:None); ok("too many for the game",False)
    except modkit.ModError as x: ok("too many for the game: it says so before anything is compiled",n>ms.HARD_VERTS and f"{n:,}" in str(x) and "524,288" in str(x) and "Make heavy models lighter" in str(x) and not started,str(x))
    ok("no dots in what it says","..." not in str(ms.too_large(9**9)) and "\u2026" not in str(ms.too_large(9**9)))

if part in ("window","versions","big","parts"):
    from app.part_base import LIGHTER
    from app import part_panel as pp, mod_pages as mpg
    import things, model_parts
    w=make((1100,640)); idle(w); pv,st,mo=w.preview,w.studio,w.pages["models"]; pn=mo.panel; vp=pv.vp; w.pick_hero(w.game.hero("Haze")["id"]); pump(until=lambda:pv.look and pv.look.hero["name"]=="Haze"); idle(w); w.show_page("models"); a=pv.look.asset; own_cache(); w.game.cache=getattr(w.game,"cache",None)
    ed=lambda:modkit.find_edit(st.project,"model",pv.look.hero["model"]) or {}; parts=lambda:ed().get("parts") or []; busy=[]; w.jobs.busy_changed.connect(busy.append)
    def fits(*ws):
        """nothing of these is cut off"""
        pump(.2); bad=[]
        for x in ws:
            if x.isHidden(): bad.append("hidden "+x.text()[:30]); continue
            if isinstance(x,mpg.QLabel): bad+=[x.text()] if x.heightForWidth(x.width())>x.height()+2 else []
            elif x.sizeHint().width()>x.width()+1: bad.append(x.text())
            if "..." in x.text() or "\u2026" in x.text(): bad.append("dots "+x.text())
        return bad
    slow="Making the model lighter. This can take a minute or two."

if part=="window":
    shapes=heavy.of_hero(a,2,lambda p:p.material_name=="hazev2")+heavy.of_hero(a,1,lambda p:p.material_name in ("haze_backpack","hazev2_head")); shapes[0]["name"]="suit"; shapes[-1]["name"]="top"; f=heavy.write(T/"heavy.glb",shapes,a); n=heavy.count(shapes)
    stall[0]=0; mo.import_model(f); idle(w,200); told=mo.lbl_light.text(); print("   said:",w._said); print("   line:",told,"  longest stop",round(stall[0],2)); now=pv.edited.pieces.told
    ok("imported and lighter",not errors and ed().get("file") and now and now[0]>ms.MAX_VERTS and now[1]<=ms.LIGHT,(errors,now)); ok("it says what is going on",slow in busy,set(busy)); ok("the message has both numbers",f"{now[0]:,}" in w._said and f"{now[1]:,}" in w._said); ok("the message fits on its line",w.lbl_status.sizeHint().width()<=w.lbl_status.width(),(w.lbl_status.sizeHint().width(),w.lbl_status.width())); ok("the line stays",told==f"Made lighter: {now[0]:,} points before, {now[1]:,} now." and not mo.lbl_light.isHidden()); ok("the switch is there and on",mo.chk_light.isChecked() and not mo.chk_light.isHidden() and mo.chk_light.text()==LIGHTER)
    ok("nothing cut off",not fits(mo.lbl_light,mo.chk_light,mo.lbl_fit),fits(mo.lbl_light,mo.chk_light,mo.lbl_fit)); shot(w,"points_import"); ok("nothing about it in the edit",not ed().get("all_points"))
    ok("what is shown has as many",sum(len(p.v_rest) for p in pv.edited.primitives if p.key.startswith("own:"))<=now[1]+10)
    # what was picked stays when the switch goes off and on
    key=next(k for k in pn.pieces.own if k.startswith("own:suit")); r=pn.pieces.regions[key]; spot=r.center[len(r.tri)//2]; m=np.linalg.norm(r.center-spot,axis=1)<7; pn._take({key:m}); idle(w); pn._change(color={"hue":120}); idle(w); area=lambda:float(sum(pn.pieces.regions[k].area[x].sum() for k,x in pn.pieces.valid(parts()[0]["sel"]).items())); was=area(); k=len(st._past)
    errors.clear(); stall[0]=0; mo.chk_light.click(); idle(w,200); ok("switch off: every point is back",not errors and ed().get("all_points") is True and mo.lbl_light.text()==f"All {now[0]:,} points are kept." and not mo.chk_light.isChecked(),(errors,mo.lbl_light.text())); ok("the coloured place is the same",abs(area()/was-1)<.05 and pn.part and sum(x.sum() for x in pn.sel.values())>m.sum(),(area(),was)); ok("one step of undo",len(st._past)==k+1,(k,len(st._past))); shot(w,"points_all"); print("   longest stop",round(stall[0],2))
    st.undo(); idle(w,200); ok("undo makes it lighter again",not ed().get("all_points") and mo.chk_light.isChecked() and mo.lbl_light.text()==told and abs(area()/was-1)<1e-6); st.redo(); idle(w,200); mo.chk_light.click(); idle(w,200); ok("switch on",not ed().get("all_points") and mo.lbl_light.text()==told and abs(area()/was-1)<1e-6,(area(),was))
    # something is picked but not changed yet
    pn._take({key:~m}); idle(w); mo.chk_light.click(); idle(w,200); pump(.3); ok("only picked: nothing breaks",not errors and all(len(x)==len(pn.pieces.regions[q].tri) for q,x in pn.sel.items() if q in pn.pieces.regions),errors); mo.chk_light.click(); idle(w,200); ok("and back",not errors,errors)
    # another piece off
    it=next(mo.meshes.item(i) for i in range(mo.meshes.count()) if mo.meshes.item(i).text().startswith("top ")); busy.clear(); it.setCheckState(Qt.CheckState.Unchecked); pump(.1); idle(w,200); ok("a piece off: lighter anew, the colour stays",ed().get("skip")==["top"] and not errors and abs(area()/was-1)<.05 and pv.edited.pieces.told[0]<now[0],(errors,ed().get("skip"),area(),was))
    # a corrected version keeps the switch
    mo.chk_light.click(); idle(w,200); d=T/"v2"; d.mkdir(); mo.import_model(heavy.write(d/"heavy.glb",[{**s,"v":s["v"]*[1,1,1.01]} for s in shapes],a)); idle(w,200); ok("a corrected version keeps the switch and the colour",ed().get("all_points") is True and len(parts())==1 and not errors,(errors,w._said)); ok("and says nothing of fewer points","It now has" not in w._said)
    end()

if part=="versions":
    from app import part_in_blender as pib
    a_,b_=(heavy.write(T/f"{n}.glb",[heavy.finer(heavy.sphere(k,30,(0,0,40),n))]) for n,k in (("one",170),("two",175))); go=threading.Event(); real=ms._make_light; ms._make_light=lambda *x:(go.wait(60),real(*x))[1]; core.ask_text=lambda *_a:"Second"; model=lambda v:next((e.get("file","") for e in v["edits"] if e["type"]=="model"),"")
    mo.import_model(a_); pump(until=lambda:slow in busy,limit=60); w._new_version(); pump(.3); mo.import_model(b_); pump(1.5); go.set(); idle(w,250); V={v["name"]:model(v) for v in modkit.versions(st.project)}; one,two=(next(x for n,x in V.items() if y in n) for y in ("First","Second")); ok("a heavy model in each of two versions: both arrive",not errors and "one" in one and "two" in two,(V,errors))
    go.clear(); got=[]; L=pn.lighter; q=("import","x"); s1=L.begin(q); s2=L.begin(q); ok("a newer one in the same version stops the older one",s1.is_set() and not s2.is_set()); k=("part model","p1","a.glb"); s1=L.begin(k,k[:2]); s2=L.begin(("part model","p1","b.glb"),k[:2]); ok("also with another file for the same part",s1.is_set() and not s2.is_set() and "a.glb" in s1.job,s1.job)
    # what comes back from Blender keeps the switch
    put=[]; pn._beside=lambda _h,p:put.append(p); pib.use(w,pv.look.hero,{"file":"back.glb","part":{"id":"pz","name":"Z","sel":{},"model":{"file":"was.glb","all_points":True,"add":True}}}); m=put[0]["model"]; ok("a part that comes back from Blender keeps every point, when that was wanted",m.get("all_points") is True and m["add"] and m["file"]=="back.glb",m); ok("no errors",not errors,errors)
    end()

if part=="big":
    big=[heavy.sphere(520,20,(0,0,40),"big")]; errors.clear(); mo.import_model(heavy.write(T/"big.glb",big)); idle(w,280); ok("more than the game takes: lighter by itself",not errors and pv.edited.pieces.told[0]>ms.HARD_VERTS and pv.edited.pieces.told[1]<=ms.LIGHT,(errors,pv.edited.pieces.told)); mo.chk_light.click(); idle(w,200); ok("it can't be switched off, and says why",mo.chk_light.isChecked() and errors and "524,288" in str(errors[-1]) and not ed().get("all_points"),errors)
    small=heavy.write(T/"small.glb",heavy.of_hero(a,0),a); errors.clear(); answers[:]=["fresh"]; mo.import_model(small); idle(w); ok("a small model: no line and no switch",not errors and mo.lbl_light.isHidden() and mo.chk_light.isHidden() and "lighter" not in w._said,w._said); end()

if part=="parts":
    ball=heavy.finer(heavy.sphere(170,4,(0,0,4),"globe")); f=heavy.write(T/"globe.glb",[ball]); n=heavy.count([ball]); s=pn.pieces.all_parts()[0]; k=next(iter(s)); pn.at=(k,int(np.nonzero(s[k])[0][0])); pn._take(s); idle(w); pn.add_model(f,True); idle(w,200); print("   said:",w._said); print("   line:",pn.lbl_light.text())
    ok("the message fits on its line",w.lbl_status.sizeHint().width()<=w.lbl_status.width(),(w.lbl_status.sizeHint().width(),w.lbl_status.width())); ok("a heavy model on a part",not errors and parts() and slow in busy and "It now has" in w._said and pn.lbl_light.text().startswith("Made lighter: "),(errors,w._said)); ok("nothing cut off",not fits(pn.lbl_light,pn.chk_light),fits(pn.lbl_light,pn.chk_light)); w.findChildren(mpg.QLabel); shot(w,"points_part"); on=lambda:sum(len(p.v_rest) for p in pv.edited.primitives if p.key.startswith("model:")); ok("shown with fewer",on()<=ms.LIGHT,on())
    pn.chk_light.click(); idle(w); ok("all its points",parts()[0]["model"].get("all_points") is True and on()>ms.MAX_VERTS and pn.lbl_light.text().startswith("All ") and not errors,(on(),pn.lbl_light.text(),errors)); pn.chk_light.click(); idle(w,200); ok("lighter again",not parts()[0]["model"].get("all_points") and on()<=ms.LIGHT and pn.lbl_light.text().startswith("Made lighter: ") and not errors,(on(),errors))
    w.open_accessories(); aw=w.accessories; aw.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); answers[:]=["hat"]; aw.add_file(f); idle(w,200); print("   window:",aw.lbl_say.text()); ok("in the collection it says it is heavy","points, so it is made lighter when a hero puts it on" in aw.lbl_say.text() and not errors,errors); ok("it fits",not fits(aw.lbl_say),fits(aw.lbl_say)); shot(aw,"points_accessory")
    from tools import accessories as _x; t=aw.things[aw._key()] if aw._key() else __import__("accessories").mine()[0]; busy.clear(); aw.wear(t.key); idle(w,200); ok("worn and lighter",len(parts())==2 and "It now has" in w._said and pn._worn() and pn.lbl_light.text().startswith("Made lighter: ") and not errors,(w._said,errors)); ok("nothing cut off here either",not fits(pn.lbl_light,pn.chk_light)); shot(w,"points_worn")
    answers[:]=["again"]; (T/"n").mkdir(); aw.add_file(heavy.write(T/"n"/"globe.glb",[{**ball,"v":ball["v"]*1.1}])); idle(w,200); ok("a new version of it",not errors and "same place and size" in w._said,(w._said,errors))
    small=heavy.write(T/"small.glb",[heavy.sphere(12,4,(0,0,4),"s")]); answers[:]=["hat"]; aw.add_file(small); idle(w); ok("a small one says nothing",("points" not in aw.lbl_say.text()) and not errors,aw.lbl_say.text()); aw.wear(next(t.key for t in aw.things.values() if t.name=="small")); idle(w); ok("and has no switch",pn.chk_light.isHidden() and pn.lbl_light.isHidden()); end()
end()
