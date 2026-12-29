"""Deadlock Mod Manager: names, the zip and its check, folders with several mods, and that nothing is written where it looks after the mods"""
from base import *
import copy, json, zipfile
import mod_library as L, publish, sandbox
from app import dmm_window as dw, mod_window_build as mb
real=modkit; HERE=T/"dmm"/dmm.EXE; HERE.parent.mkdir(); HERE.write_bytes(b"x"); on=lambda yes:setattr(dmm,"installed",lambda:HERE if yes else None)
on(True); w=make((1100,640)); idle(w); shot(w,"main_window"); on(False); g=w.game; REAL=g.dir; state=lambda d:sorted((p.name,p.stat().st_size,p.stat().st_mtime) for p in d.iterdir()); before=state(REAL/"addons")
H,W=g.hero("Haze"),g.hero("Warden"); mh=g.materials(H["model"])[0]; mw_=g.materials(W["model"])[0]
def stops(fn,word):
    try: fn(); return False
    except modkit.ModError as e: return word in str(e)
def pack(file,files): file.parent.mkdir(parents=True,exist_ok=True); modkit.build_mod.build_vpk_v2(files,file); return file
note=lambda n,pid="p1":{modkit.MARKER:json.dumps({"name":n,"project":pid,"game":g.version()}).encode()}
states=lambda pts:[p.state for p in pts if p.state!="open"]; has=lambda pts,st,word:any(p.state==st and word in p.text+p.fix for p in pts)
# names
N=dmm.vpk_name; ok("clear names",N("Haze: Red Coat!")=="haze_red_coat_dir.vpk" and N("Größe & Ärger")=="grosse_arger_dir.vpk" and N("pak07")=="mod_pak07_dir.vpk" and N("x_dir")=="x_dir.vpk",[N("Haze: Red Coat!"),N("Größe & Ärger"),N("pak07"),N("x_dir")])
ok("letters that can't be written",N("ミナ").startswith("mod_") and N("ミナ")!=N("ヘイズ") and N("ミナ")==N("ミナ") and N("")=="mod_dir.vpk",N("ミナ")); ok("no name twice",dmm.vpk_names(["A b","a B","a-b"])==["a_b_dir.vpk","a_b_2_dir.vpk","a_b_3_dir.vpk"])
names=[h["name"] for h in g.heroes()]; ok("heroes in a title",dmm.named_heroes("Haze Red Coat",names)==["Haze"] and dmm.named_heroes("Hazel eyes",names)==[] and dmm.named_heroes("warden and Haze",names)==["Warden","Haze"] and dmm.named_heroes("Mo & Krill gold",names)==["Mo & Krill"],dmm.named_heroes("Mo & Krill gold",names))
# the check: one mod, versions, pieces, odd titles
a=pack(T/"a.vpk",{mh:b"new",**note("Haze Red")}); b=pack(T/"b.vpk",{mh:b"blue",**note("Haze Blue")}); Z=T/"z.zip"
P=dmm.check(dmm.write_zip(Z,[(a,"haze_red_dir.vpk")]),g,"Haze Red",["Haze"]); ok("one mod is ready",dmm.ready(P) and "note" not in states(P),[(p.state,p.text) for p in P]); ok("only the mod is in it",zipfile.ZipFile(Z).namelist()==["haze_red_dir.vpk"])
P=dmm.check(dmm.write_zip(Z,[(a,"haze_red_dir.vpk"),(b,"haze_blue_dir.vpk")]),g,"Haze: Größe ✨ & <3",["Haze"]); ok("versions, and odd letters in the title",dmm.ready(P) and "both mod files" in P[0].text,[(p.state,p.text) for p in P]); ok("one name twice is refused",stops(lambda:dmm.write_zip(Z,[(a,"x_dir.vpk"),(b,"X_dir.vpk")]),"same name"))
ok("no hero",has(dmm.check(Z,g,"Red Coat",["Haze"]),"fix","names no hero")); ok("two heroes",has(dmm.check(Z,g,"Haze and Warden",["Haze","Warden"]),"fix","names 2 heroes")); ok("the wrong hero",has(dmm.check(Z,g,"Warden Red",["Haze"]),"fix","but the mod changes Haze")); ok("another spelling",has(dmm.check(Z,g,"haze red",["Haze"]),"fix","written differently")); ok("a mod for nobody needs no hero",dmm.ready(dmm.check(Z,g,"Quiet Menu",[])))
# in pieces: made by hand, as this studio never splits
import struct
def split(d,stem,files):
    tree=b"";data=b""
    for f,c in files.items():
        fo,_,n=f.rpartition("/"); n,e=n.rsplit(".",1); tree+=e.encode()+b"\0"+fo.encode()+b"\0"+n.encode()+b"\0"+struct.pack("<IHHIIH",zlib.crc32(c),0,0,len(data),len(c),0xffff)+b"\0\0"; data+=c
    tree+=b"\0"; (d/f"{stem}_dir.vpk").write_bytes(struct.pack("<IIIIIII",0x55AA1234,2,len(tree),0,0,0,0)+tree); (d/f"{stem}_000.vpk").write_bytes(data); return d/f"{stem}_dir.vpk"
