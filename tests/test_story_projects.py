"""Projects that must not get lost: late files and versions, failed saves, earlier states, passing a project on, other people's mods, Repair"""
from base import *
import json, copy, time, zipfile, numpy as np
from PIL import Image
import mod_library as L, repair, project_zip as Z, publish
from app import take_changes
PART=(sys.argv[1:] or ["window"])[0]
def fails(fn,word):
    try: fn(); return False
    except modkit.ModError as e: return word in str(e)
def pic(name,c=(200,30,30)): f=T/name; Image.new("RGB",(64,64),c).save(f); return f
def end(): ok("no errors",not errors,errors); print(f"{n_ok[0]} passed, {n_ok[1]} failed"); sys.stdout.flush(); os._exit(n_ok[1]>0)

if PART=="engine":
    g=core.SafeGame(); REAL=g.dir; G=T/"game"; A=G/"addons"; A.mkdir(parents=True); shutil.copy2(REAL/"steam.inf",G/"steam.inf"); (G/"gameinfo.gi").write_text("Game citadel/addons\n"); modkit.deadlock_running=lambda:False; L.manager_running=lambda:False; L._manager_names=lambda:{}
    hz=g.hero("Haze"); mh=next(iter(g.materials(hz["model"])))
    bin_=[]; ns=GENUINE
    def take(files): bin_.extend(p.name for p in files); binned(files)
    modkit.to_bin=take
    pack=lambda f,x,at=None: (modkit.build_mod.build_vpk_v2(x,(at or A)/f),(at or A)/f)[1]
    def note(name,pid,who=""): return {modkit.MARKER:json.dumps({"name":name,"project":pid,"author":who,"game":g.version()}).encode()}
    def split(f,files,at=None):
        """The same mod in two pieces: the index names the data file beside it"""
        import struct
        p=pack(f,files,at); off,idx=modkit.extract_abrams_skel.read_vpk_index(p); raw=p.read_bytes(); d=bytearray(raw[:off]); data=raw[off:]
        i=28
        while i<len(d)-1:
            j=d.find(struct.pack("<H",0x7FFF),i)
            if j<0: break
            if d[j+10:j+12]==b"\xff\xff": d[j:j+2]=struct.pack("<H",0)
            i=j+2
        p.write_bytes(bytes(d)); (p.with_name(p.name.replace("_dir.vpk","_000.vpk"))).write_bytes(data); return p
    g.__dict__["dir"]=G
    # mods of others made with the studio
    known("me","me2"); pack("pak50_dir.vpk",{**note("Ola's look","ola","Ola"),mh:b"o"}); split("pak51_dir.vpk",{**note("Kim's guns","kim"),"a/k.txt":b"kk"}); pack("pak52_dir.vpk",{**note("My old one","me2"),"a/m.txt":b"2"})
    before={p.name:p.read_bytes() for p in A.iterdir()}; me={"id":"me","name":"Mine","edits":[]}; v=pack("v.vpk",{**note("Mine","me"),"a/x.txt":b"1"},T)
    ok("three from the studio, one is mine",[(i["name"],i["mine"]) for i in modkit.installed_info(g)]==[("Ola's look",False),("Kim's guns",False),("My old one",True)],modkit.installed_info(g))
    ok("uninstall without mine takes nothing",ns["uninstall"](lambda s:0,g,only=me) is False and {p.name:p.read_bytes() for p in A.iterdir()}==before)
    ok("only my own are asked about",modkit.other_mods_of_ours(g,me)==["My old one"])
    (A/".dmm.json").write_text(json.dumps({"mods":{"7":{"enabled":True,"currentVpks":["pak52_dir.vpk"],"disabledVpks":[]}}}))
    to=ns["install"](v,lambda s:0,g,project=me); ok("replace: only mine goes, into the bin",to.name=="pak53_dir.vpk" and bin_==["pak52_dir.vpk"] and all((A/n).read_bytes()==before[n] for n in ("pak50_dir.vpk","pak51_dir.vpk","pak51_000.vpk")),(to.name,bin_,sorted(p.name for p in A.iterdir())))
    ok("the manager's list is left alone",json.loads((A/".dmm.json").read_text())["mods"]["7"]=={"enabled":True,"currentVpks":["pak52_dir.vpk"],"disabledVpks":[]})
    ok("uninstall takes mine",ns["uninstall"](lambda s:0,g,only=me) and not to.exists() and (A/"pak50_dir.vpk").exists())
    # the library
    M={m.name:m for m in L.scan(g)}; ok("who made it",M["Kim's guns"].files and not M["Kim's guns"].mine and M["Ola's look"].ours["author"]=="Ola",list(M))
    for p in A.glob("*.vpk"): p.unlink()
    for n,name in ((3,"C"),(5,"A"),(7,"X"),(9,"B")): pack(f"pak0{n}_dir.vpk",{**note(name,name),**({mh:name.encode()} if name!="X" else {"a/x.txt":b"x"})})
    pack("pak02_dir.vpk",{"a/zz.txt":b"1"}); pack("pak01_dir.vpk",{"a/zy.txt":b"1"})
    m=L.scan(g); by=lambda n:next(x for x in L.scan(g) if x.name==n); c=L.clashes(m); ok("the real winner of all",{(x.winner.name,x.loser.name) for x in c}=={("C","A"),("C","B")},[(x.winner.name,x.loser.name) for x in c])
    L.let_win(g,by("B"),by("C"),L.scan(g)); c=L.clashes(L.scan(g)); ok("wins over every other one",{x.winner.name for x in c}=={"B"} and [x.name for x in sorted(L.scan(g),key=lambda x:x.number) if x.name in "ABCX"]==["B","C","A","X"],[(x.name,x.number) for x in L.scan(g)])
    d=T/"dl"; d.mkdir(); s=split("big_dir.vpk",{"a/c.txt":b"cc","a/d.txt":b"ddd"},d); ok("a mod in pieces can be read",modkit.read_vpk(s)=={"a/c.txt":b"cc","a/d.txt":b"ddd"}); kept=modkit.keep_import(s); ok("and merged",modkit._build_vpk(g,{"file":kept},None)["a/d.txt"]==b"ddd",kept)
    z=T/"pieces.zip"
    with zipfile.ZipFile(z,"w") as q: [q.write(x,f"mods/{x.name}") for x in d.iterdir()]
    ok("also out of a zip",modkit.mods_in_zip(z)==["mods/big_dir.vpk"] and modkit.read_vpk(modkit.out_of_zip(z,"mods/big_dir.vpk"))["a/c.txt"]==b"cc")
    (d/"big_000.vpk").write_bytes(b"c"); n=len(list(A.iterdir())); ok("a cut-off piece is refused",fails(lambda:L.add(g,s),"cut off")); (d/"big_000.vpk").unlink(); ok("a missing one too",fails(lambda:L.add(g,s),"is missing") and len(list(A.iterdir()))==n)
    pack("Crunchy_Guns.vpk",{"a/q.txt":b"q"},T); L.add(g,T/"Crunchy_Guns.vpk"); ok("keeps the name of its file","Crunchy Guns" in [x.name for x in L.scan(g)],[x.name for x in L.scan(g)])
    # merged mods stay under my own changes
    f1=T/"mine.txt"; f1.write_bytes(b"mine"); under=pack("merged.vpk",{"cfg/x.txt":b"theirs","cfg/y.txt":b"y"},T)
    out=modkit.build_files(g,{**modkit.new_project("t"),"edits":[{"id":"1","type":"file","path":"cfg/x.txt","file":str(f1)},{"id":"2","type":"vpk","file":str(under)}]},lambda s:0); ok("mine is on top, whatever the order",out["cfg/x.txt"]==b"mine" and out["cfg/y.txt"]==b"y")
    out=modkit.build_files(g,{**modkit.new_project("t"),"publish":{"version":"1.4"},"edits":[{"id":"2","type":"vpk","file":str(under)}]},lambda s:0); ok("the version is in the mod",json.loads(out[modkit.MARKER])["version"]=="1.4" and publish.file_name({"name":"A","publish":{"version":"1.4"}})=="A 1.4")
    # Repair, after an update that moved an animation of many heroes' name
    clip=next(f for f in sorted(g.files) if f.startswith("models/heroes_wip/abrams/clips/") and sum(x.endswith("/"+Path(f).name) for x in g.files if x.startswith("models/heroes"))>3); old=clip.replace("/clips/","/clips_before/")
    snap=repair._snapshot("1"); modkit.save_bytes(snap,repair.gzip.compress("\n".join([*(f for f in g.files if f!=clip),old]).encode()))
    pr={"edits":[{"id":"1","type":"animation","path":old,"file":str(f1)},{"id":"2","type":"vpk","file":str(pack("m2.vpk",{old:b"clip",mh:b"1","cfg/own.txt":b"1"},T)),"label":"Kim"}]}
    B=repair.check(g,pr); ok("finds where it went",[b.moved for b in B if b.edit=="1"]==[clip],[(b.name,b.why,b.moved,b.moves) for b in B]); ok("looks inside the merged one",[b.moves for b in B if b.edit=="2"]==[{old:clip}]); repair.mend(pr,B); ok("both follow",pr["edits"][0]["path"]==clip and modkit._build_vpk(g,pr["edits"][1],None)[clip]==b"clip" and repair.check(g,pr)==[])
    g.__dict__.pop("_before_update"); snap.unlink(); repair.remember(g); ok("remembers this version",repair._snapshot(g.version()).exists())
    # programs that are not here
    b=T/"x.blend"; b.write_bytes(b"BLENDER-"+os.urandom(40)); g.__dict__["blender"]=""; ok("says before the build what is needed",[n for _e,n in modkit.lacking(g,{"edits":[{"id":"1","type":"animation","path":clip,"file":str(b)},{"id":"2","type":"image","path":"a","file":str(b)}]})]==["Blender"])
    end()

