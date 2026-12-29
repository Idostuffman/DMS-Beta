"""The Mod Library, against a made-up mod folder: reading, switching, who wins, Deadlock Mod Manager's names, repairs, several own mods"""
from base import *
import json, copy
import mod_library as L, repair
w=make((1280,800)); idle(w); g=w.game; REAL=g.dir; before=sorted((p.name,p.stat().st_size,p.stat().st_mtime) for p in (REAL/"addons").iterdir())
G=T/"game"; A=G/"addons"; A.mkdir(parents=True); shutil.copy2(REAL/"steam.inf",G/"steam.inf"); (G/"gameinfo.gi").write_text("Game citadel/addons\n"); g.dir=G; _x=modkit.extract_abrams_skel.extract_vpk_entry; modkit.extract_abrams_skel.extract_vpk_entry=lambda d,*a:_x(REAL if d==G else d,*a)  # game files still come from the game
modkit.deadlock_running=lambda:run[0]; run=[False]; names={"111":"Fancy Haze"}; L._manager_names=lambda:names
haze,abrams=g.hero("Haze"),g.hero("Abrams"); mh=next(iter(g.materials(haze["model"]))); ma=next(iter(g.materials(abrams["model"])))
def pack(file,files): modkit.build_mod.build_vpk_v2(files,A/file)
def note(name,pid,ver=None): return {modkit.MARKER:json.dumps({"name":name,"project":pid,"game":ver or g.version()}).encode()}
def reset():
    for p in A.iterdir(): p.unlink()
    pack("pak01_dir.vpk",{mh:b"one","sounds/x/haze_shot.vsnd_c":b"s"}); pack("pak03_dir.vpk",{mh:b"two",ma:b"a"}); pack("pak51-pretty-abrams-6aa60_dir.vpk",{ma:b"b"}); pack("pak50_dir.vpk",{**note("My look","p1"),"cfg/a.txt":b"1"})
    (A/".dmm.json").write_text(json.dumps({"version":3,"mods":{"111":{"enabled":True,"order":None,"currentVpks":["pak01_dir.vpk"],"disabledVpks":[]},"other":{"enabled":False,"currentVpks":[],"disabledVpks":["zz_dir.vpk"]}}}))
    (A/"replays").write_bytes(b"") 
files=lambda: sorted(p.name for p in A.glob("*.vpk")); by=lambda n: next(m for m in L.scan(g) if m.name==n); LIST=lambda: (A/".dmm.json").read_bytes()
def fails(fn,word):
    try: fn(); return False
    except modkit.ModError as e: return word in str(e)
