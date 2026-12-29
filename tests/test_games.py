"""Things from other games: the lists, the files made of them, the question at the first start, the window, and where a mod's things are from"""
from base import *
import hashlib, other_games as og, publish, model_swap, numpy as np, json
from app import games_window as gw
part=sys.argv[1] if len(sys.argv)>1 else "engine"
tf=next((s for s in og.found() if s.name=="Team Fortress 2"),None)
if not tf and part!="question": print("SKIP Team Fortress 2 is not installed"); sys.exit(0)
def state(): return {str(f):(f.stat().st_size,f.stat().st_mtime_ns) for r in tf.files.roots for f in r.rglob("*") if f.is_file()}
def named(kind,name): return next(e for e in tf.entries(kind) if e.name==name)
if part=="engine":
    before=state(); L={k:tf.entries(k) for k in tf.kinds()}; ok("everything is listed",all(len(v)>90 for v in L.values()),{k:len(v) for k,v in L.items()}); twice={k:[x for x in {e.key for e in v} if sum(e.key==x for e in v)>1][:3] for k,v in L.items() if len({e.key for e in v})<len(v)}; ok("no two with one key",not twice,twice)
    ok("no dots, no file names",not [e.name for k in ("wear","weapons","animations","characters") for e in L[k] if "..." in e.name or "/" in e.name and "models" in e.name])
    ok("clean sound names",not [e.name for e in L["sounds"] if not e.name or "..." in e.name or "/" in e.name])
    pose_e=next(e for e in L["animations"] if not e.picture); pose_im=tf.picture(pose_e); ok("non-taunt animation has a pose thumbnail",pose_im is not None and pose_im.width>=128 and np.asarray(pose_im.convert("RGBA"))[...,3].max()>0,pose_e)
    t=time.time(); again=og.Game(tf.content); [again.entries(k) for k in tf.kinds()]; ok("the second time at once",time.time()-t<2,round(time.time()-t,2))
    f=tf.file(named("characters","Heavy")); src=model_swap.load_source(f,""); names=src.skeleton.names if hasattr(src.skeleton,"names") else [b.name for b in src.skeleton.bones]; ok("a character has a skeleton","bip_head" in names and len(names)>60,len(names))
    v=np.concatenate([p.v_rest for p in src.primitives]); ok("stands upright",(v.max(0)-v.min(0)).argmax()==2 and 60<np.ptp(v[:,2])<100,(v.max(0)-v.min(0)).round(1)); im=tf.picture(named("characters","Heavy")); ok("and a picture",im.width>=128)
    f=tf.file(named("weapons","Winger")); ok("a weapon",len(model_swap.load_source(f,"").primitives)>0 and f.name=="Team Fortress 2 Winger.glb",f.name)
    s=next(e for e in L["sounds"] if e.file.endswith("heavy_laughshort01.mp3")); f=tf.file(s); ok("a sound",f.stat().st_size>5000 and s.group=="Heavy",(f.name,s))
    p=next(e for e in L["pictures"] if e.group=="Signs and posters"); f=tf.file(p); ok("a picture",modkit.open_picture(str(f)).width>=16)
    every=[e for k in ("wear","weapons","characters") for e in L[k][::max(1,len(L[k])//14)]]; bad=[]
    for e in every:
        try: ok_=tf.picture(e) is not None
        except modkit.ModError as x: ok_=False
        if not ok_: bad.append(e.name)
    ok("pictures for a sample of all",len(bad)<=len(every)//20,(len(every),bad)); ok("nothing in the game was changed",state()==before)
    k=modkit.keep_import(f); ok("where it is from",og.origin(k)=="Team Fortress 2",k); g=modkit.keep_import(tf.file(named("weapons","Winger")))
    P=modkit.new_project("x"); P["edits"]=[{"id":"1","type":"model","path":"a","on":True,"parts":[{"id":"p","name":"Winger","model":{"file":g}}]},{"id":"2","type":"animation","path":"b","on":True,"taunt":tf.taunt(named("animations","Disco Fever"))}]
    got=publish.from_games(P); ok("both are named",got=={"Team Fortress 2":["Winger","Disco Fever"]},got); ok("in the text for the page","From Team Fortress 2, owned by its makers: Winger, Disco Fever" in publish.page(P),publish.page(P)[:200]); ok("and a word about it",len(publish.others_work(P))==1 and "2 things" in publish.others_work(P)[0])
    d=T/"mine"; (d/"hats").mkdir(parents=True); shutil.copy(tf.file(named("weapons","Winger")),d/"hats/My_gun.glb"); shutil.copy(f,d/"sign.png"); o=og.shop_for(d); ok("an own folder",o.own and [e.name for e in o.entries("models")]==["My gun"] and o.entries("models")[0].group=="hats" and len(o.entries("pictures"))==1 and o.picture(o.entries("models")[0]) is not None,o.entries("models"))
    ok("a game's folder is a game",isinstance(og.shop_for(tf.content.root),og.Game)); (T/"lib/steamapps/common/Left 4 Dead 2/left4dead2").mkdir(parents=True); old=og.steam.libraries; og.steam.libraries=lambda:[T/"lib"]; ok("what is left of a removed game isn't one",[s.name for s in og.found({})]==[],[s.name for s in og.found({})])
    (T/"lib/steamapps/common/Half-Life/valve").mkdir(parents=True); (T/"lib/steamapps/common/Half-Life/valve/halflife.wad").write_bytes(b"x"); ok("says what it can't read",[n for n,_w in og.shut()]==["Half-Life"]); og.steam.libraries=old
elif part=="question":
    import app.mod_window as mw
    seen=[]
    def open_(self): self.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); seen.append(self); QDialog.open(self)
    gw.Question.open=open_; gw._flag().unlink(missing_ok=True); starts=[]; mw.StartWindow=lambda w:type("S",(),{"open":lambda s:starts.append(1)})()
    if not tf: og.found=lambda m=None:[]
    og_shut=og.shut; og.shut=lambda:[("Half-Life","Its models are of an older kind.")]
    w=make(); w.open_start(); pump(until=lambda:seen,limit=30); ok("asked at the first start",len(seen)==1 and not starts,(len(seen),starts)); q=seen[0]; pump(.4); shot(q,"games_question")
    ok("only what is there",list(q.ticks)==["Team Fortress 2"],list(q.ticks)); q.b_not.click(); pump(.3); ok("not now leads on",len(starts)==1 and gw.chosen()["asked"] and not gw.chosen()["off"]); idle(w); w.close()
    w=make(); w.open_start(); pump(until=lambda:len(starts)==2,limit=30); ok("only once",len(seen)==1 and len(starts)==2); idle(w)
    gw.remember(asked=False); w._looked=False; w._set_up(); pump(until=lambda:len(seen)==2,limit=20); q=seen[1]; q.ticks["Team Fortress 2"].setChecked(False); q.b_go.click(); idle(w); ok("off when unticked",w.shops.on==[]); w.open_games(); pump(until=lambda:w.games.cmb.count()); idle(w); ok("picked later after all",[s.name for s in w.shops.on]==["Team Fortress 2"] and w.games.cmb.count()==1 and "not in" not in w.games.cmb.currentText(),w.games.cmb.currentText())
    gw.remember(asked=False); w._looked=False; w._set_up(); pump(until=lambda:len(seen)==3,limit=20); t=time.time(); seen[2].b_go.click(); spent=time.time()-t; w.heroes.select(w.game.hero("Haze")["id"]); pump(until=lambda:w.preview.look and w.preview.look.hero["name"]=="Haze",limit=60); ok("a hero can be picked meanwhile",spent<.5 and bool(w.preview.look),round(spent,2)); idle(w); ok("no errors",not errors,errors)
else:
    w=make((1500,900)); idle(w); st=w.studio
    w.heroes.select(w.game.hero("Haze")["id"]); pump(until=lambda:w.preview.look and w.preview.look.hero["name"]=="Haze",limit=60); idle(w); w.open_games(); G=w.games; pump(until=lambda:G.things,limit=60); idle(w)
    def kind(k): G.kinds.setCurrentRow([G.kinds.item(i).data(256) for i in range(G.kinds.count())].index(k)); pump(until=lambda:G.things and G.kind==k and next(iter(G.things.values())).kind==k,limit=60); G.ed_find.clear(); G.fill()
    def pick(text): G.ed_find.setText(text); G.fill(); G.grid.setCurrentRow(0); pump(.3); return G.entry
    if part=="window":
        kind("wear"); e=pick("fedora"); pump(until=lambda:e.key in G.icons,limit=20); ok("real pictures",e.key in G.icons); shot(G,"games_wear"); n=lambda:(w.pages["models"]._edit().get("parts") or [])
        w.preview.vp.worn.emit(bytes(G.mime().data(gw.ACCESSORY).data()).decode()); idle(w); ok("a hat by dragging",len(n())==1 and n()[0]["model"]["spot"]=="hat",n())
        kind("weapons"); pick("Winger"); pump(1); answers[:]=["hand_l"]; G.use(); idle(w); ok("a weapon in the hand",len(n())==2 and n()[1]["model"]["spot"]=="hand_l",n()); shot(w,"games_on"); answers[:]=["part"]; G.use(); idle(w); ok("or for a part that is clicked",w.pages["models"].panel.waiting.endswith("Winger.glb"),w.pages["models"].panel.waiting); w.pages["models"].panel.waiting=""
        kind("sounds"); G.fill(); ok("many sounds, quickly",G.grid.count()==gw.MOST and len(G.show_)>15000,(G.grid.count(),len(G.show_))); t=time.time(); G.fill(); ok("a search is quick",time.time()-t<.6,round(time.time()-t,2)); shot(G,"games_sounds"); G._more(); ok("more when scrolling",G.grid.count()==2*gw.MOST)
        pick("heavy laughshort 01"); G.sample(); idle(w); so=w.pages["sounds"]; ok("heard",so.player is not None and "laughshort" in so.player.source().toString(),so.player and so.player.source().toString()); G.use(); idle(w); pump(until=lambda:so.cat,limit=60); idle(w); ok("waits for a click",so.waiting[1]!="")
        r=next(r for r in so.cat.by_area[w.hero["id"]] if r.event and len(r.files)==1); so.select(r.key); pump(.5); idle(w); s=[x for x in st.edits if x["type"] in ("sound","soundevent")]; ok("and goes there",len(s)==1 and "Team_Fortress_2" in json.dumps(s),s)
        kind("pictures"); pick("sign"); pump(until=lambda:len(G.icons)>3,limit=20); shot(G,"games_pictures"); answers[:]=["part"]; G.use(); idle(w); ok("a picture for a part",w.pages["models"].panel.waiting.endswith(".png"),w.pages["models"].panel.waiting)
        got=publish.from_games(st.project); ok("all is named",len(got.get("Team Fortress 2",[]))==3,got)
    else:
        kind("animations"); e=pick("disco fever"); shot(G,"games_moves"); before=json.dumps(st.project["edits"]); G.sample(); idle(w); pump(.5); p=w.preview; ok("the open hero does it",p.playing and p.motion.count>30 and "Disco Fever" in p.title and json.dumps(st.project["edits"])==before,(p.title,p.motion and p.motion.count)); shot(w,"games_taunt")
        an=w.pages["animations"]; G.use(); idle(w); ok("waits for a click",an.waiting and w.page=="animations"); c=next(c for c in an.clips if c.endswith("hideout_stand_idle.vnmclip_c")); an.select(c); idle(w); pump(until=lambda:st.has("animation",c),limit=20); ok("and goes there",st.has("animation",c) and st.edit("animation",c)["taunt"]["title"]=="Disco Fever",st.edit("animation",c)); 
        pick("conga"); answers[:]=["here"]; G.use(); idle(w); ok("or to the open one","Conga" in st.edit("animation",c)["taunt"]["title"],st.edit("animation",c)["taunt"]["title"]); G.sample(); idle(w); G.close(); pump(.3); ok("quiet when closed",not w.preview.playing)
        w.open_games("characters"); kind("characters"); pick("heavy"); t=time.time(); pump(until=lambda:len([k for k in G.icons if k.startswith("characters")])>=3,limit=20); ok("pictures of people",time.time()-t<8,round(time.time()-t,1)); shot(G,"games_people"); G.use(); idle(w); pump(until=lambda:st.edit("model",w.hero["model"]).get("file"),limit=60); idle(w); pump(1); e=st.edit("model",w.hero["model"]); ok("a character as the body","Heavy" in e.get("file",""),e.get("file")); shot(w,"games_body")
        out=modkit.build_edit(w.game,e,lambda s:None); ok("and it can be built",w.hero["model"] in out,list(out)[:4])
    ok("no errors",not errors,errors)