w=make(); idle(w); st=w.studio; g=w.game; hz=g.hero("Haze"); mh=next(iter(g.materials(hz["model"]))); ab=g.hero("Abrams"); ma=next(iter(g.materials(ab["model"])))
def edit(path,kept,h=hz): return {"type":"material","path":path,"hero":h["id"],"label":"x","textures":{"TextureColor":kept}}
# a file that is still being read
def slow(name,store):
    gate=[False]
    def work():
        while not gate[0]: time.sleep(.01)
        return modkit.keep_import(pic(name))
    w.jobs.run(("import",name),work,store,busy="Reading"); return gate
w._start_new("Two looks"); st.put({"type":"material","path":ma,"hero":ab["id"],"label":"a","color":{"hue":10}})
gate=slow("late.png",lambda k:st.put(edit(mh,k))); st.add_version("Night"); first=st.versions[0]["id"]; gate[0]=True; idle(w)
inn=lambda v:[e["path"] for e in (st.edits if st.project["version_id"]==v else next(x for x in st.versions if x["id"]==v)["edits"])]
ok("lands in the version it was picked in",mh in inn(first) and mh not in inn(st.versions[1]["id"]) and st.project["version_id"]==st.versions[1]["id"],w._said); ok("and says so","First version" in w._said and "late.png" in w._said,w._said)
gate=slow("gone.png",lambda k:st.put(edit(mh,k))); st.remove_version(); gate[0]=True; idle(w); ok("a deleted version: said",mh in [e["path"] for e in st.edits] and "deleted" in w._said and "late" in str(st.edits) and "gone" not in str(st.edits),w._said)
st.add_version("Third"); gate=slow("other.png",lambda k:st.put(edit(mh,k))); st.save(); w._start_new("Another"); gate[0]=True; idle(w); ok("another mod: not in it, and said",not st.edits and "other.png was not used" in w._said,w._said)
# every version at once, one undo each
w._start_new("Same hat"); st.put({"type":"vpk","file":"a.vpk","label":"H"}); st.add_version("B"); n=st.change_everywhere(lambda e:{**e,"file":"b.vpk"} if e.get("file")=="a.vpk" else None); st.touch("vpk"); ok("changes every version",n==2 and "a.vpk" not in json.dumps(st.project)); st.undo(); ok("undo here",st.edits[0]["file"]=="a.vpk"); st.redo()
# a corrected version of a merged mod
w._start_new("Merged"); mk=lambda f,x,pid="kim",name="Kim's":(modkit.build_mod.build_vpk_v2({modkit.MARKER:json.dumps({"name":name,"project":pid}).encode(),"a/x.txt":x},T/f),T/f)[1]
p=w.pages["files"]; p.add(str(mk("k1.vpk",b"1"))); idle(w); st.put(edit(ma,modkit.keep_import(pic("own.png")),ab)); answers[:]=["new"]; p.add(str(mk("k2.vpk",b"2"))); idle(w); ok("the new version goes in its place","A new version?"==asked[-1][0] and [e["type"] for e in st.edits]==["vpk","material"] and "k2" in st.edits[0]["file"],[e.get("file") for e in st.edits]); p.add(str(T/"k2.vpk")); idle(w); ok("the same again: once",len(st.edits)==2 and "already" in w._said)
# saving
real=modkit.save_project; core.RETRY=300; errors.clear(); full=[True]
def save(*a):
    if full[0]: raise OSError(28,"No space left on device")
    return real(*a)