reset(); dmm.installed=lambda:Path("dmm.exe"); M=L.scan(g); dmm.installed=lambda:None; ok("its names stay when the manager is gone",[m.name for m in L.scan(g)]==[m.name for m in M]); M=L.scan(g); LIST0=LIST()
ok("reads all",[(m.name,m.on,m.number) for m in M][:3]==[("Fancy Haze",True,1),(M[1].name,True,3),("My look",True,50)] and M[3].name=="Pretty abrams" and not M[3].on,[(m.name,m.on) for m in M])
ok("knows the heroes",M[0].heroes==["hero_haze"] and set(M[1].heroes)=={"hero_haze","hero_atlas"} and M[0].kinds[0] in("skins","sounds"),(M[0].heroes,M[1].heroes,M[1].name))
c=L.clashes(M); ok("one clash",len(c)==1 and c[0].winner.name=="Fancy Haze" and c[0].files==[mh],c and L.in_words(c[0].files,g)); ok("in words",L.in_words([mh],g)=="skins of Haze",L.in_words([mh],g))
pack("pak04_dir.vpk",{mh:b"one"}); ok("the same file twice is no clash",len([x for x in L.clashes(L.scan(g)) if x.loser.number==4 and x.winner.number==1])==0); (A/"pak04_dir.vpk").unlink()
# winner
L.let_win(g,M[1],M[0]); N=L.scan(g); ok("trades places",[m.name for m in N][1]=="Fancy Haze" and L.clashes(N)[0].loser.name=="Fancy Haze" and files()==["pak01_dir.vpk","pak03_dir.vpk","pak50_dir.vpk","pak51-pretty-abrams-6aa60_dir.vpk"]);
# switching
n=L.switch(g,by("Fancy Haze"),False); ok("off",n=="off_pak03_dir.vpk" and n in files(),n)
ok("on again, same place",L.switch(g,by("Fancy Haze"),True)=="pak03_dir.vpk"); ok("the manager's list is only read",LIST()==LIST0)
L.switch(g,by("My look"),False); ok("own one off",'off_pak50_dir.vpk' in files() and by("My look").ours is not None and not by("My look").on and modkit.installed(g)==[]); pack("pak50_dir.vpk",{"a/b.txt":b"1"}); ok("place taken: another one",L.switch(g,by("My look"),True)=="pak02_dir.vpk",files())
run[0]=True; ok("not while the game runs",fails(lambda:L.switch(g,by("My look"),False),"Deadlock is running")); run[0]=False;
# in pieces, and a failure half-way
reset(); (A/"pak03_000.vpk").write_bytes(b"x"); L.let_win(g,by(M[1].name),by("Fancy Haze")); ok("pieces move along",files()[:3]==["pak01_000.vpk","pak01_dir.vpk","pak03_dir.vpk"],files())
reset(); was={p.name:p.read_bytes() for p in A.iterdir()}; f=open(A/"pak03_dir.vpk","rb"); m=L.scan(g); ok("a locked file is told",fails(lambda:L.let_win(g,m[1],m[0]),"could not be changed")); f.close(); ok("and nothing has changed",{p.name:p.read_bytes() for p in A.iterdir()}==was,files())
# adding
d=T/"dl"; d.mkdir(); modkit.build_mod.build_vpk_v2({"a/c.txt":b"1"},d/"cool.vpk"); (d/"bad.vpk").write_bytes(b"nope"*9); (d/"big_dir.vpk").write_bytes((d/"cool.vpk").read_bytes()); (d/"big_000.vpk").write_bytes(b"z"); (d/"cut.vpk").write_bytes((d/"cool.vpk").read_bytes()[:33])
ok("adds",L.add(g,d/"cool.vpk")=="pak02_dir.vpk" and "pak02_dir.vpk" in files()); ok("adds one in pieces",L.add(g,d/"big_dir.vpk")=="pak04_dir.vpk" and (A/"pak04_000.vpk").read_bytes()==b"z")
ok("says what is wrong",fails(lambda:L.add(g,d/"bad.vpk"),"not a mod") and fails(lambda:L.add(g,d/"big_000.vpk"),"only one piece") and fails(lambda:L.add(g,d/"cut.vpk"),"cut off") and not list(A.glob("*.moving")))
(A/"pak09_dir.vpk").write_bytes(b"junk"); x=next(m for m in L.scan(g) if m.number==9); ok("a damaged one does not stop the rest",x.broken and len(L.scan(g))>5,x.broken)
# after an update
reset(); L.scan(g); ok("nothing changed yet",not any(m.changed for m in L.scan(g))); van=dict(L._vanilla(g)); k=next(iter(L._VANILLA)); (G/"steam.inf").write_text((G/"steam.inf").read_text().replace("ClientVersion=","ClientVersion=9")); L._VANILLA.clear(); L._VANILLA[f"{g.pak}{g.version()}"]={**van,mh:1}
ok("an update is noticed",by("Fancy Haze").changed==[mh] and not by("Pretty abrams").changed and by("My look").ours["old"],by("Fancy Haze").changed)
# several own mods
shutil.copy2(REAL/"steam.inf",G/"steam.inf"); L._VANILLA.clear()
ns=GENUINE; known("p1","p2")  # base.py forbids the real ones
P=lambda n,i:{"name":n,"id":i,"edits":[]}; v=T/"v.vpk"; modkit.build_mod.build_vpk_v2({**note("Second","p2"),"cfg/a.txt":b"2"},v)
for s in (modkit.build_mod.DIST_DIR/"abrams_taunts.cfg",): ok("no old taunt file here",not s.exists())
ok("both stay",ns["install"](v,lambda s:0,g,keep=P("Second","p2")).name=="pak51_dir.vpk" and (A/"pak50_dir.vpk").exists()); ok("again: over its own",ns["install"](v,lambda s:0,g,keep=P("Second","p2")).name=="pak51_dir.vpk" and len(modkit.installed(g))==2)
ok("they know of each other",modkit.lives_beside(g,P("Second","p2")) and not modkit.lives_beside(g,P("Third","p3"))); ok("a clash of own mods",modkit.conflicts(g,{"cfg/a.txt"},P("Second","p2"))=={"pak50_dir.vpk":["cfg/a.txt"]} and modkit.conflicts(g,{"cfg/a.txt"})=={})
ok("only this one goes",ns["uninstall"](lambda s:0,g,only=P("Second","p2")) and [p.name for p in modkit.installed(g)]==["pak50_dir.vpk"]); ns["install"](v,lambda s:0,g,keep=P("Second","p2")); ns["install"](v,lambda s:0,g); ok("or takes the place of all",[p.name for p in modkit.installed(g)]==["pak50_dir.vpk"] and by("Second"))
# repair
q={"id":"p1","name":"x","edits":[{"id":"1","type":"material","path":mh,"color":{"hue":3}},{"id":"2","type":"material","path":"models/heroes_old/"+Path(mh).name,"color":{"hue":3}},{"id":"3","type":"material","path":"models/gone/none_such.vmat_c","color":{"hue":3}},{"id":"4","type":"image","path":haze["images"][0],"file":"imports/none.png"},{"id":"5","type":"model","path":"models/gone.vmdl_c","on":False,"hide":["a"]},{"id":"6","type":"soundevent","path":"a#b#c","sounds":[],"mute":True},{"id":"7","type":"effect","path":"hero_nobody/x","color":{"hue":3}},{"id":"8","type":"effect","path":"hero_haze/*","color":{"hue":3}}]}
B=repair.check(g,q); ok("finds what broke",[b.edit for b in B]==["2","3","4","6","7"] and B[0].moved==mh and "none.png" in B[2].why,[(b.edit,b.why,b.moved) for b in B])
q["edits"].pop(0); good,off=repair.mend(q,B); ok("mends",len(good)==1 and q["edits"][0]["path"]==mh and [e["id"] for e in q["edits"] if not e.get("on",True)]==["3","4","5","6","7"] and repair.check(g,q)==[])
# the window
reset(); w.open_library(); w.library.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); W=w.library; idle(w); pump(.3); ok("shows them",len(W.cards)==4 and W.lbl_top.text()=="3 of 4 mods are on" and W.boxes["pak01_dir.vpk"].isChecked(),W.lbl_top.text()); shot(W,"library")
W.boxes["pak01_dir.vpk"].click(); idle(w); pump(.2); idle(w); ok("a click switches it off","off_pak01_dir.vpk" in files() and not W.clashes and not W.boxes["off_pak01_dir.vpk"].isChecked(),files())
run[0]=True; W.boxes["off_pak01_dir.vpk"].click(); idle(w); pump(.2); idle(w); ok("an error puts the tick back",errors and not W.boxes["off_pak01_dir.vpk"].isChecked()); errors.clear(); run[0]=False
W.boxes["off_pak01_dir.vpk"].click(); idle(w); pump(.2); idle(w); from PySide6.QtWidgets import QPushButton
b=next(b for b in W.findChildren(QPushButton) if b.isVisible() and b.text().startswith("Show ")); b.click(); idle(w); pump(.2); idle(w); ok("the other one wins",W.clashes[0].loser.name=="Fancy Haze")
W.ed_find.setText("abrams"); pump(.1); ok("search",not W.cards["pak50_dir.vpk"].isVisible() and W.cards["pak51-pretty-abrams-6aa60_dir.vpk"].isVisible()); W.ed_find.clear()
m=next(m for m in W.mods if not m.on); W._delete(m); ok("asks before deleting",asked[-1][0].startswith("Delete") and m.file.exists())
# repair from the main window
st=w.studio; st.put({"type":"material","path":mh,"hero":haze["id"],"color":{"hue":9},"label":"Haze: Coat"}); st.edits.append({"id":"zz","type":"material","path":"models/gone/none_such.vmat_c","hero":haze["id"],"color":{"hue":3},"label":"Haze: Hat","on":True}); st.touch("-")
builds=[]; w.build=lambda a,test=None:builds.append(a); answers[:]=["go"]; w.repair(); idle(w); ok("repairs and installs","Haze: Hat" in asked[-1][1] and builds==["install"] and [e["on"] for e in st.edits]==[True,False],asked[-1]); w.undo(); ok("undo",[e["on"] for e in st.edits]==[True,True])
answers[:]=[""]; w.repair(); idle(w); ok("cancel changes nothing",len(builds)==1 and all(e["on"] for e in st.edits)); del w.build
# the question about both
asked.clear(); seen=[]; w._run_build=lambda *a:seen.append(a); answers[:]=["keep","go"]; st.remove(st.edits[1]); w.build("install"); idle(w); ok("asks to keep both",asked and asked[0][2][0][0]=="keep" and '"My look"' in asked[0][1] and seen and seen[-1][-1] is True,(asked[:1],len(seen)))
answers[:]=["go","go"]; w.build("install"); idle(w); ok("or replace",len(seen)==2 and seen[-1][-1] is False)
ok("the real mod folder is untouched",before==sorted((p.name,p.stat().st_size,p.stat().st_mtime) for p in (REAL/"addons").iterdir()))
ok("no errors",not errors,errors); W.close(); w.close(); print(f"{n_ok[0]} passed, {n_ok[1]} failed"); sys.stdout.flush(); os._exit(n_ok[1]>0)
