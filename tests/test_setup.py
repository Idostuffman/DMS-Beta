"""The first start: finding the programs, wrong folders, going on without them, and going on with what was interrupted."""
from base import *
import json; sys.stdout.reconfigure(encoding="utf-8",errors="replace")
from tools import setup_check as sc, steam
from app.setup_window import SetupWindow
F=T/"pc"; real=dict(p2.load_manifest()["paths"]); real_is=sc.is_it
def put(p): p.parent.mkdir(parents=True,exist_ok=True); p.write_bytes(b""); return p
def csdk(at): put(at/"game/bin/win64/resourcecompiler.exe"); (at/"game/citadel").mkdir(parents=True,exist_ok=True); return at
part=sys.argv[1] if len(sys.argv)>1 else "find"
steam.libraries=lambda:[F/"Steam",F/"D/Library"]; sc.own_folders=lambda:[F/"Downloads",F/"Desktop"]; sc.drives=lambda:[F/"E"]; sc.ROOT=F/"studio/here"; os.environ["ProgramFiles"]=str(F/"Program Files"); os.environ["ProgramFiles(x86)"]=str(F/"x86"); sc.shutil.which=lambda n:None
for d in ("Downloads","Desktop","E","studio/here","Steam/steamapps/common","D/Library/steamapps/common"): (F/d).mkdir(parents=True)
if part=="find":
    ok("nothing here",not any(sc.find(k) for k in sc.BY_KEY),[sc.find(k) for k in sc.BY_KEY])
    d=put(F/"D/Library/steamapps/common/Deadlock/game/citadel/pak01_dir.vpk").parent; ok("Deadlock in the second library",Path(sc.find("deadlock"))==d); ok("also when it was somewhere else before",Path(sc.find("deadlock",str(F/"gone/citadel")))==d)
    c=csdk(F/"E/stuff/old/csdk13_final"); ok("CSDK three folders deep on a drive",Path(sc.find("csdk"))==c,sc.find("csdk")); n=csdk(F/"Downloads/Reduced_CSDK_13/Reduced_CSDK_13"); ok("the one in Downloads comes first, also unpacked twice",Path(sc.find("csdk"))==n,sc.find("csdk")); ok("the saved one stays",Path(sc.find("csdk",str(c)))==c)
    ok("one folder too high",Path(sc.meant("csdk",str(F/"E/stuff/old")))==c); ok("two too high",Path(sc.meant("csdk",str(F/"E/stuff")))==c); ok("inside it",Path(sc.meant("csdk",str(c/"game/bin")))==c); ok("Steam's own folder",Path(sc.meant("deadlock",str(F/"D/Library")))==d); ok("the game's folder",Path(sc.meant("deadlock",str(d.parents[1])))==d)
    ok("another game is named",sc.wrong("csdk",str(d.parents[1])).startswith("This is Deadlock, not Deadlock CSDK"),sc.wrong("csdk",str(d.parents[1]))); p=F/"Desktop/dl"; put(p/"Reduced_CSDK_13.zip"); ok("still packed",not sc.meant("csdk",str(p)) and "still packed" in sc.wrong("csdk",str(p)),sc.wrong("csdk",str(p)))
    for v in ("Blender 4.3","Blender 5.2","Blender 4.10"): put(F/"Program Files/Blender Foundation"/v/"blender.exe")
    put(F/"Downloads/blender-3.6.1-windows-x64/blender.exe"); (F/"Program Files/Blender Foundation/Blender 6.0/6.0").mkdir(parents=True)
    ok("all Blenders, newest first",[sc.blender_name(b) for b in sc.blenders()]==["Blender 5.2","Blender 4.10","Blender 4.3","Blender 3.6.1"],[sc.blender_name(b) for b in sc.blenders()]); ok("Blender by its folder",Path(sc.meant("blender",str(F/"Program Files/Blender Foundation/Blender 4.3"))).name=="blender.exe")
    if Path(real.get("blender_exe") or "?").is_file(): ok("a real Blender works",sc.blender_works(real["blender_exe"]))
    ok("an empty file is no Blender",not sc.blender_works(F/"Program Files/Blender Foundation/Blender 5.2/blender.exe"))
    # what a Blender says about itself counts, not what its folder is called
    says={"3.6.1":"Blender 3.6.23 (hash a)","4.3":"Blender 4.1.1","5.2":"Blender 4.2.0 LTS\n\tbuild date","Blender/":"Blender 5.2.1 LTS","4.10":"garbage"}; P=F/"Program Files/Blender Foundation"; put(F/"Steam/steamapps/common/Blender/blender.exe"); asked_=[]; run=sc.subprocess.run
    def fake(cmd,**k): asked_.append(cmd[0]); return sc.subprocess.CompletedProcess(cmd,0,next((v for n,v in says.items() if n in cmd[0].replace(os.sep,"/").replace("blender.exe","")),""),"")
    B=sc.blenders(); ok("nothing is started for the list",[sc.blender_name(b) for b in B][-1]=="Blender from Steam",[sc.blender_name(b) for b in B]); sc.subprocess.run=fake; V={sc.blender_name(b):sc.blender_version(b) for b in B}
    ok("the real versions",V=={"Blender 5.2":(4,2,0),"Blender 4.10":(4,10),"Blender 4.3":(4,1,1),"Blender 3.6.1":(3,6,23),"Blender from Steam":(5,2,1)},V); ok("the list goes by them",[sc.blender_name(b) for b in sc.blenders()]==["Blender 5.2.1","Blender 4.10","Blender 4.2.0","Blender 4.1.1","Blender 3.6.23"],[sc.blender_name(b) for b in sc.blenders()])
    n=len(asked_); [sc.blender_version(b) for b in B]; ok("each is asked once, only the one without an answer again",len(asked_)==n+1 and "4.10" in asked_[-1],asked_[n:]); n+=1; os.utime(B[0],(1,1)); sc.blender_version(B[0]); ok("and again after an update",len(asked_)==n+1)
    ok("the newest that starts is taken",Path(sc.find("blender"))==F/"Steam/steamapps/common/Blender/blender.exe",sc.find("blender")); ok("the user's own choice stays",sc.find("blender",str(P/"Blender 4.3/blender.exe"))==str(P/"Blender 4.3/blender.exe")); notes={sc.blender_name(b,True):sc.blender_note(b) for b in B}; ok("only the old one has something to say",[k for k,v in notes.items() if v]==["Blender 3.6"] and "needs 4.0 or newer" in notes["Blender 3.6"],notes)
    ok("left-over folders are not offered",not any("6.0" in str(b) for b in B)); sc.subprocess.run=run; sc._told.clear()
    if Path(real.get("blender_exe") or "?").is_file(): v=sc.blender_version(real["blender_exe"]); ok("the one on this PC",len(v)==3 and v>=(3,0,0),v)
    from tools import blender_link as bl; f=T/"x.blend"; f.write_bytes(b"BLENDER17-01v0702"+b"x"*30); sc._told[sc._told_key("some.exe")]=(5,2,1); ok("saved by a newer one: says so","newer Blender than the one" in str(bl.not_read(f,"some.exe","")),bl.not_read(f,"some.exe","")); f.write_bytes(b"BLENDER-v402"+b"x"*30); ok("by an older one: not",bl._saved_with(f,"")==(4,2) and "newer Blender" not in str(bl.not_read(f,"some.exe",""))); ok("as Blender puts it","newer" in str(bl.not_read(f,"some.exe","Error: File saved by a newer version of Blender (6.0)")))
    sc._told[sc._told_key("old.exe")]=(3,6,23)
    try: bl.make("old.exe",{"name":"x"},None,None,[],T/"no.blend"); ok("3.6 can't make a hero",False)
    except modkit.ModError as e: ok("3.6 can't make a hero, and says why","needs Blender 4.0" in str(e) and "3.6.23" in str(e),str(e))
    # a drive that does not answer
    old=sc._below; sc._below=lambda prog,top,*a:(time.sleep(30) if top==F/"E" else None,old(prog,top,*a))[1]; shutil.rmtree(F/"Downloads"/"Reduced_CSDK_13"); t=time.time(); r=sc.find("csdk",limit=1.5); ok("a sleeping drive holds nobody up",not r and time.time()-t<3,round(time.time()-t,1))
    from app import setup_window as su
    if os.name=="nt": at=T/"Studio test.lnk"; su.make_shortcut(at); ok("a shortcut can be made",at.stat().st_size>200)