modkit.save_project=save; st.touch("-"); pump(2.2); ok("a failed save is said once",len(errors)==1 and w.lbl_saved.text()=="Not saved",(len(errors),w.lbl_saved.text())); full[0]=False; ok("and tried again by itself",pump(until=lambda:not st.dirty,limit=3) and w.lbl_saved.text()=="Saved" and st.path.exists(),w.lbl_saved.text()); modkit.save_project=real; errors.clear()
# a damaged file
path=st.path; modkit.COPY_EVERY=-1; st.rename("Merged two"); st.save(); ok("a copy goes along with a new name",len(modkit.project_copies(st.path))>=1,len(modkit.project_copies(st.path))); path=st.path
for i in range(8): time.sleep(.01); st.touch("-"); st.save(); modkit.COPY_EVERY=-1
ok("only a few copies",1<=len(modkit._copy_files(path))<=modkit.COPIES,len(modkit._copy_files(path))); path.write_text("{ damaged"); core.remember(path); told.clear(); answers[:]=[]; seen=len(asked)
w._start_new("Empty"); w._not_opened(path,"It is damaged."); ok("offers the copies",asked[-1][2][0][1].startswith("Open the copy from")); answers[:]=[asked[-1][2][0][0]]; w.load(path); ok("opens one",st.path==path and len(st.edits)==2 and path.with_name(path.name+".damaged").exists()); st.save(); ok("and the file is whole again",modkit.load_project(path)["name"]==st.project["name"])
core.LAST_PROJECT.write_text(str(T/"old pc"/modkit.PROJECTS.name/path.name),encoding="utf-8"); w._open_last(); ok("a moved studio finds the last mod",st.path==path)
# sharing over an older zip
old=T/"share.zip"; old.write_bytes(b"good"); v=T/"some.vpk"; v.write_bytes(b"v"*1000); rz=zipfile.ZipFile.write; zipfile.ZipFile.write=lambda *a,**k:(_ for _ in ()).throw(OSError(28,"full")); ok("a full disk leaves the old zip",fails(lambda:w._pack(v,old,st.project,g),"left as it was") and old.read_bytes()==b"good" and not list(T.glob("*.tmp"))); zipfile.ZipFile.write=rz
# passing the project on
w._start_new("Shared"); tex=modkit.keep_import(pic("coat.png",(1,2,3))); st.put(edit(mh,tex)); st.add_version("Red"); red=modkit.keep_import(pic("red.png",(9,2,3))); st.put(edit(ma,red,ab)); st.project["include_taunts"]=True; st.save(); mine=copy.deepcopy(st.project); zf=T/"shared project.zip"; ok("nothing is missing from it",Z.write(st.project,zf)==[] and Z.is_one(zf)); names=zipfile.ZipFile(zf).namelist(); ok("all files of all versions",sum("coat" in n or "red" in n for n in names)==2,names)
w._start_new("Elsewhere"); pt=modkit.PROJECTS/"Shared.json"; pt.unlink()
for f in (tex,red): modkit.import_path(f).unlink()
m=p2.load_manifest(); m["taunts"]=m["taunts"][:1]; p2.save_manifest(m); answers[:]=["go"]; w.load(zf); idle(w); ok("opens on the other computer",st.project["name"]=="Shared" and st.path==pt and st.project["edits"]==mine["edits"] and modkit.import_path(tex).exists() and modkit.import_path(red).exists() and Z.missing(st.project)==[],w._said); ok("its taunt came along",len(p2.load_manifest()["taunts"])==2); st.save()
answers[:]=["own"]; w.load(zf); idle(w); ok("a copy beside mine is a mod of its own",st.project["id"]!=mine["id"] and st.path.stem=="Shared 2",(st.path,asked[-1][0])); st.save()
# files that are missing are told at once
keep=T/"stick"; keep.mkdir(); shutil.move(modkit.import_path(red),keep/Path(red).name); core.pick_folder=lambda *_a:str(keep); answers[:]=["find"]; w.load(pt); idle(w); ok("asks for the folder and finds them","Files are missing"==asked[-1][0] and Path(red).name in asked[-1][1] and modkit.import_path(red).exists(),asked[-1][:2])
# two files of one mod
shutil.copy2(pt,modkit.PROJECTS/"Kim's copy.json"); answers[:]=["own"]; w.load(modkit.PROJECTS/"Kim's copy.json"); st.save(); ok("a copy can become its own mod",asked[-1][0]=="Two copies of one mod" and len(modkit.project_files()[mine["id"]])==1)
# changes of two people
w._start_new("Mine"); st.put({"type":"material","path":mh,"hero":hz["id"],"label":"Haze: Coat","color":{"hue":5}}); st.put({"type":"model","path":hz["model"],"hero":hz["id"],"label":"Haze","parts":[{"id":"h1","name":"Hat","sel":{"a|b":1},"move":[1,0,0]}]})
th={**modkit.new_project("Kim"),"edits":[{"id":"1","on":True,"type":"material","path":mh,"hero":hz["id"],"label":"Haze: Coat","color":{"hue":99}},{"id":"2","on":True,"type":"material","path":ma,"hero":ab["id"],"label":"Abrams: Head","color":{"hue":7}},{"id":"3","on":True,"type":"model","path":hz["model"],"hero":hz["id"],"label":"Haze","parts":[{"id":"g1","name":"Glasses","sel":{"a|b":1},"move":[1,0,0]}]}]}
kf=T/"kim.json"; kf.write_text(json.dumps(th)); D=take_changes.TakeChanges
def answer(self):
    self.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); self.show(); shot(self,"take_changes"); ok("three differences, two in both",len(self.rows)==3 and sum(m is not None for _e,m,_p in self.rows)==2); return 1
