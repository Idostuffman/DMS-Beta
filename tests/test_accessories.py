"""Hats, glasses and wings: from the user's collection, from TF2 and from other heroes; put on, moved, taken off, undone and built"""
from base import *
import accessories as acc, cosmetics, part_edit, model_swap, numpy as np, shutil, tempfile
part=sys.argv[1] if len(sys.argv)>1 else "window build"
from things import thing
import app.mod_core as core
if "window" in part:
    w=make((1500,900)); idle(w); st,pv=w.studio,w.preview
    def go(h): w.heroes.select(w.game.hero(h)["id"]); pump(until=lambda:pv.look and pv.look.hero["name"]==h); idle(w)
    go("Haze"); w.open_accessories(); idle(w); a=w.accessories; pump(until=lambda:a.games is not None); idle(w)
    ok("nothing of the studio's",a.cmb.count()==1+len(a.games) and a.cmb.itemData(0)=="mine",a.cmb.count()); ok("opens on a game while the collection is empty",a.cmb.currentData()==(a.games[0].name if a.games else "mine"),a.cmb.currentData())
    a.show_mine(); idle(w); ok("says what to do",a.grid.count()==0 and a.lbl_none.isVisible() and "Add a model" in a.lbl_none.text()); shot(a,"accessories_empty")
    made=[thing(n,s) for n,s in (("Top hat","hat"),("Crown","hat"),("Round glasses","eyes"),("Angel wings","back"))]; a.show_mine(); idle(w)
    ok("collection listed",a.grid.count()==4 and not a.lbl_none.isVisible(),a.grid.count()); pump(until=lambda:len(a.icons)>=4); shot(a,"accessories"); ok("pictures",len(a.icons)>=4,len(a.icons))
    a.kind.setCurrent("eyes",emit=True); ok("filter",a.grid.count()==1); a.kind.setCurrent("",emit=True); a.ed_find.setText("crown"); a.fill(); ok("search",a.grid.count()==1); a.ed_find.clear(); a.fill()
    keys={t.name:t.key for t in made}; pan=w.pages["models"].panel
    pv.vp.worn.emit(keys["Top hat"]); idle(w); parts=lambda:(w.pages["models"]._edit().get("parts") or [])
    ok("put on by dropping",len(parts())==1 and parts()[0]["model"]["spot"]=="hat" and w.page=="models",parts()); ok("is open",pan._worn() and pan.part["name"]=="Top hat" and not pan.b_hide.isVisible() and pan.cmb_spot.isVisible())
    pump(until=lambda:any(p.key==f"model:{parts()[0]['id']}" for p in pv.edited.primitives) if pv.edited else False); hat=lambda:np.concatenate([p.v_rest for p in pv.edited.primitives if p.key==f"model:{parts()[0]['id']}"]); z=hat()[:,2].mean(); head=acc.body(pv.look.asset).head()
    ok("sits on the head",head[1][2]<hat()[:,2].min()<head[2][2] and {int(b) for p in pv.edited.primitives if p.key.startswith("model:") for b in np.unique(p.joint_indices)}=={head[0]},(hat()[:,2].min(),head))
    pan.place["move",2].setValue(5.0); pan._placed(("move",2)); pan._commit(); idle(w); ok("moved up",abs(hat()[:,2].mean()-z-5)<.1,hat()[:,2].mean()-z)
    pump(.4); shot(w,"accessory_on"); st.undo(); idle(w); ok("undo the move",abs(hat()[:,2].mean()-z)<.1 and pan._worn()); st.undo(); idle(w); ok("undo it all",not parts() and pan.part is None,pan.part); st.redo(); idle(w); ok("redo",len(parts())==1)
    pan.open(parts()[0]["id"]); pan._worn_at("neck"); idle(w); ok("other spot",parts()[0]["model"]["spot"]=="neck"); pan._reset(); idle(w); ok("taken off",not parts() and pan.part is None)
    a.wear(keys["Round glasses"]); a.wear(keys["Angel wings"]); idle(w); ok("two quick clicks",len(parts())==2,[p["name"] for p in parts()]); a.wear(keys["Crown"]); idle(w); ok("several at once",len(parts())==3,[p["name"] for p in parts()]); ok("words",any("on the head" in pan.done.item(i).text() for i in range(pan.done.count())),pan.done.item(0).text())
    # a piece of another hero
    [acc.forget(t.key) for t in made]; go("Infernus"); s=next((s for s in pan.pieces.all_parts() if acc.where(acc.body(pan.look.asset),*(lambda r:(np.concatenate([x.prim.v_rest[np.unique(x.tri[m])] for x,m in r]).astype(float),np.concatenate([x.prim.joint_indices[np.unique(x.tri[m]),0] for x,m in r])))([(pan.pieces.regions[k],m) for k,m in s.items()]))=="hat"),None)
    ok("Infernus has a hat",s is not None); pan._take(s); idle(w); pan._keep(); idle(w); t=acc.mine(); ok("kept",len(t)==1 and t[0].spot=="hat" and a.cmb.currentData()=="mine" and a._key()==t[0].key,[(x.name,x.spot) for x in t])
    go("Warden"); ok("title follows","Warden" in a.lbl_top.text()); a.wear(t[0].key); idle(w); b=acc.body(pv.look.asset); v=np.concatenate([p.v_rest for p in pv.edited.primitives if p.key.startswith("model:")]); ok("Warden wears it",len(parts())==1 and abs(v[:,2].mean()-b.spot("hat").at[2])<9,(v.mean(0),b.spot("hat"))); pump(.4); shot(w,"accessory_kept")
    back=a.things[t[0].key]; a.grid.setCurrentRow(0); core.ask=lambda *_a:"go"; a._forget(); idle(w); ok("forgotten, still worn",not acc.mine() and len(parts())==1)
    core.ask=lambda *_a:"hat"; a.add_file(str(HAT)); idle(w); ok("own file",len(acc.mine())==1 and acc.mine()[0].spot=="hat" and not errors,errors)
    try: a.add_file("x.png"); ok("no pictures",False)
    except modkit.ModError as e: ok("no pictures","not a 3D model" in str(e))
    if a.games:
        a.cmb.setCurrentIndex(a.cmb.findData("Team Fortress 2")); a.show_source(); idle(w); pump(until=lambda:a.grid.count()>1000); ok("TF2",a.grid.count()>1500,a.grid.count()); a.ed_find.setText("fedora"); a.fill(); n=len(a.icons); pump(until=lambda:len(a.icons)>n); pump(1); shot(a,"accessories_tf2")
        ok("TF2 pictures",len(a.icons)>n); before=len(parts()); a.wear(a.grid.item(0).data(256)); idle(w); ok("TF2 hat on",len(parts())==before+1 and parts()[-1]["model"]["from"],parts()[-1]); pump(.4); shot(w,"accessory_tf2")
        a.ed_find.clear(); a.kind.setCurrent("chest",emit=True); pump(.6); shot(a,"accessories_names"); rows=a.grid; fm=rows.fontMetrics(); ok("whole names fit",all(fm.boundingRect(0,0,118,9999,0x1000|4,rows.item(i).text()).height()+104<=rows.gridSize().height() for i in range(0,rows.count(),7)))
    else: print("SKIP TF2 is not installed")
    ok("no errors",not errors,errors)
if "build" in part:
    g=modkit.Game(); T={n:thing(n,s) for n,s in (("Crown","hat"),("Sunglasses","eyes"),("Angel wings","back"))}; h=g.hero("Haze")
    e={"id":"m1","type":"model","path":h["model"],"hero":h["id"],"label":"Haze: hats","parts":[{"id":f"p{i}","name":n,"model":T[n].take()} for i,n in enumerate(("Crown","Sunglasses","Angel wings"))]}
    out=modkit.build_edit(g,e,lambda s:None); ok("builds",h["model"] in out and sum(k.endswith("vmat_c") for k in out)==3,list(out))
    d=Path(tempfile.mkdtemp()); f=d/"m.vmdl_c"; 
    for k,b in out.items(): (d/k).parent.mkdir(parents=True,exist_ok=True); (d/k).write_bytes(b)
    import asset_catalog; print("built",{k:len(b) for k,b in out.items()}); shutil.rmtree(d,ignore_errors=True)
sys.stdout.flush(); os._exit(0)