import zlib; s=split(T,"big",{mh:b"in a piece"}); P=dmm.check(dmm.write_zip(Z,[(s,"haze_big_dir.vpk")]),g,"Haze Big",["Haze"]); ok("a mod in pieces, all of them",dmm.ready(P) and sorted(zipfile.ZipFile(Z).namelist())==["haze_big_000.vpk","haze_big_dir.vpk"],[(p.state,p.text) for p in P])
def zipped(**f):
    with zipfile.ZipFile(Z,"w") as z: [z.writestr(k.replace("__","."),v) for k,v in f.items()]
    return Z
A=a.read_bytes(); ok("a piece is missing",has(dmm.check(zipped(x_dir__vpk=s.read_bytes()),g),"fix","missing")); ok("a lone piece",has(dmm.check(zipped(x_000__vpk=b"1"),g),"fix","no _dir.vpk")); ok("a wrong name",has(dmm.check(zipped(cool__vpk=A),g),"fix","must end in _dir.vpk")); ok("cut off",not dmm.ready(dmm.check(zipped(x_dir__vpk=A[:40]),g)))
i=A.rindex(b"new"); ok("damaged data",has(dmm.check(zipped(x_dir__vpk=A[:i]+b"nEw"+A[i+3:]),g),"fix","damaged")); Z.write_bytes(b"PK nope"); ok("no zip at all",has(dmm.check(Z,g),"fix","can't be opened")); ok("an empty zip",has(dmm.check(zipped(readme__txt="x"),g),"fix","no mod file"))
with zipfile.ZipFile(Z,"w") as z: z.writestr("one/x_dir.vpk",A); z.writestr("two/x_dir.vpk",b.read_bytes())
ok("one name in two folders",has(dmm.check(Z,g),"fix","same name")); (T/"c.vpk").unlink(missing_ok=True); c=pack(T/"c.vpk",{mh:b"1","models/x/coat.blend":b"b","materials/a.vmat":b"m"}); P=dmm.check(dmm.write_zip(Z,[(c,"c_dir.vpk")]),g); ok("sources are found",has(P,"fix","coat.blend") and has(P,"fix","a.vmat"))
van=g.read(mh); c=pack(T/"c.vpk",{mh:van,mw_:b"mine","materials/dms/new.vtex_c":b"t"}); P=dmm.check(dmm.write_zip(Z,[(c,"c_dir.vpk")]),g); ok("unchanged and new files are pointed out",dmm.ready(P) and has(P,"note","the same as in Deadlock") and has(P,"note","1 file in it replaces nothing"),[(p.state,p.text) for p in P])
c=pack(T/"c.vpk",{"materials/dms/new.vtex_c":b"t","panorama/images/heroes/gone_card_psd.vtex_c":b"t"}); P=dmm.check(dmm.write_zip(Z,[(c,"c_dir.vpk")]),g); ok("a mod that does nothing, and a name that is gone",has(P,"fix","replaces nothing in Deadlock") and has(P,"fix","gone_card"))
# several mods at once
F=T/"folder äö"; dmm.write_folder(F,[{"name":"Haze Red","vpks":[(a,"haze_red_dir.vpk"),(b,"haze_blue_dir.vpk")],"author":"Me","hero":"Haze","category":"Skins","description":""},{"name":"Größe ✨","vpks":[(b,"x_dir.vpk")]}]); D=json.loads((F/"mod-interchange.json").read_text(encoding="utf-8")); m=D["mods"][0]
import hashlib; ok("the list, as the format wants it",(D["format"],D["version"],D["contents"])==("deadlock-mod-interchange",1,["mods"]) and m["key"]=="local:sha256:"+hashlib.sha256(A).hexdigest() and m["origin"]=={"provider":"local","localId":"sha256:"+hashlib.sha256(A).hexdigest()} and [f["selected"] for f in m["files"]]==[True,False] and m["files"][0]["size"]==len(A) and m["files"][0]["path"]=="files/000-haze_red/haze_red_dir.vpk" and "description" not in m and [x["order"] for x in D["mods"]]==[0,1],m)
ok("nothing wrong with it",dmm.check_folder(F)==[]); ok("not into a full folder",stops(lambda:dmm.write_folder(F,[]),"not empty")); (F/m["files"][0]["path"]).write_bytes(b"x"); ok("a changed file is noticed","not the file" in dmm.check_folder(F)[0]); D["mods"][1]["files"][0]["path"]="../x_dir.vpk"; D["mods"][1]["key"]=m["key"]; (F/"mod-interchange.json").write_text(json.dumps(D)); ok("bad paths and keys",any("not allowed" in x for x in dmm.check_folder(F)) and any("twice" in x for x in dmm.check_folder(F))); D["version"]=2; (F/"mod-interchange.json").write_text(json.dumps(D)); ok("another version",len(dmm.check_folder(F))==1); ok("pieces are refused",stops(lambda:dmm.write_folder(T/"f2",[{"name":"B","vpks":[(s,"b_dir.vpk")]}]),"pieces"))
# where it looks after the mods, nothing is touched
G=T/"game"; AD=G/"addons"; AD.mkdir(parents=True); shutil.copy2(REAL/"steam.inf",G/"steam.inf"); (G/"gameinfo.gi").write_text("Game citadel/addons\n"); g.dir=G; _x=modkit.extract_abrams_skel.extract_vpk_entry; modkit.extract_abrams_skel.extract_vpk_entry=lambda d,*x:_x(REAL if d==G else d,*x); modkit.deadlock_running=lambda:False
known("p1"); pack(AD/"pak01_dir.vpk",{mh:b"one"}); pack(AD/"pak03_dir.vpk",{**note("Haze Red"),mh:b"two"}); (AD/".dmm.json").write_text('{"version":3,"mods":{"7":{"enabled":true,"currentVpks":["pak01_dir.vpk"],"disabledVpks":[]}}}'); was=state(AD); on(True); M=L.scan(g); word="looks after the mods"; me={"id":"p1","name":"Haze Red","edits":[]}
ok("no change in the addons folder",all(stops(f,word) for f in (lambda:L.switch(g,M[0],False),lambda:L.let_win(g,M[1],M[0]),lambda:L.add(g,a),lambda:GENUINE["install"](a,lambda _s:0,g,project=me),lambda:GENUINE["uninstall"](lambda _s:0,g,only=me),lambda:modkit._take_out(g,AD/"pak03_dir.vpk"))) and state(AD)==was)
on(False); n=L.switch(g,M[0],False); ok("without it switching works, and its list is left alone",(AD/n).exists() and json.loads((AD/".dmm.json").read_text())["mods"]["7"]["currentVpks"]==["pak01_dir.vpk"]); L.switch(g,next(m for m in L.scan(g) if m.key==n),True); on(True)
# a test: in for a while, then out
sandbox.pids=lambda:run[:]; run=[]; sandbox.helper=lambda *_a:{sandbox.HELPER:b"h"}; t=pack(T/"t.vpk",{mh:b"try",**note("Haze Red"),**sandbox.trial_files(g)}); os.utime(t,(5,5)); to=sandbox.trial_in(g,t,lambda _s:0); ok("the test's copy is in, at the first free place",to.name=="pak02_dir.vpk" and len(state(AD))==len(was)+1); ok("it is not counted as a mod",[i["file"] for i in modkit.installed_info(g)]==["pak03_dir.vpk"] and all(m.key!="pak02_dir.vpk" for m in L.scan(g)))
sandbox.lone_out(g,900); ok("a fresh one stays when a second studio starts",to.exists()); run.append(5); sandbox.lone_out(g); ok("and while Deadlock runs",to.exists()); run.clear(); sandbox.lone_out(g); ok("then it is gone, and only it",state(AD)==was,state(AD)); ok("a normal mod is never put in this way",stops(lambda:sandbox.trial_in(g,a),"not built for a test")); ok("who would hide it",list(sandbox.rivals(g,{mh}))==["pak01_dir.vpk"] and sandbox.rivals(g,{mw_})=={})
from app import game_test
class Run:
    def __init__(self,*_a): self.pid=0; self.go=False
    def start(self): run.append(9); self.pid=9
    def wait(self,_say): return True
    def stop(self): pass