D.exec=answer; take_changes.take_from(w,kf); idle(w); E={e["path"]:e for e in st.edits}
ok("mine is kept, theirs added, parts joined",E[mh]["color"]["hue"]==5 and E[ma]["color"]["hue"]==7 and [p["id"] for p in E[hz["model"]]["parts"]]==["h1","g1"],E.keys()); st.undo(); ok("undone in one step",ma not in [e["path"] for e in st.edits])
# clearing
lone=modkit.keep_import(pic("lonely.png",(7,7,7))); f=modkit.import_path(lone); os.utime(f,(1,1)); os.utime(modkit.import_path(tex),(1,1)); u=[p.name for p,_n in Z.unused(st.texts())]; ok("only what nobody uses",f.name in u and Path(tex).name not in u,u)
from app.start_window import StartWindow
s=StartWindow(w); i=next(i for i in range(s.recent.count()) if s.recent.item(i).text()=="Shared 2"); s.recent.setCurrentRow(i); answers[:]=["go"]; s._bin(); ok("an old project goes to the bin",not (modkit.PROJECTS/"Shared 2.json").exists() and "Shared 2" not in [s.recent.item(i).text() for i in range(s.recent.count())]); s.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); s.show(); shot(s,"start")
# a hat and a part's model that are ready only after something else was opened
w._start_new("Late hat"); w.pick_hero(hz["id"]); w.show_page("models"); pn=w.pages["models"].panel; pump(until=lambda:pn.look is not None and pn.look.hero["id"]==hz["id"],limit=60); idle(w)
gate=[False]; hat=modkit.keep_import(HAT)
def late(go):
    while not gate[0]: time.sleep(.01)
    return go