else:
    from app import setup_window as su
    m=p2.load_manifest(); m["paths"]={k:str(F/"gone"/k) for k in m["paths"]}; p2.save_manifest(m); su._flag().unlink()
    finds={}; sc.find=lambda key,saved="",limit=0: saved if sc.is_it(sc.BY_KEY[key],saved) else finds.get(key,"")
    sc.blenders=lambda:[Path(x) for x in finds.get("all",[])]; sw=lambda:next((x for x in app.topLevelWidgets() if isinstance(x,SetupWindow) and x.isVisible()),None)
    finds["deadlock"]=real["deadlock_citadel_dir"]
    w=make(); w.open_start(); pump(until=lambda:sw() and not sw()._busy); s=sw(); from app.start_window import StartWindow
    starts=lambda:[x for x in app.topLevelWidgets() if isinstance(x,StartWindow) and x.isVisible()]; ok("the setup comes before the start page",bool(s) and not starts())
    StartWindow.open=lambda self:(self.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True),QDialog.open(self))
    L=s.lines; ok("Deadlock found, the rest not",bool(L["deadlock"].path) and not L["csdk"].path and not L["sfm"].path and "not needed" in L["sfm"].lbl.text(),[x.lbl.text() for x in L.values()])
    ok("says what doesn't work without the CSDK","CSDK" in s.lbl.text() and s.b_go.text()=="Continue without it",(s.lbl.text(),s.b_go.text())); shot(s,"setup_missing"); L["csdk"].b_get.click(); pump(.1); ok("the steps open",L["csdk"].steps.isVisible() and L["csdk"].b_open.text()=="Open the page"); shot(s,"setup_steps")
    core.pick_folder=lambda *_a:real["deadlock_citadel_dir"]; errors.clear(); L["csdk"].b_have.click(); pump(until=lambda:errors); ok("a wrong folder is explained","This is Deadlock" in str(errors[-1]) and not L["csdk"].path,errors); errors.clear()
    finds["csdk"]=real["csdk_root_dir"]; s.look(["csdk"]); pump(until=lambda:L["csdk"].path); ok("found when it looks again",s.b_go.text()=="Continue" and p2.load_manifest()["paths"]["csdk_root_dir"]==finds["csdk"] and L["csdk"].steps.isHidden(),s.b_go.text())
    a,b=str(put(F/"Blender 4.3/blender.exe")),str(put(F/"Blender 5.2/blender.exe")); finds.update(all=[b,a],blender=b); s.look(["blender"]); pump(until=lambda:L["blender"].path); c=L["blender"].cmb; ok("several Blenders can be chosen",c.isVisible() and c.count()==2 and c.currentText()=="Blender 5.2",c.currentText()); shot(s,"setup_blenders")
    c.setCurrentIndex(1); c.activated.emit(1); pump(until=lambda:"Trying" not in L["blender"].lbl.text()); ok("one that does not start is not taken",p2.load_manifest()["paths"]["blender_exe"]==b and "does not start" in L["blender"].lbl.text(),L["blender"].lbl.text())
    sc.blender_works=lambda e:True; c.activated.emit(1); pump(until=lambda:"works" in L["blender"].lbl.text()); ok("one that works is",p2.load_manifest()["paths"]["blender_exe"]==a)
    # an old Blender, and the panel for a newer one
    from tools import blender_addon as ba; still=lambda:pump(until=lambda:not w.jobs.under_way("blender panel")); ln=L["blender"]; P=ln.panel; is_told=lambda e,v:sc._told.__setitem__(sc._told_key(e),v); still(); is_told(a,(3,6,23)); P.exe=""; ln.show_state(a,"x"); still(); ok("an old one: what it can't do, and where a newer one is",ln.note.isVisible() and "3.6" in ln.note.text() and ln.b_get.isVisible() and ln.b_get.text()=="Get a newer one" and not P.isVisible(),(ln.note.text(),P.isVisible())); shot(s,"setup_old_blender"); is_told(a,(4,2,0)); P.exe=""; ln.show_state(a,"x"); still(); pump(.1); ok("a new one: the panel is offered",P.isVisible() and P.b_add.isVisible() and P.b_add.text()=="Add the Deadlock panel to Blender" and not P.b_out.isVisible() and not ln.note.isVisible() and not ln.b_get.isVisible(),P.lbl.text()); shot(s,"setup_panel")
    did=[]; have=[""]; open_=[]; ba.installed=lambda e,n:have[0]; ba.is_open=lambda:bool(open_ and open_.pop()); ba.install=lambda e,b,n:(did.append(("in",e,b)),have.__setitem__(0,ba.version()))[0]; ba.remove=lambda e,n:(did.append(("out",e)),have.__setitem__(0,""))[0]; asked.clear()
    P.b_add.click(); still(); ok("asked first, and no is no",asked and "Blender 4.2" in asked[0][2-1] and not did,asked); answers[:]=["yes",""]; open_[:]=[1]; P.b_add.click(); still(); ok("Blender is open: nothing before it is closed",not did and "close Blender first" in asked[-1][1],asked[-1]); answers[:]=["yes","again"]; open_[:]=[1]; P.b_add.click(); still(); pump(.1); ok("then it is added",did==[("in",a,modkit.IMPORTS/"blender"/"box")] and P.b_out.isVisible() and not P.b_add.isVisible() and "press N" in P.lbl.text(),(did,P.lbl.text())); shot(s,"setup_panel_in")
    have[0]="0.9.0"; P._state(); ok("an older one can be updated",P.b_add.isVisible() and P.b_add.text()=="Update the Deadlock panel" and P.b_out.isVisible()); answers[:]=["yes"]; P.b_out.click(); still(); pump(.1); ok("and taken out",did[-1]==("out",a) and P.b_add.isVisible() and not P.b_out.isVisible(),P.lbl.text())
    def no(*_a): raise core.ModError("Blender did not accept the panel.\nError: x")
    ba.install=no; told.clear(); core.save_file=lambda *_a:str(T/"by hand.zip"); answers[:]=["yes","save"]; P.b_add.click(); still(); pump(.1); ok("refused: it can be saved and added by hand",(T/"by hand.zip").exists() and told and "Install from Disk" in told[0][1] and "by hand.zip" in told[0][1] and not errors,told)
    from app.setup_window import PanelRow; q=PanelRow(w,quiet=True); have[0]=ba.version(); q.show_for(a); still(); ok("nothing to do: the other windows don't mention it",q.isHidden()); have[0]=""; q.show_for(a); still(); ok("else they offer it",not q.isHidden()); sc._told.clear()
    pump(until=lambda:w.game is not None); ok("Deadlock is read behind it",w.game is not None); s.b_go.click(); pump(.3); ok("then the start page",bool(starts()) and not sw() and su.without()==[]); [x.reject() for x in starts()]; idle(w); ok("the game knows the places",str(w.game.csdk)==str(Path(finds["csdk"])) and w.game.blender==a,(w.game.csdk,w.game.blender))
    # the CSDK is gone when a mod is built
    m=p2.load_manifest(); m["paths"]["csdk_root_dir"]=str(F/"gone"); p2.save_manifest(m); keep=finds.pop("csdk"); w.studio.project["edits"].append({"id":"x1","on":True,"type":"image","path":"panorama/images/x.vtex_c","file":"x.png"}); went=[]; w._without_lacking=lambda p,again:(went.append(1),[])[1]
    w.build("install"); pump(until=lambda:sw() and not sw()._busy); s=sw(); ok("building asks for just the CSDK",list(s.lines)==["csdk"] and not went and not errors,(list(s.lines),errors)); shot(s,"setup_only"); finds["csdk"]=keep; s.look(["csdk"]); pump(until=lambda:went,limit=10); ok("and goes on by itself",went==[1] and not sw() and su.without()==[])
    # a Blender file without Blender
    m=p2.load_manifest(); m["paths"]["blender_exe"]=""; p2.save_manifest(m); w._use_places(); finds["blender"]=""; f=put(T/"x.blend"); w.take_file(str(f)); pump(until=lambda:sw() and not sw()._busy); s=sw(); ok("a .blend asks for Blender",list(s.lines)==["blender"],s and s.lbl.text()); took=[]; w.take_file=took.append; s.b_go.click(); pump(1.2); ok("not now means not now",not took and not sw())
    w.studio.project["edits"].clear(); w.close(); idle(w)
    # later starts
    def again(): x=make(); x.open_start(); pump(until=lambda:x._looked or sw()); pump(.2); return x
    m=p2.load_manifest(); m["paths"]["blender_exe"]=a; p2.save_manifest(m); w=again(); ok("the second start asks nothing",not sw() and len(starts())==1); [x.reject() for x in starts()]; idle(w); w.close()
    m["paths"]["deadlock_citadel_dir"]=str(F/"old place"); p2.save_manifest(m); w=again(); ok("Deadlock has moved: found without a question",not sw() and p2.load_manifest()["paths"]["deadlock_citadel_dir"]==finds["deadlock"],w._said); pump(until=lambda:w.game is not None); ok("and says so","Deadlock has moved" in w._said,w._said); [x.reject() for x in starts()]; idle(w); w.close()
    m=p2.load_manifest(); m["paths"]["csdk_root_dir"]=str(F/"gone"); p2.save_manifest(m); finds.pop("csdk"); w=again(); ok("a missing CSDK asks once",bool(sw())); sw().b_go.click(); pump(.3); [x.reject() for x in starts()]; idle(w); w.close(); w=again(); ok("and not again",not sw() and su.without()==["csdk"]); [x.reject() for x in starts()]; idle(w); w.close()
ok("no errors",not errors,errors); print(f"{n_ok[0]} passed, {n_ok[1]} failed"); sys.stdout.flush(); os._exit(0)