keep,sandbox.Run=sandbox.Run,Run; sandbox.trial_in(g,t,lambda _s:0); gt=game_test.GameTest(); got=[]; gt.done.connect(lambda h,e:got.append(e)); _sl=time.sleep; game_test.time=type("t",(),{"sleep":staticmethod(lambda _s:_sl(.02)),"monotonic":staticmethod(time.monotonic)}); gt.start(g,{"id":"hero_haze"},trial=True); pump(until=lambda:got); pump(.2); ok("in while the game runs",got==[""] and to.exists()); run.clear(); pump(until=lambda:not to.exists(),limit=5); ok("out when it is closed",state(AD)==was); sandbox.Run=keep
# the window
st=w.studio; w.rename("Haze Red"); st.put({"type":"material","path":mh,"hero":H["id"],"label":"Haze: Body","color":{**modkit.COLOR_DEFAULTS,"hue":50}}); idle(w); made=[]
def build(p,o,log,game,**k): made.append((p["name"],k)); return pack(Path(o) if o else T/"dist"/f"{len(made)}.vpk",{mh:p["name"].encode(),**note(p["name"]),**(k["extra"](game,log) if k.get("extra") else {})})
modkit.build=build; said=[]
def dialog(job,title,done,**k): job(lambda *_a:None); said.append((title,done,k)); return True
w._dialog=dialog; shown=[]; dw.HandOver.open=lambda self:(self.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True),self.show(),shown.append(self))
w.build("install"); idle(w); d=shown[-1]; z=modkit.build_mod.DIST_DIR/"For Deadlock Mod Manager"/"Haze Red.zip"; ok("the main button makes the zip and shows it",zipfile.ZipFile(z).namelist()==["haze_red_dir.vpk"] and d.windowTitle().startswith("Ready") and "extra" not in {k for k,v in made[-1][1].items() if v} and state(AD)==was,d.windowTitle()); pump(.2); shot(d,"handover")
ok("words to copy",d.fields["Name"].text()=="Haze Red" and "Haze" in d.fields["Description"].toPlainText() and d.fields["Category"].text()=="Skins"); d._copy("x","Name"); ok("copied","copied" in d.said.text())
st.add_version("Blue"); idle(w); answers[:]=["all"]; w.build("install"); idle(w); ok("all versions in one zip",len(zipfile.ZipFile(z).namelist())==2 and len({n for n,_k in made[-2:]})==2,zipfile.ZipFile(z).namelist())
w.rename("Red Coat"); answers[:]=["all"]; w.build("install"); idle(w); d=shown[-1]; ok("not ready without a hero's name",d.windowTitle().startswith("Not ready") and any("Haze Red Coat" in p.fix for p in d.points)); pump(.2); shot(d,"handover_not_ready")
tested=[]; w._start_test=lambda h,**k:tested.append((h["name"],k)); asked.clear(); answers[:]=[""]; w.build("install",H); idle(w); ok("a mod that hides it is told before a test",asked and "pak01_dir.vpk" in asked[-1][1] and not tested,asked[-1:]); (AD/"pak01_dir.vpk").rename(AD/"off_pak01_dir.vpk"); w.build("install",H); idle(w); ok("the test's copy goes in",tested==[("Haze",{"trial":True})] and sandbox.LONE in modkit.vpk_files(AD/"pak01_dir.vpk"),(tested,state(AD))); sandbox.lone_out(g); (AD/"off_pak01_dir.vpk").rename(AD/"pak01_dir.vpk"); ok("and nothing else changed",[x[:2] for x in state(AD)]==[x[:2] for x in was])
asked.clear(); answers[:]=[""]; w.uninstall(); ok("uninstall sends to the manager",asked[-1][2][0][0]=="dmm" and [x[:2] for x in state(AD)]==[x[:2] for x in was])
w.save(); core.pick_folder=lambda *_a:str(T); sel=dw.Several(w); ok("the open mod is ticked",Path(st.path) in sel.chosen(),sel.chosen()); w.build_folder([Path(st.path)]); idle(w); F=T/"Mods for Deadlock Mod Manager"; ok("a folder with the mod and its versions",dmm.check_folder(F)==[] and len(json.loads((F/"mod-interchange.json").read_text(encoding="utf-8"))["mods"][0]["files"])==2 and "choose this folder" in told[-1][1],told[-1:])
w.open_library(); w.library.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True); idle(w); pump(.3); lw=w.library; ok("the library only shows",lw.look_only and lw.boxes and not any(b.isEnabled() for b in lw.boxes.values()) and "Deadlock Mod Manager" in lw.findChildren(type(lw.lbl_top))[1].text()+lw.findChildren(type(lw.lbl_top))[2].text()); shot(lw,"library_look"); lw.close()
ok("found by itself, or not at all",DMM() is None or DMM().name==dmm.EXE,DMM()); ok("the real mod folder is untouched",state(REAL/"addons")==before); ok("no errors",not errors,errors); w.studio.dirty=False; print(f"{n_ok[0]} passed, {n_ok[1]} failed"); sys.stdout.flush(); os._exit(n_ok[1]>0)