take=lambda:late({"file":hat,"spot":"hat"}); pn.wear("Slow hat",take); w.pick_hero(ab["id"]); pump(until=lambda:pn.look is not None and pn.look.hero["id"]==ab["id"],limit=5); gate[0]=True; idle(w); pump(until=lambda:pn.look is not None and pn.look.hero["id"]==ab["id"],limit=60); idle(w)
E={e["path"]:e for e in st.edits if e["type"]=="model"}; ok("the hat is on the hero it was for",[p["name"] for p in E.get(hz["model"],{}).get("parts",[])]==["Slow hat"] and ab["model"] not in E and "Haze" in w._said,(w._said,list(E))); ok("its label too",E[hz["model"]]["hero"]==hz["id"])
gate[0]=False; w.pick_hero(hz["id"]); pump(until=lambda:pn.look is not None and pn.look.hero["id"]==hz["id"],limit=60); idle(w); st.add_version("Two"); one,two=(v["id"] for v in st.versions); pn.wear("Second hat",take); w.pick_hero(ab["id"]); st.open_version(one); gate[0]=True; idle(w); names=lambda es:[p["name"] for e in es if e["type"]=="model" for p in e["parts"]]
V=lambda v:names(st.edits if st.project["version_id"]==v else next(x for x in st.versions if x["id"]==v)["edits"]); ok("into its version, though another version and hero are open",V(one)==["Slow hat"] and V(two)==["Slow hat","Second hat"] and st.project["version_id"]==one and "Second hat" in w._said,(V(one),V(two),w._said))
sel=dict(pn.sel or {}); part={"id":"zz","name":"Coat","sel":{"a|b":1},"model":{"file":hat}}; pn._beside(hz,part); pn._beside(hz,{**part,"name":"Coat 2","hide":None}); L=[p for e in st.edits if e["type"]=="model" for p in e["parts"] if p["id"]=="zz"]; ok("the same part is changed, not doubled",len(L)==1 and L[0]["name"]=="Coat 2" and "hide" not in L[0])
# building without Blender
w._start_new("Walk"); b=T/"walk.blend"; b.write_bytes(b"BLENDER-"+os.urandom(64)); clip=next(iter(g.clips(hz)))["path"] if isinstance(next(iter(g.clips(hz))),dict) else next(iter(g.clips(hz))); g.__dict__["blender"]=""; runs=[]; w._run_build=lambda *a:runs.append(a); st.put({"type":"animation","path":clip,"hero":hz["id"],"label":"Haze: Walk","file":modkit.keep_import(b)}); answers[:]=["without"]; w.build("build"); idle(w); ok("asked before the build","Blender is needed"==asked[-1][0] and runs and not any(e["type"]=="animation" for e in runs[0][1]["edits"]) and any(e["type"]=="animation" for e in st.edits),asked[-1])
# after closing
st.save(); w.close(); w.jobs.run("late",lambda:1,lambda _r:None); w._check_installed(); ok("late events after closing do no harm",True); end()
